# Plan review r1: executability and measurement validity

- **Plan:** `programming_examples/reconfiguration/docs/ctrl-delivery-plan-g1-m0.md` @ `080c8135f`
- **Reviewer axis:** executability, and whether the measurements are valid.
- **Method:** read-only. I made no tracked edits and ran no device commands.
  - Offline, I ran `make -n`/`-W`/`-p` what-ifs, `sync_model` and `sbx_model` on the existing `c0_` prjs, and `lat_stats` on
    the existing rung 18 samples.
  - A forked sub-review checked the C++, tablegen and lit feasibility; its findings are merged below (tagged [cpp]).

**Verdict: not executable as written.**
- Two Critical findings stop the device and latency tasks (9, 11, 12) partway.
- A third invalidates the FG1b falsifier.
- The C++ design compiles in principle. It needs one fix (the option category), and three lit fixtures need fixing.
- The measurement design is sound in structure. Its design numbers and one confound need stating.

---

## Critical

### C1. Every `c0_` dir goes stale for `make` once Task 3 edits `common/common.mk`. Rung 20's `c0_` dirs are also stale against the new aiecc. The c0 arms in Tasks 11 and 12 then give NOTRUN and stop the campaign.

**Two stale prerequisites:**
- **`common.mk`** is a prerequisite of every rung's `design_c%.mlir` and `test.exe`. `make -p` shows:
  - rung 18: `zz/design_c%.mlir: gen.py Makefile ../common/common.mk zz/.genflags` and
    `zz/test.exe: test.cpp .../harness.h Makefile ../common/common.mk`;
  - rungs 17, 19 and 20 are the same (20: `test.exe`).
  - Evidence: `make -n -W ../common/common.mk BUILDDIR=c0_r18_off_ps1 <c1 flags> all` prints `==>  gen.py` for every design, then
    `==> aiecc`.
- **aiecc:** rung 20's `union.elf` also depends on `$(AIECC_BIN)` (`20-decode-union/Makefile:79,94`). That is
  `install/bin/aiecc` (`command -v aiecc` under env.sh). `make -n -W $(command -v aiecc) BUILDDIR=c0_r20_off_ps1 MODE=off
  PARALLEL_SHIMS=1 all` prints `==> aiecc ... union.elf` and `==> clang ... test.exe`.
  - Plan 1a never hit this: it changed neither `lib/include/tools` nor `common.mk`.

**The failure:**
- `campaign.py:run_arm` runs a real `make BUILDDIR=<dir> ... all` (`campaign.py:32-39`). In a read-only `c0_` dir the rebuild
  fails, or prints `==>`, and returns `(3,-1,"NOTRUN")`.
- Then `to != 0` is true, so it writes `STOP ... no re-run` (`campaign.py:98-104`).

**Affected steps:**
- Task 11 Step 2: the A/A arm `c0_r18_off_ps1`. The plan's note says "a no-op in a read-only dir", which stops being true after
  Task 3.
- Task 12 Step 1 (`c0_r18_<m>_ps1`) and Step 2 (`c0_r20_<m>_ps1`).

**Fix:**
- Use the `d1_<name>` dirs as the reference arms in Tasks 11 and 12: `d1_r18_off_ps1` for the A/A, and `d1_r18_<m>_ps1` and
  `d1_r20_<m>_ps1` for the G1 pairs.
  - Task 6 Step 2 proves each one byte-identical to its `c0_`.
  - They are built with the final toolchain and the final `common.mk`, so they are still the same arm with the same flags
    (memory: oracle = same build).
- State in Global Constraints that after Task 3 a `c0_` dir is a file reference only (artifact_diff, sbx_model), never a make
  or run target.
- Add a check before each campaign: `make -q`-free `make BUILDDIR=<ref> <flags> all` must report steps=0. As in Task 6 Step 7,
  run it on every arm of each campaign file.
- Also correct Global Constraints `:143-146`. Rung 20 does track aiecc flags (`UFLAGSTAMP`, `20-decode-union/Makefile:76-94`,
  whose `union_key` includes `$(aiecc_flags)`), and it also tracks the aiecc binary.

### C2. The make flags for the g1 device runs omit `MERGE_ENABLE=1`, so rung 19 and 20 runs are NOT RUN, or silently rebuild a non-merge union.

**Where the flag is missing:**
- Task 9 Step 1 runs `c_run1.sh 20 g1_r20_off_ps0 "MODE=off PARALLEL_SHIMS=0" ...` (and the ps1 twin).
- Task 6 Step 7 defines `g1_devrun.txt` as `<rung> <dir> <make flags> | <run vars>` and never says the flags must carry
  `MERGE_ENABLE=1`. The obvious source, `g1_arms.txt` (a copy of `c1_arms.txt`), does not carry it.

