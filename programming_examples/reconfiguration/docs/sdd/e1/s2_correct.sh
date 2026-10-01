#!/bin/bash
# S2 correctness: one launch per arm from e1/s2 (stamp-checked, no recompile), logits vs the expand build's own.
# usage: c4_correct.sh <arm...> (expand first). Validate + journal bracket. Never piped.
# Workspace: TMPDIR must be the workspace tmp dir (it holds env.sh, llama_env.sh, x8_build_only.py, c_llama_stamp.py,
# which are workspace-local and untracked). S is this script's directory (the tracked siblings). IRON_LLAMA is the
# amd-iron-ctrlpkt llama_3.2_1b dir (commit 12fcfbd, branch ctrl-pkt-reconf-bcast-0-llama); default: beside the workspace.
T=${TMPDIR:?export TMPDIR=<workspace>/tmp}
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
IRON_LLAMA=${IRON_LLAMA:-$T/../amd-iron-ctrlpkt/iron/applications/llama_3.2_1b}
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1; cd $T/e1/s2
Rl=$IRON_LLAMA
bash $S/c_batch.sh pre S2c || { echo "PRE FAILED"; exit 1; }
for m in "$@"; do
  case $m in ctrlpkt_parallel|ctrlpkt_parallel_column|ctrlpkt_parallel_span) export AIECC_EXTRA_FLAGS=--ctrlpkt-merge-enable;; *) export AIECC_EXTRA_FLAGS="";; esac
  if [ $m = expand ]; then d=build_elf; a=(); else d=build_elf/$m; a=(--reconfig-method $m); fi
  python3 $T/c_llama_stamp.py $m $d > $T/S2c_${m}_stamp.txt 2>&1 || { echo "$m stamp: NOT RUN"; continue; }
  python $Rl/reconfig_correctness.py llama-dummy/model.safetensors llama-dummy/tokenizer.model "${a[@]}" --out $T/e1/s2_logits_$m.npy > $T/e1/S2c_$m.log 2>&1
  rc=$?; echo "$m rc=$rc compiled=$(grep -ac 'aiecc\|Compiling' $T/e1/S2c_$m.log)"
  [ $rc = 0 ] || continue
  [ $m = expand ] || python3 -c "import numpy as n; print('$m bit-identical to expand:', n.array_equal(n.load('$T/e1/s2_logits_expand.npy'), n.load('$T/e1/s2_logits_$m.npy')))"
done
bash $S/c_batch.sh post S2c; echo "post=$?"
