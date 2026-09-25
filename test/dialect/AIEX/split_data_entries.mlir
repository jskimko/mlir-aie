//===- split_data_entries.mlir ------------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// An expanded reconfiguring entry (load_pdi preamble, configuration
// control packets, data path, self-clear control packets) on the marked entry
// device gains `_cfg`, `_data` and `_clr` siblings holding those three parts
// in order, with no load_pdi; the entry itself is kept.

// RUN: aie-opt %s -aiex-split-data-entries | FileCheck %s

// CHECK-LABEL: aie.runtime_sequence @cfg(
// CHECK:         aiex.npu.load_pdi
// CHECK:         aiex.control_packet {address = 1 : ui32
// CHECK:         aiex.control_packet {address = 2 : ui32
// CHECK:         aiex.dma_start_task
// CHECK:         aiex.dma_await_task
// CHECK:         aiex.dma_free_task
// CHECK:         aiex.control_packet {address = 3 : ui32
// CHECK-LABEL: aie.runtime_sequence @cfg_cfg(
// CHECK-NOT:     aiex.npu.load_pdi
// CHECK:         aiex.control_packet {address = 1 : ui32
// CHECK-NEXT:    aiex.control_packet {address = 2 : ui32
// CHECK-NEXT:  {{^ *[}]$}}
// CHECK-LABEL: aie.runtime_sequence @cfg_data(
// CHECK-NOT:     aiex.control_packet
// CHECK-NOT:     aiex.npu.load_pdi
// CHECK:         aiex.dma_configure_task_for @shim_alloc
// CHECK:         aiex.dma_start_task
// CHECK-NEXT:    aiex.dma_await_task
// CHECK-NEXT:    aiex.dma_free_task
// CHECK-NEXT:  {{^ *[}]$}}
// CHECK-LABEL: aie.runtime_sequence @cfg_clr(
// CHECK-NEXT:    aiex.control_packet {address = 3 : ui32
// CHECK-NEXT:  {{^ *[}]$}}
module {
  aie.device(npu2) @d {
  }
  aie.device(npu2) {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
    aie.runtime_sequence @cfg(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @d}
      aiex.control_packet {address = 1 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 2 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      %0 = aiex.dma_configure_task_for @shim_alloc {
        aie.dma_bd(%s : memref<8xi32> offset = 0 len = 8)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%0)
      aiex.dma_await_task(%0)
      aiex.dma_free_task(%0)
      aiex.control_packet {address = 3 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    }
  } {aiex.entry_device = {reconfig_method = "ctrlpkt"}}
}
