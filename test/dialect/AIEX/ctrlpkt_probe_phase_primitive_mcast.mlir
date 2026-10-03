//===- ctrlpkt_probe_phase_primitive_mcast.mlir --------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// With words=4 the M0 probe's rounds alternate the memory tile (row 1) and the
// first core tile (row 2) in four-word packets. A source tagged mcast_pkt_id
// (a multicast group's common write) keeps it, so its round rides the group's
// multicast flow; a unicast source stays unicast. Under span multicast a member
// column (here column 1) has no common write of its own: its core-tile round
// rides column 0's multicast chain, so it gets only its memory-tile round.

// RUN: aie-opt %s -aie-ctrlpkt-probe-phase-primitive="phases=2 words=4" | FileCheck %s

// CHECK-LABEL: aie.runtime_sequence @config_1_cfg(
// CHECK-NEXT:    aiex.control_packet {address = 1048576 : ui32, data = array<i32: 21, 22, 23, 24>, opcode = 0 : i32, stream_id = 0 : i32}
// CHECK-NEXT:    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 31, 32, 33, 34>, mcast_pkt_id = 9 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
// CHECK-NEXT:  {{^ *[}]$}}

// CHECK-LABEL: aie.runtime_sequence @config_2_cfg(
// CHECK-NEXT:    aiex.control_packet {address = 1048576 : ui32, data = array<i32: 21, 22, 23, 24>, opcode = 0 : i32, stream_id = 0 : i32}
// CHECK-NEXT:    aiex.control_packet {address = 34603008 : ui32, data = array<i32: 41, 42, 43, 44>, opcode = 0 : i32, stream_id = 0 : i32}
// CHECK-NEXT:    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 31, 32, 33, 34>, mcast_pkt_id = 9 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
// CHECK-NEXT:  {{^ *[}]$}}

module {
  aie.device(npu2) {
    aie.runtime_sequence @config_1_cfg(%arg0: memref<8xi32>) {
      aiex.control_packet {address = 1048576 : ui32, data = array<i32: 21, 22, 23, 24, 25>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 2097152 : ui32, data = array<i32: 31, 32, 33, 34>, mcast_pkt_id = 9 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    }
    aie.runtime_sequence @config_2_cfg(%arg0: memref<8xi32>) {
      aiex.control_packet {address = 1048576 : ui32, data = array<i32: 21, 22, 23, 24>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 2097152 : ui32, data = array<i32: 31, 32, 33, 34>, mcast_pkt_id = 9 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 34603008 : ui32, data = array<i32: 41, 42, 43, 44>, opcode = 0 : i32, stream_id = 0 : i32}
    }
  }
}
