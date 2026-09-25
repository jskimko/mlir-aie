<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Cost model sub-project A, phase A0 (scout and gate): implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** everything the spec's A0 needs, ending in the pre-registered gate's outcome on decode:
- a frozen, controlled latency instrument;
- a per-arm floor entry;
- decode's own designs folded with ctrlpkt, with a per-design fold result;
- a union-overlay feasibility map;
- the gate's measured interval and outcome.

**Scope:** A0 only. A1 (the model) runs only if the gate says so, and its campaign sizes come from A0's
measurements, so A1 gets its own plan after this one's gate.

**Architecture:**
- **Host engine.** The shared C++ engine (`common/harness.h`) gains per-dispatch sample persistence, at ns
  resolution. Two committed Python tools in rung 19 `tools/` do the rest offline:
  - `campaign.py` runs interleaved, blocked, randomized device campaigns and persists raw output;
  - `lat_stats.py` does the per-invocation statistics.
- **Floor entry.** A new aiecc option clones each reconfiguring entry without its `load_pdi`, giving a data-path-only
  entry in the same ELF.
- **Decode's designs.** They are generated offline from amd-iron's operators by a script in amd-npu, folded by
  aiecc's multi-input ctrlpkt fold, and run by a new rung 20 host. The host checks every output against the same
  design delivered by blockwrites.
- **Gate.** The gate's rules are code, `tools/gate.py`, committed and tested on synthetic inputs before any gate
  data exists. The commit is the pre-registration.

**Tech Stack:** C++17 (harness, rung hosts, one MLIR pass), lit/FileCheck, Python 3 (tools, generators; amd-iron
operators, torch CPU for their imports), GNU make, XRT, `xrt-smi`.

**Spec:** `programming_examples/reconfiguration/docs/ctrl-mcast-cost-model-spec.md` (A0 = its section "A0: scout",
the gate, "Exit criteria and budget" and "Constraints"; its appendix "carried to the plan" is settled in the tasks
below). Parent constraints: `xcol-multicast-spec.md` §5 and §6.

## Global Constraints

- **Default power mode only.** Never propose, request or run `xrt-smi configure --pmode`.
- **`xrt-smi validate`** runs to a file before and after every device batch, and must give 3 PASSED. Never pipe
  `xrt-smi` or `test.exe` into `head`, `grep -m`, `sed`, `awk` or `timeout`; redirect to a file and filter the file.
- **A device run** is a `make ... all` that prints no `==>` line, followed by the `test.exe` command that
  `make -n ... run` prints, started directly. Never `make run`.
- **Shim-parallel** arms run only where `wormhole.py` is SAFE.
- **Failures.** A failed arm gets one re-run: a pass then is INTERMITTENT, a second failure stops the batch. There is
  no reset; a wedge means a reboot.
- **Done means a device PASS** on every changed arm (parent §5).
- **Raw logs** are persisted and parsed offline. No builds run during a device campaign.
- **Builds stay inside the workspace** `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0`. Scratch goes in its `tmp/`;
  source `tmp/env.sh` in every shell.
- **Toolchain:** `ninja -C build install > $TMPDIR/a0_ninja_<task>.log 2>&1`. Builds must postdate
  `install/bin/aie-opt` and `install/bin/aiecc`.
- **Lit suite:** `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
  build/test/dialect/AIEX build/test/aiecc`. Baseline: 390 = 379 PASS + 1 XFAIL + 10 UNSUPPORTED.
- **Tools suite:** `cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=..
  XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`. Baseline: 45 OK.
- **Before every commit:** `pre-commit run --hook-stage pre-push --files <changed files>`. Commit messages are a
  subject line only, with no AI trailer.
- **Identity is a measurement.** An option that is off must leave every existing build byte-identical
  (`tools/artifact_diff.py`). A change that is on is measured, gated and device-run.
- **The gate's rules are fixed before its data exists.** `tools/gate.py` (Task 9) is committed before Task 10
  collects any gate measurement. Changing it afterwards is a ruling the user must approve.

## Review Focus

1. **A dispatch that did not run, or ran on stale state, must never produce a latency.** Every timed dispatch in the
   decode host is correctness-gated against a sentinel-poisoned output (R84, R22). Pinned in Task 8.
2. **The floor entry must carry no control.** If it did, it would silently measure delivery. Task 5's lit test
   checks that the clone has no `load_pdi` and gets no `ctrlpkt_bd_chain`, and its device step checks the data entry
   is faster than its own full entry.
3. **Every gate outcome must be reachable, and the rules frozen.** An outcome the calculator can't reach, or rules
   edited after the data is in, would let the result be chosen afterwards. Task 9 tests one synthetic case per
   outcome.
4. **Per-invocation offsets.** A campaign that runs one arm's invocations back to back reads drift as effect.
   `campaign.py` blocks and shuffles per repetition (Task 3 test).
