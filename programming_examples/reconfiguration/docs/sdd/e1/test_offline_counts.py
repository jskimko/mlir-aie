#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of offline_counts.py on synthetic inputs."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import offline_counts as O  # noqa: E402
import txn_decode as T  # noqa: E402  (offline_counts puts the tools dir on the path)

PHYS = """module {
  aie.device(npu2) @config_1_config {
    %switchbox_0_0 = aie.switchbox(%shim_noc_tile_0_0) {
      aie.packet_rules(South : 3) {
        aie.rule(31, 15, %0) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 26, %0) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 2, %1) loc(#loc2)
      } loc(#loc2)
    }
    %switchbox_0_1 = aie.switchbox(%mem_tile_0_1) {
      aie.packet_rules(South : 0) {
        aie.rule(31, 26, %0) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 27, %0) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 28, %0) {is_ctrl_pkt_overlay} loc(#loc2)
        aie.rule(31, 3, %1) loc(#loc2)
      } loc(#loc2)
    }
  }
  aie.device(npu2) @config_2_config {
    %switchbox_0_0 = aie.switchbox(%shim_noc_tile_0_0) {
      aie.packet_rules(South : 3) {
        aie.rule(31, 15, %0) {is_ctrl_pkt_overlay} loc(#loc2)
      } loc(#loc2)
    }
  }
  aie.device(npu2) @ctrl_pkt_overlay {
    aie.packet_flow(15) {
    } loc(#loc2)
    aie.packet_flow(15) {
    } loc(#loc2)
    aie.packet_flow(26) {
    } loc(#loc2)
    aie.packet_flow(28) {
    } loc(#loc2)
    aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0(%shim_noc_tile_0_0, MM2S, 0, <pkt_type = 0, pkt_id = 15>) loc(#loc2)
    aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0(%shim_noc_tile_1_0, MM2S, 0, <pkt_type = 0, pkt_id = 15>) loc(#loc2)
  }
}
"""


class Cap(unittest.TestCase):
    def test_overlay_caps(self):
        c = O.overlay_caps(PHYS)
        self.assertEqual(c["designs"], 2)
        self.assertEqual(c["pkt_ids"], 3)  # 15, 26, 28
        self.assertEqual(c["max_pkt_id"], 28)
        self.assertEqual(c["shim_channels"], 2)
        self.assertEqual(c["shim_channels_max_col"], 1)
        self.assertEqual(c["ov_rules_max_port"], 3)
        self.assertEqual(
            c["tightest"], [4, 1]
        )  # per design, all rules on its fullest port
        self.assertEqual(c["designs_full_port"], 1)


def W(a, v):
    return T.Op("W", addr=a, value=v)


class Diff(unittest.TestCase):
    def test_payload_and_state_diff(self):
        c1 = [W(0x10, 1), W(0x14, 2), T.Op("BW", addr=0x20, data=(5, 6))]
        c2 = [W(0x10, 1), W(0x14, 3), T.Op("BW", addr=0x20, data=(5, 7))]
        # consecutive (cyclic): c1 after c2 and c2 after c1; 4 words each
        r = O.reg_diff([c1, c2])
        # payload diff: c2 after c1 drops 0x10 and 0x20 (2 of 4); c1 after c2 drops the same 2 -> 4/8
        self.assertEqual((r["words"], r["dropped_payload"]), (8, 4))
        self.assertEqual(r["dropped_state"], 4)

    def test_state_diff_sees_writes_of_earlier_configs_and_masks(self):
        a = [W(0x10, 1)]
        b = [W(0x20, 9)]
        c = [W(0x10, 1), T.Op("MW", addr=0x20, value=0x9, mask=0xF)]
        r = O.reg_diff([a, b, c])
        # payload: b after a 0, c after b: the masked write matches 9 & 0xF -> 1, a after c: 0x10 = 1 -> 1
        self.assertEqual(r["dropped_payload"], 2)
        # state (steady state, the second pass of the cycle): every register already holds its value: 4 of 4
        self.assertEqual((r["words"], r["dropped_state"]), (4, 4))

    def test_load_pdi_wipes_the_state(self):
        a = [T.Op("LOADPDI", pdi=1), W(0x10, 1)]
        r = O.reg_diff([a, a])
        self.assertEqual(r["dropped_state"], 0)
        self.assertEqual(r["dropped_payload"], 2)
        self.assertEqual(r["loadpdis"], 2)


