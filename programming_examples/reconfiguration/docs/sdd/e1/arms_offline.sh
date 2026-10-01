#!/bin/bash
# usage: arms_offline.sh <arms.txt>  -- the offline admission of a campaign's builds: per distinct builddir, counts/
# (arm_counts --model6 --json -> counts/<dir>.json + .model6.csv, and the main table counts/<dir>.csv) and the T12 gate
# suite (gate_one.sh: sync_sat [+ parts on DATA=1], deliver, wormhole, reach, g1_order on MERGE_ENABLE=1;
# fused_cp gets wormhole and reach only; other methods none). Prints one line per dir and per gate. Offline only.
source ${TMPDIR:?export TMPDIR=<workspace>/tmp}/env.sh >/dev/null 2>&1
arms=$1 G=$TMPDIR/gates_$(basename "$1" .txt)
E=$(cd "$(dirname "$0")" && pwd); R=$E/../../..; T=$R/19-ctrl-multicast-bench/tools; C=$E/counts
declare -A RUNG=([17]=17-whole-array-matmul [18]=18-reconfig-scaling [19]=19-ctrl-multicast-bench [20]=20-decode-union)
grep -v '^#' "$arms" | grep . | awk '{split($2,a,"@"); $2=a[2]; print}' | sort -u -k2,2 | while read -r rung dir knobs; do
  d=$R/${RUNG[$rung]}/$dir
  python3 $T/arm_counts.py $d --model6 --json $C/$dir.json > $C/$dir.model6.csv 2> $C/$dir.err; a=$?
  python3 $T/arm_counts.py $d > $C/$dir.csv 2>> $C/$dir.err; b=$?
  [ -s $C/$dir.err ] || rm -f $C/$dir.err
  echo "$dir counts model6_json rc=$a table rc=$b"
  GATES_OUT=$G bash $E/gate_one.sh "$rung $dir $knobs"
  cat $G/$dir.gates 2>/dev/null
done
