//===- ctrl_pkt_to_dma_merge_post_prefix.mlir ------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// S2 probe (not a supported option): merge-post-prefix pushes the rest chains
// that would wait for the prefix batches with the first batch, so the phase's
// post-prefix epoch disappears, but only when no rest chain writes an address
// a prefix writes (all or nothing per phase); otherwise the phase keeps its
// epoch with a remark. Off, today's emission is unchanged.

// The input's rest chain writes tile (1,3), which is not a member of the
// prefix's multicast group (only tile (0,2) is stamped): no shared write, so it
// merges. A copy whose rest writes the member tile (0,2) at the prefix's own
// address is refused and keeps the default emission.
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true merge-post-prefix=true" | FileCheck %s --check-prefix=S2
// RUN: sed 's/address = 36700160/address = 2097152/' %S/ctrl_pkt_to_dma_prefix_rest_column.mlir | aie-opt -aie-ctrl-packet-to-dma="parallel-shims=true merge-post-prefix=true" 2>&1 | FileCheck %s --check-prefix=KEEP
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=OFF
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" -o %t.a
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true merge-post-prefix=false" -o %t.b
// RUN: diff %t.a %t.b

// KEEP: remark: merge-post-prefix: a rest chain writes an address a prefix writes
// KEEP: %[[P:.*]] = aiex.dma_start_bd_chain_for
// KEEP-NEXT: aiex.dma_await_task(%[[P]])
// KEEP-NEXT: %[[R:.*]] = aiex.dma_start_bd_chain_for
// KEEP-NEXT: aiex.dma_await_task(%[[R]])

// No shared write: the prefix chain (column 0) and the rest chain (column 1)
// are pushed together, then both awaited.
// S2: %[[P:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col0_mm2s_chan0
// S2-NEXT: %[[R:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col1_mm2s_chan0
// S2-NEXT: aiex.dma_await_task(%[[P]])
// S2-NEXT: aiex.dma_await_task(%[[R]])

// Default: the rest chain waits for the prefix's drain.
// OFF: %[[P:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col0_mm2s_chan0
// OFF-NEXT: aiex.dma_await_task(%[[P]])
// OFF-NEXT: %[[R:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col1_mm2s_chan0
// OFF-NEXT: aiex.dma_await_task(%[[R]])
