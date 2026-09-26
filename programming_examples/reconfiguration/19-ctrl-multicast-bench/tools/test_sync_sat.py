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
import struct
import unittest

from test_tools import HERE, r17, run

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
