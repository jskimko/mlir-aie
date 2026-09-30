#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of x6_routing.py on synthetic input_physical fragments."""

import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x6_routing as X


def dev(conns):
    body = "\n".join(f"      aie.connect<{a} : {i}, {b} : {j}>" for a, i, b, j in conns)
    return (
        "  aie.device(npu2) @config_1_config {\n    %switchbox_3_1 = aie.switchbox(%mem_tile_3_1) {\n"
        f"{body}\n    }}\n  }}\n"
    )


def write(d, name, conns):
    p = os.path.join(d, name)
    open(p, "w").write(dev(conns))
    return p


class X6(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def row(self, a, b):
        out = X.run(write(self.d, "sa.mlir", a), write(self.d, "ov.mlir", b))
        line = out.splitlines()[1].split()
        return dict(zip(X.KEYS, map(int, line[1:])))

    def test_pure_relabel(self):
        r = self.row(
            [("DMA", 0, "North", 1), ("South", 2, "DMA", 0)],
            [("DMA", 0, "North", 0), ("South", 2, "DMA", 0)],
        )
        self.assertEqual(
            (
                r["routes_removed"],
                r["routes_added"],
                r["relabels"],
                r["tiles_rerouted"],
            ),
            (0, 0, 1, 0),
        )

    def test_real_reroute(self):
        r = self.row(
            [("DMA", 0, "North", 1), ("South", 2, "DMA", 0)],
            [("DMA", 0, "East", 1), ("South", 2, "DMA", 0)],
        )
        self.assertEqual(
            (
                r["routes_removed"],
                r["routes_added"],
                r["relabels"],
                r["tiles_rerouted"],
            ),
            (1, 1, 0, 1),
        )

    def test_identical(self):
        c = [("DMA", 0, "North", 1)]
        r = self.row(c, c)
        self.assertEqual(
            (r["routes_removed"], r["routes_added"], r["relabels"]), (0, 0, 0)
        )


RULED = """  aie.device(npu2) @config_1_config {
    %switchbox_0_0 = aie.switchbox(%shim_noc_tile_0_0) {
      aie.packet_rules(South : 3) {
        aie.rule(24, 24, %0) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 15, %2) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 23, %3) {is_ctrl_pkt_overlay} loc(#loc2)
      } loc(#loc2)
      aie.packet_rules(TileControl : 0) {
        aie.rule(31, 15, %1) {is_ctrl_pkt_overlay} loc(#loc2)
      } loc(#loc2)
    }
    %switchbox_1_0 = aie.switchbox(%shim_noc_tile_1_0) {
      aie.packet_rules(South : 3) {
        aie.rule(31, 16, %1) {is_ctrl_pkt_overlay} loc(#loc2)
      } loc(#loc2)
    }
    %switchbox_1_1 = aie.switchbox(%mem_tile_1_1) {
      aie.packet_rules(South : 1) {
        aie.rule(31, 16, %1) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 17, %1) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 2, %1) loc(#loc2)
        aie.rule(31, 3, %1) loc(#loc2)
      } loc(#loc2)
    }
  }
"""


class Trunk(unittest.TestCase):
    def test_port_rules_and_shim_trunks(self):
        dv = X.devices(RULED)["config_1_config"]
        pr = X.port_rules(dv)
        self.assertEqual(pr[(0, 0, "South : 3")], (3, 0))
        self.assertEqual(pr[(0, 0, "TileControl : 0")], (1, 0))
        self.assertEqual(pr[(1, 1, "South : 1")], (2, 2))
        # per shim column: the busiest slave port of its row-0 switchbox, overlay and data rules on it
        self.assertEqual(
            X.shim_trunks(dv), {0: ("South : 3", 3, 0), 1: ("South : 3", 1, 0)}
        )
        # the tightest port anywhere (all rules), against the 4-slot budget
        self.assertEqual(X.tightest(dv), ((1, 1, "South : 1"), 4))

    def test_one_path_without_trunk_is_a_usage_error(self):
        import subprocess

        d = tempfile.mkdtemp()
        p = os.path.join(d, "ov.mlir")
        open(p, "w").write(RULED)
        r = subprocess.run(
            [sys.executable, X.__file__, p], capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 2)
        self.assertIn("two paths (standalone overlay), or --trunk <overlay>", r.stderr)

    def test_trunk_report(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "ov.mlir")
        open(p, "w").write(RULED)
        out = X.trunk_report(p)
        self.assertIn(
            "config_1_config trunk col0=3 col1=1 tightest=4/4 at (1,1) South : 1", out
        )


if __name__ == "__main__":
    unittest.main()
