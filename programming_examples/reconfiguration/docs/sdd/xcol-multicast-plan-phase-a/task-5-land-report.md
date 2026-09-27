# Task 5 land: join + own-fan-out counting (report relayed by the controller; the implementer's write was blocked)

Commit c55973a7c `pathfinder: a packet flow joins the groups sharing its destinations; a tree's own fan-out is not circuit use`.

## Build
- HEAD 887f7a9fa; router file checked out, `$TMPDIR/x13/ab.patch` applied (AIEPathFinder.h + .cpp); `git diff` cmp-equal to ab.patch.
- `ninja -C build install` rc 0 ($TMPDIR/t5l/build.log). Binary `$TMPDIR/aie-opt.t5ab`, cmp-identical to `x13/aie-opt.AB`.
- pre-commit clang-format joined one line in accountEdge (`bool idFree = ...`); rebuilt aie-opt cmp-identical to pre-fold.

## Red/green ($TMPDIR/t5l/{redgreen,emf_rg,cascade_rg}.txt; aie-opt + the test's own FileCheck)
- pathfinder_packet_group_shared_cell (a): t4 rc1 `Unable to find a legal routing`, FileCheck rc2; B (b only) same; t5join and new PASS.
- pathfinder_packet_own_fanout (b, new): t4 and t5join rc1 Unable, FileCheck rc2; B and new PASS.
- cascade_all_in_one: t4 FileCheck rc1, new PASS.
- amsel_exact_match_first (new input): base CHECK ok, NOMSEL rc1 (`arbiter 5 has used up all its msels`) = red; t4 and new both RUN lines pass.

own_fanout input: minimal 4-tile form of the ss4/South:4 shape; two pinned trees in one group (both end at (0,3) TileControl:0). id 27 from (0,0) DMA:0 fans out at (0,2) South:2 to TileControl:0 and North:5; id 28 from (0,0) South:4 shares cell (0,2) South:2->North:5. On t4 the 2nd branch of 27 finds its own id on the row -> circuit use; group fixup +1 -> 2.
CHECK on aie.switchbox(%tile_0_2): masterset(North:5, A28, A27); masterset(TileControl:0, A27); packet_rules(South:2) with exactly rule(31,28,A28), rule(31,27,A27).

Legality of both outputs: `$TMPDIR/x13/legal.py` (one masterset per master, one arbiter per masterset, no port both circuit+packet, one rules block/slave with <=4 rules, msel/arbiter range) and `$TMPDIR/t5l/conn.py` (declared flows; circuits via connects+shim_mux; packet ids via rule->amsel->mastersets, reached == declared; per-port checks). Planted faults caught: 5th rule, duplicate masterset, deleted connect, deleted rule.

| output | legal.py | conn.py |
|---|---|---|
| shared_cell | 0 violations, max 4 rules (1 port) | 8 packet flows, 0 problems |
| own_fanout | 0 violations, max 2 rules | 2 packet flows, 0 problems |

## cascade_all_in_one
conn.py ($TMPDIR/t5l/conn_cascade.txt) both routers: 32 circuits, 9 packet flows, every flow reaches every declared destination, 0 problems; legal.py 0 violations.

| | t4 | new |
|---|---|---|
| rules | 51 | 57 |
| mastersets | 54 | 56 |
| max rules / slave port | 2 (9 ports) | 3 (1 port) |
| max msels / arbiter | 3 | 4 |

Cause: the join merges data flows 0-7 (pairwise sharing tile DMA:0 destinations) into one group; they share channels in rows 2-5. CHECK change: only row 0/1 switchboxes are checked; one line: tile_3_1 `aie.connect<North : 3, DMA : 2>` -> `<North : 0, DMA : 2>` (circuit (3,2)DMA0->(3,1)DMA2 on another channel).

## amsel_exact_match_first
kk0 routes legally on the new router (rc0, max 4 rules, 0 problems). New input = kk0 + `aie.packet_flow(2) { source %t0_0 DMA:0 -> dest %t1_1 TileControl:0 }` (search over 1-2 extra flows, $TMPDIR/t5l/emf_search/). base: rc1, `arbiter 5 has used up all its msels` at (0,2) twice + `(4 + 1)` at (0,0), no crash. t4 and new: only `(4 + 1)` at (0,0). Both RUN lines kept; comment names the extra flow, no longer lists the (0,2) destination sets (not re-derived).
amsel_exhausted_arbiter and amsel_port_other_arbiter PASS; exhausted_arbiter's error moves (1,3) -> (0,2) (CHECK names no tile).

