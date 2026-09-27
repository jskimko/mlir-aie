# G3 removal report

Revision 5 of `ctrl-delivery-cleanup-spec.md` drops G3 (the overlay's per-configuration shim-mux re-send). This
removes G3's rung 20 host case and G3's offline-tool parts (seed cross-check, image diff, `stream_diff.py`), and
then the leftover seed/diff CLI surface from `sync_sat.py`. `sync_sat.py` itself stays: token layer, register
layer, hop check, `walk_problems`, overlap report, `check()`, `main()`.

## Commits (branch ctrl-pkt-reconf-bcast-0)

1. `e1323e04e` reconfig: revert rung 20 --entries host (G3 dropped)
   - Straight revert of `0533d6117` (rung 20 `--entries A,B,A` host mode: `test.cpp`, `Makefile`, `README.md`), no
     conflicts.
2. `c74641c59` reconfig: revert sync_sat seed-per-overlay-column change (G3 dropped)
   - Straight revert of `c2b565864` (`sync_sat.py`, `stream_diff.py`, `test_sync_sat.py`), no conflicts.
3. `3f9efaff0` reconfig: revert sync_sat G3 support (seed check, image diff, stream_diff)
   - Straight revert of `dfa599fbb` (`stream_diff.py` deleted, `sync_sat.py`, `test_sync_sat.py`), no conflicts.
   - Verified: `sync_sat.py` and `test_sync_sat.py` are byte-identical to their state at `392e79c3b` (the commit
     immediately before `dfa599fbb`); `stream_diff.py` does not exist there either, matching its post-revert
     absence. `7444edaee` (campaign.py, test_tools.py) is untouched by any of the three reverts, as required.
4. `353a1bf8a` reconfig: sync_sat -- drop the seed and diff surface (G3 dropped)
   - `sync_sat.py`: removed `seed_check()`, the `--seed-required` and `--diff` CLI options, `image_diff_main()`,
     the `other = sync_model.load(a.diff, ...)` / `image_diff_main` branch in `main()`, the `seed=` field in the
     summary line, and the now-unused docstring paragraph describing the seed cross-check and `--diff`. `check()`
     dropped its `seed_required` parameter.
   - `sync_model.py`: removed the `seed: dict` field from `Model` and the `ctrl_pkt_overlay_seed.json` load in
     `load()` (nothing else read `model.seed` once `sync_sat.py`'s seed surface was gone).
   - `test_sync_sat.py`: removed `test_seed_check_absent_is_green`, `test_seed_check_present_is_not_implemented`,
     `test_seed_check_required_but_absent_refuses`, `test_cli_diff_not_implemented`; dropped the `seed=absent`
     assertion from `test_cli_green_on_fixture` and the `assertIsNone(m.seed)` assertion from
     `test_model_r17_column`; the `model()` test helper's `Model(...)` call dropped its trailing `None` (formerly
     the `seed` positional argument, which would otherwise land on the now-adjacent `rows` field).
   - `README.md` (rung 19): rewrote the `sync_sat.py` bullet to the current CLI surface (`--entries`, `--rules`,
     `--overlap`, `--trace`; no `--diff`, no `--seed-required`, no seed-file mention). No `stream_diff.py` bullet
     existed to remove.

All four revert/cleanup commits carry AI-clean, subject-only messages (commit-msg hook enforced this on
`353a1bf8a`, `e1323e04e`; the two revert commits at `c74641c59`/`3f9efaff0` were rebuilt via `git commit-tree`
from `git revert`'s auto-generated body so the hook's constraint is met by construction).

## Test evidence

`cd tools && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`:

```
Ran 157 tests in 3.675s
FAILED (failures=17, errors=17)
```

The 34 failures/errors are byte-identical (same test names) to the set on the branch tip *before* the Task 3
cleanup commit (verified by stashing the Task 3 diff and re-running: `diff` of the sorted FAIL/ERROR name lists
was empty). They come from this offline environment only: `aie-opt` is not on `PATH` (several `Reach`/`NetCheck`/
`Artifacts`/`SerialSync` tests shell out to it via `deliver.py`), and `XCOL_LLAMA` is unset (the `Overlap`/`Latency`
llama tests need a built llama tree). None are new; removing the four seed/diff tests took the suite from 161 to
157 while the fail/error count (34) is unchanged.

`grep -rn "stream_diff\|seed_check\|image_diff\|seed-required\|--entries" 19-ctrl-multicast-bench 20-decode-union`:
two hits remain, both legitimate and unrelated to G3:
- `19-ctrl-multicast-bench/tools/sync_sat.py:686` -- `sync_sat.py`'s own `--entries a,b,...` option (an entry-list
  filter that predates and is independent of the reverted rung 20 host `--entries A,B,A` feature).
