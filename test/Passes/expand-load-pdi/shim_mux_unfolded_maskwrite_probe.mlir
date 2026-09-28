//===- shim_mux_unfolded_maskwrite_probe.mlir ------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Two shim-mux connects set two fields of ONE register (0x1F000, address
// 126976): the first masked write sets bit 0x400, the second bit 0x4000. The
// read-modify-write fold carries the first field into the second write (1024,
// then 17408 = 0x4400). probe-unfolded-maskwrite (an E3 falsifier probe, not a
// supported option) writes each masked value as the whole word, so the second
// write (16384 = 0x4000) clears the first field.

// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true self-clear=true probe-unfolded-maskwrite=true" %s | FileCheck %s --check-prefix=PROBE
// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true self-clear=true" %s | FileCheck %s --check-prefix=DEFAULT

// PROBE: aiex.control_packet {address = 126976 : ui32, data = array<i32: 1024>
// PROBE-NEXT: aiex.control_packet {address = 126976 : ui32, data = array<i32: 16384>

// DEFAULT: aiex.control_packet {address = 126976 : ui32, data = array<i32: 1024>
// DEFAULT-NEXT: aiex.control_packet {address = 126976 : ui32, data = array<i32: 17408>

module {
  aie.device(npu2_1col) @ctrl_pkt_overlay {
    %o = aie.tile(0, 0)
  }
  aie.device(npu2_1col) @cfg {
    %shim = aie.tile(0, 0)
    aie.shim_mux(%shim) {
      aie.connect<DMA : 0, North : 3>
      aie.connect<DMA : 1, North : 7>
    }
  }
  aie.device(npu2_1col) @main {
    aie.runtime_sequence(%arg0: memref<16xi32>) {
      aiex.npu.load_pdi { device_ref = @cfg }
    }
  }
}
