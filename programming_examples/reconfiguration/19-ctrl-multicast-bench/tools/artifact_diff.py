#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Build identity of two build dirs of one arm, up to the measured build noise:
# every .bin in the overlay .prj must match byte for byte, and the overlay ELF
# may differ only in PDI header bytes 152-155 and 204-207 of each .pdi.*
# section and in the .note.xrt.UID descriptor (bytes 16-31 of the note), which
# also differ between two builds from the same binary. test.exe is not compared.
#   python3 artifact_diff.py [--map OLD=NEW ...] <old build dir> <new build dir>
# ELF and .bin names are compared in both directions (a file present on one
# side only is a difference, as is a new .prj with no .bin at all).
# `--map` compares an old-side ELF (and its .prj) whose name contains OLD with
# the new-side ELF named with NEW in its place: an artifact rename is measured
# by content.
# Prints "identical" or one line per difference; exit 0 identical, 1 otherwise.
import argparse
import glob
import os
import struct
import sys


def sections(b):
    shoff = struct.unpack_from("<I", b, 0x20)[0]
    es, n, si = struct.unpack_from("<HHH", b, 0x2E)
    hdrs = [struct.unpack_from("<IIIIII", b, shoff + i * es) for i in range(n)]
    so = hdrs[si][4]
    name = lambda x: b[so + x : b.index(b"\0", so + x)].decode()
    # (name, file offset, size); SHT_NOBITS (8) has no file bytes
    return [(name(h[0]), h[4], h[5]) for h in hdrs if h[1] != 8]


def noise(sec, rel):
    if sec.startswith(".pdi."):
        return 152 <= rel <= 155 or 204 <= rel <= 207
    return sec == ".note.xrt.UID" and 16 <= rel < 32


def read(path):
    with open(path, "rb") as f:
        return f.read()


def elf_diffs(a, b):
    if len(a) != len(b):
        return [f"elf size {len(a)} -> {len(b)}"]
    secs = sections(b)
    out = []
    for o in (i for i in range(len(a)) if a[i] != b[i]):
        hit = [(s, o - off) for s, off, sz in secs if off <= o < off + sz]
        sec, rel = hit[0] if hit else ("<none>", o)
        if not noise(sec, rel):
            out.append(f"elf {sec}+{rel}")
    return out


def names(d, pattern):
    return {os.path.basename(p) for p in glob.glob(os.path.join(d, pattern))}


def renamed(name, maps):
    """`name` with each OLD=NEW of --map substituted, in order."""
    for m in maps:
        old, new = m.split("=", 1)
        name = name.replace(old, new)
    return name


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="build identity of two build dirs of one arm"
    )
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--map", action="append", default=[], metavar="OLD=NEW")
    a = ap.parse_args(argv)
    bad = [m for m in a.map if "=" not in m]
    if bad:
        ap.error(f"--map needs OLD=NEW: {bad}")
    old, new, diffs, ren = a.old, a.new, [], {}
    for e in sorted(names(old, "*.elf")):
        r = renamed(e, a.map)
        if r in ren:
            diffs.append(f"--map sends {ren[r]} and {e} to {r}")
        ren[r] = e
    eo, en = set(ren), names(new, "*.elf")
    diffs += [f"elf only in old: {ren[e]}" for e in sorted(eo - en)]
    diffs += [f"elf only in new: {e}" for e in sorted(en - eo)]
    if not en:
        diffs.append("no .elf in new dir")
    for e in sorted(eo & en):
        oe = ren[e]
        diffs += elf_diffs(read(os.path.join(old, oe)), read(os.path.join(new, e)))
        po, pn = os.path.join(old, oe[:-4] + ".prj"), os.path.join(new, e[:-4] + ".prj")
        bo, bn = names(po, "*.bin"), names(pn, "*.bin")
        if not bn:
            diffs.append(f"no .bin in {pn}")
        diffs += [f"bin only in old: {b}" for b in sorted(bo - bn)]
        diffs += [f"bin only in new: {b}" for b in sorted(bn - bo)]
        for b in sorted(bo & bn):
            if read(os.path.join(po, b)) != read(os.path.join(pn, b)):
                diffs.append(f"bin {b}")
    print("\n".join(diffs) if diffs else "identical")
    sys.exit(1 if diffs else 0)


if __name__ == "__main__":
    main()
