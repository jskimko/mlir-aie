#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Contrasts for the power-of-2 PAD grid campaigns (pg_arms.py): writes contrasts_pg_<study>.json for e1_analyze.py.

Levels are every arm of the study's arms file; the contrasts mirror the study's earlier file (contrasts_<study>.json) on
the new grid: per-series slopes over PAD (us per 1000 PAD words), paired differences at every PAD point, and the first PAD
whose paired difference excludes 0 where the earlier file had one.

usage: pg_contrasts.py   (writes contrasts_pg_{tb,c2b,split,c2a,sp3,c6}.json next to itself)
"""

import json
import os

E1 = os.path.dirname(os.path.abspath(__file__))
GRID = [0, 512, 1024, 2048, 4096, 8192, 16048]


def labels(study):
    out = []
    for line in open(os.path.join(E1, f"e1pg_{study}_arms_w5.txt")):
        if line.strip() and not line.startswith("#"):
            out.append(line.split()[1].split("@")[0])
    return out


def kw(pads):
    return [p / 1000 for p in pads]


def slope(name, pads, fmt):
    return [name, kw(pads), [fmt.format(P=p) for p in pads]]


def diffs(prefix, pads, a, b):
    return [[f"{prefix} P{p}", a.format(P=p), b.format(P=p)] for p in pads]


def first(name, pads, a, b):
    return [name, [[p, a.format(P=p), b.format(P=p)] for p in pads]]


def tb():
    c = {
        "notes": "T-B on the PAD grid: beta_m = slope(mc) - slope(uni) per k.",
        "slope": [],
        "slope_diff": [],
        "diff": [],
    }
    for k in (2, 4, 8):
        for d in ("uni", "mc"):
            c["slope"].append(
                slope(
                    f"T-B {d} k{k} us per 1000 PAD words", GRID, f"tb_{d}_k{k}_P{{P}}"
                )
            )
        c["slope_diff"].append(
            [
                f"T-B mc - uni k{k} us per 1000 PAD words",
                kw(GRID),
                [f"tb_mc_k{k}_P{p}" for p in GRID],
                [f"tb_uni_k{k}_P{p}" for p in GRID],
            ]
        )
        c["diff"] += diffs(
            f"T-B mc-uni k{k}", GRID, f"tb_mc_k{k}_P{{P}}", f"tb_uni_k{k}_P{{P}}"
        )
        for p in (0, 16048):
            for d in ("uni", "mc"):
                c["diff"].append(
                    [
                        f"T-B {d} k{k} P{p} - floor",
                        f"tb_{d}_k{k}_P{p}",
                        f"tb_{d}_k{k}_P{p}_fl",
                    ]
                )
    return c


def c2b():
    c = {
        "notes": "C2b payload sweep on the PAD grid (Figure pad a).",
        "slope": [],
        "diff": [],
    }
    for a in ("w32", "sser", "p"):
        c["slope"].append(
            slope(f"C2b {a} us per 1000 PAD words", GRID, f"kn_{a}_P{{P}}")
        )
        c["diff"] += diffs(f"C2b {a} - floor", GRID, f"kn_{a}_P{{P}}", f"{a}_fl")
    for a in ("sser", "p"):
        c["diff"] += diffs(f"C2b {a}-w32", GRID, f"kn_{a}_P{{P}}", "kn_w32_P{P}")
    c["diff"] += diffs("C2b p-sser", GRID, "kn_p_P{P}", "kn_sser_P{P}")
    return c


def split():
    c = {
        "notes": "Phase split on the PAD grid: k awaited segments per column chain at fixed bytes.",
        "slope": [],
        "diff": [],
    }
    for k in (1, 2, 4, 8):
        c["slope"].append(
            slope(f"split k{k} us per 1000 PAD words", GRID, f"mf2_k{k}_P{{P}}")
        )
    for p in GRID:
        c["slope"].append(
            [
                f"split P{p} us per segment",
                [1, 2, 4, 8],
                [f"mf2_k{k}_P{p}" for k in (1, 2, 4, 8)],
            ]
        )
    for k in (2, 4, 8):
        c["diff"] += diffs(f"split k{k}-k1", GRID, f"mf2_k{k}_P{{P}}", "mf2_k1_P{P}")
    c["diff"].append(["split floor - nop", "mf_fl", "mf_nop"])
    return c


def c2a():
    c = {
        "notes": "C2a regime map on the PAD grid: CPR-M1 (col) vs CPR-G (off).",
        "slope": [],
        "diff": [],
        "first_excl0": [],
    }
    for r in (1, 2, 4):
        for d in ("off", "col"):
            c["slope"].append(
                slope(
                    f"C2a {d} R{r} us per 1000 PAD words", GRID, f"mc_R{r}_{d}_P{{P}}"
                )
            )
        c["diff"] += diffs(
            f"MC-1 save R{r}", GRID, f"mc_R{r}_col_P{{P}}", f"mc_R{r}_off_P{{P}}"
        )
        c["first_excl0"].append(
            first(
                f"MC-1 first PAD saving!=0 R{r}",
                GRID,
                f"mc_R{r}_col_P{{P}}",
                f"mc_R{r}_off_P{{P}}",
            )
        )
        c["diff"].append([f"C2a off R{r} P0 - floor", f"mc_R{r}_off_P0", f"mcfl_R{r}"])
    return c


def sp3():
    pads = [0, 512, 2048, 8192]
    arms = ("w32", "cte", "pg1", "pcolg1")
    c = {
        "notes": "SP3 below one column on the PAD grid's small end.",
        "slope": [],
        "diff": [],
    }
    for r in (1, 2, 4):
        for a in arms:
            c["slope"].append(
                slope(
                    f"SP3 {a} R{r} us per 1000 PAD words", pads, f"sp3_{a}_R{r}_P{{P}}"
                )
            )
            c["diff"] += diffs(
                f"SP3 {a} - floor R{r}",
                pads,
                f"sp3_{a}_R{r}_P{{P}}",
                f"sp3_{a}_R{r}_P{{P}}_fl",
            )
        for a in ("pg1", "pcolg1", "cte"):
            c["diff"] += diffs(
                f"SP3 {a}-w32 R{r}",
                pads,
                f"sp3_{a}_R{r}_P{{P}}",
                f"sp3_w32_R{r}_P{{P}}",
            )
        c["diff"] += diffs(
            f"SP3 pcolg1-pg1 R{r}",
            pads,
            f"sp3_pcolg1_R{r}_P{{P}}",
            f"sp3_pg1_R{r}_P{{P}}",
        )
    return c


def c6():
    pads = [0, 2048, 4096, 16048]
    c = {
        "notes": "C6 width grid on PAD {0, 2048, 4096, 16048}.",
        "slope": [],
        "diff": [],
    }
    for r in (2, 4):
        for m in ("off", "col", "w2", "w2s2", "w4", "w4s2", "w8", "w8s2"):
            c["slope"].append(
                slope(f"C6 {m} R{r} us per 1000 PAD words", pads, f"c6_R{r}_{m}_P{{P}}")
            )
        c["diff"] += diffs(
            f"R{r} col-off", pads, f"c6_R{r}_col_P{{P}}", f"c6_R{r}_off_P{{P}}"
        )
        for m in ("w2", "w2s2", "w4", "w4s2", "w8", "w8s2"):
            c["diff"] += diffs(
                f"R{r} {m}-col", pads, f"c6_R{r}_{m}_P{{P}}", f"c6_R{r}_col_P{{P}}"
            )
        for w in (2, 4, 8):
            c["diff"] += diffs(
                f"R{r} w{w}s2-w{w}",
                pads,
                f"c6_R{r}_w{w}s2_P{{P}}",
                f"c6_R{r}_w{w}_P{{P}}",
            )
        c["diff"].append([f"R{r} floor - nop", f"c6_R{r}_fl", f"c6_R{r}_nop"])
    return c


if __name__ == "__main__":
    for study, fn in (
        ("tb", tb),
        ("c2b", c2b),
        ("split", split),
        ("c2a", c2a),
        ("sp3", sp3),
        ("c6", c6),
    ):
        c = fn()
        lv = labels(study)
        used = {
            x
            for k in ("diff", "slope", "slope_diff", "first_excl0")
            for e in c.get(k, [])
            for x in json.dumps(e[1:]).split('"')[1::2]
        }
        missing = sorted(used - set(lv))
        if missing:
            raise SystemExit(
                f"{study}: contrasts name labels not in the arms file: {missing[:5]}"
            )
        c["levels"] = lv
        with open(os.path.join(E1, f"contrasts_pg_{study}.json"), "w") as f:
            json.dump(c, f, indent=1)
            f.write("\n")
        print(
            study,
            len(lv),
            "levels",
            {k: len(v) for k, v in c.items() if isinstance(v, list) and k != "levels"},
        )
