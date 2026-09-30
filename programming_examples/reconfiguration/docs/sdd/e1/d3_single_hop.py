#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""D3 (design handoff section 5): the single-hop segment, offline. Does the conservative wormhole check flag a bare
shim -> core packet leg that the memtile relay avoids?

  d3_single_hop.py [--out F]      write the report (default $E/d3_single_hop.txt)

Vehicle: rung 18 with TWO_INPUTS=1: per column two shim ingress legs (a, b), each broadcast straight from the shim to
the column's cores (a single-hop shim -> core leg), so the auto-packetized leg is the case the pass's relay exists
for. Per build (COLS 2, 4, 8; both delivery schedules, PARALLEL=1 shim-parallel and PARALLEL=0 serial):
  relay   the default: the packetized leg is confined to the shim -> memtile hop, a circuit memtile -> core relay
  bare    --ctrlpkt-probe-no-relay: the packetized leg stays a packet leg from the shim to the cores
Per build, from the routed module: the data packet flows by destination (memtile, core) and the memtile relay
allocations, then 19-ctrl-multicast-bench/tools/wormhole.py over the .prj: the worms of each epoch (control worms, the
always-in-flight packet DATA flows, completion-token legs) against the (switchbox, arbiter) resources they hold, a
cycle closed by a control worm is a finding. The check finds a cycle or none: it is conservative (it ignores acquisition order), and a result of no cycle does not rule out a deadlock.
"""

import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
import d_routes as D  # noqa: E402
import x6_routing as X  # noqa: E402

R18 = os.path.join(R, "18-reconfig-scaling")
WORMHOLE = os.path.join(R, "19-ctrl-multicast-bench", "tools", "wormhole.py")
FLOW = re.compile(r"aie\.packet_flow\((\d+)\)\s*\{(.*?)\n\s*\}", re.S)
SRC = re.compile(r"aie\.packet_source<%(\w+), (\w+) : (\d+)>")
DST = re.compile(r"aie\.packet_dest<%(\w+), (\w+) : (\d+)>")


def kind(t):
    return "shim" if "shim" in t else "memtile" if "mem_tile" in t else "core"


def data_flows(dev):
    """[(id, source kind, [dest kinds])] of the packet flows of a device that are not control (no TileControl
    destination): the packetized data legs."""
    out = []
    for m in FLOW.finditer(dev):
        body = m.group(2)
        ds = DST.findall(body)
        if any(b == "TileControl" for _t, b, _c in ds):
            continue
        s = SRC.findall(body)
        out.append(
            (
                int(m.group(1)),
                kind(s[0][0]) if s else "?",
                [kind(t) for t, _b, _c in ds],
            )
        )
    return out


def prj_of(build):
    g = sorted(f for f in os.listdir(build) if f.endswith(".prj"))
    return os.path.join(build, g[0]) if g else None


def wormhole(prj):
    p = subprocess.run([sys.executable, WORMHOLE, prj], capture_output=True, text=True)
    lines = [l for l in p.stdout.splitlines() if l.strip()]
    return (
        p.returncode,
        [l for l in lines if "CYCLE" in l or "problem" in l.lower()],
        lines[-1] if lines else "",
    )


def row(cols, mode, sched, build, mc="off"):
    prj = prj_of(build) if os.path.isdir(build) else None
    if prj is None:
        return f"{cols}\t{mc}\t{'serial' if sched == 0 else 'shim-parallel'}\t{mode}\tno build\t-\t-\t-\t-"
    ph = os.path.join(prj, "input_physical.mlir")
    D_ = X.devices(open(ph).read())
    cfg = D_.get("config_1_config", "")
    fl = data_flows(cfg)
    to_core = sum(1 for _i, s, ds in fl if s == "shim" and "core" in ds)
    to_mem = sum(
        1 for _i, s, ds in fl if s == "shim" and "memtile" in ds and "core" not in ds
    )
    relays = len(
        re.findall(r"aie\.shim_dma_allocation @\w*relay", open(ph).read())
    ) or len(set(re.findall(r"@(\w*_relay)\w*", cfg)))
    rc, findings, last = wormhole(prj)
    return (
        f"{cols}\t{mc}\t{'serial' if sched == 0 else 'shim-parallel'}\t{mode}\tok\t{to_mem}\t{to_core}\t"
        f"{'SAFE' if rc == 0 else 'UNSAFE'} ({len(findings)} cycle findings)\t{'; '.join(findings[:2])[:150]}"
    )


def report():
    L = []
    w = L.append
    w(
        "# D3 single-hop segment: the conservative wormhole check on a bare shim -> core packet leg and on the relayed "
        "leg (d3_single_hop.py); rung 18 TWO_INPUTS=1, ROWS=4, NUM=2, fresh BUILDDIRs d3_r18_c<cols>_<relay|bare>_ps<schedule>"
    )
    w(
        "legs to memtile = packetized shim -> memtile legs (the relayed leg's packet segment); legs to core = packetized "
        "shim -> core legs (the bare leg); wormhole = wormhole.py over the build's .prj, every entry and epoch"
    )
    w(
        "cols\tmulticast\tschedule\tleg\tbuild\tpacket legs to memtile\tpacket legs to core\twormhole\tfirst findings"
    )
    for cols in (2, 4, 8):
        for sched in (1, 0):
            for mode in ("relay", "bare"):
                w(
                    row(
                        cols,
                        mode,
                        sched,
                        os.path.join(R18, f"d3_r18_c{cols}_{mode}_ps{sched}"),
                    )
                )
        for mc in ("column", "span"):
            for mode in ("relay", "bare"):
                w(
                    row(
                        cols,
                        mode,
                        1,
                        os.path.join(R18, f"d3_r18_c{cols}_{mc}_{mode}_ps1"),
                        mc,
                    )
                )
    w("")
    w(
        "positive control (the check does flag a cycle when one is there): the PROBE_S2 span build, whose merged "
        "epoch 0 holds the prefix multicast and the rest chains together (E1 README, wormhole red on the 27 PROBE_S2 dirs)"
    )
    w("build\twormhole")
    for b in ("s2p_r18_span_ps1",):
        prj = prj_of(os.path.join(R18, b))
        if prj:
            rc, findings, last = wormhole(prj)
            w(
                f"18-reconfig-scaling/{b}\t{'SAFE' if rc == 0 else 'UNSAFE'} ({len(findings)} cycle findings shown; {last.split(': ')[-1]})"
            )
    w("")
    w(
        "device probe (not run in this dispatch): make -C 18-reconfig-scaling run ROWS=4 COLS=<2|4> NUM=2 METHOD=ctrlpkt "
        "PARALLEL=<1|0> MERGE_ENABLE=1 TWO_INPUTS=1 PROBE_NORELAY=1 BUILDDIR=d3_r18_c<cols>_bare_ps<schedule>; health check "
        "before and after; stop after the first wedge"
    )
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", default=os.path.join(HERE, "d3_single_hop.txt"))
    a = ap.parse_args()
    txt = report()
    with open(a.out, "w") as f:
        f.write(txt)
    print(txt, end="")
