#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Tests for the offline control-multicast instruments. Unit tests use
# synthetic inputs; artifact tests read built fixtures named by XCOL_FIXTURES
# (the rung 19 bench dir), XCOL_R17 (the rung 17 dir) and XCOL_R16, and call
# aie-opt (the `aie` toolchain, on PATH); a test SKIPS, with the reason, when
# one of those is absent.   python3 -m unittest test_tools -v
import glob
import os
import re
import shutil
import subprocess
import tempfile
import unittest

import arm_counts
import deliver
import deps
import regmap
import sbx_model
import sync_model
import wormhole

# The planted / real-build tests run aie-opt (deliver.reference); skip when the
# `aie` toolchain is not on PATH.
_reference = deliver.reference


def _reference_or_skip(*a, **k):
    if shutil.which("aie-opt") is None:
        raise unittest.SkipTest("aie-opt (the aie toolchain) is not on PATH")
    return _reference(*a, **k)


deliver.reference = _reference_or_skip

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
        raise unittest.SkipTest("set XCOL_FIXTURES to the rung 19 bench dir")
    hits = glob.glob(f"{d}/build_t0d_{name}/*.prj")
    if len(hits) != 1:
        raise AssertionError(f"fixture build_t0d_{name}: {hits}")
    return hits[0]


def r17(mode):
    d = os.environ.get("XCOL_R17")
    if not d:
        raise unittest.SkipTest("set XCOL_R17 to the rung 17 dir")
    return f"{d}/build_t0d_r17{mode}/overlay_1_ctrlpkt.prj"


def spare(prj):
    """The one multicast spare id the build's tiles are stamped with."""
    ids = set(
        re.findall(
            r"ctrl_pkt_mcast_group = (\d+)", open(f"{prj}/input_physical.mlir").read()
        )
    )
    if len(ids) != 1:
        raise AssertionError(f"{prj}: spares {sorted(ids)}")
    return int(ids.pop())


def r17c(name):
    """The single .prj of rung 17 build dir `name` (XCOL_R17)."""
    d = os.environ.get("XCOL_R17")
    if not d:
        raise unittest.SkipTest("set XCOL_R17 to the rung 17 dir")
    hits = glob.glob(f"{d}/{name}/*.prj")
    if len(hits) != 1:
        raise AssertionError(f"rung 17 build {name}: {hits}")
    return hits[0]


def built(name):
    """The single .prj of rung 19 build dir `name` (XCOL_FIXTURES): the ledger's read-only d1_/g1_ arms."""
    d = os.environ.get("XCOL_FIXTURES")
    if not d:
        raise unittest.SkipTest("set XCOL_FIXTURES to the rung 19 bench dir")
    hits = glob.glob(f"{d}/{name}/*.prj")
    if len(hits) != 1:
        raise AssertionError(f"build {name}: {hits}")
    return hits[0]


def r16():
    """Rung 16's default build: XCOL_R16, else the sibling of XCOL_R17."""
    d = os.environ.get("XCOL_R16")
    if not d:
        r = os.environ.get("XCOL_R17")
        if not r:
            raise unittest.SkipTest("set XCOL_R16 (or XCOL_R17) to locate rung 16")
        d = f"{os.path.dirname(os.path.abspath(r))}/16-shared-shim-channel"
    prj = f"{d}/build/overlay_1_ctrlpkt.prj"
    if not os.path.isdir(prj):
        raise AssertionError(f"rung 16 fixture missing: {prj}")
    return prj


def device_edit(name, fn):
    """Apply fn to the text of `aie.device(npu2) @name` only."""

    def edit(text):
        i = text.index(f"aie.device(npu2) @{name} {{")
        m = re.compile(r"aie\.device\(npu2\)( @\w+)? \{").search(text, i + 1)
        j = m.start() if m else len(text)
        return text[:i] + fn(text[i:j]) + text[j:]

    return edit


def drop_walked_rule(prj, entry, device):
    """An edit dropping, on `device` only, the rule the first control
    transfer of `entry` matches at the last slave port its walk visits."""
    al = sbx_model.allocs(prj)
    w = sbx_model.words(prj, entry)
    alloc, off, n = sbx_model.epochs(prj, entry)[0][0]
    pid = sbx_model.packets(w, off, n)[0][0]
    dev = sbx_model.Device(open(f"{prj}/input_physical.mlir").read(), device)
    _, hops, probs = dev.walk(*al[alloc], pid)
    assert hops and not probs, probs
    c, r, b, ch, _ = hops[-1]

    def fn(t):
        span = sbx_span(t, f"switchbox_{c}_{r}")
        body = t[span[0] : span[1]]
        blk = re.search(
            rf"aie\.packet_rules\({b} : {ch}\) \{{(.*?)\n      \}}", body, re.S
        )
        for ru in re.finditer(
            r"\n[^\n]*aie\.rule\((\d+), (\d+), %\w+\)[^\n]*", blk.group(1)
        ):
            if pid & int(ru.group(1)) == int(ru.group(2)):
                i = span[0] + blk.start(1) + ru.start()
                return t[:i] + t[span[0] + blk.start(1) + ru.end() :]
        raise AssertionError(f"no rule for id {pid} at ({c},{r}) {b}:{ch}")

    return device_edit(device, fn), (c, r, b, ch, pid)


def run(tool, prj):
    r = subprocess.run(
        ["python3", f"{HERE}/{tool}", prj], capture_output=True, text=True
    )
    return r.returncode, r.stdout + r.stderr


KEEP = ("ctrlpkt_to_dma.mlir", "input_physical.mlir", "npu_materialized.mlir")


class OrderDeps(unittest.TestCase):
    """deps.py (cleanup spec S2 step 1, FS2): the order-aware resource-dependency check."""

    A, B, C = ((1, 3), 5), ((1, 4), 5), ((1, 5), 5)

    def test_opposite_order_pair_is_cyclic(self):
        w = {
            "w1": deps.edges_of([[self.A, self.B]]),
            "w2": deps.edges_of([[self.B, self.A]]),
        }
        self.assertEqual(len(deps.cycles(w)), 1)

    def test_three_worm_rotation_is_cyclic(self):
        # each pair shares one resource and is consistent; the three together deadlock
        w = {
            "w1": deps.edges_of([[self.A, self.B]]),
            "w2": deps.edges_of([[self.B, self.C]]),
            "w3": deps.edges_of([[self.C, self.A]]),
        }
        self.assertEqual(len(deps.cycles(w)), 1)

    def test_same_direction_climb_is_acyclic(self):
        w = {
            "w1": deps.edges_of([[self.A, self.B, self.C]]),
            "w2": deps.edges_of([[self.A, self.B]]),
        }
        self.assertEqual(deps.cycles(w), [])

    def test_one_worm_alone_is_never_a_cycle(self):
        # a multicast tree's branches can revisit a resource set in either order; one worm cannot wait for itself
        w = {"w1": deps.edges_of([[self.A, self.B], [self.B, self.A]])}
        self.assertEqual(deps.cycles(w), [])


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


def sbx_span(t, name):
    """(start, end) of the `%name = ...` switchbox/shim_mux block in t, end at
    its closing `\n    }`."""
    i = t.index(f"%{name} = ")
    return i, t.index("\n    }", i)


def rule_ref(body, pid):
    """The amsel ref of the first rule in `body` that matches `pid`."""
    for m, v, ref in re.findall(r"aie\.rule\((\d+), (\d+), (%\w+)\)", body):
        if pid & int(m) == int(v):
            return ref
    raise AssertionError(f"no rule matches id {pid}")


