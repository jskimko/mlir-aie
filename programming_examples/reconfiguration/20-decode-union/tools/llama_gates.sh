#!/bin/bash
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Offline gates for every llama ctrlpkt arm, one process per (arm, tool); wormhole only on shim-parallel arms.
# Reads $TMPDIR/llama_run/build_elf/<method>/fused_op_fused.mlir.d (built by llama_build_only.py).
HERE=$(cd "$(dirname "$0")" && pwd)
source ${RECONFIG_ENV:-/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh}
cd $HERE/../../19-ctrl-multicast-bench/tools
B=$TMPDIR/llama_run/build_elf
run() { python3 $2.py $B/$1/fused_op_fused.mlir.d > $TMPDIR/a0_llama_g_$2_$1.log 2>&1; echo "$1 $2 rc=$? $(tail -1 $TMPDIR/a0_llama_g_$2_$1.log | cut -c1-140)"; }
for m in ctrlpkt ctrlpkt_column ctrlpkt_span; do run $m deliver & run $m reach & done
for m in ctrlpkt_parallel_column ctrlpkt_parallel_span; do run $m deliver & run $m wormhole & run $m reach & done
run ctrlpkt_parallel wormhole & run ctrlpkt_parallel reach &
wait; echo GATES DONE
