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
points.json: [{"label","counts":{...},"R":us,"lo":us,"hi":us}]. A llama counts dir is one arm (name = basename);
each *.json in it is a list of per-config count dicts (or {"configs": [...]}), predicted per token and summed.
"""
import itertools
import json
import os
import sys

import numpy as np

COUNTS = ["awaits_crit", "epochs", "transfers", "total_words", "lane_words", "resets", "bd_writes"]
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
    return np.array([[float(c.get(t, 0)) for t in COUNTS] for c in cs], dtype=float).reshape(len(cs), len(COUNTS))


LANE = COUNTS.index("lane_words")


def design(cs, terms, K):
    C = mat(cs)
    return np.column_stack([np.maximum(0.0, C[:, LANE] - K) if t == "lane_hinge" else C[:, COUNTS.index(t)]
                            for t in terms]).reshape(len(C), len(terms))


def design_stack(C, terms):
    """(len(KGRID), n, p) designs over the K grid."""
    kg = np.array(KGRID, dtype=float)[:, None]
    cols = [np.maximum(0.0, C[None, :, LANE] - kg) if t == "lane_hinge"
            else np.broadcast_to(C[None, :, COUNTS.index(t)], (len(KGRID), len(C))) for t in terms]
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
    Fast path: batched unconstrained solve over the K grid; K whose solution has a negative beta use nnls."""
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
        out[i] = (design(C[i:i + 1], terms, k) @ b)[0]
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
        "loo_abs_err_us": {p["label"]: {"abs_err": float(a), "ci_half_width": float(h), "exceeds_ci": bool(a > h)}
                           for p, a, h in zip(points, aerr, half)},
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
            out[f"beta_{term}_over_x5_{key}"] = {"ratio": res["beta"][term] / x5[key], "ci": ci(ratios)}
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
    return {"K": K, "K_lo": kc[0], "K_hi": kc[1], "at_grid_edge": K in (KGRID[0], KGRID[-1]), "slope": float(b[1]), "slope_ci": ci(ss),
            "flat": float(b[0]), "flat_ci": ci(fl), "n_points": n}


def predict(f, arms):
    terms, K = f["terms"], f["K"] or 0
    need = ["lane_words" if t == "lane_hinge" else t for t in terms]
    for a, cfgs in arms.items():
        for i, c in enumerate(cfgs):
            miss = [k for k in need if k not in c]
            if miss:
                raise ValueError(f"arm {a} config {i} lacks fitted term count(s) {miss}")
    beta = np.array([f["beta"][t] for t in terms])
    per = {a: float((design(cfgs, terms, K) @ beta).sum()) for a, cfgs in arms.items()}
    return {"per_token_us": per, "ranking": sorted(per, key=lambda a: (per[a], a))}


def report_text(f):
    L = [f"terms: {', '.join(f['terms'])}   K={f['K']} CI {f['K_ci']}   n={f['n_points']}"]
    for t in f["terms"]:
        L.append(f"  beta[{t}] = {f['beta'][t]:.5g}  CI [{f['beta_ci'][t][0]:.5g}, {f['beta_ci'][t][1]:.5g}]"
                 f"  necessary={f['term_necessity'][t]}")
    L.append(f"at_grid_edge: {f['at_grid_edge']}")
    L.append(f"LOO relative error: median {100 * f['loo_median_err']:.2f}%  worst {100 * f['loo_worst_err']:.2f}%")
    L.append(f"LOO absolute error: median {f['loo_abs_median_us']:.2f} us  worst {f['loo_abs_worst_us']:.2f} us")
    L.append(f"kendall_tau (LOO predictions) {f['kendall_tau_loo']:.3f}   (in-sample) {f['kendall_tau_insample']:.3f}")
    L.append("per point |LOO err| vs CI half-width (us):")
    for lab, e in f["loo_abs_err_us"].items():
        L.append(f"  {lab}\t{e['abs_err']:.2f}\t{e['ci_half_width']:.2f}\t{'EXCEEDS' if e['exceeds_ci'] else 'ok'}")
    L.append(f"every term changes a prediction: {f['every_term_changes_a_prediction']}")
    for k, v in f.get("x5", {}).items():
        L.append(f"  {k} = {v['ratio']:.3f} CI [{v['ci'][0]:.3f}, {v['ci'][1]:.3f}]")
    return "\n".join(L) + "\n"


def _opt(argv, name):
    return argv[argv.index(name) + 1] if name in argv else None


def main(argv):
    if len(argv) < 2 or argv[0] not in ("fit", "knee", "predict"):
        sys.exit(__doc__)
    cmd, out = argv[0], _opt(argv, "--out")
    if cmd == "fit":
        x5 = {k: float(_opt(argv, f"--x5-{k}")) for k in ("rtt", "reset") if _opt(argv, f"--x5-{k}")}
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
        text = "# ranking (ascending)\n" + "".join(f"{a}\t{p['per_token_us'][a]:.1f} us/token\n" for a in p["ranking"])
        if out:
            open(out, "w").write(text)
        print(text, end="")


if __name__ == "__main__":
    main(sys.argv[1:])
