#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Per-arm counts of a built arm, read from its emitted artifacts (paper tasks T5 and T11).

  python3 arm_counts.py <prj | elf | build dir> [--entries a,b,...] [--json FILE] [--resets] [--vs OTHER]

Input: a .prj dir; an .elf (its sibling <name>.prj, or llama's <name>_fused.mlir.d); or a build dir, all of whose
.elf files are read (rung 18's whole-context arms are N full ELFs: rows are then labelled <elf stem>:<entry>). A
.prj is any dir holding ctrl_pkt_overlay_config.json (a --reconfig-method fold) or full_elf_config.json (a plain
--get-full-elf, as the whole-context arms and llama's shipped expand build). An entry's TXN is the main device's
npu_insts_full_elf_main_<entry>.bin when the .prj holds it (the plain-full-ELF JSON can name another device's TXN),
else the file the JSON names. Rows: each ELF's main:init (when it has one), then its runtime entries in JSON order
(or --entries).

Terms. Every entry, any method, from its TXN (txn_decode):
  W BW MW SYNC PATCH LOADPDI  host op counts by kind; other = SCRATCH, UPDREG, PREEMPT
  pushes           host writes to a shim task-queue register: each starts one BD chain (a DMA task)
  bd_writes        8-word shim BD blockwrites (control and data): one per BD the host programs
  cp_write_bytes   bytes the command processor writes to the array: 4 per W and MW, 4 per BW data word
  empty            LOAD_PDIs naming an empty image (a reset of the array); --resets names every LOAD_PDI's device
  loadpdi_bytes    the summed size of the PDI files the entry's LOAD_PDIs load (the overlay load on main:init: the
                   one-time setup's size); n/a if a PDI file is not in the .prj
Every entry with a control-packet payload (a ctrlpkt fold), from the safety gate's own readers (sync_model,
sync_sat.match_syncs, sbx_model.epochs); n/a for any other entry, never a guess:
  ctrl_pushes      pushes whose BDs lie on the control argument
  ctrl_awaits      total awaits: distinct syncs the token layer's FIFO pairing matches to a control push
  crit_awaits      critical-path awaits: over epochs, the sum of the most control awaits any one lane (shim
                   column) pays in that epoch; one per epoch when every lane awaits once per epoch
  enable_awaits    control awaits of the pushes in enable epochs
  transfers        control BDs executed; one BD is one tile's TLAST-delimited packet run (rung 18 README's "BDs")
  epochs           sbx_model.epochs: groups of control transfers in flight together, each ended by a drain
  enable_epochs    epochs whose every payload write is a core enable (Core_Control bit 0 on a core tile)
  busiest_words_sum  over epochs, the sum of the most control words one lane streams in that epoch
  max_lane_words   over lanes, the most control words one lane streams in the whole entry
  ctrl_bytes       the control payload's size
--json adds per epoch the busiest words, the control awaits (epoch_awaits), the most control awaits one lane pays
(epoch_crit_awaits; their sum is crit_awaits), the lanes streaming in it (epoch_lanes) and whether it is an enable
epoch, and per lane the control awaits and words. TOTAL sums the runtime entries (not init); a field no entry defines stays n/a. SUMMARY
counts ELFs, entries, entries with control and entries with an enable epoch. --resets prints each entry's
LOAD_PDIs and the devices they name, with each ELF's sha256 (T11). --vs OTHER prints, per entry, this arm minus
OTHER (the lever's delta: Δpushes, Δbd_writes, Δctrl_awaits, ...); both must have the same entry labels.

--transfers ENTRY prints one entry's delivery as an ordered list (F2, paper Figure 2): per control transfer its
index, phase, shim column and MM2S channel, target tile(s), BD offset and words, with each await, data push and
LOAD_PDI where it falls; then the TXN's CP lane (runs of CP writes per tile, SYNCs, LOAD_PDIs) for an entry with no
control payload (write32, fused_bw) or with --lane. Phase: enable = every payload write is a core enable; teardown =
a non-enable transfer after the entry's first data push (the design's own data movement has been issued); configuration = the rest; `zero=a/b` counts the zero-valued
writes of the transfer (a teardown clears). Target `base xN` = one packet delivered to N tiles (a multicast base).

--unique hashes each runtime entry's configuration payload (sha256 of its ctrl_packet_file when it has one -- a
ctrlpkt fold -- else of its TXN, as write32) and prints UNIQUE entries=N unique=U, then per design (the entry label
without its trailing _<block index> and any --data-only-entries part suffix) its entries and distinct payloads, and each distinct payload's entry count.

--model6 prints, per runtime entry, the six terms the latency model reads (the definitions table of the paper's
methods sentence):
  awaits_crit epochs transfers total_words lane_words resets
  ctrlpkt fold   crit_awaits, epochs, transfers, ctrl_bytes/4, max_lane_words; resets 0
  fused_cp       the same from the plain flow's per-entry ctrl payload (a full_elf_config.json whose entries name a
                 ctrl_packet_file); resets = effective PDI loads
  write32 fold   awaits/epochs/transfers 0; total_words = lane_words = cp_write_bytes/4 (one CP lane); resets 0
  fused_bw       the same words; resets = effective @empty loads
  loadpdi        every term 0; resets = effective PDI loads
  an entry with no control payload in a ctrlpkt or fused_cp ELF (a --data-only-entries part, main:nop): the five
                 control terms 0; resets as its ELF's kind
