#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 offline counts (handoff "Offline counts"; draft <X.*>): X.cap, X.host, X.diff, X.ids, X.compile, X.uniq.

  offline_counts.py [--out F]            write the report (default $E/offline_counts.txt)
  offline_counts.py --measure-compile    first time the rung-18 compiles (fresh BUILDDIRs e1_xc_*), sequentially,
                                         into $E/counts/compile_times.json (heavy CPU: never during a campaign)

X.cap   per overlay build (input_physical.mlir): the designs folded; the overlay's packet ids (distinct
        aie.packet_flow ids of @ctrl_pkt_overlay; budget 32, ids 0-31) and control shim channels
        (aie.shim_dma_allocation; budget 2 MM2S per shim column); the most overlay rules on one slave port of any
        design (budget SLOTS = 4); per design its tightest port (most rules, overlay + data, on one slave port) and
        how many designs have a port at 4/4 (no slot left).
X.host  Task 10's host diff of the amd-iron branch (llama_offline.txt HOST DIFF).
X.diff  the share of configuration words (write32 --data-only-entries _cfg TXNs: W 1, BW its data words, MW 1) a
        register-state diff between consecutive configurations would drop, cyclically in host order: "payload" =
        against the previous configuration's own payload; "state" = against the register state every earlier _cfg
        write left (steady state: the second pass of the cycle; a LOAD_PDI wipes it). A masked write drops when its
        masked bits are known and equal.
X.ids   the one-shim packet-id ceiling (rung 19 README, T14).
X.compile  wall time per design and per fold (compile_times.json), and the control payload per method (arm_counts
        rows of the C1 builds at 8x4 PAD 0): bytes the CP writes (cp_write_bytes), control packets (ctrl_bytes) and
        PDIs (loadpdi_bytes), per configuration (config_2) and per program (init + every config).
X.uniq  Task 10's unique configurations per llama token (llama_offline.txt), and the hardware-context limit: the
        harness clamp (HW_CTX_CAP) and the loaded driver's source constant for this NPU (hwctx_limit).
