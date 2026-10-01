//===- cp_probe_commands.mlir ----------------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The M5/M5c probe adds `count` CP commands of one kind to every `_cfg` part:
// write / mask copy the part's write to a core tile's
// STREAM_SWITCH_MASTER_CONFIG_DMA0 (0x23F004 here) as write32 / maskwrite32
// right after it; maskshim maskwrites 0 to the column's shim DMA_MM2S_1_CTRL
// (0x1D218); bw copies the first `words` words of the part's first blockwrite
// that long right after it; bd / bdpatch write the data path's shim BD
// (the blockwrite an address patch follows) to shim BD 15 (0x1D1E0) at the
// part's end, bdpatch with the BD's address patch (0x1D1E4). Sequences not
// named `_cfg` are left unchanged; an empty kind changes nothing. sync (v6 P2)
// instead works on `_data` parts: copies of the part's last npu.sync right
// after it, and leaves `_cfg` parts unchanged.

// RUN: aie-opt %s -aie-cp-probe-commands="kind=write count=2" | FileCheck %s --check-prefix=WRITE
// RUN: aie-opt %s -aie-cp-probe-commands="kind=mask count=2" | FileCheck %s --check-prefix=MASK
// RUN: aie-opt %s -aie-cp-probe-commands="kind=maskshim count=1" | FileCheck %s --check-prefix=SHIM
// RUN: aie-opt %s -aie-cp-probe-commands="kind=bw count=2 words=3" | FileCheck %s --check-prefix=BW
// RUN: aie-opt %s -aie-cp-probe-commands="kind=bd count=2" | FileCheck %s --check-prefix=BD
// RUN: aie-opt %s -aie-cp-probe-commands="kind=bdpatch count=1" | FileCheck %s --check-prefix=PATCH
// RUN: aie-opt %s -aie-cp-probe-commands="kind=sync count=3" | FileCheck %s --check-prefix=SYNC
// RUN: aie-opt %s -aie-cp-probe-commands | FileCheck %s --check-prefix=OFF
// RUN: not aie-opt %s -aie-cp-probe-commands="kind=nope count=1" 2>&1 | FileCheck %s --check-prefix=BAD

// WRITE-LABEL: aie.runtime_sequence @config_1_cfg(
// WRITE:         aiex.npu.write32(%{{.*}}, %{{.*}})
// WRITE-COUNT-2: arith.constant 2355204 : i32
// WRITE:         aiex.npu.blockwrite
// WRITE-LABEL: aie.runtime_sequence @config_1_data(
// WRITE-NOT:     aiex.npu.write32

// MASK-LABEL: aie.runtime_sequence @config_1_cfg(
// MASK-COUNT-2: aiex.npu.maskwrite32
// MASK:         aiex.npu.blockwrite

// SHIM-LABEL: aie.runtime_sequence @config_1_cfg(
// SHIM:         arith.constant 119320 : i32
// SHIM:         aiex.npu.maskwrite32
// SHIM-LABEL: aie.runtime_sequence @config_2_cfg(
// SHIM:         arith.constant 119320 : i32
// SHIM:         aiex.npu.maskwrite32

// BW:         memref.global "private" constant @cp_probe_bw_config_1_cfg_3 : memref<3xi32> = dense<[1, 2, 3]>
// BW-LABEL:   aie.runtime_sequence @config_1_cfg(
// BW:         aiex.npu.blockwrite(%{{.*}}) {address = 2215936 : ui32} : memref<8xi32>
// BW-COUNT-2: aiex.npu.blockwrite(%{{.*}}) {address = 2215936 : ui32} : memref<3xi32>

// BD-LABEL:   aie.runtime_sequence @config_1_cfg(
// BD-COUNT-2: aiex.npu.blockwrite(%{{.*}}) {address = 119264 : ui32} : memref<8xi32>
// BD-NOT:     aiex.npu.address_patch
// BD-LABEL:   aie.runtime_sequence @config_1_data(

// PATCH-LABEL: aie.runtime_sequence @config_1_cfg(
// PATCH:       aiex.npu.blockwrite(%{{.*}}) {address = 119264 : ui32} : memref<8xi32>
// PATCH:       aiex.npu.address_patch(%{{.*}} : i32) {addr = 119268 : ui32, arg_idx = 0 : i32}
// PATCH-LABEL: aie.runtime_sequence @config_2_cfg(
// PATCH:       aiex.npu.blockwrite(%{{.*}}) {address = 119264 : ui32} : memref<8xi32>
// PATCH:       aiex.npu.address_patch

// SYNC-LABEL: aie.runtime_sequence @config_1_cfg(
// SYNC-NOT:     aiex.npu.sync
// SYNC-LABEL: aie.runtime_sequence @config_1_data(
// SYNC:         aiex.npu.address_patch
// SYNC-COUNT-4: aiex.npu.sync(
// SYNC-NOT:     aiex.npu.sync

// OFF-LABEL: aie.runtime_sequence @config_1_cfg(
// OFF-NOT:     aiex.npu.maskwrite32
// OFF:         aiex.npu.write32
// OFF-NEXT:    memref.get_global
// OFF-NEXT:    aiex.npu.blockwrite

// BAD: unknown kind 'nope'

module {
  aie.device(npu2) {
    memref.global "private" constant @bw0 : memref<8xi32> = dense<[1, 2, 3, 4, 5, 6, 7, 8]>
    aie.runtime_sequence @config_1_cfg(%arg0: memref<4xi32>) {
      %a = arith.constant 2355204 : i32
      %v = arith.constant 7 : i32
      aiex.npu.write32(%a, %v) : i32, i32
      %g = memref.get_global @bw0 : memref<8xi32>
      aiex.npu.blockwrite(%g) {address = 2215936 : ui32} : memref<8xi32>
    }
    aie.runtime_sequence @config_2_cfg(%arg0: memref<4xi32>) {
      %a = arith.constant 2355204 : i32
      %v = arith.constant 7 : i32
      aiex.npu.write32(%a, %v) : i32, i32
      %g = memref.get_global @bw0 : memref<8xi32>
      aiex.npu.blockwrite(%g) {address = 2215936 : ui32} : memref<8xi32>
    }
    aie.runtime_sequence @config_1_data(%arg0: memref<4xi32>) {
      %g = memref.get_global @bw0 : memref<8xi32>
      aiex.npu.blockwrite(%g) {address = 118784 : ui32} : memref<8xi32>
      %c0 = arith.constant 0 : i32
      aiex.npu.address_patch(%c0 : i32) {addr = 118788 : ui32, arg_idx = 0 : i32}
      %s0 = arith.constant 0 : i32
      %s1 = arith.constant 1 : i32
      aiex.npu.sync(%s0, %s0, %s0, %s0, %s1, %s1) : i32, i32, i32, i32, i32, i32
    }
  }
}
