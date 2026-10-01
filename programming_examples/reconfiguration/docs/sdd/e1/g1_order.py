# usage: g1_order.py <prj>: per entry, is every control push before the first data push or host register write closed
# by its matched sync before it? Host writes to shim tiles (row 0: BD, channel and queue setup of every push) are the
# delivery's own; an application host write targets a core or memtile. prints BAD lines and a summary.
import sys

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import sync_model, sync_sat

m = sync_model.load(sys.argv[1])
bad = n = 0
for e in m.runlist:
    ev = e.events
    first_data = next(
        (
            i
            for i, x in enumerate(ev)
            if (isinstance(x, sync_model.Push) and not x.control)
            or (isinstance(x, sync_model.HostWrite) and x.row > 0)
        ),
        None,
    )
    if first_data is None:
        continue
    n += 1
    if not any(isinstance(x, sync_model.Push) and x.control for x in ev[:first_data]):
        bad += 1
        print("BAD", e.name, "no control push before the first data push or host write")
        continue
    match, _, _ = sync_sat.match_syncs(ev)
    for i, x in enumerate(ev[:first_data]):
        if (
            isinstance(x, sync_model.Push)
            and x.control
            and not (i in match and match[i] < first_data)
        ):
            bad += 1
            print(
                "BAD",
                e.name,
                "control push",
                i,
                "not closed before data push",
                first_data,
            )
            break
print(f"SUMMARY entries_with_data={n} bad={bad}")
sys.exit(1 if bad > 0 else 0)
