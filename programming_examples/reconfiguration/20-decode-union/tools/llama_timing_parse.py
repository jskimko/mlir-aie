#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Offline: llama timing campaign -> per-arm token dispatch medians and paired contrasts. Per invocation the statistic
is the median of per-token decode dispatch times after 3 warm tokens; contrasts pair invocations by rep.
usage: llama_timing_parse.py TAG"""

import glob, os, re, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "19-ctrl-multicast-bench", "tools"))
import lat_stats as L

T = os.environ["TMPDIR"]
tag = sys.argv[1]
ok = {}
for line in open(f"{T}/lt_{tag}.txt"):
    m = re.match(r"rep=(\d+) (\S+) try=(\d) rc=0 tokens=(\d+)", line)
    if m and int(m.group(4)) >= 31:
        ok[(m.group(2), int(m.group(1)))] = int(m.group(3))
arms = sorted({a for a, _ in ok})
med, mn = {}, {}
for a in arms:
    med[a], mn[a] = {}, {}
    for (b, k), t in ok.items():
        if b == a:
            xs = [
                float(x)
                for x in open(f"{T}/lt_{tag}_{a}_rep{k}_r{t}.disp").read().split()
            ][3:]
            med[a][k], mn[a][k] = st.median(xs), min(xs)
print(f"{'arm':26s} n   median of per-invocation token medians (us) [sd]   min")
for a in arms:
    v = list(med[a].values())
    print(
        f"{a:26s} {len(v):2d}  {st.median(v):10.1f} [{L.between_sd(v):6.1f}]   {st.median(mn[a].values()):10.1f}"
    )
for base in ("ctrlpkt_parallel", "ctrlpkt"):
    for a in arms:
        if a != base and (
            a.startswith(base + "_")
            or (base == "ctrlpkt_parallel" and a in ("expand",))
        ):
            p = L.paired(med[base], med[a])
            tb = st.median(med[base].values())
            print(
                f"{base} - {a:24s} {p['median_diff']:8.1f} us [{p['lo']:8.1f}, {p['hi']:8.1f}]  {p['pos']}+/{p['neg']}-  "
                f"= {p['median_diff'] / tb:+.3%} of {base}'s token"
            )
