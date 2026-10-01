//===- ctrlpkt_probe_phase_primitive_error.mlir --------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The M0 probe needs a write to each column's shim tile and memory tile in the
// `_cfg` part; a column missing one is an error, not a silent narrower probe.

// RUN: aie-opt %s -aie-ctrlpkt-probe-phase-primitive="phases=2" -verify-diagnostics

module {
  aie.device(npu2) {
    // expected-error@+1 {{probe-phase-primitive: column 1 has no write packet to its memory tile (row 1)}}
    aie.runtime_sequence @config_1_cfg(%arg0: memref<8xi32>) {
      aiex.control_packet {address = 118784 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 1048580 : ui32, data = array<i32: 4>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 33673216 : ui32, data = array<i32: 7>, opcode = 0 : i32, stream_id = 0 : i32}
    }
  }
}
