#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Routed stream-switch model of one device in a built overlay's
# input_physical.mlir, and the control transfers of one runtime entry in
# ctrlpkt_to_dma.mlir. Shared by deliver.py and wormhole.py.
#
# A switchbox slave port holds packet rules (mask, value) -> amsel; an amsel
# <arbiter>(msel) drives every master whose masterset lists it. Masters
# North/South/East/West feed the neighbour's opposite slave on the same
# channel; TileControl delivers to the tile. A shim MM2S enters its switch on
# the South slave that aie.shim_mux connects DMA:<ch> to.
import os
import re
import struct

DIR = {
    "North": (0, 1, "South"),
    "South": (0, -1, "North"),
    "East": (1, 0, "West"),
    "West": (-1, 0, "East"),
}


def device_segment(text, name):
    """Text of `aie.device(npu2) @name`; name None = the unnamed (main) device."""
    heads = list(re.finditer(r"aie\.device\(npu2\)( @(\w+))? \{", text))
    for i, h in enumerate(heads):
        if h.group(2) == name:
            end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            return text[h.end() : end]
    raise SystemExit(f"no device {name!r}")


def seq_text(text, entry):
    """Body of the main device's runtime sequence `entry`; an unnamed sequence
    is entry 'sequence' (its payload is full_elf_main_sequence.ctrlpkt.bin)."""
    main = device_segment(text, None)
    for m in re.finditer(r"aie\.runtime_sequence(?: @(\w+))?\(", main):
        if (m.group(1) or "sequence") == entry:
            return main[m.end() :].split("aie.runtime_sequence")[0]
    raise SystemExit(f"no runtime sequence {entry!r} in the main device")


