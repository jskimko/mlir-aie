#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Per-invocation latency statistics for control-multicast campaigns: read the
harness's per-dispatch samples (--samples), reduce each invocation to its
candidate statistics, and compare arms across invocations."""

import math
import random
import statistics as st

STATS = ("min", "q10", "q25", "median")


def read_samples(path):
    out = []
    for line in open(path).read().splitlines()[1:]:
        p, _, stream, us, ok = line.split()
        if int(p) >= 0 and stream == "run" and ok == "1":
            out.append(float(us))
    return out


def _q(xs, q):
    s = sorted(xs)
    return s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))]


def invocation_stats(xs):
    s = sorted(xs)
    k = int(0.1 * len(s))
    core = s[k : len(s) - k] or s
    return {
        "min": s[0],
        "q10": _q(s, 0.10),
        "q25": _q(s, 0.25),
        "median": st.median(s),
        "mean": st.mean(s),
        "trimmed": st.mean(core),
    }


def between_sd(values):
    return st.stdev(values) if len(values) > 1 else float("nan")


def pick_statistic(per_invocation):
    return min(STATS, key=lambda k: between_sd([d[k] for d in per_invocation]))


def boot_ci(xs, stat=st.median, n=20000, seed=0):
    r = random.Random(seed)
    b = sorted(stat(r.choices(xs, k=len(xs))) for _ in range(n))
    return b[int(0.025 * n)], b[int(0.975 * n)]


def paired(a, b):
    reps = sorted(set(a) & set(b))
    d = [a[k] - b[k] for k in reps]
    lo, hi = boot_ci(d) if len(d) > 1 else (float("nan"),) * 2
    return {
        "n": len(d),
        "median_diff": st.median(d) if d else float("nan"),
        "lo": lo,
        "hi": hi,
        "pos": sum(x > 0 for x in d),
        "neg": sum(x < 0 for x in d),
    }


def _reps(*ds):
    return sorted(set.intersection(*(set(d) for d in ds)))


def paired_ratio(a, b, fa=None, fb=None):
    fa = {k: 0.0 for k in a} if fa is None else fa
    fb = {k: 0.0 for k in b} if fb is None else fb
    reps = _reps(a, b, fa, fb)
    r = [(a[k] - fa[k]) / (b[k] - fb[k]) for k in reps if b[k] - fb[k] > 0]
    lo, hi = boot_ci(r) if len(r) > 1 else (float("nan"),) * 2
    return {
        "n": len(r),
        "median_ratio": st.median(r) if r else float("nan"),
        "lo": lo,
        "hi": hi,
    }


def interaction(y00, y10, y01, y11):
    reps = _reps(y00, y10, y01, y11)
    d = [(y11[k] - y01[k]) - (y10[k] - y00[k]) for k in reps]
    lo, hi = boot_ci(d) if len(d) > 1 else (float("nan"),) * 2
    return {
        "n": len(d),
        "median_I": st.median(d) if d else float("nan"),
        "lo": lo,
        "hi": hi,
    }


def power_n(sd, effect, z=2.8):
    return math.ceil(2 * (z * sd / effect) ** 2)
