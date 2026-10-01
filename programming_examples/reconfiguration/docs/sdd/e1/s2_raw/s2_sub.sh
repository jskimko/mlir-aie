#!/bin/bash
# usage: s2_sub.sh <tag> <first> <reps>
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1; export TMPDIR=$T
python /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/docs/sdd/e1/c4_llama.py --p1 --span --rte --run $T/e1/s2 --tag $1 --first $2 --reps $3
echo "exit=$?"
