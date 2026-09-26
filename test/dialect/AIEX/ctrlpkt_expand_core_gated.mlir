//===- ctrlpkt_expand_core_gated.mlir --------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true" %s | FileCheck %s

// G1 hand-off: aie-ctrlpkt-core-start-check stamps a proved aie.core with
// ctrl_pkt_core_gated (here written directly, standing in for that pass's
// output). Expansion must carry the mark from the config device's core onto
// that core's own Core_Control enable control packet -- and ONLY that one:
// (0,3)'s core is unmarked, so its enable must not pick up the attribute (nor
// may any other emitted packet, including (0,2)'s own reset pulse and lock
// writes). No elf_file on either core: addAieElfs skips them gracefully, and
// the enables are still emitted.
// npu2 Core_Control enable address = col<<25 | row<<20 | 0x32000:
//   (0,2): 2301952   (0,3): 3350528

module {
  aie.device(npu2_1col) @ctrl_pkt_overlay {
    %o = aie.tile(0, 2)
  }
  aie.device(npu2_1col) @my_core_device {
    %t2 = aie.tile(0, 2)
    %lock2 = aie.lock(%t2, 0) {init = 1 : i32}
    aie.core(%t2) {
      aie.end
    } { ctrl_pkt_core_gated }
    %t3 = aie.tile(0, 3)
    %lock3 = aie.lock(%t3, 0) {init = 1 : i32}
    aie.core(%t3) {
      aie.end
    }
  }
  aie.device(npu2_1col) @main {
    aie.runtime_sequence(%arg0: memref<1xi32>) {
      // CHECK: aiex.npu.load_pdi {device_ref = @ctrl_pkt_overlay
      // (0,2)'s core-enable (data = 1) carries the mark; the attribute may
      // print either side of `data` (MLIR keeps an op's attribute dictionary
      // sorted by name), so match it loosely on both sides.
      // CHECK: aiex.control_packet {address = 2301952 : ui32, {{.*}}ctrl_pkt_core_gated{{.*}}data = array<i32: 1>
      // (0,3)'s core-enable (data = 1) does not: an exact, contiguous match
      // with no attribute between `address` and `data`.
      // CHECK: aiex.control_packet {address = 3350528 : ui32, data = array<i32: 1>
      // Nothing else in the expansion (the reset pulses, lock writes, or
      // anything after) picks up the mark either.
      // CHECK-NOT: ctrl_pkt_core_gated
      aiex.npu.load_pdi { device_ref = @my_core_device }
    }
  }
}
