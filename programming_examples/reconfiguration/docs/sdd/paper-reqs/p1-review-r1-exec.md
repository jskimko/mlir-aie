# P1 plan review, round 1: executability and device/build safety

Plan: `programming_examples/reconfiguration/docs/paper-evidence-plan-p1.md` (commit 91a4f4147).
Reviewer scope: read-only on tracked files, no device commands. All scratch work is in `/tmp/claude-1000/p1r1/`.
`git status --untracked-files=no` shows 0 modified files after the review.

**Verdict.** One Critical: sequencing against G1/M0. Four Important, all small fixes. The code itself holds up.
I ran every Python listing, and linked the C++ of B and E into scratch `aie-opt`/`aiecc` binaries. Every lit
check and every offline number the plan predicts reproduced, with two vacuous falsifiers, listed below.

---

## What was verified offline (evidence)

**Task A.**
- `arm_counts.py` and the 7 `ArmCounts` tests were run from the plan text, spliced into a scratch copy of the tools
  dir: 7/7 OK.
- The Step 5 table reproduces exactly on all 9 rung 18 arms (epochs, transfers, awaits, enable epochs, bytes and
  busiest words).
- Llama: `SUMMARY entries=322 ctrl_entries=322 enable_entries=290`, and the 32 without are
  `Counter({'StridedCopy': 16, 'Repeat': 16})`. The run takes 68 s.
- All three `RESETS` lines match the plan.

**Task C.**
- The `artifact_diff --map` rewrite and the 2 `ArtifactDiff` tests pass.
- The first test is red on the old `main` (`--map` is read as the old dir).

**Task D.**
- The `design_device` rewrite and `test_part_entry_loads_its_parent_design_device` pass, and the test is red before
  the fix.
- `sync_sat.py fl_col8 --entries sequence_cfg,sequence_data,sequence_clr` gives `GREEN entries=3 findings=0`.
- The `test.cpp` edits of Step 4, applied to a scratch copy, pass `clang -std=c++17 -fsyntax-only` with rc 0.
- A rung 18 `--data-only-entries` build (installed aiecc, scratch BUILDDIR, ps0 and ps1):
  - 32 runtime entries;
  - `config_i` TXN and payload equal to `d1_` on 8 of 8 entries;
  - `sync_sat` on PARTS: `GREEN entries=24`;
  - deliver PASS, wormhole SAFE, reach PASS (with the patched `sbx_model`).

**Task E, C++.**
- The patched `AIEXPasses.td` goes through `mlir-tblgen`.
- `AIECtrlPacketToDma.cpp` compiles with the build's exact flags (`-Werror=sign-compare -Werror=unused`).
- Swapping that object into a copy of `libAIEXTransforms.a` gives a scratch `aie-opt`. With it, the plan's lit test
  passes in full: `K2`, `K8`, `W2` and `ME` (with `--verify-diagnostics`) all rc 0, and the `k0/k1`, `p0/p4` and
  `s0/s4` diffs are identical.
- All 20 existing `ctrl_pkt_to_dma*.mlir` RUN lines give output byte-identical to the installed `aie-opt`, so the
  default emission is untouched.

**Task B/E, aiecc.**
- The option, gate and lambda edits compile.
- A scratch `aiecc` was linked against the patched AIEX library. Every RUN of the Task B lit test holds:
  - the FK1 `cmp`s (unset vs `auto`);
  - `on` == shim-parallel payload;
  - `not cmp` unset vs `on`;
  - `SERIAL`: 0 `dma_start_bd_chain_for`, 29 `dma_memcpy_nd` against 34 unsorted.

**Rung 18 with the scratch aiecc (scratch BUILDDIRs).**
- Sorted serial `off`:
  - `config_1` has 128 epochs, 128 transfers and 128 awaits, 32 enable epochs, 68384 B;
  - the payload equals `d1_r18_off_ps1` on 8 of 8 entries.
- `PROBE_SPLIT=4` ps1: `p1_split_check` gives `bad=0` (awaits 24→48, epochs 3→6, payload same). The Step 8
  artifact_diff filter leaves 0 lines.
- `MERGE_ENABLE=1 PROBE_SPLIT=4`: `bad=0` (16→40, 2→5).
- All three: sync_sat GREEN, deliver PASS, wormhole SAFE, reach PASS. `g1_order.py` on the merged split arm gives
  `bad=0`.

