//===- split_data_entries_no_marker.mlir --------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Without the aiex.entry_device marker the pass is a no-op: no siblings.

// RUN: aie-opt %s -aiex-split-data-entries | FileCheck %s

// CHECK:      aie.runtime_sequence @cfg(
// CHECK-NOT:  @cfg_cfg
// CHECK-NOT:  @cfg_data
// CHECK-NOT:  @cfg_clr
module {
  aie.device(npu2) @d {
  }
  aie.device(npu2) {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
    aie.runtime_sequence @cfg(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @d}
      aiex.control_packet {address = 1 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      %0 = aiex.dma_configure_task_for @shim_alloc {
        aie.dma_bd(%s : memref<8xi32> offset = 0 len = 8)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%0)
      aiex.dma_await_task(%0)
      aiex.dma_free_task(%0)
      aiex.control_packet {address = 3 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    }
  }
}
