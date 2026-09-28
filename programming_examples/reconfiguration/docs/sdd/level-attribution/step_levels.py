#!/usr/bin/env python3
# Are the latency levels (ROWS=4: ~104/113 us) the same phenomenon as the 10-20 us payload step?
# Per arm: the pooled per-dispatch distribution (configs 2-8; config 1 excluded as it sits high in every arm),
# its peaks (local maxima of a 1-us histogram smoothed over 3 bins, holding >= 4% of samples), and a histogram.
# If the step is occupancy moving between fixed levels, peak positions stay put across PAD and only their mass moves.
import glob, re, collections, sys

T = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp"


def pooled(tag, arm):
    xs = []
    for f in glob.glob(f"{T}/cp_{tag}_{arm}_rep*_r*.samples"):
        for line in open(f).read().splitlines()[1:]:
            p, inst, stream, us, ok = line.split()
            if int(p) >= 0 and stream == "run" and ok == "1" and int(inst) >= 2:
                xs.append(float(us))
    return xs


def peaks(xs):
    c = collections.Counter(int(x) for x in xs)
    lo, hi = min(c), max(c)
    sm = {b: (c[b - 1] + c[b] + c[b + 1]) / 3 for b in range(lo, hi + 1)}
    n = len(xs)
    out = []
    for b in range(lo + 1, hi):
        if sm[b] >= sm[b - 1] and sm[b] > sm[b + 1]:
            mass = sum(c[k] for k in range(b - 3, b + 4)) / n  # +-3 us around the peak
            if mass >= 0.04:
                out.append((b, mass))
    return out


def bars(xs, lo, hi):
    c = collections.Counter(int(x) for x in xs)
    n = len(xs)
    return "".join(
        " .:-=+*#%@"[min(9, int(100 * c[b] / n / 1.5))] for b in range(lo, hi)
    )


if __name__ == "__main__":
    SETS = {
        "fpr18": [
            f"fp_r18_P{p}_{m}"
            for m in ("d1", "g1")
            for p in (0, 400, 800, 1200, 1600, 2400, 3200, 4800)
        ],
        "kdr18": [
            f"kd_R2_P{p}_{m}_g1"
            for m in ("off", "column")
            for p in (0, 800, 1600, 3200, 4800)
        ],
        "rgr18": [
            f"rg_P{p}_{m}_g1"
            for m in ("off", "column")
            for p in (0, 100, 200, 400, 800, 1600)
        ],
    }
    LO, HI = 80, 140
    for tag, arms in SETS.items():
        print(
            f"\n== {tag}   histogram {LO}..{HI} us, 1 us per char (density . < : < - < = < + < * < # < % < @)"
        )
        for a in arms:
            xs = pooled(tag, a)
            if not xs:
                continue
            xs.sort()
            med = xs[len(xs) // 2]
            pk = " ".join(f"{b}({100*m:.0f}%)" for b, m in peaks(xs))
            print(f"{a:22s} |{bars(xs, LO, HI)}| med {med:6.1f}  peaks {pk}")
