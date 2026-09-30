//===- reconfig_autopacketize_no_candidate.mlir ----------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// The design of reconfig_autopacketize_rule_overflow.mlir with six more user
// packet flows from shim DMA channel 1 (ids 3, 12, 5, 10, 6, 9: no two of them
// can share a rule next to @in0's id 0). K = 0 overflows the memtile South
// port fed by shim DMA 0 (5 rules) as before, and K = 1 now overflows the
// shim's own DMA 1 slave port (2 control/trunk rules + 3 needed for the user
// ids). No candidate of column 0 fits, so the build fails and the error names
// the column, each candidate tried and the port it overflowed at.

// RUN: rm -rf %t && mkdir -p %t
// RUN: cd %t && not aiecc --get-full-elf --reconfig-method=ctrlpkt --tmpdir=%t %s 2>&1 | FileCheck %s

// CHECK: error: no auto-packetization choice for column 0 fits the switchbox rule budget; candidates tried:
// CHECK: note: trunk channel 0 overflows at {{.*}}: tile (0, 1) South:4 (4 + 1 > 4)
// CHECK: note: trunk channel 1 overflows at {{.*}}: tile (0, 0) DMA:1 (2 + 3 > 4)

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
    aie.packet_flow(3) { aie.packet_source<%shim, DMA : 1> aie.packet_dest<%comp, DMA : 1> }
    aie.packet_flow(12) { aie.packet_source<%shim, DMA : 1> aie.packet_dest<%comp, DMA : 1> }
    aie.packet_flow(5) { aie.packet_source<%shim, DMA : 1> aie.packet_dest<%comp, DMA : 1> }
    aie.packet_flow(10) { aie.packet_source<%shim, DMA : 1> aie.packet_dest<%comp, DMA : 1> }
    aie.packet_flow(6) { aie.packet_source<%shim, DMA : 1> aie.packet_dest<%comp, DMA : 1> }
    aie.packet_flow(9) { aie.packet_source<%shim, DMA : 1> aie.packet_dest<%comp, DMA : 1> }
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
