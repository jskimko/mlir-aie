#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 revision 4: the profiled model's constants from C0's microbenchmarks, each with a bootstrap CI.

  e1_profile.py <tag> <spec.json> [--out constants.json]

Reads the campaign the way e1_analyze.py does (its reader: $TMPDIR/cp_<tag>.txt, the PASS reps' samples, the
statistic = the median of per-invocation medians over configs 2..NUM), and each PASS rep's log for METRICS. The spec
names the arms (labels of the campaign) behind each constant:
  "rtt":       [a, b]               round trip = paired a - b (PRIM=rtt: [rtt_fl, rtt_nop], _data minus nop)
  "rtt_waves": [[x...], [label...]] reading: per-rep slope against PROBE_WAVES (one drained wave = one round trip)
  "rtt_x3b":   [[x...], [label...]] reading: per-rep slope against critical awaits at fixed bytes (X3b)
  "reset":     label                the empty-image reset = write32's METRICS init_dispatch_us, per rep
  "knee":      {"floor": label, "points": [[label, lane_words] or [label, lane_words, floor, bd_writes], ...]}
                                    X3a PAD sweep: R = paired level - floor, then model_fit.knee (flat + slope *
                                    max(0, lane_words - K)): K = the knee, lane_rate = the slope (us/word). A
                                    4-field point carries its own geometry's floor and is taken net of BD,
                                    R = level - floor - bd*bd_writes (bd profiled first), so points of several ROWS
                                    (MF-1's low-lane ROWS=1 points) share one fit.
  "bd":        {"points": [[label, floor, bd_writes], ...]}
                                    BD cost (matched-words arms, busiest lane equal): per rep, the slope of the
                                    floor-paired level (level - that geometry's _fl) against BD writes
  "issue":     {"points": [[label, floor, cols, bd_writes], ...]}
                                    per-column issue (X4, fixed rows): per rep, the slope against COLS of the
                                    floor-paired level net of BD, level - floor - bd*bd_writes (bd profiled above), so
                                    neither the floor's growth with columns nor the BD writes' growth is counted twice:
                                    predict-profiled adds floor and bd*bd_writes as their own terms. Needs "bd".
  "issue_epoch": {"points": [[label, floor, counts], ...]}
                                    the epoch form's issue per column per epoch, from MF-1's COLS sweep; counts = an
                                    arm_counts.py --json file (its first timed entry) or {"epochs": [[a_e, n_e, w_e],
                                    ...], "bd_writes": b}, a relative path taken against the spec file's directory. Per rep, with rtt,
                                    lane_rate and bd profiled above, each arm's
                                    residual r = level - floor - bd*bd_writes - rtt*sum_e a_e is the epoch form's
                                    sum_e max((n_e - 1)*ie, lane_rate*w_e); ie >= 0 minimizes sum (r - that)^2 exactly:
                                    between the breakpoints lane_rate*w_e/(n_e - 1) every arm is linear in ie, so each
                                    segment is a one-parameter least squares clamped to the segment, and the best segment
                                    wins. Needs "rtt", "knee" and "bd".
  "fixed":     {name: {"value", "ci", "n", "source"}, ...}
                                    constants taken as given (carried from another constants file), placed in the output
                                    before the spec is read; a name the spec also profiles is overwritten by the profiled
                                    value. Used by the held-out re-profiles (e1_model_report.py), where a constant that
                                    the restricted data cannot identify (BD separated from issue) is carried and named.
  "floor":     label, or {geom: label, ..., "<rung>:default": label}   the dispatch floor (_fl), geom
                                    "<rung>:R<ROWS>C<COLS>" (model_fit.geom_key); predict-profiled never takes one
                                    rung's default for another rung
Absent keys are skipped. CIs: paired differences and levels by lat_stats (bootstrap over reps), slopes by a
bootstrap of the per-rep slopes, the knee by model_fit.knee's bootstrap over points. Prints one line per constant
(name, value, [lo, hi], n, source) and with --out writes constants.json, the input of model_fit.py
predict-profiled ({name: {"value", "ci", "n", "source"}}; floor per geometry as {geom: {...}}).
"""

import argparse
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import e1_analyze as ea  # noqa: E402
import model_fit as mf  # noqa: E402

ls = ea.ls
DISPATCH = re.compile(r"init_dispatch_us=(\d+(?:\.\d+)?)")


def _need(d, *labels):
    for l in labels:
        if not d.inv(l):
            raise ValueError(f"no PASS data for label {l}")


def _const(value, ci, n, source):
    return {
        "value": float(value),
        "ci": [float(ci[0]), float(ci[1])],
        "n": int(n),
        "source": source,
    }


def level(d, label):
    _need(d, label)
    v = list(d.inv(label).values())
    lo, hi = ls.boot_ci(v) if len(v) > 1 else (float("nan"),) * 2
    return _const(st.median(v), (lo, hi), len(v), f"level {label}")


def diff(d, a, b):
    _need(d, a, b)
    r = ls.paired(d.inv(a), d.inv(b))
    return _const(r["median_diff"], (r["lo"], r["hi"]), r["n"], f"paired {a} - {b}")


def slope(d, xs, labels, what):
    _need(d, *labels)
    s = list(ea.per_rep_slopes(xs, [d.inv(l) for l in labels]).values())
    lo, hi = ls.boot_ci(s) if len(s) > 1 else (float("nan"),) * 2
    return _const(
        st.median(s),
        (lo, hi),
        len(s),
        f"per-rep slope against {what} over {','.join(labels)}",
    )


def paired_reps(d, label, floor):
    """{rep: level - floor} over the reps both have."""
    _need(d, label, floor)
    a, b = d.inv(label), d.inv(floor)
    return {k: a[k] - b[k] for k in sorted(set(a) & set(b))}


def _reps(series):
    return sorted(set.intersection(*(set(s) for s in series)))


def _per_rep_const(vals, source):
    v = list(vals.values())
    lo, hi = ls.boot_ci(v) if len(v) > 1 else (float("nan"),) * 2
    return _const(st.median(v), (lo, hi), len(v), source)


def bd_cost(d, spec):
    pts = spec["points"]
    ys = [paired_reps(d, lab, fl) for lab, fl, _b in pts]
    xs = [b for _l, _f, b in pts]
    s = {k: ea.slope(xs, [y[k] for y in ys]) for k in _reps(ys)}
    return _per_rep_const(
        s,
        "per-rep slope of (level - floor) against BD writes over "
        + ",".join(p[0] for p in pts),
    )


def issue_cost(d, spec, bd):
    pts = spec["points"]
    ys = [paired_reps(d, lab, fl) for lab, fl, _c, _b in pts]
    xs = [c for _l, _f, c, _b in pts]
    s = {
        k: ea.slope(xs, [y[k] - bd * p[3] for y, p in zip(ys, pts)]) for k in _reps(ys)
    }
    return _per_rep_const(
        s,
        f"per-rep slope of (level - floor - bd*bd_writes), bd={bd:.4g}, against COLS over "
        + ",".join(p[0] for p in pts),
    )


def _counts(c, base="."):
    if isinstance(c, dict):
        return [tuple(e) for e in c["epochs"]], c["bd_writes"]
    with open(os.path.join(base, c)) as f:
        rows, _fell_back = mf.timed_rows(json.load(f))
    x = mf.profile_x(rows[0])
    if x["epochs"] is None:
        raise ValueError(
            f"{c}: no per-epoch counts (regenerate with arm_counts.py --json)"
        )
    return x["epochs"], x["bd_writes"]


def fit_issue_epoch(r, eps, rate):
    """ie >= 0 minimizing sum_i (r_i - sum_e max((n_e - 1)*ie, rate*w_e))^2 (exact, segment by segment)."""
    bps = sorted(
        {rate * w / (n - 1) for ep in eps for _a, n, w in ep if n > 1 and rate * w > 0}
    )
    edges = [0.0] + bps + [float("inf")]
    best = None
    for lo, hi in zip(edges, edges[1:]):
        mid = lo + 1.0 if hi == float("inf") else (lo + hi) / 2
        # on (lo, hi) each epoch is issue-bound or lane-bound as at mid: arm i predicts c_i + s_i*ie
        cs, ss = [], []
        for ep in eps:
            c = s_ = 0.0
            for _a, n, w in ep:
                if (n - 1) * mid >= rate * w:
                    s_ += n - 1
                else:
                    c += rate * w
            cs.append(c), ss.append(s_)
        den = sum(x * x for x in ss)
        ie = sum(x * (y - c) for x, y, c in zip(ss, r, cs)) / den if den else lo
        ie = max(ie, lo)
        if hi != float("inf"):
            ie = min(ie, hi)
        sse = sum(
            (y - sum(max((n - 1) * ie, rate * w) for _a, n, w in ep)) ** 2
            for y, ep in zip(r, eps)
        )
        if best is None or sse < best[0] - 1e-12:
            best = (sse, ie)
    return best[1]


def issue_epoch_cost(d, spec, rtt, rate, bd, base="."):
    pts = spec["points"]
    ys = [paired_reps(d, lab, fl) for lab, fl, _c in pts]
    cnt = [_counts(c, base) for _l, _f, c in pts]
    eps = [e for e, _b in cnt]
    off = [bd * b + rtt * sum(a for a, _n, _w in e) for e, b in cnt]
    s = {
        k: fit_issue_epoch([y[k] - o for y, o in zip(ys, off)], eps, rate)
        for k in _reps(ys)
    }
    return _per_rep_const(
        s,
        f"per-rep least squares of the epoch form's issue over {','.join(p[0] for p in pts)} "
        f"(rtt={rtt:.4g}, lane_rate={rate:.4g}, bd={bd:.4g})",
    )


def reset(d, label):
    _need(d, label)
    vals = []
    for f in d.files[label].values():
        with open(f[: -len(".samples")] + ".log") as fh:
            m = DISPATCH.search(fh.read())
        if m:
            vals.append(float(m.group(1)))
    if not vals:
        raise ValueError(f"{label}: no METRICS init_dispatch_us in its logs")
    lo, hi = ls.boot_ci(vals) if len(vals) > 1 else (float("nan"),) * 2
    return _const(
        st.median(vals), (lo, hi), len(vals), f"METRICS init_dispatch_us of {label}"
    )


def knee(d, spec, bd=None):
    pts = []
    for p in spec["points"]:
        lab, w = p[0], p[1]
        fl, nbd = (p[2], p[3]) if len(p) == 4 else (spec["floor"], None)
        _need(d, lab, fl)
        if nbd is None:
            r = ls.paired(d.inv(lab), d.inv(fl))
        else:
            if bd is None:
                raise ValueError("a knee point net of BD needs the constant bd first")
            r = ls.paired({k: v - bd * nbd for k, v in d.inv(lab).items()}, d.inv(fl))
        pts.append(
            {
                "label": lab,
                "counts": {"lane_words": w},
                "R": r["median_diff"],
                "lo": r["lo"],
                "hi": r["hi"],
            }
        )
    k = mf.knee(pts)
    net = any(len(p) == 4 for p in spec["points"])
    src = (
        f"model_fit.knee over {len(pts)} points (level - "
        + ("its geometry's floor - bd*bd_writes" if net else spec["floor"])
        + ")"
        + (" AT GRID EDGE" if k["at_grid_edge"] else "")
    )
    return (
        _const(k["K"], (k["K_lo"], k["K_hi"]), len(pts), src),
        _const(k["slope"], k["slope_ci"], len(pts), src),
    )


def profile(tag, spec, tmp, base=".", rtt_fallback=None):
    d = ea.Data(tmp, tag, spec.get("num1", []))
    out = {n: dict(c) for n, c in spec.get("fixed", {}).items()}
    if "rtt" in spec:
        out["rtt"] = diff(d, *spec["rtt"])
    for key, what in (("rtt_waves", "PROBE_WAVES"), ("rtt_x3b", "critical awaits")):
        if key in spec:
            out[key] = slope(d, spec[key][0], spec[key][1], what)
    if (
        rtt_fallback
        and "rtt" in out
        and rtt_fallback in out
        and out["rtt"]["ci"][0] <= 0 <= out["rtt"]["ci"][1]
    ):
        # C0's reading rule: the paired X5 round trip is not resolved from 0, so the primitive does not carry the
        # per-await cost, and the model's rtt is the slope reading named by the caller (X3b or PROBE_WAVES)
        out["rtt_x5"] = out["rtt"]
        out["rtt"] = dict(
            out[rtt_fallback],
            source=f"rtt := {rtt_fallback} (X5 paired CI includes 0); "
            + out[rtt_fallback]["source"],
        )
    if "reset" in spec:
        out["reset"] = reset(d, spec["reset"])
    if "bd" in spec:  # before the knee: a knee point net of BD needs it
        out["bd"] = bd_cost(d, spec["bd"])
    if "knee" in spec:
        out["K"], out["lane_rate"] = knee(
            d, spec["knee"], out["bd"]["value"] if "bd" in out else None
        )

    def need(*ks):
        miss = [k for k in ks if k not in out]
        if miss:
            raise ValueError(f"the spec needs {miss} before this constant")
        return [out[k]["value"] for k in ks]

    if "issue" in spec:
        out["issue"] = issue_cost(d, spec["issue"], *need("bd"))
    if "issue_epoch" in spec:
        out["issue_epoch"] = issue_epoch_cost(
            d, spec["issue_epoch"], *need("rtt", "lane_rate", "bd"), base=base
        )
    if "floor" in spec:
        f = spec["floor"]
        out["floor"] = (
            level(d, f)
            if isinstance(f, str)
            else {g: level(d, l) for g, l in f.items()}
        )
    return out


def text(k):
    L = []

    def one(name, c):
        L.append(
            f"{name:16s} {c['value']:10.4g} [{c['ci'][0]:.4g}, {c['ci'][1]:.4g}]  n={c['n']}  {c['source']}"
        )

    for n, c in k.items():
        if "value" in c:
            one(n, c)
        else:
            for g, cc in c.items():
                one(f"{n}[{g}]", cc)
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("tag")
    ap.add_argument("spec")
    ap.add_argument("--out")
    ap.add_argument(
        "--rtt-fallback",
        choices=["rtt_x3b", "rtt_waves"],
        help="when the paired X5 round trip's CI includes 0, use this slope reading as rtt (the X5 value stays as rtt_x5)",
    )
    a = ap.parse_args()
    tmp = os.environ.get("TMPDIR", "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
    k = profile(
        a.tag,
        json.load(open(a.spec)),
        tmp,
        os.path.dirname(os.path.abspath(a.spec)),
        rtt_fallback=a.rtt_fallback,
    )
    print(text(k), end="")
    if a.out:
        json.dump(k, open(a.out, "w"), indent=1)
