# Task C report (code only: Steps 1-5)

Plan: `programming_examples/reconfiguration/docs/paper-evidence-plan-p1.md`, Task C.
Scope executed: Steps 1-5 (host command saved, failing tests, `--map`, the `_ser` tag,
the campaign driver + its stub-xrt-smi offline test). Steps 6-9 (build, gate, device,
records) NOT done, per instruction.

## Step 1: host command before the edit

```
cd 18-reconfig-scaling
for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do
  f=$(grep " r18_$n " $TMPDIR/p1_arms.txt | cut -d' ' -f3-)
  make -n BUILDDIR=p1b_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' > $TMPDIR/p1c_cmd_before_$n.txt; done; cd ..
```
Result: 6 lines total (one per file), matching the brief's expectation ("the `p1b_`
dirs are up to date, so `make -n` prints only the run line"). Saved at
`$TMPDIR/p1c_cmd_before_{off_ps0,off_ps1,column_ps0,column_ps1,span_ps0,span_ps1}.txt`
(`$TMPDIR` = `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp`). Not consumed further
here (that's Step 6/7's job).

## Step 2/3: `test_tools.py` `ArtifactDiff` + `artifact_diff.py --map`

Added `class ArtifactDiff` (verbatim from the brief) after `class ArmCounts` in
`19-ctrl-multicast-bench/tools/test_tools.py`.

RED check (`git stash` on `artifact_diff.py` only, so the tests ran against the old
`main` unmodified): both new tests FAILED as predicted --
- `test_map_compares_a_renamed_artifact_by_content`: old `main` reads `--map` as
  the old-dir positional arg, so it looked for elves under a `--map` directory and
  the comparison mismatched (`(1, 'no .elf in new dir') != (0, 'identical')`).
- `test_map_still_reports_a_content_change`: same cause, output was
  `'no .elf in new dir'` instead of matching `^bin `.

Then `git stash pop` restored the `--map` implementation (added `import argparse`,
header comment, `renamed()`, and the new `main()` verbatim from the brief) and both
tests went GREEN.

## Step 4: the `_ser` tag

`18-reconfig-scaling/Makefile` `:135-140`/`:146`: `par_tag` renamed `ser_tag`
(condition unchanged: `PARALLEL=0` + `METHOD=ctrlpkt` -> `_ser`, was `_par`), comment
replaced verbatim per the brief. `elf_tag` line updated to
`$(tag)$(ser_tag)$(bw_tag)$(mcast_tag)$(sort_tag)`.

Task B's `sort_tag` (commit `0c7b6f0ac`) is unaffected: its own condition
(`METHOD=ctrlpkt`, `PARALLEL=0`, `CTRL_MCAST=off`, `SORT=on`) is untouched, and it
stays appended last in `elf_tag`, same position as before. The brief's Step 4 text is
silent on `sort_tag` (it only shows `elf_tag := $(tag)$(par_tag)$(bw_tag)$(mcast_tag)`
in the interfaces section, one line short of the live file, which already carries
`$(sort_tag)` from Task B) -- so per the task instruction, I kept `sort_tag` appended
after the new `ser_tag`, unchanged order. Net effect: the sorted-serial arm becomes
`..._ser_sort` (previously `..._par_sort`). Confirmed no other rung's Makefile
references `par_tag` (grep: only rung 15's independent, untouched `par_tag`/`elf_tag`
matched, plus the plan doc's own text).

## Step 5: the campaign driver

`common/common.mk`:
- `aiecc_flags := --no-progress$(if $(AIECC_JOBS), -j $(AIECC_JOBS))` + the
  `AIECC_JOBS=N` comment, verbatim. Unset, `aiecc_flags` text is unchanged
  (`--no-progress`), so no rung's flag stamp moves.
- `fullsweep`'s loop body: `make ... run` output now redirected to
  `$(BUILDDIR)/fullsweep_run_$(VAR)_$$v.log`, then `grep METRICS` reads that file
  (device command never piped).

`18-reconfig-scaling/run_campaign.sh`:
- preconditions line -> points at `tmp/env.sh`;
- `JOBS` comment rewritten for `AIECC_JOBS`;
- `OUT` default moved after the arg-parsing loop and rewritten as
  `${OUT:-${TMPDIR:?...}/r18_campaign}`;
- health gate: `xrt-smi validate --run gemm` output redirected to
  `"$OUT/health_validate.log"`, then `grep -q PASSED` reads that file (no pipe);
- sweep body: `make ... fullsweep` output redirected to `"$f.log"`, then the summary
  header + `grep -E "METRICS|SIZES" "$f.log"` written to `"$f"`, then `cat "$f"` (no
  pipe on the device-driving `make` invocation; `cat` is off the critical device path).

Offline stub-`xrt-smi` test (brief's Step 5 block, no real device involved):
```
syntax rc=0
pass rc=0 1
fail rc=1
no-TMPDIR rc=1
OUT-arg rc=0
```
Final `grep -n 'xrt-smi.*|\|run.*| *grep\|aiecc_flags='` over `run_campaign.sh` and
`../common/common.mk` printed nothing, confirming no piped device command and no
leftover `aiecc_flags=` override. Verified `$TMPDIR/p1c_rc_{pass,fail,out}/` hold only
`health_validate.log` (from the stub) -- no build directories, no `test.exe` was
invoked, and `git status` on `18-reconfig-scaling/` showed no stray files from the
test. `no-TMPDIR` failed for the right reason: `run_campaign.sh: line 39: TMPDIR: set
TMPDIR (source tmp/env.sh) or pass OUT=<dir>`.

## Tools suite

`cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`
-> `Ran 173 tests ... OK` (T0=171 + 2 new `ArtifactDiff` tests). Re-ran after
`pre-commit`'s `black` reformatting (2 files, whitespace/line-wrap only) -- still
173 OK.

## Commit

`pre-commit run --hook-stage pre-push --files <the 5 changed files>`: `black`
reformatted `artifact_diff.py` and `test_tools.py` (wrapping only, no content change,
tests reconfirmed green after); every other hook Passed/Skipped.

Committed `828bb706f`, subject only, no trailer:
```
reconfig: rung 18 -- the serial arm is tagged _ser; run_campaign and fullsweep never pipe a device command
```
Files: `18-reconfig-scaling/Makefile`, `18-reconfig-scaling/run_campaign.sh`,
`19-ctrl-multicast-bench/tools/artifact_diff.py`,
`19-ctrl-multicast-bench/tools/test_tools.py`, `common/common.mk`. README (Step 8) and
ledger were intentionally left untouched -- not part of this code-only pass.

## Concerns

- `sort_tag` ordering after `ser_tag`: the brief text for Step 4's `elf_tag` line is
  one token short of the live Makefile (missing `$(sort_tag)`, added by Task B after
  the brief's baseline). I kept it appended last, per the task instruction's fallback
  rule; flagging for reviewer confirmation.
- Steps 6-9 (build 6 rung-18 arms, `artifact_diff.py --map _n16_par=_n16_ser`
  identity, gate, detached device run, README/ledger) are unstarted by design -- the
  `..._ser*.elf` names and the `_ser_sort` name have not yet been produced/verified on
  disk; that is the next agent's job.
