#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Routed-reach check of a built overlay's input_physical.mlir. For every
# (source, id) packet_flow of every device, the ports the routed switches
# deliver that id to from that source (sbx_model.Device.reach: every master
# that is not a neighbour link, and a shim South master, i.e. into the shim
# DMA its shim_mux connects) must be exactly the flow's declared
# destinations. A routed port no flow declares is EXTRA (a stray master, a
# mis-merged group); a declared one the routes miss is MISSING (a dropped
# rule or master), with the UNMATCHED ports that stopped it.
#   python3 reach.py <prj>      rc 0 = every (source, id) reach matches
import re
import sys

import sbx_model


def check(text, name):
    dev = sbx_model.Device(text, name)
    tag = name or "main"
    bad = []
    for (src, pid), want in sorted(dev.flows.items()):
        got, probs = dev.reach(src, pid)
        if got != want or probs:
            bad.append(
                f"{tag} id {pid} src {src}: EXTRA {sorted(got - want)} "
                f"MISSING {sorted(want - got)} {probs}"
            )
    return len(dev.flows), bad


def main():
    (prj,) = sys.argv[1:]
    text = open(f"{prj}/input_physical.mlir").read()
    names = [
        m.group(2)
        for m in re.finditer(r"aie\.device\(npu2(?:_\dcol)?\)( @(\w+))? \{", text)
    ]
    nbad = nflows = 0
    for name in names:
        n, bad = check(text, name)
        nflows += n
        nbad += len(bad)
        for b in bad:
            print(b)
        print(f"{name or 'main'}: {n} (source, id) flows, {len(bad)} mismatched")
    print(
        f"{prj}: {'PASS' if not nbad else 'FAIL'} ({nflows} flows, {nbad} mismatched)"
    )
    sys.exit(1 if nbad else 0)


if __name__ == "__main__":
    main()
