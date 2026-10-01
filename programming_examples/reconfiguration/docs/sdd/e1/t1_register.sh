#!/bin/bash
# T1 registration (final handoff): the frozen v5 tool's prediction for every T1 arm, above the arm's own run-only floor
# (_fl prj, per entry); RTE has no floor build (loadpdi refuses DATA=1), so its prediction is above main:nop (0 by construction).
# Entries config_1..config_8 dispatched in a repeating cycle (--cycle), as the host does. Usage: t1_register.sh <v5 dir> > out
V=${1:?v5 dir}; R=$(cd "$(dirname "$0")/../../../18-reconfig-scaling" && pwd)
E=config_1,config_2,config_3,config_4,config_5,config_6,config_7,config_8
echo "# T1 registration: predict5.py (frozen v5, vault 0fc49ed) constants_v5_frozen.json, --cycle, entries $E; label | entry | A us | B us above the floor"
for d in $(grep -v '^#' "$(dirname "$0")/e1t1_arms_w5.txt" | awk '{print $2}' | grep -v '^aa_' | grep -v '_fl@'); do
  label=${d%@*}; dir=${d#*@}
  prj=$(ls -d $R/$dir/overlay_*.prj); fl=$(ls -d $R/${dir}_fl/overlay_*_data.prj 2>/dev/null)
  if [ -n "$fl" ]; then f="--floor-prj $fl"; else f="--floor nop"; fi
  (cd $V && python3 predict5.py constants_v5_frozen.json $prj --entries $E $f --cycle) | grep -v '^#' | sed "s/^/$label | /"
done
