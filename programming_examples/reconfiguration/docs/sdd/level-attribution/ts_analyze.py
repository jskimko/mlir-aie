#!/usr/bin/env python3
# Timestamped samples (<samples>.ts): what predicts a dispatch's level?
#  gap    idle time on the device queue before the dispatch (t0 - previous end), binned
#  prev   the previous dispatch's level (persistence)
#  cpu    the waiter's CPU after wait()
#  period the wall-clock phase of t0: a periodogram of the level indicator over candidate periods
# usage: ts_analyze.py <tag> <label> <threshold_us>
import glob, re, sys, math, collections
import numpy as np

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
tag, label, thr = sys.argv[1], sys.argv[2], float(sys.argv[3])


def load(f):
    rows = []
    for l in open(f).read().splitlines()[1:]:
        f = l.split()
        p, i, s, t0, us, cpu = f[:6]
        st_us = float(f[6]) if len(f) > 6 else float("nan")
        if s == "run" and int(p) >= 0:
            rows.append((int(p), int(i), float(t0), float(us), int(cpu), st_us))
    return rows


inv = [load(f) for f in sorted(glob.glob(f"{T}/cp_{tag}_{label}_rep*_r1.samples.ts"))]
inv = [r for r in inv if r]
G, H, P, C, I, PH = [], [], [], [], [], []
per = []
for rows in inv:
    t0 = np.array([r[2] for r in rows])
    us = np.array([r[3] for r in rows])
    h = (us >= thr).astype(float)
    gap = np.r_[np.nan, t0[1:] - (t0[:-1] + us[:-1])]
    for k, r in enumerate(rows):
        if r[1] < 2 or k == 0:
            continue
        G.append(gap[k])
        H.append(h[k])
        P.append(h[k - 1])
        C.append(r[4])
        I.append(r[1])
    per.append((t0, h, us))
G, H, P, C, I = map(np.array, (G, H, P, C, I))
print(
    f"== {tag} {label}: {len(inv)} invocations, {len(H)} dispatches (configs 2-8), high share {H.mean():.2f}"
)
qs = np.quantile(G, [0, 0.2, 0.4, 0.6, 0.8, 1])
print(
    "  gap before dispatch (us) quintiles -> high share: "
    + "  ".join(
        f"[{qs[j]:.0f},{qs[j+1]:.0f}):{H[(G >= qs[j]) & (G <= qs[j+1])].mean():.2f}"
        for j in range(5)
    )
)
print(
    f"  P(high | prev high) {H[P == 1].mean():.2f}  P(high | prev low) {H[P == 0].mean():.2f}"
)
cc = collections.Counter(C)
print(
    "  waiter CPU after wait (share of dispatches, high share): "
    + " ".join(
        f"{c}:{100*n/len(C):.0f}%/{H[C == c].mean():.2f}" for c, n in cc.most_common(6)
    )
)
print("  by config: " + " ".join(f"c{i}:{H[I == i].mean():.2f}" for i in range(2, 9)))
# periodogram over wall-clock phase, per invocation (high indicator centred), summed power
periods = np.r_[
    np.arange(20, 200, 1), np.arange(200, 2000, 5), np.arange(2000, 20001, 50)
]  # us
pw = np.zeros(len(periods))
for t0, h, us in per:
    x = h - h.mean()
    if x.std() == 0:
        continue
    for j, Pd in enumerate(periods):
        ph = 2 * math.pi * t0 / Pd
        pw[j] += (np.sum(x * np.cos(ph)) ** 2 + np.sum(x * np.sin(ph)) ** 2) / len(x)
top = np.argsort(pw)[::-1][:6]
base = np.median(pw)
print(
    "  periodogram of the level over wall time: top periods (us, power/median): "
    + " ".join(f"{periods[j]:.0f}:{pw[j]/base:.1f}" for j in top)
)
# dispatch period itself (typical t0 spacing), for aliasing
sp = np.concatenate([np.diff(t0) for t0, h, us in per])
print(
    f"  dispatch spacing median {np.median(sp):.0f} us (q10 {np.quantile(sp,.1):.0f}, q90 {np.quantile(sp,.9):.0f}); pass period ~{8*np.median(sp):.0f} us"
)
