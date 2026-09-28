//===- ctrl_pkt_to_dma_column_seq.mlir -------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// T12 measurement probe (not a supported option): column-seq delivers every
// phase's column chains one column at a time, each pushed and awaited before
// the next column's. The BDs and awaits are those of the default emission;
// only the lanes stop overlapping. Input: the split-await test's designs
// (@split_plain: column 0 config rows 2-4, enables rows 2-3, teardown rows 2-3;
// column 1 config rows 2-3, enable row 2, teardown row 2).

// RUN: aie-opt %S/ctrl_pkt_to_dma_split_await.mlir -aie-ctrl-packet-to-dma="parallel-shims=true column-seq=true" --split-input-file 2>/dev/null | FileCheck %s --check-prefix=CS
// RUN: aie-opt %S/ctrl_pkt_to_dma_split_await.mlir -aie-ctrl-packet-to-dma="parallel-shims=true column-seq=true split-await=2" --split-input-file 2>/dev/null | FileCheck %s --check-prefix=CS2
// Off is the default emission, byte for byte:
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" --split-input-file -o %t.d
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true column-seq=false" --split-input-file -o %t.f
// RUN: diff %t.d %t.f

// Each phase: column 0's chain, awaited, then column 1's, awaited.
// CS-LABEL: aie.device(npu2) @split_plain
// CS: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// CS-NEXT: aiex.dma_await_task
// CS-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// CS-NEXT: aiex.dma_await_task
// CS-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// CS-NEXT: aiex.dma_await_task
// CS-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// CS-NEXT: aiex.dma_await_task
// CS-NEXT: arith.constant 42
// CS-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// CS-NEXT: aiex.dma_await_task
// CS-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// CS-NEXT: aiex.dma_await_task
// CS-NEXT: arith.constant 43

// With split-await=2 the column order is outer: column 0's two config
// sub-chains, then column 1's two.
// CS2-LABEL: aie.device(npu2) @split_plain
// CS2: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// CS2-NEXT: aiex.dma_await_task
// CS2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// CS2-NEXT: aiex.dma_await_task
// CS2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// CS2-NEXT: aiex.dma_await_task
// CS2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// CS2-NEXT: aiex.dma_await_task
