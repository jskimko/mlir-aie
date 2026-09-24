//===- column_control_overlay_span_groups.mlir -----------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=0-1/2-3" | FileCheck %s --check-prefix=TWO
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=2-3" | FileCheck %s --check-prefix=ONE
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=2-3" | FileCheck %s --check-prefix=ONENOT
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=0-4" | FileCheck %s --check-prefix=EMPTY
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true multicast=span span-groups=3/2/0-1" | FileCheck %s --check-prefix=CANON

// multicast=span with span-groups: each contiguous column range is one
// multicast group sourced from its lowest column's shim, on its own spare.
// Cores sit at rows 2 and 3 of columns 0-3; column 4 has a tile but no core.

// Two groups, in ascending order of their lowest column: 0-1 picks spare 23
// first (each leg's id cluster has bit 3 set, so the highest free id with
// bit 3 clear wins), then 2-3 picks 22.
// TWO-DAG: aie.tile(0, 2) {{.*}}ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32
// TWO-DAG: aie.tile(0, 3) {{.*}}ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32
// TWO-DAG: aie.tile(1, 2) {{.*}}ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32
// TWO-DAG: aie.tile(1, 3) {{.*}}ctrl_pkt_mcast_group = 23 : i32, ctrl_pkt_mcast_src_col = 0 : i32
// TWO-DAG: aie.tile(2, 2) {{.*}}ctrl_pkt_mcast_group = 22 : i32, ctrl_pkt_mcast_src_col = 2 : i32
// TWO-DAG: aie.tile(2, 3) {{.*}}ctrl_pkt_mcast_group = 22 : i32, ctrl_pkt_mcast_src_col = 2 : i32
// TWO-DAG: aie.tile(3, 2) {{.*}}ctrl_pkt_mcast_group = 22 : i32, ctrl_pkt_mcast_src_col = 2 : i32
// TWO-DAG: aie.tile(3, 3) {{.*}}ctrl_pkt_mcast_group = 22 : i32, ctrl_pkt_mcast_src_col = 2 : i32
// TWO-LABEL: aie.packet_flow(23) {
// TWO-NEXT: aie.packet_source<%shim_noc_tile_0_0, DMA : {{[0-9]+}}>
// TWO-NEXT: aie.packet_dest<%tile_{{[01]}}_{{[23]}}, TileControl : 0>
// TWO-NEXT: aie.packet_dest<%tile_{{[01]}}_{{[23]}}, TileControl : 0>
// TWO-NEXT: aie.packet_dest<%tile_{{[01]}}_{{[23]}}, TileControl : 0>
// TWO-NEXT: aie.packet_dest<%tile_{{[01]}}_{{[23]}}, TileControl : 0>
// TWO-NEXT: }
// TWO-LABEL: aie.packet_flow(22) {
// TWO-NEXT: aie.packet_source<%shim_noc_tile_2_0, DMA : {{[0-9]+}}>
// TWO-NEXT: aie.packet_dest<%tile_{{[23]}}_{{[23]}}, TileControl : 0>
// TWO-NEXT: aie.packet_dest<%tile_{{[23]}}_{{[23]}}, TileControl : 0>
// TWO-NEXT: aie.packet_dest<%tile_{{[23]}}_{{[23]}}, TileControl : 0>
// TWO-NEXT: aie.packet_dest<%tile_{{[23]}}_{{[23]}}, TileControl : 0>
// TWO-NEXT: }
// TWO: } {ctrl_pkt_span_groups = "0-1/2-3"}

// One group on columns 2-3; columns 0-1 are in no group and get per-tile
// delivery (no stamps).
// ONE-DAG: aie.tile(2, 2) {{.*}}ctrl_pkt_mcast_src_col = 2 : i32
// ONE-DAG: aie.tile(3, 3) {{.*}}ctrl_pkt_mcast_src_col = 2 : i32
// ONE-DAG: ctrl_pkt_span_groups = "2-3"
// ONENOT-NOT: aie.tile({{[01]}}, {{[0-9]}}) {{.*}}ctrl_pkt_mcast_group

// A group may include a column with no real core (column 4): it contributes
// no member, and the attribute keeps the string as given.
// EMPTY-DAG: aie.tile(0, 2) {{.*}}ctrl_pkt_mcast_src_col = 0 : i32
// EMPTY-DAG: aie.tile(3, 3) {{.*}}ctrl_pkt_mcast_src_col = 0 : i32
// EMPTY-DAG: ctrl_pkt_span_groups = "0-4"
// EMPTY-NOT: aie.tile(4, 2) {{.*}}ctrl_pkt_mcast_group

// Unsorted groups are legal and canonicalize (sorted; a single column is
// written a); columns 2 and 3 each hold two cores, so each width-1 group has
// two members.
// CANON-DAG: aie.tile(1, 3) {{.*}}ctrl_pkt_mcast_src_col = 0 : i32
// CANON-DAG: aie.tile(2, 3) {{.*}}ctrl_pkt_mcast_src_col = 2 : i32
// CANON-DAG: aie.tile(3, 3) {{.*}}ctrl_pkt_mcast_src_col = 3 : i32
// CANON-DAG: ctrl_pkt_span_groups = "0-1/2/3"

module {
  aie.device(npu2) {
    %tile_0_2 = aie.tile(0, 2)
    %tile_0_3 = aie.tile(0, 3)
    %tile_1_2 = aie.tile(1, 2)
    %tile_1_3 = aie.tile(1, 3)
    %tile_2_2 = aie.tile(2, 2)
    %tile_2_3 = aie.tile(2, 3)
    %tile_3_2 = aie.tile(3, 2)
    %tile_3_3 = aie.tile(3, 3)
    %tile_4_2 = aie.tile(4, 2)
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
    %core_3_3 = aie.core(%tile_3_3) {
      aie.end
    }
  }
}
