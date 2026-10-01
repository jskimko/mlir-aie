#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""H4 (final handoff, Llama per transition): analysis of the c4_parts.py --h4 split pass. Each launch dispatches one
decode token part by part (every entry's `_cfg` / `_data` / `_clr` standalone, in schedule order), then main:nop 64
times (a ctrlpkt arm's pass is headed by main:init, reported apart). Per launch, the floor is the median of its nop dispatches; a part's time is its dispatch minus that floor.
Per entry and arm: median over launches of (_cfg - nop), (_clr - nop), their sum, and (_data - nop), with bootstrap
95% CIs; the delayed share (a part's dispatches more than 40 us above that part's 5th percentile over launches,
pooled over the arm's _cfg and _clr parts); per-token sums of (_cfg + _clr - 2 nop) and of (_data - nop) per launch;
paired arm differences per entry; and, given registered predictions (predict5.py output per arm), the error per
_cfg / _clr part (measured median minus prediction) in us and as % of the measured value.
usage: h4_analyze.py <tag> [--pred ARM=FILE ...] [--out F]   (raw: $TMPDIR/<tag>_<arm>_rep<k>.txt)
"""

import argparse, collections, glob, os, re, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(
    0, os.path.join(HERE, "..", "..", "..", "19-ctrl-multicast-bench", "tools")
)
import lat_stats as L

T = os.environ["TMPDIR"]
NAME = {
    "fused_bw": "CTE",
    "write32": "CTE-T",
    "ctrlpkt_parallel": "CPR-G",
    "ctrlpkt_parallel_column": "CPR-M1",
    "ctrlpkt_parallel_span": "CPR-M8",
}
# F1b non-compute per token, ms (reconfiguration + host, an upper bound on the per-token reconfiguration sum)
F1B = {
    "fused_bw": 21.6,
    "write32": 14.6,
    "ctrlpkt_parallel": 4.5,
    "ctrlpkt_parallel_column": 4.7,
    "ctrlpkt_parallel_span": 4.2,
}
PAIRS = [
    ("ctrlpkt_parallel_span", "ctrlpkt_parallel"),
    ("ctrlpkt_parallel_column", "ctrlpkt_parallel"),
    ("ctrlpkt_parallel", "write32"),
    ("ctrlpkt_parallel_column", "write32"),
    ("write32", "fused_bw"),
]


def med_ci(v):
    v = list(v)
    lo, hi = L.boot_ci(v) if len(v) > 1 else (float("nan"),) * 2
    return st.median(v), lo, hi


def read(tag):
    """{arm: {k: (nop median, {entry: {kind: us}}, [entries in order])}}"""
    out = collections.defaultdict(dict)
    for p in sorted(glob.glob(f"{T}/{tag}_*_rep*.txt")):
        m = re.match(rf"{re.escape(T)}/{re.escape(tag)}_(.+)_rep(\d+)\.txt$", p)
        if not m or m.group(1) not in NAME:
            continue
        nops, parts, order = [], collections.defaultdict(dict), []
        eq, init = None, 0.0
        for l in open(p).read().splitlines():
            w = l.split()
            if len(w) == 3 and w[0] == "part":
                name, us = w[1], float(w[2])
                if name in ("nop", "main:nop"):
                    nops.append(us)
                    continue
                if name.endswith(
                    ":init"
                ):  # the ctrlpkt overlay standup heads the pass; kept apart from the transitions
                    init = us
                    continue
                e, _, kind = name.rpartition("_")
                if kind not in ("cfg", "data", "clr"):
                    raise ValueError(f"{p}: unsplit part {name}")
                e = e.split(":", 1)[-1]
                if e not in parts:
                    order.append(e)
                parts[e][kind] = us
            elif w and w[0] == "parts_logits_equal_normal":
                eq = w[1] == "True"
        if not eq:
            raise ValueError(f"{p}: parts logits not equal to the normal token's")
        out[m.group(1)][int(m.group(2))] = (st.median(nops), parts, order, init)
    return out


def per_entry(D, arm):
    """{entry: {kind: {k: us above the launch's nop}}} with kind cfg, clr, rc (= cfg + clr), data."""
    r = collections.defaultdict(lambda: collections.defaultdict(dict))
    for k, (nop, parts, _o, _i) in D[arm].items():
        for e, kk in parts.items():
            c, x = kk.get("cfg", nop) - nop, kk.get("clr", nop) - nop
            r[e]["cfg"][k], r[e]["clr"][k], r[e]["rc"][k] = c, x, c + x
            r[e]["data"][k] = kk["data"] - nop
    return r


def delayed_share(D, arm, over=40.0):
    n = d = 0
    by = collections.defaultdict(list)
    for _k, (_nop, parts, _o, _i) in D[arm].items():
        for e, kk in parts.items():
            for kind in ("cfg", "clr"):
                if kind in kk:
                    by[(e, kind)].append(kk[kind])
    for xs in by.values():
        xs = sorted(xs)
        p5 = xs[int(0.05 * (len(xs) - 1))]
        n += len(xs)
        d += sum(x > p5 + over for x in xs)
    return d / n if n else float("nan"), n


def read_pred(path):
    """{entry: (A, B)} from predict5.py output ('entry | A | B') or {entry: (us,)} from predict6.py ('entry | us');
    entry names as main:<e>_<kind> or <e>_<kind>."""
    out = {}
    for l in open(path):
        if l.startswith("#") or "|" not in l:
            continue
        f = [x.strip() for x in l.split("|")]
        out[f[0].split(":", 1)[-1]] = tuple(float(x) for x in f[1:])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--pred", nargs="*", default=[])
    ap.add_argument("--out")
    a = ap.parse_args()
    D = read(a.tag)
    arms = [m for m in NAME if m in D]
    E = {m: per_entry(D, m) for m in arms}
    lines = [
        f"# H4 {a.tag}: arms {', '.join(f'{NAME[m]} ({m}, {len(D[m])} launches)' for m in arms)}"
    ]

    lines.append(
        "# per arm: per-token sums per launch, ms (median [95% CI]); reconfiguration = sum(_cfg + _clr - 2 nop),"
        " compute = sum(_data - nop); nop floor us; delayed share of _cfg/_clr dispatches; F1b non-compute"
    )
    for m in arms:
        rc = {k: sum(v["rc"][k] for v in E[m].values()) / 1e3 for k in D[m]}
        dt = {k: sum(v["data"][k] for v in E[m].values()) / 1e3 for k in D[m]}
        nop = [D[m][k][0] for k in D[m]]
        ini = [D[m][k][3] - D[m][k][0] for k in D[m] if D[m][k][3]]
        sh, n = delayed_share(D, m)
        r, d, f = med_ci(rc.values()), med_ci(dt.values()), med_ci(nop)
        lines.append(
            f"{NAME[m]:7s} reconf {r[0]:7.2f} [{r[1]:.2f}, {r[2]:.2f}] | compute {d[0]:7.2f} [{d[1]:.2f}, {d[2]:.2f}]"
            f" | nop {f[0]:.1f} [{f[1]:.1f}, {f[2]:.1f}] us | delayed {sh:.3f} of {n} | F1b non-compute {F1B[m]}"
            f" | reconf <= F1b: {'yes' if r[0] <= F1B[m] else 'NO'}"
            + (
                " | init - nop {:.1f} [{:.1f}, {:.1f}] us".format(*med_ci(ini))
                if ini
                else ""
            )
        )

    lines.append("# paired per-token reconfiguration differences (a - b), ms")
    for x, y in PAIRS:
        if x in D and y in D:
            ra = {k: sum(v["rc"][k] for v in E[x].values()) / 1e3 for k in D[x]}
            rb = {k: sum(v["rc"][k] for v in E[y].values()) / 1e3 for k in D[y]}
            p = L.paired(ra, rb)
            lines.append(
                f"{NAME[x]} - {NAME[y]}: n={p['n']} {p['median_diff']:+.2f} [{p['lo']:+.2f}, {p['hi']:+.2f}]"
            )

    # per unique configuration (the op<idx>_<Class> prefix): entries pooled, the per-entry medians' median
    lines.append(
        "# per configuration (op<idx>_<Class>): entries | per-entry median (cfg - nop) + (clr - nop), us,"
        " median over the configuration's entries [min, max], per arm"
    )
    cfgs = collections.defaultdict(list)
    for e in E[arms[0]]:
        cfgs[e.rsplit("_", 1)[0]].append(e)
    for c in sorted(cfgs, key=lambda s: int(re.match(r"op(\d+)", s).group(1))):
        row = []
        for m in arms:
            meds = [st.median(E[m][e]["rc"].values()) for e in cfgs[c] if e in E[m]]
            row.append(
                f"{NAME[m]} {st.median(meds):.1f} [{min(meds):.1f}, {max(meds):.1f}]"
            )
        lines.append(f"{c} | {len(cfgs[c])} | " + " | ".join(row))

    pred = dict(p.split("=", 1) for p in a.pred)
    for m in arms:
        if m not in pred:
            continue
        P = read_pred(pred[m])
        lines.append(
            f"# MODEL vs MEASURED, {NAME[m]}: per part (each _cfg and _clr above nop), error = measured median - prediction"
        )
        alts = ("A", "B") if len(next(iter(P.values()))) == 2 else ("v6",)
        for i, alt in enumerate(alts):
            err, rel, tot_m, tot_p = [], [], 0.0, 0.0
            for e, v in E[m].items():
                for kind in ("cfg", "clr"):
                    key = f"{e}_{kind}"
                    if key not in P:
                        continue
                    meas = st.median(v[kind].values())
                    err.append(meas - P[key][i])
                    if abs(meas) > 1:
                        rel.append((meas - P[key][i]) / meas)
                    tot_m += meas
                    tot_p += P[key][i]
            ae = sorted(abs(x) for x in err)
            lines.append(
                f"{alt}: parts {len(err)} | signed median {st.median(err):+.2f} us | |err| median {st.median(ae):.2f} us,"
                f" worst {ae[-1]:.2f} us | |rel| median {100 * st.median(sorted(abs(x) for x in rel)):.1f}%"
                f" | token sum measured {tot_m / 1e3:.2f} ms predicted {tot_p / 1e3:.2f} ms"
            )

    lines.append(
        "# per entry, per arm: entry | cfg - nop | clr - nop | sum | data - nop  (us, median [95% CI] over launches)"
    )
    for m in arms:
        for e in D[m][min(D[m])][2]:
            v = E[m][e]
            f = lambda kind: "{:.1f} [{:.1f}, {:.1f}]".format(*med_ci(v[kind].values()))
            lines.append(
                f"{NAME[m]} | {e} | {f('cfg')} | {f('clr')} | {f('rc')} | {f('data')}"
            )

    lines.append(
        "# paired per-entry differences (a - b) of (cfg + clr), us: entries whose CI excludes 0, by configuration"
    )
    for x, y in PAIRS:
        if x not in D or y not in D:
            continue
        cnt = collections.Counter()
        tot = collections.defaultdict(float)
        for e in E[x]:
            p = L.paired(E[x][e]["rc"], E[y][e]["rc"])
            if p["lo"] > 0 or p["hi"] < 0:
                c = e.rsplit("_", 1)[0]
                cnt[(c, "+" if p["lo"] > 0 else "-")] += 1
                tot[(c, "+" if p["lo"] > 0 else "-")] += p["median_diff"]
        lines.append(
            f"{NAME[x]} - {NAME[y]}: "
            + (
                "; ".join(
                    f"{c} {s}{n} entries ({tot[(c, s)]:+.1f} us)"
                    for (c, s), n in sorted(cnt.items())
                )
                or "none"
            )
        )

    out = "\n".join(lines) + "\n"
    (open(a.out, "w").write(out) if a.out else sys.stdout.write(out))


if __name__ == "__main__":
    main()