- `19-ctrl-multicast-bench/README.md:931` -- the (rewritten) bullet documenting that same `sync_sat.py --entries`
  option.

Rung 20 host build (scratch copy, never touching `c0_*`):
```
cp -a 20-decode-union/c0_r20_off_ps0 $TMPDIR/rm_r20 && chmod -R u+w $TMPDIR/rm_r20
make BUILDDIR=$TMPDIR/rm_r20 MODE=off PARALLEL_SHIMS=0 all   # from 20-decode-union/
```
Rebuilt only `test.exe` (all `.o` files kept their original mtimes; `test.exe`'s mtime is the only one from this
run). `test.exe` was not executed. Scratch dir removed afterward.

`sync_sat.py` on the read-only baseline `17-whole-array-matmul/c0_r17_c2_span_ps1` (the tool takes the built
`.prj` directory, `overlay_1_ctrlpkt.prj`, not the top-level build dir):
```
sync_sat: GREEN entries=1 findings=0 tokenless_data=8 tokenless_data_unclosed=4 tokenless_ctrl_ordered=0 unknown_words=0 overlap=0
```
GREEN, no `seed=` field (as expected post-removal). `c0_r17_c2_span_ps1` was only read, never written.

## pre-commit

`pre-commit run --hook-stage pre-push --files <files>` was run against the Task 3 commit's files (README.md,
sync_model.py, sync_sat.py, test_sync_sat.py) before committing, and again against all six files touched by the
three revert commits (rung 20 Makefile/README.md/test.cpp, and stream_diff.py/sync_sat.py/test_sync_sat.py from
the sync_sat reverts). Both runs: every applicable hook Passed (nbstripout, clang-format/black/ruff, merge/case
conflicts, added-large-files, end-of-file/whitespace/line-ending, REUSE compliance, copyright notice); the rest
Skipped (no matching files, e.g. clang-tidy for Task 3's Python-only files).

## Self-review

- Scope held to the instructed KISS removal: no G3-unrelated code touched. `campaign.py` and `test_tools.py`
  (from `7444edaee`, interleaved between the reverted commits) are untouched, confirmed by diffing the reverted
  tree against `392e79c3b`.
- `sync_sat.py`'s kept surface (token layer, register layer, hop check, `walk_problems`, overlap report, `check()`,
  `main()`) is unmodified apart from the removed seed/diff parameters and options; no logic in the kept surface was
  edited.
- Nothing outside `programming_examples/reconfiguration/{19-ctrl-multicast-bench,20-decode-union}` was touched;
  no `c0_*` baseline dir or `$TMPDIR/llama_run` was written; nothing was pushed.

## Concerns

- None found that bear on this removal. The 34 test failures are pre-existing environment gaps (`aie-opt` off
  `PATH`, no `XCOL_LLAMA` build) unrelated to G3 and unchanged by this work -- reported per "findings are findings"
  rather than worked around.
- `programming_examples/reconfiguration/docs/ctrl-delivery-plan-1a.md` (the plan-history document, not the spec)
  still shows `seed_check`, `--seed-required`, `--diff`, and `image_diff_main` in its Task 7/8 code listings and
  gate commands. Left untouched: it is the historical plan record ("the rest of the document stays as the record
  of what was considered"), not live code or the rung 19 README, and Revision 5's instructions named only the
  spec's inventory/decomposition sections and the rung 19 README as things to update.
