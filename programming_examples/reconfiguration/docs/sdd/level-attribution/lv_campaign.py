#!/usr/bin/env python3
# Latency-level attribution campaign. Each arm line's first flag may be COND=<cond>; the driver strips it before
# calling the unchanged campaign.run_arm, and brackets the device command with the condition's host-side setup:
#   base  nothing
#   spin  one SCHED_IDLE busy loop pinned to every CPU, so no CPU enters an idle state (no C-state exit on the
#         completion wake-up); SCHED_IDLE threads are preempted at once by any normal thread. (lv1: too invasive --
#         SMT contention and tick-quantized wake-ups; kept for the record.)
#   spinN[,M]  SCHED_IDLE busy loops on only the listed CPUs (e.g. the mailbox IRQ CPU 29 and its SMT sibling 13).
#   memdram / memcache  a streaming dd writer on CPU 15 with a 256 MB (DRAM) or 4 MB (cache-resident) buffer.
#   gapG  HARNESS_PREGAP_US=G: the host busy-waits G us before each timed start() (longer device idle gap).
#   tick / <cond>+tick  a ticker (tmp/ticker.c: 25 us sleeps, 1 ns slack) on every CPU: no C2/C3 entries.
#   pinN  the test.exe command runs under `taskset -c N` (the host thread pinned; kernel workers unaffected).
# Every invocation also writes <log>.cpuidle: per-CPU, per-idle-state usage and residency deltas over the command.
# The device command itself (make all with no build step, then test.exe in the build dir) is campaign.run_arm's,
# never piped, never interrupted. usage: lv_campaign.py <arms> <reps> <seed> <tag> [--tally] [--validate]
import os, resource, subprocess, sys, time

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import campaign

NCPU = os.cpu_count()


def start_spin(cpus=None):
    cpus = range(NCPU) if cpus is None else cpus
    ps = [
        subprocess.Popen(
            [
                "taskset",
                "-c",
                str(c),
                "chrt",
                "--idle",
                "0",
                "bash",
                "-c",
                "while :; do :; done",
            ]
        )
        for c in cpus
    ]
    time.sleep(0.5)
    return ps


def stop(ps):
    for p in ps:
        p.kill()
    for p in ps:
        p.wait()


IDLE = "/sys/devices/system/cpu/cpu{c}/cpuidle/state{s}/{f}"
NSTATE = len(
    [
        d
        for d in os.listdir("/sys/devices/system/cpu/cpu0/cpuidle")
        if d.startswith("state")
    ]
)


def idle_snap():
    return {
        (c, s, f): int(open(IDLE.format(c=c, s=s, f=f)).read())
        for c in range(NCPU)
        for s in range(NSTATE)
        for f in ("usage", "time")
    }


def kw_snap():
    # unbound kworkers: (runtime ns, wake count) summed over those whose comm names an xdna workqueue, and over all
    tot = {"xdna": [0, 0], "all": [0, 0]}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            comm = open(f"/proc/{pid}/comm").read().strip()
            if not comm.startswith("kworker/u"):
                continue
            rt, _, pc = open(f"/proc/{pid}/schedstat").read().split()
        except OSError:
            continue
        for k in (["all", "xdna"] if "xdna" in comm else ["all"]):
            tot[k][0] += int(rt)
            tot[k][1] += int(pc)
    return tot


def run_arm(rung, name, flags, log, smp, runner=subprocess.run):
    f = flags.split()
    cond = "base"
    if f and f[0].startswith("COND="):
        cond = f.pop(0)[5:]
    parts = cond.split("+")
    cond = parts[0]
    tick = "tick" in parts[1:] or cond == "tick"
    if cond == "tick":
        cond = "base"
    if cond == "spin":
        ps = start_spin()
    elif cond in ("memdram", "memcache"):
        # a streaming writer on CPU 15: 256 MB buffer (> 64 MB L3: continuous DRAM traffic) or 4 MB (cache-resident:
        # the same CPU activity, no DRAM traffic)
        bs = "256M" if cond == "memdram" else "4M"
        ps = [
            subprocess.Popen(
                [
                    "taskset",
                    "-c",
                    "15",
                    "chrt",
                    "--idle",
                    "0",
                    "dd",
                    "if=/dev/zero",
                    "of=/dev/null",
                    f"bs={bs}",
                    "count=100000000",
                ],
                stderr=subprocess.DEVNULL,
            )
        ]
        time.sleep(0.5)
    elif cond.startswith("spin"):  # spinN[,M...]: only those CPUs kept out of idle
        ps = start_spin([int(c) for c in cond[4:].split(",")])
    else:
        ps = []
    if (
        tick
    ):  # ticker on every CPU: ~25 us sleeps keep the menu governor out of C2/C3 (no CPU contention)
        ps += [
            subprocess.Popen(
                [
                    "taskset",
                    "-c",
                    str(c),
                    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/ticker",
                ]
            )
            for c in range(NCPU)
        ]
        time.sleep(0.5)
    snap = {}

    def run(cmd, **kw):
        if "./test.exe" in cmd and cond.startswith("gap"):
            kw["env"] = dict(os.environ, HARNESS_PREGAP_US=cond[3:])
        if "./test.exe" in cmd:
            if cond.startswith("pin"):
                cmd = f"taskset -c {cond[3:]} {cmd}"
            snap["a"] = idle_snap()
            snap["ka"] = kw_snap()
            snap["ra"] = resource.getrusage(resource.RUSAGE_CHILDREN)
            r = runner(cmd, **kw)
            snap["b"] = idle_snap()
            snap["kb"] = kw_snap()
            snap["rb"] = resource.getrusage(resource.RUSAGE_CHILDREN)
            return r
        return runner(cmd, **kw)

    try:
        return campaign.run_arm(rung, name, " ".join(f), log, smp, run)
    finally:
        stop(ps)
        if "b" in snap:
            with open(log + ".hostcpu", "w") as o:
                ra, rb = snap["ra"], snap["rb"]
                o.write(
                    f"child_user_s {rb.ru_utime - ra.ru_utime:.6f}\nchild_sys_s {rb.ru_stime - ra.ru_stime:.6f}\n"
                )
                for k in ("xdna", "all"):
                    o.write(
                        f"kworker_{k}_runtime_ns {snap['kb'][k][0] - snap['ka'][k][0]}\n"
                        f"kworker_{k}_wakeups {snap['kb'][k][1] - snap['ka'][k][1]}\n"
                    )
            with open(log + ".cpuidle", "w") as o:
                o.write("cpu state usage_delta time_delta_us\n")
                for c in range(NCPU):
                    for s in range(NSTATE):
                        o.write(
                            f"{c} {s} {snap['b'][(c, s, 'usage')] - snap['a'][(c, s, 'usage')]} "
                            f"{snap['b'][(c, s, 'time')] - snap['a'][(c, s, 'time')]}\n"
                        )


if __name__ == "__main__":
    flags = [x for x in sys.argv[1:] if x in ("--tally", "--validate")]
    pos = [x for x in sys.argv[1:] if x not in flags]
    arms_path, reps, seed, tag = pos[0], int(pos[1]), int(pos[2]), pos[3]
    arms = [
        tuple(l.split(None, 2))
        for l in open(arms_path).read().splitlines()
        if l.strip()
    ]
    ok = campaign.run_campaign(
        arms,
        reps,
        seed,
        tag,
        run_arm=run_arm,
        samples=True,
        tally="--tally" in flags,
        validate=campaign.validate if "--validate" in flags else None,
    )
    raise SystemExit(0 if ok else 1)
