#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Model handoff registration: the paper session's process simulator v2 (sim2.py, vault commit 5354a76, copied unchanged
beside this file) on every built arm of an arms file, under the handoff's two alternatives, before the campaign.

  md_predict.py <arms.txt> [--out FILE]

Per arm (floors `_fl` and `nop` are skipped: the model does not predict the floor): the timed entries (config_2..config_8,
or config_<i>_cfg under CFG_ENTRY=1), each entry's CP event stream compacted as the paper session's extract2.py does (via
this repo's sync_model), the simulator's above-floor time sim(entry) - sim(entry's data path alone), median over entries.
For a _cfg part (no data path) that is sim(entry), the time above an empty dispatch with the same arguments.
  A (per-command): constants_v2.json with ccmd 0.08, cmw 0, R 1.65, wake 0.39 us
  B (maskwrite):   constants_v2.json with ccmd 0, cmw 0.42, R 0.94, wake 0.80 us
Known limit carried from sim2.py: a sync covering several columns (PROBE_MSYNC) waits on its first column only.
"""

import argparse, glob, json, os, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "19-ctrl-multicast-bench", "tools"))
import sim2
import sync_model as sm

RUNG = {"17": "17-whole-array-matmul", "18": "18-reconfig-scaling"}
BASE = json.load(open(os.path.join(HERE, "constants_v2.json")))
ALT = {
    "A": dict(BASE, ccmd=0.08, cmw=0.0, R=1.65, wake=0.39),
    "B": dict(BASE, ccmd=0.0, cmw=0.42, R=0.94, wake=0.80),
}


def compact(ev):
    """extract2.py's compaction: host-write runs (words and distinct commands per kind), pushes, syncs."""
    res, run, cmds = [], {}, {}

    def flush():
        if run:
            res.append(["H", dict(run), {k: len(v) for k, v in cmds.items()}])
            run.clear()
            cmds.clear()

    for x in ev:
        n = type(x).__name__
        if n == "HostWrite":
            run[x.kind] = run.get(x.kind, 0) + 1
            cmds.setdefault(x.kind, set()).add(x.at)
        else:
            flush()
            if n == "Push":
                cols = (
                    {h[0] for _pid, hops in x.hops.values() for h in hops}
                    if x.control
                    else {x.col}
                )
                res.append(
                    [
                        "P",
                        x.col,
                        int(x.control),
                        len(x.bds),
                        sum(b.words for b in x.bds),
                        x.row,
                        len(cols),
                        len(x.hops),
                    ]
                )
            elif n == "Sync":
                res.append(["S", x.col, x.ncol, x.row])
            else:
                res.append([n])
    flush()
    return res


def arms(path):
    for l in open(path):
        if not l.strip() or l.startswith("#"):
            continue
        rung, lab, *kv = l.split()
        label, bd = lab.split("@")
        v = dict(x.split("=", 1) for x in kv)
        yield rung, label, bd, v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("arms")
    ap.add_argument("--out")
    o = ap.parse_args()
    L = [
        f"# Model handoff registration: sim2 (v2) above-floor prediction per arm, us, median over the timed entries; made by md_predict.py on {os.path.basename(o.arms)}.",
        "# A = per-command (ccmd 0.08, cmw 0, R 1.65, wake 0.39); B = maskwrite (ccmd 0, cmw 0.42, R 0.94, wake 0.80); the rest constants_v2.json.",
        "label | entries | A | B",
    ]
    for rung, label, bd, v in arms(o.arms):
        if (
            label.endswith("_fl")
            or label.endswith("_nop")
            or v.get("EMPTY_ENTRY") == "1"
        ):
            continue
        prj = glob.glob(os.path.join(ROOT, RUNG[rung], bd, "overlay_*.prj"))
        if len(prj) != 1:
            raise SystemExit(
                f"{label}: expected one overlay_*.prj in {bd}, found {len(prj)}"
            )
        suf = "_cfg" if v.get("CFG_ENTRY") == "1" else ""
        names = [f"config_{i}{suf}" for i in range(2, int(v.get("NUM", "8")) + 1)]
        m = sm.load(prj[0], names)
        evs = [compact(e.events) for e in m.runlist if e.name in names]
        if len(evs) != len(names):
            raise SystemExit(f"{label}: {len(evs)} of {len(names)} timed entries found")
        p = {a: st.median(sim2.above(ev, k) for ev in evs) for a, k in ALT.items()}
        L.append(f"{label} | {names[0]}..{names[-1]} | {p['A']:.2f} | {p['B']:.2f}")
    text = "\n".join(L) + "\n"
    if o.out:
        open(o.out, "w").write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
