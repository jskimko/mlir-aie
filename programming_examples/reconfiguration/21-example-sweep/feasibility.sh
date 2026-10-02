#!/bin/bash
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Rung 21 offline feasibility pass (no device): for every example dir listed in <list> (relative to programming_examples),
# fold it as CPR-G (ctrlpkt, shim-parallel default, --ctrlpkt-merge-enable) and as RTE (loadpdi), then run the offline
# gates (deliver, wormhole, reach) on the CPR-G build. One line per example in $OUT/feasibility.tsv:
#   example  resolve  cprg_fold  rte_fold  deliver  wormhole  reach  reason
# usage: feasibility.sh <list> [jobs]   (OUT=$TMPDIR/ex21; per-example logs in $OUT/<slug>/)
source ${TMPDIR:?export TMPDIR=<workspace>/tmp}/env.sh >/dev/null 2>&1
list=$1 jobs=${2:-6}
HERE=$(cd "$(dirname "$0")" && pwd)
EX=$HERE/../..
G=$HERE/../19-ctrl-multicast-bench/tools
OUT=${OUT:-$TMPDIR/ex21}
mkdir -p "$OUT"
export HERE EX G OUT
one() {
  ex=$1; slug=$(echo "$ex" | tr '/' '_'); d=$OUT/$slug; rm -rf "$d"; mkdir -p "$d"
  python3 "$HERE/ex_gen.py" "$EX/$ex" --method ctrlpkt --out "$d/cprg" --aiecc="--ctrlpkt-merge-enable" > "$d/cprg.log" 2>&1
  rc=$?
  res=ok; cf=ok; rf=-; dl=-; wh=-; rh=-; why=""
  if [ $rc = 2 ]; then res=FAIL; cf=-; why=$(grep -m1 "ex_gen: RESOLVE\|ex_gen: no jit\|Error\|error" "$d/cprg.log" | cut -c1-240)
  elif [ $rc != 0 ]; then cf=FAIL; why=$(grep -m1 "ex_gen: FOLD" "$d/cprg.log" | cut -c1-240); [ -z "$why" ] && why=$(grep -m1 -iE "error" "$d/cprg.log" | cut -c1-240)
  else
    for t in deliver wormhole reach; do
      python3 "$G/$t.py" "$d/cprg/ex.prj" > "$d/$t.log" 2>&1; r=$?
      v=$([ $r = 0 ] && echo ok || echo FAIL); eval "${t:0:1}r=$v"
    done
    dl=$dr; wh=$wr; rh=$rr
    [ "$dl$wh$rh" != okokok ] && why="gate: $(for t in deliver wormhole reach; do [ "$(eval echo \$${t:0:1}r)" != ok ] && echo -n "$t: $(tail -1 $d/$t.log | cut -c1-120); "; done)"
  fi
  if [ $res = ok ]; then
    python3 "$HERE/ex_gen.py" "$EX/$ex" --method loadpdi --out "$d/rte" > "$d/rte.log" 2>&1
    rf=$([ $? = 0 ] && echo ok || echo FAIL)
    [ $rf = FAIL ] && why="$why rte: $(grep -m1 "ex_gen: FOLD\|ex_gen: RESOLVE" "$d/rte.log" | cut -c1-160)"
  fi
  printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n" "$ex" "$res" "$cf" "$rf" "$dl" "$wh" "$rh" "$why"
}
export -f one
grep -v '^#' "$list" | grep . | xargs -P "$jobs" -I{} bash -c 'one {}' | tee "$OUT/feasibility.tsv"
echo "feasible (all ok): $(awk -F'\t' '$2=="ok"&&$3=="ok"&&$4=="ok"&&$5=="ok"&&$6=="ok"&&$7=="ok"' "$OUT/feasibility.tsv" | wc -l)/$(wc -l < "$OUT/feasibility.tsv")"
