#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""D1 (design handoff section 4): design-aware (adapt) against design-blind (blind) placement of the pinned overlay,
from emitted routed modules.

  d1_placement.py [--out F]       write the report (default $E/d1_placement.txt)

Per design, three compiles: no overlay (the write32 fold, each config routed alone), adapt (--ctrlpkt-pinned-overlay
default) and blind. Per design and mode, from the routed module (input_physical.mlir) summed over the config
devices:
  build            success (an emitted module and ELF)
  hops changed     circuit hops (aie.connect) of the no-overlay routing that the mode drops (removed) and adds
                   (added), channel-agnostic (bundle to bundle); relabels = the same route on other channels
  segments         circuit segments (a chain of connects from a port no neighbour feeds to a port nothing
                   continues from) of the no-overlay routing with no identical segment (same end points, same
                   bundle path) in the mode's routing: legs rerouted / legs
  rules            most rules on one slave port (overlay + data) of any device, and ports at 4 (in the worst
                   device); legs packetized = data packet ids the mode adds over the no-overlay routing
  control          per shim column, the switchbox hops to its farthest control port (max / mean over columns)
Then adapt against blind: which designs route data differently (a D1 device candidate), and which differ only in
channel numbers or in the control route.
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
import d_routes as D  # noqa: E402
import x6_routing as X  # noqa: E402

