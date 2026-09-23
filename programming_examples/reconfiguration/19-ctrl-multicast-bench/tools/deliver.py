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
# route ending at a non-control master, and an ORDER hazard -- a tile reached
# within one epoch from two shims or over two routes, where nothing orders
# the writes.   python3 deliver.py <prj> [--device ctrl_pkt_overlay]
import re
import subprocess
import sys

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


def received(prj, entry, device):
    dev = sbx_model.Device(open(f"{prj}/input_physical.mlir").read(), device)
    al = sbx_model.allocs(prj)
    w = sbx_model.words(prj, entry)
    seq, arrivals, problems = {}, [], []
    for e, epoch in enumerate(sbx_model.epochs(prj, entry)):
        for alloc, off, n in epoch:
            pk = sbx_model.packets(w, off, n)
            ids = {p[0] for p in pk}
            if len(ids) != 1:
                problems.append(
                    f"{entry}: MIXED-ID transfer @{off}+{n} ids {sorted(ids)}"
                )
            col, ch = al[alloc]
            tiles, _, probs = dev.walk(col, ch, pk[0][0])
            problems += [f"{entry} [{device}]: {p}" for p in probs]
            for t, trail in tiles.items():
                arrivals.append((e, t, alloc, trail))
                seq.setdefault(t, []).extend(
                    (hdr & 0xFFFFF, data) for _, hdr, data in pk
                )
    problems += [f"{entry}: {h}" for h in order_hazards(arrivals)]
    return seq, problems


def order_hazards(arrivals):
    """arrivals: (epoch, tile, source, trail). Two sources, or two trails from
    one source, reaching one tile within one epoch leave its writes unordered."""
    keys = {}
    for e, t, src, trail in arrivals:
        keys.setdefault((e, t), set()).add((src, trail))
    return [
        f"ORDER epoch {e} tile {t}: {len(k)} unordered routes"
        for (e, t), k in sorted(keys.items())
        if len(k) > 1
    ]


def main():
    args = sys.argv[1:]
    device = "ctrl_pkt_overlay"
    if "--device" in args:
        i = args.index("--device")
        device = args[i + 1]
        del args[i : i + 2]
    (prj,) = args
    bad = []
    for entry in sbx_model.entries(prj):
        got, probs = received(prj, entry, device)
        want = reference(prj, entry)
        bad += probs
        for t in sorted(set(got) | set(want)):
            if got.get(t, []) != want.get(t, []):
                bad.append(
                    f"{entry}: tile {t} receives {len(got.get(t, []))} writes, reference "
                    f"{len(want.get(t, []))}; sequences differ"
                )
    for b in bad:
        print(b)
    print(f"{prj}: {'PASS' if not bad else 'FAIL'} ({len(bad)} problems)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
