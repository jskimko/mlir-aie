#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""X7 model: floor-subtracted reconfiguration time per configuration against arm_counts --model6 counts.

  R = sum_j beta_j x_j   (no intercept, beta_j >= 0)
terms: awaits_crit epochs transfers total_words lane_words resets bd_writes, plus lane_hinge = max(0, lane_words-K)
(K grid-searched 0..12000 step 100, counts as one term). Selection: over every subset of <= 5 terms, the smallest
leave-one-out median relative error; a tie (within 1e-9) goes to fewer terms. LOO is true LOO everywhere: K is
re-searched on the 100-grid inside every fold (selection, reported LOO and term necessity alike), so a held-out
point never informs its own K. Fits are non-negative least squares (Lawson-Hanson). Bootstrap = resampling
points (seed fixed). Kendall tau is reported on the LOO predictions and, labeled, in-sample.

usage:
  model_fit.py fit  <points.json> [--out F] [--x5-rtt US --x5-reset US]
  model_fit.py knee <points.json> [--out F]
  model_fit.py predict <fit.json> <llama_counts_dir>... --out <pred.txt>
  model_fit.py predict-profiled <constants.json> <counts dir>... [--arms A.txt]... [--levels R.txt]... [--form F]...
                                [--out F]
points.json: [{"label","counts":{...},"R":us,"lo":us,"hi":us}]. A llama counts dir is one arm (name = basename);
each *.json in it is a list of per-config count dicts (or {"configs": [...]}), predicted per token and summed.

