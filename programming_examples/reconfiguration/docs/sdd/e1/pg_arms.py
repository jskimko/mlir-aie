#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Power-of-2 PAD grid (paper session 2026-10-01, author): writes the arms files that rerun every PAD-varying figure sweep on
PAD words per core {0, 512, 1024, 2048, 4096, 8192, 16048} (0, 2, 4, 8, 16, 32 KB and the data-memory maximum, 62.7 KB).
Build dirs are named by knobs (e1_pg_<path>_R<rows>C<cols>_P<pad>), so an arm shared by several sweeps builds once; every
build is fresh at the campaign commit. Usage: pg_arms.py  (writes e1pg_<item>_arms_w5.txt beside this file)
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
GRID = [0, 512, 1024, 2048, 4096, 8192, 16048]
TAIL = "WARMUP=5 ITERS=30"
PATH = {  # path tag -> knobs (paper names: CTE-T, CPR-S, CPR-P, CPR-G, CPR-M1, CTE)
    "w32": "METHOD=write32",
    "sser": "METHOD=ctrlpkt PARALLEL=0 SORT=on",
    "p": "METHOD=ctrlpkt PARALLEL=1",
    "pg1": "METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1",
    "pcolg1": "METHOD=ctrlpkt PARALLEL=1 CTRL_MCAST=column MERGE_ENABLE=1",
    "pspan": "METHOD=ctrlpkt PARALLEL=1 CTRL_MCAST=span MERGE_ENABLE=1",
    "cte": "METHOD=fused_bw",
}
for w, g in ((2, "0-1/2-3/4-5/6-7"), (4, "0-3/4-7"), (8, "0-7")):
    for s in (0, 1):
        PATH[f"w{w}" + ("s2" if s else "")] = (
            f"METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 CTRL_MCAST=span SPAN_GROUPS={g} PROBE_S2={s}"
        )


def arm(label, path, rows, cols, pad, extra="", part=None, fl=False, nop=False):
    d = (
        f"e1_pg_{path}_R{rows}C{cols}"
        + (f"_W{part}" if part else "")
        + f"_P{pad}"
        + extra.replace("PROBE_SPLIT=", "_k").replace(" ", "")
    )
    d += "_fl" if (fl or nop) else ""
    run = " DATA=1 EMPTY_ENTRY=1" if nop else " DATA=1 DATA_ENTRY=1" if fl else ""
    p = f" PARTITION={part}" if part else ""
    x = f" {extra}" if extra else ""
    return f"18 {label}@{d} COND=gap60 COLS={cols} ROWS={rows} NUM=8 PAD={pad}{p} {PATH[path]}{x}{run} {TAIL}"


def write(item, head, lines):
    with open(os.path.join(HERE, f"e1pg_{item}_arms_w5.txt"), "w") as f:
        f.write("".join(f"# {h}\n" for h in head))
        f.write(
            f"# Run: run_campaign.sh e1pg_{item}_arms_w5.txt 20 <seed> e1pg_{item}  (ITERS=30 WARMUP=5, gap60)\n"
        )
        f.write("".join(l + "\n" for l in lines))


G = "PAD (words per core) on the power-of-2 grid {0, 512, 1024, 2048, 4096, 8192, 16048}"
# 1. T-B on the grid: multicast stream rate (unicast CPR-G vs span over the k columns), COLS = PARTITION = k
L = []
for k in (2, 4, 8):
    for t, path in (("uni", "pg1"), ("mc", "pspan")):
        for P in GRID:
            L.append(arm(f"tb_{t}_k{k}_P{P}", path, 4, k, P, part=k))
        for P in (0, 16048):
            L.append(arm(f"tb_{t}_k{k}_P{P}_fl", path, 4, k, P, part=k, fl=True))
