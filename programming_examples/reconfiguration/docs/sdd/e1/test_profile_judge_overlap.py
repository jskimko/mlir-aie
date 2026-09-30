#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""profile_judge_overlap.py: configuration keys and constant attribution."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profile_judge_overlap as po  # noqa: E402


class Overlap(unittest.TestCase):
    def test_config_key_ignores_run_knobs_and_noops(self):
        a = po.config(
            "18 pg1@e1_pg1 COND=gap60 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 WARMUP=20 ITERS=30"
        )
        b = po.config(
            "18 mf1_C8_P0@e1_c0 COND=gap60+hb2+pin0,16 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 "
            "MERGE_ENABLE=1 PROBE_S2=0 CTRL_MCAST=off WARMUP=5 ITERS=3"
        )
        self.assertEqual(a[1], b[1])
        for other in (
            "PAD=16",
            "ROWS=2",
            "COLS=4",
            "CTRL_MCAST=column",
            "PROBE_SPLIT=2",
            "DATA=1 DATA_ENTRY=1",
        ):
            c = po.config(
                f"18 x@y COND=gap60 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 {other}"
            )
            self.assertNotEqual(a[1], c[1], other)
        self.assertNotEqual(
            a[1],
            po.config(
                "17 x@y COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1"
            )[1],
        )

    def test_feeds(self):
        spec = {
            "rtt": ["a", "b"],
            "rtt_x3b": [[2, 4], ["k1", "k2"]],
            "reset": "w",
            "knee": {"floor": "fl", "points": [["k1", 100], ["r1", 50, "fl1", 3]]},
            "bd": {"points": [["r1", "fl1", 3]]},
            "floor": {"18:R4C8": "fl"},
        }
        f = po.feeds(spec)
        self.assertEqual(f["k1"], ["rtt_x3b", "K, lane_rate"])
        self.assertEqual(f["r1"], ["K, lane_rate", "bd"])
        self.assertIn("K, lane_rate (floor)", f["fl1"])
        self.assertTrue(any(x.startswith("floor[18:R4C8]") for x in f["fl"]))


if __name__ == "__main__":
    unittest.main()