predict-profiled (revision 4; nothing is fitted): the constants come from e1_profile.py (microbenchmarks), each arm's
counts from arm_counts.py --json (<counts dir>/<builddir>.json; with --arms, label@builddir lines map labels to
builds and give each arm its point and geometry). Every candidate form in FORMS (additive; epoch_issue, the epoch
schedule; C0's MF result adds its own) is evaluated on every control arm (the median over its timed entries,
configs 2..NUM). With --levels (e1_analyze output): the median and worst error against the measured levels, the error
with each term dropped, and the selection accuracy and regret per point (arms sharing every knob but the delivery
ones CTRL_MCAST, SPAN_GROUPS, PROBE_S2, MERGE_ENABLE). Without: the predictions and each point's model pick. Floor
arms (DATA_ENTRY=1 / EMPTY_ENTRY=1) and entries with no control payload are listed as skipped.
"""

import itertools
import json
import os
import re
import sys

import numpy as np

COUNTS = [
    "awaits_crit",
    "epochs",
    "transfers",
    "total_words",
    "lane_words",
    "resets",
    "bd_writes",
]
KGRID = list(range(0, 12001, 100))
MAXTERMS = 5
TIE = 1e-9
NBOOT = 200


def kendall_tau(a, b):
    n = len(a)
    s = 0
    for i in range(n):
        for j in range(i + 1, n):
            s += np.sign(a[i] - a[j]) * np.sign(b[i] - b[j])
    return s / (n * (n - 1) / 2) if n > 1 else float("nan")


def mat(cs):
    """Count dicts -> (n, len(COUNTS)) float matrix (missing = 0); a matrix passes through."""
    if isinstance(cs, np.ndarray):
        return cs
    return np.array(
        [[float(c.get(t, 0)) for t in COUNTS] for c in cs], dtype=float
    ).reshape(len(cs), len(COUNTS))


LANE = COUNTS.index("lane_words")


def design(cs, terms, K):
    C = mat(cs)
    return np.column_stack(
        [
            (
                np.maximum(0.0, C[:, LANE] - K)
                if t == "lane_hinge"
                else C[:, COUNTS.index(t)]
            )
            for t in terms
        ]
    ).reshape(len(C), len(terms))


def design_stack(C, terms):
    """(len(KGRID), n, p) designs over the K grid."""
    kg = np.array(KGRID, dtype=float)[:, None]
    cols = [
        (
            np.maximum(0.0, C[None, :, LANE] - kg)
            if t == "lane_hinge"
            else np.broadcast_to(C[None, :, COUNTS.index(t)], (len(KGRID), len(C)))
        )
        for t in terms
    ]
    return np.stack(cols, axis=2)


def nnls(X, y):
    """Lawson-Hanson non-negative least squares: min ||Xb - y|| s.t. b >= 0."""
    p = X.shape[1]
    b = np.zeros(p)
    P = np.zeros(p, dtype=bool)
    w = X.T @ (y - X @ b)
    tol = 1e-10 * max(1.0, float(np.abs(X.T @ y).max()))
    for _ in range(30 * p + 30):
        cand = np.where(~P & (w > tol))[0]
        if len(cand) == 0:
            break
        P[cand[np.argmax(w[cand])]] = True
        while True:
            z = np.zeros(p)
            z[P], *_ = np.linalg.lstsq(X[:, P], y, rcond=None)
            if z[P].min() > 0:
                break
            m = P & (z <= 0)
            alpha = np.min(b[m] / (b[m] - z[m]))
            b = b + alpha * (z - b)
            P &= b > 1e-14
            b[~P] = 0.0
        b = z
        w = X.T @ (y - X @ b)
    return b


def fit_terms(cs, y, terms):
    """Best (K, beta) for a subset on (cs, y); K only matters with lane_hinge (first-best K on ties).
    Fast path: batched unconstrained solve over the K grid; K whose solution has a negative beta use nnls.
    """
    if "lane_hinge" not in terms:
        return 0, nnls(design(cs, terms, 0), y)
    Xs = design_stack(mat(cs), terms)
    B = np.einsum("kpn,n->kp", np.linalg.pinv(Xs, rcond=1e-12), y)
    best = None
    for i, K in enumerate(KGRID):
        b = B[i]
        if b.min() < -1e-9 * max(1.0, float(np.abs(b).max())):
            b = nnls(Xs[i], y)
        else:
            b = np.maximum(b, 0.0)
        sse = float(np.sum((Xs[i] @ b - y) ** 2))
        if best is None or sse < best[0] - 1e-12:
            best = (sse, K, b)
    return best[1], best[2]


def relerr(pred, y):
    return np.abs(pred - y) / np.maximum(np.abs(y), 1e-9)


def loo_pred(cs, y, terms, K=None):
    """LOO predictions; K fixed if given, else re-searched inside every fold."""
    n = len(y)
    C = mat(cs)
    out = np.zeros(n)
    for i in range(n):
        keep = [j for j in range(n) if j != i]
        sub = C[keep]
        if K is None:
            k, b = fit_terms(sub, y[keep], terms)
        else:
            k, b = K, nnls(design(sub, terms, K), y[keep])
        out[i] = (design(C[i : i + 1], terms, k) @ b)[0]
    return out


def select(cs, y, avail):
    best = None
    for size in range(1, MAXTERMS + 1):
        for terms in itertools.combinations(avail, size):
            terms = list(terms)
            err = float(np.median(relerr(loo_pred(cs, y, terms), y)))
            if best is None or err < best[0] - TIE:
                best = (err, terms)
    return best[1]


def ci(vals):
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def fit(points, x5=None):
    cs = mat([p["counts"] for p in points])
    y = np.array([p["R"] for p in points], dtype=float)
    avail = [t for t in COUNTS if cs[:, COUNTS.index(t)].any()]
    if cs[:, LANE].any():
        avail.append("lane_hinge")
    terms = select(cs, y, avail)
    K, b = fit_terms(cs, y, terms)
    loo = loo_pred(cs, y, terms)
    err = relerr(loo, y)
    pred = design(cs, terms, K) @ b
    rng = np.random.default_rng(0)
    n = len(y)
    boots, ks = [], []
    for _ in range(NBOOT):
        idx = rng.integers(0, n, n)
        k, bb = fit_terms(cs[idx], y[idx], terms)
        boots.append(bb)
        ks.append(k)
    boots = np.array(boots)
    beta = {t: float(b[i]) for i, t in enumerate(terms)}
    beta_ci = {t: ci(boots[:, i]) for i, t in enumerate(terms)}
    half = np.array([(p["hi"] - p["lo"]) / 2 for p in points])
    necessity = term_necessity(cs, y, terms, loo, half)
    aerr = np.abs(loo - y)
    res = {
        "terms": terms,
        "K": K if "lane_hinge" in terms else None,
        "K_ci": ci(ks) if "lane_hinge" in terms else None,
        "beta": beta,
        "beta_ci": beta_ci,
        "loo_median_err": float(np.median(err)),
        "loo_worst_err": float(np.max(err)),
        "loo_err": {p["label"]: float(e) for p, e in zip(points, err)},
        "loo_abs_median_us": float(np.median(aerr)),
        "loo_abs_worst_us": float(np.max(aerr)),
        "loo_abs_err_us": {
            p["label"]: {
                "abs_err": float(a),
                "ci_half_width": float(h),
                "exceeds_ci": bool(a > h),
            }
            for p, a, h in zip(points, aerr, half)
        },
        "kendall_tau_loo": float(kendall_tau(list(loo), list(y))),
        "kendall_tau_insample": float(kendall_tau(list(pred), list(y))),
        "at_grid_edge": bool("lane_hinge" in terms and K in (KGRID[0], KGRID[-1])),
        "term_necessity": necessity,
        "every_term_changes_a_prediction": all(necessity.values()),
        "n_points": n,
    }
    res["kendall_tau"] = res["kendall_tau_loo"]
    if x5:
        res["x5"] = x5_check(res, boots, terms, x5)
    return res


def term_necessity(cs, y, terms, loo, half):
    """Dropping a term changes some LOO prediction by more than that point's CI half-width. Both LOO runs
    re-search K per fold."""
    out = {}
    for t in terms:
        rest = [u for u in terms if u != t]
        if not rest:
            out[t] = True
            continue
        alt = loo_pred(cs, y, rest)
        out[t] = bool(np.any(np.abs(alt - loo) > half))
    return out


def x5_check(res, boots, terms, x5):
    out = {}
    for term, key in (("awaits_crit", "rtt"), ("resets", "reset")):
        if key in x5 and term in terms:
            i = terms.index(term)
            ratios = boots[:, i] / x5[key]
            out[f"beta_{term}_over_x5_{key}"] = {
                "ratio": res["beta"][term] / x5[key],
                "ci": ci(ratios),
            }
    return out


def knee(points):
    """Flat then linear: R = flat + slope*max(0, lane_words-K); K on the 100-grid, slope >= 0."""
    w = np.array([p["counts"]["lane_words"] for p in points], dtype=float)
    y = np.array([p["R"] for p in points], dtype=float)

    def one(w, y):
        best = None
        for K in KGRID:
            X = np.column_stack([np.ones(len(w)), np.maximum(0, w - K)])
            b, *_ = np.linalg.lstsq(X, y, rcond=None)
            if b[1] < 0:
                b = np.array([y.mean(), 0.0])
            sse = float(np.sum((X @ b - y) ** 2))
            if best is None or sse < best[0] - 1e-12:
                best = (sse, K, b)
        return best[1], best[2]

    K, b = one(w, y)
    rng = np.random.default_rng(0)
    n = len(y)
    ks, ss, fl = [], [], []
    for _ in range(NBOOT):
        idx = rng.integers(0, n, n)
        k, bb = one(w[idx], y[idx])
        ks.append(k), ss.append(bb[1]), fl.append(bb[0])
    kc = ci(ks)
    return {
        "K": K,
        "K_lo": kc[0],
        "K_hi": kc[1],
        "at_grid_edge": K in (KGRID[0], KGRID[-1]),
        "slope": float(b[1]),
        "slope_ci": ci(ss),
        "flat": float(b[0]),
        "flat_ci": ci(fl),
        "n_points": n,
    }


def predict(f, arms):
    terms, K = f["terms"], f["K"] or 0
    need = ["lane_words" if t == "lane_hinge" else t for t in terms]
    for a, cfgs in arms.items():
        for i, c in enumerate(cfgs):
            miss = [k for k in need if k not in c]
            if miss:
                raise ValueError(
                    f"arm {a} config {i} lacks fitted term count(s) {miss}"
                )
    beta = np.array([f["beta"][t] for t in terms])
    per = {a: float((design(cfgs, terms, K) @ beta).sum()) for a, cfgs in arms.items()}
    return {"per_token_us": per, "ranking": sorted(per, key=lambda a: (per[a], a))}


def report_text(f):
    L = [
        f"terms: {', '.join(f['terms'])}   K={f['K']} CI {f['K_ci']}   n={f['n_points']}"
    ]
    for t in f["terms"]:
        L.append(
            f"  beta[{t}] = {f['beta'][t]:.5g}  CI [{f['beta_ci'][t][0]:.5g}, {f['beta_ci'][t][1]:.5g}]"
            f"  necessary={f['term_necessity'][t]}"
        )
    L.append(f"at_grid_edge: {f['at_grid_edge']}")
    L.append(
        f"LOO relative error: median {100 * f['loo_median_err']:.2f}%  worst {100 * f['loo_worst_err']:.2f}%"
    )
    L.append(
        f"LOO absolute error: median {f['loo_abs_median_us']:.2f} us  worst {f['loo_abs_worst_us']:.2f} us"
    )
    L.append(
        f"kendall_tau (LOO predictions) {f['kendall_tau_loo']:.3f}   (in-sample) {f['kendall_tau_insample']:.3f}"
    )
    L.append("per point |LOO err| vs CI half-width (us):")
    for lab, e in f["loo_abs_err_us"].items():
        L.append(
            f"  {lab}\t{e['abs_err']:.2f}\t{e['ci_half_width']:.2f}\t{'EXCEEDS' if e['exceeds_ci'] else 'ok'}"
        )
    L.append(f"every term changes a prediction: {f['every_term_changes_a_prediction']}")
    for k, v in f.get("x5", {}).items():
        L.append(f"  {k} = {v['ratio']:.3f} CI [{v['ci'][0]:.3f}, {v['ci'][1]:.3f}]")
    return "\n".join(L) + "\n"


# ---- predict-profiled (revision 4): the model's form from the architecture, its constants from profiling ----
#
# Constants (constants.json, as e1_profile.py writes it; a value is a number or {"value": v, "ci": [lo, hi], ...}):
#   floor      us       dispatch floor (the _fl arm); a number, or {<geom>: v, ..., "<rung>:default": v} per geometry,
#                       geom = "<rung>:R<ROWS>C<COLS>" from the arms file (geom_key). A geometry with no key and no
#                       default of its own rung is an error (never another rung's default). Used only for the
#                       predictions-first record: when --levels gives the judged campaign's levels, every arm's floor
#                       is that campaign's own _fl (judged_floors), the other constants stay C0's.
#   rtt        us       one round trip: a near-empty transfer + its await (PRIM=rtt _data - nop). C0 read it as -0.24
#                       [-1.14, 0.54], unresolved from 0: an await's cost does not sit here but in issue_epoch (the
#                       restart of the other columns' chains, 7 x issue_epoch = 7.1 us vs the X3b slope 6.66 at COLS=8).
#                       Pricing awaits at the X3b slope in addition double counts (lab note, 2026-09-29).
#   lane_rate  us/word  streaming cost of a lane's control word above the knee
#   K          words    the knee
#   issue      us       per column (the X4 slope, per entry)
#   issue_epoch us      per column per epoch, the epoch form's issue (e1_profile.py, MF-1); the form refuses
#                       without it
#   bd         us       per shim BD write
# Counts per arm (arm_counts.py --json rows, profile_x): awaits_crit, lane_words (max_lane_words), cols (the COLS knob
# of the arms line, the active columns, as e1_profile.py's issue slope reads it; lanes carrying control without an
# arms file), bd_writes, and per epoch (crit awaits a_e, lanes streaming n_e, busiest-lane words w_e).
TERMS = {
    "floor": ["floor"],
    "rtt": ["rtt"],
    "lane": ["lane_rate"],
    "issue": ["issue", "issue_epoch"],
    "bd": ["bd"],
}


def form_additive(k, x):
    """floor + rtt*awaits_crit + lane_rate*max(0, lane_words - K) + issue*cols + bd*bd_writes."""
    return (
        k["floor"]
        + k["rtt"] * x["awaits_crit"]
        + k["lane_rate"] * max(0.0, x["lane_words"] - k["K"])
        + k["issue"] * x["cols"]
        + k["bd"] * x["bd_writes"]
    )


def form_epoch_issue(k, x):
    """The epoch schedule. In each epoch e the CP writes and starts each streaming lane's chain in turn (issue per
    column), the chains stream concurrently, and the epoch's drain waits for the slowest. rtt, as profiled (one
    near-empty transfer + its await, PRIM=rtt), already holds one chain's issue, its transfer latency and the await,
    so a chain of w words issued at t ends at t + rtt + lane_rate*w, and every further await the critical lane pays
    in the epoch (a split chain) adds one serial rtt. Which lane the CP starts first is not in the counts; the
    earliest-finish order starts the busiest lane first, and the last lane, started (n_e - 1)*issue later, carries a
    near-empty chain. So
        T_e = a_e*rtt + max((n_e - 1)*issue_epoch, lane_rate*w_e)
        T   = floor + bd*bd_writes + sum_e T_e
    The lane hides under the issue of the other columns' chains: the knee is (n_e - 1)*issue_epoch/lane_rate words
    and grows with columns (MF-1's first alternative); K is not read. issue_epoch is required (the per-entry X4
    issue is a different quantity)."""
    if x["epochs"] is None:
        raise ValueError(
            "epoch_issue needs per-epoch counts (epoch_crit_awaits, epoch_lanes, busiest_words): "
            "regenerate the arm's counts with arm_counts.py --json"
        )
    if "issue_epoch" not in k:
        raise ValueError(
            "epoch_issue needs the constant issue_epoch (e1_profile.py issue_epoch, from MF-1)"
        )
    iss = k["issue_epoch"]
    t = sum(
        a * k["rtt"] + max((n - 1) * iss, k["lane_rate"] * w) for a, n, w in x["epochs"]
    )
    return k["floor"] + k["bd"] * x["bd_writes"] + t


# The candidate forms (name -> f(constants, counts) -> us). C0's MF result adds its form here; callers iterate it.
FORMS = {"additive": form_additive, "epoch_issue": form_epoch_issue}


def profile_x(r):
    """The counts the forms read, from one arm_counts --json entry row (a control entry)."""
    if "crit_awaits" not in r:
        raise ValueError(
            f"{r.get('entry')}: no control payload (not a ctrlpkt entry): not modeled"
        )
    ep = None
    if all(f in r for f in ("epoch_crit_awaits", "epoch_lanes", "busiest_words")):
        ep = list(zip(r["epoch_crit_awaits"], r["epoch_lanes"], r["busiest_words"]))
    return {
        "awaits_crit": r["crit_awaits"],
        "lane_words": r["max_lane_words"],
        "cols": sum(1 for v in r["lanes"].values() if v["ctrl_words"] > 0),
        "bd_writes": r["bd_writes"],
        "epochs": ep,
        "ctrl_bytes": r.get("ctrl_bytes"),
    }


def _val(v):
    return float(v["value"]) if isinstance(v, dict) else float(v)


def load_constants(j):
    """constants.json -> {name: value}; floor stays a {geom: value} dict when given per geometry."""
    out = {}
    for n, v in j.items():
        if n == "floor" and isinstance(v, dict) and "value" not in v:
            out[n] = {g: _val(f) for g, f in v.items()}
        elif isinstance(v, (int, float)) or (isinstance(v, dict) and "value" in v):
            out[n] = _val(v)
    return out


def floor_for(f, geom):
    """The floor of one geometry from a per-geometry dict: its key, else its own rung's "<rung>:default"; a plain
    "default" serves only a geometry with no rung (counts-only mode). Anything else is an error.
    """
    if geom in f:
        return f[geom]
    rung = geom.split(":", 1)[0] if ":" in geom else None
    if rung is not None and f"{rung}:default" in f:
        return f[f"{rung}:default"]
    if rung is None and "default" in f:
        return f["default"]
    raise ValueError(
        f"no floor for geometry {geom} (keys: {', '.join(sorted(f))}); another rung's default is "
        "never used"
    )


def consts_for(k, geom):
    """The constants of one arm: the floor of its geometry (floor_for)."""
    c = dict(k)
    if isinstance(c.get("floor"), dict):
        c["floor"] = floor_for(c["floor"], geom)
    return c


def dropped(k, term):
    """The constants with one term's constant(s) zeroed."""
    c = dict(k)
    for n in TERMS[term]:
        if n in c:
            c[n] = 0.0
    return c


