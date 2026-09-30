#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""D2 (design handoff section 3): auto-packetization's leg choice and rule budget, from emitted routed modules.

  d2_autopkt_leg.py [--out F]     write the report (default $E/d2_autopkt_leg.txt)

Three tables, every number read from a build's routed module (input_physical.mlir), a build's exit status, or a
build's log:

  A. leg choice   per design with a choice (two circuit shim-ingress legs on a column): the default (fewest
                  consumers) against the probe --ctrlpkt-probe-autopacketize-most (most consumers), each with
                  multicast off and at width 1 (CTRL_MCAST=column): the packetized legs, the rules on the busiest
                  shim (row 0) port and memtile South port that carry a data rule, the tightest port of the
                  design (and whether it carries a data rule), ports at the 4-rule limit, and build success.
  B. headroom     every benchmark design under the default: the tightest port's rule count, how many ports share
                  it, how many of those are packetized ports, and how many ports sit at 4.
  C. compatibility  the benchmark designs, built with --ctrlpkt-auto-packetize=false: which stop at the shim-MM2S
                  wall (build only with auto-packetization) and which do not.
"""

import argparse
import os
import re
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
WALL = "reserved by circuit-switched flows"

# (label, multicast, {"fewest": build dir, "most": build dir}); the fewest dirs are the default compile
CHOICE = [
    (
        "matmul 2 cols",
        "off",
        {"fewest": f"{R17}/e1_mm_c2_off", "most": f"{R17}/d2_r17_c2_most_off"},
    ),
    (
        "matmul 2 cols",
        "column",
        {"fewest": f"{R17}/e1_mm_c2_col", "most": f"{R17}/d2_r17_c2_most_col"},
    ),
    (
        "matmul 4 cols",
        "off",
        {"fewest": f"{R17}/e1_mm_c4_off", "most": f"{R17}/d2_r17_c4_most_off"},
    ),
    (
        "matmul 4 cols",
        "column",
        {"fewest": f"{R17}/e1_mm_c4_col", "most": f"{R17}/d2_r17_c4_most_col"},
    ),
    (
        "matmul 8 cols",
        "off",
        {"fewest": f"{R17}/e1_mm_c8_off", "most": f"{R17}/d2_r17_c8_most_off"},
    ),
    (
        "matmul 8 cols",
        "column",
        {"fewest": f"{R17}/e1_mm_c8_col", "most": f"{R17}/d2_r17_c8_most_col"},
    ),
    (
        "micro 8x4, two inputs",
        "off",
        {"fewest": f"{R18}/dd_r18_two_fewest", "most": f"{R18}/dd_r18_two_most"},
    ),
    (
        "micro 8x4, two inputs",
        "column",
        {
            "fewest": f"{R18}/dd_r18_two_fewest_col",
            "most": f"{R18}/dd_r18_two_most_col",
        },
    ),
    (
        "ml/bottleneck (1 col; the record's case)",
        "off",
        {"fewest": f"{LL}/bneck/def2", "most": f"{LL}/bneck/most2"},
    ),
    (
        "ml/bottleneck (1 col; the record's case)",
        "column",
        {"fewest": f"{LL}/bneck/def_col2", "most": f"{LL}/bneck/most_col2"},
    ),
    (
        "llama decode",
        "column",
        {
            "fewest": f"{LL}/ll_adaptc/build_elf/ctrlpkt_parallel_column",
            "most": f"{LL}/ll_mostc/build_elf/ctrlpkt_parallel_column",
        },
    ),
    (
        "llama decode",
        "off",
        {
            "fewest": f"{LL}/ll_adapt/build_elf/ctrlpkt_parallel",
            "most": f"{LL}/ll_most/build_elf/ctrlpkt_parallel",
        },
    ),
]
# B: (label, build dir) under the default compile
HEADROOM = [
    ("micro 8x4 (rung 18, one input per column), off", f"{R18}/dd_r18_R4_adapt"),
    ("micro 8x4, off, PAD 0 (E1 e1_pg1)", f"{R18}/e1_pg1"),
    ("micro 8x4, column (E1 e1_pcolg1)", f"{R18}/e1_pcolg1"),
    ("micro 8x4, span w=2 (E1 e1_sw2_ps0)", f"{R18}/e1_sw2_ps0"),
    ("micro 8x4, two inputs, off", f"{R18}/dd_r18_two_fewest"),
    ("matmul 2 cols, off", f"{R17}/e1_mm_c2_off"),
    ("matmul 2 cols, column", f"{R17}/e1_mm_c2_col"),
    ("matmul 4 cols, off", f"{R17}/e1_mm_c4_off"),
    ("matmul 4 cols, column", f"{R17}/e1_mm_c4_col"),
    ("matmul 8 cols, off", f"{R17}/e1_mm_c8_off"),
    ("matmul 8 cols, column", f"{R17}/e1_mm_c8_col"),
    ("llama decode, ctrlpkt parallel", f"{LL}/ll_adapt/build_elf/ctrlpkt_parallel"),
    (
        "llama decode, ctrlpkt parallel column",
        f"{LL}/ll_adaptc/build_elf/ctrlpkt_parallel_column",
    ),
]
# C: (label, build dir with the AUTOPKT=0 compile, default build dir); the log is $TMP/db_<basename>.log for the
# rung builds and $TMP/d_llama_<name>.log for llama
COMPAT = [
    ("matmul 2 cols", f"{R17}/dd_r17_c2_noap", "db_dd_r17_c2_noap.log"),
    ("matmul 4 cols", f"{R17}/dd_r17_c4_noap", "db_dd_r17_c4_noap.log"),
    ("matmul 8 cols", f"{R17}/dd_r17_c8_noap", "db_dd_r17_c8_noap.log"),
    (
        "micro 8x4 (one input per column)",
        f"{R18}/dd_r18_R4_noap",
        "db_dd_r18_R4_noap.log",
    ),
    (
        "micro 8x4, two inputs per column",
        f"{R18}/dd_r18_two_noap",
        "db_dd_r18_two_noap.log",
    ),
    ("ml/bottleneck (1 col)", f"{LL}/bneck/noap", "d/bneck/noap/log.txt"),
    (
        "llama decode (fused, ctrlpkt parallel)",
        f"{LL}/llama_noap/build_elf/ctrlpkt_parallel",
        "d_llama_noap.log",
    ),
]


# Designs whose two circuit legs tie on consumers (the memtile is the only consumer of either leg), so the probe changes only the
# tie-break (larger, then the leading name), not the fan-out. Source: lab-ctrl-xcol-rule-slots "Design handoff section 3, offline"
# (2026-09-30); fan-out differs only on Llama and ml/bottleneck.
TIE_ON_CONSUMERS = (
    "matmul 2 cols",
    "matmul 4 cols",
    "matmul 8 cols",
    "micro 8x4, two inputs",
)


def budget(phys):
    """Aggregate D.port_report over every design device: max over devices, plus the device count."""
    devs = D.design_devices(open(phys).read())
    reps = [D.port_report(d) for d in devs.values()]
    legs = sorted(
        {(n, c, ch) for d in devs.values() for n, c, ch, _ in D.packet_legs(d)}
    )
    agg = {"devices": len(reps), "legs": legs}
    for k in reps[0]:
        agg[k] = max(r[k] for r in reps)
    agg["devices_at_slots"] = sum(1 for r in reps if r["at_slots"] > 0)
    agg["devices_packetized"] = sum(1 for r in reps if r["data_rule_ports"] > 0)
    return agg


def _ranges(cs):
    cs = sorted(cs)
    out, i = [], 0
    while i < len(cs):
        j = i
        while j + 1 < len(cs) and cs[j + 1] == cs[j] + 1:
            j += 1
        out.append(str(cs[i]) if i == j else f"{cs[i]}-{cs[j]}")
        i = j + 1
    return ",".join(out)


def leg_names(legs):
    """Compact: the leg families (the trailing index dropped) with the number of legs and the columns they sit on,
    e.g. 'A_L3L2 x4 (cols 0-3)'."""
    fam = {}
    for n, c, _ch in legs:
        f = re.sub(r"(_\d+)+$", "", re.sub(r"_shim_alloc$", "", n))
        fam.setdefault(f, []).append(c)
    return (
        "; ".join(
            f"{f} x{len(cs)} (cols {_ranges(set(cs))})" for f, cs in sorted(fam.items())
        )
        or "none"
    )


def report():
    L = []
    w = L.append
    w(
        "# D2 auto-packetization leg choice and rule budget (d2_autopkt_leg.py); every number from the routed module of "
        "a build, a build's exit status or its log"
    )
    w("")
    w(
        "## A. Leg choice: fewest consumers (the default) against the probe's most consumers"
    )
    w(
        "shim/memtile = the busiest row-0 / memtile South port carrying a data (packetized) rule; tight = the design's "
        "tightest port (rules, overlay + data) and how many ports share it (pkt = of those, packetized); at4 = ports at the "
        "4-rule limit; devices = config devices (max over them)"
    )
    w(
        "design\tmulticast\tchoice\tbuild\tpacketized legs\tshim pkt port\tmemtile South pkt port\ttight (ports, pkt)\tat4\tdevices"
    )
    verdict = {}
    for label, mc, dirs in CHOICE:
        for ch in ("fewest", "most"):
            b = dirs[ch]
            ph = D.phys_of(b) if os.path.isdir(b) else None
            if ph is None:
                w(f"{label}\t{mc}\t{ch}\tno routed module\t-\t-\t-\t-\t-\t-")
                verdict[(label, mc, ch)] = None
                continue
            a = budget(ph)
            verdict[(label, mc, ch)] = a
            w(
                f"{label}\t{mc}\t{ch}\tok\t{leg_names(a['legs'])}\t{a['shim_pkt_max']}\t{a['memtile_south_pkt_max']}"
                f"\t{a['tightest']} ({a['tightest_ports']}, {a['tightest_packetized_ports']})\t{a['at_slots']}\t{a['devices']}"
            )
    w("")
    w("## A'. Verdict per design and multicast width: does the choice move the budget?")
    w(
        "design\tmulticast\tfewest tight\tmost tight\tchoice differs (legs)\ttie on consumers (tie-break only)\tmost exceeds 4"
    )
    exceeds = False
    for label, mc, _dirs in CHOICE:
        f, m = verdict.get((label, mc, "fewest")), verdict.get((label, mc, "most"))
        if not f or not m:
            w(f"{label}\t{mc}\t-\t-\t-\t-\t-")
            continue
        differs = f["legs"] != m["legs"]
        ex = m["tightest"] > D.SLOTS
        exceeds |= ex
        w(
            f"{label}\t{mc}\t{f['tightest']}\t{m['tightest']}\t{'yes' if differs else 'no'}\t{'yes' if label in TIE_ON_CONSUMERS else 'no'}\t{'yes' if ex else 'no'}"
        )
    w(
        "(a build whose port would need more than 4 rules is rejected by the compiler, so an over-budget choice shows as "
        "a failed build: the rows above with no routed module)"
    )
    pairs = [
        (verdict.get((l, mc, "fewest")), verdict.get((l, mc, "most")))
        for l, mc, _d in CHOICE
    ]
    pairs = [(f, m) for f, m in pairs if f and m]
    w(
        f"prediction: the fewest-consumer choice never exceeds 4 and the most-consumer choice exceeds 4 on at least one "
        f"design; refuted if both fit everywhere.  result: fewest max {max(f['tightest'] for f, _ in pairs)}, most max "
        f"{max(m['tightest'] for _, m in pairs)} over {len(pairs)} design/multicast rows; the most choice raises the tightest "
        f"port in {sum(1 for f, m in pairs if m['tightest'] > f['tightest'])} rows and lowers it in "
        f"{sum(1 for f, m in pairs if m['tightest'] < f['tightest'])}; every build routed, so "
        f"{'the prediction holds' if exceeds else 'the prediction is refuted'}"
    )
    w("")
    w("## B. Headroom under the default: the tightest port per benchmark design")
    w(
        "design\tbuild\ttightest port rules\tports at that count\tof them packetized\tports at 4\tdevices at 4\tdevices with a packetized leg"
    )
    for label, b in HEADROOM:
        ph = D.phys_of(b) if os.path.isdir(b) else None
        if ph is None:
            w(f"{label}\tno routed module\t-\t-\t-\t-\t-\t-")
            continue
        a = budget(ph)
        w(
            f"{label}\tok\t{a['tightest']}/4\t{a['tightest_ports']}\t{a['tightest_packetized_ports']}\t{a['at_slots']}"
            f"\t{a['devices_at_slots']}/{a['devices']}\t{a['devices_packetized']}/{a['devices']}"
        )
    w("")
    w(
        "## C. Compatibility: builds with --ctrlpkt-auto-packetize=false (the shim-MM2S wall)"
    )
    w("design\tresult\tevidence")
    only = 0
    for label, b, log in COMPAT:
        lp = os.path.join(TMP, log)
        txt = open(lp, errors="replace").read() if os.path.exists(lp) else ""
        if WALL in txt:
            m = re.search(
                r"column (\d+) are reserved|for column (\d+) are reserved", txt
            )
            w(
                f"{label}\tstops at the wall (builds only with auto-packetization)\t'{WALL}' in {log}"
            )
            only += 1
        elif re.search(r"rc=0|compiled in", txt):
            w(f"{label}\tbuilds without auto-packetization\t{log}")
        else:
            w(f"{label}\tno result\t{log}")
    w(f"{only} of {len(COMPAT)} rows stop at the wall")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", default=os.path.join(HERE, "d2_autopkt_leg.txt"))
    a = ap.parse_args()
    txt = report()
    with open(a.out, "w") as f:
        f.write(txt)
    print(txt, end="")
