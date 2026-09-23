#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Wormhole deadlock check for control delivery. A switch arbiter holds its
# grant until the end of a packet, and a control transfer is ONE packet of
# hundreds of words, so a worm holds every (switchbox, arbiter) on every
# branch of its route at once. The check is SOUND and CONSERVATIVE: it builds
# the bipartite graph worm -- resource over the worms of one epoch and reports
# any cycle closed by a control worm. No cycle => no wait-for cycle. It
# ignores acquisition order, so worms sharing two arbiters in the same order
# are reported too. Worms per epoch: one per shim alloc (the union of its
# transfers, which run one after another), plus every packet DATA flow of the
# config device, always in flight (the running design may be), plus every
# completion-token leg (a control flow sourced at a TileControl port).
#   python3 wormhole.py <prj> [--config-device NAME]
import sys

import sbx_model


def cycles(worms):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    found = []
    for name, (is_ctl, res) in sorted(worms.items(), key=lambda kv: (kv[1][0], kv[0])):
        for r in sorted(res, key=repr):
            a, b = find(("w", name)), find(("r", r))
            if a == b:
                if is_ctl:
                    found.append(f"CYCLE closed by worm {name} at resource {r}")
            else:
                parent[a] = b
    return found


def epoch_worms(prj, entry, device):
    dev = sbx_model.Device(open(f"{prj}/input_physical.mlir").read(), device)
    al = sbx_model.allocs(prj)
    w = sbx_model.words(prj, entry)
    data = {}
    for (c, r, _b, _ch), rules in dev.rules.items():
        for mask, value, am, is_ctl in rules:
            if not is_ctl:
                for pid in range(32):
                    if (pid & mask) == value:
                        data.setdefault(f"data{pid}", set()).add(((c, r), am[0]))
    # Completion-token (TCT) legs: control flows sourced at a TileControl port,
    # always in flight; one worm per (port, id), walked from its source.
    tct, problems = {}, []
    for (c, r, b, ch), rules in dev.rules.items():
        if b == "TileControl":
            for mask, value, am, is_ctl in rules:
                if is_ctl:
                    for pid in range(32):
                        if (pid & mask) == value:
                            _, hops, probs = dev.walk_from(
                                (c, r, b, ch), pid, exit_ok=True
                            )
                            problems += probs
                            tct[f"tct:({c},{r}):{pid}"] = {
                                ((hc, hr), a[0]) for hc, hr, _, _, a in hops
                            }
    out = []
    for e, epoch in enumerate(sbx_model.epochs(prj, entry)):
        worms = {k: (False, set(v)) for k, v in data.items()}
        worms.update({k: (True, set(v)) for k, v in tct.items()})
        for alloc, off, n in epoch:
            pid = sbx_model.packets(w, off, n)[0][0]
            col, ch = al[alloc]
            _, hops, probs = dev.walk(col, ch, pid)
            problems += probs
            worms.setdefault(f"ctl:{alloc}", (True, set()))[1].update(
                ((c, r), am[0]) for c, r, _, _, am in hops
            )
        out.append((e, worms))
    return out, problems


def main():
    args = sys.argv[1:]
    forced = None
    if "--config-device" in args:
        i = args.index("--config-device")
        forced = args[i + 1]
        del args[i : i + 2]
    (prj,) = args
    bad = []
    for entry in sbx_model.entries(prj):
        per_epoch, problems = epoch_worms(prj, entry, forced or f"{entry}_config")
        bad += [f"{entry}: {p}" for p in problems]
        for e, worms in per_epoch:
            bad += [f"{entry} epoch {e}: {c}" for c in cycles(worms)]
    for b in bad:
        print(b)
    print(f"{prj}: {'SAFE' if not bad else 'UNSAFE'} ({len(bad)} findings)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
