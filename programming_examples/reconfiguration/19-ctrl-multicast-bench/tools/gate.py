#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""The A0 gate (cost model spec, "Gate (pre-registered)", under "A0: scout"):
one interval, one threshold (2%), three outcomes that partition it, plus four
for when the interval cannot be computed or trusted. This file IS the
pre-registration -- its rules are committed before any gate data exists, so
Task 10's numbers are read against this code, not the other way round; the
threshold is frozen in this module and the input is validated, not trusted,
so no producer can steer the gate by shaping its JSON.
    python3 gate.py <in.json>      prints "<outcome>" or "<outcome> lo=.. hi=.."
"""

import json
import sys

THRESHOLD = 0.02
COMPARATORS = ("ps_off", "blockwrites")


def _validate(d):
    """Raises ValueError on a malformed or steering input: a `threshold`
    that disagrees with the frozen THRESHOLD, a leftover `unfolded` field
    (dropped from the input -- pays_conditional now reads the proxied set,
    not a producer-supplied list), or a comparator outside COMPARATORS."""
    if "threshold" in d and d["threshold"] != THRESHOLD:
        raise ValueError(f"threshold is frozen at {THRESHOLD}, got {d['threshold']!r}")
    if "unfolded" in d:
        raise ValueError("unfolded is not part of the gate's input; drop it")
    if d["comparator"] not in COMPARATORS:
        raise ValueError(
            f"comparator must be one of {COMPARATORS}, got {d['comparator']!r}"
        )


def _interval(d):
    """(lo, hi), the fraction bounds. Numerator: sum over classes of count x
    saving (low end for lo, high end for hi; a proxied class's saving_bracket
    stands in for its saving, per the mapping bracket). Denominator: the
    comparator's token, minus -- only under ps_off -- count x partA (the
    least-subtracted low-end partA for lo, the most-subtracted high-end
    partA for hi; blockwrites subtracts nothing). Both denominators must be
    positive -- a non-positive one means the input over-subtracts partA past
    the token it is subtracted from, which cannot be a real measurement."""
    classes = d["classes"].values()
    ps_off = d["comparator"] == "ps_off"

    def saving(c, i):
        return c["saving_bracket"][i] if c["proxied"] else c["saving"][i]

    num_lo = sum(c["count"] * saving(c, 0) for c in classes)
    num_hi = sum(c["count"] * saving(c, 1) for c in classes)
    part_lo = sum(c["count"] * c["partA"][0] for c in classes) if ps_off else 0
    part_hi = sum(c["count"] * c["partA"][1] for c in classes) if ps_off else 0
    token_lo, token_hi = d["token_median_us"]
    denom_lo = token_hi - part_lo
    denom_hi = token_lo - part_hi
    if denom_lo <= 0 or denom_hi <= 0:
        raise ValueError(f"non-positive denominator: lo={denom_lo}, hi={denom_hi}")
    return num_lo / denom_lo, num_hi / denom_hi


def decide(d):
    """(outcome, lo, hi, designs) for one gate input `d` (the "Consumes"
    shape in task-9-brief.md's Interfaces). `_validate` runs first and can
    raise ValueError. Checks then run in a fixed order: median_control_ok,
    all_classes_present, admissible (primary vs proxied), proxied-class
    representativeness, then the interval. `designs` is the sorted tuple of
    proxied class names (empty when the arm is primary). lo and hi are None
    for every outcome but pays, pays_conditional, does_not_pay and straddle.
    pays_conditional is pays with a non-empty `designs`: the spec's "pays on
    decode, conditional on closing the fold gap for <named designs>"."""
    _validate(d)
    designs = tuple(sorted(name for name, c in d["classes"].items() if c["proxied"]))

    if not d["median_control_ok"]:
        return "median_instrument_failed", None, None, designs
    if not d["all_classes_present"]:
        return "class_missing", None, None, designs
    if not d["admissible"]:
        if designs:
            return "not_deliverable_for_union", None, None, designs
        return "no_admissible_arm", None, None, designs
    if designs:
        if d["payload_band_ok"] is None or d["share_28ms_check"] is None:
            raise ValueError(
                "payload_band_ok/share_28ms_check must be set when a class is proxied"
            )
        if not d["payload_band_ok"] or not d["share_28ms_check"]:
            return "proxies_misrepresent", None, None, designs

    lo, hi = _interval(d)
    if lo > THRESHOLD:
        outcome = "pays_conditional" if designs else "pays"
    elif hi < THRESHOLD:
        outcome = "does_not_pay"
    else:
        outcome = "straddle"
    return outcome, lo, hi, designs


def main():
    (path,) = sys.argv[1:]
    d = json.load(open(path))
    outcome, lo, hi, designs = decide(d)
    line = outcome if lo is None else f"{outcome} lo={lo:.4f} hi={hi:.4f}"
    if designs:
        line += f" designs={','.join(designs)}"
    print(line)


if __name__ == "__main__":
    main()