def _errs(pred, meas):
    rel = [abs(p - m) / max(abs(m), 1e-9) for p, m in zip(pred, meas)]
    ab = [abs(p - m) for p, m in zip(pred, meas)]
    return {
        "median_err": float(np.median(rel)),
        "worst_err": float(np.max(rel)),
        "median_abs_us": float(np.median(ab)),
        "worst_abs_us": float(np.max(ab)),
    }


def selection(arms, pred):
    """Per point (candidate arms sharing a point, >= 2 with a measurement): the model's pick (least predicted), the
    measured best, and the regret = measured(pick) - measured(best). Candidates are the CPR deliveries (an arm with
    candidate False, a non-merged arm or an A/A label, is predicted but never chosen); a pick is correct when its
    delivery (off, column, span w=<w>[ +S2]) is the measured best's, and two candidates of one delivery at a point
    are an error. The picks rank by pred, the above-floor prediction (the floor is one data path per point).
    """
    pts = {}
    for a in arms:
        if (
            a.get("point") is not None
            and a.get("meas") is not None
            and a.get("candidate", True)
        ):
            pts.setdefault(a["point"], []).append(a)
    per = {}
    for p, xs in sorted(pts.items()):
        if len(xs) < 2:
            continue
        dl = [a.get("delivery", a["label"]) for a in xs]
        if len(set(dl)) != len(dl):
            raise ValueError(
                f"point [{p}]: two candidates with one delivery ({', '.join(a['label'] for a in xs)})"
            )
        pick = min(xs, key=lambda a: (pred[a["label"]], a["label"]))
        best = min(xs, key=lambda a: (a["meas"], a["label"]))
        per[p] = {
            "pick": pick["label"],
            "best": best["label"],
            "regret_us": pick["meas"] - best["meas"],
            "pick_delivery": pick.get("delivery", pick["label"]),
            "best_delivery": best.get("delivery", best["label"]),
            "candidates": [(a.get("delivery", a["label"]), a["label"]) for a in xs],
        }
    reg = [v["regret_us"] for v in per.values()]
    ok = [v["pick_delivery"] == v["best_delivery"] for v in per.values()]
    return {
        "points": len(per),
        "correct": sum(ok),
        "accuracy": (sum(ok) / len(per)) if per else float("nan"),
        "regret_median_us": float(np.median(reg)) if reg else float("nan"),
        "regret_max_us": float(np.max(reg)) if reg else float("nan"),
        "per_point": per,
    }


