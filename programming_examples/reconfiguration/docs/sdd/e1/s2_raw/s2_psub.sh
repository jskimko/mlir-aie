#!/bin/bash
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1; export TMPDIR=$T
python /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/docs/sdd/e1/c4_parts.py --span --run $T/e1/s2_do --tag s2p --first 1 --reps 20
echo "exit=$?"
