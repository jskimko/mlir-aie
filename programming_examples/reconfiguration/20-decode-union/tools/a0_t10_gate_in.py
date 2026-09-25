#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Offline, the A0 interval block (tags int1..int3) -> $TMPDIR/a0_gate_in.json (gate.py's schema), then the
committed gate.py decides. Only tries whose cp_<tag>.txt line is result=PASS are used (a failed try can still carry
completed samples). Arms: multicast = column1 (u_column_ps1), comparator = ps_off (u_off_ps1), bw for part (a).
"""

import glob, json, os, re, statistics as st, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "..", "19-ctrl-multicast-bench", "tools")
sys.path.insert(0, TOOLS)
import lat_stats as L

T = os.environ["TMPDIR"]
man = json.load(open(os.path.join(HERE, "..", "build_gen", "manifest.json")))
counts = {c: v["dispatch_count"] for c, v in man["classes"].items()}
assert sum(counts.values()) == 178
tok = json.load(open(f"{T}/a0_token.json"))

passed = {}  # (label, rep) -> try
for tag in ("int1", "int2", "int3"):
    for line in open(f"{T}/cp_{tag}.txt"):
        m = re.match(r"rep=(\d+) (\S+) try=(\d) rc=0 timeouts=0 result=PASS", line)
        if m:
            passed[(m.group(2), int(m.group(1)))] = (tag, int(m.group(3)))


def arm(label, q="median"):
    out = {}
    for (lab, k), (tag, t) in passed.items():
        if lab == label:
            s = L.read_samples(f"{T}/cp_{tag}_{label}_rep{k}_r{t}.samples")
            assert len(s) == 30, (label, k, len(s))
            out[k] = L.invocation_stats(s)[q]
    return out


classes, report = {}, {}
for c in counts:
    col, off, bw = arm(f"column1_{c}"), arm(f"off1_{c}"), arm(f"bw_{c}")
    sv = L.paired(off, col)  # comparator - multicast: the multicast saving
    pa = L.paired(bw, off)  # blockwrites - ps_off: part (a)
    classes[c] = dict(
        count=counts[c],
        proxied=False,
        saving=[sv["lo"], sv["hi"]],
        partA=[pa["lo"], pa["hi"]],
    )
    mn = L.paired(arm(f"off1_{c}", "min"), arm(f"column1_{c}", "min"))
    report[c] = dict(
        n=(len(col), len(off), len(bw)),
        saving=sv,
        partA=pa,
        saving_min=mn,
        med=dict(
            column=st.median(col.values()),
            off=st.median(off.values()),
            bw=st.median(bw.values()),
        ),
    )
d = dict(
    classes=classes,
    comparator="ps_off",
    token_median_us=tok["ci"],
    share_28ms_check=None,
    payload_band_ok=None,
    admissible=True,
    median_control_ok=True,
    all_classes_present=True,
    threshold=0.02,
)
json.dump(d, open(f"{T}/a0_gate_in.json", "w"), indent=1)
json.dump(report, open(f"{T}/a0_gate_report.json", "w"), indent=1)
for c, r in report.items():
    s, p = r["saving"], r["partA"]
    print(
        f"{c:14s} n={r['n']} saving {s['median_diff']:7.2f} [{s['lo']:7.2f},{s['hi']:7.2f}] {s['pos']}+/{s['neg']}-"
        f"   partA {p['median_diff']:8.2f} [{p['lo']:8.2f},{p['hi']:8.2f}]"
    )
num = sum(counts[c] * report[c]["saving"]["median_diff"] for c in counts)
pa = sum(counts[c] * report[c]["partA"]["median_diff"] for c in counts)
nmin = sum(counts[c] * report[c]["saving_min"]["median_diff"] for c in counts)
tm = tok["median_of_medians"]
print(
    f"point: numerator {num:.1f} us, part (a) {pa:.1f} us, token {tm:.1f}, comparator token {tm - pa:.1f}"
)
print(
    f"point fractions: gate-denominator {num / (tm - pa):.4%}; unsubtracted token {num / tm:.4%}; "
    f"minimum-based {nmin / (tm - pa):.4%}; 322-config pre-fold (~120 ms) {num / 120000:.4%}"
)
print(
    subprocess.run(
        [sys.executable, f"{TOOLS}/gate.py", f"{T}/a0_gate_in.json"],
        capture_output=True,
        text=True,
    ).stdout.strip()
)
