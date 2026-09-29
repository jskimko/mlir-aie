#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of profile.py on synthetic campaign samples (cp_<tag>.txt + per-rep .samples/.log files)."""
import json
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profile as P  # noqa: E402

TAG = "c0t"
REPS = 12


def campaign(levels, reset_label=None):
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
                        f.write(f"{p} {c} run {y + r.uniform(-0.2, 0.2):.3f} 1\n")
            with open(base + ".log", "w") as f:
                disp = 180 + (k % 3) if lab == reset_label else 0
                f.write(f"METRICS nums=4 init_dispatch_us={disp} result=PASS\n")
    open(f"{d}/cp_{TAG}.txt", "w").write("\n".join(lines) + "\n")
    return d


def knee_level(w):
    return 100.0 + 0.01 * max(0, w - 2000)


LEVELS = {"rtt_fl": 66.0, "rtt_nop": 60.0, "fl": 55.0, "fl_r2": 50.0, "w32": 300.0}
LEVELS.update({f"w{W}": 100 + 5.5 * W for W in (1, 2, 4)})
LEVELS.update({f"C{C}": 80 + 2.0 * C for C in (1, 2, 4, 8)})
LEVELS.update({f"bd{b}": 90 + 0.2 * b for b in (40, 80, 160)})
KW = [0, 500, 1000, 1500, 2000, 3000, 4000, 6000, 8000]
LEVELS.update({f"P{w}": knee_level(w) for w in KW})
LEVELS["kfl"] = 100.0

SPEC = {
    "rtt": ["rtt_fl", "rtt_nop"],
    "rtt_waves": [[1, 2, 4], ["w1", "w2", "w4"]],
    "reset": "w32",
    "knee": {"floor": "kfl", "points": [[f"P{w}", w] for w in KW]},
    "issue": [[1, 2, 4, 8], ["C1", "C2", "C4", "C8"]],
    "bd": [[40, 80, 160], ["bd40", "bd80", "bd160"]],
    "floor": {"default": "fl", "18:R2C8": "fl_r2"},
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
        self.near("floor", 55.0, 0.2, key="default")
        self.near("floor", 50.0, 0.2, key="18:R2C8")

    def test_constants_load_in_model_fit(self):
        import model_fit as mf
        k = mf.load_constants(json.loads(json.dumps(self.k)))
        self.assertAlmostEqual(mf.consts_for(k, "18:R4C8")["floor"], 55.0, delta=0.2)
        self.assertAlmostEqual(k["rtt"], 6.0, delta=0.2)
        self.assertIn("lane_rate", k)

    def test_text_names_each_constant_with_ci(self):
        t = P.text(self.k)
        for n in ("rtt", "rtt_waves", "reset", "K", "lane_rate", "issue", "bd", "floor[default]", "floor[18:R2C8]"):
            self.assertRegex(t, rf"(?m)^{__import__('re').escape(n)}\s+\S+ +\[\S+, \S+\]")

    def test_missing_label_is_an_error(self):
        with self.assertRaises(ValueError):
            P.profile(TAG, {"rtt": ["rtt_fl", "nope"]}, self.tmp)


if __name__ == "__main__":
    unittest.main()
