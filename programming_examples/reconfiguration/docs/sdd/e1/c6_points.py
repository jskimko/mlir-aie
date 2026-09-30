#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""C6 / C7b per-point read-out with a paired-defined "fastest".
  minimum-median arm  = the arm with the lowest level median among the eight deliveries of a point;
  fastest SET         = the minimum-median arm plus every arm whose paired within-campaign contrast (arm - minimum-median arm)
                        has a 95% CI including 0;
  pick accuracy       = exact (the model's pick is the minimum-median arm) / tie (the pick is in the set) / miss (not in the set);
  regret              = paired median (pick - minimum-median arm) with its CI, shown as computed; a negative value is labeled a tie.
Stage 1 reads the campaign's level table and the predictions file and writes the contrasts JSON (arm - min for every other arm,
plus the paired w4s2-w8s2, w2s2-w8s2 and w8s2-col per point); stage 2 reads e1_analyze's result on it and prints the table.
env C6_PRED = the predictions file (default predictions_profiled.txt); C6_PICK_JSON = the contrasts file stage1 writes
(default contrasts_c6_pick.json).
usage: c6_points.py stage1 <raw_result.txt> ; c6_points.py stage2 <raw_result.txt> <pick_result.txt>
"""

import json, os, re, sys

DEL = ["off", "col", "w2", "w2s2", "w4", "w4s2", "w8", "w8s2"]
PTS = (
    [("R2", p) for p in ("P0", "P1600", "P4096", "P16048")]
    + [("R4", p) for p in ("P0", "P1600", "P4096", "P16048")]
    + [("mm", None)]
)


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
            try:
                out[f[0]] = float(f[1])
            except ValueError:
                pass
    return out


def short(pt, lab):
    """the delivery name of a label at a point ('c6_R2_w4s2_P0' -> 'w4s2')"""
    return next(d for d in DEL if label(pt, d) == lab)


def min_median(lv, pt):
    return min((label(pt, d) for d in DEL), key=lambda x: lv[x][0])


def model_pick(pr, pt):
    return min((label(pt, d) for d in DEL), key=lambda x: pr[x])


def fastest_set(minarm, cons):
    """cons: {arm label: (median, lo, hi)} of the paired contrast arm - minarm. The set is minarm plus every arm whose CI includes 0."""
    return [minarm] + sorted(
        a for a, (m, lo, hi) in cons.items() if a != minarm and lo <= 0 <= hi
    )


def accuracy(pick, minarm, fset):
    return "exact" if pick == minarm else ("tie" if pick in fset else "miss")


def regret_text(pick, minarm, acc, r):
    """r = (median, lo, hi) of pick - minarm, or None when the pick is the minimum-median arm; shown as computed, a negative value labeled a tie"""
    if r is None:
        return "0 (exact)"
    t = "{:+.1f} [{:+.1f}, {:+.1f}]".format(*r)
    return t + (" (negative: tie)" if r[0] < 0 else "") + f" ({acc})"


def pt_name(pt):
    return f"{pt[0]} {pt[1] or 'mm'}"


def stage1(lv, pr):
    diff, levs, info = [], set(), {}
    for pt in PTS:
        n = pt_name(pt)
        mn = min_median(lv, pt)
        pk = model_pick(pr, pt)
        info[pt] = (mn, pk)
        for d in DEL:
            if label(pt, d) != mn:
                diff.append([f"{n}: {d}-min", label(pt, d), mn])
        diff += [
            [f"{n}: w4s2-w8s2", label(pt, "w4s2"), label(pt, "w8s2")],
            [f"{n}: w2s2-w8s2", label(pt, "w2s2"), label(pt, "w8s2")],
            [f"{n}: w8s2-col", label(pt, "w8s2"), label(pt, "col")],
        ]
        levs |= {label(pt, d) for d in DEL}
    return {
        "notes": "per-point paired contrasts (arm - minimum-median arm; w4s2/w2s2 vs w8s2; w8s2 vs col), paired within one campaign",
        "levels": sorted(levs),
        "diff": diff,
        "num1": [x for x in levs if "_mm_" in x],
    }, info


def parse_diffs(path):
    d = {}
    for l in open(path):
        m = re.match(
            r"(.+?)\s+n=\s*\d+\s+([+-][\d.]+) \[([+-][\d.]+), ([+-][\d.]+)\]", l
        )
        if m:
            d[m.group(1).strip()] = tuple(float(x) for x in m.groups()[1:])
    return d


def stage2(lv, info, d):
    out = [
        "# per-point read-out (us, raw; median of per-rep medians over configs 2..NUM). Columns: point | "
        + " ".join(DEL)
        + " | min-median arm | fastest set (min-median arm + arms whose paired CI vs it includes 0) | model pick | accuracy | regret = pick - min-median arm [95% CI] | col - min [CI] | w4s2-w8s2 [CI] | w2s2-w8s2 [CI] | w8s2-col [CI]"
    ]
    cnt = {"exact": 0, "tie": 0, "miss": 0}
    colin = colsig = w8in = 0
    maxreg = 0.0
    f = lambda t: "{:+.1f} [{:+.1f}, {:+.1f}]".format(*t)
    for pt in PTS:
        n = pt_name(pt)
        mn, pk = info[pt]
        cons = {label(pt, x): d[f"{n}: {x}-min"] for x in DEL if label(pt, x) != mn}
        fs = fastest_set(mn, cons)
        acc = accuracy(pk, mn, fs)
        cnt[acc] += 1
        r = None if pk == mn else d[f"{n}: {short(pt, pk)}-min"]
        if r is not None:
            maxreg = max(maxreg, r[0])
        col = label(pt, "col")
        colin += col in fs
        colt = "0 (col is the min-median arm)" if col == mn else f(cons[col])
        colsig += not (col in fs)
        w8in += label(pt, "w8s2") in fs
        row = " ".join(f"{lv[label(pt, x)][0]:.1f}" for x in DEL)
        out.append(
            f"{n} | {row} | {short(pt, mn)} | {{{', '.join(short(pt, a) for a in fs)}}} | {short(pt, pk)} | {acc} | {regret_text(pk, mn, acc, r)} | {colt} | {f(d[n + ': w4s2-w8s2'])} | {f(d[n + ': w2s2-w8s2'])} | {f(d[n + ': w8s2-col'])}"
        )
    out.append(
        f"# pick accuracy over {len(PTS)} points: exact {cnt['exact']}, tie {cnt['tie']}, miss {cnt['miss']}; max regret (paired median) {maxreg:+.1f} us"
    )
    out.append(
        f"# column is in the fastest set at {colin}/{len(PTS)} points and significantly slower than the minimum-median arm (never in the set) at {colsig}/{len(PTS)}; w8s2 is in the set at {w8in}/{len(PTS)}"
    )
    return out


if __name__ == "__main__":
    lv = levels(sys.argv[2])
    pr = preds()
    if sys.argv[1] == "stage1":
        spec, info = stage1(lv, pr)
        json.dump(
            spec,
            open(os.environ.get("C6_PICK_JSON", "contrasts_c6_pick.json"), "w"),
            indent=1,
        )
        for pt, (mn, pk) in info.items():
            print(pt, "min-median", mn, "pick", pk)
    if sys.argv[1] == "stage2":
        _, info = stage1(lv, pr)
        print("\n".join(stage2(lv, info, parse_diffs(sys.argv[3]))))
