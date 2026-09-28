#!/usr/bin/env python3
# lv4: where do the levels live? Per label: histograms of the whole dispatch, the submit (start() return) and the
# wait (us - start_us); the variance of the whole explained by each part; the peaks of each.
# usage: split_analyze.py <tag> <label> [<label> ...]
import glob, sys, statistics as st
import numpy as np

sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
from step_levels import peaks, bars

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
tag = sys.argv[1]
for label in sys.argv[2:]:
    U, S = [], []
    for f in glob.glob(f"{T}/cp_{tag}_{label}_rep*_r1.samples.ts"):
        for l in open(f).read().splitlines()[1:]:
            x = l.split()
            if x[2] == "run" and int(x[0]) >= 0 and int(x[1]) >= 2:
                U.append(float(x[4]))
                S.append(float(x[6]))
    U, S = np.array(U), np.array(S)
    W = U - S
    lo = int(min(np.quantile(S, 0.01), np.quantile(W, 0.01))) - 2
    print(
        f"== {tag} {label}: n={len(U)}  whole mean {U.mean():.1f} sd {U.std():.1f} | submit mean {S.mean():.1f} sd {S.std():.1f} | wait mean {W.mean():.1f} sd {W.std():.1f} | corr(whole,submit) {np.corrcoef(U,S)[0,1]:+.2f} corr(whole,wait) {np.corrcoef(U,W)[0,1]:+.2f} corr(submit,wait) {np.corrcoef(S,W)[0,1]:+.2f}"
    )
    for name, X in (("whole", U), ("submit", S), ("wait", W)):
        Xs = sorted(X)
        lo_ = int(np.quantile(X, 0.005)) - 2
        pk = " ".join(f"{b}({100*m:.0f}%)" for b, m in peaks(Xs))
        print(f"  {name:6s} from {lo_:3d} |{bars(Xs, lo_, lo_ + 60)}| peaks {pk}")
