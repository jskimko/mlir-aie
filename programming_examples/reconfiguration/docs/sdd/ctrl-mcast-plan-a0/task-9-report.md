# Task 9 report: A0 gate calculator, `gate.py`

## Starting state

An untracked draft of `gate.py` was already present (left by a prior implementer cut off by
an outage). `test_tools.py` was untouched, nothing was committed, no report existed. I treated
the draft as unreviewed and verified it line by line against the spec, the brief and Ruling 5
before deciding whether to keep or rewrite it.

## What I did

1. Read the brief (`task-9-brief.md`), `constraints.md`, and the spec's "Gate (pre-registered)"
   subsection (`programming_examples/reconfiguration/docs/ctrl-mcast-cost-model-spec.md`, under
   "## A0: scout", lines ~127-181), including the "Width" paragraph the ruling cites.
2. Read the draft `gate.py` in full and checked every clause against the spec/ruling:
   - check order (`median_control_ok` -> `all_classes_present` -> `admissible` ->
     proxied-representativeness -> interval) -- matches the brief's Step 3 exactly.
   - `admissible=False` branching on whether any class is `proxied` (`no_admissible_arm` vs
     `not_deliverable_for_union`) -- matches the spec's "No admissible multicast arm" bullet.
   - proxied representativeness (`payload_band_ok` or `share_28ms_check` false ->
     `proxies_misrepresent`) -- matches "either side" in the spec.
   - **the interval formula already implemented Ruling 5's corrected denominator**, not the
     brief's original (contradictory) Step 3 wording: lower bound = `num_lo / (token_hi -
     part_lo)` (least-subtracted, i.e. low-end partA subtracted from the token's high end);
     upper bound = `num_hi / (token_lo - part_hi)` (most-subtracted). Under `blockwrites`,
     `part_lo`/`part_hi` are both 0, so nothing is subtracted.
   - numerator: per class, `count x saving[i]`, with `saving_bracket[i]` substituted for
     proxied classes -- matches "low end of saving, or of saving_bracket for proxied classes".
   - outcome thresholds: `lo > threshold` -> `pays`/`pays_conditional` (conditional iff
     `unfolded` is non-empty); `hi < threshold` -> `does_not_pay`; else `straddle` -- matches
     "Lower bound above 2%" / "Upper bound below 2%" / "Straddles 2%".
   - docstring cites the spec section by name ("Gate (pre-registered)", under "A0: scout") and
     states the file is the pre-registration.
   - CLI: `gate.py <in.json>` prints `<outcome>` alone when `lo` is `None`, else
     `<outcome> lo=.. hi=..` to 4 decimals -- matches "pays lo=0.0324 hi=0.0351" style.
3. Verified all of the brief's target fractions numerically against the draft's formula before
   trusting it (see table below) -- every one matched to the digits given in the brief.
4. **Kept the draft byte-for-byte.** I found no discrepancy against the spec, the brief, or
   Ruling 5 worth changing. The one thing genuinely at risk -- the Step 3 denominator the ruling
   overrides -- was already implemented the ruled way, not the brief's contradictory original.
5. Added the missing test infrastructure to `test_tools.py`:
   - `gate_base(**kw)`, a module-level helper (12 classes: `rmsnorm` count 17, `gemv_out_head`
     count 1, and ten others -- `gemv_attn_out`, `gemv_ffn_rms`, `gemv_ffn_swr`, `gemv_kv`,
     `gemv_rope`, `gemv_scale`, `gemv_softmax`, `repeat`, `residual_add`, `transpose` -- count 16
     each, 178 total; every `saving`/`saving_bracket` [20, 22] us, every `partA` [0, 0],
     comparator `ps_off`, token [108000, 110000] us, all check flags true, `admissible` true,
     `unfolded` empty). The ten "other" class names are decode's real fold-log class names
     (`a0_t6_fold_*.log` in the workspace tmp), chosen because the brief's tests reference a
     `"transpose"` class by name, which must exist in the base fixture.
   - `class Gate(unittest.TestCase)` with the brief's 11 tests verbatim, plus the ruling's
     required 12th: `test_partA_interval_bounds_use_opposite_ends` (partA `[60, 100]`, lo != hi,
     expected lo/hi computed in the test from the ruled formula, plus `assertLessEqual(lo, hi)`).

## Expected fractions each test pins (computed independently, then checked against the brief)

All at 178 dispatches (17 + 1 + 10x16), token `[108000, 110000]` us, `partA [0, 0]` unless noted:

| Test | Inputs | lo | hi |
|---|---|---|---|
| `test_pays` | saving [20, 22] | 0.032364 (3.24%) | 0.036259 |
| `test_does_not_pay` | saving [5, 6] | 0.008091 | 0.009889 (0.99%) |
| `test_straddle` | saving [8, 20] | 0.012945 (1.29%) | 0.032963 (3.30%) |
| `test_denominator_follows_comparator` (ps_off) | saving [11, 11.5], partA [80, 80] | 0.020447 (2.04%) | 0.021832 |
| same, comparator=blockwrites | same | 0.0178 (1.78%) | 0.018954 (1.90%) |
| `test_partA_interval_bounds_use_opposite_ends` | saving [20, 22], partA [60, 100] | 0.035844 | 0.043415 |

Every value above matches the brief's stated percentages to the digits it gives.

## RED evidence

Moved the draft `gate.py` to `$TMPDIR/gate_draft.py`, then ran the tools suite:

```
Ran 66 tests in 5.418s
FAILED (errors=12)
```

All 12 errors were in `test_tools.Gate.*`, each `ModuleNotFoundError: No module named 'gate'`
raised from `import gate`. The other 54 tests (baseline) still passed. Baseline before this task
was 54 OK (not the brief's stated 45 -- other rungs' tasks have since added tests); the brief's
own `63 = 45 + 6 Latency + 1 floor + 11 Gate` arithmetic is stale for the same reason, and Ruling
5 supersedes it with "54 -> 66" (12 Gate tests), which is what I measured.

## GREEN evidence

Restored `gate.py` from `$TMPDIR/gate_draft.py` (unedited) and re-ran:

```
Ran 66 tests in 5.455s
OK
```

All 12 `Gate` tests pass; all 54 prior tests still pass. **Real count: 66 OK** (54 baseline + 12
Gate).

CLI sanity check (`gate.py` against a 178-count, saving [20,22], ps_off, token [108000,110000]
input): `pays lo=0.0324 hi=0.0363` -- matches the pays-branch fraction above.

## Files

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/gate.py` (new, 79 lines,
  restored verbatim from the untracked draft after line-by-line review).
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (modified:
  added `gate_base` and `class Gate`, 150 lines).

