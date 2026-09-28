#!/usr/bin/env python3
# Is the ROWS=4 PAD-0 column - off residual (G1) a per-configuration mixture / multimodality effect?
# Per pair: (1) paired column - off by per-invocation statistic; (2) per configuration: median over all passes and
# reps, and the paired per-configuration median difference; (3) a 1-us histogram of the pooled samples.
import glob, re, statistics as st, sys, collections

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import lat_stats as ls

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
PAIRS = [
    ("rgr18", "rg_P0_off_g1", "rg_P0_column_g1", "R4 P0 G1"),
    ("rgr18", "rg_P0_off_d1", "rg_P0_column_d1", "R4 P0 d1"),
    ("fxr18", "fx_r18_R4_off_g1", "fx_r18_R4_column_g1", "R4 P0 G1"),
    ("umech", "u_par_off_g1", "u_par_col_g1", "R4 P0 G1"),
    ("fxr18", "fx_r18_R2_off_g1", "fx_r18_R2_column_g1", "R2 P0 G1 (control)"),
    ("kdr18", "kd_R2_P0_off_g1", "kd_R2_P0_column_g1", "R2 P0 G1 (control)"),
]


def load(tag, arm):
    reps = {}
    for f in glob.glob(f"{T}/cp_{tag}_{arm}_rep*_r*.samples"):
        rep = int(re.search(r"_rep(\d+)_r\d+\.samples$", f).group(1))
        rows = []
        for line in open(f).read().splitlines()[1:]:
            p, inst, stream, us, ok = line.split()
            if int(p) >= 0 and stream == "run" and ok == "1":
                rows.append((int(inst), float(us)))
        if rows:
            reps[rep] = rows
    return reps


def hist(xs, lo, hi):
    c = collections.Counter(int(x) for x in xs if lo <= x < hi)
    n = len(xs)
    return " ".join(f"{b}:{100*c[b]/n:.0f}" for b in range(lo, hi) if c[b] * 100 >= n)


for tag, off, col, label in PAIRS:
    A, B = load(tag, col), load(tag, off)
    print(f"\n== {tag} {label}: {col} - {off}  (reps {len(A)}/{len(B)})")
    line = []
    for s in ("min", "q10", "q25", "median", "mean"):
        a = {k: ls.invocation_stats([u for _, u in v])[s] for k, v in A.items()}
        b = {k: ls.invocation_stats([u for _, u in v])[s] for k, v in B.items()}
        r = ls.paired(a, b)
        line.append(f"{s} {r['median_diff']:+.1f} [{r['lo']:+.1f},{r['hi']:+.1f}]")
    print("  by statistic: " + "; ".join(line))
    insts = sorted({i for v in A.values() for i, _ in v})
    print(
        "  config: off med | col med | paired diff of per-invocation config medians [95%]"
    )
    for i in insts:
        a = {k: st.median([u for j, u in v if j == i]) for k, v in A.items()}
        b = {k: st.median([u for j, u in v if j == i]) for k, v in B.items()}
        r = ls.paired(a, b)
        print(
            f"   c{i}: {st.median(b.values()):6.1f} | {st.median(a.values()):6.1f} | {r['median_diff']:+6.1f} [{r['lo']:+.1f},{r['hi']:+.1f}]"
        )
    pa = [u for v in A.values() for _, u in v]
    pb = [u for v in B.values() for _, u in v]
    lo = int(min(st.quantiles(pa + pb, n=100)[0], 999)) - 1
    print(f"  pooled % per 1-us bin (>=1%), off: {hist(pb, lo, lo + 40)}")
    print(f"  pooled % per 1-us bin (>=1%), col: {hist(pa, lo, lo + 40)}")
