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
#   <cond>+hbL  (E1 C7, HB) the host-memory co-runner: e1/hb_stream.sh at level L (0-3, or g / g2: the integrated-GPU streaming copy alone / beside STREAM level 2) is started just before the
#         test.exe command (after make's no-build check, so never during a build), given HB_WARM_S (default 3 s) to
#         reach streaming, and stopped (SIGTERM, then waited) right after test.exe exits. Its per-run bandwidth goes
#         to <log>.hb. If it is not running when test.exe would start (it refused: a build runs), test.exe is not
#         run, the log says why, and the command returns rc 5 (the campaign then STOPs: no completed check).
#         Level 0 is bracketed the same way (hb_stream.sh logs "no co-runner" and sleeps).
#   <cond>+pinN  as pinN, as a modifier (e.g. COND=gap60+hb2+pin0,16).
# Modifiers combine with '+' after the first condition: tick, hbL, pinN.
# Every invocation also writes <log>.cpuidle: per-CPU, per-idle-state usage and residency deltas over the command.
# The device command itself (make all with no build step, then test.exe in the build dir) is campaign.run_arm's,
# never piped, never interrupted. usage: lv_campaign.py <arms> <reps> <seed> <tag> [--tally] [--validate]
import os, resource, signal, subprocess, sys, time

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import campaign

NCPU = os.cpu_count()
HB = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "e1", "hb_stream.sh"
)
HB_MAX_S = 900  # hb_stream.sh's own hard bound, far past one invocation; the stop after test.exe ends it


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


def start_hb(level, hblog):
    """hb_stream.sh at a level, in the background, given HB_WARM_S to start streaming."""
    # its own process group, so the stop reaches level 0's sleep and level 1-3's STREAM child too
    p = subprocess.Popen(
        ["bash", HB, level, str(HB_MAX_S), hblog],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    time.sleep(float(os.environ.get("HB_WARM_S", "3")))
    return p


def stop_hb(p):
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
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
    hb = pin = None
    for m in parts[1:]:
        if m.startswith("hb"):
            if m[2:] not in ("0", "1", "2", "3", "g", "g2"):
                raise ValueError(f"COND modifier {m}: hb level must be 0-3, g or g2")
            hb = m[2:]
        elif m.startswith("pin"):
            pin = m[3:]
        elif m != "tick":
            raise ValueError(f"unknown COND modifier {m}")
    if cond.startswith("pin"):
        pin = cond[3:]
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
            if pin is not None:
                cmd = f"taskset -c {pin} {cmd}"
            hbp = None
            if hb is not None:
                hbp = start_hb(hb, log + ".hb")
                if hbp.poll() is not None:
                    with open(log, "w") as o:
                        o.write(
                            f"HB co-runner level {hb} not running (rc={hbp.returncode}; see {log}.hb): "
                            "test.exe not run\n"
                        )
                    return subprocess.CompletedProcess(cmd, 5)
            snap["a"] = idle_snap()
            snap["ka"] = kw_snap()
            snap["ra"] = resource.getrusage(resource.RUSAGE_CHILDREN)
            try:
                r = runner(cmd, **kw)
            finally:
                if hbp is not None:
                    stop_hb(hbp)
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


def read_arms(path):
    """(rung, label@builddir, flags) per arm line; blank lines and '#' comment lines (a map's header) skipped."""
    return [
        tuple(l.split(None, 2))
        for l in open(path).read().splitlines()
        if l.strip() and not l.lstrip().startswith("#")
    ]


if __name__ == "__main__":
    flags = [x for x in sys.argv[1:] if x in ("--tally", "--validate")]
    pos = [x for x in sys.argv[1:] if x not in flags]
    arms_path, reps, seed, tag = pos[0], int(pos[1]), int(pos[2]), pos[3]
    arms = read_arms(arms_path)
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
