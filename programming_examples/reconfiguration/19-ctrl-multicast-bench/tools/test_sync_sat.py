#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Tests for sync_sat.py and its decoders/model (spec: ctrl-delivery-cleanup-spec.md, "Hardware-safety gate").
# Star-imported by test_tools.py, so the tools suite command is unchanged. Artifact tests read the fixtures named
# by XCOL_FIXTURES / XCOL_R17 and the llama builds (XCOL_LLAMA, else $TMPDIR/llama_run/build_elf), and FAIL --
# never skip -- when those are missing.
import contextlib
import dataclasses
import io
import glob
import json
import os
import re
import shutil
import struct
import tempfile
import unittest
from unittest import mock

from test_tools import HERE, r17, run

import cdo_decode
import regmap
import sbx_model
import sync_model
import stream_diff
import sync_sat
import test_tools
import txn_decode


class Txn(unittest.TestCase):
    def test_txn_roundtrip_fixture(self):
        bins = glob.glob(f"{r17('column')}/npu_insts_*.bin")
        self.assertTrue(bins)
        for b in bins:
            raw = open(b, "rb").read()
            self.assertEqual(txn_decode.encode(*txn_decode.decode(raw)), raw, b)

    def test_txn_fixture_content(self):
        ops = txn_decode.decode_file(
            f"{r17('column')}/npu_insts_full_elf_main_sequence.bin"
        )
        kinds = {o.kind for o in ops}
        self.assertLessEqual(kinds, {"W", "BW", "MW", "SYNC", "PATCH"})
        queue = [
            o
            for o in ops
            if o.kind == "W"
            and txn_decode.tile_of(o.addr)[2] in (0x1D204, 0x1D20C, 0x1D214, 0x1D21C)
        ]
        self.assertTrue(queue)
        self.assertIn((0, 0, 1, 0, 1, 1), [o.sync for o in ops if o.kind == "SYNC"])

    def test_txn_unmodelled_opcode_fails(
        self,
    ):  # an opcode the decoder does not model must fail loudly (MERGE_SYNC, 0x84)
        raw = struct.pack("<5I", 0x06040100, 0x108, 1, 20, 0x84)
        with self.assertRaisesRegex(ValueError, "unknown TXN opcode 0x84"):
            txn_decode.decode(raw)


def overlay_shim_cols(prj):
    seg = (
        open(f"{prj}/input_physical.mlir")
        .read()
        .split("aie.device(npu2) @ctrl_pkt_overlay {")[1]
    )
    seg = seg.split("aie.device(npu2)")[0]
    return {int(c) for c in re.findall(r"aie\.tile\((\d+), 0\)", seg)}


