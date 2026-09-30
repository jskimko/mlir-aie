#!/usr/bin/env python3
"""Step 0b candidate table (author criterion: the simplest form that selects correctly with acceptable error): every
candidate form on C0's measured arms (in-sample: the constants were profiled on them), with median/worst error, the
full term-drop, and the picks each makes on C6's points (selection accuracy needs measured deliveries, which C0 has
none of).  usage: e1_form_candidates.py [tmpdir-with-constants-variants]  (constants: c0_constants.json in this dir,
c0_constants_x3b.json = e1_profile.py --rtt-fallback rtt_x3b in the tmpdir)."""

import json, os, sys, collections
import numpy as np

E = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, E)
import model_fit as mf

TMP = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TMPDIR", ".")
# per-COLS knee and slope, MF-1 (model_fit.knee per COLS on level - own floor - bd*bd_writes vs busiest-lane words)
KC = {1: 3700, 2: 8100, 4: 5900, 8: 2100}
RC = {1: 0.001070, 2: 0.001050, 4: 0.001039, 8: 0.000823}


def lane_c(k, x):
    rc = k.get("lane_rate_c")
    if not isinstance(rc, dict):
        return 0.0  # term dropped
    c = x["cols"]
    return rc[c] * max(0.0, x["lane_words"] - k["K_c"][c])


def additive_kc(k, x):
    """additive, the knee and lane rate per COLS (MF-1 per geometry)."""
    return (
        k["floor"]
        + k["rtt"] * x["awaits_crit"]
        + lane_c(k, x)
        + k["issue"] * x["cols"]
        + k["bd"] * x["bd_writes"]
    )


def epoch_kc(k, x):
    """epoch_issue's issue and awaits, the lane term additive above the per-COLS knee (no max())."""
    iss = k["issue_epoch"]
    t = sum(a * k["rtt"] + (n - 1) * iss for a, n, w in x["epochs"])
    return k["floor"] + k["bd"] * x["bd_writes"] + t + lane_c(k, x)


def epoch_hinge(K):
    def f(k, x):
        iss = k["issue_epoch"]
        t = sum(a * k["rtt"] + (n - 1) * iss for a, n, w in x["epochs"])
        return (
            k["floor"]
            + k["bd"] * x["bd_writes"]
            + t
            + k["lane_rate"] * max(0.0, x["lane_words"] - K)
        )

    return f


mf.TERMS["lane"] = ["lane_rate", "lane_rate_c"]
C0 = json.load(open(f"{E}/c0_constants.json"))
X3 = json.load(open(f"{TMP}/e1/c0_constants_x3b.json"))
FREE = dict(
    C0,
    rtt={"value": 5.3281},
    issue={"value": 0.4522},
    lane_rate={"value": 0.001},
    K={"value": 5400},
)


def kc(c):
    d = dict(mf.load_constants(c))
    d["K_c"], d["lane_rate_c"] = KC, RC
    return d


ROWS = [  # name, form, constants
    ("additive, as profiled (rtt = X5)", mf.form_additive, mf.load_constants(C0)),
    ("additive, rtt := X3b", mf.form_additive, mf.load_constants(X3)),
    ("additive, free NNLS constants", mf.form_additive, mf.load_constants(FREE)),
    ("additive, K and rate per COLS, rtt = X5", additive_kc, kc(C0)),
    ("additive, K and rate per COLS, rtt := X3b", additive_kc, kc(X3)),
    ("epoch_issue, rtt := X3b", mf.form_epoch_issue, mf.load_constants(X3)),
    ("epoch_issue (max form), as profiled", mf.form_epoch_issue, mf.load_constants(C0)),
    ("epoch + hinge, K 2100", epoch_hinge(2100), mf.load_constants(C0)),
    ("epoch + hinge, K 5400", epoch_hinge(5400), mf.load_constants(C0)),
    ("epoch + hinge, K and rate per COLS", epoch_kc, kc(C0)),
]


def picks(form, k):
    arms, _, _ = mf.load_arms([f"{E}/counts"], [f"{E}/c6_arms.txt"], {}, ())
    ab = {
        a["label"]: float(
            np.median(
                [form(mf.consts_for(dict(k, floor=0.0), a["geom"]), x) for x in a["xs"]]
            )
        )
        for a in arms
    }
    s = mf.selection([dict(a, meas=1.0) for a in arms], ab)
    return collections.Counter(v["pick_delivery"] for v in s["per_point"].values())


def main():
    levels = mf.read_levels([f"{E}/e1c0_result.txt"])
    arms, _, _ = mf.load_arms([f"{E}/counts"], [f"{E}/c0_arms.txt"], levels, ())
    print(
        "| candidate | median | worst | drop rtt (med/worst) | drop lane | drop issue | drop bd | C6 picks |"
    )
    print("|---|---|---|---|---|---|---|---|")
    for name, form, k in ROWS:
        mf.FORMS = {"x": form}
        r = mf.evaluate(k, [dict(a, x=a["xs"]) for a in arms], ["x"])["x"]
        if "error" in r:
            print(f"| {name} | error: {r['error']} |")
            continue
        a = r["all"]
        dr = " | ".join(
            f"{a['drop'][t]['median_err']*100:.1f}/{a['drop'][t]['worst_err']*100:.1f}"
            for t in ("rtt", "lane", "issue", "bd")
        )
        try:
            pk = ", ".join(f"{d} x{n}" for d, n in sorted(picks(form, k).items()))
        except Exception as e:  # noqa: BLE001
            pk = f"n/a ({e})"
        print(
            f"| {name} | {a['median_err']*100:.2f}% | {a['worst_err']*100:.1f}% | {dr} | {pk} |"
        )


if __name__ == "__main__":
    main()
