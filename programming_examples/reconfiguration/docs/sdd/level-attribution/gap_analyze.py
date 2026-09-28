#!/usr/bin/env python3
# lv7: dispatch latency against the device's idle gap before it (t0 - previous dispatch's end, from the .ts files),
# pooled over the pre-gap conditions. Per arm: per gap bin, n, median latency, q10/q90, and the mode positions.
# usage: gap_analyze.py <tag> <arm> [<arm> ...]   (labels are g<G>_<arm>)
import glob, sys
import numpy as np

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
tag = sys.argv[1]
EDGES = [0, 30, 33, 36, 40, 45, 50, 60, 70, 80, 100, 130, 160, 200, 250, 320, 400, 1e9]


def load(arm):
    G, U = [], []
    for f in glob.glob(f"{T}/cp_{tag}_g*_{arm}_rep*_r1.samples.ts"):
        rows = [l.split() for l in open(f).read().splitlines()[1:]]
        rows = [r for r in rows if r[2] == "run" and int(r[0]) >= 0]
        t0 = np.array([float(r[3]) for r in rows])
        us = np.array([float(r[4]) for r in rows])
        inst = np.array([int(r[1]) for r in rows])
        gap = np.r_[np.nan, t0[1:] - (t0[:-1] + us[:-1])]
        keep = (inst >= 2) & ~np.isnan(gap)
        G.append(gap[keep])
        U.append(us[keep])
    return np.concatenate(G), np.concatenate(U)


for arm in sys.argv[2:]:
    g, u = load(arm)
    print(f"== {tag} {arm}: n={len(u)}   gap bin (us) : n  median  [q10, q90]")
    for a, b in zip(EDGES, EDGES[1:]):
        m = (g >= a) & (g < b)
        if m.sum() < 20:
            continue
        x = u[m]
        print(
            f"   [{a:4.0f},{b if b < 1e8 else 9999:5.0f}) : {m.sum():5d}  {np.median(x):6.1f}  [{np.quantile(x,.1):6.1f}, {np.quantile(x,.9):6.1f}]"
        )
