#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Routed stream-switch model of one device in a built overlay's
# input_physical.mlir, and the control transfers of one runtime entry in
# ctrlpkt_to_dma.mlir. Shared by deliver.py, wormhole.py and reach.py.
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
    """Text of `aie.device(npu2[_Ncol]) @name`; name None = the unnamed (main) device."""
    heads = list(re.finditer(r"aie\.device\(npu2(?:_\dcol)?\)( @(\w+))? \{", text))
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


OVERLAY = "ctrl_pkt_overlay"


def design_device(prj, entry):
    """The design (config) device runtime entry `entry` loads: the one
    npu.load_pdi target of its sequence in npu_materialized.mlir that is not
    a control overlay. Zero or several candidates is an error naming them. A
    --data-only-entries part (`<entry>_cfg`, `_data`, `_clr`) is split off
    after materialization, so it has no sequence there: it loads its parent
    entry's design device."""
    text = open(f"{prj}/npu_materialized.mlir").read()
    base = next((entry[: -len(s)] for s in PARTS if entry.endswith(s)), None)
    try:
        seq = seq_text(text, entry)
    except SystemExit:
        if base is None:
            raise
        seq = seq_text(text, base)
    refs = re.findall(r"npu\.load_pdi \{device_ref = @(\w+)", seq)
    cands = sorted({r for r in refs if not r.startswith(OVERLAY)})
    if len(cands) != 1:
        raise SystemExit(
            f"{entry}: {'AMBIGUOUS' if cands else 'NO'} design device: "
            f"{', '.join(cands) or '(load_pdi targets: ' + ', '.join(refs) + ')'}"
        )
    return cands[0]


class Device:
    def __init__(self, text, name):
        seg = device_segment(text, name)
        self.name = name
        self.tiles = tiles = {
            m.group(1): (int(m.group(2)), int(m.group(3)))
            for m in re.finditer(r"%(\w+) = aie\.tile\((\d+), (\d+)\)", seg)
        }
        self.rules = {}  # (c, r, bundle, ch) -> [(mask, value, amsel, is_ctrl)]
        self.masters = {}  # (c, r, amsel) -> [(bundle, ch)]
        self.mux = {}  # (col, dma_ch) -> shim-switch South slave channel
        self.rmux = {}  # (col, S2MM dma_ch) -> shim-switch South master channel
        # (source port, id) -> declared destination ports; a port is
        # (c, r, bundle, ch), a shim DMA destination given as the South
        # master its shim_mux connects to that DMA.
        self.flows = {}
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
            for cn in re.finditer(
                r"aie\.connect<North : (\d+), DMA : (\d+)>", m.group(2)
            ):
                self.rmux[(c, int(cn.group(2)))] = int(cn.group(1))
        for m in re.finditer(r"aie\.packet_flow\((\d+)\) \{(.*?)\n    \}", seg, re.S):
            pid, body = int(m.group(1)), m.group(2)
            s = re.search(r"packet_source<%(\w+), (\w+) : (\d+)>", body)
            src = (*tiles[s.group(1)], s.group(2), int(s.group(3)))
            dsts = self.flows.setdefault((src, pid), set())
            for d in re.finditer(r"packet_dest<%(\w+), (\w+) : (\d+)>", body):
                c, r = tiles[d.group(1)]
                b, ch = d.group(2), int(d.group(3))
                if r == 0 and b == "DMA":
                    b, ch = "South", self.rmux.get((c, ch), -1)
                dsts.add((c, r, b, ch))

    def reach(self, src, pid):
        """The ports packet `pid` from flow source `src` (c, r, bundle, ch)
        leaves the routed switches on: every non-neighbour master, and a shim
        South master (out of the array). Each port is visited once. Returns
        (set of ports, problems)."""
        c, r, b, ch = src
        if r == 0 and b == "DMA":
            if (c, ch) not in self.mux:
                return set(), [f"NO-MUX column {c} DMA:{ch}"]
            src = (c, 0, "South", self.mux[(c, ch)])
        got, stack, seen, problems = set(), [src], set(), []
        while stack:
            port = stack.pop()
            if port in seen:
                continue
            seen.add(port)
            pc, pr, pb, pch = port
            match = [ru for ru in self.rules.get(port, []) if (pid & ru[0]) == ru[1]]
            if not match:
                problems.append(f"UNMATCHED id {pid} at ({pc},{pr}) {pb}:{pch}")
                continue
            for mb, mch in self.masters.get((pc, pr, match[0][2]), []):
                if mb in DIR and not (mb == "South" and pr == 0):
                    dc, dr, sb = DIR[mb]
                    stack.append((pc + dc, pr + dr, sb, mch))
                else:
                    got.add((pc, pr, mb, mch))
        return got, problems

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


