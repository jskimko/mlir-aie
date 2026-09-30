//===- ctrl_pkt_to_dma_prefix_rest_xsrc.mlir -------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true drain-merge=false" | FileCheck %s

// drain-merge=false: these inputs have no shared write, so by default the rest
// chain would ride the prefix batch (ctrl_pkt_to_dma_drain_merge.mlir); the
// ablation keeps the drain, which this file pins.

// A span group's prefix (group 22 from column 2, pinned tree in columns 2-3)
// and one rest packet for (4,2), cross-sourced from column 1, in the same
// phase. Neither column 1 nor column 4 holds a tile of the tree, but the
// route from shim 1 to column 4 crosses columns 2-3, so the rest chain waits
// for the prefix drain -- push and await column 2's prefix, then column 1's
// chain.
// (2,2): 69206016; (4,2): 136314880.

// CHECK: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col1_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task

aie.device(npu2) {
  %tile_1_0 = aie.tile(1, 0) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_2_0 = aie.tile(2, 0)
  %tile_2_2 = aie.tile(2, 2) {ctrl_pkt_mcast_group = 22 : i32, ctrl_pkt_mcast_src_col = 2 : i32, ctrl_pkt_shim_chan = 0 : i32}
  %tile_4_2 = aie.tile(4, 2) {ctrl_pkt_src_col = 1 : i32}
  aie.packet_flow(22) {
    aie.packet_source<%tile_2_0, DMA : 0>
    aie.packet_dest<%tile_2_2, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 2, 0, 1, 0, 9, 2, 0, 3, 1, 0, 5, 1, 1, 0, 6, 3, 1, 0, 10, 0, 2, 1, 2, 3, 1, 5, 1, 3, 1, 10, 0, 2, 2, 2, 3, 1, 5, 3, 3, 1, 10, 0, 2, 3, 2, 3, 3, 5, 5, 3, 3, 10, 0, 2, 4, 2, 3, 5, 5, 3, 3, 5, 10, 0, 2, 5, 1, 3, 3, 10, 0, 3, 0, 1, 4, 3, 5, 3, 3, 1, 1, 3, 3, 5, 3, 3, 2, 1, 3, 3, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 69206016 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 1>, mcast_pkt_id = 22 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 136314880 : ui32, data = array<i32: 2>, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col2_mm2s_chan0 (%tile_2_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
