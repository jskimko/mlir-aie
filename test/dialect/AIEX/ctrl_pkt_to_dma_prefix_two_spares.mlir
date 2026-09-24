//===- ctrl_pkt_to_dma_prefix_two_spares.mlir ------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: not aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" 2>&1 | FileCheck %s

// Two prefixes on different spares (23 and 22) both sourced at column 0: a
// source column carries one group's prefix, so the pass fails naming the
// column and both spares.
// (0,2): 2097152; (1,2): 35651584.

// CHECK: error: control-packet prefix source column 0 carries more than one multicast spare (23 and 22)

aie.device(npu2) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32, ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_mcast_group = 22 : i32, ctrl_pkt_mcast_src_col = 0 : i32, ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 1>, mcast_pkt_id = 23 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 2>, mcast_pkt_id = 22 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