# Suffixes of the siblings aiecc --data-only-entries partitions an entry into
# (configuration, data path, teardown): each is a part of an entry, not a
# delivery entry of its own. The same flag adds main:nop, the empty dispatch
# (no ops, no design device, nothing delivered): not a delivery entry either.
PARTS = ("_cfg", "_data", "_clr")
NOP = "nop"


def is_part(name):
    return name.endswith(PARTS) or name == NOP


def entries(prj):
    return sorted(
        e
        for e in (
            f[len("full_elf_main_") : -len(".ctrlpkt.bin")]
            for f in os.listdir(prj)
            if f.startswith("full_elf_main_") and f.endswith(".ctrlpkt.bin")
        )
        if not is_part(e)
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
    r"|dma_memcpy_nd\((?P<darg>%\w+)[^{\n]*\{(?P<dattr>[^}]*)\}"
    r"|npu\.sync(?:\((?P<sops>[^)]*)\)| \{(?P<sattr>[^}]*)\})"
)
SYNC_FIELDS = ("column", "row", "direction", "channel", "column_num", "row_num")


def sync_target(m, consts):
    """(column, row, direction, channel, column_num, row_num) of an npu.sync
    match: SSA operands resolved through their arith.constant, or the
    attribute form. None if a field does not resolve."""
    if m.group("sops") is not None:
        vals = [consts.get(o.strip()) for o in m.group("sops").split(",")]
    else:
        attrs = dict(re.findall(r"(\w+) = (-?\d+) : i32", m.group("sattr")))
        vals = [attrs.get(f) for f in SYNC_FIELDS]
    if len(vals) != 6 or None in vals:
        return None
    return tuple(int(v) for v in vals)


def epochs(prj, entry):
    """schedule's epochs; a schedule problem is fatal."""
    out, problems = schedule(prj, entry)
    if problems:
        raise SystemExit("\n".join(f"{prj} {entry}: {p}" for p in problems))
    return out