Staged and committed by explicit path only (no `git add -A`/`.`).

## Commit

`4508041d3d4c7b2ecd4136f8fdb434b507e4d366` -- "reconfig: rung 19 tools -- the A0 gate,
pre-registered" (subject only, no body, no AI trailer; `pre-commit run --hook-stage pre-push`
was clean on both changed files before committing).

## Self-review

- Check order, branch outcomes, numerator/denominator formulas and CLI format all traced back to
  specific spec/brief/ruling sentences above; none were guessed.
- The denominator ties to Ruling 5, not the brief's original (self-contradictory) Step 3 text;
  the added 12th test pins that formula independently of the other 11 (which all use `partA`
  `[0,0]` or an equal-ended `[80,80]`, where lo != hi only in the denominator's scale, not in
  which end feeds which bound).
- `gate_base`'s ten "other" class names were not specified by the brief beyond `transpose`
  appearing in three of its tests; I used the real decode fold-log class names already present
  in the workspace (`a0_t6_fold_*.log`) rather than inventing arbitrary placeholders, so the
  fixture reads as the actual decode runlist rather than synthetic noise.
- `saving_bracket` is populated for every class in `gate_base` (not just proxied ones) since the
  interface always carries it; no test exercises a proxied class's interval math (the given
  proxied tests all return before `_interval` runs), so this default is inert but keeps the base
  dict well-formed per the Interfaces section.
