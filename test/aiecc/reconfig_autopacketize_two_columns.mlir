//===- reconfig_autopacketize_two_columns.mlir ------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// The adversarial column of reconfig_autopacketize_rule_overflow.mlir in
// column 0 and a variant in column 1 (six user ids, 3, 12, 5, 10, 6, 9, that
// overflow the same kind of port) of one npu2 device. The router tags every overflowing
// port of a failing route, so the first route names both columns, both move to
// their next candidate (trunk channel 1) in ONE retry, and the second route
// fits: two routes of the module in all (--verbose counts them), one of them
// rejected.

// RUN: rm -rf %t && mkdir -p %t
// RUN: cd %t && aiecc --verbose --get-full-elf --reconfig-method=ctrlpkt --tmpdir=%t %s 2>&1 | FileCheck %s

// CHECK: aiecc: auto-packetize: candidate set does not route; rejected routes so far 1
// CHECK: aiecc: auto-packetize: candidate set routes; rejected routes so far 1
// CHECK-DAG: remark: auto-packetize column 0: chose trunk channel 1;
// CHECK-DAG: remark: auto-packetize column 1: chose trunk channel 1;
// CHECK: aiecc: routing: 2 route invocation(s) of the module
// CHECK-NOT: error:

module {
  aie.device(npu2) {
    %shim0 = aie.tile(0, 0)
    %comp0 = aie.tile(0, 2)
    aie.objectfifo @in0_0 (%shim0, {%comp0}, 1 : i32) {packet} : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @in1_0 (%shim0, {%comp0}, 1 : i32) {packet} : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @out_0 (%comp0, {%shim0}, 1 : i32) : !aie.objectfifo<memref<4xi32>>
    aie.core(%comp0) {
      %c0 = arith.constant 0 : index
      %c1 = arith.constant 1 : index
      scf.for %it = %c0 to %c1 step %c1 {
        %e0 = aie.objectfifo.acquire @in0_0 (Consume, 1) : memref<4xi32>
        %e1 = aie.objectfifo.acquire @in1_0 (Consume, 1) : memref<4xi32>
        %eo = aie.objectfifo.acquire @out_0 (Produce, 1) : memref<4xi32>
        aie.objectfifo.release @in0_0 (Consume, 1)
        aie.objectfifo.release @in1_0 (Consume, 1)
        aie.objectfifo.release @out_0 (Produce, 1)
      }
      aie.end
    }
    aie.packet_flow(2) { aie.packet_source<%shim0, DMA : 0> aie.packet_dest<%comp0, DMA : 1> }
    aie.packet_flow(4) { aie.packet_source<%shim0, DMA : 0> aie.packet_dest<%comp0, DMA : 1> }
    aie.packet_flow(8) { aie.packet_source<%shim0, DMA : 0> aie.packet_dest<%comp0, DMA : 1> }
    aie.packet_flow(16) { aie.packet_source<%shim0, DMA : 0> aie.packet_dest<%comp0, DMA : 1> }
    %shim1 = aie.tile(1, 0)
    %comp1 = aie.tile(1, 2)
    aie.objectfifo @in0_1 (%shim1, {%comp1}, 1 : i32) {packet} : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @in1_1 (%shim1, {%comp1}, 1 : i32) {packet} : !aie.objectfifo<memref<4xi32>>
    aie.objectfifo @out_1 (%comp1, {%shim1}, 1 : i32) : !aie.objectfifo<memref<4xi32>>
    aie.core(%comp1) {
      %c0 = arith.constant 0 : index
      %c1 = arith.constant 1 : index
      scf.for %it = %c0 to %c1 step %c1 {
        %e0 = aie.objectfifo.acquire @in0_1 (Consume, 1) : memref<4xi32>
        %e1 = aie.objectfifo.acquire @in1_1 (Consume, 1) : memref<4xi32>
        %eo = aie.objectfifo.acquire @out_1 (Produce, 1) : memref<4xi32>
        aie.objectfifo.release @in0_1 (Consume, 1)
        aie.objectfifo.release @in1_1 (Consume, 1)
        aie.objectfifo.release @out_1 (Produce, 1)
      }
      aie.end
    }
    aie.packet_flow(3) { aie.packet_source<%shim1, DMA : 0> aie.packet_dest<%comp1, DMA : 1> }
    aie.packet_flow(12) { aie.packet_source<%shim1, DMA : 0> aie.packet_dest<%comp1, DMA : 1> }
    aie.packet_flow(5) { aie.packet_source<%shim1, DMA : 0> aie.packet_dest<%comp1, DMA : 1> }
    aie.packet_flow(10) { aie.packet_source<%shim1, DMA : 0> aie.packet_dest<%comp1, DMA : 1> }
    aie.packet_flow(6) { aie.packet_source<%shim1, DMA : 0> aie.packet_dest<%comp1, DMA : 1> }
    aie.packet_flow(9) { aie.packet_source<%shim1, DMA : 0> aie.packet_dest<%comp1, DMA : 1> }
    aie.runtime_sequence @sequence(%a0 : memref<4xi32>, %a1 : memref<4xi32>, %o0 : memref<4xi32>, %b0 : memref<4xi32>, %b1 : memref<4xi32>, %o1 : memref<4xi32>) {
      %t_in0_0 = aiex.dma_configure_task_for @in0_0 {
        aie.dma_bd(%a0 : memref<4xi32> offset = 0 len = 4)
        aie.end
      }
      %t_in1_0 = aiex.dma_configure_task_for @in1_0 {
        aie.dma_bd(%a1 : memref<4xi32> offset = 0 len = 4)
        aie.end
      }
      %t_out_0 = aiex.dma_configure_task_for @out_0 {
        aie.dma_bd(%o0 : memref<4xi32> offset = 0 len = 4)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%t_in0_0)
      aiex.dma_start_task(%t_in1_0)
      aiex.dma_start_task(%t_out_0)
      %t_in0_1 = aiex.dma_configure_task_for @in0_1 {
        aie.dma_bd(%b0 : memref<4xi32> offset = 0 len = 4)
        aie.end
      }
      %t_in1_1 = aiex.dma_configure_task_for @in1_1 {
        aie.dma_bd(%b1 : memref<4xi32> offset = 0 len = 4)
        aie.end
      }
      %t_out_1 = aiex.dma_configure_task_for @out_1 {
        aie.dma_bd(%o1 : memref<4xi32> offset = 0 len = 4)
        aie.end
      } {issue_token = true}
      aiex.dma_start_task(%t_in0_1)
      aiex.dma_start_task(%t_in1_1)
      aiex.dma_start_task(%t_out_1)
      aiex.dma_await_task(%t_out_0)
      aiex.dma_free_task(%t_in0_0)
      aiex.dma_free_task(%t_in1_0)
      aiex.dma_free_task(%t_out_0)
      aiex.dma_await_task(%t_out_1)
      aiex.dma_free_task(%t_in0_1)
      aiex.dma_free_task(%t_in1_1)
      aiex.dma_free_task(%t_out_1)
    }
  }
}
