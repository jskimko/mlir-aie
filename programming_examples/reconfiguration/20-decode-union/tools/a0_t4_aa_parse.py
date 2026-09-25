#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Offline, the A0 A/A warmup grid (tags aaW1, aaW5, aaW20; the curve is indexed by timed pass; NUM=1 here so
one run sample per pass)."""

import glob, json, os, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "19-ctrl-multicast-bench", "tools"))
import lat_stats as L

T = os.environ["TMPDIR"]
res = {}
for w in (1, 5, 20):
    inv = {}
    for a in ("aa_x", "aa_y"):
        inv[a] = {}
        for f in glob.glob(f"{T}/cp_aaW{w}_{a}_rep*_r1.samples"):
            k = int(f.split("_rep")[1].split("_")[0])
            s = L.read_samples(f)
            assert len(s) == 30, (f, len(s))
            inv[a][k] = s
    allinv = list(inv["aa_x"].values()) + list(inv["aa_y"].values())
    curve = [st.median(s[k] for s in allinv) for k in range(30)]
    last10 = st.median(curve[20:])
    flat = all(abs(c - last10) <= 1.0 for c in curve[:5])
    per = [L.invocation_stats(s) for s in allinv]
    k = L.pick_statistic(per)
    sds = {q: L.between_sd([p[q] for p in per]) for q in L.STATS + ("trimmed", "mean")}
    d = L.paired(
        {r: L.invocation_stats(s)[k] for r, s in inv["aa_x"].items()},
        {r: L.invocation_stats(s)[k] for r, s in inv["aa_y"].items()},
    )
    dm = L.paired(
        {r: L.invocation_stats(s)["median"] for r, s in inv["aa_x"].items()},
        {r: L.invocation_stats(s)["median"] for r, s in inv["aa_y"].items()},
    )
    res[w] = dict(
        n_inv=len(allinv),
        curve=[round(c, 2) for c in curve],
        curve_first5=[round(c, 2) for c in curve[:5]],
        curve_last10=round(last10, 2),
        flat=flat,
        statistic=k,
        sds={q: round(v, 3) for q, v in sds.items()},
        aa_stat=d,
        aa_median=dm,
        level={q: round(st.median(p[q] for p in per), 2) for q in L.STATS},
    )
    print(
        f"W={w} n={len(allinv)} flat={flat} first5={res[w]['curve_first5']} last10={res[w]['curve_last10']}"
    )
    print(f"   stat={k} sds={res[w]['sds']}")
    print(f"   level={res[w]['level']}")
    print(f"   AA[{k}] {d}")
    print(f"   AA[median] {dm}")
json.dump(res, open(f"{T}/a0_aa_grid.json", "w"), indent=1)
