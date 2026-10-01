#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 C4 analysis (offline; parses the raw per-launch files, never the device).

usage: c4_analyze.py [--tags e1c4a e1c4b ...] [--ptag e1c4p] [--counts DIR] [--consts c0_constants.json] [--out F]

1. Latency: $TMPDIR/<tag>_<arm>_rep<k>.disp (per-token dispatch us, 127 decode dispatches per 128-token launch),
   first 8 discarded. Per launch: the median of the remaining 119 tokens. Per arm: the median over launches of those
   medians with a 95% bootstrap CI over launches (lat_stats.boot_ci); paired difference and ratio against CTE
   (expand) by launch index k (same interleaved round), median and bootstrap CI.
2. Split (llama_split.md R3): $TMPDIR/<ptag>_<arm>_rep<k>.{txt,disp}: per pass, sum_data, sum(cfg+clr), main:init,
   the normal-token median (dispatch tokens 8..), residual = token - sum(all parts). Per arm the median over passes
   with a bootstrap CI; ELF-identical arms (expand, inband3332: R1 core identity) take compute = write32's sum_data.
   Compute unchanged between fold arms = the paired-over-passes difference of sum_data with its CI.
3. Model: the epoch_issue form with the C0 constants (no floor) on every control entry's counts of the CPR-G and
   CPR-M1 builds (arm_counts --json, $COUNTS/<arm>.json), summed over the 322 entries per token; the CPR-G to CPR-M1
   difference is the model's per-token saving. The model has no CTE, blockwrite or write32 term (controller ruling),
   so blockwrites -> CPR has no model number.
