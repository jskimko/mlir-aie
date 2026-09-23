//===- pathfinder_packet_own_fanout.mlir ----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// A tree's own fan-out and its group-mates share a cell without consuming
// circuit capacity. The pinned tree of id 27 fans out of (0,2) South:2 to
// both TileControl:0 and North:5; the pinned tree of id 28, in the same packet
// group (both end at (0,3) TileControl:0), also uses the cell
// (0,2) South:2 -> North:5. The second branch of id 27 out of South:2 is the
// same flow's id, not a same-id collision, so that cell costs one channel for
// the whole group and routing succeeds.

// RUN: aie-opt --aie-create-pathfinder-flows %s | FileCheck %s
// The shared cell: (0,2) South:2 -> North:5 carries both ids; id 27 also fans
// out to TileControl:0 from the same slave port.
// CHECK-LABEL: aie.switchbox(%tile_0_2)
// CHECK-DAG: %[[A28:[0-9]+]] = aie.amsel<5> (0)
// CHECK-DAG: %[[A27:[0-9]+]] = aie.amsel<5> (3)
// CHECK-DAG: aie.masterset(North : 5, %[[A28]], %[[A27]])
// CHECK-DAG: aie.masterset(TileControl : 0, %[[A27]])
// CHECK: aie.packet_rules(South : 2) {
// CHECK-NEXT: aie.rule(31, 28, %[[A28]])
// CHECK-NEXT: aie.rule(31, 27, %[[A27]])
// CHECK-NEXT: {{^ *}}}
// CHECK-LABEL: aie.switchbox(%tile_0_3)
aie.device(npu2) {
  %t00 = aie.tile(0, 0)
  %t01 = aie.tile(0, 1)
  %t02 = aie.tile(0, 2)
  %t03 = aie.tile(0, 3)
  aie.packet_flow(27) {
    aie.packet_source<%t00, DMA : 0>
    aie.packet_dest<%t02, TileControl : 0>
    aie.packet_dest<%t03, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 1, 0, 4, 0, 0, 1, 1, 0, 5, 2, 0, 1, 1, 3, 2, 5, 2, 0, 2, 2, 3, 2, 10, 0, 3, 2, 5, 5, 0, 3, 1, 3, 5, 10, 0>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(28) {
    aie.packet_source<%t00, South : 4>
    aie.packet_dest<%t03, TileControl : 0>
  } {ctrl_pkt_pinned_route = [array<i32: 0, 0, 3, 4, 4, 0, 0, 1, 3, 4, 5, 2, 0, 1, 1, 3, 2, 5, 2, 0, 2, 1, 3, 2, 5, 5, 0, 3, 1, 3, 5, 10, 0>], keep_pkt_header = true, priority_route = true}
}
