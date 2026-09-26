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
# completion-token leg (a control flow sourced at a TileControl port). Control
# worms and TCT legs are walked on both the ctrl_pkt_overlay and the config
# device (control rides the overlay routes until the config's switch writes
# land) and hold the union of their resources. The config device is the
# design device the entry loads (its npu.load_pdi target, see
# sbx_model.design_device); --config-device overrides it. Epochs come from
# sbx_model.schedule, whose problems (an unclosed serial transfer) are
# findings.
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


OVERLAY = sbx_model.OVERLAY


def epoch_worms(prj, entry, device):
    """Worms per epoch of `entry`. An entry starts on the ctrl_pkt_overlay
    routes and switches to the config device's routes as its switch writes
    land, so each control worm and TCT leg holds the UNION of its resources
    on both devices. Data worms come from the config device `device`. Walk
    problems are tagged with the device they were found on."""
    text = open(f"{prj}/input_physical.mlir").read()
    cfg = sbx_model.Device(text, device)
    ctl_devs = [(OVERLAY, sbx_model.Device(text, OVERLAY)), (device, cfg)]
    al = sbx_model.allocs(prj)
    w = sbx_model.words(prj, entry)
    data = {}
    for (c, r, _b, _ch), rules in cfg.rules.items():
        for mask, value, am, is_ctl in rules:
            if not is_ctl:
                for pid in range(32):
                    if (pid & mask) == value:
                        data.setdefault(f"data{pid}", set()).add(((c, r), am[0]))
    # Completion-token (TCT) legs: control flows sourced at a TileControl port,
    # always in flight; one worm per (port, id), walked from its source on
    # every device that routes it.
    tct, problems = {}, []
    for name, dev in ctl_devs:
        for (c, r, b, ch), rules in dev.rules.items():
            if b == "TileControl":
                for mask, value, am, is_ctl in rules:
                    if is_ctl:
                        for pid in range(32):
                            if (pid & mask) == value:
                                _, hops, probs = dev.walk_from(
                                    (c, r, b, ch), pid, exit_ok=True
                                )
                                problems += [f"[{name}] {p}" for p in probs]
                                tct.setdefault(f"tct:({c},{r}):{pid}", set()).update(
                                    ((hc, hr), a[0]) for hc, hr, _, _, a in hops
                                )
    eps, sched = sbx_model.schedule_ordered(prj, entry)
    problems += sched
    out = []
    for e, epoch in enumerate(eps):
        worms = {k: (False, set(v)) for k, v in data.items()}
        worms.update({k: (True, set(v)) for k, v in tct.items()})
        for alloc, off, n in epoch:
            pid = sbx_model.packets(w, off, n)[0][0]
            col, ch = al[alloc]
            for name, dev in ctl_devs:
                _, hops, probs = dev.walk(col, ch, pid)
                problems += [f"[{name}] {p}" for p in probs]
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
        cfg = forced or sbx_model.design_device(prj, entry)
        print(f"{entry}: config device {cfg}")
        per_epoch, problems = epoch_worms(prj, entry, cfg)
        bad += [f"{entry}: {p}" for p in problems]
        for e, worms in per_epoch:
            bad += [f"{entry} epoch {e}: {c}" for c in cycles(worms)]
    for b in bad:
        print(b)
    print(f"{prj}: {'SAFE' if not bad else 'UNSAFE'} ({len(bad)} findings)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
