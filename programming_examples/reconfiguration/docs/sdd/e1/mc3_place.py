#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""MC-3 (P0-8, offline): place real configurations on MC-1's regime map.

  mc3_place.py --knee KNEE.json [--fit FIT.json] [--bd-us 0.22]
               --pair NAME OFF.json COLUMN.json [--pair ...]
               [--measured NAME=MED,LO,HI] [--out F]

KNEE.json is `model_fit.py knee`'s output on MC-1 (K, K_lo, K_hi, slope in us per busiest-lane word above K). FIT.json
(optional) is `model_fit.py fit`'s output: when it has lane_hinge and bd_writes terms, their betas (and its K) price
the saving instead of the knee's slope and --bd-us. Each --pair names one workload (e.g. llama, mm_c8) with the
`arm_counts.py --json` of its `CTRL_MCAST=off` build and of its `column` build; their runtime entries are matched by
label, one entry = one configuration dispatch (a llama token's 322, a matmul's one), and a workload's total is the sum
over its entries (per token for llama). Per entry: busiest-lane words (max_lane_words) and bd_writes, off and column.

Prints, per workload:
  - a histogram of its entries' busiest lane against the knee, per mode: below K_lo | in the CI band | above K_hi;
  - how many entries, and how many lane words (sum of max(0, lane - K)), lie above K under each mode;
  - the BD writes column multicast removes;
  - the predicted saving (column - off, us): lane price x (hinge words off - hinge words column) + BD price x BD
    writes removed, negative = column is faster; beside it the measured saving when --measured gives one;
  - the case: "below the knee" (no entry above K_hi under off), or "above the knee" with the measured saving smaller
    in size than a third of the predicted one ("small saving: the overlap hypothesis gains"), or "above the knee,
    saving as predicted".
"""

import argparse
import json
import sys

BD_US = 0.22


def entries(path):
    """{label: (lane words, bd writes)} of the runtime entries of an arm_counts --json file."""
    j = json.load(open(path))
    out = {}
    for r in j["rows"]:
        if r.get("kind") != "entry":
            continue
        lane = r.get("max_lane_words")
        if not isinstance(lane, (int, float)):
            continue  # an entry with no control payload (a data-only part, main:nop): not a configuration
        out[r["entry"]] = (lane, r["bd_writes"])
    return out


def prices(knee, fit, bd_us):
    if (
        fit
        and "lane_hinge" in fit.get("terms", [])
        and "bd_writes" in fit.get("terms", [])
    ):
        return fit["K"], fit["beta"]["lane_hinge"], fit["beta"]["bd_writes"], "fit"
    return knee["K"], knee["slope"], bd_us, "knee"


def place(name, off, col, knee, fit, bd_us, measured=None):
    if set(off) != set(col):
        raise SystemExit(
            f"{name}: off and column entries differ: {sorted(set(off) ^ set(col))}"
        )
    K, lane_us, bd_price, src = prices(knee, fit, bd_us)
    lo, hi = knee["K_lo"], knee["K_hi"]
    L = [
        f"## {name}: {len(off)} configurations; knee K={knee['K']} CI [{lo}, {hi}] words; priced by {src} "
        f"(K={K}, {lane_us * 1000:.3f} us per 1000 words, {bd_price:.3f} us per BD write)"
    ]
    res = {}
    for mode, d in (("off", off), ("column", col)):
        lanes = [v[0] for v in d.values()]
        below = sum(w < lo for w in lanes)
        band = sum(lo <= w <= hi for w in lanes)
        above = sum(w > hi for w in lanes)
        over_k = sum(w > K for w in lanes)
        hinge = sum(max(0, w - K) for w in lanes)
        res[mode] = dict(
            above_hi=above, over_k=over_k, hinge=hinge, bd=sum(v[1] for v in d.values())
        )
        L.append(
            f"{mode:7s} histogram: below K_lo {below} | CI band {band} | above K_hi {above};  "
            f"above K: {over_k} configurations, {hinge} words above K (sum), busiest lane max {max(lanes)}"
        )
    bd_removed = res["off"]["bd"] - res["column"]["bd"]
    pred = -(
        lane_us * (res["off"]["hinge"] - res["column"]["hinge"]) + bd_price * bd_removed
    )
    L.append(
        f"BD writes removed by column: {bd_removed};  hinge words removed: "
        f"{res['off']['hinge'] - res['column']['hinge']}"
    )
    L.append(f"predicted saving (column - off): {pred:+.1f} us")
    if measured:
        m, mlo, mhi = measured
        L.append(f"measured saving: {m:+.1f} us [{mlo:+.1f}, {mhi:+.1f}]")
    if res["off"]["above_hi"] == 0:
        case = "below the knee: no configuration lies above K_hi under off"
    elif measured and abs(measured[0]) < abs(pred) / 3:
        case = "above the knee with a small saving: the overlap hypothesis gains"
    else:
        case = (
            "above the knee, saving as predicted"
            if measured
            else "above the knee (no measured saving given)"
        )
    L.append(f"case: {case}")
    return "\n".join(L) + "\n", pred, case


def main(argv):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--knee", required=True)
    ap.add_argument("--fit")
    ap.add_argument("--bd-us", type=float, default=BD_US)
    ap.add_argument(
        "--pair",
        nargs=3,
        action="append",
        required=True,
        metavar=("NAME", "OFF", "COLUMN"),
    )
    ap.add_argument("--measured", action="append", default=[])
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    knee = json.load(open(a.knee))
    fit = json.load(open(a.fit)) if a.fit else None
    meas = {}
    for m in a.measured:
        n, v = m.split("=", 1)
        meas[n] = tuple(float(x) for x in v.split(","))
    text = ""
    for name, off, col in a.pair:
        t, _p, _c = place(
            name, entries(off), entries(col), knee, fit, a.bd_us, meas.get(name)
        )
        text += t
    print(text, end="")
    if a.out:
        open(a.out, "w").write(text)


if __name__ == "__main__":
    main(sys.argv[1:])