class Device:
    def __init__(self, text, name):
        seg = device_segment(text, name)
        tiles = {
            m.group(1): (int(m.group(2)), int(m.group(3)))
            for m in re.finditer(r"%(\w+) = aie\.tile\((\d+), (\d+)\)", seg)
        }
        self.rules = {}  # (c, r, bundle, ch) -> [(mask, value, amsel, is_ctrl)]
        self.masters = {}  # (c, r, amsel) -> [(bundle, ch)]
        self.mux = {}  # (col, dma_ch) -> shim-switch South slave channel
        for m in re.finditer(r"aie\.switchbox\(%(\w+)\)\s*\{(.*?)\n    \}", seg, re.S):
            c, r = tiles[m.group(1)]
            body = m.group(2)
            amsel = {
                a.group(1): (int(a.group(2)), int(a.group(3)))
                for a in re.finditer(r"%(\w+) = aie\.amsel<(\d+)> \((\d+)\)", body)
            }
            for ms in re.finditer(r"aie\.masterset\((\w+) : (\d+), ([^)]*)\)", body):
                for ref in re.findall(r"%(\w+)", ms.group(3)):
                    self.masters.setdefault((c, r, amsel[ref]), []).append(
                        (ms.group(1), int(ms.group(2)))
                    )
            for pr in re.finditer(
                r"aie\.packet_rules\((\w+) : (\d+)\) \{(.*?)\n      \}", body, re.S
            ):
                key = (c, r, pr.group(1), int(pr.group(2)))
                for ru in re.finditer(
                    r"aie\.rule\((\d+), (\d+), %(\w+)\)( \{is_ctrl_pkt_overlay\})?",
                    pr.group(3),
                ):
                    self.rules.setdefault(key, []).append(
                        (
                            int(ru.group(1)),
                            int(ru.group(2)),
                            amsel[ru.group(3)],
                            bool(ru.group(4)),
                        )
                    )
        for m in re.finditer(r"aie\.shim_mux\(%(\w+)\)\s*\{(.*?)\n    \}", seg, re.S):
            c, _ = tiles[m.group(1)]
            for cn in re.finditer(
                r"aie\.connect<DMA : (\d+), North : (\d+)>", m.group(2)
            ):
                self.mux[(c, int(cn.group(1)))] = int(cn.group(2))

    def walk(self, col, dma_ch, pid):
        """Follow packet id `pid` from shim `col` MM2S `dma_ch`; see walk_from."""
        tiles, hops, problems = self.walk_all(col, dma_ch, pid)
        return {t: trails[0] for t, trails in tiles.items()}, hops, problems

    def walk_all(self, col, dma_ch, pid):
        """walk, keeping EVERY arrival: tile -> [trail per delivery]."""
        if (col, dma_ch) not in self.mux:
            return {}, (), [f"NO-MUX column {col} DMA:{dma_ch}"]
        return self.walk_from_all((col, 0, "South", self.mux[(col, dma_ch)]), pid)

    def walk_from(self, start, pid, exit_ok=False):
        """Follow packet id `pid` from slave port `start` (c, r, bundle, ch).
        Returns (tile -> the slave ports it was reached through, sorted hops
        with amsels, problems); walk_from_all keeps every arrival."""
        tiles, hops, problems = self.walk_from_all(start, pid, exit_ok)
        return {t: trails[0] for t, trails in tiles.items()}, hops, problems

    def walk_from_all(self, start, pid, exit_ok=False):
        """Follow packet id `pid` from slave port `start` (c, r, bundle, ch).
        Returns (tile -> [the slave ports each delivery was reached through],
        sorted distinct hops with amsels, problems). The trail is PHYSICAL
        (ports only): ids that share every port on the way to a tile arrive
        there in order even on different amsels. Every path is followed, so
        branches of one packet that rejoin are all counted: a slave port or a
        tile control port reached more than once is a DUPLICATE (the packet
        arrives there twice). A port already on the current trail is a LOOP,
        which ends that path (so the walk terminates). A shim South master
        leaves the array: an EXIT, which is a problem unless exit_ok
        (completion-token legs)."""
        stack = [(start, ())]
        arrivals, reach, hops, problems = {}, {}, set(), []
        while stack:
            port, trail = stack.pop()
            c, r, b, ch = port
            if port in trail:
                problems.append(f"LOOP id {pid} returns to ({c},{r}) {b}:{ch}")
                continue
            arrivals[port] = arrivals.get(port, 0) + 1
            trail = trail + (port,)
            match = [ru for ru in self.rules.get(port, []) if (pid & ru[0]) == ru[1]]
            if not match:
                problems.append(f"UNMATCHED id {pid} at ({c},{r}) {b}:{ch}")
                continue
            if len(match) > 1:
                problems.append(
                    f"MULTIMATCH id {pid} at ({c},{r}) {b}:{ch} ({len(match)} rules)"
                )
            am = match[0][2]
            hops.add((c, r, b, ch, am))
            for mb, mch in self.masters.get((c, r, am), []):
                if mb == "TileControl":
                    reach.setdefault((c, r), []).append(trail)
                elif mb == "South" and r == 0:
                    if not exit_ok:
                        problems.append(
                            f"EXIT id {pid} leaves the array at ({c},{r}) South:{mch}"
                        )
                elif mb in DIR:
                    dc, dr, sb = DIR[mb]
                    stack.append(((c + dc, r + dr, sb, mch), trail))
                else:
                    problems.append(f"NONCONTROL id {pid} reaches ({c},{r}) {mb}:{mch}")
        for (c, r, b, ch), n in sorted(arrivals.items()):
            if n > 1:
                problems.append(
                    f"DUPLICATE id {pid} reaches port ({c},{r}) {b}:{ch} {n} times"
                )
        for t, trails in sorted(reach.items()):
            if len(trails) > 1:
                problems.append(
                    f"DUPLICATE id {pid} reaches tile {t} {len(trails)} times"
                )
        return reach, tuple(sorted(hops)), problems


def entries(prj):
    return sorted(
        f[len("full_elf_main_") : -len(".ctrlpkt.bin")]
        for f in os.listdir(prj)
        if f.startswith("full_elf_main_") and f.endswith(".ctrlpkt.bin")
    )


