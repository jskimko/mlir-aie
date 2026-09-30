#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""X6 (P1-5) offline counts: a configuration's routing standalone against its routing under the pinned overlay.

  x6_routing.py <standalone input_physical.mlir> <overlay input_physical.mlir> [--devices a,b]

The standalone routing is the write32 fold's (no @ctrl_pkt_overlay device: each config device is routed alone); the
overlay routing is the ctrlpkt fold's (each config device routed around the resident overlay). Per config device
present in both (`aie.device(...) @<name>`, @ctrl_pkt_overlay excluded), from every aie.switchbox:
  hops        circuit connects (aie.connect<A : a, B : b>) per tile
  routes      channel-agnostic: per tile, the multiset of (source bundle, dest bundle) pairs of its connects;
              routes_removed / routes_added = pairs only standalone / only under the overlay (a real reroute)
  relabels    connects whose bundle pair matches across the two routings but whose channel indices differ (a
              channel renumbering, same route)
  tiles       switchboxes whose (channel-agnostic) route multiset differs
  rules       aie.rule entries: data (no is_ctrl_pkt_overlay) and overlay (is_ctrl_pkt_overlay); max_port = the most
              rules on one slave port (packet_rules block), i.e. the rule slots a port uses
  pkt_ids     distinct data packet ids routed (the value of every data rule): a leg that is circuit standalone and
              packet under the overlay adds one (auto-packetize), so legs packetized = overlay pkt_ids - standalone's
