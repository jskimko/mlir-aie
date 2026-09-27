# SDD ledger — plan: programming_examples/reconfiguration/docs/paper-evidence-plan-p1.md
Spec: the plan is its own spec (spec+plan document); paper requirements from ctrl-pkt-paper-0 vault (tasks/draft/outline) via .superpowers/sdd/paper-reqs/. Converged after 2 review rounds (p1-review-r1-*.md, p1-review-r2.md).
Ruling: implementer subagents do each task's code + offline steps only; the controller runs every build campaign, gate and device step (device discipline stays with the controller) — cost if wrong: controller context grows.
Task 0: complete (controller; gate open, L0=659 T0=162, p1_ident null 76/76)
Task A: dispatched (BASE 3eeabbf67, implementer sonnet)
Task A: complete (commits 3eeabbf67..d978bc451, review clean)
Task A: minor (deferred): no synthetic unit test for arm_counts txn_file()'s main-TXN override branch (exercised only by the real llama acceptance run)
Ruling: Task B/C/D/E code is committed after its pre-build review (Step 7-like), and its records (README/ledger) in a separate commit after device — two undoable increments per task instead of one final commit — cost if wrong: one more commit per task
Task B: dispatched (BASE d978bc451, implementer sonnet: steps 1-6 + code commit)
Task B: code approved (d978bc451..0c7b6f0ac); builds started
Task B: builds/FK1/FK1b/gates/device done; records next
Task B: complete (code 0c7b6f0ac, records deeccbb92; review clean; device PASS)
Task C: dispatched (BASE deeccbb92, implementer sonnet: steps 1-5 + code commit)
Task C: code approved (deeccbb92..828bb706f); builds
Task C: builds/identity/gates/device done; records + Task D code dispatched in parallel (disjoint files: records=README; D=Makefile/test.cpp/sbx_model/test_tools)
Task C: complete (code 828bb706f, records 4713404af; review clean; device PASS)
Task D: dispatched (BASE 4713404af, implementer sonnet: steps 1-5 + code commit)
Task D: code approved (4713404af..ffd924cd7); reviewer's procedural 'Critical' = the recorded code-first/records-after ruling, not a defect; minors (test.cpp usage indentation; unindexed 'config_i' in stop strings) deferred
Task D: complete (code ffd924cd7, records 09d003098; device 4/4 PASS)
Task E: dispatched (BASE 09d003098, implementer opus: steps 1-6 + code commit)
Task E: code approved (09d003098..b63076184; mutation red on prefix_rest_column r0/r4; install at HEAD); minors: aiecc.cpp:1418 'M0' comment covers T4 too; IRTransforms.h:1319 missing 'not a supported option'
Task F: started by controller (offline builds only)
Task F: complete (records 7219938b1; COLS=4/8 not buildable on rung 19: memtile channel limit; COLS=3 substitute)
Task E: complete (code b63076184, records 9ed524132; device 13/13 PASS)
Task G: review r1 (task-G-review.md) no Critical, I1 FANOUT scoping (fixed + COLS=4/6 FANOUT=1 builds; one-shim id ceiling found at 6 cols x 1 core), M1-M3/M5 fixed, M4/M6/M7 deferred-recorded; scoped re-review PASS, its Minor (1423->1387 cell) fixed c064f92bf
Task G: complete
PLAN COMPLETE (P1): 3eeabbf67..c064f92bf
