#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""S0 vacuity gate for the rung 04 port (master/slave config) teardown probe (removes no slave_slot writes: the rule-slot half is not exercised): per (method, NUM) and configuration k, the register
writes the PROBE_NOPORT build drops (and adds) versus its default, from the emitted per-config sequences
(ctrlpkt: ctrlpkt_expanded_seq_main_config_k.mlir control_packet address/data; write32: npu_seq_main_config_k.mlir
write32/maskwrite32 address/value[/mask]). Also the artifact_diff.py verdict. Usage: c5_r04_probe_diff.py <rung04 dir> [out]
"""

import collections, os, re, subprocess, sys

D = sys.argv[1]
TOOLS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..",
    "..",
    "..",
    "19-ctrl-multicast-bench",
    "tools",
)


def cls(off):
    # AIE2: core/shim stream switch 0x3F000 master, 0x3F100 slave, 0x3F200 slot; memtile 0xB0000 / 0xB0100 / 0xB0200
    for base, n in ((0x3F000, "tile/shim"), (0xB0000, "memtile")):
        for o, what in (
            (0x000, "master_config"),
            (0x100, "slave_config"),
            (0x200, "slave_slot"),
        ):
            if base + o <= off < base + o + 0x100 or (
                what == "slave_slot" and base + 0x200 <= off < base + 0x400
            ):
                return f"{n} stream_switch {what}"
    return "other"


def dec(a):
    return (
        f"col{a >> 25} row{(a >> 20) & 31} off0x{a & 0xFFFFF:05x} [{cls(a & 0xFFFFF)}]"
    )


def ops(path, method):
    c = collections.Counter()
    for l in open(path):
        if method == "cp":
            m = re.search(
                r"aiex\.control_packet \{address = (\d+) : ui32, data = array<i32: ([^>]*)>",
                l,
            )
            if m:
                c[(int(m.group(1)), m.group(2).replace(" ", ""))] += 1
    return c


def ops_w32(path):
    c = collections.Counter()
    const = {}
    for l in open(path):
        m = re.match(r"\s*(%[\w-]+) = arith\.constant (-?\d+) : i32", l)
        if m:
            const[m.group(1)] = int(m.group(2))
        m = re.match(r"\s*aiex\.npu\.(mask)?write32\(([^)]*)\)", l)
        if m:
            a = [const[x.strip()] for x in m.group(2).split(",")]
            c[(a[0], "/".join(str(x) for x in a[1:]))] += 1
    return c


for N in (4, 8, 16):
    for t, meth in (("cp", "ctrlpkt"), ("w32", "write32")):
        a, b = f"{D}/e1_c5_r04def_{t}_N{N}", f"{D}/e1_c5_r04noport_{t}_N{N}"
        r = subprocess.run(
            [sys.executable, f"{TOOLS}/artifact_diff.py", a, b],
            capture_output=True,
            text=True,
        )
        print(
            f"\n=== {t} ({meth}) NUM={N}: artifact_diff {'identical (VACUOUS, N/A)' if r.returncode == 0 else 'DIFFERS'}; {len(r.stdout.splitlines())} line(s)"
        )
        for l in r.stdout.splitlines()[:4]:
            print("   ", l)
        pa = f"{a}/overlay_{N}_{meth}.prj"
        pb = f"{b}/overlay_{N}_{meth}.prj"
        fn = (
            "ctrlpkt_expanded_seq_main_config_%d.mlir"
            if t == "cp"
            else "npu_seq_main_config_%d.mlir"
        )
        tot_rm = tot_add = 0
        for k in range(1, N + 1):
            f = ops if t == "cp" else (lambda p, _t: ops_w32(p))
            x, y = f(f"{pa}/{fn % k}", t), f(f"{pb}/{fn % k}", t)
            rm, ad = x - y, y - x
            tot_rm += sum(rm.values())
            tot_add += sum(ad.values())
            print(
                f"  config {k}: writes default {sum(x.values())} probe {sum(y.values())}; removed {sum(rm.values())} added {sum(ad.values())}"
            )
            if k <= 3 or k == N:
                for (ad_, v), n in sorted(rm.items()):
                    print(f"      removed x{n}: {dec(ad_)} data={v}")
                for (ad_, v), n in sorted(ad.items()):
                    print(f"      added   x{n}: {dec(ad_)} data={v}")
        print(f"  total removed {tot_rm} added {tot_add} over {N} configs")
