#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""sync_sat's input: what the device executes, as ordered events per runtime entry.

From each entry's TXN: host register writes, shim pushes (a write to a shim task-queue register; bit 31 = token
issue, bits 23:16 = repeat count, AIEDmaToNpu.cpp:213-236) with the BD chain each starts (resolved from the BD
blockwrites and DDR patches before it), syncs, and LOAD_PDIs with their CDO records. A push is control when its BDs
lie on the one argument whose BD lengths over the entry's MM2S pushes cover the shipped payload exactly (sbx_model's
rule, here from the TXN); a control push carries the payload writes its BDs cover, in chain order, each resolved to
the tiles its packet reaches by sbx_model's walk of the entry's design device -- named from npu_materialized.mlir
(sbx_model.design_device) and walked over the routed switchboxes of input_physical.mlir (sbx_model.Device), the two
intermediate reads, for packet destinations only. A payload write to a shim task-queue register is itself a push
(source 'payload'). Files the JSON names are found in the .prj by basename.

Register or queue state this module cannot model precisely is refused rather than guessed: a queue or ctrl register
set at run time (UPDATE_REG); a control push whose BD chain reaches a BD with any run-time-set word; any push --
control or data -- whose BD chain reaches a BD with a run-time-set CRITICAL_BD_WORDS word (the length and
next_bd/use_next/valid, which this module reads, and the packet fields, refused conservatively) -- a stale
blockwrite there would resolve the chain or the control-argument vote wrongly and say nothing; a control push with a
nonzero repeat count; a write that touches BD or task-queue register state outside the modelled shapes (a full
8-word BD blockwrite, or a lone write to the queue register that starts a push); a control-payload write into a shim
DMA BD register (BD state the payload sets is not tracked); a pushed BD with its valid bit clear; a DDR patch that
does not target a BD's address word; and a LOAD_PDI naming a device other than the one the walk uses. A data push
whose BD reaches only a run-time-set word this module does not use for it (the buffer address, or a dims/strides
word -- the data-plane contract covers those) is accepted; its unknown words are recorded on the push
(`Push.unknown_words`) rather than silently dropped."""

import json
import os
import struct
from collections import Counter
from dataclasses import dataclass, field

import cdo_decode
import regmap
import sbx_model
import txn_decode

QUEUES = {regmap.shim_queue(d, c): (d, c) for d in (0, 1) for c in (0, 1)}
CTRLS = {regmap.shim_ctrl(d, c) for d in (0, 1) for c in (0, 1)}
BD_BASE, BD_STRIDE, BD_END = 0x1D000, 0x20, 0x1D200
QUEUE_REPEAT_MASK, QUEUE_REPEAT_LSB = 0xFF0000, 16  # AIEDmaToNpu.cpp:213-236

# The shim (row 0) 8-word BD layout (AIEDmaToNpu.cpp:747-791, WriteBdToBlockWritePattern's isShimNOCTile branch;
# xaie2pgbl_params.h:16304-16429, XAIE2PGBL_NOC_MODULE_DMA_BD0_0.._7): word 0 is BUFFER_LENGTH; word 1 is
# BASE_ADDRESS (low); word 2 is ENABLE_PACKET/OUT_OF_ORDER_BD_ID/PACKET_ID/PACKET_TYPE (and BASE_ADDRESS high bits);
# words 3-6 are D0/D1/D2 size and stride, burst length, and iteration current/size/stride; word 7 is
# NEXT_BD/USE_NEXT_BD/VALID_BD and the lock fields. This module reads word 0 (BD.words, the control-argument vote
# and a chain's packet coverage) and word 7 (chain traversal). Word 1 (the address) matters only on the control
# path (a control BD's offset into the payload), where require_known refuses any run-time-set word. Word 2 (the
# packet fields) is not read; a run-time-set word 2 is refused conservatively. Words 3-6 (dims/strides) are never
# read; the data-plane contract (not this safety model) covers them.
CRITICAL_BD_WORDS = {0, 2, 7}


@dataclass
class BD:
    bd: int
    arg: int
    off: int
    words: int
    unknown: bool = False
    unknown_words: (
        tuple
    ) = ()  # word indices set at run time (CRITICAL_BD_WORDS already refused before a BD exists)


@dataclass
class PayloadWrite:
    col: int
    row: int
    offset: int
    value: int
    chain: int
    trail: tuple
    pkt: int


@dataclass
class Push:
    col: int
    row: int
    dir: int
    chan: int
    token: bool
    bds: list = field(default_factory=list)
    control: bool = False
    source: str = "host"
    writes: list = field(default_factory=list)
    chain: int = -1
    at: int = 0
    hops: dict = field(
        default_factory=dict
    )  # control: pkt index -> (pid, ((c, r, bundle, ch, (arb, msel), masters), ...))
    repeat: int = 0
    unknown_words: (
        tuple
    ) = ()  # (bd, word index) set at run time; harmless here (a data push), refused if control


@dataclass
class Sync:
    col: int
    row: int
    dir: int
    chan: int
    ncol: int = 1
    nrow: int = 1
    at: int = 0


@dataclass
class HostWrite:
    """A host register write. When `unknown` is set (an UPDATE_REG at run time), `value` is None and `mask` is not
    meaningful -- check `unknown` before reading either."""

    col: int
    row: int
    offset: int
    value: int | None
    mask: int = 0xFFFFFFFF
    kind: str = "W"
    at: int = 0
    unknown: bool = False


@dataclass
class LoadPdi:
    pdi: int
    records: list
    at: int = 0


@dataclass
class Entry:
    name: str
    events: list
    control_arg: int = -1
    payload_words: int = 0
    problems: list = field(
        default_factory=list
    )  # walk problems (sbx_model), reported by sync_sat as WALK


@dataclass
class Model:
    prj: str
    init: Entry
    runlist: list
    rows: int = 6  # the device's row count, from the init TXN header (regmap.rows_of)


def _local(prj, path):
    p = os.path.join(prj, os.path.basename(path))
    if not os.path.exists(p):
        raise SystemExit(f"{prj}: missing {os.path.basename(path)}")
    return p


def instances(prj):
    cfg = json.load(open(f"{prj}/ctrl_pkt_overlay_config.json"))["xrt-kernels"][0]
    return {i["id"]: i for i in cfg["instance"]}, [i["id"] for i in cfg["instance"]]


def runlist(prj, entries=None):
    inst, order = instances(prj)
    names = list(entries) if entries else [n for n in order if n != "init"]
    bad = [n for n in names if n not in inst or n == "init"]
    if bad:
        raise SystemExit(
            f"{prj}: not a runtime entry of ctrl_pkt_overlay_config.json: {bad}"
        )
    return names


def packet_list(words):
    """(word offset, pid, control header, data) per packet; layout as sbx_model.packets."""
    out, k = [], 0
    while k < len(words):
        if (
            words[k + 1] >> 22
        ) & 0x3:  # control header operation, bits 23:22 (AIETargetNPU.cpp:601); 0 = write
            raise SystemExit(
                f"control packet at word {k} is not a write (op {(words[k + 1] >> 22) & 0x3})"
            )
        beats = ((words[k + 1] >> 20) & 0x3) + 1
        out.append(
            (k, words[k] & 0x1F, words[k + 1], tuple(words[k + 2 : k + 2 + beats]))
        )
        k += 2 + beats
    return out


def _bd(off):
    if BD_BASE <= off < BD_END and (off - BD_BASE) % BD_STRIDE == 0:
        return (off - BD_BASE) // BD_STRIDE
    return None


def _overlaps(lo, hi, lo2, hi2):
    return lo < hi2 and lo2 < hi


def _chain(bdw, patch, unknown, col, start, where):
    """The BD chain a push starting at BD `start` runs, resolved from `bdw`/`patch`. Any push -- control or data --
    whose chain reaches a BD with a run-time-set CRITICAL_BD_WORDS word raises immediately: a stale blockwrite
    there would resolve the chain or the control-argument vote wrongly and say nothing (the packet fields are
    refused conservatively). Any other run-time-set word (the buffer address, a dims/strides word) does not raise
    here -- it is recorded on the returned BD (`unknown`, `unknown_words`), and only a push later confirmed control
    refuses on it (require_known)."""
    out, bd, seen = [], start, set()
    while True:
        if bd in seen:
            raise SystemExit(f"shim {col}: BD chain loops at BD {bd}")
        seen.add(bd)
        if (col, bd) not in bdw:
            raise SystemExit(
                f"shim {col}: push of BD {bd} with no BD blockwrite before it"
            )
        words = unknown.get((col, bd), set())
        fatal = words & CRITICAL_BD_WORDS
        if fatal:
            raise SystemExit(
                f"{where}: BD {bd} on shim {col} word(s) {sorted(fatal)} set at run time (UPDATE_REG)"
            )
        w = bdw[(col, bd)]
        if not (w[7] >> 25) & 1:
            raise SystemExit(f"{where}: pushed BD {bd} on shim {col} has valid=0")
        arg, plus = patch.get((col, bd), (-1, w[1]))
        out.append(BD(bd, arg, plus // 4, w[0], bool(words), tuple(sorted(words))))
        if not (w[7] >> 26) & 1:
            return out
        bd = (w[7] >> 27) & 0xF


def host_events(prj, name, ops):
    """Ordered HostWrite/Push/Sync/LoadPdi events of one entry's decoded TXN ops. `name` is only for messages."""
    where = f"{prj} {name}"
    ev, bdw, patch, unknown = (
        [],
        {},
        {},
        {},
    )  # unknown: (col, bd) -> set of word indices set at run time
    for k, o in enumerate(ops):
        if o.kind in ("W", "MW", "BW"):
            c, r, off = txn_decode.tile_of(o.addr)
            if o.kind == "BW":
                n = len(o.data)
                touches = r == 0 and (
                    _overlaps(off, off + 4 * n, BD_BASE, BD_END)
                    or any(_overlaps(off, off + 4 * n, q, q + 4) for q in QUEUES)
                )
                if touches and (_bd(off) is None or n != 8):
                    raise SystemExit(
                        f"{where}: shim {c} BW at 0x{off:x} ({n} words) is not a clean 8-word "
                        "BD blockwrite (touches BD or task-queue register state)"
                    )
                i = _bd(off) if r == 0 else None
                if i is not None:
                    bdw[(c, i)] = o.data
                    patch.pop((c, i), None)
                    unknown.pop((c, i), None)
                ev += [
                    HostWrite(c, r, off + 4 * j, v, kind="BW", at=k)
                    for j, v in enumerate(o.data)
                ]
                continue
            if r == 0 and _overlaps(off, off + 4, BD_BASE, BD_END):
                raise SystemExit(
                    f"{where}: shim {c} {o.kind} at 0x{off:x} touches a BD word directly (not a block write)"
                )
            if r == 0 and o.kind == "MW" and off in QUEUES:
                raise SystemExit(
                    f"{where}: shim {c} MW at 0x{off:x} touches a task-queue register"
                )
            ev.append(
                HostWrite(
                    c,
                    r,
                    off,
                    o.value,
                    o.mask if o.kind == "MW" else 0xFFFFFFFF,
                    o.kind,
                    k,
                )
            )
            if o.kind == "W" and r == 0 and off in QUEUES:
                d, ch = QUEUES[off]
                bds = _chain(
                    bdw, patch, unknown, c, o.value & regmap.QUEUE_START_BD, where
                )
                repeat = (o.value & QUEUE_REPEAT_MASK) >> QUEUE_REPEAT_LSB
                uw = tuple((b.bd, w) for b in bds for w in b.unknown_words)
                ev.append(
                    Push(
                        c,
                        0,
                        d,
                        ch,
                        bool(o.value & regmap.QUEUE_TOKEN),
                        bds,
                        at=k,
                        repeat=repeat,
                        unknown_words=uw,
                    )
                )
        elif o.kind == "PATCH":
            c, r, off = txn_decode.tile_of(o.addr)
            i = _bd(off - 4) if r == 0 else None
            if i is None:
                raise SystemExit(
                    f"{where}: PATCH at shim {c} row {r} 0x{off:x} does not target a BD address word"
                )
            patch[(c, i)] = (o.arg, o.plus)
        elif o.kind == "UPDREG":
            c, r, off = txn_decode.tile_of(o.addr)
            if r == 0 and off in QUEUES:
                raise SystemExit(
                    f"{where}: shim {c} task-queue register 0x{off:x} is set at run time (UPDATE_REG)"
                )
            if r == 0 and off in CTRLS:
                raise SystemExit(
                    f"{where}: shim {c} DMA channel control register 0x{off:x} is set at run time (UPDATE_REG)"
                )
            if r == 0 and BD_BASE <= off < BD_END:
                bd_i, word_i = (off - BD_BASE) // BD_STRIDE, (
                    off - BD_BASE
                ) % BD_STRIDE // 4
                unknown.setdefault((c, bd_i), set()).add(word_i)
            else:
                ev.append(HostWrite(c, r, off, None, kind="UPDREG", at=k, unknown=True))
        elif o.kind == "SYNC":
            ev.append(Sync(*o.sync, at=k))
        elif o.kind == "LOADPDI":
            ev.append(LoadPdi(o.pdi, cdo_decode.pdi_records(prj, o.pdi), at=k))
        elif o.kind in ("SCRATCH", "PREEMPT"):
            pass  # no register, token or payload effect modelled
        else:
            raise SystemExit(
                f"{where}: TXN op kind {o.kind!r} has no modelled host-event effect"
            )
    return ev


