# SDD ledger — plan: programming_examples/reconfiguration/docs/ctrl-delivery-plan-g1-m0.md

Spec: programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md (reachable). Plan converged after 2 review rounds (plan-review-r*.md here). Execution authorized unattended by the user (2026-09-26 ~11:40: "continue making the high-impact changes ... unattended -- cleanly commit each increment").

## Pre-flight scan
| pair / task | produces vs consumes | finding |
|---|---|---|
| T1-T2 | T1 `kCtrlPktCoreGatedAttr` (AIEDialect.h) -> T2 stamping/dedup | consistent |
| T1-T3 | T1 `createAIECtrlPktCoreStartCheckPass` (AIEXPasses.h) -> T3 IRTransforms getInputWithAddressesPipeline | consistent |
| T2-T3 | T2 enable packets carry attr -> T3 merge test reads it | consistent |
| T3-T4 | both edit AIECtrlPacketToDma.cpp (T3 after buildGroups; T4 replaces emitPhase(enableGroups)), AIEXPasses.td options, CommandLineOptions.h, IRTransforms.h getCtrlPktToDmaPipeline params (mergeEnable then enableWaves), common.mk | consistent; T4 waves guard `!enableGroups.empty()` makes merged configs skip waves |
| T3/T4-T6/T8 | MERGE_ENABLE, PROBE_WAVES, PROBE_IDREP make vars | consistent |
| lit counts | T1 +1, T2 +2 (L0+3), T3 +1 (L0+4), T4 +2 (L0+6); tools T0+2 at T3 | consistent |
| T1 self | lit cases vs code: own-tile, init<v, nonblocking, acq_en, host allow-list, dynamic loop (arith.addi non-constant) | consistent |
| T3 self | merge_* cases vs merge code (remark at first enable packet) | consistent |
| T6-T12 | d1_ references, g1_ flags incl MERGE_ENABLE=1 | consistent |

