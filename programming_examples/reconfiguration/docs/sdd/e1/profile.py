#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 revision 4: the profiled model's constants from C0's microbenchmarks, each with a bootstrap CI.

  profile.py <tag> <spec.json> [--out constants.json]

Reads the campaign the way e1_analyze.py does (its reader: $TMPDIR/cp_<tag>.txt, the PASS reps' samples, the
statistic = the median of per-invocation medians over configs 2..NUM), and each PASS rep's log for METRICS. The spec
names the arms (labels of the campaign) behind each constant:
  "rtt":       [a, b]               round trip = paired a - b (PRIM=rtt: [rtt_fl, rtt_nop], _data minus nop)
  "rtt_waves": [[x...], [label...]] reading: per-rep slope against PROBE_WAVES (one drained wave = one round trip)
  "rtt_x3b":   [[x...], [label...]] reading: per-rep slope against critical awaits at fixed bytes (X3b)
  "reset":     label                the empty-image reset = write32's METRICS init_dispatch_us, per rep
  "knee":      {"floor": label, "points": [[label, lane_words], ...]}
                                    X3a PAD sweep: R = paired level - floor, then model_fit.knee (flat + slope *
                                    max(0, lane_words - K)): K = the knee, lane_rate = the slope (us/word)
  "issue":     [[cols...], [label...]]       per-column issue = per-rep slope against COLS (X4)
  "bd":        [[bd_writes...], [label...]]  BD cost = per-rep slope against BD writes (matched-words arms)
  "floor":     label, or {geom: label, ..., "default": label}   the dispatch floor (_fl), geom "<rung>:R<ROWS>C<COLS>"
Absent keys are skipped. CIs: paired differences and levels by lat_stats (bootstrap over reps), slopes by a
bootstrap of the per-rep slopes, the knee by model_fit.knee's bootstrap over points. Prints one line per constant
(name, value, [lo, hi], n, source) and with --out writes constants.json, the input of model_fit.py
predict-profiled ({name: {"value", "ci", "n", "source"}}; floor per geometry as {geom: {...}})."""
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
    return {"value": float(value), "ci": [float(ci[0]), float(ci[1])], "n": int(n), "source": source}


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
    return _const(st.median(s), (lo, hi), len(s), f"per-rep slope against {what} over {','.join(labels)}")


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
    return _const(st.median(vals), (lo, hi), len(vals), f"METRICS init_dispatch_us of {label}")


def knee(d, spec):
    fl = spec["floor"]
    pts = []
    for lab, w in spec["points"]:
        _need(d, lab, fl)
        r = ls.paired(d.inv(lab), d.inv(fl))
        pts.append({"label": lab, "counts": {"lane_words": w}, "R": r["median_diff"], "lo": r["lo"], "hi": r["hi"]})
    k = mf.knee(pts)
    src = f"model_fit.knee over {len(pts)} points (level - {fl})" + (" AT GRID EDGE" if k["at_grid_edge"] else "")
    return (_const(k["K"], (k["K_lo"], k["K_hi"]), len(pts), src),
            _const(k["slope"], k["slope_ci"], len(pts), src))


def profile(tag, spec, tmp):
    d = ea.Data(tmp, tag, spec.get("num1", []))
    out = {}
    if "rtt" in spec:
        out["rtt"] = diff(d, *spec["rtt"])
    for key, what in (("rtt_waves", "PROBE_WAVES"), ("rtt_x3b", "critical awaits"), ("issue", "COLS"),
                      ("bd", "BD writes")):
        if key in spec:
            out[key] = slope(d, spec[key][0], spec[key][1], what)
    if "reset" in spec:
        out["reset"] = reset(d, spec["reset"])
    if "knee" in spec:
        out["K"], out["lane_rate"] = knee(d, spec["knee"])
    if "floor" in spec:
        f = spec["floor"]
        out["floor"] = level(d, f) if isinstance(f, str) else {g: level(d, l) for g, l in f.items()}
    return out


def text(k):
    L = []

    def one(name, c):
        L.append(f"{name:16s} {c['value']:10.4g} [{c['ci'][0]:.4g}, {c['ci'][1]:.4g}]  n={c['n']}  {c['source']}")

    for n, c in k.items():
        if "value" in c:
            one(n, c)
        else:
            for g, cc in c.items():
                one(f"{n}[{g}]", cc)
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tag")
    ap.add_argument("spec")
    ap.add_argument("--out")
    a = ap.parse_args()
    tmp = os.environ.get("TMPDIR", "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
    k = profile(a.tag, json.load(open(a.spec)), tmp)
    print(text(k), end="")
    if a.out:
        json.dump(k, open(a.out, "w"), indent=1)
