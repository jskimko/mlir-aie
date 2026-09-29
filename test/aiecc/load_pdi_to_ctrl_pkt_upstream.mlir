//===- load_pdi_to_ctrl_pkt_upstream.mlir -----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// Bare --load-pdi-to-ctrl-pkt is the #3332 drop-in: every load_pdi becomes an
// overlay reload plus control packets, and the reload resets the array, so no
// self-clear teardown is emitted (self-clear belongs to the resident-overlay
// --reconfig-method folds). Upstream's own two-configure design, with both
// load_pdis in one runtime-sequence block, must compile.

// RUN: rm -rf %t && mkdir -p %t && cd %t
// RUN: aiecc --no-progress --get-full-elf --load-pdi-to-ctrl-pkt --get-ctrlpkt --dump-intermediates --tmpdir=%t/prj %S/../npu-xrt/reconfigure_loadpdi/aie.mlir
// RUN: FileCheck %s --input-file=%t/prj/npu_expanded.mlir

// CHECK:     aiex.npu.load_pdi {device_ref = @ctrl_pkt_overlay
// CHECK:     aiex.npu.load_pdi {device_ref = @ctrl_pkt_overlay_copy
// CHECK-NOT: selfclear_