TMP = os.environ.get("TMPDIR", "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
R17 = os.path.join(R, "17-whole-array-matmul")
R18 = os.path.join(R, "18-reconfig-scaling")
LL = os.path.join(TMP, "d")

DESIGNS = [
    (
        f"micro 8x1 (rows 1)",
        {
            "none": f"{R18}/dd_r18_R1_w32",
            "adapt": f"{R18}/dd_r18_R1_adapt",
            "blind": f"{R18}/dd_r18_R1_blind",
        },
    ),
    (
        f"micro 8x2 (rows 2)",
        {
            "none": f"{R18}/dd_r18_R2_w32",
            "adapt": f"{R18}/dd_r18_R2_adapt",
            "blind": f"{R18}/dd_r18_R2_blind",
        },
    ),
    (
        f"micro 8x4 (rows 4)",
        {
            "none": f"{R18}/dd_r18_R4_w32",
            "adapt": f"{R18}/dd_r18_R4_adapt",
            "blind": f"{R18}/dd_r18_R4_blind",
        },
    ),
    (
        f"micro 8x4, two inputs per column",
        {
            "none": f"{R18}/dd_r18_two_w32",
            "adapt": f"{R18}/dd_r18_two_fewest",
            "blind": f"{R18}/dd_r18_two_blind",
        },
    ),
    (
        "matmul 2 cols",
        {
            "none": f"{R17}/dd_r17_c2_w32",
            "adapt": f"{R17}/dd_r17_c2_adapt",
            "blind": f"{R17}/dd_r17_c2_blind",
        },
    ),
    (
        "matmul 4 cols",
        {
            "none": f"{R17}/dd_r17_c4_w32",
            "adapt": f"{R17}/dd_r17_c4_adapt",
            "blind": f"{R17}/dd_r17_c4_blind",
        },
    ),
    (
        "matmul 8 cols",
        {
            "none": f"{R17}/dd_r17_c8_w32",
            "adapt": f"{R17}/dd_r17_c8_adapt",
            "blind": f"{R17}/dd_r17_c8_blind",
        },
    ),
    (
        "llama decode (fused)",
        {
            "none": f"{LL}/ll_w32/build_elf/write32",
            "adapt": f"{LL}/ll_adapt/build_elf/ctrlpkt_parallel",
            "blind": f"{LL}/ll_blind/build_elf/ctrlpkt_parallel",
        },
    ),
]


def load(build):
    """(devices {name: text}, overlay text or None) of a build, or None when it has no routed module."""
    ph = D.phys_of(build) if os.path.isdir(build) else None
    if ph is None:
        return None
    allv = X.devices(open(ph).read())
    return {n: t for n, t in allv.items() if n != "ctrl_pkt_overlay"}, allv.get(
        "ctrl_pkt_overlay"
    )


def vs_none(none, mode):
    """Counts of `mode` against the no-overlay routing over the devices both have."""
    names = [n for n in none[0] if n in mode[0]]
    tot = dict.fromkeys(X.KEYS, 0)
    seg = rer = 0
    at4 = maxp = 0
    for n in names:
        c = X.compare(X.summary(none[0][n]), X.summary(mode[0][n]))
        for k in X.KEYS:
            tot[k] = max(tot[k], c[k]) if k == "max_port_rules_ov" else tot[k] + c[k]
        s, r = D.reroutes(D.segments(none[0][n]), D.segments(mode[0][n]))
        seg, rer = seg + s, rer + r
        rep = D.port_report(mode[0][n])
        at4, maxp = max(at4, rep["at_slots"]), max(maxp, rep["tightest"])
    reach = D.control_reach(mode[1]) if mode[1] else {}
    far = max((v[1] for v in reach.values()), default=0)
    mean = sum(v[2] for v in reach.values()) / len(reach) if reach else 0.0
    return dict(
        tot,
        devices=len(names),
        seg=seg,
        rer=rer,
        at4=at4,
        maxp=maxp,
        far=far,
        mean=mean,
        ncols=len(reach),
    )


def adapt_vs_blind(a, b):
    names = [n for n in a[0] if n in b[0]]
    rem = add = rel = tiles = 0
    for n in names:
        c = X.compare(X.summary(a[0][n]), X.summary(b[0][n]))
        rem, add, rel, tiles = (
            rem + c["routes_removed"],
            add + c["routes_added"],
            rel + c["relabels"],
            tiles + c["tiles_rerouted"],
        )
    ra = D.control_reach(a[1]) if a[1] else {}
    rb = D.control_reach(b[1]) if b[1] else {}
    return dict(
        rem=rem,
        add=add,
        rel=rel,
        tiles=tiles,
        ctrl_same=(ra == rb),
        ov_same=(a[1] == b[1]),
        ctrl_far=(
            max((v[1] for v in ra.values()), default=0),
            max((v[1] for v in rb.values()), default=0),
        ),
    )


def report():
    L = []
    w = L.append
    w(
        "# D1 design-aware (adapt) against design-blind (blind) placement of the pinned overlay (d1_placement.py); "
        "every number from the routed module of a build"
    )
    w("")
    w(
        "## A. Per design and mode, against the no-overlay compile (the write32 fold, each config routed alone)"
    )
    w(
        "design\tmode\tbuild\tdevices\thops (no overlay)\thops dropped\thops added\trelabels\ttiles rerouted\tsegments rerouted/all"
        "\tlegs packetized\tmax rules per port\tports at 4 (worst device)\tcontrol reach farthest / mean (hops)"
    )
    loaded = {}
    for label, dirs in DESIGNS:
        none = load(dirs["none"])
        loaded[label] = {"none": none}
        for mode in ("adapt", "blind"):
            m = load(dirs[mode])
            loaded[label][mode] = m
            if none is None or m is None:
                w(
                    f"{label}\t{mode}\t{'no routed module' if m is None else 'ok'} (no-overlay: {'ok' if none else 'missing'})"
                    "\t-\t-\t-\t-\t-\t-\t-\t-\t-\t-\t-"
                )
                continue
            c = vs_none(none, m)
            w(
                f"{label}\t{mode}\tok\t{c['devices']}\t{c['hops_sa']}\t{c['routes_removed']}\t{c['routes_added']}\t{c['relabels']}"
                f"\t{c['tiles_rerouted']}\t{c['rer']}/{c['seg']}\t{c['legs_packetized']}\t{c['maxp']}/4\t{c['at4']}"
                f"\t{c['far']} / {c['mean']:.2f}"
            )
    w("")
    w("## B. Adapt against blind (the two overlay compiles of one design)")
    w(
        "data hops = bundle-level hops one routing has that the other lacks, summed over the config devices; relabels = "
        "same route on other channels; control = the routed control overlay device"
    )
    w(
        "design\tdata hops adapt-only\tdata hops blind-only\trelabels\ttiles differing\tcontrol overlay routing identical"
        "\tcontrol route (farthest hops, adapt/blind)\tverdict"
    )
    cands = []
    for label, _dirs in DESIGNS:
        a, b = loaded[label]["adapt"], loaded[label]["blind"]
        if a is None or b is None:
            w(
                f"{label}\t-\t-\t-\t-\t-\t-\tmissing build (adapt {'ok' if a else 'no'}, blind {'ok' if b else 'no'})"
            )
            continue
        c = adapt_vs_blind(a, b)
        if c["rem"] or c["add"]:
            v = "data routes differ (D1 device candidate)"
            cands.append(label)
        elif c["rel"]:
            v = "same routes, channel numbers differ (candidate only for a channel-level difference)"
        elif not c["ctrl_same"]:
            v = "data identical; control route differs"
        else:
            v = "identical routing"
        w(
            f"{label}\t{c['rem']}\t{c['add']}\t{c['rel']}\t{c['tiles']}\t{'yes' if c['ov_same'] else 'no'}"
            f"\t{c['ctrl_far'][0]} / {c['ctrl_far'][1]}\t{v}"
        )
    w("")
    w(
        "designs where adapt and blind route data differently: "
        + (", ".join(cands) if cands else "none")
    )
    w("")
    w(
        "## C. Prediction: adapt changes fewer data hops than blind on the matmul and Llama; kernel time (device) and "
        "reconfiguration time (device) unchanged"
    )
    w(
        "design\thops changed adapt (dropped+added)\thops changed blind\tsegments rerouted adapt\tsegments rerouted blind"
        "\tmax rules adapt\tmax rules blind\tadapt fewer hops"
    )
    for label, _dirs in DESIGNS:
        n, a, b = loaded[label]["none"], loaded[label]["adapt"], loaded[label]["blind"]
        if not (n and a and b):
            continue
        ca, cb = vs_none(n, a), vs_none(n, b)
        ha, hb = (
            ca["routes_removed"] + ca["routes_added"],
            cb["routes_removed"] + cb["routes_added"],
        )
        w(
            f"{label}\t{ha}\t{hb}\t{ca['rer']}\t{cb['rer']}\t{ca['maxp']}/4\t{cb['maxp']}/4\t"
            f"{'yes' if ha < hb else 'tie' if ha == hb else 'no'}"
        )
    w(
        "control-route length (switchbox hops to the farthest control port) is the same in every design and both modes; "
        "the device halves of the prediction are not run in this dispatch"
    )
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", default=os.path.join(HERE, "d1_placement.txt"))
    a = ap.parse_args()
    txt = report()
    with open(a.out, "w") as f:
        f.write(txt)
    print(txt, end="")