def require_known(p, where):
    """A control push refuses a BD carrying ANY run-time-set word, not only the CRITICAL_BD_WORDS `_chain` already
    refuses for any push: a data-plane word (buffer address, a dims/strides word) is harmless for a data push, but
    a control push's payload delivery depends on it too (sync_sat resolves the payload from the BD's declared
    shape), so it is refused here once a push is confirmed control."""
    for b in p.bds:
        if b.unknown:
            raise SystemExit(
                f"{where}: BD {b.bd} on shim {p.col} word(s) {list(b.unknown_words)} set at run time (UPDATE_REG)"
            )


def require_single_shot(p, where):
    if p.repeat:
        raise SystemExit(
            f"{where}: shim {p.col} MM2S {p.chan} control push repeats the chain {p.repeat} times (unmodelled)"
        )


def _pdi_device(prj, pdi_id):
    """The device name a LOAD_PDI id names: the PDIs list's PDI_file basename (cdo_decode.pdi_records' own rule)."""
    cfg = json.load(open(f"{prj}/ctrl_pkt_overlay_config.json"))["xrt-kernels"][0]
    pdis = {p["id"]: p["PDI_file"] for p in cfg["PDIs"]}
    if pdi_id not in pdis:
        raise SystemExit(
            f"{prj}: LOAD_PDI id {pdi_id} is not in the PDIs list {sorted(pdis)}"
        )
    return os.path.basename(pdis[pdi_id])[: -len(".pdi")]


