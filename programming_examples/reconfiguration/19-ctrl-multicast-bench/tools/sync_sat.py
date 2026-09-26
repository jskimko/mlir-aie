#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Offline sync-satisfiability of a built overlay (spec ctrl-delivery-cleanup-spec.md, "Hardware-safety gate",
step 1). Input: sync_model's events (the TXN of every entry, each control payload, the runlist order, the PDIs the
TXN loads). Walks main:init then every entry, twice (the second pass starts from steady state).

Token layer, per (col, row, dir, chan), over host pushes and payload task-queue writes: every sync consumes an
earlier unconsumed token; every token push is awaited in its own entry; a token-less control push must be ordered
by a later awaited push on its queue; a token-less data push is assumed complete by the entry's awaited output (the
data-plane contract; counted, not checked); a control push queued behind an open token-less data push is RED unless
its sync follows the entry's last S2MM (output) sync. A push issued by the control payload itself (a payload write
to a shim task-queue register) is always RED: its BD chain rides an argument this model never resolves, so neither
a token it issues nor its absence can be vouched for. Tokens left over survive the entry boundary (conservative:
firmware TCT state across runlist commands is unverified). Green is necessary, not sufficient.

PREEMPT has no modelled effect on tokens or registers: an assumption, since G2 and V6 treat it as a state boundary.
"""

import sys
from collections import Counter
from dataclasses import dataclass

from sync_model import Push, Sync

INF = float("inf")


@dataclass(frozen=True)
class Finding:
    rule: str
    entry: str
    pas: int
    detail: str

    def __str__(self):
        return f"RED {self.rule} {self.entry} pass={self.pas} {self.detail}"


def sequence(model):
    for pas in (0, 1):
        yield pas, model.init
        for e in model.runlist:
            yield pas, e


def keys(s):
    return [
        (c, r, s.dir, s.chan)
        for c in range(s.col, s.col + s.ncol)
        for r in range(s.row, s.row + s.nrow)
    ]


def qkey(p):
    return (p.col, p.row, p.dir, p.chan)


def match_syncs(ev, carried=None):
    """Token-issuing host pushes matched to the syncs that consume them, walked once in event order. `carried`
    (key -> count) seeds the FIFO with that many tokens already pending before `ev` starts (left over from an
    earlier entry in the walk), consumed oldest-first, ahead of anything `ev` itself pushes. Returns (push idx ->
    sync idx; key -> the queue still pending at the end, a real push idx or -1 per still-uncarried seeded token;
    [(sync idx, key)] syncs with nothing queued for their key at all)."""
    fifo, match, stray = {}, {}, []
    for k, n in (carried or {}).items():
        if n:
            fifo[k] = [-1] * n
    for i, x in enumerate(ev):
        if isinstance(x, Push) and x.token and x.source == "host":
            fifo.setdefault(qkey(x), []).append(i)
        elif isinstance(x, Sync):
            for k in keys(x):
                if fifo.get(k):
                    j = fifo[k].pop(0)
                    if j != -1:
                        match[j] = i
                else:
                    stray.append((i, k))
    return match, {k: q for k, q in fifo.items() if q}, stray


def _behind_open_data(ev, i, match):
    k, open_ = qkey(ev[i]), False
    for j in range(i):
        x = ev[j]
        if isinstance(x, Push) and x.source == "host" and qkey(x) == k:
            if not x.token and not x.control:
                open_ = True
            elif x.token and match.get(j, INF) < i:
                open_ = False
    return open_


def _later_awaited(ev, i, match):
    return [
        j
        for j in range(i + 1, len(ev))
        if isinstance(ev[j], Push)
        and ev[j].token
        and qkey(ev[j]) == qkey(ev[i])
        and j in match
    ]


def _no_sync_between(ev, i, j, key):
    return not any(isinstance(x, Sync) and key in keys(x) for x in ev[i + 1 : j])


def _proven_ordered(ev, i, match):
    """Whether the token-less push at ev[i] is proven ordered by a later push on its own queue: some later push on
    that queue is itself awaited (matched to a sync), AND no sync targets the queue in between -- a sync there
    would have nothing to consume and hang, regardless of what the later push eventually proves. The one predicate
    both ordered_tokenless and token_layer's TOKENLESS-CTRL check use, so neither can accept a shape the other
    would refuse."""
    later = _later_awaited(ev, i, match)
    return bool(later) and _no_sync_between(ev, i, later[0], qkey(ev[i]))


def token_layer(model):
    red, stats, carried = [], Counter(), Counter()
    for pas, e in sequence(model):
        ev = e.events
        match, pending, stray = match_syncs(ev, carried)
        carried = Counter()
        for k, q in pending.items():
            carried[k] = len(q)
            for i in q:
                if i != -1:
                    red.append(
                        Finding(
                            "UNAWAITED",
                            e.name,
                            pas,
                            f"token push on {k} (op {ev[i].at}) has no sync in its entry",
                        )
                    )
        for i, k in stray:
            red.append(
                Finding(
                    "NO-TOKEN-SYNC",
                    e.name,
                    pas,
                    f"sync on {k} (op {ev[i].at}): no token-issuing push precedes it",
                )
            )
        outs = [i for i, x in enumerate(ev) if isinstance(x, Sync) and x.dir == 0]
        last_out = outs[-1] if outs else None
        for i, p in enumerate(ev):
            if not isinstance(p, Push):
                continue
            if p.source == "payload":
                if p.token:
                    red.append(
                        Finding(
                            "PAYLOAD-TOKEN",
                            e.name,
                            pas,
                            f"a payload write to the task queue of {qkey(p)} issues a token no host sync accounts for",
                        )
                    )
                else:
                    red.append(
                        Finding(
                            "PAYLOAD-TOKEN",
                            e.name,
                            pas,
                            f"a payload write to the task queue of {qkey(p)} pushes a chain the model cannot resolve",
                        )
                    )
                continue
            if not p.token:
                if p.control:
                    if not _proven_ordered(ev, i, match):
                        red.append(
                            Finding(
                                "TOKENLESS-CTRL",
                                e.name,
                                pas,
                                f"token-less control push on {qkey(p)} (op {p.at}) with no later awaited push on its queue, or a sync intervenes before it",
                            )
                        )
                    elif pas == 1:
                        stats["tokenless_ctrl_ordered"] += 1
                elif pas == 1:
                    stats["tokenless_data"] += 1
                    if not _later_awaited(ev, i, match):
                        stats["tokenless_data_unclosed"] += 1
                continue
            if p.control and i in match and _behind_open_data(ev, i, match):
                if last_out is None or match[i] < last_out:
                    red.append(
                        Finding(
                            "CTRL-BEHIND-DATA",
                            e.name,
                            pas,
                            f"control push on {qkey(p)} (op {p.at}) is queued behind a token-less data push and its sync precedes the entry's awaited output",
                        )
                    )
    return red, stats


def ordered_tokenless(model, name):
    """(col, MM2S channel, BD word offset, words) of every token-less control push of entry `name` that
    _proven_ordered vouches for -- the same predicate token_layer's TOKENLESS-CTRL check uses, so a push RED there
    is never taught to schedule as safe."""
    e = next(x for x in model.runlist if x.name == name)
    match = match_syncs(e.events)[0]
    out = set()
    for i, p in enumerate(e.events):
        if (
            isinstance(p, Push)
            and p.control
            and not p.token
            and _proven_ordered(e.events, i, match)
        ):
            out |= {(p.col, p.chan, b.off, b.words) for b in p.bds}
    return out


if __name__ == "__main__":
    sys.exit("sync_sat: no command-line interface")
