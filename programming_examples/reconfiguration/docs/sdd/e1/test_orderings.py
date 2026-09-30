#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of orderings.py with a fake run_arm (no device)."""

import os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import orderings as O

tmp = tempfile.mkdtemp()
os.environ["TMPDIR"] = tmp


def fake(result, ids=(3, 1, 2, 8, 5, 4, 7, 6), log_extra=""):
    def f(rung, name, flags, log, smp):
        open(log, "w").write(
            f"order pass=0 seed=1 ids={','.join(map(str, ids))}\n{log_extra}"
        )
        open(smp, "w").write(
            "pass instance stream us completed\n"
            + "".join(f"0 {i} run 1.0 1\n" for i in ids)
        )
        return result

    return f


def out():
    return open(f"{tmp}/e1/orderings_t.txt").read()


# pass: permutation matching samples
assert O.run_orderings(2, "t", run_arm=fake((0, 0, "PASS")), validate=None)
assert "ORDERINGS ctrlpkt pass=2/2 mismatch=0 hang=0" in out()
# identity order is refused
assert not O.run_orderings(
    1, "t", run_arm=fake((0, 0, "PASS"), ids=range(1, 9)), validate=None
)
assert "identity" in out()
# NOTRUN aborts, its own message, validate never called
called = []
assert not O.run_orderings(
    1, "t", run_arm=fake((3, -1, "NOTRUN")), validate=lambda p: called.append(p)
)
assert (
    "ABORT" in out()
    and "NOTRUN" in out()
    and not called
    and "hang" not in out().split("ABORT")[1]
)
# a mismatch needs result=FAIL and the text; it continues
assert (
    O.classify(
        1,
        0,
        "FAIL",
        _l := (open(f"{tmp}/m.log", "w").write("2 mismatch(es)\n") and f"{tmp}/m.log"),
    )
    == "mismatch"
)
assert O.classify(1, 0, "NONE", f"{tmp}/m.log") == "hang"
# a hang stops and validates
assert not O.run_orderings(
    3, "t", run_arm=fake((1, 1, "FAIL")), validate=lambda p: called.append(p) or True
)
assert called and "STOP" in out()
print("test_orderings: OK")
