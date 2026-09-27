# Task 4 report: the event model of a build (`sync_model.py`)

## What was implemented

- Created `$T/sync_model.py` verbatim per the brief's Step 3 code: dataclasses `BD`, `PayloadWrite`, `Push`, `Sync`,
  `HostWrite`, `LoadPdi`, `Entry`, `Model` (field order preserved, load-bearing for positional test construction);
  functions `_local`, `instances`, `runlist`, `packet_list`, `_bd`, `_chain`, `host_events`, `require_known`,
  `_walk`, `load_entry`, `load`.
- Added the brief's `Model` test class (5 tests) to `$T/test_sync_sat.py`, plus the `shutil`, `tempfile`,
  `sync_model` imports it needs. Kept the tests byte-for-byte except stripping the "review Focus N" parenthetical
  comment markers per the controller ruling on committed comments (rationale text kept, review IDs dropped).
- No deviation from the brief's code: the fixture matched every assumption (BD layout, DDR patch semantics, queue
  register offsets, control-arg-covers-payload rule, mux write at (row 0, 0x1F000) = 0x4400, South-exit hop).

## RED / GREEN evidence

Before this task, `sync_model.py` did not exist, so `test_sync_sat.py` (star-imported by `test_tools.py`) could not
even import `sync_model` -- any attempt to run the Model tests failed at import (`ModuleNotFoundError:
No module named 'sync_model'`), matching the brief's Step 2 expectation.

GREEN, targeted:
```
$ source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh
$ cd .../19-ctrl-multicast-bench/tools
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_sync_sat.Model -v
test_model_r17_column ... ok
test_model_resolves_by_basename ... ok
test_packet_list_refuses_non_write ... ok
test_runlist_unknown_entry ... ok
test_runtime_bd_and_missing_bd_refused ... ok

Ran 5 tests in 0.041s
OK
```

GREEN, full tools suite:
```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 94 tests in 5.354s
OK
```
Baseline stated at the top of the dispatch was "Tools suite: 89 OK" (T0=75 + Tasks 1-3). This task's 5 new tests
bring it to 94 OK -- consistent with 89 + 5. (The brief's own Step 4 note "Expected: T0 + 16, OK" appears to use a
stale/templated T0 arithmetic; the actual pre-task baseline recorded in the dispatch text, 89, plus this task's 5
tests, is the number that matches what ran here.)

The brief's fallback note ("If test_model_r17_column's 0x4400 assertion fails...") did not trigger -- the assertion
passed on the first run against `r17("column")`.

## pre-commit

```
$ pre-commit run --hook-stage pre-push --files sync_model.py test_sync_sat.py
black: reformatted both files (first run) -> Passed (second run, no further changes)
ruff check: no files to check (n/a for these paths)
check for merge conflicts / case conflicts / added large files / end-of-file / trailing whitespace / mixed line
  ending: Passed
Check REUSE compliance: Passed
Check copyright notice format: Passed
```
Re-ran the full tools suite after black's reformatting (whitespace-only changes, confirmed by diff) -- still 94 OK.

## Files changed

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sync_model.py` (new)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py` (modified: imports +
  `Model` test class)

## Commit

