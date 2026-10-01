# F2: per-column transfer split of a rung-18 build (usage: e1f2_split8.py <18-reconfig-scaling dir> <build dir>...); phase letters c/e/t, tile type+row, words; B2 = a base to 2 cores.
import sys
import os

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "../../../19-ctrl-multicast-bench/tools",
    ),
)
import arm_counts as A, sync_model, os, struct, collections

for d in sys.argv[2:]:
    path = f"{sys.argv[1]}/{d}"
    ((elf, prj),) = A.resolve(path)
    cname, cfg = A.config_of(prj)
    inst = {i["id"]: i for i in cfg["instance"]}
    ent = (
        {e.name: e for e in sync_model.load(prj, ["config_2"]).runlist}
        if cname == A.CONFIGS[0]
        else A.load_plain(prj, cname, inst, ["config_2"])
    )["config_2"]
    raw = open(
        os.path.join(prj, os.path.basename(inst["config_2"]["ctrl_packet_file"])), "rb"
    ).read()
    words = struct.unpack(f"<{len(raw)//4}I", raw)
    ev = A.transfers_of(ent, sync_model.packet_list(words))
    tr = [e for e in ev if e["ev"] == "transfer"]
    print(
        d,
        "total transfers",
        len(tr),
        "words",
        sum(e["words"] for e in tr),
        "awaits",
        sum(e["ev"] == "await" for e in ev if True),
    )
    per = collections.defaultdict(lambda: collections.Counter())
    for e in tr:
        per[e["shim"]][e["phase"]] += 1
    sigs = collections.Counter()
    for c in sorted(per):
        seq = [
            (
                e["phase"][0],
                "".join(ty[0] + str(r) for _, r, ty, _ in e["tiles"])
                + ("B%d" % e["base"] if e["base"] else ""),
                e["words"],
            )
            for e in tr
            if e["shim"] == c
        ]
        sigs[str(seq)] += 1
        print(" col", c, dict(per[c]), "words", sum(x[2] for x in seq))
    print(" distinct per-column sequences:", len(sigs))
    for k, v in sigs.items():
        print("  x", v, k)
