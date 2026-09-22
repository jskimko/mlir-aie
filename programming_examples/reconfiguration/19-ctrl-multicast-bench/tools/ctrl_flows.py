#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# List delivery control flows (shim DMA -> TileControl) for core rows 2..5 in
# every device of an MLIR file: "device: flow-id  src -> dest(s)".
import re, sys

s = open(sys.argv[1]).read()
dev_re = re.compile(r"aie\.device\((\w+)\)\s*@(\w+)|aie\.device\((\w+)\)")
flow_re = re.compile(r"aie\.packet_flow\((\d+)\)\s*\{([^}]*)\}")
src_re = re.compile(r"aie\.packet_source\s*<\s*%(\w+)\s*,\s*(\w+)\s*:\s*(\d+)")
dst_re = re.compile(r"aie\.packet_dest\s*<\s*%(\w+)\s*,\s*(\w+)")
# split per device by position
starts = [
    (m.start(), m.group(2) or m.group(1) or m.group(3)) for m in dev_re.finditer(s)
]
starts.append((len(s), None))
for (a, name), (b, _) in zip(starts, starts[1:]):
    seg = s[a:b]
    rows = []
    for f in flow_re.finditer(seg):
        src = src_re.search(f.group(2))
        dsts = [d for d in dst_re.findall(f.group(2)) if d[1] == "TileControl"]
        core = [d[0] for d in dsts if re.match(r"tile_\d+_[2-5]$", d[0])]
        if src and src.group(2) == "DMA" and core:
            rows.append(
                f"  id {f.group(1):>2}  {src.group(1)} DMA:{src.group(3)} -> {', '.join(core)}"
            )
    if rows:
        print(f"{name}:")
        print("\n".join(sorted(set(rows))))
