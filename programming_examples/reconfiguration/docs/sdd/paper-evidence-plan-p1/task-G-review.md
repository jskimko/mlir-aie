# Task G whole-plan review (round 1) -- paper-evidence-plan-p1

Scope: `git log 3eeabbf67..HEAD` (d978bc451, 0c7b6f0ac, deeccbb92, 828bb706f, 4713404af, ffd924cd7, 09d003098,
b63076184, 9ed524132, 7219938b1). Read-only; no device command; offline checks only (artifact_diff, tools suite,
reading `$TMPDIR` logs).

**Verdict: no Critical findings. 1 Important finding, about how Task F's deviation is scoped. 6 Minor findings.**
Every device PASS, identity claim and latency label I checked matches its file.

## (1) Device PASS per changed arm

Every run was checked against its own log in `$TMPDIR`: `PASS!` plus `lat_med_us`.

| task | arm (run) | log | result |
|---|---|---|---|
| B | k1_r19_c2_off_ps0_n1 (first run, one entry) | k1a_run_*.log | PASS |
| B | p1b_r18_off_ps0 / k1_r18_off_ps0_sort | k1b_line1/2.out | PASS, 854 / 455 |
| C | p1c_r18_off_ps0 first run / batch | p1ca_run_*.log / p1c_1_run_*.log | PASS 862 (1 iter) / PASS 872 |
| D | dt_r18_off_ps0 first run (DATA_ENTRY=1) | dta_run_*.log | PASS |
| D | dt ps0 DE=1/0, ps1 DE=1/0 | dtb_line1-4.out | PASS 61 / 866 / 86 / 120 |
| E | s2_r19_c2_off_ps1_n1, p4k_r18_off_ps0 (first runs) | s2a_run_*.log | PASS |
| E | 11 arms | p1e_line1-11.out | PASS 843/116/145/172/207/149/1101/156/180/206/231 |

- Every value matches the ledger.
- The ledger's `## Task E` section comes after `## Task F`. That follows execution order and does no harm.
- Task C ran one of the three renamed serial arms on device. Content was identical under `--map` (6/6), and the
  host command differs only by `--tag`. That is enough for a rename.
- Task F had no device run, by design. README 19 :1874, the ledger and the plan all say so.

## (2) Identity spot-checks (re-run now)

- `artifact_diff.py --map _n16_par=_n16_ser`, `d1_` against `p1c_` and against `p1e_`, on r18_off_ps0,
  r18_column_ps0 and r18_span_ps1: all `identical`.
- Without `--map`, off_ps0 correctly reports the renamed ELF on each side.
- The following files agree with their claims:
  - `p1e_identity.txt`: `SUMMARY identical=76 other=0`.
  - `k1_fk1b.txt`: 5 identical.
  - `s*_check.txt`, `s*p4k_check.txt` and `s2r19_check.txt`: every SUMMARY has `bad=0`. PAD k=2 reads 24->48 and
    3->6, so "PAD 4000 gives the same counts" holds.
  - `s8_vs.csv` config_1: W/MW/SYNC/pushes/ctrl_awaits +104, crit +13, cp_write_bytes +832, bd_writes 0,
    transfers 0.
- The tools suite ran now: 175 tests OK.

## (3) README and spec numbers against the ledger

Every number checked has a matching source, with the exceptions in M2 and M3:

- **Rung 18.**
  - "Tile sort under serial delivery": -159, -6360, 128 x4, 32, 68384, 8/8, 23, 854/455.
  - The `_ser` sentence: 6/6.
  - "ctrlpkt floor instrument": 32 entries, 24 part entries, 8/8, 6/6, 61/86/866/120.
  - "Split-await probe": the table rows, 16 per lane, +104/+832, 116/145/172/207/149, 156/180/206/231, 207 vs 455.
- **Rung 19.**
  - "Per-arm counts": 287, 3/128, [1873, 12, 252], and g1 16/2 against 24/3 from task-A-report :42/:47. 483 and
    3,315,128 also check out.
  - "T14 offline": the whole table against `t14_counts.txt` / `t14_c3_counts.txt`, the lane census, 2110 and 3234,
    and the gate lines in `t14_c3_gates.txt`.
- **The spec's "K1 as built"**: 287 -> 128, 76/76, 5/5, 8/8.

## (4)-(5) Code quality; measured vs indication

The code is sound as one unit:

- **`--ctrlpkt-sort-tiles`**: a single OR in the gate, ctrlpkt-gated in aiecc.cpp.
- **split-await `emitSplit`**: `k<=1` is `emitOne` byte for byte. The tail enables stay on the last run, and a
  prefix phase is never split.
- **`artifact_diff --map`**: detects collisions and has a test.
- **DATA knobs and host**: METHOD is refused unless it is ctrlpkt; wholectx plus `--data-entry` is refused.
- **`run_campaign` / `fullsweep`**: no device pipe.
- **`AIECC_JOBS`**: keeps `common.mk` flags.

