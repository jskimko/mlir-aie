#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Per config: each shim-parallel bd_chain's shim allocation and the packet id
# of every BD it carries (read from the shipped payload headers, as
# check_bd_ids.py walks them).  python3 chain_ids.py <prj> [config]
import re
import struct
import sys

prj = sys.argv[1]
txt = open(f"{prj}/ctrlpkt_to_dma.mlir").read()
cfgs = (
    [int(sys.argv[2])]
    if len(sys.argv) > 2
    else sorted(int(n) for n in set(re.findall(r"@config_(\d+)\(", txt)))
)
for i in cfgs:
    seq = txt.split(f"@config_{i}(")[1].split("aie.runtime_sequence")[0]
    raw = open(f"{prj}/full_elf_main_config_{i}.ctrlpkt.bin", "rb").read()
    words = struct.unpack(f"<{len(raw) // 4}I", raw)
    pkt_id, w = {}, 0
    while w < len(words):
        pkt_id[w] = words[w] & 0x1F
        w += 2 + ((words[w + 1] >> 20) & 0x3) + 1
    print(f"config {i}:")
    for chain, alloc in re.findall(
        r"dma_start_bd_chain_for @(\w+)\([^)]*\)[^@]*for\s+@(\w+)", seq
    ):
        body = txt.split(f"aie.bd_chain @{chain}(")[1].split("\n    }")[0]
        ids = [
            pkt_id.get(int(o), "?")
            for o, _ in re.findall(r"offset = (\d+) len = (\d+)", body)
        ]
        print(f"  {alloc:28s} BD ids {ids}")
