# Rung 17 host at 4 and 8 columns: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** rung 17's host drives the whole-array matmul at `COLS=4` and `COLS=8`, and every existing 4- and 8-column
arm is run on device, so the Phase A router fixes are device-verified on every build they changed and Phase B has a
device vehicle at eight columns.

**Architecture:** the host's only column-dependent quantity is `N` (gen.py: `N = max(64, nn * cols)`, `nn = 16`; `M =
K = 64` fixed; A, B and C are flat row-major buffers at every width). The host takes the column count from the shared
harness's existing `--cols` option, derives `N` from it, and the Makefile passes `--cols $(COLS)` and stops refusing
`make run` at `COLS=4|8`. Everything else is device runs of builds that already exist in the toolchain's output.

**Tech Stack:** C++17 host on XRT (`common/harness.h`), GNU make, aiecc, rung 19 `tools/` (`deliver.py`,
`wormhole.py`, `reach.py`), `xrt-smi`.

**Spec:** `programming_examples/reconfiguration/docs/xcol-multicast-spec.md` (§5 constraints, in particular "Done
means a device PASS" and "Device safety").

## Global Constraints

- Done means a device PASS: an arm is done only when it has passed on device; offline gates decide only whether it
  may run (spec §5).
- Device safety (spec §5): serial per-batch path first; a shim-parallel schedule runs only where `wormhole.py` is
  SAFE with data included; never a deliberate cycle on device.
- `xrt-smi validate` to a file before and after every device task; read it and confirm all three tests PASS.
- Never pipe `xrt-smi`, a `test.exe` or `make run` into anything; redirect to a file and read the file (a
  PreToolUse hook refuses `xrt-smi` with a pipe or `timeout`).
- One arm at a time; read each result before the next. Stop at the first failure or hang: there is no
  `xrt-smi reset`, a wedge means a reboot.
- A build run on device must postdate the installed `install/bin/aie-opt` and `aiecc` (make does not track them).
- All scratch output under the workspace `tmp/` (`$TMPDIR`), never bare `/tmp`.
- Commits: subject line only, no trailers (enforced by the `commit-msg` hook). The what and why go in the READMEs.
- Environment: `source <workspace>/tmp/env.sh` in every shell before any toolchain or device command.

## Review Focus

- A host whose `N` disagrees with the build silently passing: the oracle must go red. Pinned by Task 2's red
  control (2-column ELF under `--cols 8` reports a mismatch).
- `--cols` absent (the harness default is 1): the host must refuse loudly before touching the device. Pinned by
  Task 1 Step 2.
- `make run` at a new width silently rebuilding the ELF it is about to run. Pinned by Task 3 Step 4 (a second
  `make all` touches no file).
- A shim-parallel arm at 4 or 8 columns run without a SAFE deadlock verdict. Pinned by Tasks 4 and 5 (the run
  list is filtered on `wormhole.py`).
- An 8-column build that the device cannot host in one hardware context (never run wider than five columns here)
  reading as a delivery failure. Pinned by Task 5 Step 2 (context-creation errors are stop-and-report).
- An 8-column dispatch that exceeds the 60 s per-dispatch timeout reading as a pass. The harness reports timeouts
  separately from `result=PASS`; every task reads both the `timeouts` count and `result=` (Tasks 4, 5).

---

### Task 1: host takes the column count; `make run` allowed at 4 and 8 columns

**Files:**
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/test.cpp` (header comment, the `namespace {}`
  constants, top of `main`, the report header)
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/Makefile` (`run_args`, the `COLS != 2` guard
  and its comment, the file header comment)
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/gen.py` (the `--cols` help text only)

**Interfaces:**
- Consumes: `Config::cols` from `common/harness.h` (parsed from `--cols`, default 1).
- Produces: `test.exe ... --cols {2,4,8}`; `make run COLS={2,4,8}` passes `--cols $(COLS)`.

- [ ] **Step 1: Change the host.** In `test.cpp`, replace the constants block

```cpp
namespace {
constexpr int M = 64, K = 64, N = 64;
using A_T = int16_t;
using C_T = int32_t;
} // namespace
```

