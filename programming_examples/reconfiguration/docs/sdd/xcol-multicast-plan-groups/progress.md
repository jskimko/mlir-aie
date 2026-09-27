# SDD ledger — plan: programming_examples/reconfiguration/docs/xcol-multicast-plan-groups.md
Spec: programming_examples/reconfiguration/docs/xcol-multicast-groups-spec.md (parent xcol-multicast-spec.md). Executor: executing-plans (inline), session 2026-09-23.
Pre-flight:
- T1 -> T5: T1 per-ELF stamp keyed on elf_flags; T5 adds SPAN_GROUPS to aiecc_flags/overlay_sel, which feed elf_flags -> consistent.
- T2 -> T7: groups(prj) produced, consumed by T7 gating -> consistent.
- T3 -> T4: attr ctrl_pkt_span_groups on @ctrl_pkt_overlay; T4 reads it on the overlay device in runAnalysis -> check at T4 that runAnalysis's device is the overlay.
- T3 -> T5: pass option span-groups string -> aiecc appends conditionally -> consistent.
- T1..T5 -> T6/T7/T8: toolchain + knobs -> consistent.
Task 0: lit baseline (5 dirs incl. aiecc): 376 discovered = 365 PASS + 1 XFAIL + 10 UNSUPPORTED. Toolchain saved as tmp/aie-opt.gbase, aiecc.gbase (install 20:36, = 8e6b8c4f7 review-fix build; no lib/include/tools change since). b1_* builds (20:08) predate it; B1 ledger Final line records the comment-only fix proven identical by rebuilt b1f_r19_span22_ps1 -> b1_* is the G0 reference.
Task 0: complete (no commits; baseline only)
Task 1: Ruling: plan's test used make -n, which cannot work -- .genflags (and the new stamp) hang off a phony force target, which -n always counts as remade, so -n planned gen.py+aiecc for every dir (measured same=1 on b1_r17_c2_span_ps1). Test runs real make in the throwaway copy with a no-op aiecc first on PATH, counting '==>  aiecc' -- cost if wrong: none; red reproduces the spec's measured defect (same=0 changed=0).
Task 1: Ruling: rung 19 SPAN_SRC_COL ?= -1 moved above r19_args (:=) -- else sub-makes get SPAN_SRC_COL= (empty) and emit a bare --ctrlpkt-span-src-col= -- cost if wrong: none.
Task 1: Ruling: Step 5 indicator "grep -c ctrl_pkt_mcast_group >0 -> 0" is wrong (column also stamps groups: 24 -> 24, spares 23 -> 22/23). Used ctrl_pkt_mcast_src_col (24 -> 0) + artifact_diff: rebuilt copy identical to device-proven b1_r17_c2_column_ps1 -- cost if wrong: none.
Task 1: G5 red: b1_r17_c2_span_ps1 CTRL_MCAST=column same=0 changed=0 rc=1. Green (fresh g1_r17, g1_r19): r17 CTRL_MCAST/PIN/AUTOPKT/SPAN_SRC_COL and r19 SPAN_SRC_COL all same=0 changed=1. Old stamp-less dir rebuilds once (expected). r19 toggle off->span->off in g1_r19: 1 aiecc, then 0, 0 ==> lines.
Task 1: complete (commits 52776d788..5b0d8fe8e, tests: test_flagstamp.sh x5 -> all rc 0; pre-push hooks rc 0)
Task 2: Ruling: EW-ABOVE-SHIM checks the MASTERS of each hop's amsel (spec: "any East or West master"), not the hop's slave bundle as the plan's step wrote -- cost if wrong: none; slave view would miss an E/W master whose neighbour has no rule.
Task 2: Ruling: the source is keyed by (spare, source column) -- source column = ctrl_pkt_mcast_src_col, else member's own column -- and the allocation is searched on ANY device of ctrlpkt_to_dma.mlir (at C=4 the ctrl allocs exist only in @ctrl_pkt_overlay; plan's sbx_model.allocs reads main only) -- cost if wrong: none; column builds (same spare in several columns) walk per column.
Task 2: net_check on b1 r17: C=8 span PASS (48 hops x3 devices); C=4 span FAIL EW at (1,3) East:3 and (2,4) East:2; C=2 span FAIL EW at (0,5) East:2 (over the top); C=4/C=8 column PASS -- matches every net spec §4 measured.
Task 2: planted lines (overlay switchbox_3_2, b1_r17_c8_span_ps1): South:1 'aie.rule(31, 23, %2)' -> 'aie.rule(28, 20, %2)' rc 0, 48 hops (non-vacuity: -> 'aie.rule(28, 24, %2)' red, UNMATCHED at (3,2), 44 hops); 'aie.masterset(North : 5, %2)' -> 'East : 5' -> EW-ABOVE-SHIM at (3,2) East:5 row 2.
Task 2: Ruling: FOUND pre-existing suite defect -- 6 planted tests (Artifacts rejoin/loop/exit/dropped-rule/serial-syncs, Reach dropped-rule) hard-coded spare 28; B1 re-picked spare to 23 but rebuilt the tools fixtures only in B1 Task 1 (before the picker), so the suite passed on stale fixtures (R91). HEAD's test file fails the same 6 on fixtures rebuilt now. Fixed by spare(prj) read from stamps; net_stats test passes the fixture spare too -- cost if wrong: none; all tests red-for-their-string on the current fixtures.
Task 2: complete (commits 5b0d8fe8e..048fd7634, tests: python3 -m unittest test_tools -> OK (43 tests))
Task 3: Ruling: error test uses one input (cols 0-2 two cores, col 3 one core) with one RUN per rejection (not -verify-diagnostics); check order: requires-span, exclusive, malformed, reversed (pre-device), then column range, overlap, core count (need device/cores). Malformed prefix shows the raw string (no canonical form exists) -- cost if wrong: message order only.
Task 3: Ruling: TWO's attribute check moved after the flows -- a device attr prints at the device's closing brace ('} {ctrl_pkt_span_groups = ...}'), after the first LABEL -- cost if wrong: none.
Task 3: spares confirmed 23 (group 0-1) then 22 (group 2-3), as predicted by the B1 rule. Member scalar spanSrcCol removed; unset path = one SpanGroup{src, every core column}.
Task 3: unset-path identity (Review Focus): gbase vs new aie-opt on 13 overlay/pin lit inputs x {span, column, span src-col=1, span standalone} = 52 runs, 0 differ. router_diff 70 files, 0 differ. clang-tidy flagged captured structured bindings (C++20) -> copied to locals.
Task 3: complete (commits 048fd7634..022c4ec98, tests: lit span_groups x2 PASS; suite 378 = 367 PASS + 1 XFAIL + 10 UNSUPPORTED (baseline + 2))
Task 4: pre-flight row confirmed: AIEPinControlOverlay.cpp:197 runAnalysis(overlay, ..., baseline) -> the attr is read on @ctrl_pkt_overlay; the data pass (line 179) has no baseline, untouched.
Task 4: Ruling: SHIM checks written order-independently (one pipeline to %t, one FileCheck prefix per switchbox, NOT bounded by the next aie.switchbox|shim_mux|packet_flow|end) instead of taking the switchbox order from the RED run -- cost if wrong: none.
Task 4: RED: FREE PASS, SHIM02 excluded East masterset found (row-2 route). GREEN: spare 23 walk (sbx_model) reaches (0..3,2) in both @ctrl_pkt_overlay and @cfg, E/W masters only at (0..2,0) East -- the SHIM test is not vacuous.
Task 4: complete (commits 022c4ec98..51675bad8, tests: lit shim_row PASS; suite 379 = 368 PASS + 1 XFAIL + 10 UNSUPPORTED; router_diff 71 files 0 differ; pre-push rc 0)
Task 5: G5 first run same=1 on g1_r17/g1_r19 -- stale by the Makefile edit (r17 KSTAMP depends on MAKEFILE_LIST); per plan re-made both dirs, then all green: r17 SPAN_GROUPS/CTRL_MCAST/PIN/AUTOPKT/SPAN_SRC_COL and r19 SPAN_GROUPS/SPAN_SRC_COL each same=0 changed=1.
Task 5: end-to-end: copy of g1_r19 + SPAN_GROUPS=0-1 -> one aiecc step, stamp gains --ctrlpkt-span-groups=0-1, ctrl_pkt_span_groups="0-1" on 4 devices of input_physical.mlir; binaries differ from unset span (shim-row constraint, expected).
Task 5: complete (commits 51675bad8..d07c4fd9b, tests: lit reconfig_span_groups_guard PASS; suite 380 = 369 PASS + 1 XFAIL + 10 UNSUPPORTED; G5 7/7)
Task 6: 56 builds rc 0 (52 g0_ + g1w1_ps0/1 + g1w8_ps0/1). G0 52/52 identical. G1 w1 identical both schedules.
Task 6: G1 w8 MISSED on both schedules (bins differ). Trace (spec 8): pre-pin IR identical modulo attr; the overlay capture differs only in the 7 pinned trees of source (0,0) DMA:0 (spare + col-0 residuals) -- raised penalty moved the shared source tree (spec 4 Scope). Net check PASS; E/W row-0 channel 2->3; col 7 spare on its own North:1 (not merged into trunk North:0); max rules 3 unchanged, one fewer 3-rule port per device. Table tmp/g_t6_table.txt.
Task 6: Ruling: G1 w8 recorded MISSED (not "tie drift" -- no evidence the costs were tied), and g1w8_ps{0,1} join the device run list under the full group gate (done means device PASS) -- cost if wrong: two extra device arms.
Task 6: NOTE: a first pinned-route comparison grepped for a quoted string; the attr is an array, so both sides matched nothing (vacuous 0-diff). Redone per flow (57 vs 57 flows) -> 7 differ.
Task 6: complete (no commits; tests: artifact_diff over 56 arms -> 54 identical, 2 changed traced)
Task 7: G3a red side: net_check b1_r17_c4_span_ps{0,1} rc 1, 6 EW-ABOVE-SHIM each at rows 3,4.
Task 7: 6 arms built rc 0, no overflow. Gates on g3a/g3/g4 x ps{0,1} + g1w8_ps{0,1}: net_check/deliver/wormhole(SAFE)/reach all rc 0. G3 spares 23@col0[0-3], 22@col4[4-7]; G3a/G4 23@col0; G4 cols 4-7 unstamped.
Task 7: predictions: G3a (0,0) South:3 sequence_config 4 (= unconstrained 4) MET; G3 (4,0) South:3 sequence_config 3->4 MET. Device max rules: g3 4/3, g3a 4/3, g4 3/3, g1w8 3/3 (seq/overlay).
Task 7: payload (ctrlpkt.bin, ps1): C=4 span 20352 -> g3a 20688; C=8 column 71424, span 37152, g1w8 37248, g3 41952, g4 115536.
Task 7: complete (no commits; tests: 4 gates x 8 arms rc 0; tables tmp/g_t7_table.txt, run list tmp/g_devrun.txt (8 arms, serial first))
Task 8: runner/batch adapted as tmp/g_run1.sh, tmp/g_batch.sh (build dir = arm name; SAFE from g_t7_gates.txt); extracted test.exe checked with make -n; make all 0 steps.
Task 8: validate pre/mid/post 3/3/3 PASSED. Serial: g3a, g4, g3, g1w8 ps0 all PASS try 1. Shim-parallel: same four ps1 all PASS try 1. 0 timeouts everywhere, no re-runs. Table tmp/g_t8_table.txt (latencies smoke).
Task 8: complete (no commits; tests: 8/8 device PASS)
Task 9: mlir-aie records committed d07c4fd9b..20d141b06 (rung 19 README section + net_check bullet, rung 17 README knobs/stale line/groups+stale-ELF section, spec §8 status)
Final review: fresh reviewer (opus, code-reviewer.md) on 52776d788..20d141b06: 0 Critical, 0 Important, 5 Minor.
Final: Ruling: re-graded Minor 1 (group whose source column has no core, under whole-array-control-coverage=false, silently per-tile while ctrl_pkt_span_groups is recorded) to Important -- spec §3 forbids silent degradation; ablation-only -- cost if wrong: a 5-line change in an off-by-default branch.
Final: fixed source column uncovered in the occupied-coverage ablation -- column_control_overlay_span_groups_empty_src.mlir RED (ablation RUN) -> GREEN, suite 381 = 370 PASS + 1 XFAIL + 10 UNSUPPORTED; unset-path identity vs gbase 36 runs 0 differ (commit 0c37c129c). Also closes Minor 2 (empty lowest column untested).
Final: minor (deferred): in the occupied-coverage ablation, legs follow tile declaration order, so groups are not guaranteed to pick spares in ascending order of a (spec §3).
Final: minor (deferred): AIEDialect.h kCtrlPktSpanGroupsAttr comment names AIEPinControlOverlay as the reader; the read is in DynamicTileAnalysis::runAnalysis, which that pass calls with a baseline.
Final: minor (deferred): net_check.py --range takes only the first range of a '/'-list (test hook).
Final: minor (deferred): rung 19 README groups intro says the net is "kept on the shim row"; the mechanism is a soft penalty gated by net_check (stated in the next paragraph).
Final: Ruling: ledger kept, not deleted -- the vault lab entry and hub cite it for the deferred minors, as the phase-a and b1 ledgers were kept -- cost if wrong: one git-ignored dir.
