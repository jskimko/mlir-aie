#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Tests for sync_sat.py and its decoders/model (spec: ctrl-delivery-cleanup-spec.md, "Hardware-safety gate").
# Star-imported by test_tools.py, so the tools suite command is unchanged. Artifact tests read the fixtures named
# by XCOL_FIXTURES / XCOL_R17 and the llama builds (XCOL_LLAMA, else $TMPDIR/llama_run/build_elf), and FAIL --
# never skip -- when those are missing.
import glob
import os
import re
import struct
import unittest

from test_tools import HERE, r17, run

import cdo_decode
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
