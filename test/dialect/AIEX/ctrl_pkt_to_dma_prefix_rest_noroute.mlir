//===- ctrl_pkt_to_dma_prefix_rest_noroute.mlir ----------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true drain-merge=false" | FileCheck %s

// drain-merge=false: these inputs have no shared write, so by default the rest
// chain would ride the prefix batch (ctrl_pkt_to_dma_drain_merge.mlir); the
// ablation keeps the drain, which this file pins.

// As ctrl_pkt_to_dma_prefix_rest_free.mlir, but the prefix flow has no pinned
// route: the tree is unknown, so the rest chain from column 2 waits for the
// prefix drain -- push and await column 0's prefix, then column 2's chain.
// (0,2): 2097152; (2,2): 69206016.

// CHECK: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task

aie.device(npu2) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_2_0 = aie.tile(2, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32, ctrl_pkt_shim_chan = 0 : i32}
  %tile_2_2 = aie.tile(2, 2) {ctrl_pkt_shim_chan = 0 : i32}
  aie.packet_flow(23) {
    aie.packet_source<%tile_0_0, DMA : 0>
    aie.packet_dest<%tile_0_2, TileControl : 0>
  } {keep_pkt_header = true, priority_route = true}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 1>, mcast_pkt_id = 23 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 69206016 : ui32, data = array<i32: 2>, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col2_mm2s_chan0 (%tile_2_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