def zero_floor(k):
    c = dict(k)
    c["floor"] = 0.0
    return c


def evaluate(k, arms, forms=None):
    """arms: [{label, point, geom, x, meas (or None), candidate, delivery, held_out, floor?}]; x is one entry's counts
    or a list of them (an arm's timed entries: the median of their predictions, as the statistic is a median over
    configs). Per form:
      above    the prediction above the floor (every term but the floor; the registered, floor-free number)
      pred     above + the arm's floor: its "floor" field when present (the judged campaign's own _fl, from
               judged_floors; None = none found), else the constants' floor of its geometry (floor_for; a missing
               geometry is noted in no_floor, never filled from another rung)
    With measurements: the median and worst error and the error with each non-floor term dropped, over the held-out
    arms (held_out: no configuration shared with a C0 profiling arm) as the headline, and over all measured arms
    beside it; a measured arm without a floor is an error. Selection accuracy and regret, on `above`, over all points
    and over held-out points."""
    out = {}
    for name in forms or list(FORMS):
        g = FORMS[name]

        def f(c, x, g=g):
            return (
                float(np.median([g(c, e) for e in x]))
                if isinstance(x, list)
                else g(c, x)
            )

        try:
            above = {a["label"]: f(zero_floor(k), a["x"]) for a in arms}
            pred, no_floor, fl = {}, {}, {}
            for a in arms:
                if "floor" in a:
                    fv = a["floor"]
                    if fv is None:
                        no_floor[a["label"]] = "no floor"
                else:
                    try:
                        fv = consts_for(k, a["geom"])["floor"]
                    except ValueError as e:
                        fv, no_floor[a["label"]] = None, str(e)
                fl[a["label"]] = fv
                pred[a["label"]] = None if fv is None else above[a["label"]] + fv
            # arms with no modeled timed config (warm, bw: pred nan) are listed but never enter the error statistics
            m = [
                a
                for a in arms
                if a.get("meas") is not None
                and not (
                    pred[a["label"]] is not None
                    and pred[a["label"]] != pred[a["label"]]
                )
            ]
            for a in m:
                if pred[a["label"]] is None:
                    raise ValueError(
                        f"{a['label']} is measured but has no floor: {no_floor[a['label']]}"
                    )
            sel = selection(arms, above), selection(
                [a for a in arms if a.get("held_out", True)], above
            )
        except ValueError as e:
            out[name] = {"error": str(e)}
            continue
        r = {"pred": pred, "above": above, "floor": fl, "no_floor": no_floor}
        if m:

            def errs(sub):
                if not sub:
                    return None
                e = _errs([pred[a["label"]] for a in sub], [a["meas"] for a in sub])
                e["n"] = len(sub)
                e["drop"] = {}
                for t in TERMS:
                    if t == "floor":
                        continue
                    pd = [
                        f(dropped(zero_floor(k), t), a["x"]) + fl[a["label"]]
                        for a in sub
                    ]
                    e["drop"][t] = _errs(pd, [a["meas"] for a in sub])
                return e

            r["all"] = errs(m)
            r["held_out"] = errs([a for a in m if a.get("held_out", True)])
            r.update(
                {kk: v for kk, v in r["all"].items() if kk != "n"}
            )  # the all-arms figures at top level
        r["selection"], r["selection_held_out"] = sel
        out[name] = r
    return out


