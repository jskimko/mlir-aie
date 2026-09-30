#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""c6_counts.py on synthetic arm_counts JSON and overlay routing."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c6_counts as cc  # noqa: E402

# one config device, two shim columns; col 0's row-0 South port holds 3 overlay rules + 1 data rule, col 1's 2
MLIR = """aie.device(npu2) @config_2_config {
  aie.switchbox(%shim_noc_tile_0_0) {
    aie.packet_rules(South : 3) {
      aie.rule(31, 1, %a) {is_ctrl_pkt_overlay}
      aie.rule(31, 2, %a) {is_ctrl_pkt_overlay}
      aie.rule(31, 3, %a) {is_ctrl_pkt_overlay}
      aie.rule(31, 9, %a)
    } loc(x)
  }
  aie.switchbox(%shim_noc_tile_1_0) {
    aie.packet_rules(South : 3) {
      aie.rule(31, 4, %a) {is_ctrl_pkt_overlay}
      aie.rule(31, 5, %a) {is_ctrl_pkt_overlay}
    } loc(x)
  }
}
"""


def entry(name, **k):
    r = {
        "entry": name,
        "kind": "entry",
        "W": 1,
        "BW": 10,
        "MW": 2,
        "SYNC": 3,
        "PATCH": 10,
        "bd_writes": 10,
        "ctrl_bytes": 1000,
        "max_lane_words": 200,
        "busiest_words": [150, 50],
        "epochs": 2,
        "crit_awaits": 2,
        "ctrl_awaits": 16,
    }
    r.update(k)
    return r


class C6Counts(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        prj = os.path.join(self.d, "prj")
        os.makedirs(prj)
        open(os.path.join(prj, "input_physical.mlir"), "w").write(MLIR)
        c = os.path.join(self.d, "counts")
        os.makedirs(c)
        for b, k in (
            ("e1_c6_R4_col_P0", {}),
            ("e1_c6_R4_w2_P0", {"ctrl_bytes": 800, "epochs": 3, "ctrl_awaits": 20}),
            (
                "e1_c6_R4_w2s2_P0",
                {"ctrl_bytes": 800, "epochs": 2, "ctrl_awaits": 16, "BW": 12},
            ),
        ):
            rows = [entry("config_1", prj=prj), entry("config_2", prj=prj, **k)]
            json.dump({"rows": rows}, open(os.path.join(c, f"{b}.json"), "w"))
        self.counts = c
        self.map = os.path.join(self.d, "c6_arms.txt")
        open(self.map, "w").write(
            "# header\n"
            "18 c6_R4_col_P0@e1_c6_R4_col_P0 COND=gap60 COLS=8 METHOD=ctrlpkt CTRL_MCAST=column\n"
            "18 c6_R4_w2_P0@e1_c6_R4_w2_P0 COND=gap60 COLS=8 METHOD=ctrlpkt CTRL_MCAST=span PROBE_S2=0\n"
            "18 c6_R4_w2s2_P0@e1_c6_R4_w2s2_P0 COND=gap60 COLS=8 METHOD=ctrlpkt CTRL_MCAST=span PROBE_S2=1\n"
            "18 c6_R4_fl@e1_c6_R4_fl COND=gap60 COLS=8 METHOD=ctrlpkt DATA=1 DATA_ENTRY=1\n"
            "18 w32@e1_w32 COND=gap60 COLS=8 METHOD=write32\n"
        )

    def test_rows_and_vs_column(self):
        a, v = cc.tables(cc.arms(self.map), self.counts)
        rows = [l.split("\t") for l in a.splitlines()]
        self.assertEqual(
            [r[0] for r in rows[1:]], ["c6_R4_col_P0", "c6_R4_w2_P0", "c6_R4_w2s2_P0"]
        )  # floor, w32 out
        h = rows[0]
        w2 = dict(zip(h, rows[2]))
        self.assertEqual(w2["entry"], "config_2")
        self.assertEqual(
            (w2["host_bytes"], w2["epochs"], w2["drains"]), ("800", "3", "20")
        )
        self.assertEqual(
            (w2["trunk_rules"], w2["trunk_max"], w2["tightest"]), ("3/2", "3", "4")
        )
        self.assertEqual((w2["lane_per_epoch"], w2["host_ops"]), ("150/50", "26"))
        vs = [
            dict(zip(v.splitlines()[0].split("\t"), l.split("\t")))
            for l in v.splitlines()[1:]
        ]
        self.assertEqual([x["span arm"] for x in vs], ["c6_R4_w2_P0", "c6_R4_w2s2_P0"])
        self.assertEqual(
            (
                vs[0]["d_host_bytes"],
                vs[0]["d_epochs"],
                vs[1]["d_epochs"],
                vs[1]["d_host_ops"],
            ),
            ("-200", "1", "0", "2"),
        )

    def test_partner(self):
        self.assertEqual(cc.partner("c6_R2_w8s2_P16048"), "c6_R2_col_P16048")
        self.assertEqual(cc.partner("c6_mm_w4"), "c6_mm_col")


if __name__ == "__main__":
    unittest.main()
