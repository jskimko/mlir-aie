#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# For one config's runtime sequence in ctrlpkt_to_dma.mlir: list each delivery
# step in order -- "push" (chain -> shim alloc, and the packet ids its BDs
# carry, read from the payload headers) and "await" -- so the phase barriers are
# visible.  python3 phase_order.py <prj> <config>
import re
import struct
import sys

prj, i = sys.argv[1], int(sys.argv[2])
txt = open(f"{prj}/ctrlpkt_to_dma.mlir").read()
seq = txt.split(f"@config_{i}(")[1].split("aie.runtime_sequence")[0]
raw = open(f"{prj}/full_elf_main_config_{i}.ctrlpkt.bin", "rb").read()
w = struct.unpack(f"<{len(raw) // 4}I", raw)
pid, k = {}, 0
while k < len(w):
    pid[k] = w[k] & 0x1F
    k += 2 + ((w[k + 1] >> 20) & 0x3) + 1
step = []
for m in re.finditer(
    r"dma_start_bd_chain_for @(\w+)\([^)]*\)[^@]*for\s+@(\w+)|dma_await_task", seq
):
    if m.group(1):
        body = txt.split(f"aie.bd_chain @{m.group(1)}(")[1].split("\n    }")[0]
        ids = [
            pid.get(int(o), "?")
            for o, _ in re.findall(r"offset = (\d+) len = (\d+)", body)
        ]
        step.append(f"push {m.group(2):26s} ids {ids}")
    else:
        if step and step[-1].startswith("await"):
            n = int(step[-1].split("x")[-1]) + 1
            step[-1] = f"await x{n}"
        else:
            step.append("await x1")
print("\n".join(step))
