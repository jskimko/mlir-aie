//===- amsel_exhausted_arbiter.mlir ----------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Four heterogeneous multicast groups: at tile (1,3) one overlap component
// needs five destination sets, more than an arbiter's four msels, so the
// pass reports the exhausted arbiter and fails cleanly, without a crash.

// RUN: not aie-opt --aie-create-pathfinder-flows %s 2>&1 | FileCheck %s
// CHECK: arbiter {{[0-9]+}} has used up all its msels
// CHECK-NOT: Stack dump

module {
  aie.device(npu2) {
    %t0_0 = aie.tile(0, 0)
    %t0_1 = aie.tile(0, 1)
    %t0_2 = aie.tile(0, 2)
    %t0_3 = aie.tile(0, 3)
    %t0_4 = aie.tile(0, 4)
    %t0_5 = aie.tile(0, 5)
    %t1_0 = aie.tile(1, 0)
    %t1_1 = aie.tile(1, 1)
    %t1_2 = aie.tile(1, 2)
    %t1_3 = aie.tile(1, 3)
    %t1_4 = aie.tile(1, 4)
    %t1_5 = aie.tile(1, 5)
    %t2_0 = aie.tile(2, 0)
    %t2_1 = aie.tile(2, 1)
    %t2_2 = aie.tile(2, 2)
    %t2_3 = aie.tile(2, 3)
    %t2_4 = aie.tile(2, 4)
    %t2_5 = aie.tile(2, 5)
    %t3_0 = aie.tile(3, 0)
    %t3_1 = aie.tile(3, 1)
    %t3_2 = aie.tile(3, 2)
    %t3_3 = aie.tile(3, 3)
    %t3_4 = aie.tile(3, 4)
    %t3_5 = aie.tile(3, 5)
    aie.packet_flow(15) { aie.packet_source<%t0_0, DMA : 0> aie.packet_dest<%t0_0, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(26) { aie.packet_source<%t0_0, DMA : 0> aie.packet_dest<%t0_1, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(27) { aie.packet_source<%t0_0, DMA : 0> aie.packet_dest<%t0_2, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(29) { aie.packet_source<%t0_0, DMA : 0> aie.packet_dest<%t0_3, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(30) { aie.packet_source<%t0_0, DMA : 0> aie.packet_dest<%t0_4, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(31) { aie.packet_source<%t0_0, DMA : 0> aie.packet_dest<%t0_5, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(15) { aie.packet_source<%t1_0, DMA : 0> aie.packet_dest<%t1_0, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(26) { aie.packet_source<%t1_0, DMA : 0> aie.packet_dest<%t1_1, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(27) { aie.packet_source<%t1_0, DMA : 0> aie.packet_dest<%t1_2, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(29) { aie.packet_source<%t1_0, DMA : 0> aie.packet_dest<%t1_3, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(30) { aie.packet_source<%t1_0, DMA : 0> aie.packet_dest<%t1_4, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(31) { aie.packet_source<%t1_0, DMA : 0> aie.packet_dest<%t1_5, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(15) { aie.packet_source<%t2_0, DMA : 0> aie.packet_dest<%t2_0, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(26) { aie.packet_source<%t2_0, DMA : 0> aie.packet_dest<%t2_1, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(27) { aie.packet_source<%t2_0, DMA : 0> aie.packet_dest<%t2_2, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(29) { aie.packet_source<%t2_0, DMA : 0> aie.packet_dest<%t2_3, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(30) { aie.packet_source<%t2_0, DMA : 0> aie.packet_dest<%t2_4, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(31) { aie.packet_source<%t2_0, DMA : 0> aie.packet_dest<%t2_5, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(15) { aie.packet_source<%t3_0, DMA : 0> aie.packet_dest<%t3_0, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(26) { aie.packet_source<%t3_0, DMA : 0> aie.packet_dest<%t3_1, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(27) { aie.packet_source<%t3_0, DMA : 0> aie.packet_dest<%t3_2, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(29) { aie.packet_source<%t3_0, DMA : 0> aie.packet_dest<%t3_3, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(30) { aie.packet_source<%t3_0, DMA : 0> aie.packet_dest<%t3_4, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(31) { aie.packet_source<%t3_0, DMA : 0> aie.packet_dest<%t3_5, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(13) { aie.packet_source<%t0_0, DMA : 1> aie.packet_dest<%t0_2, TileControl : 0> aie.packet_dest<%t0_3, TileControl : 0> aie.packet_dest<%t0_4, TileControl : 0> aie.packet_dest<%t0_5, TileControl : 0> aie.packet_dest<%t1_2, TileControl : 0> aie.packet_dest<%t1_3, TileControl : 0> aie.packet_dest<%t1_4, TileControl : 0> aie.packet_dest<%t1_5, TileControl : 0> aie.packet_dest<%t2_2, TileControl : 0> aie.packet_dest<%t2_3, TileControl : 0> aie.packet_dest<%t2_4, TileControl : 0> aie.packet_dest<%t2_5, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(8) { aie.packet_source<%t0_0, DMA : 1> aie.packet_dest<%t0_2, TileControl : 0> aie.packet_dest<%t0_3, TileControl : 0> aie.packet_dest<%t0_4, TileControl : 0> aie.packet_dest<%t0_5, TileControl : 0> aie.packet_dest<%t3_2, TileControl : 0> aie.packet_dest<%t3_3, TileControl : 0> aie.packet_dest<%t3_4, TileControl : 0> aie.packet_dest<%t3_5, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(5) { aie.packet_source<%t0_0, DMA : 1> aie.packet_dest<%t1_2, TileControl : 0> aie.packet_dest<%t1_3, TileControl : 0> aie.packet_dest<%t2_2, TileControl : 0> aie.packet_dest<%t2_3, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(25) { aie.packet_source<%t0_0, DMA : 1> aie.packet_dest<%t2_2, TileControl : 0> aie.packet_dest<%t2_3, TileControl : 0> aie.packet_dest<%t2_4, TileControl : 0> aie.packet_dest<%t2_5, TileControl : 0> } {keep_pkt_header = true, priority_route = true}
  }
}
