//===- auto-packetize-probe-most-fanout.mlir --------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// D2 ablation probe (probe-most-fanout, not a supported option): packetize the
// shim-ingress leg with the MOST consumers instead of the fewest. Default off:
// the pass with the option left off and with probe-most-fanout=false print the
// same module. The probe changes which leg is the packetized trunk (its packet
// attribute, the pinned channels, the synthesized relay) and nothing else.

// RUN: aie-opt -aie-auto-packetize-control-ingress -split-input-file %s | FileCheck %s --check-prefix=DEF
// RUN: aie-opt -aie-auto-packetize-control-ingress="probe-most-fanout=false" -split-input-file %s | FileCheck %s --check-prefix=DEF
// RUN: aie-opt -aie-auto-packetize-control-ingress="probe-most-fanout=true" -split-input-file %s | FileCheck %s --check-prefix=MOST
// RUN: aie-opt -aie-auto-packetize-control-ingress -split-input-file %s > %t.def
// RUN: aie-opt -aie-auto-packetize-control-ingress="probe-most-fanout=false" -split-input-file %s > %t.off
// RUN: diff %t.def %t.off

// Case 1, fan-out: @m0 has two consumer tiles, @m1 one. The default packetizes
// the fewest, @m1; the probe packetizes the most, @m0, whose relay fans out to
// both cores.
// DEF-LABEL: aie.device(npu2) @fanout
// DEF: aie.objectfifo @m0{{.*}}) {prod_dma_channel = 1 : i32}
// DEF: aie.objectfifo @m1{{.*}}{packet, prod_dma_channel = 0 : i32}
// DEF: aie.objectfifo @m1_relay
// MOST-LABEL: aie.device(npu2) @fanout
// MOST: aie.objectfifo @m0{{.*}}{packet, prod_dma_channel = 0 : i32}
// MOST: aie.objectfifo @m0_relay
// MOST: aie.objectfifo @m1{{.*}}) {prod_dma_channel = 1 : i32}
module {
  aie.device(npu2) @fanout {
    %sh = aie.tile(0, 0)
    %a = aie.tile(0, 2)
    %b = aie.tile(0, 3)
    %c = aie.tile(0, 4)
    aie.objectfifo @m0(%sh, {%a, %b}, 2 : i32) : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @m1(%sh, {%c}, 2 : i32) : !aie.objectfifo<memref<256xi32>>
  }
}

// -----

// Case 2, equal fan-out, unequal traffic: @t0 is small, @t1 large. The default
// takes the smaller traffic, @t0; the probe takes the larger, @t1.
// DEF-LABEL: aie.device(npu2) @traffic
// DEF: aie.objectfifo @t0{{.*}}{packet, prod_dma_channel = 0 : i32}
// DEF: aie.objectfifo @t1{{.*}}) {prod_dma_channel = 1 : i32}
// MOST-LABEL: aie.device(npu2) @traffic
// MOST: aie.objectfifo @t0{{.*}}) {prod_dma_channel = 1 : i32}
// MOST: aie.objectfifo @t1{{.*}}{packet, prod_dma_channel = 0 : i32}
module {
  aie.device(npu2) @traffic {
    %sh = aie.tile(0, 0)
    %a = aie.tile(0, 2)
    %b = aie.tile(0, 3)
    aie.objectfifo @t0(%sh, {%a}, 2 : i32) : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @t1(%sh, {%b}, 2 : i32) : !aie.objectfifo<memref<256xi32>>
  }
}

// -----

// Case 3, full tie (the matmul's A/B at two columns): the default keeps the
// trailing symbol name, @e1; the probe flips to the other leg, @e0.
// DEF-LABEL: aie.device(npu2) @tie
// DEF: aie.objectfifo @e0{{.*}}) {prod_dma_channel = 1 : i32}
// DEF: aie.objectfifo @e1{{.*}}{packet, prod_dma_channel = 0 : i32}
// MOST-LABEL: aie.device(npu2) @tie
// MOST: aie.objectfifo @e0{{.*}}{packet, prod_dma_channel = 0 : i32}
// MOST: aie.objectfifo @e1{{.*}}) {prod_dma_channel = 1 : i32}
module {
  aie.device(npu2) @tie {
    %sh = aie.tile(0, 0)
    %a = aie.tile(0, 2)
    %b = aie.tile(0, 3)
    aie.objectfifo @e0(%sh, {%a}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
    aie.objectfifo @e1(%sh, {%b}, 2 : i32) : !aie.objectfifo<memref<8xi32>>
  }
}
