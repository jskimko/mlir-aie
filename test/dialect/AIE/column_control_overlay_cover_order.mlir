//===- column_control_overlay_cover_order.mlir -----------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=column" | FileCheck %s
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=column whole-array-control-coverage=false" | FileCheck %s

// Column multicast spare ids follow the order the columns are processed in.
// Tight coverage (whole-array-control-coverage=false) processes the occupied
// columns in ascending order, as whole-array coverage does, so a device that
// declares column 1's tiles before column 0's gets the same spare per column
// either way (the payload's multicast ids and the resident overlay must agree).

// CHECK-LABEL: aie.device(npu2_2col)
// CHECK: aie.packet_flow(23) {
// CHECK-NEXT: aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
// CHECK-NEXT: aie.packet_dest<%tile_0_2, TileControl : 0>
// CHECK-NEXT: aie.packet_dest<%tile_0_3, TileControl : 0>
// CHECK: aie.packet_flow(22) {
// CHECK-NEXT: aie.packet_source<%shim_noc_tile_1_0, DMA : 0>
// CHECK-NEXT: aie.packet_dest<%tile_1_2, TileControl : 0>
// CHECK-NEXT: aie.packet_dest<%tile_1_3, TileControl : 0>

aie.device(npu2_2col) {
  %tile_1_2 = aie.tile(1, 2)
  %tile_1_3 = aie.tile(1, 3)
  %tile_0_2 = aie.tile(0, 2)
  %tile_0_3 = aie.tile(0, 3)
  %core_1_2 = aie.core(%tile_1_2) {
    aie.end
  }
  %core_1_3 = aie.core(%tile_1_3) {
    aie.end
  }
  %core_0_2 = aie.core(%tile_0_2) {
    aie.end
  }
  %core_0_3 = aie.core(%tile_0_3) {
    aie.end
  }
}
