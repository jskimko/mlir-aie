//===- ctrlpkt_overlay_coverage_tight.mlir ----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Tight control coverage (the default under --reconfig-method=ctrlpkt) on a
// design that occupies column 0 only but whose flows oversubscribe column 0's
// vertical channels, so the router configures relay switchboxes in column 1:
// aiecc covers column 1 too (a remark says why), and the routed overlay reaches
// every tile a control packet writes. --ctrlpkt-overlay-coverage=whole covers
// every column.

// RUN: rm -rf %t && mkdir -p %t/tight %t/whole
// RUN: cd %t/tight && aiecc --get-full-elf --reconfig-method=ctrlpkt --no-progress --dump-intermediates --tmpdir=%t/tight/prj %S/Inputs/ctrlpkt_overlay_spill.mlir 2>&1 | FileCheck %s --check-prefix=REMARK
// RUN: FileCheck %s --check-prefix=TIGHT < %t/tight/prj/input_physical.mlir
// RUN: cd %t/whole && aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-overlay-coverage=whole --no-progress --dump-intermediates --tmpdir=%t/whole/prj %S/Inputs/ctrlpkt_overlay_spill.mlir 2>&1
// RUN: FileCheck %s --check-prefix=WHOLE < %t/whole/prj/input_physical.mlir
// RUN: not aiecc --get-full-elf --reconfig-method=write32 --ctrlpkt-overlay-coverage=tight %S/Inputs/ctrlpkt_overlay_spill.mlir 2>&1 | FileCheck %s --check-prefix=FLOW

// REMARK: tight control coverage: column 1 covered: the router configures it (aie.switchbox in @cfg) outside the columns the designs occupy

// TIGHT: aie.device(npu2) @ctrl_pkt_overlay
// TIGHT-DAG: aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0
// TIGHT-DAG: aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0
// TIGHT-NOT: ctrlpkt_col2_mm2s_chan0

// WHOLE: aie.device(npu2) @ctrl_pkt_overlay
// WHOLE: aie.shim_dma_allocation @ctrlpkt_col7_mm2s_chan0

// FLOW: --ctrlpkt-overlay-coverage requires a control-overlay flow
