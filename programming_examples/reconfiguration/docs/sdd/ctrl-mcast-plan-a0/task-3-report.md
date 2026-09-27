# Task 3 report: campaign runner and latency statistics

## Implementation

Created:
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/lat_stats.py`
  -- the brief's code verbatim (license header + docstring added), unchanged
  after `black`.
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/campaign.py`
  -- the brief's code plus the controller's ruling 3 (label@builddir split),
  implemented once in `run_campaign`.

Modified:
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py`
  -- new class `Latency` with the brief's 6 tests plus
  `test_campaign_label_at_builddir` (7 tests total).

### Ruling 3 (label@builddir)

`run_arm`'s signature is untouched: `run_arm(rung, name, flags, logpath,
samplespath, runner=subprocess.run)`, where `name` is always the builddir
(what `BUILDDIR=` and the test.exe cwd use), matching the brief exactly.

The split is done once in `run_campaign`, per arm, before the retry loop:

```python
label, _, builddir = name.partition("@")
builddir = builddir or label
```

- `builddir` is passed to `run_arm` as its `name` argument.
- `label` keys the log/sample basename (`cp_<T>_<label>_rep<k>_r<t>`) and the
  `rep=<k> <label> try=<t> ...` / `STOP at rep=<k> <label>` / `INTERMITTENT`
  lines in `cp_<T>.txt`.
- A bare name (no `@`) leaves `label == builddir == name`, so all of the
  brief's existing behavior and its two `run_campaign` tests are unaffected.

This lets a later task time two entries of one ELF as two arms, e.g.
`("19", "full@fl_col8", "...")` and `("19", "data@fl_col8", "...")`, both
building/running under `fl_col8`, logged and reported as `full` and `data`.

## RED

Added the `Latency` test class to `test_tools.py` first, then moved
`lat_stats.py` and `campaign.py` out of the tools dir and ran just that class:

```
$ source .../tmp/env.sh
$ cd .../19-ctrl-multicast-bench/tools
$ mv lat_stats.py campaign.py "$TMPDIR/task3_stash/"
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul \
    python3 -m unittest test_tools.Latency -v
```

Output: 7 ERROR (all `ModuleNotFoundError: No module named 'lat_stats'` /
`'campaign'`), `Ran 7 tests in 0.001s`, `FAILED (errors=7)`.

## GREEN

Restored the two files and re-ran:

```
$ mv "$TMPDIR/task3_stash/lat_stats.py" "$TMPDIR/task3_stash/campaign.py" .
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul \
    python3 -m unittest test_tools.Latency -v
```

Output: 7 `ok` (two carry a harmless `ResourceWarning: unclosed file` from
the brief's own `open(path).read()` idiom -- the same pattern used elsewhere
in this tools dir, e.g. `sbx_model.py:316`, `test_tools.py:172`), `Ran 7
tests in 0.021s`, `OK`.

## Whole suite

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul \
    python3 -m unittest test_tools -v
```

`Ran 52 tests in 5.463s` -- `OK`. (45 baseline + the 7 `Latency` tests = 52,
not the brief's 51/6: the controller's ruling adds one test to the class.)
Re-ran after `black` reformatted the three files -- still 52 OK.

## Log-format check (against a real device log)

Per rung/regex, confirmed against an existing log rather than assumed:

```
$ grep -E "result=|timeouts" $TMPDIR/g_t8_run_d3_g0_r17_c4_spanblind_ps1_r1.log
summary: 1 whole-array-matmul(s) cycled, 4 elem(s), 6 timed iter(s), 0 timeouts
METRICS ... result=PASS
```

Matches `run_arm`'s `re.search(r"(\d+) timeouts", t)` and
`re.search(r"result=([A-Z]+)", t)` verbatim.

## `make -n` dry-run interface check (no device runs)

Confirmed the SAMPLES/`--samples` interface from Task 2 lines up with what
`run_arm` expects, on both rung 17 and rung 19, dry-run only:

