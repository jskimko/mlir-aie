#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 Task 12 stage C3: the cost model's report, prediction error and pick accuracy (offline, committed data only).

  e1_model_report.py report  [--out e1_model_report.txt]
  e1_model_report.py profile                      (needs $TMPDIR/cp_e1c0*: writes the held-out specs and constants)

Scope: the chained column-parallel family (METHOD=ctrlpkt, shim-parallel, no PROBE_COLSEQ): CPR-P (p), CPR-G (pg1 = off),
CPR-M1 (column), CPR-Mw (span of width w, +merge). CTE, CP reset-free (fused_cp), RTE and the serial CPR steps (PARALLEL=0,
PROBE_COLSEQ) are outside the form and never counted.
Sections: 1 PREDICTION (a C6 span grid, b MatMul, c C7b_g under load with the loaded constants, d held-out axes re-profiled
from a subset of C0, e Llama), 2 PICK (read as C6 / C7b_g reported it, c6_points.py's paired-defined fastest set), 3 FIT,
4 drop-one-term. The prediction is model_fit.py predict-profiled's (epoch_issue): above-floor terms plus the judged
campaign's own per-geometry floor; error = |predicted - measured| / measured on raw levels.
FRAMING: the raw error adds the judged campaign's MEASURED floor, which is most of the level (the SUMMARY's last column
gives the floor's share of the measured level: set medians 63-81%), and the model does not predict the floor (it takes it from the
judged campaign). The floor-subtracted error ((meas - floor) as the denominator, the above-floor prediction as the
numerator), 2-4x larger than the raw one, is therefore the model's own error and leads the headline; the raw error stands
beside it. Floors are arm-dependent (+1.6 to +3.2 us in C1/C3). No paired delta is computed here, and none across campaigns.
"""

import argparse
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c6_points as cp  # noqa: E402
import e1_profile as ep  # noqa: E402
import model_fit as mf  # noqa: E402

COUNTS = os.path.join(HERE, "counts")
FORM = "epoch_issue"
OVERLAP = os.path.join(HERE, "profile_judge_overlap.txt")
PAPER = {
    "off": "CPR-G",
    "col": "CPR-M1",
    "w2": "CPR-M2",
    "w2s2": "CPR-M2+merge",
    "w4": "CPR-M4",
    "w4s2": "CPR-M4+merge",
    "w8": "CPR-M8",
    "w8s2": "CPR-M8+merge",
}
# name -> (arms file, levels file); the arms files are the judged maps
CAMPAIGN = {
    "c1": ("c1_arms.txt", "e1c1_result.txt"),
    "c2a": ("c2a_arms.txt", "e1c2a_result.txt"),
    "c2b": ("c2b_arms_w5.txt", "e1c2b_result.txt"),
    "c3": ("c3_arms_w5.txt", "e1c3_result.txt"),
    "c6": ("c6_arms_w5.txt", "e1c6_result.txt"),
    "c7bg": ("c7b_g_arms.txt", "e1c7bg_result.txt"),
}


def p(name):
    return os.path.join(HERE, name)


def llama_sum():
    """The model-sum numbers of e1c4_result.txt Sec. 4 (Llama, epoch_issue, C0 constants, floor excluded) and the measured
    multicast contrast; None when the C4 result file is absent or unparsable."""
    try:
        t = open(p("e1c4_result.txt")).read()
        g = float(
            re.search(
                r"ctrlpkt_parallel \| CPR-G \| control entries (\d+) \| model sum above floor ([\d.]+) ms/token",
                t,
            ).group(2)
        )
        n = int(
            re.search(r"ctrlpkt_parallel \| CPR-G \| control entries (\d+)", t).group(1)
        )
        m1 = float(
            re.search(
                r"ctrlpkt_parallel_column \| CPR-M1 \| control entries \d+ \| model sum above floor ([\d.]+) ms/token",
                t,
            ).group(1)
        )
        sv = float(
            re.search(r"model saving CPR-G -> CPR-M1 .*= ([\d.]+) us/token", t).group(1)
        )
        me = re.search(
            r"measured CPR-M1 - CPR-G = ([+-][\d.]+) us/token \[([+-][\d.]+), ([+-][\d.]+)\]",
            t,
        )
        return {
            "n": n,
            "g": g,
            "m1": m1,
            "save": sv,
            "meas": me.group(1),
            "lo": me.group(2),
            "hi": me.group(3),
        }
    except (OSError, AttributeError):
        return None


def llama_line(ll):
    if ll is None:
        return "Llama summed saving: pending C4 (filled in the C4 stage)."
    return (
        f"Llama summed saving (prediction row; e1c4_result.txt Sec. 4, epoch_issue, C0 constants, floor excluded, {ll['n']} control entries per token): "
        f"CPR-G {ll['g']:.3f} ms/token, CPR-M1 {ll['m1']:.3f} ms/token; the model's multicast saving CPR-G -> CPR-M1 is {ll['save']:.0f} us/token "
        f"against the measured CPR-M1 - CPR-G {ll['meas']} us/token [{ll['lo']}, {ll['hi']}] (n=20 launches; a saving is negative). "
        f"The model over-predicts the Llama multicast saving; the measurement cannot distinguish the gain from zero."
    )


# ---------------------------------------------------------------------------------------------------- predictions
def in_scope(v):
    """The chained column-parallel family: ctrlpkt, shim-parallel (PARALLEL=1, or rung 17's default), not the
    column-sequential probe."""
    return (
        v.get("METHOD") == "ctrlpkt"
        and v.get("PROBE_COLSEQ", "0") in ("0", "")
        and (
            v.get("PARALLEL") == "1"
            or ("PARALLEL" not in v and v.get("PARALLEL_SHIMS", "1") == "1")
        )
    )


def arm_vars(arm_files):
    out = {}
    for af in arm_files:
        for l in open(af).read().splitlines():
            if l.strip() and not l.lstrip().startswith("#"):
                lab, _bd, _pt, _g, v = mf.parse_arm_line(l)
                out.setdefault(lab, v)
    return out


def load_k(path):
    return mf.load_constants(json.load(open(path)))


def predict(constants, camp, overlap=OVERLAP):
    """Rows of every measured, modeled arm of one campaign map: label, pred, above, floor, meas, lo, hi, err (signed
    fraction), held_out (shares no configuration with a C0 profiling arm), scope, v."""
    af, lf = CAMPAIGN[camp]
    k = load_k(p(constants)) if isinstance(constants, str) else constants
    lv = mf.read_levels([p(lf)])
    arms, _skipped, _notes = mf.load_arms(
        [COUNTS], [p(af)], lv, mf.read_overlap([overlap])
    )
    res = mf.predict_profiled(k, arms, [FORM])[FORM]
    vs = arm_vars([p(af)])
    rows = []
    for a in arms:
        if a["meas"] is None or res["pred"][a["label"]] != res["pred"][a["label"]]:
            continue
        pr, ab, fl = (
            res["pred"][a["label"]],
            res["above"][a["label"]],
            res["floor"][a["label"]],
        )
        rows.append(
            {
                "label": a["label"],
                "pred": pr,
                "above": ab,
                "floor": fl,
                "meas": a["meas"],
                "lo": a["lo"],
                "hi": a["hi"],
                "err": (pr - a["meas"]) / a["meas"],
                "held_out": a["held_out"],
                "v": vs[a["label"]],
                "arm": a,
                "delivery": a["delivery"],
                "scope": in_scope(vs[a["label"]]),
            }
        )
    return rows, k


def fs_err(r):
    """Floor-subtracted error: the above-floor prediction against (measured - floor)."""
    m = r["meas"] - r["floor"]
    return (r["above"] - m) / m


def stats(rows):
    """n, median and worst |err| (raw and floor-subtracted) with the worst arm's label, floor range."""
    if not rows:
        return None
    e = [abs(r["err"]) for r in rows]
    f = [abs(fs_err(r)) for r in rows]
    w = max(rows, key=lambda r: abs(r["err"]))
    wf = max(rows, key=lambda r: abs(fs_err(r)))
    fl = [r["floor"] for r in rows]
    return {
        "n": len(rows),
        "med": st.median(e),
        "worst": max(e),
        "worst_label": w["label"],
        "fs_med": st.median(f),
        "fs_worst": max(f),
        "fs_worst_label": wf["label"],
        "floor_lo": min(fl),
        "floor_hi": max(fl),
        "signed_med": st.median(r["err"] for r in rows),
        "share_med": st.median(r["floor"] / r["meas"] for r in rows),
        "share_lo": min(r["floor"] / r["meas"] for r in rows),
        "share_hi": max(r["floor"] / r["meas"] for r in rows),
    }


def fmt_stats(s, name=""):
    if s is None:
        return f"{name:44s} n=0"
    return (
        f"{name:44s} n={s['n']:3d}  median {100 * s['med']:5.2f}%  worst {100 * s['worst']:5.2f}% ({s['worst_label']})"
        f"  | floor-subtracted: median {100 * s['fs_med']:5.2f}%  worst {100 * s['fs_worst']:5.2f}% ({s['fs_worst_label']})"
        f"  | floors {s['floor_lo']:.1f}..{s['floor_hi']:.1f} us  signed median {100 * s['signed_med']:+.2f}%"
    )


def drop_one(k, rows):
    """{term: (median, worst)} of the error with each non-floor term dropped, and the full-model pair, over rows (all
    treated as held out). Uses model_fit.evaluate's own drop, on the judged floors."""
    if not rows:
        return None
    arms = [
        dict(r["arm"], held_out=True, point=None, x=r["arm"]["xs"]) for r in rows
    ]  # no point: selection is not read here
    res = mf.evaluate(k, arms, [FORM])[FORM]
    e = res["held_out"]
    return {
        "full": (e["median_err"], e["worst_err"]),
        **{t: (d["median_err"], d["worst_err"]) for t, d in e["drop"].items()},
    }


# ---------------------------------------------------------------------------------------------------- the C6 grid
def grid_labels():
    return {cp.label(pt, d): (cp.pt_name(pt), d) for pt in cp.PTS for d in cp.DEL}


def is_mm(label):
    return "_mm_" in label or label.startswith("mm_c")


def grid_rows(rows):
    g = grid_labels()
    return [r for r in rows if r["label"] in g and r["scope"]]


def per_point_text(rows, title):
    """Three lines per point (predicted, measured, signed error; a '*' marks a configuration C0 profiled)."""
    by = {r["label"]: r for r in rows}
    L = [
        f"# {title}: per point, us raw (pred = above-floor model + the judged campaign's own floor); err = (pred - meas)/meas; '*' = the arm shares a C0 profiling configuration (in-sample, outside the headline)",
        "point | " + " ".join(f"{PAPER[d]:>13s}" for d in cp.DEL),
    ]
    for pt in cp.PTS:
        n = cp.pt_name(pt)
        rs = [by.get(cp.label(pt, d)) for d in cp.DEL]
        if not all(rs):
            continue
        L.append(f"{n:9s} pred | " + " ".join(f"{r['pred']:13.1f}" for r in rs))
        L.append(f"{'':9s} meas | " + " ".join(f"{r['meas']:13.1f}" for r in rs))
        L.append(
            f"{'':9s} err  | "
            + " ".join(
                f"{100 * r['err']:+12.1f}%" + ("*" if not r["held_out"] else " ")
                for r in rs
            )
        )
        L.append(f"{'':9s} floor| " + " ".join(f"{r['floor']:13.1f}" for r in rs))
    return L


def by_delivery(rows):
    out = []
    for d in cp.DEL:
        sub = [
            r
            for r in rows
            if grid_labels().get(r["label"], (0, 0))[1] == d and r["held_out"]
        ]
        if sub:
            out.append(fmt_stats(stats(sub), f"  {PAPER[d]} ({d}), held-out arms"))
    return out


# ---------------------------------------------------------------------------------------------------- held-out axes
def make_specs(full, c0_constants):
    """The two held-out re-profile specs from C0's spec (e1_profile.py already restricts by the arms a spec names, so no
    code change is needed for the subset itself; 'fixed' carries a constant the subset cannot identify).
    rows4: only ROWS=4 labels feed a constant; BD (matched lane at ROWS 1/2/4) cannot be separated from issue on ROWS=4
           data alone, so bd is carried from C0 (its slope used bdlo_R1/bdlo_R2, ROWS 1/2 labels: a disclosed leak).
    cols8: only COLS=8 labels feed a constant; the additive form's per-entry issue needs a COLS sweep and is left out (the
           epoch form reads issue_epoch, fitted from the epochs' n_e = 8 lanes); the X5 round trip is a COLS=1 primitive
           and is carried through the spec as C0 profiled it (rtt is unresolved from 0).
    """
    rows4 = {
        k: v
        for k, v in full.items()
        if k in ("rtt", "rtt_waves", "rtt_x3b", "reset", "knee", "issue", "num1")
    }
    rows4["notes"] = (
        "C0 restricted to ROWS=4 labels (held-out axis: predict C2a's ROWS 1 and 2 points). Constants from: rtt <- "
        "rtt_fl/rtt_nop (COLS=1 ROWS=4); rtt_waves <- pw1/2/4; rtt_x3b <- mf1_C8_P0, mf2_k*_P0; reset <- w32; knee <- "
        "mf1_C8_P* (ROWS=4, net of bd); issue <- mf1_C{1,2,4,8}_P0; issue_epoch <- mf1_C{1,2,4,8}_P* (all ROWS=4); "
        "floor <- the ROWS=4 floors. bd is CARRIED from c0_constants.json, not re-profiled."
    )
    rows4["knee"] = {
        "floor": full["knee"]["floor"],
        "points": [pt for pt in full["knee"]["points"] if "_R1_" not in pt[0]],
    }
    rows4["issue_epoch"] = {
        "points": [
            pt for pt in full["issue_epoch"]["points"] if pt[0].startswith("mf1_C")
        ]
    }
    rows4["floor"] = {
        g: l
        for g, l in full["floor"].items()
        if g.startswith("18:R4") or g.startswith("17:R4") or g == "18:default"
    }
    bd = dict(c0_constants["bd"])
    bd["source"] = (
        "CARRIED from c0_constants.json (not re-profiled): "
        + bd["source"]
        + ". ROWS=4 data alone cannot separate BD from issue"
    )
    rows4["fixed"] = {"bd": bd}
    cols8 = {
        k: v
        for k, v in full.items()
        if k in ("rtt", "rtt_waves", "rtt_x3b", "reset", "bd", "knee", "num1")
    }
    cols8["notes"] = (
        "C0 restricted to COLS=8 labels (held-out axis: predict C3's COLS 1/2/4 CPR-G points). Constants from: rtt <- "
        "rtt_fl/rtt_nop (COLS=1 primitive, carried as C0 profiled it: unresolved from 0); rtt_waves <- pw1/2/4; "
        "rtt_x3b <- mf1_C8_P0, mf2_k*_P0; reset <- w32; bd <- bdlo_R1_P1052, bdlo_R2_P359, mf1_C8_P0; knee <- "
        "mf1_C8_P* and mf1_R1_C8_P*; issue_epoch <- mf1_C8_P* and mf1_R1_C8_P*; floor <- the COLS=8 floors. "
        "No 'issue' (the additive form's, needs a COLS sweep; the epoch form does not read it)."
    )
    cols8["issue_epoch"] = {
        "points": [
            pt
            for pt in full["issue_epoch"]["points"]
            if pt[0].startswith(("mf1_C8_", "mf1_R1_C8_"))
        ]
    }
    cols8["floor"] = {
        g: l for g, l in full["floor"].items() if g.endswith("C8") or g == "18:default"
    }
    return rows4, cols8


def fed_labels(spec):
    """The C0 labels a spec's constants read, by constant."""
    out = {}
    for key in ("rtt",):
        if key in spec:
            out[key] = list(spec[key])
    for key in ("rtt_waves", "rtt_x3b"):
        if key in spec:
            out[key] = list(spec[key][1])
    if "reset" in spec:
        out["reset"] = [spec["reset"]]
    if "bd" in spec:
        out["bd"] = [x[0] for x in spec["bd"]["points"]]
    if "knee" in spec:
        out["knee"] = [x[0] for x in spec["knee"]["points"]]
    if "issue" in spec:
        out["issue"] = [x[0] for x in spec["issue"]["points"]]
    if "issue_epoch" in spec:
        out["issue_epoch"] = [x[0] for x in spec["issue_epoch"]["points"]]
    if "floor" in spec:
        out["floor"] = [l for g, l in spec["floor"].items()]
    return out


def compress(labels):
    """Short text of a label list: 'a, b, ... (n labels)'."""
    return f"{len(labels)} labels: " + (
        ", ".join(labels)
        if len(labels) <= 12
        else ", ".join(labels[:4]) + ", ..., " + ", ".join(labels[-3:])
    )


def axis_rows(constants_file, camp, pick):
    rows, k = predict(constants_file, camp)
    return [r for r in rows if r["scope"] and pick(r["v"], r["label"])], k


def rows12(v, _l):
    return v.get("ROWS") in ("1", "2")


def cols124_pg1(v, l):
    return v.get("COLS") in ("1", "2", "4") and l.startswith("x4_pg1_C")


def cols124_all(v, _l):
    return v.get("COLS") in ("1", "2", "4")


def axis_table(rows, title):
    L = [
        f"# {title}",
        "label | pred | meas | err | floor (own _fl) | in the full C0 profile (its config was profiled there; NOT fed in this re-profile)",
    ]
    for r in rows:
        L.append(
            f"{r['label']} | {r['pred']:.1f} | {r['meas']:.1f} | {100 * r['err']:+.1f}% | {r['floor']:.1f} | {'yes' if not r['held_out'] else 'no'}"
        )
    return L


def family(v):
    """CPR-M (a multicast delivery: column or span), CPR-G (merged enable, no multicast), CPR-P (plain shim-parallel), or
    'probe' (PROBE_SPLIT / PROBE_WAVES / PROBE_S2-only variants of the above are still classed by their delivery; a split or
    wave probe is its own class)."""
    if v.get("CTRL_MCAST", "off") != "off":
        return "CPR-M"
    if v.get("PROBE_SPLIT", "0") not in ("0", "1", "") or v.get(
        "PROBE_WAVES", "0"
    ) not in ("0", "1", ""):
        return "probe (split/waves)"
    return "CPR-G" if v.get("MERGE_ENABLE") == "1" else "CPR-P"


def c13_sets(constants="c0_constants.json"):
    """({camp: modeled measured arms}, in-scope shared arms, in-scope held-out arms) over C1, C2a, C2b, C3. The held-out
    set (in scope, not in the overlap file) is prediction set 1e."""
    per, shared, held = {}, [], []
    for c in ("c1", "c2a", "c2b", "c3"):
        rr, _ = predict(constants, c)
        per[c] = rr
        shared += [r for r in rr if r["scope"] and not r["held_out"]]
        held += [dict(r, camp=c) for r in rr if r["scope"] and r["held_out"]]
    return per, shared, held


# ---------------------------------------------------------------------------------------------------- pick read-out
READ = re.compile(
    r"^(R\d P\d+|mm mm) \| ([\d. ]+) \| (\w+) \| \{([^}]*)\} \| (\w+) \| (\w+) \| (.+?) \| "
)


def parse_readout(path):
    """The per-point read-out rows c6_points.py stage2 wrote into a result file: [{point, meas{d: us}, minarm, fset, pick,
    acc, regret}]."""
    out = []
    for l in open(path).read().splitlines():
        m = READ.match(l)
        if m:
            meas = dict(zip(cp.DEL, map(float, m.group(2).split())))
            out.append(
                {
                    "point": m.group(1),
                    "meas": meas,
                    "minarm": m.group(3),
                    "fset": [x.strip() for x in m.group(4).split(",")],
                    "pick": m.group(5),
                    "acc": m.group(6),
                    "regret": m.group(7),
                }
            )
    return out


def model_picks(rows):
    """{point: delivery} = argmin of the above-floor prediction over the eight deliveries (what c6_points.py reads)."""
    by = {r["label"]: r for r in rows}
    return {
        cp.pt_name(pt): min(cp.DEL, key=lambda d: by[cp.label(pt, d)]["above"])
        for pt in cp.PTS
        if all(cp.label(pt, d) in by for d in cp.DEL)
    }


def pick_text(ro, rows, title):
    mp = model_picks(rows)
    L = [
        f"# {title}: model pick vs the measured fastest set, per point (paired within the campaign, c6_points.py; raw us)",
        "point | model pick | pick check (argmin of the above-floor prediction here) | min-median arm | fastest set | accuracy | regret = paired median (pick - min-median arm) [95% CI]",
    ]
    cnt = {"exact": 0, "tie": 0, "miss": 0}
    mx = 0.0
    for r in ro:
        cnt[r["acc"]] += 1
        m = re.match(r"([+-][\d.]+)", r["regret"])
        if m:
            mx = max(mx, float(m.group(1)))
        L.append(
            f"{r['point']} | {PAPER[r['pick']]} ({r['pick']}) | {'agrees' if mp.get(r['point']) == r['pick'] else 'DISAGREES: ' + str(mp.get(r['point']))}"
            f" | {PAPER[r['minarm']]} ({r['minarm']}) | {{{', '.join(r['fset'])}}} | {r['acc']} | {r['regret']}"
        )
    L.append(
        f"# pick accuracy over {len(ro)} points: exact {cnt['exact']}, tie {cnt['tie']}, miss {cnt['miss']}; max regret (paired median) {mx:+.1f} us"
    )
    return L, cnt, mx


# ---------------------------------------------------------------------------------------------------- the report
def report():
    L = [
        "# E1 Task 12 stage C3: the model report (prediction error and pick accuracy). Offline; committed data only; made by e1_model_report.py.",
        "# Form: epoch_issue (lab note lab-ctrl-mcast-cost-model). Prediction = model_fit.py predict-profiled: above-floor terms + the judged campaign's own per-geometry floor.",
        "# Error = |predicted - measured| / measured, per arm-point, median and worst over the set. FRAMING: the raw error adds the judged campaign's MEASURED floor (set medians 63-81% of the measured level, SUMMARY last column), which the model takes from the campaign rather than predicts; the floor-subtracted error ((meas - floor) as denominator) is the model's own error, 2-4x larger, and leads the SUMMARY with the raw error beside it. The per-set lines below print raw first, floor-subtracted after '|'.",
        "# FLOOR CAVEAT: floors are arm-dependent (+1.6 to +3.2 us in C1/C3, e1c6_floorgate.txt), and the model's floor is one per judged geometry; a floor-subtracted percentage divides by a smaller number, so it reads larger.",
        "# Held-out = the arm shares no configuration with a C0 profiling arm (profile_judge_overlap.txt); a shared arm is in-sample and is marked '*', outside every headline.",
        "# Scope: the chained column-parallel family only (CPR-P, CPR-G, CPR-M1, CPR-Mw). Out of scope and never counted: CTE and CP reset-free (fused_cp), RTE, the serial CPR steps (PARALLEL=0 user/sser, PROBE_COLSEQ pcs), warm/bw.",
        "# Paper names: CPR-P = p; CPR-G = off (pg1); CPR-M1 = column; CPR-Mw = span of width w (w2/w4/w8), '+merge' = the drain merge (PROBE_S2, E1 label s2). No paired delta across campaigns anywhere below.",
        "",
    ]
    c0 = "c0_constants.json"
    SUM = (
        []
    )  # (name, stats) of the headline sets, printed as a table after the preamble
    r6, k0 = predict(c0, "c6")
    r6g = grid_rows(r6)
    micro6 = [r for r in r6g if not is_mm(r["label"])]
    mm6 = [r for r in r6g if is_mm(r["label"])]
    L += [
        "=" * 100,
        "1. PREDICTION (headline): points the profiling never saw",
        "=" * 100,
        "",
        "## 1a. C6 span widths w2/w4/w8 (+/- drain merge) at every C6 Micro point (ROWS 2/4 x PAD 0/1600/4096/P_max), C0 constants (c0_constants.json)",
        "# no span arm was profiled. Headline over held-out arms; the shared ones (CPR-G off at ROWS=4, all four PADs, is a C0 mf1_C8 / mf2 configuration) are '*'.",
    ]
    SUM.append(
        (
            "1a C6 Micro span grid, held-out arms",
            stats([r for r in micro6 if r["held_out"]]),
        )
    )
    L.append(
        fmt_stats(
            stats([r for r in micro6 if r["held_out"]]),
            "HEADLINE C6 Micro, held-out arms",
        )
    )
    L.append(fmt_stats(stats(micro6), "beside: all 64 grid arms incl. shared"))
    L += by_delivery(micro6)
    L += per_point_text(micro6, "C6 Micro (ROWS 2/4)")
    L.append("")
    # 1b
    r2a, _ = predict(c0, "c2a")
    mm2a = [
        r
        for r in r2a
        if r["scope"]
        and r["label"].startswith("mm_c")
        and not r["label"].endswith("_fl")
    ]
    L += [
        "## 1b. MatMul (rung 17, whole-array matmul): C2a MC-2 points and the C6 MatMul point, C0 constants",
        fmt_stats(stats(mm2a), "C2a MC-2 (COLS 2/4/8, off and column)"),
        fmt_stats(stats(mm6), "C6 MatMul point (8 deliveries, COLS=8)"),
        fmt_stats(stats(mm2a + mm6), "HEADLINE MatMul, both sets"),
    ]
    SUM += [("1b MatMul C2a MC-2", stats(mm2a)), ("1b MatMul C6 point", stats(mm6))]
    L += axis_table(sorted(mm2a, key=lambda r: r["label"]), "C2a MC-2 arm by arm")
    L += [
        f"mm {PAPER[d]:13s} ({d}) pred {r['pred']:.1f} meas {r['meas']:.1f} err {100 * r['err']:+.1f}% floor {r['floor']:.1f}"
        for d in cp.DEL
        for r in mm6
        if r["label"] == cp.label(("mm", None), d)
    ]
    L.append("")
    # 1c
    g = "c7pg_constants.json"
    rg, kg = predict(g, "c7bg")
    rgg = grid_rows(rg)
    microg = [r for r in rgg if not is_mm(r["label"])]
    mmg = [r for r in rgg if is_mm(r["label"])]
    L += [
        "## 1c. C7b_g under the GPU streaming co-runner, with the LOADED constants (c7pg_constants.json), a second independent prediction set",
        "# CAVEAT: the loaded constants come from an INCOMPLETE campaign (C7p_g, cut by the harness's 2 h limit; reps 1-18 analysed, n=18, not 20); C7b_g itself is complete (81 labels x 20, all pass).",
        "# Floors: C7b_g's own _fl arms, measured under load. C7b_g is another campaign than C6: the two sets are side by side, never differenced.",
        fmt_stats(
            stats([r for r in microg if r["held_out"]]),
            "HEADLINE C7b_g Micro, held-out arms",
        ),
        fmt_stats(stats(microg), "beside: all 64 grid arms incl. shared"),
        fmt_stats(stats(mmg), "C7b_g MatMul point (8 deliveries)"),
    ]
    SUM += [
        (
            "1c C7b_g Micro, held-out arms (loaded const.)",
            stats([r for r in microg if r["held_out"]]),
        ),
        ("1c C7b_g MatMul (loaded const.)", stats(mmg)),
    ]
    L += by_delivery(microg)
    L += per_point_text(microg + mmg, "C7b_g (loaded constants)")
    L.append("")
    # 1d
    full = json.load(open(p("c0_profile_spec.json")))
    L += [
        "## 1d. Held-out axes from existing data: C0 re-profiled on a subset (e1_profile.py, specs c0_profile_spec_rows4.json / _cols8.json; constants c0_constants_rows4.json / _cols8.json; c0_constants.json untouched)"
    ]
    for ax, cfile, sfile, camp, pick, what in (
        (
            "rows4",
            "c0_constants_rows4.json",
            "c0_profile_spec_rows4.json",
            "c2a",
            rows12,
            "C2a's ROWS 1 and 2 points (mc_R1_*, mc_R2_*: off and column, PAD 0..P_max)",
        ),
        (
            "cols8",
            "c0_constants_cols8.json",
            "c0_profile_spec_cols8.json",
            "c3",
            cols124_pg1,
            "C3's COLS 1/2/4 CPR-G points (x4_pg1_C1/C2/C4)",
        ),
    ):
        spec = json.load(open(p(sfile)))
        kc = json.load(open(p(cfile)))
        rows, k = axis_rows(cfile, camp, pick)
        base, _ = axis_rows(c0, camp, pick)
        L += [
            "",
            f"### axis {ax}: constants from {'ROWS=4' if ax == 'rows4' else 'COLS=8'} C0 points only -> predict {what}",
            "# C0 labels that fed each constant in this re-profile:",
        ]
        for cn, labs in fed_labels(spec).items():
            L.append(f"#   {cn}: {compress(labs)}")
        if ax == "rows4":
            L.append(
                "# LEAK (read the rows4 number with it): bd, the dominant term (section 4: removing bd moves the median most on the 1a and 1b sets), is CARRIED from C0 and was fitted on bdlo_R1_P1052 / bdlo_R2_P359 / mf1_C8_P0, i.e. on ROWS 1 and 2 data, the very geometry this axis predicts. ROWS=4 data alone cannot separate BD from issue, so it could not be re-profiled; the rows4 error is therefore not a clean held-out figure."
            )
        else:
            L.append(
                "# LEAK: the X5 round trip is a COLS=1 primitive (rtt_fl/rtt_nop) carried as C0 profiled it (-0.24 us, CI includes 0); C3's COLS=1 point is on that geometry."
            )
        L.append("#   " + spec["notes"])
        L.append(
            "# constants (value): "
            + "; ".join(
                f"{n} {kc[n]['value']:.4g} (C0 {json.load(open(p(c0)))[n]['value']:.4g})"
                for n in ("rtt", "bd", "lane_rate", "issue_epoch")
                if n in kc
            )
        )
        SUM.append(
            (
                f"1d {ax}: "
                + (
                    "C2a ROWS 1/2 points; LEAK: bd carried from C0, fitted on ROWS 1/2 data (bdlo_R1/bdlo_R2)"
                    if ax == "rows4"
                    else "C3 CPR-G COLS 1/2/4; leak: X5 rtt is a COLS=1 primitive"
                ),
                stats(rows),
            )
        )
        L.append(fmt_stats(stats(rows), f"HEADLINE {ax} re-profile"))
        L.append(
            fmt_stats(stats(base), f"beside: full C0 constants, same {len(base)} arms")
        )
        if ax == "cols8":
            allc = axis_rows(cfile, camp, cols124_all)[0]
            basec = axis_rows(c0, camp, cols124_all)[0]
            L.append(
                fmt_stats(
                    stats(allc),
                    "also: every in-scope C3 arm at COLS 1/2/4 (p, pg1, pcolg1 ...)",
                )
            )
            L.append(fmt_stats(stats(basec), "beside: full C0 constants, same arms"))
        L += axis_table(rows, f"{ax}: arm by arm (re-profiled constants)")
    per13, shared13, held13 = c13_sets()
    L += [
        "",
        "## 1e. Micro held-out, C1-C3 (the CPR-family arms whose configuration C0 never profiled), C0 constants",
        "# Prediction set by the controller's ruling: the plan's 'C1-C3 Micro is largely a fit' premise does not hold (section 3). Members = modeled, measured, in-scope C1-C3 arms not in profile_judge_overlap.txt.",
        "# Out of scope and never counted: fused_cp, PARALLEL=0 (user, sser), PROBE_COLSEQ (pcs), write32/warm/bw. Family: CPR-P plain shim-parallel, CPR-G merged enable, CPR-M multicast, probe = PROBE_SPLIT/WAVES > 1.",
        fmt_stats(stats(held13), "HEADLINE C1-C3 Micro held-out"),
    ]
    SUM.append(("1e C1-C3 Micro held-out, C0 constants", stats(held13)))
    for c in ("c1", "c2a", "c2b", "c3"):
        for fam in ("CPR-P", "CPR-G", "CPR-M", "probe (split/waves)"):
            sub = [r for r in held13 if r["camp"] == c and family(r["v"]) == fam]
            if sub:
                L.append(fmt_stats(stats(sub), f"  {c.upper()} x {fam}"))
    for fam in ("CPR-P", "CPR-G", "CPR-M", "probe (split/waves)"):
        sub = [r for r in held13 if family(r["v"]) == fam]
        if sub:
            L.append(fmt_stats(stats(sub), f"  all campaigns x {fam}"))
    L += [
        "",
        "## 1f. Llama summed per-configuration saving vs the measured gain",
        llama_line(llama_sum()),
        "",
    ]
    # 2
    L += [
        "=" * 100,
        "2. PICK: the model's pick against the measured fastest (regret in us; exact / tie within CI / miss)",
        "=" * 100,
        "# Read-out as C6 / C7b_g reported it (c6_points.py, paired-defined fastest set: the minimum-median arm plus every arm whose paired within-campaign CI against it includes 0).",
        "# exact = the pick is the minimum-median arm; tie = the pick is in the set; miss = not in the set. Regret = paired median (pick - min-median arm) with CI, shown as computed (a negative value is a tie).",
        "",
    ]
    ro6 = parse_readout(p("e1c6_result.txt"))
    t6, c6, m6 = pick_text(ro6, r6g, "C6 (C0 constants, predictions_profiled.txt)")
    L += t6 + [""]
    rog = parse_readout(p("e1c7bg_result.txt"))
    tg, cg, mg = pick_text(
        rog,
        rgg,
        "C7b_g (GPU load, loaded constants c7pg_constants.json; n=18 constants: INCOMPLETE C7p_g campaign)",
    )
    L += tg + [
        f"# C7b_g caveat: the loaded constants (n=18) come from a campaign cut at rep 19; the misses (R4 P0 and MatMul) picked w8 without the merge (cheaper by the model, slower on the device).",
        "",
    ]
    # 3
    inm, held = shared13, held13
    nall = sum(len(v) for v in per13.values())
    nsh = sum(not r["held_out"] for v in per13.values() for r in v)
    si, sh_ = stats(inm), stats(held)
    L += [
        "=" * 100,
        "3. FIT",
        "=" * 100,
        f"The fit is the {nsh} of the {nall} measured, modeled C1-C3 arms that share a C0 profiling configuration (in-sample, in scope: floor-subtracted median {100 * si['fs_med']:.1f}%, worst {100 * si['fs_worst']:.1f}%; raw median {100 * si['med']:.1f}%, worst {100 * si['worst']:.1f}% ({si['worst_label']}); n={si['n']}); "
        f"the other {sh_['n']} in-scope arms are prediction set 1e (section 1e), and the remaining {nall - si['n'] - sh_['n']} of the {nall} are out of scope (never counted).",
        "# NOTE: the plan text's '95 of 104 judged arms share a C0 profiling configuration' does not reproduce from the committed files: profile_judge_overlap.txt has 104 rows over ALL judged maps (41 in C1-C3, incl. floor/A-A/write32 rows the model does not predict); of the measured, modeled arms it is the minority that is shared.",
        "",
    ]
    # 4
    L += [
        "=" * 100,
        "4. DROP-ONE-TERM on the prediction set (median / worst |err| % with one term's constants zeroed; the floor stays; each row is the arm set of 1a/1b/1c/1e)",
        "=" * 100,
    ]
    tabs = [
        ("1a C6 Micro held-out", k0, [r for r in micro6 if r["held_out"]]),
        ("1b MatMul (C2a MC-2 + C6)", k0, mm2a + mm6),
        ("1c C7b_g Micro held-out (loaded)", kg, [r for r in microg if r["held_out"]]),
        ("1c C7b_g MatMul (loaded)", kg, mmg),
        ("1e C1-C3 Micro held-out", k0, held13),
    ]
    bests = []
    L.append(
        "set | n | full | drop rtt | drop lane (lane_rate) | drop issue (issue, issue_epoch) | drop bd"
    )
    for name, k, rr in tabs:
        d = drop_one(k, rr)
        if d:
            bests.append(
                (name, max(("rtt", "lane", "issue", "bd"), key=lambda t: d[t][0]))
            )
            L.append(
                f"{name} | {len(rr)} | "
                + " | ".join(
                    f"{100 * d[t][0]:.1f}/{100 * d[t][1]:.1f}"
                    for t in ("full", "rtt", "lane", "issue", "bd")
                )
            )
    L.append(
        "# Reading: the term whose removal raises the median error most is the one that matters (per row: "
        + "; ".join(f"{n}: {best}" for n, best in bests)
        + "). The floor is kept in every column (it is the judged campaign's own)."
    )
    top = [
        "SUMMARY (headline prediction table; per arm-point, floor-subtracted |pred - (meas - floor)|/(meas - floor) = the model's own error, first; raw |pred - meas|/meas beside it)",
        "set | n | floor-subtracted median % | floor-subtracted worst % | raw median % | raw worst % | floor share of measured level, median (range)",
    ]
    top += [
        f"{n} | {x['n']} | {100 * x['fs_med']:.2f} | {100 * x['fs_worst']:.2f} | {100 * x['med']:.2f} | {100 * x['worst']:.2f} | {100 * x['share_med']:.0f}% (range {100 * x['share_lo']:.0f}-{100 * x['share_hi']:.0f}%)"
        for n, x in SUM
    ]
    ll = llama_sum()
    top += [
        "1f Llama summed per-configuration saving | "
        + (
            "pending C4"
            if ll is None
            else f"model {ll['save']:.0f} us/token multicast saving (CPR-G {ll['g']:.3f}, CPR-M1 {ll['m1']:.3f} ms/token) vs measured {ll['meas']} us [{ll['lo']}, {ll['hi']}]: over-predicts"
        ),
        "PICK: C6 exact/tie/miss = %d/%d/%d, max regret %+.1f us; C7b_g (n=18 loaded constants) = %d/%d/%d, max regret %+.1f us"
        % (
            c6["exact"],
            c6["tie"],
            c6["miss"],
            m6,
            cg["exact"],
            cg["tie"],
            cg["miss"],
            mg,
        ),
        "",
    ]
    L[8:8] = top
    return "\n".join(l.rstrip() for l in L) + "\n", {"c6": (c6, m6), "c7bg": (cg, mg)}


# ---------------------------------------------------------------------------------------------------- profile (needs the raw C0 campaign)
def profile_axes():
    full = json.load(open(p("c0_profile_spec.json")))
    c0 = json.load(open(p("c0_constants.json")))
    tmp = os.environ.get("TMPDIR", "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
    for name, spec in zip(("rows4", "cols8"), make_specs(full, c0)):
        json.dump(spec, open(p(f"c0_profile_spec_{name}.json"), "w"), indent=1)
        k = ep.profile("e1c0", spec, tmp, HERE)
        json.dump(k, open(p(f"c0_constants_{name}.json"), "w"), indent=1)
        print(f"== {name}\n" + ep.text(k))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("cmd", choices=["report", "profile"])
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.cmd == "profile":
        profile_axes()
    else:
        text, _ = report()
        if a.out:
            open(a.out, "w").write(text)
        print(text, end="")
