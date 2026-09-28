#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Delivery + order oracle for a control-packet build. For every runtime entry
# it rebuilds the write sequence each tile's control port receives: a
# transfer is ONE stream packet routed by its first header, so every control
# packet it carries lands on every tile that header's route reaches. The
# reference is the SAME build's control stream before multicast dedup,
# regenerated from the dumped npu_materialized.mlir by aiecc's expand +
# legalize + tile-sort passes without the dedup. It is therefore independent
# of the dedup, the DMA lowering and the routing, and it does NOT check
# materialize, expand, legalize or sort, which reference and payload share.
# (Address and data are compared; the control opcode is not.) Also flags: a transfer carrying more than one packet id
# (the BD == packet-id invariant), an id matching several rules at a port, a
# route ending at a non-control master, a packet reaching a port or tile twice
# (DUPLICATE; the repeated writes also enter the tile's sequence), a route
# LOOP, EXIT or NO-MUX, a payload set that is empty or differs from the main
# device's runtime sequences, and an ORDER hazard -- a tile reached within one
# epoch from two shims or over two routes, where nothing orders the writes --
# and the schedule's own problems (a serial transfer no npu.sync on its
# channel closes). Every entry is walked on the ctrl_pkt_overlay AND on the
# design device it loads (its npu.load_pdi target; the switches run that
# device's routes once its switch writes land); delivery and the sequence
# comparison must hold on each, and problems carry the device's name.
# --device walks that one device instead.
#   python3 deliver.py <prj> [--device NAME]
import re
import subprocess
import sys

import regmap
import sbx_model

# aiecc's ctrlpkt expand edge (getExpandLoadPdiPipeline) minus the dedup.
REF_PIPELINE = (
    "builtin.module(aie-expand-load-pdi{ctrl-pkt=true reset-free=false "
    "self-clear=true with-reset=false},"
    "aie.device(aie-legalize-ctrl-packet,aie-sort-control-packets-by-tile))"
)