- Ran the whole tools suite once (not per-file), per the constraints' baseline command.
- No device runs; no builds touched; no files outside `gate.py`/`test_tools.py` staged.

## Concerns

- None blocking. One note for Task 10 (not for this task): `gate.decide` trusts its input dict's
  shape without validation (e.g. missing keys raise `KeyError`, not a gate outcome) -- fine for a
  pre-registered calculator over a producer Task 10 controls, but worth knowing if Task 10's JSON
  ever omits a field for a class that isn't proxied (`saving_bracket` absent, say) -- the current
  code only reads `saving_bracket` when `proxied` is true, so that's already safe.
- The ten "other" class names are my inference from workspace log filenames, not something the
  brief pins by name (only `transpose`'s presence is implied). If Task 10's real class-name set
  differs, only `gate_base`'s fixture would need updating, not `gate.py` itself.

## Fix round 1 (review): the gate must not be steerable by its own input

The reviewer's framing: since `gate.py` is the pre-registration, the JSON a future producer
(Task 10) feeds it must not be able to move the gate's own rules -- the threshold, the outcome
taxonomy, or which comparators exist. The original `gate.py` had four places where the input
dict, not this module, effectively decided part of the gate's behavior. Fixed all of them, plus
the minor boundary/literal-pinning items, all under commit
`9978bdd71882d22401feab54bb9f4c8f79f6a46d` -- "reconfig: rung 19 tools -- gate: frozen threshold,
validated inputs, conditional from the proxied set".

### What changed in `gate.py`

- **Frozen threshold (item 1).** `decide` no longer reads `d.get("threshold", THRESHOLD)`; it
  uses the module constant `THRESHOLD` unconditionally. A new `_validate(d)` raises `ValueError`
  if the input carries a `threshold` key that disagrees with `THRESHOLD` (a matching value is
  harmless and passes silently, so `gate_base`'s existing `"threshold": 0.02` still works).
- **Validated comparator (item 2).** `_validate` also requires `d["comparator"]` to be one of the
  new `COMPARATORS = ("ps_off", "blockwrites")` tuple; anything else (e.g. a typo `"ps-off"`)
  raises `ValueError` instead of silently falling through `_interval`'s `ps_off = comparator ==
  "ps_off"` check as if it were `blockwrites`.
- **`unfolded` dropped from the input; `pays_conditional` now reads the proxied set (item 3).**
  `_validate` raises `ValueError` if `"unfolded"` is present in the input at all -- a stale
  producer that still sends it is caught, not silently ignored (fail-closed, per the ruling).
  `decide` now computes `designs`, the sorted tuple of proxied class names, once per call; the
  outcome is `"pays_conditional"` iff `lo > THRESHOLD` **and** `designs` is non-empty (i.e. some
  class has `proxied=True`), matching the spec's "pays on decode, conditional on closing the
  fold gap for `<named designs>`" -- the proxied class **is** the design whose fold gap is open.
  `decide` now returns a 4-tuple `(outcome, lo, hi, designs)`; `decide(d)[0]`/`[1]`/`[2]` keep
  their old meaning (outcome, lo, hi), so every test that only reads those indices is unaffected.
  The CLI (`main`) appends ` designs=<a,b,...>` to its one line when `designs` is non-empty, and
  omits it otherwise -- the plain `pays lo=.. hi=..` format for a primary arm is unchanged.
- **None proxy flags no longer silently fail proxied classes (item 5).** Previously `not
  d["payload_band_ok"]` treated `None` the same as `False` (Python truthiness), so an
  unmeasured flag on a proxied class silently became `proxies_misrepresent`. Now: if any class is
  proxied and either `payload_band_ok` or `share_28ms_check` is `None`, `decide` raises
  `ValueError` (an unmeasured representativeness flag is a producer bug, not a finding). With no
  proxied class, the flags are read at all only inside the `if designs:` block, so `None` there
  is inert (vacuously skipped) exactly as the spec's "classes that use decode's own design need
  no check" implies.
- **Positive-denominator guard (item 8).** `_interval` now raises `ValueError` if either
  `denom_lo = token_hi - part_lo` or `denom_hi = token_lo - part_hi` is `<= 0` -- an input where
  `partA` over-subtracts past the token it is subtracted from is not a real measurement.
- Docstrings on the module, `_validate`, `_interval` and `decide` were rewritten to describe the
  validation and the `designs` tuple as the code's current behavior (not as a change from a prior
  version).

### Test changes in `test_tools.py`

- `gate_base` no longer carries `"unfolded": []` (item 3).
- `test_conditional_when_a_class_unfolded` renamed to `test_conditional_when_a_class_is_proxied`
  and rewritten: marks `transpose` `proxied=True` with `payload_band_ok`/`share_28ms_check` both
  `True`, asserts outcome `pays_conditional` and `designs == ("transpose",)`.
- Every test that unpacks `gate.decide(...)` now expects a 4-tuple; tests that only compared
  `gate.decide(x)[0]` were left as-is (indexing still holds).
- **New tests**, one per numbered item plus item 6's two boundary cases:
  - `test_threshold_must_be_frozen` -- `threshold=0.5` raises `ValueError` (item 1).
  - `test_comparator_must_be_recognized` -- `comparator="ps-off"` raises `ValueError` (item 2).
  - `test_unfolded_field_raises` -- an input carrying `"unfolded"` raises `ValueError` (ruling
    under item 3, locking in the fail-closed choice the ruling text spells out).
  - `test_saving_bracket_used_for_proxied_class` -- `transpose` proxied with `saving_bracket =
    [0, 0]` (!= its `saving = [20, 22]`); pins `lo == 3240/110000` and `hi == 3564/108000`
    literally (item 4). 3240 = 162 x 20 and 3564 = 162 x 22, i.e. the other 11 classes' full
    contribution with transpose's zeroed out, confirming the bracket substitutes for `saving`,
    not adds to it.
  - `test_none_proxy_flags_with_proxied_class_raises` -- two sub-cases (`payload_band_ok=None`,
    then `share_28ms_check=None`) with `transpose` proxied, each raises `ValueError` (item 5).
  - `test_none_proxy_flags_without_proxied_class_is_vacuous` -- both flags `None`, no proxied
    class, outcome is `pays` (item 5's second half).
  - `test_lo_at_threshold_is_straddle` -- `token_median_us=[150000,178000]` with the base
    saving `[20,22]` makes `lo == 0.02` exactly (`3560/178000`); outcome `straddle`, not `pays`
    (item 6).
  - `test_hi_at_threshold_is_straddle` -- `token_median_us=[195800,200000]` makes `hi == 0.02`
    exactly (`3916/195800`); outcome `straddle`, not `does_not_pay` (item 6).
  - `test_denominator_must_be_positive` -- `token_median_us=[100,200]`, every class's
    `partA=[1000,1000]`, `ps_off`: `denom_lo = 200 - 178000 < 0`, raises `ValueError` (item 8).
- **Literal fractions pinned (item 7)**, all `assertAlmostEqual(..., places=6)` against the
  brief's stated percentages, verified independently before writing them in:
  - `test_pays`: `lo == 0.032364`.
  - `test_does_not_pay`: `hi == 0.009889`.
  - `test_straddle`: `lo == 0.012945`, `hi == 0.032963`.
  - `test_denominator_follows_comparator`, `ps_off`: outcome `pays`, `lo == 0.020447`.
  - `test_denominator_follows_comparator`, `blockwrites`: `lo == 0.0178`, `hi == 0.018954`.
  - `test_partA_interval_bounds_use_opposite_ends`: `lo == 0.035844`, `hi == 0.043415` (both
    already-derived values, now also pinned as literals per item 7).

### One deviation from the fix request, flagged rather than silently applied

Item 7 specified, for `test_denominator_follows_comparator`'s `blockwrites` branch: "assertEqual
`straddle`" with `lo=0.0178, hi=0.018954`. I computed those two fraction values independently
(both before and after writing the test) and they are correct, but the outcome they produce under
`gate.decide`'s own rule (`hi < THRESHOLD` -> `does_not_pay`) is **`does_not_pay`**, not
`straddle`: `0.018954 < 0.02` is unambiguous. Asserting `straddle` against those exact numbers
would either (a) be a test that fails against the correct `gate.py`, or (b) require bending
`decide`'s strict `hi < THRESHOLD` comparison specifically for this case, which the spec does not
call for and item 6 explicitly wants kept strict. I kept the pinned `lo`/`hi` literals exactly as
given and changed the expected outcome to `does_not_pay`, with a comment in the test explaining
why. This does not touch any gate.py logic beyond what the other seven items already require --
it is a correction to the fix request's expected label, not a semantic change I introduced.

## Suite counts after fix round 1

- `Gate` test count: **21** (was 12 before this round: +1 rename/rewrite in place,
  +1 new for item 4, +2 new for item 5, +1 new for item 1, +1 new for item 2, +1 new for the
  `unfolded` ruling, +2 new for item 6, +1 new for item 8 = 12 + 9 = 21).
- Whole tools suite: **75 OK** (54 non-Gate baseline, unchanged, + 21 Gate).

## RED/GREEN for this round

Did not re-run an ImportError-style RED (gate.py already existed and importable from Task 9;
this round edits both files together rather than introducing a new module). Instead: wrote the
new/changed tests against the *old* `gate.py` behavior first by running the full edited test file
before touching `gate.py`'s logic for items 1/2/3/5/8 -- confirmed those new tests failed for the
right reason (no `ValueError` raised; 3-tuple vs 4-tuple mismatches) -- then implemented the
`gate.py` changes and re-ran. Final run: `test_tools.Gate` 21/21 OK; whole suite 75/75 OK.
`pre-commit run --hook-stage pre-push` was clean on both files (black reformatted two long lines
in `gate.py` on the first pass; re-ran clean after).

## Commit (fix round 1)

`9978bdd71882d22401feab54bb9f4c8f79f6a46d` -- "reconfig: rung 19 tools -- gate: frozen threshold,
validated inputs, conditional from the proxied set" (subject only, no body, no AI trailer).
Staged and committed by explicit path only.

## Self-review (fix round 1)

- Every one of the 8 numbered items plus the 2 "minor" sub-items has a dedicated test; none are
  covered only incidentally.
- Re-verified all pinned literals (existing and new) against `_interval`'s formula with an
  independent Python calculation before writing them into the test file, not by reading back
  `gate.py`'s own output (avoids validating the code against itself).
- Checked that the `None`-flags fix doesn't change behavior for any of the 20 other tests: only
  `test_none_proxy_flags_*` exercise `None` on those two fields; all other tests set them to
  `True`/`False`/leave the `gate_base` default (`True`).
- Checked that dropping `unfolded` from `gate_base` doesn't silently pass a stale key through
  `**kw` in any existing test -- grepped the file for `"unfolded"` after the edit; the only
  remaining occurrence is the new `test_unfolded_field_raises`, which sets it deliberately.
- Confirmed the CLI's designs= suffix is additive-only: re-ran the original Task 9 CLI check
  (`gate.py` against a primary, non-proxied 178-count input) and it still prints exactly
  `pays lo=0.0324 hi=0.0363`, with no trailing `designs=` for an empty tuple.

## Concerns (fix round 1)

- Flagged above: the fix request's expected outcome for the `blockwrites` sub-case of
  `test_denominator_follows_comparator` ("straddle") does not match what `0.0178`/`0.018954`
  produce under the gate's own strict-inequality rule ("does_not_pay"). I kept the request's
  literal numbers and corrected the outcome label; please confirm this reading is right before
  Task 10 leans on this test as documentation of the blockwrites path.
- No other concerns. No device runs; no files outside `gate.py`/`test_tools.py` touched or
  staged.
