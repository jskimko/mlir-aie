#!/bin/bash
# E1 S2+F1b: rebuild every Llama arm at the current install/bin/aiecc (34806f46f: regdb hard error, drain merge default
# under --reconfig-method=ctrlpkt) into fresh dirs $TMPDIR/e1/s2 (timed) and $TMPDIR/e1/s2_do (--data-only-entries split
# pass), one sequential chain per run dir (never parallel builds in one run dir). Structure of c4_build_all.sh plus the
# CPR-M8 arm (ctrlpkt_parallel_span, --ctrlpkt-merge-enable, one span group over all 8 columns).
# Workspace: TMPDIR must be the workspace tmp dir (env.sh, llama_env.sh, x8_build_only.py, c_llama_stamp.py are
# workspace-local and untracked). Each run dir needs a llama-dummy symlink (created below).
T=${TMPDIR:?export TMPDIR=<workspace>/tmp}
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
R=$T/e1/s2; D=$T/e1/s2_do
for d in $R $D; do mkdir -p $d/build; [ -e $d/llama-dummy ] || ln -s $T/llama_run/llama-dummy $d/llama-dummy; done
( AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable" bash $S/x8_build.sh $R ctrlpkt_parallel_span s2_ctrlpkt_parallel_span
  AIECC_EXTRA_FLAGS="" bash $S/x8_build.sh $R expand s2_expand
  AIECC_EXTRA_FLAGS="" bash $S/x8_build.sh $R write32 s2_write32
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable" bash $S/x8_build.sh $R ctrlpkt_parallel s2_ctrlpkt_parallel
  AIECC_EXTRA_FLAGS="" bash $S/x8_build.sh $R inband3332 s2_inband3332
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable" bash $S/x8_build.sh $R ctrlpkt_parallel_column s2_ctrlpkt_parallel_column ) &
( AIECC_EXTRA_FLAGS="--data-only-entries" bash $S/x8_build.sh $D write32 s2do_write32
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable --data-only-entries" bash $S/x8_build.sh $D ctrlpkt_parallel s2do_ctrlpkt_parallel
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable --data-only-entries" bash $S/x8_build.sh $D ctrlpkt_parallel_column s2do_ctrlpkt_parallel_column
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable --data-only-entries" bash $S/x8_build.sh $D ctrlpkt_parallel_span s2do_ctrlpkt_parallel_span ) &
wait
echo ALLDONE
