#!/bin/bash
# X8 step 5(a): IRON can dispatch the --data-only-entries parts. One llama_npu.py run per arm from $T/x8/run_do:
# 32 normal tokens (dispatch log), then one token part by part (IRON_RECONFIG_PARTS=1) and the same position again
# normally (logits must match). Stamp-checked, validate bracket, never piped. usage: x8_parts.sh <method...>
# Workspace: TMPDIR must be the workspace tmp dir (it holds env.sh, llama_env.sh, x8_build_only.py, c_llama_stamp.py,
# which are workspace-local and untracked). S is this script's directory (the tracked siblings). IRON_LLAMA is the
# amd-iron-ctrlpkt llama_3.2_1b dir (commit 12fcfbd, branch ctrl-pkt-reconf-bcast-0-llama); default: beside the workspace.
T=${TMPDIR:?export TMPDIR=<workspace>/tmp}
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
IRON_LLAMA=${IRON_LLAMA:-$T/../amd-iron-ctrlpkt/iron/applications/llama_3.2_1b}
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1; cd $T/x8/run_do
Rl=$IRON_LLAMA
bash $S/c_batch.sh pre X8p || { echo "PRE FAILED"; exit 1; }
for m in "$@"; do
  case $m in write32) f="--data-only-entries";; *) f="--ctrlpkt-merge-enable --data-only-entries";; esac
  export AIECC_EXTRA_FLAGS="$f"
  python3 $T/c_llama_stamp.py $m build_elf/$m > $T/X8p_${m}_stamp.txt 2>&1 || { echo "$m stamp: NOT RUN"; break; }
  IRON_RECONFIG_PARTS=1 IRON_RECONFIG_PARTS_LOG=$T/x8_parts_$m.txt LLAMA_DISPATCH_LOG=$T/x8_parts_$m.disp \
    python $Rl/llama_npu.py llama-dummy/model.safetensors llama-dummy/tokenizer.model --num-tokens 32 --prompt-len 8 --reconfig-method $m > $T/X8p_$m.log 2>&1
  rc=$?; echo "$m rc=$rc compiled=$(grep -ac 'aiecc\|Compiling' $T/X8p_$m.log) tokens=$(wc -l < $T/x8_parts_$m.disp 2>/dev/null) $(grep -a parts_logits $T/x8_parts_$m.txt 2>/dev/null)"
  [ $rc = 0 ] || break
done
bash $S/c_batch.sh post X8p; echo "post=$?"
