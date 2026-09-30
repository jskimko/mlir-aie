#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of e1_profile.py on synthetic campaign samples (cp_<tag>.txt + per-rep .samples/.log files)."""

import json
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import e1_profile as P  # noqa: E402

TAG = "c0t"
REPS = 12


def campaign(levels, reset_label=None, noise=0.2):
    """A synthetic campaign: levels = {label: us}; each rep's samples are the level + small noise per config."""
    d = tempfile.mkdtemp()
    r = random.Random(7)
    lines = []
    for k in range(1, REPS + 1):
        for lab, y in levels.items():
            lines.append(f"rep={k} {lab} try=1 rc=0 timeouts=0 result=PASS")
            base = f"{d}/cp_{TAG}_{lab}_rep{k}_r1"
            with open(base + ".samples", "w") as f:
                f.write("pass instance stream us completed\n-1 0 init 41000.0 1\n")
                for p in range(3):
                    for c in range(1, 5):
                        f.write(f"{p} {c} run {y + r.uniform(-noise, noise):.6f} 1\n")
            with open(base + ".log", "w") as f:
                disp = 180 + (k % 3) if lab == reset_label else 0
                f.write(f"METRICS nums=4 init_dispatch_us={disp} result=PASS\n")
    open(f"{d}/cp_{TAG}.txt", "w").write("\n".join(lines) + "\n")
    return d


def knee_level(w):
    return 100.0 + 0.01 * max(0, w - 2000)


LEVELS = {"rtt_fl": 66.0, "rtt_nop": 60.0, "fl": 55.0, "fl_r2": 50.0, "w32": 300.0}
LEVELS.update({f"w{W}": 100 + 5.5 * W for W in (1, 2, 4)})
# X4: floor grows with columns (1.5/col) and BD writes too (20/col); the model's issue is the 2.0 left
LEVELS.update({f"flC{C}": 50 + 1.5 * C for C in (1, 2, 4, 8)})
LEVELS.update(
    {f"C{C}": 50 + 1.5 * C + 7 + 2.0 * C + 0.2 * 20 * C for C in (1, 2, 4, 8)}
)
# matched-words arms at ROWS 1/2/4 (their own floors), BD writes 40/80/160
BDP = [
    ("bdR1", "flR1", 40, 40.0),
    ("bdR2", "flR2", 80, 45.0),
    ("bdR4", "flR4", 160, 55.0),
]
for lab, fl, b, f in BDP:
    LEVELS[fl] = f
    LEVELS[lab] = f + 30 + 0.2 * b
KW = [0, 500, 1000, 1500, 2000, 3000, 4000, 6000, 8000]
LEVELS.update({f"P{w}": knee_level(w) for w in KW})
LEVELS["kfl"] = 100.0

SPEC = {
    "rtt": ["rtt_fl", "rtt_nop"],
    "rtt_waves": [[1, 2, 4], ["w1", "w2", "w4"]],
    "reset": "w32",
    "knee": {"floor": "kfl", "points": [[f"P{w}", w] for w in KW]},
    "issue": {"points": [[f"C{C}", f"flC{C}", C, 20 * C] for C in (1, 2, 4, 8)]},
    "bd": {"points": [[lab, fl, b] for lab, fl, b, _f in BDP]},
    "floor": {"18:default": "fl", "18:R2C8": "fl_r2"},
}