def insert_before_close(t, *edits):
    """edits: (span, line) pairs; insert each `line` just before its block's
    closing brace, highest offset first so earlier spans stay valid."""
    for span, line in sorted(edits, key=lambda e: -e[0][1]):
        t = t[: span[1] + 1] + line + t[span[1] + 1 :]
    return t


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

    def test_planted_serial_bd_merge_is_red(self):
        # The serial-path form of the same defect (rung 19 README, "Serial
        # delivery"): before the serial lowering keyed its batches on the
        # routing id, it fused the representative's multicast run with its
        # native residual into one dma_memcpy_nd. Fuse the first adjacent pair
        # on one shim whose first transfer starts on a multicast group id and
        # whose second carries another id, and drop the second transfer's sync.
        ser = fixture("span_ser")
        w = sbx_model.words(ser, sbx_model.entries(ser)[0])
        groups = {
            int(g)
            for g in re.findall(
                r"ctrl_pkt_mcast_group = (\d+)",
                open(f"{ser}/input_physical.mlir").read(),
            )
        }
        xfer = re.compile(
            r"[^\n]*dma_memcpy_nd\(%\w+\[0, 0, 0, (\d+)\]\[1, 1, 1, (\d+)\][^\n]*metadata = @(\w+)[^\n]*\n"
        )

        def edit(text):
            ts = list(xfer.finditer(text))
            for a, b in zip(ts, ts[1:]):
                oa, na, ob, nb = map(int, (*a.groups()[:2], *b.groups()[:2]))
                if (
                    a.group(3) == b.group(3)
                    and oa + na == ob
                    and (w[oa] & 0x1F) in groups
                    and (w[ob] & 0x1F) != (w[oa] & 0x1F)
                ):
                    first = a.group(0).replace(
                        f"[1, 1, 1, {na}]", f"[1, 1, 1, {na + nb}]", 1
                    )
                    sync = re.compile(r"[^\n]*aiex\.npu\.sync\([^\n]*\n").search(
                        text, b.end()
                    )
                    return (
                        text[: a.start()]
                        + first
                        + text[a.end() : b.start()]
                        + text[b.end() : sync.start()]
                        + text[sync.end() :]
                    )
            return text

        with Planted(ser, edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("MIXED-ID", out)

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

    def test_planted_overlay_only_reencode_is_a_cycle(self):
        # The overlay alone re-encodes memtile (1,1)'s control cube onto
        # arbiter 0, which the design's data flow into (1,1) uses; the config
        # device keeps arbiter 4. Column 1's control worm then shares arbiter 4
        # at (1,0) and arbiter 0 at (1,1) with that data worm, a cycle seen
        # only by walking the overlay's routes as well as the config's.
        prj = r17("column")
        rc, out = run("wormhole.py", prj)
        self.assertEqual(rc, 0, out)

        def fn(t):
            span = sbx_span(t, "switchbox_1_1")
            body = t[span[0] : span[1]]
            ref = rule_ref(body, 26)
            m = re.search(rf"{ref} = aie\.amsel<4> \((\d)\)", body)
            assert m, body
            j = span[0] + m.start()
            return t[:j] + t[j:].replace(
                m.group(0), f"{ref} = aie.amsel<0> ({m.group(1)})", 1
            )

        with Planted(prj, self.overlay_edit(fn), "input_physical.mlir") as p:
            rc, out = run("wormhole.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn(
            "sequence epoch 0: CYCLE closed by worm ctl:B_L3L2_1_shim_alloc", out
        )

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
        # The overlay's first multicast (the spare) rule removed.
        sp = spare(fixture("span"))

        def fn(t):
            return re.sub(rf"\n[^\n]*aie\.rule\(31, {sp}, %\w+\)[^\n]*", "", t, count=1)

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

    def test_fg1b_forced_span_enable_merge_is_order(self):
        # FG1b: the span enable merged into the post-prefix epoch (the awaits
        # just before the enable push removed) rides with column 1's residual
        # from another shim: the order oracle must call it an ORDER hazard, the
        # cross-shim merge the lowering must never make.
        def merge_enable(text):
            i = text.index("aie.runtime_sequence @config_1(")
            end = (
                text.index("aie.runtime_sequence", i + 1)
                if "aie.runtime_sequence" in text[i + 1 :]
                else len(text)
            )
            lines = text[i:end].split("\n")
            push = [
                n for n, l in enumerate(lines) if "aiex.dma_start_bd_chain_for" in l
            ]
            ctrl = [n for n in push if "@ctrlpkt_" in lines[n]]
            data_ops = (
                "aiex.dma_configure_task_for",
                "aiex.dma_start_task",
                "aiex.npu.dma_memcpy_nd",
            )
            first_data = next(
                n
                for n, l in enumerate(lines)
                if (n in push and "@ctrlpkt_" not in l)
                or (any(o in l for o in data_ops) and "@ctrlpkt_" not in l)
            )
            enable = max(n for n in ctrl if n < first_data)
            prev = max(n for n in ctrl if n < enable)
            keep = [
                l
                for n, l in enumerate(lines)
                if not (prev < n < enable and "aiex.dma_await_task" in l)
            ]
            assert len(keep) < len(
                lines
            ), "no await between the post-prefix pushes and the enable push"
            return text[:i] + "\n".join(keep) + text[end:]

        with Planted(fixture("span"), merge_enable) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("ORDER", out)

    def test_fg1b_control_harmless_edit_is_green(self):
        # FG1b's control: a plant through the same harness that changes the
        # text but not the schedule is green, so the ORDER above comes from the
        # merged enable, not from the harness.
        with Planted(
            fixture("span"),
            lambda t: t.replace(
                "aie.runtime_sequence @config_1(",
                "// fg1b control\n    aie.runtime_sequence @config_1(",
                1,
            ),
        ) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 0, out)

    def test_planted_rejoin_is_duplicate(self):
        # A second branch of the column multicast (the spare) from (0,2) up to
        # (0,3) on a fresh channel K. (0,3) routes it onto a fresh amsel that
        # drives only (0,3)'s existing North master, so (0,3) itself is
        # reached once and the branches rejoin at (0,4)'s South slave: (0,4)
        # and (0,5) receive the multicast twice. A walk that visits each port
        # once is blind to this.
        prj = fixture("col4")
        sp = spare(prj)

        def fn(t):
            below, above = sbx_span(t, "switchbox_0_2"), sbx_span(t, "switchbox_0_3")
            lo, hi = t[below[0] : below[1]], t[above[0] : above[1]]
            a, b = rule_ref(lo, sp), rule_ref(hi, sp)
            used = set(re.findall(r"masterset\(North : (\d+),", lo))
            used |= set(re.findall(r"packet_rules\(South : (\d+)\)", hi))
            k = min(set(map(str, range(6))) - used)
            taken = set(re.findall(r"aie\.amsel<(\d+)> \((\d+)\)", hi))
            arb, msel = min(
                (str(x), str(y))
                for x in range(6)
                for y in range(4)
                if (str(x), str(y)) not in taken
            )
            up = next(
                m
                for m in re.finditer(r"aie\.masterset\(North : \d+, ([^)]*)\)", hi)
                if b in re.findall(r"%\w+", m.group(1))
            )
            j = above[0] + up.end(1)
            t = t[:j] + ", %plant_am" + t[j:]
            above = sbx_span(t, "switchbox_0_3")
            below = sbx_span(t, "switchbox_0_2")
            return insert_before_close(
                t,
                (
                    above,
                    f"      %plant_am = aie.amsel<{arb}> ({msel})\n"
                    f"      aie.packet_rules(South : {k}) {{\n        aie.rule(31, {sp}, %plant_am)\n      }}\n",
                ),
                (below, f"      %plant = aie.masterset(North : {k}, {a})\n"),
            )

        with Planted(prj, self.overlay_edit(fn), "input_physical.mlir") as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn(f"DUPLICATE id {sp} reaches port (0,4) South:0 2 times", out)
        self.assertIn(f"DUPLICATE id {sp} reaches tile (0, 4) 2 times", out)
        self.assertNotIn(f"DUPLICATE id {sp} reaches tile (0, 3)", out)
        self.assertIn("tile (0, 4) receives", out)  # the repeat enters the sequence

    def test_planted_back_edge_is_loop(self):
        # (0,3)'s multicast amsel also drives South:K back into (0,2), which
        # routes the spare onto its multicast amsel again: a cycle.
        prj = fixture("col4")
        sp = spare(prj)

        def fn(t):
            below, above = sbx_span(t, "switchbox_0_2"), sbx_span(t, "switchbox_0_3")
            a = rule_ref(t[below[0] : below[1]], sp)
            b = rule_ref(t[above[0] : above[1]], sp)
            used = set(re.findall(r"masterset\(South : (\d+),", t[above[0] : above[1]]))
            used |= set(
                re.findall(r"packet_rules\(North : (\d+)\)", t[below[0] : below[1]])
            )
            k = min(set(map(str, range(4))) - used)
            return insert_before_close(
                t,
                (above, f"      %plant = aie.masterset(South : {k}, {b})\n"),
                (
                    below,
                    f"      aie.packet_rules(North : {k}) {{\n        aie.rule(31, {sp}, {a})\n      }}\n",
                ),
            )

        with Planted(prj, self.overlay_edit(fn), "input_physical.mlir") as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn(f"LOOP id {sp} returns to (0,3) South:", out)

    def test_planted_shim_south_master_is_exit(self):
        # The source shim's walked North amsel (the one carrying the spare)
        # also listed on its South:0 master: the multicast leaves the array.
        sp = spare(fixture("span"))

        def fn(t):
            span = sbx_span(t, "switchbox_0_0")
            body = t[span[0] : span[1]]
            a = rule_ref(body, sp)
            m = re.search(r"aie\.masterset\(South : 0, ([^)]*)\)", body)
            assert m and a not in re.findall(r"%\w+", m.group(1)), m
            j = span[0] + m.end(1)
            return t[:j] + f", {a}" + t[j:]

        with Planted(
            fixture("span"), self.overlay_edit(fn), "input_physical.mlir"
        ) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn(f"EXIT id {sp} leaves the array at (0,0) South:0", out)

    def test_planted_missing_shim_mux_is_no_mux(self):
        # Column 0's shim_mux loses its DMA:0 -> North connect, the channel
        # every column-0 control transfer is pushed on.
        def fn(t):
            span = sbx_span(t, "shim_mux_0_0")
            body = t[span[0] : span[1]]
            m = re.search(r"\n[^\n]*aie\.connect<DMA : 0, North : \d+>[^\n]*", body)
            assert m, body
            return t[: span[0] + m.start()] + t[span[0] + m.end() :]

        with Planted(
            fixture("span"), self.overlay_edit(fn), "input_physical.mlir"
        ) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("NO-MUX column 0 DMA:0", out)

    def test_planted_dropped_serial_syncs_is_order(self):
        # Serial schedule: each transfer is its own epoch, closed by an
        # npu.sync, and no single dropped sync merges two transfers that reach
        # one tile over different routes (adjacent transfers either share the
        # route or reach disjoint tiles). So drop EVERY sync from the multicast
        # prefix transfer (column 0, the spare, which also reaches column 1's
        # members) up to column 1's own residual for member (1,2): prefix and
        # residual then share an epoch and reach (1,2) from two shims.
        prj = fixture("span_ser")
        sp = spare(prj)
        w = sbx_model.words(prj, "config_1")
        phys = open(f"{prj}/input_physical.mlir").read()
        member = int(
            re.search(
                rf"aie\.tile\(1, 2\) \{{controller_id = #aie\.packet_info<pkt_type = 0, pkt_id = (\d+)>, ctrl_pkt_mcast_group = {sp}",
                phys,
            ).group(1)
        )
        copy = re.compile(
            r"dma_memcpy_nd\(%\w+\[0, 0, 0, (\d+)\][^\n]*metadata = @(\w+)"
        )

        def edit(text):
            start = text.index("aie.runtime_sequence @config_1(")
            first = last = None
            for m in copy.finditer(text, start):
                pid = w[int(m.group(1))] & 0x1F
                if (
                    first is None
                    and pid == sp
                    and m.group(2) == "ctrlpkt_col0_mm2s_chan0"
                ):
                    first = m.end()
                elif (
                    first is not None
                    and pid == member
                    and m.group(2) == "ctrlpkt_col1_mm2s_chan0"
                ):
                    last = m.start()
                    break
            assert first is not None and last is not None, (first, last)
            mid = re.sub(r"\n[^\n]*aiex\.npu\.sync\([^\n]*", "", text[first:last])
            return text[:first] + mid + text[last:]

        with Planted(prj, edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn(
            "config_1 [ctrl_pkt_overlay]: ORDER epoch 2 tile (1, 2): 2 unordered routes",
            out,
        )

    def test_no_payloads_fails(self):
        # A prj with the MLIR but no shipped payloads checks nothing: FAIL.
        prj = fixture("span")
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            dst = f"{tmp}/p.prj"
            os.makedirs(dst)
            for f in KEEP:
                shutil.copy(f"{prj}/{f}", dst)
            rc, out = run("deliver.py", dst)
        self.assertEqual(rc, 1, out)
        self.assertIn("NO-ENTRIES", out)

    def test_data_entries_are_not_delivery_entries(self):
        # The --data-only-entries partition siblings of an entry (`_cfg`,
        # `_data`, `_clr`) are not delivery entries.
        prj = fixture("span")
        base = sbx_model.entries(prj)
        with Planted(prj, lambda t: t + "\n") as p:
            for part in ("cfg", "data", "clr"):
                shutil.copy(
                    f"{p}/full_elf_main_{base[0]}.ctrlpkt.bin",
                    f"{p}/full_elf_main_{base[0]}_{part}.ctrlpkt.bin",
                )
            self.assertEqual(sbx_model.entries(p), base)

    def test_missing_payload_fails(self):
        # One runtime sequence's payload missing: the entry sets differ.
        prj = fixture("span")
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            dst = f"{tmp}/p.prj"
            os.makedirs(dst)
            for f in KEEP + ("full_elf_main_config_1.ctrlpkt.bin",):
                shutil.copy(f"{prj}/{f}", dst)
            rc, out = run("deliver.py", dst)
        self.assertEqual(rc, 1, out)
        self.assertIn("ENTRY-MISMATCH", out)

    def test_split_waves_are_epochs(self):
        # T4: a column-parallel phase issued in two drained waves (column 0's
        # chain pushed and awaited, then the others) is one epoch more over the
        # same transfers: schedule's rule (an epoch ends when nothing is in
        # flight) needs no change for the split-await probe.
        prj = fixture("off4")
        base = sbx_model.epochs(prj, "config_1")

        def edit(t):
            i = t.index("aie.runtime_sequence @config_1(")
            aw = re.compile(r"\n[^\n]*aiex\.dma_await_task\(%0\)[^\n]*").search(t, i)
            t = t[: aw.start()] + t[aw.end() :]
            push = re.compile(
                r"\n[^\n]*%0 = aiex\.dma_start_bd_chain_for[^\n]*"
            ).search(t, i)
            return t[: push.end()] + aw.group(0) + t[push.end() :]

        with Planted(prj, edit) as p:
            got = sbx_model.epochs(p, "config_1")
        self.assertEqual(len(got), len(base) + 1)
        self.assertEqual(
            sorted(x for e in got for x in e), sorted(x for e in base for x in e)
        )


class DesignDevice(unittest.TestCase):
    """deliver.py walks the design device each entry loads as well as the
    overlay; wormhole.py and deliver.py resolve that device themselves."""

    def test_planted_design_only_dropped_rule_is_red(self):
        # Rung 17 span: a control rule dropped from @sequence_config only.
        # The overlay still routes the transfer; the design device, whose
        # routes the switches run once its switch writes land, does not.
        prj = r17("span")
        edit, (c, r, b, ch, pid) = drop_walked_rule(prj, "sequence", "sequence_config")
        rc, out = run("deliver.py", prj)
        self.assertEqual(rc, 0, out)
        with Planted(prj, edit, "input_physical.mlir") as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn(
            f"sequence [sequence_config]: UNMATCHED id {pid} at ({c},{r}) {b}:{ch}", out
        )
        self.assertNotIn("[ctrl_pkt_overlay]: UNMATCHED", out)

    def test_design_device_is_resolved_from_the_load_pdi(self):
        # Rung 16's design device is @baseline_1, not @<entry>_config.
        prj = r16()
        rc, out = run("deliver.py", prj)
        self.assertEqual(rc, 0, out)
        self.assertIn("config_1: walked ctrl_pkt_overlay, baseline_1", out)
        rc, out = run("wormhole.py", prj)
        self.assertEqual(rc, 0, out)
        self.assertIn("config_1: config device baseline_1", out)
        self.assertIn("SAFE (0 findings)", out)

    def test_ambiguous_design_device_fails_naming_candidates(self):
        def edit(text):
            return text.replace(
                "aiex.npu.load_pdi {device_ref = @baseline_1}",
                "aiex.npu.load_pdi {device_ref = @baseline_1}\n"
                "      aiex.npu.load_pdi {device_ref = @bogus_2}",
                1,
            )

        with Planted(r16(), edit, "npu_materialized.mlir") as p:
            for tool in ("deliver.py", "wormhole.py"):
                rc, out = run(tool, p)
                self.assertNotEqual(rc, 0, out)
                self.assertIn(
                    "config_1: AMBIGUOUS design device: baseline_1, bogus_2", out
                )

    def test_part_entry_loads_its_parent_design_device(self):
        # A --data-only-entries part (_cfg, _data, _clr) is split off after
        # materialization, so npu_materialized.mlir has no sequence of its own:
        # it loads its parent entry's design device (plan p1 Task D).
        prj = fixture("span")
        base = sbx_model.entries(prj)[0]
        want = sbx_model.design_device(prj, base)
        for part in sbx_model.PARTS:
            self.assertEqual(sbx_model.design_device(prj, base + part), want)
        with self.assertRaises(SystemExit):
            sbx_model.design_device(prj, base + "_bogus")

    def test_nop_is_not_a_delivery_entry(self):
        # --data-only-entries adds main:nop (an empty payload, no design
        # device): deliver and wormhole walk the delivery entries only.
        prj = fixture("span")
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            q = os.path.join(t, os.path.basename(prj))
            shutil.copytree(prj, q)
            open(os.path.join(q, "full_elf_main_nop.ctrlpkt.bin"), "wb").close()
            self.assertEqual(sbx_model.entries(q), sbx_model.entries(prj))
        self.assertTrue(sbx_model.is_part("nop"))
        self.assertFalse(sbx_model.is_part("config_1"))


class SerialSync(unittest.TestCase):
    """A serial control transfer is closed only by an npu.sync on its own
    (column, MM2S channel)."""

    def test_planted_wrong_channel_sync_is_red(self):
        # The first control transfer's sync moved from channel 0 to channel 1
        # (its direction constant, 1, reused as the channel operand): nothing
        # control is in flight there, so it closes nothing. Each later sync on
        # column 0 channel 0 then consumes the transfer before its own, the
        # last column-0 transfer is never closed, and every epoch after the
        # first push holds that channel's transfers alongside the others.
        prj = fixture("span_ser")
        rc, out = run("deliver.py", prj)
        self.assertEqual(rc, 0, out)

        def edit(text):
            i = text.index("aie.runtime_sequence @config_1(")
            m = re.compile(r"aiex\.npu\.sync\((%\w+), (%\w+), (%\w+), (%\w+),").search(
                text, i
            )
            j = m.start(4)
            return text[:j] + m.group(3) + text[m.end(4) :]

        with Planted(prj, edit) as p:
            rc, out = run("deliver.py", p)
            rcw, outw = run("wormhole.py", p)
        self.assertEqual(rc, 1, out)
        self.assertRegex(
            out,
            r"config_1: UNCLOSED control transfer @\d+\+\d+ on ctrlpkt_col0_mm2s_chan0",
        )
        self.assertIn("config_1 [ctrl_pkt_overlay]: ORDER", out)
        self.assertEqual(rcw, 1, outw)
        self.assertIn("UNCLOSED", outw)

    def test_planted_stray_sync_is_red(self):
        # A copy of the first config_1 MM2S sync inserted just before it: the
        # copy consumes the transfer, so the original then waits on a channel
        # with nothing in flight -- a sync that would never fire on hardware.
        prj = fixture("span_ser")

        def edit(text):
            i = text.index("aie.runtime_sequence @config_1(")
            m = re.compile(r"\n(\s*aiex\.npu\.sync\([^\n]*)").search(text, i)
            return text[: m.start()] + "\n" + m.group(1) + text[m.start() :]

        with Planted(prj, edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("config_1: STRAY-SYNC", out)

    def test_planted_control_without_token_is_red(self):
        # The first config_1 control memcpy loses issue_token = true: no sync
        # can close it on hardware.
        prj = fixture("span_ser")

        def edit(text):
            i = text.index("aie.runtime_sequence @config_1(")
            j = text.index("issue_token = true", i)
            return (
                text[:j] + "issue_token = false" + text[j + len("issue_token = true") :]
            )

        with Planted(prj, edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("config_1: NO-TOKEN control transfer", out)

    def test_real_serial_syncs_pair(self):
        prj = fixture("span_ser")
        for entry in sbx_model.entries(prj):
            eps, probs = sbx_model.schedule(prj, entry)
            self.assertEqual(probs, [], entry)
            # serial: one transfer per epoch
            self.assertTrue(all(len(e) == 1 for e in eps), entry)


class ArmCounts(unittest.TestCase):
    """arm_counts.py (paper T5/T11): counts read from the emitted artifacts, never modelled."""

    def row(self, path, entry="config_1"):
        _pairs, rows, extra = arm_counts.collect(path)
        r = next(x for x in rows if x["entry"] == entry)
        return dict(r, **extra[entry])

    def cli(self, *args):
        r = subprocess.run(
            ["python3", f"{HERE}/arm_counts.py", *args], capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    def test_core_enable_predicate(self):
        W = sync_model.PayloadWrite
        self.assertEqual(
            arm_counts.CORE_CONTROL, regmap._lookup("core", "CORE_CONTROL")
        )
        self.assertTrue(arm_counts.is_enable(W(0, 2, 0x32000, 1, 0, (), 0)))
        # bit 0 clear: a core held, not enabled
        self.assertFalse(arm_counts.is_enable(W(0, 2, 0x32000, 0, 0, (), 0)))
        # the same offset on a memtile is data memory
        self.assertFalse(arm_counts.is_enable(W(0, 1, 0x32000, 1, 0, (), 0)))
        self.assertFalse(arm_counts.is_enable(W(0, 2, 0x32004, 1, 0, (), 0)))

    def test_resolve_layouts(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            layout = {  # .prj -> (its config JSON, its .elf)
                "rung/x.prj": ("ctrl_pkt_overlay_config.json", "rung/x.elf"),
                "llama/fused_op_fused.mlir.d": (
                    "full_elf_config.json",
                    "llama/fused_op.elf",
                ),
                "wholectx/full_c1_warm.prj": (
                    "full_elf_config.json",
                    "wholectx/full_c1_warm.elf",
                ),
                "wholectx/full_c2_warm.prj": (
                    "full_elf_config.json",
                    "wholectx/full_c2_warm.elf",
                ),
            }
            for prj, (cfg, elf) in layout.items():
                os.makedirs(f"{t}/{prj}")
                with open(f"{t}/{prj}/{cfg}", "w") as f:
                    f.write('{"xrt-kernels": [{}]}')
                with open(f"{t}/{elf}", "w"):
                    pass
            want = [(f"{t}/rung/x.elf", f"{t}/rung/x.prj")]
            self.assertEqual(arm_counts.resolve(f"{t}/rung"), want)
            self.assertEqual(arm_counts.resolve(f"{t}/rung/x.prj/"), want)
            self.assertEqual(arm_counts.resolve(f"{t}/rung/x.elf"), want)
            self.assertEqual(
                arm_counts.resolve(f"{t}/llama"),
                [(f"{t}/llama/fused_op.elf", f"{t}/llama/fused_op_fused.mlir.d")],
            )
            self.assertEqual(
                [p for _e, p in arm_counts.resolve(f"{t}/wholectx")],
                [f"{t}/wholectx/full_c1_warm.prj", f"{t}/wholectx/full_c2_warm.prj"],
            )
            with open(f"{t}/rung/y.elf", "w"):
                pass
            with self.assertRaises(SystemExit):  # an .elf with no .prj
                arm_counts.resolve(f"{t}/rung")

    def test_transfers_listing(self):
        """--transfers (F2): ordered transfers with phase, shim, target tiles; teardown = non-enable after a data push."""
        W = sync_model.PayloadWrite
        P = sync_model.Push
        pk = lambda off: (off, 1, 0, ())
        pkts = [pk(0), pk(4), pk(8), pk(12), pk(16)]
        cfg = P(
            0,
            0,
            1,
            0,
            True,
            [sync_model.BD(0, 0, 0, 8)],
            control=True,
            writes=[W(0, 1, 0xA0000, 5, 0, (), 0), W(0, 1, 0xA0004, 0, 0, (), 1)],
        )
        base = P(
            0,
            0,
            1,
            0,
            True,
            [sync_model.BD(1, 0, 8, 4)],
            control=True,
            writes=[W(0, 2, 0x100, 1, 1, (), 2), W(0, 3, 0x100, 1, 1, (), 2)],
        )
        en = P(
            0,
            0,
            1,
            0,
            True,
            [sync_model.BD(2, 0, 12, 4)],
            control=True,
            writes=[W(0, 2, arm_counts.CORE_CONTROL, 1, 2, (), 3)],
        )
        data = P(0, 0, 1, 1, True, [sync_model.BD(0, 1, 0, 8)])
        td = P(
            0,
            0,
            1,
            0,
            True,
            [sync_model.BD(3, 0, 16, 4)],
            control=True,
            writes=[W(0, 2, 0x100, 0, 3, (), 4)],
        )
        ev = [
            cfg,
            sync_model.Sync(0, 0, 1, 0),
            base,
            en,
            data,
            td,
            sync_model.Sync(0, 0, 1, 0),
        ]
        got = arm_counts.transfers_of(sync_model.Entry("e", ev), pkts)
        tr = [e for e in got if e["ev"] == "transfer"]
        self.assertEqual(
            [e["phase"] for e in tr],
            ["configuration", "configuration", "enable", "teardown"],
        )
        self.assertEqual(tr[0]["tiles"], [(0, 1, "mem", 2)])
        self.assertEqual(tr[0]["zero"], 1)
        self.assertEqual(tr[1]["base"], 2)  # one packet delivered to two tiles
        self.assertEqual(
            [e["ev"] for e in got],
            ["transfer", "await", "transfer", "transfer", "data", "transfer", "await"],
        )
        self.assertIn("base x2", arm_counts.format_transfers(got)[2])

    def test_column_parallel_counts(self):
        prj = fixture("off4")
        r = self.row(prj)
        want = dict(
            W=12,
            BW=25,
            MW=11,
            SYNC=11,
            PATCH=25,
            LOADPDI=0,
            pushes=12,
            bd_writes=25,
            cp_write_bytes=892,
            ctrl_pushes=10,
            ctrl_awaits=10,
            crit_awaits=3,
            transfers=23,
            epochs=3,
            enable_epochs=1,
            ctrl_bytes=8632,
        )
        self.assertEqual({k: r[k] for k in want}, want)
        al, busiest, nlanes = sbx_model.allocs(prj), [], []
        for ep in sbx_model.epochs(prj, "config_1"):
            per = {}
            for alloc, _off, n in ep:
                per[al[alloc][0]] = per.get(al[alloc][0], 0) + n
            busiest.append(max(per.values()))
            nlanes.append(len(per))
        self.assertEqual(r["busiest_words"], busiest)
        # per epoch: the lanes streaming in it and the most awaits one lane pays (their sum is crit_awaits)
        self.assertEqual(r["epoch_lanes"], nlanes)
        self.assertEqual(sum(r["epoch_crit_awaits"]), r["crit_awaits"])
        self.assertTrue(
            all(0 < c <= a for c, a in zip(r["epoch_crit_awaits"], r["epoch_awaits"]))
        )
        self.assertEqual(r["busiest_words_sum"], sum(busiest))
        lanes = r["lanes"].values()
        self.assertEqual(sum(v["ctrl_awaits"] for v in lanes), 10)
        self.assertEqual(r["max_lane_words"], max(v["ctrl_words"] for v in lanes))
        self.assertEqual(r["epoch_enable"], [False, True, False])
        self.assertEqual(r["enable_awaits"], r["epoch_awaits"][1])
        init = self.row(
            prj, "init"
        )  # the one-time setup: the overlay load and its size
        self.assertEqual(
            (init["LOADPDI"], init["loadpdi_bytes"]),
            (1, os.path.getsize(f"{prj}/ctrl_pkt_overlay.pdi")),
        )
        self.assertEqual(r["loadpdi_bytes"], 0)

    def test_serial_counts(self):
        # Serial: every control transfer is its own awaited epoch.
        r = self.row(fixture("span_ser"))
        self.assertEqual(
            (
                r["transfers"],
                r["epochs"],
                r["ctrl_awaits"],
                r["crit_awaits"],
                r["ctrl_pushes"],
            ),
            (21, 21, 21, 21, 21),
        )
        self.assertEqual((r["enable_epochs"], r["enable_awaits"]), (1, 1))

    def test_merge_enable_drops_the_enable_epoch(self):
        # G1 on rung 19 COLS=2 off: the enables ride the config chains -- one
        # epoch, one critical-path await and two total awaits fewer, same
        # transfers and payload, no enable awaits left.
        d = self.row(built("d1_r19_c2_off_ps1"))
        g = self.row(built("g1_r19_c2_off_ps1"))
        self.assertEqual(
            (d["epochs"], d["crit_awaits"], d["ctrl_awaits"], d["enable_epochs"]),
            (3, 3, 12, 1),
        )
        self.assertEqual(
            (g["epochs"], g["crit_awaits"], g["ctrl_awaits"], g["enable_epochs"]),
            (2, 2, 10, 0),
        )
        self.assertEqual((d["enable_awaits"], g["enable_awaits"]), (2, 0))
        self.assertEqual(
            (g["transfers"], g["ctrl_bytes"]), (d["transfers"], d["ctrl_bytes"])
        )

    def test_vs_is_the_per_entry_delta(self):
        lines = self.cli(built("d1_r19_c2_off_ps1"), "--vs", built("g1_r19_c2_off_ps1"))
        hdr = lines[0].split(",")
        row = dict(
            zip(hdr, next(l for l in lines if l.startswith("config_1,")).split(","))
        )
        self.assertEqual(
            (
                row["ctrl_awaits"],
                row["crit_awaits"],
                row["epochs"],
                row["transfers"],
                row["bd_writes"],
            ),
            ("2", "1", "1", "0", "0"),
        )

    def test_cli_summary_and_resets(self):
        prj = fixture("off4")
        lines = self.cli(prj)
        self.assertEqual(lines[0].split(",")[:3], ["entry", "W", "BW"])
        self.assertEqual(
            lines[-1], "SUMMARY elfs=1 entries=2 ctrl_entries=2 enable_entries=2"
        )
        out = "\n".join(self.cli(prj, "--resets"))
        self.assertIn("init loadpdi=1 empty=0 devices=ctrl_pkt_overlay", out)
        self.assertIn("config_1 loadpdi=0 empty=0 devices=-", out)
        self.assertIn(
            "RESETS init_loadpdi=1 init_empty=0 entry_loadpdi=0-0 entry_empty=0-0", out
        )

    def test_incumbent_rows(self):
        # T11 and the incumbents: write32 resets once, in main:init (the empty
        # image); loadpdi reloads the configuration image in its entry and has
        # no init. Neither has a control payload, so the control fields are n/a.
        _p, rows, extra = arm_counts.collect(r17c("rv2_w32_c8"))
        init, seq = rows
        self.assertEqual((init["kind"], init["LOADPDI"], init["empty"]), ("init", 1, 1))
        self.assertEqual(extra["init"]["loadpdi_devices"], ["empty_0"])
        self.assertEqual((seq["LOADPDI"], seq["cp_write_bytes"]), (0, 113552))
        self.assertNotIn("epochs", seq)
        line = next(
            l for l in self.cli(r17c("rv2_w32_c8")) if l.startswith("sequence,")
        )
        self.assertTrue(line.endswith(",n/a"))
        _p, rows, extra = arm_counts.collect(r17c("rv2_lpdi_c8"))
        self.assertEqual([r["kind"] for r in rows], ["entry"])
        self.assertEqual(extra["sequence"]["loadpdi_devices"], ["sequence_config"])

    def test_multi_elf_rows_are_labelled(self):
        # A whole-context arm is N full ELFs in one dir: every ELF is read and
        # each row is labelled <elf stem>:<entry>.
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            for stem, name in (("a", "off4"), ("b", "span")):
                prj = os.path.abspath(fixture(name))
                shutil.copy(prj[: -len(".prj")] + ".elf", f"{t}/{stem}.elf")
                os.symlink(prj, f"{t}/{stem}.prj")
            pairs, rows, _x = arm_counts.collect(t)
            self.assertEqual(len(pairs), 2)
            labels = [r["entry"] for r in rows]
            self.assertEqual(labels[:3], ["a:init", "a:config_1", "a:config_2"])
            self.assertIn("b:config_1", labels)
            self.assertEqual(arm_counts.summary(rows, pairs)["elfs"], 2)


class ArtifactDiff(unittest.TestCase):
    """artifact_diff.py --map compares a renamed artifact by content (plan p1 Task C)."""

    def arm(self, root, tag, change=False):
        prj = fixture("off4")
        d = os.path.join(root, tag.strip("_"))
        os.makedirs(f"{d}/x{tag}.prj")
        shutil.copy(prj[: -len(".prj")] + ".elf", f"{d}/x{tag}.elf")
        b = f"{prj}/npu_insts_full_elf_main_config_1.bin"
        with open(b, "rb") as f:
            data = f.read()
        if change:
            data = data[:-1] + bytes([data[-1] ^ 1])
        with open(f"{d}/x{tag}.prj/{os.path.basename(b)}", "wb") as f:
            f.write(data)
        return d

    def diff(self, *args):
        r = subprocess.run(
            ["python3", f"{HERE}/artifact_diff.py", *args],
            capture_output=True,
            text=True,
        )
        return r.returncode, r.stdout.strip()

    def test_map_compares_a_renamed_artifact_by_content(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            a, b = self.arm(t, "_par"), self.arm(t, "_ser")
            rc, out = self.diff(a, b)
            self.assertEqual(rc, 1)
            self.assertIn("elf only in old: x_par.elf", out)
            self.assertEqual(self.diff("--map", "_par=_ser", a, b), (0, "identical"))

    def test_map_still_reports_a_content_change(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            a, b = self.arm(t, "_par"), self.arm(t, "_ser", change=True)
            rc, out = self.diff("--map", "_par=_ser", a, b)
            self.assertEqual(rc, 1)
            self.assertRegex(out, r"^bin ")


class NetStats(unittest.TestCase):
    def test_sequence_config_is_seen(self):
        # rung 17 span: the design device holds a 4-rule memtile port the
        # overlay device does not (the data leg merges there).
        path = r17("span") + "/input_physical.mlir"
        out = subprocess.run(
            ["python3", f"{HERE}/net_stats.py", path, str(spare(r17("span"))), "--all"],
            capture_output=True,
            text=True,
        ).stdout
        self.assertIn("device @ctrl_pkt_overlay:", out)
        self.assertIn("device @sequence_config:", out)
        self.assertRegex(
            out,
            r"device @sequence_config: max rules on a slave port: 4 at \d+ port\(s\):.*mem_tile_1_1 South:2",
        )


class Reach(unittest.TestCase):
    def test_real_builds_reach(self):
        for prj in (
            fixture("span"),
            fixture("span_ser"),
            fixture("col4"),
            fixture("off4"),
            r17("span"),
            r17("column"),
            r16(),
        ):
            rc, out = run("reach.py", prj)
            self.assertEqual(rc, 0, f"{prj}\n{out}")
            self.assertIn("0 mismatched", out)

    def test_planted_extra_master_is_extra(self):
        # (0,2)'s control amsel also drives a DMA master on the overlay.
        def fn(t):
            span = sbx_span(t, "switchbox_0_2")
            body = t[span[0] : span[1]]
            m = re.search(r"aie\.masterset\(TileControl : 0, (%\w+)", body)
            return insert_before_close(
                t, (span, f"      %plant = aie.masterset(DMA : 1, {m.group(1)})\n")
            )

        with Planted(
            fixture("col4"), device_edit("ctrl_pkt_overlay", fn), "input_physical.mlir"
        ) as p:
            rc, out = run("reach.py", p)
        self.assertEqual(rc, 1, out)
        self.assertRegex(
            out, r"ctrl_pkt_overlay id \d+ src .*EXTRA \[\(0, 2, 'DMA', 1\)\]"
        )

    def test_planted_dropped_rule_is_missing(self):
        sp = spare(fixture("span"))

        def fn(t):
            return re.sub(rf"\n[^\n]*aie\.rule\(31, {sp}, %\w+\)[^\n]*", "", t, count=1)

        with Planted(
            fixture("span"), device_edit("ctrl_pkt_overlay", fn), "input_physical.mlir"
        ) as p:
            rc, out = run("reach.py", p)
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, rf"ctrl_pkt_overlay id {sp} src .*MISSING \[\(")
        self.assertIn("UNMATCHED", out)

    def test_planted_design_only_dropped_rule_is_missing(self):
        edit, _ = drop_walked_rule(r17("span"), "sequence", "sequence_config")
        with Planted(r17("span"), edit, "input_physical.mlir") as p:
            rc, out = run("reach.py", p)
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"sequence_config id \d+ src .*MISSING")


class NetCheck(unittest.TestCase):
    def test_four_column_span_leaves_the_shim_row(self):
        # measured: rung 17 COLS=4 span turns East at rows 3 and 4
        prj = r17c("b1_r17_c4_span_ps1")
        rc, out = run("net_check.py", prj)
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"EW-ABOVE-SHIM .*row [34]")

    def test_eight_column_span_is_on_the_shim_row(self):
        prj = r17c("b1_r17_c8_span_ps1")
        rc, out = run("net_check.py", prj)
        self.assertEqual(rc, 0, out)

    def test_hop_outside_range_is_red(self):
        # the 8-column net checked against a narrowed range: a hop past column 3
        prj = r17c("b1_r17_c8_span_ps1")
        r = subprocess.run(
            ["python3", f"{HERE}/net_check.py", prj, "--range", "0-3"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("OUT-OF-RANGE", r.stdout)

    @staticmethod
    def sbx_edit(old, new):
        # the overlay's switchbox (3,2) on rung 17 C=8 span: South:1 holds one
        # rule, aie.rule(31, 23, %2), and %2 drives North:5 and TileControl
        def fn(t):
            span = sbx_span(t, "switchbox_3_2")
            body = t[span[0] : span[1]]
            assert body.count(old) == 1, body
            return t[: span[0]] + body.replace(old, new) + t[span[1] :]

        return device_edit("ctrl_pkt_overlay", fn)

    def test_folded_spare_is_followed(self):
        # a cube wider than exact that still matches 23 (23 & 28 == 20)
        edit = self.sbx_edit("aie.rule(31, 23, %2)", "aie.rule(28, 20, %2)")
        with Planted(r17c("b1_r17_c8_span_ps1"), edit, "input_physical.mlir") as p:
            rc, out = run("net_check.py", p)
        self.assertEqual(rc, 0, out)
        self.assertIn(
            "device @ctrl_pkt_overlay spare 23 src (0,DMA:0) cols 0-7: 48 hops", out
        )

    def test_east_master_above_the_shim_row_is_red(self):
        edit = self.sbx_edit(
            "aie.masterset(North : 5, %2)", "aie.masterset(East : 5, %2)"
        )
        with Planted(r17c("b1_r17_c8_span_ps1"), edit, "input_physical.mlir") as p:
            rc, out = run("net_check.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn(
            "EW-ABOVE-SHIM device @ctrl_pkt_overlay spare 23 at (3,2) East:5 row 2", out
        )


class Deadlock(unittest.TestCase):
    def test_two_shared_arbiters_is_a_cycle(self):
        w = {
            "g1": (True, {((1, 2), 5), ((2, 2), 5)}),
            "g2": (True, {((1, 2), 5), ((2, 2), 5)}),
        }
        self.assertEqual(len(wormhole.cycles(w)), 1)

    # A tree worm holds every arbiter on every branch, so its resources are one
    # unordered set: a cross-branch cycle is the two-shared case above by
    # construction.

    def test_single_shared_arbiter_is_safe(self):
        w = {"a": (True, {("s1", 5), ("s2", 5)}), "b": (True, {("s2", 5), ("s3", 4)})}
        self.assertEqual(wormhole.cycles(w), [])

    def test_control_vs_data_cycle(self):
        w = {"ctl": (True, {("m", 5), ("c", 5)}), "dat": (False, {("m", 5), ("c", 5)})}
        self.assertEqual(len(wormhole.cycles(w)), 1)

    def test_data_only_cycle_is_not_reported(self):
        w = {"d1": (False, {("m", 0), ("c", 0)}), "d2": (False, {("m", 0), ("c", 0)})}
        self.assertEqual(wormhole.cycles(w), [])

    def test_tct_legs_are_modelled(self):
        # The completion-token legs are in the graph of every epoch.
        prj = fixture("span")
        for entry in sbx_model.entries(prj):
            per_epoch, _ = wormhole.epoch_worms(prj, entry, f"{entry}_config")
            for e, worms in per_epoch:
                self.assertTrue(
                    any(k.startswith("tct:") for k in worms), f"{entry} epoch {e}"
                )

    def test_planted_undrained_prefix_is_a_cycle(self):
        # The span fixture is SAFE: its column-0 multicast prefix is drained
        # before column 1's residuals start. Dropping that await puts both in
        # one epoch, where the prefix (entering (1,2) from the West) and the
        # residual worm (from (1,1) below) both hold arbiter 5 at (1,2) and
        # (1,3): a control-vs-control two-resource share.
        prj = fixture("span")
        rc, out = run("wormhole.py", prj)
        self.assertEqual(rc, 0, out)
        self.assertIn("SAFE (0 findings)", out)

        def edit(text):
            return re.sub(
                r"\n[^\n]*aiex\.dma_await_task\(%0\)[^\n]*", "", text, count=1
            )

        with Planted(prj, edit) as p:
            rc, out = run("wormhole.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn(
            "config_1 epoch 0: CYCLE closed by worm ctl:ctrlpkt_col1_mm2s_chan0", out
        )
        self.assertIn("UNSAFE", out)

    def test_merged_disjoint_prefixes_are_one_epoch_and_safe(self):
        # rung 17 two groups (0-3/4-7) after the shared drain: both prefix
        # chains in one epoch, and the wormhole check (real switchboxes, data in
        # flight) finds no cycle in it.
        prj = r17c("d_g3_ps1")
        allocs = [
            sorted({a for a, _, _ in ep}) for ep in sbx_model.epochs(prj, "sequence")
        ]
        self.assertIn(["A_L3L2_2_shim_alloc", "ctrlpkt_col0_mm2s_chan0"], allocs)
        rc, out = run("wormhole.py", prj)
        self.assertEqual(rc, 0, out)
        self.assertIn("SAFE (0 findings)", out)

    def test_independent_rest_joins_prefix_epoch_and_is_safe(self):
        # rung 17 SPAN_GROUPS=0-3 on 8 columns: columns 4-7 hold no prefix
        # tree tile, so their enable chains ride the prefix epoch; the enable
        # phase is one epoch and the wormhole check finds no cycle.
        prj = r17c("d3_g4_ps1")
        eps = sbx_model.epochs(prj, "sequence")
        self.assertEqual(len(eps), 4)
        rc, out = run("wormhole.py", prj)
        self.assertEqual(rc, 0, out)
        self.assertIn("SAFE (0 findings)", out)

        # red side: the prefix epoch's await dropped keeps the prefix in
        # flight with the residuals, which the check must call a cycle
        def edit(text):
            return re.sub(
                r"\n[^\n]*aiex\.dma_await_task\(%0\)[^\n]*", "", text, count=1
            )

        with Planted(prj, edit) as p:
            rc, out = run("wormhole.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("UNSAFE", out)


class Latency(unittest.TestCase):
    def test_invocation_stats_and_pick(self):
        import lat_stats

        a = lat_stats.invocation_stats([10.0, 11.0, 12.0, 13.0, 100.0])
        self.assertEqual(a["min"], 10.0)
        self.assertEqual(a["median"], 12.0)
        # min varies little across invocations, median a lot: pick min
        inv = [
            lat_stats.invocation_stats([10 + e, 20 + 5 * i, 30 + 9 * i])
            for i, e in enumerate([0.1, -0.1, 0.0, 0.2])
        ]
        self.assertEqual(lat_stats.pick_statistic(inv), "min")

    def test_power_n(self):
        import lat_stats

        self.assertEqual(lat_stats.power_n(4.8, 1.0), 362)

    def test_paired_counts_signs(self):
        import lat_stats

        p = lat_stats.paired({1: 10, 2: 12, 3: 9}, {1: 8, 2: 12, 3: 10})
        self.assertEqual((p["n"], p["pos"], p["neg"]), (3, 1, 1))

    def test_read_samples_takes_timed_completed_run_only(self):
        import lat_stats

        with tempfile.NamedTemporaryFile(
            "w", suffix=".samples", delete=False, dir=os.environ.get("TMPDIR")
        ) as f:
            f.write(
                "pass instance stream us completed\n-1 0 init 5.0 1\n"
                "0 1 run 90.5 1\n1 1 run 91.5 0\n2 1 run 92.0 1\n"
            )
        self.assertEqual(lat_stats.read_samples(f.name), [90.5, 92.0])

    def test_campaign_blocks_and_shuffles_per_rep(self):
        import campaign

        order = []

        def fake(rung, name, flags, log, smp, runner=None):
            order.append(name)
            return (0, 0, "PASS")

        arms = [("17", "a", ""), ("17", "b", ""), ("17", "c", "")]
        campaign.run_campaign(
            arms, reps=4, seed=7, tag="t", run_arm=fake, out=os.devnull
        )
        reps = [order[i : i + 3] for i in range(0, 12, 3)]
        self.assertTrue(all(sorted(r) == ["a", "b", "c"] for r in reps))
        self.assertGreater(len({tuple(r) for r in reps}), 1)

    def test_campaign_timeout_stops_without_rerun(self):
        import campaign

        calls = []

        def fake(rung, name, flags, log, smp, runner=None):
            calls.append(name)
            return (1, 1, "FAIL")  # one timeout

        ok = campaign.run_campaign(
            [("17", "a", "")], reps=3, seed=1, tag="t", run_arm=fake, out=os.devnull
        )
        self.assertFalse(ok)
        self.assertEqual(calls, ["a"])

    def test_campaign_mismatch_gets_one_rerun(self):
        import campaign

        calls = []

        def fake(rung, name, flags, log, smp, runner=None):
            calls.append(name)
            with open(log, "w") as f:
                f.write("result=FAIL (1 mismatch(es))\n")
            return (1, 0, "FAIL")  # completed, output mismatch, no timeout

        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            saved = os.environ.get("TMPDIR")
            os.environ["TMPDIR"] = d
            try:
                ok = campaign.run_campaign(
                    [("17", "a", "")],
                    reps=3,
                    seed=1,
                    tag="t",
                    run_arm=fake,
                    out=os.devnull,
                )
            finally:
                os.environ["TMPDIR"] = saved
        self.assertFalse(ok)
        self.assertEqual(calls, ["a", "a"])

    def test_campaign_label_at_builddir(self):
        # ruling 3: "<label>@<builddir>" splits the log/sample/out-file key
        # (label) from what run_arm's builddir-keyed name argument (BUILDDIR=
        # and the test.exe cwd) uses; a bare name means both are the same.
        import campaign

        calls = []

        def fake(rung, name, flags, log, smp, runner=None):
            calls.append((name, log))
            return (0, 0, "PASS")

        arms = [("17", "full@x", "A=1"), ("17", "data@x", "A=2")]
        with tempfile.NamedTemporaryFile(
            "w", delete=False, dir=os.environ.get("TMPDIR")
        ) as f:
            outpath = f.name
        campaign.run_campaign(arms, reps=1, seed=1, tag="t", run_arm=fake, out=outpath)
        names = [name for name, _ in calls]
        self.assertEqual(names, ["x", "x"])
        logs = [log for _, log in calls]
        self.assertTrue(any("_full_" in l for l in logs))
        self.assertTrue(any("_data_" in l for l in logs))
        lines = open(outpath).read().splitlines()
        self.assertTrue(any(l.startswith("rep=1 full ") for l in lines))
        self.assertTrue(any(l.startswith("rep=1 data ") for l in lines))

    def test_run_arm_real_with_injected_runner(self):
        # exercises the real run_arm (not a fake), with a fake runner in
        # place of subprocess.run, over its three outcomes: a build that
        # prints "==>" is NOTRUN; a dry run with no test.exe line is NOTRUN
        # (regression: used to raise StopIteration); and the normal path,
        # where the started command is the dry-run line with its leading
        # "cd <dir> && " stripped, cwd = "<rung dir>/<name>".
        import campaign

        class Result:
            def __init__(self, returncode=0, stdout="", stderr=""):
                self.returncode = returncode
                self.stdout = stdout
                self.stderr = stderr

        def build_notrun(cmd, shell=True, cwd=None, **kw):
            return Result(0, "==>  clang    x/test.exe\n", "")

        rc, to, res = campaign.run_arm(
            "17", "x", "", os.devnull, "", runner=build_notrun
        )
        self.assertEqual((rc, to, res), (3, -1, "NOTRUN"))

        def no_test_exe_line(cmd, shell=True, cwd=None, **kw):
            if "make -n" in cmd:
                return Result(0, "echo nothing to run here\n", "")
            return Result(0, "", "")

        rc, to, res = campaign.run_arm(
            "17", "x", "", os.devnull, "", runner=no_test_exe_line
        )
        self.assertEqual((rc, to, res), (4, -1, "NOTRUN"))

        dry_line = 'cd x && ./test.exe 1 --tag "_t" --samples /tmp/s\n'
        log_body = "summary: 1 done, 0 timeouts\nMETRICS ... result=PASS\n"
        started = []

        def normal(cmd, shell=True, cwd=None, stdout=None, stderr=None, **kw):
            started.append({"cmd": cmd, "cwd": cwd})
            if stdout is not None:
                stdout.write(log_body)
                return Result(0)
            if "make -n" in cmd:
                return Result(0, dry_line, "")
            return Result(0, "", "")

        with tempfile.NamedTemporaryFile(
            "w", delete=False, dir=os.environ.get("TMPDIR")
        ) as f:
            logpath = f.name
        rc, to, res = campaign.run_arm("17", "x", "", logpath, "", runner=normal)
        self.assertEqual((rc, to, res), (0, 0, "PASS"))
        test_exe_call = next(c for c in started if c["cwd"] and c["cwd"].endswith("/x"))
        self.assertEqual(
            test_exe_call["cmd"], './test.exe 1 --tag "_t" --samples /tmp/s'
        )
        self.assertEqual(
            test_exe_call["cwd"],
            f"{campaign.ROOT}/mlir-aie/programming_examples/reconfiguration/"
            f"{campaign.RUNG['17']}/x",
        )


def gate_base(**kw):
    # 12 configuration classes from the decode integrated runlist: rmsnorm
    # (17), gemv_out_head (1) and ten others (16 each), 178 dispatches per
    # token. Every check passes and every saving is [20, 22] us, so the base
    # input is a "pays" arm; tests override individual fields with kw or by
    # editing the returned dict's "classes".
    others = [
        "gemv_attn_out",
        "gemv_ffn_rms",
        "gemv_ffn_swr",
        "gemv_kv",
        "gemv_rope",
        "gemv_scale",
        "gemv_softmax",
        "repeat",
        "residual_add",
        "transpose",
    ]
    counts = {"rmsnorm": 17, "gemv_out_head": 1}
    counts.update({name: 16 for name in others})

    def one(count):
        return {
            "count": count,
            "proxied": False,
            "saving": [20, 22],
            "saving_bracket": [20, 22],
            "partA": [0, 0],
        }

    d = {
        "classes": {name: one(count) for name, count in counts.items()},
        "comparator": "ps_off",
        "token_median_us": [108000, 110000],
        "share_28ms_check": True,
        "payload_band_ok": True,
        "admissible": True,
        "median_control_ok": True,
        "all_classes_present": True,
        "threshold": 0.02,
    }
    d.update(kw)
    return d


class Gate(unittest.TestCase):
    def d(self, **kw):
        import gate

        x = gate_base()
        x.update(kw)
        return gate.decide(x)[0]

    def test_pays(self):
        import gate

        outcome, lo, hi, designs = gate.decide(gate_base())
        self.assertEqual(outcome, "pays")
        self.assertAlmostEqual(lo, 0.032364, places=6)
        self.assertEqual(designs, ())

    def test_does_not_pay(self):
        x = gate_base()
        for c in x["classes"].values():
            c["saving"] = [5, 6]
        import gate

        outcome, lo, hi, designs = gate.decide(x)
        self.assertEqual(outcome, "does_not_pay")
        self.assertAlmostEqual(hi, 0.009889, places=6)

    def test_straddle(self):
        x = gate_base()
        for c in x["classes"].values():
            c["saving"] = [8, 20]
        import gate

        outcome, lo, hi, designs = gate.decide(x)
        self.assertEqual(outcome, "straddle")
        self.assertAlmostEqual(lo, 0.012945, places=6)
        self.assertAlmostEqual(hi, 0.032963, places=6)

    def test_conditional_when_a_class_is_proxied(self):
        # pays_conditional is pays with a non-empty proxied set -- the
        # spec's "pays on decode, conditional on closing the fold gap for
        # <named designs>". There is no separate "unfolded" input: the
        # proxied class IS the design whose fold gap is still open.
        x = gate_base()
        x["classes"]["transpose"]["proxied"] = True
        x["payload_band_ok"] = True
        x["share_28ms_check"] = True
        import gate

        outcome, lo, hi, designs = gate.decide(x)
        self.assertEqual(outcome, "pays_conditional")
        self.assertEqual(designs, ("transpose",))

    def test_no_admissible_arm_primary(self):
        self.assertEqual(self.d(admissible=False), "no_admissible_arm")

    def test_not_deliverable_for_union_when_proxied(self):
        x = gate_base(admissible=False)
        x["classes"]["transpose"]["proxied"] = True
        import gate

        self.assertEqual(gate.decide(x)[0], "not_deliverable_for_union")

    def test_proxies_misrepresent(self):
        x = gate_base()
        x["classes"]["transpose"]["proxied"] = True
        x["payload_band_ok"] = False
        import gate

        self.assertEqual(gate.decide(x)[0], "proxies_misrepresent")

    def test_timing_check_overstate(self):
        x = gate_base()
        x["classes"]["transpose"]["proxied"] = True
        x["payload_band_ok"] = True
        x["share_28ms_check"] = False
        import gate

        self.assertEqual(gate.decide(x)[0], "proxies_misrepresent")

    def test_median_instrument_failed(self):
        self.assertEqual(self.d(median_control_ok=False), "median_instrument_failed")

    def test_class_missing(self):
        self.assertEqual(self.d(all_classes_present=False), "class_missing")

    def test_denominator_follows_comparator(self):
        # ps_off: the token shrinks by partA x counts, raising the fraction
        import gate

        x = gate_base()
        for c in x["classes"].values():
            c["saving"] = [11, 11.5]
            c["partA"] = [80, 80]
        outcome, lo, hi, designs = gate.decide(x)
        self.assertEqual(outcome, "pays")
        self.assertAlmostEqual(lo, 0.020447, places=6)

        x["comparator"] = "blockwrites"
        outcome, lo, hi, designs = gate.decide(x)
        # hi = 0.018954 < 0.02 (strict), so this is does_not_pay, not
        # straddle: the smaller, unsubtracted blockwrites denominator still
        # yields a below-threshold upper bound at these inputs.
        self.assertEqual(outcome, "does_not_pay")
        self.assertAlmostEqual(lo, 0.0178, places=6)
        self.assertAlmostEqual(hi, 0.018954, places=6)

    def test_partA_interval_bounds_use_opposite_ends(self):
        # Ruling 5: the lower bound takes the least-subtracted denominator
        # (token HIGH end minus count x partA LOW end); the upper bound
        # takes the most-subtracted denominator (token LOW end minus count
        # x partA HIGH end). partA [60, 100] pins lo != hi to that formula.
        import gate

        x = gate_base()
        for c in x["classes"].values():
            c["partA"] = [60, 100]
        counts = {name: c["count"] for name, c in x["classes"].items()}
        total = sum(counts.values())
        num_lo = total * 20
        num_hi = total * 22
        part_lo = total * 60
        part_hi = total * 100
        token_lo, token_hi = x["token_median_us"]
        expected_lo = num_lo / (token_hi - part_lo)
        expected_hi = num_hi / (token_lo - part_hi)
        outcome, lo, hi, designs = gate.decide(x)
        self.assertAlmostEqual(lo, expected_lo)
        self.assertAlmostEqual(hi, expected_hi)
        self.assertAlmostEqual(lo, 0.035844, places=6)
        self.assertAlmostEqual(hi, 0.043415, places=6)
        self.assertLessEqual(lo, hi)

    def test_saving_bracket_used_for_proxied_class(self):
        # The mapping bracket: a proxied class's saving_bracket stands in
        # for its saving in the numerator, even though saving itself is
        # untouched. transpose's saving_bracket [0, 0] (unlike its saving
        # [20, 22]) zeroes its contribution, so the fraction is exactly the
        # other 11 classes' 162-count sum over the unsubtracted token.
        x = gate_base()
        x["classes"]["transpose"]["proxied"] = True
        x["classes"]["transpose"]["saving_bracket"] = [0, 0]
        x["payload_band_ok"] = True
        x["share_28ms_check"] = True
        import gate

        outcome, lo, hi, designs = gate.decide(x)
        self.assertAlmostEqual(lo, 3240 / 110000, places=6)
        self.assertAlmostEqual(hi, 3564 / 108000, places=6)

    def test_none_proxy_flags_with_proxied_class_raises(self):
        # A proxied class needs both representativeness flags decided; None
        # (never measured) must not silently read as proxies_misrepresent.
        import gate

        x = gate_base()
        x["classes"]["transpose"]["proxied"] = True
        x["payload_band_ok"] = None
        with self.assertRaises(ValueError):
            gate.decide(x)

        x = gate_base()
        x["classes"]["transpose"]["proxied"] = True
        x["share_28ms_check"] = None
        with self.assertRaises(ValueError):
            gate.decide(x)

    def test_none_proxy_flags_without_proxied_class_is_vacuous(self):
        # With no proxied class the representativeness flags are unused
        # (the spec: "Classes that use decode's own design need no check");
        # None is vacuous, not an error.
        x = gate_base(payload_band_ok=None, share_28ms_check=None)
        import gate

        self.assertEqual(gate.decide(x)[0], "pays")

    def test_threshold_must_be_frozen(self):
        # gate.py owns THRESHOLD; the input cannot move it.
        import gate

        with self.assertRaises(ValueError):
            gate.decide(gate_base(threshold=0.5))

    def test_unfolded_field_raises(self):
        # unfolded is not part of the gate's input (Ruling: pays_conditional
        # now reads the proxied set); a producer that still sends it is
        # stale and must be caught, not silently ignored.
        x = gate_base()
        x["unfolded"] = ["transpose"]
        import gate

        with self.assertRaises(ValueError):
            gate.decide(x)

    def test_comparator_must_be_recognized(self):
        import gate

        with self.assertRaises(ValueError):
            gate.decide(gate_base(comparator="ps-off"))

    def test_lo_at_threshold_is_straddle(self):
        # lo == 0.02 exactly: the spec's "above 2%" is strict, so this is
        # straddle, not pays.
        x = gate_base()
        for c in x["classes"].values():
            c["saving"] = [20, 22]
        x["token_median_us"] = [150000, 178000]
        import gate

        outcome, lo, hi, designs = gate.decide(x)
        self.assertEqual(lo, 0.02)
        self.assertEqual(outcome, "straddle")

    def test_hi_at_threshold_is_straddle(self):
        # hi == 0.02 exactly: the spec's "below 2%" is strict, so this is
        # straddle, not does_not_pay.
        x = gate_base()
        for c in x["classes"].values():
            c["saving"] = [20, 22]
        x["token_median_us"] = [195800, 200000]
        import gate

        outcome, lo, hi, designs = gate.decide(x)
        self.assertEqual(hi, 0.02)
        self.assertEqual(outcome, "straddle")

    def test_denominator_must_be_positive(self):
        # partA over-subtracts past the token it is subtracted from: not a
        # real measurement, so the gate refuses to compute a fraction.
        x = gate_base()
        x["token_median_us"] = [100, 200]
        for c in x["classes"].values():
            c["partA"] = [1000, 1000]
        import gate

        with self.assertRaises(ValueError):
            gate.decide(x)


class Model6(unittest.TestCase):
    R18 = os.path.join(HERE, "..", "..", "18-reconfig-scaling")

    def rows(self, d):
        p = os.path.join(self.R18, d)
        if not os.path.isdir(p):
            self.skipTest(f"{d} not built")
        return arm_counts.model6(arm_counts.load(p))

    def test_fused_bw_one_effective_reset_per_entry(self):
        rows = self.rows("e1_fused_bw_P0")
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r["resets"] == 1 for r in rows.values()))
        self.assertTrue(all(r["awaits_crit"] == 0 for r in rows.values()))

    def test_fused_cp_is_serial_with_ctrl_counts(self):
        rows = self.rows("e1_fused_cp_P0")
        self.assertTrue(all(r["resets"] == 1 for r in rows.values()))
        self.assertTrue(all(r["transfers"] > 0 for r in rows.values()))
        # serial: one transfer in flight, every await critical; the words spread over the shim columns
        self.assertTrue(all(r["epochs"] == r["transfers"] for r in rows.values()))
        self.assertTrue(all(r["awaits_crit"] == r["transfers"] for r in rows.values()))
        self.assertTrue(
            all(0 < r["lane_words"] < r["total_words"] for r in rows.values())
        )

    def test_pg1_matches_t12_counts(self):
        rows = self.rows("t12_pg1_P0")
        self.assertEqual(rows["config_1"]["lane_words"], 2137)
        self.assertEqual(rows["config_1"]["awaits_crit"], 2)
        self.assertEqual(rows["config_1"]["resets"], 0)

    def test_data_only_parts_of_a_ctrlpkt_fold_are_zero(self):
        # a partly control-bearing ELF (DATA=1): the _data parts and main:nop carry no control payload
        rows = self.rows("e1_ctrlpkt_floor")
        cfg = [k for k in rows if k.endswith("_cfg")]
        rest = [k for k in rows if k.endswith("_data") or k == "nop"]
        self.assertTrue(cfg and rest)
        self.assertTrue(all(rows[k]["transfers"] > 0 for k in cfg))
        self.assertTrue(all(all(v == 0 for v in rows[k].values()) for k in rest))

    def test_control_entry_without_crit_awaits_raises(self):
        p = os.path.join(self.R18, "e1_ctrlpkt_floor")
        if not os.path.isdir(p):
            self.skipTest("e1_ctrlpkt_floor not built")
        pairs, rows, extra = arm_counts.load(p)
        r = next(r for r in rows if r["kind"] == "entry" and r["entry"] == "config_1")
        del r["crit_awaits"]
        with self.assertRaises(ValueError):
            arm_counts.model6((pairs, rows, extra))
        self.assertTrue(arm_counts.payload_free_name("full_c1:config_1_data"))
        self.assertTrue(arm_counts.payload_free_name("nop"))
        self.assertFalse(arm_counts.payload_free_name("config_1"))

    def test_write32_fold_has_no_reset_and_one_cp_lane(self):
        rows = self.rows("t12_w32_P0")
        for r in rows.values():
            self.assertEqual(r["resets"], 0)
            self.assertEqual(r["awaits_crit"], 0)
            self.assertEqual(r["lane_words"], r["total_words"])
            self.assertGreater(r["total_words"], 0)

    def test_effective_resets_is_cyclic(self):
        f = arm_counts.effective_resets
        # each entry loads the device the previous entry ended on, then the other one
        alt = [["a", "b"], ["b", "a"], ["a", "b"], ["b", "a"]]
        self.assertEqual(f(alt), [1, 1, 1, 1])
        # one device throughout: nothing is effective, the wrap included
        self.assertEqual(f([["a"], ["a"], ["a"]]), [0, 0, 0])
        # alternating single loads
        self.assertEqual(f([["a"], ["b"], ["a"], ["b"]]), [1, 1, 1, 1])
        # an entry with no load keeps the state; the wrap starts from the last load anywhere
        self.assertEqual(f([["a"], [], ["a"], ["b"]]), [1, 0, 0, 1])


class R18Prim(unittest.TestCase):
    """Rung 18 gen.py --prim rtt (E1 X5): a core-less one-element loopback."""

    GEN = os.path.join(HERE, "..", "..", "18-reconfig-scaling", "gen.py")

    def gen(self, *args):
        try:
            import aie.iron  # noqa: F401  (gen.py imports it)
        except ImportError as e:
            raise unittest.SkipTest(f"the `aie` python module is not importable: {e}")
        return subprocess.run(
            ["python3", self.GEN, "--i", "3", "--n", "1", "--dev", "npu2", *args],
            capture_output=True,
            text=True,
        )

    def test_rtt_is_a_coreless_one_element_loopback(self):
        r = self.gen("--cols", "1", "--prim", "rtt")
        self.assertEqual(r.returncode, 0, r.stderr)
        m = r.stdout
        self.assertNotIn("CoreTile", m)
        self.assertNotIn("aie.core", m)
        self.assertEqual(m.count("logical_tile<MemTile>"), 1)
        self.assertEqual(m.count("logical_tile<ShimNOCTile>"), 2)
        self.assertIn("aie.objectfifo @rtt3_in(", m)
        self.assertIn("aie.objectfifo.link [@rtt3_in] -> [@rtt3_out]", m)
        self.assertEqual(m.count("!aie.objectfifo<memref<1xi32>>"), 2)
        self.assertIn(
            "aie.runtime_sequence @config_3(%arg0: memref<1xi32>, %arg1: memref<1xi32>)",
            m,
        )
        # one fill, one drain with its await: the round trip
        self.assertEqual(m.count("aiex.dma_await_task"), 1)
        self.assertEqual(m.count("issue_token = true"), 1)

    def test_rtt_refuses_more_than_one_column(self):
        r = self.gen("--cols", "2", "--prim", "rtt")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--prim rtt needs --cols 1", r.stderr)


class Stats(unittest.TestCase):
    def test_paired_ratio_exact(self):
        import lat_stats

        a = {k: 2.0 * k for k in range(1, 21)}
        b = {k: 1.0 * k for k in range(1, 21)}
        r = lat_stats.paired_ratio(a, b)
        self.assertEqual(r["n"], 20)
        self.assertAlmostEqual(r["median_ratio"], 2.0)
        self.assertAlmostEqual(r["lo"], 2.0)
        self.assertAlmostEqual(r["hi"], 2.0)

    def test_paired_ratio_floor_subtracted(self):
        import lat_stats

        a = {k: 110.0 for k in range(1, 11)}
        b = {k: 60.0 for k in range(1, 11)}
        f = {k: 10.0 for k in range(1, 11)}
        self.assertAlmostEqual(lat_stats.paired_ratio(a, b, f, f)["median_ratio"], 2.0)

    def test_paired_ratio_empty_floor_is_no_data(self):
        import lat_stats

        a = {k: 20.0 for k in range(1, 6)}
        r = lat_stats.paired_ratio(a, a, {}, {})
        self.assertEqual(r["n"], 0)
        self.assertNotEqual(r["median_ratio"], r["median_ratio"])

    def test_interaction_additive_is_zero(self):
        import lat_stats

        y00 = {k: 100.0 + k for k in range(1, 21)}
        y10 = {k: v - 30 for k, v in y00.items()}
        y01 = {k: v - 20 for k, v in y00.items()}
        y11 = {k: v - 50 for k, v in y00.items()}
        self.assertAlmostEqual(
            lat_stats.interaction(y00, y10, y01, y11)["median_I"], 0.0
        )


class Tally(unittest.TestCase):
    def fake(self, results):
        it = iter(results)

        def run_arm(rung, name, flags, log, smp):
            rc, to, res, mism = next(it)
            open(log, "w").write("3 mismatch(es)\n" if mism else "")
            return rc, to, res

        return run_arm

    def test_tally_mismatch_is_discarded_not_rerun(self):
        import campaign

        out = os.path.join(os.environ.get("TMPDIR", "/tmp"), "e1_tally_test.txt")
        ok = campaign.run_campaign(
            [("18", "x", "")],
            2,
            1,
            "t",
            run_arm=self.fake([(1, 0, "FAIL", True), (0, 0, "PASS", False)]),
            out=out,
            tally=True,
        )
        t = open(out).read()
        self.assertTrue(ok)
        self.assertIn("rep=1 x FAIL discarded", t)
        self.assertIn("TALLY x pass=1 fail=1", t)
        self.assertNotIn("try=2", t)

    def test_tally_timeout_stops(self):
        import campaign

        out = os.path.join(os.environ.get("TMPDIR", "/tmp"), "e1_tally_test2.txt")
        ok = campaign.run_campaign(
            [("18", "x", "")],
            2,
            1,
            "t",
            run_arm=self.fake([(1, 1, "FAIL", False)]),
            out=out,
            tally=True,
        )
        self.assertFalse(ok)
        self.assertIn("STOP", open(out).read())

    def test_validate_bracket_pre_and_post(self):
        import campaign

        out = os.path.join(os.environ.get("TMPDIR", "/tmp"), "e1_val_test.txt")
        calls = []

        def val(path):
            calls.append(path)
            return True

        ok = campaign.run_campaign(
            [("18", "x", "")],
            1,
            1,
            "t",
            run_arm=self.fake([(0, 0, "PASS", False)]),
            out=out,
            validate=val,
        )
        self.assertTrue(ok)
        self.assertEqual(calls, [out + ".validate_pre.log", out + ".validate_post.log"])

    def test_validate_pre_failure_stops_before_any_rep(self):
        import campaign

        out = os.path.join(os.environ.get("TMPDIR", "/tmp"), "e1_val_test2.txt")
        ok = campaign.run_campaign(
            [("18", "x", "")],
            1,
            1,
            "t",
            run_arm=self.fake([]),
            out=out,
            validate=lambda p: False,
        )
        self.assertFalse(ok)
        self.assertIn("STOP validate pre", open(out).read())

    def test_validate_helper_reads_redirected_file(self):
        import campaign

        path = os.path.join(os.environ.get("TMPDIR", "/tmp"), "e1_val_helper.log")

        class R:
            returncode = 0

        def runner(cmd, **kw):
            kw["stdout"].write("Validate: gemm PASSED\n")
            return R()

        self.assertTrue(campaign.validate(path, runner=runner))


if __name__ == "__main__":
    unittest.main()

# sync_sat.py's tests live beside it; imported here so `python3 -m unittest test_tools` runs them too.
from test_sync_sat import *  # noqa: E402,F401,F403
