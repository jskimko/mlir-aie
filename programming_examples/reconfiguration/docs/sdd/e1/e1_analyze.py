#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""E1 campaign analysis: per-level medians, paired differences, ratios (with and without floors) and 2x2
interactions, driven by a contrasts JSON:
  {"levels": [label...],
   "diff": [[name, a, b]...],                      a - b
   "ratio": [[name, a, b, fa, fb]...],             a/b and (a-fa)/(b-fb)
   "interaction": [[name, y00, y10, y01, y11]...]}
usage: e1_analyze.py <tag> <contrasts.json> [--out F]
Reads $TMPDIR/cp_<tag>.txt and the samples of every (rep, label) whose line is result=PASS (a FAIL under tally
is discarded); files are cp_<tag>_<label>_rep<k>_r<try>.samples. Statistic: median of per-invocation medians over
configs 2..NUM (as T12)."""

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


def read_cfg(path):
    """run-stream sample times of configs >= 2 (config 1 is the cold one)."""
    xs = []
    for l in open(path).read().splitlines()[1:]:
        p = l.split()
        if p[2] == "run" and int(p[0]) >= 0 and int(p[1]) >= 2:
            xs.append(float(p[3]))
    return xs


class Data:
    def __init__(self, tmp, tag):
        self.files = passing(tmp, tag)
        self.cache = {}

    def inv(self, label):
        if label not in self.cache:
            out = {}
            for k, f in self.files.get(label, {}).items():
                xs = read_cfg(f)
                if xs:
                    out[k] = ls.invocation_stats(xs)["median"]
            self.cache[label] = out
        return self.cache[label]


def run(tag, spec, tmp):
    d = Data(tmp, tag)
    lines = [f"# {tag}: per-level median of per-invocation medians (configs 2..NUM), us"]
    for l in spec.get("levels", []):
        v = d.inv(l)
        if not v:
            lines.append(f"{l:28s} no data")
            continue
        lo, hi = ls.boot_ci(list(v.values())) if len(v) > 1 else (float("nan"),) * 2
        lines.append(f"{l:28s} n={len(v):3d} median {st.median(v.values()):9.2f} [{lo:.2f},{hi:.2f}]")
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