**Why it fails:**
- The g1 dirs were built with `MERGE_ENABLE=1` (Task 6 Step 1), so their flag stamps contain `--ctrlpkt-merge-enable`. The stamps
  are rung 20's `.aiecc_union` and rungs 17 and 19's `.aiecc_<elf>` (`17/Makefile:139-148`, `19/Makefile:145-154`).
- `c_run1.sh:12` runs `make BUILDDIR=$dir $flags all`, and the stamp recipe then tries to rewrite the stamp:
  - in a read-only dir (Task 6 Step 7 chmods them) that is a make error, and `c_run1` returns NOT RUN (exit 3);
  - in a writable dir it is a rebuild of the default union under a `g1_` name (caught only by the `==>` count).

**Also affected:**
- Task 6 Step 7's no-op `make all` check on g1 dirs.
- Task 12 Steps 1-2 (the g1 campaign arms). Rung 18 escapes only because it has no stamp.

**Fix:** state once, in Global Constraints, that a `g1_` dir's make flags are its `g1_arms.txt` flags plus `MERGE_ENABLE=1`. Use that
string in `g1_devrun.txt`, Task 9 Step 1, the Task 6 Step 7 no-op check and the Task 12 arms files. Do the same for `m0_`
(they already carry `PROBE_*` from `m0_arms.txt`; good).

### C3. FG1b as written drops the wrong awaits, so it re-tests the existing undrained-prefix hazard instead of a merged enable.

**The fixture (`build_t0d_span/overlay_2_ctrlpkt_c2_span.prj/ctrlpkt_to_dma.mlir:758-796`), in `@config_1`:**

| lines | content |
|---|---|
| 760-766 | the prefix phase, 7 pushes (col0 prefix plus the residuals of cols 2-7) |
| 767-773 | its awaits |
| 774-775 | the post-prefix phase (`%7` col0, `%8` col1) |
| 776-777 | its awaits |
| 778 | the span enable `%9` (col0) |

**What the edit drops:** the edit in Task 3 Step 6 removes the awaits from the first await to the next push, which is lines
767-773. That merges the prefix with the post-prefix residuals, the same hazard `test_planted_undrained_prefix_is_red`
(`test_tools.py:364-377`) already pins, so the test goes red (ORDER) for the wrong reason. The plan's own check note ("the span
enable is the next push after those awaits") is false for this fixture.

**Second problem:** the "non-vacuous" step (edit returns `text` unchanged) does not reach `deliver.py`. `Planted.__enter__`
raises `AssertionError("planted edit changed nothing")` (`test_tools.py:175-177`), so that step proves nothing about ORDER.

**Fix:**
- Drop the awaits immediately preceding the first enable push: the last await group before the first data push (lines 776-777
  here). Locate them by finding the enable chain, for example the push whose BD chain holds the 0x32000 Core_Control packet,
  not by position.
- For non-vacuity, use a harmless edit that changes text (for example, drop an await in the teardown region, or add a
  comment) and assert rc 0.

---

## Important

### I1. Rung 19 predictor (Task 6 Step 3) mispredicts 12 arms.
- The 24 rung 19 `r19_{core,dma,switch,full}_f*` arms carry `CTRL_MCAST=column` in their flags (`c1_arms.txt`). Their names
  hold neither `off` nor `column`, and rung 19 defaults to column (`19/Makefile:43`).
- So the 12 `_ps1` ones are predicted `same`, but should change: their cores gate on the consumer lock first
  (`c0_r19_core_f2_ps1/.../input_with_addresses.mlir`, first op after the loop header is
  `use_lock(%a1_0_cons_cons_lock_0, AcquireGreaterEqual, ...)`), and their entries have enable phases (3 epochs each, sbx_model).
