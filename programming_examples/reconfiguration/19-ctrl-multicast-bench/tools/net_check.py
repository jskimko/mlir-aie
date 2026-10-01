#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Multicast net check of a built overlay (groups spec §4). A group is the
# member tiles sharing one ctrl_pkt_mcast_group spare and one source column
# (ctrl_pkt_mcast_src_col, else the member's own column). Its column range is
# the ctrl_pkt_span_groups range holding its members when the device carries
# that attribute, else its members' lowest to highest column. The spare is
# walked (sbx_model.Device.walk_all, masked rules included) from the source
# shim's control channel -- the ctrlpkt_to_dma.mlir allocation (on any device)
# in the source column whose pkt_id is the spare -- on every device of
# input_physical.mlir.
# Problems:
#   EW-ABOVE-SHIM  an East or West master for the spare above row 0
#   OUT-OF-RANGE   a hop of the spare at a tile outside the group's columns
#   walk problems  UNMATCHED, LOOP, DUPLICATE, ... as sbx_model reports them
#   python3 net_check.py <prj> [--range a-b]   rc 0 = PASS
# --range overrides the range of the one group the build has (a test hook).
import argparse
import re
import sys

import sbx_model

DEVICE = re.compile(r"aie\.device\(npu2(?:_\dcol)?\)( @(\w+))? \{")
STAMP = re.compile(
    r"aie\.tile\((\d+), (\d+)\) \{[^}]*ctrl_pkt_mcast_group = (\d+)"
    r"(?:[^}]*ctrl_pkt_mcast_src_col = (\d+))?"
)
SPAN_GROUPS = re.compile(r'ctrl_pkt_span_groups = "([^"]*)"')
ALLOC = re.compile(
    r"aie\.shim_dma_allocation @\w+\s*\(%\w*?_(\d+)_0, MM2S, (\d+), "
    r"<pkt_type = \d+, pkt_id = (\d+)>"
)


def parse_ranges(s):
    """'0-3/4/5-7' -> [(0, 3), (4, 4), (5, 7)]."""
    out = []
    for g in s.split("/"):
        a, _, b = g.partition("-")
        out.append((int(a), int(b or a)))
    return out


def groups(prj, override=None):
    """[(spare, src, lo, hi)], one per (spare, source column), sorted."""
    text = open(f"{prj}/input_physical.mlir").read()
    members = {}
    for m in STAMP.finditer(text):
        c, spare = int(m.group(1)), int(m.group(3))
        src = int(m.group(4)) if m.group(4) is not None else c
        members.setdefault((spare, src), set()).add(c)
    attr = SPAN_GROUPS.search(text)
    ranges = parse_ranges(attr.group(1)) if attr else None
    if override is not None:
        if len(members) != 1:
            raise SystemExit(f"--range needs exactly one group, found {len(members)}")
        ranges = [override]
    out = []
    for (spare, src), cols in sorted(members.items()):
        lo, hi = min(cols), max(cols)
        if ranges is not None:
            hit = [r for r in ranges if r[0] <= src <= r[1]]
            if len(hit) != 1:
                raise SystemExit(
                    f"spare {spare} source {src}: no one range in {ranges}"
                )
            lo, hi = hit[0]
        out.append((spare, src, lo, hi))
    return out


def source(prj, spare, src):
    """(col, MM2S channel) of the control allocation in column `src` carrying
    `spare`."""
    text = open(f"{prj}/ctrlpkt_to_dma.mlir").read()
    hits = sorted(
        {
            (int(m.group(1)), int(m.group(2)))
            for m in ALLOC.finditer(text)
            if int(m.group(1)) == src and int(m.group(3)) == spare
        }
    )
    if len(hits) != 1:
        raise SystemExit(f"spare {spare}: source allocations in column {src}: {hits}")
    return hits[0]


def check(text, name, spare, col, ch, lo, hi):
    dev = sbx_model.Device(text, name)
    tag = f"device @{name or 'main'} spare {spare}"
    tiles, hops, probs = dev.walk_all(col, ch, spare)
    bad = [f"{tag}: {p}" for p in probs]
    for c, r, _, _, am in hops:
        if not lo <= c <= hi:
            bad.append(f"OUT-OF-RANGE {tag} at ({c},{r})")
        for mb, mch in dev.masters.get((c, r, am), []):
            if mb in ("East", "West") and r > 0:
                bad.append(f"EW-ABOVE-SHIM {tag} at ({c},{r}) {mb}:{mch} row {r}")
    return len(hops), len(tiles), sorted(set(bad))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prj")
    ap.add_argument("--range", type=lambda s: parse_ranges(s)[0])
    a = ap.parse_args()
    text = open(f"{a.prj}/input_physical.mlir").read()
    names = [m.group(2) for m in DEVICE.finditer(text)]
    nbad = 0
    gs = groups(a.prj, a.range)
    for spare, src, lo, hi in gs:
        col, ch = source(a.prj, spare, src)
        for name in names:
            nh, nt, bad = check(text, name, spare, col, ch, lo, hi)
            nbad += len(bad)
            for b in bad:
                print(b)
            print(
                f"device @{name or 'main'} spare {spare} src ({col},DMA:{ch}) "
                f"cols {lo}-{hi}: {nh} hops, {nt} tiles, {len(bad)} problems"
            )
    if not gs:
        print("no multicast group stamps")
    print(f"{a.prj}: {'PASS' if not nbad else f'FAIL ({nbad} problems)'}")
    sys.exit(1 if nbad else 0)


if __name__ == "__main__":
    main()