DELIVERY = {
    "CTRL_MCAST",
    "SPAN_GROUPS",
    "PROBE_S2",
    "MERGE_ENABLE",
}  # what the choice varies at a point
RUNONLY = {"COND", "WARMUP", "ITERS", "SAMPLES"}


def parse_arm_line(line):
    """(label, builddir, point, geom, vars) of one arms-file line '<rung> label@builddir K=V...'. point = the rung
    and every design knob but the delivery ones (DELIVERY) and the run-only ones except COND; geom = geom_key.
    """
    f = line.split()
    rung, lb = f[0], f[1]
    label, bd = lb.split("@", 1) if "@" in lb else (lb, lb)
    v = dict(kv.split("=", 1) for kv in f[2:] if "=" in kv)
    # COND stays in the point: one design under two host conditions (C7's load levels) is two points
    point = (
        rung
        + " "
        + " ".join(
            f"{a}={b}"
            for a, b in sorted(v.items())
            if a not in DELIVERY | (RUNONLY - {"COND"})
        )
    )
    return label, bd, point, geom_key(rung, v), v


ROWS_DEFAULT = {
    "17": "4",
    "18": "4",
}  # rung 17's whole-array matmul has 4 core rows and no ROWS knob; rung 18's default


def geom_key(rung, v):
    """'<rung>:R<ROWS>C<COLS>', the floor key of an arms line (and of the e1_profile spec's floor map)."""
    return f"{rung}:R{v.get('ROWS', ROWS_DEFAULT.get(rung, '-'))}C{v.get('COLS', '-')}"


