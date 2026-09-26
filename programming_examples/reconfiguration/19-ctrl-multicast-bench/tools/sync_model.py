#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""sync_sat's input: what the device executes, as ordered events per runtime entry.

From each entry's TXN: host register writes, shim pushes (a write to a shim task-queue register; bit 31 = token
issue) with the BD chain each starts (resolved from the BD blockwrites and DDR patches before it), syncs, and
LOAD_PDIs with their CDO records. A push is control when its BDs lie on the one argument whose BD lengths over the
entry's MM2S pushes cover the shipped payload exactly (sbx_model's rule, here from the TXN); a control push carries
the payload writes its BDs cover, in chain order, each resolved to the tiles its packet reaches by sbx_model's walk
of the entry's design device in input_physical.mlir -- the one intermediate read, for packet destinations only. A
payload write to a shim task-queue register is itself a push (source 'payload'). Files the JSON names are found
in the .prj by basename."""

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
BD_BASE, BD_STRIDE, BD_END = 0x1D000, 0x20, 0x1D200


@dataclass
class BD:
    bd: int
    arg: int
    off: int
    words: int
    unknown: bool = False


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
    col: int
    row: int
    offset: int
    value: int
    mask: int = 0xFFFFFFFF
    kind: str = "W"
    at: int = 0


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
    seed: dict = None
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


def _chain(bdw, patch, unknown, col, start):
    out, bd, seen = [], start, set()
    while True:
        if bd in seen:
            raise SystemExit(f"shim {col}: BD chain loops at BD {bd}")
        seen.add(bd)
        if (col, bd) not in bdw:
            raise SystemExit(
                f"shim {col}: push of BD {bd} with no BD blockwrite before it"
            )
        w = bdw[(col, bd)]
        arg, plus = patch.get((col, bd), (-1, w[1]))
        out.append(BD(bd, arg, plus // 4, w[0], (col, bd) in unknown))
        if not (w[7] >> 26) & 1:
            return out
        bd = (w[7] >> 27) & 0xF


def host_events(prj, ops):
    ev, bdw, patch, unknown = [], {}, {}, set()
    for k, o in enumerate(ops):
        if o.kind in ("W", "MW", "BW"):
            c, r, off = txn_decode.tile_of(o.addr)
            if o.kind == "BW":
                i = _bd(off) if r == 0 else None
                if i is not None and len(o.data) == 8:
                    bdw[(c, i)] = o.data
                    patch.pop((c, i), None)
                    unknown.discard((c, i))
                ev += [
                    HostWrite(c, r, off + 4 * j, v, kind="BW", at=k)
                    for j, v in enumerate(o.data)
                ]
                continue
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
                bds = _chain(bdw, patch, unknown, c, o.value & regmap.QUEUE_START_BD)
                ev.append(
                    Push(c, 0, d, ch, bool(o.value & regmap.QUEUE_TOKEN), bds, at=k)
                )
        elif o.kind == "PATCH":
            c, r, off = txn_decode.tile_of(o.addr)
            i = _bd(off - 4) if r == 0 else None
            if i is not None:
                patch[(c, i)] = (o.arg, o.plus)
        elif o.kind == "UPDREG":
            c, r, off = txn_decode.tile_of(o.addr)
            if r == 0 and BD_BASE <= off < BD_END:
                unknown.add((c, (off - BD_BASE) // BD_STRIDE))
        elif o.kind == "SYNC":
            ev.append(Sync(*o.sync, at=k))
        elif o.kind == "LOADPDI":
            ev.append(LoadPdi(o.pdi, cdo_decode.pdi_records(prj, o.pdi), at=k))
        # SCRATCH, PREEMPT: no register, token or payload effect modelled
    return ev


def require_known(p, where):
    for b in p.bds:
        if b.unknown:
            raise SystemExit(
                f"{where}: control BD {b.bd} on shim {p.col} is set at run time (UPDATE_REG)"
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
    i = inst[name]
    ev = host_events(prj, txn_decode.decode_file(_local(prj, i["TXN_ctrl_code_file"])))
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
            f"{prj} {name}: no unique argument covers the {len(words)}-word payload: {dict(tot)}"
        )
    e.control_arg = args[0]
    dname = sbx_model.design_device(prj, name)
    if dname not in devices:
        devices[dname] = sbx_model.Device(
            open(f"{prj}/input_physical.mlir").read(), dname
        )
    dev, pkts = devices[dname], packet_list(words)
    index = {off: n for n, (off, _, _, _) in enumerate(pkts)}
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
            raise SystemExit(
                f"{prj} {name}: shim {x.col} chain mixes control and data BDs"
            )
        require_known(x, f"{prj} {name}")
        x.control, x.chain = True, chain
        for b in x.bds:
            if b.off not in index:
                raise SystemExit(
                    f"{prj} {name}: BD {b.bd} on shim {x.col} starts inside a packet"
                )
            n = index[b.off]
            while n < len(pkts) and pkts[n][0] < b.off + b.words:
                _, pid, hdr, data = pkts[n]
                tiles, hops, probs = _walk(devices, dname, dev, x.col, x.chan, pid)
                x.hops[n] = (pid, hops)
                e.problems += [
                    f"packet {n} (id {pid}) from shim {x.col} MM2S {x.chan}: {p}"
                    for p in probs
                ]
                if not tiles:
                    raise SystemExit(
                        f"{prj} {name}: id {pid} from shim {x.col} MM2S {x.chan} reaches no tile: {probs}"
                    )
                for (tc, tr), trails in sorted(tiles.items()):
                    for trail in trails:
                        for j, v in enumerate(data):
                            off = (hdr & 0xFFFFF) + 4 * j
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
                                    )
                                )
                n += 1
        chain += 1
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
    seedf = f"{prj}/ctrl_pkt_overlay_seed.json"
    seed = None
    if os.path.exists(seedf):
        seed = {
            (s["col"], s["row"], s["offset"]): s["value"]
            for s in json.load(open(seedf))["seed"]
        }
    hdr = txn_decode.decode(
        open(_local(prj, inst["init"]["TXN_ctrl_code_file"]), "rb").read()
    )[0]
    return Model(prj, init, run, seed, regmap.rows_of(hdr))
