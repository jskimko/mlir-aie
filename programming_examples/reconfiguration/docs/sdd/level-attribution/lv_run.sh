#!/bin/bash
# usage: lv_run.sh <arms> <reps> <seed> <tag>: validate + journal bracket around one lv_campaign.py campaign.
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp; source $T/env.sh >/dev/null 2>&1; export TMPDIR=$T
bash $T/c_batch.sh pre $4 || { echo "PRE FAILED"; exit 1; }
HARNESS_TSTAMP=${HARNESS_TSTAMP:-} python3 $T/lv_campaign.py $1 $2 $3 $4 > $T/$4_campaign.out 2>&1; echo "rc=$? $(tail -n 1 $T/cp_$4.txt)"
bash $T/c_batch.sh post $4; echo "post=$?"
