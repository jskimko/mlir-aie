//===- ctrlpkt_dedup_core_gated.mlir --------------------------------------===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrlpkt-dedup-multicast --split-input-file --verify-diagnostics | FileCheck %s

// The dedup collapses a multicast group's enable phase the same way it collapses
// the config phase (ctrlpkt_dedup_multicast.mlir's case 1, copied here with an
// added Core_Control enable, data = 1, for each member: address 2301952 for
// (0,2) and 3350528 for (0,3), col<<25 | row<<20 | 0x32000). ctrl_pkt_core_gated
// does not participate in the prefix comparison (a Write snapshot is opcode +
// local offset + data only), so both enables still fold into one merged packet;
// what differs between the two cases below is whether that survivor keeps the
// merge-enable proof, per AIECtrlPacketDedupMulticast.cpp's prefix loop: the
// merged packet enables every member, so it keeps the mark only if every
// member's copy had it.

// -----

// dedup_all_proved: both members' enables carry ctrl_pkt_core_gated, so the
// surviving merged enable keeps it (and mcast_pkt_id).
// CHECK-LABEL: aie.runtime_sequence @dedup_all_proved
// CHECK-NEXT: aiex.control_packet {address = 2215936 : ui32, data = array<i32: 100>, mcast_pkt_id = 5 : ui32
// CHECK-NEXT: aiex.control_packet {address = 2215952 : ui32, data = array<i32: 200>, mcast_pkt_id = 5 : ui32
// CHECK-NEXT: aiex.control_packet {address = 2355252 : ui32, data = array<i32: 1>, opcode
// CHECK-NEXT: aiex.control_packet {address = 3403828 : ui32, data = array<i32: 2>, opcode
// CHECK-NOT: address = 3264512
// CHECK-NOT: address = 3264528
// The attribute may print either side of `data` (MLIR keeps an op's attribute
// dictionary sorted by name), so match it loosely on both sides.
// CHECK: aiex.control_packet {address = 2301952 : ui32, {{.*}}ctrl_pkt_core_gated{{.*}}mcast_pkt_id = 5 : ui32
// CHECK-NOT: address = 3350528
aie.device(npu2) {
  %t02 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 5 : i32}
  %t03 = aie.tile(0, 3) {ctrl_pkt_mcast_group = 5 : i32}
  aie.runtime_sequence @dedup_all_proved() {
    aiex.control_packet {address = 2215936 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2215952 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2355252 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3264512 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3264528 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3403828 : ui32, data = array<i32: 2>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3350528 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
  }
} {has_ctrl_pkt_overlay = true}

// -----

// dedup_one_member_unproved (Review Focus 2): only the representative's (0,2)
// enable carries ctrl_pkt_core_gated -- (0,3)'s does not -- so the surviving
// merged enable must not carry it either: an exact, contiguous match with no
// attribute between `address` and `data`.
// CHECK-LABEL: aie.runtime_sequence @dedup_one_member_unproved
// CHECK-NEXT: aiex.control_packet {address = 2215936 : ui32, data = array<i32: 100>, mcast_pkt_id = 5 : ui32
// CHECK-NEXT: aiex.control_packet {address = 2215952 : ui32, data = array<i32: 200>, mcast_pkt_id = 5 : ui32
// CHECK-NEXT: aiex.control_packet {address = 2355252 : ui32, data = array<i32: 1>, opcode
// CHECK-NEXT: aiex.control_packet {address = 3403828 : ui32, data = array<i32: 2>, opcode
// CHECK-NOT: address = 3264512
// CHECK-NOT: address = 3264528
// CHECK: aiex.control_packet {address = 2301952 : ui32, data = array<i32: 1>, mcast_pkt_id = 5 : ui32
// CHECK-NOT: address = 3350528
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) {
  %t02 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 5 : i32}
  %t03 = aie.tile(0, 3) {ctrl_pkt_mcast_group = 5 : i32}
  aie.runtime_sequence @dedup_one_member_unproved() {
    aiex.control_packet {address = 2215936 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2215952 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2355252 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3264512 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3264528 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3403828 : ui32, data = array<i32: 2>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3350528 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
  }
} {has_ctrl_pkt_overlay = true}
