//===- reconfig_span_groups_guard.mlir -------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// --ctrlpkt-span-groups is a multicast=span option of the ctrlpkt method: it
// is rejected without --ctrlpkt-multicast=span, together with
// --ctrlpkt-span-src-col (each group is sourced at its lowest column), and
// under any other reconfiguration method, before any lowering runs.

// RUN: not aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=column --ctrlpkt-span-groups=0-1 %s 2>&1 | FileCheck %s --check-prefix=MODE
// MODE: --ctrlpkt-span-groups requires --ctrlpkt-multicast=span
// RUN: not aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=span --ctrlpkt-span-src-col=1 --ctrlpkt-span-groups=0-1 %s 2>&1 | FileCheck %s --check-prefix=EXCL
// EXCL: --ctrlpkt-span-groups and --ctrlpkt-span-src-col are exclusive
// RUN: not aiecc --get-full-elf --reconfig-method=write32 --ctrlpkt-multicast=span --ctrlpkt-span-groups=0-1 %s 2>&1 | FileCheck %s --check-prefix=METHOD
// METHOD: requires --reconfig-method=ctrlpkt

// A two-config idiomatic module (host device @main configuring config device
// @add_one), so the option check sees a real design.
module {

    aie.device(npu2) @main {
        aie.runtime_sequence @sequence(%arg : memref<16xi32>) {
            aiex.configure @add_one {
                aiex.run @add_one_seq (%arg) : (memref<16xi32>)
            }
        }
    }

    aie.device(npu2) @add_one {
        %t00 = aie.tile(0, 0)
        %t02 = aie.tile(0, 2)

        aie.objectfifo @of_in (%t00, {%t02}, 1 : i32) : !aie.objectfifo<memref<16xi32>>
        aie.objectfifo @of_out(%t02, {%t00}, 1 : i32) : !aie.objectfifo<memref<16xi32>>

        aie.core(%t02) {
            %c0 = arith.constant 0 : index
            %c1 = arith.constant 1 : index
            %c16 = arith.constant 16 : index
            %c1_i32 = arith.constant 1 : i32
            %c_intmax = arith.constant 0xFFFFFE : index

            scf.for %niter = %c0 to %c_intmax step %c1 {
                %elem_in = aie.objectfifo.acquire @of_in (Consume, 1) : memref<16xi32>
                %elem_out = aie.objectfifo.acquire @of_out(Produce, 1) : memref<16xi32>
                scf.for %i = %c0 to %c16 step %c1 {
                    %0 = memref.load %elem_in[%i] : memref<16xi32>
                    %1 = arith.addi %0, %c1_i32 : i32
                    memref.store %1, %elem_out[%i] : memref<16xi32>
                }
                aie.objectfifo.release @of_in (Consume, 1)
                aie.objectfifo.release @of_out(Produce, 1)
            }
            aie.end
        }

        aie.runtime_sequence @add_one_seq(%a : memref<16xi32>) {
            %t_in = aiex.dma_configure_task_for @of_in {
                aie.dma_bd(%a : memref<16xi32> offset = 0 len = 16)
                aie.end
            }
            %t_out = aiex.dma_configure_task_for @of_out {
                aie.dma_bd(%a : memref<16xi32> offset = 0 len = 16)
                aie.end
            } {issue_token = true}
            aiex.dma_start_task(%t_in)
            aiex.dma_start_task(%t_out)
            aiex.dma_await_task(%t_out)
        }
    }
}
