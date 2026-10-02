#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Contrasts for the analytic-model microbenchmarks T-A, T-D, T-C reset + T-C2 (e1tcr) and T-R2: writes
contrasts_{ta,td,tcr,tr2,splr,pay}.json for e1_analyze.py. Levels are every arm of the arms file; each contrast's labels are
checked against it.

usage: tad_contrasts.py
"""

import json
import os

E1 = os.path.dirname(os.path.abspath(__file__))


def labels(arms):
    out = []
    for line in open(os.path.join(E1, arms)):
        if line.strip() and not line.startswith("#"):
            out.append(line.split()[1].split("@")[0])
    return out


def ta():
    c = {
        "notes": "T-A: cost of one L-word CP blockwrite = slope over N at fixed L (N = 0 is the base build).",
        "slope": [],
        "slope_diff": [],
    }
    for col in (1, 8):
        for L in (4, 16, 64, 256, 1024):
            c["slope"].append(
                [
                    f"T-A c{col} L{L} us per blockwrite",
                    [0, 16, 64],
                    [
                        f"ta_c{col}_P1024_base",
                        f"ta_c{col}_L{L}_N16",
                        f"ta_c{col}_L{L}_N64",
                    ],
                ]
            )
        c["slope"].append(
            [
                f"T-A c{col} L16048 us per blockwrite",
                [0, 4, 16],
                [
                    f"ta_c{col}_P16048_base",
                    f"ta_c{col}_L16048_N4",
                    f"ta_c{col}_L16048_N16",
                ],
            ]
        )
    for L in (4, 16, 64, 256, 1024):
        c["slope_diff"].append(
            [
                f"T-A c8 - c1 L{L} us per blockwrite",
                [0, 16, 64],
                ["ta_c8_P1024_base", f"ta_c8_L{L}_N16", f"ta_c8_L{L}_N64"],
                ["ta_c1_P1024_base", f"ta_c1_L{L}_N16", f"ta_c1_L{L}_N64"],
            ]
        )
    return c


def td():
    cols = list(range(1, 9))
    c = {
        "notes": "T-D: column-step localization; CPR-M1 level - floor per COLS (partition 8 and partition = COLS), "
        "phase primitive k1 - k0 per COLS.",
        "diff": [],
        "slope": [],
    }
    for fam, rows in (("m1", (2, 4)), ("m1p", (2,))):
        for r in rows:
            for n in cols:
                c["diff"].append(
                    [
                        f"T-D {fam} R{r} C{n} - floor",
                        f"td_{fam}_R{r}C{n}",
                        f"td_{fam}_R{r}C{n}_fl",
                    ]
                )
            for n in cols[1:]:
                c["diff"].append(
                    [
                        f"T-D {fam} R{r} C{n} - C{n - 1}",
                        f"td_{fam}_R{r}C{n}",
                        f"td_{fam}_R{r}C{n - 1}",
                    ]
                )
            c["slope"].append(
                [
                    f"T-D {fam} R{r} us per column",
                    cols,
                    [f"td_{fam}_R{r}C{n}" for n in cols],
                ]
            )
    for n in cols:
        c["diff"].append(
            [
                f"T-D R2 C{n} m1p - m1 (partition effect)",
                f"td_m1p_R2C{n}",
                f"td_m1_R2C{n}",
            ]
        )
        c["diff"].append([f"T-D pp C{n} k1 - k0", f"td_pp_C{n}_k1", f"td_pp_C{n}_k0"])
    for n in cols[1:]:
        c["diff"].append(
            [f"T-D pp k1 C{n} - C{n - 1}", f"td_pp_C{n}_k1", f"td_pp_C{n - 1}_k1"]
        )
    c["slope"].append(
        ["T-D pp k1 us per column", cols, [f"td_pp_C{n}_k1" for n in cols]]
    )
    c["slope"].append(
        ["T-D pp k0 us per column", cols, [f"td_pp_C{n}_k0" for n in cols]]
    )
    return c


def tcr():
    ws = (1, 2, 4, 8)
    c = {
        "notes": "T-C reset: empty-image load = rst - nop per width; T-C2: control-overlay load = ovl - ovlnop per width.",
        "diff": [],
        "slope": [],
    }
    for w in ws:
        c["diff"].append(
            [f"T-C reset w{w} rst - nop", f"tcr_rst_w{w}", f"tcr_nop_w{w}"]
        )
        c["diff"].append(
            [f"T-C2 overlay w{w} ovl - ovlnop", f"tc2_ovl_w{w}", f"tc2_ovlnop_w{w}"]
        )
        c["diff"].append(
            [
                f"T-C2 w{w} ovl - rst (overlay records beyond the empty-image reset)",
                f"tc2_ovl_w{w}",
                f"tcr_rst_w{w}",
            ]
        )
    c["slope"] += [
        ["T-C reset us per column", list(ws), [f"tcr_rst_w{w}" for w in ws]],
        ["T-C2 overlay us per column", list(ws), [f"tc2_ovl_w{w}" for w in ws]],
    ]
    return c


def tr2():
    ws = (1, 4, 64, 256, 1024, 4096)
    c = {
        "notes": "T-R2: per-phase cost at chain length W = slope over k in {0, 16, 64}; W > 1 rounds target memtile/core.",
        "slope": [],
        "diff": [["T-R2 k0 - nop", "tr2_k0", "tr2_nop"]],
    }
    for W in ws:
        c["slope"].append(
            [
                f"T-R2 W{W} us per phase",
                [0, 16, 64],
                ["tr2_k0", f"tr2_W{W}_k16", f"tr2_W{W}_k64"],
            ]
        )
    for k in (16, 64):
        c["slope"].append(
            [
                f"T-R2 k{k} us per data word (W 4..4096)",
                list(ws[1:]),
                [f"tr2_W{W}_k{k}" for W in ws[1:]],
            ]
        )
        c["diff"].append(
            [
                f"T-R2 k{k} W4 - W1 (target pair + 3 words)",
                f"tr2_W4_k{k}",
                f"tr2_W1_k{k}",
            ]
        )
    return c


def splr():
    c = {
        "notes": "Split replication: same builds as e1pg_split (session effect), WARMUP=20 (warm-up).",
        "diff": [
            ["splr k2 - k1 P0", "splr_k2_P0", "splr_k1_P0"],
            ["splr k8 - k1 P0", "splr_k8_P0", "splr_k1_P0"],
            ["splr k8 - k1 P8192", "splr_k8_P8192", "splr_k1_P8192"],
            ["splr k1 P0 w20 - w5", "splr_k1_P0_w20", "splr_k1_P0"],
            ["splr k8 P0 w20 - w5", "splr_k8_P0_w20", "splr_k8_P0"],
            ["splr k8 - k1 P0 w20", "splr_k8_P0_w20", "splr_k1_P0_w20"],
            ["splr floor - nop", "splr_fl", "splr_nop"],
        ],
        "interaction": [
            [
                "splr (k8-k1) P8192 - P0",
                "splr_k1_P0",
                "splr_k8_P0",
                "splr_k1_P8192",
                "splr_k8_P8192",
            ]
        ],
    }
    return c


def pay():
    pads = [0, 512, 1024, 2048, 4096, 8192, 15872]
    paths = ("w32", "sser", "pg1", "pcolg1")
    c = {
        "notes": "Combined payload: four paths at 4x8 on the PAD grid (max 15872), floors per path.",
        "slope": [],
        "diff": [],
    }
    for a in paths:
        c["slope"].append(
            [
                f"pay {a} us per 1000 PAD words",
                [p / 1000 for p in pads],
                [f"pay_{a}_P{p}" for p in pads],
            ]
        )
        c["diff"] += [
            [f"pay {a} - floor P{p}", f"pay_{a}_P{p}", f"pay_{a}_fl"] for p in pads
        ]
    for a, b in (
        ("sser", "w32"),
        ("pg1", "w32"),
        ("pcolg1", "w32"),
        ("pg1", "sser"),
        ("pcolg1", "pg1"),
    ):
        c["diff"] += [
            [f"pay {a}-{b} P{p}", f"pay_{a}_P{p}", f"pay_{b}_P{p}"] for p in pads
        ]
    return c


if __name__ == "__main__":
    for tag, arms, fn in (
        ("ta", "e1ta_arms_w5.txt", ta),
        ("td", "e1td_arms_w5.txt", td),
        ("tcr", "e1tcr_arms_w5.txt", tcr),
        ("tr2", "e1tr2_arms_w5.txt", tr2),
        ("splr", "e1splr_arms_w5.txt", splr),
        ("pay", "e1pay_arms_w5.txt", pay),
    ):
        c = fn()
        lv = labels(arms)
        used = {
            x
            for k in ("diff", "slope", "slope_diff", "interaction")
            for e in c.get(k, [])
            for x in json.dumps(e[1:]).split('"')[1::2]
        }
        missing = sorted(used - set(lv))
        if missing:
            raise SystemExit(
                f"{tag}: contrasts name labels not in {arms}: {missing[:5]}"
            )
        c["levels"] = lv
        with open(os.path.join(E1, f"contrasts_{tag}.json"), "w") as f:
            json.dump(c, f, indent=1)
            f.write("\n")
        print(
            tag,
            len(lv),
            "levels",
            {k: len(v) for k, v in c.items() if isinstance(v, list) and k != "levels"},
        )
