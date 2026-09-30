#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""C7a GPU: per-rep (raw check - floor check) with a 95% bootstrap CI, from the e1c7a_gpu samples. usage: c7a_gpu_remainder.py [tmp]
check(x) = (hbx_C8 - hbx_C1) - (hb0_C8 - hb0_C1); floor check uses the _fl labels; remainder = check - floor check per rep.
"""

import os, statistics as st, sys
import e1_analyze as ea

ls = ea.ls
tmp = sys.argv[1] if len(sys.argv) > 1 else os.environ["TMPDIR"]
d = ea.Data(tmp, "e1c7a_gpu", [])


def chk(x, sfx, r):
    g = lambda l: d.inv(l)[r]
    return (g(f"hb{x}_C8{sfx}") - g(f"hb{x}_C1{sfx}")) - (
        g("hb0_C8" + sfx) - g("hb0_C1" + sfx)
    )


for x in ("g", "g2"):
    labs = [f"hb{y}_C{c}{s}" for y in ("0", x) for c in (1, 8) for s in ("", "_fl")]
    reps = sorted(set.intersection(*(set(d.inv(l)) for l in labs)))
    for name, f in (
        ("raw check", lambda r: chk(x, "", r)),
        ("floor check", lambda r: chk(x, "_fl", r)),
        ("remainder (check - floor check)", lambda r: chk(x, "", r) - chk(x, "_fl", r)),
    ):
        v = [f(r) for r in reps]
        lo, hi = ls.boot_ci(v)
        print(
            f"L{x} {name:32s} n={len(v):3d} {st.median(v):+7.1f} [{lo:+.1f}, {hi:+.1f}]"
        )
