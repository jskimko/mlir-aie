//===- split_data_entries_scratchpad.mlir -------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// A scratchpad-parameter design's entry opens with `npu.create_scratchpad`
// beside its load_pdi (llama's StridedCopy and Softmax). The create_scratchpad
// is part of the preamble and is always kept, in `_cfg`; the entry splits.
// Prefix MARKED - the fold's marked host device, create_scratchpad before the
// load_pdi, and the parameter write's constant hoisted above both: `_cfg`
// keeps the create_scratchpad and the constant and drops the load_pdi. As in
// llama's Softmax, the data path's buffer view (memref.subview) sits before
// the runtime-parameter write: the view floats to `_data` (its user's part)
// and the write still closes `_cfg`. `_data` holds the view, the
// update_from_scratchpad and the DMA ops; `_clr` the trailing write.
// Prefix PLAIN - no marker, create_scratchpad after the load_pdi: `_cfg`
// holds the whole preamble (load_pdi, create_scratchpad) and the leading
// writes.

// RUN: aie-opt %s -split-input-file -aiex-split-data-entries | FileCheck %s --check-prefixes=MARKED,PLAIN

// MARKED-LABEL: aie.runtime_sequence @cfg_cfg(
// MARKED-NEXT:    arith.constant 0 : i32
// MARKED-NEXT:    aiex.npu.create_scratchpad {size = 8 : ui32}
// MARKED-NEXT:    arith.constant 0 : i32
// MARKED-NEXT:    arith.constant 1 : i32
// MARKED-NEXT:    aiex.npu.write32
// MARKED-NEXT:    arith.constant 8 : i32
// MARKED-NEXT:    aiex.npu.write32
// MARKED-NEXT:  {{^ *[}]$}}
// MARKED-LABEL: aie.runtime_sequence @cfg_data(
// MARKED-NOT:     aiex.npu.create_scratchpad
// MARKED-NOT:     aiex.npu.load_pdi
// MARKED-NEXT:    memref.subview
// MARKED-NEXT:    aiex.npu.update_from_scratchpad
// MARKED:         aiex.dma_configure_task_for @shim_alloc
// MARKED:         aiex.dma_free_task
// MARKED-NEXT:  {{^ *[}]$}}
// MARKED-LABEL: aie.runtime_sequence @cfg_clr(
// MARKED-NEXT:    arith.constant 4 : i32
// MARKED-NEXT:    arith.constant 0 : i32
// MARKED-NEXT:    aiex.npu.write32
// MARKED-NEXT:  {{^ *[}]$}}
module {
  aie.device(npu2) @d {
  }
  aie.device(npu2) {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
    aie.runtime_sequence @cfg(%s: memref<16xi32>) {
      %z = arith.constant 0 : i32
      aiex.npu.create_scratchpad {size = 8 : ui32}
      aiex.npu.load_pdi {device_ref = @d}
      %a = arith.constant 0 : i32
      %v = arith.constant 1 : i32
      aiex.npu.write32(%a, %v) : i32, i32
      %sv = memref.subview %s[0] [8] [1] : memref<16xi32> to memref<8xi32, strided<[1]>>
      %p = arith.constant 8 : i32
      aiex.npu.write32(%p, %z) : i32, i32
      aiex.npu.update_from_scratchpad {state_table_idx = 0 : ui8, address = 64 : ui32}
      %0 = aiex.dma_configure_task_for @shim_alloc {
        aie.dma_bd(%sv : memref<8xi32, strided<[1]>> offset = 0 len = 8)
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

// PLAIN-LABEL: aie.runtime_sequence @cfg_cfg(
// PLAIN-NEXT:    aiex.npu.load_pdi {device_ref = @empty_0}
// PLAIN-NEXT:    aiex.npu.create_scratchpad {size = 8 : ui32}
// PLAIN-NEXT:    arith.constant 1 : i32
// PLAIN-NEXT:    arith.constant 0 : i32
// PLAIN-NEXT:    arith.constant 16 : i32
// PLAIN-NEXT:    aiex.npu.maskwrite32
// PLAIN-NEXT:  {{^ *[}]$}}
// PLAIN-LABEL: aie.runtime_sequence @cfg_data(
// PLAIN-NOT:     aiex.npu.create_scratchpad
// PLAIN-NEXT:    aiex.npu.update_from_scratchpad
// PLAIN:         aiex.dma_free_task
// PLAIN-NEXT:  {{^ *[}]$}}
// PLAIN-LABEL: aie.runtime_sequence @cfg_clr(
// PLAIN:         aiex.npu.load_pdi {device_ref = @empty_1}
// PLAIN-NEXT:  {{^ *[}]$}}
module {
  aie.device(npu2) @empty_0 {
  }
  aie.device(npu2) @empty_1 {
  }
  aie.device(npu2) @bw {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
    aie.runtime_sequence @cfg(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @empty_0}
      aiex.npu.create_scratchpad {size = 8 : ui32}
      %m0 = arith.constant 1 : i32
      %v0 = arith.constant 0 : i32
      %a0 = arith.constant 16 : i32
      aiex.npu.maskwrite32(%a0, %v0, %m0) : i32, i32, i32
      aiex.npu.update_from_scratchpad {state_table_idx = 0 : ui8, address = 64 : ui32}
      %0 = aiex.dma_configure_task_for @shim_alloc {
        aie.dma_bd(%s : memref<8xi32> offset = 0 len = 8)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%0)
      aiex.dma_await_task(%0)
      aiex.dma_free_task(%0)
      %m2 = arith.constant 2 : i32
      %v2 = arith.constant 0 : i32
      %a2 = arith.constant 20 : i32
      aiex.npu.maskwrite32(%a2, %v2, %m2) : i32, i32, i32
      aiex.npu.load_pdi {device_ref = @empty_1}
    }
  }
}