`08e98cd9f` `reconfig: sync_model -- a build as ordered per-entry events (host, pushes, payload writes, syncs, PDIs)`
(subject-only, no body, no AI trailer; matches the repo's commit-msg hook and the controller ruling).

## Self-review against the two load-bearing behaviours

- **Runtime BD / missing-BD-blockwrite refusal**: `_chain` raises `SystemExit("... no BD blockwrite before it")`
  when a queue push's start BD (or a `next_bd` link) was never blockwritten; `host_events` marks a BD `unknown`
  when an `UPDREG` touches its blockwrite range after the blockwrite (so its word 7 -- valid/use_next/next_bd --
  could differ from what was decoded), and `require_known` raises `SystemExit("... is set at run time
  (UPDATE_REG)")` for any push whose chain still contains such a BD. Both are exercised by
  `test_runtime_bd_and_missing_bd_refused` and pass. Neither check was loosened.
- **Basename resolution**: `_local` joins `prj` with `os.path.basename(path)`, so a build's own JSON/`.bif`
  absolute paths (which may point at the original build location) are ignored in favor of files that live
  alongside the `.prj` itself; `cdo_decode.pdi_records` (Task 2, already landed) does the same for CDO files.
  `test_model_resolves_by_basename` copies the fixture to a fresh temp dir, loads both the original and the copy,
  confirms equal event counts, then removes one required file from the copy and confirms `sync_model.load` fails
  loudly naming that missing file. Passes.

## Concerns

None. The fixture (`r17("column")`) satisfied every structural assumption in the brief (BD stride/base, DDR patch
byte-offset-over-4 semantics, queue register set, the single-argument-covers-payload rule, the shim group's
`DMA : 1, North : 7` mux giving the 0x4400 mux write, and a South-exiting hop existing in some control push's
walk). No fixture/code disagreement was found, so nothing was loosened or worked around.

Per the dispatch, this task's tests do not read the llama `build_elf` builds being rebuilt elsewhere, and none of
the tests added here point at them.

---

# Fix round 1 (opus review)

Commit `c9ebc5ec4` `reconfig: sync_model -- refuse runtime pushes, repeats, unmodelled BD writes; per-packet
coverage`.

## Changes, by finding

**R1 (Critical 1 -- silently discarded UPDREG)**. `host_events` signature changed to `host_events(prj, name, ops)`
so refusals can name the entry. A row-0 UPDREG now:
- raises `"... set at run time (UPDATE_REG)"` immediately when it targets a shim task-queue register (any of
  `regmap.shim_queue(d, c)`) or a shim DMA channel ctrl register (new module constant `CTRLS =
  {regmap.shim_ctrl(d, c) ...}`) -- matching AIEDmaToNpu.cpp:213-236/217-236, where a runtime `bd_id` or
  `repeat_count` lowers the whole queue-push command word (or, via the same arith path, the ctrl-register
  token/controller-id mask write) to `NpuUpdateFromScratchpadOp`, decoded here as `UPDREG`;
- still marks the BD `unknown` (deferred refusal via `require_known` at push time, unchanged) when it lands inside
  the BD blockwrite range;
- otherwise (row > 0, or an unrelated row-0 register -- llama's 48-op RTP handshake) is recorded as
  `HostWrite(..., value=None, kind="UPDREG", unknown=True)`, never refused.
`host_events`'s kind dispatch is now exhaustive: `SCRATCH`/`PREEMPT` get an explicit no-op branch, and a final
`else: raise SystemExit(f"... TXN op kind {o.kind!r} has no modelled host-event effect")` catches anything else
(reachable today only from a hand-built `Op`, since `txn_decode.decode` already refuses an unmodelled opcode; it
guards `host_events` if a new kind is ever added there without a matching branch here).

**R2 (Important 1 -- ignored repeat_count)**. `Push` gained a `repeat: int = 0` field (appended after `hops`, so
existing positional/keyword construction is unaffected). `host_events` extracts it from the queue-write value
(`(value & 0xFF0000) >> 16`, matching `AIEDmaToNpu.cpp:231-232`'s `(*repeat_cnt & 0xFF) << 16`) for every push,
control or not. A new `require_single_shot(p, where)` raises `"... control push repeats the chain N times
(unmodelled)"` and is called in `load_entry` next to `require_known`, i.e. only once a push is confirmed control;
a data push (or a payload-triggered push) keeps its `repeat` recorded but is never refused on it.

**R3 (Important 2 -- unmodelled BD/queue writes; valid bit)**. `host_events` now raises rather than silently
dropping or leaving stale state:
- a `W` or `MW` whose row-0 address falls inside the BD blockwrite range (`[BD_BASE, BD_END)`) -- `"touches a BD
  word directly (not a block write)"`;
- an `MW` at a task-queue register address -- `"touches a task-queue register"`;
- a `BW` whose written byte range overlaps the BD range or any queue register but is not a clean, 8-word,
  BD-stride-aligned single-BD write -- `"is not a clean 8-word BD blockwrite (touches BD or task-queue register
  state)"` (this one check covers both "not exactly 8 aligned words" and "range covers a queue register", since a
  clean aligned 8-word write can, by the BD/ctrl-register layout, never reach a queue address);
- a `PATCH` whose target is not `BD + 4` on row 0 -- `"does not target a BD address word"`;
- a pushed BD whose word 7 bit 25 (valid) is clear -- `"... pushed BD N on shim C has valid=0"`, checked in
  `_chain` (now takes a `where` argument for this message) at push time, so it fires as soon as such a BD is
  pushed, not only if/when it is later found to be a control BD.
A plain `W`/`MW` to a shim DMA channel ctrl register (not a queue register, not the BD range) is deliberately left
unflagged: `test_controller_id_matches_host_maskwrites` (already landed) shows every build issuing an ordinary,
compile-time `MW` there for the token controller-id field, so refusing it would be a false positive on every real
build; only a *runtime* (UPDREG) write to that register is refused (R1).

**R4 (Important 3 -- design_device / LOAD_PDI consistency, plan-mandated)**. Added `_pdi_device(prj, pdi_id)`
(resolves a LOAD_PDI id to its PDI file's basename, the same rule `cdo_decode.pdi_records` already uses) and
`check_pdi_device(prj, ev, dname, where)`, called in `load_entry` right after `dname = sbx_model.design_device(...)`
is computed: it raises `"... LOAD_PDI id N names device 'X', but the walk uses design device 'Y'"` for any
`LoadPdi` event in the entry's own `ev` whose PDI names a device other than `dname`, unless that PDI is the control
overlay's own PDI (which `sbx_model.design_device`'s candidate filter already excludes by name, so it is never a
legitimate "match" to check against). Docstring's false "one intermediate read" claim is corrected: the module now
says design_device's name comes from `npu_materialized.mlir` and the routed switchbox model from
`input_physical.mlir` -- two intermediate reads, not one.

**Concern (R4), with evidence.** Investigated whether an entry ever carries a LOAD_PDI naming the same device
`sbx_model.design_device` returns for it. On the r17 "column"/"span" fixtures and on sampled r18/r19/r20 baselines,
only the `init` entry ever carries a real `LOADPDI` TXN op, and it always names the control overlay PDI itself
(`ctrl_pkt_overlay.pdi`, id 3/10/14 depending on the build) -- e.g. for `17-whole-array-matmul/build_t0d_r17column`:
`init` decodes to `LOADPDI` id 3 -> `ctrl_pkt_overlay.pdi`, while `sequence` (the only entry with a
`ctrl_packet_file`, hence the only one `design_device` is ever computed for) decodes to **no** `LOADPDI` op at all,
even though its own `npu_materialized.mlir` runtime-sequence text contains `npu.load_pdi {device_ref =
@sequence_config}` (the source `design_device` reads). The same pattern holds on `18-reconfig-scaling/c0_r18_*`,
`19-ctrl-multicast-bench/c0_r19_*` and `20-decode-union/c0_r20_*`: every `config_N`/named entry with a
`ctrl_packet_file` has zero `LOADPDI` ops in its decoded TXN. This matches this project's known PDI-dedup mechanism
(memory: "Oracle reference = same build ... overlay routes change switch writes"): the design-device PDI load is
present at the MLIR level but is deduplicated out of the TXN stream when the device is already resident, so there
is no TXN-level ground truth to cross-check for exactly the entries that need `design_device`'s answer. The
`init` entry's own real LOAD_PDI is, by construction, always the overlay PDI, which is excluded from candidacy, so
it can never legitimately match or mismatch a `design_device` name either. `check_pdi_device` is implemented as
specified and is exercised by unit tests, but on every sampled build (including the four R6 baselines below) it
never has a `LoadPdi` event to check, so it is currently a no-op in practice, guarding only a scenario (a
future/different build where an entry's own TXN does carry the design device's LOAD_PDI) that does not occur in
the builds available here. Reported per ruling R4's "report it as a concern with the evidence" branch; not
loosened, not removed.

**R5 (Important 4 -- coverage checked only by total)**. Factored the packet-range walk into `_bd_packets(pkts,
index, boff, bwords, where)`: it raises `"... starts inside a packet"` (unchanged message, same condition as
before) and now also `"... packet N (offset O) runs past the BD's end"` when a packet starts inside `[boff, boff +
bwords)` but its own span (`2 + len(data)` words) would run past `boff + bwords`. `load_entry` now accumulates a
`visits` counter per packet index across all of the entry's control pushes/BDs and calls a new
`check_coverage(pkts, visits, where)` once, after the event loop, which raises `"... N of M payload packets are not
each covered exactly once by a control BD: [...]"` listing the first offending indices if any packet's visit count
is not exactly 1 (0 = gap, >1 = overlap). The pre-existing `sum(BD.words) == len(words)` check (used only to pick
`e.control_arg`) is unchanged and stays as the first, coarser gate; this is a second, precise gate on the same
data.

## Covering tests (all in `test_sync_sat.Model`, `$T/test_sync_sat.py`)

| Finding | Test(s) |
|---|---|
| R1 raise (queue/ctrl register) | `test_updreg_on_queue_or_ctrl_register_refused` |
| R1 no false refusal (other UPDREG) | `test_updreg_elsewhere_recorded_unknown` |
| R1 exhaustive dispatch | `test_host_events_unmodelled_kind_refused` |
| R2 repeat recorded | `test_push_records_repeat` |
| R2 control-push refusal | `test_control_push_repeat_refused` |
| R3 W/MW to BD word | `test_w_and_mw_to_bd_word_refused` |
| R3 MW to queue register | `test_mw_to_queue_register_refused` |
| R3 BW not clean 8 words / spills into queue range | `test_bw_not_a_clean_bd_write_refused` |
| R3 valid bit | `test_pushed_bd_invalid_refused` |
| R3 PATCH off target | `test_patch_off_target_refused` |
| R4 mismatch refused | `test_pdi_device_mismatch_refused` |
| R4 overlay PDI never a mismatch | `test_pdi_device_overlay_pdi_is_never_a_mismatch` |
| R5 packet crosses BD end | `test_packet_crossing_bd_end_refused` |
| R5 gap/overlap coverage | `test_packet_coverage_gap_and_overlap_refused` |
| (sanity) real control pushes have repeat 0 | `test_model_r17_column` (added assertion) |

## RED evidence

Built the pre-fix `sync_model.py` back in place (`git show HEAD~1:.../sync_model.py`, i.e. the state before this
fix commit) with the fixed `test_sync_sat.py` on top, and ran the `Model` class:

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_sync_sat.Model -v
test_bw_not_a_clean_bd_write_refused ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_control_push_repeat_refused ... ERROR (TypeError: Push.__init__() got an unexpected keyword argument 'repeat')
test_host_events_unmodelled_kind_refused ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_model_r17_column ... ERROR (AttributeError: 'Push' object has no attribute 'repeat')
test_mw_to_queue_register_refused ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_packet_coverage_gap_and_overlap_refused ... ERROR (AttributeError: module 'sync_model' has no attribute 'check_coverage')
test_packet_crossing_bd_end_refused ... ERROR (AttributeError: module 'sync_model' has no attribute '_bd_packets')
test_patch_off_target_refused ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_pdi_device_mismatch_refused ... ERROR (AttributeError: module 'sync_model' has no attribute 'check_pdi_device')
test_pdi_device_overlay_pdi_is_never_a_mismatch ... ERROR (AttributeError: module 'sync_model' has no attribute 'check_pdi_device')
test_push_records_repeat ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_pushed_bd_invalid_refused ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_runtime_bd_and_missing_bd_refused ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_updreg_elsewhere_recorded_unknown ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_updreg_on_queue_or_ctrl_register_refused ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
test_w_and_mw_to_bd_word_refused ... ERROR (TypeError: host_events() takes 2 positional arguments but 3 were given)
Ran 19 tests, FAILED (errors=16)
```
16 of 19 tests in the class went red (the other 3 -- `test_packet_list_refuses_non_write`, `test_model_resolves_by_
basename`, `test_runlist_unknown_entry` -- are unaffected by this round's fixes and stayed green, as expected).

## GREEN evidence

Restored the fixed `sync_model.py`:
```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_sync_sat.Model -v
Ran 19 tests in 0.033s
OK

$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 108 tests in 5.637s
OK
```
94 (prior) + 14 new tests = 108. (`test_model_r17_column` gained an assertion rather than becoming a new test, so
the count is +14, not +15.)

## pre-commit

Same as round 1: `black` reformatted both files on the first run (whitespace only, diff-checked), clean on the
second run; `ruff check`/REUSE/copyright all Passed. Re-ran the tools suite after reformatting -- still 108 OK.

## R6: no false refusals on shipped (c0) baselines

`sync_model.load(prj)` on one c0 baseline per rung, no arguments beyond the project path (default runlist,
default `rows`), all in-process (no device, no llama):

```
17-whole-array-matmul/c0_r17_c2_span_ps1/overlay_1_ctrlpkt.prj:
  entries=1 init_events=1 events=408 pushes=22 ctl_pushes=12 payload_writes=5067 rows=6 seed=no
18-reconfig-scaling/c0_r18_span_ps1/overlay_8_ctrlpkt_n16_mcast_span.prj:
  entries=8 init_events=1 events=8256 pushes=272 ctl_pushes=144 payload_writes=69312 rows=6 seed=no
19-ctrl-multicast-bench/c0_r19_c2_off_ps1/overlay_2_ctrlpkt_c2.prj:
  entries=2 init_events=1 events=508 pushes=28 ctl_pushes=24 payload_writes=2148 rows=6 seed=no
20-decode-union/c0_r20_span_ps1/union.prj:
  entries=12 init_events=1 events=9718 pushes=416 ctl_pushes=191 payload_writes=52728 rows=6 seed=no
```
No `SystemExit` on any of the four; all completed well under a second each. No repeats, no invalid BDs, no
unmodelled BD/queue writes, and no PDI/design-device mismatches were found on these baselines -- consistent with
the R4 concern above (none of these entries carry a LOAD_PDI to mismatch in the first place). Did not run against
the llama builds (being rebuilt by another agent, per instruction).

## Deferred (per controller instruction, not done this round)

`packet_list` short-tail handling, `plus % 4` (non-word-aligned DDR patch) validation, giving payload-triggered
("payload"-source) pushes their own `bds=[]` semantics review, basename-test strengthening, and the `_walk` memo
dict's key/value shape. None of these were touched.

## Files changed (this round)

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sync_model.py`
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py`

## Commit

`c9ebc5ec4` `reconfig: sync_model -- refuse runtime pushes, repeats, unmodelled BD writes; per-packet coverage`
(subject-only, no body, no AI trailer).

---

# Fix round 2 (opus re-review, scoped)

Commit `4cf3deead` `reconfig: sync_model -- any push over a run-time BD is refused; checks proven wired`.

R2, R3, R4, R5, R6 were verdicted ADDRESSED by the scoped re-review; this round's changes are all under the one
finding left open (R1's BD-word clause) plus the cheap wiring/documentation items also asked for in the same
message.

## Changes

**R1, closed.** `_chain` (called from `host_events` for every queue push, before any control/data classification
exists) now raises as soon as its chain reaches a BD carrying a run-time-set word, for **any** push:
`f"{where}: BD {bd} on shim {col} word(s) {sorted(words)} set at run time (UPDATE_REG)"`, naming the entry (via
`where`), the BD id, and the specific word index/indices UPDATE_REG touched. Previously this was deferred to
`require_known`, called only once a push had already been classified `control` in `load_entry` -- so a *data* push
(or any push not yet classified) whose chain reached the same stale BD said nothing, per the review's exact
scenario (a data push's real `next_bd` silently walking into a control BD, or a runtime length change feeding the
`tot[b.arg]` control-argument vote unnoticed).

To do this, `unknown` moved from a `set` of `(col, bd)` to a `dict` of `(col, bd) -> set of word indices`, so the
message can name the actual word(s) touched (word index = `((off - BD_BASE) % BD_STRIDE) // 4`), not just the BD.
A subsequent *clean* full 8-word blockwrite to that BD clears the entry (`unknown.pop(...)`, was `.discard(...)`
on the old set), same as before. `require_known` is kept (still part of the documented Task 4 interface, and still
directly testable) but is now, in practice, dead code reachable only through a hand-built `Push`/`BD` bypassing
`_chain` -- since `_chain` refuses before any `Push` can ever carry an unknown BD, `require_known`'s own check
never fires from the real `load_entry` path any more. Its message dropped the now-inaccurate "control BD" wording
(`"BD {b.bd} ..."` instead of `"control BD {b.bd} ..."`), since the field it reads is not control-specific.
`BD.unknown`'s field default is unchanged (`False`); `_chain` no longer ever constructs a `BD` with it `True` (the
call now always raises first), so the field stays for interface compatibility but is no longer load-bearing from
the normal path. Module docstring corrected: it now says "any push -- control or data -- whose BD chain reaches a
BD word set at run time" raises, replacing the earlier "a control push with ..." framing that overstated (in the
review's word) what was actually checked.

**Also fixed (typing/docs, no behaviour change).** `HostWrite.value` is now annotated `int | None`, and the
dataclass carries a docstring: "When `unknown` is set (an UPDATE_REG at run time), `value` is None and `mask` is
not meaningful -- check `unknown` before reading either." `check_pdi_device`'s docstring now states the overlay
exemption explicitly and that the check applies only from `load_entry`'s payload path, i.e. only to entries with a
`ctrl_packet_file` (an entry with no payload, such as `init`, never reaches it). The "Critical 1:" review-ID prefix
was dropped from `test_updreg_on_queue_or_ctrl_register_refused`'s comment (rationale text kept).

## Tests added (all in `test_sync_sat.Model`)

- `test_data_push_over_unknown_bd_refused`: the same unknown-BD scenario as the existing
  `test_runtime_bd_and_missing_bd_refused`, but reached through an S2MM (never-control) push instead of an MM2S
  one -- proving the refusal does not depend on, or wait for, control/data classification, which does not exist
  yet at this layer.
- `test_runtime_bd_and_missing_bd_refused` (modified): now asserts the "set at run time" `SystemExit` comes
  directly out of `host_events` (wrapping the whole call), not out of a separate, later `require_known` call on a
  successfully-built `Push`, since `host_events` can no longer build such a `Push` at all.
- `test_require_known_checks_bd_flag_directly`: `require_known` exercised directly against a hand-built
  `Push`/`BD(unknown=True)`, since the real `load_entry` path can no longer produce one.
- `test_bw_covering_only_a_queue_register_refused`: a `BW` at `0x1D200` (the shim ctrl register, one word before
  the first queue register) exercising the "touches a queue register" arm of the BW check on its own, with zero
  overlap with the BD range (the other existing BW test, `test_bw_not_a_clean_bd_write_refused`, only exercised
  cases that also overlapped the BD range).
- `test_load_entry_calls_require_single_shot`, `test_load_entry_calls_check_pdi_device`,
  `test_load_entry_calls_check_coverage`: each `mock.patch.object(sync_model, "<name>", wraps=sync_model.<name>)`
  around a real `sync_model.load_entry(r17("column"), "sequence", inst, {})` call, then asserts `m.called`. `wraps=`
  keeps the real check running (so these do not weaken anything), while proving `load_entry` actually calls it --
  not just that the function works when called directly, which is all the round-1 unit tests proved.

## RED evidence

**R1's own fix.** Restored the pre-round-2 (`git show HEAD` at the time, i.e. commit `c9ebc5ec4`) `sync_model.py`
under the new `test_sync_sat.py` and ran the `Model` class:
```
test_data_push_over_unknown_bd_refused ... FAIL (AssertionError: SystemExit not raised)
test_runtime_bd_and_missing_bd_refused ... FAIL (AssertionError: SystemExit not raised)
Ran 25 tests in 0.054s
FAILED (failures=2)
```
The other 23 tests (including the three new `load_entry`-wiring tests, since `require_single_shot`/
`check_pdi_device`/`check_coverage` already existed and were already called from round 1) stayed green, as
expected -- only the two tests pinning the newly-universal `_chain` refusal went red. Restored the fixed
`sync_model.py`; all 25 pass.

**Wiring proof, by temporarily removing each call from `load_entry` (one at a time) and restoring it:**
```
# require_single_shot(x, where) commented out:
$ python3 -m unittest test_sync_sat.Model.test_load_entry_calls_require_single_shot -v
FAIL: AssertionError: False is not true
# restored; then check_pdi_device(prj, ev, dname, where) commented out:
$ python3 -m unittest test_sync_sat.Model.test_load_entry_calls_check_pdi_device -v
FAIL: AssertionError: False is not true
# restored; then check_coverage(pkts, visits, where) commented out:
$ python3 -m unittest test_sync_sat.Model.test_load_entry_calls_check_coverage -v
FAIL: AssertionError: False is not true
# restored
```
Each removal was confirmed to break exactly its own test and no others (checked by running the full `Model` class
after each removal); all three calls are back in place in the committed code (verified by `grep` before commit).

## GREEN evidence

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_sync_sat.Model -v
Ran 25 tests in 0.054s
OK

$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 114 tests in 5.525s (later run: 5.533s)
OK
```
108 (prior) + 6 new tests = 114.

## pre-commit

Same as prior rounds: `black` reformatted both files on the first run (whitespace only), clean on the second;
`ruff check`/REUSE/copyright Passed. Re-ran the tools suite after reformatting -- still 114 OK.

## R6: no-false-refusal sweep, now including llama

Re-ran the four c0 baselines (unchanged from round 1's numbers, confirming this round's `_chain` change caused no
regression on shipped builds):
```
17-whole-array-matmul/c0_r17_c2_span_ps1/overlay_1_ctrlpkt.prj: entries=1 events=408 pushes=22 ctl_pushes=12 payload_writes=5067
18-reconfig-scaling/c0_r18_span_ps1/overlay_8_ctrlpkt_n16_mcast_span.prj: entries=8 events=8256 pushes=272 ctl_pushes=144 payload_writes=69312
19-ctrl-multicast-bench/c0_r19_c2_off_ps1/overlay_2_ctrlpkt_c2.prj: entries=2 events=508 pushes=28 ctl_pushes=24 payload_writes=2148
20-decode-union/c0_r20_span_ps1/union.prj: entries=12 events=9718 pushes=416 ctl_pushes=191 payload_writes=52728
```

Then `sync_model.load(prj)` on the two llama arms (read-only; `.prj` here is the build's `fused_op_fused.mlir.d`
directory, which is what `ctrl_pkt_overlay_config.json` and the other JSON-named files actually live beside on
these builds -- there is no literal `.prj`-suffixed directory under `build_elf` for either arm):
```
$TMPDIR/llama_run/build_elf/ctrlpkt_parallel_column/fused_op_fused.mlir.d
$TMPDIR/llama_run/build_elf/ctrlpkt_span/fused_op_fused.mlir.d
```
Both **refuse**, at the first entry in JSON instance order that hits it:
```
ctrlpkt_parallel_column: op5_StridedCopy_5: BD 1 on shim 0 word(s) [1] set at run time (UPDATE_REG)
ctrlpkt_span:            op5_StridedCopy_5: BD 1 on shim 0 word(s) [1] set at run time (UPDATE_REG)
```
`sync_model.load` aborts on the first `SystemExit`, so a per-entry sweep (`load_entry` in a loop, catching
`SystemExit` per entry instead of letting `load` abort) was run to characterize the full scope on both arms
(instance order, in-process, all reads, no writes anywhere under `build_elf`):
```
[parallel_column] entries=322 ok=306 refused_entries=16 events(ok only)=227608 pushes=12135 ctl_pushes=4524 payload_writes=880835 (3.0s)
  refused group 'op5_StridedCopy': 16 entries, e.g. op5_StridedCopy_5: ...: BD 1 on shim 0 word(s) [1] set at run time (UPDATE_REG)
[span] entries=322 ok=306 refused_entries=16 events(ok only)=286372 pushes=24638 ctl_pushes=17027 payload_writes=880835 (3.0s)
  refused group 'op5_StridedCopy': 16 entries, e.g. op5_StridedCopy_5: ...: BD 1 on shim 0 word(s) [1] set at run time (UPDATE_REG)
```
Every refusal, on both arms, is in the `op5_StridedCopy_*` family (16 of that op's 16 occurrences across the
16-layer model, on both arms -- i.e. this op refuses every single time it appears, consistently, not
intermittently), always at shim column 0, BD 1, word 1 (the BD's address word).

**Finding (not loosened): `op5_StridedCopy`'s BD address word is set twice -- once by a static DDR patch, once at
run time.** Decoding `op5_StridedCopy_5`'s TXN directly shows the pattern for BD 1 on shim 0:
```
BW    addr=0x1d020 col=0 row=0 off=0x1d020 n=8            # BD 1 blockwritten (8 words)
PATCH addr=0x1d024 col=0 row=0 off=0x1d024 arg=2 plus=12597248   # BD 1's address word (word 1) patched to arg 2 + a static byte offset
UPDREG addr=0x1d024 col=0 row=0 off=0x1d024                # the SAME word then set again at run time
```
The DDR patch sets BD 1's address word to a compile-time-known argument-relative offset (the usual mechanism this
module already models); immediately after, an `UPDATE_FROM_SCRATCHPAD` (`UPDREG`) overwrites that same word again,
at run time, from a scratchpad value. This is consistent with `StridedCopy`'s purpose (copying a slice whose
position depends on runtime state, e.g. the current decode iteration) and with `AIEDmaToNpu.cpp`'s dynamic-BD
path (`NpuUpdateRegOp`/`NpuCreateScratchpadOp`, the "iteration_current" mechanism referenced around
`AIEDmaToNpu.cpp:422-436`): the real delivered address is genuinely runtime-dependent, so the model correctly
cannot determine which tiles this op's control payload (if any of its packets are on the control argument) actually
reaches, and correctly refuses rather than silently resolving the chain against the stale, patch-only address --
exactly the failure mode Finding 1 described. This is reported as-is, per the controller's instruction; nothing in
`sync_model.py` was loosened, narrowed, or special-cased to let `op5_StridedCopy` through.

## Deferred (unchanged from round 1; not touched this round)

`packet_list` short-tail handling, `plus % 4` validation, payload-triggered pushes' `bds=[]` semantics review,
basename-test strengthening, `_walk`'s memo dict shape.

## Files changed (this round)

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sync_model.py`
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py`

## Commit

`4cf3deead` `reconfig: sync_model -- any push over a run-time BD is refused; checks proven wired` (subject-only,
no body, no AI trailer).

---

# Fix round 3 (opus re-review: round 2's ruling was too broad)

Commit `014e836ac` `reconfig: sync_model -- refuse run-time BD words the model reads; record the rest`.

Round 2's llama root-cause (a `StridedCopy` data BD's buffer-address word set at run time) showed the round-2
ruling ("any push, any unknown word, raises") was itself too broad: the model derives nothing from a data BD's
address, so refusing it made the tool unusable on llama's 322-entry runlist -- exactly the spec requirement this
tool exists to satisfy. This round replaces that blanket rule with a word-granular one.

## The shim BD word layout (cited, not re-derived from guesswork)

Read directly from the two sources the ruling named:
- `lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp:747-791` (`WriteBdToBlockWritePattern`'s `isShimNOCTile` branch):
  word 0 = `BufferLength`; word 1 = `BufferOffset` (address); word 2 = `EnablePacket`/`OutOfOrderId`/`PacketId`/
  `PacketType` (also carries the address's high bits); words 3-6 = D0/D1/D2 size and stride, burst length,
  iteration current/size/stride; word 7 = `NextBd`/`UseNextBd`/`ValidBd` and the lock fields.
- `third_party/aie-rt/driver/src/global/xaie2pgbl_params.h:16304-16429` (`XAIE2PGBL_NOC_MODULE_DMA_BD0_0` through
  `_7`): confirms the same field layout by register offset and bit position (e.g. `DMA_BD0_2_PACKET_ID_LSB` at 19,
  `DMA_BD0_7_NEXT_BD_LSB` at 27, matching the brief's original `xaie2pgbl_params.h:16419-16429` citation for word
  7's bits).

This module reads word 0 (`BD.words`, the control-argument vote and a chain's packet coverage), word 2 (a BD's
packet-enable/id/type fields -- a data BD's packet fields changing at run time could carry what looks like a
different, possibly control, packet id), and word 7 (chain traversal: next_bd/use_next/valid). It never reads
words 1 and 3-6 (buffer address, dims/strides), which the data-plane contract, not this safety model, covers. New
module constant `CRITICAL_BD_WORDS = {0, 2, 7}`, with the citations and the reasoning above as a source comment.

## Changes

**`_chain`** now computes, per BD, `words = unknown.get((col, bd), set())` and `fatal = words & CRITICAL_BD_WORDS`:
- `fatal` non-empty -> raises immediately, for **any** push (control or data), naming the entry, BD id and the
  fatal word(s) -- this is round 2's fix, now correctly scoped to only the words the model reads.
- otherwise, if `words` is non-empty (some data-plane word, e.g. the buffer address, was set at run time) -- no
  raise here. The returned `BD` now carries `unknown=True` and the new field `unknown_words` (the actual word
  indices, e.g. `(1,)`), instead of the round-2 all-or-nothing boolean.

**`Push`** gained a new field `unknown_words: tuple = ()` -- `(bd, word)` pairs aggregated across the push's BDs,
computed in `host_events` right after `_chain` returns. This is the push-level visibility the ruling asked for: a
data push carrying a data-plane-only unknown word is accepted and loads normally, but `p.unknown_words` shows
exactly what was set at run time (confirmed on the real llama build below), rather than the information vanishing.

**`require_known`** (called only once a push is confirmed control, in `load_entry`) is unchanged in structure but
now does real work again: since `_chain` only raises on `CRITICAL_BD_WORDS`, a control push carrying a data-plane
word set at run time (address, dims/strides) reaches `load_entry` with `BD.unknown=True` and is refused here --
"A CONTROL push over a BD with ANY run-time-set word raises" is satisfied by the combination of `_chain` (fatal
words, any push) and `require_known` (the remaining, data-plane words, control-only). Its message now lists the
actual unknown word indices (`word(s) {list(b.unknown_words)}`), matching `_chain`'s.

**`BD`** gained `unknown_words: tuple = ()` (appended after `unknown`, so existing positional construction is
unaffected). Module docstring rewritten to state the word-granular rule precisely (both the always-refuse set and
the accepted-and-recorded set), replacing round 2's overstated "any push, any unknown word" claim.

## Tests

- `test_runtime_bd_and_missing_bd_refused` (adjusted): the planted `UPDREG` moved from BD 0's word 1 (address, no
  longer fatal) to word 7 (`0x1D01C`, `next_bd`/`use_next`/`valid`) so the test still demonstrates an immediate,
  unconditional refusal.
- `test_data_push_over_unknown_bd_refused` (kept, per the round-3 instruction, rewritten to word-granularity):
  now loops over BD 0's word 0 (`0x1D000`, length), word 2 (`0x1D008`, packet fields) and word 7 (`0x1D01C`), each
  planted individually via an S2MM (never-control) push, each still refusing immediately -- i.e. round 2's core
  claim ("the refusal doesn't wait for control classification") still holds, now correctly scoped to
  `CRITICAL_BD_WORDS` only.
- `test_data_push_over_data_plane_word_accepted` (new): the same S2MM push, but the planted `UPDREG` is at word 1
  (`0x1D004`, address) -- `host_events` returns normally, and `p.unknown_words == ((0, 1),)` and
  `p.bds[0].unknown_words == (1,)` confirm the word is recorded rather than dropped.
- `test_require_known_checks_bd_flag_directly` (adjusted): the hand-built `BD` now also carries `unknown_words=(1,)`
  to match the richer field.

## RED evidence

Restored the pre-round-3 (round 2, commit `4cf3deead`) `sync_model.py` under the new `test_sync_sat.py` and ran the
`Model` class -- the accept case is exactly, and only, the false refusal the review diagnosed:
```
$ python3 -m unittest test_sync_sat.Model -v
test_data_push_over_data_plane_word_accepted ... ERROR
  SystemExit: x e: BD 0 on shim 0 word(s) [1] set at run time (UPDATE_REG)
test_require_known_checks_bd_flag_directly ... ERROR
  TypeError: BD.__init__() got an unexpected keyword argument 'unknown_words'
Ran 26 tests in 0.054s
FAILED (errors=2)
```
The first error is the round-2 code refusing exactly the address-word-only, data-push scenario the review says
must be accepted -- the direct RED evidence requested. (The second error is incidental: the round-2 `BD` dataclass
does not yet have the new `unknown_words` field; it is not a claim about round-2's *behaviour*, only that the
round-3 test uses a round-3-only constructor argument.) All other 24 tests, including the three round-1 wired
tests and round-2's `test_data_push_over_unknown_bd_refused` (still red-free here because it happens to only use
`CRITICAL_BD_WORDS` addresses, which round 2 also refused, just for the wrong reason), stayed green. Restored the
fixed `sync_model.py`; all 26 pass.

## GREEN evidence

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_sync_sat.Model -v
Ran 26 tests in 0.047s / 0.055s
OK

$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 115 tests in 5.405s / 5.535s
OK
```
114 (prior) + 1 new test = 115.

## pre-commit

Same as prior rounds: `black` reformatted both files on the first run (whitespace only), clean on the second;
`ruff check`/REUSE/copyright Passed. Re-ran the tools suite after reformatting -- still 115 OK.

## R6: the four c0 baselines and both llama arms

c0 baselines (unchanged from rounds 1-2, confirming no regression):
```
17-whole-array-matmul/c0_r17_c2_span_ps1/overlay_1_ctrlpkt.prj: entries=1 events=408 pushes=22 ctl_pushes=12 payload_writes=5067
18-reconfig-scaling/c0_r18_span_ps1/overlay_8_ctrlpkt_n16_mcast_span.prj: entries=8 events=8256 pushes=272 ctl_pushes=144 payload_writes=69312
19-ctrl-multicast-bench/c0_r19_c2_off_ps1/overlay_2_ctrlpkt_c2.prj: entries=2 events=508 pushes=28 ctl_pushes=24 payload_writes=2148
20-decode-union/c0_r20_span_ps1/union.prj: entries=12 events=9718 pushes=416 ctl_pushes=191 payload_writes=52728
```

`sync_model.load(prj)` on both llama arms (read-only; same `fused_op_fused.mlir.d` project dirs as round 2), full
322-entry default runlist (`entries=None`), no arguments beyond the project path:
```
ctrlpkt_parallel_column: entries=322 init_events=1 events=230296 pushes=12343 ctl_pushes=4668 payload_writes=881667 rows=6 seed=no (3.5s)
ctrlpkt_span:            entries=322 init_events=1 events=289188 pushes=24878 ctl_pushes=17203 payload_writes=881667 rows=6 seed=no (3.8s)
```
**322/322 on both arms -- no refusals.** No entry has any BD with an unknown word in `CRITICAL_BD_WORDS`, and no
control push in the runlist carries a BD with any other unknown word either (both arms fully classify their
control pushes without `require_known` firing). Spot-checked that the previously-refusing `op5_StridedCopy_5` now
loads and that its data push is recorded, not silent:
```
$ sync_model.load_entry(prj, "op5_StridedCopy_5", inst, {})
pushes with unknown_words: 2
  col=0 dir=0 chan=0 control=False unknown_words=((1, 1),)   # BD 1, word 1 (address) -- exactly the round-2 false refusal
```
Confirms the fix: the same BD/word that wrongly aborted the whole model in round 2 now loads as an accepted,
visibly-flagged data push. No remaining refusal to report on either llama arm this round.

## Deferred (unchanged; not touched this round)

`packet_list` short-tail handling, `plus % 4` validation, payload-triggered pushes' `bds=[]` semantics review,
basename-test strengthening, `_walk`'s memo dict shape.

## Files changed (this round)

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sync_model.py`
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py`

## Commit

`014e836ac` `reconfig: sync_model -- refuse run-time BD words the model reads; record the rest` (subject-only, no
body, no AI trailer).
