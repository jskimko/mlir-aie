#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of e1_analyze.py on synthetic campaign files (no device)."""

import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import e1_analyze as A


def write(tmp, tag, levels, num=8):
    """levels: {label: {rep: us}}; one PASS line and one samples file per (rep, label)."""
    lines = []
    for label, reps in levels.items():
        for k, us in reps.items():
            lines.append(f"rep={k} {label} try=1 rc=0 result=PASS")
            with open(f"{tmp}/cp_{tag}_{label}_rep{k}_r1.samples", "w") as f:
                f.write("pass instance stream us completed\n-1 0 init 999.0 1\n")
                for p in range(3):
                    for c in range(1, num + 1):
                        f.write(
                            f"{p} {c} run {us + (50.0 if c == 1 and num > 1 else 0.0)} 1\n"
                        )
    open(f"{tmp}/cp_{tag}.txt", "w").write("\n".join(lines) + "\n")


class E1Analyze(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_num1_uses_config_1(self):
        write(self.tmp, "t", {"n1": {1: 10.0, 2: 10.0}}, num=1)
        out = A.run("t", {"levels": ["n1"], "num1": ["n1"]}, self.tmp)
        self.assertIn("median     10.00", out)
        # not declared NUM=1: no silent fallback to config 1
        self.assertIn(
            "n1                           no data",
            A.run("t", {"levels": ["n1"]}, self.tmp),
        )

    def test_config_1_excluded_when_num_gt_1(self):
        write(self.tmp, "t", {"a": {1: 20.0, 2: 20.0}})
        self.assertIn("median     20.00", A.run("t", {"levels": ["a"]}, self.tmp))

    def test_slope_and_slope_diff(self):
        xs = [1, 2, 4, 8]
        lv = {}
        for x in xs:
            lv[f"a{x}"] = {k: 100.0 + 5.0 * x + k for k in range(1, 6)}
            lv[f"b{x}"] = {k: 50.0 + 2.0 * x for k in range(1, 6)}
        write(self.tmp, "t", lv)
        spec = {
            "slope": [["sa", xs, [f"a{x}" for x in xs]]],
            "slope_diff": [["a-b", xs, [f"a{x}" for x in xs], [f"b{x}" for x in xs]]],
        }
        out = A.run("t", spec, self.tmp)
        self.assertIn(
            "sa                           n=  5    +5.000 [+5.000, +5.000]", out
        )
        self.assertIn(
            "a-b                          n=  5    +3.000 [+3.000, +3.000]", out
        )

    def test_first_excl0(self):
        lv = {}
        for x, gap in ((0, 0.0), (100, 0.0), (200, -4.0), (400, -9.0)):
            lv[f"off{x}"] = {k: 100.0 + (k % 3) for k in range(1, 11)}
            lv[f"col{x}"] = {
                k: 100.0 + gap + (k % 3) * (1 if gap else 1) for k in range(1, 11)
            }
        # x=0/100: a-b is 0 in every rep (CI [0,0] does not exclude 0)
        write(self.tmp, "t", lv)
        pts = [[x, f"col{x}", f"off{x}"] for x in (400, 0, 200, 100)]
        out = A.run("t", {"first_excl0": [["R4", pts]]}, self.tmp)
        self.assertIn("R4                           200 (-4.0", out)

    def test_init_dispatch_alias(self):
        write(self.tmp, "t", {"w": {1: 20.0, 2: 20.0}})
        for k, v in ((1, 190), (2, 210)):
            with open(f"{self.tmp}/cp_t_w_rep{k}_r1.log", "w") as f:
                f.write(f"METRICS nums=8 init_dispatch_us={v} result=PASS\n")
        out = A.run(
            "t", {"levels": ["r"], "init_dispatch": {"r": "w"}}, self.tmp
        )
        self.assertIn("median    200.00", out)


if __name__ == "__main__":
    unittest.main()
