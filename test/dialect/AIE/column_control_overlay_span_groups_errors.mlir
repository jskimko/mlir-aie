//===- column_control_overlay_span_groups_errors.mlir ----------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=0-3/2-3" 2>&1 | FileCheck %s --check-prefix=OVERLAP
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=3-1" 2>&1 | FileCheck %s --check-prefix=REVERSED
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=0-9" 2>&1 | FileCheck %s --check-prefix=RANGE
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=0-x" 2>&1 | FileCheck %s --check-prefix=MALFORMED
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=3" 2>&1 | FileCheck %s --check-prefix=ONECORE
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=column span-groups=0-1" 2>&1 | FileCheck %s --check-prefix=MODE
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-src-col=1 span-groups=0-1" 2>&1 | FileCheck %s --check-prefix=EXCL

// Each span-groups rejection names the canonical group string. Columns 0-2
// hold two real cores each and column 3 holds one, so a width-1 group on
// column 3 is rejected as redundant (omitting it already gives per-tile).

// OVERLAP: aie-generate-column-control-overlay: span-groups '0-3/2-3': span-groups: groups overlap at column 2
// REVERSED: aie-generate-column-control-overlay: span-groups '3-1': span-groups: range 3-1 is reversed
// RANGE: aie-generate-column-control-overlay: span-groups '0-9': span-groups: column 9 is not a column of the device
// MALFORMED: aie-generate-column-control-overlay: span-groups '0-x': span-groups: malformed group '0-x'
// ONECORE: aie-generate-column-control-overlay: span-groups '3': span-groups: group 3 has 1 real core; omit column 3 for per-tile delivery
// MODE: aie-generate-column-control-overlay: span-groups '0-1': span-groups requires multicast=span
// EXCL: aie-generate-column-control-overlay: span-groups '0-1': span-groups and span-src-col are exclusive

module {
  aie.device(npu2) {
    %tile_0_2 = aie.tile(0, 2)
    %tile_0_3 = aie.tile(0, 3)
    %tile_1_2 = aie.tile(1, 2)
    %tile_1_3 = aie.tile(1, 3)
    %tile_2_2 = aie.tile(2, 2)
    %tile_2_3 = aie.tile(2, 3)
    %tile_3_2 = aie.tile(3, 2)
    %core_0_2 = aie.core(%tile_0_2) {
      aie.end
    }
    %core_0_3 = aie.core(%tile_0_3) {
      aie.end
    }
    %core_1_2 = aie.core(%tile_1_2) {
      aie.end
    }
    %core_1_3 = aie.core(%tile_1_3) {
      aie.end
    }
    %core_2_2 = aie.core(%tile_2_2) {
      aie.end
    }
    %core_2_3 = aie.core(%tile_2_3) {
      aie.end
    }
    %core_3_2 = aie.core(%tile_3_2) {
      aie.end
    }
  }
}
