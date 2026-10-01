#!/bin/bash
# gate_one.sh "<rung> <dir> <flags...>": the offline gate suite on one build dir (E1 T12 suite); writes
# ${GATES_OUT:-$TMPDIR/e1t11/gates}/<dir>.gates. Offline only.
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh >/dev/null 2>&1
R=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration; T=$R/19-ctrl-multicast-bench/tools
O=${GATES_OUT:-$TMPDIR/e1t11/gates}; mkdir -p $O
rdir() { case $1 in 11) echo 11-memtile-dma-reconfig;; 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; esac; }
set -- $1; rung=$1; dir=$2; shift 2; flags=" $* "
G=$O/$dir.gates; : > $G
case " $flags " in *" METHOD=ctrlpkt "*|*" METHOD=fused_cp "*) ;; *) exit 0;; esac
d=$R/$(rdir $rung)/$dir
prj=$(ls -d $d/overlay_*.prj 2>/dev/null); [ "$(echo "$prj" | wc -w)" = 1 ] || { echo "$dir NO-UNIQUE-PRJ" >> $G; exit 0; }
L=$O/$dir
case " $flags " in *" METHOD=fused_cp "*)
  # #3332's plain-ELF stream: sync_sat reads only a fold's JSON, and deliver's reference is the fold's own
  # pipeline (self-clear teardown included), which #3332 does not emit -- wormhole and reach only (info)
  for g in wormhole reach; do python3 $T/$g.py $prj > ${L}_$g.log 2>&1; echo "$dir $g rc=$? $(tail -n 1 ${L}_$g.log) [fused_cp]" >> $G; done
  exit 0;;
esac
python3 $T/sync_sat.py $prj > ${L}_ss.log 2>&1; echo "$dir sync_sat rc=$? $(tail -n 1 ${L}_ss.log)" >> $G
case " $flags " in *" DATA=1 "*)
  python3 $T/arm_counts.py $prj --json ${L}_ac.json > /dev/null 2>&1
  ents=$(python3 -c "import json,sys; print(','.join(r['entry'] for r in json.load(open(sys.argv[1]))['rows'] if r['kind']=='entry' and r['entry']!='nop'))" ${L}_ac.json)
  python3 $T/sync_sat.py $prj --entries $ents > ${L}_ssp.log 2>&1; echo "$dir sync_sat_parts rc=$? $(tail -n 1 ${L}_ssp.log)" >> $G;;
esac
for g in deliver wormhole reach; do python3 $T/$g.py $prj > ${L}_$g.log 2>&1; echo "$dir $g rc=$? $(tail -n 1 ${L}_$g.log)" >> $G; done
case " $flags " in *" MERGE_ENABLE=1 "*)
  # a --data-only-entries _data part carries no control by construction: its "no control push" BAD is expected
  python3 $(dirname "$0")/g1_order.py $prj > ${L}_order.log 2>&1; rc=$?
  other=$(grep BAD ${L}_order.log | grep -vc "^BAD config_[0-9]*_data no control push before the first data push")
  echo "$dir order rc=$rc bad_excluding_data_parts=$other $(tail -n 1 ${L}_order.log)" >> $G;;
esac
