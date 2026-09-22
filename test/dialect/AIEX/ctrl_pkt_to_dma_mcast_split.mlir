//===- ctrl_pkt_to_dma_mcast_split.mlir -------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=false" | FileCheck %s --check-prefix=SERIAL
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=PARALLEL

// A shim control transfer is ONE TLAST-delimited stream packet, routed in full
// by its first header, so it must hold packets of one destination: the same
// tile AND the same routing id. Under column multicast the dedup leaves a
// group representative's block as its common packets on the spare multicast
// id followed by its own residual on its native id -- same tile ADDRESS,
// different destination set. Both lowerings must split that block at the id
// boundary; merged, the representative's residual would ride behind the
// multicast header and be written to every member of the group.
//
// Tile (0,2), address `col<<25 | row<<20 | offset` (npu2): offsets 0x0 and
// 0x4 -> 2097152 and 2097156. Two packets on multicast id 28, then two on the
// tile's own id; each packet is 1 data word + 2 header words = 3 words, so the
// id boundary is at word 6.

// SERIAL-LABEL: aie.runtime_sequence @m
// SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 0][1, 1, 1, 6][0, 0, 0, 1])
// SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 6][1, 1, 1, 6][0, 0, 0, 1])
// SERIAL-NOT: aiex.npu.dma_memcpy_nd

// PARALLEL: aie.bd_chain @{{.*}}(%{{.*}}: memref<?xi32>) {
// PARALLEL:   aie.dma_bd(%{{.*}} : memref<?xi32> offset = 0 len = 6)
// PARALLEL:   aie.next_bd ^{{.*}}
// PARALLEL:   aie.dma_bd(%{{.*}} : memref<?xi32> offset = 6 len = 6)
// PARALLEL:   aie.end

aie.device(npu2) {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 1>, mcast_pkt_id = 28 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2097156 : ui32, data = array<i32: 2>, mcast_pkt_id = 28 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 3>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2097156 : ui32, data = array<i32: 4>, opcode = 0 : i32, stream_id = 0 : i32}
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
