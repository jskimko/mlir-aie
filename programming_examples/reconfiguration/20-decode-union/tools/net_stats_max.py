#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Parse a `net_stats.py <input_physical.mlir> 0 --all` log: --all prints one
# "max rules on a slave port" line PER aie.device in the file, in the file's
# declaration order (the union's fold order -- for a decode union that is
# whichever class's config comes first, NOT the ctrl_pkt_overlay). A bare
# `grep -m1` therefore reads only the FIRST device's number, not the true
# maximum across the whole union. This recomputes the true global max and
# the (deduplicated) tile/port labels that reach it.
import re
import sys

text = open(sys.argv[1]).read()
best = -1
hot = []
for m in re.finditer(
    r"device @(\S+): max rules on a slave port: (\d+) at \d+ port\(s\): (.*)", text
):
    dev, n, ports = m.group(1), int(m.group(2)), m.group(3)
    labels = [p.strip() for p in ports.split(",") if p.strip()]
    if n > best:
        best, hot = n, list(labels)
    elif n == best:
        for lbl in labels:
            if lbl not in hot:
                hot.append(lbl)
print(best, ",".join(hot) if hot else "-")
