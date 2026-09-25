#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Offline, the A0 positive-control PAD step (campaign tags as arguments), calibration vs recovery, in q10 (pre-registered) and median."""

import glob, os, statistics as st, sys, json

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "19-ctrl-multicast-bench", "tools"))
import lat_stats as L

T = os.environ["TMPDIR"]


def block(tag):
    out = {}
    for a in ("pc_p0", "pc_p4000"):
        out[a] = {}
        for f in glob.glob(f"{T}/cp_{tag}_{a}_rep*_r*.samples"):
            k = int(f.split("_rep")[1].split("_")[0])
            s = L.read_samples(f)
            if len(s) == 30:
                out[a][k] = L.invocation_stats(s)  # last try wins only if r1 failed
    return out


res = {}
for tag in sys.argv[1:]:
    b = block(tag)
    res[tag] = {}
    for q in ("q10", "median"):
        p = L.paired(
            {k: v[q] for k, v in b["pc_p4000"].items()},
            {k: v[q] for k, v in b["pc_p0"].items()},
        )
        d = [
            b["pc_p4000"][k][q] - b["pc_p0"][k][q]
            for k in set(b["pc_p0"]) & set(b["pc_p4000"])
        ]
        se = st.stdev(d) / len(d) ** 0.5 * 1.2533  # SE of a median (normal approx.)
        sd0 = L.between_sd([v[q] for v in b["pc_p0"].values()])
        res[tag][q] = dict(
            p,
            se_median=se,
            sd_p0=sd0,
            lvl_p0=st.median(v[q] for v in b["pc_p0"].values()),
            lvl_p4000=st.median(v[q] for v in b["pc_p4000"].values()),
        )
        print(
            tag,
            q,
            {
                k: round(v, 3) if isinstance(v, float) else v
                for k, v in res[tag][q].items()
            },
        )
json.dump(res, open(f"{T}/a0_pc_{'_'.join(sys.argv[1:])}.json", "w"), indent=1)
