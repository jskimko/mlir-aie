#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Serial ctrlpkt lowering: every control dma_memcpy_nd on @ctrlpkt_col<C>_...
# must be followed by an npu.sync whose column operand (resolved through its
# arith.constant) is C, else the host waits on a channel with nothing in flight.
import re
import sys

s = open(sys.argv[1]).read()
consts = dict(re.findall(r"(%[\w]+) = arith\.constant (-?\d+) : i32", s))
pat = re.compile(
    r"dma_memcpy_nd\([^\n]*metadata = @ctrlpkt_col(\d+)_mm2s_chan\d"
    r"|npu\.sync\((%[\w]+)"
)
pairs = bad = 0
last = None
for m in pat.finditer(s):
    if m.group(1) is not None:
        last = m.group(1)
    elif last is not None:
        pairs += 1
        col = consts.get(m.group(2))
        if col != last:
            bad += 1
            print(f"  mismatch: transfer on col {last}, sync on col {col}")
        last = None
print(f"transfer->sync pairs {pairs}, column mismatches {bad}")