write(
    "tb",
    [
        "T-B (analytic model, beta_m) on the grid: rung 18 CPR-G unicast (uni) vs CTRL_MCAST=span over the k columns (mc), ROWS=4,",
        f"COLS = PARTITION = k in {{2, 4, 8}}, {G}; floors (_fl) at PAD 0 and 16048 per k and delivery. Not scored; sets beta_m.",
    ],
    L,
)
# 2. C2b payload sweep (Figure pad a): CTE-T, CPR-S, CPR-P at 4x8
L = [arm(f"kn_{t}_P{P}", t, 4, 8, P) for t in ("w32", "sser", "p") for P in GRID]
L += [arm(f"{t}_fl", t, 4, 8, 0, fl=True) for t in ("w32", "sser", "p")]
write(
    "c2b",
    [
        "C2b payload sweep (Figure pad a) on the grid: CTE-T (w32), CPR-S (sser), CPR-P (p) at ROWS=4 x COLS=8, partition 8,",
        f"{G}; run-only floors at PAD 0. Replaces figure data; not scored.",
    ],
    L,
)
# 3. Phase split (Figure awaits b): CPR-G with k = 1 (no split), 2, 4, 8 awaited segments per column chain
L = [
    arm(f"mf2_k{k}_P{P}", "pg1", 4, 8, P, extra=(f"PROBE_SPLIT={k}" if k > 1 else ""))
    for k in (1, 2, 4, 8)
    for P in GRID
]
L += [arm("mf_fl", "pg1", 4, 8, 0, fl=True), arm("mf_nop", "pg1", 4, 8, 0, nop=True)]
write(
    "split",
    [
        "Phase split (Figure awaits b, phases at fixed bytes) on the grid: CPR-G at ROWS=4 x COLS=8 with k = 1, 2, 4, 8 awaited",
        f"segments per column chain (PROBE_SPLIT=k), {G}; floor and nop at PAD 0. Replaces figure data; not scored.",
    ],
    L,
)
# 4. C2a regime map (Figure regime): CPR-M1 vs CPR-G paired, rows 1/2/4, 8 columns
L = [
    arm(f"mc_R{r}_{t}_P{P}", path, r, 8, P)
    for r in (1, 2, 4)
    for t, path in (("off", "pg1"), ("col", "pcolg1"))
    for P in GRID
]
L += [arm(f"mcfl_R{r}", "pg1", r, 8, 0, fl=True) for r in (1, 2, 4)]
write(
    "c2a",
    [
        "C2a regime map (Figure regime) on the grid: CPR-G (off) vs CPR-M1 (col), paired, ROWS in {1, 2, 4} x COLS=8, partition 8,",
        f"{G}; floors per ROWS at PAD 0. Replaces figure data; not scored.",
    ],
    L,
)
# 5. SP3 below one column: CTE, CTE-T, CPR-G, CPR-M1 at COLS=1, rows 1/2/4, small end of the grid (+ 8192)
L = []
for r in (1, 2, 4):
    for P in (0, 512, 2048, 8192):
        for t in ("w32", "cte", "pg1", "pcolg1"):
            L.append(arm(f"sp3_{t}_R{r}_P{P}", t, r, 1, P))
            L.append(arm(f"sp3_{t}_R{r}_P{P}_fl", t, r, 1, P, fl=True))
write(
    "sp3",
    [
        "SP3 below one column on the grid's small end: CTE-T (w32), CTE (cte), CPR-G (pg1), CPR-M1 (pcolg1) at COLS=1, ROWS in {1, 2, 4},",
        "partition 8, PAD in {0, 512, 2048, 8192}; run-only floor per arm per point (as SP3). Replaces figure data; not scored.",
    ],
    L,
)
# 6. C6 width grid: R2 and R4 at PAD {0, 2048, 4096, 16048}; off, col, w2/w4/w8 with (s2) and without the phase merge
L = [
    arm(f"c6_R{r}_{t}_P{P}", path, r, 8, P)
    for r in (2, 4)
    for P in (0, 2048, 4096, 16048)
    for t, path in (
        ("off", "pg1"),
        ("col", "pcolg1"),
        ("w2", "w2"),
        ("w2s2", "w2s2"),
        ("w4", "w4"),
        ("w4s2", "w4s2"),
        ("w8", "w8"),
        ("w8s2", "w8s2"),
    )
]
L += [arm(f"c6_R{r}_fl", "pg1", r, 8, 0, fl=True) for r in (2, 4)] + [
    arm(f"c6_R{r}_nop", "pg1", r, 8, 0, nop=True) for r in (2, 4)
]
write(
    "c6",
    [
        "C6 width grid on PAD {0, 2048, 4096, 16048} (was 0/1600/4096/16048): rung 18 ROWS in {2, 4} x COLS=8, CPR-G (off), CPR-M1 (col), span",
        "groups of width 2 / 4 / 8 without (w*) and with (w*s2) the phase merge; floors and nop per ROWS. MatMul (rung 17) unchanged, not rerun.",
    ],
    L,
)
