//===- control_multicast_spare_avoids_data_id.mlir -------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The column multicast SPARE id must avoid not just the controlled tiles'
// controller_ids but EVERY aie.packet_flow id in the device: packet_flow $ID is
// one flat space shared by control AND data flows, and under shim-channel
// sharing a control flow and a data flow can key on the same physical
// (tile,port). The picker takes the free id >= 7 that splits the controlled
// column's id cluster {15, 26, 27, 29, 30, 31} least (every id with bit 3
// clear costs one cube; ties go to the highest) and would choose 23 here; a
// pre-existing DATA aie.packet_flow already claims 23, so the picker (it walks
// every packet_flow and excludes its id) must skip it and land on 22.

// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true whole-array-control-coverage=false multicast=column" | FileCheck %s

// The multicast group id (stamp) skips the planted data id 23 and is 22. Only the
// REAL reconfiguration cores (rows 2,3, which carry an aie.core) are stamped;
// coverage padding rows are not folded.
// CHECK: aie.tile(0, 3) {ctrl_pkt_mcast_group = 22 : i32
// CHECK-NOT: ctrl_pkt_mcast_group = 23 : i32
// The planted data flow is preserved untouched:
// CHECK: aie.packet_flow(23) {
// CHECK-NEXT: aie.packet_source<%tile_0_2, DMA : 0>
// CHECK-NEXT: aie.packet_dest<%tile_0_3, DMA : 0>
// The multicast delivery flow (and its shim alloc) ride the spare id 22:
// CHECK: aie.packet_flow(22) {
// CHECK-NEXT: aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
// CHECK-NEXT: aie.packet_dest<%tile_0_2, TileControl : 0>
// CHECK: aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0(%shim_noc_tile_0_0, MM2S, 0, <pkt_type = 0, pkt_id = 22>)

aie.device(npu2) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2)
  %tile_0_3 = aie.tile(0, 3)
  // Real reconfiguration cores so the column multicast group forms.
  %core_0_2 = aie.core(%tile_0_2) { aie.end }
  %core_0_3 = aie.core(%tile_0_3) { aie.end }
  aie.packet_flow(23) {
    aie.packet_source<%tile_0_2, DMA : 0>
    aie.packet_dest<%tile_0_3, DMA : 0>
  }
}
