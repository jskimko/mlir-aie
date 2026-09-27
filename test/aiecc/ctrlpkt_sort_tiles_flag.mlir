//===- ctrlpkt_sort_tiles_flag.mlir ----------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// K1 (cleanup spec; FK1). --ctrlpkt-sort-tiles=auto is today's rule -- the
// tile sort runs under shim-parallel delivery or multicast only -- so a serial
// `off` build with `auto` is identical to one without the flag. `on` sorts under
// serial delivery too: its control payload is the sorted stream a shim-parallel
// build ships, while the unsorted serial payload differs from it, and it stays
// serial (no BD-chain push). (The peano requirement above is because the
// fixture compiles its cores, as every aiecc test of this suite that builds
// a full ELF does.)

// RUN: rm -rf %t && mkdir -p %t
// RUN: aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-parallel-shims=false --dump-intermediates --full-elf-name=%t/unset.elf --tmpdir=%t/unset.prj --output-dir=%t/unset_out %S/Inputs/reconfig_twodevice_a.mlir %S/Inputs/reconfig_twodevice_b.mlir
// RUN: aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-parallel-shims=false --ctrlpkt-sort-tiles=auto --dump-intermediates --full-elf-name=%t/auto.elf --tmpdir=%t/auto.prj --output-dir=%t/auto_out %S/Inputs/reconfig_twodevice_a.mlir %S/Inputs/reconfig_twodevice_b.mlir
// RUN: aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-parallel-shims=false --ctrlpkt-sort-tiles=on --dump-intermediates --full-elf-name=%t/on.elf --tmpdir=%t/on.prj --output-dir=%t/on_out %S/Inputs/reconfig_twodevice_a.mlir %S/Inputs/reconfig_twodevice_b.mlir
// RUN: aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --dump-intermediates --full-elf-name=%t/par.elf --tmpdir=%t/par.prj --output-dir=%t/par_out %S/Inputs/reconfig_twodevice_a.mlir %S/Inputs/reconfig_twodevice_b.mlir

// FK1: `auto` changes neither the instructions nor the payload.
// RUN: cmp %t/unset.prj/npu_insts_full_elf_main_configs_1.bin %t/auto.prj/npu_insts_full_elf_main_configs_1.bin
// RUN: cmp %t/unset.prj/npu_insts_full_elf_main_configs_2.bin %t/auto.prj/npu_insts_full_elf_main_configs_2.bin
// RUN: cmp %t/unset.prj/full_elf_main_configs_1.ctrlpkt.bin %t/auto.prj/full_elf_main_configs_1.ctrlpkt.bin
// RUN: cmp %t/unset.prj/full_elf_main_configs_2.ctrlpkt.bin %t/auto.prj/full_elf_main_configs_2.ctrlpkt.bin

// `on`: the serial payload is the sorted stream the shim-parallel build ships ...
// RUN: cmp %t/on.prj/full_elf_main_configs_1.ctrlpkt.bin %t/par.prj/full_elf_main_configs_1.ctrlpkt.bin
// RUN: cmp %t/on.prj/full_elf_main_configs_2.ctrlpkt.bin %t/par.prj/full_elf_main_configs_2.ctrlpkt.bin
// ... and not the unsorted one (the fixture's stream is not already sorted).
// RUN: not cmp -s %t/unset.prj/full_elf_main_configs_1.ctrlpkt.bin %t/on.prj/full_elf_main_configs_1.ctrlpkt.bin

// `on` stays serial.
// RUN: FileCheck %s --check-prefix=SERIAL --input-file=%t/on.prj/ctrlpkt_to_dma.mlir
// SERIAL-NOT: aiex.dma_start_bd_chain_for
// SERIAL: aiex.npu.dma_memcpy_nd
// SERIAL-NOT: aiex.dma_start_bd_chain_for
