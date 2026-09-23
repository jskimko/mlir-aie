#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# extra.py <sorted> <nat> [--off]: (a) does sort change global order / per-tile order;
# (b) hoist-safety of order-free common writes; (c) within-tile redundant rewrites.
import sys, collections
from segs import parse, phases, groups_of, prefix_len, words

s, n = sys.argv[1], sys.argv[2]
off = "--off" in sys.argv
tiles, S = parse(s)
_, N = parse(n)
glob_diff = sum(1 for k in S if [x[1:] for x in S[k]] != [x[1:] for x in N[k]])
groups = groups_of(tiles, off)
unsafe = safe = dup = dupw = 0
# natural order: is each tile's run contiguous? count tile switches
sw_nat = sum(
    sum(1 for a, b in zip(N[k], N[k][1:]) if (a[1] >> 20) != (b[1] >> 20)) for k in N
)
sw_sort = sum(
    sum(1 for a, b in zip(S[k], S[k][1:]) if (a[1] >> 20) != (b[1] >> 20)) for k in S
)
for k, pk in S.items():
    for mem in groups.values():
        ph = phases(pk, mem)
        for p in ("cfg", "tdn"):
            st = [ph[m][p] for m in mem]
            if not any(st):
                continue
            q = prefix_len(st)
            res = [x[q:] for x in st]
            ms = collections.Counter(res[0])
            for r in res[1:]:
                ms &= collections.Counter(r)
            for w in ms:
                # safe iff in every member no other write to w's offset with different data
                ok = all(all(x[1] != w[1] or x == w for x in r) for r in res)
                if ok:
                    safe += ms[w]
                else:
                    unsafe += ms[w]
            for x in st:
                last = {}
                for w in x:
                    if last.get(w[1]) == w[2]:
                        dup += 1
                        dupw += words(w)
                    last[w[1]] = w[2]
print(
    f"seqs whose global order the sort changes: {glob_diff}/{len(S)}; tile switches nat={sw_nat} sorted={sw_sort}"
)
print(
    f"order-free common residual writes: commute-safe={safe} unsafe(same offset rewritten)={unsafe}"
)
print(
    f"within-tile redundant rewrites (same off+data as that off's last write), group tiles: {dup} pkts {dupw} words"
)