- Fix: predict from the flags, not the name:
  - `changed` iff the rung is in {18, 19, 20};
  - and `PARALLEL=1` / `PARALLEL_SHIMS` ≠ 0;
  - and the mode (`CTRL_MCAST`, or `MODE` on rung 20, defaulting to rung 19's `column`) is in {off, column}.

### I2. The invented helpers in `g1_order.py` and `m0_check.py` do not exist.
The plan says the names "are read from its Model class, not invented". They are invented. The real API:

| plan | real |
|---|---|
| `sync_model.build(prj)`, `m.entries` | `sync_model.load(prj, entries=None)` → `Model(prj, init, runlist, rows)`; iterate `m.runlist` (`sync_model.py:148-153,527-538`) |
| `x.kind == "push"/"sync"`, `x.control` | event dataclasses: `isinstance(x, sync_model.Push)` with `.control`, `.token`, `.col`; `isinstance(x, sync_model.Sync)` (`:82-113`) |
| `txn_decode.decode(bytes)` → ops with `.name` | returns `(header, ops)`; `op.kind` ∈ `W, BW, MW, SYNC, PATCH, LOADPDI, SCRATCH, UPDREG, PREEMPT` (`txn_decode.py:17-78`). There is no `push_queue` and no `maskwrite32`. |
| `sync_model.txn_bytes(prj,e)` | `inst,_ = sync_model.instances(prj)`; `txn_decode.decode_file(sync_model._local(prj, inst[e]["TXN_ctrl_code_file"]))` |
| `sync_model.payload_bytes` | `4*len(sbx_model.words(prj, e))`, or `Entry.payload_words` |
| `op.issue_token` push count | `sum(isinstance(x, Push) and x.token for x in entry.events)` (host token pushes, data included; `AIEDmaToNpu.cpp:163-202` emits the maskwrite for every `issue_token` push) |
| `sync_model.enable_columns` | the control `Push` columns between the second and third sync groups. On c0 rung 18, the event order is 8 Pct, 8 S, 8 Pct, 8 S, then data, then teardown. |

- Fix: replace both sketches with working code against that API; the table above is enough.
- For the census: in `m0_check`, K extra per token push shows as `Counter['MW'] += K*tokens`, and W probes keep `Counter` equal
  for every kind (BW, PATCH, W, MW, SYNC).
- Measured baseline on c0 r18 off `config_1`: `BW 144, PATCH 144, W 40, MW 32, SYNC 32`.

### I3. Task 12 Step 3 names a script that does not exist.
- `g3_llama_ab.py` is not in `$TMPDIR`, and a find over `tmp/` returns nothing. Plan 1a only specifies it (plan-1a.md:4416ff);
  it was never produced.
- It also references a `build_elf_g1/<m>` that Task 7 never creates: Task 7 leaves the G1 builds at `build_elf/<m>`.
- Fix: say "write `$TMPDIR/g1_llama_ab.py` from Plan 1a Task 18 Step 3's specification", and add the move of `build_elf/<m>`
  to `build_elf_g1/<m>` (with the same open-top-dir / assert pattern) before the symlink switch.

### I4. [cpp] Lit fixtures that cannot test what they claim.
- **`merge_span_prefix` and `merge_cross_sourced`:** their source tests hold no Core_Control enable packets.
  - `ctrl_pkt_to_dma_prefix_disjoint.mlir` addresses decode to offset 0x0.
  - `ctrl_pkt_to_dma_span_src_col.mlir` addresses decode to 0x0/0x4.
  - So `enableGroups` is empty, the merge block is skipped (`clMergeEnable && !enableGroups.empty()`), no remark fires,
    and FG1b-lit is never exercised.
  - Fix: add an enable (`col<<25|row<<20|0x32000`, data 1, with the attribute) for every member tile.
- **Dedup and expand bases:**
  - `ctrlpkt_dedup_multicast.mlir` case 1 (lines 19-43) has no enable. The dedup buckets enables separately
    (`AIECtrlPacketDedupMulticast.cpp:253-257`), so add identical enables at 2301952 (0,2) and 3350528 (0,3).
  - The plan's grep for an expand test with an overlay and cores finds only files with no `aie.core`. Build the case from
    `test/Passes/expand-load-pdi/error_require_lowered_core.mlir` plus the overlay of `self_clear_full_protocol.mlir`.
- **`merge_all_proved` CHECKs:**
  - `aie.dma_bd({{.*}}) {len = 3` never matches the printed `aie.dma_bd(%x : memref<?xi32> offset = 12 len = 3)`
    (`ctrl_pkt_to_dma_parallel_shims.mlir:45-66`).
  - `CHECK-NOT: aiex.dma_start_bd_chain_for {{.*}}len = 3` is vacuous, because the start op prints no `len`.
  - Fix: check the chain's `offset = … len = 3` BDs, ending with `offset = 12`, then `aie.end`. After the two awaits add
    `CHECK-NEXT: arith.constant 42` (the app op).
- **Enable-waves count:** `ONE-COUNT-4` counts config, enable and teardown pushes alike. Check the enable sequence explicitly,
  or compare total push and await counts across the two RUNs.
- **`expected-remark` placement:** for zero-context implementers, add a note that the remark location is the `aie.core` op
  (checker) or the first enable `aiex.control_packet` (merge). The annotation must be `// expected-remark @below {{...}}`
  on the line before it.

### I5. The drain M0 measures includes lost cross-column overlap, not only the barrier (R54/R7-style confound).
- Splitting the enable epoch into waves also serializes the enable chains' transfers, which today overlap across 8 shims.
- So the per-drain slope is (host sync round trip) + (the wave's un-overlapped chain time). On `off` (4 enable BDs per column,
  measured from c0 r18 events) that term is larger than on `column` (1 BD per column).
- The plan's scope note covers only config drains.
- Fix, reported only and gating nothing:
  - report the `off` and `column` slopes side by side, with their difference read as the transfer component;
  - state that G1's predicted saving uses the same enable-drain definition, so the model reading is internally consistent.

### I6. The n=60 design numbers are optimistic, and are borrowed from rung 17 for rung 18.
- **The design number:** "1.2 us" is 1.96 × 1.2533 × 3.749 / √60. That uses the single-arm per-invocation sd
  (`a0_protocol.json sd_ps1=3.749`), not the sd of a paired difference.
- **Measured on rung 18** from the existing `cp_r18_pr_{off,column}_ps1` samples (30 reps, 240 samples/invocation):
  - per-arm q10 sd 3.81 and 3.82;
  - paired off−column sd 4.79;
  - so at n=60 the median half-width is about 1.5 us and the W8 per-drain half-width about 0.22 us.
- **At the A0 positive control** (n=221, half-width 0.51), scaled to 60, it is about 1.0 us.
- **Rung 18 statistic:** the q10 is taken over 240 samples mixing 8 configs, not the 30 samples A0 calibrated. The mixing is
  harmless for per-entry arithmetic, since every sample is one entry, but the sd is a different quantity.
- **Verdict:** n=60 is still adequate. Fix: quote the rung 18 figure (sd_diff ≈ 4.8, half-width ≈ 1.5 us) as the design
  number and cite its source.

### I7. The proof census reads a file that is not dumped.
- `physical_with_elfs.mlir` is an in-memory graph node (`aiecc.cpp:1318`). No `c0_` prj contains it; the prj has
  `input_with_addresses.mlir` and `input_physical.mlir`.
- The attribute set before SCF-to-CF survives on `aie.core` in `input_with_addresses.mlir`.
- Fix: census `input_with_addresses.mlir`.

---

## Minor

- **M1 [cpp]. Option category.** `llvm::cl::cat(aieCompilerOptions)` does not exist, and no aiecc option uses `cl::cat`.
  `CommandLineOptions.h` uses `inline cl::opt` with `namespace cl = llvm::cl` (`:39,441`). Fix: drop `cat(...)` and use
  `inline cl::opt` like the neighbours.
- **M2 [cpp]. `method` is out of scope.** It is declared at `aiecc.cpp:1347`, after the `withAddresses` lambda (1049-1079).
  Fix: compute `reconfigMethod == ReconfigMethod::Ctrlpkt` (the global used at `:2290`) before 1049 and capture it.
- **M3 [cpp]. Unreachable message.** "a loop body with no gating acquire" is never emitted: the recursive `walk` hits
  `scf.yield` and returns "no gating acquire". Cosmetic.
- **M4. Rung 17's remark reason** will most likely be `scf.index_switch`, not `func.call`.
  - `c0_r17_c8_column_ps1/.../input_with_addresses.mlir`: the first lock op in the loop is
    `use_lock(%C_L1L2_0_0_prod_lock_0 (init 2), AcquireGreaterEqual, 1)`, which does not gate, followed at once by the buffer
    `cf.switch` (an `scf.index_switch` region op in scf form).
  - The verdict (unproved, so rung 17 is identical) holds.
  - Fix: expect "a side effect before the gating acquire: <first effectful op>" and record it, rather than naming `func.call`.
- **M5. `llama_gates.sh` overwrites Plan 1a's logs.** It writes `$TMPDIR/a0_llama_g_<tool>_<m>.log`, so Task 7 Step 3
  overwrites the recorded A0 and Plan 1a gate logs. Fix: copy them aside first, or run a sed'd copy with a `g1_` prefix.
- **M6. `$T` is wrong in Task 6.** Steps 2-5 run from `programming_examples/reconfiguration` but use `$T`. The plan fixes this
  only in a parenthesis after Step 2's block. Define `T=19-ctrl-multicast-bench/tools` at the top of Task 6.
- **M7. Model reading vs scope.** Task 12's model reading multiplies "ops removed" (W, SYNC and MW) by the per-op cost of a
  pre-push MW. Task 11 Step 3 says no other op inherits it. Fix: label the reading as MW-cost-extrapolated, or count only the
  removed MWs.
- **M8. Rung 17's sibling check is trivial.** Rung 17 has one K level (K16), so "monotone in K" means nothing there. Say so,
  or add K4.
- **M9. Stale comment and BD budget.** The "Peak live control BDs per column … <= 6" comment (`AIECtrlPacketToDma.cpp:~741`)
  becomes false under merge. The measured worst case on c0 is config plus enable ≤ 10 per column (r18 off, r19 dma_f4_off,
  r20 off `gemv_rope`: 6+4), which is under the budget. Update the comment beside the "Two-phase" comment the plan already
  edits.
- **M10. Reinstalls after Task 6.** Any `ninja install` after Task 6 (for example a Task 5-style fix found later) makes every
  rung 20 `d1_/g1_/m0_` dir stale via `$(AIECC_BIN)`. Add: "a reinstall after Task 6 means rebuilding into fresh dirs and
  re-gating".
- **M11. Hypothesis [cpp]: core recompiles.** Proved cores carry the unit attribute into the per-core split modules
  (`aiecc.cpp:1095-1099`), so every g1 build recompiles its cores. The ELFs are expected to be byte-identical; Task 6 Step 3's
  `ps0`/span identity is where a difference would show.
- **M12. Hypothesis [cpp]: array arms.** The dedup tags `xcolPrefix` only for groups issued from more than one column
  (`Dedup.cpp:266-273`). So an array configuration with no residual outside its source column could merge. That would be
  sound (a single stream), but the "array never merges" claim would be wrong. Task 6 Step 3 would catch it.

---

## Checked and OK

- **Tools:**
  - `sync_model.runlist(prj, entries)` and `sbx_model.epochs(prj, entry)` exist, and both work on c0 and llama prjs. On c0:
    r18, r19 and r20 entries give 3 epochs (config, enable, teardown); r20 `repeat` gives 2, with no enable.
  - `artifact_diff.py` prints exactly `identical` or one line per difference, and exits 0 or 1 (`:13,78`).
  - The CLIs match the plan: `deliver.py`, `wormhole.py` and `reach.py` take `<prj>`; `sync_sat.py` takes
    `prj --entries --overlap`.
  - `campaign.py`'s arms format is `<rung> <name-or-label@dir> <flags>`, via `split(None,2)`. It takes `--reps --seed --tag
    --samples`, writes `cp_<tag>.txt` ending `CAMPAIGN DONE`, and has no ALLOW_C0 guard.
  - `c_run1.sh`'s ALLOW_C0 guard applies only to c_run1.
  - `reconfig_correctness.py` takes `weights tokenizer --reconfig-method --out`.
  - `c_llama_stamp.py <m> <dir> [ref]` takes `AIECC_EXTRA_FLAGS` into account.
  - `llama_build_only.py <method>` works as the plan uses it.
  - `llama_logits_expand.npy`, `c0_amd_iron_head.txt`, the six `llama_stamp_<m>.txt` and `llama_env.sh` are all present.
- **Make variables:**
  - Rung 18 uses `PARALLEL`; rungs 17 and 19 use `PARALLEL_SHIMS`; rung 20 uses `MODE`, `PARALLEL_SHIMS` and a run-only
    `ENTRY`. The plan uses each correctly, including the m0 arms.
  - `MERGE_ENABLE`/`PROBE_*` after `aiecc_flags := --no-progress` (`common.mk:88`) reach every rung's aiecc: rung 17's
    `+=` and FLAGSTAMP, rung 18's rule (`:187`), rung 19's (`:156`), and rung 20's `single_flags`/`union_flags` (`:30,55`,
    both `:=` after the include).
- **Predictions:**
  - Rung 18, 19 and 20 cores (and llama's non-Softmax ones) put the consumer acquire first, so the rule proves them.
  - Rung 17 is unproved (see M4).
  - Llama `op9_Softmax` is refused with the host set_lock reason ([cpp]: `fused_op_fused.mlir:2159`).
- **The ctrl-id-repeats probe is neutral to `sync_sat`.**
  - A same-value MW leaves the image unchanged: `res` is a union of view ∪ pending (`sync_sat.py:430-436`).
  - The `CTRL-ID-HOST` check passes on the right id (`:440-455`).
  - The overlap report lists only addresses a payload wrote, and payloads do not write shim DMA ctrl.
- **Enable-waves keeps the TXN op multiset.** It keeps the same pushes, token MWs, BD blockwrites, patches and syncs, and only
  their order and BD IDs change. So comparing counts by kind is the right check.
- **The A/A design is meaningful:** two independently built identical arms, interleaved. It works once C1 is fixed with `d1_`.
