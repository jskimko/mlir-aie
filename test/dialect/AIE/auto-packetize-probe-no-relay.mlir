//===- auto-packetize-probe-no-relay.mlir -----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// D3 ablation probe (probe-no-relay, not a supported option): keep a
// packetized single-hop shim -> core leg as the bare packet leg instead of
// confining its packet segment to the shim hop with a memtile relay. Default
// off: the option left off and probe-no-relay=false print the same module. The
// probe drops the relay fifo, the link and the acquire/release retarget, and
// changes nothing else: the same leg is packetized and pinned to the same
// channels.

// RUN: aie-opt -aie-auto-packetize-control-ingress %s | FileCheck %s --check-prefix=DEF
// RUN: aie-opt -aie-auto-packetize-control-ingress="probe-no-relay=true" %s | FileCheck %s --check-prefix=BARE
// RUN: aie-opt -aie-auto-packetize-control-ingress %s > %t.def
// RUN: aie-opt -aie-auto-packetize-control-ingress="probe-no-relay=false" %s > %t.off
// RUN: diff %t.def %t.off
// RUN: aie-opt -aie-auto-packetize-control-ingress="probe-no-relay=true" %s | grep -c '{packet, prod_dma_channel = 0 : i32}' | FileCheck %s --check-prefix=ONEPKT

// DEF: aie.objectfifo @tin0{{.*}}) {prod_dma_channel = 1 : i32}
// DEF: aie.objectfifo @tin1(%{{.*}}, {%[[MEM:.*]]}, {{.*}}) {packet, prod_dma_channel = 0 : i32}
// DEF: aie.objectfifo @tin1_relay
// DEF: aie.objectfifo.link [@tin1] -> [@tin1_relay]
// DEF: aie.objectfifo.acquire @tin1_relay

// BARE: aie.objectfifo @tin0{{.*}}) {prod_dma_channel = 1 : i32}
// BARE: aie.objectfifo @tin1(%{{.*}}, {%{{.*}}}, {{.*}}) {packet, prod_dma_channel = 0 : i32}
// BARE-NOT: aie.objectfifo.link
// BARE: aie.objectfifo.acquire @tin1(Consume, 1)
// BARE-NOT: relay

// Exactly one packetized leg.
// ONEPKT: {{^}}1{{$}}
module {
  aie.device(npu2) @two_input {
    %tshim = aie.tile(0, 0)
    %tcompute = aie.tile(0, 2)

    aie.objectfifo @tin0(%tshim, {%tcompute}, 1 : i32) : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @tin1(%tshim, {%tcompute}, 1 : i32) : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @tout(%tcompute, {%tshim}, 1 : i32) : !aie.objectfifo<memref<4xi32>>

    aie.core(%tcompute) {
      %c0 = arith.constant 0 : index
      %c1 = arith.constant 1 : index
      %cn = arith.constant 4 : index
      %cmax = arith.constant 0xFFFFFE : index
      scf.for %niter = %c0 to %cmax step %c1 {
        %ein0 = aie.objectfifo.acquire @tin0(Consume, 1) : memref<4xi32>
        %ein1 = aie.objectfifo.acquire @tin1(Consume, 1) : memref<4xi32>
        %eout = aie.objectfifo.acquire @tout(Produce, 1) : memref<4xi32>
        scf.for %ii = %c0 to %cn step %c1 {
          %v0 = memref.load %ein0[%ii] : memref<4xi32>
          %v1 = memref.load %ein1[%ii] : memref<4xi32>
          %r = arith.addi %v0, %v1 : i32
          memref.store %r, %eout[%ii] : memref<4xi32>
        }
        aie.objectfifo.release @tin0(Consume, 1)
        aie.objectfifo.release @tin1(Consume, 1)
        aie.objectfifo.release @tout(Produce, 1)
      }
      aie.end
    }
  }
}
