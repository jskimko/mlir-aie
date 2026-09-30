//===- auto-packetize-candidate-ranks-configs.mlir -------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Two configs share column 0: @cfg_a has two circuit legs (the pass picks one
// to packetize), @cfg_b already has a packet leg (its trunk; nothing to pick).
// The leg axis comes from @cfg_a alone, so the column has 2 legs x 2 channels =
// 4 candidates, no duplicates: rank 4 is out of range, and rank 3 is @cfg_a's
// second-ranked leg on K = 1 with @cfg_b's trunk on K = 1 too.

// RUN: aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=0:3" %s | FileCheck %s
// RUN: not aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=0:4" %s 2>&1 | FileCheck %s --check-prefix=RANGE

// CHECK-LABEL: aie.device(npu2) @cfg_a
// CHECK: aie.tile(0, 0) {ctrl_pkt_shim_chan = 1 : i32}
// CHECK: aie.objectfifo @a{{.*}}prod_dma_channel = 0 : i32}
// CHECK: aie.objectfifo @b{{.*}}{packet, prod_dma_channel = 1 : i32}
// CHECK-LABEL: aie.device(npu2) @cfg_b
// CHECK: aie.tile(0, 0) {ctrl_pkt_shim_chan = 1 : i32}
// CHECK: aie.objectfifo @p{{.*}}{packet, prod_dma_channel = 1 : i32}
// RANGE: error: candidate rank 4 for column 0 is out of range: the column has 4 candidate(s)
module {
  aie.device(npu2) @cfg_a {
    %sh = aie.tile(0, 0)
    %c2 = aie.tile(0, 2)
    %c3 = aie.tile(0, 3)
    %c4 = aie.tile(0, 4)
    aie.objectfifo @a(%sh, {%c2}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
    aie.objectfifo @b(%sh, {%c3, %c4}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
  }
  aie.device(npu2) @cfg_b {
    %sh = aie.tile(0, 0)
    %c2 = aie.tile(0, 2)
    %c3 = aie.tile(0, 3)
    aie.objectfifo @p(%sh, {%c2}, 2 : i32) {packet} : !aie.objectfifo<memref<8xi32>>
    aie.objectfifo @q(%sh, {%c3}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
  }
}
