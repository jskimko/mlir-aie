#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 revision 4, C6 (span width): the offline counts per arm, and explanation items (ii) and (iii).

  c6_counts.py <c6_arms.txt> <counts dir> <out dir>

For every timed control arm of the map (METHOD=ctrlpkt, not a DATA=1 floor), from counts/<builddir>.json (arm_counts
--json; the arm's first timed entry, config_2, or config_1 on the NUM=1 matmul) and the build's overlay routing
(<prj>/input_physical.mlir, x6_routing's trunk count for that entry's config device):
  host_bytes     control bytes the shim DMAs read from host memory (ctrl_bytes)
  lane_words     busiest-lane words (max_lane_words); lane_per_epoch = the busiest lane's words in each epoch
  epochs         drained epochs; crit_awaits = awaits on the critical path; drains = ctrl_awaits (every await)
  trunk_rules    overlay rule slots on each shim column's source-trunk port (row 0, the busiest slave port),
                 "c0/c1/.../c7"; trunk_max = the most, tightest = the device's tightest port (of 4 slots)
  bd_writes      BD writes; host_ops = W + BW + MW + SYNC + PATCH (the CP's host operations)
Writes <out>/c6_counts.txt (one row per arm) and <out>/c6_vs_column.txt (iii: every span arm minus the width-1
`col` arm at the same point, per count; (ii) is the w<w> / w<w>s2 pair of each point, both rows present).
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import model_fit as mf  # noqa: E402
import x6_routing as xr  # noqa: E402

COLS = [
    "host_bytes",
    "lane_words",
    "lane_per_epoch",
    "epochs",
    "crit_awaits",
    "drains",
    "trunk_rules",
    "trunk_max",
    "tightest",
    "bd_writes",
    "host_ops",
]
NUMERIC = [
    "host_bytes",
    "lane_words",
    "epochs",
    "crit_awaits",
    "drains",
    "trunk_max",
    "tightest",
    "bd_writes",
    "host_ops",
]


def arms(path):
    out = []
    for l in open(path).read().splitlines():
        if not l.strip() or l.lstrip().startswith("#"):
            continue
        rung, name, flags = l.split(None, 2)
        kv = dict(t.split("=", 1) for t in flags.split() if "=" in t)
        if kv.get("METHOD") != "ctrlpkt" or kv.get("DATA", "0") != "0":
            continue
        label, _, bdir = name.partition("@")
        out.append((rung, label, bdir, kv))
    return out


def trunk(physical, entry):
    D = xr.devices(open(physical).read())
    names = [n for n in D if n != "ctrl_pkt_overlay"]
    dev = f"{entry}_config" if f"{entry}_config" in D else names[0]
    tr = xr.shim_trunks(D[dev])
    _k, m = xr.tightest(D[dev])
    return (
        "/".join(str(v[1]) for _c, v in sorted(tr.items())),
        max(v[1] for v in tr.values()),
        m,
    )


def row(counts_json, physical=None):
    j = json.load(open(counts_json))
    rows, _fell_back = mf.timed_rows(j)
    r = rows[0]
    physical = physical or os.path.join(r["prj"], "input_physical.mlir")
    tr, tmax, tight = trunk(physical, r["entry"])
    return {
        "entry": r["entry"],
        "host_bytes": r["ctrl_bytes"],
        "lane_words": r["max_lane_words"],
        "lane_per_epoch": "/".join(str(w) for w in r["busiest_words"]),
        "epochs": r["epochs"],
        "crit_awaits": r["crit_awaits"],
        "drains": r["ctrl_awaits"],
        "trunk_rules": tr,
        "trunk_max": tmax,
        "tightest": tight,
        "bd_writes": r["bd_writes"],
        "host_ops": sum(r[k] for k in ("W", "BW", "MW", "SYNC", "PATCH")),
    }


def partner(label):
    """The width-1 (column) arm at the same point: c6_R4_w2s2_P1600 -> c6_R4_col_P1600, c6_mm_w4 -> c6_mm_col."""
    p = label.split("_")  # c6_<R|mm>_<mode>[_P<pad>]: the delivery is the third field
    return "_".join(p[:2] + ["col"] + p[3:])


def tables(amap, counts_dir):
    rows = {}
    for rung, label, bdir, _kv in amap:
        rows[label] = dict(
            row(os.path.join(counts_dir, f"{bdir}.json")), rung=rung, build=bdir
        )
    t = ["label\trung\tbuild\tentry\t" + "\t".join(COLS)]
    for label, r in rows.items():
        t.append(
            "\t".join(
                [label, r["rung"], r["build"], r["entry"]] + [str(r[c]) for c in COLS]
            )
        )
    v = [
        "span arm\tcolumn arm\t"
        + "\t".join(f"d_{c}" for c in NUMERIC)
        + "\ttrunk_rules (span | column)"
    ]
    for label, r in rows.items():
        f = label.split("_")
        if (
            f[0] != "c6" or len(f) < 3 or not f[2].startswith("w")
        ):  # span arms only (not the A/A label)
            continue
        c = rows.get(partner(label))
        if c is None:
            continue
        v.append(
            "\t".join(
                [label, partner(label)]
                + [str(r[k] - c[k]) for k in NUMERIC]
                + [f"{r['trunk_rules']} | {c['trunk_rules']}"]
            )
        )
    return "\n".join(t) + "\n", "\n".join(v) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    a, v = tables(arms(sys.argv[1]), sys.argv[2])
    os.makedirs(sys.argv[3], exist_ok=True)
    open(os.path.join(sys.argv[3], "c6_counts.txt"), "w").write(a)
    open(os.path.join(sys.argv[3], "c6_vs_column.txt"), "w").write(v)
