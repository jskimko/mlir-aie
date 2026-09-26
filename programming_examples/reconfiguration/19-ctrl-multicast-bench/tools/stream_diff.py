#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""G3's whole-stream identity (spec G3 proof obligations): per entry, the new control-packet stream must equal the
base stream with only shim Mux_Config packets removed, every surviving packet byte-identical (stream header,
control header, data; offsets shift and are not compared); the count removed must equal the tagged shim-mux
connects of the entry's design device; the control pushes dropped must equal the base chains whose packets were
all removed (a chain left empty is not emitted); and no overlay-only mux write may remain (FG3). Only a shim
Mux_Config write that is overlay-only under the seed of every column it lands on (non-zero, no bit outside that
column's seed value) is removable: a dropped data mux write, a zero write, or a write to an unseeded column is never
absorbed as a removal. An unloadable build, or two builds whose runlists differ, is an input error (exit 2).
  python3 stream_diff.py <base prj> <new prj> [--entries a,b]"""

import argparse
import re
import struct
import sys

import regmap
import sbx_model
import sync_model

SHIM_ID = regmap.controller_id(0, 0)


def entry_words(prj, name):
    inst, _ = sync_model.instances(prj)
    i = inst[name]
    if "ctrl_packet_file" not in i:
        return ()
    raw = open(sync_model._local(prj, i["ctrl_packet_file"]), "rb").read()
    return struct.unpack(f"<{len(raw) // 4}I", raw)


def is_shim_mux(pkt):
    _, pid, hdr, data = pkt
    return pid == SHIM_ID and (hdr & 0xFFFFF) == regmap.MUX and len(data) == 1


def _overlay_only_value(v, s):
    """A Mux_Config value the overlay seed `s` accounts for: non-zero, with no bit outside `s`, and sharing a bit
    with it (a zero write clears the trunk, which no overlay-only write does)."""
    return bool(v) and bool(v & s) and not (v & ~s)


def overlay_only_pred(seed_values):
    return lambda pkt: is_shim_mux(pkt) and any(
        _overlay_only_value(pkt[3][0], s) for s in seed_values
    )


def removable_for(seed, entry, pkts):
    """Which base packets of `entry` (its packet list `pkts`) may be absent from the new stream: a shim Mux_Config
    write that is overlay-only under the seed of EVERY column the entry's control pushes deliver it to. A packet
    the entry's writes place on no shim Mux_Config, or on a column without a seed entry, is not removable; with no
    seed (a self-identity) nothing is."""
    if not seed:
        return lambda pkt: False
    cols = {}
    for p in entry.events:
        if isinstance(p, sync_model.Push) and p.control:
            for w in p.writes:
                if w.row == 0 and w.offset == regmap.MUX:
                    cols.setdefault(pkts[w.pkt][0], set()).add(w.col)

    def pred(pkt):
        cs = cols.get(pkt[0])
        return (
            is_shim_mux(pkt)
            and bool(cs)
            and all(
                (c, 0, regmap.MUX) in seed
                and _overlay_only_value(pkt[3][0], seed[(c, 0, regmap.MUX)])
                for c in cs
            )
        )

    return pred


def align(base, new, removable):
    i = j = 0
    removed, mapping = [], {}
    while j < len(new):
        if i == len(base):
            return removed, mapping, f"new packet {j} has no base counterpart"
        if base[i][1:] == new[j][1:]:
            mapping[j] = i
            i, j = i + 1, j + 1
        elif removable(base[i]):
            removed.append(i)
            i += 1
        else:
            return (
                removed,
                mapping,
                f"base packet {i} {base[i][1:]} vs new packet {j} {new[j][1:]}",
            )
    for k in range(i, len(base)):
        if not removable(base[k]):
            return removed, mapping, f"base packet {k} {base[k][1:]} missing from new"
        removed.append(k)
    return removed, mapping, None


def predicted_removed(prj, name):
    seg = sbx_model.device_segment(
        open(f"{prj}/input_physical.mlir").read(), sbx_model.design_device(prj, name)
    )
    return len(
        re.findall(r"aie\.connect<DMA : \d+, North : \d+> \{is_ctrl_pkt_overlay\}", seg)
    )


def overlay_only(model):
    """The FG3 residue: shim Mux_Config payload writes whose value is overlay-only under their column's seed. A
    shim Mux_Config write in a column the seed has no entry for cannot be classified and is refused (SystemExit),
    never counted as 0."""
    if model.seed is None:
        return 0
    n = 0
    for e in model.runlist:
        for p in e.events:
            if isinstance(p, sync_model.Push) and p.control:
                for w in p.writes:
                    if w.row != 0 or w.offset != regmap.MUX:
                        continue
                    s = model.seed.get((w.col, 0, regmap.MUX))
                    if s is None:
                        raise SystemExit(
                            f"{e.name}: shim {w.col} Mux_Config payload write 0x{w.value:x} has no seed entry for its column"
                        )
                    if _overlay_only_value(w.value, s):
                        n += 1
    return n


def _ctl(e):
    return sum(isinstance(p, sync_model.Push) and p.control for p in e.events)


def _chains_emptied(entry, removed_pkts):
    n = 0
    for p in entry.events:
        if (
            isinstance(p, sync_model.Push)
            and p.control
            and p.writes
            and {w.pkt for w in p.writes} <= removed_pkts
        ):
            n += 1
    return n


def identity(base_prj, new_prj, entries=None):
    bm, nm = sync_model.load(base_prj, entries), sync_model.load(new_prj, entries)
    if [e.name for e in bm.runlist] != [e.name for e in nm.runlist]:
        raise SystemExit(
            f"runlists differ: {[e.name for e in bm.runlist]} vs {[e.name for e in nm.runlist]}"
        )
    rows = []
    for be, ne in zip(bm.runlist, nm.runlist):
        b = sync_model.packet_list(entry_words(base_prj, be.name))
        n = sync_model.packet_list(entry_words(new_prj, ne.name))
        removed, _, bad = align(b, n, removable_for(nm.seed, be, b))
        rows.append(
            {
                "entry": be.name,
                "removed": len(removed),
                "predicted": predicted_removed(new_prj, ne.name),
                "pushes_dropped": _ctl(be) - _ctl(ne),
                "chains_emptied": _chains_emptied(be, set(removed)),
                "overlay_only": 0,
                "bad": bad,
            }
        )
    if rows:
        # the whole-runlist count, reported once
        rows[-1]["overlay_only"] = overlay_only(nm)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base")
    ap.add_argument("new")
    ap.add_argument("--entries")
    a = ap.parse_args(argv)
    try:
        rows = identity(a.base, a.new, a.entries.split(",") if a.entries else None)
    except (SystemExit, OSError) as e:
        print(f"stream_diff: input error: {e}", file=sys.stderr)
        return 2
    ok = True
    for r in rows:
        good = (
            r["bad"] is None
            and r["removed"] == r["predicted"]
            and r["pushes_dropped"] == r["chains_emptied"]
            and r["overlay_only"] == 0
        )
        ok &= good
        print(
            " ".join(f"{k}={v}" for k, v in r.items()) + ("" if good else "  <-- FAIL")
        )
    tot = {
        k: sum(r[k] for r in rows)
        for k in ("removed", "predicted", "pushes_dropped", "chains_emptied")
    }
    print("TOTAL " + " ".join(f"{k}={v}" for k, v in tot.items()))
    print(f"IDENTITY: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
