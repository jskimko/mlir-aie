#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""SP3 (spine item 3) prediction, written before the campaign: every point's above-floor time per arm and the crossover
between CPR-M1 and CTE-T, from the compiler's counts and constants profiled on campaigns that judge none of SP3's arms.

  sp3_predict.py [--out FILE]

CPR arms (pg1, pcolg1): model_fit epoch_issue with the C0 constants (c0_constants.json), above the floor.
CP arms (w32 = CTE-T, cte = CTE), the CP-path form of the crossover handoff:
    T_cp = floor + reset + c_op * (W + MW + BW ops) + c_word * CP write words      (reset = 0 for CTE-T)
  c_word  C2b's write32 PAD sweep (e1c2b_result.txt, COLS=8 ROWS=4): PAD adds blockwrite data words only (the op counts
          are fixed from P350 on), so c_word = (kn_w32_P16048 - kn_w32_P1400) / (their CP write words' difference)
  c_op    the same campaign's P0 point net of its floor and its words: (kn_w32_P0 - w32_fl - c_word * words) / ops
  reset   F1a-r's in-stream reset primitive, median over COLS of (f1_rstream_C* - f1_rstream_C*_fl) (e1f1ar_result.txt:
          an empty partition's reset, no configuration written; F1a-r's cte - ctenr agrees within ~5 us)
