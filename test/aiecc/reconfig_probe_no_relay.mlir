//===- reconfig_probe_no_relay.mlir -----------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// --ctrlpkt-probe-no-relay (a D3 ablation probe, not a supported option) keeps
// a packetized single-hop shim -> core leg as the bare packet leg. Fixture:
// reconfig_idiomatic_twochannel.mlir (two circuit shim inputs, both direct to
// the core): the default confines the packetized @in1 to the shim hop with a
// memtile relay (@in1_relay, a circuit memtile -> core flow); the probe leaves
// the packet flow running shim -> core.

// RUN: rm -rf %t_def %t_probe && mkdir -p %t_def %t_probe
// RUN: cd %t_def && aiecc --get-full-elf --reconfig-method=ctrlpkt --get-input-with-addresses --tmpdir=%t_def %S/Inputs/reconfig_idiomatic_twochannel.mlir
// RUN: cd %t_probe && aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-probe-no-relay --get-input-with-addresses --tmpdir=%t_probe %S/Inputs/reconfig_idiomatic_twochannel.mlir
// RUN: FileCheck %s --check-prefix=DEF --input-file=%t_def/input_with_addresses.mlir
// RUN: FileCheck %s --check-prefix=PROBE --input-file=%t_probe/input_with_addresses.mlir

// DEF: aie.packet_flow(0) {
// DEF-NEXT: aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
// DEF-NEXT: aie.packet_dest<%mem_tile_0_1, DMA : 0>
// DEF: in1_relay_cons_buff_0
// PROBE-NOT: in1_relay
// PROBE: aie.packet_flow(0) {
// PROBE-NEXT: aie.packet_source<%shim_noc_tile_0_0, DMA : 0>
// PROBE-NEXT: aie.packet_dest<%tile_0_2, DMA : 1>
// PROBE-NOT: in1_relay
