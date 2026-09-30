//===- auto-packetize-candidate-ranks.mlir ---------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The pass's candidate-ranks option picks, per shim column, a candidate of the
// column's ordered list: rank 0 is the pass's own choice, the next ranks keep
// the packetized leg and move the control trunk channel K, then repeat for the
// next-ranked leg. Leaving the option empty, or naming rank 0, prints the same
// module as the plain pass.

// RUN: aie-opt -aie-auto-packetize-control-ingress %s | FileCheck %s --check-prefix=R0
// RUN: aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=0:0" %s | FileCheck %s --check-prefix=R0
// RUN: aie-opt -aie-auto-packetize-control-ingress %s > %t.plain
// RUN: aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=0:0,1:0" %s > %t.zero
// RUN: diff %t.plain %t.zero
// RUN: aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=0:1" %s | FileCheck %s --check-prefix=R1
// RUN: aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=0:2" %s | FileCheck %s --check-prefix=R2
// RUN: aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=0:3" %s | FileCheck %s --check-prefix=R3
// RUN: not aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=0:4" %s 2>&1 | FileCheck %s --check-prefix=RANGE
// RUN: not aie-opt -aie-auto-packetize-control-ingress="candidate-ranks=zero:x" %s 2>&1 | FileCheck %s --check-prefix=BAD

// Two legs, two channels: four candidates. @a (one consumer) is ranked before
// @b (two consumers), so rank 0 packetizes @a onto K = 0, rank 1 moves K to 1,
// rank 2 packetizes @b onto K = 0 and rank 3 onto K = 1.
// R0-LABEL: aie.device(npu2) @two_legs
// R0: aie.tile(0, 0) {ctrl_pkt_shim_chan = 0 : i32}
// R0: aie.objectfifo @a{{.*}}{packet, prod_dma_channel = 0 : i32}
// R0: aie.objectfifo @b{{.*}}prod_dma_channel = 1 : i32}
// R1-LABEL: aie.device(npu2) @two_legs
// R1: aie.tile(0, 0) {ctrl_pkt_shim_chan = 1 : i32}
// R1: aie.objectfifo @a{{.*}}{packet, prod_dma_channel = 1 : i32}
// R1: aie.objectfifo @b{{.*}}prod_dma_channel = 0 : i32}
// R2-LABEL: aie.device(npu2) @two_legs
// R2: aie.tile(0, 0) {ctrl_pkt_shim_chan = 0 : i32}
// R2: aie.objectfifo @a{{.*}}prod_dma_channel = 1 : i32}
// R2: aie.objectfifo @b{{.*}}{packet, prod_dma_channel = 0 : i32}
// R3-LABEL: aie.device(npu2) @two_legs
// R3: aie.tile(0, 0) {ctrl_pkt_shim_chan = 1 : i32}
// R3: aie.objectfifo @a{{.*}}prod_dma_channel = 0 : i32}
// R3: aie.objectfifo @b{{.*}}{packet, prod_dma_channel = 1 : i32}
// RANGE: error: candidate rank 4 for column 0 is out of range: the column has 4 candidate(s)
// BAD: error: candidate-ranks entry 'zero:x' is not <column>:<rank> with a non-negative rank
module {
  aie.device(npu2) @two_legs {
    %sh = aie.tile(0, 0)
    %c2 = aie.tile(0, 2)
    %c3 = aie.tile(0, 3)
    %c4 = aie.tile(0, 4)
    aie.objectfifo @a(%sh, {%c2}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
    aie.objectfifo @b(%sh, {%c3, %c4}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
  }
}
