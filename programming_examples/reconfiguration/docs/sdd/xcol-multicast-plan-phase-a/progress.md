# SDD ledger — plan: programming_examples/reconfiguration/docs/xcol-multicast-plan-phase-a.md
Spec: programming_examples/reconfiguration/docs/xcol-multicast-spec.md (reachable, binding).
Branch: ctrl-pkt-reconf-bcast-0 (workspace branch, not main). Start HEAD 3d9e9cf27.
Task 0: complete (decision session, 048fb9e06)

## Pre-flight scan
| pair / task | produces -> consumes | finding |
|---|---|---|
| T1 -> T2 | rung17 CTRL_MCAST/BUILDDIR knobs -> build_t0d_r17{span,column} fixtures | consistent |
| T1 -> T3 | build_c{2,4,8}_* + build_c4_spanblind -> wormhole sweep | consistent |
| T1 -> T4,T6 | rung17 matrix -> byte-identity sets | consistent |
| T2 -> T3 | sbx_model.Device/walk_from(exit_ok)/hops(am=(arb,msel)) -> wormhole uses a[0] | consistent |
| T2 -> T3 | test_tools.py created -> T3 inserts `import wormhole` above `if __name__` | E402 under ruff pre-push; see ruling 2 |
| T4 -> T5,T6 | router_diff.py, aie-opt.t4 -> reuse | consistent (T5 copies aie-opt.t4 itself) |
| T5 consumes net_stats.py | exists in tools/ | ok |
| T5 -> T6 | router behaviour change -> T6 byte-identity baseline | T6 runs only after T5 closed (landed or deferred) |
| T1 self | Makefile rules + stamp; verify greps | consistent |
| T2 self | 5 unit tests (1 Packets + 4 Order) = step 5 "5 OK" | consistent |
| T3 self | step 3 "Expected: 5 OK" vs 4 Deadlock tests in step 1 | conflict; ruling 1 |
| T4 self | 3 lit tests red then green; router_diff expects only 3 new files | consistent |
| T5 self | gated; decision point on any diff | consistent with kickoff "stop at T5 decision point" |
| T6 self | 4 tests red->green; column_control_overlay span test: no existing span test -> plan's fallback device | ok |
| Global | pre-commit on "new files" only; T4/T5/T6 modify C++ | ruling 3 |

