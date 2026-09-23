//===- ctrl_pkt_to_dma_span_src_col.mlir -----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=false" | FileCheck %s --check-prefix=SERIAL
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=PARALLEL

// A span group sourced from column 1 whose representative (the lowest
// member, (0,2)) sits in column 0: the common prefix (mcast_pkt_id = 28,
// tagged ctrl_pkt_xcol_prefix) leaves from the SOURCE column's shim, each
// member's residual from its own column's shim.
// (0,2): offsets 0x0/0x4 -> 2097152/2097156; (1,2): 1<<25 | 2<<20 -> 35651584.

// SERIAL-LABEL: aie.runtime_sequence @m
// SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 0][1, 1, 1, 6]{{.*}}metadata = @ctrlpkt_col1_mm2s_chan0
// SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 6][1, 1, 1, 3]{{.*}}metadata = @ctrlpkt_col0_mm2s_chan0
// SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 9][1, 1, 1, 3]{{.*}}metadata = @ctrlpkt_col1_mm2s_chan0

// PARALLEL: aie.bd_chain @[[P:ctrlpkt_bd_chain_[0-9]+]](
// PARALLEL-NEXT: offset = 0 len = 6
// PARALLEL: dma_start_bd_chain_for @[[P]](%arg0) : (memref<?xi32>) for  @ctrlpkt_col1_mm2s_chan0
// PARALLEL-NEXT: aiex.dma_await_task

aie.device(npu2) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_1_0 = aie.tile(1, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 28 : i32, ctrl_pkt_mcast_src_col = 1 : i32, ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_mcast_group = 28 : i32, ctrl_pkt_mcast_src_col = 1 : i32, ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 1>, mcast_pkt_id = 28 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2097156 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 2>, mcast_pkt_id = 28 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 3>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 4>, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
