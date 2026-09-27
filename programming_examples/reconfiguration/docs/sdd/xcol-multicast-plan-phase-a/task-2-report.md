# Task 2 report: switchbox model and delivery/order oracle

Status: DONE. Commit `b70b99ef1 reconfig: rung 19 tools -- delivery and order oracle against the pre-dedup control stream`.

## What was built
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sbx_model.py`: the brief's code, verbatim except for black reformatting. It holds `Device` (`.rules`, `.masters`, `.mux`, `.walk`, `.walk_from`), `device_segment`, `seq_text`, `entries`, `words`, `packets`, `allocs` and `epochs`.
- `.../tools/deliver.py`: the brief's code, verbatim except for black. It holds `received`, `reference`, `order_hazards` and the CLI (`python3 deliver.py <prj> [--device ctrl_pkt_overlay]`, which exits 0 on PASS and 1 otherwise).
- `.../tools/test_tools.py`: the brief's 5 unit tests and 7 artifact tests. The only change beyond black is to the bd-merge plant (see Deviations).

## Deviations from the brief
1. **Regexes: none needed.** Every regex matched every occurrence in the real text of all six fixtures (counts are for the `@ctrl_pkt_overlay` segment):

   | fixture | switchbox (text/re) | packet_rules | masterset | rule (text/model) | shim_mux connects |
   |---|---|---|---|---|---|
   | off4 | 48/48 | 56/56 | 96/96 | 108/108 | 8/8 |
   | span, span_ser | 48/48 | 58/58 | 98/98 | = | 8/8 |
   | col4 | 48/48 | 56/56 | 96/96 | 108/108 | 8/8 |
   | r17span | 48/48 | 61/61 | 101/101 | 114/114 | 8/8 |
   | r17column | 48/48 | 56/56 | 96/96 | = | 8/8 |

   The `\n    \}` switchbox closer and the `\n      \}` packet_rules closer match the real `} loc(...)` indentation. The amsel form `aie.amsel<3> (3)`, the masterset form `aie.masterset(South : 0, %0) {...}` and the rule form `aie.rule(31, 28, %1) {is_ctrl_pkt_overlay}` also match as written. Beyond the counts, I checked that the oracle is not passing vacuously. Received and reference sequences are non-empty and equal per tile. For example, col4 config_1 has 1264 words in 3 epochs of 14, 1 and 6 transfers, with (0,1)=160 and (0,2)=101 writes. r17span has 2883 words, 4 epochs, and 18 tiles in both columns.
2. **Reference pipeline: matches aiecc.** `getExpandLoadPdiPipeline` (tools/aiecc/IRTransforms.h:1177) is called from aiecc.cpp:1412 with ctrlPkt=true, resetFree=false (ctrlpkt method), selfClear=ctrlPkt=true and withReset=resetFree=false. It then adds `aie-legalize-ctrl-packet` (ctrlPkt && !resetFree), then `aie-sort-control-packets-by-tile` when parallelShims || multicast, then dedup when multicast. `REF_PIPELINE` is exactly this minus the dedup for every fixture, since all of them are either multicast or parallel=1. One edge case: an `off` + serial build runs no sort in aiecc, while the reference always sorts. This is harmless for a per-tile comparison, because the sort is `std::stable_sort` by tile (AIESortControlPacketsByTile.cpp:67-68) and so each tile's own order is kept. No fixture is off+serial.
3. **bd-merge plant narrowed (stricter, not weaker).** As written, the plant fuses the first adjacent pair of BDs with different ids. On col4 that pair is chain_0 BDs `(0,21,id15)+(21,552,id26)`, the shim and memtile native blocks. That is still a MIXED-ID defect (red: `MIXED-ID transfer @0+573 ids [15, 26]`), but it is not the defect the test's comment names ("the representative's multicast prefix and its own residual"). The plant now also requires the first BD's header id to be one of the fixture's `ctrl_pkt_mcast_group` ids. It fuses `(573,295,id28)+(868,48,id27)`, and the result is red for the named reason:
   `config_1: MIXED-ID transfer @573+343 ids [27, 28]` and `tile (0, 3) receives 109 writes, reference 93; sequences differ` (the same for (0,4) and (0,5): each receives (0,2)'s 16 residual writes). If no such pair exists, `Planted` raises "changed nothing", so the plant cannot pass silently.
4. black reformatted all three files, and those changes are folded in. ruff reported nothing.

## TDD evidence
- RED (tests only): `ImportError: Failed to import test module: test_tools ... ModuleNotFoundError: No module named 'deliver'` (Ran 1 test, FAILED errors=1).
- GREEN unit: `Ran 5 tests ... OK`.
- GREEN full suite (`XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools -v`): `Ran 12 tests in 2.2s  OK`. I re-ran it after black.
- CLI on the real builds: all six print `PASS (0 problems)` with rc=0.
- Planted defects. Each is red, and for its intended reason:
  - bd merge: `MIXED-ID ... ids [27, 28]` plus 3× `sequences differ`
  - wrong prefix shim: `UNMATCHED id 28 at (1,1) South:1` (5 problems)
  - overlapping rule: `MULTIMATCH id 28 at (0,0) South:3 (2 rules)` (26 problems). The catch-all also steals other ids, which causes follow-on UNMATCHED.
  - dropped rule: `UNMATCHED id 28 at (1,3) West:2` (8 problems)
  - retargeted master: `NONCONTROL id 28 reaches (0,2) DMA:0` and the same for id 27 (10 problems)
  - undrained prefix: `ORDER epoch 0 tile (1, 2): 2 unordered routes` (2 problems)

## Fixture builds (all offline `all` / elf targets; no device commands)
| fixture | knobs | rc |
|---|---|---|
| 19 build_t0d_span | span COLS=2 FANOUT=2 PS=1 NUM=2 | 0 |
| 19 build_t0d_span_ser | span COLS=2 FANOUT=2 PS=0 NUM=2 | 0 |
| 19 build_t0d_col4 | column COLS=1 FANOUT=4 PS=1 NUM=2 | 0 |
| 19 build_t0d_off4 | off COLS=1 FANOUT=4 PS=1 NUM=2 | 0 |
| 17 build_t0d_r17span | CTRL_MCAST=span (COLS=2 default) | 0 |
| 17 build_t0d_r17column | CTRL_MCAST=column | 0 |

## Pre-run edit checks (build_t0d_span ctrlpkt_to_dma.mlir)
- `for  @ctrlpkt_col0_mm2s_chan0`: the first hit is line 761, `%0 = aiex.dma_start_bd_chain_for @ctrlpkt_bd_chain_0(%arg2) ... for  @ctrlpkt_col0_mm2s_chan0`, the first push of `@config_1`. It is the prefix push: `epochs()` puts it alone in epoch 0 as `(ctrlpkt_col0_mm2s_chan0, 573, 295)`, and its first header is id 28, the multicast group of the column-0 and column-1 members (`ctrl_pkt_mcast_src_col = 0`). CONFIRMED.
- `dma_await_task(%0)`: the first hit is line 762, directly after that push, and it awaits `%0`, the prefix chain. CONFIRMED. (config_2 has the same pair at lines 876-877, and `count=1` leaves it untouched.)

## Files changed
- programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sbx_model.py (new)
- programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/deliver.py (new)
- programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py (new)

Fixture build dirs (`build_t0d_*`) are git-ignored and not committed.

## Self-review
- The interfaces match the brief's names and signatures. The license headers are present. The code is stdlib only.
- There is no weakened assertion. The one plant change narrows the plant's target and keeps all of its assertions.
- The oracle is non-vacuous: it parses full rule and masterset counts, and the per-tile write counts are non-zero and equal to the reference.

## Concerns
- Under unittest, `ResourceWarning: unclosed file` is printed. It comes from the brief's `open(...).read()` idiom in `sbx_model.words` and in the tests. It is cosmetic, so I left it as written.
- The overlap check (MULTIMATCH) only covers ports that a walk reaches, as the brief's comment says. An overlapping rule on a port that no walk reaches is not flagged.
- `packets()` assumes every packet's header is well-formed (beats in [21:20]). A corrupt payload surfaces as a boundary SystemExit, not as a named problem.
- The off+serial reference always sorts where aiecc does not. The stable sort keeps this equivalent per tile (Deviation 2).

---

# Fix round 1

Status: DONE. Commit `9c4b48226 reconfig: rung 19 tools -- oracle flags rejoined duplicate deliveries and empty builds; plants for every check`. I did not fix the deferred Minor items (npu.sync channel-blindness, alloc-name keying, SystemExit in library functions, open() without with, CLI parsing, plant chain not tied to entry).

## What changed
1. **Rejoined branches (sbx_model.py).**
   - `walk_from` no longer keeps a global port-keyed `seen` set. The walk is now in `walk_from_all`, which follows every path.
   - A port already on the current trail is reported as `LOOP id P returns to (c,r) B:ch` and that path ends. Paths are simple, so the walk always terminates.
   - Every arrival is counted. A slave port entered more than once gives `DUPLICATE id P reaches port (c,r) B:ch N times`. A TileControl reached more than once gives `DUPLICATE id P reaches tile T N times`.
   - `hops` becomes a sorted set of distinct hops, so its meaning is unchanged.
   - New methods `walk_all` and `walk_from_all` return tile -> [trail per delivery]. `walk` and `walk_from` keep the brief's interface (tile -> first trail) and wrap them.
   - `deliver.received` now uses `walk_all` and appends the transfer's writes and an arrival once per delivery. A duplicate delivery therefore also shows up as extra writes in that tile's sequence, and the sequence compare goes red.
2. **Empty or mismatched builds (deliver.py).** A new `entry_problems(prj)` adds two failures:
   - `NO-ENTRIES` when no `full_elf_main_*.ctrlpkt.bin` exists.
   - `ENTRY-MISMATCH` when the payload entry set differs from the main device's `aie.runtime_sequence` names in ctrlpkt_to_dma.mlir (an unnamed sequence counts as `sequence`).

   `main` starts its problem list from it, and the header comment lists the new checks. All six fixtures have matching sets: rung 19 {config_1, config_2}, rung 17 {sequence}.
3. **New plants (test_tools.py)**, each asserting its specific string. Shared helpers `sbx_span`, `rule_ref` and `insert_before_close` find blocks and amsel refs from the real text instead of hard-coding them. The inserts are applied from the highest offset down, because the overlay lists switchboxes in descending order, so (0,3)'s block precedes (0,2)'s. My first draft got this wrong and split a line.
   - `test_planted_rejoin_is_duplicate` (col4):
     - (0,2) gets a new masterset North:K on its id-28 amsel. (0,3) gets packet_rules(South:K) routing 28 onto a fresh amsel that is listed only on (0,3)'s existing North:0 master.
     - So (0,3) is reached once, and the two branches rejoin at (0,4) South:0 before tile (0,4). This is the reviewer's scenario.
     - Asserts `DUPLICATE id 28 reaches port (0,4) South:0 2 times`, `DUPLICATE id 28 reaches tile (0, 4) 2 times`, no DUPLICATE for (0,3), and `tile (0, 4) receives` (the sequence compare).
     - The committed model (b70b99ef1) on the same plant reports no DUPLICATE and delivers to (0,4) once. It went red only through an incidental `ORDER epoch 0 tile (0, 4)`: its DFS recorded the plant's trail for id 28 while residual ids 30/31 took the original. So the finding was real: the old model is blind to the duplicate itself.
     - My first rejoin draft let the branch reach (0,3)'s TileControl directly, which the old per-tile count already caught. I replaced it with this one.
   - `test_planted_back_edge_is_loop` (col4), covering the new LOOP check: (0,3)'s multicast amsel also drives South:K into (0,2) North:K, which routes 28 back onto (0,2)'s multicast amsel. Asserts `LOOP id 28 returns to (0,3) South:1`.
   - `test_planted_shim_south_master_is_exit` (span): the walked id-28 amsel of switchbox_0_0 is appended to its existing `masterset(South : 0, ...)`. Asserts `EXIT id 28 leaves the array at (0,0) South:0`.
   - `test_planted_missing_shim_mux_is_no_mux` (span): shim_mux_0_0 loses `aie.connect<DMA : 0, North : 3>`, the channel every column-0 control push uses. Asserts `NO-MUX column 0 DMA:0`.
   - `test_planted_dropped_serial_syncs_is_order` (span_ser). **No single npu.sync creates the hazard on this fixture.** I brute-forced it: I dropped each of the 42 syncs in turn, ran `received()`, and got 0 ORDER hazards.
     - The serial schedule makes every transfer its own epoch. Adjacent transfers either share a route (same column, same trail ports) or reach disjoint tiles.
     - The order in config_1 is: col0 15, 26, **28 prefix @573**, 27, 29, col1 15, **col1 27 @931** (member (1,2)), ...
     - The plant therefore drops every sync between the prefix memcpy (col0, id 28, which also reaches column 1's members) and col1's own residual memcpy for member (1,2). The member id is read from `aie.tile(1, 2) {... pkt_id = N>, ctrl_pkt_mcast_group = 28`. That is 4 syncs: those after @573, @868, @916 and @928.
     - Prefix and residual then share epoch 2 and reach (1,2) from two shims. Asserts `config_1: ORDER epoch 2 tile (1, 2): 2 unordered routes` (1 problem).
   - `test_no_payloads_fails`: a prj with only the three MLIR files (no bins) gives rc 1, `NO-ENTRIES` (plus `ENTRY-MISMATCH: payloads [] vs runtime sequences ['config_1', 'config_2']`). The committed model gave `PASS (0 problems)` rc 0 here.
   - `test_missing_payload_fails`: config_1's bin only gives rc 1, `ENTRY-MISMATCH: payloads ['config_1'] vs runtime sequences ['config_1', 'config_2']`. The committed model gave PASS rc 0.

## Command and output
```
source ../tmp/env.sh && cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && \
XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools -v
```
```
test_missing_payload_fails ... ok
test_no_payloads_fails ... ok
test_planted_back_edge_is_loop ... ok
test_planted_bd_merge_is_red ... ok
test_planted_dropped_rule_is_unmatched ... ok
test_planted_dropped_serial_syncs_is_order ... ok
test_planted_missing_shim_mux_is_no_mux ... ok
test_planted_overlapping_rule_is_multimatch ... ok
test_planted_rejoin_is_duplicate ... ok
test_planted_retargeted_master_is_noncontrol ... ok
test_planted_shim_south_master_is_exit ... ok
test_planted_undrained_prefix_is_red ... ok
test_planted_wrong_prefix_shim_is_red ... ok
test_real_builds_deliver ... ok
test_different_epochs_are_ordered ... ok
test_one_route_is_safe ... ok
test_two_routes_in_one_epoch_is_a_hazard ... ok
test_two_sources_in_one_epoch_is_a_hazard ... ok
test_packet_walk ... ok
Ran 19 tests in 3.247s
OK
```
(The ResourceWarning lines interleaved with "ok" are the deferred open()-without-with Minor item.)

Real builds with `python3 deliver.py <prj>`: all six are still `PASS (0 problems)` rc=0 (col4, off4, span, span_ser, r17column, r17span). The new all-paths walk and the per-port DUPLICATE count found no rejoin in any real build.

pre-commit (pre-push stage) on the three files: the first pass had black reformat, and the second pass was clean (rc 0). The suite above was run after formatting.

## Concerns
- The per-port DUPLICATE is stricter than the brief's per-tile one. A legal fabric in which two branches of one packet rejoin would be flagged. None of the six real builds has one, and on hardware a rejoin does deliver twice, so I treat it as correct.
- The all-paths walk is exponential in the number of rejoins in the worst case. Real routes are trees, and rejoins are already reported as DUPLICATE, so this is only a concern on pathological input.