"""

import argparse
import collections
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
TOOLS = os.path.join(R, "19-ctrl-multicast-bench", "tools")
sys.path.insert(0, HERE)
sys.path.insert(0, TOOLS)
import txn_decode  # noqa: E402
import x6_routing as X  # noqa: E402

TMP = os.environ.get("TMPDIR", "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp")
R18 = os.path.join(R, "18-reconfig-scaling")
R17 = os.path.join(R, "17-whole-array-matmul")
PKT_IDS = 32  # AIETargetModel getMaxPacketId = 31: ids 0-31
SHIM_MM2S = 2  # shim DMA MM2S channels per column
FLOW = re.compile(r"aie\.packet_flow\((\d+)\)")
SHIMALLOC = re.compile(r"aie\.shim_dma_allocation @\w+\(%\w+?_(\d+)_0, MM2S")

CAP_BUILDS = [
    ("rung 18 8x4, off (pg1)", f"{R18}/e1_pg1"),
    ("rung 18 8x4, column (pcolg1)", f"{R18}/e1_pcolg1"),
    ("rung 18 8x4, span w=2", f"{R18}/e1_sw2_ps0"),
    ("rung 17 matmul, off", f"{R17}/e1_r17cp_fl"),
    ("rung 17 matmul, column", f"{R17}/b0_r17_c2_column_ps1"),
    ("rung 17 matmul, span", f"{R17}/b0_r17_c2_span_ps1"),
    (
        "llama, ctrlpkt parallel",
        f"{TMP}/e1/c4_dump_ctrlpkt_parallel/build_elf/ctrlpkt_parallel",
    ),
    (
        "llama, ctrlpkt parallel column",
        f"{TMP}/e1/c4_dump_ctrlpkt_parallel_column/build_elf/ctrlpkt_parallel_column",
    ),
    # Task 10's builds, superseded by the C4 builds above (mlir-aie 8e9d4289b); kept beside them
    (
        "llama, ctrlpkt parallel (Task 10 build, superseded)",
        f"{TMP}/llama_run/build_elf_c0/ctrlpkt_parallel",
    ),
    (
        "llama, ctrlpkt parallel column (Task 10 build, superseded)",
        f"{TMP}/llama_run/build_elf_c0/ctrlpkt_parallel_column",
    ),
]
# X.diff llama: the C4 write32 --data-only-entries build (mlir-aie 8e9d4289b); override with --llama-diff-dir
LLAMA_DIFF = f"{TMP}/e1/c4_do/build_elf/write32/fused_op_fused.mlir.d"
LLAMA_DIFF_OLD = (
    f"{TMP}/x8/run_do/build_elf/write32/fused_op_fused.mlir.d"  # Task 10, superseded
)
PAYLOAD_BUILDS = [
    ("write32", "e1_w32"),
    ("fused_bw (blockwrites, one context)", "e1_fbw"),
    ("fused_cp (ctrlpkt, one context)", "e1_fcp"),
    ("ctrlpkt shim-parallel", "e1_p"),
    ("ctrlpkt + merged enable", "e1_pg1"),
    ("ctrlpkt column multicast", "e1_pcolg1"),
    ("ctrlpkt span w=2", "e1_sw2_ps0"),
    ("warm (PDI per switch)", "e1_warm"),
    ("warm blockwrites (EXPAND=1)", "e1_bw"),
]
# X.compile: (what, BUILDDIR, make args); every one 8x4 PAD 0
COMPILES = [
    ("one design (standalone full ELF)", "e1_xc_cold1", "METHOD=cold NUM=1"),
    ("fold of 8, write32", "e1_xc_w32", "METHOD=write32 NUM=8"),
    ("fold of 8, loadpdi", "e1_xc_lpdi", "METHOD=loadpdi NUM=8"),
    (
        "fold of 8, ctrlpkt shim-parallel + merged enable",
        "e1_xc_pg1",
        "METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 NUM=8",
    ),
    (
        "fold of 8, ctrlpkt column multicast",
        "e1_xc_pcol",
        "METHOD=ctrlpkt PARALLEL=1 CTRL_MCAST=column MERGE_ENABLE=1 NUM=8",
    ),
]
COMPILE_JSON = os.path.join(HERE, "counts", "compile_times.json")


def _read(p):
    with open(p) as f:
        return f.read()


# ---- X.cap ----
def overlay_caps(text):
    D = X.devices(text)
    ov = D.get("ctrl_pkt_overlay", "")
    designs = [n for n in D if n != "ctrl_pkt_overlay"]
    cols = collections.Counter(SHIMALLOC.findall(ov))
    ids = set(map(int, FLOW.findall(ov)))
    tight, ovmax = [], 0
    for n in designs:
        pr = X.port_rules(D[n])
        ovmax = max([ovmax] + [o for o, _d in pr.values()])
        tight.append(max((o + d for o, d in pr.values()), default=0))
    return {
        "designs": len(designs),
        "pkt_ids": len(ids),
        "max_pkt_id": max(ids, default=-1),
        "shim_channels": sum(cols.values()),
        "shim_channels_max_col": max(cols.values(), default=0),
        "ov_rules_max_port": ovmax,
        "tightest": tight,
        "designs_full_port": sum(t >= X.SLOTS for t in tight),
    }


def phys_of(build):
    for pat in (
        "*.prj/input_physical.mlir",
        "fused_op_fused.mlir.d/input_physical.mlir",
    ):
        g = sorted(glob.glob(os.path.join(build, pat)))
        if g:
            return g[0]
    return None


# ---- X.diff ----
def _words(ops):
    for o in ops:
        if o.kind == "W":
            yield (o.addr, o.value, 0xFFFFFFFF)
        elif o.kind == "BW":
            for j, v in enumerate(o.data):
                yield (o.addr + 4 * j, v, 0xFFFFFFFF)
        elif o.kind == "MW":
            yield (o.addr, o.value, o.mask)
        elif o.kind == "LOADPDI":
            yield None


def _redundant(st, w):
    a, v, m = w
    if a not in st:
        return False
    sv, sk = st[a]
    return (sk & m) == m and (sv & m) == (v & m)


def _apply(st, w):
    a, v, m = w
    sv, sk = st.get(a, (0, 0))
    st[a] = ((sv & ~m) | (v & m), sk | m)


def reg_diff(configs):
    """configs: per configuration, its _cfg ops, in host order (cyclic)."""
    n, words, dp, ds, lp = len(configs), 0, 0, 0, 0
    for k in range(n):
        prev = {}
        for w in _words(configs[k - 1]):
            if w is not None:
                _apply(prev, w)
        for w in _words(configs[k]):
            if w is not None:
                words += 1
                dp += _redundant(prev, w)
    st = {}
    for p in (0, 1):
        for c in configs:
            for w in _words(c):
                if w is None:
                    st.clear()
                    lp += p
                    continue
                if p:
                    ds += _redundant(st, w)
                _apply(st, w)
    return {
        "configs": n,
        "words": words,
        "dropped_payload": dp,
        "dropped_state": ds,
        "loadpdis": lp,
    }


def cfg_bins(d, key):
    """The _cfg TXNs of a --data-only-entries build dir, in host order (key: the entry's order)."""
    fs = glob.glob(os.path.join(d, "npu_insts_full_elf_main_*_cfg.bin"))
    return sorted(fs, key=key)


# ---- records ----
def host_diff(t):
    m = re.search(
        r"total:\s+(\d+) files changed, (\d+) insertions\(\+\), (\d+) deletions", t
    )
    r = re.search(r"host runtime \.py only.*?\+(\d+) -(\d+)", t)
    return {
        "files": int(m.group(1)),
        "added": int(m.group(2)),
        "removed": int(m.group(3)),
        "runtime_added": int(r.group(1)),
        "runtime_removed": int(r.group(2)),
    }


def unique_line(t):
    m = re.findall(r"UNIQUE entries=(\d+) unique=(\d+) designs=(\d+)`", t)
    return tuple(map(int, m[-1]))


def harness_cap(t):
    return int(re.search(r"HW_CTX_CAP\s*=\s*(\d+)", t).group(1))


def ctx_limit(src, dev, rev):
    a = os.path.join(src, "drivers", "accel", "amdxdna")
    tbl = _read(os.path.join(a, "amdxdna_pci_drv.c"))
    m = re.search(rf"\{{\s*0x{dev:x},\s*0x{rev:x},\s*&(\w+)\s*\}}", tbl, re.I)
    info = m.group(1)
    regs = re.sub(r"^dev_(\w+)_info$", r"\1_regs.c", info)
    lim = int(
        re.search(r"\.hwctx_limit\s*=\s*(\d+)", _read(os.path.join(a, regs))).group(1)
    )
    mx = re.search(
        r"#define MAX_HWCTX_ID\s+(\d+)", _read(os.path.join(a, "amdxdna_ctx.c"))
    )
    return {
        "info": info,
        "regs": regs,
        "hwctx_limit": lim,
        "max_hwctx_id": int(mx.group(1)) if mx else None,
    }


def payload(rows):
    def num(r, k):
        v = r.get(k, 0)
        return v if isinstance(v, int) else 0

    keys = ("cp_write_bytes", "ctrl_bytes", "loadpdi_bytes")
    cfg = [
        r
        for r in rows
        if r.get("kind") == "entry" and re.search(r"(^|:)config_\d+$", r["entry"])
    ]
    init = [r for r in rows if r.get("kind") == "init"]
    two = next(r for r in cfg if re.search(r"(^|:)config_2$", r["entry"]))
    pc = {k: num(two, k) for k in keys}
    pc["total"] = sum(pc.values())
    pp = {k: sum(num(r, k) for r in init + cfg) for k in keys}
    pp["total"] = sum(pp.values())
    return {"per_config": pc, "per_program": pp, "configs": len(cfg)}


# ---- X.compile measurement ----
def measure_compile():
    out = {}
    for what, bd, args in COMPILES:
        subprocess.run(["rm", "-rf", bd], cwd=R18, check=True)
        a = args.split() + [f"BUILDDIR={bd}"]
        n = int(re.search(r"NUM=(\d+)", args).group(1))
        sa = "_sa" if "cold" in args else ""
        pre = [f"{bd}/test.exe"] + [
            f"{bd}/design_c{i}{sa}.mlir" for i in range(1, n + 1)
        ]
        subprocess.run(["make", *a, *pre], cwd=R18, check=True, capture_output=True)
        t = time.time()
        r = subprocess.run(["make", *a, "all"], cwd=R18, capture_output=True, text=True)
        dt = time.time() - t
        if r.returncode:
            raise SystemExit(
                f"{what}: make failed\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}"
            )
        out[what] = {
            "builddir": bd,
            "args": args,
            "wall_s": round(dt, 1),
            "aiecc_runs": r.stdout.count("==>  aiecc"),
        }
        print(f"{what}: {dt:.1f} s", flush=True)
    head = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=R, capture_output=True, text=True
    ).stdout.strip()
    json.dump(
        {
            "commit": head,
            "date": time.strftime("%Y-%m-%d %H:%M"),
            "host": os.uname().nodename,
            "builds": out,
        },
        open(COMPILE_JSON, "w"),
        indent=1,
    )


