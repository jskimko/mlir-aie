//===- column_control_overlay_cover_columns.mlir ---------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true whole-array-control-coverage=false" | FileCheck %s --check-prefix=OCC
// RUN: aie-opt %s -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true whole-array-control-coverage=false cover-columns=1" | FileCheck %s --check-prefix=COVER

// Tight coverage: without whole-array coverage the overlay covers the occupied
// column 0 only; cover-columns adds column 1 (aiecc's tight coverage passes the
// columns its routed result configures outside the occupied ones).

// OCC: aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0
// OCC-NOT: ctrlpkt_col1_mm2s_chan0

// COVER-DAG: aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0
// COVER-DAG: %[[C1R0:.*]] = aie.tile(1, 0)
// COVER-DAG: %[[C1R2:.*]] = aie.tile(1, 2)
// COVER-DAG: aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0(%[[C1R0]], MM2S, 0, <pkt_type = 0, pkt_id = 15>)
// COVER: aie.packet_flow({{.*}}) {
// COVER:   aie.packet_source<%[[C1R0]], DMA : 0>
// COVER:   aie.packet_dest<%[[C1R2]], TileControl : 0>

aie.device(npu1_2col) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_1 = aie.tile(0, 1)
  %tile_0_2 = aie.tile(0, 2)
}
