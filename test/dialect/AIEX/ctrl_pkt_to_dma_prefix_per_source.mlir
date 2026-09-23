//===- ctrl_pkt_to_dma_prefix_per_source.mlir ------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=PARALLEL

// Two span groups' prefixes from two source shims (group 28 from column 0,
// group 27 from column 1) in one phase: they are delivered one source at a
// time -- push and await column 0's prefix, then column 1's -- so two prefix
// packets never stream concurrently.
// (0,2): 2097152; (1,2): 35651584.

// PARALLEL: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// PARALLEL-NEXT: aiex.dma_await_task
// PARALLEL-NEXT: aiex.dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col1_mm2s_chan0
// PARALLEL-NEXT: aiex.dma_await_task

aie.device(npu2) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_1_0 = aie.tile(1, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 28 : i32, ctrl_pkt_mcast_src_col = 0 : i32, ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_mcast_group = 27 : i32, ctrl_pkt_mcast_src_col = 1 : i32, ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 1>, mcast_pkt_id = 28 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 2>, mcast_pkt_id = 27 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
