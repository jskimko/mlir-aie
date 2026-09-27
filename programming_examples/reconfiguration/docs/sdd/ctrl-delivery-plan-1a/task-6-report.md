# Task 6 report: the register layer (FT3, FT4a, FT4b-x, FT4b-s)

Status: DONE_WITH_CONCERNS (concerns are observations, not failures; see below)

Commit: `ecc63122c` "reconfig: sync_sat -- register layer, value sets, host-MMIO rule, LOAD_PDI models (FT3, FT4a, FT4b-x, FT4b-s)"

## What was implemented
- `$T/sync_sat.py`: the brief's code appended verbatim in substance (`MODELS`, `CTRL_REGS`, `QUEUE_REGS`, `DIRN`,
  `rkey`, `_in_domain`, `fmt`, `hexs`, `overlay_invariants`, `landing`, `_group`, `Walk`, `register_layer`), with
  imports `functools`, `regmap`, `txn_decode` and `HostWrite, LoadPdi` from `sync_model` added (all used). The token
  layer is untouched. Module docstring gains a "Register layer" paragraph; docstrings on `_in_domain`,
  `overlay_invariants`, `landing`, `Walk` (the brief's interface text, without review IDs).
- Ruling 1: `Walk.host` -- a `HostWrite` with `unknown=True` to an in-domain key reports `UNKNOWN-HOST-WRITE`
  (naming entry, register via `fmt`, op index; report key `(k, x.at)`) and leaves the image unchanged; out of domain
  it returns before the check, like any host write. This happens before any use of `value`/`mask`.
- Ruling 2: `test_ft3_naive_skip_on_fixture` itself asserts the shim row is in the checked domain (row-0
  `OVERLAY-ROUTE` key count > 0, and every such key `_in_domain`) before its `== []` assertion.
  `test_overlay_invariants_cover_the_shim_row` kept as well.
- Ruling 3: no task/review IDs or dated history in committed comments (grep for `Task|review|2026-09` in both files: none).
- `$T/test_sync_sat.py`: `Registers` class with the brief's 7 tests plus `test_unknown_host_write_in_domain`
  (MUX write, RED `UNKNOWN-HOST-WRITE` only, detail names `(0,0)` and `op 7`) and
  `test_unknown_host_write_out_of_domain` (core tile (0,2) data memory 0x400, llama's RTP shape: clean).

## RED and GREEN evidence
- Failing first: `python3 -m unittest test_sync_sat.Registers` -> 9 errors: 7x `AttributeError: module 'sync_sat'
  has no attribute 'register_layer'`, 2x `... 'overlay_invariants'`.
- After: `Registers` 9/9 OK. Full suite `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m
  unittest test_tools`: 132 before -> **141 OK** (+9). The brief's "T0 + 32" is a plan-cumulative figure that does
  not match this branch's actual running count; the delta here is exactly the 9 tests added.
- Plants: FT3 synthetic red/green; FT3 on the r17 column fixture clean unplanted (`== []` holds: no finding on a
  shipped fixture), red `MUX-CLEARED` in `sequence` pass 0 when the in-chain 0x4400 is folded to 0x4000; FT4a red
  `CTRL-ID` on shim 0 only, clean without plant; FT4b-x red under `both`, green under `stream`, clean without plant;
  FT4b-s red under both rule sets; CTRL-ID-HOST detail carries "expected 15 (columnWiseUniqueIDs=true, rows=6)".
- r17 column fixture invariants: 270 keys = 198 tile-row OVERLAY-ROUTE + 64 row-0 OVERLAY-ROUTE + 8 row-0
  MUX-CLEARED (matches the brief's 64 of 270).

## Pre-commit
`pre-commit run --hook-stage pre-push --files sync_sat.py test_sync_sat.py`: black reformatted both (wrapping
only); second run all Passed/Skipped. Suite rerun after black: 141 OK.

## Smoke run (read-only; token layer + register layer, rules="both", all four MODELS)
Script `$TMPDIR/t6/smoke.py` (only `sync_model.load`, `token_layer`, `register_layer`; nothing written in the builds).

| build (.prj) | entries | load | token RED | over/apply | over/skip | reset/apply | reset/skip |
|---|---|---|---|---|---|---|---|
| 17/c0_r17_c2_span_ps1 (overlay_1_ctrlpkt.prj) | 1 | 0.0 s | none | 0 RED, 0.2 s | 0, 0.0 s | 0, 0.0 s | 0, 0.0 s |
| 18/c0_r18_span_ps1 (overlay_8_ctrlpkt_n16_mcast_span.prj) | 8 | 0.1 s | none | 0, 0.2 s | 0, 0.2 s | 0, 0.2 s | 0, 0.2 s |
| 19/c0_r19_c2_off_ps1 (overlay_2_ctrlpkt_c2.prj) | 2 | 0.0 s | none | 0, 0.0 s | 0, 0.0 s | 0, 0.0 s | 0, 0.0 s |
| 20/c0_r20_span_ps1 (union.prj) | 12 | 0.1 s | none | 0, 0.2 s | 0, 0.2 s | 0, 0.2 s | 0, 0.2 s |
| llama build_elf/ctrlpkt_parallel_column (fused_op_fused.mlir.d) | 322 | 3.4 s | none | 0, 3.5 s | 0, 3.4 s | 0, 3.4 s | 0, 3.4 s |

RED count by rule: zero for every rule (MUX-CLEARED, OVERLAY-ROUTE, CTRL-ID, CTRL-ID-HOST, UNKNOWN-HOST-WRITE) on
all five builds under all four models. llama is tractable (about 3.4 s per model).

Sanity that the layer is exercised (`$TMPDIR/t6/sanity.py`, one entry pass): in-domain control payload writes
351 / 8384 / 244 / 6614 / 139883; in-domain host writes 36 / 480 / 54 / 683 / 19980; overlay invariants 280 / 346 /
264 / 280 / 270; llama carries 16 unknown (UPDATE_REG) host writes, all out of domain, so no UNKNOWN-HOST-WRITE.

## Concerns
1. (Corrected in fix round 1.) The four LOAD_PDI models CAN diverge on shipped builds: pass 1 re-runs init's
   LoadPdi as a repeated load of the same PDI (skip vs apply), and "reset" clears the image at each applied load.
   They happened not to diverge on the five builds smoked. The original claim that they cannot differ was wrong.
2. At the end of every smoke walk no settled register is multi-valued; the value-set machinery only widens under
   plants in these builds. Consistent with green, noted so the checkpoint does not read it as broad coverage.
3. `UNKNOWN-HOST-WRITE` leaves the image unchanged after reporting (it is RED already; widening to "any value"
   would only add cascaded reds).

## Files changed
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sync_sat.py
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py

## Fix round 1

Commit: `659bd6ea0` "reconfig: sync_sat -- host writes in a chain window survive its landing; LOAD_PDI model arms tested"

### Issue 1: a host write or LoadPdi inside a chain's window was dropped at its landing
- Fix (`Walk.land`): `Walk` tracks, per entry, the event index of the latest host write (`touched[k]`, set in
  `host`) and applied LoadPdi (`touched[k]` per in-domain record; `reset_at` for a "reset" load, which rewrites every
  key). At landing, if `max(touched.get(k, -1), reset_at) > s0` (the chain's push index), `vals |= self.view(k)`:
  the host/PDI result (which already carries the pending values) survives next to the chain's values. `self.at`
  holds the current event index; `touched`/`reset_at` reset at each entry (every chain lands within its entry).
- RED evidence (new tests on the pre-fix code, all wrongly clean):
  - `test_host_write_in_a_chain_window_survives_its_landing` (probe A): `AssertionError: [] != ['CTRL-ID']`.
  - `test_host_mux_write_in_a_chain_window_survives_its_landing` (probe B): `[] != ['MUX-CLEARED']`.
  - `test_load_pdi_in_a_chain_window_survives_its_landing` (the same drop via a LoadPdi, PDI 5 writing Mux 0):
    `[] != ['MUX-CLEARED']`.
  Each A/B test also asserts the no-chain control is red with the same rule. GREEN after the fix.

### Issue 2: LOAD_PDI model arms untested
- `pdi_models(pdi)` helper: init loads PDI 3 (Mux MW 0xC00=0x400); the entry loads `pdi` = [MW Mux mask 0x800 val 0],
  then `repair()`, then a col-0 control push and its sync.
  - `test_load_pdi_models_diverge_on_a_repeated_pdi` (pdi 3): over/apply [], over/skip [], reset/apply
    MUX-CLEARED, reset/skip [] -- exactly the reviewer's pattern.
  - `test_load_pdi_skip_applies_a_different_pdi` (pdi 4): reset/skip MUX-CLEARED too.
  - Test-fixture note: with `repair()` before the load (the first draft), "reset" also cleared the repair and added
    CTRL-ID; that is correct model behaviour, so the repair moved after the load (commented in the test). The
    check was not changed.
- Mutation checks (temporary, reverted): skip treated as apply -> the pdi-3 test fails; reset treated as over ->
  both tests fail.

### Minors
- CTRL-ID-HOST detail prints `(x.value & x.mask & regmap.CONTROLLER_ID_MASK) >> 8`.
- The UNKNOWN-HOST-WRITE branch marks the key dirty before returning.
- Comment at the packet check: own[k] replaces view(k) even for trails the chain has not written; safe because the
  chain's first packet check, before any of its own writes, already checked view(k).

### Gates
- Tools suite: 141 -> **146 OK** (+5).
- pre-commit (pre-push stage) on both files: all Passed/Skipped (black reformatted, rerun clean).
- Smoke run (same five builds, rules="both", all four MODELS, token layer too): **zero RED for every rule** on all
  five. Wall time per model is unchanged: r17 0.0-0.1 s, r18 0.2 s, r19 0.0 s, r20 0.2 s, llama 3.4-3.5 s (load
  3.4 s, token layer 0.2 s).
- Instrumented count (`$TMPDIR/t6/fired.py`): the new landing union fired 0 times on the shipped builds (landed
  keys 658 / 16640 / 484 / 13004 / 274972; none had a host write or LoadPdi inside its chain's window). So the fix
  changes no shipped verdict: it closes a gap that synthetic plants reach.
