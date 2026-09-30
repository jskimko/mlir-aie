#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 C5a driver: the SAFE part of c5_falsifiers.txt (task 12 stage C5a).

  c5a_run.py orderings [--seeds 50] [--tag T]   the 50 random orderings on both transports (orderings.py)
  c5a_run.py cells <lines-file> [--tag T]       each non-comment line `<rung> <cell>@<builddir> <knobs>`, one run per
                                                cell, in file order; a hang stops the run (validate after)

No build ever happens: the build dirs were made at the campaign commit, and common.mk / the rung Makefiles were
touched afterwards only by the D2/D3 probe knobs (default off). `make -o force-genflags -o force-aiecc-flags -o ../common/common.mk -o Makefile` treats
those two as old, so the no-build pre-check stays quiet on a fresh dir and reports NOTRUN (== '==>') on a stale one.
The device command is `cd <builddir> && ./test.exe ...` from `make -n ... run`, redirected to a file, never piped
or interrupted. Outcome: PASS | mismatch <N> | hang (timeout / no completed check) | NOTRUN.
Raw logs: $TMPDIR/e1c5a/<tag>_<cell>.log; table: $TMPDIR/e1c5a/<tag>_cells.txt."""

import argparse, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(
    0,
    os.path.normpath(
        os.path.join(HERE, "..", "..", "..", "19-ctrl-multicast-bench", "tools")
    ),
)
import campaign  # noqa: E402
import orderings  # noqa: E402

RD = {
    "04": "04-switch-reconfig",
    "09": "09-circuit-reconfig",
    "11": "11-memtile-dma-reconfig",
    "17": "17-whole-array-matmul",
    "18": "18-reconfig-scaling",
    "19": "19-ctrl-multicast-bench",
    "20": "20-decode-union",
}
R = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
TMP = os.environ.get("TMPDIR", f"{campaign.ROOT}/tmp") + "/e1c5a"


def oldmk(cmd):
    return (
        "make -o force-genflags -o force-aiecc-flags -o ../common/common.mk -o Makefile "
        + cmd[5:]
        if cmd.startswith("make ")
        else cmd
    )


def run_cell(rung, name, flags, log, extra_env=None, run=subprocess.run):
    d = f"{R}/{RD[rung]}"
    pre = run(
        oldmk(f"make BUILDDIR={name} {flags} all"),
        shell=True,
        cwd=d,
        capture_output=True,
        text=True,
    )
    if pre.returncode or "==>" in pre.stdout + pre.stderr:
        return (3, -1, "NOTRUN")
    dry = run(
        oldmk(f"make -n BUILDDIR={name} {flags} run"),
        shell=True,
        cwd=d,
        capture_output=True,
        text=True,
    ).stdout
    cmd = next(
        (l for l in dry.splitlines() if "./test.exe" in l and not l.startswith("echo")),
        None,
    )
    if cmd is None:
        return (4, -1, "NOTRUN")
    cmd = re.sub(r"^cd [^ ]* && ", "", cmd)
    env = {**os.environ, **(extra_env or {})}
    with open(log, "w") as f:
        rc = run(
            cmd,
            shell=True,
            cwd=f"{d}/{name}",
            stdout=f,
            stderr=subprocess.STDOUT,
            env=env,
        ).returncode
    t = open(log, errors="replace").read()
    to = re.search(r"(\d+) timeouts", t)
    res = re.search(r"result=([A-Z]+)", t)
    return (rc, int(to.group(1)) if to else -1, res.group(1) if res else "NONE")


def classify(rc, to, res, log):
    if res == "NOTRUN":
        return "NOTRUN"
    if rc == 0 and to == 0 and res == "PASS":
        return "PASS"
    t = open(log, errors="replace").read()
    m = re.search(r"(\d+) mismatch\(es\)", t)
    if to == 0 and res == "FAIL" and m:
        return f"mismatch {m.group(1)}"
    return "hang"


def cells(path, tag):
    os.makedirs(TMP, exist_ok=True)
    out = f"{TMP}/{tag}_cells.txt"
    with open(out, "w") as o:
        for line in open(path):
            line = line.strip()
            if not line or line.startswith("#") or "N/A" in line:
                continue
            body = line.split("#")[0].split()
            rung, lab, flags = body[0], body[1], " ".join(body[2:])
            cell, name = lab.split("@")
            log = f"{TMP}/{tag}_{cell}.log"
            rc, to, res = run_cell(rung, name, flags, log)
            k = classify(rc, to, res, log)
            o.write(
                f"{cell}\t{rung}\t{name}\trc={rc}\ttimeouts={to}\tresult={res}\t{k}\n"
            )
            o.flush()
            if k in ("NOTRUN", "hang"):
                o.write(f"STOP at {cell}: {k}\n")
                if k == "hang":
                    v = campaign.validate(f"{TMP}/{tag}_validate_after_{cell}.log")
                    o.write(f"validate {'PASSED' if v else 'FAILED'}\n")
                return 1
    return 0


def order_arm(rung, name, flags, log, smp):
    seed = int(re.search(r"seed(\d+)\.log$", log).group(1))

    # runner: no-build make, HARNESS_ORDER_SEED on test.exe only
    def runner(cmd, **kw):
        if "./test.exe" in cmd and not cmd.startswith("make"):
            kw["env"] = {**os.environ, "HARNESS_ORDER_SEED": str(seed)}
        return subprocess.run(oldmk(cmd), **kw)

    return campaign.run_arm(rung, name, flags, log, smp, runner=runner)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["orderings", "cells"])
    ap.add_argument("lines", nargs="?")
    ap.add_argument("--seeds", type=int, default=50)
    ap.add_argument("--tag", default="e1c5a")
    a = ap.parse_args()
    if a.mode == "cells":
        sys.exit(cells(a.lines, a.tag))
    sys.exit(0 if orderings.run_orderings(a.seeds, a.tag, run_arm=order_arm) else 1)
