#!/usr/bin/env python3
# lv8: the kdr18 knee under fixed occupancy. Per condition (base, gap60 = device held in the shallow gated state,
# memdram = host load holding the high level): paired column - off per PAD (mean and median of per-invocation
# means/medians, bootstrap 95%), the slope against words removed above a 2400-word knee, off's latency vs its own
# lane words, and (base) the natural host gap per arm.
import glob, re, sys
import numpy as np

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import lat_stats as ls

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
LANES = {
    0: (1061, 763),
    800: (3461, 1963),
    1600: (5861, 3163),
    3200: (10661, 5563),
    4800: (15461, 7963),
}


def inv(label, stat):
    out = {}
    for f in glob.glob(f"{T}/cp_lv8_{label}_rep*_r1.samples"):
        k = int(re.search(r"_rep(\d+)_", f).group(1))
        xs = [
            float(l.split()[3])
            for l in open(f).read().splitlines()[1:]
            if l.split()[2] == "run"
            and int(l.split()[0]) >= 0
            and int(l.split()[1]) >= 2
        ]
        if xs:
            out[k] = ls.invocation_stats(xs)[stat]
    return out


def gaps(label):
    G = []
    for f in glob.glob(f"{T}/cp_lv8_{label}_rep*_r1.samples.ts"):
        R = [l.split() for l in open(f).read().splitlines()[1:]]
        R = [r for r in R if r[2] == "run" and int(r[0]) >= 0]
        t0 = np.array([float(r[3]) for r in R])
        us = np.array([float(r[4]) for r in R])
        G.append(t0[1:] - (t0[:-1] + us[:-1]))
    return np.median(np.concatenate(G)) if G else float("nan")


for cond in ("base", "gap60", "memdram"):
    print(f"== {cond}")
    for stat in ("mean", "median"):
        xs, ys, row = [], [], []
        offx, offy = [], []
        for p, (lo, lc) in LANES.items():
            a = inv(f"{cond}_R2_P{p}_column_g1", stat)
            b = inv(f"{cond}_R2_P{p}_off_g1", stat)
            d = ls.paired(a, b)
            xs.append((max(0, lo - 2400) - max(0, lc - 2400)) / 1000)
            ys.append(d["median_diff"])
            offx.append(lo / 1000)
            offy.append(np.median(list(b.values())))
            row.append(f"P{p} {d['median_diff']:+5.1f} [{d['lo']:+.1f},{d['hi']:+.1f}]")
        sl = np.polyfit(xs, ys, 1)[0]
        so, io = np.polyfit(offx, offy, 1)
        print(
            f"  {stat:6s} column-off: "
            + "  ".join(row)
            + f" | slope vs removed-above-knee {sl:+.2f} us/1000w | off: {io:.1f} + {so:.2f}/1000w  ("
            + " ".join(f"{v:.1f}" for v in offy)
            + ")"
        )
    if cond == "base" or cond == "memdram":
        print(
            "  natural host gap (median us): "
            + " ".join(
                f"P{p} off {gaps(f'{cond}_R2_P{p}_off_g1'):.1f}/col {gaps(f'{cond}_R2_P{p}_column_g1'):.1f}"
                for p in LANES
            )
        )
