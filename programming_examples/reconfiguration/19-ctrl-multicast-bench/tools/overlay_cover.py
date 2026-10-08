#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Control-overlay coverage check of a built ctrlpkt overlay's .prj: every tile that
# any emitted control packet writes, in every entry's stream (configuration,
# enable, teardown: ctrlpkt_expanded_seq_*.mlir), must be a tile whose TileControl
# port the routed @ctrl_pkt_overlay delivers to (sbx_model.Device.reach over its
# flows, as reach.py reads them). A written tile the overlay does not reach is
# UNREACHED: its packets would be configured by the design yet undeliverable in
# band. Also reports the columns the configuration devices place resources in
# (core, DMA, lock, buffer, shim allocation) against the columns the packets
# write, so a router spill into an unplaced column is visible.
#   python3 overlay_cover.py <prj> [--overlay <prj>]   rc 0 = every written tile is reached
# --overlay reads the routed overlay from another build of the same tiles (the overlay depends only on the
# tiles the designs place): used to check a design's packets against the overlay a build without a spill
# column's coverage would have.

import glob
import re
import sys

import sbx_model

OVERLAY = "ctrl_pkt_overlay"
PLACED = re.compile(
    r"aie\.(?:core|mem|memtile_dma|lock|buffer|shim_dma_allocation(?! @ctrlpkt_))\b[^\n]*?\(\s*(?:@\w+\s*\(\s*)?(%[\w.]+)"
)
TILE = re.compile(r"(%[\w.]+) = aie\.tile\((\d+), (\d+)\)")


def written(prj):
    """{(col, row)} of every control packet of every entry stream."""
    out = set()
    for f in glob.glob(f"{prj}/ctrlpkt_expanded_seq_*.mlir"):
        for m in re.finditer(r"aiex\.control_packet \{address = (\d+) : ui32", open(f).read()):
            a = int(m.group(1))
            out.add((a >> 25, (a >> 20) & 0x1F))
    return out


def reached(text):
    """{(col, row)} whose TileControl port the routed overlay delivers to, and the problems seen."""
    dev = sbx_model.Device(text, OVERLAY)
    got, problems = set(), []
    for src, pid in dev.flows:
        ports, probs = dev.reach(src, pid)
        problems += probs
        got |= {(c, r) for c, r, b, _ in ports if b == "TileControl"}
    return got, problems


def placed_columns(text):
    cols = set()
    for h in re.finditer(r"aie\.device\(npu2(?:_\dcol)?\)( @(\w+))? \{", text):
        if h.group(2) == OVERLAY:
            continue
        seg = sbx_model.device_segment(text, h.group(2))
        tiles = {m.group(1): int(m.group(2)) for m in TILE.finditer(seg)}
        cols |= {tiles[m.group(1)] for m in PLACED.finditer(seg) if m.group(1) in tiles}
    return cols


def main():
    args = sys.argv[1:]
    overlay = None
    if "--overlay" in args:
        i = args.index("--overlay")
        overlay = args[i + 1]
        del args[i:i + 2]
    (prj,) = args
    text = open(f"{prj}/input_physical.mlir").read()
    w = written(prj)
    if not w:
        print(f"{prj}: no control packets found (not a ctrlpkt overlay build?)")
        sys.exit(2)
    r, problems = reached(open(f"{overlay or prj}/input_physical.mlir").read())
    miss = sorted(w - r)
    wcols, pcols = sorted({c for c, _ in w}), sorted(placed_columns(text))
    print(f"columns placed {pcols}, written {wcols}, overlay reaches {len(r)} tiles in columns "
          f"{sorted({c for c, _ in r})}")
    for p in sorted(set(problems)):
        print(f"overlay route problem: {p}")
    for t in miss:
        print(f"UNREACHED tile {t}")
    print(f"{prj}: {'PASS' if not miss else 'FAIL'} ({len(w)} written tiles, {len(miss)} unreached)")
    sys.exit(1 if miss else 0)


if __name__ == "__main__":
    main()
