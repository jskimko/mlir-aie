#!/usr/bin/env python3
# T12 analysis: per-label levels and the paired contrasts the paper's handoff names, against the registered
# predictions. Statistic: per-invocation mean and median (q10 beside), paired over reps, bootstrap 95%.
# Labels: g_<arm> (gap60, the primary condition), n_<arm> (natural gap, P0 headline block only).
import glob, re, sys, json
import numpy as np

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import lat_stats as ls

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"
TAG = sys.argv[1] if len(sys.argv) > 1 else "t12c"
cache = {}


def inv(label, stat):
    k = (label, stat)
    if k not in cache:
        out = {}
        for f in glob.glob(f"{T}/cp_{TAG}_{label}_rep*_r*.samples"):
            r = int(re.search(r"_rep(\d+)_", f).group(1))
            xs = [
                float(l.split()[3])
                for l in open(f).read().splitlines()[1:]
                if l.split()[2] == "run"
                and int(l.split()[0]) >= 0
                and int(l.split()[1]) >= 2
            ]
            if xs:
                out[r] = ls.invocation_stats(xs)[stat]
        cache[k] = out
    return cache[k]


def level(label):
    m, d, q = (inv(label, s) for s in ("mean", "median", "q10"))
    if not m:
        return None
    lo, hi = ls.boot_ci(list(d.values()))
    return dict(
        n=len(m),
        mean=float(np.median(list(m.values()))),
        median=float(np.median(list(d.values()))),
        q10=float(np.median(list(q.values()))),
        med_lo=lo,
        med_hi=hi,
    )


def contrast(a, b):
    res = {}
    for s in ("mean", "median", "q10"):
        d = ls.paired(inv(a, s), inv(b, s))
        res[s] = (d["median_diff"], d["lo"], d["hi"], d["neg"], d["pos"])
    return res


def fmt(c):
    return "; ".join(
        f"{s} {v[0]:+7.2f} [{v[1]:+.2f},{v[2]:+.2f}]" for s, v in c.items()
    )


labels = sorted(
    {
        re.sub(r"_rep\d+_r\d+\.samples$", "", f.split(f"cp_{TAG}_")[1])
        for f in glob.glob(f"{T}/cp_{TAG}_*.samples")
    }
)
L = {l: level(l) for l in labels}
pred = json.load(open(f"{T}/t12_predictions.json"))
print(
    f"# {TAG}: per-label level (median over reps of the per-invocation statistic; configs 2-8), us"
)
print(
    f"{'label':22s} {'n':>3s} {'mean':>8s} {'median':>8s} [95% CI]        {'q10':>8s}   predicted"
)
for l in labels:
    v = L[l]
    if v is None:
        continue
    arm = l.split("_", 1)[1]
    p = pred.get(arm, {}).get("pred_us") if l.startswith("g_") else None
    print(
        f"{l:22s} {v['n']:3d} {v['mean']:8.1f} {v['median']:8.1f} [{v['med_lo']:.1f},{v['med_hi']:.1f}] {v['q10']:8.1f}   {'' if p is None else f'{p:.1f}'}"
    )