def arm_cols(v):
    """The additive form's issue x: the COLS knob (active columns), as e1_profile.py's issue slope takes it."""
    if "COLS" not in v:
        raise ValueError("arms line without COLS: the issue term's x is the COLS knob")
    return int(v["COLS"])


def is_aa(label):
    return label.startswith("aa_")


FLOOR_KEY = ("METHOD", "PARALLEL", "PARALLEL_SHIMS", "MERGE_ENABLE")


def is_cpr_floor(v):
    """A CPR run-only floor: ctrlpkt, shim-parallel (PARALLEL=1, or rung 17's PARALLEL_SHIMS default 1), merged
    enable."""
    return (
        v.get("METHOD") == "ctrlpkt"
        and v.get("MERGE_ENABLE") == "1"
        and (
            v.get("PARALLEL") == "1"
            or ("PARALLEL" not in v and v.get("PARALLEL_SHIMS", "1") == "1")
        )
    )


def judged_floor(label, geom, v, fls):
    """The judged campaign's run-only floor for one arm (controller ruling, Task 11c fix round 1). Every arm of one
    geometry has an op-identical _data stream (Task 4), so any same-geometry floor measures the same data path. fls =
    [(label, geom, knobs, level)] of the campaign's measured DATA_ENTRY arms. Rule:
      1. the arm's own <label>_fl;
      2. else, among the floors of its geometry, the one matching the most of METHOD, PARALLEL, PARALLEL_SHIMS and
         MERGE_ENABLE;
      3. on a tie, the geometry's CPR floor (ctrlpkt, PARALLEL=1, MERGE_ENABLE=1); several CPR floors: the one with no
         CTRL_MCAST (delivery off), then the first label;
      4. no floor of that geometry in the campaign, or a tie with no CPR floor: an error. Never a floor of another
         geometry or another campaign.
    Returns (floor us, floor label)."""
    own = [f for f in fls if f[0] == f"{label}_fl"]
    if own:
        return own[0][3], own[0][0]
    same = [f for f in fls if f[1] == geom]
    if not same:
        raise ValueError(
            f"{label}: the judged campaign has no run-only floor of geometry {geom}"
        )
    score = lambda f: sum(f[2].get(k) == v.get(k) for k in FLOOR_KEY)
    top = max(score(f) for f in same)
    best = [f for f in same if score(f) == top]
    if len(best) == 1:
        return best[0][3], best[0][0]
    cpr = sorted(
        (f for f in same if is_cpr_floor(f[2])),
        key=lambda f: ("CTRL_MCAST" in f[2] and f[2]["CTRL_MCAST"] != "off", f[0]),
    )
    if not cpr:
        raise ValueError(
            f"{label}: tie among {', '.join(f[0] for f in best)} and no CPR floor of geometry {geom}"
        )
    return cpr[0][3], cpr[0][0]


def judged_floors(arm_specs, levels):
    """{label: (floor us, floor label)} for the non-floor arms of a judged campaign (judged_floor per arm); an arm
    whose floor cannot be resolved maps to the ValueError, raised when that arm is modeled.
    """
    fls = [
        (l, g, v, levels[l][0])
        for l, _b, _p, g, v in arm_specs
        if v.get("DATA_ENTRY", "0") not in ("0", "") and l in levels
    ]
    out = {}
    for l, _b, _p, g, v in arm_specs:
        if is_floor_arm(v):
            continue
        try:
            out[l] = judged_floor(l, g, v, fls)
        except ValueError as e:
            out[l] = e
    return out


def read_overlap(paths):
    """Labels of judged arms that share a configuration with a C0 profiling arm (profile_judge_overlap.txt: tab
    separated, first field the label; '#' lines are comments)."""
    out = set()
    for p in paths:
        for l in open(p).read().splitlines():
            if l.strip() and not l.startswith("#"):
                out.add(l.split("\t")[0])
    return out


def delivery(v):
    """The delivery an arms-file line selects: off, column, or span w=<w> (+S2 with the drain merge probe)."""
    m = v.get("CTRL_MCAST", "off")
    if m != "span":
        return m
    g = v.get("SPAN_GROUPS", "")
    if g:
        a, b = g.split("/")[0].split("-")
        w = str(int(b) - int(a) + 1)
    else:
        w = "all"
    return f"span w={w}" + (" +S2" if v.get("PROBE_S2") == "1" else "")


def is_cpr(v):
    """A selection candidate: a CPR delivery (merged enable)."""
    return v.get("MERGE_ENABLE") == "1"


def is_floor_arm(v):
    return v.get("DATA_ENTRY", "0") not in ("0", "") or v.get(
        "EMPTY_ENTRY", "0"
    ) not in ("0", "")


