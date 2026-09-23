#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Segment structure of PRE-dedup per-tile control-packet streams, per
# multicast group / config / phase. Input: aie-opt output of
#   aie-expand-load-pdi{ctrl-pkt...},aie.device(aie-legalize-ctrl-packet[,sort])
#   python3 segs.py <expanded.mlir> [--off] [--nat <unsorted.mlir>] [-v]
# --off : no mcast stamps; group = all compute tiles (row>=2) of a column.
import collections, itertools, re, sys, os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from class_shape import block  # noqa: E402

PKT = re.compile(r"aiex\.control_packet \{([^}]*)\}")
TILE = re.compile(r"aie\.tile\((\d+), (\d+)\)(?: \{([^}]*)\})?")
CORE_CTL = 0x32000


def main_device(txt):
    # first unnamed device
    m = re.search(r"aie\.device\(npu2\) \{", txt)
    rest = txt[m.end() :]
    n = re.search(r"\n  aie\.device\(", rest)
    return rest[: n.start()] if n else rest


def parse(path):
    dev = main_device(open(path).read())
    tiles = {}
    for m in TILE.finditer(dev):
        c, r, a = int(m.group(1)), int(m.group(2)), m.group(3) or ""
        g = re.search(r"ctrl_pkt_mcast_group = (\d+)", a)
        s = re.search(r"ctrl_pkt_src_col = (\d+)", a)
        ms = re.search(r"ctrl_pkt_mcast_src_col = (\d+)", a)
        tiles[(c, r)] = dict(
            grp=int(g.group(1)) if g else None,
            src=int(s.group(1)) if s else (int(ms.group(1)) if ms else c),
        )
    seqs = collections.OrderedDict()
    parts = re.split(r"aie\.runtime_sequence ?(@\w+)?\(", dev)
    # parts: [pre, name1, body1, name2, body2 ...]
    for i in range(1, len(parts), 2):
        name = parts[i] or "@<unnamed>"
        body = parts[i + 1]
        pk, run, prev_pkt = [], 0, None
        for line in body.split("\n")[1:]:
            m = PKT.search(line)
            if m:
                if prev_pkt is False:
                    run += 1
                a = m.group(1)
                addr = int(re.search(r"address = (\d+)", a).group(1))
                data = tuple(
                    int(x)
                    for x in re.search(r"data = array<i32: ([^>]*)>", a)
                    .group(1)
                    .split(", ")
                )
                opc = int(re.search(r"opcode = (\d+)", a).group(1))
                pk.append((run if pk else 0, addr, opc, data))
                prev_pkt = True
            elif line.strip() and pk:
                prev_pkt = False
        if pk:
            seqs[name] = pk
    return tiles, seqs


def phases(pk, members):
    """per member: dict phase -> list of writes (opc, off, data). phase by dedup's
    rule: run0 enable (Core_Control bit0) -> 'ena', run0 other -> 'cfg',
    later runs -> 'tdn' (NOTE: the dedup pass itself lumps these into cfg)."""
    out = {m: {"cfg": [], "ena": [], "tdn": []} for m in members}
    for run, addr, opc, data in pk:
        t = (addr >> 25, (addr >> 20) & 0x1F)
        if t not in out:
            continue
        off = addr & 0xFFFFF
        if run > 0:
            ph = "tdn"
        elif t[1] >= 2 and off == CORE_CTL and data[0] & 1:
            ph = "ena"
        else:
            ph = "cfg"
        out[t][ph].append((opc, off, data))
    return out


def words(w):
    return 2 + len(w[2])  # INFERRED cost: pkt hdr + ctrl hdr + data


def rle(streams):
    L = max(len(s) for s in streams)
    marks = []
    for i in range(L):
        col = [s[i] if i < len(s) else None for s in streams]
        marks.append("C" if None not in col and all(x == col[0] for x in col) else "D")
    out = []
    for k, g in itertools.groupby(marks):
        out.append(f"{k}{len(list(g))}")
    return " ".join(out), marks


def lcs(a, b):
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            dp[i][j] = (
                dp[i + 1][j + 1] + 1
                if a[i] == b[j]
                else max(dp[i + 1][j], dp[i][j + 1])
            )
    i = j = 0
    s = []
    while i < n and j < m:
        if a[i] == b[j]:
            s.append(a[i])
            i += 1
            j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            i += 1
        else:
            j += 1
    return s


def common_subseq(streams):
    s = streams[0]
    for t in streams[1:]:
        s = lcs(s, t)
    return s


def prefix_len(streams):
    p = 0
    while all(p < len(s) for s in streams) and all(
        s[p] == streams[0][p] for s in streams
    ):
        p += 1
    return p


