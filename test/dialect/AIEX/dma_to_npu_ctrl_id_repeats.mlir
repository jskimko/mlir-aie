//===- dma_to_npu_ctrl_id_repeats.mlir --------------------------------===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt --aie-dma-to-npu="ctrl-id-repeats=2" %s | FileCheck %s
// RUN: aie-opt --aie-dma-to-npu %s | FileCheck %s --check-prefix=DEFAULT

// M0 probe (ctrl-id-repeats): a token-issuing push's controller-id
// maskwrite32 (address, data, mask) emitted `ctrl-id-repeats` EXTRA times --
// here 2 extra, so 3 total. Each repetition creates FRESH `arith.constant`s
// (no CSE across the loop), so the maskwrites are matched with `{{%.*}}`
// operands, and each repetition's constants (the register offset, the
// controller id shifted into the field, and the field mask 0x1F00 = 7936) are
// checked by value with CHECK-DAG -- not as literally identical lines, since
// each repetition's SSA names differ (review r2-exec M8).
// CHECK-DAG: arith.constant 119304 : i32
// CHECK-DAG: arith.constant 3840 : i32
// CHECK-DAG: arith.constant 7936 : i32
// CHECK: aiex.npu.maskwrite32(%{{.*}}, %{{.*}}, %{{.*}}) : i32, i32, i32
// CHECK-DAG: arith.constant 119304 : i32
// CHECK-DAG: arith.constant 3840 : i32
// CHECK-DAG: arith.constant 7936 : i32
// CHECK: aiex.npu.maskwrite32(%{{.*}}, %{{.*}}, %{{.*}}) : i32, i32, i32
// CHECK-DAG: arith.constant 119304 : i32
// CHECK-DAG: arith.constant 3840 : i32
// CHECK-DAG: arith.constant 7936 : i32
// CHECK: aiex.npu.maskwrite32(%{{.*}}, %{{.*}}, %{{.*}}) : i32, i32, i32
// CHECK-NOT: aiex.npu.maskwrite32
// CHECK: aiex.npu.write32

// No option: the default single maskwrite32 (ctrl-id-repeats defaults to 0, so
// the default pipeline is byte-identical to before this probe existed).
// DEFAULT-COUNT-1: aiex.npu.maskwrite32
// DEFAULT-NOT: aiex.npu.maskwrite32
// DEFAULT: aiex.npu.write32

module {
  aie.device(npu1) {
    aie.runtime_sequence @m() {
      %rc0 = arith.constant 0 : i32
      %bd0 = arith.constant 3 : i32
      aiex.npu.push_queue (0, 0, S2MM:1) bd_id %bd0 repeat %rc0 {issue_token = true} : i32, i32
    }
  }
}
