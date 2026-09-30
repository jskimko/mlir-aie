//===- auto-packetize-candidate-ranks-k-only.mlir --------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// A column with a single shim ingress leg is not saturated: no leg is
// packetized, so its candidates differ in the control trunk channel K alone
// (two of them on npu2). Columns are ranked independently: rank 1 of column 1
// moves only column 1's trunk.

// RUN: aie-opt -aie-auto-packetize-control-ingress %s | FileCheck %s --check-prefix=R0
// RUN: aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=1:1" %s | FileCheck %s --check-prefix=R1
// RUN: not aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=1:2" %s 2>&1 | FileCheck %s --check-prefix=RANGE

// R0: aie.tile(0, 0) {ctrl_pkt_shim_chan = 0 : i32}
// R0: aie.tile(1, 0) {ctrl_pkt_shim_chan = 0 : i32}
// R0: aie.objectfifo @y{{.*}}{prod_dma_channel = 1 : i32}
// R0: aie.objectfifo @z{{.*}}{prod_dma_channel = 1 : i32}
// R1: aie.tile(0, 0) {ctrl_pkt_shim_chan = 0 : i32}
// R1: aie.tile(1, 0) {ctrl_pkt_shim_chan = 1 : i32}
// R1: aie.objectfifo @y{{.*}}{prod_dma_channel = 1 : i32}
// R1: aie.objectfifo @z{{.*}}{prod_dma_channel = 0 : i32}
// RANGE: error: candidate rank 2 for column 1 is out of range: the column has 2 candidate(s)
module {
  aie.device(npu2) @cols {
    %s0 = aie.tile(0, 0)
    %s1 = aie.tile(1, 0)
    %c0 = aie.tile(0, 2)
    %c1 = aie.tile(1, 2)
    aie.objectfifo @y(%s0, {%c0}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
    aie.objectfifo @z(%s1, {%c1}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
  }
}
