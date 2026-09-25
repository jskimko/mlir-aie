//===- split_data_entries_write32.mlir ----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// A direct register write (npu.write32) between the configuration control
// packets and the first DMA op would land in the data path: the entry is not
// cfg -> data -> clr, so it is left unsplit and the pass warns, naming it.

// RUN: aie-opt %s -aiex-split-data-entries -verify-diagnostics | FileCheck %s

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
    // expected-warning @below {{runtime sequence 'cfg' is not cfg -> data -> clr (a control_packet, load_pdi or register write inside the data path); not split}}
    aie.runtime_sequence @cfg(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @d}
      aiex.control_packet {address = 1 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      %a = arith.constant 0 : i32
      %v = arith.constant 1 : i32
      aiex.npu.write32(%a, %v) : i32, i32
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
