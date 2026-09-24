//===- ctrl_pkt_to_dma_prefix_disjoint.mlir --------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s

// Two span groups' prefixes from two source shims (group 23 from column 0,
// group 22 from column 2) in one phase, whose pinned trees share no tile
// (routes as the adaptive pinning emits them for span-groups=0-1/2-3): both
// prefix chains are pushed before one await pair, so they share one drain.
// (0,2): 2097152; (2,2): 69206016.

// CHECK: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// CHECK-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task

aie.device(npu2) {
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
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col2_mm2s_chan0 (%tile_2_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