5. **Decode's designs are built at build-2048 shapes.** A 512 build is the wrong operating point. Task 6 asserts
   the shapes in the manifest (for example the scores GEMV's M = 2048).

---

### Task 0: baselines and workspace dependencies

**Files:** none in any repo.

- [ ] **Step 1: amd-iron clone and its environment.** The decode designs import amd-iron (amd-npu resolves it at
  `<workspace>/amd-iron`: `demo_fullforward_folded2.py:28` uses `parents[3]/"amd-iron"`). They also import torch,
  which the workspace ironenv lacks.
  - Clone amd-iron from its local bare onto a workspace branch.
  - Make a separate venv. The workspace mlir-aie python comes from `utils/env_setup.sh` (install/python), so it is
    not installed in the venv.

```bash
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0
git clone -q -o bare ~/git/amd-iron.git amd-iron
git -C amd-iron checkout -q -b ctrl-pkt-reconf-bcast-0 bare/temporal-fold-0   # holds 605a4a8, the commit amd-npu ran against
git -C amd-iron log --oneline -1
python3 -m venv decodeenv
decodeenv/bin/pip install -q numpy ml_dtypes torch==2.13.0 --index-url https://download.pytorch.org/whl/cpu \
  > tmp/a0_t0_pip.log 2>&1; echo pip rc=$?
decodeenv/bin/pip install -q --no-deps -e amd-iron >> tmp/a0_t0_pip.log 2>&1; echo iron rc=$?
cat > tmp/decode_env.sh <<'EOF'
# decode designs: workspace mlir-aie (env_setup) + amd-iron + torch CPU, never the ironenv
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/decodeenv/bin/activate
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie && source utils/env_setup.sh install >/dev/null 2>&1; cd - >/dev/null
export TMPDIR=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
export PYTHONPATH=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron:$PYTHONPATH
EOF
source tmp/decode_env.sh; python3 -c "import torch, iron.operators.gemv.op as g; print('ok', torch.__version__)"
```

  Expected:
  - `pip rc=0`, `iron rc=0`, and `ok 2.13.0+cpu`.
  - `git -C amd-iron merge-base --is-ancestor 605a4a8 HEAD` succeeds. Ledger the commit used.
  - If the torch wheel pin is unavailable, install the nearest `+cpu` 2.x and ledger it.

- [ ] **Step 2: toolchain and suite baselines.**

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
cp install/bin/aie-opt $TMPDIR/aie-opt.a0base; cp install/bin/aiecc $TMPDIR/aiecc.a0base
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc > $TMPDIR/a0_lit_base.log 2>&1; tail -n 4 $TMPDIR/a0_lit_base.log
(cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/a0_tools_base.log 2>&1; tail -n 3 $TMPDIR/a0_tools_base.log)
xrt-smi validate > $TMPDIR/a0_t0_validate.log 2>&1; grep -ac PASSED $TMPDIR/a0_t0_validate.log
```

  Expected:
  - lit 390 (379 PASS, 1 XFAIL, 10 UNSUPPORTED);
  - tools 45 OK;
  - validate 3.

  Ledger all three, the amd-iron commit and the torch version.

### Task 1: record corrections owed

**Files:**
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/README.md` (end of "Latency: a drain against a
  byte")
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md` (end of "Shared prefix drain")
- Vault (workspace worktree): `3-lab/ctrl-pkt/lab-ctrl-mcast-latency.md`, a dated Progress entry

- [ ] **Step 1: Re-derive the figures before writing them** (R8: a correction is a new claim). This is the decode
  both corrections rest on:

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/17-whole-array-matmul
python3 - <<'EOF'
import sys, glob, collections; sys.path.insert(0, '../19-ctrl-multicast-bench/tools'); import sbx_model
for b in ['g3_ps1', 'd_g3_ps1', 'd_g4_ps1', 'd3_g4_ps1']:
    p = glob.glob(b + '/*.prj')[0]; cp = 0
    for ep in sbx_model.epochs(p, 'sequence'):
        by = collections.Counter()
        for rec in ep: by[rec[0]] += rec[-1]
        cp += max(by.values())
    print(b, 'critical-path words', cp)
EOF
```

  Expected:
  - `g3_ps1 3648`, `d_g3_ps1 2424` (a difference of 1224);
  - `d_g4_ps1 7320`, `d3_g4_ps1 6849` (a difference of 471).

  If any figure differs, write the measured one and ledger the difference.

- [ ] **Step 2: Write the corrections**, dated and additive. Never edit the original paragraphs.
  - **Rung 17 README**, a paragraph "Correction (2026-09-24, cost-model review)", saying:
    - both "drain" contrasts also moved critical-path bytes (the figures above);
    - so "a drain costs about 4 us" and "one drain ~ 27 KB" are confounded, not measured drain costs;
    - the smoke columns of the COLS tables (warmup 1, iters 6) sit 33-48 us above campaign figures for the same ELF.
  - **Rung 19 README**, one paragraph after "Independent rest chains (2026-09-24)": the same drain statement for the
    g4 pair.
  - **Vault lab**, a Progress entry `### 2026-09-24 — correction: the drain contrasts are confounded with
    critical-path bytes`. It cites the two figures and the spec `ctrl-mcast-cost-model-spec.md`.

- [ ] **Step 3: Commit** mlir-aie (`reconfig: correct the drain contrasts -- confounded with critical-path bytes`),
  after `pre-commit run --hook-stage pre-push --files <the two READMEs>`. Commit the vault on its workspace branch;
  it is landed in Task 11.

### Task 2: per-dispatch samples at nanosecond resolution

**Files:**
- Modify: `programming_examples/reconfiguration/common/harness.h`:
  - `us_since` (:116);
  - `Config` (:196-220);
  - `parse_args` (:224-293);
  - `reconf_report` (:787-843);
  - a new `write_samples`.
- Create: `programming_examples/reconfiguration/common/test_harness_samples.cpp`
- Modify: `programming_examples/reconfiguration/common/common.mk` (a `SAMPLES` knob: `run_args` gain
  `--samples $(SAMPLES)` when it is set)

**Interfaces:**
- Produces:
  - `--samples <path>`, which writes one line per recorded sample: `pass instance stream us completed` (a header
    line first). `us` has 3 decimals (ns resolution); stand-up samples have `pass=-1`.
  - `Config::samples_path` (std::string, empty = off).
  - `inline void write_samples(const Results &, const std::string &path)`.
  - Every existing output line (the event table, summary, `METRICS`) is unchanged; `us0` rounding is unchanged.

- [ ] **Step 1: Write the failing test.** It builds a synthetic `Results`, writes it, and checks the file. It uses
  no device, so it compiles against the XRT headers only.

```cpp
//===- test_harness_samples.cpp -------------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
// write_samples: one line per recorded sample, ns resolution, stand-up first.
#include "harness.h"
#include <cassert>
#include <fstream>

int main() {
  Results r;
  r.iters = 2;
  r.samples.push_back({"init", 0, -1, 43409.25, true});
  r.samples.push_back({"run", 1, 0, 90.125, true});
  r.samples.push_back({"run", 1, 1, 88.5, false});
  write_samples(r, "samples_test.txt");
  std::ifstream f("samples_test.txt");
  std::string l;
  std::getline(f, l);
  assert(l == "pass instance stream us completed");
  std::getline(f, l);
  assert(l == "-1 0 init 43409.250 1");
  std::getline(f, l);
  assert(l == "0 1 run 90.125 1");
  std::getline(f, l);
  assert(l == "1 1 run 88.500 0");
  assert(!std::getline(f, l));
  // parse_args carries the path
  const char *argv[] = {"t", "--samples", "x.txt"};
  Config c = parse_args(3, const_cast<char **>(argv));
  assert(c.samples_path == "x.txt");
  // us_since keeps sub-microsecond resolution: 1500 ns ago reads >= 1.5 us
  // (the truncating version read 1)
  auto t = std::chrono::high_resolution_clock::now() -
           std::chrono::nanoseconds(1500);
  double us = us_since(t);
  assert(us >= 1.5 && us < 1000.0);
  std::puts("test_harness_samples: OK");
  return 0;
}
```

- [ ] **Step 2: Run it and watch it fail.**

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/common
g++ -std=c++17 -I/opt/xilinx/xrt/include test_harness_samples.cpp -o $TMPDIR/test_harness_samples -L/opt/xilinx/xrt/lib -lxrt_coreutil > $TMPDIR/a0_t2_red.log 2>&1; echo rc=$?; grep -m3 error $TMPDIR/a0_t2_red.log
```

  Expected: rc≠0 with `write_samples` undeclared and no member `samples_path`. If the XRT include or lib path
  differs, take it from rung 17's Makefile host rule and use the same flags here and in Step 4.

- [ ] **Step 3: Implement.**
  - Replace `us_since` so it keeps nanoseconds:
    ```cpp
    // microseconds elapsed since t, at the clock's (ns) resolution
    inline double us_since(std::chrono::high_resolution_clock::time_point t) {
      return std::chrono::duration<double, std::micro>(
                 std::chrono::high_resolution_clock::now() - t)
          .count();
    }
    ```
  - In `Config` add `std::string samples_path; // --samples: per-dispatch sample file (empty = off)`.
  - In `parse_args`, before the unknown-option branch:
    ```cpp
    else if (arg == "--samples") {
      if (a + 1 >= argc) {
        std::cerr << "error: missing value for " << arg << "\n";
        std::exit(2);
      }
      c.samples_path = argv[++a]; // per-dispatch sample file
    }
    ```
  - After `struct Results`:
    ```cpp
    // Every recorded sample, one line each, in recording order: the raw data a
    // campaign parses offline (per-invocation statistics need the dispatches,
    // not only the median).
    inline void write_samples(const Results &r, const std::string &path) {
      std::ofstream f(path);
      f << "pass instance stream us completed\n" << std::fixed
        << std::setprecision(3);
      for (const auto &s : r.samples)
        f << s.pass << " " << s.instance << " " << s.stream << " " << s.us << " "
          << (s.completed ? 1 : 0) << "\n";
    }
    ```
    Add `#include <fstream>` if the header lacks it.
  - In `reconf_report`, right after the `res.errored` early return:
    `if (!cfg.samples_path.empty()) write_samples(res, cfg.samples_path);`
  - In `common.mk`, append to the shared run arguments where `--timeout` is added:
    `$(if $(SAMPLES),--samples $(SAMPLES))`, with `SAMPLES ?=`. The variable must stay empty by default so that every
    existing `make -n run` command is unchanged.

- [ ] **Step 4: Run the test (GREEN) and check that the default command lines are unchanged.**

```bash
g++ -std=c++17 -I/opt/xilinx/xrt/include test_harness_samples.cpp -o $TMPDIR/test_harness_samples -L/opt/xilinx/xrt/lib -lxrt_coreutil && (cd $TMPDIR && ./test_harness_samples)
cd ../17-whole-array-matmul && make -n BUILDDIR=d3_g4_ps1 COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-3 PARALLEL_SHIMS=1 run 2>/dev/null | grep test.exe
make -n BUILDDIR=d3_g4_ps1 COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-3 PARALLEL_SHIMS=1 SAMPLES=/x/s.txt run 2>/dev/null | grep test.exe
```

  Expected:
  - `test_harness_samples: OK`;
  - the first `test.exe` line has no `--samples`;
  - the second ends in `--samples /x/s.txt`.

- [ ] **Step 5: Rebuild one rung 17 host and check its output format is unchanged, offline.** Run
  `make BUILDDIR=d3_g4_ps1 ... all` and check the host rebuilt. The device check of the new flag is in Task 4.

- [ ] **Step 6: Commit.**
  `reconfig: harness -- per-dispatch samples at ns resolution (--samples)`

### Task 3: campaign runner and latency statistics

**Files:**
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/lat_stats.py`
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/campaign.py`
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (new class `Latency`)

**Interfaces:**
- Consumes: Task 2's samples file format.
- Produces:
  - `lat_stats.read_samples(path) -> list[float]`: the timed `run` stream's completed samples.
  - `lat_stats.invocation_stats(xs) -> dict`: keys `min q10 q25 median mean trimmed`, where trimmed is the 10%
    trimmed mean.
  - `lat_stats.between_sd(values) -> float`.
  - `lat_stats.boot_ci(xs, stat=median, n=20000, seed=0) -> (lo, hi)`.
  - `lat_stats.paired(a: dict[rep, float], b) -> dict(n, median_diff, lo, hi, pos, neg)`.
  - `lat_stats.power_n(sd, effect, z=2.8) -> int` = ceil(2 (z sd / effect)²).
  - `lat_stats.pick_statistic(per_invocation: list[dict]) -> str`: the key among `min q10 q25 median` with the
    lowest between-invocation sd.
  - `campaign.py <arms.txt> --reps K --seed S --tag T [--samples]`:
    - arms lines are `<rung 17|19|20> <build name> <make flags...>`;
    - each repetition shuffles the arm order with `random.Random(S*1000+k)`;
    - each arm runs through `make all` (it must print no `==>`), then the `make -n run` test.exe command, started
      directly;
    - raw logs go to `$TMPDIR/cp_<T>_<arm>_rep<k>_r<try>.log`, and samples (when `--samples`) to `.samples`;
    - the retry and stop rule is one re-run, then STOP;
    - `$TMPDIR/cp_<T>.txt` gets lines `rep=<k> <arm> try=<t> rc=<rc> timeouts=<n> result=<PASS|FAIL>` and finally
      `CAMPAIGN DONE`.
  - `campaign.run_arm(rung, name, flags, logpath, samplespath, runner=subprocess.run) -> (rc, timeouts, result)`.
    The runner can be injected for tests.

- [ ] **Step 1: Write the failing tests** (class `Latency` in `test_tools.py`):

```python
class Latency(unittest.TestCase):
    def test_invocation_stats_and_pick(self):
        import lat_stats
        a = lat_stats.invocation_stats([10.0, 11.0, 12.0, 13.0, 100.0])
        self.assertEqual(a["min"], 10.0)
        self.assertEqual(a["median"], 12.0)
        # min varies little across invocations, median a lot: pick min
        inv = [lat_stats.invocation_stats([10 + e, 20 + 5 * i, 30 + 9 * i])
               for i, e in enumerate([0.1, -0.1, 0.0, 0.2])]
        self.assertEqual(lat_stats.pick_statistic(inv), "min")

    def test_power_n(self):
        import lat_stats
        self.assertEqual(lat_stats.power_n(4.8, 1.0), 362)

    def test_paired_counts_signs(self):
        import lat_stats
        p = lat_stats.paired({1: 10, 2: 12, 3: 9}, {1: 8, 2: 12, 3: 10})
        self.assertEqual((p["n"], p["pos"], p["neg"]), (3, 1, 1))

    def test_read_samples_takes_timed_completed_run_only(self):
        import lat_stats
        with tempfile.NamedTemporaryFile("w", suffix=".samples", delete=False,
                                         dir=os.environ.get("TMPDIR")) as f:
            f.write("pass instance stream us completed\n-1 0 init 5.0 1\n"
                    "0 1 run 90.5 1\n1 1 run 91.5 0\n2 1 run 92.0 1\n")
        self.assertEqual(lat_stats.read_samples(f.name), [90.5, 92.0])

    def test_campaign_blocks_and_shuffles_per_rep(self):
        import campaign
        order = []
        def fake(rung, name, flags, log, smp, runner=None):
            order.append(name); return (0, 0, "PASS")
        arms = [("17", "a", ""), ("17", "b", ""), ("17", "c", "")]
        campaign.run_campaign(arms, reps=4, seed=7, tag="t", run_arm=fake,
                              out=os.devnull)
        reps = [order[i:i + 3] for i in range(0, 12, 3)]
        self.assertTrue(all(sorted(r) == ["a", "b", "c"] for r in reps))
        self.assertGreater(len({tuple(r) for r in reps}), 1)

    def test_campaign_stops_after_second_failure(self):
        import campaign
        calls = []
        def fake(rung, name, flags, log, smp, runner=None):
            calls.append(name); return (1, 1, "FAIL")
        ok = campaign.run_campaign([("17", "a", "")], reps=3, seed=1, tag="t",
                                   run_arm=fake, out=os.devnull)
        self.assertFalse(ok)
        self.assertEqual(calls, ["a", "a"])
```

- [ ] **Step 2: Run them and watch them fail.**
  `python3 -m unittest test_tools.Latency -v` gives an ImportError for `lat_stats` and `campaign`.

- [ ] **Step 3: Implement.** `lat_stats.py` (license header as in the other tools):

```python
"""Per-invocation latency statistics for control-multicast campaigns: read the
harness's per-dispatch samples (--samples), reduce each invocation to its
candidate statistics, and compare arms across invocations."""
import math
import random
import statistics as st

STATS = ("min", "q10", "q25", "median")


def read_samples(path):
    out = []
    for line in open(path).read().splitlines()[1:]:
        p, _, stream, us, ok = line.split()
        if int(p) >= 0 and stream == "run" and ok == "1":
            out.append(float(us))
    return out


def _q(xs, q):
    s = sorted(xs)
    return s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))]


def invocation_stats(xs):
    s = sorted(xs)
    k = int(0.1 * len(s))
    core = s[k:len(s) - k] or s
    return {"min": s[0], "q10": _q(s, 0.10), "q25": _q(s, 0.25),
            "median": st.median(s), "mean": st.mean(s), "trimmed": st.mean(core)}


def between_sd(values):
    return st.stdev(values) if len(values) > 1 else float("nan")


def pick_statistic(per_invocation):
    return min(STATS, key=lambda k: between_sd([d[k] for d in per_invocation]))


def boot_ci(xs, stat=st.median, n=20000, seed=0):
    r = random.Random(seed)
    b = sorted(stat(r.choices(xs, k=len(xs))) for _ in range(n))
    return b[int(0.025 * n)], b[int(0.975 * n)]


def paired(a, b):
    reps = sorted(set(a) & set(b))
    d = [a[k] - b[k] for k in reps]
    lo, hi = boot_ci(d) if len(d) > 1 else (float("nan"),) * 2
    return {"n": len(d), "median_diff": st.median(d) if d else float("nan"),
            "lo": lo, "hi": hi, "pos": sum(x > 0 for x in d),
            "neg": sum(x < 0 for x in d)}


def power_n(sd, effect, z=2.8):
    return math.ceil(2 * (z * sd / effect) ** 2)
```

  `campaign.py`:

```python
"""Interleaved device campaign: every repetition runs each arm once, in a seeded
shuffled order; raw logs (and per-dispatch samples) are persisted for offline
parsing. A failed arm gets one re-run; a second failure stops the campaign."""
import argparse
import os
import random
import re
import subprocess

ROOT = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0"
RUNG = {"17": "17-whole-array-matmul", "19": "19-ctrl-multicast-bench",
        "20": "20-decode-union"}


def run_arm(rung, name, flags, log, smp, runner=subprocess.run):
    d = f"{ROOT}/mlir-aie/programming_examples/reconfiguration/{RUNG[rung]}"
    extra = f" SAMPLES={smp}" if smp else ""
    pre = runner(f"make BUILDDIR={name} {flags} all", shell=True, cwd=d,
                 capture_output=True, text=True)
    if pre.returncode or "==>" in pre.stdout + pre.stderr:
        return (3, -1, "NOTRUN")
    dry = runner(f"make -n BUILDDIR={name} {flags}{extra} run", shell=True,
                 cwd=d, capture_output=True, text=True).stdout
    cmd = next(l for l in dry.splitlines() if "./test.exe" in l
               and not l.startswith("echo"))
    cmd = re.sub(r"^cd [^ ]* && ", "", cmd)
    with open(log, "w") as f:
        rc = runner(cmd, shell=True, cwd=f"{d}/{name}", stdout=f,
                    stderr=subprocess.STDOUT).returncode
    t = open(log, errors="replace").read()
    to = re.search(r"(\d+) timeouts", t)
    res = re.search(r"result=([A-Z]+)", t)
    return (rc, int(to.group(1)) if to else -1, res.group(1) if res else "NONE")


def run_campaign(arms, reps, seed, tag, run_arm=run_arm, out=None,
                 samples=False):
    tmp = os.environ.get("TMPDIR", f"{ROOT}/tmp")
    out = out or f"{tmp}/cp_{tag}.txt"
    with open(out, "w") as o:
        for k in range(1, reps + 1):
            order = list(arms)
            random.Random(seed * 1000 + k).shuffle(order)
            for rung, name, flags in order:
                for t in (1, 2):
                    base = f"{tmp}/cp_{tag}_{name}_rep{k}_r{t}"
                    rc, to, res = run_arm(rung, name, flags, base + ".log",
                                          base + ".samples" if samples else "")
                    o.write(f"rep={k} {name} try={t} rc={rc} timeouts={to} "
                            f"result={res}\n")
                    o.flush()
                    if rc == 0 and to == 0 and res == "PASS":
                        if t == 2:
                            o.write(f"rep={k} {name} INTERMITTENT\n")
                        break
                    if t == 2:
                        o.write(f"STOP at rep={k} {name}\n")
                        return False
        o.write("CAMPAIGN DONE\n")
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("arms"); ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--seed", type=int, default=24); ap.add_argument("--tag")
    ap.add_argument("--samples", action="store_true")
    a = ap.parse_args()
    arms = [tuple(l.split(None, 2)) + (("",) if len(l.split(None, 2)) == 2
            else ()) for l in open(a.arms).read().splitlines() if l.strip()]
    raise SystemExit(0 if run_campaign(arms, a.reps, a.seed, a.tag,
                                       samples=a.samples) else 1)
```

- [ ] **Step 4: Run the class, then the whole suite.** `python3 -m unittest test_tools.Latency -v` gives 6 OK; the
  whole suite gives 51 OK.
- [ ] **Step 5: Commit.**
  `reconfig: rung 19 tools -- interleaved campaign runner and per-invocation latency statistics`

### Task 4: A/A grid; freeze the protocol

**Files:**
- Create: `$TMPDIR/a0_aa_arms_W<w>.txt` (scratch)
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/README.md` (a section "Frozen latency protocol
  (A0)", written in Task 11)

**Interfaces:**
- Consumes: Tasks 2 and 3.
- Produces: `$TMPDIR/a0_protocol.json`, with keys:
  - `W`, `I`;
  - `statistic_ps1` (and `statistic_ps0`, set in Task 10 on a serial A/A);
  - `sd_ps1`, `sd_median_ps1`;
  - `n_A1` (the power n at the chosen statistic's sd for a 1 us term).
  The file is copied into the README in Task 11.

- [ ] **Step 1: Build the A/A arms.** Take one shim-parallel matmul arm (`d_g0_r17_c8_column_ps1`, COLS=8 column
  ps1) under two names (builds are deterministic, so the md5s are identical). For W in 1, 5 and 20 (I=30), write
  one arms file. Each file has the two names with `WARMUP=<W> ITERS=30`.

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/17-whole-array-matmul
for n in aa_x aa_y; do make BUILDDIR=$n COLS=8 CTRL_MCAST=column PARALLEL_SHIMS=1 all > $TMPDIR/a0_t4_b_$n.log 2>&1; done
md5sum aa_x/*.elf aa_y/*.elf
for w in 1 5 20; do printf "17 aa_x COLS=8 CTRL_MCAST=column PARALLEL_SHIMS=1 WARMUP=$w ITERS=30\n17 aa_y COLS=8 CTRL_MCAST=column PARALLEL_SHIMS=1 WARMUP=$w ITERS=30\n" > $TMPDIR/a0_aa_arms_W$w.txt; done
```

  Expected: two identical md5s.

- [ ] **Step 2: Device run.** `xrt-smi validate` to a file first (3 PASSED). Then, for each W, run 20 repetitions:

```bash
cd ../19-ctrl-multicast-bench/tools
for w in 1 5 20; do python3 campaign.py $TMPDIR/a0_aa_arms_W$w.txt --reps 20 --seed 41 --tag aaW$w --samples; tail -n 1 $TMPDIR/cp_aaW$w.txt; done
xrt-smi validate > $TMPDIR/a0_t4_validate_post.log 2>&1; grep -ac PASSED $TMPDIR/a0_t4_validate_post.log
```

  Expected: `CAMPAIGN DONE` three times, with every line `rc=0 timeouts=0 result=PASS`; validate 3.

- [ ] **Step 3: Offline analysis.**
  - Plot or print the per-dispatch index curve: the median over invocations of sample k, for k = 1..30, per W.
  - Choose W as the smallest value whose curve is flat, meaning the first 5 samples lie within 1 us of the last 10.
  - With W fixed, compute per invocation the `invocation_stats`.
  - Take `pick_statistic` over the pooled aa_x and aa_y invocations. The A/A difference (aa_x - aa_y, paired) must
    have an interval that contains 0.
  - Write `a0_protocol.json`.

```bash
python3 - <<'EOF'
import glob, json, os, statistics as st, lat_stats as L
T = os.environ['TMPDIR']; res = {}
for w in (1, 5, 20):
    inv = {a: {int(f.split('_rep')[1].split('_')[0]): L.read_samples(f)
               for f in glob.glob(f'{T}/cp_aaW{w}_{a}_rep*_r1.samples')} for a in ('aa_x', 'aa_y')}
    curve = [st.median(s[k] for s in inv['aa_x'].values()) for k in range(30)]
    per = [L.invocation_stats(s) for a in inv for s in inv[a].values()]
    k = L.pick_statistic(per)
    d = L.paired({r: L.invocation_stats(s)[k] for r, s in inv['aa_x'].items()},
                 {r: L.invocation_stats(s)[k] for r, s in inv['aa_y'].items()})
    res[w] = dict(curve_first5=curve[:5], curve_last10=st.median(curve[20:]), statistic=k,
                  sd=L.between_sd([p[k] for p in per]), sd_median=L.between_sd([p['median'] for p in per]), aa=d)
    print(w, res[w])
json.dump(res, open(f'{T}/a0_aa_grid.json', 'w'), indent=1)
EOF
```

  Expected:
  - every A/A interval contains 0;
  - the first-5 samples at W=1 sit above the last-10 median (the transient round 2 found), and W=20 is flat.

  Write `a0_protocol.json` with the chosen W, I=30, the statistic, both sds and `n_A1 = power_n(sd, 1.0)`.

  Failure paths:
  - **An A/A interval excludes 0.** The instrument has an offset between identical arms. Stop and report it; this is
    the "instrument fixed inside A0.1's budget, or A stops" rule.
  - **No W is flat.** Ledger it, and extend to W=50 once.

- [ ] **Step 4: The positive control's first half.**
  - Build rung 19 COLS=1 FANOUT=4 CTRL_MCAST=column PARALLEL_SHIMS=1 at PAD=0 and at PAD=P. Choose P so the expected
    step is at least 10 us: rung 18 gives about 3 us per 1000 PAD at small PAD, so start at P=4000.
  - Run a calibration block of 3 x n_A1 invocations per arm; the calibrated step = the paired median difference.
  - Then run an independent recovery block at n_A1. It must recover the step within 2 SE in the pre-registered
    statistic. Record P and the step in `a0_protocol.json`.
  - If it is not recovered, A stops and reports (spec A0.1).
  - The PAD values used here stay out of every later fit.


### Task 5: floor entry (data-path-only clone)

**Files:**
- Create: `lib/Dialect/AIEX/Transforms/AIECloneDataEntries.cpp`
- Modify:
  - `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td`
  - `include/aie/Dialect/AIEX/Transforms/AIEXPasses.h`
  - `lib/Dialect/AIEX/Transforms/CMakeLists.txt`
- Modify:
  - `tools/aiecc/CommandLineOptions.h` (a `--data-only-entries` option, default false);
  - `tools/aiecc/aiecc.cpp` (run the pass on the `npu_materialized.mlir` edge when the option is set).
- Create: `test/dialect/AIEX/clone_data_entries.mlir`,
  `test/dialect/AIEX/clone_data_entries_no_marker.mlir`
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sbx_model.py` (`entries()` skips names
  ending `_data`), and `test_tools.py` (one test)
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/Makefile` (`DATA=1` adds
  `--data-only-entries`), `common/harness.h` (`Config::data_entry`, `--data-entry`), and `17-whole-array-matmul/test.cpp`

**Interfaces:**
- Produces:
  - For every runtime sequence on the `aiex.entry_device`-marked device that contains an `aiex.npu.load_pdi`: a clone
    named `<name>_data` with every `npu.load_pdi` erased, emitted as the ELF entry `main:<name>_data`. It carries no
    control packets.
  - The rung 17 host's `--data-entry 1` times `main:sequence_data`. It first dispatches `main:sequence` once, untimed,
    after init. The output oracle is the same.
  - `sbx_model.entries()` ignores `_data` entries.

- [ ] **Step 1: Write the failing lit tests.**
  - `clone_data_entries.mlir`: `RUN: aie-opt %s -aiex-clone-data-entries | FileCheck %s`. The input is a marked host
    device with one runtime sequence `@cfg` holding `aiex.npu.load_pdi {device_ref = @d}` followed by one
    `aiex.npu.write32`. Checks:
    - `CHECK: aie.runtime_sequence @cfg(`, then `CHECK: aiex.npu.load_pdi`;
    - `CHECK: aie.runtime_sequence @cfg_data(`, then `CHECK-NOT: aiex.npu.load_pdi`, then `CHECK: aiex.npu.write32`.
  - `clone_data_entries_no_marker.mlir`: the same device without the marker; `CHECK-NOT: @cfg_data`.
  - Copy the marker attribute's spelling from an existing aiecc fold intermediate: `grep -m1 entry_device
    <any rung 17 .prj>/npu_materialized.mlir`.

- [ ] **Step 2: Run them.** Both FAIL: the pass is unknown, which gives a parse error. That is the RED for a new
  pass.

- [ ] **Step 3: Implement the pass** (a ModuleOp pass). The helper that names the marker is the one
  `AIEApplyReconfigMethod.cpp:203` uses; reuse its constant.

```cpp
// For each runtime sequence of the entry device that re-arms a configuration
// (holds an npu.load_pdi), add a sibling `<name>_data` without it: the same
// data movement and compute, no configuration delivery. With ctrlpkt the clone
// gets no control packets (AIECtrlPacketToDma skips sequences without them)
// and aie-apply-reconfig-method leaves it alone (it selects only load_pdi-
// carrying entries), so the ELF gains a data-path-only entry beside each
// config entry: the per-arm floor instrument.
struct AIECloneDataEntriesPass
    : xilinx::AIEX::impl::AIECloneDataEntriesBase<AIECloneDataEntriesPass> {
  void runOnOperation() override {
    for (auto dev : getOperation().getOps<AIE::DeviceOp>()) {
      if (!dev->hasAttr(AIEX::kEntryDeviceAttr))
        continue;
      SmallVector<AIE::RuntimeSequenceOp> seqs;
      for (auto s : dev.getOps<AIE::RuntimeSequenceOp>())
        if (!s.getBody().empty() &&
            llvm::any_of(s.getBody().front(), [](Operation &op) {
              return isa<AIEX::NpuLoadPdiOp>(op);
            }))
          seqs.push_back(s);
      OpBuilder b(dev.getBody()->getTerminator());
      for (auto s : seqs) {
        auto c = cast<AIE::RuntimeSequenceOp>(b.clone(*s));
        c.setSymName((s.getSymName() + "_data").str());
        SmallVector<Operation *> dead;
        c.walk([&](AIEX::NpuLoadPdiOp op) { dead.push_back(op); });
        for (auto *op : dead)
          op->erase();
      }
    }
  }
};
```

  - The TableGen entry follows `AIEApplyReconfigMethod`'s shape (argument `aiex-clone-data-entries`, on
    `mlir::ModuleOp`, with a summary and a description). `kEntryDeviceAttr`'s namespace is taken from its
    definition; `grep -rn kEntryDeviceAttr include/` locates it.
  - aiecc: add `static cl::opt<bool> dataOnlyEntries("data-only-entries", cl::desc("add a data-path-only
    <entry>_data clone of each reconfiguring entry (floor instrument)"), cl::init(false));`.
  - At the `npu_materialized.mlir` edge (aiecc.cpp ~:1376), when it is set, map one more edge
    `npu_data_entries.mlir` running this pass, and feed that into the expand edge. When the option is unset the
    edge chain is exactly as today.

- [ ] **Step 4: Tests, suites and identity.**
  - Rebuild. Both lit tests PASS, and the lit suite gives 392 (381 PASS).
  - Rebuild 4 existing builds into new dirs: `d3_g4_ps1`, `d_g0_r17_c8_column_ps1`, `d3_g0_r19_span22_ps1`,
    `d_w2_ps0`. `artifact_diff.py` against each original says identical: the option off changes nothing.

- [ ] **Step 5: Tools skip, host and Makefile.**
  - Test: `test_data_entries_are_not_delivery_entries` builds a `Planted` copy of a fixture with an extra empty
    `full_elf_main_config_1_data.ctrlpkt.bin` file, and asserts `sbx_model.entries(p)` is unchanged. Watch it FAIL,
    then add to `entries()`: `if name.endswith("_data"): continue`. Watch it PASS.
  - Host: `Config::data_entry` (`--data-entry N`, default 0). In `17/test.cpp`:
    - when `cfg.data_entry`, the timed kernel names become `"main:sequence_data"`;
    - `measure_init` dispatches `main:sequence` once, untimed, right after `r_init` (so the configuration is loaded),
      and still returns the init time.
  - Makefile: `DATA ?= 0`. `DATA=1` adds `--data-only-entries` to `aiecc_flags` and `--data-entry 1` to `run_args`.
    The flag reaches the per-ELF flags stamp, so a DATA toggle rebuilds.

- [ ] **Step 6: Device.**
  - Build `fl_col8` = COLS=8 column ps1 with DATA=1. Check offline that `ctrl_pkt_overlay_config.json` has instance
    `sequence_data` with no `ctrl_packet_file`, and that `sbx_model.entries` lists `['sequence']`.
  - Validate, then run two arms interleaved for 10 repetitions with `campaign.py` under the frozen W/I:
    - `fl_col8` with `DATA=0 ... --data-entry 0` (the full entry);
    - `fl_col8` with `DATA=1`.
  - Validate again.
  - Expected: every run PASS (the same matmul oracle), and the data entry is faster than the full entry
    (paired interval above 0), since it carries no delivery. If it is not faster, stop and root-cause: the clone may
    still carry control.

- [ ] **Step 7: Commit.**
  `aiecc: --data-only-entries -- a data-path-only clone of each reconfiguring entry (floor instrument)`
  Commit it after the pre-push hooks (clang-format, clang-tidy).

### Task 6: decode's own designs, built at build-2048 shapes, one fold per design

**Files:**
- Create (amd-npu): `llama-fold/decode-ctrlpkt/gen_designs.py`, `llama-fold/decode-ctrlpkt/README.md`
- Create (mlir-aie): `programming_examples/reconfiguration/20-decode-union/Makefile`,
  `programming_examples/reconfiguration/20-decode-union/README.md`

**Interfaces:**
- Consumes: Task 0's `tmp/decode_env.sh`.
- Produces:
  - `gen_designs.py --prompt-len 2048 --out <dir>` writes, per distinct design class, `<cls>.mlir`: a module with one
    tile-bearing device and one runtime sequence named `<cls>`, with no `load_pdi` and no host device.
  - It also writes the kernel objects that design links, and `manifest.json`: per class, the columns, the runtime
    sequence args (name, dtype, element count, in/out), the dispatch count per token, and the build shape parameters.
  - It also writes `manifest_<cls>.txt`, one `name dtype count in|out` line per runtime-sequence arg, which the C++ host
    reads.
  - The class keys are `rmsnorm gemv_rope gemv_kv repeat gemv_scale transpose gemv_softmax gemv_attn_out residual_add
    gemv_ffn_rms gemv_ffn_swr gemv_out_head`, with counts `17 16 16 16 16 16 16 16 16 16 16 1` (sum 178).
  - `$TMPDIR/a0_fold_result.txt`: one line per class, `<cls> fold=<PASS|FAIL:<stage>>`.

- [ ] **Step 1: Write the manifest check first.** `gen_designs.py --check <dir>` asserts:
  - the 12 classes are present, with the counts above (sum 178);
  - at build 2048 the scores GEMV (`gemv_scale`) has M = 2048, `repeat` has cols = 2048*64, and `transpose` has
    M = 2048;
  - every `<cls>.mlir` has exactly one `aie.runtime_sequence @<cls>` and no `aiex.npu.load_pdi`.
  - Run it on an empty dir: it FAILs with missing classes.

- [ ] **Step 2: Implement the generator.**
  - Construct the operators as `demo_fullforward_folded2.py:99-178` does, with `prompt_len=2048` and
    `AFOLDS=scale,softmax,rope,strided,kv` semantics (only the 12 classes above are built).
  - Set the device offline first: `aie.utils.hostruntime.set_current_device(NPU2())` (`python/utils/hostruntime/
    __init__.py:22`), because `MLIROperator.name` probes the runtime otherwise.
  - For each class, `op.get_mlir_artifact().generator()` returns the design's MLIR text.
  - Generate it inside `aie.utils.compile.jit.context.compile_context(_iron_sequence_name="<cls>")`, so that
    `Program.resolve_program` (`python/iron/program.py:276-285`) names the sequence uniquely and emits no `load_pdi`
    (no `_iron_full_elf`).
  - Kernels: compile each design's kernel sources through amd-iron's own rule for that operator (its
    `get_kernel_artifacts()` / the archive rule, D/op.py:35-48), into the out dir. The `op{idx}_` symbol-prefix
    scheme is not used here, because each design is folded under its own class name.
  - The manifest records `arg` shapes from the operator's constructor parameters.
  - Run `--check`: it PASSes.

- [ ] **Step 3: Per-design fold, offline.** For each class alone, run
  `aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=off --full-elf-name=<cls>.elf
  --dump-intermediates --tmpdir=<cls>.prj --output-dir=. <cls>.mlir` in a per-class dir under rung 20's
  `build_single/`. The rung 20 Makefile target `single` does this. Record the result:

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/decode_env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union
make DECODE=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-npu gen > $TMPDIR/a0_t6_gen.log 2>&1; echo gen rc=$?
: > $TMPDIR/a0_fold_result.txt
for c in $(python3 -c "import json;print(' '.join(json.load(open('build_gen/manifest.json'))['classes']))"); do
  make CLS=$c single > $TMPDIR/a0_t6_fold_$c.log 2>&1 && r=PASS || r="FAIL:$(grep -m1 -oE 'error: .{0,80}' $TMPDIR/a0_t6_fold_$c.log)"
  echo "$c fold=$r" >> $TMPDIR/a0_fold_result.txt; done; cat $TMPDIR/a0_fold_result.txt
```

  Expected: one line per class. Every FAIL records its stage and first error. **A FAIL is a result**, recorded as a
  finding for B, not something to fix in this plan unless the fix is inside the generator (a naming or packaging
  error). Rung 13's auto-packetize precedent says the GEMVs need `--ctrlpkt-auto-packetize` (on by default). Check
  that the warnings say the data legs were packetized.

- [ ] **Step 4: Commit.**
  - amd-npu, on branch `ctrl-pkt-reconf-bcast-0`: `llama-fold: decode-ctrlpkt -- generate decode's folded-runlist
    designs as standalone modules (build 2048)`.
  - mlir-aie: `reconfig: rung 20 -- decode designs, per-design ctrlpkt fold`.
  - Both after the pre-push hooks. The rung 20 README records the fold table.

### Task 7: union-overlay feasibility

**Files:**
- Modify: `programming_examples/reconfiguration/20-decode-union/Makefile` (a `union` target: one aiecc call over
  every class whose single fold PASSed, with `MODE=off|column|span` and `PARALLEL_SHIMS=0|1`)
- Modify: `programming_examples/reconfiguration/20-decode-union/README.md`

**Interfaces:**
- Consumes: Task 6's `a0_fold_result.txt` and generated modules.
- Produces: builds `u_<mode>_ps<s>` (the own-designs-only union), each with `<prj>` and ELF entries `main:init`
  plus `main:<cls>`. Also `$TMPDIR/a0_union_gates.txt`, with lines
  `u_<mode>_ps<s> build=<rc> deliver=<rc> wormhole=<rc> reach=<rc> maxrules=<n> hot=<ports>`, and a map union
  `umap_<mode>` (the designs plus rung 17's C=8 matmul, for the map and C only).

- [ ] **Step 1: Build the own-designs-only unions first.** For MODE in off, column and span, and S in 1 and 0, build
  and gate:

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/decode_env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union
TL=../19-ctrl-multicast-bench/tools; : > $TMPDIR/a0_union_gates.txt
for m in off column span; do for s in 1 0; do n=u_${m}_ps$s
  make BUILDDIR=$n MODE=$m PARALLEL_SHIMS=$s union > $TMPDIR/a0_t7_$n.log 2>&1; b=$?
  p=$(ls -d $n/*.prj 2>/dev/null); line="$n build=$b"
  if [ $b = 0 ]; then for t in deliver wormhole reach; do python3 $TL/$t.py $p > $TMPDIR/a0_t7_${t}_$n.log 2>&1; line="$line $t=$?"; done
    python3 $TL/net_stats.py $p/input_physical.mlir 0 --all > $TMPDIR/a0_t7_ns_$n.log 2>&1; line="$line maxrules=$(grep -m1 -oE 'max rules[^0-9]*[0-9]+' $TMPDIR/a0_t7_ns_$n.log | grep -oE '[0-9]+$')"; fi
  echo "$line" >> $TMPDIR/a0_union_gates.txt; done; done; cat $TMPDIR/a0_union_gates.txt
```

  Expected: 6 lines.
  - A build failure is a result: record the failing gate and port from its log, and the design that owns the port.
  - For each union that builds: `deliver=0` and `reach=0`, and `wormhole=0` for every ps1 union that is to run on
    device.
  - `u_off_ps1` must build. It is the comparator. If it does not build, the gate outcome is "no admissible arm". Stop
    and report.

- [ ] **Step 2: The map union** (the designs plus the matmul) for MODE column and span. Record its build rc and gates
  into the same file. It decides nothing.
- [ ] **Step 3: Proxied classes.** Only if Task 6 left a class unfolded:
  - build its candidate proxies from `programming_examples` (GEMV, eltwise, rope, swiglu; same width where one
    exists) into the union;
  - compare their per-class payload (total words, per-core-identical words, BDs, chains, from `sbx_model` and the
    ctrlpkt bins) against decode's own blockwrites stream for that class (from Task 8's blockwrites builds);
  - record the band ratio.
  If no class is proxied, write `no proxied class` in the ledger and skip this step.
- [ ] **Step 4: Commit** (README table). `reconfig: rung 20 -- decode union overlays, feasibility and gates`

### Task 8: decode union host with a differential oracle

**Files:**
- Create: `programming_examples/reconfiguration/20-decode-union/test.cpp`
- Modify: `programming_examples/reconfiguration/20-decode-union/Makefile` (host build; `run_args`; the `ENTRY=<cls>`
  and `REF=1` knobs)

**Interfaces:**
- Consumes:
  - Task 7's union builds;
  - Task 6's `manifest.json`;
  - blockwrites single-design ELFs, built here by amd-iron's own path (`--expand-load-pdis`), one per class:
    `build_bw/<cls>.elf`.
- Produces:
  - `test.exe <num=1> --tag <elf> --entry <cls> [--ref 1] --warmup W --iters I --samples F`:
    - it binds the class's args from the manifest (random inputs, seed 1234, written to `inputs_<cls>.bin` on the
      first run and reused);
    - it poisons every output buffer with 0xA5 before each dispatch;
    - it times `main:<cls>` through the engine (`reconf_bench`, stream `run`);
    - it checks every output byte against `ref_<cls>.bin`.
  - `--ref 1` runs the blockwrites ELF's entry once and writes `ref_<cls>.bin` instead of checking.
  - The METRICS line is the standard one.

- [ ] **Step 1: The failing oracle test.** A host run with `--entry gemv_attn_out` and no `ref_*.bin` must fail with
  `error: no reference for gemv_attn_out` (rc 2). Build and run it: it FAILs (no host yet).

- [ ] **Step 2: Implement the host.**
  - It follows `17/test.cpp`: `reconf_bench`, and `measure_init` running `main:init` then one untimed
    `main:<cls>`.
  - The step does three things:
    - poison the outputs and sync them;
    - `b.measure("run", ...)` a `timed_dispatch` of `main:<cls>`;
    - `b.require(...)` a read-back and byte compare against the reference.
  - Buffer sizes and dtypes come from `manifest_<cls>.txt` (Task 6).
  - The reference path loads `build_bw/<cls>.elf` with entry `main:sequence` (the single-design blockwrites ELF's
    entry; confirm the name from its `ctrl_pkt_overlay_config.json` or with `readelf`).

- [ ] **Step 3: References, then correctness on device.**
  - Validate.
  - For each folded class, run `REF=1` once (blockwrites).
  - Then run `u_off_ps1`, `u_column_ps1` and `u_span_ps1` per class, with the frozen W/I and I = 30.
  - Validate again.
  - Expected: every class PASS on every admissible union, byte-identical to its blockwrites reference.
  - A class that FAILs once gets one re-run; a second FAIL removes that union mode from admissibility for the gate,
    recorded with the class.
  - A mismatch on `u_off_ps1` means the fold itself is wrong for that class. It becomes a fold FAIL, a finding for B.

- [ ] **Step 4: Planted-defect check of the oracle (R41).** Corrupt one byte of one `ref_<cls>.bin` copy and run
  once. It must report a mismatch (FAIL). Restore it.
- [ ] **Step 5: Commit.** `reconfig: rung 20 -- decode union host, differential oracle against blockwrites`

### Task 9: gate calculator, pre-registered

**Files:**
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/gate.py`
- Modify: `test_tools.py` (a new class `Gate`)

**Interfaces:**
- Consumes (JSON, built by Task 10): `classes` (per class: `count`, `proxied`, `saving` interval in us for the
  multicast arm over the comparator, `saving_bracket` for proxied classes, `partA` interval),
  `comparator` (`ps_off` | `blockwrites`), `token_median_us` (interval), `share_28ms_check` (bool | null),
  `payload_band_ok` (bool | null), `admissible` (bool), `median_control_ok` (bool), `all_classes_present` (bool),
  `threshold` 0.02.
- Produces: `gate.decide(d) -> (outcome, lo, hi)`, where outcome is one of `pays`, `pays_conditional`, `does_not_pay`,
  `straddle`, `no_admissible_arm`, `not_deliverable_for_union`, `proxies_misrepresent`, `median_instrument_failed` or
  `class_missing`, and `lo` and `hi` are the fraction bounds. There is also a CLI `gate.py <in.json>`, which prints
  one line.

- [ ] **Step 1: Write the failing tests, one per outcome.** A module-level helper `gate_base(**kw)`
  returns a passing input and applies `kw`. It has 12 primary classes: `rmsnorm` (count 17), `gemv_out_head` (count 1)
  and ten others (count 16), 178 in all. Every `saving` is [20, 22] us, every `partA` is [0, 0], the comparator is
  `ps_off`, the token is [108000, 110000] us, every check flag is true, `admissible` is true and `unfolded` is empty.
  The expected fractions at 178 are:
  - pays: lo 3.24%;
  - does not pay: saving [5, 6] gives hi 0.99%;
  - straddle: saving [8, 20] gives lo 1.29% and hi 3.30%;
  - denominator: saving [11, 11.5] with `partA` [80, 80] gives lo 2.04% under `ps_off`, and 1.78% / 1.90% under
    blockwrites.

  Then:

```python
class Gate(unittest.TestCase):
    def d(self, **kw):
        import gate
        x = gate_base(); x.update(kw); return gate.decide(x)[0]

    def test_pays(self): self.assertEqual(self.d(), "pays")
    def test_does_not_pay(self):
        x = gate_base()
        for c in x["classes"].values(): c["saving"] = [5, 6]
        import gate; self.assertEqual(gate.decide(x)[0], "does_not_pay")
    def test_straddle(self):
        x = gate_base()
        for c in x["classes"].values(): c["saving"] = [8, 20]
        import gate; self.assertEqual(gate.decide(x)[0], "straddle")
    def test_conditional_when_a_class_unfolded(self):
        x = gate_base(); x["unfolded"] = ["transpose"]
        import gate; self.assertEqual(gate.decide(x)[0], "pays_conditional")
    def test_no_admissible_arm_primary(self):
        self.assertEqual(self.d(admissible=False), "no_admissible_arm")
    def test_not_deliverable_for_union_when_proxied(self):
        x = gate_base(admissible=False); x["classes"]["transpose"]["proxied"] = True
        import gate; self.assertEqual(gate.decide(x)[0], "not_deliverable_for_union")
    def test_proxies_misrepresent(self):
        x = gate_base(); x["classes"]["transpose"]["proxied"] = True
        x["payload_band_ok"] = False
        import gate; self.assertEqual(gate.decide(x)[0], "proxies_misrepresent")
    def test_timing_check_overstate(self):
        x = gate_base(); x["classes"]["transpose"]["proxied"] = True
        x["payload_band_ok"] = True; x["share_28ms_check"] = False
        import gate; self.assertEqual(gate.decide(x)[0], "proxies_misrepresent")
    def test_median_instrument_failed(self):
        self.assertEqual(self.d(median_control_ok=False), "median_instrument_failed")
    def test_class_missing(self):
        self.assertEqual(self.d(all_classes_present=False), "class_missing")
    def test_denominator_follows_comparator(self):
        # ps_off: the token shrinks by partA x counts, raising the fraction
        import gate
        x = gate_base()
        for c in x["classes"].values(): c["saving"] = [11, 11.5]; c["partA"] = [80, 80]
        self.assertEqual(gate.decide(x)[0], "pays")
        x["comparator"] = "blockwrites"
        self.assertNotEqual(gate.decide(x)[0], "pays")
```


- [ ] **Step 2: Run them.** They FAIL with an ImportError for gate.

- [ ] **Step 3: Implement `gate.decide`.** It follows the spec's gate exactly:
  - **Order of checks:** `median_control_ok` → `all_classes_present` → `admissible` (primary vs proxied) → the
    proxied-class representativeness (`payload_band_ok`, `share_28ms_check`) → the interval.
  - **Lower bound:**
    - numerator = sum over classes of count x (low end of `saving`, or of `saving_bracket` for proxied classes);
    - denominator = high end of `token_median_us` - (comparator `ps_off` ? sum of count x high end of `partA` : 0).
  - **Upper bound:** the mirrors, with the least-subtracted denominator for the lower bound.
  - **Outcome:** lo > 0.02 gives `pays` (`pays_conditional` if `unfolded` is non-empty); hi < 0.02 gives
    `does_not_pay`; otherwise `straddle`.
  - **Docstring:** cite the spec section and say the file is the pre-registration.

- [ ] **Step 4: Run the tests (all 11 OK) and the whole suite (63 OK: 45 + 6 Latency + 1 floor + 11 Gate).**
- [ ] **Step 5: Commit BEFORE any Task 10 measurement.**
  `reconfig: rung 19 tools -- the A0 gate, pre-registered`. Ledger the hash: it is the pre-registration evidence.

### Task 10: the gate campaign

**Files:** none modified; scratch in `$TMPDIR`. The results are written into the README in Task 11.

**Interfaces:**
- Consumes: Tasks 2-9.
- Produces: `$TMPDIR/a0_gate_in.json` (Task 9's schema), and the gate's outcome line.

- [ ] **Step 1: The token denominator's A/A and measurement.**
  - Build the folded runlist once:
    ```bash
    source tmp/decode_env.sh; cd amd-npu/llama-fold/decode-ffn-fold && rm -rf build_folded2* && AFOLDS=scale,softmax,rope,strided,kv python demo_fullforward_folded2.py 2048 > $TMPDIR/a0_t10_demo_build.log 2>&1
    ```
    This is a device run (it dispatches). Run it with validate before and after.
  - Then run a short A/A of its dispatch timing (two invocations back to back, repeated 10 times). Choose the demo's
    own warmup from the A/A.
  - Collect 20 invocations' per-token dispatch medians, reusing the cached build (`rm -rf build_folded2*` only before
    the first). `token_median_us` = `boot_ci` of those medians.
  - The demo prints its dispatch figures; parse its log offline. Take the lines from the demo's own timing print
    (`grep -n "dispatch" demo_fullforward_folded2.py` locates it).

- [ ] **Step 2: Selection block.**
  - For each folded class, run the arms `u_off_ps1`, `u_column_ps1` and `u_span_ps1` with `ENTRY=<cls>`, plus the
    blockwrites single-design arm, under the frozen W/I, at n = 5 repetitions, with `campaign.py --samples`.
  - Pick the multicast arm: the mode with the larger summed median saving over off, weighted by class counts. It is
    one mode across all classes.
  - Pick the comparator: `ps_off` unless blockwrites is faster summed over classes.
  - Ledger both.

- [ ] **Step 3: The positive control's median half.**
  - Set the gate's n: `power_n(max per-arm median sd from the selection block, 1.0)`.
  - Run the COLS=1 PAD step (rung 19, CTRL_MCAST=column, COLS=1, PAD=0 vs PAD=P) at that n under the frozen W/I.
    P and its calibrated size come from Task 4 Step 4.
  - It must recover the calibrated step within 2 SE on the median. If it doesn't, the outcome is
    `median_instrument_failed`; stop and report.

- [ ] **Step 4: Interval block (fresh).** Run at the gate's n:
  - the chosen multicast arm, the comparator (and `u_off_ps1` for part (a), against blockwrites) per class;
  - `u_*_ps0` for the serial-only candidate, reported only.
  Validate before and after each batch of classes.

- [ ] **Step 5: Assemble `a0_gate_in.json` and run the gate.**
  - Per-class `saving` = paired median difference interval (multicast vs comparator) from `lat_stats.paired`.
  - `partA` = blockwrites vs `u_off_ps1`.
  - The token interval comes from Step 1.
  - The admissibility, class-presence and representativeness flags come from Tasks 6-8. For a proxied class, the
    28 ms timing check uses that class's largest candidate proxy's blockwrites time.
  - `python3 gate.py $TMPDIR/a0_gate_in.json` prints e.g. `straddle lo=0.018 hi=0.031`.
  - Report the minimum-based fraction and the 322-configuration figure alongside; they decide nothing.

### Task 11: records, land, final review

**Files:**
- Modify: rung 17 README ("Frozen latency protocol (A0)"), rung 19 README (tools: `campaign.py`, `lat_stats.py`,
  `gate.py`), rung 20 README (the fold table, union gates, oracle, the gate result)
- Modify: `docs/ctrl-mcast-cost-model-spec.md` (a dated Status line: the A0 outcome, and a pointer to rung 20's
  README)
- Vault: `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md` (a Progress entry for A0's execution); `1-maps/ctrl-pkt/
  ctrl-pkt.md` (Latest and ranking)

- [ ] **Step 1: Write the records** from the ledgers and the `$TMPDIR` JSON files. State the gate outcome and its
  interval, the fold table, the union gates, the frozen protocol and the positive control's recoveries.
- [ ] **Step 2: Commit mlir-aie and amd-npu.**
  `reconfig: cost model A0 -- protocol, floor, decode union, gate outcome`
- [ ] **Step 3: Vault.** Commit, merge `main`, `catalog-check`, `vault-land obsidian ctrl-pkt-reconf-bcast-0`.
- [ ] **Step 4: Fresh whole-branch review** of this plan's commits (mlir-aie and amd-npu) on the most capable model,
  per the executing skill.
