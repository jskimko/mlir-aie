#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Shared counts for the design-handoff ablations D1 (placement), D2 (leg choice) and D3 (single hop).

Every number comes from an emitted routed module (input_physical.mlir), never from the pass source:

  phys_of(build)       the routed module of a build dir (rung .prj, or a fused-op .mlir.d)
  ports(dev)           per slave port of a device: overlay rules, data rules (x6_routing.port_rules)
  port_report(dev)     the rule budget of one design device: the busiest port, how many ports sit at
                       SLOTS = 4, the busiest shim (row 0) port and memtile (row 1) South port, and the same
                       over the ports that carry a data (packetized) rule
  packet_legs(dev)     the shim MM2S allocations that carry a packet id: the packetized data legs
  segments(dev)        the circuit segments of a device: a maximal chain of aie.connect from a port no
                       neighbour feeds to a port nothing continues from; keyed by its end points, valued by
                       its bundle-level path (channel numbers dropped)
  reroutes(sa, other)  segments of `sa` whose end-point key has no identical path in `other`
  control_reach(ov)    per shim column, the switchbox hops from the shim to its farthest control port
                       (TileControl master), walking the routed overlay device's control rules and masters
"""

import collections
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x6_routing as X  # noqa: E402

SLOTS = X.SLOTS
CONNECT = X.CONNECT
SHIMALLOC = re.compile(
    r"aie\.shim_dma_allocation @(\w+)\(%\w*shim\w*?_(\d+)_0, MM2S, (\d+)(?:, <pkt_type = \d+, pkt_id = (\d+)>)?\)"
)
AMSEL = re.compile(r"%(\w+) = aie\.amsel<\d+> \(\d+\)")
MASTER = re.compile(r"%(\w+) = aie\.masterset\((\w+) : (\d+), %(\w+)\)")
PRULES = re.compile(r"aie\.packet_rules\((\w+) : (\d+)\)\s*\{(.*?)\n\s*\}", re.S)
RULEVAR = re.compile(r"aie\.rule\(\d+, \d+, %(\w+)\)")
OPP = {"North": "South", "South": "North", "East": "West", "West": "East"}
STEP = {"North": (0, 1), "South": (0, -1), "East": (1, 0), "West": (-1, 0)}


def phys_of(build):
    for pat in (
        "*.prj/input_physical.mlir",
        "fused_op_fused.mlir.d/input_physical.mlir",
        "prj/input_physical.mlir",
    ):
        g = sorted(glob.glob(os.path.join(build, pat)))
        if g:
            return g[0]
    return None


def design_devices(text):
    """{name: text} of every config device (the overlay device excluded)."""
    return {n: d for n, d in X.devices(text).items() if n != "ctrl_pkt_overlay"}


def port_report(dev):
    """The rule budget of one device. A port is `packetized` when it carries at least one data rule."""
    pr = X.port_rules(dev)
    tot = {k: o + d for k, (o, d) in pr.items()}
    pk = {k: t for k, t in tot.items() if pr[k][1] > 0}

    def mx(pred, src):
        return max([v for k, v in src.items() if pred(k)], default=0)

    top = max(tot.values(), default=0)
    return {
        "tightest": top,
        "tightest_ports": sum(1 for v in tot.values() if v == top and top > 0),
        "tightest_packetized_ports": sum(
            1 for k, v in tot.items() if v == top and top > 0 and pr[k][1] > 0
        ),
        "at_slots": sum(1 for v in tot.values() if v >= SLOTS),
        "shim_max": mx(lambda k: k[1] == 0, tot),
        "memtile_south_max": mx(lambda k: k[1] == 1 and k[2].startswith("South"), tot),
        "shim_pkt_max": mx(lambda k: k[1] == 0, pk),
        "memtile_south_pkt_max": mx(
            lambda k: k[1] == 1 and k[2].startswith("South"), pk
        ),
        "data_rule_ports": len(pk),
    }


def packet_legs(dev):
    """[(alloc name, column, channel, packet id)] of the data legs packetized in a device (the control
    allocations of the overlay, ctrlpkt_*, are not data legs)."""
    return [
        (m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)))
        for m in SHIMALLOC.finditer(dev)
        if m.group(4) is not None and not m.group(1).startswith("ctrlpkt")
    ]


def _tile_rc(t):
    return tuple(map(int, X.TILE.search(t).groups()))


def segments(dev):
    """{(start tile, start bundle, end tile, end bundle): Counter of bundle-level paths}."""
    sb = X.switchboxes(dev)
    conn = collections.defaultdict(
        list
    )  # (rc, in bundle, in channel) -> [(out bundle, out channel)]
    for t, b in sb.items():
        rc = _tile_rc(t)
        for a, i, o, j in CONNECT.findall(b):
            conn[(rc, a, int(i))].append((o, int(j)))
    fed = set()
    for (rc, a, i), outs in conn.items():
        for o, j in outs:
            if o in STEP:
                dc, dr = STEP[o]
                fed.add(((rc[0] + dc, rc[1] + dr), OPP[o], j))
    out = collections.defaultdict(collections.Counter)

    def walk(rc, a, i, path, start):
        for o, j in conn[(rc, a, i)]:
            p = path + ((a, o),)
            if o in STEP:
                dc, dr = STEP[o]
                nxt = ((rc[0] + dc, rc[1] + dr), OPP[o], j)
                if nxt in conn:
                    walk(nxt[0], nxt[1], nxt[2], p, start)
                    continue
            out[(start[0], start[1], rc, o)][p] += 1

    for rc, a, i in sorted(conn):
        if (rc, a, i) not in fed:
            walk(rc, a, i, (), (rc, a))
    return dict(out)


def reroutes(sa, other):
    """(segments of `sa`, of them rerouted): a segment is rerouted when `other` has no segment with its end
    points and the same bundle-level path."""
    total = rer = 0
    for k, c in sa.items():
        total += sum(c.values())
        rer += sum((c - other.get(k, collections.Counter())).values())
    return total, rer


def control_reach(ov):
    """{shim column: (control ports reached, farthest hop count, mean hop count)} over the routed overlay device.
    A hop is one switchbox; the shim's own switchbox is hop 1. Control is every rule flagged is_ctrl_pkt_overlay.
    """
    sb = X.switchboxes(ov)
    rules = {}  # (rc, slave bundle, channel) -> [amsel var]
    masters = collections.defaultdict(list)  # (rc, amsel var) -> [(bundle, channel)]
    for t, b in sb.items():
        rc = _tile_rc(t)
        for var, bun, ch, am in MASTER.findall(b):
            masters[(rc, am)].append((bun, int(ch)))
        for bun, ch, body in PRULES.findall(b):
            rules[(rc, bun, int(ch))] = RULEVAR.findall(body)
    res = {}
    for rc, bun, ch in sorted(rules):
        if rc[1] != 0 or bun != "South":
            continue
        dists = []
        seen = set()

        def walk(r, b, c, d):
            if (r, b, c) in seen:
                return
            seen.add((r, b, c))
            for am in rules.get((r, b, c), []):
                for mb, mc in masters.get((r, am), []):
                    if mb == "TileControl":
                        dists.append(d)
                    elif mb in STEP:
                        dc, dr = STEP[mb]
                        walk((r[0] + dc, r[1] + dr), OPP[mb], mc, d + 1)

        walk(rc, bun, ch, 1)
        if dists:
            old = res.get(rc[0])
            n = len(dists)
            res[rc[0]] = (
                (n, max(dists), sum(dists) / n)
                if old is None
                else (
                    old[0] + n,
                    max(old[1], max(dists)),
                    (old[2] * old[0] + sum(dists)) / (old[0] + n),
                )
            )
    return res
