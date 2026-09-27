//===- ctrl_pkt_to_dma_merge_sync.mlir -------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// V1 probe (not a supported option): merge-sync=1 replaces each phase's
// per-column awaits with one aiex.npu.sync per run of consecutive columns on
// one shim MM2S channel (column_num = the run's length), then frees every
// chain; merge-sync=2 adds a single-column sync for each column of a run but
// its first (the semantics discriminator). merge-sync=0 is today's emission.

// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true merge-sync=1" --split-input-file | FileCheck %s --check-prefix=M1
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true merge-sync=2" --split-input-file | FileCheck %s --check-prefix=M2
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" --split-input-file -o %t.m0
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true merge-sync=0" --split-input-file -o %t.m00
// RUN: diff %t.m0 %t.m00

// Two columns (0, 1) on MM2S channel 0: every phase pushes both chains, then
// one sync over columns [0, 2), then frees both.
// M1-LABEL: aie.device(npu2)
// M1: %[[T0:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col0_mm2s_chan0 {issue_token = true}
// M1: %[[T1:.*]] = aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col1_mm2s_chan0 {issue_token = true}
// M1-DAG: %[[ONE:.*]] = arith.constant 1 : i32
// M1-DAG: %[[TWO:.*]] = arith.constant 2 : i32
// M1: aiex.npu.sync(%{{.*}}, %{{.*}}, %{{.*}}, %{{.*}}, %[[TWO]], %[[ONE]])
// M1-NEXT: aiex.dma_free_task(%[[T0]])
// M1-NEXT: aiex.dma_free_task(%[[T1]])
// M1-NOT: aiex.dma_await_task

// The discriminator: the merged sync, then one more sync (column 1's), before
// the frees.
// M2-LABEL: aie.device(npu2)
// M2: aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col0_mm2s_chan0
// M2: aiex.dma_start_bd_chain_for {{.*}} for @ctrlpkt_col1_mm2s_chan0
// M2: aiex.npu.sync
// M2-NOT: aiex.dma_free_task
// M2: aiex.npu.sync
// M2-NEXT: aiex.dma_free_task
// M2-NEXT: aiex.dma_free_task