```
$ cd 17-whole-array-matmul
$ make -n BUILDDIR=b0_r17_c2_column_ps0 SAMPLES=/tmp/x.samples run
...
cd b0_r17_c2_column_ps0 && ./test.exe 1 --tag "_ctrlpkt" --cols 2 ... --samples /tmp/x.samples

$ cd ../19-ctrl-multicast-bench
$ make -n BUILDDIR=b0_r19_array_ps0 SAMPLES=/tmp/x.samples run
...
cd b0_r19_array_ps0 && ./test.exe 1 --cols 2 ... --samples /tmp/x.samples
```

Both lines are `cd <dir> && ./test.exe ...` (not starting with `echo`),
matching `run_arm`'s selection (`"./test.exe" in l and not
l.startswith("echo")`) and its `re.sub(r"^cd [^ ]* && ", "", cmd)` strip.
No test.exe was executed and no device was touched -- these were `-n`
(dry-run) invocations against pre-existing build dirs only.

## pre-commit / pre-push

```
$ pre-commit run --hook-stage pre-push --files \
    .../tools/lat_stats.py .../tools/campaign.py .../tools/test_tools.py
```

First run: `black` reformatted all three files (brief's code was not fully
black-clean -- reflowed argument lists and the `run_arm`/`run_campaign`
signatures/bodies). Accepted black's formatting verbatim (semantics
unchanged -- re-ran RED/GREEN and the full suite after, still 52 OK). Second
run: all hooks `Passed`/`Skipped`.

## Files

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/lat_stats.py` (new)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/campaign.py` (new)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (modified: +`Latency` class, 7 tests)

## Commit

`1cdeb9776` -- `reconfig: rung 19 tools -- interleaved campaign runner and per-invocation latency statistics`
(subject only, verified with `git log -1 --format='%B'`).

## Self-review

- `run_arm` signature matches the brief exactly (`name` = builddir); the
  ruling 3 split lives entirely in `run_campaign`, in one place, so no other
  caller needs to know about `label@builddir`.
- Bare-name arms are unaffected: `label == builddir == name`, so the brief's
  two `run_campaign` tests pass unmodified and existing/future plain arms.txt
  lines need no change.
- `test_campaign_label_at_builddir` doesn't assume shuffle order between
  `full`/`data` (only that both builddirs resolved to `x`, and that both
  labels appear in the logs and the out file) -- avoids a flaky test tied to
  `random.Random` internals surviving a black reformat or Python version.
- Checked the harness's real per-arm summary/`result=` line format against a
  live log in `$TMPDIR` (not assumed) and the `make -n ... run` command shape
  on both rung 17 and rung 19, all offline (constraints: no device runs, no
  `campaign.py` against real arms -- none performed).
- `RUNG` still lists `"20": "20-decode-union"`, a rung that does not exist
  yet, per the brief and the task context (kept, not built or referenced by
  any code path that runs during tests).
- Did not touch or clean up `aa_x`/`aa_y` build dirs seen under
  `17-whole-array-matmul` (untracked, mtimes ~23:17-23:18 today) -- these
  were not produced by any command in this task (my only `make` invocations
  were `-n` dry runs against pre-existing `b0_r17_c2_column_ps0` and
  `b0_r19_array_ps0`); they are evidence of unrelated concurrent build
  activity in the shared workspace, flagged for the controller's awareness.
- No build artifacts were created, modified, or compared in this task, so
  `artifact_diff.py` / the byte-identity gate does not apply here.

## Concerns

- None blocking. The one non-brief observation is the `aa_x`/`aa_y` build
  dirs noted above -- not caused by this task, flagged for visibility only.

## Fix round 1 (review finding)

**Finding:** `campaign.run_arm`'s `cmd = next(l for l in dry.splitlines() if
"./test.exe" in l ...)` (the brief's own reference code) has no default. A
dry run whose output has no `./test.exe` line raises `StopIteration` out of
`run_campaign`, killing the campaign with no `STOP` line and an unterminated
`cp_<T>.txt`. Per controller ruling: fix it even though the brief's reference
code has it.

**Fix** (`campaign.py`, `run_arm`): give `next()` a default of `None` and
return `(4, -1, "NOTRUN")` when no `test.exe` line is found, so
`run_campaign`'s one-re-run/STOP rule applies to this outcome exactly as it
does to the `"==>"` build-not-clean case (`(3, -1, "NOTRUN")`):

```python
cmd = next(
    (l for l in dry.splitlines() if "./test.exe" in l and not l.startswith("echo")),
    None,
)
if cmd is None:
    return (4, -1, "NOTRUN")