# ---- report ----
def report(llama_diff=LLAMA_DIFF):
    import arm_counts

    head = subprocess.run(
        ["git", "log", "-1", "--format=%h %cd", "--date=short"],
        cwd=R,
        capture_output=True,
        text=True,
    ).stdout.strip()
    L = [
        f"# E1 offline counts (offline_counts.py), mlir-aie {head}, generated {time.strftime('%Y-%m-%d %H:%M')}"
    ]

    L.append(
        "\n## X.cap -- overlay capacity (budgets: packet ids 32 = 0-31; rule slots 4 per slave port; "
        "control shim channels 2 MM2S per column)"
    )
    L.append(
        "build\tdesigns\tpkt_ids(max id)\tshim_ch(max/col)\tov_rules_max_port\ttightest port per design "
        "(min/median/max)\tdesigns with a full port\tsource"
    )
    for lab, b in CAP_BUILDS:
        p = phys_of(b)
        if not p:
            L.append(f"{lab}\tnot built ({b})")
            continue
        c = overlay_caps(_read(p))
        t = sorted(c["tightest"])
        L.append(
            f"{lab}\t{c['designs']}\t{c['pkt_ids']}/{PKT_IDS} ({c['max_pkt_id']})\t"
            f"{c['shim_channels']} ({c['shim_channels_max_col']}/{SHIM_MM2S})\t{c['ov_rules_max_port']}/{X.SLOTS}\t"
            f"{t[0]}/{t[len(t) // 2]}/{t[-1]} of {X.SLOTS}\t{c['designs_full_port']}/{c['designs']}\t"
            f"{os.path.relpath(p, R) if p.startswith(R) else p}"
        )
    L.append(
        "designs per overlay: each design is routed alone around the pinned overlay, so the overlay itself sets"
        " no count; the count per family is what the campaign folds (above), and a design's headroom is its"
        " tightest port."
    )

    L.append(
        "\n## X.host -- host change, amd-iron branch switching llama from blockwrites to CPR (Task 10)"
    )
    h = host_diff(_read(os.path.join(HERE, "llama_offline.txt")))
    L.append(
        f"{h['files']} files, +{h['added']} -{h['removed']} (iron/common + llama_3.2_1b); host runtime .py only "
        f"+{h['runtime_added']} -{h['runtime_removed']}   [llama_offline.txt HOST DIFF]"
    )

    L.append(
        "\n## X.diff -- configuration words a register-state diff between consecutive configurations drops"
    )
    L.append(
        "set\tconfigs\twords\tdropped vs previous payload\tdropped vs register state\tLOAD_PDIs/cycle\tsource"
    )
    r18 = sorted(glob.glob(f"{R18}/e1_w32_fl/*.prj"))
    sets = []
    if r18:
        sets.append(
            (
                "rung 18 8x4 PAD 0 (8 add-K configs, differ only in core programs)",
                r18[0],
                lambda f: int(re.search(r"config_(\d+)_cfg", f).group(1)),
            )
        )
    lkey = lambda f: int(re.search(r"_(\d+)_cfg\.bin$", f).group(1))  # noqa: E731
    if os.path.isdir(llama_diff):
        sets.append(
            ("llama decode token (322 configure blocks, token order)", llama_diff, lkey)
        )
    if llama_diff == LLAMA_DIFF and os.path.isdir(LLAMA_DIFF_OLD):
        sets.append(
            ("llama decode token (Task 10 build, superseded)", LLAMA_DIFF_OLD, lkey)
        )
    for lab, d, key in sets:
        fs = cfg_bins(d, key)
        r = reg_diff([txn_decode.decode_file(f) for f in fs])
        w = r["words"]
        L.append(
            f"{lab}\t{r['configs']}\t{w}\t{r['dropped_payload']} ({100 * r['dropped_payload'] / w:.1f}%)\t"
            f"{r['dropped_state']} ({100 * r['dropped_state'] / w:.1f}%)\t{r['loadpdis']}\t"
            f"{os.path.relpath(d, R) if d.startswith(R) else d}"
        )

    L.append("\n## X.ids -- the one-shim packet-id limit (rung 19 README, T14 offline)")
    t14 = _read(os.path.join(R, "19-ctrl-multicast-bench", "README.md"))
    key = "So one shim sources 4 cores across 4 columns"
    i = t14.find(key)
    if i < 0:
        raise SystemExit("rung 19 README: the T14 one-shim ceiling sentence moved")
    sent = " ".join(
        t14[
            i : t14.index("draft's estimate", i)
            + len("draft's estimate of about 25 usable ids.")
        ].split()
    )
    L.append(sent)
    L.append(
        "(FANOUT=1, one core per column: the one-shim `xroute` arm builds at COLS=4 and stops at COLS=6, core "
        "(4, 2) has no globally-unique controller id; ids are 5 bits, 0-31.)"
    )

    L.append(
        "\n## X.compile -- compile wall time (same host, sequential) and control payload per method"
    )
    if os.path.exists(COMPILE_JSON):
        c = json.load(open(COMPILE_JSON))
        L.append(
            f"measured {c['date']} on {c['host']} at mlir-aie {c['commit']} (rung 18 8x4 PAD 0, fresh BUILDDIR, "
            "gen.py and test.exe untimed; the wall time of the make that runs aiecc):"
        )
        for what, v in c["builds"].items():
            L.append(f"  {what}\t{v['wall_s']} s\t({v['args']})")
    else:
        L.append(
            "not measured: run offline_counts.py --measure-compile (outside a campaign)"
        )
    L.append(
        "control payload bytes, rung 18 8x4 PAD 0 (arm_counts; per configuration = config_2, per program = "
        "init + 8 configs):"
    )
    L.append(
        "method\tbuild\tper config: CP writes / ctrl packets / PDIs = total\tper program total"
    )
    for lab, b in PAYLOAD_BUILDS:
        p = f"{R18}/{b}"
        if not os.path.isdir(p):
            L.append(f"{lab}\t{b}\tnot built")
            continue
        _pairs, rows, _x = arm_counts.load(p)
        q = payload(rows)
        c = q["per_config"]
        L.append(
            f"{lab}\t{b}\t{c['cp_write_bytes']} / {c['ctrl_bytes']} / {c['loadpdi_bytes']} = {c['total']}\t"
            f"{q['per_program']['total']} ({q['configs']} configs)"
        )

    L.append(
        "\n## X.uniq -- unique configurations per llama token; the hardware-context limit"
    )
    e, u, dz = unique_line(_read(os.path.join(HERE, "llama_offline.txt")))
    L.append(
        f"llama decode token: {e} configure blocks, {u} unique configuration payloads, {dz} designs "
        "[llama_offline.txt, arm_counts --unique on the _cfg parts]"
    )
    cap = harness_cap(_read(os.path.join(R, "common", "harness.h")))
    L.append(
        f"harness clamp: HW_CTX_CAP = {cap} (common/harness.h; the warm arm's residency pool never exceeds it)"
    )
    L.extend(driver_lines())
    return "\n".join(L) + "\n"


