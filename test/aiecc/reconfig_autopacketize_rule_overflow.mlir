//===- reconfig_autopacketize_rule_overflow.mlir ---------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// Adversarial case for the control trunk channel K. Two packet-switched shim
// ingress legs (@in0, @in1) and four user packet flows from shim DMA channel 0
// share column 0. The pass's own choice is K = 0 (the lowest channel free of
// manual shim_mux routing), which puts the control packets, @in0 and the four
// user flows' ids on the memtile South input fed by shim DMA 0; the four user
// ids (2, 4, 8, 16) cannot merge into one rule next to @in0's id 0, so that
// port needs 5 rules and the router stops at the 4-slot limit. K = 1 fits
// (@in0 on DMA 1 beside the control packets, @in1 and the user flows on
// DMA 0, where the ids 2, 4, 8, 16 merge into one rule beside @in1's id 1).
//
// aiecc routes the pass's choice, sees the router's rule overflow at that
// memtile port, and retries the column with its next candidate, K = 1: the
// build succeeds and a remark names the choice and the rejected default. The
// last two RUN lines pin K = 1 by hand on the pass's own output and compile it
// without the pass: the retried build's control packets are byte-identical.
// With auto-packetization off there is no retry (the pass's choice is not
// made either, so the flows stay as written) and the router's own error stands.

// RUN: rm -rf %t && mkdir -p %t/def %t/pin %t/ap
// RUN: cd %t/def && aiecc --get-full-elf --reconfig-method=ctrlpkt --tmpdir=%t/def %s 2>&1 | FileCheck %s --check-prefix=DEF
// RUN: aie-opt --aie-auto-packetize-control-ingress %s | sed -e 's/ctrl_pkt_shim_chan = 0/ctrl_pkt_shim_chan = 1/' -e '/@in0(/s/prod_dma_channel = 0/prod_dma_channel = 1/' -e '/@in1(/s/prod_dma_channel = 1/prod_dma_channel = 0/' > %t/pinned.mlir
// RUN: cd %t/pin && aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-auto-packetize=false --tmpdir=%t/pin %t/pinned.mlir
// RUN: cmp %t/def/full_elf_main_sequence.ctrlpkt.bin %t/pin/full_elf_main_sequence.ctrlpkt.bin
// RUN: not aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-auto-packetize=false --tmpdir=%t/ap %s 2>&1 | FileCheck %s --check-prefix=OFF

// DEF: remark: auto-packetize column 0: chose trunk channel 1; the default choice was rejected by the router: slave port packet rules exceed the switchbox slot limit at {{.*}}: tile (0, 1) South:4 (4 + 1 > 4)
// DEF-NOT: error:
// OFF: error: 'aie.packet_rules' op slave port packet rules exceed the 4-slot limit (4 + 1).

module {
  aie.device(npu2_1col) {
    %shim = aie.tile(0, 0)
    %comp = aie.tile(0, 2)
    aie.objectfifo @in0 (%shim, {%comp}, 1 : i32) {packet} : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @in1 (%shim, {%comp}, 1 : i32) {packet} : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @out (%comp, {%shim}, 1 : i32) : !aie.objectfifo<memref<4xi32>>
    aie.core(%comp) {
      %c0 = arith.constant 0 : index
      %c1 = arith.constant 1 : index
      scf.for %it = %c0 to %c1 step %c1 {
        %e0 = aie.objectfifo.acquire @in0 (Consume, 1) : memref<4xi32>
        %e1 = aie.objectfifo.acquire @in1 (Consume, 1) : memref<4xi32>
        %eo = aie.objectfifo.acquire @out (Produce, 1) : memref<4xi32>
        aie.objectfifo.release @in0 (Consume, 1)
        aie.objectfifo.release @in1 (Consume, 1)
        aie.objectfifo.release @out (Produce, 1)
      }
      aie.end
    }
    aie.packet_flow(2) { aie.packet_source<%shim, DMA : 0> aie.packet_dest<%comp, DMA : 1> }
    aie.packet_flow(4) { aie.packet_source<%shim, DMA : 0> aie.packet_dest<%comp, DMA : 1> }
    aie.packet_flow(8) { aie.packet_source<%shim, DMA : 0> aie.packet_dest<%comp, DMA : 1> }
    aie.packet_flow(16) { aie.packet_source<%shim, DMA : 0> aie.packet_dest<%comp, DMA : 1> }
    aie.runtime_sequence @sequence(%a0 : memref<4xi32>, %a1 : memref<4xi32>, %argout : memref<4xi32>) {
      %t_in0 = aiex.dma_configure_task_for @in0 {
        aie.dma_bd(%a0 : memref<4xi32> offset = 0 len = 4)
        aie.end
      }
      %t_in1 = aiex.dma_configure_task_for @in1 {
        aie.dma_bd(%a1 : memref<4xi32> offset = 0 len = 4)
        aie.end
      }
      %t_out = aiex.dma_configure_task_for @out {
        aie.dma_bd(%argout : memref<4xi32> offset = 0 len = 4)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%t_in0)
      aiex.dma_start_task(%t_in1)
      aiex.dma_start_task(%t_out)
      aiex.dma_await_task(%t_out)
      aiex.dma_free_task(%t_in0)
      aiex.dma_free_task(%t_in1)
      aiex.dma_free_task(%t_out)
    }
  }
}