Prints one line per device and a TOTAL; the numbers are the same for every config of a design that differs only in
its core program (rung 18's configs), so the TOTAL divides evenly.

  x6_routing.py --trunk <overlay input_physical.mlir> [--devices a,b]

Rule slots (E1 revision 4 span counts, X.cap): per config device, for every shim column, the overlay rules on the
busiest slave port of its row-0 switchbox (the source trunk: every control packet the column's shim sources enters
the array there, and a span group's prefix leaves it for the other columns), and the tightest port of the device
(most rules, overlay and data, on one slave port) against the target model's SLOTS = 4 per slave port.
"""

import argparse
import collections
import re
import sys

DEV = re.compile(r"aie\.device\(\w+\)\s*@(\w+)\s*\{")
SBX = re.compile(r"aie\.switchbox\(%(\w+)\)\s*\{")
CONNECT = re.compile(r"aie\.connect<(\w+) : (\d+), (\w+) : (\d+)>")
RULES = re.compile(r"aie\.packet_rules\((\w+ : \d+)\)\s*\{(.*?)\n\s*\} loc", re.S)
RULE = re.compile(r"aie\.rule\((\d+), (\d+), %\w+\)( \{is_ctrl_pkt_overlay\})?")
TILE = re.compile(r"_(\d+)_(\d+)$")
SLOTS = 4  # AIETargetModel getNumSlaveSlots (npu1, npu2): packet-rule slots per stream-switch slave port


def devices(text):
    """{device name: its text} for every named device."""
    ms = list(DEV.finditer(text))
    return {
        m.group(1): text[
            m.start() : ms[i + 1].start() if i + 1 < len(ms) else len(text)
        ]
        for i, m in enumerate(ms)
    }


def switchboxes(dev):
    """{tile: body} of every switchbox (a body runs to the next switchbox or the device's end)."""
    ms = list(SBX.finditer(dev))
    return {
        m.group(1): dev[m.end() : ms[i + 1].start() if i + 1 < len(ms) else len(dev)]
        for i, m in enumerate(ms)
    }


def summary(dev):
    sb = switchboxes(dev)
    conns = {t: set(CONNECT.findall(b)) for t, b in sb.items()}
    data = ctrl = max_port = 0
    ids = set()
    for b in sb.values():
        for _port, body in RULES.findall(b):
            rs = RULE.findall(body)
            max_port = max(max_port, len(rs))
            for mask, val, ov in rs:
                if ov:
                    ctrl += 1
                else:
                    data += 1
                    ids.add(int(val))
    return {
        "conns": conns,
        "data_rules": data,
        "ctrl_rules": ctrl,
        "max_port": max_port,
        "pkt_ids": ids,
    }


def port_rules(dev):
    """{(col, row, slave port): (overlay rules, data rules)} over every packet_rules block."""
    out = {}
    for t, b in switchboxes(dev).items():
        col, row = map(int, TILE.search(t).groups())
        for port, body in RULES.findall(b):
            rs = RULE.findall(body)
            ov = sum(1 for r in rs if r[2])
            out[(col, row, port)] = (ov, len(rs) - ov)
    return out


def shim_trunks(dev):
    """{shim column: (port, overlay rules, data rules)} of the busiest (most overlay rules) row-0 slave port."""
    best = {}
    for (col, row, port), (ov, da) in sorted(port_rules(dev).items()):
        if row == 0 and (col not in best or ov > best[col][1]):
            best[col] = (port, ov, da)
    return best


def tightest(dev):
    """((col, row, port), rules) of the slave port with the most rules (overlay + data); first on ties."""
    pr = sorted(port_rules(dev).items())
    k, (ov, da) = max(pr, key=lambda kv: sum(kv[1]))
    return k, ov + da


def trunk_report(path, only=None):
    D = devices(open(path).read())
    names = [n for n in D if n != "ctrl_pkt_overlay" and (not only or n in only)]
    lines = []
    for n in names:
        tr = shim_trunks(D[n])
        (c, r, p), m = tightest(D[n])
        lines.append(
            f"{n} trunk "
            + " ".join(f"col{k}={v[1]}" for k, v in sorted(tr.items()))
            + f" tightest={m}/{SLOTS} at ({c},{r}) {p}"
        )
    return "\n".join(lines) + "\n"


def route_diff(a, b):
    """(removed, added, relabels) between two tiles' connect sets: removed/added at the bundle level (channel
    indices ignored), relabels = bundle-level matches that are not the identical connect.
    """
    ca = collections.Counter((x[0], x[2]) for x in a)
    cb = collections.Counter((x[0], x[2]) for x in b)
    removed, added = sum((ca - cb).values()), sum((cb - ca).values())
    matched = sum((ca & cb).values())
    return removed, added, matched - len(a & b)


def compare(sa, ov):
    tiles = set(sa["conns"]) | set(ov["conns"])
    rem = add = rel = nt = 0
    for t in tiles:
        r, a, l = route_diff(sa["conns"].get(t, set()), ov["conns"].get(t, set()))
        rem, add, rel, nt = rem + r, add + a, rel + l, nt + (r + a > 0)
    return {
        "hops_sa": sum(len(v) for v in sa["conns"].values()),
        "hops_ov": sum(len(v) for v in ov["conns"].values()),
        "routes_removed": rem,
        "routes_added": add,
        "relabels": rel,
        "tiles_rerouted": nt,
        "data_rules_sa": sa["data_rules"],
        "data_rules_ov": ov["data_rules"],
        "ctrl_rules_ov": ov["ctrl_rules"],
        "max_port_rules_ov": ov["max_port"],
        "legs_packetized": len(ov["pkt_ids"]) - len(sa["pkt_ids"]),
    }


KEYS = [
    "hops_sa",
    "hops_ov",
    "routes_removed",
    "routes_added",
    "relabels",
    "tiles_rerouted",
    "data_rules_sa",
    "data_rules_ov",
    "ctrl_rules_ov",
    "max_port_rules_ov",
    "legs_packetized",
]


def run(sa_path, ov_path, only=None):
    A, B = devices(open(sa_path).read()), devices(open(ov_path).read())
    names = [
        n for n in A if n in B and n != "ctrl_pkt_overlay" and (not only or n in only)
    ]
    if not names:
        raise SystemExit("no config device in both files")
    lines = ["device " + " ".join(KEYS)]
    tot = dict.fromkeys(KEYS, 0)
    for n in names:
        c = compare(summary(A[n]), summary(B[n]))
        lines.append(n + " " + " ".join(str(c[k]) for k in KEYS))
        for k in KEYS:
            tot[k] = max(tot[k], c[k]) if k == "max_port_rules_ov" else tot[k] + c[k]
    lines.append(
        "TOTAL "
        + " ".join(str(tot[k]) for k in KEYS)
        + f"  (devices={len(names)}; max_port is a max)"
    )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("standalone", nargs="?")
    ap.add_argument("overlay")
    ap.add_argument("--devices")
    ap.add_argument(
        "--trunk",
        action="store_true",
        help="rule slots per shim trunk of the overlay routing",
    )
    a = ap.parse_args()
    only = a.devices.split(",") if a.devices else None
    if not a.trunk and a.standalone is None:
        ap.error("two paths (standalone overlay), or --trunk <overlay>")
    if a.trunk:
        print(trunk_report(a.overlay, only), end="")
    else:
        print(run(a.standalone, a.overlay, only), end="")
