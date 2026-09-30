#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""e1_model_report.py: scope, error statistics, the held-out spec subsets, the read-out parser, and the report on the
committed data (structure and internal consistency, not the numbers)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import e1_model_report as R  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def row(err, meas=100.0, floor=70.0, label="a"):
    pred = meas * (1 + err)
    return {
        "label": label,
        "pred": pred,
        "above": pred - floor,
        "floor": floor,
        "meas": meas,
        "err": err,
    }


class Scope(unittest.TestCase):
    def test_family(self):
        self.assertTrue(
            R.in_scope({"METHOD": "ctrlpkt", "PARALLEL": "1", "MERGE_ENABLE": "1"})
        )
        self.assertTrue(
            R.in_scope({"METHOD": "ctrlpkt", "PARALLEL_SHIMS": "1"})
        )  # rung 17 default
        for v in (
            {"METHOD": "fused_cp"},
            {"METHOD": "write32"},
            {"METHOD": "ctrlpkt", "PARALLEL": "0"},
            {"METHOD": "ctrlpkt", "PARALLEL": "1", "PROBE_COLSEQ": "1"},
            {"METHOD": "ctrlpkt", "PARALLEL_SHIMS": "0"},
        ):
            self.assertFalse(R.in_scope(v), v)


class Stats(unittest.TestCase):
    def test_median_worst_and_floor_subtracted(self):
        s = R.stats([row(0.02, label="x"), row(-0.06, label="y"), row(0.04, label="z")])
        self.assertAlmostEqual(s["med"], 0.04)
        self.assertAlmostEqual(s["worst"], 0.06)
        self.assertEqual(s["worst_label"], "y")
        # floor-subtracted: (pred - floor) against (meas - floor = 30): the same absolute error over a smaller number
        self.assertAlmostEqual(s["fs_worst"], 6.0 / 30.0)
        self.assertEqual((s["floor_lo"], s["floor_hi"]), (70.0, 70.0))
        self.assertIsNone(R.stats([]))
        self.assertIn("floor-subtracted", R.fmt_stats(s, "n"))


class Specs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = json.load(open(os.path.join(HERE, "c0_profile_spec.json")))
        cls.c0 = json.load(open(os.path.join(HERE, "c0_constants.json")))
        cls.r4, cls.c8 = R.make_specs(cls.full, cls.c0)

    def test_rows4_uses_rows4_labels_only_and_carries_bd(self):
        fed = R.fed_labels(self.r4)
        for labs in fed.values():
            self.assertFalse(
                [l for l in labs if "_R1_" in l or l.startswith(("bdlo", "bd_R2"))],
                labs,
            )
        self.assertNotIn("bd", self.r4)
        self.assertEqual(self.r4["fixed"]["bd"]["value"], self.c0["bd"]["value"])
        self.assertIn("CARRIED", self.r4["fixed"]["bd"]["source"])
        self.assertTrue(
            all(
                g.startswith(("18:R4", "17:R4")) or g == "18:default"
                for g in self.r4["floor"]
            )
        )
        self.assertEqual(len(fed["issue_epoch"]), 40)

    def test_cols8_uses_cols8_labels_only(self):
        fed = R.fed_labels(self.c8)
        self.assertNotIn("issue", self.c8)
        self.assertTrue(all("_C8_" in l for l in fed["issue_epoch"] + fed["knee"]))
        self.assertEqual(
            sorted(fed["bd"]), sorted(x[0] for x in self.full["bd"]["points"])
        )  # all three bd points are COLS=8

    def test_full_spec_untouched_and_committed_constants_are_not_c0(self):
        self.assertEqual(len(self.full["issue_epoch"]["points"]), 64)
        for n in ("rows4", "cols8"):
            k = json.load(open(os.path.join(HERE, f"c0_constants_{n}.json")))
            self.assertNotEqual(
                k["issue_epoch"]["value"], self.c0["issue_epoch"]["value"]
            )
            self.assertNotEqual(
                json.load(open(os.path.join(HERE, f"c0_profile_spec_{n}.json")))[
                    "notes"
                ],
                "",
            )