def timed_rows(j):
    """(the entry rows the statistic reads, fell_back): config_<i> for i >= 2 (configs 2..NUM), or config_1 alone
    (fell_back True), or, with no config_<i> entry, a NUM=1 fixture's one timed entry "sequence" (rung 17's
    main:sequence; fell_back True)."""
    rows = [
        r
        for r in (j["rows"] if isinstance(j, dict) else j)
        if r.get("kind", "entry") == "entry"
    ]
    cfg = {
        int(r["entry"].split("_")[1]): r
        for r in rows
        if r["entry"].startswith("config_")
        and r["entry"].split("_")[1].isdigit()
        and r["entry"].count("_") == 1
    }
    two = [cfg[i] for i in sorted(cfg) if i >= 2]
    if two:
        return two, False
    return (
        [cfg[i] for i in sorted(cfg)]
        if cfg
        else [r for r in rows if r["entry"] == "sequence"]
    ), True


LEVEL = re.compile(
    r"^(\S+)\s+n=\s*(\d+) median\s+([-\d.]+) \[([-\d.na]+),([-\d.na]+)\]"
)


def read_levels(paths):
    out = {}
    for p in paths:
        for l in open(p).read().splitlines():
            m = LEVEL.match(l)
            if m:
                out[m.group(1)] = (
                    float(m.group(3)),
                    float(m.group(4)),
                    float(m.group(5)),
                )
    return out


def load_arms(counts_dirs, arm_files, levels, overlap=()):
    """(modeled arms, each with the counts of its timed entries; skipped arms [(label, why)]; notes). With an arms
    file: x cols = the COLS knob; candidates = CPR arms that are not A/A labels; with levels, each arm's floor is the
    judged campaign's own (judged_floors); held_out = not in overlap."""

    def find(name):
        for d in counts_dirs:
            p = os.path.join(d, name + ".json")
            if os.path.exists(p):
                return p
        return None

    specs = []
    if arm_files:
        for af in arm_files:
            for l in open(af).read().splitlines():
                if l.strip() and not l.lstrip().startswith("#"):
                    specs.append(parse_arm_line(l))
    else:
        for d in counts_dirs:
            for fn in sorted(os.listdir(d)):
                if fn.endswith(".json"):
                    specs.append((fn[:-5], fn[:-5], None, "default", {}))
    jf = judged_floors(specs, levels) if (arm_files and levels) else None
    arms, skipped, notes, seen = [], [], [], set()
    for label, bd, point, geom, v in specs:
        if label in seen:
            continue
        seen.add(label)
        if is_floor_arm(v):
            skipped.append((label, "floor arm (a constant, not predicted)"))
            continue
        p = find(bd)
        if p is None:
            raise SystemExit(
                f"{label}: no counts file {bd}.json in {counts_dirs} (arm_counts.py <build> --json)"
            )
        try:
            with open(p) as f:
                rows, fell_back = timed_rows(json.load(f))
            xs = [profile_x(r) for r in rows]
            if arm_files:
                xs = [dict(x, cols=arm_cols(v)) for x in xs]
        except ValueError as e:
            skipped.append((label, str(e)))
            continue
        if fell_back:
            notes.append(
                (
                    label,
                    f"no config_<i> with i >= 2: timed on {rows[0]['entry'] if rows else 'nothing'}",
                )
            )
        lv = levels.get(label)
        a = {
            "label": label,
            "point": point,
            "geom": geom,
            "xs": xs,
            "delivery": delivery(v),
            "candidate": (is_cpr(v) and not is_aa(label)) if arm_files else True,
            "held_out": label not in overlap,
            "meas": lv[0] if lv else None,
            "lo": lv[1] if lv else None,
            "hi": lv[2] if lv else None,
        }
        if jf is not None:
            f = jf.get(label)
            if isinstance(f, ValueError):
                raise f
            a["floor"], a["floor_label"] = f
        arms.append(a)
    return arms, skipped, notes


def predict_profiled(k, arms, forms=None):
    return evaluate(k, [dict(a, x=a["xs"]) for a in arms], forms)


