#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""c6_points.py: the paired-defined fastest set, pick accuracy and regret text, stage 1/2 on synthetic tables, and the
C6_PRED / C6_PICK_JSON environment parametrization."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import c6_points as cp  # noqa: E402

A, B, C = "c6_R2_w8s2_P0", "c6_R2_w4s2_P0", "c6_R2_off_P0"


class SetAccuracyRegret(unittest.TestCase):
    def test_set_is_min_plus_arms_whose_paired_ci_includes_zero(self):
        cons = {
            B: (0.5, -1.0, 2.0),
            C: (4.0, 1.0, 7.0),
            A: (-0.2, -0.2, 0.0),
        }  # a CI edge at 0 counts as including it
        self.assertEqual(cp.fastest_set("m", cons), ["m", B, A])  # sorted by label
        self.assertEqual(cp.fastest_set("m", {C: (4.0, 1.0, 7.0)}), ["m"])

    def test_accuracy_exact_tie_miss(self):
        fs = ["m", A]
        self.assertEqual(cp.accuracy("m", "m", fs), "exact")
        self.assertEqual(cp.accuracy(A, "m", fs), "tie")
        self.assertEqual(cp.accuracy(C, "m", fs), "miss")

    def test_regret_is_shown_as_computed_and_negative_is_labeled_a_tie(self):
        self.assertEqual(cp.regret_text("m", "m", "exact", None), "0 (exact)")
        self.assertEqual(
            cp.regret_text(A, "m", "tie", (2.9, -0.0, 6.2)), "+2.9 [-0.0, +6.2] (tie)"
        )
        self.assertEqual(
            cp.regret_text(A, "m", "tie", (-1.6, -2.7, 3.6)),
            "-1.6 [-2.7, +3.6] (negative: tie) (tie)",
        )
        self.assertEqual(
            cp.regret_text(C, "m", "miss", (6.5, 4.0, 9.7)), "+6.5 [+4.0, +9.7] (miss)"
        )


def synthetic_levels(fast="w4s2"):
    """R2 P0..: every delivery 110 us, the chosen one 100; other points flat"""
    lines = []
    for pt in cp.PTS:
        for d in cp.DEL:
            lines.append(
                f"{cp.label(pt, d):28s} n= 20 median {100.0 if d == fast else 110.0:9.2f} [99.00,111.00]"
            )
    return "\n".join(lines) + "\n"


def synthetic_preds(pick="w8s2"):
    return "label\tabove_floor_us\n" + "".join(
        f"{cp.label(pt, d)}\t{1.0 if d == pick else 5.0}\n"
        for pt in cp.PTS
        for d in cp.DEL
    )


def fake_contrasts(spec, ci):
    """e1_analyze's output lines for a stage-1 spec, every contrast with the same (median, lo, hi)"""
    return "".join(
        f"{n:28s} n= 20 {ci[0]:+8.1f} [{ci[1]:+.1f}, {ci[2]:+.1f}]\n"
        for n, _, _ in spec["diff"]
    )


class Stages(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.raw = os.path.join(self.d, "raw.txt")
        with open(self.raw, "w") as f:
            f.write(synthetic_levels())
        self.pred = os.path.join(self.d, "pred.txt")
        with open(self.pred, "w") as f:
            f.write(synthetic_preds())

    def test_stage1_spec_and_info(self):
        spec, info = cp.stage1(cp.levels(self.raw), cp.preds(self.pred))
        pt = ("R2", "P0")
        self.assertEqual(info[pt], (cp.label(pt, "w4s2"), cp.label(pt, "w8s2")))
        names = [n for n, _, _ in spec["diff"] if n.startswith("R2 P0:")]
        self.assertEqual(
            sorted(names),
            sorted(
                [f"R2 P0: {d}-min" for d in cp.DEL if d != "w4s2"]
                + ["R2 P0: w4s2-w8s2", "R2 P0: w2s2-w8s2", "R2 P0: w8s2-col"]
            ),
        )
        self.assertTrue(all(x.startswith("c6_mm_") for x in spec["num1"]))

    def test_stage2_counts_a_tie_and_a_miss(self):
        lv = cp.levels(self.raw)
        spec, info = cp.stage1(lv, cp.preds(self.pred))
        res = os.path.join(self.d, "res.txt")
        with open(
            res, "w"
        ) as f:  # every contrast includes 0: all arms in the set, the pick is a tie
            f.write(fake_contrasts(spec, (1.0, -1.0, 2.0)))
        out = "\n".join(cp.stage2(lv, info, cp.parse_diffs(res)))
        self.assertIn("exact 0, tie 9, miss 0", out)
        self.assertIn("column is in the fastest set at 9/9", out)
        with open(
            res, "w"
        ) as f:  # every contrast excludes 0 (arm slower): the set is just the minimum, the pick a miss
            f.write(fake_contrasts(spec, (5.0, 2.0, 8.0)))
        out = "\n".join(cp.stage2(lv, info, cp.parse_diffs(res)))
        self.assertIn("exact 0, tie 0, miss 9", out)
        self.assertIn(
            "significantly slower than the minimum-median arm (never in the set) at 9/9",
            out,
        )

    def test_env_parametrization(self):
        spec_path = os.path.join(self.d, "out.json")
        env = dict(os.environ, C6_PRED=self.pred, C6_PICK_JSON=spec_path)
        r = subprocess.run(
            [sys.executable, os.path.join(HERE, "c6_points.py"), "stage1", self.raw],
            env=env,
            capture_output=True,
            text=True,
            cwd=self.d,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(
            os.path.exists(spec_path)
        )  # written where C6_PICK_JSON says, not into the default name
        self.assertFalse(os.path.exists(os.path.join(self.d, "contrasts_c6_pick.json")))
        self.assertIn(
            "pick c6_R2_w8s2_P0", r.stdout
        )  # the pick came from the C6_PRED file (w8s2 cheapest there)
        self.assertEqual(json.load(open(spec_path))["levels"][0][:3], "c6_")


if __name__ == "__main__":
    unittest.main()
