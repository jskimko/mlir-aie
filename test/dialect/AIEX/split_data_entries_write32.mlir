//===- split_data_entries_write32.mlir ----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Direct register writes (npu.write32 / maskwrite32 / blockwrite, the
// out-of-band delivery) are configuration ops, like control packets.
// Prefix LEAD - a write32 before the first DMA op, and its constants, join `_cfg`;
// the trailing writes and their constants form `_clr`; the entry splits.
// Prefix MIDDLE - a write32 between two DMA tasks lands in the data path: the entry
// is not cfg -> data -> clr, so it is left unsplit and the pass warns.

// RUN: aie-opt %s -split-input-file -aiex-split-data-entries -verify-diagnostics | FileCheck %s --check-prefixes=LEAD,MIDDLE

// LEAD-LABEL: aie.runtime_sequence @cfg_cfg(
// LEAD-NOT:     aiex.npu.load_pdi
// LEAD:         aiex.control_packet {address = 1 : ui32
// LEAD-NEXT:    arith.constant 0 : i32
// LEAD-NEXT:    arith.constant 1 : i32
// LEAD-NEXT:    aiex.npu.write32
// LEAD-NEXT:  {{^ *[}]$}}
// LEAD-LABEL: aie.runtime_sequence @cfg_data(
// LEAD-NOT:     aiex.npu.
// LEAD-NOT:     aiex.control_packet
// LEAD:         aiex.dma_configure_task_for @shim_alloc
// LEAD:         aiex.dma_start_task
// LEAD-NEXT:    aiex.dma_await_task
// LEAD-NEXT:    aiex.dma_free_task
// LEAD-NEXT:  {{^ *[}]$}}
// LEAD-LABEL: aie.runtime_sequence @cfg_clr(
// LEAD-NEXT:    arith.constant 4 : i32
// LEAD-NEXT:    arith.constant 0 : i32
// LEAD-NEXT:    aiex.npu.write32
// LEAD-NEXT:  {{^ *[}]$}}
module {
  aie.device(npu2) @d {
  }
  aie.device(npu2) {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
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
      %a2 = arith.constant 4 : i32
      %v2 = arith.constant 0 : i32
      aiex.npu.write32(%a2, %v2) : i32, i32
    }
  } {aiex.entry_device = {reconfig_method = "write32"}}
}

// -----

// MIDDLE:      aie.runtime_sequence @cfg(
// MIDDLE-NOT:  @cfg_cfg
// MIDDLE-NOT:  @cfg_data
// MIDDLE-NOT:  @cfg_clr
module {
  aie.device(npu2) @d {
  }
  aie.device(npu2) {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
    // expected-warning @below {{runtime sequence 'cfg' is not cfg -> data -> clr (a control_packet, load_pdi or register write inside the data path); not split}}
    aie.runtime_sequence @cfg(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @d}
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
      %a1 = arith.constant 8 : i32
      %v1 = arith.constant 1 : i32
      aiex.npu.write32(%a1, %v1) : i32, i32
      %1 = aiex.dma_configure_task_for @shim_alloc {
        aie.dma_bd(%s : memref<8xi32> offset = 0 len = 8)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%1)
      aiex.dma_await_task(%1)
      aiex.dma_free_task(%1)
      %a2 = arith.constant 4 : i32
      %v2 = arith.constant 0 : i32
      aiex.npu.write32(%a2, %v2) : i32, i32
    }
  } {aiex.entry_device = {reconfig_method = "write32"}}
}
