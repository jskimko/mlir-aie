#!/bin/bash
# Packaging A/B correctness (paper session 2026-10-01): one launch each of e1/pk's loadpdi (static main:sequence) and loadpdi_union
# (runlist), stamp-checked, no recompile; loadpdi_union's logits vs loadpdi's own. Validate + journal bracket. Never piped.
# Workspace: TMPDIR must be the workspace tmp dir (env.sh, llama_env.sh, c_llama_stamp.py are workspace-local and untracked).
T=${TMPDIR:?export TMPDIR=<workspace>/tmp}
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
IRON_LLAMA=${IRON_LLAMA:-$T/../amd-iron-ctrlpkt/iron/applications/llama_3.2_1b}
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1; cd $T/e1/pk
bash $S/c_batch.sh pre PKc || { echo "PRE FAILED"; exit 1; }
export AIECC_EXTRA_FLAGS=""
for m in loadpdi loadpdi_union; do
  python3 $T/c_llama_stamp.py $m build_elf/$m > $T/PKc_${m}_stamp.txt 2>&1 || { echo "$m stamp: NOT RUN"; continue; }
  python $IRON_LLAMA/reconfig_correctness.py llama-dummy/model.safetensors llama-dummy/tokenizer.model --reconfig-method $m --out $T/e1/pk_logits_$m.npy > $T/e1/PKc_$m.log 2>&1
  echo "$m rc=$? compiled=$(grep -ac 'aiecc\|Compiling' $T/e1/PKc_$m.log)"
done
python3 -c "import numpy as n; print('loadpdi_union bit-identical to loadpdi:', n.array_equal(n.load('$T/e1/pk_logits_loadpdi.npy'), n.load('$T/e1/pk_logits_loadpdi_union.npy')))"
bash $S/c_batch.sh post PKc; echo "post=$?"
