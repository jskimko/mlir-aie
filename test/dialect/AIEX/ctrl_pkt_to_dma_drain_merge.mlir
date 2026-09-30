//===- ctrl_pkt_to_dma_drain_merge.mlir -------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Drain merge (drain-merge, on by default): under span the rest chains that
// would wait for the prefix batches ride the first batch, so the phase's drain
// disappears, but only when no rest chain writes an address a prefix writes
// (all or nothing per phase); otherwise the phase keeps its drain with a
// remark. drain-merge=false is the ablation: every drain stays.

// The input's rest chain writes tile (1,3), which is not a member of the
// prefix's multicast group (only tile (0,2) is stamped): no shared write, so it
// merges by default. A copy whose rest writes the member tile (0,2) at the
// prefix's own address is refused and keeps the drain.
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=MERGE
// RUN: sed 's/address = 36700160/address = 2097152/' %S/ctrl_pkt_to_dma_prefix_rest_column.mlir | aie-opt -aie-ctrl-packet-to-dma="parallel-shims=true" 2>&1 | FileCheck %s --check-prefix=KEEP
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true drain-merge=false" | FileCheck %s --check-prefix=OFF
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" -o %t.a
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true drain-merge=true" -o %t.b
// RUN: diff %t.a %t.b
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true drain-merge=false" -o %t.c
// RUN: not diff %t.a %t.c

// KEEP: remark: drain-merge: a rest chain writes an address a prefix writes; the phase keeps its drain
// KEEP: %[[P:.*]] = aiex.dma_start_bd_chain_for
// KEEP-NEXT: aiex.dma_await_task(%[[P]])
// KEEP-NEXT: %[[R:.*]] = aiex.dma_start_bd_chain_for
// KEEP-NEXT: aiex.dma_await_task(%[[R]])

// Default, no shared write: the prefix chain (column 0) and the rest chain (column 1)
// are pushed together, then both awaited.
// MERGE: %[[P:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col0_mm2s_chan0
// MERGE-NEXT: %[[R:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col1_mm2s_chan0
// MERGE-NEXT: aiex.dma_await_task(%[[P]])
// MERGE-NEXT: aiex.dma_await_task(%[[R]])

// drain-merge=false: the rest chain waits for the prefix's drain.
// OFF: %[[P:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col0_mm2s_chan0
// OFF-NEXT: aiex.dma_await_task(%[[P]])
// OFF-NEXT: %[[R:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col1_mm2s_chan0
// OFF-NEXT: aiex.dma_await_task(%[[R]])
