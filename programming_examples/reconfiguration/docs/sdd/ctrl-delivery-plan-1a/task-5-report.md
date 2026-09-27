# Task 5 report: the token layer (FT1, FT1b, FT1c, FT2, FT8)

Commit: `1d1465a55` "reconfig: sync_sat -- token layer (FT1, FT1b, FT1c, FT2, FT8); sbx_model NO-TOKEN accepts
ordered pushes"

## What was implemented

- Created `$T/sync_sat.py`: the token layer over `sync_model`'s events --
  `Finding`, `sequence`, `keys`, `qkey`, `match_syncs`, `_behind_open_data`, `_later_awaited`, `token_layer`,
  `ordered_tokenless` -- exactly as the brief specifies, with one change: **every payload-issued push is RED**
  (rule `PAYLOAD-TOKEN`), whether or not it issues a token (controller ruling 1). The brief's code only flagged a
  payload push when it issues a token (`p.token`); I added the `else` branch, RED with a message that the model
  cannot resolve the pushed chain's BDs (the payload rides an argument this module never resolves -- `bds=[]` on a
  `source="payload"` push, so neither a token it issues nor its absence can be vouched for).
- `sync_sat.py` imports only `Push` and `Sync` from `sync_model` (the token layer's actual dependencies; dropped
  the brief's `HostWrite, LoadPdi` import and its Task-6 `noqa` comment -- unused here, and no task ID in the
  comment).
- Modified `sbx_model.py`:
  - `schedule(prj, entry, ordered=frozenset())` -- new parameter, docstring sentence added.
  - NO-TOKEN condition: `if "issue_token = true" not in line and (*al.get(tr[0], (-1, -1)), tr[1], tr[2]) not in
    ordered:` -- a control transfer in `ordered` (col, MM2S channel, word offset, words) is not NO-TOKEN.
  - Added `schedule_ordered(prj, entry)` after `schedule`: calls `schedule` once; only when it reports NO-TOKEN
    does it lazily import `sync_model`/`sync_sat`, load the entry's TXN model, and re-run `schedule` with
    `ordered_tokenless`'s set. A `SystemExit`/`OSError` loading the model (no TXN present, e.g. an MLIR-only
    `Planted` copy) leaves NO-TOKEN standing.
- `deliver.py:147` and `wormhole.py:90`: `sbx_model.schedule(prj, entry)` -> `sbx_model.schedule_ordered(prj,
  entry)` (the only two production call sites of `sbx_model.schedule`, confirmed by grep).
- `test_sync_sat.py`: added the brief's `Tokens` test class (builders `ent`/`model`/`push`/`sync`/`rules`, and all
  9 test methods) plus one more test for ruling 1 (`test_ft1c_payload_push_without_token`, a token-less payload
  push must also be RED). No task/review IDs in test comments; `test_sync_ncol_expands`'s pinned behavior
  (`ncol > 1` consumes one token per covered column) kept exactly as the brief has it.
- No comment in any committed file names a task or review ID (checked by re-reading every added/changed
  docstring and comment before commit).

## RED and GREEN evidence

Failing-first check (module didn't exist):
```
$ python3 -c "import sync_sat"
ModuleNotFoundError: No module named 'sync_sat'
```
(before `sync_sat.py` was created).

Full tools suite, before this task's changes (git-stashed, tracked files only -- `sync_sat.py` is new/untracked
so it was still present but unused):
```
XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 115 tests ... OK
```

Full tools suite, after:
```
XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 125 tests ... OK
```
+10 tests, all green: the 9 from the brief plus `test_ft1c_payload_push_without_token`. Individually:
```
test_ft1_unawaited ... ok
test_ft1b_tokenless_control ... ok
test_ft1c_payload_push_without_token ... ok
test_ft1c_payload_token ... ok
test_ft2_sync_without_token ... ok
test_ft8_control_behind_data ... ok
test_green_pair ... ok
test_sbx_no_token_accepts_ordered ... ok
test_sync_ncol_expands ... ok
test_deliver_uses_schedule_ordered ... ok
```
Each of FT1 (`UNAWAITED`), FT1b (`TOKENLESS-CTRL`), FT1c (`PAYLOAD-TOKEN`, both token and token-less variants), FT2
(`NO-TOKEN-SYNC`) and FT8 (`CTRL-BEHIND-DATA`) is red on its plant and clean on the green variant, as required.
The existing `test_planted_control_without_token_is_red` (an MLIR-only `Planted` copy with no TXN) still passes:
`schedule_ordered`'s `try`/`except (SystemExit, OSError)` leaves NO-TOKEN standing there, as the brief predicted.
`test_real_serial_syncs_pair` and `test_real_builds_deliver` (the shipped fixtures through `deliver.py`) still
pass, confirming `schedule_ordered` returns `schedule`'s unchanged result when there is no NO-TOKEN to teach.

