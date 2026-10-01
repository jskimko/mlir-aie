#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""F1b (Figure 1 panel b): per-arm Llama decode token split into reconfiguration / compute / rest, ms per token.
Offline; reads the S2 raw files ($TMPDIR/<tag>_<arm>_rep<k>.disp latency launches, $TMPDIR/<ptag>_<arm>_rep<k>.txt
parts passes) with c4_analyze's readers and lat_stats' bootstrap. usage: s2_f1b.py [--tags s2a s2b] [--ptag s2p] [--out F]

Measured arms (a parts pass exists: write32, CPR-G, CPR-M1, CPR-M8), launch/pass index k paired:
  token_k  = the arm's campaign launch k median (tokens 9..127).
  floor_k  = median of pass k's standalone `nop` dispatches (each part is timed start+wait alone, so it pays one
             standalone dispatch the runlist pipelines).
  compute_k = sum over `_data` parts of (part - floor_k)           [floor-corrected sum of `_data`]
  reconf_k  = sum over `_cfg`,`_clr` parts of (part - floor_k) + (main:init - floor_k, ctrlpkt arms)
  rest_k    = token_k - compute_k - reconf_k                       [runlist dispatch and host: the remainder]
  Also printed: the same sums uncorrected (raw standalone).
Derived arms (no part timing: expand = CTE, inband3332 = naive CPR, loadpdi_union = RTE; their core ELFs equal write32's, llama_split.md R1):
  compute_k = write32's compute_k, rest_k = write32's rest_k, reconf_k = token_k - compute_k - rest_k
  (reconfiguration + whatever host cost the one-dispatch form adds beyond the runlist's; labelled derived).
"""

import argparse, glob, os, re, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c4_analyze as A

L, T = A.L, A.T
LABEL = {
    "expand": "cte",
    "write32": "cpreset",
    "inband3332": "naive",
    "loadpdi_union": "rte",
    "ctrlpkt_parallel": "cprg",
    "ctrlpkt_parallel_column": "cprm1",
    "ctrlpkt_parallel_span": "cprm8",
}
MEASURED = [
    "write32",
    "ctrlpkt_parallel",
    "ctrlpkt_parallel_column",
    "ctrlpkt_parallel_span",
]
DERIVED = ["expand", "inband3332", "loadpdi_union"]


def read_pass(ptag):
    out = {}
    for p in sorted(glob.glob(f"{T}/{ptag}_*_rep*.txt")):
        m = re.match(rf"{re.escape(T)}/{re.escape(ptag)}_(.+)_rep(\d+)\.txt$", p)
        arm, k = m.group(1), int(m.group(2))
        parts = {"data": [], "cfgclr": [], "init": [], "nop": []}
        for l in open(p).read().splitlines():
            w = l.split()
            if len(w) == 3 and w[0] == "part":
                us = float(w[2])
                if w[1] in ("nop", "main:nop"):
                    parts["nop"].append(us)
                elif w[1].endswith(":init"):
                    parts["init"].append(us)
                elif w[1].endswith("_data"):
                    parts["data"].append(us)
                elif w[1].endswith(("_cfg", "_clr")):
                    parts["cfgclr"].append(us)
        out.setdefault(arm, {})[k] = parts
    return out


def fmt(label, v_ms, n=None):
    v = list(v_ms)
    m, lo, hi = A.med_ci(v)
    return f"{label} n= {len(v) if n is None else n} median {m:.3f} [{lo:.3f},{hi:.3f}]"


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--tags", nargs="+", default=["s2a", "s2b"])
    ap.add_argument("--ptag", default="s2p")
    ap.add_argument("--out")
    a = ap.parse_args()
    lat = A.read_latency(a.tags)
    tok = {
        arm: {k: st.median(v) / 1e3 for k, v in d.items()} for arm, d in lat.items()
    }  # ms
    P = read_pass(a.ptag)
    comp, rec, rest, raw = {}, {}, {}, {}
    for arm in MEASURED:
        if arm not in P or arm not in tok:
            continue
        comp[arm], rec[arm], rest[arm], raw[arm] = {}, {}, {}, {}
        for k, q in sorted(P[arm].items()):
            if k not in tok[arm]:
                continue
            f = st.median(q["nop"])
            c = sum(x - f for x in q["data"]) / 1e3
            r = (sum(x - f for x in q["cfgclr"]) + sum(x - f for x in q["init"])) / 1e3
            comp[arm][k], rec[arm][k] = c, r
            rest[arm][k] = tok[arm][k] - c - r
            raw[arm][k] = (
                sum(q["data"]) / 1e3,
                (sum(q["cfgclr"]) + sum(q["init"])) / 1e3,
                f * 1e-3 * 1e3,
            )
    if "write32" in comp:
        for arm in DERIVED:
            if arm not in tok:
                continue
            ks = sorted(set(tok[arm]) & set(comp["write32"]))
            comp[arm] = {k: comp["write32"][k] for k in ks}
            rest[arm] = {k: rest["write32"][k] for k in ks}
            rec[arm] = {k: tok[arm][k] - comp[arm][k] - rest[arm][k] for k in ks}
    lines = [
        "F1b: Llama 3.2 1B decode token split, ms per token (median over launches/passes, 95% bootstrap CI over launches).",
        "method per arm: "
        + "; ".join(
            f"{LABEL[x]}={'measured (parts pass, nop-floor-corrected)' if x in MEASURED else 'derived (write32 compute and rest)'}"
            for x in MEASURED + DERIVED
        ),
        "",
    ]
    for arm in MEASURED + DERIVED:
        if arm not in comp:
            continue
        ks = sorted(comp[arm])
        t = {k: tok[arm][k] for k in ks}
        for nm, d in (
            ("token", t),
            ("reconf", rec[arm]),
            ("compute", comp[arm]),
            ("rest", rest[arm]),
        ):
            lines.append(fmt(f"f1b_{LABEL[arm]}_{nm}", [d[k] for k in ks]))
        # plot form: rest is unresolved (|rest| <= ~6 ms), so rest := 0 and reconf := token - compute (compute is write32's for derived arms)
        lines.append(
            fmt(f"f1b_{LABEL[arm]}_reconf_plot", [t[k] - comp[arm][k] for k in ks])
        )
        lines.append(
            f"f1b_{LABEL[arm]}_rest_plot n= {len(ks)} median 0.000 [0.000,0.000]  unresolved, |rest| <= ~6 ms"
        )
    lines.append("")
    lines.append(
        "raw standalone sums (not floor-corrected), ms: arm | sum_data | sum_cfgclr+init | median nop floor (us)"
    )
    for arm in MEASURED:
        if arm in raw:
            ks = sorted(raw[arm])
            lines.append(
                f"{LABEL[arm]} | {st.median(raw[arm][k][0] for k in ks):.2f} | {st.median(raw[arm][k][1] for k in ks):.2f} | {st.median(raw[arm][k][2] for k in ks):.1f}"
            )
    # naive CPR modes
    if "inband3332" in tok:
        v = sorted(tok["inband3332"].items())
        lo = [x for k, x in v if x < A.LOW_MODE_US / 1e3]
        hi = [x for k, x in v if x >= A.LOW_MODE_US / 1e3]
        lines.append("")
        lines.append(
            f"naive CPR modes (per-launch token median, ms): low (<300) n={len(lo)}"
            + (f" median {st.median(lo):.1f}" if lo else "")
            + f"; high n={len(hi)}"
            + (f" median {st.median(hi):.1f}" if hi else "")
        )
        lines.append(
            "naive CPR per-launch medians by rep: "
            + " ".join(f"{k}:{x:.0f}" for k, x in v)
        )
    text = "\n".join(lines) + "\n"
    if a.out:
        open(a.out, "w").write(text)
    print(text)


if __name__ == "__main__":
    main()