class Cdo(unittest.TestCase):
    def test_ft6_overlay_mux_records(self):
        # FT6: every shim of the overlay CDO carries Mux_Config as (mask 0xC00, value 0x400); a planted change in
        # one column must turn the check red.
        prj = r17("column")
        recs = cdo_decode.pdi_records(prj, 3)
        cols = overlay_shim_cols(prj)
        self.assertTrue(cols)
        self.assertTrue(cdo_decode.mux_ok(recs, cols))
        c = sorted(cols)[len(cols) // 2]
        planted = [
            (
                r._replace(value=0)
                if r.kind == "MW" and r.addr == (c << 25) | 0x1F000
                else r
            )
            for r in recs
        ]
        self.assertFalse(cdo_decode.mux_ok(planted, cols))

    def test_cdo_unmodelled_record_fails(self):  # a DMA write (0x105) is not modelled
        raw = struct.pack("<9I", 4, 0x004F4443, 0x200, 4, 0, 0x00030105, 0, 0x1F000, 1)
        with self.assertRaisesRegex(ValueError, "unmodelled CDO record 0x105"):
            cdo_decode.decode(raw)

    def test_pdi_unresolved_id_fails(self):
        with self.assertRaisesRegex(
            SystemExit, "LOAD_PDI id 99 is not in the PDIs list"
        ):
            cdo_decode.pdi_records(r17("column"), 99)


class RegMap(unittest.TestCase):
    def test_shim_registers(self):
        self.assertEqual(regmap.registers("shim")[0x1D214], "DMA_MM2S_0_TASK_QUEUE")
        self.assertEqual(regmap.registers("shim")[0x1F000], "MUX_CONFIG")
        self.assertEqual(regmap.shim_ctrl(1, 0), 0x1D210)
        self.assertEqual(regmap.shim_queue(0, 1), 0x1D20C)
        f = regmap.fields("shim", regmap.MUX)
        self.assertEqual(set(f), {"SOUTH2", "SOUTH3", "SOUTH6", "SOUTH7"})
        self.assertEqual(f["SOUTH3"][0], 0xC00)
        self.assertEqual(regmap.defval("shim", 0x1D210), 0)
        self.assertTrue(regmap.is_switch_reg("core", 0x3F000))
        self.assertFalse(regmap.is_switch_reg("shim", regmap.MUX))

    def test_every_module_of_a_tile_type(self):
        self.assertEqual(
            regmap.registers("shim")[0x3F000], "STREAM_SWITCH_MASTER_CONFIG_TILE_CTRL"
        )
        self.assertTrue(regmap.is_switch_reg("shim", 0x3F250))
        self.assertEqual(regmap.slot_regs("shim", "South", 3)[0], 0x3F250)
        self.assertEqual(regmap.slave_cfg_reg("shim", "South", 3), 0x3F114)
        self.assertEqual(regmap.master_reg("core", "TileControl", 0), 0x3F00C)
        self.assertEqual(regmap.master_reg("core", "South", 0), 0x3F014)
        self.assertEqual(regmap.slot_regs("core", "North", 1)[0], 0x3F300)
        self.assertEqual(regmap.registers("core")[0x1F000], "LOCK0_VALUE")
        self.assertIn(0x3F000, regmap.master_regs("shim"))
        self.assertIn(regmap.master_reg("core", "South", 0), regmap.master_regs("core"))
        with self.assertRaisesRegex(KeyError, "STREAM_SWITCH_MASTER_CONFIG_AIE_CORE0"):
            regmap.master_reg("shim", "Core", 0)

    def test_rows_from_txn_header(self):
        hdr = txn_decode.decode(
            open(f"{r17('column')}/npu_insts_full_elf_main_sequence.bin", "rb").read()
        )[0]
        self.assertEqual(regmap.rows_of(hdr), 6)

    def test_controller_id_rule(self):
        # AIETargetModel.cpp:116-150: column-wise ids from kValidTileIds[0] up to 6 rows, sequential above.
        self.assertEqual(regmap.controller_id(3, 0), 15)
        self.assertEqual(regmap.controller_id(5, 2), 27)
        self.assertEqual(regmap.controller_id(1, 7, rows=8), 7)

    def test_controller_id_matches_host_maskwrites(self):
        ops = txn_decode.decode_file(
            f"{r17('column')}/npu_insts_full_elf_main_sequence.bin"
        )
        mws = [
            o
            for o in ops
            if o.kind == "MW" and txn_decode.tile_of(o.addr)[2] in (0x1D210, 0x1D218)
        ]
        self.assertTrue(mws)
        for o in mws:
            c = txn_decode.tile_of(o.addr)[0]
            self.assertEqual(
                o.value & o.mask, (regmap.controller_id(c, 0) << 8) & o.mask
            )

    def test_register_whose_name_ends_in_a_field_suffix(self):
        # XAIE2PGBL_NOC_MODULE_INTERRUPT_CONTROLLER_2ND_LEVEL_MASK: a genuine register at 0x15000 whose own
        # name happens to end in "_MASK", not the "_MASK" attribute of some shorter macro.
        self.assertEqual(
            regmap.registers("shim")[0x15000], "INTERRUPT_CONTROLLER_2ND_LEVEL_MASK"
        )
        self.assertEqual(regmap.reg_mask("shim", 0x15000), 0xFFFF)
        f = regmap.fields("shim", 0x15000)
        self.assertEqual(set(f), {"IRQ_MASK_A"})
        self.assertEqual(f["IRQ_MASK_A"], (0xFFFF, 0))
        self.assertEqual(regmap.defval("shim", 0x15000), 0)

    def test_every_offset_macro_is_a_register_or_an_attribute_of_one(self):
        # Every macro under the five module prefixes must be classified as either a register (regmap.registers)
        # or a genuine field/attribute macro of one (regmap._is_suffix_macro): a naming deviation that neither
        # rule recognizes must fail loudly here, rather than silently dropping a register.
        d = regmap._defs()
        for tt, prefixes in regmap.PREFIX.items():
            registered = set(regmap._full(tt).values())
            for p in prefixes:
                for k in d:
                    if k.startswith(p):
                        self.assertTrue(
                            k in registered or regmap._is_suffix_macro(k, d),
                            f"{k} is neither a register nor a field/attribute macro of one",
                        )

    def test_suffix_macro_needs_a_corroborating_macro(self):
        # A macro K = X + suffix is a field/attribute macro of X only when some OTHER macro corroborates X (X
        # itself is defined, or X + a different suffix is defined). A register whose own name happens to end
        # in a suffix, with no such corroboration, is a register in its own right.
        reg = {
            "P_FOO_WIDTH": 0x1000,
            "P_FOO_WIDTH_WIDTH": 32,
            "P_FOO_WIDTH_MASK": 0xFFFFFFFF,
        }
        self.assertFalse(regmap._is_suffix_macro("P_FOO_WIDTH", reg))
        self.assertTrue(regmap._is_suffix_macro("P_FOO_WIDTH_WIDTH", reg))
        self.assertTrue(regmap._is_suffix_macro("P_FOO_WIDTH_MASK", reg))

        lone = {"P_BAR_WIDTH": 0x2000}
        self.assertFalse(regmap._is_suffix_macro("P_BAR_WIDTH", lone))


class Model(unittest.TestCase):
    def test_model_r17_column(self):
        m = sync_model.load(r17("column"))
        self.assertEqual(m.runlist[0].name, "sequence")
        self.assertIsNone(m.seed)
        self.assertEqual(
            sum(isinstance(x, sync_model.LoadPdi) for x in m.init.events), 1
        )
        e = m.runlist[0]
        ctl = [x for x in e.events if isinstance(x, sync_model.Push) and x.control]
        self.assertTrue(ctl)
        self.assertEqual(sum(b.words for p in ctl for b in p.bds), e.payload_words)
        self.assertTrue(all(p.writes for p in ctl))
        self.assertTrue(all(0 <= w.row < 6 for p in ctl for w in p.writes))
        self.assertTrue(all(p.repeat == 0 for p in ctl))
        mux = [w for p in ctl for w in p.writes if (w.row, w.offset) == (0, 0x1F000)]
        self.assertIn(0x4400, {w.value for w in mux})
        self.assertEqual(m.rows, 6)
        self.assertTrue(
            all(p.hops and set(p.hops) == {w.pkt for w in p.writes} for p in ctl)
        )
        self.assertTrue(
            any(
                h[1] == 0 and h[2] == "South"
                for p in ctl
                for _, hs in p.hops.values()
                for h in hs
            )
        )

    def test_packet_list_refuses_non_write(self):
        with self.assertRaisesRegex(SystemExit, "not a write"):
            sync_model.packet_list([15, (1 << 22) | 0x1F000, 0x400])

    def test_model_resolves_by_basename(self):  # a moved copy reads its own files
        src = r17("column")
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            dst = f"{t}/moved.prj"
            shutil.copytree(
                src,
                dst,
                ignore=shutil.ignore_patterns(
                    "elfs_*", "objects_*", "*.ll", "lowered_*"
                ),
            )
            a, b = sync_model.load(src), sync_model.load(dst)
            self.assertEqual(len(a.runlist[0].events), len(b.runlist[0].events))
            os.remove(f"{dst}/npu_insts_full_elf_main_sequence.bin")
            with self.assertRaisesRegex(
                SystemExit, "missing npu_insts_full_elf_main_sequence.bin"
            ):
                sync_model.load(dst)

    def test_runtime_bd_and_missing_bd_refused(self):
        # A queue push whose chain reaches a BD with a CRITICAL_BD_WORDS word set at run time (UPDATE_REG) stops
        # the model immediately, in host_events itself -- before any control/data classification, which only
        # happens later in load_entry. 0x1D01C is BD 0's word 7 (next_bd/use_next/valid).
        Op = txn_decode.Op
        bd0 = Op("BW", addr=0x1D000, data=(4, 0, 0, 0, 0, 0, 0, 0x02000000))
        with self.assertRaisesRegex(SystemExit, "set at run time"):
            sync_model.host_events(
                "x",
                "e",
                [
                    bd0,
                    Op("UPDREG", addr=0x1D01C),
                    Op("W", addr=0x1D214, value=0x80000000),
                ],
            )
        with self.assertRaisesRegex(SystemExit, "no BD blockwrite"):
            sync_model.host_events("x", "e", [Op("W", addr=0x1D214, value=0x80000003)])

    def test_data_push_over_unknown_bd_refused(self):
        # The same BD, reached by an S2MM (never-control) push instead of the MM2S push above: a CRITICAL_BD_WORDS
        # word (the length, a packet-header field, or next_bd/use_next/valid -- the words this module actually
        # reads) set at run time refuses regardless of the push later being classified control, since that
        # classification does not exist yet at this layer. 0x1D000/0x1D008/0x1D01C are BD 0's words 0, 2 and 7.
        Op = txn_decode.Op
        bd0 = Op("BW", addr=0x1D000, data=(4, 0, 0, 0, 0, 0, 0, 0x02000000))
        for word_addr in (0x1D000, 0x1D008, 0x1D01C):
            with self.assertRaisesRegex(SystemExit, "set at run time"):
                sync_model.host_events(
                    "x",
                    "e",
                    [
                        bd0,
                        Op("UPDREG", addr=word_addr),
                        Op(
                            "W", addr=0x1D204, value=0x80000000
                        ),  # shim S2MM 0 task queue
                    ],
                )

    def test_data_push_over_data_plane_word_accepted(self):
        # A data push (S2MM) over a BD whose only run-time-set word is one this module does not read (word 1, the
        # buffer address) is accepted -- the DDR patch mechanism already covers address resolution -- and the
        # unknown word is recorded on the push and its BD, not silently dropped.
        Op = txn_decode.Op
        bd0 = Op("BW", addr=0x1D000, data=(4, 0, 0, 0, 0, 0, 0, 0x02000000))
        ev = sync_model.host_events(
            "x",
            "e",
            [bd0, Op("UPDREG", addr=0x1D004), Op("W", addr=0x1D204, value=0x80000000)],
        )
        p = [x for x in ev if isinstance(x, sync_model.Push)][0]
        self.assertEqual(p.unknown_words, ((0, 1),))
        self.assertTrue(p.bds[0].unknown)
        self.assertEqual(p.bds[0].unknown_words, (1,))

    def test_require_known_checks_bd_flag_directly(self):
        # require_known is the check a push confirmed control still needs: _chain accepts a data-plane-only
        # unknown word (address, dims/strides), so a control push carrying one is not refused until here.
        p = sync_model.Push(
            0,
            0,
            1,
            0,
            True,
            bds=[sync_model.BD(0, -1, 0, 8, unknown=True, unknown_words=(1,))],
        )
        with self.assertRaisesRegex(SystemExit, "set at run time"):
            sync_model.require_known(p, "x")

    def test_runlist_unknown_entry(self):
        with self.assertRaisesRegex(SystemExit, "not a runtime entry"):
            sync_model.runlist(r17("column"), ["nosuch"])

    def test_updreg_on_queue_or_ctrl_register_refused(self):
        # A runtime bd_id/repeat_count push is lowered to UPDATE_FROM_SCRATCHPAD at the queue register itself
        # (AIEDmaToNpu.cpp:217-236); the token-controller-id mask write to the ctrl register can be forced runtime
        # the same way. Both must stop the model rather than silently vanish.
        Op = txn_decode.Op
        with self.assertRaisesRegex(SystemExit, "set at run time"):
            sync_model.host_events(
                "x", "e", [Op("UPDREG", addr=0x1D214)]
            )  # shim MM2S 0 task queue
        with self.assertRaisesRegex(SystemExit, "set at run time"):
            sync_model.host_events(
                "x", "e", [Op("UPDREG", addr=0x1D210)]
            )  # shim MM2S 0 ctrl register

    def test_updreg_elsewhere_recorded_unknown(self):
        # Any other UPDATE_REG (llama's 48-op RTP handshake, e.g.) is recorded as a host write of unknown value,
        # not refused: later layers treat an unknown value as "any value".
        addr = (2 << 25) | (2 << 20) | 0x1000  # a core tile RTP-range register
        ev = sync_model.host_events("x", "e", [txn_decode.Op("UPDREG", addr=addr)])
        w = [x for x in ev if isinstance(x, sync_model.HostWrite)]
        self.assertEqual(len(w), 1)
        self.assertTrue(w[0].unknown)
        self.assertIsNone(w[0].value)

    def test_host_events_unmodelled_kind_refused(self):
        with self.assertRaisesRegex(SystemExit, "no modelled host-event effect"):
            sync_model.host_events("x", "e", [txn_decode.Op("BOGUS")])

    def test_push_records_repeat(self):
        Op = txn_decode.Op
        bd0 = Op("BW", addr=0x1D000, data=(4, 0, 0, 0, 0, 0, 0, 0x02000000))
        ev = sync_model.host_events(
            "x", "e", [bd0, Op("W", addr=0x1D214, value=0x80050000)]
        )
        p = [x for x in ev if isinstance(x, sync_model.Push)][0]
        self.assertEqual(p.repeat, 5)

    def test_control_push_repeat_refused(self):
        p = sync_model.Push(0, 0, 1, 0, True, control=True, repeat=3)
        with self.assertRaisesRegex(SystemExit, "repeats the chain 3 times"):
            sync_model.require_single_shot(p, "x")

    def test_w_and_mw_to_bd_word_refused(self):
        Op = txn_decode.Op
        with self.assertRaisesRegex(SystemExit, "touches a BD word directly"):
            sync_model.host_events("x", "e", [Op("W", addr=0x1D004, value=1)])
        with self.assertRaisesRegex(SystemExit, "touches a BD word directly"):
            sync_model.host_events(
                "x", "e", [Op("MW", addr=0x1D004, value=1, mask=0xFF)]
            )

    def test_mw_to_queue_register_refused(self):
        with self.assertRaisesRegex(SystemExit, "touches a task-queue register"):
            sync_model.host_events(
                "x", "e", [txn_decode.Op("MW", addr=0x1D214, value=1, mask=0xFF)]
            )

    def test_bw_not_a_clean_bd_write_refused(self):
        Op = txn_decode.Op
        with self.assertRaisesRegex(SystemExit, "not a clean 8-word BD blockwrite"):
            sync_model.host_events(
                "x", "e", [Op("BW", addr=0x1D000, data=(4, 0, 0, 0))]
            )
        with self.assertRaisesRegex(SystemExit, "not a clean 8-word BD blockwrite"):
            sync_model.host_events("x", "e", [Op("BW", addr=0x1D1FC, data=(1, 2, 3))])

    def test_bw_covering_only_a_queue_register_refused(self):
        # 0x1D200 is the shim ctrl register, one word before the queue register at 0x1D204: this BW touches no BD
        # range word at all (it starts exactly at BD_END), only the queue register, on its own code path.
        with self.assertRaisesRegex(SystemExit, "not a clean 8-word BD blockwrite"):
            sync_model.host_events(
                "x", "e", [txn_decode.Op("BW", addr=0x1D200, data=(1, 2))]
            )

    def test_pushed_bd_invalid_refused(self):
        Op = txn_decode.Op
        bd0 = Op(
            "BW", addr=0x1D000, data=(4, 0, 0, 0, 0, 0, 0, 0)
        )  # valid bit (25) clear
        with self.assertRaisesRegex(SystemExit, "valid=0"):
            sync_model.host_events(
                "x", "e", [bd0, Op("W", addr=0x1D214, value=0x80000000)]
            )

    def test_patch_off_target_refused(self):
        with self.assertRaisesRegex(SystemExit, "does not target a BD address word"):
            sync_model.host_events(
                "x", "e", [txn_decode.Op("PATCH", addr=0x1D008, arg=0, plus=0)]
            )

    def test_pdi_device_mismatch_refused(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            with open(f"{t}/ctrl_pkt_overlay_config.json", "w") as f:
                json.dump(
                    {
                        "xrt-kernels": [
                            {"PDIs": [{"id": 7, "PDI_file": "other_device.pdi"}]}
                        ]
                    },
                    f,
                )
            with self.assertRaisesRegex(SystemExit, "names device 'other_device'"):
                sync_model.check_pdi_device(
                    t, [sync_model.LoadPdi(7, [])], "expected_device", "x"
                )

    def test_pdi_device_overlay_pdi_is_never_a_mismatch(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            with open(f"{t}/ctrl_pkt_overlay_config.json", "w") as f:
                json.dump(
                    {
                        "xrt-kernels": [
                            {"PDIs": [{"id": 3, "PDI_file": "ctrl_pkt_overlay.pdi"}]}
                        ]
                    },
                    f,
                )
            sync_model.check_pdi_device(
                t, [sync_model.LoadPdi(3, [])], "expected_device", "x"
            )

    def test_packet_crossing_bd_end_refused(self):
        pkts = [(0, 5, 0, (0x1234,))]  # 1 packet, 3 words (2 header + 1 beat)
        with self.assertRaisesRegex(SystemExit, "runs past the BD's end"):
            sync_model._bd_packets(
                pkts, {0: 0}, 0, 2, "x"
            )  # BD covers only 2 of the packet's 3 words

    def test_packet_coverage_gap_and_overlap_refused(self):
        with self.assertRaisesRegex(SystemExit, "not each covered exactly once"):
            sync_model.check_coverage(
                [(0, 0, 0, ()), (1, 0, 0, ()), (2, 0, 0, ())], [1, 0, 2], "x"
            )

    # load_entry-level: prove each check is actually called from load_entry's real control path, not only
    # reachable in isolation. wraps= keeps the real behaviour, so these run against the unmodified r17 fixture.
    def test_load_entry_calls_require_single_shot(self):
        prj = r17("column")
        inst, _ = sync_model.instances(prj)
        with mock.patch.object(
            sync_model, "require_single_shot", wraps=sync_model.require_single_shot
        ) as m:
            sync_model.load_entry(prj, "sequence", inst, {})
        self.assertTrue(m.called)

    def test_load_entry_calls_check_pdi_device(self):
        prj = r17("column")
        inst, _ = sync_model.instances(prj)
        with mock.patch.object(
            sync_model, "check_pdi_device", wraps=sync_model.check_pdi_device
        ) as m:
            sync_model.load_entry(prj, "sequence", inst, {})
        self.assertTrue(m.called)

    def test_load_entry_calls_check_coverage(self):
        prj = r17("column")
        inst, _ = sync_model.instances(prj)
        with mock.patch.object(
            sync_model, "check_coverage", wraps=sync_model.check_coverage
        ) as m:
            sync_model.load_entry(prj, "sequence", inst, {})
        self.assertTrue(m.called)


SM = sync_model


def ent(name, *events):
    return SM.Entry(name, list(events))


def model(*entries, init=None):
    return SM.Model("synthetic", init or ent("init"), list(entries), None)


def push(col, chan, token=True, control=False, writes=(), d=1, chain=-1):
    return SM.Push(col, 0, d, chan, token, [], control, "host", list(writes), chain)


def sync(col, chan, d=1, ncol=1):
    return SM.Sync(col, 0, d, chan, ncol)


def rules(red):
    return sorted({f.rule for f in red})


class _TokenlessPush:
    """A full copy of `prj` with `entry`'s first host control push made token-less, planted consistently in BOTH
    the compiled TXN (so sync_model/sync_sat decode it) and ctrlpkt_to_dma.mlir (so schedule parses it). With
    `drop_sync`, the npu.sync immediately following that push (the one that would otherwise consume it) is also
    removed from both representations, leaving no sync between the push and the next real push on its queue --
    the shape sync_sat's token layer proves ordered. Exposes `tr`, the (col, MM2S channel, off, words) of the
    planted push as sbx_model.schedule constructs it from the mlir text, and `txn_tr`, the same push's BD-derived
    reading through sync_model -- the caller asserts the two agree."""

    def __init__(self, prj, entry, drop_sync):
        self.prj, self.entry, self.drop_sync = prj, entry, drop_sync

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        dst = f"{self.tmp.name}/p.prj"
        shutil.copytree(
            self.prj,
            dst,
            ignore=shutil.ignore_patterns("elfs_*", "objects_*", "*.ll", "lowered_*"),
        )

        mpath = f"{dst}/ctrlpkt_to_dma.mlir"
        text = open(mpath).read()
        i = text.index(f"aie.runtime_sequence @{self.entry}(")
        j = text.index("issue_token = true", i)
        line_start, line_end = text.rfind("\n", 0, j) + 1, text.index("\n", j)
        line = text[line_start:line_end]
        off_m = re.search(r"\[0, 0, 0, (\d+)\]\[1, 1, 1, (\d+)\]", line)
        meta = re.search(r"metadata = @(\w+)", line).group(1)
        off, ln = int(off_m.group(1)), int(off_m.group(2))
        self.tr = (*sbx_model.allocs(dst)[meta], off, ln)
        text = text[:j] + "issue_token = false" + text[j + len("issue_token = true") :]
        if self.drop_sync:
            k = text.index("aiex.npu.sync(", j)
            end = text.index("\n", k)
            text = text[:k] + text[end + 1 :]
        open(mpath, "w").write(text)

        m = sync_model.load(dst, [self.entry])
        e = m.runlist[0]
        p1 = next(
            x
            for x in e.events
            if isinstance(x, sync_model.Push) and x.control and x.source == "host"
        )
        key = (p1.col, p1.row, p1.dir, p1.chan)
        i1 = e.events.index(p1)
        p2 = next(
            x
            for x in e.events[i1 + 1 :]
            if isinstance(x, sync_model.Push)
            and x.control
            and x.source == "host"
            and (x.col, x.row, x.dir, x.chan) == key
        )
        i2 = e.events.index(p2)
        s = next(
            x
            for x in e.events[i1 + 1 : i2]
            if isinstance(x, sync_model.Sync) and key in sync_sat.keys(x)
        )
        # the mlir-text tuple (schedule's own construction): the caller asserts it against sync_model's BD-derived
        # reading of the same push (self.txn_tr) -- a unit mismatch between the two forms must not pass silently
        self.txn_tr = (p1.col, p1.chan, p1.bds[0].off, p1.bds[0].words)

        inst, _ = sync_model.instances(dst)
        # resolved by basename inside dst, never the source project's own path (never write to a shared fixture)
        txn_path = f"{dst}/{os.path.basename(inst[self.entry]['TXN_ctrl_code_file'])}"
        header, ops = txn_decode.decode(open(txn_path, "rb").read())
        new_ops = []
        for idx, o in enumerate(ops):
            if self.drop_sync and idx == s.at:
                continue
            if idx == p1.at:
                assert o.kind == "W", o
                newraw = list(o.raw)
                newraw[4] &= ~regmap.QUEUE_TOKEN
                o = dataclasses.replace(o, value=newraw[4], raw=tuple(newraw))
            new_ops.append(o)
        open(txn_path, "wb").write(txn_decode.encode(header, new_ops))
        return dst

    def __exit__(self, *exc):
        self.tmp.cleanup()


_SYNC = (
    "aiex.npu.sync {column = 0 : i32, row = 0 : i32, direction = 1 : i32, "
    "channel = 0 : i32, column_num = 1 : i32, row_num = 1 : i32}"
)


def _synth_push(arg, off, ln, token):
    return (
        f"aiex.npu.dma_memcpy_nd(%{arg}[0, 0, 0, {off}][1, 1, 1, {ln}][0, 0, 0, 1]) "
        f'{{id = 0 : i64, issue_token = {"true" if token else "false"}, metadata = @q0}} : memref<?xi32>'
    )


def _synthetic_entry(dirpath, entry, seq_lines, nwords):
    """A minimal ctrlpkt_to_dma.mlir + full_elf_main_<entry>.ctrlpkt.bin -- everything sbx_model.schedule reads
    (no TXN, no config json): one shim alloc @q0 at (col 0, MM2S 0), and `entry`'s runtime sequence built from
    `seq_lines` (_synth_push / _SYNC) verbatim, in order."""
    body = "\n      ".join(seq_lines)
    text = f"""module {{
  aie.device(npu2) {{
    %tile_0_0 = aie.tile(0, 0)
    aie.shim_dma_allocation @q0(%tile_0_0, MM2S, 0)
    aie.runtime_sequence @{entry}(%arg0: memref<?xi32>, %arg1: memref<?xi32>) {{
      {body}
    }}
  }}
}}
"""
    open(f"{dirpath}/ctrlpkt_to_dma.mlir", "w").write(text)
    open(f"{dirpath}/full_elf_main_{entry}.ctrlpkt.bin", "wb").write(
        struct.pack(f"<{nwords}I", *range(nwords))
    )


class Tokens(unittest.TestCase):
    def test_green_pair(self):
        self.assertEqual(
            sync_sat.token_layer(model(ent("e", push(0, 0), sync(0, 0))))[0], []
        )

    def test_ft1_unawaited(self):
        self.assertEqual(
            rules(sync_sat.token_layer(model(ent("e", push(0, 0))))[0]), ["UNAWAITED"]
        )

    def test_ft1b_tokenless_control(self):
        red = sync_sat.token_layer(
            model(ent("e", push(0, 0, token=False, control=True)))
        )[0]
        self.assertEqual(rules(red), ["TOKENLESS-CTRL"])
        ok = model(
            ent(
                "e",
                push(0, 0, token=False, control=True),
                push(0, 0, control=True),
                sync(0, 0),
            )
        )
        red, st = sync_sat.token_layer(ok)
        self.assertEqual(red, [])
        self.assertEqual(st["tokenless_ctrl_ordered"], 1)

    def test_ft1c_payload_token(self):
        p = SM.Push(0, 0, 0, 0, True, source="payload")
        self.assertIn(
            "PAYLOAD-TOKEN", rules(sync_sat.token_layer(model(ent("e", p)))[0])
        )

    def test_ft1c_payload_push_without_token(self):
        # A payload-issued push is RED whether or not it issues a token: the model never resolves its BD chain.
        p = SM.Push(0, 0, 0, 0, False, source="payload")
        self.assertIn(
            "PAYLOAD-TOKEN", rules(sync_sat.token_layer(model(ent("e", p)))[0])
        )

    def test_ft2_sync_without_token(self):
        self.assertEqual(
            rules(sync_sat.token_layer(model(ent("e", sync(0, 0))))[0]),
            ["NO-TOKEN-SYNC"],
        )

    def test_ft8_control_behind_data(self):
        out_push, out_sync = push(0, 0, d=0), sync(0, 0, d=0)
        bad = ent(
            "e",
            out_push,
            push(0, 0, token=False),
            push(0, 0, control=True),
            sync(0, 0),
            out_sync,
        )
        self.assertEqual(
            rules(sync_sat.token_layer(model(bad))[0]), ["CTRL-BEHIND-DATA"]
        )
        ok = ent(
            "e",
            out_push,
            push(0, 0, token=False),
            push(0, 0, control=True),
            out_sync,
            sync(0, 0),
        )
        self.assertEqual(sync_sat.token_layer(model(ok))[0], [])

    def test_sync_ncol_expands(self):
        self.assertEqual(
            sync_sat.token_layer(
                model(ent("e", push(0, 0), push(1, 0), sync(0, 0, ncol=2)))
            )[0],
            [],
        )
        self.assertEqual(
            rules(
                sync_sat.token_layer(model(ent("e", push(0, 0), sync(0, 0, ncol=2))))[0]
            ),
            ["NO-TOKEN-SYNC"],
        )

    def test_ordered_tokenless_requires_no_sync_between(self):
        # A token-less control push immediately followed by a sync on its own queue, before the later real push
        # that eventually closes it, must NOT be vouched for: that sync has nothing to consume yet and would hang,
        # regardless of what happens afterwards.
        BD = sync_model.BD

        def cp(col, chan, token):
            return SM.Push(col, 0, 1, chan, token, [BD(0, -1, 0, 1)], True, "host")

        unsafe = ent("e", cp(0, 0, False), sync(0, 0), cp(0, 0, True), sync(0, 0))
        self.assertEqual(sync_sat.ordered_tokenless(model(unsafe), "e"), set())
        safe = ent("e", cp(0, 0, False), cp(0, 0, True), sync(0, 0))
        self.assertEqual(sync_sat.ordered_tokenless(model(safe), "e"), {(0, 0, 0, 1)})

    def test_tokenless_ctrl_uses_the_same_strict_predicate_as_ordered_tokenless(self):
        # token_layer's own TOKENLESS-CTRL check must be exactly as strict as ordered_tokenless: a sync between
        # the token-less push and its later awaited partner is red here too, not only unvouched there.
        bad = ent(
            "e",
            push(0, 0, token=False, control=True),
            sync(0, 0),
            push(0, 0, control=True),
            sync(0, 0),
        )
        self.assertEqual(
            rules(sync_sat.token_layer(model(bad))[0]),
            ["NO-TOKEN-SYNC", "TOKENLESS-CTRL"],
        )

    def test_schedule_ties_ordered_debt_to_its_own_partner_data(self):
        # D0 (data, token) is queued before the ordered push P0; D1 (data, token) is P0's real partner, queued
        # after, with no sync between P0 and D1. A later real control push must stay in P0's SAME epoch: D0's own
        # (earlier) sync closes D0 only, and must not release P0's debt before D1's sync actually does.
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            _synthetic_entry(
                d,
                "e",
                [
                    _synth_push("arg1", 0, 1, True),  # D0: data, token, queued first
                    _synth_push(
                        "arg0", 0, 21, False
                    ),  # P0: control, ordered (token-less)
                    _synth_push(
                        "arg1", 1, 1, True
                    ),  # D1: data, token -- P0's real partner
                    _SYNC,  # pops D0 -- must NOT release P0's debt
                    _synth_push(
                        "arg0", 21, 5, True
                    ),  # a later real control push, same queue
                    _SYNC,  # pops D1 -- releases P0's debt
                    _SYNC,  # pops the later real control push
                ],
                26,
            )
            eps, probs = sbx_model.schedule(d, "e", ordered=frozenset({(0, 0, 0, 21)}))
            self.assertEqual(probs, [])
            self.assertEqual(eps, [[("q0", 0, 21), ("q0", 21, 5)]])

    def test_schedule_ties_ordered_debt_to_its_own_partner_control(self):
        # Same shape, but the earlier-queued entry is itself a real control push (T0), not a data push.
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            _synthetic_entry(
                d,
                "e",
                [
                    _synth_push(
                        "arg0", 0, 5, True
                    ),  # T0: control, real token, queued first
                    _synth_push(
                        "arg0", 5, 21, False
                    ),  # P0: control, ordered (token-less)
                    _synth_push(
                        "arg1", 0, 1, True
                    ),  # D1: data, token -- P0's real partner
                    _SYNC,  # pops T0 -- must NOT release P0's debt
                    _synth_push(
                        "arg0", 26, 3, True
                    ),  # a later real control push, same queue
                    _SYNC,  # pops D1 -- releases P0's debt
                    _SYNC,  # pops the later real control push
                ],
                29,
            )
            eps, probs = sbx_model.schedule(d, "e", ordered=frozenset({(0, 0, 5, 21)}))
            self.assertEqual(probs, [])
            self.assertEqual(eps, [[("q0", 0, 5), ("q0", 5, 21), ("q0", 26, 3)]])

    def test_schedule_ordered_teaches_a_proven_ordered_push(self):
        # A real fixture's first control push made token-less with no sync before the later push that closes it
        # (span_ser is serial: normally one sync per push): sync_sat proves it ordered -- the same (col, MM2S
        # channel, off, words) form schedule itself constructs -- and schedule_ordered accepts it.
        prj = test_tools.fixture("span_ser")
        e = sbx_model.entries(prj)[0]
        plant = _TokenlessPush(prj, e, drop_sync=True)
        with plant as p:
            self.assertEqual(plant.tr, plant.txn_tr)
            m = sync_model.load(p, [e])
            self.assertEqual(sync_sat.ordered_tokenless(m, e), {plant.tr})
            eps, probs = sbx_model.schedule_ordered(p, e)
            self.assertEqual(probs, [])

    def test_schedule_ordered_leaves_a_sync_between_red(self):
        # Same plant, but the sync between the token-less push and its later awaited partner stays in place (the
        # real, unmodified shape): that sync would have nothing to consume, so it must stay NO-TOKEN even though a
        # later push on the same queue is eventually awaited.
        prj = test_tools.fixture("span_ser")
        e = sbx_model.entries(prj)[0]
        plant = _TokenlessPush(prj, e, drop_sync=False)
        with plant as p:
            self.assertEqual(plant.tr, plant.txn_tr)
            m = sync_model.load(p, [e])
            self.assertEqual(sync_sat.ordered_tokenless(m, e), set())
            eps, probs = sbx_model.schedule_ordered(p, e)
            self.assertTrue(any(x.startswith("NO-TOKEN") for x in probs), probs)

    def test_stray_sync_before_its_push_in_the_same_entry(self):
        # A sync with nothing queued yet, followed later by the push that (only in program order, too late)
        # issues a token: the sync must not be excused by a token its own entry produces after it.
        red = sync_sat.token_layer(model(ent("e", sync(0, 0), push(0, 0))))[0]
        self.assertEqual(rules(red), ["NO-TOKEN-SYNC", "UNAWAITED"])

    def test_unawaited_token_carries_into_the_next_entry(self):
        # entry e1 issues a token no sync in e1 consumes (UNAWAITED, and carried forward); e2's first event is the
        # sync that consumes it -- not a fresh NO-TOKEN-SYNC. True across both passes of the walk.
        m = model(ent("e1", push(0, 0)), ent("e2", sync(0, 0)))
        red = sync_sat.token_layer(m)[0]
        self.assertEqual(rules(red), ["UNAWAITED"])
        self.assertEqual(sorted((f.entry, f.pas) for f in red), [("e1", 0), ("e1", 1)])

    def test_deliver_uses_schedule_ordered(self):
        src = open(f"{HERE}/deliver.py").read() + open(f"{HERE}/wormhole.py").read()
        self.assertEqual(src.count("sbx_model.schedule_ordered("), 2)
        self.assertNotIn("sbx_model.schedule(prj", src)


MUXREC = [cdo_decode.Record("MW", (c << 25) | 0x1F000, 0xC00, 0x400) for c in (0, 1)]


def init_with_overlay():
    return ent("init", SM.LoadPdi(3, MUXREC))


def pw(col, row, off, val, chain, pkt):
    return SM.PayloadWrite(col, row, off, val, chain, (), pkt)


def repair(col=0):
    # today's host maskwrite: Controller_ID 15 into shim `col`'s MM2S0 ctrl (its DEFVAL is 0)
    return SM.HostWrite(col, 0, 0x1D210, 0xF00, 0x1F00, "MW")


def zero_ctrl(chain):
    # a payload write of Controller_ID = 0 to shim 0's MM2S0 ctrl (a config ShimDMAOp would emit it)
    return pw(0, 0, 0x1D210, 0x0, chain, 0)


def regs(e, rules_="both"):
    return rules(
        sync_sat.register_layer(model(e, init=init_with_overlay()), rules=rules_)[0]
    )


class Registers(unittest.TestCase):
    def test_ft3_mux_cleared_in_chain(self):
        # repair() first: the chain's token push needs Controller_ID 15, or CTRL-ID would fire too
        e = ent(
            "e",
            repair(),
            push(
                0,
                0,
                control=True,
                chain=0,
                writes=[pw(0, 0, 0x1F000, 0x4000, 0, 0), pw(0, 2, 0x100, 1, 0, 1)],
            ),
            sync(0, 0),
        )
        self.assertEqual(regs(e), ["MUX-CLEARED"])
        ok = ent(
            "e",
            repair(),
            push(
                0,
                0,
                control=True,
                chain=0,
                writes=[pw(0, 0, 0x1F000, 0x4400, 0, 0), pw(0, 2, 0x100, 1, 0, 1)],
            ),
            sync(0, 0),
        )
        self.assertEqual(regs(ok), [])

    def test_overlay_invariants_cover_the_shim_row(self):
        # the shim switch (PL_MODULE) is checked, not only the tile rows
        inv = sync_sat.overlay_invariants(sync_model.load(r17("column")))
        self.assertTrue(
            any(
                k[1] == 0 and rule == "OVERLAY-ROUTE" for k, (_, _, rule) in inv.items()
            )
        )
        self.assertTrue(
            any(k[1] == 0 and rule == "MUX-CLEARED" for k, (_, _, rule) in inv.items())
        )

    def test_ft3_naive_skip_on_fixture(self):
        # FT3 on a real build: the shim group's 0x4400 folded as the naive skip would (0x4000) goes red in-chain,
        # in the first entry of the first pass.
        m = sync_model.load(r17("column"))
        # the green assertion below means something only if the shim row's switch is in the checked domain
        inv = sync_sat.overlay_invariants(m)
        row0 = [
            k
            for k, (_, _, rule) in inv.items()
            if k[1] == 0 and rule == "OVERLAY-ROUTE"
        ]
        self.assertGreater(len(row0), 0)
        self.assertTrue(all(sync_sat._in_domain(k) for k in row0))
        e = m.runlist[0]
        cand = [
            (p, w)
            for p in e.events
            if isinstance(p, SM.Push) and p.control
            for w in p.writes
            if (w.row, w.offset, w.value) == (0, 0x1F000, 0x4400)
            and w.pkt < p.writes[-1].pkt
        ]
        self.assertTrue(cand)
        self.assertEqual(sync_sat.register_layer(m)[0], [])
        cand[0][1].value = 0x4000
        red = sync_sat.register_layer(m)[0]
        self.assertTrue(
            any(
                f.rule == "MUX-CLEARED" and f.entry == "sequence" and f.pas == 0
                for f in red
            ),
            red,
        )

    # FT4a/FT4b-x: column 1's own push gets its correct id (repair(1)), so the only possible red is shim 0's
    # (without it, column 1's DEFVAL 0 would make the test red with or without the plant).
    def red_on(self, e, rules_="both"):
        return sync_sat.register_layer(
            model(e, init=init_with_overlay()), rules=rules_
        )[0]

    def test_ft4a_payload_write_with_elided_repair(self):
        def e(plant):
            return ent(
                "e",
                repair(),
                push(0, 0),
                sync(0, 0),
                repair(1),
                push(
                    1, 0, control=True, chain=0, writes=[zero_ctrl(0)] if plant else []
                ),
                sync(1, 0),
                push(0, 0),
                sync(0, 0),
            )

        red = self.red_on(e(True))
        self.assertEqual(rules(red), ["CTRL-ID"])
        self.assertTrue(all("shim 0" in f.detail for f in red), red)
        self.assertEqual(self.red_on(e(False)), [])  # the control: no plant, no red

    def test_ft4b_x_earlier_epoch_repaired(self):
        def e(plant):
            return ent(
                "e",
                repair(),
                push(0, 0),
                sync(0, 0),
                repair(1),
                push(
                    1, 0, control=True, chain=0, writes=[zero_ctrl(0)] if plant else []
                ),
                sync(1, 0),
                repair(),
                push(0, 0),
                sync(0, 0),
            )

        red = self.red_on(e(True), "both")
        self.assertEqual(
            rules(red), ["CTRL-ID"]
        )  # RED under the host-MMIO rule: the latent race
        self.assertTrue(all("shim 0" in f.detail for f in red), red)
        self.assertEqual(
            self.red_on(e(True), "stream"), []
        )  # green under the stream rule alone
        self.assertEqual(self.red_on(e(False), "both"), [])

    def test_ft4b_s_pushing_chain_writes_its_ctrl(self):
        e = ent(
            "e",
            repair(),
            push(0, 0, control=True, chain=0, writes=[zero_ctrl(0)]),
            sync(0, 0),
        )
        self.assertEqual(regs(e, "both"), ["CTRL-ID"])
        self.assertEqual(regs(e, "stream"), ["CTRL-ID"])

    def test_ctrl_id_host_mismatch(self):
        e = ent(
            "e",
            SM.HostWrite(0, 0, 0x1D210, 0xE00, 0x1F00, "MW"),
            push(0, 0),
            sync(0, 0),
        )
        red = sync_sat.register_layer(model(e, init=init_with_overlay()))[0]
        self.assertIn("CTRL-ID-HOST", rules(red))
        self.assertTrue(
            any(
                "expected 15 (columnWiseUniqueIDs=true, rows=6)" in f.detail
                for f in red
            )
        )

    def test_unknown_host_write_in_domain(self):
        # a run-time (UPDATE_REG) write of unknown value to a tracked register: no invariant can be proven over it
        e = ent(
            "e",
            repair(),
            SM.HostWrite(0, 0, regmap.MUX, None, at=7, unknown=True),
            push(0, 0),
            sync(0, 0),
        )
        red = sync_sat.register_layer(model(e, init=init_with_overlay()))[0]
        self.assertEqual(rules(red), ["UNKNOWN-HOST-WRITE"])
        self.assertTrue(
            all("op 7" in f.detail and "(0,0)" in f.detail for f in red), red
        )

    def test_unknown_host_write_out_of_domain(self):
        # a run-time write to a core tile's data memory (llama's RTP handshake shape) is outside the register domain
        e = ent(
            "e",
            repair(),
            SM.HostWrite(0, 2, 0x400, None, at=7, unknown=True),
            push(0, 0),
            sync(0, 0),
        )
        self.assertEqual(regs(e), [])

    def test_host_write_in_a_chain_window_survives_its_landing(self):
        # Host MMIO and the column-1 chain's packets are unordered: the chain's good id may land before the host's
        # zero, so both values stay possible after the sync, and shim 0's later token push must see the zero.
        def e(chain):
            w = [pw(0, 0, 0x1D210, 0xF00, 0, 0)] if chain else []
            return ent(
                "e",
                repair(1),
                push(1, 0, control=True, chain=0, writes=w),
                SM.HostWrite(0, 0, 0x1D210, 0x0),
                sync(1, 0),
                push(0, 0),
                sync(0, 0),
            )

        self.assertEqual(rules(self.red_on(e(True))), ["CTRL-ID"])
        self.assertEqual(rules(self.red_on(e(False))), ["CTRL-ID"])

    def test_host_mux_write_in_a_chain_window_survives_its_landing(self):
        def e(chain):
            w = [pw(0, 0, regmap.MUX, 0x4400, 0, 0)] if chain else []
            return ent(
                "e",
                repair(1),
                repair(),
                push(1, 0, control=True, chain=0, writes=w),
                SM.HostWrite(0, 0, regmap.MUX, 0x0),
                sync(1, 0),
                push(0, 0, control=True, chain=0, writes=[pw(0, 2, 0x100, 1, 0, 0)]),
                sync(0, 0),
            )

        self.assertEqual(rules(self.red_on(e(True))), ["MUX-CLEARED"])
        self.assertEqual(rules(self.red_on(e(False))), ["MUX-CLEARED"])

    def test_load_pdi_in_a_chain_window_survives_its_landing(self):
        # a LoadPdi inside the window is no more ordered against the chain than a host write
        e = ent(
            "e",
            repair(1),
            repair(),
            push(
                1, 0, control=True, chain=0, writes=[pw(0, 0, regmap.MUX, 0x4400, 0, 0)]
            ),
            SM.LoadPdi(5, [cdo_decode.Record("W", regmap.MUX, 0xFFFFFFFF, 0x0)]),
            sync(1, 0),
            push(0, 0, control=True, chain=0, writes=[pw(0, 2, 0x100, 1, 0, 0)]),
            sync(0, 0),
        )
        self.assertEqual(rules(self.red_on(e)), ["MUX-CLEARED"])

    def pdi_models(self, pdi):
        # init loads PDI 3 (the overlay's Mux 0x400); the entry then loads `pdi` holding only a Mux bit-11 clear
        e = ent(
            "e",
            SM.LoadPdi(pdi, [cdo_decode.Record("MW", regmap.MUX, 0x800, 0x0)]),
            repair(),  # after the load: "reset" would clear an earlier repair (a CTRL-ID red of its own)
            push(0, 0, control=True, chain=0, writes=[pw(0, 2, 0x100, 1, 0, 0)]),
            sync(0, 0),
        )
        m = model(e, init=init_with_overlay())
        return {
            (pm, rp): rules(sync_sat.register_layer(m, pm, rp)[0])
            for pm, rp in sync_sat.MODELS
        }

    def test_load_pdi_models_diverge_on_a_repeated_pdi(self):
        # "reset" starts from DEFVAL (the overlay's Mux bit 10 is lost); "skip" ignores the repeated PDI 3
        self.assertEqual(
            self.pdi_models(3),
            {
                ("over", "apply"): [],
                ("over", "skip"): [],
                ("reset", "apply"): ["MUX-CLEARED"],
                ("reset", "skip"): [],
            },
        )

    def test_load_pdi_skip_applies_a_different_pdi(self):
        self.assertEqual(
            self.pdi_models(4),
            {
                ("over", "apply"): [],
                ("over", "skip"): [],
                ("reset", "apply"): ["MUX-CLEARED"],
                ("reset", "skip"): ["MUX-CLEARED"],
            },
        )


def slot(pid, mask, arb, msel):
    return (pid << 24) | (mask << 16) | regmap.SLOT_EN | (msel << 4) | arb


EN = regmap.PORT_EN | regmap.PKT_EN


class Hops(unittest.TestCase):
    def test_hop_verdict_unit(self):
        good_m = frozenset({EN | (1 << (3 + 3)) | 5})
        cfg, s_ok = (
            frozenset({EN}),
            [frozenset({slot(15, 31, 5, 3)})] + [frozenset({0})] * 3,
        )
        self.assertEqual(sync_sat._hop_verdict(15, 5, 3, cfg, s_ok, [good_m]), "")
        self.assertIn(
            "slave port",
            sync_sat._hop_verdict(15, 5, 3, frozenset({0}), s_ok, [good_m]),
        )
        self.assertIn(
            "no slot",
            sync_sat._hop_verdict(15, 5, 3, cfg, [frozenset({0})] * 4, [good_m]),
        )
        wrong = [frozenset({slot(15, 31, 4, 3)})] + [frozenset({0})] * 3
        self.assertIn(
            "amsel<4>(3)", sync_sat._hop_verdict(15, 5, 3, cfg, wrong, [good_m])
        )
        self.assertIn(
            "master", sync_sat._hop_verdict(15, 5, 3, cfg, s_ok, [frozenset({EN | 5})])
        )
        self.assertIn(
            "drops the packet header",
            sync_sat._hop_verdict(
                15, 5, 3, cfg, s_ok, [frozenset({EN | (1 << 6) | 5 | 0x80})]
            ),
        )
        # an extra master on the same arbiter and msel sends the packet elsewhere too
        self.assertIn(
            "goes elsewhere",
            sync_sat._hop_verdict(
                15, 5, 3, cfg, s_ok, [good_m], [frozenset({0}), good_m]
            ),
        )
        self.assertEqual(
            sync_sat._hop_verdict(
                15, 5, 3, cfg, s_ok, [good_m], [frozenset({EN | (1 << 4) | 5})]
            ),
            "",
        )
        # a slot that matches only in some possible values does not implement the hop
        maybe = [frozenset({slot(15, 31, 5, 3), 0})] + [frozenset({0})] * 3
        self.assertIn("no slot", sync_sat._hop_verdict(15, 5, 3, cfg, maybe, [good_m]))

    def test_ft9_hop_removed_from_the_image(self):
        # FT9: drop the overlay CDO's slot records of one hop (the first control packet's shim South port) ->
        # HOP-ABSENT on that packet; the unplanted fixture is green.
        m = sync_model.load(r17("column"))
        self.assertEqual(
            [f for f in sync_sat.register_layer(m)[0] if f.rule == "HOP-ABSENT"], []
        )
        p = next(x for x in m.runlist[0].events if isinstance(x, SM.Push) and x.control)
        pid, hops = p.hops[min(p.hops)]
        c, r, b, ch, _, _ = next(h for h in hops if h[1] == 0)
        drop = {
            (c << 25) | (r << 20) | o
            for o in regmap.slot_regs(regmap.tile_type(r), b, ch)
        }
        ld = next(x for x in m.init.events if isinstance(x, SM.LoadPdi))
        n = len(ld.records)
        ld.records = [x for x in ld.records if x.addr not in drop]
        self.assertLess(len(ld.records), n)
        red = sync_sat.register_layer(m)[0]
        self.assertTrue(
            any(
                f.rule == "HOP-ABSENT"
                and f"id {pid}" in f.detail
                and f"({c},{r}) {b}:{ch}" in f.detail
                for f in red
            ),
            red,
        )

    def test_ft9b_extra_master_in_the_image(self):
        # FT9b: enable one more master at the first hop's tile on the hop's arbiter and msel (a stale multicast
        # master, say) -> HOP-ABSENT "goes elsewhere"; destinations are single, not just present.
        m = sync_model.load(r17("column"))
        p = next(x for x in m.runlist[0].events if isinstance(x, SM.Push) and x.control)
        pid, hops = p.hops[min(p.hops)]
        c, r, b, ch, (arb, msel), masters = hops[0]
        tt = regmap.tile_type(r)
        used = {regmap.master_reg(tt, mb, mch) for mb, mch in masters}
        other = next(o for o in regmap.master_regs(tt) if o not in used)
        ld = next(x for x in m.init.events if isinstance(x, SM.LoadPdi))
        ld.records.append(
            cdo_decode.Record(
                "W",
                (c << 25) | (r << 20) | other,
                0xFFFFFFFF,
                regmap.PORT_EN | regmap.PKT_EN | (1 << (3 + msel)) | arb,
            )
        )
        red = sync_sat.register_layer(m)[0]
        self.assertTrue(
            any(f.rule == "HOP-ABSENT" and "goes elsewhere" in f.detail for f in red),
            red,
        )

    def test_walk_problems_are_findings(self):
        e = ent("e")
        e.problems = [
            "packet 0 (id 27) from shim 0 MM2S 0: UNMATCHED id 27 at (0,3) South:1"
        ]
        self.assertEqual(rules(sync_sat.walk_problems(model(e))), ["WALK"])


def llama(arm):
    d = os.environ.get("XCOL_LLAMA") or os.path.join(
        os.environ["TMPDIR"], "llama_run/build_elf"
    )
    p = f"{d}/{arm}/fused_op_fused.mlir.d"
    if not os.path.isdir(p):
        raise AssertionError(f"llama build missing: {p} (set XCOL_LLAMA)")
    return p


def lists_lock4(rows):
    return any((r[1], r[2], r[3]) == (0, 2, 0x1F040) for r in rows)


class Overlap(unittest.TestCase):
    def test_ft7_softmax_lock4(self):
        # FT7: llama op9_Softmax host-writes core lock 4 (0x21F040) that its payload also writes; the report must
        # list it, and must not once the host writes are planted away.
        prj = llama("ctrlpkt_parallel")
        name = next(n for n in sync_model.runlist(prj) if n.startswith("op9_Softmax"))
        m = sync_model.load(prj, [name])
        self.assertTrue(lists_lock4(sync_sat.overlap_report(m)))
        e = m.runlist[0]
        e.events = [
            x
            for x in e.events
            if not (
                isinstance(x, SM.HostWrite)
                and (x.col, x.row, x.offset) == (0, 2, 0x1F040)
            )
        ]
        self.assertFalse(lists_lock4(sync_sat.overlap_report(m)))

    def test_overlap_marks_a_run_time_unknown_host_write(self):
        # ruling: a run-time (unknown-value) host write to an address payload also wrote earlier is still an
        # overlap -- included, marked as unknown-value -- not dropped because its value cannot be read.
        e = ent(
            "e",
            push(0, 0, control=True, chain=0, writes=[pw(0, 2, 0x1F040, 1, 0, 0)]),
            sync(0, 0),
            SM.HostWrite(0, 2, 0x1F040, None, at=5, unknown=True),
        )
        rows = sync_sat.overlap_report(model(e))
        self.assertTrue(lists_lock4(rows))
        row = next(r for r in rows if (r[1], r[2], r[3]) == (0, 2, 0x1F040))
        self.assertIn("unknown", row[4])

    def test_overlap_lists_a_same_epoch_host_write_too(self):
        # ruling: overlap_report keeps event-order semantics -- a conservative superset of the spec's "earlier
        # epoch" list -- so a host write between a control push and its own drain (still the same epoch) is listed
        # too, not held back for a strictly later epoch.
        e = ent(
            "e",
            push(0, 0, control=True, chain=0, writes=[pw(0, 2, 0x1F040, 1, 0, 0)]),
            SM.HostWrite(0, 2, 0x1F040, 0x0, at=1),
            sync(
                0, 0
            ),  # the chain's own drain: still the same epoch as the host write above
        )
        self.assertTrue(lists_lock4(sync_sat.overlap_report(model(e))))

    def test_cli_green_on_fixture(self):
        rc, out = run("sync_sat.py", r17("column"))
        self.assertEqual(rc, 0, out)
        self.assertIn("sync_sat: GREEN", out)
        self.assertIn("seed=absent", out)


class Check(unittest.TestCase):
    def test_check_includes_walk_problems(self):
        # ruling: check() wires walk_problems in, so a hop the walk could not match surfaces as a WALK finding
        # from the top-level entry point, not only from walk_problems() called directly.
        e = ent("e")
        e.problems = [
            "packet 0 (id 27) from shim 0 MM2S 0: UNMATCHED id 27 at (0,3) South:1"
        ]
        m = model(e, init=init_with_overlay())
        red, stats, traces = sync_sat.check(m)
        self.assertIn("WALK", rules(red))

    def test_seed_check_absent_is_green(self):
        m = model(ent("e"))
        self.assertIsNone(m.seed)
        self.assertEqual(sync_sat.seed_check(m), [])

    def test_seed_check_required_but_absent_is_red(self):
        # --seed-required: an absent seed file is a RED finding (the CLI exits 1 like any RED), never green
        m = model(ent("e"))
        self.assertIsNone(m.seed)
        self.assertEqual(rules(sync_sat.seed_check(m, required=True)), ["SEED-ABSENT"])
        red, _, _ = sync_sat.check(m, seed_required=True)
        self.assertIn("SEED-ABSENT", rules(red))

    def test_unknown_words_counted_in_stats(self):
        p = SM.Push(0, 0, 1, 0, True, unknown_words=((0, 1),))
        red, stats = sync_sat.token_layer(model(ent("e", p, sync(0, 0))))
        self.assertEqual(stats["unknown_words"], 1)


MUXPID = 15


def pk(off, val, pid=MUXPID):
    return (0, pid, off & 0xFFFFF, (val,))


def _main_out(fn, argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        rc = fn(argv)
    return rc, buf.getvalue()


class G3Support(unittest.TestCase):
    def test_align_removal_only(self):
        a, m400, m4400, c = (
            pk(0x100, 1, 27),
            pk(0x1F000, 0x400),
            pk(0x1F000, 0x4400),
            pk(0x200, 2, 27),
        )
        ov = stream_diff.overlay_only_pred({0x400})
        removed, mapping, bad = stream_diff.align(
            [a, m400, m4400, c], [a, m4400, c], ov
        )
        self.assertEqual((removed, bad), ([1], None))
        self.assertEqual(mapping, {0: 0, 1: 2, 2: 3})
        # FG3b's shape: the naive skip's surviving mux write differs in value -> not a removal-only stream
        _, _, bad = stream_diff.align(
            [a, m400, m4400, c], [a, pk(0x1F000, 0x4000), c], ov
        )
        self.assertIsNotNone(bad)
        # a dropped DATA mux write is not a removal
        _, _, bad = stream_diff.align([a, m400, m4400, c], [a, c], ov)
        self.assertIsNotNone(bad)

    def test_image_diff_self_is_empty(
        self,
    ):  # every snap point (packets, data pushes, entry ends) aligns
        m = sync_model.load(r17("column"))
        self.assertEqual(sync_sat.image_diff(m, sync_model.load(r17("column"))), [])

    def test_image_diff_names_a_planted_payload_write(self):
        # one control payload write to shim Mux_Config changed in the new build: its register and field differ
        m, m2 = sync_model.load(r17("column")), sync_model.load(r17("column"))
        w = next(
            w
            for p in m2.runlist[0].events
            if isinstance(p, SM.Push) and p.control
            for w in p.writes
            if (w.row, w.offset, w.value) == (0, regmap.MUX, 0x4400)
        )
        w.value = 0x4000
        diffs = sync_sat.image_diff(m, m2)
        hit = [d for d in diffs if d.key == sync_sat.rkey(w.col, 0, regmap.MUX)]
        self.assertTrue(hit, diffs)
        self.assertEqual({(d.reg, d.field) for d in hit}, {("MUX_CONFIG", "SOUTH3")})
        self.assertFalse(
            sync_sat.g3_diffs_ok(diffs, m)[0]
        )  # a trunk-field diff is not G3-shaped

    def test_image_diff_names_a_planted_overlay_record(self):
        # one overlay CDO record appended in the new build (shim 0 Demux_Config SOUTH2): it differs from init on
        m, m2 = sync_model.load(r17("column")), sync_model.load(r17("column"))
        k = sync_sat.rkey(0, 0, regmap.DEMUX)
        fm = regmap.fields("shim", regmap.DEMUX)["SOUTH2"][0]
        cur = sync_sat.overlay_invariants(m).get(
            k, (0, regmap.defval("shim", regmap.DEMUX), "")
        )[1]
        pdi = next(x for x in m2.init.events if isinstance(x, SM.LoadPdi))
        pdi.records = list(pdi.records) + [
            cdo_decode.Record("MW", regmap.DEMUX, fm, ~cur & fm)
        ]
        diffs = sync_sat.image_diff(m, m2)
        hit = [d for d in diffs if d.key == k]
        self.assertTrue(hit, diffs)
        self.assertEqual({(d.reg, d.field) for d in hit}, {("DEMUX_CONFIG", "SOUTH2")})
        self.assertEqual(hit[0].first[0], "init")
        self.assertFalse(sync_sat.g3_diffs_ok(diffs, m)[0])

    def test_identity_self(self):
        rows = stream_diff.identity(r17("column"), r17("column"))
        self.assertTrue(rows)
        self.assertTrue(all(r["removed"] == 0 and r["bad"] is None for r in rows), rows)

    def test_stream_diff_cli_self_passes(self):
        rc, out = _main_out(stream_diff.main, [r17("column"), r17("column")])
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.strip().splitlines()[-1], "IDENTITY: PASS")

    def test_ft5_seed_cross_check(self):
        m = model(ent("e"), init=init_with_overlay())
        m.seed = {
            (0, 0, 0x1F000): 0x400,
            (1, 0, 0x1F000): 0x4400,
        }  # under the record's mask 0xC00 both agree
        self.assertEqual(sync_sat.seed_check(m), [])
        m.seed = {(0, 0, 0x1F000): 0x0, (1, 0, 0x1F000): 0x400}
        self.assertEqual(rules(sync_sat.seed_check(m)), ["SEED-MISMATCH"])
        m.seed = {(0, 0, 0x1F000): 0x400, (1, 0, 0x1F000): 0x400, (0, 0, 0x1F004): 0x10}
        self.assertEqual(rules(sync_sat.seed_check(m)), ["SEED-NO-RECORD"])
        m.seed = None
        self.assertEqual(sync_sat.seed_check(m), [])
        self.assertEqual(rules(sync_sat.seed_check(m, required=True)), ["SEED-ABSENT"])

    def test_cli_seed_required_absent_exits_red(self):
        rc, out = _main_out(sync_sat.main, [r17("column"), "--seed-required"])
        self.assertEqual(rc, 1, out)
        self.assertIn("RED SEED-ABSENT", out)

    def test_fg3d_classifier(self):
        m = model(ent("e"), init=init_with_overlay())
        k = sync_sat.rkey(0, 0, 0x1F000)
        stale = sync_sat.Diff(
            k,
            "MUX_CONFIG",
            "SOUTH7",
            0xC000,
            frozenset({0}),
            frozenset({0x4000}),
            None,
            1,
        )
        trunk = stale._replace(field="SOUTH3", mask=0xC00)
        demux = stale._replace(
            key=sync_sat.rkey(0, 0, 0x1F004),
            reg="DEMUX_CONFIG",
            field="SOUTH3",
            mask=0xC0,
        )
        cleared = stale._replace(
            base=frozenset({0x4000}), new=frozenset({0})
        )  # the new build CLEARS a data bit
        self.assertTrue(sync_sat.g3_diffs_ok([stale], m)[0])
        self.assertFalse(sync_sat.g3_diffs_ok([stale, trunk], m)[0])
        self.assertFalse(sync_sat.g3_diffs_ok([stale, demux], m)[0])
        self.assertFalse(sync_sat.g3_diffs_ok([cleared], m)[0])

    def test_cli_diff_self_ok(self):
        prj = r17("column")
        rc, out = _main_out(sync_sat.main, [prj, "--diff", prj])
        self.assertEqual(rc, 0, out)
        self.assertEqual(
            out.strip().splitlines()[-1], "IMAGE-DIFF: 0 field(s); G3-CLASS: OK"
        )

    def test_cli_diff_bad_exits_1(self):
        prj = r17("column")
        k = sync_sat.rkey(0, 0, regmap.MUX)
        trunk = sync_sat.Diff(
            k,
            "MUX_CONFIG",
            "SOUTH3",
            0xC00,
            frozenset({0x400}),
            frozenset({0}),
            None,
            1,
        )
        with mock.patch.object(sync_sat, "image_diff", return_value=[trunk]):
            rc, out = _main_out(sync_sat.main, [prj, "--diff", prj])
        self.assertEqual(rc, 1, out)
        self.assertEqual(
            out.strip().splitlines()[-1], "IMAGE-DIFF: 1 field(s); G3-CLASS: BAD"
        )

    def test_cli_diff_input_errors_exit_2(self):
        prj = r17("column")
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            self.assertEqual(_main_out(sync_sat.main, [prj, "--diff", d])[0], 2)
        with mock.patch.object(
            sync_sat,
            "image_diff",
            side_effect=SystemExit("image diff: e: streams do not align"),
        ):
            self.assertEqual(_main_out(sync_sat.main, [prj, "--diff", prj])[0], 2)


def _words(*pkts):
    """A control-packet stream of one-word writes: (pid, offset, value) per packet."""
    return tuple(w for pid, off, val in pkts for w in (pid, off, val))


def _g3_pair(base_pkts, new_pkts, seed):
    """Synthetic base/new builds of one entry: one control chain on shim 0 MM2S 0 whose packets are `*_pkts`
    ((pid, row, offset, value), each landing on column 0), and the entry_words each build's stream reads as.
    """

    def build(prj, pkts):
        writes = [
            pw(0, row, off, val, 0, n) for n, (_, row, off, val) in enumerate(pkts)
        ]
        e = ent(
            "e", repair(), push(0, 0, control=True, chain=0, writes=writes), sync(0, 0)
        )
        m = SM.Model(prj, init_with_overlay(), [e], None)
        return m, _words(*[(pid, off, val) for pid, _, off, val in pkts])

    (bm, bw), (nm, nw) = build("base", base_pkts), build("new", new_pkts)
    nm.seed = seed
    words = {"base": bw, "new": nw}
    return (
        bm,
        nm,
        mock.patch.object(
            stream_diff, "entry_words", side_effect=lambda prj, name: words[prj]
        ),
    )


class G3SeedAndRemoval(unittest.TestCase):
    SEED = {(0, 0, regmap.MUX): 0x400, (1, 0, regmap.MUX): 0x400}

    def test_seed_missing_an_overlay_column_is_red(self):
        m = model(ent("e"), init=init_with_overlay())
        m.seed = dict(self.SEED)
        self.assertEqual(sync_sat.seed_check(m), [])
        del m.seed[(1, 0, regmap.MUX)]
        red = sync_sat.seed_check(m)
        self.assertEqual(rules(red), ["SEED-NO-ENTRY"])
        self.assertIn("(1,0,0x1f000)", red[0].detail)

    def test_overlay_only_refuses_a_mux_write_in_an_unseeded_column(self):
        e = ent(
            "e",
            push(
                0, 0, control=True, chain=0, writes=[pw(1, 0, regmap.MUX, 0x400, 0, 0)]
            ),
        )
        m = model(e)
        m.seed = {(0, 0, regmap.MUX): 0x400}
        with self.assertRaisesRegex(SystemExit, "no seed entry"):
            stream_diff.overlay_only(m)
        m.seed = dict(self.SEED)
        self.assertEqual(stream_diff.overlay_only(m), 1)

    def test_zero_mux_write_is_never_overlay_only(self):
        self.assertFalse(stream_diff.overlay_only_pred({0x400})(pk(0x1F000, 0)))
        self.assertTrue(stream_diff.overlay_only_pred({0x400})(pk(0x1F000, 0x400)))
        e = ent(
            "e",
            push(0, 0, control=True, chain=0, writes=[pw(0, 0, regmap.MUX, 0, 0, 0)]),
        )
        m = model(e)
        m.seed = dict(self.SEED)
        self.assertEqual(stream_diff.overlay_only(m), 0)
        pl = SM.packet_list(_words((MUXPID, regmap.MUX, 0)))
        self.assertFalse(stream_diff.removable_for(m.seed, e, pl)(pl[0]))

    def test_removal_is_per_column(self):
        # column 0's seed carries data bits (0x4400); that must not make column 1's 0x4400 write removable, and a
        # packet the entry's writes do not place on any column is never removable
        pl = SM.packet_list(
            _words(
                (MUXPID, regmap.MUX, 0x4400),
                (MUXPID, regmap.MUX, 0x4400),
                (MUXPID, regmap.MUX, 0x400),
            )
        )
        e = ent(
            "e",
            push(
                0,
                0,
                control=True,
                chain=0,
                writes=[
                    pw(0, 0, regmap.MUX, 0x4400, 0, 0),
                    pw(1, 0, regmap.MUX, 0x4400, 0, 1),
                ],
            ),
        )
        seed = {(0, 0, regmap.MUX): 0x4400, (1, 0, regmap.MUX): 0x400}
        pred = stream_diff.removable_for(seed, e, pl)
        self.assertEqual([pred(p) for p in pl], [True, False, False])
        self.assertEqual(
            [stream_diff.removable_for(None, e, pl)(p) for p in pl], [False] * 3
        )

    def test_image_diff_across_a_removed_overlay_packet(self):
        # the new build drops the base's trailing-restore 0x400 mux write (mid-stream, so the surviving data
        # packet maps new 1 -> base 2): the only difference is the stale data bit 0x4000 (SOUTH7), which is G3-shaped
        mux, data = (MUXPID, 0, regmap.MUX), (27, 2, 0x100)
        bm, nm, patch = _g3_pair(
            [(*mux, 0x4400), (*mux, 0x400), (*data, 1)],
            [(*mux, 0x4400), (*data, 1)],
            dict(self.SEED),
        )
        with patch:
            diffs = sync_sat.image_diff(bm, nm)
        k = sync_sat.rkey(0, 0, regmap.MUX)
        self.assertEqual(
            [(d.key, d.reg, d.field, d.base, d.new) for d in diffs],
            [(k, "MUX_CONFIG", "SOUTH7", frozenset({0}), frozenset({0x4000}))],
        )
        self.assertTrue(sync_sat.g3_diffs_ok(diffs, bm)[0])

    def test_image_diff_refuses_a_dropped_data_mux_write(self):
        mux, data = (MUXPID, 0, regmap.MUX), (27, 2, 0x100)
        bm, nm, patch = _g3_pair(
            [(*mux, 0x4400), (*mux, 0x400), (*data, 1)],
            [(*mux, 0x400), (*data, 1)],
            dict(self.SEED),
        )
        with patch:
            with self.assertRaisesRegex(SystemExit, "streams do not align"):
                sync_sat.image_diff(bm, nm)
            rc, out = _main_out(lambda argv: sync_sat.image_diff_main(bm, nm), None)
        self.assertEqual(rc, 2, out)
