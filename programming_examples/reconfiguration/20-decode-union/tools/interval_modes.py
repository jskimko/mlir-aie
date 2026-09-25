#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Offline, the A0 interval block (tags int1..int3, samples in $TMPDIR): the mode
structure of the per-invocation medians, and two statistics that see a shift in
mode occupancy. Per arm and class, the invocations are split at a fixed histogram
trough; a mode's centre is the median of the invocations within 12 us of the
trough on its side. The count-weighted mean of paired (off - column) differences
is taken over the comparator's token. usage: interval_modes.py [COMPARATOR_US]"""

import glob, os, re, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "19-ctrl-multicast-bench", "tools"))
import lat_stats as L

T = os.environ["TMPDIR"]
comparator = float(sys.argv[1]) if len(sys.argv) > 1 else 91414.0
count = dict(rmsnorm=17, gemv_out_head=1)  # every other class: 16 per token
trough = {
    "gemv_rope": 270,
    "transpose": 117,
    "gemv_softmax": 263,
    "gemv_attn_out": 246,
    "rmsnorm": 74.5,
    "gemv_kv": 190,
}

med = {}
for f in glob.glob(f"{T}/cp_int[123]_*_rep*_r*.samples"):
    arm, cls, rep = re.match(
        r".*/cp_int\d_(bw|column1|off1)_(.+)_rep(\d+)_r\d+\.samples", f
    ).groups()
    med[(cls, arm, int(rep))] = st.median(L.read_samples(f))

for cls, t in trough.items():
    row = []
    for arm in ("off1", "column1"):
        x = [v for (c, a, _), v in med.items() if c == cls and a == arm]
        lo = st.median(v for v in x if t - 12 < v <= t)
        hi = st.median(v for v in x if t < v < t + 12)
        low = sum(v <= t for v in x)
        row.append(
            f"{arm}: low {low}/{len(x)} modes {lo:.1f}|{hi:.1f} (sep {hi - lo:.1f})"
        )
    print(cls, "; ".join(row))

tot = 0.0
for cls in sorted({c for c, _, _ in med}):
    reps = sorted(r for c, a, r in med if c == cls and a == "off1")
    diffs = [med[(cls, "off1", r)] - med[(cls, "column1", r)] for r in reps]
    tot += count.get(cls, 16) * st.mean(diffs)
print(
    f"count-weighted mean of paired differences {tot:.1f} us/token"
    f" = {tot / comparator:.3%} of {comparator:.1f}"
)
