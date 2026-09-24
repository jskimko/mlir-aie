//===- column_control_overlay_span_groups_empty_src.mlir -------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=0-2" | FileCheck %s
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true whole-array-control-coverage=false multicast=span span-groups=0-2" | FileCheck %s

// A group whose lowest column (0, its source) holds no core still folds its
// members and is sourced from column 0's shim, with whole-array column
// coverage and without it (where column 0 holds no declared tile).

// CHECK-DAG: aie.tile(1, 2) {{.*}}ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32
// CHECK-DAG: aie.tile(1, 3) {{.*}}ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32
// CHECK-DAG: aie.tile(2, 2) {{.*}}ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32
// CHECK-LABEL: aie.packet_flow(23) {
// CHECK-NEXT: aie.packet_source<%shim_noc_tile_0_0, DMA : {{[0-9]+}}>

module {
  aie.device(npu2) {
    %tile_1_2 = aie.tile(1, 2)
    %tile_1_3 = aie.tile(1, 3)
    %tile_2_2 = aie.tile(2, 2)
    %core_1_2 = aie.core(%tile_1_2) {
      aie.end
    }
    %core_1_3 = aie.core(%tile_1_3) {
      aie.end
    }
    %core_2_2 = aie.core(%tile_2_2) {
      aie.end
    }
  }
}