class Profile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = campaign(LEVELS, reset_label="w32")
        cls.k = P.profile(TAG, SPEC, cls.tmp)

    def near(self, name, want, tol, key=None):
        c = self.k[name] if key is None else self.k[name][key]
        self.assertAlmostEqual(c["value"], want, delta=tol)
        lo, hi = c["ci"]
        self.assertLessEqual(lo, c["value"])
        self.assertGreaterEqual(hi, c["value"])

    def test_round_trip_and_readings(self):
        self.near("rtt", 6.0, 0.2)
        self.near("rtt_waves", 5.5, 0.2)

    def test_reset_is_init_dispatch(self):
        self.near("reset", 181.0, 1.0)

    def test_knee_and_lane_rate(self):
        self.near("K", 2000, 300)
        self.near("lane_rate", 0.01, 0.001)

    def test_issue_and_bd_slopes(self):
        self.near("issue", 2.0, 0.1)
        self.near("bd", 0.2, 0.02)

    def test_floor_per_geometry(self):
        self.near("floor", 55.0, 0.2, key="18:default")
        self.near("floor", 50.0, 0.2, key="18:R2C8")

    def test_spec_order_is_enforced(self):
        with self.assertRaisesRegex(ValueError, "needs"):
            P.profile(TAG, {"issue": SPEC["issue"]}, self.tmp)

    def test_constants_load_in_model_fit(self):
        import model_fit as mf

        k = mf.load_constants(json.loads(json.dumps(self.k)))
        self.assertAlmostEqual(mf.consts_for(k, "18:R4C8")["floor"], 55.0, delta=0.2)
        self.assertAlmostEqual(k["rtt"], 6.0, delta=0.2)
        self.assertIn("lane_rate", k)

    def test_text_names_each_constant_with_ci(self):
        t = P.text(self.k)
        for n in (
            "rtt",
            "rtt_waves",
            "reset",
            "K",
            "lane_rate",
            "issue",
            "bd",
            "floor[18:default]",
            "floor[18:R2C8]",
        ):
            self.assertRegex(
                t, rf"(?m)^{__import__('re').escape(n)}\s+\S+ +\[\S+, \S+\]"
            )

    def test_missing_label_is_an_error(self):
        with self.assertRaises(ValueError):
            P.profile(TAG, {"rtt": ["rtt_fl", "nope"]}, self.tmp)


class RttFallback(unittest.TestCase):
    def test_fallback_only_when_x5_ci_includes_zero(self):
        lv = dict(LEVELS, rtt_fl=60.0)  # rtt_fl - rtt_nop = 0
        tmp = campaign(lv, reset_label="w32")
        spec = {"rtt": SPEC["rtt"], "rtt_waves": SPEC["rtt_waves"]}
        k = P.profile(TAG, spec, tmp, rtt_fallback="rtt_waves")
        self.assertAlmostEqual(k["rtt"]["value"], 5.5, delta=0.2)
        self.assertAlmostEqual(k["rtt_x5"]["value"], 0.0, delta=0.3)
        self.assertIn("X5 paired CI includes 0", k["rtt"]["source"])
        # an X5 round trip resolved from 0 is kept; no fallback flag keeps X5 as is
        k2 = P.profile(
            TAG, spec, campaign(LEVELS, reset_label="w32"), rtt_fallback="rtt_waves"
        )
        self.assertAlmostEqual(k2["rtt"]["value"], 6.0, delta=0.2)
        self.assertNotIn("rtt_x5", k2)
        k3 = P.profile(TAG, spec, tmp)
        self.assertNotIn("rtt_x5", k3)


class FixedConstants(unittest.TestCase):
    def test_fixed_is_carried_and_profiled_value_wins(self):
        tmp = campaign(LEVELS, reset_label="w32")
        fx = {"value": 0.5, "ci": [0.4, 0.6], "n": 7, "source": "carried"}
        k = P.profile(TAG, {"fixed": {"bd": fx, "K": fx}, "reset": "w32"}, tmp)
        self.assertEqual(k["bd"], fx)  # no bd in the spec: carried as given
        self.assertIsNot(k["bd"], fx)
        self.assertIn("reset", k)
        k2 = P.profile(TAG, {"fixed": {"bd": fx}, "bd": SPEC["bd"]}, tmp)
        self.assertAlmostEqual(
            k2["bd"]["value"], 0.2, delta=0.01
        )  # a spec-profiled constant overwrites it


# MF-1: the epoch form at COLS 1/2/4/8, issue_epoch 1.2, rtt 6, lane rate 0.01, bd 0.2, floor 60
IE = 1.2


def mf1_epochs(n):
    return [[1, n, 300], [1, n, 1500], [2, 1, 3]]


def mf1_level(n):
    eps = mf1_epochs(n)
    return (
        60
        + 0.2 * 10 * n
        + sum(a * 6.0 + max((m - 1) * IE, 0.01 * w) for a, m, w in eps)
    )


