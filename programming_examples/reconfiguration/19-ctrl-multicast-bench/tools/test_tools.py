#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Tests for the offline control-multicast instruments. Unit tests use
# synthetic inputs; artifact tests read built fixtures named by XCOL_FIXTURES
# (the rung 19 bench dir) and XCOL_R17 (the rung 17 dir), and FAIL -- never
# skip -- when those are unset.   python3 -m unittest test_tools -v
import glob
import os
import re
import shutil
import subprocess
import tempfile
import unittest

import deliver
import sbx_model

HERE = os.path.dirname(os.path.abspath(__file__))


class Packets(unittest.TestCase):
    def test_packet_walk(self):
        # id 28 with 1 beat; id 29 with 2 beats (beats-1 in [21:20])
        w = [28, 0x00000010, 7, 29, (1 << 20) | 0x20, 8, 9]
        got = sbx_model.packets(w, 0, len(w))
        self.assertEqual([p[0] for p in got], [28, 29])
        self.assertEqual(got[1][2], (8, 9))


class Order(unittest.TestCase):
    def test_one_route_is_safe(self):
        a = [(0, (0, 2), "c0", ("p",)), (0, (0, 2), "c0", ("p",))]
        self.assertEqual(deliver.order_hazards(a), [])

    def test_two_routes_in_one_epoch_is_a_hazard(self):
        a = [(0, (0, 2), "c0", ("p",)), (0, (0, 2), "c0", ("q",))]
        self.assertEqual(len(deliver.order_hazards(a)), 1)

    def test_two_sources_in_one_epoch_is_a_hazard(self):
        a = [(0, (0, 2), "c0", ("p",)), (0, (0, 2), "c1", ("p",))]
        self.assertEqual(len(deliver.order_hazards(a)), 1)

    def test_different_epochs_are_ordered(self):
        a = [(0, (0, 2), "c0", ("p",)), (1, (0, 2), "c1", ("q",))]
        self.assertEqual(deliver.order_hazards(a), [])


def fixture(name):
    d = os.environ.get("XCOL_FIXTURES")
    if not d:
        raise AssertionError("set XCOL_FIXTURES to the rung 19 bench dir")
    hits = glob.glob(f"{d}/build_t0d_{name}/*.prj")
    if len(hits) != 1:
        raise AssertionError(f"fixture build_t0d_{name}: {hits}")
    return hits[0]


def r17(mode):
    d = os.environ.get("XCOL_R17")
    if not d:
        raise AssertionError("set XCOL_R17 to the rung 17 dir")
    return f"{d}/build_t0d_r17{mode}/overlay_1_ctrlpkt.prj"


def run(tool, prj):
    r = subprocess.run(
        ["python3", f"{HERE}/{tool}", prj], capture_output=True, text=True
    )
    return r.returncode, r.stdout + r.stderr


KEEP = ("ctrlpkt_to_dma.mlir", "input_physical.mlir", "npu_materialized.mlir")


class Planted:
    """A trimmed copy of `prj` (the files the tools read) with `edit(text) ->
    text` applied to one of them (default ctrlpkt_to_dma.mlir); removed on
    exit."""

    def __init__(self, prj, edit, target="ctrlpkt_to_dma.mlir"):
        self.prj, self.edit, self.target = prj, edit, target

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        dst = f"{self.tmp.name}/p.prj"
        os.makedirs(dst)
        for f in os.listdir(self.prj):
            if f in KEEP or f.endswith(".ctrlpkt.bin"):
                shutil.copy(f"{self.prj}/{f}", dst)
        p = f"{dst}/{self.target}"
        src = open(p).read()
        out = self.edit(src)
        if out == src:
            raise AssertionError("planted edit changed nothing")
        open(p, "w").write(out)
        return dst

    def __exit__(self, *exc):
        self.tmp.cleanup()


