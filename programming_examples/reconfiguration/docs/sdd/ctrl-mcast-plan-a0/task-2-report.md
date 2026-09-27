# Task 2 report: per-dispatch samples at nanosecond resolution

Commit: `505f9b5d3` — "reconfig: harness -- per-dispatch samples at ns resolution (--samples)"

## Implementation

Files changed (5), all as the brief specified:

- `programming_examples/reconfiguration/common/harness.h`
  - `us_since` (was :116) now uses `std::chrono::duration<double, std::micro>` instead of
    `duration_cast<microseconds>`, keeping ns-resolution fractional microseconds instead of
    truncating to an integer.
  - `Config` gains `std::string samples_path; // --samples: per-dispatch sample file (empty = off)`.
  - `parse_args` gains a `--samples` branch (missing-value check + `std::exit(2)`, mirroring the
    existing `--tag`/`--class` branches), inserted right before the unknown-option branch.
  - New `inline void write_samples(const Results &r, const std::string &path)` placed right after
    `struct Results` closes. `#include <fstream>` and `<iomanip>` were already present, so no new
    include was needed.
  - `reconf_report`: right after the `res.errored` early return, added
    `if (!cfg.samples_path.empty()) write_samples(res, cfg.samples_path);`.
- `programming_examples/reconfiguration/common/common.mk`: added `SAMPLES ?=` next to `TIMEOUT`
  (empty default = off), matching the comment style of its neighbours.
- `programming_examples/reconfiguration/17-whole-array-matmul/Makefile` (its own `run_args`,
  :108) and `programming_examples/reconfiguration/19-ctrl-multicast-bench/Makefile` (its own
  `run_args`, :133-135): each rung defines `run_args` itself (common.mk has no `run_args ?=`
  default), so `--timeout $(TIMEOUT)` in *both* Makefiles got
  `$(if $(SAMPLES), --samples $(SAMPLES))` appended immediately after it (the space lives inside
  the `$(if)` true-branch, not before it — see "identity" note below).
- `programming_examples/reconfiguration/common/test_harness_samples.cpp`: new file, brief's
  Step-1 text verbatim (license header matches its neighbours in `common/`).

No make/lit hook was added for the new test file — the brief only asks to create it; there was no
existing C++ test target in `common/` to hook it into (checked: `ls common/ | grep -i test` showed
only `test_corpus_sweep.py` and `test_flagstamp.sh`, no C++ harness).

## RED

```
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh
cd .../programming_examples/reconfiguration/common
g++ -std=c++17 -I/opt/xilinx/xrt/include test_harness_samples.cpp -o $TMPDIR/test_harness_samples \
    -L/opt/xilinx/xrt/lib -lxrt_coreutil > $TMPDIR/a0_t2_red.log 2>&1; echo rc=$?
grep -m3 error $TMPDIR/a0_t2_red.log
```
Output:
```
rc=1
test_harness_samples.cpp:18:3: error: 'write_samples' was not declared in this scope
test_harness_samples.cpp:33:12: error: 'struct Config' has no member named 'samples_path'
```
Matches the brief's expected RED exactly.

## GREEN

```
g++ -std=c++17 -I/opt/xilinx/xrt/include test_harness_samples.cpp -o $TMPDIR/test_harness_samples \
    -L/opt/xilinx/xrt/lib -lxrt_coreutil && (cd $TMPDIR && ./test_harness_samples)
```
Output:
```
test_harness_samples: OK
```
`$TMPDIR/samples_test.txt` contents (all 4 lines, matching brief exactly):
```
pass instance stream us completed
-1 0 init 43409.250 1
0 1 run 90.125 1
1 1 run 88.500 0
```
Re-ran after `pre-commit`'s clang-format auto-fix touched `harness.h` (comment realignment +
one `<<` line wrap) — still GREEN, same output.

## Dry-run: rung 17 and rung 19, with and without SAMPLES

Rung 17 (`17-whole-array-matmul`), no `SAMPLES`:
```
cd d3_g4_ps1 && ./test.exe 1 --tag "_ctrlpkt" --cols 8 --warmup 1                               --iters 6                               --timeout 60000                          
```
Rung 17, `SAMPLES=/x/s.txt`:
```
cd d3_g4_ps1 && ./test.exe 1 --tag "_ctrlpkt" --cols 8 --warmup 1                               --iters 6                               --timeout 60000                           --samples /x/s.txt
```

Rung 19 (`19-ctrl-multicast-bench`), no `SAMPLES`:
```
cd d3_g4_ps1 && ./test.exe 1 --cols 16 --ccols 8 --depth 1 --n 4 --class core --tag "_ctrlpkt_c8_mcast" --pad 0 --warmup 1                               --iters 6                               --timeout 60000                          
```
Rung 19, `SAMPLES=/x/s.txt`:
```
cd d3_g4_ps1 && ./test.exe 1 --cols 16 --ccols 8 --depth 1 --n 4 --class core --tag "_ctrlpkt_c8_mcast" --pad 0 --warmup 1                               --iters 6                               --timeout 60000                           --samples /x/s.txt
```
(The long runs of spaces between `--warmup`/`--iters`/`--timeout` are pre-existing: `WARMUP ?= 1`,
`ITERS ?= 6`, `TIMEOUT ?= 60000` in `common.mk` are followed by an aligned `#` comment on the same
line, and GNU Make keeps the trailing whitespace before `#` as part of the variable's value. This
predates this change.)

