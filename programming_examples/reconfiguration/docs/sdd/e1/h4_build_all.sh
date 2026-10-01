#!/bin/bash
# H4 (final handoff, Llama per transition): the five split arms' builds in ONE run dir, one chain (parallel builds in one
# run dir race on its shared build/), at the current mlir-aie and amd-iron-ctrlpkt HEADs. --dump-intermediates keeps each
# entry part's command streams (fused_op_fused.mlir.d) beside the measured ELF. Workspace: TMPDIR = <workspace>/tmp.
T=${TMPDIR:?export TMPDIR=<workspace>/tmp}
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
R=$T/e1/h4_do; mkdir -p $R; ln -sfn $T/llama_run/llama-dummy $R/llama-dummy
D="--data-only-entries --dump-intermediates"
AIECC_EXTRA_FLAGS="$D" bash $S/x8_build.sh $R write32 h4_write32
AIECC_EXTRA_FLAGS="$D" bash $S/x8_build.sh $R fused_bw h4_fused_bw
AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable $D" bash $S/x8_build.sh $R ctrlpkt_parallel h4_ctrlpkt_parallel
AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable $D" bash $S/x8_build.sh $R ctrlpkt_parallel_column h4_ctrlpkt_parallel_column
AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable $D" bash $S/x8_build.sh $R ctrlpkt_parallel_span h4_ctrlpkt_parallel_span
echo H4 BUILDS DONE
