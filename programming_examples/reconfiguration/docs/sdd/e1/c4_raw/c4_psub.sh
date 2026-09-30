#!/bin/bash
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1
python /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/docs/sdd/e1/c4_parts.py --run $T/e1/c4_do --tag e1c4p --first 1 --reps 20
echo "exit=$?"