Neither campaign runs an SP3 configuration (C2b is COLS=8 ROWS=4; F1a-r's rstream configures nothing). The words-only
form (no c_op) is printed beside it as the drop test.
Crossover: per ROWS, the PAD at which the predicted CPR-M1 - CTE-T above-floor difference changes sign, by linear
interpolation between the built PADs (0, 400, 1600) and linear extrapolation past 1600 from the last two; in tiles, the
ROWS at which it changes sign at each PAD."""

import argparse, json, os, re, statistics as st, sys

E = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, E)
import model_fit as mf
import e1_model_report as mr

ROWS, PADS = (1, 2, 4), (0, 400, 1600)


def level(path, label):
    for l in open(os.path.join(E, path)).read().splitlines():
        m = re.match(rf"^{re.escape(label)}\s+n=\s*\d+\s+median\s+([\d.]+)", l)
        if m:
            return float(m.group(1))
    raise SystemExit(f"{label}: no level in {path}")


def cp_counts(d):
    j = json.load(open(os.path.join(E, "counts", d + ".json")))
    r = [
        x
        for x in j["rows"]
        if x["kind"] == "entry" and re.search(r"config_2$", x["entry"])
    ][0]
    return {
        "ops": r["W"] + r["MW"] + r["BW"],
        "words": r["cp_write_bytes"] / 4,
        "empty": r["empty"],
    }


def constants():
    w = {p: cp_counts(f"e1_kn_w32_P{p}" if p else "e1_w32") for p in (0, 1400, 16048)}
    lv = {p: level("e1c2b_result.txt", f"kn_w32_P{p}") for p in (0, 1400, 16048)}
    fl = level("e1c2b_result.txt", "w32_fl")
    assert w[1400]["ops"] == w[16048]["ops"], "PAD must add words only"
    c_word = (lv[16048] - lv[1400]) / (w[16048]["words"] - w[1400]["words"])
    c_op = (lv[0] - fl - c_word * w[0]["words"]) / w[0]["ops"]
    c_word_only = (lv[0] - fl) / w[0]["words"]
    rs = [
        level("e1f1ar_result.txt", f"f1_rstream_C{c}")
        - level("e1f1ar_result.txt", f"f1_rstream_C{c}_fl")
        for c in (1, 2, 4, 8)
    ]
    return {
        "c_word": c_word,
        "c_op": c_op,
        "c_word_only": c_word_only,
        "reset": st.median(rs),
        "reset_cols": rs,
    }


def cp_pred(k, d, reset):
    c = cp_counts(d)
    return (
        reset + k["c_op"] * c["ops"] + k["c_word"] * c["words"],
        reset + k["c_word_only"] * c["words"],
        c,
    )


def cpr_pred(labels):
    k = mr.load_k(os.path.join(E, "c0_constants.json"))
    arms, _sk, _no = mf.load_arms(
        [os.path.join(E, "counts")], [os.path.join(E, "e1sp3_arms_w5.txt")], {}, ()
    )
    res = mf.predict_profiled(
        k,
        [dict(a, candidate=False) for a in arms if a["label"] in labels],
        ["epoch_issue"],
    )
    return res["epoch_issue"]["above"]


def cross(xs, ys):
    """First x where ys changes sign (linear interpolation; past the last x by the last segment), or None."""
    for i in range(len(xs) - 1):
        if ys[i] == 0:
            return xs[i]
        if (ys[i] < 0) != (ys[i + 1] < 0):
            return xs[i] + (xs[i + 1] - xs[i]) * ys[i] / (ys[i] - ys[i + 1])
    s = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
    if s and (ys[-1] < 0) != (s < 0):
        return xs[-1] - ys[-1] / s
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(E, "e1sp3_prediction.txt"))
    o = ap.parse_args()
    k = constants()
    L = [
        "# SP3 prediction (written before the campaign; sp3_predict.py). Above-floor us per configuration.",
        f"# CP constants: c_word = {k['c_word']:.5f} us/word, c_op = {k['c_op']:.4f} us/op (C2b write32 PAD sweep and P0); reset = {k['reset']:.1f} us "
        f"(F1a-r rstream - nop, C1/C2/C4/C8: {', '.join(f'{r:.1f}' for r in k['reset_cols'])}); words-only drop test: c_word_only = {k['c_word_only']:.5f} us/word",
        "# CPR: epoch_issue, C0 constants (c0_constants.json).",
        "",
        "point | CTE-T w32 (ops / words) | CTE cte (ops / words / empty loads) | CPR-G pg1 | CPR-M1 pcolg1 | CPR-M1 - CTE-T | CPR-M1 - CTE | words-only: w32 / cte",
    ]
    labels = {
        f"sp3_{a}_R{r}_P{p}" for a in ("pg1", "pcolg1") for r in ROWS for p in PADS
    }
    cpr = cpr_pred(labels)
    diff = {}
    for r in ROWS:
        for p in PADS:
            w, wo, wc = cp_pred(k, f"e1_sp3_w32_R{r}_P{p}", 0.0)
            c, co, cc = cp_pred(k, f"e1_sp3_cte_R{r}_P{p}", k["reset"])
            g, m = cpr[f"sp3_pg1_R{r}_P{p}"], cpr[f"sp3_pcolg1_R{r}_P{p}"]
            diff[r, p] = m - w
            L.append(
                f"R{r} P{p} | {w:.1f} ({wc['ops']} / {wc['words']:.0f}) | {c:.1f} ({cc['ops']} / {cc['words']:.0f} / {cc['empty']}) | {g:.1f} | {m:.1f} | {m - w:+.1f} | {m - c:+.1f} | {wo:.1f} / {co:.1f}"
            )
    L.append("")
    L.append(
        "# PREDICTED CROSSOVER CPR-M1 vs CTE-T (sign of the above-floor difference; < 0 = CPR-M1 faster)"
    )
    for r in ROWS:
        x = cross(list(PADS), [diff[r, p] for p in PADS])
        sgn = "CPR-M1 faster" if diff[r, 0] < 0 else "CTE-T faster"
        L.append(
            f"ROWS={r}: at PAD 0 {sgn} ({diff[r, 0]:+.1f}); sign change at PAD {x:.0f} words per core"
            if x is not None
            else f"ROWS={r}: at PAD 0 {sgn} ({diff[r, 0]:+.1f}); no sign change over PAD 0..1600 or past it"
        )
    for p in PADS:
        x = cross(list(ROWS), [diff[r, p] for r in ROWS])
        L.append(
            f"PAD={p}: sign change at ROWS {x:.2f} (tiles in one column)"
            if x is not None
            else f"PAD={p}: no sign change over ROWS 1..4 ({', '.join(f'R{r} {diff[r, p]:+.1f}' for r in ROWS)})"
        )
    L = [l.rstrip() for l in L]
    open(o.out, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
