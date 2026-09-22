#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Offline shape of a --class build: WHERE the per-config delta lives and how
# the broadcast splits the stream. Given the CTRL_BCAST=off and =within-col
# overlay .prj dirs of one class/fanout (built with NUM >= 2), it reports
#   * the delta: control packets that differ between config 1 and each later
#     config in the off arm, by tile row and register block ("moved" = the
#     position holds a different register, i.e. a reordered write);
#   * the broadcast prefix (mcast_pkt_id packets) and the core-row residual of
#     config 1 in the within-col arm, by register block.
# The address field carries the tile: row = addr[24:20], offset = addr[19:0].
#
#   python3 class_shape.py <off .prj> <within-col .prj> <num>
import collections
import re
import sys

PKT = re.compile(r"aiex\.control_packet \{([^}]*)\}")


def packets(prj, i):
    txt = open(f"{prj}/ctrlpkt_expanded_seq_main_config_1.mlir").read()
    seq = txt.split(f"@config_{i}(")[1].split("aie.runtime_sequence")[0]
    out = []
    for m in PKT.finditer(seq):
        a = m.group(1)
        mc = re.search(r"mcast_pkt_id = (\d+)", a)
        out.append(
            (
                int(re.search(r"address = (\d+)", a).group(1)),
                re.search(r"data = array<i32: ([^>]*)>", a).group(1),
                mc is not None,
            )
        )
    return out


def block(addr):
    row, off = (addr >> 20) & 0x1F, addr & 0xFFFFF
    if row == 0:
        name = {0x3F: "switch", 0x1D: "dma"}.get(off >> 12, hex(off))
        return f"r0 shim-{name}"
    if row == 1:
        name = {0xA: "dma", 0xB: "switch", 0xC: "lock"}.get(off >> 16, hex(off))
        return f"r1 mem-{name}"
    if 0x3F000 <= off < 0x40000:
        name = "switch"
    elif 0x1D000 <= off < 0x1E000:
        name = "dma"
    elif 0x1F000 <= off < 0x20000:
        name = "lock"
    elif 0x20000 <= off < 0x30000:
        name = "progmem"
    elif 0x32000 <= off < 0x33000:
        name = "core-ctl"
    else:
        name = hex(off)
    return f"r{row} {name}"


def main():
    off_prj, bc_prj, num = sys.argv[1], sys.argv[2], int(sys.argv[3])
    base = packets(off_prj, 1)
    delta = collections.Counter()
    for i in range(2, num + 1):
        other = packets(off_prj, i)
        if len(other) != len(base):
            raise SystemExit(
                f"config {i} has {len(other)} packets, config 1 {len(base)}"
            )
        for x, y in zip(base, other):
            if x[:2] != y[:2]:
                delta[block(x[0]) + (" (moved)" if x[0] != y[0] else "")] += 1
    bc = packets(bc_prj, 1)
    prefix = collections.Counter(block(a).split()[1] for a, _, mc in bc if mc)
    resid = collections.Counter(
        block(a).split()[1] for a, _, mc in bc if not mc and (a >> 20) & 0x1F >= 2
    )
    print(f"packets/config: off {len(base)}, within-col {len(bc)}")
    print(f"delta (off, config 1 vs 2..{num}): {dict(sorted(delta.items()))}")
    print(f"broadcast prefix ({sum(prefix.values())}): {dict(sorted(prefix.items()))}")
    print(f"core-row residual ({sum(resid.values())}): {dict(sorted(resid.items()))}")


if __name__ == "__main__":
    main()
