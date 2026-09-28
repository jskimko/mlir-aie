#!/usr/bin/env python3
# Analyze an lv_campaign: per label (cond_arm) the pooled distribution (configs 2-8), its peaks, and per-invocation
# mean/median/q10; per arm the paired cond - base differences. usage: lv_analyze.py <tag> [conds, default spin]
import glob, re, statistics as st, sys, collections

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
import lat_stats as ls
from step_levels import peaks, bars

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
tag = sys.argv[1]
conds = sys.argv[2].split(",") if len(sys.argv) > 2 else ["spin"]


def reps(label, cfg_min=2):
    out = {}
    for f in glob.glob(f"{T}/cp_{tag}_{label}_rep*_r*.samples"):
        k = int(re.search(r"_rep(\d+)_r\d+\.samples$", f).group(1))
        xs = []
        for line in open(f).read().splitlines()[1:]:
            p, inst, stream, us, ok = line.split()
            if int(p) >= 0 and stream == "run" and ok == "1" and int(inst) >= cfg_min:
                xs.append(float(us))
        if xs:
            out[k] = xs
    return out


labels = sorted(
    {
        re.sub(r"_rep\d+_r\d+\.samples$", "", f.split(f"cp_{tag}_")[1])
        for f in glob.glob(f"{T}/cp_{tag}_*.samples")
    }
)
arms = sorted({l.split("_", 1)[1] for l in labels})
LO, HI = int(sys.argv[3]) if len(sys.argv) > 3 else 70, (
    int(sys.argv[4]) if len(sys.argv) > 4 else 135
)
print(f"# {tag}: histogram {LO}..{HI} us, 1 us/char; configs 2-8")
for a in arms:
    R = {c: reps(f"{c}_{a}") for c in ["base"] + conds}
    for c, r in R.items():
        xs = sorted(u for v in r.values() for u in v)
        if not xs:
            continue
        pk = " ".join(f"{b}({100*m:.0f}%)" for b, m in peaks(xs))
        print(
            f"{c:5s} {a:18s} |{bars(xs, LO, HI)}| mean {st.mean(xs):6.1f} med {xs[len(xs)//2]:6.1f} sd {st.pstdev(xs):4.1f} peaks {pk}"
        )
    for c in conds:
        row = []
        for s in ("mean", "median", "q10"):
            A = {k: ls.invocation_stats(v)[s] for k, v in R[c].items()}
            B = {k: ls.invocation_stats(v)[s] for k, v in R["base"].items()}
            d = ls.paired(A, B)
            row.append(f"{s} {d['median_diff']:+.1f} [{d['lo']:+.1f},{d['hi']:+.1f}]")
        print(f"      {c} - base: " + "; ".join(row))
