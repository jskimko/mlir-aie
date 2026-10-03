//===- ctrlpkt_probe_phase_primitive.mlir --------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The M0 probe replaces a `_cfg` part's control packets by `phases` rounds of
// one one-word packet per column, columns in first-seen order; round p writes
// the column's shim tile (row 0) when p is even and its memory tile (row 1)
// when odd, each packet the first write the configuration sent there, cut to
// its first word. Sequences not named `_cfg` are left unchanged. phases=0
// leaves the part without control packets; -1 (default) changes nothing.
// columns=1 gives the rounds to column 0 alone: column 1's packets are dropped.

// RUN: aie-opt %s -aie-ctrlpkt-probe-phase-primitive="phases=3" | FileCheck %s --check-prefix=P3
// RUN: aie-opt %s -aie-ctrlpkt-probe-phase-primitive="phases=0" | FileCheck %s --check-prefix=P0
// RUN: aie-opt %s -aie-ctrlpkt-probe-phase-primitive | FileCheck %s --check-prefix=OFF
// RUN: aie-opt %s -aie-ctrlpkt-probe-phase-primitive="phases=3 columns=1" | FileCheck %s --check-prefix=C1

// P3-LABEL: aie.runtime_sequence @config_1(
// P3-COUNT-6: aiex.control_packet
// P3-LABEL: aie.runtime_sequence @config_1_cfg(
// P3-NEXT:    aiex.control_packet {address = 118784 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
// P3-NEXT:    aiex.control_packet {address = 33673216 : ui32, data = array<i32: 7>, opcode = 0 : i32, stream_id = 0 : i32}
// P3-NEXT:    aiex.control_packet {address = 1048580 : ui32, data = array<i32: 4>, opcode = 0 : i32, stream_id = 0 : i32}
// P3-NEXT:    aiex.control_packet {address = 34603012 : ui32, data = array<i32: 9>, opcode = 0 : i32, stream_id = 0 : i32}
// P3-NEXT:    aiex.control_packet {address = 118784 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
// P3-NEXT:    aiex.control_packet {address = 33673216 : ui32, data = array<i32: 7>, opcode = 0 : i32, stream_id = 0 : i32}
// P3-NEXT:    arith.constant
// P3-NEXT:    aiex.npu.write32
// P3-NEXT:  {{^ *[}]$}}

// P0-LABEL: aie.runtime_sequence @config_1_cfg(
// P0-NOT:     aiex.control_packet
// P0:         aiex.npu.write32
// P0-NEXT:  {{^ *[}]$}}

// C1-LABEL: aie.runtime_sequence @config_1_cfg(
// C1-NEXT:    aiex.control_packet {address = 118784 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
// C1-NEXT:    aiex.control_packet {address = 1048580 : ui32, data = array<i32: 4>, opcode = 0 : i32, stream_id = 0 : i32}
// C1-NEXT:    aiex.control_packet {address = 118784 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
// C1-NEXT:    arith.constant
// C1-NEXT:    aiex.npu.write32
// C1-NEXT:  {{^ *[}]$}}

// OFF-LABEL: aie.runtime_sequence @config_1_cfg(
// OFF-COUNT-6: aiex.control_packet
// OFF-NEXT:    arith.constant
// OFF-NEXT:    aiex.npu.write32

module {
  aie.device(npu2) {
    aie.runtime_sequence @config_1(%arg0: memref<8xi32>) {
      aiex.control_packet {address = 118784 : ui32, data = array<i32: 1, 2, 3>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 1048580 : ui32, data = array<i32: 4, 5>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 2097152 : ui32, data = array<i32: 6>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 33673216 : ui32, data = array<i32: 7, 8>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 34603012 : ui32, data = array<i32: 9>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 35651584 : ui32, data = array<i32: 10>, opcode = 0 : i32, stream_id = 0 : i32}
    }
    aie.runtime_sequence @config_1_cfg(%arg0: memref<8xi32>) {
      aiex.control_packet {address = 118784 : ui32, data = array<i32: 1, 2, 3>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 1048580 : ui32, data = array<i32: 4, 5>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 2097152 : ui32, data = array<i32: 6>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 33673216 : ui32, data = array<i32: 7, 8>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 34603012 : ui32, data = array<i32: 9>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 35651584 : ui32, data = array<i32: 10>, opcode = 0 : i32, stream_id = 0 : i32}
      %c0 = arith.constant 0 : i32
      aiex.npu.write32(%c0, %c0) {column = 0 : i32, row = 2 : i32} : i32, i32
    }
  }
}
