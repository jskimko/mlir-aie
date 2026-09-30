#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of d3_single_hop.py's packet-flow reading on a synthetic routed fragment."""

import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import d3_single_hop as D3


class Flows(unittest.TestCase):
    def test_data_flows_by_destination_kind(self):
        dev = (
            "aie.packet_flow(0) {\n aie.packet_source<%shim_noc_tile_0_0, DMA : 0>\n aie.packet_dest<%tile_0_2, DMA : 1>\n} loc(#l)\n"
            "aie.packet_flow(1) {\n aie.packet_source<%shim_noc_tile_0_0, DMA : 1>\n aie.packet_dest<%mem_tile_0_1, DMA : 0>\n} loc(#l)\n"
            "aie.packet_flow(15) {\n aie.packet_source<%shim_noc_tile_0_0, DMA : 0>\n aie.packet_dest<%tile_0_2, TileControl : 0>\n} loc(#l)\n"
        )
        self.assertEqual(
            D3.data_flows(dev), [(0, "shim", ["core"]), (1, "shim", ["memtile"])]
        )


if __name__ == "__main__":
    unittest.main()
