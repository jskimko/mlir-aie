//===- reconfig_probe_autopacketize_most.mlir -------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// --ctrlpkt-probe-autopacketize-most (a D2 ablation probe, not a supported
// option) packetizes the shim-ingress leg with the MOST consumers instead of
// the fewest. Fixture: reconfig_idiomatic_twochannel.mlir (two circuit shim
// inputs of equal fan-out and traffic on column 0): the default packetizes
// the trailing leg @in1, the probe the other one, @in0. Default off: without
// the flag the log is the default's; with it, only the choice of leg moves.

// RUN: rm -rf %t_def %t_probe && mkdir -p %t_def %t_probe
// RUN: cd %t_def && aiecc --get-full-elf --reconfig-method=ctrlpkt --get-input-with-addresses --tmpdir=%t_def --verbose %S/Inputs/reconfig_idiomatic_twochannel.mlir 2>&1 | FileCheck %s --check-prefix=DEF
// RUN: cd %t_probe && aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-probe-autopacketize-most --get-input-with-addresses --tmpdir=%t_probe --verbose %S/Inputs/reconfig_idiomatic_twochannel.mlir 2>&1 | FileCheck %s --check-prefix=PROBE
// RUN: FileCheck %s --check-prefix=DEFMLIR --input-file=%t_def/input_with_addresses.mlir
// RUN: FileCheck %s --check-prefix=PROBEMLIR --input-file=%t_probe/input_with_addresses.mlir

// DEF: warning: auto-packetized objectFifo 'in1' on column 0
// DEF-NOT: auto-packetized objectFifo 'in0'
// PROBE: warning: auto-packetized objectFifo 'in0' on column 0
// PROBE-NOT: auto-packetized objectFifo 'in1'

// The packet flow follows the packetized leg (both legs are relayed through the
// memtile, so only the leg named in the relay changes).
// DEFMLIR: aie.shim_dma_allocation @in1_shim_alloc(%shim_noc_tile_0_0, MM2S, 0, <pkt_type = 0, pkt_id = 0>)
// PROBEMLIR: aie.shim_dma_allocation @in0_shim_alloc(%shim_noc_tile_0_0, MM2S, 0, <pkt_type = 0, pkt_id = 0>)