**Plumbing.**
- ELF names come from `tag` = `_ctrlpkt_n16`, so `--map _n16_par=_n16_ser` is the right map.
- The `c_run1.sh` and `g1_devbatch.sh` line format and run-var handling match the plan's lists.
- Rung 19/20 flag stamps carry `aiecc_flags`, so `SORT` and `PROBE_SPLIT` are tracked there.
- `getExpandLoadPdiPipeline` has one caller.
- 76 `d1_` dirs exist, and 1.3 TB is free.

---

## Critical

### C1. P1 never states that it starts after G1/M0's device work. Its first step invalidates dirs G1 still needs.

**Evidence.**
- The G1 ledger (`$TMPDIR/g1_ledger.md`) ends at "Task 11 Step 1".
- Still pending on the G1 side:
  - G1 Task 11 Step 2-3: campaigns on `m0_r18_*`, `m0_r17_c8_*`, `d1_r18_off_ps1` and `d1_r17_c8_off_ps1`;
  - G1 Task 12: `d1/g1_r18_*_ps1`, `d1/g1_r20_*_ps1` and the llama A/B, which flips `llama_run/build_elf/<m>`
    symlinks;
  - G1 Tasks 13-14: README commits.
- P1 has no start condition. `grep` finds no "after G1", "Task 12" or "G1/M0 complete".

What P1 would break if started now:
- **Task 0 Step 1 runs `ninja -C build install`.**
  - The installed `build/tools/aiecc/AIECCVersion.h` holds `e031c3712`, while HEAD is `91a4f4147`.
  - `tools/aiecc/GenVersion.cmake` rewrites the header when the SHA differs, so `aiecc.cpp` recompiles (it
    embeds `__DATE__`/`__TIME__`) and aiecc relinks.
  - Every rung 20 dir depends on `$(AIECC_BIN)` (`20-decode-union/Makefile:94,164`), so `d1_r20_*` and `g1_r20_*`
    go stale for G1 Task 12.
- **Task B Step 5 edits `common/common.mk`.**
  - `design_c%.mlir` and `test.exe` depend on `$(MAKEFILE_LIST)` (`common/common.mk:141,145`) in every rung.
  - G1's no-op `make all` check (`c_run1.sh:13-14`, and G1 Task 11 Step 2's `steps=0` loop) then fails on every
    `m0_`/`d1_`/`g1_` arm. The dirs are `dr-xr-xr-x`, so this is a blocked campaign, not corrupted baselines. It
    still blocks G1.
- **Task C renames rung 18's serial tag.** Any serial rung 18 dir that G1 still dispatches would get a host
  `--tag _ser` against a `_par` ELF.
- **Task A Step 5 and the tools suite read `llama_run/build_elf/ctrlpkt_parallel`.** Test
  `test_sync_sat.Overlap.test_ft7_softmax_lock4` reads it too. G1 Task 12 Step 3 moves that path and toggles its
  symlink.
- **Task 0's HEAD expectation.** It expects HEAD to be "this plan's commit … 0 tracked files modified". G1 Task 13
  commits after that and touches the rung 19 README, which Task A also appends to.

**Fix.** Add a Task 0 Step 0 gate and state it under Global Constraints ("Order").

```bash
grep -q '^## Task 12' $TMPDIR/g1_ledger.md && grep -q '^## Task 14' $TMPDIR/g1_ledger.md || { echo "G1/M0 not finished"; exit 1; }
pgrep -af 'test.exe|xrt-smi' && { echo "a device command is running"; exit 1; }
git merge-base --is-ancestor 91a4f4147 HEAD   # the plan commit is an ancestor; HEAD may be G1's record commit
```

- If the user wants Task A earlier, it is safe to run while G1 runs: offline, tools dir only, no install. But its
  llama line must read `build_elf_c0/`, which it already does, and not `build_elf/`, which the G1 line reads.
- B onward waits for the gate.

---

## Important

### I1. Task 0 Step 1 expects a no-op install, but the install relinks aiecc (plan :258, :263). The plan also has three installs, not two.

**Evidence.**
- C1: the SHA in the installed header differs from HEAD, so `aiecc.cpp` recompiles and aiecc relinks.
- Each P1 commit changes the SHA again.
- "Risks (whole plan)" says "Two installs (B, E)", but Task 0 adds a third.

