#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# drive.py <name> <expanded.sorted.mlir> [--off] [--nat nat.mlir] : compact per-design summary
import sys, collections

sys.argv_ = sys.argv
from segs import run, parse, words, fmt

name, path = sys.argv[1], sys.argv[2]
off = "--off" in sys.argv
v = "-v" in sys.argv
nat = sys.argv[sys.argv.index("--nat") + 1] if "--nat" in sys.argv else None
rows, groups, _ = run(path, off, nat, False)
tiles, seqs = parse(path)
whole = sum(2 + len(d) for pk in seqs.values() for _, _, _, d in pk)
T = collections.Counter()
segs = collections.Counter()
for r in rows:
    for k in ("tot_w", "today_w", "mr_save_w", "set_save_w", "pos_after"):
        T[k] += r[k]
    ph = r["label"].split()[-1]
    segs[(ph, r["seg"], r["n"], r["cs"], r["set"], str(r["div"]))] += 1
print(
    f"== {name}: groups={list(groups.values())} configs={len(seqs)} whole_payload_words={whole}"
)
for (ph, s, n, cs, st, dv), c in sorted(segs.items()):
    print(f"   {ph} n={n} x{c}: {s}   LCSresid={cs} setResid={st} div={dv}")
today_whole = whole - (T["tot_w"] - T["today_w"])
print(
    f"   group words pre-dedup={T['tot_w']} today={T['today_w']} | whole today={today_whole} | "
    f"multi-round extra save={T['mr_save_w']} ({100*T['mr_save_w']/today_whole:.1f}% of today's whole) | "
    f"order-free extra save={T['set_save_w']} ({100*T['set_save_w']/today_whole:.1f}%) | posC_after_div={T['pos_after']}"
)
if v:
    for r in rows:
        print(fmt(r))
