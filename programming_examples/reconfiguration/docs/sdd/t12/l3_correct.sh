#!/bin/bash
# T12 llama correctness: logits of the rebuilt shipped expand (new reference) and of the two merged-enable arms,
# bit-identity against it. Stamp-checked (no recompile), validate bracket, never piped.
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1; cd $T/llama_run
Rl=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt/iron/applications/llama_3.2_1b
bash $T/c_batch.sh pre L3c || { echo "PRE FAILED"; exit 1; }
AIECC_EXTRA_FLAGS=--dump-intermediates python3 $T/c_llama_stamp.py expand build_elf $T/llama_stamp_l3_expand.txt >/dev/null || { echo "expand stamp: NOT RUN"; exit 3; }
AIECC_EXTRA_FLAGS=--dump-intermediates python $Rl/reconfig_correctness.py llama-dummy/model.safetensors llama-dummy/tokenizer.model --out $T/llama_logits_l3_expand.npy > $T/L3c_expand.log 2>&1
echo "expand rc=$? compiled=$(grep -ac 'aiecc\|Compiling' $T/L3c_expand.log)"
for m in ctrlpkt_parallel ctrlpkt_parallel_column; do
  export AIECC_EXTRA_FLAGS="--dump-intermediates --ctrlpkt-merge-enable"
  python3 $T/c_llama_stamp.py $m build_elf/$m $T/llama_stamp_g1_$m.txt >/dev/null || { echo "$m stamp: NOT RUN"; break; }
  python $Rl/reconfig_correctness.py llama-dummy/model.safetensors llama-dummy/tokenizer.model --reconfig-method $m --out $T/llama_logits_l3_$m.npy > $T/L3c_$m.log 2>&1
  echo "$m rc=$? compiled=$(grep -ac 'aiecc\|Compiling' $T/L3c_$m.log)"
  python3 -c "import numpy as n; print('$m bit-identical to shipped:', n.array_equal(n.load('$T/llama_logits_l3_expand.npy'), n.load('$T/llama_logits_l3_$m.npy')))"
done
python3 -c "import numpy as n; print('new shipped == previous shipped reference:', n.array_equal(n.load('$T/llama_logits_l3_expand.npy'), n.load('$T/llama_logits_expand.npy')))"
bash $T/c_batch.sh post L3c; echo "post=$?"
