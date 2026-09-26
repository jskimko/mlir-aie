#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""CDO v2 decoder for the PDIs a TXN loads (bootgen/cdoutil are not available here). A record is a full write
(0x108: addr_hi, addr_lo, value) or a masked write (0x107: addr_hi, addr_lo, mask, value); 0x111 records are
skipped by their length; any other id is an error. A PDI id is resolved through the build's
ctrl_pkt_overlay_config.json PDIs list (loud on an unresolved id) to bif_<name>.bif, whose CDO files are read in
bif order from cdo_<name>/ inside the .prj (by basename: builds are moved and copied).
"""

import json
import os
import re
import struct
from collections import namedtuple

import txn_decode

Record = namedtuple("Record", "kind addr mask value")
MAGIC = 0x004F4443  # "CDO\0"


def decode(b):
    w = struct.unpack(f"<{len(b) // 4}I", b)
    if len(w) < 5 or w[1] != MAGIC:
        raise ValueError("not a CDO v2 stream (magic)")
    if len(w) - 5 != w[3]:
        raise ValueError(f"CDO length word {w[3]} != {len(w) - 5} record words")
    i, out = 5, []
    while i < len(w):
        h = w[i]
        rid, n = h & 0xFFFF, (h >> 16) & 0xFF
        if n == 0xFF:
            i += 1
            n = w[i]
        a = w[i + 1 : i + 1 + n]
        if rid == 0x108 and n == 3:
            if a[0]:
                raise ValueError("CDO address above 4 GiB")
            out.append(Record("W", a[1], 0xFFFFFFFF, a[2]))
        elif rid == 0x107 and n == 4:
            if a[0]:
                raise ValueError("CDO address above 4 GiB")
            out.append(Record("MW", a[1], a[2], a[3]))
        elif rid != 0x111:
            raise ValueError(
                f"unmodelled CDO record 0x{rid:x} (length {n}) at word {i}"
            )
        i += 1 + n
    return out


def pdi_records(prj, pdi_id):
    cfg = json.load(open(f"{prj}/ctrl_pkt_overlay_config.json"))["xrt-kernels"][0]
    pdis = {p["id"]: p["PDI_file"] for p in cfg["PDIs"]}
    if pdi_id not in pdis:
        raise SystemExit(
            f"{prj}: LOAD_PDI id {pdi_id} is not in the PDIs list {sorted(pdis)}"
        )
    name = os.path.basename(pdis[pdi_id])[: -len(".pdi")]
    files = re.findall(r"file=(\S+)", open(f"{prj}/bif_{name}.bif").read())
    recs = []
    for f in files:
        recs += decode(open(f"{prj}/cdo_{name}/{os.path.basename(f)}", "rb").read())
    return recs


def overlay_mux(records):
    out = {}
    for r in records:
        c, row, off = txn_decode.tile_of(r.addr)
        if r.kind == "MW" and row == 0 and off == 0x1F000:
            out[c] = (r.mask, r.value)
    return out


def mux_ok(records, cols):
    m = overlay_mux(records)
    return all(m.get(c) == (0xC00, 0x400) for c in cols)
