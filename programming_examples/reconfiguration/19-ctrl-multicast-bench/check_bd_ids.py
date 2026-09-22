#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Offline check of the ctrlpkt BD invariant on a built overlay: a shim control
# BD is ONE TLAST-delimited stream packet routed by its first header, so every
# BD must start on a control-packet boundary and carry packets of ONE packet id
# (AIECtrlPacketToDma's "BD boundary == pkt_id boundary"). Multicast broke this
# once by fusing a multicast run with the representative's native residual.
#
# For every config i, walks its shipped control payload
# (full_elf_main_config_<i>.ctrlpkt.bin) packet by packet -- header word
# pkt_id[4:0], then a control header whose beats-1 is [21:20], then the data
# beats -- and overlays the [offset, len) window of every control transfer
# config i issues (ctrlpkt_to_dma.mlir): the BDs of its bd_chains under
# shim-parallel delivery, its dma_memcpy_nd transfers under serial delivery.
#
#   python3 check_bd_ids.py <overlay .prj dir> [...]
#
# Exits 1 if any BD violates the invariant or the BDs do not cover the payload.
import re
import struct
import sys


def check(prj, i, txt):
    seq = txt.split(f"@config_{i}(")[1].split("aie.runtime_sequence")[0]
    bds = []
    for chain in re.findall(r"dma_start_bd_chain_for @(\w+)\(", seq):
        body = txt.split(f"aie.bd_chain @{chain}(")[1].split("\n    }")[0]
        bds += [
            (int(o), int(n)) for o, n in re.findall(r"offset = (\d+) len = (\d+)", body)
        ]
    bds += [
        (int(o), int(n))
        for o, n in re.findall(
            r"dma_memcpy_nd\(%arg\d+\[0, 0, 0, (\d+)\]\[1, 1, 1, (\d+)\]", seq
        )
    ]

    raw = open(f"{prj}/full_elf_main_config_{i}.ctrlpkt.bin", "rb").read()
    words = struct.unpack(f"<{len(raw) // 4}I", raw)
    pkt_id = {}  # word offset of each packet header -> its packet id
    w = 0
    while w < len(words):
        pkt_id[w] = words[w] & 0x1F
        w += 2 + ((words[w + 1] >> 20) & 0x3) + 1
    if w != len(words):
        raise SystemExit(f"{prj}: packet walk overran the payload")

    bad = 0
    for off, n in bds:
        end = off + n
        ids = {pkt_id[k] for k in range(off, end) if k in pkt_id}
        if (
            off not in pkt_id
            or (end != len(words) and end not in pkt_id)
            or len(ids) != 1
        ):
            bad += 1
    covered = sum(n for _, n in bds)
    return len(bds), covered, len(words), bad


def main():
    ok = True
    for prj in sys.argv[1:]:
        txt = open(f"{prj}/ctrlpkt_to_dma.mlir").read()
        configs = sorted(int(n) for n in set(re.findall(r"@config_(\d+)\(", txt)))
        rows = [check(prj, i, txt) for i in configs]
        bad = sum(r[3] for r in rows)
        good = bad == 0 and all(r[1] == r[2] for r in rows)
        ok &= good
        print(
            f"{prj}: {len(configs)} configs, {sum(r[0] for r in rows)} BDs, "
            f"{bad} violations -> {'PASS' if good else 'FAIL'}"
        )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
