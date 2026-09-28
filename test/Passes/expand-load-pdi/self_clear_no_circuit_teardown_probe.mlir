//===- self_clear_no_circuit_teardown_probe.mlir -----------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// probe-no-circuit-teardown (an E3 falsifier probe, not a supported option)
// drops ONLY self-clear's circuit-connect teardown (packet-only teardown). On
// self_clear_full_protocol's design the circuit connect's disable (2355252 and
// 2355460 back to 0) is gone, while the packet-port disable and the DMA reset
// remain.

// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true self-clear=true probe-no-circuit-teardown=true" %s | FileCheck %s --check-prefix=PROBE
// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true self-clear=true probe-no-circuit-teardown=true" %s | FileCheck %s --check-prefix=KEPT
// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true self-clear=true" %s | FileCheck %s --check-prefix=DEFAULT

// No circuit-connect disable anywhere in the output:
// PROBE-NOT: aiex.control_packet {address = 2355252 : ui32, data = array<i32: 0>
// PROBE-NOT: aiex.control_packet {address = 2355460 : ui32, data = array<i32: 0>
// PROBE: aiex.control_packet {address = 2219536 : ui32, data = array<i32: 3>
// PROBE-NOT: aiex.control_packet {address = 2355252 : ui32, data = array<i32: 0>
// PROBE-NOT: aiex.control_packet {address = 2355460 : ui32, data = array<i32: 0>

// The packet-port disable and the DMA reset remain:
// KEPT-DAG: aiex.control_packet {address = 2355200 : ui32, data = array<i32: 0>
// KEPT-DAG: aiex.control_packet {address = 2219536 : ui32, data = array<i32: 3>

// DEFAULT-DAG: aiex.control_packet {address = 2355252 : ui32, data = array<i32: 0>
// DEFAULT-DAG: aiex.control_packet {address = 2355460 : ui32, data = array<i32: 0>

module {
  aie.device(npu2_1col) @ctrl_pkt_overlay {
    %o = aie.tile(0, 2)
  }
  aie.device(npu2_1col) @cfg {
    %shim = aie.tile(0, 0)
    %compute = aie.tile(0, 2)
    aie.switchbox(%compute) {
      %amsel = aie.amsel<0> (0)
      %ms = aie.masterset(Core : 0, %amsel)
      aie.packet_rules(South : 0) {
        aie.rule(31, 0, %amsel)
      }
      aie.connect<DMA : 0, North : 0>
    }
    %buf = aie.buffer(%compute) {address = 1024 : i32, sym_name = "buf"} : memref<16xi32>
    %lock = aie.lock(%compute, 0) {init = 1 : i32}
    %mem = aie.mem(%compute) {
      %0 = aie.dma(MM2S, 0) [{
        %c1 = arith.constant 1 : i32
        aie.use_lock(%lock, AcquireGreaterEqual, %c1)
        aie.dma_bd(%buf : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32}
        aie.use_lock(%lock, Release, %c1)
      }]
      aie.end
    }
  }
  aie.device(npu2_1col) @main {
    aie.runtime_sequence(%arg0: memref<16xi32>) {

      aiex.npu.load_pdi { device_ref = @cfg }
    }
  }
}
