# Task 8 report: G3 support (stream_diff, image diff / FG3d, FT5 seed cross-check)

Status: DONE. Commit dfa599fbb `reconfig: stream_diff and sync_sat image diff / seed check -- G3's offline obligations (FT5, FG3d)` (BASE 392e79c3b).

## Implemented
- `$T/stream_diff.py` (new): brief code verbatim, plus two additions. First, an input error (an unloadable build, SystemExit or OSError) makes the CLI exit 2. Second, `identity` raises (so exit 2) when the two runlists' entry names differ. Before this change, `zip` silently truncated a shorter runlist.
- `$T/sync_sat.py`:
  - `Diff` namedtuple.
  - `seed_check` works as the brief designs it:
    - no seed and not required: [];
    - no seed and required: SEED-ABSENT, which is RED so the CLI exits 1;
    - seed present: SEED-NO-RECORD or SEED-MISMATCH under each record's mask.
  - `image_diff` is the brief's code, except the runlist-length check happens up front.
  - `g3_diffs_ok` is the brief's, with one stricter condition: the diff's key must be on a shim tile. It was already covered by the MUX_CONFIG name.
  - `image_diff_main`: exits 0 on OK and 1 on BAD. It exits 2 when `image_diff` raises SystemExit (the runlists differ, or the streams do not align as removal-only).
  - `main`'s load guard now also catches OSError, so a missing directory or file under `--diff` exits 2 instead of printing a traceback.
  - The module docstring now describes FT5 and `--diff` as they actually work. The interim "not implemented" text is removed.
- `$T/test_sync_sat.py`:
  - Removed the interim stub tests: `test_seed_check_present_is_not_implemented`, `test_seed_check_required_but_absent_refuses` and `test_cli_diff_not_implemented`.
  - Added `Check.test_seed_check_required_but_absent_is_red`, which checks `seed_check` and `check()` both give SEED-ABSENT.
  - Added the `G3Support` class, containing:
    - the brief's 5 tests;
    - image-diff plants on a payload write and on an overlay record;
    - `test_stream_diff_cli_self_passes`;
    - `test_cli_seed_required_absent_exits_red` (exit 1);
    - `test_cli_diff_self_ok` (exit 0, last line `IMAGE-DIFF: 0 field(s); G3-CLASS: OK`);
    - `test_cli_diff_bad_exits_1` (image_diff mocked to return a trunk diff);
    - `test_cli_diff_input_errors_exit_2` (an empty directory as the new build, and an image_diff that raises SystemExit).

## RED / GREEN evidence
Suite: `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`
- Baseline at BASE: `Ran 160 tests ... OK`.
- Step 2, tests written and no module yet: `ModuleNotFoundError: No module named 'stream_diff'`.
- Ruling 2, with `image_diff` stubbed to `return []`: `FAILED (failures=2)`. The failures were `test_image_diff_names_a_planted_overlay_record` and `test_image_diff_names_a_planted_payload_write`. The self-diff test passed on the stub, as expected.
  - Payload plant: in the new build, one shim Mux_Config payload write goes from 0x4400 to 0x4000. The test asserts a Diff on (col,0) MUX_CONFIG with field SOUTH3, and G3-CLASS BAD.
  - Overlay plant: an appended overlay CDO MW record on shim 0 Demux_Config SOUTH2. The test asserts a Diff on DEMUX_CONFIG SOUTH2 whose first point is in init, and G3-CLASS BAD.
- GREEN: `Ran 170 tests in 12.7s OK`. The arithmetic is 160 − 3 + 13 = 170. The brief's "T0 + 43" was counted against an older baseline.
- FG3d classifier: `test_fg3d_classifier` asserts OK on a stale SOUTH7 data bit. It asserts BAD on a trunk (SOUTH3) diff, a Demux diff, and a cleared data bit.
- FT5: `test_ft5_seed_cross_check` asserts RED on a planted mismatch (SEED-MISMATCH), a seed with no record (SEED-NO-RECORD), and required but absent (SEED-ABSENT).

## Smoke (read-only on the c0 baselines; `git status` shows nothing written there)
| build | stream_diff self | wall | `--diff` self | wall |
|---|---|---|---|---|
| 17 c0_r17_c2_span_ps1 | 1 entry, removed=0 predicted=0 pushes_dropped=0 chains_emptied=0 overlay_only=0, IDENTITY: PASS, rc 0 | 0.05 s | IMAGE-DIFF: 0 field(s); G3-CLASS: OK, rc 0 | 1.3 s |
| 20 c0_r20_span_ps1 (union.prj) | 12 entries, all 0 / bad=None, IDENTITY: PASS, rc 0 | 0.27 s | IMAGE-DIFF: 0 field(s); G3-CLASS: OK, rc 0 | 37.8 s |

## pre-commit
`pre-commit run --hook-stage pre-push --files` on the three files: black, whitespace, REUSE and copyright all Passed. The first run applied black formatting; the suite was re-run afterwards and is still 170 OK.

## Self-review / concerns
- The committed text has no task or review IDs. FT5 and FG3d are spec failure-test IDs, and the file already used IDs of that kind.
- Exit-code choice: a pair that cannot be diffed (the streams do not align, or the runlists differ) exits 2, not 1. `--diff` therefore reports the outcome only for a pair that can be diffed; `stream_diff.py` is the gate for alignment. Any non-zero exit fails a gate.
- `--diff` on r20 takes about 38 s: per entry, both walkers run twice, dry then real. This is acceptable for an offline gate and was not optimised.
- `stream_diff` still counts `overlay_only` once, on the last row, as the brief specifies.
- Coverage limits:
  - The smoke only covers self pairs. No G3 build exists yet, so on real builds the removable predicate, `predicted_removed` and the seed path run only in unit tests.
  - c0 builds have no tagged shim-mux connects, so predicted=0 there.