KN1, KN4 = [500, 1000, 1500], [2000, 3000, 4000, 6000, 8000]


class Exact(unittest.TestCase):
    """Noise-free samples: the floor-paired, BD-net slopes and the epoch fit recover the constants exactly."""

    @classmethod
    def setUpClass(cls):
        lv = dict(LEVELS)
        lv["flE"] = 60.0
        lv.update({f"E{n}": mf1_level(n) for n in (1, 2, 4, 8)})
        # knee points of two geometries, each over its own floor and net of BD (0.2 us/write): R = 100 + 0.01*(w-2000)+
        lv.update({"flK1": 40.0, "flK4": 70.0})
        lv.update(
            {f"K1_{w}": 40 + 0.2 * 50 + 100 + 0.01 * max(0, w - 2000) for w in KN1}
        )
        lv.update(
            {f"K4_{w}": 70 + 0.2 * 150 + 100 + 0.01 * max(0, w - 2000) for w in KN4}
        )
        cls.tmp = campaign(lv, reset_label="w32", noise=0.0)
        spec = dict(
            SPEC,
            issue_epoch={
                "points": [
                    [f"E{n}", "flE", {"epochs": mf1_epochs(n), "bd_writes": 10 * n}]
                    for n in (1, 2, 4, 8)
                ]
            },
        )
        cls.k = P.profile(TAG, spec, cls.tmp)
        spec2 = dict(
            spec,
            knee={
                "floor": "unused",
                "points": [[f"K1_{w}", w, "flK1", 50] for w in KN1]
                + [[f"K4_{w}", w, "flK4", 150] for w in KN4],
            },
        )
        cls.k2 = P.profile(TAG, spec2, cls.tmp)

    def test_knee_points_of_several_rows_net_of_bd(self):
        self.assertAlmostEqual(self.k2["K"]["value"], 2000.0, places=3)
        self.assertAlmostEqual(self.k2["lane_rate"]["value"], 0.01, places=6)
        self.assertIn("bd*bd_writes", self.k2["K"]["source"])

    def test_relative_counts_path(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "counts"))
        r = {
            "kind": "entry",
            "entry": "config_2",
            "crit_awaits": 2,
            "max_lane_words": 9,
            "bd_writes": 7,
            "lanes": {"0": {"ctrl_words": 9}},
            "epoch_crit_awaits": [1, 1],
            "epoch_lanes": [8, 1],
            "busiest_words": [9, 3],
        }
        json.dump({"rows": [r]}, open(os.path.join(d, "counts", "b.json"), "w"))
        self.assertEqual(P._counts("counts/b.json", d), ([(1, 8, 9), (1, 1, 3)], 7))

    def test_issue_and_bd_exact(self):
        self.assertAlmostEqual(self.k["bd"]["value"], 0.2, places=5)
        # the raw slope of these levels is 1.5 + 2.0 + 4.0 = 7.5: floor growth and BD growth are not issue
        self.assertAlmostEqual(self.k["issue"]["value"], 2.0, places=5)

    def test_issue_epoch_exact(self):
        self.assertAlmostEqual(self.k["rtt"]["value"], 6.0, places=5)
        self.assertAlmostEqual(self.k["lane_rate"]["value"], 0.01, places=6)
        self.assertAlmostEqual(self.k["issue_epoch"]["value"], IE, places=4)

    def test_fit_issue_epoch_segments(self):
        eps = [mf1_epochs(n) for n in (1, 2, 4, 8)]
        r = [sum(max((m - 1) * 0.7, 0.01 * w) for _a, m, w in e) for e in eps]
        self.assertAlmostEqual(P.fit_issue_epoch(r, eps, 0.01), 0.7, places=9)
        # lane-bound everywhere: every ie below the first breakpoint fits exactly; the fit returns the lower edge 0
        self.assertEqual(
            P.fit_issue_epoch(
                [sum(0.01 * w for _a, _m, w in e) for e in eps], eps, 0.01
            ),
            0.0,
        )


if __name__ == "__main__":
    unittest.main()
