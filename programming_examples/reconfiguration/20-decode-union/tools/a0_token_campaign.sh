#!/bin/bash
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Device: the token denominator. n invocations of a0_token_driver.py, W untimed and 30 timed dispatches each,
# `xrt-smi validate` before and after. W=0 gives the per-index curve that shows the transient (the token A/A);
# the measurement runs with the chosen W. usage: a0_token_campaign.sh PHASE W N
HERE=$(cd "$(dirname "$0")" && pwd)
source ${DECODE_ENV:-/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/decode_env.sh}
phase=$1; W=$2; n=$3
xrt-smi validate > $TMPDIR/a0_tok_${phase}_validate_pre.log 2>&1; echo "pre=$(grep -ac PASSED $TMPDIR/a0_tok_${phase}_validate_pre.log)"
for k in $(seq 1 $n); do
  python3 $HERE/a0_token_driver.py $W 30 $TMPDIR/a0_tok_${phase}_$k.txt > $TMPDIR/a0_tok_${phase}_$k.log 2>&1
  echo "inv=$k rc=$? $(tail -1 $TMPDIR/a0_tok_${phase}_$k.log)"
done
xrt-smi validate > $TMPDIR/a0_tok_${phase}_validate_post.log 2>&1; echo "post=$(grep -ac PASSED $TMPDIR/a0_tok_${phase}_validate_post.log)"
echo TOKEN $phase DONE