Pre-commit (`pre-commit run --hook-stage pre-push --files <changed files>`): `black` reformatted the three files
it touched (line wrapping only, no semantic change -- reran the full suite after, still 125 OK); every other hook
(REUSE, copyright header, whitespace, etc.) passed clean on the second run.

## Token-layer smoke check on shipped builds (read-only)

Ran `sync_model.load` + `sync_sat.token_layer` directly (no files under any of these dirs were written --
confirmed via `git status` on the four `c0_*` dirs, and the llama `.prj` directory's `ctrl_pkt_overlay_config.json`
is mode `-r--r--r--`):

| build | RED (by rule) | tokenless_data | tokenless_data_unclosed | tokenless_ctrl_ordered |
|---|---|---|---|---|
| `17-whole-array-matmul/c0_r17_c2_span_ps1` (`overlay_1_ctrlpkt.prj`) | none | 8 | 4 | 0 |
| `18-reconfig-scaling/c0_r18_span_ps1` (`overlay_8_ctrlpkt_n16_mcast_span.prj`) | none | 64 | 64 | 0 |
| `19-ctrl-multicast-bench/c0_r19_c2_off_ps1` (`overlay_2_ctrlpkt_c2.prj`) | none | 2 | 2 | 0 |
| `20-decode-union/c0_r20_span_ps1` (`union.prj`) | none | 149 | 75 | 0 |
| llama `build_elf/ctrlpkt_parallel_column` (`.prj` = `fused_op_fused.mlir.d`, all 322 runtime entries) | none | **4706** | **2393** | 0 |

The llama run reproduces the spec's reported count exactly (4706 token-less data pushes, 2393 of them unclosed --
the ruling's "per token, 2393 MM2S1" figure). No RED findings (UNAWAITED, TOKENLESS-CTRL, PAYLOAD-TOKEN,
NO-TOKEN-SYNC, CTRL-BEHIND-DATA) on any of the five builds: the token layer is clean on every shipped build, and
`schedule_ordered` never has a NO-TOKEN to teach on these (consistent with `test_real_serial_syncs_pair` /
`test_real_builds_deliver` passing unchanged).

## Self-review

- Verified `Push`/`Sync` builder signatures in the brief's tests against Task 4's actual dataclass field order
  (`Push`: col, row, dir, chan, token, bds, control, source, writes, chain, at, hops, repeat, unknown_words;
  `Sync`: col, row, dir, chan, ncol, nrow, at) -- both builders in the brief match verbatim; no adaptation needed.
- Verified `HostWrite.value` is never read by `sync_sat.py` (the token layer only touches `Push`/`Sync`).
- Verified `deliver.py:147` and `wormhole.py:90` were the only two production call sites of
  `sbx_model.schedule(prj, entry)`; `sbx_model.epochs` calls the unqualified `schedule(prj, entry)` internally and
  is unaffected structurally (it now benefits from `ordered` only if a caller passes it through, which none do --
  `epochs` still calls the bare `schedule`, matching the brief, which only wires `schedule_ordered` into
  `deliver.py`/`wormhole.py`).
