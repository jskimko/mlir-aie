#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""X7 model: floor-subtracted reconfiguration time per configuration against arm_counts --model6 counts.

  R = sum_j beta_j x_j   (no intercept, beta_j >= 0)
terms: awaits_crit epochs transfers total_words lane_words resets bd_writes, plus lane_hinge = max(0, lane_words-K)
(K grid-searched 0..12000 step 100, counts as one term). Selection: over every subset of <= 5 terms, the smallest
leave-one-out median relative error; a tie goes to fewer terms. During selection K is taken from the full-data
SSE per subset (LOO with K re-searched is reported for the winner). Bootstrap = resampling points (seed fixed).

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


def column(counts, term, K):
    if term == "lane_hinge":
        return max(0.0, counts.get("lane_words", 0) - K)
    return float(counts.get(term, 0))


def design(cs, terms, K):
    return np.array([[column(c, t, K) for t in terms] for c in cs], dtype=float).reshape(len(cs), len(terms))


def nnls(X, y):
    """Active-set NNLS: lstsq, drop the most negative beta, refit until all >= 0."""
    act = list(range(X.shape[1]))
    while act:
        b, *_ = np.linalg.lstsq(X[:, act], y, rcond=None)
        if b.min() >= 0:
            out = np.zeros(X.shape[1])
            out[act] = b
            return out
        act.pop(int(np.argmin(b)))
    return np.zeros(X.shape[1])


def fit_terms(cs, y, terms):
    """Best (K, beta) for a subset on (cs, y); K only matters with lane_hinge (first-best K on ties)."""
    best = None
    for K in KGRID if "lane_hinge" in terms else [0]:
        X = design(cs, terms, K)
        b = nnls(X, y)
        sse = float(np.sum((X @ b - y) ** 2))
        if best is None or sse < best[0] - 1e-12:
            best = (sse, K, b)
    return best[1], best[2]


def relerr(pred, y):
    return np.abs(pred - y) / np.maximum(np.abs(y), 1e-9)


def loo_pred(cs, y, terms, K=None):
    """LOO predictions; K fixed if given, else re-searched inside every fold."""
    n = len(y)
    out = np.zeros(n)
    for i in range(n):
        keep = [j for j in range(n) if j != i]
        sub = [cs[j] for j in keep]
        if K is None:
            k, b = fit_terms(sub, y[keep], terms)
        else:
            k, b = K, nnls(design(sub, terms, K), y[keep])
        out[i] = (design([cs[i]], terms, k) @ b)[0]
    return out


def select(cs, y, avail):
    best = None
    for size in range(1, MAXTERMS + 1):
        for terms in itertools.combinations(avail, size):
            terms = list(terms)
            K, _ = fit_terms(cs, y, terms)
            err = float(np.median(relerr(loo_pred(cs, y, terms, K), y)))
            if best is None or err < best[0] - TIE:
                best = (err, terms)
    return best[1]


def ci(vals):
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def fit(points, x5=None):
    cs = [p["counts"] for p in points]
    y = np.array([p["R"] for p in points], dtype=float)
    avail = [t for t in COUNTS if any(c.get(t, 0) for c in cs)]
    if any(c.get("lane_words", 0) for c in cs):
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
        k, bb = fit_terms([cs[i] for i in idx], y[idx], terms)
        boots.append(bb)
        ks.append(k)
    boots = np.array(boots)
    beta = {t: float(b[i]) for i, t in enumerate(terms)}
    beta_ci = {t: ci(boots[:, i]) for i, t in enumerate(terms)}
    # term necessity: dropping a term changes some LOO prediction by more than that point's CI half-width
    half = np.array([(p["hi"] - p["lo"]) / 2 for p in points])
    necessity = {}
    for t in terms:
        rest = [u for u in terms if u != t]
        if not rest:
            necessity[t] = True
            continue
        alt = loo_pred(cs, y, rest, K if "lane_hinge" in rest else None)
        necessity[t] = bool(np.any(np.abs(alt - loo) > half))
    res = {
        "terms": terms,
        "K": K if "lane_hinge" in terms else None,
        "K_ci": ci(ks) if "lane_hinge" in terms else None,
        "beta": beta,
        "beta_ci": beta_ci,
        "loo_median_err": float(np.median(err)),
        "loo_worst_err": float(np.max(err)),
        "loo_err": {p["label"]: float(e) for p, e in zip(points, err)},
        "kendall_tau": float(kendall_tau(list(pred), list(y))),
        "term_necessity": necessity,
        "every_term_changes_a_prediction": all(necessity.values()),
        "n_points": n,
    }
    if x5:
        res["x5"] = x5_check(res, boots, terms, x5)
    return res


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
    return {"K": K, "K_lo": min(kc[0], K), "K_hi": max(kc[1], K), "slope": float(b[1]), "slope_ci": ci(ss),
            "flat": float(b[0]), "flat_ci": ci(fl), "n_points": n}


def predict(f, arms):
    terms, K = f["terms"], f["K"] or 0
    beta = np.array([f["beta"][t] for t in terms])
    per = {a: float((design(cfgs, terms, K) @ beta).sum()) for a, cfgs in arms.items()}
    return {"per_token_us": per, "ranking": sorted(per, key=lambda a: (per[a], a))}


def report_text(f):
    L = [f"terms: {', '.join(f['terms'])}   K={f['K']} CI {f['K_ci']}   n={f['n_points']}"]
    for t in f["terms"]:
        L.append(f"  beta[{t}] = {f['beta'][t]:.5g}  CI [{f['beta_ci'][t][0]:.5g}, {f['beta_ci'][t][1]:.5g}]"
                 f"  necessary={f['term_necessity'][t]}")
    L.append(f"LOO median {100 * f['loo_median_err']:.2f}%  worst {100 * f['loo_worst_err']:.2f}%  "
             f"kendall_tau {f['kendall_tau']:.3f}")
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
            json.dump(f, open(out if out.endswith(".json") else out + ".json", "w"), indent=1)
            open(out if not out.endswith(".json") else out[:-5] + ".txt", "w").write(text)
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
