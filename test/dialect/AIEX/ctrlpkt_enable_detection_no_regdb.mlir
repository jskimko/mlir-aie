//===- ctrlpkt_enable_detection_no_regdb.mlir ---------------------------===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Core-enable detection reads Core_Control's offset from the AIE register
// database. Without the database the passes must stop with an error naming the
// searched locations, not silently classify every packet as "not an enable"
// (which would change the sort, the config/enable split and enable-last).
//
// The tool is copied to a directory whose ../lib/regdb does not exist and
// MLIR_AIE_INSTALL_DIR points at an empty directory, so neither lookup location
// has the database.

// RUN: rm -rf %t && mkdir -p %t/bin %t/empty
// RUN: cp aie-opt %t/bin/aie-opt
// RUN: env MLIR_AIE_INSTALL_DIR=%t/empty not %t/bin/aie-opt %s -aie-sort-control-packets-by-tile 2>&1 | FileCheck %s --check-prefix=SORT
// RUN: env MLIR_AIE_INSTALL_DIR=%t/empty not %t/bin/aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" 2>&1 | FileCheck %s --check-prefix=DMA
// With the database (the tool's own tree), the same input is accepted.
// RUN: aie-opt %s -aie-sort-control-packets-by-tile -o /dev/null

// SORT: error: cannot classify control packets as core enables: the AIE register database
// SORT-SAME: searched $MLIR_AIE_INSTALL_DIR/lib/regdb and <directory of the running executable>/../lib/regdb
// DMA: error: cannot classify control packets as core enables: the AIE register database
// DMA-SAME: searched $MLIR_AIE_INSTALL_DIR/lib/regdb

aie.device(npu2) {
  %t00 = aie.tile(0, 0)
  %t02 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    // col0/row2 Core_Control (0x32000) = 2097152 + 204800 = 2301952, enable.
    aiex.control_packet {address = 2301952 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%t00, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
