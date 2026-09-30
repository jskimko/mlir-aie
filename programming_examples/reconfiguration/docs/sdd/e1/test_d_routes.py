#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of d_routes.py and the D1/D2/D3 report helpers on synthetic routed fragments."""

import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d_routes as D
import d2_autopkt_leg as D2


def sbx(tile, body):
    return f"    %switchbox_{tile[0]}_{tile[1]} = aie.switchbox(%{tile[2]}) {{\n{body}\n    }}\n"


def rules(port, n, ov=0):
    rs = "\n".join(
        f"        aie.rule(31, {i}, %a{i})"
        + (" {is_ctrl_pkt_overlay}" if i < ov else "")
        for i in range(n)
    )
    return f"      aie.packet_rules({port}) {{\n{rs}\n      }} loc(#l)"


class Ports(unittest.TestCase):
    def test_budget_and_packetized_port(self):
        dev = (
            "  aie.device(npu2) @cfg {\n"
            + sbx((0, 0, "shim_noc_tile_0_0"), rules("South : 3", 2, ov=2))
            + sbx(
                (0, 1, "mem_tile_0_1"),
                rules("South : 0", 4, ov=2) + "\n" + rules("North : 1", 1, ov=1),
            )
            + "  }\n"
        )
        r = D.port_report(dev)
        self.assertEqual(
            (
                r["tightest"],
                r["tightest_ports"],
                r["tightest_packetized_ports"],
                r["at_slots"],
            ),
            (4, 1, 1, 1),
        )
        self.assertEqual((r["shim_max"], r["memtile_south_max"]), (2, 4))
        # the shim port carries overlay rules only: not a packetized (data) port
        self.assertEqual((r["shim_pkt_max"], r["memtile_south_pkt_max"]), (0, 4))

    def test_packet_legs_skip_control(self):
        txt = (
            "aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0(%shim_noc_tile_0_0, MM2S, 0, <pkt_type = 0, pkt_id = 15>)\n"
            "aie.shim_dma_allocation @a1_0_shim_alloc(%shim_noc_tile_1_0, MM2S, 0, <pkt_type = 0, pkt_id = 3>)\n"
            "aie.shim_dma_allocation @b1_0_shim_alloc(%shim_noc_tile_1_0, MM2S, 1)\n"
        )
        self.assertEqual(D.packet_legs(txt), [("a1_0_shim_alloc", 1, 0, 3)])
        self.assertEqual(
            D2.leg_names([l[:3] for l in D.packet_legs(txt)]), "a1 x1 (cols 1)"
        )


def conn(a, i, b, j):
    return f"      aie.connect<{a} : {i}, {b} : {j}>"


class Segments(unittest.TestCase):
    def dev(self, mid_out):
        return (
            "  aie.device(npu2) @c {\n"
            + sbx((0, 0, "shim_noc_tile_0_0"), conn("South", 3, "North", 0))
            + sbx((0, 1, "mem_tile_0_1"), conn("South", 0, mid_out, 0))
            + sbx((0, 2, "tile_0_2"), conn("South", 0, "DMA", 0))
            + "  }\n"
        )

    def test_chain_is_one_segment(self):
        s = D.segments(self.dev("North"))
        self.assertEqual(len(s), 1)
        ((k, c),) = s.items()
        self.assertEqual(k, (((0, 0)), "South", (0, 2), "DMA"))
        self.assertEqual(
            list(c)[0], (("South", "North"), ("South", "North"), ("South", "DMA"))
        )

    def test_reroute_counted_by_path_not_channel(self):
        a = self.dev("North")
        # same route on another channel: not a reroute
        b = a.replace("South : 3, North : 0", "South : 3, North : 0")
        tot, rer = D.reroutes(D.segments(a), D.segments(b))
        self.assertEqual((tot, rer), (1, 0))
        # a different bundle path with the same end points is a reroute
        c = (
            "  aie.device(npu2) @c {\n"
            + sbx((0, 0, "shim_noc_tile_0_0"), conn("South", 3, "North", 0))
            + sbx((0, 1, "mem_tile_0_1"), conn("South", 0, "East", 0))
            + sbx((1, 1, "mem_tile_1_1"), conn("West", 0, "North", 0))
            + sbx((1, 2, "tile_1_2"), conn("South", 0, "West", 0))
            + sbx((0, 2, "tile_0_2"), conn("East", 0, "DMA", 0))
            + "  }\n"
        )
        tot, rer = D.reroutes(D.segments(a), D.segments(c))
        self.assertEqual((tot, rer), (1, 1))


class Control(unittest.TestCase):
    def test_reach_counts_hops_to_the_farthest_control_port(self):
        def sb(t, name, slave, master, tc=False):
            return (
                f"    %switchbox_{t[0]}_{t[1]} = aie.switchbox(%{name}) {{\n"
                "      %0 = aie.amsel<3> (3)\n"
                f"      %1 = aie.masterset({master}, %0) {{is_ctrl_pkt_overlay}}\n"
                f"      aie.packet_rules({slave}) {{\n        aie.rule(31, 15, %0) {{is_ctrl_pkt_overlay}}\n      }}\n    }}\n"
            )

        ov = (
            "  aie.device(npu2) @ctrl_pkt_overlay {\n"
            + sb((0, 0), "shim_noc_tile_0_0", "South : 3", "North : 4")
            + sb((0, 1), "mem_tile_0_1", "South : 4", "North : 4")
            + sb((0, 2), "tile_0_2", "South : 4", "TileControl : 0")
            + "  }\n"
        )
        self.assertEqual(D.control_reach(ov), {0: (1, 3, 3.0)})


if __name__ == "__main__":
    unittest.main()
