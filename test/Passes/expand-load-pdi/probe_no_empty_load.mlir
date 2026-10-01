//===- probe_no_empty_load.mlir ---------------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// probe-no-empty-load (an E1 F1a-r measurement probe, not a supported option)
// drops ONLY the empty-image loads of write32 delivery: the per-config
// preload and the trailing opposite-parity append. The configuration writes
// are untouched. By default one config load_pdi expands to
//   load_pdi @empty_0, <writes>, load_pdi @empty_1.

// RUN: aie-opt --aie-expand-load-pdi %s | FileCheck %s --check-prefix=DEF
// RUN: aie-opt --aie-expand-load-pdi="probe-no-empty-load=true" %s | FileCheck %s --check-prefix=PROBE
// RUN: aie-opt --aie-expand-load-pdi %s | grep -c "aiex.npu.write32\|aiex.npu.blockwrite\|aiex.npu.maskwrite" > %t.def
// RUN: aie-opt --aie-expand-load-pdi="probe-no-empty-load=true" %s | grep -c "aiex.npu.write32\|aiex.npu.blockwrite\|aiex.npu.maskwrite" > %t.probe
// RUN: cmp %t.def %t.probe

// Default: the leading reset, the writes, the trailing opposite-parity reset.
// DEF: aiex.npu.load_pdi {device_ref = @empty_0
// DEF: aiex.npu.{{write32|blockwrite|maskwrite}}
// DEF: aiex.npu.load_pdi {device_ref = @empty_1
// DEF-NOT: aiex.npu.load_pdi

// Probe: no load_pdi at all (no @empty device either), the writes remain.
// PROBE-NOT: load_pdi
// PROBE-NOT: aie.device(npu2_1col) @empty
// PROBE: aiex.npu.{{write32|blockwrite|maskwrite}}
// PROBE-NOT: load_pdi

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
    }
  }
}