def reference(prj, entry):
    out = subprocess.run(
        ["aie-opt", f"{prj}/npu_materialized.mlir", f"--pass-pipeline={REF_PIPELINE}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    seq, want = sbx_model.seq_text(out, entry), {}
    for m in re.finditer(
        r"aiex\.control_packet \{address = (\d+) : ui32,[^}]*?data = array<i32: ([^>]*)>",
        seq,
    ):
        a = int(m.group(1))
        data = tuple(int(x) & 0xFFFFFFFF for x in m.group(2).split(","))
        want.setdefault((a >> 25, (a >> 20) & 0x1F), []).append((a & 0xFFFFF, data))
    return want


def mixed_ids(prj, entry, eps):
    """Transfers carrying more than one packet id (BD == packet id)."""
    w = sbx_model.words(prj, entry)
    out = []
    for epoch in eps:
        for _alloc, off, n in epoch:
            ids = {p[0] for p in sbx_model.packets(w, off, n)}
            if len(ids) != 1:
                out.append(f"{entry}: MIXED-ID transfer @{off}+{n} ids {sorted(ids)}")
    return out


def received(prj, entry, device, eps):
    """tile -> the writes its control port receives on `device`'s routes
    over the epochs `eps`, and the walk + ORDER problems, tagged."""
    dev = sbx_model.Device(open(f"{prj}/input_physical.mlir").read(), device)
    al = sbx_model.allocs(prj)
    w = sbx_model.words(prj, entry)
    seq, arrivals, problems = {}, [], []
    for e, epoch in enumerate(eps):
        for alloc, off, n in epoch:
            pk = sbx_model.packets(w, off, n)
            col, ch = al[alloc]
            tiles, _, probs = dev.walk_all(col, ch, pk[0][0])
            problems += [f"{entry} [{device}]: {p}" for p in probs]
            # A tile reached k times by one packet receives its writes k times.
            writes = [
                ((hdr & 0xFFFFF) + 4 * i, v)
                for _, hdr, data in pk
                for i, v in enumerate(data)
            ]
            for t, trails in tiles.items():
                # A Core_Control write with bit 0 clear (the configuration's opening disable/reset) starts nothing:
                # tag it so only a real enable counts as one (as isCoreEnableControlPacket does).
                addrs = frozenset(
                    ("disable", o) if _kind(t[1], o) == "enable" and not v & 1 else o
                    for o, v in writes
                )
                for trail in trails:
                    arrivals.append((e, t, alloc, trail, addrs))
                    seq.setdefault(t, []).extend(
                        (hdr & 0xFFFFF, data) for _, hdr, data in pk
                    )
    problems += [f"{entry} [{device}]: {h}" for h in order_hazards(arrivals)]
    return seq, problems


def _kind(row, off):
    """'enable' (Core_Control: the core then runs on everything its tile holds), 'trigger' (a DMA task queue: its
    task reads BDs and locks), 'read' (what a DMA task reads: a DMA BD word or a lock value) or None.
    """
    if not isinstance(off, int):  # a tagged write (a core disable) starts nothing
        return None
    name = regmap.registers(regmap.tile_type(row)).get(off, "")
    if name == "CORE_CONTROL":
        return "enable"
    if "START_QUEUE" in name:
        return "trigger"
    if name.startswith("DMA_BD") or name.startswith("LOCK"):
        return "read"
    return None


def _commute(tile, a, b):
    """Two write sets to one tile commute when they share no address, neither holds the tile's core enable (a core
    runs on everything its tile holds), and neither holds a DMA task-queue write while the other writes a BD or lock
    that task reads. A DMA start commutes with stream-switch and program writes: no data moves before the enable
    epoch starts the core and the host starts data, and the shipped order already lands a prefix's DMA starts
    before a later epoch's switch writes (the assumption)."""
    if a & b:
        return False
    ka = {_kind(tile[1], o) for o in a}
    kb = {_kind(tile[1], o) for o in b}
    if "enable" in ka or "enable" in kb:
        return False
    return not (
        ("trigger" in ka and "read" in kb) or ("trigger" in kb and "read" in ka)
    )


def order_hazards(arrivals):
    """arrivals: (epoch, tile, source, trail[, addresses]). Two sources, or two trails from one source, reaching one
    tile within one epoch leave its writes unordered. With addresses (the write set each arrival carries), that is a
    hazard only if two of the unordered write sets fail to commute (_commute); without them, always.
    """
    keys = {}
    for a in arrivals:
        e, t, src, trail = a[:4]
        keys.setdefault((e, t), {}).setdefault((src, trail), set()).update(
            a[4] if len(a) > 4 else {None}
        )
    out = []
    for (e, t), routes in sorted(keys.items(), key=lambda kv: repr(kv[0])):
        if len(routes) < 2:
            continue
        sets = list(routes.values())
        known = all(None not in s for s in sets)
        if not known or any(
            not _commute(t, sets[i], sets[j])
            for i in range(len(sets))
            for j in range(i + 1, len(sets))
        ):
            out.append(f"ORDER epoch {e} tile {t}: {len(routes)} unordered routes")
    return out


def entry_problems(prj):
    """The shipped payloads must be exactly the main device's runtime
    sequences (an unnamed sequence is entry 'sequence'; --data-only-entries
    partition siblings are not entries), and there must be at least one: an
    empty or mismatched set checks nothing."""
    ents = set(sbx_model.entries(prj))
    main = sbx_model.device_segment(open(f"{prj}/ctrlpkt_to_dma.mlir").read(), None)
    seqs = {
        n or "sequence"
        for n in re.findall(r"aie\.runtime_sequence(?: @(\w+))?\(", main)
        if not sbx_model.is_part(n or "sequence")
    }
    out = []
    if not ents:
        out.append(f"NO-ENTRIES: no full_elf_main_*.ctrlpkt.bin in {prj}")
    if ents != seqs:
        out.append(
            f"ENTRY-MISMATCH: payloads {sorted(ents)} vs runtime sequences {sorted(seqs)}"
        )
    return out


def main():
    args = sys.argv[1:]
    forced = None
    if "--device" in args:
        i = args.index("--device")
        forced = args[i + 1]
        del args[i : i + 2]
    (prj,) = args
    bad = entry_problems(prj)
    for entry in sbx_model.entries(prj):
        devices = (
            [forced]
            if forced
            else [sbx_model.OVERLAY, sbx_model.design_device(prj, entry)]
        )
        print(f"{entry}: walked {', '.join(devices)}")
        eps, probs = sbx_model.schedule_ordered(prj, entry)
        bad += [f"{entry}: {p}" for p in probs]
        bad += mixed_ids(prj, entry, eps)
        want = reference(prj, entry)
        for device in devices:
            got, probs = received(prj, entry, device, eps)
            bad += probs
            for t in sorted(set(got) | set(want)):
                if got.get(t, []) != want.get(t, []):
                    bad.append(
                        f"{entry} [{device}]: tile {t} receives {len(got.get(t, []))} "
                        f"writes, reference {len(want.get(t, []))}; sequences differ"
                    )
    for b in bad:
        print(b)
    print(f"{prj}: {'PASS' if not bad else 'FAIL'} ({len(bad)} problems)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
