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
    if rc == 0 and to == 0 and res == "PASS":
        return "pass"
    txt = open(log, errors="replace").read() if os.path.exists(log) else ""
    if to == 0 and "mismatch(es)" in txt:
        return "mismatch"
    return "hang"  # a timeout, or a failure without a completed output check


def run_orderings(seeds, tag, run_arm=campaign.run_arm, validate=campaign.validate):
    tmp = os.environ.get("TMPDIR", f"{campaign.ROOT}/tmp") + "/e1"
    os.makedirs(tmp, exist_ok=True)
    out = f"{tmp}/orderings_{tag}.txt"
    ok = True
    with open(out, "w") as o:
        for t, flags in TRANSPORTS.items():
            p = m = h = 0
            for s in range(1, seeds + 1):
                log = f"{tmp}/orderings_{tag}_{t}_seed{s}.log"
                rc, to, res = run_arm(
                    "18", f"e1_sub_{t}", flags, log, "", runner=seeded_runner(s)
                ) if run_arm is campaign.run_arm else run_arm(
                    "18", f"e1_sub_{t}", flags, log, ""
                )
                k = classify(rc, to, res, log)
                o.write(f"seed={s} {t} rc={rc} timeouts={to} result={res} {k}\n")
                o.flush()
                if k == "pass":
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
    a = ap.parse_args()
    sys.exit(0 if run_orderings(a.seeds, a.tag) else 1)