**Fix.** Either drop the Task 0 install (A needs no toolchain), or expect "aiecc recompiled and relinked only; aie-opt
unchanged". In both cases, record that every rung 20 dir becomes a file reference from that point. G1's Task 0
ledger line has the same shape: "relinked aiecc only".

### I2. The lit falsifier for Review Focus 4 (no split on a prefix phase) is vacuous (plan Task E Step 1).

**Evidence.**
- `ctrl_pkt_to_dma_prefix_disjoint.mlir` has one BD per column, and its two prefix sources share one push-all/
  await-all batch (`p0.mlir`: 2 chains of 1 BD, one batch).
- I rebuilt the scratch `aie-opt` with the `none_of(... xcolPrefix)` guard deleted:
  - `prefix_disjoint`: the diff is still SAME, so the guard's removal passes;
  - `prefix_rest_column`, `prefix_overlap` and `prefix_per_source`: the diff DIFFERS, so each catches it;
  - with the guard, all three are identical.

**Fix.** Diff on `ctrl_pkt_to_dma_prefix_rest_column.mlir` (or `prefix_overlap.mlir`) instead of, or as well as,
`prefix_disjoint`, and update the Falsifier map row.

### I3. Task D Step 6's "cmd-same" check is vacuous (plan Task D Step 6).

**Evidence.** Both sides of the `diff` call `make -n` with the post-edit Makefile (`p1c_` vs `p1d_` BUILDDIR, then
`sed` to `X_`). The check therefore never compares the command before the edit with the command after it, so a
`DATA`-unset change to `run_args` would pass.

**Fix.** Compare against the pre-edit capture Task C already saves:
`diff <(sed 's/p1c_/X_/g' $TMPDIR/p1c_cmd_after_$n.txt) <(make -n BUILDDIR=p1d_r18_$n $f run | grep -F '&& ./test.exe' | sed 's/p1d_/X_/g')`.
Alternatively, capture `p1d_cmd_before_*` before Step 3, as Task C Step 1 does.

### I4. Some dispatched dirs have no gate of their own (Global Constraints, "Device safety").

**Evidence.** Global Constraints: "`sync_sat.py` runs on the runlist the device step dispatches". Four dispatched
dirs never go through `p1_gate.sh`:
- `p1b_r18_off_ps0` (Task B Step 11);
- `p1c_r18_off_ps0` (Task C Step 7);
- `p1e_r18_off_ps0` and `p1e_r18_off_ps1` (Task E Step 10; Step 9 lists only the probe and PAD-4000 dirs).

Each is byte-identical to a `d1_` dir, but the rule is stated per dispatched runlist.

A second gap: `s4me_r18_off_ps1` is a merged arm. G1 ran `g1_order.py` on every merged arm it dispatched (ledger
Task 6 Step 6: application host writes after the last config sync), which the merge's safety argument rests on.
P1's gate set omits it.

**Fix.**
- Add `bash $TMPDIR/p1_gate.sh 18 <dir>` for the four dirs, in the step before each device step.
- Add `python3 $TMPDIR/g1_order.py <s4me prj>` to Task E Step 9, expecting `bad=0`. I measured `bad=0` on a scratch
  s4me build.

---

## Minor

- **M1. The Task E Step 8 identity filter can pass vacuously.**
  - `grep -v '^bin npu_insts_…$\|^elf '` also drops "elf only in old/new" lines.
  - If the probe's ELF name ever differed from `p1e_`'s, no pair is formed, no `.bin` is compared, and the count is
    still 0.
  - Fix: filter only `^elf size \|^elf \.`, and require exactly 8 `bin npu_insts_full_elf_main_config_*` lines.
- **M2. The `run_campaign.sh` fix is tested only with `bash -n`** (plan Task C Step 5; brief item 6).
  - Offline test: put a stub `xrt-smi` on `PATH` that prints PASSED, then FAILED, and run
    `OUT=$TMPDIR/rc_t ARMS=bogus bash run_campaign.sh`. Expect rc 0 with "unknown arm", then rc 1. No device
    involved.
  - The script still pipes device commands:
    - `:85`: `make … fullsweep 2>/dev/null | grep … | tee`;
    - inside it, `common.mk:207`: `make run | grep METRICS`.
  - Its command-line `aiecc_flags="--no-progress -j $JOBS"` overrides common.mk's `+=`, so it silently drops
    `MERGE_ENABLE`, `SORT` and `PROBE_*`.
  - The new `OUT=${OUT:-${TMPDIR:?…}}` at `:39` runs before the `VAR=val` argument loop at `:40`, so `OUT=/x` given
    as an argument cannot rescue an unset TMPDIR.
  - Say in the README note that the script is not yet compliant with the pipe rule. Do not imply it is.