class Readout(unittest.TestCase):
    LINE = (
        "R2 P1600 | 112.2 103.3 114.9 104.7 115.3 101.7 108.6 103.3 | w4s2 | {w4s2, col, w8s2} | w8s2 | tie | "
        "-0.9 [-1.7, +0.6] (negative: tie) (tie) | +0.6 [-1.9, +2.5] | +0.9 [-0.6, +1.7] | +3.3 [-0.6, +5.4] | -0.5 [-2.4, +0.6]"
    )

    def test_parse(self):
        import tempfile

        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        f.write(
            "# header\n"
            + self.LINE
            + "\nmm mm | 133.5 130.4 123.3 121.5 123.3 119.5 121.3 119.0 | w8s2 | {w8s2, w4s2} | w8s2 | exact | 0 (exact) | 9.9 | 1 | 2 | 3\n"
        )
        f.close()
        ro = R.parse_readout(f.name)
        self.assertEqual([r["point"] for r in ro], ["R2 P1600", "mm mm"])
        self.assertEqual(ro[0]["fset"], ["w4s2", "col", "w8s2"])
        self.assertEqual(
            (ro[0]["acc"], ro[0]["pick"], ro[0]["minarm"]), ("tie", "w8s2", "w4s2")
        )
        self.assertAlmostEqual(ro[0]["meas"]["w4s2"], 101.7)
        os.unlink(f.name)


def in_scope_ok(r):
    return r["scope"]


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, cls.picks = R.report()

    def test_sections_in_order_and_llama_row(self):
        idx = [
            self.text.index(h)
            for h in (
                "## 1a.",
                "## 1b.",
                "## 1c.",
                "## 1d.",
                "## 1e.",
                "## 1f.",
                "\n2. PICK",
                "\n3. FIT",
                "\n4. DROP-ONE-TERM",
            )
        ]
        self.assertEqual(idx, sorted(idx))
        self.assertNotIn("pending C4", self.text)
        self.assertIn(
            "the model's multicast saving CPR-G -> CPR-M1 is 148 us/token", self.text
        )
        self.assertIn("The fit is the 27 of the 127", self.text)

    def test_pick_reads_as_c6_and_c7bg_reported_and_agrees_with_the_model(self):
        (c6, m6), (cg, mg) = self.picks["c6"], self.picks["c7bg"]
        self.assertEqual(sum(c6.values()), 9)
        self.assertEqual(sum(cg.values()), 9)
        self.assertNotIn(
            "DISAGREES", self.text
        )  # the recomputed argmin equals the pick in the result files

    def test_set_1e_membership_is_modeled_in_scope_arms_not_in_overlap(self):
        per, shared, held = R.c13_sets()
        ov = {
            l.split("\t")[0]
            for l in open(R.OVERLAP).read().splitlines()
            if l.strip() and not l.startswith("#")
        }
        exp = {
            (c, r["label"])
            for c, rr in per.items()
            for r in rr
            if in_scope_ok(r) and r["label"] not in ov
        }
        self.assertEqual({(r["camp"], r["label"]) for r in held}, exp)
        self.assertEqual(len(held), 76)
        self.assertFalse({r["label"] for r in held} & {r["label"] for r in shared})
        self.assertTrue(all(R.in_scope(r["v"]) for r in held))
        self.assertIn("1e C1-C3 Micro held-out", self.text)
        self.assertIn("LEAK: bd carried from C0", self.text)

    def test_family(self):
        self.assertEqual(R.family({"CTRL_MCAST": "span"}), "CPR-M")
        self.assertEqual(R.family({"MERGE_ENABLE": "1"}), "CPR-G")
        self.assertEqual(R.family({"PARALLEL": "1"}), "CPR-P")
        self.assertEqual(R.family({"PROBE_SPLIT": "8"}), "probe (split/waves)")

    def test_out_of_scope_arms_never_counted(self):
        for lab in ("fcp", "user", "sser", "pcs"):
            self.assertNotIn(f"\n{lab} |", self.text)
        rows, _ = R.predict("c0_constants.json", "c1")
        self.assertTrue(
            any(not r["scope"] for r in rows)
        )  # they are measured, and excluded by scope
        self.assertFalse(
            any(
                r["scope"] for r in rows if r["label"] in ("fcp", "user", "sser", "pcs")
            )
        )

    def test_held_out_axes_use_their_own_constants_files(self):
        self.assertIn(
            "c0_constants_rows4.json / _cols8.json; c0_constants.json untouched",
            self.text,
        )

    def test_committed_report_is_current(self):
        p = os.path.join(HERE, "e1_model_report.txt")
        if os.path.exists(p):
            self.assertEqual(open(p).read(), self.text)


if __name__ == "__main__":
    unittest.main()
