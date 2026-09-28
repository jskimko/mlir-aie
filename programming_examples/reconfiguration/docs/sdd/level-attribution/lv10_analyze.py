#!/usr/bin/env python3
# lv10: multicast's saving (column - off, G1 on both) under three occupancy regimes: base (natural gaps), gap60 (the
# device held in the shallow gated state), memdram (host load holding the high level). Paired over 15 reps, bootstrap
# 95%, by the per-invocation mean and median; plus each arm's median latency and natural host gap.
import glob, re, sys
import numpy as np

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
import lat_stats as ls
from step_levels import peaks

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
PAIRS = [
    ("R2_P0", 1061, 763),
    ("R2_P3200", 10661, 5563),
    ("R2_P4800", 15461, 7963),
    ("R4_P0", 2137, 1243),
]


def samples(label):
    out = {}
    for f in glob.glob(f"{T}/cp_lv10_{label}_rep*_r1.samples"):
        k = int(re.search(r"_rep(\d+)_", f).group(1))
        xs = [
            float(l.split()[3])
            for l in open(f).read().splitlines()[1:]
            if l.split()[2] == "run"
            and int(l.split()[0]) >= 0
            and int(l.split()[1]) >= 2
        ]
        if xs:
            out[k] = xs
    return out


def gap(label):
    G = []
    for f in glob.glob(f"{T}/cp_lv10_{label}_rep*_r1.samples.ts"):
        R = [l.split() for l in open(f).read().splitlines()[1:]]
        R = [r for r in R if r[2] == "run" and int(r[0]) >= 0]
        t0 = np.array([float(r[3]) for r in R])
        us = np.array([float(r[4]) for r in R])
        G.append(t0[1:] - (t0[:-1] + us[:-1]))
    return np.median(np.concatenate(G)) if G else float("nan")


for name, lo, lc in PAIRS:
    print(
        f"== {name}  lanes off/column {lo}/{lc}; words removed above 2400: {(max(0,lo-2400)-max(0,lc-2400))}"
    )
    for cond in ("base", "gap60", "memdram"):
        A, B = samples(f"{cond}_{name}_column_g1"), samples(f"{cond}_{name}_off_g1")
        row = []
        for s in ("mean", "median"):
            d = ls.paired(
                {k: ls.invocation_stats(v)[s] for k, v in A.items()},
                {k: ls.invocation_stats(v)[s] for k, v in B.items()},
            )
            row.append(
                f"{s} {d['median_diff']:+6.2f} [{d['lo']:+.2f},{d['hi']:+.2f}] {d['neg']}-/{d['pos']}+"
            )
        pa = sorted(u for v in A.values() for u in v)
        pb = sorted(u for v in B.values() for u in v)
        mk = lambda xs: " ".join(f"{b}({100*m:.0f}%)" for b, m in peaks(xs))
        print(f"  {cond:7s} column-off: {'; '.join(row)}")
        print(
            f"          off med {pb[len(pb)//2]:6.1f} modes {mk(pb):28s} | column med {pa[len(pa)//2]:6.1f} modes {mk(pa):28s} | gap off/col {gap(f'{cond}_{name}_off_g1'):.1f}/{gap(f'{cond}_{name}_column_g1'):.1f}"
        )