- **M3. `p1_gate.sh` log names collide.** Its suffix is `${3:+_e}`, so Task D Step 7's FULL call on a `dt_` dir
  overwrites the PARTS call's `_ss`/`_ov`/deliver logs. Put an entries label or hash in `L`.
- **M4. The Task E Step 9 overlap count is not scoped to Task E.** `cat $TMPDIR/p1g_*_ov.tsv` also counts Task B's
  and D's files. Glob the Task E dirs only.
- **M5. Nothing protects device commands from a tool timeout.**
  - `g1_devbatch.sh` with 11 lines and two validates, or the 24-dispatch serial floor, can outlast a 2-10 min shell
    tool timeout.
  - A killed command is exactly the "interrupt a device command" wedge trigger.
  - Say that device steps run detached (the harness's background mode, or `setsid nohup … &` plus a wait on the
    output file).
- **M6. The first-run rule is not met, and not recorded as a deviation, in two places.**
  - Task C Step 7 goes straight to a full batch (WARMUP=1 ITERS=6). Record the deviation (the ELF equals `d1_`, and
    only the host tag changed), or run `WARMUP=0 ITERS=1 TIMEOUT=10000` first.
  - For PAD 4000, the plan says "within the proven range", but rung 18's PAD sweep ran at `ROWS=4 COLS=4 NUM=2`
    (README :48). An 8x4 NUM=8 PAD-4000 serial arm is a new device size. Give `p4k_r18_off_ps0` its own
    `WARMUP=0 ITERS=1` run before the batch. (Hypothesis: low risk, since only the payload size changes.)
- **M7. The rung 19 first run of the split is not shown to split anything.**
  - Task E runs `s2_r19_c2_off_ps1_n1` without checking that its awaits grew.
  - Before the device, run `p1_split_check.py 2 d1_r19_c2_off_ps1 s2_r19_c2_off_ps1_n1 d1_r19_c2_off_ps1`. `zip`
    pairs `config_1` with `config_1`, and the NUM=2 reference has the extra entry.
- **M8. Small items.**
  - `ArtifactDiff.arm` uses `open(...).write(...)` without closing, and the scratch run printed ResourceWarnings.
    Use `with`.
  - `bash c_batch.sh pre … || exit 1` in an interactive step would exit the agent's shell.
  - `REQUIRES: peano` is unneeded (the fixture compiles in 0.5 s) but harmless.
  - In the K2, K8 and W2 runs, aie-opt prints "expected remark … was not produced" to stderr with rc 0. It is
    harmless, but you could note it in the test comment.

---

## Checklist against the brief

| brief item | status |
|---|---|
| (1) commands as written | OK apart from I3, M1, M3 and M4. Tool APIs, make variables per rung, `--map`, and the c_run1/g1_devbatch line formats were all checked |
| (2) C++ compiles; emitter ordering, chain naming, BD budget, merge and waves interaction, prefix skip | compiled, linked and lit-verified. The merged enable rides the last sub-chain (ME). Waves compose (W2). Prefix skip is correct, but its test is vacuous (I2) |
| (3) lit passes and is non-vacuous | passes. I2 is vacuous; FK1's `not cmp` holds (unset ≠ `on`) |
| (4) default identity baseline | sound: `d1_`, plus `MAP18` from Task C on. The rung 20 relink does not matter for the content comparison (G1 Task 6: d1 vs c0 76/76) |
| (5) device safety rules | brackets, no pipes, one re-run rule and serial-first all honoured. Gaps: I4 (missing gates, g1_order), M5 (timeouts), M6 (first runs). C1 is the sequencing gap |
| (6) run_campaign.sh and design_device fixes | design_device is correct and tested, red before and GREEN on fl_col8 and on rung 18 DATA builds. run_campaign is correct for the validate pipe but untested and still pipes the sweep (M2) |
