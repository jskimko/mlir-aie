# Task 3 report: Wormhole deadlock check

Status: DONE. Commit `11df66988 reconfig: rung 19 tools -- conservative wormhole deadlock check over control and data worms` (subject only, no trailers).

## Implementation
- `tools/wormhole.py` is the brief's step 2 code, taken verbatim. black then reformatted it: line wrapping only, no logic change.
- `tools/test_tools.py`:
  - `import wormhole` goes at the top with the other imports, per the ruling (ruff E402).
  - Adds class `Deadlock` with the brief's 4 unit tests, plus `test_tct_legs_are_modelled` (step 4) and one planted real-fixture test, `test_planted_undrained_prefix_is_a_cycle`.
- Interfaces confirmed against sbx_model.py:
  - `walk` / `walk_from` still return `(first trail per tile, sorted hops, problems)`, and `hops` elements are `(c, r, bundle, ch, (arbiter, msel))`. So `a[0]` / `am[0]` is the arbiter, the same as in the `dev.rules` amsels.
  - The walk collects `hops` over every path, so `walk` gives the same resource set as `walk_all`. That means `walk` is correct here and I did not change it.
  - The walk's LOOP and DUPLICATE problems go into `problems` and make the verdict UNSAFE, which is the intended conservative behaviour.
- Deviations from the brief:
  - None in the code.
  - Step 3 expected 4 OK, not 5, per the ruling.
  - The planted test sits in `Deadlock` (it needs XCOL_FIXTURES, like the Artifacts tests).
  - `epoch_worms` keeps the brief's `open().read()` without `with` (deferred item). Tests run with `-W ignore::ResourceWarning` to quiet the sbx_model warnings.

## Model checks (for mis-modelling, per the ruling)
- **Config device name.** `f"{entry}_config"` exists in every prj: `config_1_config` / `config_2_config` in the rung 19 fixtures and `sequence_config` in rung 17 (entry `sequence`). The config devices carry the full overlay control rules: the counts match `ctrl_pkt_overlay`.
- **One arbiter per master.** Across all 13 prjs, no master port is driven by amsels from more than one arbiter. So each master and link is covered by its arbiter resource, and no extra master-port resource is needed.
- **Data worms.**
  - The rung 19 config devices have 0 packet data rules (their data is circuit-switched, so it takes no arbiter and cannot hold one), so they have no data worms.
  - Rung 17 has 2 to 5 data pids, each at the shim (c,0) plus the memtile (c,1).
  - A data worm is the union over every port with a rule matching the pid. This is a superset of any real flow's resources, and flows that reuse a pid are merged into one worm; both only add edges, so the check stays conservative.
- **TCT legs.** Only the shim TileControl slaves (row 0, id 15, 8 per device) carry rules. Each leg leaves South at once and holds `((c,0), 3)`. Core-tile TileControl slaves have no rules in these builds, so they have no legs to model.
- **Epoch structure.**
  - Per epoch there are 8 TCT worms. There are 1, 2 or 8 control worms (1 to 4 in the pinned `COLS=2|4` builds, 2 or 8 in `c2_*`) and 0 to 5 data worms.
  - Walk problems: 0 in every prj.

The model needed no fix.

## TDD evidence
- **RED** (step 1): `python3 -m unittest test_tools.Deadlock -v` gives `ModuleNotFoundError: No module named 'wormhole'` (test_tools.py line 19, import failure).
- **GREEN** (step 3): `Ran 4 tests ... OK`.
- **Deadlock class with both new tests:** `Ran 6 tests ... OK`.
- **Full suite:** `XCOL_FIXTURES=<bench> XCOL_R17=<rung17> python3 -W ignore::ResourceWarning -m unittest test_tools` gives `Ran 25 tests ... OK`. Without the env vars, the two fixture tests FAIL by design.
- **Planted test:** red on the plant, SAFE on the unplanted baseline; both are asserted in the same test. I also checked it by hand, see below.

## Step 4 verdict table
The step 4 loop ran over 13 prjs. `c4_span` has no prj: it fails at build by design, so the loop skips it.

