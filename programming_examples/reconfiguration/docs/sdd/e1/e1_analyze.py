#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""E1 campaign analysis: per-level medians, paired differences, ratios (with and without floors) and 2x2
interactions, driven by a contrasts JSON:
  {"levels": [label...],
   "diff": [[name, a, b]...],                      a - b
   "ratio": [[name, a, b, fa, fb]...],             a/b and (a-fa)/(b-fb)
   "interaction": [[name, y00, y10, y01, y11]...],  I = (y11-y01)-(y10-y00)
   "slope": [[name, [x...], [label...]]...],        per-rep least-squares slope of level against x
   "slope_diff": [[name, [x...], [a...], [b...]]...],  per-rep slope(a) - slope(b)
   "first_excl0": [[name, [[x, a, b]...]]...],     the smallest x whose paired a - b CI excludes 0
   "num1": [label...],                              NUM=1 arms: their statistic reads config 1
   "init_dispatch": {alias: label, ...}}            alias = per-invocation METRICS init_dispatch_us of label's own
                                                    run log (e.g. the write32 empty-image load = the partition reset);
                                                    usable as a level or in diff/ratio/slope like any label
Other keys (notes, registered claims) are ignored.
Every level line also carries the arm's delayed share (final handoff 2026-10-01): of the arm's pooled per-dispatch
samples (the same configs as the statistic, every PASS rep), the share more than 40 us above their 5th percentile,
and the undelayed level (handoff 2026-10-01, analytic model): the median of per-invocation medians over only the
dispatches at or below that threshold, with its bootstrap CI.
usage: e1_analyze.py <tag> <contrasts.json> [--out F]
Reads $TMPDIR/cp_<tag>.txt and the samples of every (rep, label) whose line is result=PASS (a FAIL under tally
is discarded); files are cp_<tag>_<label>_rep<k>_r<try>.samples. Statistic: median of per-invocation medians over
configs 2..NUM (as T12); a label listed in num1 (NUM=1: warm_N1, rung 17) uses config 1.
"""

import argparse
import json
import os
import re
import statistics as st
import sys

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import lat_stats as ls

LINE = re.compile(r"rep=(\d+) (\S+) try=(\d+) .*result=([A-Z]+)")


def passing(tmp, tag):
    """{(label): {rep: samples path}} for the PASS lines of cp_<tag>.txt."""
    out = {}
    for l in open(f"{tmp}/cp_{tag}.txt").read().splitlines():
        m = LINE.match(l)
        if m and m.group(4) == "PASS":
            k, label, t = int(m.group(1)), m.group(2), int(m.group(3))
            p = f"{tmp}/cp_{tag}_{label}_rep{k}_r{t}.samples"
            if os.path.exists(p):
                out.setdefault(label, {})[k] = p
    return out


def read_cfg(path, num1=False):
    """run-stream sample times of configs >= 2 (config 1 is the cold one). A NUM=1 arm (num1: every dispatch is
    config 1) uses every config-1 time instead; any other file with no config >= 2 is warned about and gives no
    data."""
    runs = []
    for l in open(path).read().splitlines()[1:]:
        p = l.split()
        if p[2] == "run" and int(p[0]) >= 0:
            runs.append((int(p[1]), float(p[3])))
    if num1:
        return [t for c, t in runs if c == 1]
    xs = [t for c, t in runs if c >= 2]
    if not xs:
        print(
            f"warning: {path}: no config >= 2 sample and the label is not in 'num1'",
            file=sys.stderr,
        )
    return xs


def slope(xs, ys):
    """least-squares slope of ys against xs."""
    mx, my = st.mean(xs), st.mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum(
        (x - mx) ** 2 for x in xs
    )


def per_rep_slopes(xs, levels):
    """{rep: slope} over the reps every label in levels (one {rep: level} per x) has."""
    reps = sorted(set.intersection(*(set(v) for v in levels)))
    return {k: slope(xs, [v[k] for v in levels]) for k in reps}


def ci_line(name, d):
    vals = list(d.values())
    lo, hi = ls.boot_ci(vals) if len(vals) > 1 else (float("nan"),) * 2
    med = st.median(vals) if vals else float("nan")
    return f"{name:28s} n={len(vals):3d} {med:+9.3f} [{lo:+.3f}, {hi:+.3f}]"


DISPATCH = re.compile(r"init_dispatch_us=(\d+(?:\.\d+)?)")


class Data:
    def __init__(self, tmp, tag, num1=(), init_dispatch=None):
        self.files = passing(tmp, tag)
        self.num1 = set(num1)
        self.init_dispatch = dict(init_dispatch or {})
        self.cache = {}

    def delayed_share(self, label, over=40.0):
        """(share, dispatches): pooled dispatches more than `over` us above the pooled 5th percentile."""
        xs = sorted(
            t
            for f in self.files.get(label, {}).values()
            for t in read_cfg(f, label in self.num1)
        )
        if not xs:
            return float("nan"), 0
        p5 = xs[int(0.05 * (len(xs) - 1))]
        return sum(t > p5 + over for t in xs) / len(xs), len(xs)

    def undelayed(self, label, over=40.0):
        """{rep: median of that invocation's dispatches at or below the pooled 5th percentile + `over` us}."""
        per = {
            k: read_cfg(f, label in self.num1)
            for k, f in self.files.get(label, {}).items()
        }
        xs = sorted(t for v in per.values() for t in v)
        if not xs:
            return {}
        cut = xs[int(0.05 * (len(xs) - 1))] + over
        return {
            k: st.median(u) for k, v in per.items() if (u := [t for t in v if t <= cut])
        }

    def inv(self, label):
        if label not in self.cache and label in self.init_dispatch:
            out = {}
            for k, f in self.files.get(self.init_dispatch[label], {}).items():
                m = DISPATCH.search(open(f[: -len(".samples")] + ".log").read())
                if m:
                    out[k] = float(m.group(1))
            self.cache[label] = out
        if label not in self.cache:
            out = {}
            for k, f in self.files.get(label, {}).items():
                xs = read_cfg(f, label in self.num1)
                if xs:
                    out[k] = ls.invocation_stats(xs)["median"]
            self.cache[label] = out
        return self.cache[label]


def run(tag, spec, tmp):
    d = Data(tmp, tag, spec.get("num1", []), spec.get("init_dispatch"))
    lines = [
        f"# {tag}: per-level median of per-invocation medians (configs 2..NUM), us"
    ]
    for l in spec.get("levels", []):
        v = d.inv(l)
        if not v:
            lines.append(f"{l:28s} no data")
            continue
        lo, hi = ls.boot_ci(list(v.values())) if len(v) > 1 else (float("nan"),) * 2
        share, nd = (
            d.delayed_share(l) if l not in d.init_dispatch else (float("nan"), 0)
        )
        u = d.undelayed(l) if l not in d.init_dispatch else {}
        ulo, uhi = ls.boot_ci(list(u.values())) if len(u) > 1 else (float("nan"),) * 2
        und = (
            f" undelayed {st.median(u.values()):.2f} [{ulo:.2f},{uhi:.2f}]" if u else ""
        )
        lines.append(
            f"{l:28s} n={len(v):3d} median {st.median(v.values()):9.2f} [{lo:.2f},{hi:.2f}]"
            f" delayed {share:.3f} of {nd}{und}"
        )

    def warn(*labels):
        for l in labels:
            if not d.inv(l):
                lines.append(f"no data: {l}")

    lines.append("# diffs (a - b), median of per-rep differences [bootstrap 95%]")
    for name, a, b in spec.get("diff", []):
        warn(a, b)
        r = ls.paired(d.inv(a), d.inv(b))
        lines.append(
            f"{name:28s} n={r['n']:3d} {r['median_diff']:+8.1f} [{r['lo']:+.1f}, {r['hi']:+.1f}]"
        )
    lines.append("# ratios a/b, then floor-subtracted (a-fa)/(b-fb)")
    for name, a, b, fa, fb in spec.get("ratio", []):
        warn(a, b, fa, fb)
        r0 = ls.paired_ratio(d.inv(a), d.inv(b))
        r1 = ls.paired_ratio(d.inv(a), d.inv(b), d.inv(fa), d.inv(fb))
        lines.append(
            f"{name:28s} raw n={r0['n']:3d} {r0['median_ratio']:.3f} [{r0['lo']:.3f}, {r0['hi']:.3f}]"
            f"; floors n={r1['n']:3d} {r1['median_ratio']:.3f} [{r1['lo']:.3f}, {r1['hi']:.3f}]"
        )
    lines.append("# interactions I = (y11-y01)-(y10-y00)")
    for name, y00, y10, y01, y11 in spec.get("interaction", []):
        warn(y00, y10, y01, y11)
        r = ls.interaction(*(d.inv(y) for y in (y00, y10, y01, y11)))
        lines.append(
            f"{name:28s} n={r['n']:3d} {r['median_I']:+8.1f} [{r['lo']:+.1f}, {r['hi']:+.1f}]"
        )
    lines.append(
        "# slopes: per-rep least-squares slope of level against x, us per x unit"
    )
    for name, xs, labels in spec.get("slope", []):
        warn(*labels)
        lines.append(ci_line(name, per_rep_slopes(xs, [d.inv(l) for l in labels])))
        # the same slope over the undelayed levels (dispatches <= pooled p5 + 40 us)
        u = per_rep_slopes(xs, [d.undelayed(l) for l in labels])
        if u:
            lines.append(ci_line(f"{name} [undelayed]", u))
    lines.append("# slope differences: per-rep slope(a) - slope(b)")
    for name, xs, la, lb in spec.get("slope_diff", []):
        warn(*la, *lb)
        sa = per_rep_slopes(xs, [d.inv(l) for l in la])
        sb = per_rep_slopes(xs, [d.inv(l) for l in lb])
        lines.append(
            ci_line(name, {k: sa[k] - sb[k] for k in sorted(set(sa) & set(sb))})
        )
    lines.append("# first x whose paired a - b CI excludes 0")
    for name, pts in spec.get("first_excl0", []):
        hit = "none"
        for x, a, b in sorted(pts, key=lambda p: p[0]):
            warn(a, b)
            r = ls.paired(d.inv(a), d.inv(b))
            if r["n"] > 1 and (r["lo"] > 0 or r["hi"] < 0):
                hit = f"{x} ({r['median_diff']:+.1f} [{r['lo']:+.1f}, {r['hi']:+.1f}])"
                break
        lines.append(f"{name:28s} {hit}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("contrasts")
    ap.add_argument("--out")
    a = ap.parse_args()
    tmp = os.environ.get("TMPDIR", "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
    text = run(a.tag, json.load(open(a.contrasts)), tmp)
    print(text, end="")
    if a.out:
        open(a.out, "w").write(text)
