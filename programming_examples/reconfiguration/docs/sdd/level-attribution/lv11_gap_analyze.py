#!/usr/bin/env python3
# lv11 (turbo): the idle-gap sweep, paired median of per-invocation medians vs G=0, against lv7 (default mode).
import glob, re, sys, numpy as np

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
import lat_stats as ls
from step_levels import peaks

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"


def inv(tag, label):
    out = {}
    for f in glob.glob(f"{T}/cp_{tag}_{label}_rep*_r1.samples"):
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


for arm in ("data_R1", "full_R1", "full_R4", "full_R4col"):
    print(f"== {arm}: turbo (lv11) | default (lv7)")
    for tag in ("lv11", "lv7"):
        base = inv(tag, f"g0_{arm}")
        for g in (0, 20, 60, 160, 320):
            lab = f"g{g}_{arm}"
            if tag == "lv7" and g == 60:
                lab = f"g40_{arm}"  # lv7 had no G=60; nearest is 40
            r = inv(tag, lab)
            if not r:
                continue
            xs = sorted(u for v in r.values() for u in v)
            pk = " ".join(f"{b}({100*m:.0f}%)" for b, m in peaks(xs))
            d = ls.paired(
                {k: np.median(v) for k, v in r.items()},
                {k: np.median(v) for k, v in base.items()},
            )
            gg = 40 if (tag == "lv7" and g == 60) else g
            print(
                f"  {tag:4s} G={gg:3d}: med {xs[len(xs)//2]:6.1f} sd {np.std(xs):5.1f} modes {pk:44s} d_med {d['median_diff']:+6.1f} [{d['lo']:+.1f},{d['hi']:+.1f}]"
            )
