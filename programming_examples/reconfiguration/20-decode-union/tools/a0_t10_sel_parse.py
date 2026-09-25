#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Offline, A0 selection block (campaign tag argv[1], default sel) -> multicast mode, comparator, per-arm median sd."""

import glob, json, os, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "19-ctrl-multicast-bench", "tools"))
import lat_stats as L

T = os.environ["TMPDIR"]
tag = sys.argv[1] if len(sys.argv) > 1 else "sel"
man = json.load(open(os.path.join(HERE, "..", "build_gen", "manifest.json")))
counts = {
    c: man["classes"][c]["dispatch_count"] if isinstance(man["classes"], dict) else None
    for c in man["classes"]
}
ARMS = ("off1", "column1", "span1", "bw")


def inv(arm, c):
    out = {}
    for f in glob.glob(f"{T}/cp_{tag}_{arm}_{c}_rep*_r*.samples"):
        k = int(f.rsplit("_rep", 1)[1].split("_")[0])
        s = L.read_samples(f)
        if len(s) == 30:
            out[k] = L.invocation_stats(s)
    return out


res = {}
for c in counts:
    res[c] = {}
    for a in ARMS:
        d = inv(a, c)
        res[c][a] = dict(
            n=len(d),
            median=st.median(v["median"] for v in d.values()),
            sd_median=L.between_sd([v["median"] for v in d.values()]),
            min=st.median(v["min"] for v in d.values()),
        )
tot = {a: sum(counts[c] * res[c][a]["median"] for c in counts) for a in ARMS}
sav = {
    m: sum(counts[c] * (res[c]["off1"]["median"] - res[c][m]["median"]) for c in counts)
    for m in ("column1", "span1")
}
mc = max(sav, key=sav.get)
comp = "blockwrites" if tot["bw"] < tot["off1"] else "ps_off"
print(
    f"{'class':14s} cnt " + " ".join(f"{a:>16s}" for a in ARMS) + "   (median [sd] us)"
)
for c in counts:
    print(
        f"{c:14s} {counts[c]:3d} "
        + " ".join(
            f"{res[c][a]['median']:9.1f} [{res[c][a]['sd_median']:5.1f}]" for a in ARMS
        )
    )
print("count-weighted token totals (us):", {a: round(v, 1) for a, v in tot.items()})
print("count-weighted saving over off (us):", {m: round(v, 1) for m, v in sav.items()})
print("SELECTED multicast arm:", mc, " comparator:", comp)
json.dump(
    dict(res=res, counts=counts, tot=tot, sav=sav, multicast=mc, comparator=comp),
    open(f"{T}/a0_t10_{tag}.json", "w"),
    indent=1,
)
