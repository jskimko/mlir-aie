//===- pin_control_overlay_span_groups_shim_row.mlir -----------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true emit-standalone-overlay=true multicast=span" | aie-opt -aie-pin-control-overlay="mode=adapt" | aie-opt --aie-create-pathfinder-flows > %t.free
// RUN: FileCheck %s --check-prefix=FREE < %t.free
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true emit-standalone-overlay=true multicast=span span-groups=0-3" | aie-opt -aie-pin-control-overlay="mode=adapt" | aie-opt --aie-create-pathfinder-flows > %t.shim
// RUN: FileCheck %s --check-prefix=SHIM02 < %t.shim
// RUN: FileCheck %s --check-prefix=SHIM12 < %t.shim
// RUN: FileCheck %s --check-prefix=SHIM22 < %t.shim
// RUN: FileCheck %s --check-prefix=SHIM32 < %t.shim
// RUN: FileCheck %s --check-prefix=SHIM10 < %t.shim

// Cores at (0,2)-(3,2) and nothing else. Under adaptive pinning without
// span-groups, the span multicast runs East along row 2: the raised shim-row
// penalty is not applied unset (prefix FREE). With span-groups, the capture's
// East/West penalty above row 0 is raised, so the cross-column leg runs along
// the shim row and turns North at each member column (prefixes SHIM02-SHIM10).

// FREE: @ctrl_pkt_overlay
// FREE: %switchbox_1_2 = aie.switchbox(%tile_1_2) {
// FREE-NOT: aie.switchbox(
// FREE: aie.packet_rules(West

// SHIM02: @ctrl_pkt_overlay
// SHIM02: %switchbox_0_2 = aie.switchbox(%tile_0_2) {
// SHIM02-NOT: aie.masterset(East : {{[0-9]+}}, {{.*}}is_ctrl_pkt_overlay
// SHIM02: {{aie.switchbox|aie.shim_mux|aie.packet_flow|aie.end}}

// SHIM12: @ctrl_pkt_overlay
// SHIM12: %switchbox_1_2 = aie.switchbox(%tile_1_2) {
// SHIM12-NOT: aie.masterset(East : {{[0-9]+}}, {{.*}}is_ctrl_pkt_overlay
// SHIM12-NOT: aie.packet_rules(West
// SHIM12: {{aie.switchbox|aie.shim_mux|aie.packet_flow|aie.end}}

// SHIM22: @ctrl_pkt_overlay
// SHIM22: %switchbox_2_2 = aie.switchbox(%tile_2_2) {
// SHIM22-NOT: aie.masterset(East : {{[0-9]+}}, {{.*}}is_ctrl_pkt_overlay
// SHIM22-NOT: aie.packet_rules(West
// SHIM22: {{aie.switchbox|aie.shim_mux|aie.packet_flow|aie.end}}

// SHIM32: @ctrl_pkt_overlay
// SHIM32: %switchbox_3_2 = aie.switchbox(%tile_3_2) {
// SHIM32-NOT: aie.packet_rules(West
// SHIM32: {{aie.switchbox|aie.shim_mux|aie.packet_flow|aie.end}}

// SHIM10: @ctrl_pkt_overlay
// SHIM10: %switchbox_1_0 = aie.switchbox(%shim_noc_tile_1_0) {
// SHIM10-NOT: aie.switchbox(
// SHIM10: aie.packet_rules(West

module {
  aie.device(npu2) @cfg {
    %tile_0_0 = aie.tile(0, 0)
    %tile_0_2 = aie.tile(0, 2)
    %tile_1_2 = aie.tile(1, 2)
    %tile_2_2 = aie.tile(2, 2)
    %tile_3_2 = aie.tile(3, 2)
    %core_0_2 = aie.core(%tile_0_2) {
      aie.end
    }
    %core_1_2 = aie.core(%tile_1_2) {
      aie.end
    }
    %core_2_2 = aie.core(%tile_2_2) {
      aie.end
    }
    %core_3_2 = aie.core(%tile_3_2) {
      aie.end
    }
  }
}
