//===- column_control_overlay_span_src_col.mlir ----------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-src-col=1" | FileCheck %s
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-src-col=9" 2>&1 | FileCheck %s --check-prefix=RANGE
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=column span-src-col=1" 2>&1 | FileCheck %s --check-prefix=MODE
// RUN: not aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-src-col=-3" 2>&1 | FileCheck %s --check-prefix=NEG

// multicast=span with span-src-col: the cores on (0,2) and (1,2) form one
// two-column span group whose common prefix is sourced from column 1's shim,
// so every member tile records source column 1. A column outside the device,
// or span-src-col without multicast=span, is an error.

// CHECK-DAG: aie.tile(0, 2) {ctrl_pkt_mcast_group = {{[0-9]+}} : i32, ctrl_pkt_mcast_src_col = 1 : i32}
// CHECK-DAG: aie.tile(1, 2) {ctrl_pkt_mcast_group = {{[0-9]+}} : i32, ctrl_pkt_mcast_src_col = 1 : i32}

// RANGE: span-src-col 9 is not a column

// MODE: span-src-col requires multicast=span

// NEG: span-src-col -3 is not a column

module {
  aie.device(npu2) {
    %tile_0_2 = aie.tile(0, 2)
    %tile_1_2 = aie.tile(1, 2)
    %core_0_2 = aie.core(%tile_0_2) {
      aie.end
    }
    %core_1_2 = aie.core(%tile_1_2) {
      aie.end
    }
  }
}
