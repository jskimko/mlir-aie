#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# In the resident @ctrl_pkt_overlay device, print every switchbox rule whose
# (mask, value) matches one of the given packet ids, and the master port(s)
# its amsel drives.  python3 route_ids.py <input_physical.mlir> id [id ...]
import re
import sys

s = open(sys.argv[1]).read()
ids = [int(x) for x in sys.argv[2:]]
seg = s[s.index("aie.device(npu2) @ctrl_pkt_overlay") :]
for m in re.finditer(r"aie\.switchbox\(%(\w+)\)\s*\{(.*?)\n    \}", seg, re.S):
    tile, body = m.groups()
    masters = {}
    for ms in re.finditer(r"aie\.masterset\((\w+)\s*:\s*(\d+),\s*([^)]*)\)", body):
        for am in re.findall(r"%(\w+)", ms.group(3)):
            masters.setdefault(am, []).append(f"{ms.group(1)}:{ms.group(2)}")
    # A rule carries an {is_ctrl_pkt_overlay} attribute, so a packet_rules
    # body runs to the next packet_rules block, not to the first '}'.
    parts = re.split(r"aie\.packet_rules\((\w+)\s*:\s*(\d+)\)", body)
    for k in range(1, len(parts), 3):
        port, chan, rules = parts[k], parts[k + 1], parts[k + 2]
        for r in re.finditer(r"aie\.rule\((\d+),\s*(\d+),\s*%(\w+)\)", rules):
            mask, val, am = int(r.group(1)), int(r.group(2)), r.group(3)
            hit = [i for i in ids if (i & mask) == (val & mask)]
            if hit:
                print(
                    f"{tile:20s} from {port}:{chan:2s} "
                    f"rule(mask {mask:2d}, val {val:2d}) ids {hit} -> {masters.get(am)}"
                )
