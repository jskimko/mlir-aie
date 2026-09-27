//===- ctrl_pkt_to_dma_split_await.mlir ------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// T4 measurement probe (not a supported option): split-await=k cuts each
// column's chain in EVERY phase (config, enable, teardown) into min(k, its BDs
// in that phase) awaited sub-chains of near-equal BD count. Wave j of a phase
// pushes the j-th sub-chain of every column that has one, then awaits them all.
// BD offsets and lengths are unchanged. Merged enables (merge-enable) ride the
// config phase's last sub-chain; with enable-waves, the column waves are outer
// and the split inner; a phase with a cross-column prefix is not split. (The
// K2, K8 and W2 runs print "expected remark ... was not produced" for
// @split_plain's merge remark on stderr and exit 0: that annotation is for the
// ME run, the one with --verify-diagnostics.)

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=2" --split-input-file | FileCheck %s --check-prefix=K2
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=8" --split-input-file | FileCheck %s --check-prefix=K8
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=2 enable-waves=2" --split-input-file | FileCheck %s --check-prefix=W2
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true merge-enable=true split-await=2" --split-input-file --verify-diagnostics | FileCheck %s --check-prefix=ME
// k = 0 and k = 1 are today's emission, byte for byte:
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" --split-input-file -o %t.k0
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true split-await=1" --split-input-file -o %t.k1
// RUN: diff %t.k0 %t.k1
// A phase with a cross-column prefix is not split (prefix-before-residual).
// prefix_rest_column has a rest chain after the prefix batch, so deleting the
// guard changes its emission (prefix_disjoint alone would not show it):
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" -o %t.r0
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true split-await=4" -o %t.r4
// RUN: diff %t.r0 %t.r4
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_disjoint.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" -o %t.p0
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_disjoint.mlir -aie-ctrl-packet-to-dma="parallel-shims=true split-await=4" -o %t.p4
// RUN: diff %t.p0 %t.p4
// Serial delivery has no chains to split:
// RUN: aie-opt %s -aie-ctrl-packet-to-dma --split-input-file -o %t.s0
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="split-await=4" --split-input-file -o %t.s4
// RUN: diff %t.s0 %t.s4

// Column 0: config rows 2, 3, 4 (offsets 0, 3, 6), enables rows 2, 3 (15, 18),
// teardown rows 2, 3 (24, 27). Column 1: config rows 2, 3 (9, 12), enable row 2
// (21), teardown row 2 (30).
// k=2: config col 0 -> [0] [3, 6], col 1 -> [9] [12]; enable col 0 -> [15]
// [18], col 1 -> [21]; teardown col 0 -> [24] [27], col 1 -> [30].
// K2-LABEL: aie.device(npu2) @split_plain
// K2: aie.bd_chain @[[A0:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 0 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[A1:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 9 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[B0:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 3 len = 3)
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 6 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[B1:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 12 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[E0:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 15 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[E1:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 21 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[F0:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 18 len = 3)
// K2-NEXT: aie.end
// K2: aiex.dma_start_bd_chain_for @[[A0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// K2-NEXT: aiex.dma_start_bd_chain_for @[[A1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_start_bd_chain_for @[[B0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_start_bd_chain_for @[[B1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// The enable phase is split too: [15] with [21], then [18] alone.
// K2-NEXT: aiex.dma_start_bd_chain_for @[[E0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_start_bd_chain_for @[[E1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_start_bd_chain_for @[[F0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: arith.constant 42
// And the teardown: [24] with [30], then [27] alone.
// K2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: arith.constant 43

// k=8 is capped per column and phase: config col 0 -> 3 sub-chains, col 1 ->
// 2, so the config's third wave is column 0's alone; enable and teardown as k=2.
// K8-LABEL: aie.device(npu2) @split_plain
// K8: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: arith.constant 42

// split and enable-waves compose: the config as k=2; the enable phase in two
// column waves (column 0, then column 1), column 0's wave split in two.
// W2-LABEL: aie.device(npu2) @split_plain
// W2: aiex.dma_start_bd_chain_for
// W2-NEXT: aiex.dma_start_bd_chain_for
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_start_bd_chain_for
// W2-NEXT: aiex.dma_start_bd_chain_for
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: arith.constant 42

aie.device(npu2) @split_plain {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_4 = aie.tile(0, 4) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 4194304 : ui32, data = array<i32: 102>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    // expected-remark @below {{keeps its enable epoch: core (0, 2) not proved gated}}
    aiex.control_packet {address = 2301952 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3350528 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3146240 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}

// -----

// Every enable proved (merge-enable): each column's enables end its config
// phase's LAST sub-chain, after every config BD of its column; no enable phase;
// the teardown is split as in K2.
// ME-LABEL: aie.device(npu2) @split_gated
// ME: aie.bd_chain @[[G0:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 0 len = 3)
// ME-NEXT: aie.end
// ME: aie.bd_chain @[[G1:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 9 len = 3)
// ME-NEXT: aie.end
// ME: aie.bd_chain @[[H0:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 3 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 6 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 15 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 18 len = 3)
// ME-NEXT: aie.end
// ME: aie.bd_chain @[[H1:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 12 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 21 len = 3)
// ME-NEXT: aie.end
// ME: aiex.dma_start_bd_chain_for @[[G0]](
// ME-NEXT: aiex.dma_start_bd_chain_for @[[G1]](
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_start_bd_chain_for @[[H0]](
// ME-NEXT: aiex.dma_start_bd_chain_for @[[H1]](
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: arith.constant 42
// ME-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// ME-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: arith.constant 43

aie.device(npu2) @split_gated {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_4 = aie.tile(0, 4) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 4194304 : ui32, data = array<i32: 102>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3350528 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3146240 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