### Identity check (SAMPLES unset -> byte-identical `make -n run` line)

First attempt used `--timeout $(TIMEOUT) $(if $(SAMPLES),--samples $(SAMPLES))` (space *before*
the `$(if)`), which left a stray trailing space in the default case because `$(if ...)` on an
empty `SAMPLES` expands to nothing but the literal space I'd written before it survived. Caught by
diffing the dry-run text against a `git stash`-saved pre-change baseline for both rungs:
```
git stash; <capture make -n ... run | grep test.exe for both rungs>; git stash pop
diff before after   # 1-line diff, exactly one extra trailing space
```
Fixed by moving the space inside the `$(if)`'s true-branch instead:
`--timeout $(TIMEOUT)$(if $(SAMPLES), --samples $(SAMPLES))`. Re-diffed against the same
`git stash` baseline for both rungs:
```
diff $TMPDIR/a0_t2_r17_before.txt $TMPDIR/a0_t2_r17_after2.txt; echo rc=$?   -> rc=0 (identical)
diff $TMPDIR/a0_t2_r19_before.txt $TMPDIR/a0_t2_r19_after2.txt; echo rc=$?   -> rc=0 (identical)
```
Both rungs' default `make -n run` `test.exe` line is now byte-identical to before the change.

## Step 5: offline rebuild (rung 17)

`make BUILDDIR=d3_g4_ps1 COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-3 PARALLEL_SHIMS=1 all` — rc=0. No
device run. Because `common.mk` (part of `$(MAKEFILE_LIST)`) changed, the design/overlay/host all
regenerated (gen.py, aiecc, clang), not just the host; `d3_g4_ps1/test.exe` timestamp advanced
(14:52 -> 23:12) confirming a real rebuild. `d3_g4_ps1/` is gitignored (`.gitignore:7: *.exe`) and
was already untracked before this task, so it produced no tracked diff.

## Files changed

- `programming_examples/reconfiguration/common/harness.h`
- `programming_examples/reconfiguration/common/common.mk`
- `programming_examples/reconfiguration/17-whole-array-matmul/Makefile`
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/Makefile`
- `programming_examples/reconfiguration/common/test_harness_samples.cpp` (new)

Full diff saved at `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/a0_t2_final_diff.txt`.

## pre-commit

`pre-commit run --hook-stage pre-push --files <the 5 files>`:
- First run: `clang-format` reformatted `harness.h` (comment-column realignment for the two new
  `Config` field comments; wrapped a `<<` onto its own line in `write_samples`). No other hook
  modified anything.
- Second run (after the auto-fix): all hooks `Passed` (or `Skipped` for non-matching file types —
  no `.py`/`.yaml`/`.json` etc. among the changed files).
- Re-ran the GREEN test and both dry-runs after the clang-format pass; unchanged results.

## Self-review

- `write_samples` matches the brief's code verbatim (format string, field order, `std::fixed` +
  `setprecision(3)`); the only difference from the brief's snippet is clang-format's own line
  wrap of the `<<` chain, which is cosmetic.
- `us_since` change is exactly the brief's replacement; no other caller of `us_since` needed
  changes (its signature and units are unchanged, only precision).
- `us0` (integer rounding for the event table) is a separate function and was not touched, per
  the brief's "us0 rounding is unchanged" requirement.
- `parse_args`'s new `--samples` branch follows the same missing-value-guard pattern as the
  existing `--tag`/`--class` branches (not the shorter `val()` lambda, since that lambda parses an
  int).
- `reconf_report`'s new line sits before the `const int N = cfg.num;` line, i.e. strictly after
  the `res.errored` early return and before any other side effect — samples are written even when
  the run later reports `pass == false` for other reasons (mismatches/timeouts/incomplete iters),
  which is correct: the brief wants every recorded dispatch, not just passing runs.
- `common.mk`'s `SAMPLES ?=` follows the exact comment style/alignment convention of `TIMEOUT`.
- Both Makefiles: confirmed via `git stash`-based diff that the default (`SAMPLES` unset) dry-run
  `test.exe` line is byte-for-byte identical to pre-change, for both rung 17 and rung 19 (see
  Identity check above) — this was not zero-effort; the first attempt at the `$(if ...)` placement
  silently added a trailing space and required a second pass to catch and fix.
- No test/build/sample artifact was committed: `test_harness_samples` binary and
  `samples_test.txt` were built/run only under `$TMPDIR`
  (`/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp`), never inside the repo tree; `git status`
  before commit showed only the 5 intended files staged.
- No make/lit hook was added for `test_harness_samples.cpp`, per the task instructions (brief only
  creates the file; no existing C++ test target to extend).

## Concerns

- None blocking. One thing worth flagging to the controller: `write_samples` opens the file with
  `std::ofstream f(path)` (truncate, no error check on open failure) — consistent with the
  brief's snippet verbatim, but if `--samples` points at a non-existent directory the write will
  silently no-op rather than erroring. Not in scope for this task (brief specifies the code
  exactly); flagging in case Task 4's device check wants to verify the target directory exists
  first.
- Per constraints.md, no device runs were performed; rung 17's offline `all` rebuild is the only
  build step taken, and Task 4 owns the device check of `--samples` end-to-end.
