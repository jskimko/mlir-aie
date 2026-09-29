//===- split_data_entries_plain.mlir ------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The plain flow (no aiex.entry_device marker): a plain --expand-load-pdis
// entry is `load_pdi @empty_0`, constants plus maskwrite32s, the data path,
// trailing maskwrites and `load_pdi @empty_1`. `_cfg` holds the preamble and
// the leading writes with their constants, `_data` the DMA ops alone, `_clr`
// the trailing writes and the trailing load_pdi.
// Prefix NOCLR - a ctrl-packet entry with no teardown (plain --load-pdi-to-ctrl-pkt)
// gains `_cfg` and `_data` and no `_clr`.

// RUN: aie-opt %s -aiex-split-data-entries | FileCheck %s
// RUN: aie-opt %s -aiex-split-data-entries | FileCheck %s --check-prefix=NOCLR

// CHECK-LABEL: aie.runtime_sequence @cfg_cfg(
// CHECK-NEXT:    aiex.npu.load_pdi {device_ref = @empty_0}
// CHECK-NEXT:    arith.constant 1 : i32
// CHECK-NEXT:    arith.constant 0 : i32
// CHECK-NEXT:    arith.constant 16 : i32
// CHECK-NEXT:    aiex.npu.maskwrite32
// CHECK-NEXT:    arith.constant 2 : i32
// CHECK-NEXT:    arith.constant 2 : i32
// CHECK-NEXT:    arith.constant 20 : i32
// CHECK-NEXT:    aiex.npu.maskwrite32
// CHECK-NEXT:  {{^ *[}]$}}
// CHECK-LABEL: aie.runtime_sequence @cfg_data(
// CHECK-NOT:     aiex.npu.
// CHECK:         aiex.dma_configure_task_for @shim_alloc
// CHECK-NOT:     aiex.npu.
// CHECK:         aiex.dma_start_task
// CHECK-NEXT:    aiex.dma_await_task
// CHECK-NEXT:    aiex.dma_free_task
// CHECK-NEXT:  {{^ *[}]$}}
// CHECK-LABEL: aie.runtime_sequence @cfg_clr(
// CHECK-NEXT:    arith.constant 2 : i32
// CHECK-NEXT:    arith.constant 0 : i32
// CHECK-NEXT:    arith.constant 20 : i32
// CHECK-NEXT:    aiex.npu.maskwrite32
// CHECK-NEXT:    aiex.npu.load_pdi {device_ref = @empty_1}
// CHECK-NEXT:  {{^ *[}]$}}

// NOCLR-LABEL: aie.device(npu2) @cp
// NOCLR-LABEL: aie.runtime_sequence @cfg_cfg(
// NOCLR-NEXT:    aiex.npu.load_pdi {device_ref = @overlay}
// NOCLR-NEXT:    aiex.control_packet {address = 1 : ui32
// NOCLR-NEXT:    aiex.control_packet {address = 2 : ui32
// NOCLR-NEXT:  {{^ *[}]$}}
// NOCLR-LABEL: aie.runtime_sequence @cfg_data(
// NOCLR-NOT:     aiex.control_packet
// NOCLR:         aiex.dma_free_task
// NOCLR-NEXT:  {{^ *[}]$}}
// NOCLR-NOT:   @cfg_clr
module {
  aie.device(npu2) @empty_0 {
  }
  aie.device(npu2) @empty_1 {
  }
  aie.device(npu2) @overlay {
  }
  aie.device(npu2) @bw {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
    aie.runtime_sequence @cfg(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @empty_0}
      %m0 = arith.constant 1 : i32
      %v0 = arith.constant 0 : i32
      %a0 = arith.constant 16 : i32
      aiex.npu.maskwrite32(%a0, %v0, %m0) : i32, i32, i32
      %m1 = arith.constant 2 : i32
      %v1 = arith.constant 2 : i32
      %a1 = arith.constant 20 : i32
      aiex.npu.maskwrite32(%a1, %v1, %m1) : i32, i32, i32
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
  aie.device(npu2) @cp {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
    aie.runtime_sequence @cfg(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @overlay}
      aiex.control_packet {address = 1 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 2 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      %0 = aiex.dma_configure_task_for @shim_alloc {
        aie.dma_bd(%s : memref<8xi32> offset = 0 len = 8)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%0)
      aiex.dma_await_task(%0)
      aiex.dma_free_task(%0)
    }
  }
}
