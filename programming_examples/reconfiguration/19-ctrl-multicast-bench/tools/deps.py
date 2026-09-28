#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Order-aware resource-dependency check for control delivery (cleanup spec, S2 step 1). wormhole.py is sound but
# ignores acquisition order: two worms that share two arbiters are a cycle there even when both take them in the same
# order. Here each worm contributes an edge from each (switchbox, arbiter) it holds to the next one on the same
# branch, since a worm acquires its route root to leaf and a multicast tree holds every branch at once. The union over
# the worms of one epoch must be acyclic, and a cycle counts only if its edges come from at least two worms. A
# pairwise check is not enough: three worms rotating over three resources deadlock although each pair is consistent.
#
# Worms: one per shim alloc of the epoch (every trail its packet ids take, on the ctrl_pkt_overlay and on the config
# device, as wormhole.py), and every completion-token leg. Data worms are not modelled. So a cycle found here among
# control worms is a real wait-for cycle, whatever data does, while an acyclic result is necessary, not sufficient.
#
# --merge-post-prefix unions each span configuration's prefix epoch with the epoch after it, which is S2's merged
# epoch; without it the shipped epochs are checked.
#   python3 deps.py <prj> [--merge-post-prefix] [--entries a,b]
import sys

import sbx_model

OVERLAY = sbx_model.OVERLAY


def trails(dev, start, pid, exit_ok=False):
    """Ordered resource sequences ((col, row), amsel) of every delivery trail of `pid` from slave port `start`."""
    tiles, _hops, problems = dev.walk_from_all(start, pid, exit_ok)
    out = []
    for _tile, ts in tiles.items():
        for trail in ts:
            seq = []
            for c, r, b, ch in trail:
                match = [
                    ru
                    for ru in dev.rules.get((c, r, b, ch), [])
                    if (pid & ru[0]) == ru[1]
                ]
                if match:
                    seq.append(((c, r), match[0][2][0]))
            out.append(seq)
    return out, problems


def edges_of(seqs):
    e = set()
    for seq in seqs:
        for a, b in zip(seq, seq[1:]):
            if a != b:
                e.add((a, b))
    return e


def cycles(worm_edges):
    """Strongly connected components of the union graph whose internal edges come from >= 2 worms."""
    graph, owner = {}, {}
    for w, es in worm_edges.items():
        for a, b in es:
            graph.setdefault(a, set()).add(b)
            graph.setdefault(b, set())
            owner.setdefault((a, b), set()).add(w)
    index, low, on, stack, comps, n = {}, {}, set(), [], [], [0]

    def strong(v):  # iterative Tarjan
        work = [(v, iter(sorted(graph[v], key=repr)))]
        index[v] = low[v] = n[0]
        n[0] += 1
        stack.append(v)
        on.add(v)
        while work:
            u, it = work[-1]
            nxt = next(it, None)
            if nxt is None:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[u])
                if low[u] == index[u]:
                    comp = []
                    while True:
                        x = stack.pop()
                        on.discard(x)
                        comp.append(x)
                        if x == u:
                            break
                    comps.append(comp)
            elif nxt not in index:
                index[nxt] = low[nxt] = n[0]
                n[0] += 1
                stack.append(nxt)
                on.add(nxt)
                work.append((nxt, iter(sorted(graph[nxt], key=repr))))
            elif nxt in on:
                low[u] = min(low[u], index[nxt])

    for v in sorted(graph, key=repr):
        if v not in index:
            strong(v)
    found = []
    for comp in comps:
        if len(comp) < 2:
            continue
        cs = set(comp)
        ws = set().union(*(owner[(a, b)] for a in comp for b in graph[a] if b in cs))
        if len(ws) >= 2:
            found.append((sorted(comp, key=repr), sorted(ws)))
    return found


def epoch_edges(prj, entry, device, merge):
    text = open(f"{prj}/input_physical.mlir").read()
    devs = [
        (OVERLAY, sbx_model.Device(text, OVERLAY)),
        (device, sbx_model.Device(text, device)),
    ]
    al = sbx_model.allocs(prj)
    w = sbx_model.words(prj, entry)
    tct, problems = {}, []
    for name, dev in devs:
        for (c, r, b, ch), rules in dev.rules.items():
            if b == "TileControl":
                for mask, value, _am, is_ctl in rules:
                    if is_ctl:
                        for pid in range(32):
                            if (pid & mask) == value:
                                seqs, probs = trails(
                                    dev, (c, r, b, ch), pid, exit_ok=True
                                )
                                problems += [f"[{name}] {p}" for p in probs]
                                tct.setdefault(f"tct:({c},{r}):{pid}", set()).update(
                                    edges_of(seqs)
                                )
    eps, sched = sbx_model.schedule_ordered(prj, entry)
    problems += sched
    groups = [[e] for e in eps]
    if merge:
        # S2: the prefix epoch (the first epoch whose transfers come from more than one shim alloc and
        # include a cross-column prefix) and the epoch after it deliver together.
        groups, i = [], 0
        while i < len(eps):
            if i + 1 < len(eps) and is_prefix_epoch(prj, entry, eps[i], al, w):
                groups.append([eps[i], eps[i + 1]])
                i += 2
            else:
                groups.append([eps[i]])
                i += 1
    out = []
    for g in groups:
        worms = dict(tct)
        for epoch in g:
            for alloc, off, n in epoch:
                col, ch = al[alloc]
                for pid in {p[0] for p in sbx_model.packets(w, off, n)}:
                    for name, dev in devs:
                        if (col, ch) not in dev.mux:
                            continue
                        seqs, probs = trails(
                            dev, (col, 0, "South", dev.mux[(col, ch)]), pid
                        )
                        problems += [f"[{name}] {p}" for p in probs]
                        worms.setdefault(f"ctl:{alloc}", set()).update(edges_of(seqs))
        out.append((len(g), worms))
    return out, problems


def is_prefix_epoch(prj, entry, epoch, al, w):
    """An epoch carrying a cross-column prefix: a packet id delivered to tiles of more than one column."""
    text = open(f"{prj}/input_physical.mlir").read()
    dev = sbx_model.Device(text, OVERLAY)
    for alloc, off, n in epoch:
        col, ch = al[alloc]
        if (col, ch) not in dev.mux:
            continue
        for pid in {p[0] for p in sbx_model.packets(w, off, n)}:
            tiles, _h, _p = dev.walk(col, ch, pid)
            if len({t[0] for t in tiles}) > 1:
                return True
    return False


def main():
    args = sys.argv[1:]
    merge = "--merge-post-prefix" in args
    args = [a for a in args if a != "--merge-post-prefix"]
    entries = None
    if "--entries" in args:
        i = args.index("--entries")
        entries = args[i + 1].split(",")
        del args[i : i + 2]
    (prj,) = args
    bad, merged = [], 0
    for entry in entries or sbx_model.entries(prj):
        cfg = sbx_model.design_device(prj, entry)
        per, problems = epoch_edges(prj, entry, cfg, merge)
        for k, (size, worms) in enumerate(per):
            merged += size > 1
            for comp, ws in cycles(worms):
                bad.append(
                    f"{entry} group {k}: ORDER-CYCLE over {len(comp)} resources {comp[:6]} by worms {ws}"
                )
    for b in bad:
        print(b)
    print(
        f"{prj}: {'ACYCLIC' if not bad else 'CYCLIC'} ({len(bad)} cycles; merged groups {merged})"
    )
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