---

# Fix round 1

Commit c2b565864 `reconfig: sync_sat/stream_diff -- seed covers every overlay column; removal per column, never zero` (FIX_BASE dfa599fbb).

## Changes
- **Important: the seed now has to cover every overlay column.**
  - `seed_check` emits SEED-NO-ENTRY for every overlay CDO shim Mux_Config record that has no seed entry.
  - `stream_diff.overlay_only` raises SystemExit on a shim Mux_Config payload write whose column has no seed entry, instead of counting 0.
  - In the CLI both routes end in a non-zero exit: `stream_diff` catches SystemExit and exits 2, and SEED-NO-ENTRY is RED so `sync_sat` exits 1.
- **Minor 1: a zero write is never overlay-only.** A new helper, `_overlay_only_value(v, s)`, requires three things: v is non-zero, v shares a bit with s (`v & s`), and v has no bit outside s (`!(v & ~s)`). `overlay_only_pred`, `removable_for` and `overlay_only` all use it.
- **Minor 2: the removal decision is made per column.**
  - The signature is now `removable_for(seed, entry, pkts)`. It maps each base packet's word offset to the columns that the entry's control-push writes deliver it to, using `w.pkt` and only row-0 Mux_Config writes.
  - A packet is removable only if the value is overlay-only under the seed of every one of those columns.
  - A packet that maps to no column, or to a column with no seed entry, is not removable (fails closed).
  - Callers pass the base entry and its packets: `identity` passes `(nm.seed, be, b)` and `image_diff` passes `(new.seed, eb, bp)`.
- **Minor 4: the two comments black had misplaced.** `ctl` is now a module-level `def _ctl(e)` with no noqa, and the whole-runlist comment sits on its own line.
- The module and function docstrings are updated to match.

## Tests (new class `G3SeedAndRemoval`, plus an FT5 test adjustment)
- **Changed in `test_ft5_seed_cross_check`:** its MISMATCH and NO-RECORD cases now seed both overlay columns. That way each case still produces only its own rule, now that a seed missing a column is RED.
- **New tests:**
  - `test_seed_missing_an_overlay_column_is_red`: a complete seed gives []; dropping column 1 gives exactly SEED-NO-ENTRY, naming (1,0,0x1f000).
  - `test_overlay_only_refuses_a_mux_write_in_an_unseeded_column`: a write to an unseeded column raises "no seed entry"; once that column is seeded it counts 1.
  - `test_zero_mux_write_is_never_overlay_only`: the predicate rejects a zero write, `overlay_only` counts 0, and `removable_for` returns False; a 0x400 write is still accepted.
  - `test_removal_is_per_column`: seed col0=0x4400 and col1=0x400, with packets [col0 0x4400, col1 0x4400, unmapped 0x400]. The expected result is [True, False, False], and all False when there is no seed.
  - `test_image_diff_across_a_removed_overlay_packet` (Minor 3):
    - A synthetic pair where the new build drops the base's middle 0x400 mux packet, so the new-to-base mapping is not the identity: new 1 maps to base 2.
    - `entry_words` is mocked consistently with the models.
    - The Diff list must be exactly [(0,0) MUX_CONFIG SOUTH7 {0} -> {0x4000}], and `g3_diffs_ok` must be OK.
  - `test_image_diff_refuses_a_dropped_data_mux_write`: the new build drops the 0x4400 data write instead. `image_diff` raises "streams do not align" and `image_diff_main` exits 2.

## RED evidence, before the fix, at dfa599fbb plus the new tests
`Ran 176 tests ... FAILED (failures=3, errors=1)`:
- `test_seed_missing_an_overlay_column_is_red`: `[] != ['SEED-NO-ENTRY']`
- `test_overlay_only_refuses_a_mux_write_in_an_unseeded_column`: `SystemExit not raised`
- `test_zero_mux_write_is_never_overlay_only`: `True is not false`, meaning the predicate accepted the zero write.
- `test_removal_is_per_column`: a TypeError from the new signature. The union behaviour itself was shown directly on the old `removable_for`: seed {col0: 0x4400, col1: 0x400} gives `[True, True, True]`, where [True, False, False] is required.
- The two synthetic `image_diff` tests passed on the old code. They are coverage for the non-identity mapping and for exit 2, not fixes.

## GREEN
- Tools suite: `Ran 176 tests in 12.7 s OK`, both before and after black. That is 170 + 6 new.
- pre-commit: black reformatted `sync_sat.py` and `test_sync_sat.py` on the first run and passed on the second. The other hooks pass. I checked the diff for trailing comments black had moved onto closing brackets: none.
- Smokes (self pairs; the c0 builds are unchanged):
  - c0_r17_c2_span_ps1: `stream_diff` gives IDENTITY: PASS (1 entry, all counts 0, 0.05 s). `--diff` gives 0 fields, G3-CLASS OK, rc 0, 1.3 s.
  - c0_r20_span_ps1: `stream_diff` gives IDENTITY: PASS (12 entries, all counts 0, 0.28 s). `--diff` gives 0 fields, G3-CLASS OK, rc 0, 37.6 s.

## Concerns
- `removable_for` treats a multicast mux packet as removable only when it is overlay-only in every column it lands on. That is conservative: a packet that is overlay-only in one column but carries data bits in another stays in the stream.
- Still no G3 build exists to exercise these paths on real hardware output; they are unit-tested only.