cmd = re.sub(r"^cd [^ ]* && ", "", cmd)
```

**New test:** `Latency.test_run_arm_real_with_injected_runner` -- exercises
the *real* `run_arm` (not a fake `run_arm`, unlike every other campaign test
in this class) with a fake `runner` standing in for `subprocess.run`
(objects with `.returncode`/`.stdout`/`.stderr`; for the `test.exe` call, the
fake writes into the `stdout=` file object it's passed, mirroring how the
real subprocess redirection works):
- (a) `make all` output containing `"==>"` -> `(3, -1, "NOTRUN")`.
- (b) a clean build, then a dry run with no `./test.exe` line -> `(4, -1,
  "NOTRUN")` (this is the regression case; without the fix this call raises
  `StopIteration` instead of returning).
- (c) the normal path: the fake `test.exe` writes a log containing `"..., 0
  timeouts"` and `"result=PASS"` -> `(0, 0, "PASS")`, and asserts the command
  actually started is the dry-run line with its leading `"cd x && "`
  stripped (`'./test.exe 1 --tag "_t" --samples /tmp/s'`) and its `cwd` is
  `f"{campaign.ROOT}/mlir-aie/programming_examples/reconfiguration/{campaign.RUNG['17']}/x"`.

### Commands and output

RED/GREEN was not separately re-staged for this one-line fix + one test
(the fix is a one-line guard on existing, already-tested code paths); ran
directly:

```
$ source .../tmp/env.sh
$ cd .../19-ctrl-multicast-bench/tools
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul \
    python3 -m unittest test_tools.Latency -v
```

Output: 8 `ok` (the 7 from the first round plus
`test_run_arm_real_with_injected_runner`), `Ran 8 tests in 0.020s`, `OK`.

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul \
    python3 -m unittest test_tools -v
```

Output: `Ran 53 tests in 5.461s`, `OK` (52 + 1 new test).

```
$ pre-commit run --hook-stage pre-push --files \
    .../tools/campaign.py .../tools/test_tools.py
```

First run: `black` reformatted `test_tools.py` only (`campaign.py` was
already clean from round 1's black pass plus the small guard added in the
same style). Re-ran the whole suite after reformatting -- still 53 OK.
Second `pre-commit` run: all hooks `Passed`/`Skipped`.

### Commit

`da30d921f` -- `reconfig: rung 19 tools -- campaign runner: a dry run
without test.exe is NOTRUN` (subject only, verified with `git log -1
--format='%B'`).

### Self-review (fix round 1)

- The new `(4, -1, "NOTRUN")` return code is distinct from the existing `(3,
  -1, "NOTRUN")` (build not clean) so `cp_<T>.txt`'s `rc=` field still
  distinguishes the two NOTRUN causes for anyone reading the log later.
- `run_campaign`'s retry/STOP logic needed no change: it already treats any
  non-`(0, 0, "PASS")` triple as a failure to retry-then-stop, so the new
  return code is handled by existing, already-tested code.
- The new test drives the real `run_arm` end-to-end through a fake
  `runner`, not a fake `run_arm`, so it is the first test in this class that
  actually exercises `run_arm`'s body (build-clean check, dry-run parsing,
  the `cd ... &&` strip, cwd construction, and the timeouts/result regexes)
  rather than only `run_campaign`'s orchestration.
