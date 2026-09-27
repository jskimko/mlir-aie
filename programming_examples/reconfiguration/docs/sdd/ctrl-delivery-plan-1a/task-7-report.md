# Task 7 report: host/payload overlap report (FT7) and the `sync_sat.py` CLI

Status: DONE_WITH_CONCERNS (see "Concerns" -- llama's per-arm counts are recorded, not relaxed; nothing here is a
gate failure).

## What was implemented

`$T = programming_examples/reconfiguration/19-ctrl-multicast-bench/tools`.

### `$T/sync_sat.py`

- `overlap_report(model)`: pass-0-only walk of `sequence(model)` collecting, per control push, the (col, row,
  offset) its payload writes land on and the push's `at` index; a later `HostWrite` to the same address is an
  overlap row `(entry, col, row, offset, host kind, push op index)`. Per controller ruling 4, a run-time
  (unknown-value) host write is **not** filtered out just because its value cannot be read -- the address match
  alone is enough -- and its `kind` is suffixed `(unknown)` so the CLI/tsv output marks it distinctly (e.g.
  `UPDREG(unknown)`; every unknown `HostWrite` in this model already carries `kind="UPDREG"`, so the marker is
  belt-and-suspenders for any future unknown-kind write).
- `seed_check(model, required=False)`: per controller ruling 2, returns `[]` only when `model.seed is None`
  (pre-G3 builds carry no `ctrl_pkt_overlay_seed.json`); a build that *does* carry a seed file raises
  `SystemExit("sync_sat: the seed cross-check (FT5) is not implemented")` -- a post-G3 build can never pass
  silently. No task/review IDs in the message or docstring.
- `check(model, rules="both", seed_required=False, trace=())`: brief's shape, plus controller ruling 1 --
  `red += walk_problems(model)` right after the token layer, before the four `MODELS` register-layer passes and
  `seed_check`.
- `main(argv=None)`: the brief's CLI verbatim, except:
  - the summary line gained `unknown_words=<n>` (ruling 3) between `tokenless_ctrl_ordered` and `overlap`;
  - `image_diff_main(base, new)` prints `"sync_sat: the image diff (--diff) is not implemented"` to stderr and
    `raise SystemExit(2)` (ruling 2: exit code 2, not the default 1 a bare `raise SystemExit("...")` would give).
