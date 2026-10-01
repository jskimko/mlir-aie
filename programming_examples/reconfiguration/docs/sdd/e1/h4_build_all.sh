#!/bin/bash
# H4 (final handoff, Llama per transition): the five split arms' builds, at the current mlir-aie and amd-iron-ctrlpkt HEADs,
# in three run dirs built in parallel (parallel builds in ONE run dir race on its shared build/), then linked into one run
# dir, h4_do. The build keeps each part's command streams (fused_op_fused.mlir.d); --get adds the two MLIR modules the
# model's multicast walk reads (--dump-intermediates would write ~100 GB per arm). Workspace: TMPDIR = <workspace>/tmp.
T=${TMPDIR:?export TMPDIR=<workspace>/tmp}
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
G="--get=npu_materialized.mlir,input_physical.mlir"
D="--data-only-entries $G"
b() { mkdir -p $T/e1/$1; ln -sfn $T/llama_run/llama-dummy $T/e1/$1/llama-dummy; }
b h4_do; b h4_dd; b h4_dg
( AIECC_EXTRA_FLAGS="$D" bash $S/x8_build.sh $T/e1/h4_do write32 h4_write32
  AIECC_EXTRA_FLAGS="$D" bash $S/x8_build.sh $T/e1/h4_do fused_bw h4_fused_bw ) &
( AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable $D" bash $S/x8_build.sh $T/e1/h4_dg ctrlpkt_parallel h4_ctrlpkt_parallel
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable $D" bash $S/x8_build.sh $T/e1/h4_dg ctrlpkt_parallel_span h4_ctrlpkt_parallel_span ) &
( AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable $D" bash $S/x8_build.sh $T/e1/h4_dd ctrlpkt_parallel_column h4_ctrlpkt_parallel_column ) &
wait
for m in ctrlpkt_parallel ctrlpkt_parallel_span; do ln -sfn $T/e1/h4_dg/build_elf/$m $T/e1/h4_do/build_elf/$m; done
ln -sfn $T/e1/h4_dd/build_elf/ctrlpkt_parallel_column $T/e1/h4_do/build_elf/ctrlpkt_parallel_column
echo H4 BUILDS DONE
