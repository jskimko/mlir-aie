//===- reconfig_probe_no_autopacketize.mlir ---------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// --ctrlpkt-probe-no-autopacketize (an E3 falsifier probe, not a supported
// option) skips aie-auto-packetize-control-ingress and the shim-MM2S wall:
// control ingress takes shim MM2S channel 0 of column 0 even though both
// channels carry circuit legs. Fixture: reconfig_autopacketize_wall.mlir's
// design (two circuit shim inputs on column 0), which --ctrlpkt-auto-packetize=
// false rejects at the wall.
//
// Isolation: the probe's input_with_addresses.mlir differs from the default's
// by the auto-packetize op set alone -- the default packetizes @in1_shim_1
// onto channel 0 (control's trunk) and pins @in0_shim_1 to channel 1; the
// probe keeps both legs circuit on their natural channels 0 and 1. Every other
// line (control overlay on channel 0 included) is identical: 4 lines out, 7
// in, nothing else (locations stripped).

// RUN: rm -rf %t_probe %t_def && mkdir -p %t_probe %t_def
// RUN: cd %t_probe && aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-probe-no-autopacketize --get-input-with-addresses --tmpdir=%t_probe --verbose %s 2>&1 | FileCheck %s --check-prefix=LOG
// RUN: cd %t_def && aiecc --get-full-elf --reconfig-method=ctrlpkt --get-input-with-addresses --tmpdir=%t_def %s
// RUN: sed -e 's/ loc(.*//' -e '/^#loc/d' %t_probe/input_with_addresses.mlir > %t.probe.mlir
// RUN: sed -e 's/ loc(.*//' -e '/^#loc/d' %t_def/input_with_addresses.mlir > %t.def.mlir
// RUN: %PYTHON -c "import difflib, sys; a = open(sys.argv[1]).read().splitlines(); b = open(sys.argv[2]).read().splitlines(); [print(l) for l in difflib.unified_diff(a, b, lineterm='', n=0) if l[:1] in '+-' and l[:3] not in ('+++', '---')]" %t.probe.mlir %t.def.mlir > %t.diff
// RUN: FileCheck %s --check-prefix=DIFF --input-file=%t.diff
// RUN: grep -c '^-' %t.diff | FileCheck %s --check-prefix=OUT
// RUN: grep -c '^+' %t.diff | FileCheck %s --check-prefix=IN

// LOG-NOT: auto-packetized objectFifo
// LOG-NOT: reserved by circuit-switched flows
// LOG: wrote edge 'input_with_addresses.mlir'

// DIFF: - aie.flow(%shim_noc_tile_0_0, DMA : 0, %mem_tile_0_1, DMA : 0)
// DIFF: + aie.flow(%shim_noc_tile_0_0, DMA : 1, %mem_tile_0_1, DMA : 0)
// DIFF: - aie.flow(%shim_noc_tile_0_0, DMA : 1, %mem_tile_0_1, DMA : 1)
// DIFF: + aie.packet_flow(0) {
// DIFF-NEXT: + aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
// DIFF-NEXT: + aie.packet_dest<%mem_tile_0_1, DMA : 1>
// DIFF: - aie.shim_dma_allocation @in0_shim_1_shim_alloc(%shim_noc_tile_0_0, MM2S, 0)
// DIFF-NEXT: - aie.shim_dma_allocation @in1_shim_1_shim_alloc(%shim_noc_tile_0_0, MM2S, 1)
// DIFF: + aie.shim_dma_allocation @in0_shim_1_shim_alloc(%shim_noc_tile_0_0, MM2S, 1)
// DIFF-NEXT: + aie.shim_dma_allocation @in1_shim_1_shim_alloc(%shim_noc_tile_0_0, MM2S, 0, <pkt_type = 0, pkt_id = 0>)

// OUT: {{^}}4{{$}}
// IN: {{^}}7{{$}}

