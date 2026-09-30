#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""C6 per-point read-out. Stage 1: measured fastest and the model's pick per point (from e1c6's level table and
predictions_profiled.txt), writes contrasts_c6_pick.json (pick - fastest, pick - col, fastest - col, per point).
(env C6_PRED = the predictions file, default predictions_profiled.txt; C6_PICK_JSON = the contrasts file stage1 writes, default contrasts_c6_pick.json)
usage: c6_points.py stage1 <e1c6_raw_result.txt> ; c6_points.py stage2 <e1c6_raw_result.txt> <pick_result.txt>"""
import json, os, re, sys

DEL = ["off", "col", "w2", "w2s2", "w4", "w4s2", "w8", "w8s2"]
PTS = [("R2", p) for p in ("P0", "P1600", "P4096", "P16048")] + [("R4", p) for p in ("P0", "P1600", "P4096", "P16048")] + [("mm", None)]


def label(pt, d):
    r, p = pt
    return f"c6_mm_{d}" if r == "mm" else f"c6_{r}_{d}_{p}"


def levels(path):
    out = {}
    for l in open(path):
        m = re.match(r"(\S+)\s+n=\s*\d+ median\s+([\d.]+) \[([\d.]+),([\d.]+)\]", l)
        if m:
            out[m.group(1)] = tuple(map(float, m.groups()[1:]))
    return out


def preds(path=None):
    path = path or os.environ.get("C6_PRED", "predictions_profiled.txt")
    out = {}
    for l in open(path):
        if l.startswith("#") or l.startswith("label"):
            continue
        f = l.rstrip("\n").split("\t")
        if len(f) >= 2 and f[0].startswith("c6_"):
            try: out[f[0]] = float(f[1])
            except ValueError: pass
    return out


def picks(lv, pr):
    res = {}
    for pt in PTS:
        ls = [label(pt, d) for d in DEL]
        fast = min(ls, key=lambda x: lv[x][0])
        pick = min(ls, key=lambda x: pr[x])
        res[pt] = (fast, pick)
    return res


if __name__ == "__main__":
    lv = levels(sys.argv[2]); pr = preds(); pk = picks(lv, pr)
    if sys.argv[1] == "stage1":
        diff, levs = [], set()
        for pt, (fast, pick) in pk.items():
            col = label(pt, "col")
            n = f"{pt[0]} {pt[1] or 'mm'}"
            diff += [[f"regret {n}: pick-fastest", pick, fast], [f"{n}: col-fastest", col, fast], [f"{n}: pick-col", pick, col]]
            levs |= {pick, fast, col}
        json.dump({"notes": "C6 pick/regret contrasts (paired within e1c6)", "levels": sorted(levs), "diff": diff,
                   "num1": [x for x in levs if "_mm_" in x]}, open(os.environ.get("C6_PICK_JSON", "contrasts_c6_pick.json"), "w"), indent=1)
        for pt, (fast, pick) in pk.items(): print(pt, "fastest", fast, "pick", pick)
    if sys.argv[1] == "stage2":
        d = {}
        for l in open(sys.argv[3]):
            m = re.match(r"(.+?)\s+n=\s*\d+\s+([+-][\d.]+) \[([+-][\d.]+), ([+-][\d.]+)\]", l)
            if m: d[m.group(1).strip()] = m.groups()[1:]
        print("# C6 per-point read-out (us, raw; median of per-rep medians over configs 2..NUM; 20 reps). Measured fastest of {off, col, w2, w2s2, w4, w4s2, w8, w8s2}; model pick = argmin of predictions_profiled.txt above_floor_us over the same labels; regret = pick - fastest (paired, 95% CI).")
        print("# columns: point | " + " ".join(DEL) + " | fastest | pick | regret [CI] | col-fastest [CI] | pick-col [CI] | fastest-vs-col")
        for pt, (fast, pick) in pk.items():
            n = f"{pt[0]} {pt[1] or 'mm'}"
            row = " ".join(f"{lv[label(pt, x)][0]:.1f}" for x in DEL)
            g = lambda k: "{} [{}, {}]".format(*d[k])
            print(f"{n} | {row} | {fast.split('_',2)[2] if pt[0]!='mm' else fast[6:]} | {pick.rsplit('_',1)[0].split('_')[-1] if pt[0]!='mm' else pick[6:]} | {g('regret '+n+': pick-fastest')} | {g(n+': col-fastest')} | {g(n+': pick-col')}")
