#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Interleaved device campaign: every repetition runs each arm once, in a seeded
shuffled order; raw logs (and per-dispatch samples) are persisted for offline
parsing. Only a completed output mismatch gets one re-run, and a second failure
stops the campaign; a timeout, or a failure without a completed output check,
stops it at once with no re-run (a hung sync must not have work queued behind
it). An arm name is a bare builddir, or a label@builddir when one ELF is timed under
several labels (label keys the logs, samples and cp_<T>.txt lines; builddir is
what BUILDDIR= and the test.exe cwd use)."""

import argparse
import os
import random
import re
import subprocess

ROOT = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0"
RUNG = {
    "17": "17-whole-array-matmul",
    "18": "18-reconfig-scaling",
    "19": "19-ctrl-multicast-bench",
    "20": "20-decode-union",
}


def run_arm(rung, name, flags, log, smp, runner=subprocess.run):
    d = f"{ROOT}/mlir-aie/programming_examples/reconfiguration/{RUNG[rung]}"
    extra = f" SAMPLES={smp}" if smp else ""
    pre = runner(
        f"make BUILDDIR={name} {flags} all",
        shell=True,
        cwd=d,
        capture_output=True,
        text=True,
    )
    if pre.returncode or "==>" in pre.stdout + pre.stderr:
        return (3, -1, "NOTRUN")
    dry = runner(
        f"make -n BUILDDIR={name} {flags}{extra} run",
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
    with open(log, "w") as f:
        rc = runner(
            cmd, shell=True, cwd=f"{d}/{name}", stdout=f, stderr=subprocess.STDOUT
        ).returncode
    t = open(log, errors="replace").read()
    to = re.search(r"(\d+) timeouts", t)
    res = re.search(r"result=([A-Z]+)", t)
    return (rc, int(to.group(1)) if to else -1, res.group(1) if res else "NONE")


def validate(path, runner=subprocess.run):
    """xrt-smi validate --run gemm, stdout+stderr redirected to path (never piped);
    True when PASSED is in the file."""
    with open(path, "w") as f:
        runner(
            "xrt-smi validate --run gemm",
            shell=True,
            stdout=f,
            stderr=subprocess.STDOUT,
        )
    return "PASSED" in open(path, errors="replace").read()


def run_campaign(
    arms,
    reps,
    seed,
    tag,
    run_arm=run_arm,
    out=None,
    samples=False,
    tally=False,
    validate=None,
):
    tmp = os.environ.get("TMPDIR", f"{ROOT}/tmp")
    out = out or f"{tmp}/cp_{tag}.txt"
    counts = {}
    with open(out, "w") as o:
        if validate is not None and not validate(out + ".validate_pre.log"):
            o.write("STOP validate pre\n")
            return False
        for k in range(1, reps + 1):
            order = list(arms)
            random.Random(seed * 1000 + k).shuffle(order)
            for rung, name, flags in order:
                label, _, builddir = name.partition("@")
                builddir = builddir or label
                counts.setdefault(label, [0, 0])
                for t in (1,) if tally else (1, 2):
                    base = f"{tmp}/cp_{tag}_{label}_rep{k}_r{t}"
                    rc, to, res = run_arm(
                        rung,
                        builddir,
                        flags,
                        base + ".log",
                        base + ".samples" if samples else "",
                    )
                    o.write(
                        f"rep={k} {label} try={t} rc={rc} timeouts={to} "
                        f"result={res}\n"
                    )
                    o.flush()
                    if rc == 0 and to == 0 and res == "PASS":
                        counts[label][0] += 1
                        if t == 2:
                            o.write(f"rep={k} {label} INTERMITTENT\n")
                        break
                    log = base + ".log"
                    mism = (
                        os.path.exists(log)
                        and "mismatch(es)" in open(log, errors="replace").read()
                    )
                    if tally and mism and to == 0:
                        # a completed mismatch: discarded and counted, no re-run
                        o.write(f"rep={k} {label} FAIL discarded\n")
                        counts[label][1] += 1
                        o.flush()
                        break
                    if to != 0 or not mism:
                        # a timeout (hung sync) or a failure without a completed
                        # output check: never re-run
                        o.write(
                            f"STOP at rep={k} {label} (timeout or no completed "
                            "check: no re-run)\n"
                        )
                        return False
                    if t == 2:
                        o.write(f"STOP at rep={k} {label}\n")
                        return False
        # (a STOP above returns early, so validate post is skipped after a hang)
        if validate is not None:
            ok = validate(out + ".validate_post.log")
            o.write(f"validate post {'PASSED' if ok else 'FAILED'}\n")
        if tally:
            for label, (p, f) in counts.items():
                o.write(f"TALLY {label} pass={p} fail={f}\n")
        o.write("CAMPAIGN DONE\n")
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("arms")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--seed", type=int, default=24)
    ap.add_argument("--tag")
    ap.add_argument("--samples", action="store_true")
    ap.add_argument("--tally", action="store_true")
    ap.add_argument("--validate", action="store_true")
    a = ap.parse_args()
    arms = [
        tuple(l.split(None, 2)) + (("",) if len(l.split(None, 2)) == 2 else ())
        for l in open(a.arms).read().splitlines()
        if l.strip()
    ]
    raise SystemExit(
        0
        if run_campaign(
            arms,
            a.reps,
            a.seed,
            a.tag,
            samples=a.samples,
            tally=a.tally,
            validate=validate if a.validate else None,
        )
        else 1
    )
