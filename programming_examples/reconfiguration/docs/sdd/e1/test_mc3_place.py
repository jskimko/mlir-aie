#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of mc3_place.py on synthetic arm_counts --json input (no builds)."""

import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mc3_place as M

KNEE = {"K": 4000, "K_lo": 3000, "K_hi": 5000, "slope": 0.001}


def counts(tmp, name, lanes, bds):
    rows = [{"kind": "init", "entry": "init", "bd_writes": 0}]
    rows += [
        {"kind": "entry", "entry": f"c{i}", "max_lane_words": w, "bd_writes": b}
        for i, (w, b) in enumerate(zip(lanes, bds))
    ]
    rows.append(
        {"kind": "entry", "entry": "nop", "bd_writes": 0}
    )  # no control payload: skipped
    p = os.path.join(tmp, name + ".json")
    json.dump({"rows": rows}, open(p, "w"))
    return p


class MC3(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_above_knee_prediction_and_histogram(self):
        off = counts(self.tmp, "off", [2000, 4500, 9000], [10, 10, 10])
        col = counts(self.tmp, "col", [1000, 1500, 3000], [8, 8, 8])
        t, pred, case = M.place("w", M.entries(off), M.entries(col), KNEE, None, 0.22)
        # hinge words: off 500 + 5000 = 5500, column 0 -> 5.5 us; BD 6 x 0.22 = 1.32 us
        self.assertAlmostEqual(pred, -(5.5 + 1.32))
        self.assertIn("off     histogram: below K_lo 1 | CI band 1 | above K_hi 1", t)
        self.assertIn("column  histogram: below K_lo 2 | CI band 1 | above K_hi 0", t)
        self.assertIn("above K: 2 configurations, 5500 words above K", t)
        self.assertIn("(no measured saving given)", case)

    def test_small_measured_saving_is_the_overlap_case(self):
        off = counts(self.tmp, "off", [9000], [10])
        col = counts(self.tmp, "col", [1000], [10])
        _t, pred, case = M.place(
            "w", M.entries(off), M.entries(col), KNEE, None, 0.22, (-1.0, -2.0, -0.1)
        )
        self.assertAlmostEqual(pred, -5.0)
        self.assertIn("overlap hypothesis gains", case)

    def test_below_knee_case(self):
        off = counts(self.tmp, "off", [2000, 2500], [4, 4])
        col = counts(self.tmp, "col", [800, 900], [4, 4])
        _t, pred, case = M.place("w", M.entries(off), M.entries(col), KNEE, None, 0.22)
        self.assertEqual(pred, 0.0)
        self.assertTrue(case.startswith("below the knee"))

    def test_fit_prices_override_knee(self):
        fit = {
            "terms": ["awaits_crit", "lane_hinge", "bd_writes"],
            "K": 1000,
            "beta": {"awaits_crit": 5.0, "lane_hinge": 0.002, "bd_writes": 0.5},
        }
        off = counts(self.tmp, "off", [3000], [10])
        col = counts(self.tmp, "col", [1500], [6])
        _t, pred, _c = M.place("w", M.entries(off), M.entries(col), KNEE, fit, 0.22)
        self.assertAlmostEqual(pred, -(0.002 * 1500 + 0.5 * 4))

    def test_mismatched_entries_refused(self):
        off = counts(self.tmp, "off", [3000, 1], [1, 1])
        col = counts(self.tmp, "col", [3000], [1])
        with self.assertRaises(SystemExit):
            M.place("w", M.entries(off), M.entries(col), KNEE, None, 0.22)

    def test_cli(self):
        k = os.path.join(self.tmp, "knee.json")
        json.dump(KNEE, open(k, "w"))
        off = counts(self.tmp, "off", [9000], [10])
        col = counts(self.tmp, "col", [1000], [10])
        out = os.path.join(self.tmp, "o.txt")
        M.main(
            [
                "--knee",
                k,
                "--pair",
                "llama",
                off,
                col,
                "--measured",
                "llama=-102,-164,-12",
                "--out",
                out,
            ]
        )
        self.assertIn("measured saving: -102.0 us [-164.0, -12.0]", open(out).read())


if __name__ == "__main__":
    unittest.main()