def analyse(streams, label, verbose, tiles_of):
    n = len(streams)
    if n < 2 or not any(streams):
        return None
    seg, marks = rle(streams)
    p = prefix_len(streams)
    resid = [s[p:] for s in streams]
    # 2. positional common after first divergence
    pos_after = sum(1 for i, k in enumerate(marks) if k == "C" and i >= p)
    # order-preserving multi-round: common subsequence of residuals
    cs = common_subseq(resid)
    # order-insensitive: multiset intersection of residuals
    ms = collections.Counter(resid[0])
    for r in resid[1:]:
        ms &= collections.Counter(r)
    set_n = sum(ms.values())
    cs_w = sum(words(w) for w in cs)
    set_w = sum(words(w) * c for w, c in ms.items())
    tot_w = sum(words(w) for s in streams for w in s)
    # dedup lumps teardown into its cfg bucket AFTER the cfg residual, so the
    # teardown is never prefix-deduped (validated against the built output).
    today_w = (
        tot_w
        if label.endswith("tdn")
        else tot_w - (n - 1) * sum(words(w) for w in streams[0][:p])
    )
    # divergent writes by block (offset only; use row 2 block naming)
    div = collections.Counter()
    for r in resid:
        for w in r:
            div[block((2 << 20) | w[1]).split()[1]] += 1
    div_common = collections.Counter(
        block((2 << 20) | w[1]).split()[1] for w in ms.elements()
    )
    # 4. subgroups: best nested subset prefix gain
    sub = []
    if n > 2:
        for k in range(n - 1, 1, -1):
            for idx in itertools.combinations(range(n), k):
                q = prefix_len([streams[i] for i in idx])
                if q > p:
                    sub.append((q, k, [tiles_of[i] for i in idx]))
    sub.sort(key=lambda x: (-x[1] * (x[0] - p), -x[0]))
    distinct = len(set(tuple(s) for s in streams))
    r = dict(
        label=label,
        n=n,
        lens=[len(s) for s in streams],
        seg=seg,
        prefix=p,
        pos_after=pos_after,
        cs=len(cs),
        set=set_n,
        tot_w=tot_w,
        today_w=today_w,
        mr_save_w=(n - 1) * cs_w,
        set_save_w=(n - 1) * set_w,
        div=dict(div),
        div_common=dict(div_common),
        sub=sub[:3],
        distinct=distinct,
    )
    return r


def groups_of(tiles, off):
    g = collections.defaultdict(list)
    for t, a in tiles.items():
        if off:
            if t[1] >= 2:
                g[("col", t[0])].append(t)
        elif a["grp"] is not None:
            g[(a["src"], a["grp"])].append(t)
    for k in g:
        g[k].sort()
    return dict(sorted(g.items()))


def run(path, off, nat, verbose):
    tiles, seqs = parse(path)
    groups = groups_of(tiles, off)
    natseqs = parse(nat)[1] if nat else None
    rows = []
    for sname, pk in seqs.items():
        for gk, mem in groups.items():
            ph = phases(pk, mem)
            if natseqs:
                php = phases(natseqs[sname], mem)
                same = all(ph[m] == php[m] for m in mem)
                if not same:
                    print(f"  !! natural-order per-tile stream differs: {sname} {gk}")
            for p in ("cfg", "ena", "tdn"):
                streams = [ph[m][p] for m in mem]
                r = analyse(streams, f"{sname} g{gk} {p}", verbose, mem)
                if r:
                    rows.append(r)
    return rows, groups, natseqs is not None


def fmt(r):
    s = (
        f"{r['label']:34s} n={r['n']} lens={r['lens']} distinct={r['distinct']} | {r['seg']:28s}"
        f" | prefix={r['prefix']} posC_after={r['pos_after']} LCS_resid={r['cs']} set_resid={r['set']}"
        f" | words tot={r['tot_w']} today={r['today_w']} mr_save={r['mr_save_w']} set_save={r['set_save_w']}"
    )
    s += f"\n      div={r['div']} commonInResid={r['div_common']}"
    if r["sub"]:
        s += "\n      subgroups(prefix,k,tiles)=" + "; ".join(
            f"{q}/{k}{t}" for q, k, t in r["sub"]
        )
    return s


if __name__ == "__main__":
    a = sys.argv[1:]
    off = "--off" in a
    v = "-v" in a
    nat = a[a.index("--nat") + 1] if "--nat" in a else None
    rows, groups, _ = run(a[0], off, nat, v)
    print("groups:", {k: v_ for k, v_ in groups.items()})
    seen = {}
    for r in rows:
        print(fmt(r))
    # totals
    T = collections.Counter()
    for r in rows:
        for k in ("tot_w", "today_w", "mr_save_w", "set_save_w"):
            T[k] += r[k]
    print("TOTAL", dict(T))