## router_diff (t4 vs new): 70 files, 5 differ ($TMPDIR/t5l/rdiff.log)
exact_match 1->1 (same error line); exhausted_arbiter 1->1 (error tile); cascade 0->0 (routing); shared_cell 1->0; own_fanout 1->0.

## lit ($TMPDIR/t5l/lit_final.log)
287 tests: 286 PASS, 1 XFAIL (badswitchbox_dmanoc-vc1902), 0 FAIL; FAIL/XPASS/UNRESOLVED list == lit_t6.log (both empty). same_id_shared_link (#3472) PASS.

## Artifacts (23 .base arms rebuilt in place; t4_mask.py + file-list check; $TMPDIR/t5l/arms/{summary,analysis,devcounts}.txt)
Identical (11): r19 t0d_{span,span_ser,col4,off4}, t4_array, t4_xroute, t6_src1_ps1, t6_src1_ps0; r17 c4_span (rc2, same `config_union.mlir:9:3: ... exceed the 4-slot limit (4 + 1).`); r15; r18.
Changed (12): all deliver PASS (0 problems), wormhole SAFE->SAFE (r16 needs `--config-device baseline_1`, on base too); legal.py 0 violations all devices; psim 0 problems.

| arm | overlay max rules base->new | all-device max (ports at max) | counts | cause |
|---|---|---|---|---|
| t0d_r17span | 4@1->4@1 | 4(4)->4(4) | overlay r/ms 114/101->113/100; seq conns 92->93 | own fan-out shares its branch channel; design circuits re-pick channels |
| t0d_r17column | 4@1->4@1 | 4(4)->4(4) | seq conns 92->93 | seq_config circuit re-pick (demand order) |
| c2_off | 3@8->3@8 | 4(1)->4(1) | seq conns 92->93 | same |
| c2_column | 4@1->4@1 | 4(4)->4(4) | seq conns 92->93 | same |
| c2_span | 4@1->4@1 | 4(4)->4(4) | 114/101->113/100 | as t0d_r17span |
| c4_off | 3@8->3@8 | 3(28)->3(28) | seq conns 187->182 | seq re-pick |
| c4_column | 4@2->4@2 | 4(6)->4(6) | seq conns 187->182 | seq re-pick |
| c8_off | 3@8->3@8 | 3(29)->3(29) | seq conns 417->416 | seq re-pick |
| c8_column | 4@2->4@2 | 4(6)->4(6) | seq conns 417->416 | seq re-pick |
| c8_span | 4@2->4@5 | 4(6)->4(15) | overlay r/ms/am 164/150/141->150/126/131 | merged groups + own-fan-out sharing consolidate the trunk onto fewer channels; more ports at 4 |
| c4_spanblind | 4@1->4@1 | 4(3)->4(3) | 125/112/108->121/108/106 | own-fan-out sharing |
| r16 | 3@8->3@8 | 3(25)->3(25) | counts equal | baseline_1 shim (0,0): circuit South:7->North:3 -> North:5; data masterset North:1 -> North:0 (channel re-pick) |

Attribution: under the join alone (Task 5 reopen) r16, t0d_r17* and the off/column arms were identical, so these changes come with (b) (matches x13 B). Rule/masterset/amsel counts in the design devices are unchanged in every off/column arm; only circuit connects move.

## Audit inputs (tmp/audit/r5_split/*_pin.mlir; $TMPDIR/t5l/audit/table.txt)
| input | t4 | new | new legal / psim |
|---|---|---|---|
| base_pin | rc0 | rc0 | 0 viol, max 4 / 173 flows, 0 |
| e01_pin | rc1 Unable | rc0 | 0 viol / 173, 0 |
| ss3_pin | rc1 Unable x4 | rc1 dupS3 x4 | - |
| ss4_pin | rc1 Unable x4 | rc0 | 0 viol, max 3 / 228, 0 |
| v1_pin | rc1 Unable x3 | rc0 | 0 viol / 173, 0 |
| v2_pin | rc1 Unable x3 | rc1 Unable x3 | - |
| v2c_pin | rc1 Unable x3 | rc1 Unable x3 | - |
| vn_pin | rc1 Unable x3 | rc1 dupS3 x3 | - |
| vs_pin | rc1 dupS3 x3 | rc1 dupS3 x3 | - |
dupS3 = two packet_rules blocks on shim (0,0) South:3 (the input's South:3 source is the same physical port as shim DMA:0). Equals x13's AB column. (Controller note: x24's probe attributes v2/v2c to an illegal hand-pinned memtile cell (0,1) South2->North1; keeping the channel routes.)

## Files changed (c55973a7c)
include/aie/Dialect/AIE/Transforms/AIEPathFinder.h; lib/Dialect/AIE/Transforms/AIEPathFinder.cpp; test/create-packet-flows/amsel_exact_match_first.mlir; test/create-packet-flows/test_congestion_flow_pktflow_cascade_all_in_one.mlir; test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir (new); test/dialect/AIE/pathfinder_packet_own_fanout.mlir (new).

## Concerns
1. (b) changes design-device routing (seq_config in every r17 arm, baseline_1 in r16), not only the overlay; all changed arms legal, deliver, wormhole-safe.
2. r17 c8_span less rule headroom: overlay ports at 4 go 2 -> 5 (all devices 6 -> 15).
3. Still open: cross-group cell sharing with no shared destination (repro_*_min_nodest); ss3/vn/vs input alias (dupS3); v2/v2c fail before routing.
4. amsel_exact_match_first comment more general (old (0,2) destination sets not re-verified).
Scratch $TMPDIR/t5l/ (conn.py, decpin.py, devcounts.py, analyze.sh, rebuild.sh).

## Fix round 1 (b0a8fad93, relayed by the controller)
1. Three "byte-identical to upstream" comments (setControlOverlayRouting, findPaths consolidate scoping, accountId) now say plain designs keep upstream's single-Dijkstra path and their output follows this router's group and fan-out accounting. Two other "byte-identical" comments kept (still true: missing pin annotation is a no-op ~144; default trace order = IR order ~1095).
2. amsel_exact_match_first comment: packet_flow(2) (0,0) DMA:0 -> (1,1) TileControl:0 supplies the fifth rule slot at (0,0) DMA:0; "four msels hold" claim removed.
3. shared_cell: CHECK-LABEL aie.switchbox(%tile_0_4) after the rule checks; own_fanout: CHECK-LABEL aie.switchbox(%tile_0_3). Plant (South:3 rules moved into (0,4)): anchored test rc1, old unanchored rc0. t4: both tests aie-opt rc1 / FileCheck rc2; new: rc0/rc0 ($TMPDIR/t5l/fix1_redgreen.txt).
4. Removed redundant #include <set> (header has <set>,<map>); two-line comment at each relabel (same-source -> tree's own group; new-flow -> lowest joined id; same partition).
Commands: ninja install rc0 ($TMPDIR/aie-opt.t5fix1); router_diff t5ab vs new: 70 files, 0 differ ($TMPDIR/t5l/rdiff_fix1.log); lit create-packet-flows + dialect/AIE: 214, 213 PASS, 1 XFAIL, 0 FAIL ($TMPDIR/t5l/lit_fix1.log); pre-commit rc0, no formatter changes. Binary not cmp-identical (likely embedded line info; output checked instead).

## Fix round 2 (892a763d7, relayed by the controller)
AIEPathFinder.h setControlOverlayRouting doc (~248-252) and controlOverlayRouting field doc (~365-369) rewritten to the .cpp wording (plain designs keep upstream's single-Dijkstra path; output follows this router's group and fan-out accounting). Remaining "byte-identical" comments compare against this router's own no-op/default paths (h:52, 235, 239, 246; cpp:143, 566, 1053, 1097) — true, kept. pre-commit rc0; ninja rc0; install/bin/aie-opt cmp-identical to aie-opt.t5fix1; router_diff 70/0.
