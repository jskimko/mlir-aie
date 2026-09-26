//===- ctrl_pkt_to_dma_enable_waves.mlir ------------------------------===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true enable-waves=2" | FileCheck %s
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true enable-waves=0" | FileCheck %s --check-prefix=ONE
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true enable-waves=8" | FileCheck %s --check-prefix=EIGHT

// M0 probe (enable-waves): a four-column copy of
// ctrl_pkt_to_dma_parallel_shims.mlir case 1 (enables on columns 0-3, one
// config chain per column, one enable chain per column, one teardown chain
// per column -- 4 `dma_start_bd_chain_for` + 4 `dma_await_task` per phase, 12
// of each over the whole sequence).
//
// Addresses are `col<<25 | row<<20 | offset` (npu2: columnShift=25,
// rowShift=20). Config at offset 0x0, enable (Core_Control, data bit0=1) at
// offset 0x32000, teardown (NOT a core-enable: offset != 0x32000) at 0x200.

// Config phase (unaffected by the probe): the leading run before any enable,
// so its own push/await count (4 + 4) is unambiguous here -- nothing else has
// been matched yet. (review r1-exec I4: a bare count is only safe where its
// position disambiguates which phase it is counting.)
// CHECK-LABEL: aie.device(npu2) @enable_waves
// CHECK: aie.runtime_sequence @m
// CHECK-COUNT-4: aiex.dma_start_bd_chain_for
// CHECK-COUNT-4: aiex.dma_await_task
// enable-waves=2: the enable phase in two drained waves of consecutive
// columns -- (push col0, push col1, await, await) then (push col2, push
// col3, await, await). Matched line by line (column-specific), which a bare
// count could not distinguish from config's identical-shaped 4 pushes.
// CHECK-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// CHECK-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col1_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col2_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// CHECK-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col3_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: arith.constant 42
// Teardown phase (also unaffected): the only remaining pushes/awaits, so its
// count (4 + 4) is unambiguous too -- total over the whole sequence is 12
// pushes and 12 awaits, same as with enable-waves=0 below.
// CHECK-COUNT-4: aiex.dma_start_bd_chain_for
// CHECK-COUNT-4: aiex.dma_await_task
// CHECK-NOT: aiex.dma_start_bd_chain_for
// CHECK-NOT: aiex.dma_await_task
// CHECK: arith.constant 43

// enable-waves=0 (today's behavior): the enable phase as ONE group, four
// pushes then four awaits, matched line by line right after the config
// phase's awaits.
// ONE-LABEL: aie.device(npu2) @enable_waves
// ONE: aie.runtime_sequence @m
// ONE-COUNT-4: aiex.dma_start_bd_chain_for
// ONE-COUNT-4: aiex.dma_await_task
// ONE-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// ONE-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col1_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// ONE-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col2_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// ONE-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col3_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// ONE-NEXT: aiex.dma_await_task
// ONE-NEXT: aiex.dma_await_task
// ONE-NEXT: aiex.dma_await_task
// ONE-NEXT: aiex.dma_await_task
// ONE-NEXT: arith.constant 42
// ONE-COUNT-4: aiex.dma_start_bd_chain_for
// ONE-COUNT-4: aiex.dma_await_task
// ONE-NOT: aiex.dma_start_bd_chain_for
// ONE-NOT: aiex.dma_await_task
// ONE: arith.constant 43

// enable-waves=8: W is capped at the column count (4) -- four waves of one
// column each (push, await) x4.
// EIGHT-LABEL: aie.device(npu2) @enable_waves
// EIGHT: aie.runtime_sequence @m
// EIGHT-COUNT-4: aiex.dma_start_bd_chain_for
// EIGHT-COUNT-4: aiex.dma_await_task
// EIGHT-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// EIGHT-NEXT: aiex.dma_await_task
// EIGHT-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col1_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// EIGHT-NEXT: aiex.dma_await_task
// EIGHT-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col2_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// EIGHT-NEXT: aiex.dma_await_task
// EIGHT-NEXT: aiex.dma_start_bd_chain_for @{{.*}}(%{{.*}}) : (memref<?xi32>) for {{.*}}@ctrlpkt_col3_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// EIGHT-NEXT: aiex.dma_await_task
// EIGHT-NEXT: arith.constant 42

aie.device(npu2) @enable_waves {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_2_0 = aie.tile(2, 0)
  %tile_2_2 = aie.tile(2, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_2_3 = aie.tile(2, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_3_0 = aie.tile(3, 0)
  %tile_3_2 = aie.tile(3, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_3_3 = aie.tile(3, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 69206016 : ui32, data = array<i32: 300>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 70254592 : ui32, data = array<i32: 301>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 102760448 : ui32, data = array<i32: 400>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 103809024 : ui32, data = array<i32: 401>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2301952 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 69410816 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 102965248 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35652096 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 69206528 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 102760960 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col2_mm2s_chan0 (%tile_2_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col3_mm2s_chan0 (%tile_3_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
