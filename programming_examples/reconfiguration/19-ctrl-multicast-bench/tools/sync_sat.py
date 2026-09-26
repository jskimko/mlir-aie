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

Register layer, over the shim Mux/Demux, DMA channel ctrl and task-queue registers and every stream-switch
master/slave/slot register: an image of value sets (an unseen register reads its DEFVAL). A control push's payload
writes are pending from the push until its chain lands (a token push at its own sync; a token-less one at the sync
of the next awaited token push on its queue); a landing chain leaves its last value per trail together with every
value of each chain in flight with it. A host write applies to every settled or pending value, and pending values
may also land after it; under rules="both" (host MMIO and stream packets are unordered) so may every payload value
already landed in the entry. At each control packet every overlay invariant (the init PDI's net effect on shim
Mux/Demux and stream-switch registers) must hold for every possible value, and a token push's Controller_ID must be
the expected one over its whole push-to-sync interval. At each control packet every stream-switch hop sbx_model's
walk of input_physical.mlir assigns to it must be in the image for every possible value (slave port in packet
mode, a slot matching the id onto the hop's arbiter/msel and none onto another, every walked master carrying it with
its header), and no other master of a walked tile may carry that arbiter/msel (HOP-ABSENT). A run-time host write of unknown value to a tracked register
is RED. LOAD_PDI either overlays its records on the image ("over") or resets it first ("reset"); a repeated load of
the same PDI is applied or skipped.

PREEMPT has no modelled effect on tokens or registers: an assumption, since G2 and V6 treat it as a state boundary.

Host/payload overlap report, address-based: every (col, row, offset) a host write32/maskwrite32/blockwrite touches
after a control push's payload write to it, in the same entry, at the same or an earlier epoch -- event order, a
conservative superset of the spec's "earlier epoch" list: a host write racing a still-pending payload write in the
same epoch is at least as unordered as one in a strictly earlier epoch, so listing it too only widens the report,
never narrows it. Pass 0 only. A run-time host write of unknown value is included -- its address may still collide
-- and marked accordingly.

Seed cross-check (FT5): every ctrl_pkt_overlay_seed.json entry must match a record of the loaded overlay CDO under
the record's mask (SEED-MISMATCH, SEED-NO-RECORD), and every overlay shim Mux_Config record must have a seed entry
(SEED-NO-ENTRY); an absent seed file (builds before G3) is green unless
--seed-required, which makes it RED (SEED-ABSENT).