"""

import argparse, collections, glob, json, os, re, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "../../../19-ctrl-multicast-bench/tools"))
import lat_stats as L

T = os.environ.get("TMPDIR", "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
ARMS = [
    ("expand", "CTE"),
    ("write32", "CP reset-free"),
    ("ctrlpkt_parallel", "CPR-G"),
    ("ctrlpkt_parallel_column", "CPR-M1"),
    ("inband3332", "naive CPR (#3332)"),
    ("ctrlpkt_parallel_span", "CPR-M8"),
    ("loadpdi_union", "RTE"),
]
NAME = dict(ARMS)
DISCARD = 8
# Section 1 narrative on the naive-CPR low mode: sessions are the reps up to SESSION_SPLIT (sub-campaign e1c4a) and
# the rest (e1c4b); a launch is low-mode when its per-launch median is under LOW_MODE_US; an arm is flat across
# sessions when its session medians differ by under FLAT_TOL (a fraction).
SESSION_SPLIT = 10
LOW_MODE_US = 300e3
FLAT_TOL = 0.05


def med_ci(v):
    v = list(v)
    lo, hi = L.boot_ci(v) if len(v) > 1 else (float("nan"),) * 2
    return st.median(v), lo, hi


def read_latency(tags):
    """{arm: {k: [token us, first DISCARD dropped]}}"""
    out = collections.defaultdict(dict)
    for tag in tags:
        for p in sorted(glob.glob(f"{T}/{tag}_*_rep*.disp")):
            m = re.match(rf"{re.escape(T)}/{re.escape(tag)}_(.+)_rep(\d+)\.disp$", p)
            arm, k = m.group(1), int(m.group(2))
            if arm not in NAME:
                continue
            dd = [float(x) for x in open(p).read().split()]
            assert len(dd) == 127, f"{p}: {len(dd)} dispatches, expected 127"
            assert k not in out[arm], f"launch {arm} rep{k} in two tags"
            out[arm][k] = dd[DISCARD:]
    return out


def latency_report(lat, lines):
    per = {a: {k: st.median(v) for k, v in lat[a].items()} for a in lat}
    lines.append(
        "## 1. Token latency (us/token; per-launch median of tokens 9..127; then median over launches, 95% bootstrap CI over launches)"
    )
    lines.append(
        "arm | paper name | n launches | median | 95% CI | min..max launch median | pooled-token median | mean of launch means"
    )
    for a, n in ARMS:
        if a not in per:
            continue
        v = list(per[a].values())
        m, lo, hi = med_ci(v)
        pooled = st.median([x for t in lat[a].values() for x in t])
        mean = st.mean([st.mean(t) for t in lat[a].values()])
        lines.append(
            f"{a} | {n} | {len(v)} | {m:.1f} | [{lo:.1f}, {hi:.1f}] | {min(v):.1f}..{max(v):.1f} | {pooled:.1f} | {mean:.1f}"
        )
    lines.append("")
    lines.append(
        "## 2. Paired against CTE (expand), by launch index (same interleaved round); ratio = arm / CTE"
    )
    lines.append(
        "arm | paper name | n | median diff us | 95% CI | +/- launches | median ratio | 95% CI | gain vs CTE"
    )
    for a, n in ARMS[1:]:
        if a not in per:
            continue
        d, r = L.paired(per[a], per["expand"]), L.paired_ratio(per[a], per["expand"])
        lines.append(
            f"{a} | {n} | {d['n']} | {d['median_diff']:+.1f} | [{d['lo']:+.1f}, {d['hi']:+.1f}] | +{d['pos']}/-{d['neg']} | "
            f"{r['median_ratio']:.4f} | [{r['lo']:.4f}, {r['hi']:.4f}] | {100 * (1 - r['median_ratio']):+.2f}%"
        )
    lines.append("")
    lines.append("## 2b. Other paired contrasts (a - b, us/token; ratio a / b)")
    lines.append("contrast | n | median diff | 95% CI | +/- | median ratio | 95% CI")
    for name, a, b in [
        ("CPR-G - CP reset-free", "ctrlpkt_parallel", "write32"),
        ("CPR-M1 - CPR-G (multicast)", "ctrlpkt_parallel_column", "ctrlpkt_parallel"),
        ("CPR-G - naive CPR (#3332)", "ctrlpkt_parallel", "inband3332"),
        ("naive CPR (#3332) - CTE", "inband3332", "expand"),
        ("CP reset-free - CPR-M1", "write32", "ctrlpkt_parallel_column"),
        ("CPR-M8 - CPR-G (span)", "ctrlpkt_parallel_span", "ctrlpkt_parallel"),
        ("CPR-M8 - CPR-M1", "ctrlpkt_parallel_span", "ctrlpkt_parallel_column"),
    ]:
        if a in per and b in per:
            d, r = L.paired(per[a], per[b]), L.paired_ratio(per[a], per[b])
            lines.append(
                f"{name} | {d['n']} | {d['median_diff']:+.1f} | [{d['lo']:+.1f}, {d['hi']:+.1f}] | +{d['pos']}/-{d['neg']} | "
                f"{r['median_ratio']:.4f} | [{r['lo']:.4f}, {r['hi']:.4f}]"
            )
    lines.append("")
    # ranking of arms by median
    rk = sorted(per, key=lambda a: st.median(per[a].values()))
    lines.append(
        "ranking (fastest first): "
        + " < ".join(f"{NAME[a]} {st.median(per[a].values()):.0f}" for a in rk)
    )
    lines.append("")
    return per


def read_parts(ptag):
    """{arm: {k: dict(data, cfgclr, init, tok, parts)}}"""
    out = collections.defaultdict(dict)
    for p in sorted(glob.glob(f"{T}/{ptag}_*_rep*.txt")):
        m = re.match(rf"{re.escape(T)}/{re.escape(ptag)}_(.+)_rep(\d+)\.txt$", p)
        arm, k = m.group(1), int(m.group(2))
        if arm not in NAME:
            continue
        data = cfgclr = init = 0.0
        n = 0
        eq = None
        for l in open(p).read().splitlines():
            w = l.split()
            if not w:
                continue
            if w[0] == "part":
                if w[1] in ("nop", "main:nop"):
                    continue
                us = float(w[2])
                n += 1
                if w[1].endswith(":init"):
                    init += us
                elif w[1].endswith("_data"):
                    data += us
                elif w[1].endswith("_cfg") or w[1].endswith("_clr"):
                    cfgclr += us
                else:
                    raise ValueError(f"{p}: unknown part {w[1]}")
            elif w[0] == "parts_logits_equal_normal":
                eq = w[1] == "True"
        dd = [float(x) for x in open(p[:-4] + ".disp").read().split()]
        tok = st.median(dd[DISCARD:])
        out[arm][k] = dict(data=data, cfgclr=cfgclr, init=init, tok=tok, parts=n, eq=eq)
    return out


def parts_report(P, per, lines):
    lines.append(
        "## 3. Reconfiguration / compute / host split (fold arms, per-part standalone dispatches; ms per token)"
    )
    lines.append(
        "Per pass: sum_data = sum of `_data` parts (compute), sum_rc = sum of `_cfg`+`_clr` (reconfiguration), init = `main:init`,"
    )
    lines.append(
        "token = median of that pass's normal tokens 9..31 (the runlist; a 32-token launch has 31 decode dispatches), residual = token - (sum_data + sum_rc + init)."
    )
    lines.append(
        "Every part is timed standalone (start+wait), so each sum includes one standalone dispatch per part and the residual is negative;"
    )
    lines.append("it is reported, not interpreted (R3).")
    lines.append(
        "arm | paper name | passes | sum_data | sum_rc | init | token (passes) | residual | parts logits == normal"
    )
    for a in (
        "write32",
        "ctrlpkt_parallel",
        "ctrlpkt_parallel_column",
        "ctrlpkt_parallel_span",
    ):
        if a not in P:
            continue
        v = P[a].values()
        f = lambda key: med_ci(x[key] / 1e3 for x in v)
        d, r, i, t = f("data"), f("cfgclr"), f("init"), f("tok")
        res = med_ci((x["tok"] - x["data"] - x["cfgclr"] - x["init"]) / 1e3 for x in v)
        eq = all(x["eq"] for x in v)
        lines.append(
            f"{a} | {NAME[a]} | {len(P[a])} | "
            + " | ".join(
                f"{q[0]:.2f} [{q[1]:.2f}, {q[2]:.2f}]" for q in (d, r, i, t, res)
            )
            + f" | {eq}"
        )
    lines.append("")
    lines.append(
        "Paired over passes (same k; B - A), ms; compute unchanged = the sum_data difference's CI includes 0:"
    )
    lines.append(
        "pair | n | d sum_data (compute) | d sum_rc (reconfiguration) | d init | d token (pass's runlist) | d token (launch campaign, us->ms)"
    )
    for a, b in (
        ("write32", "ctrlpkt_parallel"),
        ("write32", "ctrlpkt_parallel_column"),
        ("ctrlpkt_parallel", "ctrlpkt_parallel_column"),
        ("ctrlpkt_parallel", "ctrlpkt_parallel_span"),
        ("ctrlpkt_parallel_column", "ctrlpkt_parallel_span"),
    ):
        if a in P and b in P:
            ks = sorted(set(P[a]) & set(P[b]))
            cells = []
            for key in ("data", "cfgclr", "init", "tok"):
                d = [(P[b][k][key] - P[a][k][key]) / 1e3 for k in ks]
                m, lo, hi = med_ci(d)
                cells.append(f"{m:+.2f} [{lo:+.2f}, {hi:+.2f}]")
            if a in per and b in per:
                dl = L.paired(per[b], per[a])
                cells.append(
                    f"{dl['median_diff'] / 1e3:+.2f} [{dl['lo'] / 1e3:+.2f}, {dl['hi'] / 1e3:+.2f}]"
                )
            lines.append(f"{NAME[b]} - {NAME[a]} | {len(ks)} | " + " | ".join(cells))
    lines.append("")
    if "write32" in P and per:
        cw = st.median(x["data"] for x in P["write32"].values()) / 1e3
        lines.append(
            "Arms with no part timing (one fused dispatch per token: expand, inband3332). Their core ELFs are identical to write32's (llama_split.md R1),"
        )
        lines.append(
            "so their compute is write32's and cancels in a difference against write32; what remains is reconfiguration + host:"
        )
        lines.append(
            "arm | paper name | campaign token (ms) | token - write32 token = d(reconfiguration + host) (ms), paired by launch, 95% CI"
        )
        for a, n in ARMS:
            if a in ("expand", "inband3332") and a in per:
                d = L.paired(per[a], per["write32"])
                lines.append(
                    f"{a} | {n} | {st.median(per[a].values()) / 1e3:.2f} | {d['median_diff'] / 1e3:+.2f} [{d['lo'] / 1e3:+.2f}, {d['hi'] / 1e3:+.2f}]"
                )
        lines.append(
            f"(write32's standalone sum_data is {cw:.2f} ms against its {st.median(per['write32'].values()) / 1e3:.2f} ms token: the standalone sums include a dispatch"
        )
        lines.append(
            " per part that the runlist pipelines, so absolute compute = sum_data is an upper bound and 'token - sum_data' is not a host time; only differences are read.)"
        )
        lines.append("")
    if "inband3332" in per:
        v = sorted(per["inband3332"].items())
        lo = [(k, x) for k, x in v if x < LOW_MODE_US]
        first = [x for k, x in v if k <= SESSION_SPLIT]
        second = [x for k, x in v if k > SESSION_SPLIT]
        r1 = [
            per["inband3332"][k] / per["expand"][k]
            for k in sorted(per["inband3332"])
            if k <= SESSION_SPLIT
        ]
        r2 = [
            per["inband3332"][k] / per["expand"][k]
            for k in sorted(per["inband3332"])
            if k > SESSION_SPLIT
        ]
        lo_first = [(k, x) for k, x in lo if k <= SESSION_SPLIT]
        s1 = f"reps 1-{SESSION_SPLIT}"
        s2 = f"reps {SESSION_SPLIT + 1}-{SESSION_SPLIT + len(second)}"
        txt = []
        if lo and len(lo) == len(lo_first):
            txt.append(
                f"naive CPR (#3332) splits by session, not by launch: the low mode (per-launch medians < {LOW_MODE_US / 1e3:.0f} ms) "
                f"occurs only in {s1} (sub-campaign e1c4a): reps {[k for k, _ in lo]} at {st.median([x for _, x in lo]) / 1e3:.1f} ms; "
                f"e1c4a's other {len(first) - len(lo)} launches are high."
            )
        elif lo:
            txt.append(
                f"naive CPR (#3332) low mode (per-launch medians < {LOW_MODE_US / 1e3:.0f} ms) in reps {[k for k, _ in lo]} "
                f"at {st.median([x for _, x in lo]) / 1e3:.1f} ms; it is not confined to {s1}."
            )
        else:
            txt.append(
                f"naive CPR (#3332): no launch has a per-launch median < {LOW_MODE_US / 1e3:.0f} ms (no low mode)."
            )
        if second and not any(k > SESSION_SPLIT for k, _ in lo):
            txt.append(
                f"All {len(second)} launches of {s2} (e1c4b) are high: median {st.median(second) / 1e3:.1f} ms "
                f"(range {min(second) / 1e3:.1f}-{max(second) / 1e3:.1f})."
            )
        for arm, nm in (("expand", "CTE"), ("write32", "write32")):
            if arm in per:
                a1 = [x for k, x in per[arm].items() if k <= SESSION_SPLIT]
                a2 = [x for k, x in per[arm].items() if k > SESSION_SPLIT]
                if a1 and a2:
                    dev = abs(st.median(a2) / st.median(a1) - 1)
                    txt.append(
                        f"{nm} session medians {st.median(a1) / 1e3:.1f} and {st.median(a2) / 1e3:.1f} ms "
                        f"({'flat' if dev < FLAT_TOL else 'not flat'}: {dev * 100:.1f}% apart, tolerance {FLAT_TOL * 100:.0f}%)."
                    )
        lines.append(" ".join(txt))
        if r1 and r2:
            lines.append(
                f"ratio vs CTE by session: {s1} median {st.median(r1):.2f} (range {min(r1):.2f}-{max(r1):.2f}); {s2} median {st.median(r2):.2f} "
                f"(range {min(r2):.2f}-{max(r2):.2f}); pooled {len(r1 + r2)} (Sec. 2) {st.median(r1 + r2):.2f}. The pooled CI treats launches from two sessions as exchangeable and is not"
            )
            slower = sum(1 for r in r1 + r2 if r > 1)
            lines.append(
                "a session-free interval; the cause of the time dependence is not established. "
                + (
                    f"Every launch is slower than CTE ({slower}/{len(r1 + r2)}), so the ranking is unaffected."
                    if slower == len(r1 + r2)
                    else f"{slower} of {len(r1 + r2)} launches are slower than CTE."
                )
            )
        lines.append("")


def model_report(counts, consts, per, lines):
    import model_fit as M

    k = M.load_constants(json.load(open(consts)))
    lines.append(
        "## 4. Model: summed per-configuration prediction per token (epoch_issue form, C0 constants, floor excluded)"
    )
    lines.append(
        f"constants {consts}; counts {counts}/<arm>.json (arm_counts --json of the C4 builds); entries = the control-bearing entries of the token."
    )
    tot = {}
    for a in ("ctrlpkt_parallel", "ctrlpkt_parallel_column"):
        p = os.path.join(counts, a + ".json")
        if not os.path.exists(p):
            continue
        j = json.load(open(p))
        rows = [
            r
            for r in (j["rows"] if isinstance(j, dict) else j)
            if r.get("kind", "entry") == "entry"
            and "crit_awaits" in r
            and r["entry"] not in ("main:nop",)
        ]
        vals = []
        for r in rows:
            x = M.profile_x(r)
            vals.append(M.form_epoch_issue(dict(k, floor=0.0), x))
        tot[a] = sum(vals)
        lines.append(
            f"{a} | {NAME[a]} | control entries {len(rows)} | model sum above floor {tot[a] / 1e3:.3f} ms/token | per entry median {st.median(vals):.2f} us"
        )
    if len(tot) == 2:
        s = tot["ctrlpkt_parallel"] - tot["ctrlpkt_parallel_column"]
        lines.append(
            f"model saving CPR-G -> CPR-M1 (multicast, summed over the token's entries) = {s:.1f} us/token"
        )
        if "ctrlpkt_parallel" in per and "ctrlpkt_parallel_column" in per:
            d = L.paired(per["ctrlpkt_parallel_column"], per["ctrlpkt_parallel"])
            lines.append(
                f"measured CPR-M1 - CPR-G = {d['median_diff']:+.1f} us/token [{d['lo']:+.1f}, {d['hi']:+.1f}] (a saving is negative)"
            )
    lines.append(
        "blockwrites -> CPR: no model number. The C0-constant model prices the control-packet delivery path only (no CTE, blockwrite or write32 term),"
    )
    lines.append(
        "so the CPR-family deltas are the only ones the sum covers; the measured CTE / CP reset-free -> CPR gains stand alone in sections 1-3."
    )
    lines.append("")
    return tot


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--tags", nargs="+", default=["e1c4a", "e1c4b"])
    ap.add_argument("--ptag", default="e1c4p")
    ap.add_argument("--counts", default=f"{T}/e1/c4_counts")
    ap.add_argument("--consts", default=os.path.join(HERE, "c0_constants.json"))
    ap.add_argument("--out")
    a = ap.parse_args()
    lines = []
    lat = read_latency(a.tags)
    per = latency_report(lat, lines) if lat else {}
    P = read_parts(a.ptag)
    if P:
        parts_report(P, per, lines)
    if os.path.isdir(a.counts):
        model_report(a.counts, a.consts, per, lines)
    text = "\n".join(lines) + "\n"
    if a.out:
        open(a.out, "w").write(text)
    print(text)


if __name__ == "__main__":
    main()