def check_pdi_device(prj, ev, dname, where):
    """Refuse a LOAD_PDI in `ev` that names a device other than `dname` and is not the control overlay's own PDI
    (which sbx_model.design_device's candidates already exclude, so it is never a legitimate match to check
    against). Called only from load_entry's payload path, i.e. only for entries that have a ctrl_packet_file and
    so a `dname` to check against; an entry with no payload (e.g. init, which carries the real overlay LOAD_PDI)
    never reaches this check."""
    for x in ev:
        if isinstance(x, LoadPdi):
            pdiname = _pdi_device(prj, x.pdi)
            if not pdiname.startswith(sbx_model.OVERLAY) and pdiname != dname:
                raise SystemExit(
                    f"{where}: LOAD_PDI id {x.pdi} names device {pdiname!r}, but the walk uses design device {dname!r}"
                )


def _bd_packets(pkts, index, boff, bwords, where):
    """Packet indices fully inside the BD's word range [boff, boff + bwords); a packet crossing the end raises."""
    if boff not in index:
        raise SystemExit(f"{where} starts inside a packet")
    n, out = index[boff], []
    while n < len(pkts) and pkts[n][0] < boff + bwords:
        pkt_off, _, _, data = pkts[n]
        if pkt_off + 2 + len(data) > boff + bwords:
            raise SystemExit(
                f"{where}: packet {n} (offset {pkt_off}) runs past the BD's end"
            )
        out.append(n)
        n += 1
    return out


