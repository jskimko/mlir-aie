#!/bin/bash
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# expand.sh <prj> <outprefix>: regenerate a built overlay's PRE-dedup control
# stream from its npu_materialized.mlir with aiecc's ctrlpkt expand edge minus
# the dedup; writes <out>.sorted.mlir (as aiecc sorts it) and <out>.nat.mlir
# (natural order, no tile sort). Needs aie-opt on PATH (source the env first).
set -e
E='aie-expand-load-pdi{ctrl-pkt=true reset-free=false self-clear=true with-reset=false}'
aie-opt "$1/npu_materialized.mlir" --pass-pipeline="builtin.module($E,aie.device(aie-legalize-ctrl-packet,aie-sort-control-packets-by-tile))" -o "$2.sorted.mlir"
aie-opt "$1/npu_materialized.mlir" --pass-pipeline="builtin.module($E,aie.device(aie-legalize-ctrl-packet))" -o "$2.nat.mlir"
