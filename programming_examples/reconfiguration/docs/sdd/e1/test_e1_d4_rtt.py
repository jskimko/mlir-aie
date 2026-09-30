#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""e1_d4_rtt.py: the term decomposition against the model's own form, the arm-type parser, the paired-diff guard, and the report on
the committed data (structure and internal consistency, not the numbers)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import e1_d4_rtt as D  # noqa: E402
import model_fit as mf  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
K = {"floor": 0.0, "rtt": -0.25, "issue_epoch": 1.0, "lane_rate": 0.001, "bd": 0.2}


class Decomp(unittest.TestCase):
    def test_terms_sum_to_the_form_above_the_floor(self):
        x = {
            "epochs": [(1, 8, 1873), (1, 8, 12), (1, 4, 5000), (2, 2, 100)],
            "bd_writes": 100,
            "awaits_crit": 5,
        }
        d = D.decomp(K, x)
        self.assertAlmostEqual(d["total"], mf.form_epoch_issue(K, x))
        self.assertAlmostEqual(d["rtt"], -0.25 * 5)
        self.assertAlmostEqual(d["bd"], 20.0)
        # epoch 1: issue 7 vs lane 1.873 -> issue; epoch 3: issue 3 vs lane 5.0 -> lane
        self.assertAlmostEqual(d["issue"], 7 + 7 + 1)
        self.assertAlmostEqual(d["lane"], 5.0)
        self.assertEqual((d["awaits"], d["epochs"]), (5, 4))

    def test_each_split_epoch_repays_the_other_lanes_issue(self):
        one = {"epochs": [(1, 8, 10)], "bd_writes": 0, "awaits_crit": 1}
        four = {"epochs": [(1, 8, 10)] * 4, "bd_writes": 0, "awaits_crit": 4}
        step = D.decomp(K, four)["total"] - D.decomp(K, one)["total"]
        self.assertAlmostEqual(step, 3 * (7 * 1.0 + -0.25))

    def test_arm_decomp_is_the_median_over_entries(self):
        a = {
            "xs": [
                {"epochs": [(1, 8, 0)], "bd_writes": 10, "awaits_crit": 1},
                {"epochs": [(1, 8, 0)], "bd_writes": 20, "awaits_crit": 1},
                {"epochs": [(1, 8, 0)], "bd_writes": 30, "awaits_crit": 1},
            ]
        }
        self.assertAlmostEqual(D.arm_decomp(K, a)["bd"], 0.2 * 20)


class Small(unittest.TestCase):
    def test_dtype(self):
        self.assertEqual(D.dtype("c6_R2_w2s2_P0"), "w2s2")
        self.assertEqual(D.dtype("c6_R2_w2_P1600"), "w2")
        self.assertEqual(D.dtype("c6_mm_col"), "col")

    def test_corr(self):
        self.assertAlmostEqual(D.corr([1, 2, 3], [2, 4, 6]), 1.0)
        self.assertAlmostEqual(D.corr([1, 2, 3], [3, 2, 1]), -1.0)
        self.assertNotEqual(
            D.corr([1, 1, 1], [1, 2, 3]), D.corr([1, 1, 1], [1, 2, 3])
        )  # nan

    def test_paired_diff_absent_raw_data(self):
        self.assertIsNone(D.paired_diff("e1_no_such_tag", "a", "b"))
        self.assertIn("absent", D.fmt_pd(None))


class Committed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c0 = json.load(open(os.path.join(HERE, "c0_constants.json")))
        cls.spec = json.load(open(os.path.join(HERE, "c0_profile_spec.json")))

    def test_constants_section_lists_every_constant_with_its_ci(self):
        t = "\n".join(D.constants_section(self.c0, self.spec))
        for n in (
            "rtt ",
            "rtt_waves",
            "rtt_x3b",
            "reset",
            "bd ",
            "K ",
            "lane_rate",
            "issue ",
            "issue_epoch",
            "floor",
        ):
            self.assertIn("\n" + n, "\n" + t)
        self.assertIn("-0.2375", t)
        self.assertIn("YES: a_e*rtt", t)

    def test_source_labels_come_from_the_spec(self):
        s = D.source_labels(self.spec)
        self.assertIn("rtt_fl - rtt_nop", s["rtt"])
        self.assertIn("mf2_k8_P0", s["rtt_x3b"])
        self.assertIn("pw4", s["rtt_waves"])

    def test_c6_counts_span_two_to_four_awaits(self):
        rows = D.c6_count_rows()
        aw = {r[1] for r in rows}
        self.assertEqual((min(aw), max(aw)), (2, 4))
        self.assertEqual({r[1] for r in rows if D.dtype(r[0]) == "w2"}, {4})
        self.assertEqual({r[1] for r in rows if D.dtype(r[0]) == "w4s2"}, {3})
        # every critical await is one epoch on these arms
        self.assertTrue(all(r[1] == r[3] for r in rows))

    def test_report_runs_and_the_split_arms_vary_awaits_not_bd(self):
        L, ctx, _spec = D.report()
        text = "\n".join(L)
        for h in (
            "1. THE PROFILED CONSTANTS",
            "2. WHICH AWAIT TERM",
            "3. ARMS THAT VARY THE AWAITS",
            "3b. drop-one",
            "3c. measured paired",
        ):
            self.assertIn(h, text)
        ps8 = D.arm_decomp(ctx["k0"], ctx["by1"]["ps8"]["arm"])
        p = D.arm_decomp(ctx["k0"], ctx["by1"]["p"]["arm"])
        self.assertEqual(ps8["awaits"] - p["awaits"], 13)
        self.assertEqual(ps8["bd_writes"], p["bd_writes"])
        self.assertAlmostEqual(ps8["bd"], p["bd"])
        # the model's step per extra await is the issue term (7*issue_epoch) less |rtt|, and the rtt part is the X5 value
        step = (ps8["total"] - p["total"]) / 13
        self.assertAlmostEqual(
            step, 7 * ctx["k0"]["issue_epoch"] + ctx["k0"]["rtt"], places=6
        )
        # dropping rtt on the split arms moves the median error by less than 3 points; dropping issue by more than 20
        d = next(v for n, v in ctx["drop"].items() if n.startswith("C "))
        self.assertLess(abs(d["rtt"][0] - d["full"][0]), 0.03)
        self.assertGreater(d["issue"][0] - d["full"][0], 0.20)


if __name__ == "__main__":
    unittest.main()