def check_coverage(pkts, visits, where):
    bad = [n for n, v in enumerate(visits) if v != 1]
    if bad:
        raise SystemExit(
            f"{where}: {len(bad)} of {len(pkts)} payload packets are not each covered exactly once by a "
            f"control BD: {bad[:10]}{'...' if len(bad) > 10 else ''}"
        )


def _walk(devices, dname, dev, col, chan, pid):
    """sbx_model's walk, memoized per (design device, shim, channel, id) (llama: ~1.6M payload words per token);
    each hop carries the masters its amsel drives, for sync_sat's hop-presence check."""
    key = ("walk", dname, col, chan, pid)
    if key not in devices:
        tiles, hops, probs = dev.walk_all(col, chan, pid)
        hops = tuple(
            (c, r, b, ch, am, tuple(dev.masters.get((c, r, am), ())))
            for (c, r, b, ch, am) in hops
        )
        devices[key] = (tiles, hops, probs)
    return devices[key]


def load_entry(prj, name, inst, devices):
    where = f"{prj} {name}"
    i = inst[name]
    ev = host_events(
        prj, name, txn_decode.decode_file(_local(prj, i["TXN_ctrl_code_file"]))
    )
    e = Entry(name, ev)
    if "ctrl_packet_file" not in i:
        return e
    raw = open(_local(prj, i["ctrl_packet_file"]), "rb").read()
    words = struct.unpack(f"<{len(raw) // 4}I", raw)
    e.payload_words = len(words)
    tot = Counter()
    for p in ev:
        if isinstance(p, Push) and p.dir == 1:
            for b in p.bds:
                tot[b.arg] += b.words
    args = [a for a, t in tot.items() if t == len(words)]
    if len(args) != 1:
        raise SystemExit(
            f"{where}: no unique argument covers the {len(words)}-word payload: {dict(tot)}"
        )
    e.control_arg = args[0]
    dname = sbx_model.design_device(prj, name)
    check_pdi_device(prj, ev, dname, where)
    if dname not in devices:
        devices[dname] = sbx_model.Device(
            open(f"{prj}/input_physical.mlir").read(), dname
        )
    dev, pkts = devices[dname], packet_list(words)
    index = {off: n for n, (off, _, _, _) in enumerate(pkts)}
    visits = [0] * len(pkts)
    out, chain = [], 0
    for x in ev:
        out.append(x)
        if not (
            isinstance(x, Push)
            and x.dir == 1
            and any(b.arg == e.control_arg for b in x.bds)
        ):
            continue
        if any(b.arg != e.control_arg for b in x.bds):
            raise SystemExit(f"{where}: shim {x.col} chain mixes control and data BDs")
        require_known(x, where)
        require_single_shot(x, where)
        x.control, x.chain = True, chain
        for b in x.bds:
            for n in _bd_packets(
                pkts, index, b.off, b.words, f"{where}: BD {b.bd} on shim {x.col}"
            ):
                visits[n] += 1
                _, pid, hdr, data = pkts[n]
                tiles, hops, probs = _walk(devices, dname, dev, x.col, x.chan, pid)
                x.hops[n] = (pid, hops)
                e.problems += [
                    f"packet {n} (id {pid}) from shim {x.col} MM2S {x.chan}: {p}"
                    for p in probs
                ]
                if not tiles:
                    raise SystemExit(
                        f"{where}: id {pid} from shim {x.col} MM2S {x.chan} reaches no tile: {probs}"
                    )
                for (tc, tr), trails in sorted(tiles.items()):
                    for trail in trails:
                        for j, v in enumerate(data):
                            off = (hdr & 0xFFFFF) + 4 * j
                            if tr == 0 and BD_BASE <= off < BD_END:
                                raise SystemExit(
                                    f"{where}: a payload write reaches the shim BD range at shim {tc} 0x{off:x} "
                                    f"(packet {n}, id {pid}): BD state the payload sets is not modelled"
                                )
                            x.writes.append(
                                PayloadWrite(tc, tr, off, v, chain, trail, n)
                            )
                            if tr == 0 and off in QUEUES:
                                d, ch = QUEUES[off]
                                out.append(
                                    Push(
                                        tc,
                                        0,
                                        d,
                                        ch,
                                        bool(v & regmap.QUEUE_TOKEN),
                                        source="payload",
                                        at=x.at,
                                        repeat=(v & QUEUE_REPEAT_MASK)
                                        >> QUEUE_REPEAT_LSB,
                                    )
                                )
        chain += 1
    check_coverage(pkts, visits, where)
    e.events = out
    return e


def load(prj, entries=None):
    inst, _ = instances(prj)
    devices, cache = {}, {}
    init = load_entry(prj, "init", inst, devices)
    run = []
    for n in runlist(prj, entries):
        if n not in cache:
            cache[n] = load_entry(prj, n, inst, devices)
        run.append(cache[n])
    hdr = txn_decode.decode(
        open(_local(prj, inst["init"]["TXN_ctrl_code_file"]), "rb").read()
    )[0]
    return Model(prj, init, run, regmap.rows_of(hdr))
