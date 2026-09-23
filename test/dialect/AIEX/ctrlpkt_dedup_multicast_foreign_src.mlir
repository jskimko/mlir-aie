//===- ctrlpkt_dedup_multicast_foreign_src.mlir ---------------------------===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrlpkt-dedup-multicast | FileCheck %s
// A span group whose members sit in column 1 with its prefix sourced from
// column 0: prefix and residuals leave from different shims, so the prefix
// is tagged for its own drained phase although every residual comes from one
// shim. (col 1 adds 1<<25 = 33554432.)
//   row2: 35770368(100) 35770384(200) 35909684(1)
//   row3: 36818944(100) 36818960(200) 36958260(2)
// CHECK-LABEL: aie.runtime_sequence @m
// CHECK: address = 35770368 : ui32, ctrl_pkt_xcol_prefix
// CHECK: address = 35770384 : ui32, ctrl_pkt_xcol_prefix
aie.device(npu2) {
  %t12 = aie.tile(1, 2) {ctrl_pkt_mcast_group = 5 : i32, ctrl_pkt_mcast_src_col = 0 : i32}
  %t13 = aie.tile(1, 3) {ctrl_pkt_mcast_group = 5 : i32, ctrl_pkt_mcast_src_col = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 35770368 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35770384 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35909684 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36818944 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36818960 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36958260 : ui32, data = array<i32: 2>, opcode = 0 : i32, stream_id = 0 : i32}
  }
} {has_ctrl_pkt_overlay = true}
