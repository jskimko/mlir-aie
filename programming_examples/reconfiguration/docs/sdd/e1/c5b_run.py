#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 C5b driver: the wedge-prone lines of c5_falsifiers.txt and the D3 bare-leg probe (task 12 stage C5b).

  c5b_run.py c5 [--tag T]      unfold, mtiles, mergeids, pinoff, noautopkt (file order), counts 4/8/16; a hang at the first
                               count fills the rest of that probe as "wedge at 4" without running them
  c5b_run.py d3 [--tag T]      D3: the bare-leg probe builds at 2 and 4 columns, both schedules, stop at the first wedge
Per wedge-prone cell: validate (campaign.validate) before, ONE run (redirected, never piped or interrupted, no timeout of
ours: the harness ends a hang on its own), kernel journal since the run start, validate after (once more if it fails; if
it fails again STOP, exit 2). No build ever happens (c5a_run.run_cell: `make -o ../common/common.mk -o Makefile`).
Table: $TMPDIR/e1c5b/<tag>_cells.txt; raw logs beside it."""
import argparse, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c5a_run as A  # noqa: E402
campaign = A.campaign
# force-genflags / force-aiecc-flags are always-remade stamps: treat them as old as C5a's staleness check did
A.oldmk = lambda cmd: ("make -o force-genflags -o force-aiecc-flags -o ../common/common.mk -o Makefile " + cmd[5:]) if cmd.startswith("make ") else cmd

TMP = os.environ.get("TMPDIR", f"{campaign.ROOT}/tmp") + "/e1c5b"
GROUPS = ["unfold_cp", "mtiles_cp", "mergeids", "pinoff_cp", "noautopkt_cp"]


def journal(since, path):
    with open(path, "w") as f:
        subprocess.run(["journalctl", "-k", "--no-pager", "--since", since], stdout=f, stderr=subprocess.STDOUT)
    t = open(path, errors="replace").read()
    return [l for l in t.splitlines() if re.search(r"amdxdna|npu|aie2|TDR|timeout|hang|reset", l, re.I)]


def health(tag, label, out):
    p = f"{TMP}/{tag}_validate_{label}.log"
    ok = campaign.validate(p)
    out.write(f"validate {label}: {'PASSED' if ok else 'FAILED'}\n")
    out.flush()
    return ok


def one(rung, cell, name, flags, tag, out):
    """validate before, run once, journal, validate after. Returns (kind, health_ok)."""
    if not health(tag, f"pre_{cell}", out) and not health(tag, f"pre2_{cell}", out):
        out.write(f"STOP before {cell}: validate FAILED twice\n")
        return ("NOTRUN", False)
    since = time.strftime("%Y-%m-%d %H:%M:%S")
    log = f"{TMP}/{tag}_{cell}.log"
    rc, to, res = A.run_cell(rung, name, flags, log)
    k = A.classify(rc, to, res, log)
    jl = journal(since, f"{TMP}/{tag}_journal_{cell}.log")
    out.write(f"{cell}\t{rung}\t{name}\trc={rc}\ttimeouts={to}\tresult={res}\t{k}\tjournal_lines={len(jl)}\n")
    for l in jl[:12]:
        out.write(f"    journal: {l}\n")
    out.flush()
    ok = health(tag, f"post_{cell}", out) or health(tag, f"post2_{cell}", out)
    if not ok:
        out.write(f"STOP after {cell}: validate FAILED twice\n")
        out.flush()
    return (k, ok)


def parse(path):
    for line in open(path):
        line = line.strip()
        if not line or line.startswith("#") or "N/A" in line:
            continue
        body = line.split("#")[0].split()
        cell, name = body[1].split("@")
        yield body[0], cell, name, " ".join(body[2:])


def c5(lines, tag):
    os.makedirs(TMP, exist_ok=True)
    cells = list(parse(lines))
    with open(f"{TMP}/{tag}_cells.txt", "a") as out:
        for g in GROUPS:
            grp = [c for c in cells if re.match(rf"c5_{g}_[NI]\d+$", c[1])]
            wedged_first = False
            for i, (rung, cell, name, flags) in enumerate(grp):
                if wedged_first:
                    out.write(f"{cell}\t{rung}\t{name}\twedge at 4 (not run)\n")
                    out.flush()
                    continue
                k, ok = one(rung, cell, name, flags, tag, out)
                if not ok or k == "NOTRUN":
                    return 2
                if i == 0 and k == "hang":
                    wedged_first = True
    return 0


def d3(tag):
    os.makedirs(TMP, exist_ok=True)
    with open(f"{TMP}/{tag}_d3_cells.txt", "a") as out:
        for cols in (2, 4):
            for ps in (1, 0):
                name = f"d3_r18_c{cols}_bare_ps{ps}"
                flags = f"ROWS=4 COLS={cols} NUM=2 METHOD=ctrlpkt PARALLEL={ps} MERGE_ENABLE=1 TWO_INPUTS=1 PROBE_NORELAY=1"
                k, ok = one("18", f"d3_c{cols}_bare_ps{ps}", name, flags, tag, out)
                if not ok or k == "NOTRUN":
                    return 2
                if k == "hang":
                    out.write("first wedge: stop\n")
                    return 1
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["c5", "d3"])
    ap.add_argument("--lines", default=f"{HERE}/c5_falsifiers.txt")
    ap.add_argument("--tag", default="e1c5b")
    a = ap.parse_args()
    sys.exit(c5(a.lines, a.tag) if a.mode == "c5" else d3(a.tag))