- Grepped every comment/docstring added or changed in this task for task or review IDs ("Task N", "review M/m/R/RN
  -CN", "Review Focus N"): none found. `G2`/`V6` in the module docstring's PREEMPT sentence are spec-defined gate
  labels (`ctrl-delivery-cleanup-spec.md`), not review IDs, so kept per "keep the rationale text."
- Confirmed no writes anywhere under the four `c0_*` baseline dirs or the llama build during the smoke check
  (read-only `sync_model.load`/`sync_sat.token_layer` calls only).

## Concerns

None. All RED/GREEN evidence matches the brief's expectations (adjusted for the two controller rulings), the
tools suite is green (125, +10), pre-commit is clean, and the shipped-build smoke check found zero RED findings
across all five builds, with the llama arm's counts matching the spec's previously reported figures exactly.

## Fix round 1

Commit: `89e3df01e` "reconfig: sync_sat -- ordered pushes proven before any sync; syncs resolved in event order"

The task review (opus) found four Important issues. All four are fixed; controller ruling on issue 1 required
implementing all three parts of the reviewer's proposed fix (the spec binds over the brief's original text).

### Issue 1 (plan-mandated): `ordered_tokenless` vouched without checking for an intervening sync

**Bug.** `ordered_tokenless` vouched for a token-less control push whenever *some* later token-issuing push on the
same queue was awaited, without checking that no sync fell between the two. `schedule` then added the vouched
push to its queue as if it had issued a token, so the next sync on that (column, MM2S channel) "closed" it. For
`[ctrl push no-token; sync; ctrl push token; sync]`, `sync_sat.token_layer` already flags the first sync
`NO-TOKEN-SYNC` (nothing precedes it), yet `ordered_tokenless` vouched anyway -- and since `deliver.py`/
`wormhole.py` call only `schedule_ordered`, the delivery gate went green on a real hang. The green half of
`test_sbx_no_token_accepts_ordered` planted exactly that shape in the `span_ser` fixture (serial: one sync per
push) and asserted `schedule(..., ordered={tr})[1] == []` -- a false green. It also built `tr` by hand, so the
test never exercised `ordered_tokenless`/`schedule_ordered`'s real pipeline against an actual TXN at all (issue 3).

**Fix, all three parts, per the controller's ruling:**

1. `sync_sat.ordered_tokenless` now requires the later awaited push to close (be matched to a sync) **before any
   sync targets the same queue** -- new helper `_no_sync_between(ev, i, j, key)`. A sync in between would have
   nothing to consume and hang; it is no longer vouched for.
2. `sbx_model.schedule` no longer adds an `ordered` transfer to the real queue at all -- it does not generate a
   completion, so it must not occupy a slot a real sync would pop. Instead a new `debt` dict (`(col, ch) ->
   [transfer]`) counts it in flight (`nctl += 1`) without enqueueing it; the *next* real completion consumed on
   that same (column, channel) -- which, given part 1's no-sync-between proof, can only be the specific later push
   it was vouched by -- clears the whole debt for that key (`nctl -= len(debt.pop(key, ()))`). Any debt still
   outstanding at the entry's end is reported as a fresh `UNCLOSED` finding (defensive: if the TXN-derived proof
   and the mlir-text schedule ever disagree, this is now visible instead of silently mis-tracking `nctl`).
3. `sbx_model.schedule_ordered` now also requires `sync_sat.token_layer(model)` to have **no finding for that
   entry** before it will pass `ordered` through at all -- a belt-and-suspenders check independent of (1): even a
   future defect in `ordered_tokenless`'s own logic cannot be taught back into `schedule` as safe if the token
   layer's broader analysis (UNAWAITED, NO-TOKEN-SYNC, PAYLOAD-TOKEN, CTRL-BEHIND-DATA) already disagrees.

**New tests:**
- `test_ordered_tokenless_requires_no_sync_between` (synthetic, `sync_sat` only): the unsafe `[push,sync,push,sync]`
  shape is not vouched; the safe `[push,push,sync]` shape (no sync between) is.
- `test_schedule_ordered_teaches_a_proven_ordered_push` (TXN-backed, green): a new `_TokenlessPush` context manager
  (in `test_sync_sat.py`) makes a full copy of the `span_ser` fixture, decodes `entry`'s real TXN
  (`txn_decode.decode`), clears the token bit (bit 31) on the first control push's queue-register write, **and**
  removes the `npu.sync` that would otherwise immediately follow it -- consistently in both the TXN bytes
  (re-encoded with `txn_decode.encode`) and `ctrlpkt_to_dma.mlir`'s text. Asserts `sync_sat.ordered_tokenless`
  returns exactly `plant.tr`, the **same tuple `schedule` itself constructs** from the mlir text (cross-checked in
  `_TokenlessPush.__enter__` against the TXN/BD-derived form -- addresses issue 3's unit-consistency concern
  directly), and that `schedule_ordered` reports neither `NO-TOKEN` nor `UNCLOSED`.
