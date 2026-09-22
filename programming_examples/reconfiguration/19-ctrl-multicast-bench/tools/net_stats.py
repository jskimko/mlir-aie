#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Routed control-overlay statistics for the resident @ctrl_pkt_overlay device:
#   - max packet rules on any slave port, and the ports at that max
#   - control channels used per inter-tile link direction (sum over tiles)
#   - the route of one id (the multicast spare): each switchbox, in-port -> out-ports
# python3 net_stats.py <input_physical.mlir> <spare id>
import re
import sys
from collections import Counter

s = open(sys.argv[1]).read()
spare = int(sys.argv[2])
seg = s[s.index("aie.device(npu2) @ctrl_pkt_overlay") :]
maxr, at = 0, []
chan = Counter()
route = []
for m in re.finditer(r"aie\.switchbox\(%(\w+)\)\s*\{(.*?)\n    \}", seg, re.S):
    tile, body = m.groups()
    masters = {}
    for ms in re.finditer(r"aie\.masterset\((\w+)\s*:\s*(\d+),\s*([^)]*)\)", body):
        if ms.group(1) in ("North", "South", "East", "West"):
            chan[ms.group(1)] += 1
        for am in re.findall(r"%(\w+)", ms.group(3)):
            masters.setdefault(am, []).append(f"{ms.group(1)}:{ms.group(2)}")
    parts = re.split(r"aie\.packet_rules\((\w+)\s*:\s*(\d+)\)", body)
    for k in range(1, len(parts), 3):
        port, ch, rules = parts[k], parts[k + 1], parts[k + 2].split("aie.masterset")[0]
        rl = re.findall(r"aie\.rule\((\d+),\s*(\d+),\s*%(\w+)\)", rules)
        n = len(rl)
        if n > maxr:
            maxr, at = n, []
        if n == maxr:
            at.append(f"{tile} {port}:{ch}")
        for mask, val, am in rl:
            if (spare & int(mask)) == int(val) and int(mask) == 31:
                route.append(f"  {tile:20s} {port}:{ch:2s} -> {masters.get(am)}")
print(f"max rules on a slave port: {maxr} at {len(at)} port(s): {', '.join(at[:6])}")
print(f"packet master channels by direction: {dict(chan)}")
print(f"route of id {spare} (exact rules only):")
print("\n".join(route))
