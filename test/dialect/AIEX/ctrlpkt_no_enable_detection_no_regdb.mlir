//===- ctrlpkt_no_enable_detection_no_regdb.mlir ------------------------===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// A control-packet run that targets no core tile is classified without the
// register database (a shim packet is never an enable), so the sort pass
// still works on a tool that cannot find the database. See
// ctrlpkt_enable_detection_no_regdb.mlir for the core-tile case, which fails.

// RUN: rm -rf %t && mkdir -p %t/bin %t/empty
// RUN: cp aie-opt %t/bin/aie-opt
// RUN: env MLIR_AIE_INSTALL_DIR=%t/empty %t/bin/aie-opt %s -aie-sort-control-packets-by-tile 2>&1 | FileCheck %s

// CHECK-NOT: error
// CHECK: aie.runtime_sequence @m
// CHECK: aiex.control_packet {address = 2 : ui32
// CHECK: aiex.control_packet {address = 4 : ui32

aie.device(npu2) {
  %t00 = aie.tile(0, 0)
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 4 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%t00, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