class Artifacts(unittest.TestCase):
    def test_real_builds_deliver(self):
        for prj in (
            fixture("span"),
            fixture("span_ser"),
            fixture("col4"),
            fixture("off4"),
            r17("span"),
            r17("column"),
        ):
            rc, out = run("deliver.py", prj)
            self.assertEqual(rc, 0, f"{prj}\n{out}")

    def test_planted_bd_merge_is_red(self):
        # Two adjacent BDs of one chain whose first headers carry different
        # ids (the representative's multicast prefix and its own residual),
        # fused into one BD: the residual then rides the multicast header.
        # The first BD must start on a multicast group id, so the fusion is
        # the prefix + residual pair and not two native per-tile blocks.
        mc = fixture("col4")
        w = sbx_model.words(mc, sbx_model.entries(mc)[0])
        groups = {
            int(g)
            for g in re.findall(
                r"ctrl_pkt_mcast_group = (\d+)",
                open(f"{mc}/input_physical.mlir").read(),
            )
        }

        def edit(text):
            for chain in re.finditer(r"aie\.bd_chain @\w+\(.*?\n    \}", text, re.S):
                body = chain.group(0)
                bds = list(re.finditer(r"offset = (\d+) len = (\d+)", body))
                for a, b in zip(bds, bds[1:]):
                    oa, na, ob, nb = map(int, (*a.groups(), *b.groups()))
                    if (
                        oa + na == ob
                        and (w[oa] & 0x1F) in groups
                        and (w[ob] & 0x1F) != (w[oa] & 0x1F)
                    ):
                        fused = body.replace(
                            a.group(0), f"offset = {oa} len = {na + nb}", 1
                        )
                        fused = re.sub(
                            rf"[^\n]*offset = {ob} len = {nb}[^\n]*\n",
                            "",
                            fused,
                            count=1,
                        )
                        return text.replace(body, fused, 1)
            return text

        with Planted(mc, edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("MIXED-ID", out)
        self.assertIn("sequences differ", out)

    def test_planted_wrong_prefix_shim_is_red(self):
        def edit(text):
            return text.replace(
                "for  @ctrlpkt_col0_mm2s_chan0", "for  @ctrlpkt_col1_mm2s_chan0", 1
            )

        with Planted(fixture("span"), edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("UNMATCHED", out)

    def overlay_edit(self, fn):
        """Apply fn to the @ctrl_pkt_overlay device's text only."""

        def edit(text):
            i = text.index("aie.device(npu2) @ctrl_pkt_overlay")
            return text[:i] + fn(text[i:])

        return edit

    def test_planted_overlapping_rule_is_multimatch(self):
        # A catch-all rule added beside the first control rule of the source
        # shim's switchbox, a port every control route walks (the check covers
        # walked ports only).
        def fn(t):
            i = t.index("%switchbox_0_0 = aie.switchbox")
            m = re.search(
                r"\n(\s*)aie\.rule\(\d+, \d+, (%\w+)\) \{is_ctrl_pkt_overlay\}", t[i:]
            )
            j = i + m.end()
            return (
                t[:j]
                + f"\n{m.group(1)}aie.rule(0, 0, {m.group(2)}) {{is_ctrl_pkt_overlay}}"
                + t[j:]
            )

        with Planted(
            fixture("span"), self.overlay_edit(fn), "input_physical.mlir"
        ) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("MULTIMATCH", out)

    def test_planted_dropped_rule_is_unmatched(self):
        # The overlay's first multicast (id 28) rule removed.
        def fn(t):
            return re.sub(r"\n[^\n]*aie\.rule\(31, 28, %\w+\)[^\n]*", "", t, count=1)

        with Planted(
            fixture("span"), self.overlay_edit(fn), "input_physical.mlir"
        ) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("UNMATCHED", out)

    def test_planted_retargeted_master_is_noncontrol(self):
        # The overlay's first core-tile TileControl masterset retargeted to DMA.
        def fn(t):
            i = t.index("%switchbox_0_2 = aie.switchbox")
            return t[:i] + t[i:].replace(
                "aie.masterset(TileControl : 0,", "aie.masterset(DMA : 0,", 1
            )

        with Planted(
            fixture("col4"), self.overlay_edit(fn), "input_physical.mlir"
        ) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("NONCONTROL", out)

    def test_planted_undrained_prefix_is_red(self):
        # Drop the await that drains the prefix phase: prefix and residuals are
        # then in flight together and a member in column 1 is reached from two
        # shims in one epoch.
        def edit(text):
            return re.sub(
                r"\n[^\n]*aiex\.dma_await_task\(%0\)[^\n]*", "", text, count=1
            )

        with Planted(fixture("span"), edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("ORDER", out)


if __name__ == "__main__":
    unittest.main()
