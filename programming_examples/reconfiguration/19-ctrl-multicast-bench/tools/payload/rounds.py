#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# rounds.py <sorted.mlir> [--off]: order-preserving multi-round structure. Greedy
# common subsequence of all members (iterated pairwise LCS), then each member's
# stream as an RLE of C (in the common subsequence) / U (unique), with block names.
import sys, collections, itertools
from segs import parse, phases, groups_of, common_subseq, block

tiles, S = parse(sys.argv[1])
g = groups_of(tiles, "--off" in sys.argv)


def mark(s, cs):
    j = 0
    out = []
    for w in s:
        if j < len(cs) and w == cs[j]:
            out.append("C")
            j += 1
        else:
            out.append("U")
    assert j == len(cs)
    return out


seen = set()
for k, pk in S.items():
    for mem in g.values():
        ph = phases(pk, mem)
        for p in ("cfg", "tdn"):
            st = [ph[m][p] for m in mem]
            if not any(st):
                continue
            cs = common_subseq(st)
            lines = []
            for m, s in zip(mem, st):
                mk = mark(s, cs)
                i = 0
                parts = []
                for c, grp in itertools.groupby(mk):
                    L = len(list(grp))
                    b = collections.Counter(
                        block((2 << 20) | s[x][1]).split()[1] for x in range(i, i + L)
                    )
                    parts.append(
                        f"{c}{L}[{','.join(f'{n}:{v}' for n, v in b.most_common())}]"
                    )
                    i += L
                lines.append(f"{m}: " + " ".join(parts))
            key = (p, tuple(l.split(": ", 1)[1] for l in lines))
            if key in seen:
                continue
            seen.add(key)
            print(
                f"{k} {p} common-subseq={len(cs)} rounds={sum(1 for c,_ in itertools.groupby(mark(st[0],cs)) if c=='C')}"
            )
            for l in lines:
                print("   ", l)