Ruling: Tasks 0 and 5-14 (baseline checks, builds, gates, device runs, campaigns, records, reviews) are run by the controller, not by implementer subagents; Tasks 1-4 (code) go through implementer + task reviewer — device discipline (no pipes/interrupts, stop on hang, one re-run rule) is safety-critical and must not be delegated to a context without it — cost if wrong: controller context grows; mitigated by writing outputs to files.
Ruling: Task 0 baselines remain valid although `ninja install` relinked aiecc (5 steps) and every c0_/llama ELF is now older than install/bin/aiecc — aie-opt is byte-identical to aie-opt.c0base; aiecc differs from aiecc.c0base only in embedded build-date/time and git-hash strings (strings diff: "12:03:22"/"Sep 26 2026" vs "421299b7e"/"22:37:43"/"Sep 25 2026"); 0 commits touch lib/include/tools since 421299b7e — cost if wrong: comparisons against c0_ would mix toolchains; mitigated by Task 6 Step 2's d1_ vs c0_ default-identity measurement on all 76 arms.
Task 0: complete (controller; no commits; L0=653 T0=160 validate 3)
Task 1: dispatched (BASE 718e2603e, implementer opus)
Task 1: fix round 1/5 dispatched (review bdf3844ae: C1 indirect lock releases unseen, C2 getLockOp crash, I1 unsigned zero-trip loop; minor hostUnresolved overwrite included; deferred minor: hand-written switchbox/connect routes and kernel lock intrinsics by hardware id are outside the model -- note in pass description/spec)
Task 1: fix round 1/5 (4 addressed, 0 open; commits bdf3844ae..0474492d9)
Task 1: complete (commits 718e2603e..0474492d9, review clean)
Task 1: minor (deferred): hand-written aie.switchbox/aie.connect routes and kernel lock intrinsics by hardware id are outside the checker's model; document in pass description/spec (Task 13)
Task 2: dispatched (BASE 0474492d9, implementer sonnet)
Task 2: complete (commits 0474492d9..14564d7e7, review clean)
Task 2: minor (deferred): no test for "rep unproved, one dup proved" AND case
Task 3: dispatched (BASE 14564d7e7, implementer opus)
Task 3: complete (commits 14564d7e7..9618ea4a9, review clean)
Task 3: minor (deferred->Task 4): merge comment "every BD rides its own column's shim, so no core's configuration comes from another stream" -> reword "every BD is issued from its representative's own column" (array multicast w/o residual passes; still one stream); merge_span_prefix: note that the remark is the discriminator; cross-sourced remark names the representative tile
Ruling: Task 3's three wording minors are folded into Task 4's dispatch (same file, comment accuracy D18) rather than left for the final review — cost if wrong: a slightly wider Task 4 diff.
Task 4: dispatched (BASE 9618ea4a9, implementer sonnet)
Task 4: complete (commits 9618ea4a9..115fb65fe, review clean)
Task 4: minor (deferred): cross-sourced comment says "representative" also for plain xroute single tiles (mcastId -1); merge comment paraphrases rather than literal
Task 5: review done (task-5-review.md): no Critical; I1 host writes in other devices' sequences unseen (latent), M1 aievec.upd Pure-but-reads, M2 waves<W when W doesn't divide cols (plan uses 2/4/8 on 8: unaffected), M3 legalize split drops attr (safe direction), hypothesis len=0 S2MM BD
Task 5: fix round 1 dispatched to Task 1 implementer (I1, M1, len=0); M2/M3 deferred (document in README)
Task 5: fix commit 491ad7328 subject amended (tree identical) -> 4be7d53b2
Task 5: fix round 1 re-review: I1/M1/H1 ADDRESSED; census (insertion-point IR via aie-opt prefix): r18 off/column/span 256/256, r19 40 arms all proved, r20 76/76, llama all except op9_Softmax (reason: unmodelled runtime-sequence op aiex.npu.create_scratchpad), r17 0/N (memref.collapse_shape before gate; was func.call). New Important: DeviceOp pass reads other devices under multithreaded device adaptor -> fix round 2 dispatched (ModuleOp pass; ViewLike exempt; BaseMemRefType)
Task 5: minor (deferred): nested-entry scoping not modelled; host-device buffer symbol in configuring sequence -> unresolved (conservative)
Ruling: no ninja install after Task 6 builds start (14:12) — aiecc relinks on every install (embedded build time/hash), which would make every rung 20 d1_/g1_/m0_ dir stale via $(AIECC_BIN) — cost if wrong: a needed toolchain fix after this point forces rebuilding rung 20 dirs (plan Global Constraints already require it)
Task 5: fix round 2 (3 addressed, 0 open; commit e031c3712); tools/lit green (659, aiecc 89)
Task 5: complete (commits 115fb65fe..e031c3712, review clean) — code HEAD for builds: e031c3712, install 14:12
Task 6: started 14:13 (d1_ builds in background)
Task 6: Steps 1-6 done (19 changed = 19 predicted; gates all green; order bad=0 after fixing the check)
Task 6: complete (controller)
Task 8: complete (controller; 24 built, nulls identical, 20/20 m0_check OK, gates 80/80)
Task 5+: minor (deferred to Task 13, no reinstall before device work is done): CommandLineOptions.h:461-466 comment says both probes keep epochs unchanged; enable-waves adds drains
Task 9: complete (controller; 4/4 first runs + 71/71 PASS)
Task 11: step 1 done (20/20 PASS); campaigns wait for llama builds (CPU quiet)
Ruling: pushed amd-iron llama commits (924a032..cd256e3) to the LOCAL bare ~/git/amd-iron.git as new branch ctrl-pkt-reconf-bcast-0-llama (not onto shared ctrl-pkt-reconf) — local-bare pushes are automatic per the user's D8 and the paper TK:21; off-machine push stays the user's — cost if wrong: an extra branch in the local bare, deletable
P1 plan (91a4f4147) review r1: reqs axis 1 Critical (split-await pair not await-matched) + 8 Important; exec axis 1 Critical (no start gate vs G1/M0) + 4 Important. Rulings: split-await splits every phase at tile boundaries (matches sorted serial per-tile awaits); arm_counts reads incumbents; per-method floors out of scope (stated); T14 offline part added; P1 starts only after G1 Tasks 12+14. Revision dispatched to the planner.
P1 plan converged (round 2: no Critical), committed 41be064cf; execution after G1 Tasks 12+14 (start gate)
Task 7: complete (controller)
Task 10: complete (controller; 3/3 bit-identical)
Task 11: complete (controller; campaigns done, parse in m0_result.txt)
Task 12: complete (controller; r18 off -3.5/column -11.0 us, r20 -2.0/-2.3 us, llama -478/-357/-181(unresolved) us per token)
Task 13: complete (records 9a84bf590, c78faa101; vault e288b9d landed)
Task 14: review done (task-14-review.md): no Critical, I1 gate-count wording, M1-M10; one fix dispatch
Task 14: fix wave 7d2887cac..3eeabbf67; scoped re-review: I1, M1-M9 ADDRESSED, no new breakage; M10 parked
Task 14: parked — M10 "measured worst case 10" BD comment (AIECtrlPacketToDma.cpp:808) — Ruling: the number is measured, its source is plan-review-r1-exec.md M9 (round-1 reviewer counted config+enable <= 10 per column on c0 r18 off, r19 dma_f4_off, r20 off gemv_rope); the comment stands — cost if wrong: a comment cites a figure whose record lives in a git-ignored review file
Task 14: complete (commits 718e2603e..3eeabbf67; 1 parked)
Ruling: keep this plan's SDD workspace (reviews, ledger) instead of deleting it — the READMEs and vault cite review reports by path, as Plan 1a's ledger was kept — cost if wrong: ~1 MB of git-ignored files
PLAN COMPLETE (G1 + M0): code 718e2603e..e031c3712, records 9a84bf590 c78faa101, fixes 7d2887cac 3eeabbf67; vault e288b9d