Image diff (--diff <new prj>, G3's FG3d): the register-layer images of this build and the new one, compared at every
aligned snap point (stream_diff's removal-only alignment); each differing field is printed, and the build pair is
G3-shaped (exit 0) only when every difference is a stale data mux bit -- shim MUX_CONFIG, outside the column's trunk
field, the new build keeping every bit the base holds. Otherwise exit 1; a pair that cannot be diffed exits 2.
"""

import argparse
import functools
import sys
from collections import Counter, namedtuple
from dataclasses import dataclass

import regmap
import stream_diff
import sync_model
import txn_decode
from sync_model import HostWrite, LoadPdi, Push, Sync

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
            if p.unknown_words and pas == 1:
                stats["unknown_words"] += 1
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


MODELS = (("over", "apply"), ("over", "skip"), ("reset", "apply"), ("reset", "skip"))
CTRL_REGS = {regmap.shim_ctrl(d, c) for d in (0, 1) for c in (0, 1)}
QUEUE_REGS = {regmap.shim_queue(d, c) for d in (0, 1) for c in (0, 1)}
DIRN = {0: "S2MM", 1: "MM2S"}


def rkey(col, row, off):
    return (col, row, regmap.tile_type(row), off)


@functools.lru_cache(maxsize=None)
def _in_domain(k):
    """The register layer's registers: every shim's Mux/Demux, DMA channel ctrl and task queue, and every
    stream-switch master/slave/slot register. Nothing else is tracked, which keeps large builds tractable.
    """
    c, row, tt, off = k
    if tt == "shim" and (
        off in (regmap.MUX, regmap.DEMUX) or off in CTRL_REGS or off in QUEUE_REGS
    ):
        return True
    return regmap.is_switch_reg(tt, off)


def fmt(k):
    return f"({k[0]},{k[1]}) {regmap.registers(k[2]).get(k[3], hex(k[3]))}"


def hexs(vals):
    return "{" + ", ".join(f"0x{v:x}" for v in sorted(vals)) + "}"


def overlay_invariants(model):
    """{key: (mask, value, rule)}: the net effect of the init PDI's records on the shim Mux/Demux (MUX-CLEARED) and
    the stream-switch registers (OVERLAY-ROUTE)."""
    net = {}
    for x in model.init.events:
        if not isinstance(x, LoadPdi):
            continue
        for r in x.records:
            c, row, off = txn_decode.tile_of(r.addr)
            tt = regmap.tile_type(row)
            if tt == "shim" and off in (regmap.MUX, regmap.DEMUX):
                rule = "MUX-CLEARED"
            elif regmap.is_switch_reg(tt, off):
                rule = "OVERLAY-ROUTE"
            else:
                continue
            m = r.mask if r.kind == "MW" else regmap.reg_mask(tt, off)
            k = rkey(c, row, off)
            pm, pv, _ = net.get(k, (0, 0, rule))
            net[k] = (pm | m, (pv & ~m) | (r.value & m), rule)
    return net


def landing(ev, match):
    """{control push idx: the sync idx its chain lands at, or INF}."""
    out = {}
    for i, x in enumerate(ev):
        if isinstance(x, Push) and x.control:
            if x.token:
                out[i] = match.get(i, INF)
            else:
                nxt = _later_awaited(ev, i, match)
                out[i] = match[nxt[0]] if nxt else INF
    return out


def _group(writes):
    g = {}
    for w in writes:
        k = rkey(w.col, w.row, w.offset)
        if _in_domain(k):
            g.setdefault(k, []).append((w.trail, w.value))
    return g


class Walk:
    """The register-layer walk under one LOAD_PDI model. `.dirty` holds the domain keys written in the current
    entry. When `snap` is set, `snap(point, image)` is called at each control packet (("pkt", idx); a control push's
    point is its first packet), at each data host push (("dpush", ordinal)) and at the entry end (("end",)), with
    image = {k: value set} for k in `.snap_keys`."""

    def __init__(
        self, model, pdi_model="over", repeat="apply", rules="both", trace=(), snap=None
    ):
        self.m, self.pm, self.rp, self.rules = model, pdi_model, repeat, rules
        self.inv = overlay_invariants(model)
        self.trace, self.snap, self.snap_keys = list(trace), snap, frozenset()
        self.settled, self.red, self.traces, self.seen, self.last_pdi = (
            {},
            [],
            [],
            set(),
            None,
        )
        self.dirty = set()
        # event index of the latest host write or applied LoadPdi per key in the current entry (reset_at: the
        # latest "reset" LoadPdi, which rewrites every key): a chain landing after one of these keeps its values
        self.at, self.touched, self.reset_at = -1, {}, -1
        self.hop_cache = {}

    def put(self, k, vals):
        self.settled[k] = frozenset(vals)
        self.dirty.add(k)

    def view(self, k):
        return self.settled.get(k) or frozenset([regmap.defval(k[2], k[3])])

    def report(self, rule, e, pas, key, detail):
        if (rule, e, pas, key) not in self.seen:
            self.seen.add((rule, e, pas, key))
            self.red.append(Finding(rule, e, pas, detail))

    def run(self):
        for pas, e in sequence(self.m):
            self.entry(pas, e)
        return self.red, self.traces

    def load_pdi(self, x):
        if x.pdi == self.last_pdi and self.rp == "skip":
            return
        self.last_pdi = x.pdi
        if self.pm == "reset":
            self.settled.clear()
            self.reset_at = self.at
        for r in x.records:
            c, row, off = txn_decode.tile_of(r.addr)
            k = rkey(c, row, off)
            if _in_domain(k):
                self.touched[k] = self.at
                self.put(k, ((v & ~r.mask) | (r.value & r.mask) for v in self.view(k)))

    def entry(self, pas, e):
        ev = e.events
        self.dirty, self.touched, self.reset_at = set(), {}, -1
        match = match_syncs(ev)[0]
        land = landing(ev, match)
        writes, window, active, late, open_tok = {}, {}, set(), {}, {}
        dpush = 0  # data (non-control) host pushes so far: an image-diff snap point common to both builds

        def pending(k, skip=None):
            return {v for p in active if p != skip for (_, v) in writes[p].get(k, ())}

        for i, x in enumerate(ev):
            self.at = i
            if isinstance(x, LoadPdi):
                self.load_pdi(x)
            elif isinstance(x, HostWrite):
                self.host(e.name, pas, x, pending, late)
            elif isinstance(x, Push):
                if x.token and x.source == "host" and x.row == 0 and i in match:
                    open_tok[i] = match[i]
                if self.snap and x.source == "host" and not x.control:
                    self.snap(
                        ("dpush", dpush),
                        {
                            k: frozenset(set(self.view(k)) | pending(k))
                            for k in self.snap_keys
                        },
                    )
                    dpush += 1
                if x.control:
                    self.chain(e.name, pas, x, active, writes, pending)
                    writes[i], window[i] = _group(x.writes), (i, land.get(i, INF))
                    active.add(i)
            elif isinstance(x, Sync):
                for p in [p for p in active if land.get(p) == i]:
                    self.land(p, active, writes, window, late)
            for t, s in list(open_tok.items()):
                self.ctrl_id(e.name, pas, ev[t], pending)
                if i >= s:
                    del open_tok[t]
        for p in list(active):
            self.land(p, active, writes, window, late)
        if self.snap:
            self.snap(("end",), {k: self.view(k) for k in self.snap_keys})
        for k in self.trace:
            self.traces.append(
                f"entry={e.name} pass={pas} end {fmt(k)} = {hexs(self.view(k))}"
            )

    def host(self, name, pas, x, pending, late):
        k = rkey(x.col, x.row, x.offset)
        if not _in_domain(k):
            return
        if x.unknown:
            self.report(
                "UNKNOWN-HOST-WRITE",
                name,
                pas,
                (k, x.at),
                f"run-time host write of unknown value to {fmt(k)} (op {x.at}): no register invariant can be proven over it",
            )
            self.dirty.add(k)
            return
        pend = pending(k)
        res = {
            (v & ~x.mask) | (x.value & x.mask) for v in set(self.view(k)) | pend
        } | pend
        if self.rules == "both":
            res |= late.get(k, set())
        self.put(k, res)
        self.touched[k] = self.at
        if (
            x.row == 0
            and x.offset in CTRL_REGS
            and x.kind == "MW"
            and x.mask & regmap.CONTROLLER_ID_MASK
        ):
            want = regmap.controller_id(x.col, 0, rows=self.m.rows)
            if (x.value ^ (want << 8)) & x.mask & regmap.CONTROLLER_ID_MASK:
                self.report(
                    "CTRL-ID-HOST",
                    name,
                    pas,
                    (k, x.at),
                    f"host maskwrite on {fmt(k)} (op {x.at}) writes id {(x.value & x.mask & regmap.CONTROLLER_ID_MASK) >> 8}, expected {want} (columnWiseUniqueIDs=true, rows={self.m.rows})",
                )

    def chain(self, name, pas, x, active, writes, pending):
        others = {}
        for p in active:
            for k, lst in writes[p].items():
                others.setdefault(k, set()).update(v for _, v in lst)
        suspect = {
            k
            for k, (m, v, _) in self.inv.items()
            if any((u & m) != v for u in set(self.view(k)) | others.get(k, set()))
        }
        own, own_inv, pkt = {}, set(), None
        for w in x.writes:
            if w.pkt != pkt:
                pkt = w.pkt
                if pkt in x.hops:
                    self.hops_ok(name, pas, x, pkt, own, others)
                for k in suspect | own_inv:
                    m, v, rule = self.inv[k]
                    # own[k] replaces view(k) even for trails this chain has not written: safe, because the
                    # chain's first packet check (before any of its own writes) already checked view(k)
                    bad = [u for u in self.vals(k, own, others) if (u & m) != v]
                    if bad:
                        self.report(
                            rule,
                            name,
                            pas,
                            k,
                            f"at packet {pkt} of the chain on shim {x.col} MM2S {x.chan} (op {x.at}): {fmt(k)} may hold {hexs(bad)}; the overlay needs (mask 0x{m:x}) = 0x{v:x}",
                        )
                if self.snap:
                    img = {k: self.vals(k, own, others) for k in self.snap_keys}
                    self.snap(("pkt", pkt), img)
            k = rkey(w.col, w.row, w.offset)
            if not _in_domain(k):
                continue
            own.setdefault(k, {})[w.trail] = w.value
            if k in self.inv:
                own_inv.add(k)

    def vals(self, k, own, others):
        """The possible values of `k` at a packet of the current chain: the chain's own latest write per trail (else
        the image), plus every value of the chains in flight with it."""
        return frozenset(
            (set(own[k].values()) if k in own else set(self.view(k)))
            | others.get(k, set())
        )

    def hops_ok(self, name, pas, x, pkt, own, others):
        """Hop presence: every stream-switch hop sbx_model's walk (input_physical.mlir) assigns to this packet must be
        implemented by the decoded image (overlay CDO + TXN + payload), for every possible value, and no master the
        walk does not use may carry the packet on from a walked hop."""
        pid, hops = x.hops[pkt]
        for c, r, b, ch, (arb, msel), masters in hops:
            tt = regmap.tile_type(r)
            cfg = rkey(c, r, regmap.slave_cfg_reg(tt, b, ch))
            slots = [rkey(c, r, o) for o in regmap.slot_regs(tt, b, ch)]
            msts = [rkey(c, r, regmap.master_reg(tt, mb, mch)) for mb, mch in masters]
            mine = {k[3] for k in msts}
            extra = [rkey(c, r, o) for o in regmap.master_regs(tt) if o not in mine]
            state = tuple(self.vals(k, own, others) for k in [cfg, *slots, *msts])
            xstate = tuple(self.vals(k, own, others) for k in extra)
            ck = (pid, arb, msel, len(slots), state, xstate)
            if ck not in self.hop_cache:
                self.hop_cache[ck] = _hop_verdict(
                    pid,
                    arb,
                    msel,
                    state[0],
                    state[1 : 1 + len(slots)],
                    state[1 + len(slots) :],
                    xstate,
                )
            why = self.hop_cache[ck]
            if why:
                self.report(
                    "HOP-ABSENT",
                    name,
                    pas,
                    (c, r, b, ch, pid),
                    f"packet {pkt} (id {pid}) of the chain on shim {x.col} MM2S {x.chan} (op {x.at}): hop ({c},{r}) {b}:{ch} amsel<{arb}>({msel}) is not in the register image: {why}",
                )

    def land(self, p, active, writes, window, late):
        active.discard(p)
        s0, s1 = window[p]
        ov = [
            q for q, (a, b) in window.items() if q != p and a < s1 and s0 < b
        ]  # in flight together with p
        for k, lst in writes[p].items():
            vals = set({t: v for t, v in lst}.values())
            late.setdefault(k, set()).update(v for _, v in lst)
            for q in ov:
                vals |= {v for _, v in writes[q].get(k, ())}
            if max(self.touched.get(k, -1), self.reset_at) > s0:
                # a host write or LoadPdi after p's push is unordered against p's packets: p may have landed first
                vals |= self.view(k)
            self.put(k, vals)

    def ctrl_id(self, name, pas, p, pending):
        k = rkey(p.col, 0, regmap.shim_ctrl(p.dir, p.chan))
        want = regmap.controller_id(p.col, 0, rows=self.m.rows)
        bad = sorted(
            {
                (v & regmap.CONTROLLER_ID_MASK) >> 8
                for v in set(self.view(k)) | pending(k)
            }
            - {want}
        )
        if bad:
            self.report(
                "CTRL-ID",
                name,
                pas,
                (k, p.at),
                f"token push on shim {p.col} {DIRN[p.dir]} {p.chan} (op {p.at}): Controller_ID may be {bad} before its sync, expected {want} (columnWiseUniqueIDs=true, rows={self.m.rows})",
            )


def _slot_match(v, pid):
    return bool(v & regmap.SLOT_EN) and not (
        (pid ^ ((v & regmap.SLOT_ID) >> 24)) & ((v & regmap.SLOT_MASK) >> 16)
    )


def _carries(v, arb, msel):
    return (
        bool(v & regmap.PORT_EN and v & regmap.PKT_EN)
        and (v & regmap.MST_ARB) == arb
        and bool((v >> (3 + msel)) & 1)
    )


def _hop_verdict(pid, arb, msel, cfg, slots, msts, extra=()):
    """ "" if the hop amsel<arb>(msel) for packet id `pid` holds in every possible value, else the reason. `cfg` is
    the slave port config's value set, `slots` its four slot registers' value sets, `msts` the value sets of the
    masters the amsel drives, `extra` those of every other master of the tile. Every walked master must carry the
    arbiter and msel in packet mode and keep the header (a control packet needs it at the tile control port); no
    enabled slot may match the id with another arbiter/msel; no extra master may carry the arbiter and msel, or the
    packet goes somewhere the walk does not track."""
    if any(not (v & regmap.PORT_EN and v & regmap.PKT_EN) for v in cfg):
        return f"slave port not enabled in packet mode ({hexs(cfg)})"
    for vs in slots:
        for v in vs:
            if _slot_match(v, pid) and (
                (v & regmap.SLOT_MSEL) >> 4,
                v & regmap.SLOT_ARB,
            ) != (msel, arb):
                return f"an enabled slot matches id {pid} with amsel<{v & regmap.SLOT_ARB}>({(v & regmap.SLOT_MSEL) >> 4})"
    if not any(all(_slot_match(v, pid) for v in vs) for vs in slots):
        return f"no slot matches id {pid} in every possible value ({[hexs(vs) for vs in slots]})"
    for vs in msts:
        for v in vs:
            if not _carries(v, arb, msel):
                return f"master 0x{v:x} does not carry arbiter {arb} msel {msel}"
            if v & regmap.MST_DROP_HEADER:
                return f"master 0x{v:x} drops the packet header (a control packet needs it at the tile control port)"
    for vs in extra:
        for v in vs:
            if _carries(v, arb, msel):
                return f"a master the walk does not use (0x{v:x}) also carries arbiter {arb} msel {msel}: the packet goes elsewhere too"
    return ""


def walk_problems(model):
    """One WALK finding per walk problem sbx_model reported for an entry, including walks that still reached some
    tile."""
    return [Finding("WALK", e.name, 0, p) for e in model.runlist for p in e.problems]


def register_layer(model, pdi_model="over", repeat="apply", rules="both", trace=()):
    return Walk(model, pdi_model, repeat, rules, trace).run()


def overlap_report(model):
    """(entry, col, row, offset, host kind, push op index) for every address (any tile type) a host write touches
    after a control push's payload write to it, in the same entry, at the same or an earlier epoch -- event order,
    a conservative superset of the spec's "earlier epoch" list (a host write racing a still-pending payload write
    in the same epoch is at least as unordered as one in a strictly earlier epoch). Pass 0 only, one token. A
    run-time host write of unknown value is included (its address may still collide) and its kind marked
    "(unknown)"."""
    rows = []
    for pas, e in sequence(model):
        if pas:
            break
        written = {}
        for x in e.events:
            if isinstance(x, Push) and x.control:
                for w in x.writes:
                    written.setdefault((w.col, w.row, w.offset), x.at)
            elif isinstance(x, HostWrite):
                a = (x.col, x.row, x.offset)
                if a in written and written[a] < x.at:
                    kind = f"{x.kind}(unknown)" if x.unknown else x.kind
                    rows.append((e.name, x.col, x.row, x.offset, kind, written[a]))
    return rows


Diff = namedtuple("Diff", "key reg field mask base new first count")


def seed_check(model, required=False):
    """FT5's seed cross-check: every ctrl_pkt_overlay_seed.json entry must have a record in the loaded overlay CDO
    (SEED-NO-RECORD) and agree with each such record under the record's mask (SEED-MISMATCH), and every overlay
    shim Mux_Config record must have a seed entry (SEED-NO-ENTRY: a column the seed omits would otherwise escape
    the removal and residue checks). A build with no seed file (before G3) is green unless the caller requires one
    (--seed-required): then SEED-ABSENT.
    """
    if model.seed is None:
        return (
            [Finding("SEED-ABSENT", "init", 0, "no ctrl_pkt_overlay_seed.json")]
            if required
            else []
        )
    recs = {}
    for x in model.init.events:
        if isinstance(x, LoadPdi):
            for r in x.records:
                recs.setdefault(txn_decode.tile_of(r.addr), []).append(r)
    red = []
    for (c, row, off), v in sorted(model.seed.items()):
        rs = recs.get((c, row, off))
        if not rs:
            red.append(
                Finding(
                    "SEED-NO-RECORD",
                    "init",
                    0,
                    f"seed ({c},{row},0x{off:x}) = 0x{v:x} has no CDO record in the loaded overlay",
                )
            )
        for r in rs or ():
            if (v & r.mask) != (r.value & r.mask):
                red.append(
                    Finding(
                        "SEED-MISMATCH",
                        "init",
                        0,
                        f"({c},{row},0x{off:x}): seed 0x{v:x}, CDO record (mask 0x{r.mask:x}, value 0x{r.value:x})",
                    )
                )
    for c, row, off in sorted(recs):
        if (
            regmap.tile_type(row) == "shim"
            and off == regmap.MUX
            and (c, row, off) not in model.seed
        ):
            red.append(
                Finding(
                    "SEED-NO-ENTRY",
                    "init",
                    0,
                    f"overlay CDO record ({c},{row},0x{off:x}) has no seed entry",
                )
            )
    return red


def image_diff(base, new):
    """Register-layer images of two builds of one arm (CDO over current, repeated loads applied), compared at every
    surviving control packet (stream_diff alignment), every data host push and every entry end, across the runlist
    twice; one Diff per distinct (register field, base values, new values), with its first point and count.

    Per entry, two runs of both walkers: a dry run finds the keys either build writes in the entry; the walkers are
    rewound to their state before it; the real run snapshots those keys plus every key whose value already differs
    between the builds (a stale bit from an earlier entry differs at every point without being written). Findings
    the walkers collect here are not reported: the plain mode reports them. Runlists that differ, or streams that do
    not align as removal-only, raise SystemExit."""
    if len(base.runlist) != len(new.runlist):
        raise SystemExit(
            f"image diff: runlists differ ({len(base.runlist)} vs {len(new.runlist)} entries)"
        )
    wb, wn = Walk(base), Walk(new)
    seen = {}
    for (pas, eb), (_, en) in zip(sequence(base), sequence(new)):
        if eb.name != en.name:
            raise SystemExit(f"image diff: runlists differ ({eb.name} vs {en.name})")
        bp = (
            sync_model.packet_list(stream_diff.entry_words(base.prj, eb.name))
            if eb.name != "init"
            else []
        )
        np_ = (
            sync_model.packet_list(stream_diff.entry_words(new.prj, en.name))
            if en.name != "init"
            else []
        )
        _, mapping, bad = stream_diff.align(
            bp, np_, stream_diff.removable_for(new.seed, eb, bp)
        )
        if bad:
            raise SystemExit(
                f"image diff: {eb.name}: streams do not align ({bad}); run stream_diff.py first"
            )
        saved = [(w, dict(w.settled), w.last_pdi) for w in (wb, wn)]
        stale = {
            k for k in wb.settled.keys() | wn.settled.keys() if wb.view(k) != wn.view(k)
        }
        for w, e in ((wb, eb), (wn, en)):
            w.snap = None
            w.entry(pas, e)
        watch = frozenset(stale | wb.dirty | wn.dirty)
        for w, st, lp in saved:
            w.settled, w.last_pdi = st, lp
        sb, sn = {}, {}
        wb.snap_keys = wn.snap_keys = watch
        wb.snap = lambda pt, img: sb.__setitem__(pt, img)
        wn.snap = lambda pt, img: sn.__setitem__(
            ("pkt", mapping[pt[1]]) if pt[0] == "pkt" else pt, img
        )
        wb.entry(pas, eb)
        wn.entry(pas, en)
        for pt in sb.keys() & sn.keys():
            for k in watch:
                a, b = sb[pt][k], sn[pt][k]
                if a == b:
                    continue
                name = regmap.registers(k[2]).get(k[3], hex(k[3]))
                for f, (fm, _) in (
                    regmap.fields(k[2], k[3]) or {"WORD": (0xFFFFFFFF, 0)}
                ).items():
                    fa, fb = frozenset(v & fm for v in a), frozenset(v & fm for v in b)
                    if fa != fb:
                        key = (k, name, f, fm, fa, fb)
                        if key in seen:
                            seen[key][1] += 1
                        else:
                            seen[key] = [(eb.name, pas, pt), 1]
    return [
        Diff(k, name, f, fm, fa, fb, first, n)
        for (k, name, f, fm, fa, fb), (first, n) in seen.items()
    ]


def g3_diffs_ok(diffs, model):
    """OK iff every diff is a stale data mux bit: on a shim's MUX_CONFIG, outside the column's trunk field (the mask
    of the overlay's own Mux_Config record for that column), and in the stale direction -- the new build keeps every
    bit the base holds in that field."""
    trunk = {
        k[0]: m
        for k, (m, _, _) in overlay_invariants(model).items()
        if k[2] == "shim" and k[3] == regmap.MUX
    }
    bad = [
        d
        for d in diffs
        if d.key[2] != "shim"
        or d.reg != "MUX_CONFIG"
        or d.mask & trunk.get(d.key[0], 0xFFFFFFFF)
        or any(b & ~n for b in d.base for n in d.new)
    ]
    return not bad, bad


def check(model, rules="both", seed_required=False, trace=()):
    red, stats = token_layer(model)
    red += walk_problems(model)
    traces = {}
    for pm, rp in MODELS:
        r, t = register_layer(model, pm, rp, rules, trace)
        red += [Finding(f.rule, f.entry, f.pas, f"[{pm}/{rp}] {f.detail}") for f in r]
        traces[(pm, rp)] = t
    red += seed_check(model, seed_required)
    return red, stats, traces


def _trace_arg(s):
    c, r, off = s.split(",")
    return rkey(int(c), int(r), int(off, 0))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("prj")
    ap.add_argument("--entries")
    ap.add_argument("--rules", choices=("both", "stream"), default="both")
    ap.add_argument("--overlap")
    ap.add_argument("--diff")
    ap.add_argument("--seed-required", action="store_true")
    ap.add_argument("--trace", action="append", default=[])
    a = ap.parse_args(argv)
    ents = a.entries.split(",") if a.entries else None
    try:
        m = sync_model.load(a.prj, ents)
        other = sync_model.load(a.diff, ents) if a.diff else None
    except (SystemExit, OSError) as e:
        print(f"sync_sat: input error: {e}", file=sys.stderr)
        return 2
    if other is not None:
        return image_diff_main(m, other)
    red, stats, traces = check(
        m, a.rules, a.seed_required, [_trace_arg(t) for t in a.trace]
    )
    rows = overlap_report(m)
    if a.overlap:
        with open(a.overlap, "w") as f:
            for r in rows:
                f.write(f"{r[0]}\t{r[1]}\t{r[2]}\t0x{r[3]:x}\t{r[4]}\t{r[5]}\n")
    for f in red:
        print(f)
    for (pm, rp), t in traces.items():
        for line in t:
            print(f"TRACE [{pm}/{rp}] {line}")
    print(
        f"sync_sat: {'RED' if red else 'GREEN'} entries={len(m.runlist)} findings={len(red)} "
        f"tokenless_data={stats['tokenless_data']} tokenless_data_unclosed={stats['tokenless_data_unclosed']} "
        f"tokenless_ctrl_ordered={stats['tokenless_ctrl_ordered']} unknown_words={stats['unknown_words']} "
        f"overlap={len({(r[1], r[2], r[3]) for r in rows})} seed={'absent' if m.seed is None else 'present'}"
    )
    return 1 if red else 0


def image_diff_main(base, new):
    """The --diff mode: exit 0 when every field difference is G3-shaped (G3-CLASS: OK), 1 when one is not (BAD), 2
    when the diff cannot be computed (the runlists differ or the streams do not align as removal-only).
    """
    try:
        diffs = image_diff(base, new)
    except SystemExit as e:
        print(f"sync_sat: input error: {e}", file=sys.stderr)
        return 2
    ok, bad = g3_diffs_ok(diffs, base)
    for d in diffs:
        print(
            f"DIFF {fmt(d.key)} {d.field} base={hexs(d.base)} new={hexs(d.new)} first={d.first} count={d.count}"
            + ("  <-- not a stale data mux bit" if d in bad else "")
        )
    print(f"IMAGE-DIFF: {len(diffs)} field(s); G3-CLASS: {'OK' if ok else 'BAD'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