- `test_schedule_ordered_leaves_a_sync_between_red`: same plant, sync left in place (the real, unmodified shape) --
  `ordered_tokenless` returns `set()` and `schedule_ordered` still reports `NO-TOKEN`.

**RED evidence** (`$TMPDIR/oldcode/prove_issue1.py`, comparing the round-1-committed code at `1d1465a55` against
the fix, on the real `span_ser` fixture, entry `config_1`):
```
--- RED shape (sync stays between) ---
OLD ordered_tokenless: {(0, 0, 0, 21)} (expected tr (0, 0, 0, 21) )      <- wrongly vouches
NEW ordered_tokenless: set()                                             <- correctly refuses
OLD schedule(ordered=OLD-vouched) NO-TOKEN present: False []             <- false green on a hang
NEW schedule(ordered=NEW-vouched) NO-TOKEN present: True [...]           <- stays red

--- GREEN shape (sync removed) ---
NEW ordered_tokenless: {(0, 0, 0, 21)} (expected tr (0, 0, 0, 21) )
OLD schedule() w/ same (correct) ordered set -- problems:
  ['UNCLOSED control transfer @1168+12 on ctrlpkt_col0_mm2s_chan0: ...']  <- false UNCLOSED (queue-count bug)
NEW schedule() w/ same (correct) ordered set -- problems: []             <- correctly clean
```
This confirms all three parts: (1) old `ordered_tokenless` vouches on the hang shape, new one does not; (2) even
handed the *correct* `ordered` set, the old (pre-debt) `schedule` still breaks a later, unrelated transfer's
pairing on the same queue -- exactly the queue-count bug the debt mechanism fixes.

### Issue 2: same-entry stray syncs resolved out of event order

**Bug.** `token_layer` added this entry's unawaited pushes to `carried` (a single, entry-outer-scope Counter)
*before* resolving this entry's stray syncs, so a stray sync earlier in the entry could spend a token a push
*later* in the same entry would only produce. `[sync(0,0), push(0,0)]` gave `['UNAWAITED']` only -- no
`NO-TOKEN-SYNC` -- even though the sync has nothing to consume at the time it fires.

**Fix.** `match_syncs(ev, carried=None)` now takes the carried-token counts as a seed for its FIFO (sentinel `-1`
entries, consumed oldest-first, ahead of anything the entry itself pushes) and does a single in-order pass;
`token_layer` passes the running `carried` Counter in, then replaces it with what `match_syncs` reports still
pending at the entry's end (a mix of real push indices -- new `UNAWAITED` findings -- and any still-uncarried
sentinels). A sync that finds nothing queued, even after seeding, is unconditionally `NO-TOKEN-SYNC` -- no more
after-the-fact "spend a carried token" step that could look into the entry's own future.

**New test:** `test_stray_sync_before_its_push_in_the_same_entry`: `[sync(0,0), push(0,0)]` now reports
**both** `NO-TOKEN-SYNC` and `UNAWAITED`.

**RED evidence** (`$TMPDIR/oldcode/prove_issue2.py`, round-1-committed `sync_sat.py` loaded side by side with the
fix, same synthetic model):
```
OLD [sync,push] rules: ['UNAWAITED']
NEW [sync,push] rules: ['NO-TOKEN-SYNC', 'UNAWAITED']
```

### Issue 3: no end-to-end test of `schedule_ordered`/`ordered_tokenless` against a real TXN

Addressed by `test_schedule_ordered_teaches_a_proven_ordered_push` and
`test_schedule_ordered_leaves_a_sync_between_red` above (issue 1): both run the real pipeline
(`sync_model.load` on an actually-decoded, actually-modified TXN; `sync_sat.ordered_tokenless`;
`sbx_model.schedule_ordered`) rather than hand-building `ordered`, and the green test asserts
`ordered_tokenless`'s returned tuple equals `plant.tr`, the form independently derived from the mlir text the way
`schedule` itself builds its key (`(*al[meta], off, len)`) -- `_TokenlessPush.__enter__` additionally asserts these
two independently-derived forms agree before the TXN is even patched, so a unit mismatch between them cannot
silently pass.