def schedule(prj, entry, ordered=frozenset()):
    """Control transfers of `entry`, grouped into epochs of transfers in
    flight together, and the schedule's problems. Control transfers are those
    on the runtime argument whose transfers exactly cover the shipped payload
    (control may ride a data-named alloc). A chain push is in flight until
    dma_await_task on its SSA value. A serial dma_memcpy_nd is in flight
    until an npu.sync on its own shim (column, MM2S channel): each sync there
    consumes the oldest token-issuing transfer on that channel (control or
    data); an MM2S sync on a (column, channel) with no token-issuing transfer
    in flight is STRAY-SYNC, since it would wait forever. A control transfer
    without issue_token = true is NO-TOKEN, since no sync can close it. A
    control transfer in `ordered` (col, MM2S channel, word offset, words) --
    a token-less push sync_sat's token layer proves ordered by a later
    awaited push on its queue -- is not NO-TOKEN: it stays counted in flight,
    but queues no completion of its own, so it is tied to its specific
    partner's own queue entry (the next one appended on that queue after it)
    and released only when THAT entry pops -- an earlier-queued entry's sync
    (queued before the ordered push, closed before its partner is) must not
    release it early. A control transfer never closed by a matching sync is
    UNCLOSED; a sync whose operands do not resolve while control is in
    flight is UNRESOLVED-SYNC."""
    txt = open(f"{prj}/ctrlpkt_to_dma.mlir").read()
    seq = seq_text(txt, entry)
    nwords = len(words(prj, entry))
    al = allocs(prj)
    consts = dict(re.findall(r"(%\w+) = arith\.constant (-?\d+) : i32", seq))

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
    out, cur, inflight, covered, problems = [], [], set(), 0, []
    queues, nctl = {}, 0  # (col, MM2S ch) -> [control transfer | None (data)]
    appended, popped = (
        {},
        {},
    )  # (col, MM2S ch) -> count of real queue entries ever appended / popped
    debt = (
        {}
    )  # (col, MM2S ch) -> {target append-index -> [ordered token-less transfer, not queued]}

    def enqueue(key, entry):
        queues.setdefault(key, []).append(entry)
        appended[key] = appended.get(key, 0) + 1

    chain_key = {}  # chain push SSA -> its (col, MM2S ch) queue key
    for m in PUSH.finditer(seq):
        if m.group("chain") and m.group("carg") == arg:
            for o, n in chain_bds(m.group("chain")):
                cur.append((m.group("alloc"), o, n))
                covered += n
            inflight.add(m.group("ssa"))
            # A chain rides its shim queue like a serial transfer: a later sync on that (column, channel) --
            # single- or multi-column (merge-sync) -- closes it, as its own dma_await_task does.
            if m.group("alloc") in al:
                chain_key[m.group("ssa")] = al[m.group("alloc")]
                enqueue(al[m.group("alloc")], ("chain", m.group("ssa")))
        elif m.group("meta") and m.group("marg") == arg:
            tr = (m.group("meta"), int(m.group("off")), int(m.group("len")))
            line = seq[m.start() : seq.find("\n", m.start())]
            key = (*al.get(tr[0], (-1, -1)), tr[1], tr[2])
            has_token = "issue_token = true" in line
            cur.append(tr)
            covered += tr[2]
            if tr[0] not in al:
                problems.append(
                    f"NO-ALLOC control transfer @{tr[1]}+{tr[2]} on {tr[0]}"
                )
            elif not has_token and key in ordered:
                nctl += 1
                ck = al[tr[0]]
                target = appended.get(
                    ck, 0
                )  # released when the NEXT entry on this queue pops
                debt.setdefault(ck, {}).setdefault(target, []).append(tr)
            else:
                if not has_token:
                    problems.append(
                        f"NO-TOKEN control transfer @{tr[1]}+{tr[2]} on {tr[0]}: "
                        "no sync can close it"
                    )
                enqueue(al[tr[0]], tr)
                nctl += 1
        elif m.group("meta") or m.group("darg"):
            line = seq[m.start() : seq.find("\n", m.start())]
            meta = re.search(r"metadata = @(\w+)", line)
            if "issue_token = true" in line and meta and meta.group(1) in al:
                enqueue(al[meta.group(1)], None)
        elif m.group("await"):
            inflight.discard(m.group("await"))
            ck = chain_key.pop(m.group("await"), None)
            if ck is not None and ("chain", m.group("await")) in queues.get(ck, []):
                queues[ck].remove(("chain", m.group("await")))
                popped[ck] = popped.get(ck, 0) + 1
        elif m.group("sops") is not None or m.group("sattr") is not None:
            tgt = sync_target(m, consts)
            if tgt is None:
                if nctl:
                    problems.append(
                        f"UNRESOLVED-SYNC {m.group(0)!r} with control in flight"
                    )
                continue
            col, row, direction, chan, ncol, nrow = tgt
            if direction != 1 or not row <= 0 < row + nrow:
                continue
            for c in range(col, col + ncol):
                ck = (c, chan)
                q = queues.get(ck)
                if q:
                    idx = popped.get(ck, 0)
                    popped[ck] = idx + 1
                    head = q.pop(0)
                    if isinstance(head, tuple) and head and head[0] == "chain":
                        inflight.discard(head[1])
                        chain_key.pop(head[1], None)
                    elif head is not None:
                        nctl -= 1
                    # release only the debt tied to THIS specific entry (its own partner popping), never an
                    # earlier-queued entry's sync closing before the debt's real partner is even reached
                    nctl -= len(debt.get(ck, {}).pop(idx, ()))
                else:
                    problems.append(
                        f"STRAY-SYNC on (column {c}, MM2S {chan}): no token-issuing "
                        "transfer in flight, so it would wait forever"
                    )
        if cur and not inflight and not nctl:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    for q in queues.values():
        for tr in q:
            if isinstance(tr, tuple) and tr and tr[0] == "chain":
                problems.append(
                    f"UNCLOSED control chain {tr[1]}: no sync or await closes it"
                )
            elif tr is not None:
                problems.append(
                    f"UNCLOSED control transfer @{tr[1]}+{tr[2]} on {tr[0]}: "
                    "no npu.sync on its (column, MM2S channel) follows"
                )
    for targets in debt.values():
        for trs in targets.values():
            for tr in trs:
                problems.append(
                    f"UNCLOSED control transfer @{tr[1]}+{tr[2]} on {tr[0]}: "
                    "the later push it was proven ordered by was never closed by a sync"
                )
    if covered != nwords:
        raise SystemExit(
            f"{prj} {entry}: control transfers cover {covered} of {nwords} payload words"
        )
    return out, problems


def schedule_ordered(prj, entry):
    """schedule, with NO-TOKEN taught by sync_sat's token layer: only when schedule reports NO-TOKEN is the entry's
    TXN model loaded and schedule re-run with the token-less control pushes it proves ordered -- and only when the
    token layer itself has no finding for this entry, so a defect in its broader analysis cannot be taught back
    into schedule as if it were safe."""
    eps, probs = schedule(prj, entry)
    if not any(p.startswith("NO-TOKEN") for p in probs):
        return eps, probs
    import sync_model
    import sync_sat

    try:
        model = sync_model.load(prj, [entry])
    except (SystemExit, OSError):
        # no TXN to prove anything from (e.g. an MLIR-only planted copy): NO-TOKEN stands
        return eps, probs
    red, _ = sync_sat.token_layer(model)
    if any(f.entry == entry for f in red):
        return eps, probs
    return schedule(
        prj, entry, ordered=frozenset(sync_sat.ordered_tokenless(model, entry))
    )
