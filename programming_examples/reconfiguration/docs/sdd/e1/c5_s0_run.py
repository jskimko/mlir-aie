#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""S0 driver: the rung 04 port (master/slave config) teardown falsifier (rule-slot half not exercised by the probe) (the `04 c5_r04*` lines of c5_falsifiers.txt).

  c5_s0_run.py [--tag T] [--lines F]
validate before; the six defaults (validate only around the whole group); then the probe cells in NUM order 4, 8, 16, cp
before w32 within a NUM, each through c5b_run.one (validate before, ONE run redirected, never piped or interrupted, journal
since the start, validate after, once more on failure; twice failed = STOP, exit 2). A hang at NUM 4 fills that method's 8 and
16 as "wedge at 4" without running them. Never builds (c5a_run.run_cell). Table: $TMPDIR/e1c5b/<tag>_cells.txt.
"""

import argparse, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c5a_run as A  # noqa: E402
import c5b_run as B  # noqa: E402


def main(lines, tag):
    os.makedirs(B.TMP, exist_ok=True)
    cells = [c for c in B.parse(lines) if c[0] == "04"]
    de = [c for c in cells if "r04def" in c[1]]
    pr = [c for c in cells if "r04noport" in c[1]]
    with open(f"{B.TMP}/{tag}_cells.txt", "a") as out:
        if not B.health(tag, "pre_all", out) and not B.health(tag, "pre2_all", out):
            out.write("STOP: validate FAILED twice before the defaults\n")
            return 2
        for rung, cell, name, flags in de:
            log = f"{B.TMP}/{tag}_{cell}.log"
            rc, to, res = A.run_cell(rung, name, flags, log)
            k = A.classify(rc, to, res, log)
            out.write(
                f"{cell}\t{rung}\t{name}\trc={rc}\ttimeouts={to}\tresult={res}\t{k}\n"
            )
            out.flush()
            if k != "PASS":
                out.write(
                    f"default {cell} is {k}: stop (defaults must pass before any probe)\n"
                )
                ok = B.health(tag, f"post_{cell}", out) or B.health(
                    tag, f"post2_{cell}", out
                )
                return 2 if not ok else 1
        if not B.health(tag, "post_defaults", out) and not B.health(
            tag, "post2_defaults", out
        ):
            out.write("STOP: validate FAILED twice after the defaults\n")
            return 2
        wedged = set()
        for N in (4, 8, 16):
            for t in ("cp", "w32"):
                c = next(x for x in pr if x[1] == f"c5_r04noport_{t}_N{N}")
                rung, cell, name, flags = c
                if t in wedged:
                    out.write(f"{cell}\t{rung}\t{name}\twedge at 4 (not run)\n")
                    out.flush()
                    continue
                k, ok = B.one(rung, cell, name, flags, tag, out)
                if not ok or k == "NOTRUN":
                    return 2
                if N == 4 and k == "hang":
                    wedged.add(t)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lines", default=f"{HERE}/c5_falsifiers.txt")
    ap.add_argument("--tag", default="s0")
    a = ap.parse_args()
    sys.exit(main(a.lines, a.tag))
