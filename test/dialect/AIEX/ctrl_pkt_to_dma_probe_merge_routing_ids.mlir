//===- ctrl_pkt_to_dma_probe_merge_routing_ids.mlir --------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// probe-merge-routing-ids (an E3 falsifier probe, not a supported option)
// drops the routing id from the BD key. On ctrl_pkt_to_dma_mcast_split's block
// (two packets on multicast id 28, then two on the tile's own id) both
// lowerings then emit ONE 12-word transfer, so the residual rides behind the
// multicast header; the default splits at word 6.

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=false probe-merge-routing-ids=true" | FileCheck %s --check-prefix=SERIAL
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true probe-merge-routing-ids=true" | FileCheck %s --check-prefix=PARALLEL
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=DEFAULT

// SERIAL-LABEL: aie.runtime_sequence @m
// SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 0][1, 1, 1, 12][0, 0, 0, 1])
// SERIAL-NOT: aiex.npu.dma_memcpy_nd

// PARALLEL: aie.bd_chain @{{.*}}(%{{.*}}: memref<?xi32>) {
// PARALLEL-NEXT:   aie.dma_bd(%{{.*}} : memref<?xi32> offset = 0 len = 12)
// PARALLEL-NEXT:   aie.end

// DEFAULT: aie.dma_bd(%{{.*}} : memref<?xi32> offset = 0 len = 6)
// DEFAULT: aie.dma_bd(%{{.*}} : memref<?xi32> offset = 6 len = 6)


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