- `token_layer` gained one counter: `stats["unknown_words"]` incremented (on the steady-state pass, `pas == 1`,
  same convention as `tokenless_data`/`tokenless_ctrl_ordered`) for every host push whose `Push.unknown_words` is
  non-empty -- the run-time data-plane BD words `sync_model` records rather than refuses are now visible in the
  CLI's own output, per ruling 3. The brief's `tokenless_data` / `tokenless_data_unclosed` counters (the "MM2S1
  subset" ruling 3 also asks for) were already in the brief's summary line and needed no change.
- `import argparse` and `import sync_model` moved into the module's top import block (brief's Step 3 note; no late
  imports for pre-commit's linters).
- Module docstring gained one paragraph describing the overlap report and the seed/`--diff` refusals, in the
  file's existing style (no task/review IDs, current-state prose only).

### `$T/test_sync_sat.py`

Eight new tests, in two new classes (`Overlap`, `Check`) after the existing `Hops` class:

- `Overlap.test_ft7_softmax_lock4` -- the brief's FT7 test verbatim (llama `ctrlpkt_parallel`, `op9_Softmax_*`):
  asserts `overlap_report` lists lock 4 (0x21F040, i.e. tile-local `(0, 2, 0x1f040)`), then plants the host writes
  to that address away and asserts it disappears.
- `Overlap.test_overlap_marks_a_run_time_unknown_host_write` -- a synthetic entry with a control push writing lock
  4 and a later run-time (`unknown=True`) `HostWrite` to the same address: asserts the row is still listed and its
  `kind` contains `"unknown"` (ruling 4).
- `Overlap.test_cli_green_on_fixture` -- the brief's CLI smoke test verbatim (`sync_sat.py` on `r17("column")`):
  rc 0, `"sync_sat: GREEN"`, `"seed=absent"`.
- `Check.test_check_includes_walk_problems` -- controller ruling 1's required test: a synthetic entry with
  `problems` set, run through `check()` (not `walk_problems()` directly), asserts `"WALK"` is among the returned
  rules.
- `Check.test_seed_check_absent_is_green` / `test_seed_check_present_is_not_implemented` -- direct unit tests of
  ruling 2's two branches.
- `Check.test_unknown_words_counted_in_stats` -- a synthetic host push with `unknown_words=((0, 1),)`; asserts
  `token_layer`'s stats counter is 1.
- `Check.test_cli_diff_not_implemented` -- `sync_sat.main([prj, "--diff", prj])` raises `SystemExit` with
  `.code == 2`.

### `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`

Per controller ruling 5 (there is no tools *table*, only the bullet list under "Correctness instruments in
`tools/`"), added five bullets in that list's existing style, after `router_diff.py` and before `test_tools.py`:
`txn_decode.py`, `cdo_decode.py`, `regmap.py`, `sync_model.py` (each: what it does, "No CLI; a library for ..."),
and `sync_sat.py <prj> [--entries ...] ...` (its full CLI signature, what its three layers check, exit codes, and
that `--diff`/a-post-G3 seed cross-check are refused rather than silently passed).

## Evidence

### Unit/fixture suite

```
cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
----------------------------------------------------------------------
Ran 158 tests in 6.984s

OK
```

158 total (8 new for this task; `git diff` on `test_sync_sat.py` shows exactly 8 new `def test_` lines). All pass,
including the two artifact tests that read the real llama `ctrlpkt_parallel` build (`test_ft7_softmax_lock4`,
which is also the FT7 falsifier itself) and the real `r17("column")` fixture (`test_cli_green_on_fixture`,
`test_cli_diff_not_implemented`).

### pre-commit

```
pre-commit run --hook-stage pre-push --files <the three changed files>
```

First run: `black` reformatted `test_sync_sat.py` (auto-fix, files were modified). Second run: all hooks
`Passed`/`Skipped`, no further changes. Suite re-run after the reformat: still 158/158 OK.

### Step 4: llama `ctrlpkt_parallel` CLI run (FT7 checkpoint items)

Run in the background per the controller ruling (redirected, `/usr/bin/time -v`, no foreground wait past 10 min):

```
cd $T
/usr/bin/time -v python3 sync_sat.py $TMPDIR/llama_run/build_elf/ctrlpkt_parallel/fused_op_fused.mlir.d \
  --overlap $TMPDIR/c7_llama_overlap.tsv > $TMPDIR/c7_llama_ss.log 2> $TMPDIR/c7_llama_time.log
```

Last line of `$TMPDIR/c7_llama_ss.log`:

```
sync_sat: GREEN entries=322 findings=0 tokenless_data=4706 tokenless_data_unclosed=2393 tokenless_ctrl_ordered=0 unknown_words=32 overlap=2 seed=absent
```

Timing/memory (`$TMPDIR/c7_llama_time.log`):

```
Elapsed (wall clock) time (h:mm:ss or m:ss): 3:01.45
Maximum resident set size (kbytes): 302872
```

3m01s / ~296 MB -- well under the brief's 60 min / 32 GB profiling trigger.

**Brief's Expected items, checked:**
- `tokenless_data=4706`, `tokenless_data_unclosed=2393` -- matches the spec's own recorded llama figures exactly
  (ctrl-delivery-cleanup-spec.md line 107: "4706 token-less pushes per token, 2393 of them MM2S1 pushes with no
  later awaited push on their queue").
- `seed=absent` -- llama's `.prj` (a pre-G3-equivalent build for this checkpoint) carries no
  `ctrl_pkt_overlay_seed.json`; `seed_check` returned `[]` without raising.
- FT7 (op9_Softmax lock 4, 0x21F040, in the overlap report): confirmed. `$TMPDIR/c7_llama_overlap.tsv` has 32 rows,
  all `(0, 2, 0x1f040)` or `(0, 2, 0x1f050)` -- lock 4 and lock 5 -- across the 16 `op9_Softmax_*` entries in this
  runlist (`_9`, `_29`, ... `_309`), every row `kind=W` (an ordinary host write, not a run-time UPDATE_REG here),
  each `at` index 8. `overlap=2` in the summary line is `len({(col,row,offset)})` = the two distinct addresses
  (lock 4, lock 5) -- matches. `unknown_words=32`: llama's real RTP-handshake data pushes do carry run-time-set
  data-plane BD words (buffer address / dims-strides), now visible in the CLI's own output rather than only
  inferable from `sync_model`'s internals.
- `findings=0` (GREEN): no RED on this llama arm. Per the controller ruling ("any RED on llama is a finding:
  report, don't relax"), there is none to report -- this is not a relaxation, the tool found nothing red on this
  arm at the checkpoint. (The spec elsewhere records the Softmax overlap itself as a live, scoped-in-writing
  FT4b-x race-class instance under the host-MMIO rule, not a `sync_sat.py` RED -- this run agrees: the overlap
  report lists the instance, and no register-layer/token-layer rule fires red on it.)

## Files changed

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sync_sat.py`
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py`
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`

## Self-review

- Checked `overlap_report`'s docstring/interface against the brief: unchanged shape `(entry, col, row, offset,
  host kind, push op index)`, pass 0 only, one token -- confirmed by reading the loop.
- Checked no comment or docstring added in this task names a task or review ID (`grep -n "Task\|review " sync_sat.py
  test_sync_sat.py` -- no hits).
- Checked the `--diff` exit-code requirement concretely: `raise SystemExit("string")` alone gives exit status 1
  (Python prints the string and exits 1), not 2 -- so `image_diff_main` prints to stderr itself and raises
  `SystemExit(2)` with a bare int code instead, and the new test asserts `.code == 2` directly (not just that some
  `SystemExit` was raised).
- Verified `require_known` already guarantees a *control* push's `unknown_words` is always empty (it raises before
  a push is marked `.control = True` if any of its BDs are unknown), so `stats["unknown_words"]` in `token_layer`
  needs no `p.control` guard -- it is a no-op for control pushes by construction, confirmed by reading
  `sync_model.load_entry`'s call order rather than assumed.
- Re-ran the full fixture suite after `pre-commit`'s `black` auto-fix, not just before it.
- Did not touch `sync_model.py`, `regmap.py`, `txn_decode.py`, `cdo_decode.py`, or any other task's files; `git
  diff --stat` on the three touched files shows only the intended additions (218 insertions, 1 deletion -- the
  deletion is the brief's old placeholder `__main__` line).

## Concerns

- None that are RED. The one thing worth the controller's attention: llama's `unknown_words=32` and
  `tokenless_data_unclosed=2393` are large steady-state counts that are *reported, not gated* by this tool (per
  the spec's own scope table) -- they are visible now in the CLI's own output for the first time, which was the
  point of ruling 3, but nothing in this task's scope evaluates whether that count should shrink.
- `seed_check`'s `required` parameter and `--seed-required` CLI flag are accepted but currently inert (the ruling
  only specified the absent/present branches); wiring a "no seed but required" refusal is seed-cross-check
  territory this task was explicitly told not to build.

## Fix round 1

Review found one plan-mandated issue and two minor ones; controller rulings and the fix:

1. **Overlap contract vs. epoch boundary (plan-mandated).** `overlap_report` compares raw event index
   (`written[a] < x.at`), not the epoch boundary (a chain's own drain): a host write between a control push and
   its own drain -- same epoch -- was also reported, not only a write in a strictly earlier epoch as the spec's
   prose says. Controller ruling: keep the event-order semantics (a same-epoch race is at least as unordered as
   the spec's earlier-epoch case, so the list is a conservative superset and the report informs rather than
   gates) and correct the *stated* contract instead. Updated the module docstring, `overlap_report`'s own
   docstring, and the README `sync_sat.py` bullet to say "a payload write earlier in the same entry, at the same
   or an earlier epoch -- event order, a conservative superset of the spec's 'earlier epoch' list". Added
   `Overlap.test_overlap_lists_a_same_epoch_host_write_too`: a host write between a control push and its own
   drain (`npu.sync`) is asserted listed.
2. **`--seed-required` given meaning.** `seed_check(model, required=True)` now refuses (prints to stderr, `raise
   SystemExit(2)`) when `model.seed is None`, instead of silently returning `[]`. Added
   `Check.test_seed_check_required_but_absent_refuses`.
3. **Exit-code asymmetry fixed.** The seed-present "not implemented" refusal now also `raise SystemExit(2)` (was a
   bare `raise SystemExit("message")`, which exits 1 when uncaught at the top level) -- consistent with `--diff`'s
   exit 2. Since the message is no longer part of the exception's `.code` (an int can't carry text), the refusal
   message is printed to stderr directly instead (same pattern `image_diff_main` already used), and
   `test_seed_check_present_is_not_implemented` now asserts `ctx.exception.code == 2` rather than matching text
   in the exception via `assertRaisesRegex`.

Evidence: `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools` -> 160
tests, OK (2 new: the same-epoch overlap test, the required-but-absent seed test). `pre-commit run --hook-stage
pre-push --files <the three files>`: `black` reformatted both `.py` files on the first run (auto-fix), all hooks
`Passed`/`Skipped` on the second; suite re-run after the reformat, still 160/160 OK. No llama rerun (not required
for this round; the overlap-report and seed-check changes don't touch what the llama checkpoint in the base
report already exercised, and the contract fix is documentation-only for that code path).

Commit: `392e79c3b` "reconfig: sync_sat -- overlap contract stated as same-or-earlier epoch; --seed-required
refuses when absent" (3 files, 56 insertions, 16 deletions).

Files touched (same three as the base task): `tools/sync_sat.py`, `tools/test_sync_sat.py`, `README.md`.
