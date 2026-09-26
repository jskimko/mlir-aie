//===- ctrl_pkt_to_dma_merge_enable.mlir -----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true merge-enable=true" --split-input-file --verify-diagnostics | FileCheck %s
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true merge-enable=false" --split-input-file | FileCheck %s --check-prefix=OFF

// G1 (merge-enable): a configuration whose every enable carries the
// ctrl_pkt_core_gated proof and whose every control BD is issued from its own
// column's shim appends each column's enables to its config chain -- one
// push/await epoch, no enable epoch. Any other configuration keeps its two
// phases, with a remark at its first enable packet. Every case starts from
// ctrl_pkt_to_dma_parallel_shims.mlir case 1 (addresses `col<<25 | row<<20 |
// offset`, each packet 3 words):
//   config (0,2)@0 (0,3)@3 (1,2)@6 (1,3)@9; enable (0,2)@12 (1,2)@15;
//   app op 42; teardown (0,2)@18 (1,2)@21; app op 43.

// Both enables proved: each column's enable ends its config chain; one push
// per column, one await group, then the app op -- no enable phase.
// CHECK-LABEL: aie.device(npu2) @merge_all_proved
// CHECK: aie.bd_chain @[[C0:.*]](
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 0 len = 3)
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 3 len = 3)
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 12 len = 3)
// CHECK-NEXT: aie.end
// CHECK: aie.bd_chain @[[C1:.*]](
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 6 len = 3)
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 9 len = 3)
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 15 len = 3)
// CHECK-NEXT: aie.end
// CHECK: aiex.dma_start_bd_chain_for @[[C0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// CHECK-NEXT: aiex.dma_start_bd_chain_for @[[C1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: arith.constant 42
// Today's two phases with the option off.
// OFF-LABEL: aie.device(npu2) @merge_all_proved
// OFF: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: arith.constant 42

aie.device(npu2) @merge_all_proved {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}

// -----

// Only column 0's enable is proved: all or nothing, so the configuration keeps
// both phases (a partial merge removes no drain).
// CHECK-LABEL: aie.device(npu2) @merge_partial
// CHECK: aiex.dma_start_bd_chain_for
// CHECK-NEXT: aiex.dma_start_bd_chain_for
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_start_bd_chain_for
// CHECK-NEXT: aiex.dma_start_bd_chain_for
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: arith.constant 42
// OFF-LABEL: aie.device(npu2) @merge_partial
// OFF: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: arith.constant 42

aie.device(npu2) @merge_partial {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    // expected-remark @below {{keeps its enable epoch: core (1, 2) not proved gated}}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}

// -----

// Column 0's enable is one within-column multicast packet (spare id 20) with
// the proof: it issues from its own column, so the configuration merges; the
// multicast enable is its own BD (the routing id splits it) at column 0's
// chain tail.
// CHECK-LABEL: aie.device(npu2) @merge_column_mcast
// CHECK: aie.bd_chain @[[C0:.*]](
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 3 len = 3)
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 12 len = 3)
// CHECK-NEXT: aie.end
// CHECK: aie.bd_chain @[[C1:.*]](
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 9 len = 3)
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 15 len = 3)
// CHECK-NEXT: aie.end
// CHECK: aiex.dma_start_bd_chain_for @[[C0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0
// CHECK-NEXT: aiex.dma_start_bd_chain_for @[[C1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: arith.constant 42
// OFF-LABEL: aie.device(npu2) @merge_column_mcast
// OFF: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: arith.constant 42

aie.device(npu2) @merge_column_mcast {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, mcast_pkt_id = 20 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}

// -----

// FG1b (lit): ctrl_pkt_to_dma_prefix_disjoint.mlir's two span prefixes, with a
// proved Core_Control enable appended for each member tile. A cross-column
// prefix means some core's configuration comes from another shim's stream, so
// the enable keeps its epoch: the prefix phase, then the enable phase.
// (0,2) enable: 2301952; (2,2) enable: 69410816.
// The merged (CHECK) and unmerged (OFF) shapes below coincide -- a span
// prefix disables the merge either way -- so the expected-remark below (only
// checked under CHECK's --verify-diagnostics) is the actual discriminator
// proving merge-enable=true was engaged and evaluated this case, not the
// CHECK pattern shape.
// CHECK-LABEL: aie.device(npu2) @merge_span_prefix
// CHECK: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// CHECK-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// CHECK-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// OFF-LABEL: aie.device(npu2) @merge_span_prefix
// OFF: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// OFF-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// OFF-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task

