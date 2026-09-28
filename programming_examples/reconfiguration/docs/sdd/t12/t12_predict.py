#!/usr/bin/env python3
# T12 predictions, registered before the device campaign (committed with the counts they use).
# Parameters are fitted only to pre-T12 data, gap60 condition (default power mode):
#   F    = 119.1 us  8x4 ROWS=4 COLS=8 PAD 0 shim-parallel `off` + merged enable (lv10 gap60 median)
#   s    = 1.5 us per 1000 busiest-lane words above K = 2400 (lv10 gap60: 1.4; kdr18/lv8 off slope: 1.7)
#   c_aw = 7.0 us per extra critical-path epoch on shim-parallel ((207-116)/13, single-run T4 probe)
#   c_col= 7.5 us per column (host issue: rung 18 "Phase 2 device latency", COLS axis smoke, 73 -> 128 us over 1 -> 8 columns)
#   floor below the knee: lanes under K cost nothing extra; tiles cost per-BD/op issue
#     c_bd = 0.35 us per BD write per configuration (M0 op cost ~0.12 us/op x ~3 host ops per BD; inference)
# Model: T = F + c_aw*(crit - 2) + s*max(0, lane - K)/1000 - c_col*(8 - cols) + c_bd*cols*(bdw/cols - 18)
#   (the BD term counts BDs per column beyond the 8x4 arm's 18, so width moves only through c_col)
import csv, glob, sys, json

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
F, s, K, c_aw, c_col, c_bd = 119.1, 1.5, 2400, 7.0, 7.5, 0.35


def counts(n):
    rows = list(
        csv.DictReader(
            l for l in open(f"{T}/t12_counts_{n}.csv") if not l.startswith("SUMMARY")
        )
    )
    return next((r for r in rows if r["entry"] == "config_1"), None)


arms = [l.split()[1] for l in open(f"{T}/t12_arms.txt") if l.strip()]
out = {}
for n in arms:
    r = counts(n)
    if r is None or r["crit_awaits"] == "n/a":
        continue
    flags = next(l for l in open(f"{T}/t12_arms.txt") if l.split()[1] == n)
    if "PARALLEL=1" not in flags or "DATA=1" in flags:
        continue
    cols = int(flags.split("COLS=")[1].split()[0])
    crit, lane, bdw = (
        int(r["crit_awaits"]),
        int(r["busiest_words_sum"]),
        int(r["bd_writes"]),
    )
    p = (
        F
        + c_aw * (crit - 2)
        + s * max(0, lane - K) / 1000
        - c_col * (8 - cols)
        + c_bd * cols * (bdw / cols - 18)
    )
    out[n] = dict(pred_us=round(p, 1), crit=crit, lane=lane, bd_writes=bdw, cols=cols)
json.dump(out, open(f"{T}/t12_predictions.json", "w"), indent=1, sort_keys=True)
for n, v in sorted(out.items()):
    print(
        f"{n:18s} pred {v['pred_us']:6.1f} us  (crit {v['crit']:3d}, lane {v['lane']:6d}, bd {v['bd_writes']:4d}, cols {v['cols']})"
    )
