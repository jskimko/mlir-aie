#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of x6_routing.py on synthetic input_physical fragments."""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x6_routing as X


def dev(conns):
    body = "\n".join(f"      aie.connect<{a} : {i}, {b} : {j}>" for a, i, b, j in conns)
    return ("  aie.device(npu2) @config_1_config {\n    %switchbox_3_1 = aie.switchbox(%mem_tile_3_1) {\n"
            f"{body}\n    }}\n  }}\n")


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
        r = self.row([("DMA", 0, "North", 1), ("South", 2, "DMA", 0)],
                     [("DMA", 0, "North", 0), ("South", 2, "DMA", 0)])
        self.assertEqual((r["routes_removed"], r["routes_added"], r["relabels"], r["tiles_rerouted"]), (0, 0, 1, 0))

    def test_real_reroute(self):
        r = self.row([("DMA", 0, "North", 1), ("South", 2, "DMA", 0)],
                     [("DMA", 0, "East", 1), ("South", 2, "DMA", 0)])
        self.assertEqual((r["routes_removed"], r["routes_added"], r["relabels"], r["tiles_rerouted"]), (1, 1, 0, 1))

    def test_identical(self):
        c = [("DMA", 0, "North", 1)]
        r = self.row(c, c)
        self.assertEqual((r["routes_removed"], r["routes_added"], r["relabels"]), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
