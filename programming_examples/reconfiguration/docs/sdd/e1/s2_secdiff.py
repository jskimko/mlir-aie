import struct, sys, collections


def secs(b):
    # ELF32 or 64
    cls = b[4]
    if cls == 2:
        shoff = struct.unpack_from("<Q", b, 0x28)[0]
        es, n, si = struct.unpack_from("<HHH", b, 0x3A)
        h = [struct.unpack_from("<IIQQQQIIQQ", b, shoff + i * es) for i in range(n)]
        off, sz = 4, 5
    else:
        shoff = struct.unpack_from("<I", b, 0x20)[0]
        es, n, si = struct.unpack_from("<HHH", b, 0x2E)
        h = [struct.unpack_from("<IIIIIIIIII", b, shoff + i * es) for i in range(n)]
        off, sz = 4, 5
    so = h[si][off]
    nm = lambda x: b[so + x : b.index(b"\0", so + x)].decode()
    return [(nm(x[0]), x[1], x[off], x[sz]) for x in h]


def report(a, b):
    A = open(a, "rb").read()
    B = open(b, "rb").read()
    out = collections.OrderedDict()
    tot = 0
    sa = secs(A)
    covered = bytearray(len(A))
    for nme, ty, o, s in sa:
        if ty == 8 or s == 0:
            continue
        d = [i for i in range(o, o + s) if A[i] != B[i]]
        for i in range(o, o + s):
            covered[i] = 1
        if d:
            out[nme] = (len(d), s, d[0] - o, d[-1] - o)
        tot += len(d)
    outside = [i for i in range(len(A)) if not covered[i] and A[i] != B[i]]
    return len(A), len(B), sum(x != y for x, y in zip(A, B)), out, len(outside)


for d in sys.argv[3:]:
    r = report(
        f"c4/build_elf/{d}/fused_op.elf" if d != "." else "c4/build_elf/fused_op.elf",
        f"s2/build_elf/{d}/fused_op.elf" if d != "." else "s2/build_elf/fused_op.elf",
    )
    print(
        d,
        "size",
        r[0],
        r[1],
        "differing bytes",
        r[2],
        "outside any section (headers/tables)",
        r[4],
    )
    for k, v in r[3].items():
        print(
            f"   {k}: {v[0]} of {v[1]} bytes differ (first/last offset in section {v[2]}..{v[3]})"
        )
