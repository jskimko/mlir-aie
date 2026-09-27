# Task 6a report: hop-presence check (FT9, FT9b)

Status: DONE_WITH_CONCERNS (the only concern is llama wall time; there are no REDs)
Commit: 5c8a5bc24 reconfig: sync_sat -- hop-presence check: walked hops must be in the decoded register image (FT9)

## Implemented (`$T/sync_sat.py`)
- `Walk.vals(k, own, others)` is now the only place the value-set expression is written. The two inline copies in
  `Walk.chain` (the invariant check and the snap image) call it (ruling 1). The suite stays green with the same
  count, and the smoke runs of the earlier layers are unchanged.
- `Walk.hops_ok` is called from `Walk.chain` at each new packet (`if pkt in x.hops`). It builds the value sets for
  each walked hop: slave cfg, 4 slots, walked masters and every other master of the tile. It caches the verdict per
  (pid, arb, msel, nslots, state, xstate) in `self.hop_cache` and reports `HOP-ABSENT` with packet, id, shim/MM2S,
  op, tile, port and amsel.
- Module-level `_slot_match`, `_carries` and `_hop_verdict(pid, arb, msel, cfg, slots, msts, extra=())`. The
  docstring states the `extra` parameter and all five conditions (ruling 2).
- `walk_problems(model)`: one `WALK` finding per entry of `Entry.problems`. It is not wired into anything; `check()`
  does not exist yet (ruling 3).
- One sentence added to the module docstring describing HOP-ABSENT. Comments carry no task or review IDs
  (ruling 4); the test's "R2-I1" tag is dropped and its rationale kept.

## Tests (`$T/test_sync_sat.py`, class `Hops`, the brief's 4 tests)
- RED before implementation: 2 errors (`AttributeError: module 'sync_sat' has no attribute '_hop_verdict'` /
  `walk_problems`). The FT9 and FT9b plants were green, with `red == []`.
- GREEN after: `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools` gives
  **Ran 150 tests, OK**. HEAD before was 146 (71 -> 75 tests in test_sync_sat.py, +4). The brief's "T0 + 36" is a
  plan-cumulative figure; the actual count is 146 + 4.
- The unplanted r17 column fixture has no HOP-ABSENT.
- FT9 plant (slot records of (0,0) South:3 dropped):
  `RED HOP-ABSENT sequence pass=0 packet 0 (id 15) of the chain on shim 0 MM2S 0 (op 15): hop (0,0) South:3 amsel<5>(3) is not in the register image: no slot matches id 15 in every possible value (['{0x0}', '{0x0}', '{0x0}', '{0x0}'])`.
  This matches the brief's prototype. More packets (ids 26, 23, 27, 29, 30, 31, which share the port) are also RED.
- FT9b plant: `... hop (0,0) South:3 amsel<5>(3) ...: a master the walk does not use (0xc0000045) also carries arbiter 5 msel 3: the packet goes elsewhere too`.
  This matches the brief.
- Pre-commit (`--hook-stage pre-push`): the first run had black reformat both files. The second run passed all
  hooks.

## Smoke run (read-only; token layer + register layer with the hop check; rules="both"; all four MODELS)
Script: `$TMPDIR/t6a/smoke.py`, log `$TMPDIR/t6a/smoke.log`. It counts hops by wrapping `Walk.hops_ok`, over both
passes. Nothing was written in the builds.

| build | entries | token RED | WALK | register RED (all 4 models) | hops checked (packets) | distinct verdicts | wall per model |
|---|---|---|---|---|---|---|---|
| 17/c0_r17_c2_span_ps1 | 1 | 0 | 0 | 0 | 6,420 (1,468) | 254-265 | 0.1-0.3 s |
| 18/c0_r18_span_ps1 | 8 | 0 | 0 | 0 | 131,904 (33,232) | 716 | 2.1 s |
| 19/c0_r19_c2_off_ps1 | 2 | 0 | 0 | 0 | 6,064 (2,072) | 71 | 0.1 s |
| 20/c0_r20_span_ps1 | 12 | 0 | 0 | 0 | 94,784 (24,764) | 581 | 1.6 s |
| llama ctrlpkt_parallel_column | 322 | 0 | 0 | 0 | 1,629,034 (484,284) | 690 | 27.0-27.3 s |
| llama op9_Softmax_9 only (`entries=["op9_Softmax_9"]`) | 1 | 0 | 0 | 0 | 1,244 | - | 0.02-0.24 s |

- Every rule on every build under every model has a RED count of zero: token, WALK, MUX-CLEARED, OVERLAY-ROUTE,
  CTRL-ID, CTRL-ID-HOST, UNKNOWN-HOST-WRITE and HOP-ABSENT.
- Hops checked is > 0 on every build, so the check is not vacuous anywhere.
- The whole script took 2 min 9 s in total.

## Self-review
- The code is the brief's, verbatim apart from black formatting, a docstring on `vals` / `walk_problems` /
  `_hop_verdict`, and the ruling 1 dedup. The landing semantics are untouched.
- The cache key includes the full value sets of every walked and extra master, so a cached verdict cannot be reused
  when any input differs.

## Concerns
1. **llama wall time rises about 8x**: 3.4 s -> about 27 s per model, about 110 s for four models.
   - The cause is the per-hop tuple construction over every master register of the tile (`extra`) for 1.6M hop
     visits. The verdict cache is hit almost every time (690 distinct).
   - It is still tractable. If Task 7's CLI runs all four models on llama, expect about 2 min.
   - A possible speedup, not done here because the brief's code is verbatim: key the cache on the value-set
     identities per tile, or skip hops whose keys have not changed since the last packet.