class LlamaBuilds(unittest.TestCase):
    def test_defaults_point_at_c4_builds_and_keep_old_rows(self):
        self.assertIn("/e1/c4_do/build_elf/write32/", O.LLAMA_DIFF)
        self.assertIn("/x8/run_do/", O.LLAMA_DIFF_OLD)
        cap = dict(O.CAP_BUILDS)
        self.assertIn("c4_dump_ctrlpkt_parallel/", cap["llama, ctrlpkt parallel"])
        self.assertIn("superseded", [k for k in cap if "Task 10" in k][0])

    def test_report_accepts_a_diff_dir(self):
        import inspect

        self.assertEqual(
            inspect.signature(O.report).parameters["llama_diff"].default, O.LLAMA_DIFF
        )


class Records(unittest.TestCase):
    def test_host_diff(self):
        t = (
            "HOST DIFF  git diff ...\n   total:  11 files changed, 1158 insertions(+), 101 deletions(-)\n"
            "   host runtime .py only (excl. README): +693 -100\n"
        )
        self.assertEqual(
            O.host_diff(t),
            {
                "files": 11,
                "added": 1158,
                "removed": 101,
                "runtime_added": 693,
                "runtime_removed": 100,
            },
        )

    def test_unique(self):
        t = "   ... every split: `UNIQUE entries=322 unique=19 designs=19`, one configuration payload per design\n"
        self.assertEqual(O.unique_line(t), (322, 19, 19))

    def test_ctx_limit_from_driver_source(self):
        d = tempfile.mkdtemp()
        a = os.path.join(d, "drivers", "accel", "amdxdna")
        os.makedirs(a)
        open(os.path.join(a, "amdxdna_pci_drv.c"), "w").write(
            "static const struct pci_device_id x[] = {\n\t{ 0x17f0, 0x10, &dev_npu4_info },\n"
            "\t{ 0x17f0, 0x11, &dev_npu5_info },\n};\n"
        )
        open(os.path.join(a, "npu5_regs.c"), "w").write(
            '.fw_path = "amdnpu/17f0_11/",\n\t.hwctx_limit    = 16,\n'
        )
        open(os.path.join(a, "npu4_regs.c"), "w").write("\t.hwctx_limit    = 12,\n")
        open(os.path.join(a, "amdxdna_ctx.c"), "w").write(
            "#define MAX_HWCTX_ID\t\t255\n"
        )
        r = O.ctx_limit(d, 0x17F0, 0x11)
        self.assertEqual(
            (r["info"], r["regs"], r["hwctx_limit"], r["max_hwctx_id"]),
            ("dev_npu5_info", "npu5_regs.c", 16, 255),
        )

    def test_harness_cap(self):
        self.assertEqual(O.harness_cap("constexpr int HW_CTX_CAP = 32; // cap\n"), 32)

    def test_payload_rows(self):
        rows = [
            {
                "kind": "init",
                "entry": "init",
                "loadpdi_bytes": 5000,
                "cp_write_bytes": 0,
            },
            {
                "kind": "entry",
                "entry": "config_1",
                "cp_write_bytes": 100,
                "ctrl_bytes": 2000,
            },
            {
                "kind": "entry",
                "entry": "config_2",
                "cp_write_bytes": 120,
                "ctrl_bytes": 2000,
                "loadpdi_bytes": 0,
            },
        ]
        p = O.payload(rows)
        self.assertEqual(
            p["per_config"],
            {
                "cp_write_bytes": 120,
                "ctrl_bytes": 2000,
                "loadpdi_bytes": 0,
                "total": 2120,
            },
        )
        self.assertEqual(p["per_program"]["total"], 5000 + 2100 + 2120)
        self.assertEqual(p["configs"], 2)


if __name__ == "__main__":
    unittest.main()