def words(prj, entry):
    raw = open(f"{prj}/full_elf_main_{entry}.ctrlpkt.bin", "rb").read()
    return struct.unpack(f"<{len(raw) // 4}I", raw)


def packets(w, off, n):
    """Packets in w[off:off+n] as (pid, control header, data words). Layout as
    check_bd_ids.py: stream header pid[4:0]; control header beats-1 [21:20]."""
    out, k, end = [], off, off + n
    while k < end:
        beats = ((w[k + 1] >> 20) & 0x3) + 1
        out.append((w[k] & 0x1F, w[k + 1], tuple(w[k + 2 : k + 2 + beats])))
        k += 2 + beats
    if k != end:
        raise SystemExit(f"transfer [{off},{end}) does not end on a packet boundary")
    return out


def allocs(prj):
    main = device_segment(open(f"{prj}/ctrlpkt_to_dma.mlir").read(), None)
    return {
        m.group(1): (int(m.group(2)), int(m.group(3)))
        for m in re.finditer(
            r"aie\.shim_dma_allocation @(\w+)\s*\(%\w*?_(\d+)_0, MM2S, (\d+)", main
        )
    }


PUSH = re.compile(
    r"(?P<ssa>%\w+) = aiex\.dma_start_bd_chain_for @(?P<chain>\w+)\((?P<carg>%\w+)\)[^@]*for\s+@(?P<alloc>\w+)"
    r"|dma_memcpy_nd\((?P<marg>%\w+)\[0, 0, 0, (?P<off>\d+)\]\[1, 1, 1, (?P<len>\d+)\][^{]*\{[^}]*metadata = @(?P<meta>\w+)"
    r"|dma_await_task\((?P<await>%\w+)\)"
    r"|(?P<sync>npu\.sync)"
)


def epochs(prj, entry):
    """Control transfers of `entry`, grouped into epochs of transfers in flight
    together. Control transfers are those on the runtime argument whose
    transfers exactly cover the shipped payload (control may ride a
    data-named alloc). A chain push is in flight until dma_await_task on its
    SSA value; a serial dma_memcpy_nd until the next npu.sync."""
    txt = open(f"{prj}/ctrlpkt_to_dma.mlir").read()
    seq = seq_text(txt, entry)
    nwords = len(words(prj, entry))

    def chain_bds(name):
        body = txt.split(f"aie.bd_chain @{name}(")[1].split("\n    }")[0]
        return [
            (int(o), int(n)) for o, n in re.findall(r"offset = (\d+) len = (\d+)", body)
        ]

    total = {}
    for m in PUSH.finditer(seq):
        if m.group("chain"):
            total[m.group("carg")] = total.get(m.group("carg"), 0) + sum(
                n for _, n in chain_bds(m.group("chain"))
            )
        elif m.group("meta"):
            total[m.group("marg")] = total.get(m.group("marg"), 0) + int(m.group("len"))
    payload = [a for a, t in total.items() if t == nwords]
    if len(payload) != 1:
        raise SystemExit(
            f"{prj} {entry}: no unique argument covers the {nwords}-word payload: {total}"
        )
    arg = payload[0]
    out, cur, inflight, covered = [], [], set(), 0
    for m in PUSH.finditer(seq):
        if m.group("chain") and m.group("carg") == arg:
            for o, n in chain_bds(m.group("chain")):
                cur.append((m.group("alloc"), o, n))
                covered += n
            inflight.add(m.group("ssa"))
        elif m.group("meta") and m.group("marg") == arg:
            cur.append((m.group("meta"), int(m.group("off")), int(m.group("len"))))
            covered += int(m.group("len"))
            inflight.add("serial")
        elif m.group("await"):
            inflight.discard(m.group("await"))
        elif m.group("sync"):
            inflight.discard("serial")
        if cur and not inflight:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    if covered != nwords:
        raise SystemExit(
            f"{prj} {entry}: control transfers cover {covered} of {nwords} payload words"
        )
    return out
