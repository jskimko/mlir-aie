#!/bin/bash
# T2 registration (handoff v6 § Impl 4): the frozen v6 tool's predictions (predict6.py constants_v6_frozen.json, vault e514245) for
# every T2 arm, written before the run. Rung 18 arms: entries config_1..config_8 in a repeating cycle (--cycle), partition 8
# (--width 8), above the arm's own run-only floor (_fl prj, per entry); RTE has no floor build (loadpdi refuses DATA=1): --floor nop.
# The gap-0 headline arms (t2_g0_*) also as raw levels (--level 0). Llama CTE (H4's fused_bw build): the fused token as ONE
# dispatch (--one-dispatch, token order), and the split pass per part (--cycle, H4's dispatch order). Usage: t2_register.sh <v6 dir> <out dir>
V=${1:?v6 dir}; O=$(realpath ${2:?out dir}); mkdir -p $O; E=$(cd "$(dirname "$0")" && pwd); R=$E/../../../18-reconfig-scaling
L=${TMPDIR:?}/e1/h4_do/build_elf/fused_bw/fused_op_fused.mlir.d
P="python3 predict6.py constants_v6_frozen.json"; C=config_1,config_2,config_3,config_4,config_5,config_6,config_7,config_8
cd $V
{ echo "# T2 registration: predict6.py (frozen v6, vault e514245) constants_v6_frozen.json --cycle --width 8, entries $C; label | entry | us above the floor"
for d in $(grep -v '^#' $E/e1t2_arms_w5.txt | awk '{print $2}' | grep -v '_fl@'); do
  label=${d%@*}; dir=${d#*@}
  prj=$(ls -d $R/$dir/overlay_*.prj); fl=$(ls -d $R/${dir}_fl/overlay_*_data.prj 2>/dev/null)
  if [ -n "$fl" ]; then f="--floor-prj $fl"; else f="--floor nop"; fi
  $P $prj --entries $C $f --cycle --width 8 | grep -v '^#' | sed "s/^/$label | /"
done; } > $O/e1t2_prediction.txt
{ echo "# T2 registration, raw levels at gap 0: predict6.py (frozen v6, vault e514245) --cycle --width 8 --level 0; label | entry | us"
for d in $(grep -v '^#' $E/e1t2_arms_w5.txt | awk '{print $2}' | grep '^t2_g0_'); do
  label=${d%@*}; dir=${d#*@}; prj=$(ls -d $R/$dir/overlay_*.prj)
  $P $prj --entries $C --cycle --width 8 --level 0 | grep -v '^#' | sed "s/^/$label | /"
done; } > $O/e1t2_prediction_level0.txt
read parts fused < <(python3 -c "
import extract5 as x
_, order = x.sm.instances('$L')
print(','.join(o for o in order if o == 'init' or o.endswith(('_cfg', '_data', '_clr'))) + ',nop',
      ','.join(o for o in order if o == 'init' or (o != 'nop' and not o.endswith(('_cfg', '_data', '_clr')))))")
$P $L --entries $parts --cycle --out $O/e1t2_prediction_llama_cte_split.txt
$P $L --entries $fused --one-dispatch --out $O/e1t2_prediction_llama_cte_fused.txt