def driver_lines():
    try:
        pci = glob.glob("/sys/bus/pci/drivers/amdxdna/0000:*")[0]
        dev = int(_read(f"{pci}/device"), 16)
        rev = int(_read(f"{pci}/revision"), 16)
        ver = subprocess.run(
            ["modinfo", "-F", "version", "amdxdna"], capture_output=True, text=True
        ).stdout.strip()
        srcs = sorted(glob.glob("/usr/src/xrt-amdxdna-*"))
        src = next((s for s in srcs if ver.startswith(s.rsplit("-", 1)[-1])), None)
        if not src:
            return [
                f"driver source: not found for the loaded amdxdna {ver} (/usr/src/xrt-amdxdna-*)"
            ]
        c = ctx_limit(src, dev, rev)
    except (IndexError, OSError, AttributeError) as e:
        return [f"driver source: not found ({e}); 32 from the harness clamp"]
    return [
        f"loaded driver: amdxdna {ver} (dkms), NPU {os.path.basename(pci)} = 0x{dev:x} rev 0x{rev:x} -> "
        f"{c['info']} ({c['regs']}): hwctx_limit = {c['hwctx_limit']} firmware context slots (reported to "
        f"userspace as npu_task_max; the driver expects every firmware context id below it), MAX_HWCTX_ID = "
        f"{c['max_hwctx_id']} (driver handles) [{src}/drivers/accel/amdxdna]",
        f"so the record's 32 is the harness clamp: the driver source gives this NPU {c['hwctx_limit']} firmware "
        f"context slots (16 resident contexts ran in rung 15's warm sweep; more than {c['hwctx_limit']} "
        "concurrent contexts is not tested here)",
    ]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", default=os.path.join(HERE, "offline_counts.txt"))
    ap.add_argument(
        "--llama-diff-dir",
        default=LLAMA_DIFF,
        help="the llama write32 --data-only-entries fused_op_fused.mlir.d for X.diff (default: the C4 build)",
    )
    ap.add_argument("--measure-compile", action="store_true")
    a = ap.parse_args()
    if a.measure_compile:
        measure_compile()
    else:
        t = report(a.llama_diff_dir)
        open(a.out, "w").write(t)
        print(t, end="")
