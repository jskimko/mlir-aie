//===- ctrl_pkt_to_dma_merge_post_prefix.mlir ------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// S2 probe (not a supported option): merge-post-prefix pushes the rest chains
// that would wait for the prefix batches with the first batch, so the phase's
// post-prefix epoch disappears. Off, today's emission is unchanged.

// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true merge-post-prefix=true" | FileCheck %s --check-prefix=S2
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=OFF
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" -o %t.a
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true merge-post-prefix=false" -o %t.b
// RUN: diff %t.a %t.b

// The prefix chain (column 0) and the rest chain (column 1) are pushed
// together, then both awaited.
// S2: %[[P:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col0_mm2s_chan0
// S2-NEXT: %[[R:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col1_mm2s_chan0
// S2-NEXT: aiex.dma_await_task(%[[P]])
// S2-NEXT: aiex.dma_await_task(%[[R]])

// Default: the rest chain waits for the prefix's drain.
// OFF: %[[P:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col0_mm2s_chan0
// OFF-NEXT: aiex.dma_await_task(%[[P]])
// OFF-NEXT: %[[R:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col1_mm2s_chan0
// OFF-NEXT: aiex.dma_await_task(%[[R]])