All 10 commits have a subject line only, with no AI trailer.

Every latency in the READMEs is labelled as a single invocation, "not a campaign", "PASS-with-medians, not a
measured speedup", or "an indication ... not a result". The spec carries no latency.

## Findings

### Important

**I1. Task F's deviation reason is scoped wider than the evidence.**

Where the claim appears:
- rung 19 README :1871-1874: "COLS=4 and COLS=8 do not build on this design, for any arm";
- commit 7219938b1 subject: "COLS>=4 exceeds the memtile";
- ledger `## Task F`: "scales to COLS=3".

Why that is too wide:
- The failure is specific to FANOUT=2, the default: 2 memtile outputs per column, so COLS=4 needs 8.
- Rung 19 does build 4 and 5 columns at FANOUT=1:
  - `d1_r19_span41_ps0/ps1` (`COLS=4 FANOUT=1`) are in `p1_arms.txt` and were built identically in this very plan;
  - README 19 :652 and :1227 build `COLS=5 FANOUT=1`.
- At COLS=8 only the xroute arm was attempted (`t14_steps.out` line 6: `c8 xroute rc=2`; there is no c8 off log).
  "For any arm" at COLS=8 is an inference, not a build result.

What stands:
- Leaving D:246 (the id ceiling) untested is correct and honestly stated.
- A 32-core, one-shim design is not reachable on rung 19 at any FANOUT, since COLS=8 at FANOUT=1 would still need 8
  outputs from one memtile. That too is an inference, and should be worded as one.
- Recording COLS=3 as a substitute is honest.

The problem: the plan's COLS=4 cell (the three arms at 4 columns, and the COLS=4 xroute build question for TK:170)
had a buildable option that the record does not mention.

Fix, in README 19 :1871-1874 and the ledger:
- Qualify the claim: "at FANOUT=2 (two cores per column), COLS=4 and the COLS=8 xroute arm do not build".
- Then do one of two things:
  - (a) build `COLS=4 FANOUT=1 NUM=2` xroute_ps1 / off_ps1 / off_ps0 / off_ps0_sort as the plan's COLS=4 set:
    4 cores, 4 columns, xroute across 4 columns. Record its counts and gates.
  - (b) state why COLS=3 FANOUT=2 was preferred: 6 cores on one lane is more ids than COLS=4 FANOUT=1's 4.
- Either way, say explicitly that the COLS=8 FANOUT=1 memtile limit is inferred, not built.

The commit subject cannot be amended without a rewrite, so the README and ledger carry the correction.

### Minor

- **M1. Date placeholder.** `18-reconfig-scaling/Makefile:157` reads "Until 2026-09-2x"; the README :427 says
  2026-09-26. Fix: write `2026-09-26`.
- **M2. Garbled llama sentence.** `19-ctrl-multicast-bench/README.md:1842` reads "counts a llama token at 290
  configurations with an enable epoch of 322". The source (task-A-report :59-61) is 322 entries, 290 of them with
  an enable epoch. Fix: "counts a llama token at 322 configurations, 290 with an enable epoch (483 enable awaits;
  the other 32 are StridedCopy and Repeat)".
- **M3. `fl_col8` has no ledger line.** `19-ctrl-multicast-bench/README.md:1847` says "`fl_col8` is GREEN on its three
  part entries". Its source is only task-D-report :70 and `$TMPDIR/p1d_fl_col8_ss.log`; `p1_ledger.md` `## Task D`
  does not carry it. Fix: add the line to the ledger.
- **M4. Carried deferred minors, still open.**
  - `tools/aiecc/IRTransforms.h:1322` has a stray line break ("unchanged. Returns / nullptr ...").
  - `18-reconfig-scaling/test.cpp:37-39`: the `D` usage continuation lines are not indented.
  - arm_counts has no synthetic test for the main-TXN override.
  - Fix, or keep them listed as deferred.
- **M5. Hardcoded workspace path.** `18-reconfig-scaling/run_campaign.sh:22` puts this workspace's absolute path in
  a tracked comment. The script itself only needs `TMPDIR` (:39). Optional fix: "source your workspace's
  `tmp/env.sh` (sets TMPDIR)".
- **M6. Fallback through SystemExit.** `19-ctrl-multicast-bench/tools/sbx_model.py:60` reaches the part-entry
  fallback by catching `SystemExit` from `seq_text`. It works and has tests. Optional fix: try the base entry only
  when `entry` has no sequence, by testing presence, rather than using the exit as control flow.
- **M7. Out-of-plan: `wormhole.py` fails open.** On a `.prj` with no build products it prints rc=0 "SAFE (0
  findings)": `$TMPDIR/t14_steps.out` :54 and :58 (the failed c4 builds, while sync_sat, deliver and reach correctly
  error). No P1 device step was exposed, because every dispatched dir had a real `make all`. The gate should still
  fail on missing input. This plan did not change the tool; record it as a follow-up.