An effective load is a LOAD_PDI whose device differs from the last device loaded before it, walking the entries of
one ELF in host order 1..N, cyclically (the entry before the first is the last entry's last load). --json adds
MODEL6 ({label: six terms}).

A count this tool cannot derive exactly -- an unknown opcode, a schedule problem, a push whose BDs straddle epochs,
control BDs in the TXN that disagree with the transfers in ctrlpkt_to_dma.mlir -- is an error, never a guess.
"""

import argparse
import collections
import csv
import glob
import hashlib
import json
import os
import re
import struct
import sys
import tempfile

import regmap
import sbx_model
import sync_model
import sync_sat
import txn_decode

CORE_CONTROL = 0x32000  # xaie2pgbl_params.h XAIE2PGBL_CORE_MODULE_CORE_CONTROL
CONFIGS = ("ctrl_pkt_overlay_config.json", "full_elf_config.json")
KINDS = ("W", "BW", "MW", "SYNC", "PATCH", "LOADPDI")
TXN_FIELDS = KINDS + (
    "other",
    "pushes",
    "bd_writes",
    "cp_write_bytes",
    "empty",
    "loadpdi_bytes",
)
CTRL_FIELDS = (
    "ctrl_pushes",
    "ctrl_awaits",
    "crit_awaits",
    "enable_awaits",
    "transfers",
    "epochs",
    "enable_epochs",
    "busiest_words_sum",
    "max_lane_words",
    "ctrl_bytes",
)
FIELDS = ("entry",) + TXN_FIELDS + CTRL_FIELDS
NA = "n/a"


def config_of(prj):
    """(json file name, the xrt-kernels[0] dict) of a .prj, or None."""
    for c in CONFIGS:
        if os.path.isfile(f"{prj}/{c}"):
            with open(f"{prj}/{c}") as f:
                return c, json.load(f)["xrt-kernels"][0]
    return None


def resolve(path):
    """[(elf or None, prj)] for a .prj dir, an .elf, or a build dir (every .elf in it)."""
    p = os.path.abspath(path.rstrip("/"))
    if config_of(p):
        elf = p[: -len(".prj")] + ".elf" if p.endswith(".prj") else ""
        return [((elf if os.path.isfile(elf) else None), p)]
    elfs = sorted(glob.glob(f"{p}/*.elf")) if os.path.isdir(p) else [p]
    if not elfs or not all(e.endswith(".elf") for e in elfs):
        raise SystemExit(f"{path}: no .elf and no .prj with a full-ELF config JSON")
    out = []
    for e in elfs:
        base = e[: -len(".elf")]
        prj = next(
            (q for q in (base + ".prj", base + "_fused.mlir.d") if config_of(q)), None
        )
        if prj is None:
            raise SystemExit(f"{e}: no .prj with a full-ELF config JSON")
        out.append((e, prj))
    return out


def is_enable(w):
    """A payload write that enables a core: Core_Control with bit 0 set, on a core tile."""
    return (
        regmap.tile_type(w.row) == "core"
        and w.offset == CORE_CONTROL
        and bool(w.value & 1)
    )


def txn_file(prj, inst, name):
    main = f"{prj}/npu_insts_full_elf_main_{name}.bin"
    if os.path.isfile(main):
        return main
    return f"{prj}/{os.path.basename(inst[name]['TXN_ctrl_code_file'])}"


def txn_counts(prj, cfg, inst, name):
    """Counts from one entry's TXN, any method; the devices its LOAD_PDIs name; the TXN file read."""
    path = txn_file(prj, inst, name)
    ops = txn_decode.decode_file(path)
    kinds = collections.Counter(o.kind for o in ops)
    row = {k: kinds.get(k, 0) for k in KINDS}
    row["other"] = sum(n for k, n in kinds.items() if k not in KINDS)
    row["pushes"] = row["bd_writes"] = row["cp_write_bytes"] = 0
    for o in ops:
        if o.kind not in ("W", "MW", "BW"):
            continue
        row["cp_write_bytes"] += 4 * (len(o.data) if o.kind == "BW" else 1)
        _c, r, off = txn_decode.tile_of(o.addr)
        if r != 0:
            continue
        if o.kind == "W" and off in sync_model.QUEUES:
            row["pushes"] += 1
        elif (
            o.kind == "BW"
            and len(o.data) == 8
            and sync_model.BD_BASE <= off < sync_model.BD_END
        ):
            row["bd_writes"] += 1
    pdis = {
        p["id"]: os.path.basename(p["PDI_file"])[: -len(".pdi")] for p in cfg["PDIs"]
    }
    devs = []
    for o in ops:
        if o.kind == "LOADPDI":
            if o.pdi not in pdis:
                raise SystemExit(f"{path}: LOAD_PDI id {o.pdi} is not in the PDIs list")
            devs.append(pdis[o.pdi])
    row["empty"] = sum(d.startswith("empty") for d in devs)
    sizes = [f"{prj}/{d}.pdi" for d in devs]
    if all(os.path.isfile(f) for f in sizes):
        row["loadpdi_bytes"] = sum(os.path.getsize(f) for f in sizes)
    return row, devs, os.path.basename(path)


def ctrl_counts(prj, entry, al):
    """Control counts of one sync_model Entry with a payload; and the per-epoch and per-lane detail."""
    ev = entry.events
    eps = sbx_model.epochs(prj, entry.name)
    epoch_of = {off: k for k, ep in enumerate(eps) for _a, off, _n in ep}
    pushes = [
        (i, x) for i, x in enumerate(ev) if isinstance(x, sync_model.Push) and x.control
    ]
    match, _pending, _stray = sync_sat.match_syncs(ev)
    lane_words = collections.Counter()
    lane_syncs = collections.defaultdict(set)  # shim column -> syncs
    epoch_syncs = collections.defaultdict(set)  # (epoch, shim column) -> syncs
    writes = collections.defaultdict(list)
    push_epoch = {}
    for i, x in pushes:
        lane_words[x.col] += sum(b.words for b in x.bds)
        ks = {epoch_of.get(b.off) for b in x.bds}
        if len(ks) != 1 or None in ks:
            raise SystemExit(
                f"{prj} {entry.name}: shim {x.col} push BDs at {[b.off for b in x.bds]} "
                "do not lie in one epoch of sbx_model's schedule"
            )
        k = ks.pop()
        push_epoch[i] = k
        writes[k] += x.writes
        if i in match:
            lane_syncs[x.col].add(match[i])
            epoch_syncs[(k, x.col)].add(match[i])
    transfers = sum(len(x.bds) for _i, x in pushes)
    if transfers != sum(len(ep) for ep in eps):
        raise SystemExit(
            f"{prj} {entry.name}: {transfers} control BDs in the TXN vs "
            f"{sum(len(ep) for ep in eps)} transfers in ctrlpkt_to_dma.mlir"
        )
    enable = [
        bool(writes[k]) and all(map(is_enable, writes[k])) for k in range(len(eps))
    ]
    busiest, ep_awaits, ep_crit, ep_lanes = [], [], [], []
    for k, ep in enumerate(eps):
        per = collections.Counter()
        for alloc, _off, n in ep:
            per[al[alloc][0]] += n
        busiest.append(max(per.values()))
        ep_lanes.append(len(per))
        lanes_k = [len(s) for (kk, _c), s in epoch_syncs.items() if kk == k]
        ep_awaits.append(sum(lanes_k))
        ep_crit.append(max(lanes_k, default=0))
    crit = sum(ep_crit)
    all_syncs = {match[i] for i, _x in pushes if i in match}
    en_syncs = {match[i] for i, _x in pushes if i in match and enable[push_epoch[i]]}
    counts = {
        "ctrl_pushes": len(pushes),
        "ctrl_awaits": len(all_syncs),
        "crit_awaits": crit,
        "enable_awaits": len(en_syncs),
        "transfers": transfers,
        "epochs": len(eps),
        "enable_epochs": sum(enable),
        "busiest_words_sum": sum(busiest),
        "max_lane_words": max(lane_words.values(), default=0),
        "ctrl_bytes": 4 * entry.payload_words,
    }
    detail = {
        "busiest_words": busiest,
        "epoch_awaits": ep_awaits,
        "epoch_crit_awaits": ep_crit,
        "epoch_lanes": ep_lanes,
        "epoch_enable": enable,
        "lanes": {
            c: {"ctrl_awaits": len(lane_syncs[c]), "ctrl_words": lane_words[c]}
            for c in sorted(lane_words)
        },
    }
    return counts, detail


def collect(path, entries=None):
    """(pairs, rows, extra). rows: dicts with 'entry' (the label), 'kind' (init | entry) and 'elf', in order."""
    pairs = resolve(path)
    rows, extra = [], {}
    for elf, prj in pairs:
        cname, cfg = config_of(prj)
        inst = {i["id"]: i for i in cfg["instance"]}
        order = [i["id"] for i in cfg["instance"]]
        names = list(entries) if entries else [n for n in order if n != "init"]
        bad = [n for n in names if n not in inst or n == "init"]
        if bad:
            raise SystemExit(f"{prj}: not a runtime entry of {cname}: {bad}")
        ctrl = sorted({n for n in names if "ctrl_packet_file" in inst[n]})
        if not ctrl:
            loaded = {}
        elif cname == CONFIGS[0]:
            loaded = {e.name: e for e in sync_model.load(prj, ctrl).runlist}
        else:
            loaded = load_plain(prj, cname, inst, ctrl)
        al = sbx_model.allocs(prj) if ctrl else {}
        stem = os.path.basename(elf)[: -len(".elf")] if elf else os.path.basename(prj)
        for n in (["init"] if "init" in inst else []) + names:
            row, devs, txn = txn_counts(prj, cfg, inst, n)
            label = f"{stem}:{n}" if len(pairs) > 1 else n
            row.update(entry=label, kind="init" if n == "init" else "entry", elf=elf)
            extra[label] = {
                "loadpdi_devices": devs,
                "txn": txn,
                "prj": prj,
                "config": cname,
            }
            if n in loaded:
                c, d = ctrl_counts(prj, loaded[n], al)
                row.update(c)
                extra[label].update(d)
            rows.append(row)
    return pairs, rows, extra


def load_plain(prj, cname, inst, names):
    """{entry: sync_model Entry} of a plain full-ELF .prj whose entries name a ctrl_packet_file (no init entry: the
    overlay is loaded by each entry's own LOAD_PDI). The same per-entry reader the fold uses. Its readers (sync_model,
    cdo_decode) open a fold's ctrl_pkt_overlay_config.json by that name, so they are pointed at a scratch view of
    the .prj (every file linked, that name linked to this .prj's own config JSON)."""
    devices = {}
    with tempfile.TemporaryDirectory(prefix="arm_counts_") as view:
        for f in os.listdir(prj):
            os.symlink(os.path.join(prj, f), os.path.join(view, f))
        os.symlink(os.path.join(prj, cname), os.path.join(view, CONFIGS[0]))
        return {n: sync_model.load_entry(view, n, inst, devices) for n in names}


def effective_resets(devs):
    """Per entry, its LOAD_PDIs whose device differs from the device loaded just before, over the per-entry device
    lists `devs` in host order, cyclic: the state entering the first entry is the last load of the last entry that
    loads anything. An entry with no load leaves the state unchanged."""
    last = next((d[-1] for d in reversed(devs) if d), None)
    out = []
    for ds in devs:
        n = 0
        for d in ds:
            n += d != last
            last = d
        out.append(n)
    return out


def load(path, entries=None):
    """collect(path, entries): (pairs, rows, extra)."""
    return collect(path, entries)


MODEL6 = (
    "awaits_crit",
    "epochs",
    "transfers",
    "total_words",
    "lane_words",
    "resets",
)


DATA_PARTS = ("_cfg", "_data", "_clr")


def payload_free_name(label):
    """A --data-only-entries part or main:nop (the label after any '<elf stem>:' prefix)."""
    e = label.rsplit(":", 1)[-1]
    return e == "nop" or e.endswith(DATA_PARTS)


def model6(counts):
    """{entry label: {the six model terms}} of load()'s result, one row per runtime entry. The method is read from the
    arm: any entry with a control payload is a ctrlpkt fold (ctrl_pkt_overlay_config.json) or fused_cp (plain
    ELF); else a fold with no entry LOAD_PDI is the write32 fold; else any @empty load is fused_bw; else loadpdi.
    """
    _pairs, rows, extra = counts
    out = {}
    groups = collections.defaultdict(list)  # (prj, elf) -> entry rows
    for r in rows:
        if r["kind"] == "entry":
            groups[(extra[r["entry"]]["prj"], r["elf"])].append(r)
    for body in groups.values():
        x = extra[body[0]["entry"]]
        fold = x["config"] == CONFIGS[0]
        devs = [extra[r["entry"]]["loadpdi_devices"] for r in body]
        if any("epochs" in r for r in body):
            kind = "ctrlpkt" if fold else "fused_cp"
        elif fold and not any(devs):
            kind = "write32"
        elif any(d.startswith("empty") for ds in devs for d in ds):
            kind = "fused_bw"
        else:
            kind = "loadpdi"
        eff = effective_resets(devs)
        for r, e in zip(body, eff):
            if kind in ("ctrlpkt", "fused_cp") and "crit_awaits" not in r:
                # a --data-only-entries part (_data, ...) or main:nop of a control-bearing ELF: no control payload,
                # so no control await, epoch, transfer or word. Any other entry without a control payload is an error.
                if not payload_free_name(r["entry"]):
                    raise ValueError(
                        f"{r['entry']}: a control entry of a {kind} ELF has no crit_awaits"
                    )
                t = dict.fromkeys(MODEL6, 0)
                t["resets"] = e if kind == "fused_cp" else 0
            elif kind in ("ctrlpkt", "fused_cp"):
                t = {
                    "awaits_crit": r["crit_awaits"],
                    "epochs": r["epochs"],
                    "transfers": r["transfers"],
                    "total_words": r["ctrl_bytes"] // 4,
                    "lane_words": r["max_lane_words"],
                    "resets": e if kind == "fused_cp" else 0,
                }
            elif kind in ("write32", "fused_bw"):
                w = r["cp_write_bytes"] // 4
                t = dict(
                    awaits_crit=0,
                    epochs=0,
                    transfers=0,
                    total_words=w,
                    lane_words=w,
                    resets=e if kind == "fused_bw" else 0,
                )
            else:
                t = dict.fromkeys(MODEL6, 0)
                t["resets"] = e
            out[r["entry"]] = t
    return out


def payload_file(extra, label):
    """The file an entry's configuration payload is read from: its ctrl_packet_file (ctrlpkt), else its TXN."""
    x = extra[label]
    cfg = config_of(x["prj"])[1]
    inst = {i["id"]: i for i in cfg["instance"]}[label.rsplit(":", 1)[-1]]
    if "ctrl_packet_file" in inst:
        return f"{x['prj']}/{os.path.basename(inst['ctrl_packet_file'])}"
    return f"{x['prj']}/{x['txn']}"


def unique(rows, extra):
    """(entries, {sha256: [labels]}, {design: (entries, distinct payloads)}) over the runtime entries."""
    by_hash = collections.defaultdict(list)
    design = collections.defaultdict(lambda: [0, set()])
    body = [r for r in rows if r["kind"] == "entry"]
    for r in body:
        with open(payload_file(extra, r["entry"]), "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        by_hash[h].append(r["entry"])
        d = re.sub(r"_\d+(_cfg|_data|_clr)?$", "", r["entry"])
        design[d][0] += 1
        design[d][1].add(h)
    return len(body), by_hash, {d: (n, len(hs)) for d, (n, hs) in design.items()}


def transfer_phase(writes, after_data):
    """enable | teardown | configuration of one control transfer's payload writes (see --transfers)."""
    if writes and all(is_enable(w) for w in writes):
        return "enable"
    return "teardown" if after_data else "configuration"


def transfers_of(entry, pkts):
    """Ordered delivery events of a sync_model Entry with a control payload: dicts with ev = transfer | await |
    data | payload-dma | loadpdi. One transfer per control BD; pkts = sync_model.packet_list(payload words).
    """
    out, after_data, n = [], False, 0
    for x in entry.events:
        if isinstance(x, sync_model.Push) and x.control:
            for b in x.bds:
                idx = {k for k, p in enumerate(pkts) if b.off <= p[0] < b.off + b.words}
                ws = [w for w in x.writes if w.pkt in idx]
                per = collections.defaultdict(set)
                for w in ws:
                    per[w.pkt].add((w.col, w.row))
                tiles = collections.Counter((w.col, w.row) for w in ws)
                fan = max((len(t) for t in per.values()), default=0)
                ph = transfer_phase(ws, after_data)
                n += 1
                out.append(
                    {
                        "ev": "transfer",
                        "n": n,
                        "phase": ph,
                        "shim": x.col,
                        "chan": x.chan,
                        "bd": b.bd,
                        "off": b.off,
                        "words": b.words,
                        "packets": len(idx),
                        "writes": len(ws),
                        "zero": sum(w.value == 0 for w in ws),
                        "base": fan if fan > 1 else 0,
                        "tiles": [
                            (c, r, regmap.tile_type(r), k)
                            for (c, r), k in sorted(tiles.items())
                        ],
                    }
                )
        elif isinstance(x, sync_model.Push):
            after_data = after_data or x.source != "payload"
            out.append(
                {
                    "ev": "payload-dma" if x.source == "payload" else "data",
                    "shim": x.col,
                    "chan": x.chan,
                    "dir": x.dir,
                    "bds": [(b.off, b.words) for b in x.bds],
                }
            )
        elif isinstance(x, sync_model.Sync):
            out.append(
                {
                    "ev": "await",
                    "col": x.col,
                    "chan": x.chan,
                    "dir": x.dir,
                    "ncol": x.ncol,
                }
            )
        elif isinstance(x, sync_model.LoadPdi):
            out.append({"ev": "loadpdi", "pdi": x.pdi})
    return out


def format_transfers(evs, pdis=None):
    lines = []
    for e in evs:
        k = e["ev"]
        if k == "transfer":
            tg = ",".join(f"({c},{r}){t}x{w}" for c, r, t, w in e["tiles"])
            if e["base"]:
                tg = f"base x{e['base']} " + tg
            lines.append(
                f"T{e['n']:<3d} {e['phase']:13s} shim={e['shim']} ch={e['chan']} "
                f"words={e['words']} writes={e['writes']} zero={e['zero']}/{e['writes']} "
                f"off={e['off']} target={tg}"
            )
        elif k == "await":
            lines.append(
                f"     AWAIT shim={e['col']}"
                + (f"..{e['col'] + e['ncol'] - 1}" if e["ncol"] > 1 else "")
                + f" {'MM2S' if e['dir'] else 'S2MM'} ch={e['chan']}"
            )
        elif k == "loadpdi":
            nm = (pdis or {}).get(e["pdi"], e["pdi"])
            lines.append(f"     LOAD_PDI {nm}")
        else:
            lines.append(
                f"     {k} shim={e['shim']} ch={e['chan']} "
                f"{'MM2S' if e['dir'] else 'S2MM'} bds={e['bds']}"
            )
    return lines


def cp_lane(prj, cfg, inst, name):
    """Ordered runs of the entry's TXN: CP writes grouped per tile, SYNCs, LOAD_PDIs (device names)."""
    pdis = {
        p["id"]: os.path.basename(p["PDI_file"])[: -len(".pdi")] for p in cfg["PDIs"]
    }
    out, run = [], None
    for o in txn_decode.decode_file(txn_file(prj, inst, name)):
        if o.kind in ("W", "MW", "BW"):
            c, r, _off = txn_decode.tile_of(o.addr)
            w = len(o.data) if o.kind == "BW" else 1
            if run and run[0] == (c, r):
                run[1] += 1
                run[2] += w
            else:
                run = [(c, r), 1, w]
                out.append(("writes", run))
        elif o.kind in ("SYNC", "LOADPDI"):
            run = None
            out.append((o.kind, o))
        # PATCH / SCRATCH / UPDREG carry no array write
    lines = []
    for k, v in out:
        if k == "writes":
            (c, r), ops, w = v
            lines.append(
                f"     CP writes tile=({c},{r}){regmap.tile_type(r)} ops={ops} words={w}"
            )
        elif k == "SYNC":
            c, r, d, ch, nc, nr = v.sync
            lines.append(
                f"     CP SYNC col={c} row={r} {'MM2S' if d else 'S2MM'} ch={ch} ncol={nc}"
            )
        else:
            lines.append(f"     CP LOAD_PDI {pdis.get(v.pdi, v.pdi)}")
    return lines


def entry_transfers(path, name, lane=False):
    """Lines of --transfers for one runtime entry of a build."""
    out = []
    for elf, prj in resolve(path):
        cname, cfg = config_of(prj)
        inst = {i["id"]: i for i in cfg["instance"]}
        if name not in inst or name == "init":
            raise SystemExit(f"{prj}: not a runtime entry of {cname}: {name}")
        out.append(f"ENTRY {name} of {os.path.basename(prj)}")
        ctrl = "ctrl_packet_file" in inst[name]
        if ctrl:
            if cname == CONFIGS[0]:
                ent = {e.name: e for e in sync_model.load(prj, [name]).runlist}[name]
            else:
                ent = load_plain(prj, cname, inst, [name])[name]
            raw = open(
                os.path.join(prj, os.path.basename(inst[name]["ctrl_packet_file"])),
                "rb",
            ).read()
            words = struct.unpack(f"<{len(raw) // 4}I", raw)
            pdis = {
                p["id"]: os.path.basename(p["PDI_file"])[: -len(".pdi")]
                for p in cfg["PDIs"]
            }
            out += format_transfers(
                transfers_of(ent, sync_model.packet_list(words)), pdis
            )
        if lane or not ctrl:
            out.append("  CP lane (TXN order):")
            out += cp_lane(prj, cfg, inst, name)
    return out


def write_model6(m):
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(("entry",) + MODEL6)
    for k, t in m.items():
        w.writerow([k] + [t[f] for f in MODEL6])


def total(rows):
    body = [r for r in rows if r["kind"] == "entry"]
    t = {"entry": "TOTAL"}
    for f in FIELDS[1:]:
        vals = [r[f] for r in body if f in r]
        t[f] = sum(vals) if vals else NA
    return t


def summary(rows, pairs):
    body = [r for r in rows if r["kind"] == "entry"]
    return {
        "elfs": len(pairs),
        "entries": len(body),
        "ctrl_entries": sum("epochs" in r for r in body),
        "enable_entries": sum(r.get("enable_epochs", 0) > 0 for r in body),
    }


def write_csv(rows):
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(FIELDS)
    for r in rows:
        w.writerow([r.get(f, NA) for f in FIELDS])


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("path")
    ap.add_argument("--entries")
    ap.add_argument("--json")
    ap.add_argument("--resets", action="store_true")
    ap.add_argument("--vs")
    ap.add_argument("--model6", action="store_true")
    ap.add_argument("--unique", action="store_true")
    ap.add_argument("--transfers", metavar="ENTRY")
    ap.add_argument("--lane", action="store_true")
    a = ap.parse_args(argv)
    ents = a.entries.split(",") if a.entries else None
    if a.transfers:
        print("\n".join(entry_transfers(a.path, a.transfers, a.lane)))
        return 0
    pairs, rows, extra = collect(a.path, ents)
    sha = {e: hashlib.sha256(open(e, "rb").read()).hexdigest() for e, _p in pairs if e}
    tot, summ = total(rows), summary(rows, pairs)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(
                {
                    "pairs": pairs,
                    "sha256": sha,
                    "rows": [dict(r, **extra[r["entry"]]) for r in rows],
                    "total": tot,
                    "summary": summ,
                    "MODEL6": model6((pairs, rows, extra)),
                },
                f,
                indent=1,
            )
    if a.unique:
        n, by_hash, design = unique(rows, extra)
        print(f"UNIQUE entries={n} unique={len(by_hash)} designs={len(design)}")
        for d, (k, u) in design.items():
            print(f"design {d} entries={k} unique={u}")
        for h, labels in by_hash.items():
            print(f"payload {h[:16]} entries={len(labels)} first={labels[0]}")
        return 0
    if a.model6:
        write_model6(model6((pairs, rows, extra)))
        return 0
    if a.vs:
        _p2, rows2, _x2 = collect(a.vs, ents)
        if {r["entry"] for r in rows} != {r["entry"] for r in rows2}:
            # a fold has an init row a plain ELF lacks: compare the runtime entries
            rows = [r for r in rows if r["kind"] == "entry"]
            rows2 = [r for r in rows2 if r["kind"] == "entry"]
        other = {r["entry"]: r for r in rows2}
        if set(other) != {r["entry"] for r in rows}:
            raise SystemExit(
                f"--vs: entry labels differ: {sorted(set(other) ^ {r['entry'] for r in rows})}"
            )
        delta = []
        for r in rows:
            o = other[r["entry"]]
            d = {"entry": r["entry"]}
            for f in FIELDS[1:]:
                d[f] = r[f] - o[f] if f in r and f in o else NA
            delta.append(d)
        write_csv(delta)
        return 0
    if a.resets:
        for e, p in pairs:
            print(f"ELF {e or '-'} sha256 {sha.get(e, '-')} PRJ {p}")
        for r in rows:
            devs = extra[r["entry"]]["loadpdi_devices"]
            print(
                f"{r['entry']} loadpdi={r['LOADPDI']} empty={r['empty']} "
                f"devices={';'.join(devs) or '-'}"
            )
        init = [r for r in rows if r["kind"] == "init"]
        body = [r for r in rows if r["kind"] == "entry"]
        lp, em = [r["LOADPDI"] for r in body], [r["empty"] for r in body]
        print(
            f"RESETS init_loadpdi={sum(r['LOADPDI'] for r in init)} "
            f"init_empty={sum(r['empty'] for r in init)} "
            f"entry_loadpdi={min(lp)}-{max(lp)} entry_empty={min(em)}-{max(em)}"
        )
        return 0
    write_csv(rows + [tot])
    print(
        f"SUMMARY elfs={summ['elfs']} entries={summ['entries']} "
        f"ctrl_entries={summ['ctrl_entries']} enable_entries={summ['enable_entries']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
