# Task 12 stage C5a report: C5 safe part (orderings + safe probe cells) and D1 device check

Status: DONE_WITH_CONCERNS (one flagged mismatch-vs-expected, disambiguated).
Commits: mlir-aie `065c334a4` (records, driver, arm map, contrasts, README rows). Vault (workspace worktree) `5a3a4a7` (C5 entry in lab-ctrl-mcast-cost-model.md, D1 entry in lab-ctrl-xcol-rule-slots.md beside the offline D1). Nothing pushed.
Records: docs/sdd/e1/e1c5_table1.txt, e1d1_device_result.txt, d1_arms.txt, contrasts_d1.json, c5a_run.py, counts/e1c5a_*.txt. Raw: $TMPDIR (=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp) e1c5a/, e1/orderings_e1c5a*, cp_e1d1*.

## Sessions (validate / journal)
| session | what | time | validate pre/post | journal NPU/driver |
|---|---|---|---|---|
| 1 | 100 ordering runs + 36 safe cells | 03:45-03:50 | PASSED / PASSED | none |
| 2 | D1 campaign e1d1 (200 runs) | 03:55-03:57 | PASSED / PASSED (lv --validate) | none |
| 3 | supplementary: rung 18 ITERS=8, rung 18 2x4, rung 09 positive control | 04:00-04:07 | PASSED / PASSED | none |
No hang, no TDR, no wedge cell run. Every device command redirected to a file, never piped or interrupted.

## C5 safe part
Method: builds from campaign commit 1a850fa98; all 38 non-N/A lines checked fresh without building (`make -n -o force-genflags -o force-aiecc-flags -o ../common/common.mk -o Makefile`; stamps compared on rungs 17-19). The `-o` is needed because the D2/D3 commit ddf95dcbb touched common.mk and the rung Makefiles after the builds (default-off knobs); a plain `make all` would have rebuilt. Driver c5a_run.py never builds.
Orderings: `orderings.py` via the driver, both transports: **ctrlpkt 50/50 PASS, write32 50/50 PASS**, 50 distinct visit orders each, none the identity, order record checked against samples.
Cells: 36 run (39 safe lines less 3 N/A noport_w32), 0 hang, 0 reject; 30 PASS, 6 mismatch.
| probe | cells | expected | observed |
|---|---|---|---|
| defaults (rungs 11, 17, 18, 19) | 21 | PASS | 21 PASS |
| DMA reset (rung 11) cp and w32 N4/8/16 | 6 | mismatch | mismatch 3 / 7 / 15 on both (as expected; E3's 24 = 3 x 8 passes) |
| circuit teardown (rung 18) cp and w32 N4/8/16 | 6 | cp N4 PASS, N8 42, N16 96; w32 N16 89 | **PASS x6 (MISMATCH VS EXPECTED)** |
| port/rule-slot teardown (rung 17) cp I4/8/16 | 3 | new | PASS x3 = "leave dirty" |
| port teardown w32 | 3 | N/A | not run |
Flagged finding: circuit teardown does not fail on rung 18 (8x4; also ITERS=8; also 2x4 fresh builds, 10 runs). The probe builds do differ from defaults. **Positive control, rung 09 (where E3 measured it): ctrlpkt PASS/42/96, write32 89 -- reproduces E3 exactly.** So the probe and stack are fine; rung 18's configurations do not exercise the circuit obligation. The cell comment's "E3 2x4" is a mislabel; Table 1 should cite rung 09 for the circuit-teardown row. Rung 09 ignores BUILDDIR beyond build/, so my first parallel supplementary builds there were discarded and re-run serially with `make clean` between arms (the E3 script's method); rung 09 build/ is scratch and was overwritten.

## D1 (matmul 4 and 8 columns, adapt vs blind)
Builds: fresh dirs e1_d1_c{4,8}_{adapt,blind}{,_fl}, e1_d1_c{4,8}_aa (10), with build/bin/aiecc (mtime 09-30 02:39; the compiler the offline D1 dd_r17_* builds used), NOT the install compiler of the campaign builds. Offline gates green. Campaign e1d1 seed 2118: 20 reps interleaved, WARMUP=5, ITERS=30, gap60, sentinel gate, 200/200 PASS.
Paired blind - adapt (median of per-rep differences [95% CI], us):
| | COLS 4 | COLS 8 |
|---|---|---|
| kernel time (data-only floor) | +0.3 [-0.5, +1.2] | -0.3 [-1.3, +1.4] |
| CPR-G dispatch raw | -1.0 [-4.5, +1.6] | -0.5 [-1.7, +2.4] |
| reconfiguration floor-subtracted | +0.5 [-5.1, +1.6] | -0.0 [-1.0, +2.4] |
| A/A | -0.3 [-1.8, +0.3] | +1.3 [-1.3, +3.0] |
Levels raw / floor: C4 adapt 112.06 / 78.90, blind 109.60 / 79.55; C8 adapt 133.49 / 83.94, blind 134.75 / 84.13. Floors not arm-dependent across placements. Prediction (kernel unchanged, reconfiguration within CI): confirmed; offline hops (82/85 at C4, 136/116 at C8) point opposite ways with no timing difference. Paper: the "no difference" outcome (state placement as default, drop "least disturbance" as a measured property, one sentence with the numbers); no "more programs fit".

## Concerns
- Circuit-teardown row of Table 1: rung 18 does not reproduce the expected mismatch; the controller decides whether the paper cites rung 09 (recommended) and whether the registered rung 18 cells stay in the table as "not exercised".
- D1 scope: matmul at 4 and 8 columns only (ruling); Llama and Micro not run. Bound on a difference is about +-3-5 us (few %), not proof of equality. `_nop` empty-dispatch floors not run.
- D1 used build/bin/aiecc, not the install compiler; not comparable to C1-C7 levels (within-campaign contrasts only).
- The rung 09 supplementary runs overwrote the scratch build/ dir there.
- Untracked build dirs (e1_d1_*, e1_c5s_*) left in place.

# Fix round 1 (offline only)
1. e1c5_table1.txt finding 1: the "does not exercise" explanation is now stated as hypothesis. Added evidence: the probe removes 12288 bytes (3072 words) from every configuration's instruction stream (rung 18 8x4 write32 N4, npu_insts_full_elf_main_config_k.bin, 97520 -> 85232). Whether a later rung 18 configuration reuses the released connects was NOT analysed; stated as not established.
2. Controller ruling applied: rung 09 IS the circuit-teardown row; rung 18 cells "not exercised". The open-question sentence removed from the table (C5b's rows kept); vault correction appended (5-line dated paragraph, entry not rewritten).
3. Orderings: orderings.py:61-82 checks only the visit-order record. The data check exists in the rung 18 host: test.cpp:283-358 recomputes expected = a_in + 11*i for each visited config and compares every column's full output after each dispatch (b.require "multi-core mismatch"); order comes from harness.h step_pass (ll.1101-1112). All 100 runs PASS under it. No extra check added; stated in the table (finding 3).
Minor: "E3's 24 = 3 x 8" is marked INFERRED (rung 11 README l.249 gives 24 at NUM=4, 2/2, no pass count).
Tests: test_orderings.py OK; new test_c5a_run.py (oldmk, classify) OK. No device command.
