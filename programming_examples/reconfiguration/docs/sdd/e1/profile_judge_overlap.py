#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 revision 4: which judged arms share a configuration with a C0 profiling arm, and which constants that arm feeds.

  profile_judge_overlap.py [--out profile_judge_overlap.txt]

A configuration is the rung and every knob of an arms line except the run-only ones (COND, WARMUP, ITERS, SAMPLES),
with knobs at their no-op value dropped (PROBE_S2=0, PROBE_SPLIT/PROBE_WAVES 0 or 1, CTRL_MCAST=off, an empty
SPAN_GROUPS, DATA/DATA_ENTRY/EMPTY_ENTRY=0), so rung, METHOD and every design knob, PAD, ROWS, COLS and NUM match.
Judged maps: C1, C2a, C2b, C3, C6, C7a, C7b_L0..3 (C0 and C7p are the profiling maps). Each C0 label's constants come
from c0_profile_spec.json (a label named nowhere in it feeds none: MF-2's split sweep feeds the form choice, the A/A
and the _nop arms feed no constant). model_fit.py predict-profiled --overlap takes the file: its headline error is
over the arms NOT listed (held-out configurations), with the all-arms figures beside it.
"""

import argparse
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
JUDGED = ["c1", "c2a", "c2b", "c3", "c6", "c7a", "c7b_L0", "c7b_L1", "c7b_L2", "c7b_L3"]
RUNONLY = {"COND", "WARMUP", "ITERS", "SAMPLES"}
NOOP = {
    "PROBE_S2": {"0"},
    "PROBE_SPLIT": {"0", "1"},
    "PROBE_WAVES": {"0", "1"},
    "CTRL_MCAST": {"off"},
    "SPAN_GROUPS": {""},
    "DATA": {"0", ""},
    "DATA_ENTRY": {"0", ""},
    "EMPTY_ENTRY": {"0", ""},
}


def config(line):
    """(label, configuration key) of one arms line."""
    f = line.split()
    kv = dict(t.split("=", 1) for t in f[2:] if "=" in t)
    key = (f[0],) + tuple(
        sorted(
            (k, v)
            for k, v in kv.items()
            if k not in RUNONLY and v not in NOOP.get(k, set())
        )
    )
    return f[1].split("@")[0], key


def arms(path):
    return [
        config(l)
        for l in open(path).read().splitlines()
        if l.strip() and not l.lstrip().startswith("#")
    ]


def feeds(spec):
    """{C0 label: [constant names]} from an e1_profile spec."""
    out = {}

    def add(lab, what):
        out.setdefault(lab, [])
        if what not in out[lab]:
            out[lab].append(what)

    for lab in spec.get("rtt", []):
        add(lab, "rtt")
    for key in ("rtt_waves", "rtt_x3b"):
        for lab in spec.get(key, [[], []])[1]:
            add(lab, key)
    if "reset" in spec:
        add(spec["reset"], "reset")
    if "knee" in spec:
        add(spec["knee"]["floor"], "K, lane_rate (floor)")
        for p in spec["knee"]["points"]:
            add(p[0], "K, lane_rate")
            if len(p) == 4:
                add(p[2], "K, lane_rate (floor)")
    for key in ("bd", "issue", "issue_epoch"):
        for p in spec.get(key, {}).get("points", []):
            add(p[0], key)
            add(p[1], f"{key} (floor)")
    fl = spec.get("floor", {})
    for g, lab in (fl.items() if isinstance(fl, dict) else [("all", fl)]):
        add(
            lab,
            f"floor[{g}] (C0 only: judged levels add the judged campaign's own _fl)",
        )
    return out


def overlap(e_dir):
    spec = json.load(open(os.path.join(e_dir, "c0_profile_spec.json")))
    fd = feeds(spec)
    c0 = {}
    for lab, key in arms(os.path.join(e_dir, "c0_arms.txt")):
        c0.setdefault(key, []).append(lab)
    rows = []
    for m in JUDGED:
        p = os.path.join(e_dir, f"{m}_arms.txt")
        for lab, key in arms(p):
            if key in c0:
                cs = []
                for c in c0[key]:
                    cs += [x for x in fd.get(c, []) if x not in cs]
                rows.append(
                    (
                        lab,
                        m,
                        ",".join(c0[key]),
                        "; ".join(cs)
                        or "none (MF-2 form choice, A/A or empty dispatch)",
                    )
                )
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", default=os.path.join(HERE, "profile_judge_overlap.txt"))
    a = ap.parse_args()
    rows = overlap(HERE)
    with open(a.out, "w") as f:
        f.write(
            "# judged arms sharing a configuration with a C0 profiling arm (profile_judge_overlap.py); spec vault "
            "354daf0 amendment 2\n# predict-profiled --overlap: the headline error is over the arms NOT listed "
            "(held-out configurations); the all-arms figures are beside it\n"
            "# label\tjudged map\tC0 arm(s)\tconstants the C0 arm feeds\n"
        )
        for r in rows:
            f.write("\t".join(r) + "\n")
    print(f"{len(rows)} judged arm lines share a configuration with C0 -> {a.out}")
