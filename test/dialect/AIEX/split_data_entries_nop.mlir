//===- split_data_entries_nop.mlir --------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Every run of the pass on a module with a host device adds exactly one
// `aie.runtime_sequence @nop()` with an empty body (the empty-dispatch floor),
// on the marked host (MARK) and on the plain flow's host (PLAIN) alike; an
// entry left unsplit does not change that.

// RUN: aie-opt %s -split-input-file -aiex-split-data-entries -verify-diagnostics | FileCheck %s

// CHECK-LABEL: aie.device(npu2) @mark
// CHECK:         aie.runtime_sequence @nop() {
// CHECK-NEXT:    }
// CHECK-LABEL: aie.device(npu2) @plain
// CHECK:         aie.runtime_sequence @nop() {
// CHECK-NEXT:    }
// CHECK-LABEL: aie.device(npu2) @unsplit
// CHECK:         aie.runtime_sequence @nop() {
// CHECK-NEXT:    }

// Prefix COUNT - one @nop per host, three hosts in all.
// RUN: aie-opt %s -split-input-file -aiex-split-data-entries -verify-diagnostics | FileCheck %s --check-prefix=COUNT
// COUNT-COUNT-3: aie.runtime_sequence @nop()
// COUNT-NOT:     aie.runtime_sequence @nop()
module {
  aie.device(npu2) @d {
  }
  aie.device(npu2) @mark {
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
    aie.runtime_sequence @cfg2(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @d}
      aiex.control_packet {address = 1 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      %0 = aiex.dma_configure_task_for @shim_alloc {
        aie.dma_bd(%s : memref<8xi32> offset = 0 len = 8)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%0)
      aiex.dma_await_task(%0)
      aiex.dma_free_task(%0)
    }
  } {aiex.entry_device = {reconfig_method = "ctrlpkt"}}
}

// -----

module {
  aie.device(npu2) @d {
  }
  aie.device(npu2) @plain {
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
    }
  }
}

// -----

module {
  aie.device(npu2) @d {
  }
  aie.device(npu2) @unsplit {
    %t = aie.tile(0, 0)
    aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)
    // expected-warning @below {{runtime sequence 'cfg' is not cfg -> data -> clr (no leading configuration run); not split}}
    aie.runtime_sequence @cfg(%s: memref<8xi32>) {
      aiex.npu.load_pdi {device_ref = @d}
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
