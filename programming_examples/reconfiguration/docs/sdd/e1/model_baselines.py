#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Spine item 2: the cost model against two baselines that price bytes or phases instead of the schedule, and a serial
term for the column-sequential deliveries. Offline; committed data only.

  model_baselines.py [--out FILE]

Forms (each = the judged campaign's own floor + the terms below; the floor is never predicted):
  current     model_fit epoch_issue with the C0 constants (c0_constants.json), as e1_model_report.py
  bytes       rate_b * ctrl_bytes                  the Configuration Wall's pricing: every control byte costs the same
  lane        rate_l * max_lane_words              bytes on the busiest column only (a column-parallel bytes form)
  phases      cost_p * crit_awaits                 critical-path phases only (each awaited transfer one round trip)
Constants of the three baselines: least squares through the origin of (level - own floor) against the one count, over
C0's measured CPR arms (c0_arms.txt, e1c0_result.txt): the same microbenchmarks the current constants came from, never
a judged arm. A one-constant fit on every C0 arm is the most favourable profile a baseline can have (the current form's
constants are each read from a named primitive, not fitted to the pool). CI: bootstrap over C0 arms (2000 draws).

Sets scored (held-out = no configuration shared with a C0 profiling arm, profile_judge_overlap.txt), exactly
e1_model_report's: 1e C1-C3 Micro held-out in-scope arms; 1a the C6 span grid held-out arms; 1b the MatMul points
(C2a MC-2, C6). Plus the ladder (C1/C3 COLS sweep, CPR-P and CPR-G). Error = |pred - meas| / meas raw, and the
floor-subtracted |above - (meas - floor)| / (meas - floor). Paired: per arm, |err_bytes| - |err_current| (positive =
the current form is closer), its median with a bootstrap CI over arms.

Serial term (CPR-S sser, CPR-C pcs, naive CPR fcp in C1/C3, out of the current form's scope): columns delivered in
turn, so no lane hides under another column's issue and every critical await costs one round trip:
  serial = floor + bd*bd_writes + sum_e (a_e * rtt_x3b + lane_rate * w_e)
with rtt_x3b (C0 X3b: per-rep slope of level against critical awaits at fixed bytes), lane_rate and bd from C0: every
constant from a C0 primitive, so the serial term is a PREDICTION, not a fit. It is scored beside the current form's own
epoch_issue applied to the same arms (rtt as profiled, ~0).

Noise floor: per campaign, the spread (max - min) of the run-only floors that share a geometry (rung, ROWS, COLS), in
us and as a fraction of the set's median above-floor level; printed beside every set's errors.
"""

import argparse, json, os, random, statistics as st, sys

E = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, E)
import model_fit as mf
import e1_model_report as mr

COUNTS = [os.path.join(E, "counts")]
OVERLAP = mf.read_overlap([os.path.join(E, "profile_judge_overlap.txt")])
CAMP = dict(mr.CAMPAIGN)
BASE = {"bytes": "ctrl_bytes", "lane": "lane_words", "phases": "awaits_crit"}
SEED = 2107


def base_form(count):
    def g(k, x):
        return k["floor"] + k[f"rate_{count}"] * x[count]

    return g


for _n, _c in BASE.items():
    mf.FORMS[_n] = base_form(_c)

# affine variants (a fixed above-floor term + the per-unit rate): the most favourable two-constant profile of a baseline
AFF = {"bytes+c": "ctrl_bytes", "phases+c": "awaits_crit"}


def aff_form(count):
    def g(k, x):
        return k["floor"] + k[f"aff0_{count}"] + k[f"aff1_{count}"] * x[count]

    return g


for _n, _c in AFF.items():
    mf.FORMS[_n] = aff_form(_c)
FORMS_SCORED = ("current", "bytes", "bytes+c", "lane", "phases", "phases+c")


def form_serial(k, x):
    """Columns in turn: every epoch's awaits cost rtt_x3b each and its busiest lane streams unhidden."""
    if x["epochs"] is None:
        raise ValueError("serial needs per-epoch counts (arm_counts.py --json)")
    t = sum(a * k["rtt_x3b"] + k["lane_rate"] * w for a, _n, w in x["epochs"])
    return k["floor"] + k["bd"] * x["bd_writes"] + t


mf.FORMS["serial"] = form_serial


def form_serial_w(k, x):
    """serial with rtt_waves (C0: per-rep slope against PROBE_WAVES, one drained wave = one round trip) as the await's
    cost. A POST-HOC choice of primitive: chosen after the registered rtt_x3b variant was scored.
    """
    if x["epochs"] is None:
        raise ValueError("serial needs per-epoch counts (arm_counts.py --json)")
    t = sum(a * k["rtt_waves"] + k["lane_rate"] * w for a, _n, w in x["epochs"])
    return k["floor"] + k["bd"] * x["bd_writes"] + t


mf.FORMS["serial_w"] = form_serial_w


def form_serial_fit(k, x):
    """serial with the await's cost FITTED on the serial set itself (post hoc; reported with leave-one-out)."""
    t = sum(a * k["await_fit"] + k["lane_rate"] * w for a, _n, w in x["epochs"])
    return k["floor"] + k["bd"] * x["bd_writes"] + t


mf.FORMS["serial_fit"] = form_serial_fit


def arms_of(camp):
    af, lf = CAMP[camp]
    lv = mf.read_levels([os.path.join(E, lf)])
    arms, _sk, _no = mf.load_arms(COUNTS, [os.path.join(E, af)], lv, OVERLAP)
    vs = mr.arm_vars([os.path.join(E, af)])
    return [dict(a, v=vs[a["label"]]) for a in arms if a["meas"] is not None], lv, af


def x_med(a, count):
    return st.median(x[count] for x in a["xs"])


def fit_one(arms, count):
    """Least squares through the origin of (meas - floor) on the count; bootstrap CI over arms."""

    def ls(s):
        num = sum(x_med(a, count) * (a["meas"] - a["floor"]) for a in s)
        den = sum(x_med(a, count) ** 2 for a in s)
        return num / den

    v = ls(arms)
    rng = random.Random(SEED)
    bs = sorted(ls([rng.choice(arms) for _ in arms]) for _ in range(2000))
    return v, bs[50], bs[1949]


def fit_aff(arms, count):
    """Ordinary least squares (intercept, slope) of (meas - floor) on the count; bootstrap CIs over arms."""

    def ls(sm):
        xs = [x_med(a, count) for a in sm]
        ys = [a["meas"] - a["floor"] for a in sm]
        mx, my = st.mean(xs), st.mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
        return my - b * mx, b

    a0, a1 = ls(arms)
    rng = random.Random(SEED)
    bs = [ls([rng.choice(arms) for _ in arms]) for _ in range(2000)]
    c0 = sorted(b[0] for b in bs)
    c1 = sorted(b[1] for b in bs)
    return (a0, c0[50], c0[1949]), (a1, c1[50], c1[1949])


def c0_pool():
    lv = mf.read_levels([os.path.join(E, "e1c0_result.txt")])
    arms, _sk, _no = mf.load_arms(COUNTS, [os.path.join(E, "c0_arms.txt")], lv, ())
    vs = mr.arm_vars([os.path.join(E, "c0_arms.txt")])
    return [
        a
        for a in arms
        if a["meas"] is not None
        and a["candidate"]
        and mr.in_scope(vs[a["label"]])
        and a.get("floor") is not None
        and all(x.get("ctrl_bytes") is not None for x in a["xs"])
    ]


def score(k, arms, form):
    # candidate=False: scoring pools arms of several campaigns, so no point-wise pick is made (selection is not read)
    res = mf.predict_profiled(k, [dict(a, candidate=False) for a in arms], [form])[form]
    if "error" in res:
        raise SystemExit(f"{form}: {res['error']}")
    out = {}
    for a in arms:
        p, ab, fl = (
            res["pred"][a["label"]],
            res["above"][a["label"]],
            res["floor"][a["label"]],
        )
        if p is None or p != p:
            continue
        m = a["meas"]
        out[a["label"]] = {
            "pred": p,
            "meas": m,
            "err": abs(p - m) / m,
            "fs": abs(ab - (m - fl)) / (m - fl),
            "above_meas": m - fl,
        }
    return out


def boot_med(vals):
    rng = random.Random(SEED)
    bs = sorted(st.median([rng.choice(vals) for _ in vals]) for _ in range(2000))
    return st.median(vals), bs[50], bs[1949]


def floor_spread(camps):
    """Per campaign: the largest spread of same-geometry run-only floors (us)."""
    out = {}
    for c in camps:
        af, lf = CAMP[c]
        lv = mf.read_levels([os.path.join(E, lf)])
        g = {}
        for l in open(os.path.join(E, af)).read().splitlines():
            if not l.strip() or l.lstrip().startswith("#"):
                continue
            lab, _bd, _pt, geom, v = mf.parse_arm_line(l)
            if mf.is_floor_arm(v) and lab in lv and v.get("DATA_ENTRY") == "1":
                g.setdefault(geom, []).append(lv[lab][0])
        sp = [max(x) - min(x) for x in g.values() if len(x) > 1]
        out[c] = max(sp) if sp else None
    return out


def sets():
    per = {c: arms_of(c)[0] for c in ("c1", "c2a", "c2b", "c3", "c6")}
    grid = set(mr.grid_labels())
    held = lambda a: a["held_out"] and mr.in_scope(
        a["v"]
    )  # e1_model_report's sets: in scope and held out
    s = {
        "1e C1-C3 held-out": [
            a for c in ("c1", "c2a", "c2b", "c3") for a in per[c] if held(a)
        ],
        "1a C6 Micro span grid held-out": [
            a
            for a in per["c6"]
            if a["label"] in grid and held(a) and not mr.is_mm(a["label"])
        ],
        "1b MatMul (C2a MC-2 + C6)": [
            a
            for c in ("c2a", "c6")
            for a in per[c]
            if mr.is_mm(a["label"]) and a["candidate"] and mr.in_scope(a["v"])
        ],
        "ladder C1/C3 CPR-P, CPR-G (in-sample marked)": [
            a
            for c in ("c1", "c3")
            for a in per[c]
            if a["candidate"]
            and mr.in_scope(a["v"])
            and a["v"].get("CTRL_MCAST", "off") == "off"
        ],
    }
    serial = [
        a
        for c in ("c1", "c3")
        for a in per[c]
        if a["v"].get("METHOD") in ("ctrlpkt", "fused_cp")
        and not mr.in_scope(a["v"])
        and not mf.is_aa(a["label"])
    ]
    return s, serial


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(E, "e1sp2_result.txt"))
    o = ap.parse_args()
    k = mr.load_k(os.path.join(E, "c0_constants.json"))
    pool = c0_pool()
    L = [
        "# SP2 (spine item 2): the cost model against bytes-only and phases-only baselines, and the serial term. Offline; committed data only; made by model_baselines.py.",
        f"# Baseline constants: least squares through the origin over C0's {len(pool)} measured in-scope CPR arms (level - own floor); bootstrap 95% CI over arms.",
    ]
    for n, c in BASE.items():
        v, lo, hi = fit_one(pool, c)
        k[f"rate_{c}"] = v
        L.append(
            f"const {n:7s} rate_{c:12s} = {v:.6g} [{lo:.6g}, {hi:.6g}] us per unit"
        )
    for n, c in AFF.items():
        (a0, a0l, a0h), (a1, a1l, a1h) = fit_aff(pool, c)
        k[f"aff0_{c}"], k[f"aff1_{c}"] = a0, a1
        L.append(
            f"const {n:8s} fixed = {a0:.4g} [{a0l:.4g}, {a0h:.4g}] us, rate_{c} = {a1:.6g} [{a1l:.6g}, {a1h:.6g}] us per unit"
        )
    L.append(
        f"const current  (c0_constants.json) rtt={k['rtt']:.3f} lane_rate={k['lane_rate']:.6g} issue_epoch={k['issue_epoch']:.3f} bd={k['bd']:.4f}; serial adds rtt_x3b={k['rtt_x3b']:.3f}"
    )
    # in-sample check of the baselines on their own pool
    L.append("")
    L.append(
        "# In-sample (C0 pool, where the baseline constants were fitted): median / worst error, raw | floor-subtracted"
    )
    for f in FORMS_SCORED:
        fn = "epoch_issue" if f == "current" else f
        sc = score(k, pool, fn)
        e, fs = [r["err"] for r in sc.values()], [r["fs"] for r in sc.values()]
        L.append(
            f"C0 pool  {f:8s} n={len(sc):3d}  raw median {100*st.median(e):6.2f}% worst {100*max(e):6.2f}%  | fs median {100*st.median(fs):6.2f}% worst {100*max(fs):6.2f}%"
        )
    S, serial = sets()
    spread = floor_spread(("c1", "c2a", "c2b", "c3", "c6"))
    L.append("")
    L.append(
        "# NOISE FLOOR: largest same-geometry run-only floor spread per campaign (us): "
        + ", ".join(
            f"{c} {v:.1f}" if v is not None else f"{c} n/a" for c, v in spread.items()
        )
    )
    L.append("")
    L.append(
        "# HEADLINE TABLE: form x held-out set -> median and worst error. Floor-subtracted (the model's own error) first, raw (whole dispatch) after '|'."
    )
    L.append(
        "set | form | n | fs median % | fs worst % (arm) | raw median % | raw worst % | noise: floor spread / median above-floor level"
    )
    paired, verdict = [], []
    for sname, arms in S.items():
        sc = {
            f: score(k, arms, "epoch_issue" if f == "current" else f)
            for f in FORMS_SCORED
        }
        labs = sorted(set.intersection(*[set(v) for v in sc.values()]))
        med_above = (
            st.median(sc["current"][l]["above_meas"] for l in labs)
            if labs
            else float("nan")
        )
        sp = max(v for v in spread.values() if v is not None)
        for f in FORMS_SCORED:
            fs = [sc[f][l]["fs"] for l in labs]
            e = [sc[f][l]["err"] for l in labs]
            w = max(labs, key=lambda l: sc[f][l]["fs"])
            L.append(
                f"{sname} | {f} | {len(labs)} | {100*st.median(fs):.2f} | {100*max(fs):.2f} ({w}) | {100*st.median(e):.2f} | {100*max(e):.2f} | {sp:.1f} us / {med_above:.1f} us = {100*sp/med_above:.1f}%"
            )
        for f in FORMS_SCORED[1:]:
            d = [sc[f][l]["fs"] - sc["current"][l]["fs"] for l in labs]
            m, lo, hi = boot_med(d)
            nb = sum(1 for x in d if x > 0)
            paired.append(
                f"{sname} | {f} - current | median {100*m:+.2f} pp [{100*lo:+.2f}, {100*hi:+.2f}] | current closer on {nb}/{len(d)} arms"
            )
            if f == "bytes" and not sname.startswith("ladder"):
                verdict.append(
                    f"{sname}: bytes - current {100*m:+.1f} pp [{100*lo:+.1f}, {100*hi:+.1f}] -> {'holds (CI above 0)' if lo > 0 else 'REFUTED (CI includes or lies below 0)'}"
                )
    # design points vs the split/wave probes, separately and pooled, over every in-scope measured C1-C3 arm (held-out and shared)
    allc = [
        a
        for c in ("c1", "c2a", "c2b", "c3")
        for a in arms_of(c)[0]
        if mr.in_scope(a["v"]) and not mf.is_aa(a["label"])
    ]
    probes = [a for a in allc if mr.family(a["v"]) == "probe (split/waves)"]
    design = [a for a in allc if mr.family(a["v"]) != "probe (split/waves)"]
    L.append("")
    L.append(
        "# DESIGN POINTS vs PROBES (C1-C3, every in-scope measured arm, held-out and C0-shared together): floor-subtracted median / worst %"
    )
    L.append("subset | n | " + " | ".join(FORMS_SCORED))
    for nm, sub in (
        ("design points", design),
        (
            "split/wave probes (" + ", ".join(sorted(a["label"] for a in probes)) + ")",
            probes,
        ),
        ("pooled", allc),
    ):
        cells = []
        for f in FORMS_SCORED:
            sc = score(k, sub, "epoch_issue" if f == "current" else f)
            fs = [r["fs"] for r in sc.values()]
            cells.append(
                f"{100*st.median(fs):.1f} / {100*max(fs):.1f}" if fs else "n/a"
            )
        L.append(f"{nm} | {len(sub)} | " + " | ".join(cells))
    for a in probes:
        if a["label"] == "pw4":
            line = []
            for f in FORMS_SCORED:
                r = score(k, [a], "epoch_issue" if f == "current" else f).get("pw4")
                line.append(
                    f"{f} pred {r['pred']:.1f} (above {r['pred'] - a['floor']:+.1f})"
                    if r
                    else f"{f} n/a"
                )
            L.append(
                f"pw4 (wave probe, named): meas {a['meas']:.1f}, floor {a['floor']:.1f}, above-floor measured {a['meas'] - a['floor']:+.1f} | "
                + "; ".join(line)
            )
    L.append("")
    L.append(
        "# REGISTERED PREDICTION (handoff item 2): the current form's held-out median error is well below bytes-only's on both sets; refuted if"
    )
    L.append(
        "# bytes-only is within the current form's margin. Read on the paired floor-subtracted error per arm (bootstrap CI of the median):"
    )
    L += ["VERDICT " + v for v in verdict]
    L.append("")
    L.append(
        "# PAIRED (floor-subtracted error, per arm): |err_baseline| - |err_current| in percentage points; > 0 = the current form is closer. Bootstrap 95% CI of the median over arms."
    )
    L += paired
    # serial term
    L.append("")
    L.append(
        "# SERIAL TERM on the column-sequential and naive deliveries (C1/C3; out of the current form's scope). Constants from C0 primitives only -> a prediction."
    )
    L.append(
        "label | delivery | meas | floor | serial pred | serial fs err | serial_w pred | serial_w fs err | epoch_issue pred | epoch_issue fs err | phases pred | bytes pred"
    )

    def await_fit(sub):
        num = den = 0.0
        for a in sub:
            x = a["xs"][0]
            rest = (
                a["meas"]
                - a["floor"]
                - k["bd"] * x["bd_writes"]
                - sum(k["lane_rate"] * w for _a, _n, w in x["epochs"])
            )
            aw = sum(e[0] for e in x["epochs"])
            num, den = num + aw * rest, den + aw * aw
        return num / den

    k["await_fit"] = await_fit(serial)
    L.append(
        f"# post hoc: await_fit = {k['await_fit']:.3f} us per critical await (least squares through the origin over the {len(serial)} serial arms, net of bd and lane); C0's rtt_x3b = {k['rtt_x3b']:.3f}, rtt_waves = {k['rtt_waves']:.3f}"
    )
    ssc = {
        f: score(k, serial, f)
        for f in (
            "serial",
            "serial_w",
            "serial_fit",
            "epoch_issue",
            "phases",
            "bytes",
            "bytes+c",
            "phases+c",
        )
    }
    loo = []
    for i, a in enumerate(serial):
        kk = dict(k, await_fit=await_fit(serial[:i] + serial[i + 1 :]))
        r = score(kk, [a], "serial_fit").get(a["label"])
        if r:
            loo.append(r["fs"])
    rows = []
    for a in serial:
        l = a["label"]
        if l not in ssc["serial"]:
            continue
        r = {f: ssc[f].get(l) for f in ssc}
        rows.append((l, r))
        L.append(
            f"{l} | {a['v'].get('METHOD')}{' PARALLEL=' + a['v'].get('PARALLEL','') if a['v'].get('METHOD')=='ctrlpkt' else ''}{' COLSEQ' if a['v'].get('PROBE_COLSEQ')=='1' else ''} | {r['serial']['meas']:.1f} | {a['floor']:.1f} | "
            f"{r['serial']['pred']:.1f} | {100*r['serial']['fs']:.1f}% | {r['serial_w']['pred']:.1f} | {100*r['serial_w']['fs']:.1f}% | {r['epoch_issue']['pred']:.1f} | {100*r['epoch_issue']['fs']:.1f}% | {r['phases']['pred']:.1f} | {r['bytes']['pred']:.1f}"
        )
    tag = {
        "serial": "REGISTERED (rtt_x3b, C0 primitive): prediction",
        "serial_w": "post-hoc primitive choice (rtt_waves, C0)",
        "serial_fit": "post hoc, fitted in-sample",
        "epoch_issue": "current form, out of scope",
    }
    for f in (
        "serial",
        "serial_w",
        "serial_fit",
        "epoch_issue",
        "phases",
        "bytes",
        "bytes+c",
        "phases+c",
    ):
        fs = [r[f]["fs"] for _l, r in rows]
        if fs:
            L.append(
                f"SERIAL SET {f:11s} n={len(fs)} fs median {100*st.median(fs):.2f}% worst {100*max(fs):.2f}%  {tag.get(f, '')}"
            )
    reg = st.median(r["serial"]["fs"] for _l, r in rows)
    L.append(
        f"VERDICT serial term (rtt_x3b, the variant chosen before scoring in this script's docstring; not committed beforehand): fs median {100*reg:.1f}% -> "
        + (
            "it over-predicts the serial arms (pred > meas on "
            + str(sum(1 for _l, r in rows if r["serial"]["pred"] > r["serial"]["meas"]))
            + f"/{len(rows)}); NOT an accurate prediction"
        )
    )
    if loo:
        L.append(
            f"SERIAL SET serial_fit LOO n={len(loo)} fs median {100*st.median(loo):.2f}% worst {100*max(loo):.2f}%  (await cost refitted without the scored arm)"
        )
    L = [l.rstrip() for l in L]
    open(o.out, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