| prj | verdict | findings |
|---|---|---|
| build_t0d_col4 | SAFE | 0 |
| build_t0d_off4 | SAFE | 0 |
| build_t0d_span | SAFE | 0 |
| build_t0d_span_ser | SAFE | 0 |
| r17 build_c2_column | SAFE | 0 |
| r17 build_c2_off | SAFE | 0 |
| r17 build_c2_span | SAFE | 0 |
| r17 build_c4_column | SAFE | 0 |
| r17 build_c4_off | SAFE | 0 |
| r17 build_c4_spanblind | SAFE | 0 |
| r17 build_c8_column | SAFE | 0 |
| r17 build_c8_off | SAFE | 0 |
| r17 build_c8_span | SAFE | 0 |

Totals: 13 SAFE, 0 UNSAFE.

Resources shared within an epoch with a control worm involved, over all prjs:
- The only one is r17 `c2_{column,off,span}`: `ctl:B_L3L2_1_shim_alloc` and `data1` both hold `((1,0), 4)`. That is one resource, so no cycle. The control worm here rides a data-named alloc on the same shim channel as `data1`.
- Everywhere else, no worm shares any resource with a control worm. Each column's control worm stays in its own column. The cross-column prefix is drained before the neighbouring column's residuals start. The TCT legs use arbiter 3 and the control routes use 4 and 5.

## UNSAFE classification table
There are no UNSAFE verdicts, so there is nothing to classify: 0 false alarms, 0 latent hazards.

For Task 7, the one near miss is the single-resource share above, `((1,0), 4)` in r17 c2_*. It is SAFE by construction.

## Real-fixture plant (F0d on a real prj)
Every real fixture is SAFE, so the plant turns a SAFE fixture UNSAFE: `test_planted_undrained_prefix_is_a_cycle`.
- **The edit.** The test removes `aiex.dma_await_task(%0)` from `build_t0d_span`'s `ctrlpkt_to_dma.mlir`. That is the await that drains the column-0 multicast prefix (id 28, which reaches column 1's members).
- **What it causes.** The prefix and column 1's residual worm then share epoch 0, and both hold arbiter 5 at (1,2) and at (1,3):
  - `ctl:ctrlpkt_col0_mm2s_chan0` holds `{(0,0)4, (0,0)5, (0,1)4, (0,1)5, (0,2)5, (0,3)5, (1,2)5, (1,3)5}`. It enters (1,2) from the West.
  - `ctl:ctrlpkt_col1_mm2s_chan0` holds `{(1,0)4, (1,0)5, (1,1)4, (1,2)4, (1,2)5, (1,3)5}`. It enters (1,2) from (1,1) below.
- **Output:** `config_1 epoch 0: CYCLE closed by worm ctl:ctrlpkt_col1_mm2s_chan0 at resource ((1, 3), 5)`, then `UNSAFE (1 findings)`, rc 1.
- **The unplanted fixture:** `SAFE (0 findings)`, rc 0.
- **What this shows.** This is a control-vs-control two-resource share on a real prj. The two worms take (1,2) before (1,3), so the order is the same. Had this appeared as an unplanted verdict, I would classify it a conservative false alarm, but it is still correctly red. It is the same schedule defect that deliver.py reports as ORDER in `test_planted_undrained_prefix_is_red`.

I did not add a real control-vs-data plant, because no real data worm comes near two control resources. The synthetic `test_control_vs_data_cycle` covers that case.

## Files changed
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/wormhole.py` (new, mode 644 like deliver.py)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py`

The pre-push hooks pass. The black reformatting of both files is folded into the commit.

## Self-review and concerns
1. **The SAFE verdicts are weak evidence of stress.** In the current fixtures, control worms almost never share anything: at most one arbiter, against one data worm. The check has not yet met a real two-resource share. That will come with concurrent cross-column schedules (Phase B, CTRL_MCAST span without drains).
2. **The soundness argument has a caveat.** A short data packet can release upstream arbiters and wait inside a slave-port FIFO. The model does not list slave ports as resources. It still records every arbiter as held for the whole flow, and a wait on a slave port reduces to the single arbiter that feeds that port. I believe any wait-for cycle still appears as a bipartite cycle, but that is an argument, not a proof. I have noted it for Task 7.
3. **Core-tile TCT legs are not exercised.** None exist in these builds. If a later build routes core-tile completion tokens, `test_tct_legs_are_modelled` only checks that some `tct:` worm is present, not that core-tile legs are covered.
4. **Deferred, as instructed.** sbx_model still raises SystemExit and opens files without `with`, and wormhole inherits both (ResourceWarnings in the tests).

---

# Fix round 1 (review Important 1): union of control routes over the overlay and config devices

