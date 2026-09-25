#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""The A0 gate (cost model spec, "Gate (pre-registered)", under "A0: scout"):
one interval, one threshold (2%), three outcomes that partition it, plus four
for when the interval cannot be computed or trusted. This file IS the
pre-registration -- its rules are committed before any gate data exists, so
Task 10's numbers are read against this code, not the other way round.
    python3 gate.py <in.json>      prints "<outcome>" or "<outcome> lo=.. hi=.."
"""

import json
import sys

THRESHOLD = 0.02


def _interval(d):
    """(lo, hi), the fraction bounds. Numerator: sum over classes of count x
    saving (low end for lo, high end for hi; a proxied class's saving_bracket
    stands in for its saving, per the mapping bracket). Denominator: the
    comparator's token, minus -- only under ps_off -- count x partA (the
    least-subtracted low-end partA for lo, the most-subtracted high-end
    partA for hi; blockwrites subtracts nothing)."""
    classes = d["classes"].values()
    ps_off = d["comparator"] == "ps_off"

    def saving(c, i):
        return c["saving_bracket"][i] if c["proxied"] else c["saving"][i]

    num_lo = sum(c["count"] * saving(c, 0) for c in classes)
    num_hi = sum(c["count"] * saving(c, 1) for c in classes)
    part_lo = sum(c["count"] * c["partA"][0] for c in classes) if ps_off else 0
    part_hi = sum(c["count"] * c["partA"][1] for c in classes) if ps_off else 0
    token_lo, token_hi = d["token_median_us"]
    lo = num_lo / (token_hi - part_lo)
    hi = num_hi / (token_lo - part_hi)
    return lo, hi


def decide(d):
    """(outcome, lo, hi) for one gate input `d` (the "Consumes" shape in
    task-9-brief.md's Interfaces). Checks run in a fixed order:
    median_control_ok, all_classes_present, admissible (primary vs proxied),
    proxied-class representativeness, then the interval. lo and hi are None
    for every outcome but pays, pays_conditional, does_not_pay and straddle."""
    if not d["median_control_ok"]:
        return "median_instrument_failed", None, None
    if not d["all_classes_present"]:
        return "class_missing", None, None
    proxied = [c for c in d["classes"].values() if c["proxied"]]
    if not d["admissible"]:
        if proxied:
            return "not_deliverable_for_union", None, None
        return "no_admissible_arm", None, None
    if proxied and (not d["payload_band_ok"] or not d["share_28ms_check"]):
        return "proxies_misrepresent", None, None

    lo, hi = _interval(d)
    threshold = d.get("threshold", THRESHOLD)
    if lo > threshold:
        outcome = "pays_conditional" if d.get("unfolded") else "pays"
    elif hi < threshold:
        outcome = "does_not_pay"
    else:
        outcome = "straddle"
    return outcome, lo, hi


def main():
    (path,) = sys.argv[1:]
    d = json.load(open(path))
    outcome, lo, hi = decide(d)
    print(outcome if lo is None else f"{outcome} lo={lo:.4f} hi={hi:.4f}")


if __name__ == "__main__":
    main()
