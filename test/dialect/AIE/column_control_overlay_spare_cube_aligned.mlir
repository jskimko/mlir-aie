//===- column_control_overlay_spare_cube_aligned.mlir ----------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The column multicast SPARE id is the free id that splits the controlled
// column's id cluster least. Column 0's controlled tiles (shim, memtile, cores
// at rows 2-5) take controller ids {15, 26, 27, 29, 30, 31}. All six have bit 3
// set, so with only the spare to avoid, the router covers the cluster with the
// one cube "bit 3 = 1" exactly when the spare has bit 3 clear (7, 16..23):
// cost 1. A spare with bit 3 set (8..14, 24, 25, 28) sits inside that cube and
// splits the cluster into 2 cubes. The highest cost-1 id is 23; the highest
// free id, 28, is not picked.

// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true whole-array-control-coverage=false multicast=column" | FileCheck %s
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true whole-array-control-coverage=false multicast=column" | FileCheck %s --check-prefix=NO28

// CHECK: aie.tile(0, 2) {ctrl_pkt_mcast_group = 23 : i32
// CHECK: aie.packet_flow(23) {
// CHECK-NEXT: aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
// CHECK-NEXT: aie.packet_dest<%tile_0_2, TileControl : 0>
// CHECK-NEXT: aie.packet_dest<%tile_0_3, TileControl : 0>
// CHECK-NEXT: aie.packet_dest<%tile_0_4, TileControl : 0>
// CHECK-NEXT: aie.packet_dest<%tile_0_5, TileControl : 0>
// NO28-NOT: aie.packet_flow(28)
// NO28-NOT: ctrl_pkt_mcast_group = 28

aie.device(npu2) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2)
  %tile_0_3 = aie.tile(0, 3)
  %tile_0_4 = aie.tile(0, 4)
  %tile_0_5 = aie.tile(0, 5)
  %core_0_2 = aie.core(%tile_0_2) { aie.end }
  %core_0_3 = aie.core(%tile_0_3) { aie.end }
  %core_0_4 = aie.core(%tile_0_4) { aie.end }
  %core_0_5 = aie.core(%tile_0_5) { aie.end }
}
