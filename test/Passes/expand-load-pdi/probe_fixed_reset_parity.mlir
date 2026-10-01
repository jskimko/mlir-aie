//===- probe_fixed_reset_parity.mlir ----------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// probe-fixed-reset-parity (a v6 RL-c measurement probe, not a supported
// option) names @empty_0 for every per-config reset of write32 delivery
// instead of alternating by load index. Three config loads in one sequence
// expand by default to resets @empty_0, @empty_1, @empty_0 and the trailing
// append opposite the last, @empty_1; under the probe to @empty_0 three
// times, each followed by a write32 of 0 to shim DMA_MM2S_1_CTRL (0x1D218)
// so -canonicalize keeps every repeat, and the same trailing @empty_1.

// RUN: aie-opt --aie-expand-load-pdi %s | FileCheck %s --check-prefix=DEF
// RUN: aie-opt --aie-expand-load-pdi="probe-fixed-reset-parity=true" %s | FileCheck %s --check-prefix=PROBE
// RUN: aie-opt --aie-expand-load-pdi="probe-fixed-reset-parity=true" --canonicalize %s | grep -c "device_ref = @empty_0" | FileCheck %s --check-prefix=KEPT

// DEF: aiex.npu.load_pdi {device_ref = @empty_0
// DEF: aiex.npu.load_pdi {device_ref = @empty_1
// DEF: aiex.npu.load_pdi {device_ref = @empty_0
// DEF: aiex.npu.load_pdi {device_ref = @empty_1
// DEF-NOT: aiex.npu.load_pdi

// PROBE: aiex.npu.load_pdi {device_ref = @empty_0
// PROBE-NEXT: arith.constant 0
// PROBE-NEXT: arith.constant 119320
// PROBE-NEXT: aiex.npu.write32
// PROBE-NOT: @empty_1
// PROBE: aiex.npu.load_pdi {device_ref = @empty_0
// PROBE-NOT: @empty_1
// PROBE: aiex.npu.load_pdi {device_ref = @empty_0
// PROBE: aiex.npu.load_pdi {device_ref = @empty_1
// PROBE-NOT: aiex.npu.load_pdi

// After the canonicalizer all three repeats remain.
// KEPT: 3

module {
  aie.device(npu2_1col) @cfg {
    %compute = aie.tile(0, 2)
    aie.switchbox(%compute) {
      %amsel = aie.amsel<0> (0)
      %ms = aie.masterset(Core : 0, %amsel)
      aie.packet_rules(South : 0) {
        aie.rule(31, 0, %amsel)
      }
    }
  }

  aie.device(npu2_1col) @main {
    aie.runtime_sequence (%arg0: memref<1xi32>) {
      aiex.npu.load_pdi { device_ref = @cfg }
      aiex.npu.load_pdi { device_ref = @cfg }
      aiex.npu.load_pdi { device_ref = @cfg }
    }
  }
}
