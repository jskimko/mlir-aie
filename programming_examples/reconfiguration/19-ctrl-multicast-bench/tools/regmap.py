#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Register offsets, fields and reset values of npu2 tiles, parsed from aie-rt's xaie2pgbl_params.h (a register
macro NAME has NAME_WIDTH and no NAME_LSB; its fields are NAME_<F>_LSB / _MASK / _DEFVAL), and the controller-id
rule of AIETargetModel::getTileToControllerIdMap, re-derived (kValidTileIds is parsed from the .cpp).
"""

import functools
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "../../../.."))
HEADER = f"{REPO}/third_party/aie-rt/driver/src/global/xaie2pgbl_params.h"
TARGET_MODEL = f"{REPO}/lib/Dialect/AIE/IR/AIETargetModel.cpp"
# Every aie-rt module a tile type has: the shim row's stream switch is PL_MODULE, a core tile's locks, DMA and
# data memory are MEMORY_MODULE.
PREFIX = {
    "shim": ("XAIE2PGBL_NOC_MODULE_", "XAIE2PGBL_PL_MODULE_"),
    "mem": ("XAIE2PGBL_MEM_TILE_MODULE_",),
    "core": ("XAIE2PGBL_CORE_MODULE_", "XAIE2PGBL_MEMORY_MODULE_"),
}
BUNDLE = {
    "North": "NORTH",
    "South": "SOUTH",
    "East": "EAST",
    "West": "WEST",
    "DMA": "DMA",
    "TileControl": "TILE_CTRL",
    "FIFO": "FIFO",
    "Core": "AIE_CORE",
}
SLOT_ID, SLOT_MASK, SLOT_EN, SLOT_MSEL, SLOT_ARB = (
    0x1F000000,
    0x001F0000,
    0x100,
    0x30,
    0x7,
)
PORT_EN, PKT_EN, MST_ARB, MST_MSELEN, MST_DROP_HEADER = (
    0x80000000,
    0x40000000,
    0x7,
    0x78,
    0x80,
)
SUFFIX = (
    "_LSB",
    "_MASK",
    "_WIDTH",
    "_DEFVAL",
)  # no _MSB macro exists in the pinned header
MUX, DEMUX = 0x1F000, 0x1F004
QUEUE_TOKEN, QUEUE_START_BD = 0x80000000, 0xF
CONTROLLER_ID_MASK = 0xFF00


def tile_type(row):
    return "shim" if row == 0 else "mem" if row == 1 else "core"


def shim_ctrl(d, chan):
    return 0x1D200 + 0x10 * d + 8 * chan


def shim_queue(d, chan):
    return shim_ctrl(d, chan) + 4


@functools.lru_cache(maxsize=None)
def _defs():
    return {
        m.group(1): int(m.group(2), 0)
        for m in re.finditer(
            r"^#define (XAIE2PGBL_\w+)\s+(0x[0-9A-Fa-f]+|\d+)",
            open(HEADER).read(),
            re.M,
        )
    }


def _is_suffix_macro(k, d):
    """k = X + suffix is a register's or field's own attribute -- not itself a register, even when its own name
    happens to end in a suffix -- only when some OTHER macro corroborates X: X itself is defined, or X plus a
    different suffix is defined. (Checking X + the same suffix would just reconstruct k and always be true.)
    """
    for s in SUFFIX:
        if not k.endswith(s):
            continue
        base = k[: -len(s)]
        if base in d or any(s2 != s and base + s2 in d for s2 in SUFFIX):
            return True
    return False


@functools.lru_cache(maxsize=None)
def _full(tt):
    """offset -> full macro name, over every module of the tile type; two macros at one offset fail loudly."""
    d, out = _defs(), {}
    for p in PREFIX[tt]:
        for k, v in d.items():
            if (
                k.startswith(p)
                and not _is_suffix_macro(k, d)
                and k + "_WIDTH" in d
                and k + "_LSB" not in d
            ):
                if v in out and out[v] != k:
                    raise ValueError(f"{tt}: {out[v]} and {k} share offset 0x{v:x}")
                out[v] = k
    return out


@functools.lru_cache(maxsize=None)
def _regs(tt):
    return {
        v: next(k[len(p) :] for p in PREFIX[tt] if k.startswith(p))
        for v, k in _full(tt).items()
    }


@functools.lru_cache(maxsize=None)
def _byname(tt):
    return {n: v for v, n in _regs(tt).items()}


def registers(tt):
    return _regs(tt)


def reg_mask(tt, off):
    k = _full(tt).get(off)
    return _defs().get(k + "_MASK", 0xFFFFFFFF) if k else 0xFFFFFFFF


def _port(bundle, ch, master):
    # aie-rt spellings: MASTER_CONFIG_SOUTH0, SLAVE_CONFIG_SOUTH_0, SLAVE_SOUTH_0_SLOT0; the core port has no
    # underscore on either side (MASTER_CONFIG_AIE_CORE0, SLAVE_CONFIG_AIE_CORE0, SLAVE_AIE_CORE0_SLOT0); the tile
    # control port has no index.
    b = BUNDLE[bundle]
    if b == "TILE_CTRL":
        return b
    return f"{b}{ch}" if master or b == "AIE_CORE" else f"{b}_{ch}"


def _lookup(tt, name):
    if name not in _byname(tt):
        raise KeyError(f"{tt} tile has no register {name}")
    return _byname(tt)[name]


def master_reg(tt, bundle, ch):
    return _lookup(tt, "STREAM_SWITCH_MASTER_CONFIG_" + _port(bundle, ch, True))


def slave_cfg_reg(tt, bundle, ch):
    return _lookup(tt, "STREAM_SWITCH_SLAVE_CONFIG_" + _port(bundle, ch, False))


def slot_regs(tt, bundle, ch):
    return [
        _lookup(tt, f"STREAM_SWITCH_SLAVE_{_port(bundle, ch, False)}_SLOT{k}")
        for k in range(4)
    ]


@functools.lru_cache(maxsize=None)
def master_regs(tt):
    """Every stream-switch master-config register of the tile type, by offset."""
    return tuple(
        sorted(
            o
            for o, n in _regs(tt).items()
            if n.startswith("STREAM_SWITCH_MASTER_CONFIG_")
        )
    )


def rows_of(header):
    return (header[0] >> 24) & 0xFF


@functools.lru_cache(maxsize=None)
def fields(tt, off):
    full = _full(tt).get(off)
    if not full:
        return {}
    name = _regs(tt)[off]
    d, base, regs = _defs(), full + "_", set(_regs(tt).values())
    out = {}
    for k, lsb in d.items():
        if k.startswith(base) and k.endswith("_LSB"):
            f = k[len(base) : -len("_LSB")]
            if name + "_" + f in regs:
                continue
            out[f] = (d[base + f + "_MASK"], d.get(base + f + "_DEFVAL", 0) << lsb)
    return out


def defval(tt, off):
    v = 0
    for _, dv in fields(tt, off).values():
        v |= dv
    return v


@functools.lru_cache(maxsize=None)
def is_switch_reg(tt, off):
    name = _regs(tt).get(off, "")
    return name.startswith("STREAM_SWITCH_") and (
        "MASTER_CONFIG" in name or "SLAVE_CONFIG" in name or "_SLOT" in name
    )


@functools.lru_cache(maxsize=None)
def _valid_tile_ids():
    body = re.search(
        r"kValidTileIds\[\d+\]\[\d+\] = \{(.*?)\};", open(TARGET_MODEL).read(), re.S
    ).group(1)
    return [
        [int(x) for x in re.findall(r"\d+", row)]
        for row in re.findall(r"\{([^{}]*)\}", body)
    ]


def controller_id(col, row, rows=6, column_wise=True):
    if rows <= 6:
        ids = _valid_tile_ids()
        return ids[0][row] if column_wise else ids[col][row]
    if not column_wise:
        raise ValueError("more than 6 rows needs column-wise unique ids")
    return row
