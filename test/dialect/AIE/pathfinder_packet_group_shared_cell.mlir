//===- pathfinder_packet_group_shared_cell.mlir ---------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Two pinned trees whose flows share a destination belong to one packet group
// and may share crossbar cells. The trunk tree from (0,0) DMA:0 (ids 15, 26,
// 27, 29, 30, 31) and the class tree from (0,1) South:2 (id 28) both end at the
// TileControl ports of (0,2)-(0,5), and both pinned routes use the cell
// (0,3) South:3 -> North:3. Data flow 0 opens the (0,0) DMA:0 source first, so
// the trunk ids join it through the same-source path; they must still join the
// class tree's group through their shared destinations, or the replay counts
// the shared cells as circuit use and routing fails.

// RUN: aie-opt --aie-create-pathfinder-flows %s | FileCheck %s
// The shared cell: (0,3) South:3 -> North:3 carries the class id 28 and the
// trunk id 31 on one master.
// CHECK-LABEL: aie.switchbox(%tile_0_3)
// CHECK-DAG: %[[N3:.*]] = aie.amsel<5> (3)
// CHECK-DAG: aie.masterset(North : 3, %[[N3]])
// CHECK: aie.packet_rules(South : 3) {
// CHECK-NEXT: aie.rule(31, 28, %[[N3]])
// CHECK-NEXT: aie.rule(31, 31, %[[N3]])
// The next switchbox bounds the block, so the checks above match only inside
// (0,3)'s switchbox.
// CHECK-LABEL: aie.switchbox(%tile_0_4)
aie.device(npu2) {
  %mem_tile_0_1 = aie.tile(0, 1)
  %shim_noc_tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2)
  %tile_0_3 = aie.tile(0, 3)
  %tile_0_4 = aie.tile(0, 4)
  %tile_0_5 = aie.tile(0, 5)
  %tile_1_2 = aie.tile(1, 2)
  %tile_1_3 = aie.tile(1, 3)
  %tile_1_4 = aie.tile(1, 4)
  %tile_1_5 = aie.tile(1, 5)
  aie.packet_flow(0) {
    aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
    aie.packet_dest<%mem_tile_0_1, DMA : 1>
  }
  aie.packet_flow(28) {
    aie.packet_source<%mem_tile_0_1, South : 2>
    aie.packet_dest<%tile_0_2, TileControl : 0>
    aie.packet_dest<%tile_0_3, TileControl : 0>
    aie.packet_dest<%tile_0_4, TileControl : 0>
    aie.packet_dest<%tile_0_5, TileControl : 0>
    aie.packet_dest<%tile_1_2, TileControl : 0>
    aie.packet_dest<%tile_1_3, TileControl : 0>
    aie.packet_dest<%tile_1_4, TileControl : 0>
    aie.packet_dest<%tile_1_5, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 1, 3, 2, 9, 0, 1, 1, 3, 2, 5, 2, 0, 2, 3, 3, 2, 5, 3, 3, 2, 5, 4, 3, 2, 10, 0, 0, 3, 2, 3, 3, 5, 3, 3, 4, 10, 0, 0, 4, 2, 3, 3, 5, 3, 5, 3, 10, 0, 0, 5, 3, 3, 3, 6, 3, 3, 3, 10, 0, 3, 3, 3, 3, 1, 2, 1, 5, 2, 10, 0, 1, 3, 2, 5, 0, 10, 0, 5, 0, 3, 2, 1, 4, 2, 5, 2, 10, 0, 5, 1, 3, 0, 1, 5, 3, 4, 3, 10, 0, 4, 3, 3, 2, 4, 3, 3, 1>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(27) {
    aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
    aie.packet_dest<%tile_0_2, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 1, 0, 6, 0, 0, 2, 1, 0, 5, 0, 1, 0, 10, 0, 0, 1, 2, 3, 0, 5, 0, 3, 0, 10, 0, 0, 2, 2, 3, 0, 5, 3, 3, 0, 10, 0, 0, 3, 3, 3, 3, 5, 3, 3, 3, 5, 2, 5, 2, 10, 0, 0, 4, 3, 3, 3, 5, 4, 3, 2, 10, 0, 3, 2, 3, 2, 0, 5, 1, 3, 4, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(29) {
    aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
    aie.packet_dest<%tile_0_3, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 1, 0, 6, 0, 0, 2, 1, 0, 5, 0, 1, 0, 10, 0, 0, 1, 2, 3, 0, 5, 0, 3, 0, 10, 0, 0, 2, 2, 3, 0, 5, 3, 3, 0, 10, 0, 0, 3, 3, 3, 3, 5, 3, 3, 3, 5, 2, 5, 2, 10, 0, 0, 4, 3, 3, 3, 5, 4, 3, 2, 10, 0, 3, 2, 3, 2, 0, 5, 1, 3, 4, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(30) {
    aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
    aie.packet_dest<%tile_0_4, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 1, 0, 6, 0, 0, 2, 1, 0, 5, 0, 1, 0, 10, 0, 0, 1, 2, 3, 0, 5, 0, 3, 0, 10, 0, 0, 2, 2, 3, 0, 5, 3, 3, 0, 10, 0, 0, 3, 3, 3, 3, 5, 3, 3, 3, 5, 2, 5, 2, 10, 0, 0, 4, 3, 3, 3, 5, 4, 3, 2, 10, 0, 3, 2, 3, 2, 0, 5, 1, 3, 4, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(31) {
    aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
    aie.packet_dest<%tile_0_5, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 1, 0, 6, 0, 0, 2, 1, 0, 5, 0, 1, 0, 10, 0, 0, 1, 2, 3, 0, 5, 0, 3, 0, 10, 0, 0, 2, 2, 3, 0, 5, 3, 3, 0, 10, 0, 0, 3, 3, 3, 3, 5, 3, 3, 3, 5, 2, 5, 2, 10, 0, 0, 4, 3, 3, 3, 5, 4, 3, 2, 10, 0, 3, 2, 3, 2, 0, 5, 1, 3, 4, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(15) {
    aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
    aie.packet_dest<%shim_noc_tile_0_0, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 1, 0, 6, 0, 0, 2, 1, 0, 5, 0, 1, 0, 10, 0, 0, 1, 2, 3, 0, 5, 0, 3, 0, 10, 0, 0, 2, 2, 3, 0, 5, 3, 3, 0, 10, 0, 0, 3, 3, 3, 3, 5, 3, 3, 3, 5, 2, 5, 2, 10, 0, 0, 4, 3, 3, 3, 5, 4, 3, 2, 10, 0, 3, 2, 3, 2, 0, 5, 1, 3, 4, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(26) {
    aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
    aie.packet_dest<%mem_tile_0_1, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 1, 0, 6, 0, 0, 2, 1, 0, 5, 0, 1, 0, 10, 0, 0, 1, 2, 3, 0, 5, 0, 3, 0, 10, 0, 0, 2, 2, 3, 0, 5, 3, 3, 0, 10, 0, 0, 3, 3, 3, 3, 5, 3, 3, 3, 5, 2, 5, 2, 10, 0, 0, 4, 3, 3, 3, 5, 4, 3, 2, 10, 0, 3, 2, 3, 2, 0, 5, 1, 3, 4, 10, 0>], keep_pkt_header = true, priority_route = true}
}