Commit `1f3297c78 reconfig: rung 19 tools -- wormhole check unions control routes over the overlay and config devices` (subject only, no trailers). Pre-push hooks pass; black's formatting of test_tools.py is folded in.

## What was wrong
`epoch_worms` walked control worms and TCT legs on `{entry}_config` only. An entry runs on the `ctrl_pkt_overlay` routes first and switches to the config's routes as its switch writes land. So a build whose overlay encodes a control cube on a different arbiter than its config got wrong control resources, which could give a false SAFE.

## Changes
- **`wormhole.py`: `epoch_worms(prj, entry, device)`**
  - Builds both `ctrl_pkt_overlay` and `device` (the config).
  - Walks each control worm on both devices and takes the UNION of their `(tile, arbiter)` resources. This can only add edges, so the check stays conservative.
  - TCT legs are found from the TileControl rules of both devices. Each leg is keyed `tct:(c,r):pid` as before and holds the union of its hops on every device that routes it.
  - Walk problems are tagged `[device]`, for example `[ctrl_pkt_overlay] UNMATCHED ...`.
  - Data worms still come from the config device only.
  - `--config-device` still selects the config device.
  - The header comment and a new docstring describe the union.
- **`test_tools.py`: new `Artifacts.test_planted_overlay_only_reencode_is_a_cycle`**
  - **Fixture:** `r17("column")`, i.e. `$XCOL_R17/build_t0d_r17column`. The unplanted fixture must be SAFE (rc 0).
  - **Plant:** in the `ctrl_pkt_overlay` device only, switchbox (1,1)'s amsel for memtile (1,1)'s control cube (the ref of the rule matching id 26, `aie.amsel<4> (3)`) is re-encoded as `aie.amsel<0> (3)`. The config device keeps arbiter 4.
  - **Why it is a cycle:** column 1's control worm `ctl:B_L3L2_1_shim_alloc` now holds `((1,0),4)`, which it already shared with `data1`, and also `((1,1),0)`, which is `data1`'s memtile arbiter. That is a two-resource control-vs-data share.
  - **Assertion:** rc 1 and `sequence epoch 0: CYCLE closed by worm ctl:B_L3L2_1_shim_alloc`.

## Evidence
- **Old vs new code on the planted prj.** The old code is `git show HEAD~1:.../wormhole.py`, the Task 3 commit. Both ran on the same `Planted` prj:
  ```
  wormhole_old.py rc 0
  <planted>: SAFE (0 findings)
  wormhole.py rc 1
  sequence epoch 0: CYCLE closed by worm ctl:B_L3L2_1_shim_alloc at resource ((1, 1), 0)
  sequence epoch 2: CYCLE closed by worm ctl:B_L3L2_1_shim_alloc at resource ((1, 1), 0)
  <planted>: UNSAFE (2 findings)
  ```
- **The new test against the old code.** I swapped the old wormhole.py in temporarily. The test fails with `AssertionError: 0 != 1 : ...p.prj: SAFE (0 findings)`. With the new code it passes.
- **Overlay vs config control resources in the real builds.** A per-worm comparison of the two devices shows they are identical in all 13 prjs and every entry. Today's diverging rule encodings, such as r17 c2_* (1,1) South:2, keep the same arbiter. So the union changes no real verdict.
- **Full suite:** `XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -W ignore::ResourceWarning -m unittest test_tools` gives `Ran 26 tests ... OK`.

## Step 4 sweep (re-run, 13 prjs)

| prj | verdict | findings |
|---|---|---|
| build_t0d_col4 | SAFE | 0 |
| build_t0d_off4 | SAFE | 0 |
| build_t0d_span | SAFE | 0 |
| build_t0d_span_ser | SAFE | 0 |
| r17 build_c2_column | SAFE | 0 |
| r17 build_c2_off | SAFE | 0 |
| r17 build_c2_span | SAFE | 0 |
| r17 build_c4_column | SAFE | 0 |
| r17 build_c4_off | SAFE | 0 |
| r17 build_c4_spanblind | SAFE | 0 |
| r17 build_c8_column | SAFE | 0 |
| r17 build_c8_off | SAFE | 0 |
| r17 build_c8_span | SAFE | 0 |

Totals: 13 SAFE, 0 UNSAFE. There is still nothing to classify.

Walking the overlay raised no new walk problems (no NO-MUX, no UNMATCHED) in any prj.

Deferred, as instructed: weak TCT test, data worms taking only data-flagged rules, TCT key without channel, cross-branch test, tile-port coupling note.