module {
    aie.device(npu2) @main {
        aie.runtime_sequence @config_1(%arg0_1 : memref<4xi32>, %arg1_1 : memref<4xi32>, %arg2_1 : memref<4xi32>) {
            aiex.configure @baseline_1 {
                aiex.run @baseline_1_sequence (%arg0_1, %arg1_1, %arg2_1) : (memref<4xi32>, memref<4xi32>, memref<4xi32>)
            }
        }
    }
    aie.device(npu2) @baseline_1 {
        %tshim_1 = aie.tile(0, 0)
        %tmem_1 = aie.tile(0, 1)
        %tcore_1 = aie.tile(0, 2)

        aie.objectfifo @in0_shim_1 (%tshim_1, {%tmem_1}, 2 : i32) : !aie.objectfifo<memref<4xi32>>
        aie.objectfifo @in0_mem_1 (%tmem_1, {%tcore_1}, 2 : i32) : !aie.objectfifo<memref<4xi32>>
        aie.objectfifo.link [@in0_shim_1] -> [@in0_mem_1]([] [0])

        aie.objectfifo @in1_shim_1 (%tshim_1, {%tmem_1}, 2 : i32) : !aie.objectfifo<memref<4xi32>>
        aie.objectfifo @in1_mem_1 (%tmem_1, {%tcore_1}, 2 : i32) : !aie.objectfifo<memref<4xi32>>
        aie.objectfifo.link [@in1_shim_1] -> [@in1_mem_1]([] [0])

        aie.objectfifo @out_1(%tcore_1, {%tshim_1}, 2 : i32) : !aie.objectfifo<memref<4xi32>>

        aie.core(%tcore_1) {
            %c0_1 = arith.constant 0 : index
            %c1_1 = arith.constant 1 : index
            %cn_1 = arith.constant 4 : index
            %cmax_1 = arith.constant 0xFFFFFE : index
            scf.for %niter_1 = %c0_1 to %cmax_1 step %c1_1 {
                %ein0_1 = aie.objectfifo.acquire @in0_mem_1 (Consume, 1) : memref<4xi32>
                %ein1_1 = aie.objectfifo.acquire @in1_mem_1 (Consume, 1) : memref<4xi32>
                %eout_1 = aie.objectfifo.acquire @out_1(Produce, 1) : memref<4xi32>
                scf.for %ii_1 = %c0_1 to %cn_1 step %c1_1 {
                    %v0_1 = memref.load %ein0_1[%ii_1] : memref<4xi32>
                    %v1_1 = memref.load %ein1_1[%ii_1] : memref<4xi32>
                    %r_1 = arith.addi %v0_1, %v1_1 : i32
                    memref.store %r_1, %eout_1[%ii_1] : memref<4xi32>
                }
                aie.objectfifo.release @in0_mem_1 (Consume, 1)
                aie.objectfifo.release @in1_mem_1 (Consume, 1)
                aie.objectfifo.release @out_1(Produce, 1)
            }
            aie.end
        }

        aie.runtime_sequence @baseline_1_sequence(%a0_1 : memref<4xi32>, %a1_1 : memref<4xi32>, %ao_1 : memref<4xi32>) {
            %t_in0_1 = aiex.dma_configure_task_for @in0_shim_1 {
                aie.dma_bd(%a0_1 : memref<4xi32> offset = 0 len = 4)
                aie.end
            }
            %t_in1_1 = aiex.dma_configure_task_for @in1_shim_1 {
                aie.dma_bd(%a1_1 : memref<4xi32> offset = 0 len = 4)
                aie.end
            }
            %t_out_1 = aiex.dma_configure_task_for @out_1 {
                aie.dma_bd(%ao_1 : memref<4xi32> offset = 0 len = 4)
                aie.end
            } {issue_token = true}
            aiex.dma_start_task(%t_in0_1)
            aiex.dma_start_task(%t_in1_1)
            aiex.dma_start_task(%t_out_1)
            aiex.dma_await_task(%t_out_1)
            aiex.dma_free_task(%t_in0_1)
            aiex.dma_free_task(%t_in1_1)
            aiex.dma_free_task(%t_out_1)
        }
    }
}
