#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Clock sweep cross-mode ratios (paper session aie-ctrlpkt-reconfig-16, 2026-10-01): one e1clk_<mode> campaign per pinned power
mode (contrasts_clk.json arms). Per mode, each quantity is a per-rep value (paired within the campaign: a difference or a T-R
slope); across modes the campaigns are independent, so a ratio mode/ref is the ratio of the per-mode medians with a bootstrap CI
that resamples each mode's reps independently. Every quantity is read twice: all dispatches (median of per-invocation medians)
and undelayed (per-invocation median of the dispatches at or below the pooled p5 + 40 us). Path ordering is per mode.
usage: clk_xmode.py <ref mode> <mode>... [--out F]   (reads $TMPDIR/cp_e1clk_<mode>.txt and its samples)
"""

import argparse
import os
import random
import statistics as st

from e1_analyze import Data, per_rep_slopes

K = [0, 16, 64, 128]
QUANT = [
    ("(1) CTE-T above floor, PAD 0", "diff", ("pay_w32_P0", "pay_w32_fl")),
    ("(2) T-R n1 us/phase k 0..128", "slope", [f"tr_n1_k{k}" for k in K]),
    ("(2) T-R n8 us/phase k 0..128", "slope", [f"tr_n8_k{k}" for k in K]),
    ("(2) T-R n1 us/phase k 16..128", "slope", [f"tr_n1_k{k}" for k in K[1:]]),
    ("(2) T-R n8 us/phase k 16..128", "slope", [f"tr_n8_k{k}" for k in K[1:]]),
    ("(3) CPR-M1 above floor, PAD 0", "diff", ("pay_pcolg1_P0", "pay_pcolg1_fl")),
    ("(4) CPR-G stream excess 15872-0", "diff", ("pay_pg1_P15872", "pay_pg1_P0")),
    ("    CPR-G above floor, PAD 0", "diff", ("pay_pg1_P0", "pay_pg1_fl")),
    ("    CTE-T stream excess 15872-0", "diff", ("pay_w32_P15872", "pay_w32_P0")),
    (
        "    CPR-M1 stream excess 15872-0",
        "diff",
        ("pay_pcolg1_P15872", "pay_pcolg1_P0"),
    ),
    ("    floor CTE-T", "level", "pay_w32_fl"),
    ("    floor CPR-G", "level", "pay_pg1_fl"),
    ("    floor CPR-M1", "level", "pay_pcolg1_fl"),
]
PATHS = [("CTE-T", "w32"), ("CPR-G", "pg1"), ("CPR-M1", "pcolg1")]


def per_rep(get, kind, arg):
    """{rep: value} of one quantity; get(label) -> {rep: level}."""
    if kind == "level":
        return get(arg)
    if kind == "diff":
        a, b = get(arg[0]), get(arg[1])
        return {k: a[k] - b[k] for k in set(a) & set(b)}
    xs = [int(l.rsplit("k", 1)[1]) for l in arg]
    return per_rep_slopes(xs, [get(l) for l in arg])


def ratio_ci(a, b, n=20000, seed=0):
    r = random.Random(seed)
    va, vb = list(a.values()), list(b.values())
    bs = sorted(
        st.median(r.choices(va, k=len(va))) / st.median(r.choices(vb, k=len(vb)))
        for _ in range(n)
    )
    return st.median(va) / st.median(vb), bs[int(0.025 * n)], bs[int(0.975 * n)]


def med_ci(v, n=20000, seed=0):
    r = random.Random(seed)
    xs = list(v.values())
    bs = sorted(st.median(r.choices(xs, k=len(xs))) for _ in range(n))
    return st.median(xs), bs[int(0.025 * n)], bs[int(0.975 * n)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ref")
    ap.add_argument("modes", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args()
    tmp = os.environ["TMPDIR"]
    modes = [a.ref] + [m for m in a.modes if m != a.ref]
    data = {m: Data(tmp, f"e1clk_{m}") for m in modes}
    out = []
    for view in ("all", "undelayed"):
        get = {m: (data[m].inv if view == "all" else data[m].undelayed) for m in modes}
        out.append(
            f"# {view} dispatches: per-mode median [95% CI] us, then mode/{a.ref} ratio [95% CI]"
        )
        for name, kind, arg in QUANT:
            v = {m: per_rep(get[m], kind, arg) for m in modes}
            cols = []
            for m in modes:
                med, lo, hi = med_ci(v[m])
                cols.append(f"{m} {med:8.3f} [{lo:.3f}, {hi:.3f}] n={len(v[m])}")
            line = f"{name:34s} " + "  ".join(cols)
            for m in modes[1:]:
                r, lo, hi = ratio_ci(v[m], v[a.ref])
                line += f"  | {m}/{a.ref} {r:.3f} [{lo:.3f}, {hi:.3f}]"
            out.append(line)
        out.append(f"# {view}: path ordering per mode (median level, us)")
        for m in modes:
            for pad in ("P0", "P15872"):
                lv = sorted(
                    (st.median(get[m](f"pay_{p}_{pad}").values()), n) for n, p in PATHS
                )
                out.append(
                    f"  {m:11s} {pad:7s} " + " < ".join(f"{n} {x:.1f}" for x, n in lv)
                )
        out.append("")
    text = "\n".join(out) + "\n"
    print(text, end="")
    if a.out:
        open(a.out, "w").write(text)


if __name__ == "__main__":
    main()
