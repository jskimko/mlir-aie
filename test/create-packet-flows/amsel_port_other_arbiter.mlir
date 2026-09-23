//===- amsel_port_other_arbiter.mlir ---------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Three data packet flows from one shim DMA (one routing tree): id 1 leaves
// the shim switch North, id 2 East, id 3 both. Data flows take amsels in id
// order, so ids 1 and 2 bind North and East to different arbiters before id 3
// is assigned; a master port listens to one arbiter, so id 3 cannot reach
// both, and the pass reports the unreachable port.

// RUN: not aie-opt --aie-create-pathfinder-flows %s 2>&1 | FileCheck %s
// CHECK: cannot reach master port

aie.device(npu2) {
  %t00 = aie.tile(0, 0)
  %t10 = aie.tile(1, 0)
  %t01 = aie.tile(0, 1)
  aie.packet_flow(1) { aie.packet_source<%t00, DMA : 0> aie.packet_dest<%t01, DMA : 0> }
  aie.packet_flow(2) { aie.packet_source<%t00, DMA : 0> aie.packet_dest<%t10, DMA : 0> }
  aie.packet_flow(3) { aie.packet_source<%t00, DMA : 0> aie.packet_dest<%t01, DMA : 0> aie.packet_dest<%t10, DMA : 0> }
}
