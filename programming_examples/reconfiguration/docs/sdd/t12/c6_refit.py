#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# C6 refit (HANDOFF problem 4), offline. Fits the shim-parallel latency model to
# campaign t12e (gap60 medians of the per-invocation median) over the 30
# shim-parallel arms, with leave-one-out error, against competitor models, and
# predicts llama's within-column multicast saving per token.
#
# Features per arm (arm_counts.py, config_1 row): crit = critical-path awaits,
# lane = busiest-lane words, bdw = BD writes, words = control payload words,
# cols, tiles = cols * rows.
# Models (least squares; the knee K of a hinge model is chosen by grid search
# inside every fit, so a held-out arm never informs its own K):
#   registered  T = F + c_aw (crit-2) + s max(0, lane-K) - c_col (8-cols) + c_bd cols (bdw/cols - 18), the
#               pre-T12 parameters, not refit
#   hinge       T = a + b crit + s max(0, lane-K) + c cols + d bdw        (the registered form, refit)
#   hinge+tile  hinge + e tiles                                            (adds a per-tile term)
#   linear-lane T = a + b crit + s lane + c cols + d bdw                  (no knee)
#   total-words T = a + b crit + s words + c cols + d bdw                 (total payload, not the busiest lane)
# usage: c6_refit.py <tmpdir>   (reads t12_arms.txt, t12_counts_<arm>.csv, t12e_result.txt,
#        c6_llama_ctrlpkt_parallel{,_column}.csv)

import csv
import statistics as st
import sys

import numpy as np

T = sys.argv[1] if len(sys.argv) > 1 else "."
KGRID = list(range(0, 12001, 100))


def counts(path, entry=None):
    rows = [
        r
        for r in csv.DictReader(l for l in open(path) if not l.startswith("SUMMARY"))
        if r["entry"] != "init" and r["crit_awaits"] != "n/a"
    ]
    return [r for r in rows if entry is None or r["entry"] == entry]


def feats(r, cols, rows):
    return dict(
        crit=int(r["crit_awaits"]),
        lane=int(r["busiest_words_sum"]),
        bdw=int(r["bd_writes"]),
        words=int(r["ctrl_bytes"]) / 4,
        cols=cols,
        tiles=cols * rows,
    )


meas = {}
for l in open(f"{T}/t12e_result.txt"):
    f = l.split()
    if len(f) > 3 and f[0].startswith("g_") and f[1] == "40":
        meas[f[0][2:]] = float(f[3])

arms = {}
for l in open(f"{T}/t12_arms.txt"):
    f = l.split()
    if len(f) < 3:
        continue
    n, flags = f[1], " ".join(f[2:])
    # The shim-parallel domain: not the DATA=1 floors, not the column-sequential
    # probe (a different delivery schedule, reported separately).
    if (
        "PARALLEL=1" not in flags
        or "DATA=1" in flags
        or "PROBE_COLSEQ=1" in flags
        or n not in meas
    ):
        continue
    cols = int(flags.split("COLS=")[1].split()[0])
    rows = int(flags.split("ROWS=")[1].split()[0])
    r = counts(f"{T}/t12_counts_{n}.csv", "config_1")
    if r:
        arms[n] = feats(r[0], cols, rows)
names = sorted(arms)
y = np.array([meas[n] for n in names])


def design(fs, kind, K):
    cols = {
        "hinge": ["crit", "hinge", "cols", "bdw"],
        "hinge+tile": ["crit", "hinge", "cols", "bdw", "tiles"],
        "linear-lane": ["crit", "lane", "cols", "bdw"],
        "total-words": ["crit", "words", "cols", "bdw"],
    }[kind]
    X = []
    for f in fs:
        g = dict(f, hinge=max(0.0, f["lane"] - K))
        X.append([1.0] + [g[c] for c in cols])
    return np.array(X)