aie.device(npu2) @merge_span_prefix {
  %tile_0_0 = aie.tile(0, 0)
  %tile_2_0 = aie.tile(2, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32, ctrl_pkt_shim_chan = 0 : i32}
  %tile_2_2 = aie.tile(2, 2) {ctrl_pkt_mcast_group = 22 : i32, ctrl_pkt_mcast_src_col = 2 : i32, ctrl_pkt_shim_chan = 0 : i32}
  aie.packet_flow(23) {
    aie.packet_source<%tile_0_0, DMA : 0>
    aie.packet_dest<%tile_0_2, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 1, 0, 9, 0, 0, 3, 1, 0, 5, 3, 1, 0, 6, 1, 1, 0, 10, 0, 0, 1, 2, 3, 3, 5, 3, 3, 3, 10, 0, 0, 2, 2, 3, 3, 5, 3, 3, 3, 10, 0, 0, 3, 2, 3, 3, 5, 2, 3, 3, 10, 0, 0, 4, 2, 3, 2, 5, 4, 3, 2, 10, 0, 0, 5, 1, 3, 4, 10, 0, 1, 0, 1, 4, 1, 5, 0, 1, 1, 1, 3, 0, 5, 0, 1, 2, 1, 3, 0, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(22) {
    aie.packet_source<%tile_2_0, DMA : 0>
    aie.packet_dest<%tile_2_2, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 2, 0, 1, 0, 9, 2, 0, 3, 1, 0, 5, 1, 1, 0, 6, 3, 1, 0, 10, 0, 2, 1, 2, 3, 1, 5, 1, 3, 1, 10, 0, 2, 2, 2, 3, 1, 5, 3, 3, 1, 10, 0, 2, 3, 2, 3, 3, 5, 5, 3, 3, 10, 0, 2, 4, 2, 3, 5, 5, 3, 3, 5, 10, 0, 2, 5, 1, 3, 3, 10, 0, 3, 0, 1, 4, 3, 5, 3, 3, 1, 1, 3, 3, 5, 3, 3, 2, 1, 3, 3, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 1>, mcast_pkt_id = 23 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 69206016 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 2>, mcast_pkt_id = 22 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    // expected-remark @below {{keeps its enable epoch: a cross-column multicast prefix (span)}}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 69410816 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col2_mm2s_chan0 (%tile_2_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}

// -----

// Column 1's tiles are cross-sourced from column 0 (an xroute shape, no
// prefix): their configuration rides shim 0's stream, so the enables keep
// their epoch even though both are proved.
// CHECK-LABEL: aie.device(npu2) @merge_cross_sourced
// CHECK: aiex.dma_start_bd_chain_for
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_start_bd_chain_for
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: arith.constant 42
// OFF-LABEL: aie.device(npu2) @merge_cross_sourced
// OFF: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: arith.constant 42

aie.device(npu2) @merge_cross_sourced {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32, ctrl_pkt_src_col = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32, ctrl_pkt_src_col = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    // expected-remark @below {{tile (1, 2) is issued from column 0}}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}

// -----

// No enable packets: nothing to merge, no remark; the output is the option-off
// output (one config epoch, the app op, the teardown).
// CHECK-LABEL: aie.device(npu2) @merge_no_enables
// CHECK: aiex.dma_start_bd_chain_for
// CHECK-NEXT: aiex.dma_start_bd_chain_for
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: arith.constant 42
// OFF-LABEL: aie.device(npu2) @merge_no_enables
// OFF: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_start_bd_chain_for
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: aiex.dma_await_task
// OFF-NEXT: arith.constant 42

aie.device(npu2) @merge_no_enables {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