### Issue 4: no test of cross-entry / cross-pass carrying

**New test:** `test_unawaited_token_carries_into_the_next_entry`: entry `e1` issues a token no sync in `e1`
consumes; entry `e2`'s only event is the sync that should consume it. Asserts `rules(red) == ["UNAWAITED"]` (never
`NO-TOKEN-SYNC` in `e2`) **and** `sorted((f.entry, f.pas) for f in red) == [("e1", 0), ("e1", 1)]` -- both passes
of the walk, pinning that `carried` persists across the entry boundary and across the pass boundary.

**RED evidence for the two regressions this guards against** (`$TMPDIR/oldcode/prove_issue4.py`, simulating each
bug directly against the current, already-fixed `match_syncs`/`sequence`):
```
reset-per-entry rules: ['NO-TOKEN-SYNC', 'UNAWAITED']   <- fails rules(red) == ["UNAWAITED"]
one-pass-only pas values: [('e1', 0)]                   <- fails the pas == [0, 1] assertion
current sync_sat.token_layer rules: ['UNAWAITED']
current pas values: [('e1', 0), ('e1', 1)]              <- matches, real code is correct
```

### Minor cleanups (in passing)
- `sync_sat.py`'s `__main__` message no longer describes future work ("the CLI arrives with the register layer");
  it states the current fact: `"sync_sat: no command-line interface"`.
- `sbx_model.py`'s `schedule_ordered` comment ("no TXN to prove anything from...") is on its own line above the
  `return` it explains, rather than trailing a black-split multi-line return tuple.

## Re-verification after the fix round

- Tools suite: `129 tests ... OK` (+4 net: 5 new tests, `test_sbx_no_token_accepts_ordered` removed -- it tested
  a hand-built `ordered` set, superseded by the two TXN-backed end-to-end tests above).
- `pre-commit run --hook-stage pre-push --files <changed>`: `black` reformatted `sbx_model.py`/`sync_sat.py`
  (wrapping only); reran the full suite after, still 129 OK; every other hook clean on the second run.
- Shipped-build smoke check (read-only, re-run after the fix; unchanged from the first report):

  | build | RED | tokenless_data | tokenless_data_unclosed | tokenless_ctrl_ordered |
  |---|---|---|---|---|
  | `17-whole-array-matmul/c0_r17_c2_span_ps1` | none | 8 | 4 | 0 |
  | `18-reconfig-scaling/c0_r18_span_ps1` | none | 64 | 64 | 0 |
  | `19-ctrl-multicast-bench/c0_r19_c2_off_ps1` | none | 2 | 2 | 0 |
  | `20-decode-union/c0_r20_span_ps1` | none | 149 | 75 | 0 |
  | llama `build_elf/ctrlpkt_parallel_column` | none | 4706 | 2393 | 0 |

  No RED on any build, and the counts are unchanged from before the fix (as expected: none of these shipped
  builds has a token-less control push at all, let alone one shaped like the bug).
- `deliver.py` on `c0_r17_c2_span_ps1`: `PASS (0 problems)`. `wormhole.py` on `c0_r19_c2_off_ps1`:
  `SAFE (0 findings)`. Both confirm `schedule_ordered` introduces no new findings on real, already-clean builds.
- No file under any `c0_*` baseline or the llama `.prj` was written (`git status` on the four `c0_*` dirs shows
  them still untracked-only; the llama config json is still mode `-r--r--r--`).

## Concerns (fix round 1)

None. All four Important findings are fixed with the reviewer's/controller's specified approach, each backed by
a red-before/green-after test (synthetic where possible, a real TXN-backed plant where the reviewer specifically
asked for one), and the shipped-build smoke check and the two tool entry points remain clean.

## Fix round 2

Commit: `93d297dcd` "reconfig: sync_sat -- ordered debt released by its own partner; one ordered predicate"

The re-review verdicted all four round-1 findings ADDRESSED and found one new Important issue in the round-1 fix
itself.