C = [
    ("A/A drift (gap60)", "g_aa_pg1_P0", "g_pg1_P0"),
    ("A/A drift (natural)", "n_aa_pg1_P0", "n_pg1_P0"),
    ("C1 reset removed: write32 - blockwrites", "g_w32_P0", "g_bw_P0"),
    ("C2 transport: sorted serial - write32", "g_sser_P0", "g_w32_P0"),
    ("C3 parallel (unmerged) - sorted serial", "g_p_P0", "g_sser_P0"),
    ("C3 matched awaits: s8 - sorted serial", "g_ps8_P0", "g_sser_P0"),
    ("C3 awaits at fixed concurrency: s8 - k1", "g_ps8_P0", "g_p_P0"),
    ("headline: parallel+ME - blockwrites", "g_pg1_P0", "g_bw_P0"),
    ("headline: parallel+ME - warm", "g_pg1_P0", "g_warm_P0"),
    ("headline: parallel+col+ME - blockwrites", "g_pcolg1_P0", "g_bw_P0"),
    ("merged enable: pg1 - p", "g_pg1_P0", "g_p_P0"),
    ("merged enable (col): pcolg1 - pcol", "g_pcolg1_P0", "g_pcol_P0"),
    ("C5 multicast (ME): pcolg1 - pg1 P0", "g_pcolg1_P0", "g_pg1_P0"),
    ("C5 multicast (unmerged): pcol - p P0", "g_pcol_P0", "g_p_P0"),
    ("C5 multicast (ME): pcolg1 - pg1 P1600", "g_pcolg1_P1600", "g_pg1_P1600"),
    ("C5 multicast (ME): pcolg1 - pg1 P4000", "g_pcolg1_P4000", "g_pg1_P4000"),
    ("C5 serial: scol - sser P0", "g_scol_P0", "g_sser_P0"),
    ("P1600 C1: w32 - bw", "g_w32_P1600", "g_bw_P1600"),
    ("P1600 C2: sser - w32", "g_sser_P1600", "g_w32_P1600"),
    ("P1600 headline: pg1 - bw", "g_pg1_P1600", "g_bw_P1600"),
    ("P1600 headline: pg1 - warm", "g_pg1_P1600", "g_warm_P1600"),
    ("packaging (null floors): warm_N1 - lpdi_N1", "g_warm_N1", "g_lpdi_N1"),
    ("floor: fold null (lpdi_N1) - ctrlpkt data-only", "g_lpdi_N1", "g_floor_pg1"),
    ("study 1: s8 - k1 (ME) P0", "g_pg1s8_P0", "g_pg1_P0"),
    ("study 1: s8 - k1 (ME) P4000", "g_pg1s8_P4000", "g_pg1_P4000"),
    ("study 1: s8 - k1 (ME) P8000", "g_pg1s8_P8000", "g_pg1_P8000"),
    ("study 2 width: C8 - C1 P0", "g_pg1_P0", "g_wC1_pg1_P0"),
    ("study 2 width: C8 - C1 P4000", "g_pg1_P4000", "g_wC1_pg1_P4000"),
    ("study 2 rows: R4 - R1 P0", "g_pg1_P0", "g_wR1_pg1_P0"),
    ("study 2 rows: R4 - R1 P4000", "g_pg1_P4000", "g_wR1_pg1_P4000"),
    ("study 2 matched words: R4 P0 - R1 P1052 (same lane)", "g_pg1_P0", "g_wR1m_pg1"),
    ("study 3 mcast R1 P0", "g_wR1_pcolg1_P0", "g_wR1_pg1_P0"),
    ("study 3 mcast R1 P4000", "g_wR1_pcolg1_P4000", "g_wR1_pg1_P4000"),
    ("study 3 mcast R2 P0", "g_wR2_pcolg1_P0", "g_wR2_pg1_P0"),
    ("study 3 mcast R2 P4000", "g_wR2_pcolg1_P4000", "g_wR2_pg1_P4000"),
    ("study 3 mcast R4 P0", "g_pcolg1_P0", "g_pg1_P0"),
    ("study 3 mcast R4 P4000", "g_pcolg1_P4000", "g_pg1_P4000"),
    ("study 3 mcast C1 R4 P0", "g_wC1_pcolg1_P0", "g_wC1_pg1_P0"),
    ("study 3 mcast C1 R4 P4000", "g_wC1_pcolg1_P4000", "g_wC1_pg1_P4000"),
    ("write32 width: C8 - C1 P0", "g_w32_P0", "g_wC1_w32_P0"),
    ("write32 width: C8 - C1 P4000", "g_w32_P4000", "g_wC1_w32_P4000"),
    ("natural: C1 w32 - bw", "n_w32_P0", "n_bw_P0"),
    ("natural: C2 sser - w32", "n_sser_P0", "n_w32_P0"),
    ("natural: headline pg1 - bw", "n_pg1_P0", "n_bw_P0"),
    ("natural: headline pg1 - warm", "n_pg1_P0", "n_warm_P0"),
    ("natural: matched s8 - sser", "n_ps8_P0", "n_sser_P0"),
    ("natural: C5 pcolg1 - pg1", "n_pcolg1_P0", "n_pg1_P0"),
    ("natural: ME pg1 - p", "n_pg1_P0", "n_p_P0"),
]
print(f"\n# paired contrasts (a - b), median of per-rep differences [bootstrap 95%]")
for name, a, b in C:
    if a in L and b in L and L[a] and L[b]:
        print(f"{name:52s} {fmt(contrast(a, b))}")
