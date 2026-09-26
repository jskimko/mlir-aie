#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""TXN control-code decoder (the ELF's .ctrltext, npu_insts_full_elf_*.bin). Layouts:
include/aie/Runtime/TxnEncoding.h. An opcode not modelled here is an error, never
skipped: a skipped push or sync would make sync_sat green on a hang. encode() is decode()'s inverse, for
planted cases."""

import dataclasses
import struct

HEADER_WORDS = 4  # [2] = op count, [3] = stream size in bytes


@dataclasses.dataclass(frozen=True)
class Op:
    kind: str
    addr: int = 0
    value: int = 0
    mask: int = 0
    data: tuple = ()
    arg: int = -1
    plus: int = 0
    sync: tuple = ()  # (col, row, dir, chan, ncol, nrow); dir 0 = S2MM, 1 = MM2S
    pdi: int = -1
    raw: tuple = ()


def tile_of(addr):
    return (addr >> 25) & 0x7F, (addr >> 20) & 0x1F, addr & 0xFFFFF


def _one(w, i):
    op = w[i] & 0xFF
    if op == 0x00:
        return 6, Op("W", addr=w[i + 2], value=w[i + 4])
    if op == 0x01:
        n = w[i + 3] // 4
        return n, Op("BW", addr=w[i + 2], data=tuple(w[i + 4 : i + n]))
    if op == 0x03:
        return 7, Op("MW", addr=w[i + 2], value=w[i + 4], mask=w[i + 5])
    if op == 0x80:
        a, c = w[i + 2], w[i + 3]
        s = (
            (a >> 16) & 0xFF,
            (a >> 8) & 0xFF,
            a & 0xFF,
            (c >> 24) & 0xFF,
            (c >> 16) & 0xFF,
            (c >> 8) & 0xFF,
        )
        return 4, Op("SYNC", sync=s)
    if op == 0x81:
        return 12, Op("PATCH", addr=w[i + 6], arg=w[i + 8], plus=w[i + 10])
    if op == 0x08:
        return 4, Op("LOADPDI", pdi=w[i] >> 16)
    if op == 0x0A:
        return 4, Op("SCRATCH")
    if op == 0x0C:
        return 3, Op("UPDREG", addr=w[i + 2])
    if op == 0x06:
        return 1, Op("PREEMPT")
    raise ValueError(f"unknown TXN opcode 0x{op:x} at word {i}")


def decode(b):
    if len(b) % 4:
        raise ValueError(f"TXN length {len(b)} is not a multiple of 4")
    w = struct.unpack(f"<{len(b) // 4}I", b)
    header, i, ops = w[:HEADER_WORDS], HEADER_WORDS, []
    for _ in range(w[2]):
        n, o = _one(w, i)
        ops.append(dataclasses.replace(o, raw=tuple(w[i : i + n])))
        i += n
    if i != len(w):
        raise ValueError(f"{len(w) - i} words after the header's {w[2]} ops")
    return header, ops


def decode_file(path):
    return decode(open(path, "rb").read())[1]


def encode(header, ops):
    body = [x for o in ops for x in o.raw]
    h = list(header)
    h[2], h[3] = len(ops), 4 * (HEADER_WORDS + len(body))
    return struct.pack(f"<{len(h) + len(body)}I", *h, *body)
