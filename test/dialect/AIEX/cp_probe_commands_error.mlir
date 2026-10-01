//===- cp_probe_commands_error.mlir ----------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The M5 probe refuses a maskshim target (DMA_MM2S_1_CTRL of the column's shim)
// or a shim BD 15 that the design itself writes, naming the writing op.

// RUN: not aie-opt %s -aie-cp-probe-commands="kind=maskshim count=1" 2>&1 | FileCheck %s --check-prefix=SHIM
// RUN: not aie-opt %s -aie-cp-probe-commands="kind=bd count=1" 2>&1 | FileCheck %s --check-prefix=BD

// SHIM: error: cp-probe-commands: maskshim target 119320 is written by the design
// SHIM: note: written here: aiex.npu.maskwrite32
// BD: error: cp-probe-commands: shim BD 15 is written by the design
// BD: note: written here: aiex.npu.blockwrite

module {
  aie.device(npu2) {
    memref.global "private" constant @bw0 : memref<8xi32> = dense<[1, 2, 3, 4, 5, 6, 7, 8]>
    aie.runtime_sequence @config_1_cfg(%arg0: memref<4xi32>) {
      %a = arith.constant 2355204 : i32
      %v = arith.constant 7 : i32
      aiex.npu.write32(%a, %v) : i32, i32
    }
    aie.runtime_sequence @config_1_data(%arg0: memref<4xi32>) {
      %a = arith.constant 119320 : i32
      %v = arith.constant 1 : i32
      %m = arith.constant 1 : i32
      aiex.npu.maskwrite32(%a, %v, %m) : i32, i32, i32
      %g = memref.get_global @bw0 : memref<8xi32>
      aiex.npu.blockwrite(%g) {address = 119264 : ui32} : memref<8xi32>
      %c0 = arith.constant 0 : i32
      aiex.npu.address_patch(%c0 : i32) {addr = 119268 : ui32, arg_idx = 0 : i32}
    }
  }
}