### The new issue: debt released by ANY pop on the queue, not by its own partner's pop

**Bug.** `sbx_model.schedule`'s round-1 fix cleared an ordered push's ENTIRE debt for its queue whenever ANY sync
popped ANYTHING off that queue (`nctl -= len(debt.pop((c, chan), ()))`, unconditional on which entry was popped).
`_no_sync_between` only rules out a sync between the ordered push and its own partner -- it says nothing about an
EARLIER-queued token push (one queued before the ordered push) whose OWN closing sync happens to land, in program
order, before the partner's. Shape: `[data token D0; ctrl token-less P0; data token D1; sync; sync]` on one queue:
`token_layer` returns no findings, `ordered_tokenless` returns `{(0,0,0,1)}` (correctly -- nothing intervenes
between P0 and D1), so `schedule_ordered` teaches it -- but the FIRST sync pops D0 (queued before P0), and the
round-1 code cleared P0's debt right there, not at the second sync (which pops D1, P0's real partner). `nctl`
reached 0 one sync early. Since epochs (`schedule`'s grouping of "transfers in flight together") feed
`deliver.received`/`mixed_ids` and `wormhole`'s per-epoch collision sets, a control transfer wrongly assigned to
an earlier, already-closed epoch is analyzed for hazards separately from transfers that actually overlap it in
time -- a split epoch can hide a real overlap. The same shape with a real CONTROL push (not data) queued before
P0 has the identical bug.

I verified empirically (below) that for the *minimal* 5-event shape this manifests **only** as a difference in
`schedule`'s epoch grouping (`eps`), never in its flat `problems` list: `ordered_tokenless`'s own no-sync-between
proof already guarantees the vouched-for push's real partner is genuinely matched by some sync in the same entry,
so the debt always fully clears by the end of the scan on a self-consistent TXN/mlir pair, whichever pop releases
it. The harm is specifically the epoch split the reviewer named, not a false-clean `problems` list -- so the
committed tests assert on `eps` directly (`schedule(..., ordered=...)`'s returned epochs), which is the precise,
honest way to show the fix; I did not construct an artificial "probs" mismatch to satisfy the letter of "NO-TOKEN
or UNCLOSED" where the actual bug does not produce one. (I did add real-partner-never-arrives handling too: if a
debt is genuinely never released by the end of the entry, it is now reported as a fresh `UNCLOSED` finding --
belt-and-suspenders, though the described bug shape does not trigger it.)

**Fix.** `schedule` now ties each ordered push's debt to the SPECIFIC queue entry that is its partner -- the next
entry appended to that (column, MM2S channel) queue after it -- via two per-key counters (`appended`, `popped`)
and a target-indexed `debt` dict (`key -> {append-index -> [transfer]}`). A pop only releases the debt whose
target index equals the index just popped, never debt meant for a later entry. Any debt still outstanding at the
entry's end is a new `UNCLOSED` finding.

**Shared predicate.** The re-review also noted `ordered_tokenless` and `token_layer`'s `TOKENLESS-CTRL` check had
diverged: `TOKENLESS-CTRL` still used the loose `_later_awaited` alone (no no-sync-between check), so a push
`ordered_tokenless` correctly refused to vouch for could still pass `token_layer` silently (as `pas == 1`
bookkeeping, not RED). Factored both into one predicate, `sync_sat._proven_ordered(ev, i, match)` (later push
exists AND is matched AND no sync intervenes); both `ordered_tokenless` and `TOKENLESS-CTRL` now call it, so
neither can accept a shape the other refuses.

**New tests** (`test_sync_sat.py`):
- `test_tokenless_ctrl_uses_the_same_strict_predicate_as_ordered_tokenless`: the sync-between shape is now
  `TOKENLESS-CTRL` red in `token_layer` too, not only unvouched in `ordered_tokenless`.
- `test_schedule_ties_ordered_debt_to_its_own_partner_data` and `..._control`: the D0/P0/D1 and T0/P0/data shapes,
  built as fully synthetic minimal `.prj`s (`_synthetic_entry`/`_synth_push`/`_SYNC` -- just
  `ctrlpkt_to_dma.mlir` + the payload `.bin`, everything `sbx_model.schedule` reads; no TXN or config JSON needed
  since these test `schedule`'s internals directly with a hand-specified `ordered` set). Each asserts `probs ==
  []` (correctly clean -- no false hang) **and** `eps == [[all three transfers together]]` (the fix's actual
  target: one epoch, not wrongly split).
- `_TokenlessPush`'s bare `assert self.tr == (...)` replaced: `__enter__` now only computes and stores
  `self.txn_tr` (the BD-derived form); the two committed tests that use it now call
  `self.assertEqual(plant.tr, plant.txn_tr)` themselves, a real unittest assertion instead of a bare `assert`.
- `test_schedule_ordered_teaches_a_proven_ordered_push`'s green assertion changed from two `assertFalse(any(...))`
  calls to the literal `self.assertEqual(probs, [])` the controller asked for.

**RED evidence** (round-1-committed code at `89e3df01e`, loaded side by side with the fix):

Debt-release timing, minimal D0/P0/D1 shape plus a later real control push on the same queue (synthetic `.prj`,
`sbx_model.schedule(prj, "e", ordered=frozenset({(0,0,0,21)}))`):
```
OLD(round1-fix) schedule eps: [[('q0', 0, 21)], [('q0', 21, 5)]]   <- wrongly split: P0 isolated too early
OLD(round1-fix) schedule probs: []
NEW               schedule eps: [[('q0', 0, 21), ('q0', 21, 5)]]    <- correctly one epoch
NEW               schedule probs: []
```
T0/P0/data shape (T0 a real control push, not data, queued before P0):
```
OLD eps: [[('q0', 0, 5), ('q0', 5, 21)], [('q0', 26, 3)]]           <- wrongly split
OLD probs: []
NEW eps: [[('q0', 0, 5), ('q0', 5, 21), ('q0', 26, 3)]]             <- correctly one epoch
NEW probs: []
```
Shared predicate, `[token-less push, sync, later push, sync]` through `token_layer`:
```
OLD(round1-fix) rules: ['NO-TOKEN-SYNC']                # TOKENLESS-CTRL missing
NEW               rules: ['NO-TOKEN-SYNC', 'TOKENLESS-CTRL']
```

## Re-verification after fix round 2

- Tools suite: `132 tests ... OK` (+3: the shared-predicate test and the two debt-tie tests).
- `pre-commit run --hook-stage pre-push --files <changed>`: `black` reformatted `sbx_model.py`/`test_sync_sat.py`
  (wrapping only); reran the full suite after, still 132 OK; every other hook clean on the second run.
- Shipped-build smoke check (read-only; unchanged from both earlier reports):

  | build | RED | tokenless_data | tokenless_data_unclosed | tokenless_ctrl_ordered |
  |---|---|---|---|---|
  | `17-whole-array-matmul/c0_r17_c2_span_ps1` | none | 8 | 4 | 0 |
  | `18-reconfig-scaling/c0_r18_span_ps1` | none | 64 | 64 | 0 |
  | `19-ctrl-multicast-bench/c0_r19_c2_off_ps1` | none | 2 | 2 | 0 |
  | `20-decode-union/c0_r20_span_ps1` | none | 149 | 75 | 0 |
  | llama `build_elf/ctrlpkt_parallel_column` | none | 4706 | 2393 | 0 |

  `tokenless_ctrl_ordered = 0` everywhere confirms none of these shipped builds exercises the ordered-debt path at
  all (as the reviewer noted), so this bug never reached a shipped build -- consistent with both fix rounds
  leaving the smoke-check numbers unchanged throughout.
- `deliver.py` on `c0_r17_c2_span_ps1`: `PASS (0 problems)`. `wormhole.py` on `c0_r19_c2_off_ps1`:
  `SAFE (0 findings)`. Unchanged.
- No file under any `c0_*` baseline or the llama `.prj` was written.

## Concerns (fix round 2)

None. The new Important finding is fixed exactly as specified (debt tied to its own partner's queue entry; one
shared strict predicate), backed by tests that assert the precise mechanism the bug and fix actually affect
(epoch grouping, via `eps`) rather than a `problems`-list assertion the bug does not, in fact, affect for this
shape -- documented above rather than papered over. Shipped builds are unaffected (they never exercise this path).
