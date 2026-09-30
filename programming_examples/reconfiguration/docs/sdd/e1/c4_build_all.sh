#!/bin/bash
# Workspace: TMPDIR must be the workspace tmp dir (it holds env.sh, llama_env.sh, x8_build_only.py, c_llama_stamp.py,
# which are workspace-local and untracked). S is this script's directory (the tracked siblings). IRON_LLAMA is the
# amd-iron-ctrlpkt llama_3.2_1b dir (commit 12fcfbd, branch ctrl-pkt-reconf-bcast-0-llama); default: beside the workspace.
T=${TMPDIR:?export TMPDIR=<workspace>/tmp}
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
IRON_LLAMA=${IRON_LLAMA:-$T/../amd-iron-ctrlpkt/iron/applications/llama_3.2_1b}
R=$T/e1/c4; D=$T/e1/c4_do
( AIECC_EXTRA_FLAGS="" bash $S/x8_build.sh $R expand c4_expand
  AIECC_EXTRA_FLAGS="" bash $S/x8_build.sh $R write32 c4_write32
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable" bash $S/x8_build.sh $R ctrlpkt_parallel c4_ctrlpkt_parallel
  AIECC_EXTRA_FLAGS="" bash $S/x8_build.sh $R inband3332 c4_inband3332
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable" bash $S/x8_build.sh $R ctrlpkt_parallel_column c4_ctrlpkt_parallel_column ) &
( AIECC_EXTRA_FLAGS="--data-only-entries" bash $S/x8_build.sh $D write32 c4do_write32
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable --data-only-entries" bash $S/x8_build.sh $D ctrlpkt_parallel c4do_ctrlpkt_parallel
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable --data-only-entries" bash $S/x8_build.sh $D ctrlpkt_parallel_column c4do_ctrlpkt_parallel_column ) &
wait
echo ALLDONE3
