//===- expand_load_pdi_probe_no_port_teardown.mlir ---------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// probe-no-port-teardown (an E3 falsifier probe, not a supported option)
// drops ONLY self-clear's packet-switch teardown: the master-port disables,
// the whole slave-port disable of a pure data port and the per-slot disable of
// a data rule slot on a port shared with the overlay. The circuit-connect
// disable and the DMA reset remain. Fixture: self_clear_no_circuit_teardown_
// probe's design plus a port (South : 1) whose slot 0 is the overlay's.
//   2355200 master Core:0      2355256 master North:1
//   2355476 slave South:0 (whole port)   2355812 slave South:1 slot 1
//   2355252 / 2355460 the circuit connect DMA:0 -> North:0

// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true self-clear=true" %s | FileCheck %s --check-prefix=DEF
// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true self-clear=true probe-no-port-teardown=true" %s | FileCheck %s --check-prefix=PROBE
// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true self-clear=true probe-no-port-teardown=true" %s | FileCheck %s --check-prefix=KEPT

// The default tears down every packet-switch port and data slot, then the
// circuit connect, then resets the DMA:
// DEF: aiex.control_packet {address = 2355200 : ui32, data = array<i32: 0>
// DEF-NEXT: aiex.control_packet {address = 2355256 : ui32, data = array<i32: 0>
// DEF-NEXT: aiex.control_packet {address = 2355476 : ui32, data = array<i32: 0>
// DEF-NEXT: aiex.control_packet {address = 2355812 : ui32, data = array<i32: 0>
// DEF-NEXT: aiex.control_packet {address = 2355252 : ui32, data = array<i32: 0>
// DEF-NEXT: aiex.control_packet {address = 2355460 : ui32, data = array<i32: 0>
// DEF-NEXT: aiex.control_packet {address = 2219536 : ui32, data = array<i32: 3>

// No packet-switch disable anywhere in the probe's output:
// PROBE-NOT: aiex.control_packet {address = 2355200 : ui32, data = array<i32: 0>
// PROBE-NOT: aiex.control_packet {address = 2355256 : ui32, data = array<i32: 0>
// PROBE-NOT: aiex.control_packet {address = 2355476 : ui32, data = array<i32: 0>
// PROBE-NOT: aiex.control_packet {address = 2355812 : ui32, data = array<i32: 0>
// PROBE: aiex.control_packet {address = 2219536 : ui32, data = array<i32: 3>
// PROBE-NOT: aiex.control_packet {address = 2355200 : ui32, data = array<i32: 0>
// PROBE-NOT: aiex.control_packet {address = 2355256 : ui32, data = array<i32: 0>
// PROBE-NOT: aiex.control_packet {address = 2355476 : ui32, data = array<i32: 0>
// PROBE-NOT: aiex.control_packet {address = 2355812 : ui32, data = array<i32: 0>

// The circuit-connect disable and the DMA reset remain, in the default order:
// KEPT: aiex.control_packet {address = 2355252 : ui32, data = array<i32: 0>
// KEPT-NEXT: aiex.control_packet {address = 2355460 : ui32, data = array<i32: 0>
// KEPT-NEXT: aiex.control_packet {address = 2219536 : ui32, data = array<i32: 3>
// KEPT-NEXT: aiex.control_packet {address = 2219536 : ui32, data = array<i32: 1>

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
      %amsel1 = aie.amsel<1> (0)
      %ms1 = aie.masterset(North : 1, %amsel1)
      aie.packet_rules(South : 1) {
        aie.rule(31, 15, %amsel1) {is_ctrl_pkt_overlay}
        aie.rule(31, 3, %amsel1)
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
