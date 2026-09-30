#!/bin/bash
# usage: c4_sub.sh <tag> <first> <reps>
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1
python /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/docs/sdd/e1/c4_llama.py --p1 --run $T/e1/c4 --tag $1 --first $2 --reps $3
echo "exit=$?"