def fit(fs, ys, kind):
    best = None
    for K in KGRID if "hinge" in kind else [0]:
        X = design(fs, kind, K)
        beta, *_ = np.linalg.lstsq(X, ys, rcond=None)
        sse = float(np.sum((X @ beta - ys) ** 2))
        if best is None or sse < best[0]:
            best = (sse, K, beta)
    return best[1], best[2]


def predict(f, kind, K, beta):
    return float((design([f], kind, K) @ beta)[0])


def registered(f):
    F, s, K, c_aw, c_col, c_bd = 119.1, 1.5, 2400, 7.0, 7.5, 0.35
    return (
        F
        + c_aw * (f["crit"] - 2)
        + s * max(0, f["lane"] - K) / 1000
        - c_col * (8 - f["cols"])
        + c_bd * f["cols"] * (f["bdw"] / f["cols"] - 18)
    )


fs = [arms[n] for n in names]
off = counts(f"{T}/c6_llama_ctrlpkt_parallel.csv")
col = counts(f"{T}/c6_llama_ctrlpkt_parallel_column.csv")
assert [r["entry"] for r in off] == [r["entry"] for r in col]


def llama_delta(pred):
    # Per token: sum over configurations of T(column) - T(off). Every
    # configuration keeps its columns across the two arms, so cols/tiles
    # cancel; set them equal.
    return sum(pred(feats(c, 8, 4)) - pred(feats(o, 8, 4)) for o, c in zip(off, col))


print(f"C6 refit on t12e, {len(names)} shim-parallel arms (gap60 median, us)")
print(
    f"{'model':12s} {'K':>5s} {'fit med|err|':>12s} {'LOO med|err|':>12s} {'LOO worst':>10s} "
    f"{'llama mcast/token':>18s}  parameters"
)
res = {}
e = [abs(registered(f) - v) / v * 100 for f, v in zip(fs, y)]
print(
    f"{'registered':12s} {2400:5d} {st.median(e):11.1f}% {'(no fit)':>12s} {max(e):9.1f}% "
    f"{llama_delta(registered):+17.0f}   F 119.1 c_aw 7.0 s 1.5/kw c_col 7.5 c_bd 0.35"
)
for kind in ["hinge", "hinge+tile", "linear-lane", "total-words"]:
    K, beta = fit(fs, y, kind)
    fe = [abs(predict(f, kind, K, beta) - v) / v * 100 for f, v in zip(fs, y)]
    loo = []
    for i in range(len(fs)):
        Ki, bi = fit(fs[:i] + fs[i + 1 :], np.delete(y, i), kind)
        loo.append((names[i], abs(predict(fs[i], kind, Ki, bi) - y[i]) / y[i] * 100))
    worst = max(loo, key=lambda t: t[1])
    le = [v for _, v in loo]
    d = llama_delta(lambda f: predict(f, kind, K, beta))
    res[kind] = (st.median(le), worst, d)
    par = " ".join(f"{b:.4g}" for b in beta)
    print(
        f"{kind:12s} {K if 'hinge' in kind else '-':>5} {st.median(fe):11.1f}% {st.median(le):11.1f}% "
        f"{worst[1]:9.1f}% {d:+17.0f}   beta [{par}]  (worst LOO: {worst[0]})"
    )
print(
    "measured llama within-column multicast, paired (t12d llama block): -102 us/token [-164, -12]"
)
S = lambda k, rs: sum(int(r[k]) for r in rs)
print(
    f"llama per token, column - off: busiest-lane words {S('busiest_words_sum', col) - S('busiest_words_sum', off):+d}, "
    f"BD writes {S('bd_writes', col) - S('bd_writes', off):+d}, critical awaits "
    f"{S('crit_awaits', col) - S('crit_awaits', off):+d}; implied us per 1000 lane words "
    f"{-102 / ((S('busiest_words_sum', off) - S('busiest_words_sum', col)) / 1000):+.3f}"
)
