#!/bin/bash
# H4 registration (final handoff): the frozen v5 tool's prediction for every split part of every H4 arm, per dispatch above
# main:nop (which predicts 0): predict5.py constants_v5_frozen.json <prj> --entries <parts in the split pass's dispatch order:
# [init,] then each entry's _cfg, _data, _clr, then nop> --cycle (image residency carries from one dispatch to the next, as on the
# device). Also, per arm, the fused token's entries in token order (--cycle), the pair the paper session asked for to bracket the
# split-vs-fused difference. Usage: h4_register.sh <v5 dir> <out dir>
V=${1:?v5 dir}; O=$(realpath ${2:?out dir}); R=${TMPDIR:?}/e1/h4_do/build_elf
for m in ${ARMS:-fused_bw write32 ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span}; do
  prj=$R/$m/fused_op_fused.mlir.d
  parts=$(cd $V && python3 -c "
import extract5 as x
_, order = x.sm.instances('$prj')
print(','.join(o for o in order if o == 'init' or o.endswith(('_cfg', '_data', '_clr'))) + ',nop')")
  fused=$(cd $V && python3 -c "
import extract5 as x
_, order = x.sm.instances('$prj')
print(','.join(o for o in order if o == 'init' or (o != 'nop' and not o.endswith(('_cfg', '_data', '_clr')))))")
  (cd $V && python3 predict5.py constants_v5_frozen.json $prj --entries $parts --cycle --out $O/e1h4_prediction_$m.txt)
  (cd $V && python3 predict5.py constants_v5_frozen.json $prj --entries $fused --cycle --out $O/e1h4_prediction_fused_$m.txt)
done
