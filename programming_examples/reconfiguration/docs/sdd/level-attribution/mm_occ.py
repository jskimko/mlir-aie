import sys, statistics as st

sys.path.insert(0, ".")
from mm_analyze import load  # noqa

PAIRS = [
    ("rgr18", "rg_P0_off_g1", "rg_P0_column_g1"),
    ("fxr18", "fx_r18_R4_off_g1", "fx_r18_R4_column_g1"),
    ("umech", "u_par_off_g1", "u_par_col_g1"),
]
BANDS = [(0, 97, "fast<97"), (97, 107, "low97-107"), (107, 999, "high>=107")]
for tag, off, col in PAIRS:
    print(f"== {tag}")
    for name, arm in (("off", off), ("col", col)):
        R = load(tag, arm)
        allu = [u for v in R.values() for _, u in v]
        occ = " ".join(
            f"{l} {100*sum(a<=u<b for u in allu)/len(allu):.0f}%" for a, b, l in BANDS
        )
        # per-invocation share in the high band: spread across invocations
        hi = sorted(100 * sum(u >= 107 for _, u in v) / len(v) for v in R.values())
        q = lambda p: hi[int(p * (len(hi) - 1))]
        byc = " ".join(
            f"c{i}:{100*sum(u>=107 for v in R.values() for j,u in v if j==i)/sum(1 for v in R.values() for j,_ in v if j==i):.0f}"
            for i in range(1, 9)
        )
        # median within each band (does column shift the levels, or only the occupancy?)
        lv = " ".join(
            f"{l}@{st.median([u for u in allu if a<=u<b]):.1f}"
            for a, b, l in BANDS
            if any(a <= u < b for u in allu)
        )
        print(
            f"  {name}: {occ} | per-invocation high%% q10/q50/q90 {q(.1):.0f}/{q(.5):.0f}/{q(.9):.0f} | high%% by config {byc} | levels {lv}"
        )