Ruling 1: T3 step 3 expects 4 OK (the 4 Deadlock tests), not 5 — step 1 defines exactly 4; test_tct is added in step 4 — cost if wrong: none.
Ruling 2: `import wormhole` goes with the other imports at the top of test_tools.py — ruff E402 would fail the pre-push hook otherwise — cost if wrong: none.
Ruling 3: run `pre-commit run --hook-stage pre-push --files` on every file a task creates OR modifies — the hooks gate modified C++ too — cost if wrong: formatter churn in touched lines only.
Ruling 4: kickoff "stop at Task 5's decision point" = the plan's conditional point (any differing artifact/lit file). If Task 5 defers at its gate or its report is clean, continue to Task 6 — plan text is explicit — cost if wrong: Task 6 runs without user sight of a clean T5.
Ruling 5: workspace tmp/ is NOT removed this session — plan Tasks 4/5 read tmp/rf_model and tmp/audit/r5_split; tmp/env.sh is every command's prefix — cost if wrong: 1.2 GB kept longer.
Task 1: dispatched (BASE 3d9e9cf27, implementer sonnet)
Task 1: implementer DONE 27ec701e6; review dispatched. Note: brief's '/.genflags' grep-c also matches build/.genflags (plan wording); property holds per implementer.
Task 1: minor (deferred): Makefile:50-52 block comment titles BUILDDIR as COLS-vehicle-specific though BUILDDIR is general
Task 1: complete (commits 3d9e9cf..27ec701, review clean)
Task 2: dispatched (BASE 27ec701e6, implementer opus)
Task 2: implementer DONE b70b99ef1 (12/12; bd-merge plant narrowed to start on a mcast id — brief's version fused native 15+26); review dispatched (opus)
Task 2: review Needs fixes (3 Important: walk seen-by-port hides rejoin duplicates [plan-mandated code]; PASS on zero entries; no plants for DUPLICATE/EXIT/NO-MUX/serial ORDER [plan-mandated])
Ruling: Task 2 findings 1 and 3 override the brief's code/test list — spec §3 0d names duplicate detection and "every check shown able to go red"; spec binds over plan — cost if wrong: extra tests + a walk change, still additive.
Task 2: minor (deferred): npu.sync clears every serial transfer regardless of its col/ch (could hide a serial ORDER hazard; serial is the device-first path)
Task 2: minor (deferred): order_hazards keys source by alloc name, not (col,ch) — errs red
Task 2: minor (deferred): SystemExit raised from library functions (wormhole imports them)
Task 2: minor (deferred): packets() corrupt header -> boundary SystemExit, not a named problem
Task 2: minor (deferred): bd-merge plant chain not tied to entries()[0]'s sequence
Task 2: minor (deferred): open().read() without with -> ResourceWarning noise in test output
Task 2: minor (deferred): CLI arg parsing gives bare ValueError/IndexError
Task 2: fix round 1 implemented 9c4b48226 (19/19; serial ORDER plant drops 4 syncs — no single sync creates a hazard); re-review dispatched
Task 2: fix round 1/5 (3 addressed, 0 open; commits b70b99e..9c4b482)
Task 2: minor (deferred): all-paths walk exponential on pathological rejoins (rejoins are flagged)
Task 2: minor (deferred): DUPLICATE/LOOP lines repeat per transfer; entry_problems duplicates seq_text's regex
Task 2: complete (commits 27ec701..9c4b482, review clean)
Task 3: dispatched (BASE 9c4b48226, implementer opus)
Ruling: Task 3 adds one real-fixture planted CYCLE test beyond the brief — spec F0d/§3 'every check shown able to go red'; unit tests are synthetic only — cost if wrong: one extra test
Task 3: implementer DONE 11df66988 (25/25; 13 SAFE/0 UNSAFE; plant red); review dispatched
Task 3: review Approved + 1 Important (plan-mandated): control/TCT worms walked on {entry}_config only; runtime routes control through ctrl_pkt_overlay first -> possible false SAFE (verified no current verdict affected)
Ruling: Task 3 Important 1 is fixed in-task (union control/TCT resources over ctrl_pkt_overlay and {entry}_config) — spec §5 licenses concurrent schedules on this verdict; conservative union can only add cycles — cost if wrong: possible extra false alarms
Task 3: minor (deferred): test_tct_legs_are_modelled satisfied by shim host-return legs alone (1-resource, epoch-independent)
Task 3: minor (deferred): data worms take only data-flagged rules; a data pid matching a control-flagged rule would miss an arbiter (not in any fixture)
Task 3: minor (deferred): tct key drops the TileControl channel
Task 3: minor (deferred): cross-branch falsifier is a comment, not a test (real plant closes on the prefix's West branch)
Task 3: minor (deferred): tile control-port -> response/TCT wait-for coupling unmodelled; add to Task 7 soundness caveats
Task 3: minor (deferred): report wording — plant collapses the whole entry into one epoch
Task 3: fix round 1 implemented 1f3297c78 (26/26, sweep 13 SAFE); re-review dispatched
Ruling: Task 4/5/6 artifact byte-identity: build EVERY base arm (fixtures, rung17 matrix, rung19 array/xroute, rungs 15/16/18) with the PRE-change install before editing C++, keep as <dir>.base, then rebuild <dir> after — aiecc runs the passes in-process, so aie-opt.base alone is no artifact baseline — cost if wrong: longer wall-clock
Task 3: fix round 1/5 (1 addressed, 0 open; commits 11df669..1f3297c)
Task 3: complete (commits 9c4b482..1f3297c, review clean)
Task 4: dispatched (BASE 1f3297c78, implementer opus)
Task 4: implementer DONE_WITH_CONCERNS 9eb7dcb18 (3 red->green; router_diff 3/68 = new tests; lit no new fails; 21 arms identical modulo PDI hdr bytes 152-155/204-207 + ELF .note.xrt.UID, reproduced as build noise; mask at tmp/t4_mask.py). Added CHECK-NOT: Stack dump to exhausted-arbiter test (base printed error then segfaulted). Rungs 15/16 built in build/ (Makefiles hard-code it). Base install predated 4 source files (likely reformat-only at dde6037).
Ruling: byte-identity in Tasks 5/6 uses tmp/t4_mask.py (masks only the PDI header bytes and the ELF UID note, proven noise by a same-binary rebuild) — plain diff -r cannot be clean — cost if wrong: a real diff in those bytes hidden (they are build-id bytes, not design)
Task 4: review dispatched (opus)
Task 4: review Approved, 0 Critical/Important. Controller verified mask offsets on disk: tmp/t4_pdi_bytes.log (build_t0d_col4.base vs rebuilt: only PDI bytes 152-155/204-207 differ).
Task 4: minor (deferred): t4_mask.py skips *.log/test.exe and iterates new-side files only (onlyin check separate) — note in handoff
Task 4: minor (deferred): plan text for amsel_exhausted_arbiter lacks CHECK-NOT: Stack dump — amend plan/record in Task 7
Task 4: minor (deferred): PDI header bytes 152-155/204-207 nondeterministic across same-binary builds — root cause not tracked
Task 4: complete (commits 1f3297c..9eb7dcb, review clean)
Task 5: dispatched (BASE 9eb7dcb18, implementer opus)
Ruling: Task 5 at the decision point leaves the change UNCOMMITTED in the working tree with the report, and the session stops for the user — plan says bring report before committing — cost if wrong: installed binary carries the uncommitted change until the user decides
Task 5: implementer DONE, outcome DEFERRED at cause check (no C++ change, no commit, tree clean). ss3 -> two pinned trees already in one group, overflow from accountEdge counting a tree's own fan-out as circuit use; e01/v1 minimal 3-flow repro shares NO destination, same 3 overflowing cells as the shared-dest reduction -> join-on-destination does not reach the cause (cross-group shared cell counted as circuit in accountEdge). Repro files in tmp/t5/.
Ruling: Task 5 closed as deferred (plan gate) and Task 6 proceeds; an independent refuter verifies the cause verdict in parallel since it overturns spec §2's framing — cost if wrong: 0c mis-recorded in Task 7 (fixable before the record lands)
Task 5: complete (no commits; deferred at cause gate; verification dispatched)
Task 6: dispatched (BASE 9eb7dcb18, implementer opus); Task 5 refuter dispatched in parallel (read-only, frozen tmp/aie-opt.t4)
Task 5: REOPENED — refuter verdict PARTLY: ss3 = pure within-group accountEdge false positive (own fan-out row/col id stamp, upstream #3472) HOLDS; e01 "no shared destination" was a reduction artifact (declared packet_dest trimmed, 8-dest pinned tree kept). Emulating the plan's partition by flow reorder (control arm e01_ctrl still red) routes the real e01 on t4 -> join-on-destination fixes defect (a) (partition; early-return path never compares dests), partial for v1/vn, irrelevant to ss3 (defect b). Evidence tmp/t5v/.
Ruling: Task 5 re-runs after Task 6 closes, from the gate with repro_e01_shared_dest (declared dests must match the pinned tree); proceeds to its step-4 decision point and the session stops there for the user per kickoff — the refuter's emulation is not the fix; the real code on the real repro is the falsifier — cost if wrong: one more implementer round
Task 5: record note — defect (b) accountEdge within-group false positive needs its own fix before Phase B class split (Task 7 record)
Task 6: implementer DONE 887f7a9fa (4 red->green; 21 arms identical; clean errors; step 8 ps1/ps0 PASS+SAFE; positive control red 12 problems); review dispatched
Task 6: minor (deferred): span-src-col upper-bound check only runs with >=1 core (out-of-range accepted silently when no cores; no effect)
Task 6: minor (deferred): no test for a source column holding no core (the only e2e case where the dedup line matters); reviewer's one-off span-src-col=2 run looked correct
Task 6: minor (deferred): single-core + foreign source column emits an unused duplicate-id flow(27) from the foreign shim (routing budget, not flagged)
Task 6: minor (deferred): serial npu.sync column constant untested; SPAN_SRC_COL not in elf_tag (separate BUILDDIRs)
Task 6: complete (commits 9eb7dcb..887f7a9, review clean)
Task 5: re-dispatched (resume original implementer; BASE 887f7a9fa)
Task 5: reopen DONE_WITH_CONCERNS — DECISION POINT. New repro (declared dests match pin) red on t4, shares (0,2)-(0,5) TC:0, green with brief's code. Diffs: lit amsel_exhausted_arbiter now routes (FAIL), upstream test_congestion_flow_pktflow_cascade_all_in_one reroutes (FAIL; plain data groups merge); r17 c8_span (4-rule ports 2->5, PASS/SAFE), c4_spanblind (channel relabel, PASS/SAFE); 21 arms identical. e01 routes; ss3/ss4/v1/vn/v2/v2c still fail (defect b). Change UNCOMMITTED in AIEPathFinder.cpp + untracked test; install/bin carries it. Report tmp/t5_report.md.
SESSION STOPPED for user at Task 5 decision point (kickoff). Remaining: Task 5 decision, Task 7 record, final whole-branch review.
USER (2026-09-23): run experiments 1-4 before the Task 5 decision. Saved: tmp/t5_join.patch, tmp/t5_shared_cell_test.mlir, tmp/aie-opt.t5join (frozen join binary).
Exp 1+3 dispatched (build owner; variants B=(b) patch, AB, C=join scoped to TileControl dests, CB; restores tree to join-patch state) -> x13-report.md
Exp 2+4 dispatched (read-only, frozen binaries; v2/v2c attribution; gh-upstream/main 661e5b6b1 router reading) -> x24-report.md
Exp 2+4 DONE (x24-report.md): v2/v2c = (c) illegal hand-pinned memtile cell (0,1) South2->North1 (target-model same-channel lock AIETargetModel.cpp:1114-1118; reservePinnedControlMasters false) — audit-input artifact, not router defect; legal re-pin leaves only (b) + (a) cells, no genuine capacity conflict. Upstream 661e5b6b1: (a) present, (b) present, all three Task 4 amsel defects present (source reading only). Its flowStamp caveat = exp-1 agent's in-progress patch; tmp/t5_join.patch has no flowStamp (checked).
Exp 1+3 DONE (x13-report.md; patches tmp/x13/{b,c,cb,ab}.patch). (b) CONFIRMED by patch: ss4, v1-joinemu, ss3-min(South:4 copy) route legally; #3472 guard held; B lit clean, router_diff 0/69. (a) CONFIRMED partly: join routes e01, +v1 with (b); no-dest minimal repros fail on every variant (cross-group share refused by design). ss3/vn: pass routing under (b), then verifier dup shim (0,0) South3 rules block = input alias (vs_pin same on t4). C == t5join on inputs; CB == AB. Lit: B 0 new; AB cascade+exact_match_first FAIL; C only exhausted_arbiter FAIL (52/52 dests TileControl); CB only exact_match_first FAIL (kk0 now routes legally). Artifacts: (b) changes EVERY r17 arm incl off/column (sequence_config data re-route, legal, PASS/SAFE); C changes c8_span (4-rule ports 2->5) + c4_spanblind; r19 identical everywhere; c4_span same (4+1) on all. All new routings 0 violations. Tree restored == t5_join.patch, install cmp == aie-opt.t5join.
Note: exp-1 guessed v2/v2c = pinned-master collision (unchecked); exp-2 PROBED illegal memtile cell (channel fix routes) -> take exp-2.
AWAITING USER: Task 5 decision with experiment evidence.
USER: land full join + (b) (AB) as the Task 5 router commit. Ruling: scoping the join to control was diff-avoidance, not correctness — withdrawn.
Task 5 (land AB): dispatched (BASE 887f7a9fa, implementer opus) -> task-5-land-report.md
Task 5 (land AB): implementer DONE_WITH_CONCERNS c55973a7c (lit 0 FAIL; 11 identical / 12 changed all PASS+SAFE+legal; c8_span 4-rule ports 2->5). Report write blocked in subagent; controller wrote task-5-land-report.md from its hand-back. Review dispatched.
Task 5 (land): review Approved, 0 Critical/Important. Reviewer re-verified: new "free" = same group + id absent or own per-iteration stamp; #3472 holds; merges transitive; tests isolate each fix; design-device circuits connected (its own conn.py run, 28 circuits/176 pkt flows 0 problems).
Ruling: fix round 1 for Minor 1 (3 comments claim byte-identical-to-upstream — violates the comments-describe-current-state constraint), 5 (exact_match comment), 6 (CHECK anchoring, redundant include, merge-target comment) — cheap, touches committed code — cost if wrong: none
Task 5: minor (deferred -> Task 7 record): design-device changes include a data packet flow channel move, not only circuits (report text corrected in record); rung 17 column/off + r16 need device re-verification before being called device-verified again
Task 5: minor (deferred): conn.py never planted with an EXTRA/misdelivery; legal.py circuit+packet check never planted
Task 5: OPEN ITEM (record): replayPinnedRoute accounts a pinned tree under its representative packetId (AIEPathFinder.cpp ~930/946); join widens exposure: a group-mate with the id of a non-representative pinned leg could share a link unflagged. Not demonstrated (repro didn't route). Fix later: account replayed edges per leg id.
Task 5 (land): fix round 1 implemented b0a8fad93 (router_diff 0/70; lit clean); scoped re-review dispatched
Task 5 (land): fix round 1/5 (4 addressed, 1 new open — AIEPathFinder.h:248-251 and :364-367 still claim plain designs route byte-identically to upstream; commits c55973a..b0a8fad)
Task 5 (land): fix round 2/5 (1 addressed, 0 open; commits b0a8fad..892a763). Scoped re-review by controller: comment-only diff read in full, binary cmp-identical, grep shows no remaining upstream-identity claim.
Task 5: complete (commits 887f7a9..892a763, review clean)
Task 7: dispatched (BASE 892a763d7, implementer opus); facts sheet task-7-facts.md
Ruling: Task 7 adds one additive correction note to spec §2 (packet-group bullet) — the spec is the binding authority and its 0c framing is now known half-wrong — cost if wrong: one note to strike
Task 7: implementer DONE d307e709f (obsidian 21cfcfb, landed 9a7eef1). Concern: hub 'Current state' section stale (ranks E/W fork as next). Review dispatched.
Task 7: review Needs fixes — Critical: hub '## Current state' stale (ranks E/W fork as next; contradicts Latest + lab next step). Important 2-4 (figures not in facts sheet): controller traced every one to task-5-land-report.md (allowed detail source) — Ruling: not defects, figures sourced — cost if wrong: none (source file is the landing hand-back).
Task 7: minor 6 (sbx_model reads ctrlpkt_to_dma.mlir) verified true in sbx_model.py:7/194/217 — no change.
Task 7: fix round 1: hub Current state + minor 5 ('(0,2) 32 of 101' tile not traceable -> verify from task-6 evidence or drop the tile)
Task 7: fix round 1/5 (2 addressed, 0 open; vault 5423a18, landed; README tile verified from tmp/t6_pc_d1.log, no change). Controller checked hub diff: additive strikes, current state -> device re-verify then Phase B.
Task 7: complete (mlir-aie d307e709f; vault 21cfcfb, 9a7eef1, 5423a18; review clean)
Final review: dispatched (range 3d9e9cf27..d307e709f, opus)
Final review: Fix first (no code defects). I1 deliver.py walks overlay only (Task 5 changes are in design devices; reviewer ran --device sequence_config/baseline_1 by hand: PASS). I2 rung 16/17 have no PARALLEL_SHIMS knob -> serial path never built/checked; serial_sync.py blind on rung 17 allocs. M1 AIECtrlPacketToDma.cpp:609 history comment. M2 wormhole default config device absent in rung 16. M3 merge can reach fail-loud allocator paths (margin, not guarantee). Risk 5: reviewer's per-(source,id) reach check 0 EXTRA on all artifacts; plant red ($TMPDIR/fr_reach*.py). Triage table in the review hand-back (T2 npu.sync: before device run).
Ruling: ONE final fix wave = I1 (deliver walks overlay + config devices), npu.sync pairing on in-flight (col,chan), I2 (PARALLEL_SHIMS knob in rung 16/17 + build serial arms + offline gate), M1, M2 (wormhole resolves the config device or names the candidates), reach check promoted to tools/ with a plant test, README record — all offline, all gate the next device run — cost if wrong: one extra commit
Final fix wave: DONE a8e3b7c18, 988410537 (35/35 tests, 9F+1E red on old tools; serial gate 8 arms PASS/SAFE/reach PASS; defaults byte-identical). Scoped re-review dispatched.
Final fix wave re-review: all 6 findings ADDRESSED; verdict ready for device (serial first) with condition: Makefile mtimes post-date the gated builds -> `make run` would rebuild. Minors: ignored stray MM2S syncs not counted; FIFO-per-(col,MM2S chan) premise unlabelled; schedule ignores dma_start_task issue_token / doesn't check control memcpy issue_token; PARALLEL_SHIMS=0 no-op for non-ctrlpkt METHOD. Reviewer: rung 19 config_2 walks config_2_config (no gap).
Controller: rebuilding the 8 gate arms with `make all` and re-running the gate (offline).
Regate (controller, offline): 8 arms rebuilt (make all rc0); deliver/wormhole/reach rc0 on all rebuilt prjs (serial + parallel, r16 + r17). make -n run on r17 shows gen/aiecc lines only via the phony force-genflags stamp; a REAL `make all` is a no-op (0 aiecc lines, elf/test.exe mtimes unchanged) on build_ser_{off,column,span}; r16 build_ser dry-run 0 rebuild lines. => `make ... run` runs the gated builds.
Final review: fix wave landed (a8e3b7c..9884105), scoped re-review clean (verdict: ready for the device session, serial path first).
PHASE A COMPLETE offline. Device session is the user's to start.