def profiled_text(res, arms, skipped, consts_path, notes=()):
    judged = any("floor" in a for a in arms)
    L = [
        f"# predict-profiled: constants {consts_path}; forms {', '.join(res)}",
        "# floor: "
        + (
            "the judged campaign's own run-only floor per arm (judged_floor: own _fl, else the same-"
            "geometry floor matching the most delivery-schedule knobs, ties to the CPR floor); every other "
            "constant from the constants file"
            if judged
            else "the constants file's floor per geometry (provisional: the judged level adds the judged "
            "campaign's own _fl floor; above_floor_us is the registered prediction)"
        ),
        f"# held-out arms (no configuration shared with a C0 profiling arm): "
        f"{sum(a.get('held_out', True) for a in arms)} of {len(arms)}",
    ]
    for lab, why in skipped:
        L.append(f"# skipped {lab}: {why}")
    for lab, why in notes:
        L.append(f"# note {lab}: {why}")
    pts = {}
    for a in arms:
        if a["point"] is not None:
            pts.setdefault(a["point"], []).append(a)
    L.append(
        "# selection candidates per point: the CPR deliveries (MERGE_ENABLE=1, not A/A labels): off, column, "
        "span w=<w> (+S2 = span with the drain merge probe); other arms are predicted, never chosen"
    )
    for p, xs in sorted(pts.items()):
        cand = [f"{a['delivery']}={a['label']}" for a in xs if a.get("candidate", True)]
        excl = [a["label"] for a in xs if not a.get("candidate", True)]
        L.append(
            f"#   point [{p}] candidates: {', '.join(cand) or 'none'}"
            + (f"; not candidates (not CPR, or A/A): {', '.join(excl)}" if excl else "")
        )
    for name, r in res.items():
        L.append(f"## form {name}")
        if "error" in r:
            L.append(f"not evaluated: {r['error']}")
            continue
        for lab, why in r["no_floor"].items():
            L.append(f"# no floor {lab}: {why}")
        L.append(
            "label\tabove_floor_us\tfloor_us\tpredicted_us\theld_out\tmeasured_us [lo,hi]\terr"
        )
        for a in arms:
            lab = a["label"]
            p, fv = r["pred"][lab], r["floor"][lab]
            cells = [
                lab,
                f"{r['above'][lab]:.2f}",
                (
                    "n/a"
                    if fv is None
                    else f"{fv:.2f}"
                    + (f" ({a['floor_label']})" if a.get("floor_label") else "")
                ),
                "n/a" if p is None else f"{p:.2f}",
                "yes" if a.get("held_out", True) else "no",
            ]
            if a["meas"] is not None:
                cells += [
                    f"{a['meas']:.2f} [{a['lo']:.2f},{a['hi']:.2f}]",
                    f"{100 * (p - a['meas']) / a['meas']:+.2f}%",
                ]
            L.append("\t".join(cells))
        for tag, key in (
            ("HEADLINE held-out configurations", "held_out"),
            ("all measured arms", "all"),
        ):
            e = r.get(key)
            if key not in r:
                continue
            if e is None:
                L.append(f"{tag}: no measured arm")
                continue
            L.append(
                f"{tag} (n={e['n']}): median |err| {100 * e['median_err']:.2f}%  worst {100 * e['worst_err']:.2f}%  "
                f"(abs median {e['median_abs_us']:.2f} us, worst {e['worst_abs_us']:.2f} us)"
            )
            for t, d in e["drop"].items():
                L.append(
                    f"  {key} drop {t:6s} median |err| {100 * d['median_err']:.2f}%  worst {100 * d['worst_err']:.2f}%"
                )
        for tag, s in (
            ("selection", r["selection"]),
            ("selection held-out", r["selection_held_out"]),
        ):
            for p, v in s["per_point"].items():
                L.append(
                    f"  {tag} point [{p}] pick {v['pick_delivery']} ({v['pick']})  best {v['best_delivery']} "
                    f"({v['best']})  regret {v['regret_us']:.2f} us"
                )
            if s["points"]:
                L.append(
                    f"{tag}: {s['correct']}/{s['points']} points  accuracy {s['accuracy']:.3f}  regret median "
                    f"{s['regret_median_us']:.2f} us  max {s['regret_max_us']:.2f} us"
                )
        if not r["selection"]["points"]:
            for p, xs in sorted(pts.items()):
                c = [a for a in xs if a.get("candidate", True)]
                if len(c) > 1:
                    b = min(c, key=lambda a: (r["above"][a["label"]], a["label"]))
                    L.append(f"  point [{p}] pick {b['delivery']} ({b['label']})")
    return "\n".join(L) + "\n"


def main_profiled(argv):
    import argparse

    ap = argparse.ArgumentParser(prog="model_fit.py predict-profiled")
    ap.add_argument("constants")
    ap.add_argument("counts", nargs="+")
    ap.add_argument("--arms", action="append", default=[])
    ap.add_argument("--levels", action="append", default=[])
    ap.add_argument("--form", action="append")
    ap.add_argument(
        "--overlap",
        action="append",
        default=[],
        help="profile_judge_overlap.txt: arms not held out (they share a configuration with a C0 arm)",
    )
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    k = load_constants(json.load(open(a.constants)))
    arms, skipped, notes = load_arms(
        a.counts, a.arms, read_levels(a.levels), read_overlap(a.overlap)
    )
    res = predict_profiled(k, arms, a.form)
    text = profiled_text(res, arms, skipped, a.constants, notes)
    if a.out:
        open(a.out, "w").write(text)
    print(text, end="")


def _opt(argv, name):
    return argv[argv.index(name) + 1] if name in argv else None


def main(argv):
    if len(argv) >= 1 and argv[0] == "predict-profiled":
        return main_profiled(argv[1:])
    if len(argv) < 2 or argv[0] not in ("fit", "knee", "predict"):
        sys.exit(__doc__)
    cmd, out = argv[0], _opt(argv, "--out")
    if cmd == "fit":
        x5 = {
            k: float(_opt(argv, f"--x5-{k}"))
            for k in ("rtt", "reset")
            if _opt(argv, f"--x5-{k}")
        }
        f = fit(json.load(open(argv[1])), x5 or None)
        text = report_text(f)
        if out:
            base = os.path.splitext(out)[0]
            json.dump(f, open(base + ".json", "w"), indent=1)
            open(base + ".txt", "w").write(text)
        print(text, end="")
    elif cmd == "knee":
        k = knee(json.load(open(argv[1])))
        text = json.dumps(k, indent=1) + "\n"
        if out:
            open(out, "w").write(text)
        print(text, end="")
    else:
        f = json.load(open(argv[1]))
        dirs = [a for a in argv[2:] if a != "--out" and a != out]
        arms = {}
        for d in dirs:
            cfgs = []
            for fn in sorted(os.listdir(d)):
                if fn.endswith(".json"):
                    j = json.load(open(os.path.join(d, fn)))
                    cfgs += j["configs"] if isinstance(j, dict) else j
            arms[os.path.basename(os.path.normpath(d))] = cfgs
        p = predict(f, arms)
        text = "# ranking (ascending)\n" + "".join(
            f"{a}\t{p['per_token_us'][a]:.1f} us/token\n" for a in p["ranking"]
        )
        if out:
            open(out, "w").write(text)
        print(text, end="")


if __name__ == "__main__":
    main(sys.argv[1:])
