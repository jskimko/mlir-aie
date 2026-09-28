//===- ctrl_pkt_to_dma_probe_merge_tiles.mlir --------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// probe-merge-tiles (an E3 falsifier probe, not a supported option) lets one
// control BD carry several tiles. On ctrl_pkt_to_dma_parallel_shims's first
// design each column's two config tiles (rows 2 and 3, 3 words each) then share
// ONE 6-word BD, which the switch routes whole to the first tile; the default
// keeps one BD per tile.

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true probe-merge-tiles=true" | FileCheck %s --check-prefix=PROBE
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=DEFAULT

// PROBE: aie.bd_chain @{{.*}}(%{{.*}}: memref<?xi32>) {
// PROBE-NEXT:   aie.dma_bd(%{{.*}} : memref<?xi32> offset = 0 len = 6)
// PROBE-NEXT:   aie.end

// DEFAULT: aie.bd_chain @{{.*}}(%{{.*}}: memref<?xi32>) {
// DEFAULT-NEXT:   aie.dma_bd(%{{.*}} : memref<?xi32> offset = 0 len = 3)
// DEFAULT-NEXT:   aie.next_bd


aie.device(npu2) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2301952 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