with

```cpp
namespace {
// gen.py's pinned shape: M = K = 64 and micro-tile n = 16 at every width;
// N = max(64, n * cols) so that N % (n * cols) == 0.
constexpr int M = 64, K = 64, kMicroN = 16;
using A_T = int16_t;
using C_T = int32_t;
} // namespace
```

and make the first lines of `main`

```cpp
int main(int argc, char **argv) {
  Config cfg = parse_args(argc, argv);
  if (cfg.cols != 2 && cfg.cols != 4 && cfg.cols != 8) {
    fprintf(stderr,
            "error: --cols must be 2, 4 or 8 and match the build's COLS "
            "(got %d)\n",
            cfg.cols);
    return 2;
  }
  const int N = std::max(64, kMicroN * cfg.cols);
  const int Ncfg = cfg.num, timeout_ms = cfg.timeout_ms;
```

Add `#include <algorithm>` and `#include <cstdio>` to the includes. In `rpt.header`, after the `"x" +
std::to_string(N)` term, add `+ ", " + std::to_string(cfg.cols) + " columns"`. Rewrite the header comment's `Dims`
paragraph to the current state: `M = K = 64`, `N = max(64, 16 * cols)` (64 at 2 and 4 columns, 128 at 8), micro-tile
`m=8, k=4, n=16`, i16 in, i32 out, `--cols` required (2, 4 or 8, the build's `COLS`); add `--cols C` to the usage
lines.

- [ ] **Step 2: Verify the refusal offline** (no device is opened before the check).

```bash
source $WS/tmp/env.sh; cd programming_examples/reconfiguration/17-whole-array-matmul
make BUILDDIR=build_c2_off CTRL_MCAST=off all > $TMPDIR/hw_t1_build.log 2>&1; echo rc=$?
grep '==>' $TMPDIR/hw_t1_build.log          # expect ONLY the test.exe line (the ELF is untouched)
(cd build_c2_off && ./test.exe 1 --tag _ctrlpkt > $TMPDIR/hw_t1_nocols.log 2>&1; echo rc=$?)
(cd build_c2_off && ./test.exe 1 --cols 3 --tag _ctrlpkt > $TMPDIR/hw_t1_c3.log 2>&1; echo rc=$?)
cat $TMPDIR/hw_t1_nocols.log $TMPDIR/hw_t1_c3.log
```

Expected: build rc 0 with only the `test.exe` step; both runs rc 2 with `error: --cols must be 2, 4 or 8 ... (got
1)` and `(got 3)`, and nothing else in the logs (no XRT output: the device was not opened).

- [ ] **Step 3: Change the Makefile.** Append `--cols $(COLS)` to `run_args`:

```make
run_args    := $(NUM) --tag "$(tag)$(ser_tag)" --cols $(COLS) --warmup $(WARMUP) --iters $(ITERS) --timeout $(TIMEOUT)
```

Narrow the guard to the two gates that are defined at two columns, and fix its comment:

```make
# wall / wall-auto are the two-column shim-MM2S gates; they are defined at COLS=2.
ifneq ($(COLS),2)
ifneq ($(filter wall wall-auto,$(MAKECMDGOALS)),)
$(error 17-whole-array-matmul: wall and wall-auto are defined at COLS=2 (got COLS=$(COLS)))
endif
endif
```

In the file header comment, replace "COLS=2 is the device-verified fixture; COLS=4|8 are offline congested vehicles"
with "COLS=2, 4 and 8 all run on device (the host takes --cols)". In `gen.py`, change the `--cols` help to
`"whole_array n_aie_cols (2, 4 or 8; the host takes the same value as --cols)"`.

- [ ] **Step 4: Verify the Makefile offline.**

```bash
make -n BUILDDIR=build_c2_off run 2>/dev/null | grep test.exe          # contains --cols 2
make -n BUILDDIR=build_c8_off COLS=8 CTRL_MCAST=off run 2>/dev/null | grep test.exe   # contains --cols 8, no $(error)
make BUILDDIR=build_c8_off COLS=8 wall > $TMPDIR/hw_t1_wall.log 2>&1; echo rc=$?; cat $TMPDIR/hw_t1_wall.log
```

Expected: the first two print the `test.exe` command with `--cols 2` / `--cols 8`; the third fails with
`wall and wall-auto are defined at COLS=2 (got COLS=8)`.

- [ ] **Step 5: Commit.**

```bash
git add programming_examples/reconfiguration/17-whole-array-matmul/{test.cpp,Makefile,gen.py}
git commit -m "reconfig: rung 17 host takes --cols and derives N; make run allowed at COLS=4|8"
```

### Task 2: the two-column arms still pass with the new host, and the oracle goes red on a width mismatch

Every two-column build dir's `test.exe` changed in Task 1, so each two-column arm is re-run on device.

**Files:** none modified (device runs; results recorded in Task 6).

**Interfaces:**
- Consumes: Task 1's `test.exe --cols`.
- Produces: device results for the 12 two-column arms and the red control, in `$TMPDIR/hw_t2_*.log`.

- [ ] **Step 1: Rebuild each two-column `test.exe`, and confirm nothing else rebuilds.** For each of
`build_ser_{off,column,span}` (`PARALLEL_SHIMS=0`), `build_c2_{off,column,span}`, `build_blind_{off,column,span}_ps0`
and `_ps1` (`PIN=blind`, `PARALLEL_SHIMS` from the suffix), with that dir's own `CTRL_MCAST`:

```bash
make BUILDDIR=<dir> COLS=2 CTRL_MCAST=<mode> [PIN=blind] PARALLEL_SHIMS=<0|1> all > $TMPDIR/hw_t2_b_<dir>.log 2>&1
grep '==>' $TMPDIR/hw_t2_b_<dir>.log        # expect ONLY the test.exe line
```

Expected: rc 0 and only `test.exe` rebuilt in each. Any other rebuilt target: stop, re-run `deliver.py` (overlay and
`--device sequence_config`), `wormhole.py` and `reach.py` on that `.prj` before its device run.

- [ ] **Step 2: `xrt-smi validate` to a file; confirm gemm, latency and throughput PASS.**

```bash
xrt-smi validate > $TMPDIR/hw_t2_validate_pre.log 2>&1; echo rc=$?
```

- [ ] **Step 3: Run the six serial arms, one at a time**, in the order `build_ser_off`, `build_ser_column`,
`build_ser_span`, `build_blind_off_ps0`, `build_blind_column_ps0`, `build_blind_span_ps0`:

```bash
make BUILDDIR=<dir> COLS=2 CTRL_MCAST=<mode> [PIN=blind] PARALLEL_SHIMS=0 run > $TMPDIR/hw_t2_run_<dir>.log 2>&1; echo rc=$?
grep -E 'summary|latency per|result=|PASS!|mismatch' $TMPDIR/hw_t2_run_<dir>.log
```

Expected each: rc 0, `0 timeouts`, `result=PASS`. The log's first `==>` line must be the `run` line (no rebuild).

- [ ] **Step 4: Run the six shim-parallel arms, one at a time**: `build_c2_off`, `build_c2_column`, `build_c2_span`,
`build_blind_{off,column,span}_ps1`, the same way with `PARALLEL_SHIMS=1`. Expected the same.

- [ ] **Step 5: The red control.** The two-column `off` ELF under an eight-column host: its buffers are larger than
the design uses, so the dispatch completes, and the host checks row stride 128 against a result written at stride
64, so it must report a mismatch.

```bash
(cd build_c2_off && ./test.exe 1 --tag _ctrlpkt --cols 8 --warmup 1 --iters 6 --timeout 60000 > $TMPDIR/hw_t2_red.log 2>&1; echo rc=$?)
grep -E 'summary|timeouts|result=|mismatch' $TMPDIR/hw_t2_red.log
```

Expected: `whole-array-matmul mismatch` and `result=` not `PASS`, with `0 timeouts` (a timeout would mean the control
proved nothing about the oracle; stop and report it).

- [ ] **Step 6: `xrt-smi validate` to a file again; confirm all three PASS.**

```bash
xrt-smi validate > $TMPDIR/hw_t2_validate_post.log 2>&1; echo rc=$?
```

### Task 3: build every four- and eight-column arm on the current toolchain and gate it offline

**Files:** none modified (builds and offline verdicts; results recorded in Task 6).

**Interfaces:**
- Consumes: Task 1's Makefile.
- Produces: build dirs `build_w_c<C>_<mode>_ps<0|1>` and a verdict table in `$TMPDIR/hw_t3_gate.txt`: one line per
  arm, `<dir> build=<rc> deliver=<ov>/<design> wormhole=<SAFE|findings> reach=<verdict>`.

The arms are the existing four- and eight-column vehicles, each on both schedules:

| C | mode | PIN |
|---|---|---|
| 4 | off | adapt |
| 4 | column | adapt |
| 4 | span | blind (adapt fails at build with `(4 + 1)`; that is Phase B's step 2) |
| 8 | off | adapt |
| 8 | column | adapt |
| 8 | span | adapt |

- [ ] **Step 1: Confirm the toolchain is current.** `ls -l install/bin/aie-opt install/bin/aiecc`; the build dirs
below are all new, so every build postdates them.

- [ ] **Step 2: Build the 12 arms.** For each row and `P` in 0, 1 (dir suffix `blind` added for the `PIN=blind`
row, e.g. `build_w_c4_spanblind_ps0`):

```bash
make BUILDDIR=build_w_c<C>_<mode>_ps<P> COLS=<C> CTRL_MCAST=<mode> [PIN=blind] PARALLEL_SHIMS=<P> all \
  > $TMPDIR/hw_t3_b_<dir>.log 2>&1; echo "<dir> rc=$?"
```

A build that fails is a result, not an arm: record its last diagnostic line (`grep -E 'error|exceed' <log> | tail -1`)
and drop it from Tasks 4 and 5.

- [ ] **Step 3: Gate each arm that built.** With `T=../19-ctrl-multicast-bench/tools` and `P=$(ls -d <dir>/*.prj)`:

```bash
python3 $T/deliver.py $P > $TMPDIR/hw_t3_<dir>.dov 2>&1
python3 $T/deliver.py $P --device sequence_config > $TMPDIR/hw_t3_<dir>.ddev 2>&1
python3 $T/wormhole.py $P > $TMPDIR/hw_t3_<dir>.wh 2>&1
python3 $T/reach.py $P > $TMPDIR/hw_t3_<dir>.rc 2>&1
```

Write one line per arm into `$TMPDIR/hw_t3_gate.txt` from the last line of each file. Expected: `PASS (0 problems)`
twice, `SAFE (0 findings)`, `PASS (<n> flows, 0 mismatched)`. An arm that is not green on all four does not go on
device; record why.

- [ ] **Step 4: Confirm `make run` will not rebuild.** For each arm that built: `touch $TMPDIR/hw_t3_mark`, run the
same `make ... all` again to `$TMPDIR/hw_t3_b2_<dir>.log`, then
`find <dir> -maxdepth 1 -type f -newer $TMPDIR/hw_t3_mark`. Expected: no `==>` lines and no files listed.

- [ ] **Step 5: Confirm the arms differ from the router-fix-era builds only where expected.** For each arm whose
old sibling exists (`build_c4_off`, `build_c4_column`, `build_c4_spanblind`, `build_c8_{off,column,span}`, shim-parallel
only), compare the ELF under the build-noise mask (PDI header bytes 152-155 / 204-207 of each `.pdi.*` section, the
`.note.xrt.UID` descriptor) and every `.bin` in the `.prj`. Record identical or changed; a changed arm needs a cause
line (which registers or ids) in Task 6, as in the rung 19 README's 5x1 note.

### Task 4: four-column arms on device

**Files:** none modified.

**Interfaces:**
- Consumes: Task 3's gate table (only arms green on all four checks).
- Produces: `$TMPDIR/hw_t4_run_<dir>.log` per arm.

- [ ] **Step 1: `xrt-smi validate` to `$TMPDIR/hw_t4_validate_pre.log`; confirm all three PASS.**
- [ ] **Step 2: Serial arms, one at a time**: `build_w_c4_off_ps0`, `build_w_c4_column_ps0`,
`build_w_c4_spanblind_ps0`:

```bash
make BUILDDIR=<dir> COLS=4 CTRL_MCAST=<mode> [PIN=blind] PARALLEL_SHIMS=0 run > $TMPDIR/hw_t4_run_<dir>.log 2>&1; echo rc=$?
grep -E '==>|summary|latency per|result=|PASS!|mismatch' $TMPDIR/hw_t4_run_<dir>.log
```

Expected each: only the `run` `==>` line, rc 0, `0 timeouts`, `result=PASS`. Stop at the first other outcome.

- [ ] **Step 3: Shim-parallel arms, one at a time**, only those whose `wormhole.py` verdict is SAFE:
`build_w_c4_off_ps1`, `build_w_c4_column_ps1`, `build_w_c4_spanblind_ps1`, the same way with `PARALLEL_SHIMS=1`.
- [ ] **Step 4: `xrt-smi validate` to `$TMPDIR/hw_t4_validate_post.log`; confirm all three PASS.**

### Task 5: eight-column arms on device

**Files:** none modified.

**Interfaces:**
- Consumes: Task 3's gate table; Task 4 complete with a green post-validate.
- Produces: `$TMPDIR/hw_t5_run_<dir>.log` per arm.

- [ ] **Step 1: `xrt-smi validate` to `$TMPDIR/hw_t5_validate_pre.log`; confirm all three PASS.**
- [ ] **Step 2: Serial arms, one at a time**: `build_w_c8_off_ps0`, `build_w_c8_column_ps0`, `build_w_c8_span_ps0`,
as in Task 4 Step 2 with `COLS=8`. Nothing has run wider than five columns on this box (rung 19's 5x1). If the first
arm fails at hardware-context creation (an XRT exception before any dispatch, with no timeout in the event table),
that is a partition limit, not a delivery result: stop, run the post-validate, and record the exception text.
- [ ] **Step 3: Shim-parallel arms, one at a time, SAFE only**: `build_w_c8_off_ps1`, `build_w_c8_column_ps1`,
`build_w_c8_span_ps1`.
- [ ] **Step 4: `xrt-smi validate` to `$TMPDIR/hw_t5_validate_post.log`; confirm all three PASS.**

### Task 6: record

**Files:**
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/README.md` (Knobs `COLS` row; the
  "`run`/`wall`/`wall-auto` refuse at `COLS != 2`" paragraph; the "COLS=4|8 offline congested vehicles" section; a
  new "Device result at four and eight columns" section; the two-column tables get a line that they were re-run
  with the `--cols` host in Task 2, with the red control's result)
- Modify: `programming_examples/reconfiguration/docs/xcol-multicast-spec.md` §5 (the "for example rung 17 at
  `COLS=4|8`" clause) and §8 (the blind-pinning line: the four-column blind `span` result)
- Modify (vault, on the workspace branch worktree): `3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md` (dated Progress
  entry), `1-maps/ctrl-pkt/ctrl-pkt.md` (Latest line)

- [ ] **Step 1: Write the README sections.** Per arm: build rc, the four offline verdicts, device result, timeouts,
latency med/min (labelled a smoke figure: warmup 1, iters 6, clock not pinned), and the Task 3 Step 5 identity or
change cause. The stack line: XRT, amdxdna and NPU firmware versions from `xrt-smi examine` to a file.
- [ ] **Step 2: Update the spec lines** to the measured state.
- [ ] **Step 3: Commit mlir-aie.**

```bash
git add programming_examples/reconfiguration/17-whole-array-matmul/README.md programming_examples/reconfiguration/docs/xcol-multicast-spec.md
git commit -m "reconfig: rung 17 at COLS=4|8 device results; two-column arms re-run on the --cols host"
```

- [ ] **Step 4: Vault.** A dated Progress entry: what ran, the verdicts, anything that failed and where it stopped,
the mlir-aie hash. Update the hub's Latest line. Commit, merge `main` into the branch, `catalog-check`, then
`vault-land obsidian <workspace-id>`.
