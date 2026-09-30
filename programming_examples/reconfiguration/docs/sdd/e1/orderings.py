#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""E1 random-ordering falsifier (Table 1's orderings row). For seed 1..N and each
transport build (e1_sub_ctrlpkt, e1_sub_write32: rung 18 SUBSET=5 NUM=8, configs
5-8 on half the columns) run one pass of the 8 configs in the order
HARNESS_ORDER_SEED=seed permutes. Tallies PASS / mismatch / hang per transport:
a mismatch is counted and the sweep continues; a hang stops it (validate after).
Writes $TMPDIR/e1/orderings_<tag>.txt, one line per run plus a final
'ORDERINGS <transport> pass=P/N mismatch=M hang=H' line per transport.
Absence of failure is evidence, not proof.

Build first (same flags, no rebuild here; run_arm's guard reports NOTRUN):
  make SUBSET=5 NUM=8 METHOD=ctrlpkt PARALLEL=1 BUILDDIR=e1_sub_ctrlpkt
  make SUBSET=5 NUM=8 METHOD=write32 BUILDDIR=e1_sub_write32

  python3 orderings.py [--seeds 50] [--tag T]"""

import argparse
import os
import re
import subprocess
import sys

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import campaign

TRANSPORTS = {
    "ctrlpkt": "SUBSET=5 NUM=8 METHOD=ctrlpkt PARALLEL=1 WARMUP=0 ITERS=1",
    "write32": "SUBSET=5 NUM=8 METHOD=write32 WARMUP=0 ITERS=1",
}


def seeded_runner(seed, base=subprocess.run):
    """subprocess.run that puts HARNESS_ORDER_SEED into the environment of the
    test.exe command only (the make calls are left alone)."""

    def runner(cmd, **kw):
        if "./test.exe" in cmd and not cmd.startswith("make"):
            kw["env"] = {**os.environ, "HARNESS_ORDER_SEED": str(seed)}
        return base(cmd, **kw)

    return runner


def classify(rc, to, res, log):
    if res == "NOTRUN":  # missing build / unparsable dry run: nothing ran
        return "notrun"
    if rc == 0 and to == 0 and res == "PASS":
        return "pass"
    txt = open(log, errors="replace").read() if os.path.exists(log) else ""
    if to == 0 and res == "FAIL" and "mismatch(es)" in txt:
        return "mismatch"
    return "hang"  # a timeout, or a failure without a completed output check


def check_order(log, samples, steps=8):
    """The on-disk order record of one run: the log's `order pass=0 ...` line must
    be a permutation of 1..steps that is not 1..steps, and the samples file's
    run-stream instance sequence for pass 0 must equal it. Returns (ok, why)."""
    m = re.search(
        r"^order pass=0 seed=(\d+) ids=([\d,]+)$",
        open(log, errors="replace").read(),
        re.M,
    )
    if not m:
        return False, "no order line for pass 0"
    ids = [int(x) for x in m.group(2).split(",")]
    if sorted(ids) != list(range(1, steps + 1)):
        return False, f"not a permutation: {ids}"
    if ids == list(range(1, steps + 1)):
        return False, "identity order"
    seq = []
    for l in open(samples).read().splitlines()[1:]:
        f = l.split()
        if f[0] == "0" and f[2] == "run":
            seq.append(int(f[1]))
    if seq != ids:
        return False, f"samples order {seq} != log order {ids}"
    return True, ids


def run_orderings(
    seeds,
    tag,
    run_arm=campaign.run_arm,
    validate=campaign.validate,
    transports=None,
    first=1,
    iters=1,
):
    tmp = os.environ.get("TMPDIR", f"{campaign.ROOT}/tmp") + "/e1"
    os.makedirs(tmp, exist_ok=True)
    out = f"{tmp}/orderings_{tag}.txt"
    ok = True
    with open(out, "w") as o:
        for t, flags in TRANSPORTS.items():
            if transports and t not in transports:
                continue
            p = m = h = 0
            for s in range(first, first + seeds):
                log = f"{tmp}/orderings_{tag}_{t}_seed{s}.log"
                smp = f"{tmp}/orderings_{tag}_{t}_s{s}.samples"
                args = (
                    "18",
                    f"e1_sub_{t}",
                    flags.replace("ITERS=1", f"ITERS={iters}"),
                    log,
                    smp,
                )
                rc, to, res = (
                    run_arm(*args, runner=seeded_runner(s))
                    if run_arm is campaign.run_arm
                    else run_arm(*args)
                )
                k = classify(rc, to, res, log)
                o.write(f"seed={s} {t} rc={rc} timeouts={to} result={res} {k}\n")
                o.flush()
                if k == "notrun":
                    o.write(
                        f"ABORT seed={s} {t}: NOTRUN (build missing or stale; no validate)\n"
                    )
                    return False
                if k == "pass":
                    good, why = check_order(log, smp)
                    o.write(f"seed={s} {t} order {'ok' if good else 'BAD'} {why}\n")
                    o.flush()
                    if not good:
                        o.write(f"ABORT seed={s} {t}: order record failed\n")
                        return False
                    p += 1
                elif k == "mismatch":
                    m += 1
                else:
                    h += 1
                    o.write(f"STOP at seed={s} {t} (hang: no re-run)\n")
                    if validate is not None:
                        v = validate(f"{tmp}/validate_orderings_{tag}.log")
                        o.write(f"validate {'PASSED' if v else 'FAILED'}\n")
                    ok = False
                    break
            o.write(f"ORDERINGS {t} pass={p}/{seeds} mismatch={m} hang={h}\n")
            if not ok:
                break
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seeds", type=int, default=50)
    ap.add_argument("--tag", default="e1")
    ap.add_argument("--first", type=int, default=1, help="first seed")
    ap.add_argument("--iters", type=int, default=1)
    ap.add_argument("--transports", nargs="*", help="subset of ctrlpkt write32")
    a = ap.parse_args()
    sys.exit(
        0
        if run_orderings(
            a.seeds, a.tag, transports=a.transports, first=a.first, iters=a.iters
        )
        else 1
    )
