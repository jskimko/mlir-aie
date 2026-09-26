<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Paper evidence, increment 1: per-arm counts, the serial tile sort, rung 18 hygiene, the rung 18 floor, the split-await probe (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Revision 3 (2026-09-26):** review round 2 (`.superpowers/sdd/paper-reqs/p1-review-r2.md`, no Critical) folded in;
see "Review round 2" at the end. **Revision 2:** review round 1 adopted in full, with the controller's rulings. The
reviews are:
- `.superpowers/sdd/paper-reqs/p1-review-r1-reqs.md` (paper-requirements axis);
- `.superpowers/sdd/paper-reqs/p1-review-r1-exec.md` (executability axis).

See "Review round 1" at the end.

**Goal.** Six increments the paper draft needs from this repo, each a task with its own commit (F commits no code):
- **A (T5 + T11).** `arm_counts.py`: exact per-entry counts of any built arm, read from its artifacts. It covers
  the fold arms, the whole-context sets and llama's shipped build.
- **B (T3 = spec K1).** `--ctrlpkt-sort-tiles=auto|on`, so a serial arm can be timed at matched sort.
- **C (T1, rung part).** Rung 18's serial artifact tag matches its mode (`_ser`). `run_campaign.sh` writes under the
  workspace and never pipes a device command.
- **D (claim #18).** A rung 18 ctrlpkt data-only floor (`DATA=1`), as rung 17 has.
- **E (T4).** A hidden measurement probe `--ctrlpkt-probe-split-await=k` that splits every phase's column chains.
  At k = tiles per column it is the draft's matched-await arm.
- **F (T14, offline part).** The rung 19 `COLS=2` and `COLS=4` one-shim-chained (`xroute`) and column arms, built
  and counted. The device run waits for the user.

Task G reviews the whole plan and writes the paper feed into this workspace's vault.

**Scope.**
- Items A-E of `.superpowers/sdd/paper-reqs/paper-requirements-map.md` §5, then T14's offline part.
- Out of scope: see the end. Each entry gives its reason, and every question for the user is stated there.

**Architecture.**
- **A.** `$T/arm_counts.py` composes the readers the safety gate already trusts.
  - `txn_decode` covers every entry of any method: op kinds, pushes, BD writes, CP write bytes, LOAD_PDIs.
  - For fold entries with a control payload it adds:
    - `sync_model` for the control pushes and their payload writes;
    - `sync_sat.match_syncs` to pair control awaits to their pushes;
    - `sbx_model.epochs` for transfers, epochs and lane words.
  - It reads a `.prj` holding either `ctrl_pkt_overlay_config.json` (fold) or `full_elf_config.json` (a plain full
    ELF: rung 18 warm and blockwrites, llama's shipped build). A build dir with N ELFs is read as a set.
  - A field an arm does not define prints `n/a`.
  - `--resets` gives the LOAD_PDIs and the devices they name (T11). `--vs` gives the per-entry delta of two arms
    (the levers' Δpushes, Δbd_writes, Δawaits).
- **B.** `CtrlpktSortTiles::On` is OR'd into the tile-sort gate (`tools/aiecc/IRTransforms.h:1210`). `auto` passes
  `false`, so the default pipeline is unchanged. Rung knob `SORT=on`; rung 18 tags the one arm it changes `_sort`.
- **C.** Rung 18: `par_tag` → `ser_tag`. `artifact_diff.py --map` measures the rename by content.
  - `run_campaign.sh`: `OUT` defaults to `$TMPDIR` (after its argument loop), there are no device pipes, and the
    campaign `-j` rides a new `AIECC_JOBS` instead of overriding `aiecc_flags`.
  - `common.mk` `fullsweep` redirects `make run` to a file.
- **D.** Rung 18 `DATA=1` (`--data-only-entries`, tag `_data`) and `DATA_ENTRY=1` (host `--data-entry 1`, which times
  `main:config_<i>_data`).
  - `sbx_model.design_device` resolves a part entry to its parent's device, so `sync_sat.py` can gate the dispatched
    runlist.
  - Per-method floors for warm, blockwrites and write32 are not built. See "Out of scope".
- **E.** `aie-ctrl-packet-to-dma{split-await=k}`: in every phase (config, enable, teardown), each column's chain
  becomes min(k, that column's BDs in the phase) sub-chains of near-equal BD count.
  - Wave j pushes sub-chain j of every column, then awaits them all.
  - Offsets and lengths are unchanged, so the payload and one-BD-one-tile hold.
  - Merged enables (G1) ride the config phase's last sub-chain.
  - With enable-waves, the column waves are outer and the split is inner.
  - A phase carrying a cross-column prefix is not split.

  Rung 18 per-column BDs are 6 (config), 4 (enable) and 6 (teardown). At k ≥ 6 the arm pays 16 awaits per lane and
  128 in total, the same total as sorted serial's 128. Hidden aiecc flag `--ctrlpkt-probe-split-await=k`; rung knob
  `PROBE_SPLIT=k`.
- **F.** Builds only (rung 19), with `arm_counts` and a per-lane core-tile census. Merge-enable stays off
  (requirements map M:49, M:138).

**Tech stack:** C++17 (MLIR passes, aiecc), lit/FileCheck, Python 3 (unittest, the rung 19 tools), GNU make, XRT and
`xrt-smi`.

**Inputs:**
- requirements map (§1 rows T1, T3, T4, T5, T11, T14, #18; §4 stale sentences; §5 order);
- paper feed `/home/kimko/aie2p-gmk/ctrl-pkt-paper-0/obsidian/1-maps/ctrl-pkt/paper-inband-reconfig-tasks.md` (TK)
  and `-draft.md` (D, r5, obsidian `11f1ec2`);
- cleanup spec `docs/ctrl-delivery-cleanup-spec.md` "K1" (:406-415), FK1 (:644);
- format model `docs/ctrl-delivery-plan-g1-m0.md`;
- ledger `$TMPDIR/g1_ledger.md`.

**Facts verified offline for this plan** (2026-09-26, at code HEAD `e031c3712`; the plan commit `91a4f4147`
changes no code; read-only; scratch in `$TMPDIR/p1_plan_whatif`):
- **Rung 18 `config_1` from `d1_`**, matching README :440-444:
  - `off` serial: 287 epochs = 287 transfers;
  - `off` shim-parallel: 3 / 128, busiest [1873, 12, 252] words;
  - `column`: 3 / 112, [988, 3, 252];
  - `span`: 4 / 98, [295, 693, 3, 252];
  - bytes 68384 / 39776 / 31432.
- **Awaits** (total / critical-path):
  - `off` serial 287 / 287;
  - `off` ps1 24 / 3, of which 8 enable awaits;
  - `g1_r18_off_ps1` 16 / 2, with no enable epoch;
  - `span` ps1 18 / 4.
- **Rung 18 per-column BDs** are 6 / 4 / 6 (config / enable / teardown) on every column, read from the chains of
  `d1_r18_off_ps1`.
- **The sort:** the aie-opt what-if of the serial pipeline gives `config_1` 287 memcpys unsorted and 128 sorted.
- **Llama.**
  - `build_elf_c0/ctrlpkt_parallel`, per token: 322 entries, 290 with an enable epoch (the 32 without are 16
    StridedCopy and 16 Repeat).
    - Control awaits 4668 total and 934 critical-path; 483 enable awaits; 934 epochs; 16881 transfers.
    - Control payload 6,659,820 B; CP write bytes 865,904.
  - The shipped `build_elf_c0/expand`, per token: 322 empty-image LOAD_PDIs (161 `empty_0`, 161 `empty_1`); CP write
    bytes 3,315,128. Its `full_elf_config.json` names op0's TXN for instance `sequence`, but the main device's
    `npu_insts_full_elf_main_sequence.bin` is the one holding those resets.
- **Dry runs** of this plan's Python against the fixtures:
  - `arm_counts.py` and the 9 `ArmCounts` tests: OK;
  - `p1_split_check.py` k=1 self-checks: 8/8 on `d1_r18_off_ps1`, and with `--merged` on `g1_r18_off_ps1`;
  - the `--map` and part-entry tests: OK;
  - `sync_sat` with the new `design_device` on `fl_col8` parts: `GREEN entries=3 findings=0`.

  The exec reviewer independently compiled B's and E's C++ from revision 1, and every revision 1 lit check and
  number reproduced. Revision 2's E emission (all phases) is new code and is verified in Task E Steps 2 and 6.

## Global Constraints

Reused from `ctrl-delivery-plan-g1-m0.md` "Global Constraints", with this plan's names.

- **Environment.**
  - Every shell starts with `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh`
    (`TMPDIR=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp`).
  - Repo `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie`, branch `ctrl-pkt-reconf-bcast-0`; paths are
    relative to it. `R` = `programming_examples/reconfiguration`; `T` = `$R/19-ctrl-multicast-bench/tools`.
  - Ledger `$TMPDIR/p1_ledger.md`: every task appends `## Task X`.
- **Start gate** (exec C1). Nothing from Task 0 Step 1 on runs until Task 0 Step 0 passes. Step 0 requires:
  - G1/M0 finished (G1 ledger `## Task 12` and `## Task 14`);
  - no device command running;
  - the executed plan revision (the plan file's last commit) being an ancestor of HEAD, with the plan file clean.

  Every task runs after the gate, Task A included (review round 2 I2): no P1 step edits a tracked file, builds, or
  reads `$TMPDIR/llama_run/` while G1 Tasks 12-14 run and commit in this worktree.
- **Toolchain:** `ninja -C build install > $TMPDIR/p1_ninja_<task>.log 2>&1`.
  - **Three installs:** Task 0, B and E. Each HEAD change rewrites `AIECCVersion.h`, so every install recompiles
    `aiecc.cpp` and relinks aiecc. That is expected. Task 0's install changes aiecc only; B and E also change
    aie-opt.
  - Every install makes every rung 20 dir a file reference (via `$(AIECC_BIN)`). No install after a task's build
    campaign has started.
- **Lit suite:** `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
  build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion`.
- **Tools suite:** `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`.
- **Before every commit:** `source $TMPDIR/env.sh; pre-commit run --hook-stage pre-push --files <changed files>`.
  - Subject line only, prefixed `reconfig: `, no AI trailer.
  - One commit per task, when the task is done (after its device PASS; A after its acceptance; F after its builds).
    The commit includes the task's README section.
- **Identity is a measurement.**
  - `$T/artifact_diff.py` lists every build a change touches, same arm and same flags.
  - The reference is `d1_<arm>` (read-only, `e031c3712`, 76/76 identical to `c0_`).
  - From Task C on, rung 18 serial arms compare with `--map _n16_par=_n16_ser`.
  - An unexplained change is a defect. Byte-identity is never a reason to narrow a design.
- **Device safety.**
  - A red gate (`sync_sat.py` RED, `deliver.py`, `wormhole.py` UNSAFE, `reach.py`, `g1_order.py` BAD on a merged
    arm) means no device run.
  - Every dispatched dir is gated on the runlist the device step dispatches, including dirs byte-identical to a
    `d1_`.
  - Batches are bracketed by `c_batch.sh pre|post` (validate 3 PASSED; no new amdxdna/TDR/timeout kernel line).
  - Never pipe, interrupt or `timeout` a device command. If one hangs, stop the plan and tell the user. No reboot
    ask.
- **Device steps run detached** (exec M5).
  - Each device step's block is written to a script `$TMPDIR/<tag>.sh` and started with the Bash tool's
    `run_in_background: true` as `bash $TMPDIR/<tag>.sh > $TMPDIR/<tag>.out 2>&1`. The executor reads `<tag>.out`
    when notified.
  - A device command never runs under a foreground tool timeout, because a killed command is the wedge trigger.
    Inside a script, `|| exit 1` is safe.
- **A device run** is `bash $TMPDIR/c_run1.sh <rung> <dir> "<make flags>" "<run vars>" <tag>`: a real `make all`
  that prints no `==>` line, then the `./test.exe` command of `make -n run`. Lists go through
  `bash $TMPDIR/g1_devbatch.sh <list> <tag>` (lines `<rung> <dir> <flags> | <runvars>`, default
  `WARMUP=1 ITERS=6 TIMEOUT=60000`, brackets included).
- **Failures, one rule.**
  - Exit 0 continues.
  - Exit 5 (completed mismatch) gets exactly one re-run: a pass is then INTERMITTENT, a second failure stops.
  - Exit 3 or 4 stops the batch with no re-run. A timeout also stops the plan.
- **Order.**
  - A design's serial arm runs before its shim-parallel arm.
  - The first run of each change, and of each new design size, is `WARMUP=0 ITERS=1 TIMEOUT=10000`, one entry where
    the host allows it. Where it cannot, the deviation is stated in the step.
- **Baselines are read-only.** `c0_*`, `d1_*`, `g1_*`, `m0_*` and every `p1?_`/`k1_`/`dt_`/`s*_`/`t14_` dir, once its
  task's identity step has passed, are file references only. Every build goes into a fresh `BUILDDIR` named here.
- **Flag tracking.** Rungs 17, 19 and 20 have `cmp`-guarded aiecc flag stamps; rung 18 has none. So:
  - rung 18 names the knobs that change its ELF (`_sort`, `_data`);
  - `PROBE_SPLIT` builds go into a fresh dir per setting;
  - a dir's make flags are its build flags every time it is named.
- **Default power mode only.** Never `xrt-smi configure --pmode`. Latency is not a gate here: every device step is a
  correctness run.
- **Done means a device PASS** on every arm a task changes (F builds only; its device run waits for the user).
- **Builds stay inside the workspace.**

## Budget

- **Builds (about 193):**

  | task | builds |
  |---|---|
  | A | 2 (wholectx `warm`, `blockwrites`) |
  | B | 83 |
  | C | 6 |
  | D | 8 |
  | E | 76 + 12 |
  | F | 6 |

- **Disk:** about 60 GB. Task 0 checks that at least 150 GB is free.
- **Device (about 26 correctness runs):**

  | task | runs |
  |---|---|
  | B | 3 |
  | C | 2 |
  | D | 5 |
  | E | 16 |
  | F | none |

## Review Focus

1. **`--ctrlpkt-sort-tiles=auto` changes a build (FK1).** Pinned by lit `test/aiecc/ctrlpkt_sort_tiles_flag.mlir`
   (unset and `auto` `cmp` identical) and Task B Step 9 (76/76 against `d1_`).
2. **`SORT=on` on an already-sorting arm changes it (FK1b).** Pinned by Task B Step 9: 5 rung 18 arms, identical.
3. **A split sub-chain puts a merged enable ahead of a config BD of its column, or splits a tile's BD.** Pinned by:
   - lit `ctrl_pkt_to_dma_split_await.mlir` prefix `ME`;
   - `p1_split_check.py` (payload identical, transfers equal, awaits and epochs on the per-phase formula);
   - `g1_order.py` on `s4me` (Task E Step 9).
4. **A probe-enabled prefix phase routed to the split** (prefix-before-residual broken). Pinned by the lit `diff` on
   `ctrl_pkt_to_dma_prefix_rest_column.mlir`: the mutation `if (llvm::none_of(...) || clSplitAwait > 1)` in `emitPhase`
   turns it red (`r0` ≠ `r4`), measured in review round 2; `prefix_disjoint` does not catch it. Splitting inside the
   prefix branch (its batches and `after`) is caught by neither and is harmless: it only adds drains and keeps
   prefix-before-rest.
5. **`arm_counts.py` miscounts awaits: data syncs counted, a merged epoch counted as an enable epoch, or total mixed
   up with critical-path.** Pinned by:
   - `ArmCounts.test_merge_enable_drops_the_enable_epoch` (12/3/2 → 10/2/0: total, critical-path and enable
     awaits);
   - `test_serial_counts`;
   - `test_vs_is_the_per_entry_delta`;
   - the Task A acceptance: 24/3 and 16/2 on rung 18; 4668/934/483 on llama.

---

## Files

| file | responsibility | task |
|---|---|---|
| `$T/arm_counts.py` (new) | per-entry counts of any arm; `--resets`, `--vs`, `--json`; importable `collect()` | A |
| `$T/test_tools.py` | `built()`, `ArmCounts` (A); `ArtifactDiff` (C); `DesignDevice.test_part_entry_loads_its_parent_design_device` (D); `Artifacts.test_split_waves_are_epochs` (E) | A, C, D, E |
| `$R/19-ctrl-multicast-bench/README.md` | "Per-arm counts (`arm_counts.py`)"; the part-entry note; the T14 offline section | A, D, F |
| `tools/aiecc/CommandLineOptions.h` | `--ctrlpkt-sort-tiles`, the M0 comment fix (B); hidden `--ctrlpkt-probe-split-await` (E) | B, E |
| `tools/aiecc/IRTransforms.h` | `getExpandLoadPdiPipeline(..., sortTiles)` (B); `getCtrlPktToDmaPipeline(..., splitAwait)` (E) | B, E |
| `tools/aiecc/aiecc.cpp` | `sortTilesFlag` (B); `splitAwaitFlag` (E) | B, E |
| `$R/common/common.mk` | `SORT` (B); `AIECC_JOBS`, `fullsweep` without a device pipe (C); `PROBE_SPLIT` (E) | B, C, E |
| `test/aiecc/ctrlpkt_sort_tiles_flag.mlir` (new) | FK1 lit | B |
| `$R/18-reconfig-scaling/Makefile` | `sort_tag` (B); `ser_tag` (C); `DATA`, `DATA_ENTRY`, `data_tag` (D) | B, C, D |
| `$R/18-reconfig-scaling/run_campaign.sh` | `OUT` after the argument loop; no device pipes; `AIECC_JOBS` | C |
| `$T/artifact_diff.py` | `--map OLD=NEW` | C |
| `$R/18-reconfig-scaling/test.cpp` | `--data-entry` on the union model | D |
| `$T/sbx_model.py` | `design_device` for `_cfg`/`_data`/`_clr` parts | D |
| `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` | `split-await` | E |
| `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` | `TileGroup::enable`; `emitSplit`; every phase through it | E |
| `test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir` (new) | T4 lit | E |
| `$R/18-reconfig-scaling/README.md` | K1 (+ the 2×2 map), the tag note, the floor, the split probe | B, C, D, E |
| `$R/docs/ctrl-delivery-cleanup-spec.md` | "K1 as built" note | B |
| vault `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md` (workspace worktree) | Progress entry; "Feed for the paper workspace (P1)" | G |

---

### Task 0: start gate, state, suites, the arm list, helpers

**Files:** none tracked. Writes `$TMPDIR/p1_ledger.md`, `$TMPDIR/p1_arms.txt`, `$TMPDIR/p1_ident.sh`,
`$TMPDIR/p1_gate.sh`.

- [ ] **Step 0: Start gate** (exec C1).

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
grep -q '^## Task 12' $TMPDIR/g1_ledger.md && grep -q '^## Task 14' $TMPDIR/g1_ledger.md && echo "G1/M0 finished" || echo "GATE: G1/M0 not finished -- stop"
pgrep -af 'test[.]exe|[x]rt-smi|[l]lama_npu|[r]econfig_correctness' && echo "GATE: a device command is running -- stop" || echo "no device command"
PLAN=programming_examples/reconfiguration/docs/paper-evidence-plan-p1.md; REV=$(git log -1 --format=%H -- $PLAN); echo "executing plan revision $REV"
git merge-base --is-ancestor $REV HEAD && git diff --quiet HEAD -- $PLAN && echo "plan revision is in HEAD and clean" || echo "GATE: plan revision not in HEAD or plan file modified -- stop"
```

  - Expected: the three positive lines and the revision hash (ledgered). Any `GATE:` line stops the plan here.
  - The `pgrep` alternatives are bracketed (`[x]rt-smi`, `test[.]exe`, ...) so the pattern cannot match the shell
    that runs it. Measured in a quiet shell (2026-09-26, G1's offline llama gates running, no device command):
    `no device command`. The unbracketed revision-2 pattern always matched its own tool wrapper (review round 2 I1).

- [ ] **Step 1: State and suites.**

```bash
git log --oneline -1; git status --short --untracked-files=no | wc -l
md5sum install/bin/aie-opt install/bin/aiecc > $TMPDIR/p1_t0_bins_before.txt
ninja -C build install > $TMPDIR/p1_ninja_t0.log 2>&1; echo rc=$?; grep -c 'Building\|Linking' $TMPDIR/p1_ninja_t0.log
md5sum install/bin/aie-opt install/bin/aiecc | diff $TMPDIR/p1_t0_bins_before.txt - | grep -c '^>'
md5sum install/bin/aie-opt | diff <(head -n 1 $TMPDIR/p1_t0_bins_before.txt) - > /dev/null && echo "aie-opt unchanged"
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion > $TMPDIR/p1_lit_t0.log 2>&1; tail -n 6 $TMPDIR/p1_lit_t0.log
(cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/p1_tools_t0.log 2>&1; tail -n 3 $TMPDIR/p1_tools_t0.log)
cp $TMPDIR/g1_arms.txt $TMPDIR/p1_arms.txt; grep -vc '^#' $TMPDIR/p1_arms.txt
R=programming_examples/reconfiguration; ls -d $R/*/d1_r1[789]_* $R/20-decode-union/d1_r20_* | wc -l
df -h /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0 | tail -1
```

  Expected:
  - 0 tracked files modified.
  - The install recompiles `aiecc.cpp` and relinks aiecc only (the embedded SHA changed): 1 changed binary,
    "aie-opt unchanged". Every rung 20 dir is a file reference from here on.
  - Lit 0 FAIL: record L0. Tools `OK`: record T0.
  - 76 arm lines, 76 `d1_` dirs, at least 150 GB free.

- [ ] **Step 2: Helpers.**

```bash
cat > $TMPDIR/p1_ident.sh <<'SH'
#!/bin/bash
# usage: p1_ident.sh <prefix>: artifact_diff d1_<arm> vs <prefix>_<arm> for every arm of p1_arms.txt; one line per
# arm ("<arm> identical" or its first difference), then "SUMMARY identical=<n> other=<m>". MAP18 (env) is passed to
# rung 18 arms as extra artifact_diff arguments (from Task C on: MAP18="--map _n16_par=_n16_ser"). Offline only.
R=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration; T=$R/19-ctrl-multicast-bench/tools
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
ok=0; bad=0
while read rung name flags; do
  case $rung in ''|'#'*) continue;; esac
  d=$R/$(rdir $rung); extra=; [ $rung = 18 ] && extra=$MAP18
  v=$(python3 $T/artifact_diff.py $extra $d/d1_$name $d/$1_$name 2>&1)
  if [ "$v" = identical ]; then ok=$((ok+1)); else bad=$((bad+1)); fi
  echo "$name $(echo "$v" | head -n 1)"
done < $TMPDIR/p1_arms.txt
echo "SUMMARY identical=$ok other=$bad"
SH
cat > $TMPDIR/p1_gate.sh <<'SH'
#!/bin/bash
# usage: p1_gate.sh <rung> <dir> [<entries, comma-separated>]: sync_sat (on those entries, else the JSON runlist),
# deliver, wormhole and reach on the dir's one .prj; one "<dir> <gate> rc=<rc> <last line>" line each. Logs are
# $TMPDIR/p1g_<dir>[_<entries hash>]_*. Offline only.
R=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration; T=$R/19-ctrl-multicast-bench/tools
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
prj=$(ls -d $R/$(rdir $1)/$2/*.prj); [ "$(echo "$prj" | wc -l)" = 1 ] || { echo "$2 NO-UNIQUE-PRJ"; exit 1; }
L=$TMPDIR/p1g_$2${3:+_$(printf %s "$3" | md5sum | cut -c1-8)}
python3 $T/sync_sat.py $prj ${3:+--entries $3} --overlap ${L}_ov.tsv > ${L}_ss.log 2>&1; echo "$2 sync_sat rc=$? $(tail -n 1 ${L}_ss.log)"
for g in deliver wormhole reach; do python3 $T/$g.py $prj > ${L}_$g.log 2>&1; echo "$2 $g rc=$? $(tail -n 1 ${L}_$g.log)"; done
SH
chmod +x $TMPDIR/p1_ident.sh $TMPDIR/p1_gate.sh
bash $TMPDIR/p1_ident.sh d1 | tail -n 1
```

  Expected: `SUMMARY identical=76 other=0` (d1 against itself: the helper's null test).

- [ ] **Step 3: Ledger** `## Task 0`: the gate lines, HEAD, the install result, L0, T0, free space.

The rung-step preamble every later task uses:

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration
T=19-ctrl-multicast-bench/tools
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
export -f rdir
```

---

### Task A: `arm_counts.py` (T5) and `--resets` (T11)

**Files:**
- Create: `$T/arm_counts.py`
- Modify: `$T/test_tools.py`:
  - imports `:9-19`;
  - `built()` after `r17c` (`:83-91`);
  - class `ArmCounts` before `class NetStats` (`:772`).
- Modify: `$R/19-ctrl-multicast-bench/README.md` (a new last section)

**Interfaces:**
- Produces:
  - `python3 arm_counts.py <prj|elf|build dir> [--entries a,b] [--json FILE] [--resets] [--vs OTHER]`;
  - `arm_counts.collect(path, entries=None) -> (pairs, rows, extra)`. Each row has `entry` (label), `kind`
    (`init|entry`) and `elf`; `extra[label]` holds `prj`, `txn`, `loadpdi_devices` and, for control entries,
    `busiest_words`, `epoch_awaits`, `epoch_enable` and `lanes`. Task E uses it.
  - `resolve`, `is_enable`, `summary`, `CORE_CONTROL`.
- **Terms**, defined in the tool's docstring (reqs I-2, I-3, I-5, I-6):
  - `cp_write_bytes`: bytes the CP writes (4 per W/MW, 4 per BW word).
  - `loadpdi_bytes`: the summed size of the PDI files an entry loads (on `main:init`, the one-time setup's size;
    review round 2 m9).
  - `ctrl_awaits`: total awaits.
  - `crit_awaits`: critical-path awaits, the sum over epochs of the most awaits one lane pays.
  - `enable_awaits`.
  - `busiest_words_sum`: the sum over epochs of the busiest lane.
  - `max_lane_words`: the busiest lane's total.
- Consumes:
  - `txn_decode.decode_file`/`tile_of`;
  - `sync_model.load`/`QUEUES`/`BD_BASE`/`BD_END`/`Push`/`PayloadWrite`;
  - `sync_sat.match_syncs` (`sync_sat.py:91-112`);
  - `sbx_model.epochs`/`allocs` (`sbx_model.py:275-316`);
  - `regmap.tile_type`.

- [ ] **Step 1: Write the failing tests.**
  - Add `import arm_counts`, `import regmap` and `import sync_model` to the imports of `test_tools.py`,
    alphabetically.
  - After `r17c`:

```python
def built(name):
    """The single .prj of rung 19 build dir `name` (XCOL_FIXTURES): the ledger's read-only d1_/g1_ arms."""
    d = os.environ.get("XCOL_FIXTURES")
    if not d:
        raise AssertionError("set XCOL_FIXTURES to the rung 19 bench dir")
    hits = glob.glob(f"{d}/{name}/*.prj")
    if len(hits) != 1:
        raise AssertionError(f"build {name}: {hits}")
    return hits[0]
```

  Before `class NetStats`:

```python
class ArmCounts(unittest.TestCase):
    """arm_counts.py (paper T5/T11): counts read from the emitted artifacts, never modelled."""

    def row(self, path, entry="config_1"):
        _pairs, rows, extra = arm_counts.collect(path)
        r = next(x for x in rows if x["entry"] == entry)
        return dict(r, **extra[entry])

    def cli(self, *args):
        r = subprocess.run(
            ["python3", f"{HERE}/arm_counts.py", *args], capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    def test_core_enable_predicate(self):
        W = sync_model.PayloadWrite
        self.assertEqual(
            arm_counts.CORE_CONTROL, regmap._lookup("core", "CORE_CONTROL")
        )
        self.assertTrue(arm_counts.is_enable(W(0, 2, 0x32000, 1, 0, (), 0)))
        # bit 0 clear: a core held, not enabled
        self.assertFalse(arm_counts.is_enable(W(0, 2, 0x32000, 0, 0, (), 0)))
        # the same offset on a memtile is data memory
        self.assertFalse(arm_counts.is_enable(W(0, 1, 0x32000, 1, 0, (), 0)))
        self.assertFalse(arm_counts.is_enable(W(0, 2, 0x32004, 1, 0, (), 0)))

    def test_resolve_layouts(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            layout = {  # .prj -> (its config JSON, its .elf)
                "rung/x.prj": ("ctrl_pkt_overlay_config.json", "rung/x.elf"),
                "llama/fused_op_fused.mlir.d": ("full_elf_config.json", "llama/fused_op.elf"),
                "wholectx/full_c1_warm.prj": ("full_elf_config.json", "wholectx/full_c1_warm.elf"),
                "wholectx/full_c2_warm.prj": ("full_elf_config.json", "wholectx/full_c2_warm.elf"),
            }
            for prj, (cfg, elf) in layout.items():
                os.makedirs(f"{t}/{prj}")
                with open(f"{t}/{prj}/{cfg}", "w") as f:
                    f.write('{"xrt-kernels": [{}]}')
                with open(f"{t}/{elf}", "w"):
                    pass
            want = [(f"{t}/rung/x.elf", f"{t}/rung/x.prj")]
            self.assertEqual(arm_counts.resolve(f"{t}/rung"), want)
            self.assertEqual(arm_counts.resolve(f"{t}/rung/x.prj/"), want)
            self.assertEqual(arm_counts.resolve(f"{t}/rung/x.elf"), want)
            self.assertEqual(
                arm_counts.resolve(f"{t}/llama"),
                [(f"{t}/llama/fused_op.elf", f"{t}/llama/fused_op_fused.mlir.d")],
            )
            self.assertEqual(
                [p for _e, p in arm_counts.resolve(f"{t}/wholectx")],
                [f"{t}/wholectx/full_c1_warm.prj", f"{t}/wholectx/full_c2_warm.prj"],
            )
            with open(f"{t}/rung/y.elf", "w"):
                pass
            with self.assertRaises(SystemExit):  # an .elf with no .prj
                arm_counts.resolve(f"{t}/rung")

    def test_column_parallel_counts(self):
        prj = fixture("off4")
        r = self.row(prj)
        want = dict(W=12, BW=25, MW=11, SYNC=11, PATCH=25, LOADPDI=0, pushes=12,
                    bd_writes=25, cp_write_bytes=892, ctrl_pushes=10, ctrl_awaits=10,
                    crit_awaits=3, transfers=23, epochs=3, enable_epochs=1,
                    ctrl_bytes=8632)
        self.assertEqual({k: r[k] for k in want}, want)
        al, busiest = sbx_model.allocs(prj), []
        for ep in sbx_model.epochs(prj, "config_1"):
            per = {}
            for alloc, _off, n in ep:
                per[al[alloc][0]] = per.get(al[alloc][0], 0) + n
            busiest.append(max(per.values()))
        self.assertEqual(r["busiest_words"], busiest)
        self.assertEqual(r["busiest_words_sum"], sum(busiest))
        lanes = r["lanes"].values()
        self.assertEqual(sum(v["ctrl_awaits"] for v in lanes), 10)
        self.assertEqual(r["max_lane_words"], max(v["ctrl_words"] for v in lanes))
        self.assertEqual(r["epoch_enable"], [False, True, False])
        self.assertEqual(r["enable_awaits"], r["epoch_awaits"][1])
        init = self.row(prj, "init")  # the one-time setup: the overlay load and its size
        self.assertEqual((init["LOADPDI"], init["loadpdi_bytes"]),
                         (1, os.path.getsize(f"{prj}/ctrl_pkt_overlay.pdi")))
        self.assertEqual(r["loadpdi_bytes"], 0)

    def test_serial_counts(self):
        # Serial: every control transfer is its own awaited epoch.
        r = self.row(fixture("span_ser"))
        self.assertEqual(
            (r["transfers"], r["epochs"], r["ctrl_awaits"], r["crit_awaits"], r["ctrl_pushes"]),
            (21, 21, 21, 21, 21),
        )
        self.assertEqual((r["enable_epochs"], r["enable_awaits"]), (1, 1))

    def test_merge_enable_drops_the_enable_epoch(self):
        # G1 on rung 19 COLS=2 off: the enables ride the config chains -- one
        # epoch, one critical-path await and two total awaits fewer, same
        # transfers and payload, no enable awaits left.
        d = self.row(built("d1_r19_c2_off_ps1"))
        g = self.row(built("g1_r19_c2_off_ps1"))
        self.assertEqual((d["epochs"], d["crit_awaits"], d["ctrl_awaits"], d["enable_epochs"]), (3, 3, 12, 1))
        self.assertEqual((g["epochs"], g["crit_awaits"], g["ctrl_awaits"], g["enable_epochs"]), (2, 2, 10, 0))
        self.assertEqual((d["enable_awaits"], g["enable_awaits"]), (2, 0))
        self.assertEqual((g["transfers"], g["ctrl_bytes"]), (d["transfers"], d["ctrl_bytes"]))

    def test_vs_is_the_per_entry_delta(self):
        lines = self.cli(built("d1_r19_c2_off_ps1"), "--vs", built("g1_r19_c2_off_ps1"))
        hdr = lines[0].split(",")
        row = dict(zip(hdr, next(l for l in lines if l.startswith("config_1,")).split(",")))
        self.assertEqual(
            (row["ctrl_awaits"], row["crit_awaits"], row["epochs"], row["transfers"], row["bd_writes"]),
            ("2", "1", "1", "0", "0"),
        )

    def test_cli_summary_and_resets(self):
        prj = fixture("off4")
        lines = self.cli(prj)
        self.assertEqual(lines[0].split(",")[:3], ["entry", "W", "BW"])
        self.assertEqual(lines[-1], "SUMMARY elfs=1 entries=2 ctrl_entries=2 enable_entries=2")
        out = "\n".join(self.cli(prj, "--resets"))
        self.assertIn("init loadpdi=1 empty=0 devices=ctrl_pkt_overlay", out)
        self.assertIn("config_1 loadpdi=0 empty=0 devices=-", out)
        self.assertIn("RESETS init_loadpdi=1 init_empty=0 entry_loadpdi=0-0 entry_empty=0-0", out)

    def test_incumbent_rows(self):
        # T11 and the incumbents: write32 resets once, in main:init (the empty
        # image); loadpdi reloads the configuration image in its entry and has
        # no init. Neither has a control payload, so the control fields are n/a.
        _p, rows, extra = arm_counts.collect(r17c("rv2_w32_c8"))
        init, seq = rows
        self.assertEqual((init["kind"], init["LOADPDI"], init["empty"]), ("init", 1, 1))
        self.assertEqual(extra["init"]["loadpdi_devices"], ["empty_0"])
        self.assertEqual((seq["LOADPDI"], seq["cp_write_bytes"]), (0, 113552))
        self.assertNotIn("epochs", seq)
        line = next(l for l in self.cli(r17c("rv2_w32_c8")) if l.startswith("sequence,"))
        self.assertTrue(line.endswith(",n/a"))
        _p, rows, extra = arm_counts.collect(r17c("rv2_lpdi_c8"))
        self.assertEqual([r["kind"] for r in rows], ["entry"])
        self.assertEqual(extra["sequence"]["loadpdi_devices"], ["sequence_config"])

    def test_multi_elf_rows_are_labelled(self):
        # A whole-context arm is N full ELFs in one dir: every ELF is read and
        # each row is labelled <elf stem>:<entry>.
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            for stem, name in (("a", "off4"), ("b", "span")):
                prj = os.path.abspath(fixture(name))
                shutil.copy(prj[: -len(".prj")] + ".elf", f"{t}/{stem}.elf")
                os.symlink(prj, f"{t}/{stem}.prj")
            pairs, rows, _x = arm_counts.collect(t)
            self.assertEqual(len(pairs), 2)
            labels = [r["entry"] for r in rows]
            self.assertEqual(labels[:3], ["a:init", "a:config_1", "a:config_2"])
            self.assertIn("b:config_1", labels)
            self.assertEqual(arm_counts.summary(rows, pairs)["elfs"], 2)
```

- [ ] **Step 2: Run them** (`python3 -m unittest test_tools.ArmCounts`). Expected: ImportError, `No module named
  'arm_counts'`.

- [ ] **Step 3: Write `$T/arm_counts.py`.**

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Per-arm counts of a built arm, read from its emitted artifacts (paper tasks T5 and T11).

  python3 arm_counts.py <prj | elf | build dir> [--entries a,b,...] [--json FILE] [--resets] [--vs OTHER]

Input: a .prj dir; an .elf (its sibling <name>.prj, or llama's <name>_fused.mlir.d); or a build dir, all of whose
.elf files are read (rung 18's whole-context arms are N full ELFs: rows are then labelled <elf stem>:<entry>). A
.prj is any dir holding ctrl_pkt_overlay_config.json (a --reconfig-method fold) or full_elf_config.json (a plain
--get-full-elf, as the whole-context arms and llama's shipped expand build). An entry's TXN is the main device's
npu_insts_full_elf_main_<entry>.bin when the .prj holds it (the plain-full-ELF JSON can name another device's TXN),
else the file the JSON names. Rows: each ELF's main:init (when it has one), then its runtime entries in JSON order
(or --entries).

Terms. Every entry, any method, from its TXN (txn_decode):
  W BW MW SYNC PATCH LOADPDI  host op counts by kind; other = SCRATCH, UPDREG, PREEMPT
  pushes           host writes to a shim task-queue register: each starts one BD chain (a DMA task)
  bd_writes        8-word shim BD blockwrites (control and data): one per BD the host programs
  cp_write_bytes   bytes the command processor writes to the array: 4 per W and MW, 4 per BW data word
  empty            LOAD_PDIs naming an empty image (a reset of the array); --resets names every LOAD_PDI's device
  loadpdi_bytes    the summed size of the PDI files the entry's LOAD_PDIs load (the overlay load on main:init: the
                   one-time setup's size); n/a if a PDI file is not in the .prj
Every entry with a control-packet payload (a ctrlpkt fold), from the safety gate's own readers (sync_model,
sync_sat.match_syncs, sbx_model.epochs); n/a for any other entry, never a guess:
  ctrl_pushes      pushes whose BDs lie on the control argument
  ctrl_awaits      total awaits: distinct syncs the token layer's FIFO pairing matches to a control push
  crit_awaits      critical-path awaits: over epochs, the sum of the most control awaits any one lane (shim
                   column) pays in that epoch; one per epoch when every lane awaits once per epoch
  enable_awaits    control awaits of the pushes in enable epochs
  transfers        control BDs executed; one BD is one tile's TLAST-delimited packet run (rung 18 README's "BDs")
  epochs           sbx_model.epochs: groups of control transfers in flight together, each ended by a drain
  enable_epochs    epochs whose every payload write is a core enable (Core_Control bit 0 on a core tile)
  busiest_words_sum  over epochs, the sum of the most control words one lane streams in that epoch
  max_lane_words   over lanes, the most control words one lane streams in the whole entry
  ctrl_bytes       the control payload's size
--json adds per epoch the busiest words, the control awaits and whether it is an enable epoch, and per lane the
control awaits and words. TOTAL sums the runtime entries (not init); a field no entry defines stays n/a. SUMMARY
counts ELFs, entries, entries with control and entries with an enable epoch. --resets prints each entry's
LOAD_PDIs and the devices they name, with each ELF's sha256 (T11). --vs OTHER prints, per entry, this arm minus
OTHER (the lever's delta: Δpushes, Δbd_writes, Δctrl_awaits, ...); both must have the same entry labels.

A count this tool cannot derive exactly -- an unknown opcode, a schedule problem, a push whose BDs straddle epochs,
control BDs in the TXN that disagree with the transfers in ctrlpkt_to_dma.mlir -- is an error, never a guess."""

import argparse
import collections
import csv
import glob
import hashlib
import json
import os
import sys

import regmap
import sbx_model
import sync_model
import sync_sat
import txn_decode

CORE_CONTROL = 0x32000  # xaie2pgbl_params.h XAIE2PGBL_CORE_MODULE_CORE_CONTROL
CONFIGS = ("ctrl_pkt_overlay_config.json", "full_elf_config.json")
KINDS = ("W", "BW", "MW", "SYNC", "PATCH", "LOADPDI")
TXN_FIELDS = KINDS + ("other", "pushes", "bd_writes", "cp_write_bytes", "empty", "loadpdi_bytes")
CTRL_FIELDS = (
    "ctrl_pushes",
    "ctrl_awaits",
    "crit_awaits",
    "enable_awaits",
    "transfers",
    "epochs",
    "enable_epochs",
    "busiest_words_sum",
    "max_lane_words",
    "ctrl_bytes",
)
FIELDS = ("entry",) + TXN_FIELDS + CTRL_FIELDS
NA = "n/a"


def config_of(prj):
    """(json file name, the xrt-kernels[0] dict) of a .prj, or None."""
    for c in CONFIGS:
        if os.path.isfile(f"{prj}/{c}"):
            with open(f"{prj}/{c}") as f:
                return c, json.load(f)["xrt-kernels"][0]
    return None


def resolve(path):
    """[(elf or None, prj)] for a .prj dir, an .elf, or a build dir (every .elf in it)."""
    p = os.path.abspath(path.rstrip("/"))
    if config_of(p):
        elf = p[: -len(".prj")] + ".elf" if p.endswith(".prj") else ""
        return [((elf if os.path.isfile(elf) else None), p)]
    elfs = sorted(glob.glob(f"{p}/*.elf")) if os.path.isdir(p) else [p]
    if not elfs or not all(e.endswith(".elf") for e in elfs):
        raise SystemExit(f"{path}: no .elf and no .prj with a full-ELF config JSON")
    out = []
    for e in elfs:
        base = e[: -len(".elf")]
        prj = next(
            (q for q in (base + ".prj", base + "_fused.mlir.d") if config_of(q)), None
        )
        if prj is None:
            raise SystemExit(f"{e}: no .prj with a full-ELF config JSON")
        out.append((e, prj))
    return out


def is_enable(w):
    """A payload write that enables a core: Core_Control with bit 0 set, on a core tile."""
    return regmap.tile_type(w.row) == "core" and w.offset == CORE_CONTROL and bool(w.value & 1)


def txn_file(prj, inst, name):
    main = f"{prj}/npu_insts_full_elf_main_{name}.bin"
    if os.path.isfile(main):
        return main
    return f"{prj}/{os.path.basename(inst[name]['TXN_ctrl_code_file'])}"


def txn_counts(prj, cfg, inst, name):
    """Counts from one entry's TXN, any method; the devices its LOAD_PDIs name; the TXN file read."""
    path = txn_file(prj, inst, name)
    ops = txn_decode.decode_file(path)
    kinds = collections.Counter(o.kind for o in ops)
    row = {k: kinds.get(k, 0) for k in KINDS}
    row["other"] = sum(n for k, n in kinds.items() if k not in KINDS)
    row["pushes"] = row["bd_writes"] = row["cp_write_bytes"] = 0
    for o in ops:
        if o.kind not in ("W", "MW", "BW"):
            continue
        row["cp_write_bytes"] += 4 * (len(o.data) if o.kind == "BW" else 1)
        _c, r, off = txn_decode.tile_of(o.addr)
        if r != 0:
            continue
        if o.kind == "W" and off in sync_model.QUEUES:
            row["pushes"] += 1
        elif (
            o.kind == "BW"
            and len(o.data) == 8
            and sync_model.BD_BASE <= off < sync_model.BD_END
        ):
            row["bd_writes"] += 1
    pdis = {p["id"]: os.path.basename(p["PDI_file"])[: -len(".pdi")] for p in cfg["PDIs"]}
    devs = []
    for o in ops:
        if o.kind == "LOADPDI":
            if o.pdi not in pdis:
                raise SystemExit(f"{path}: LOAD_PDI id {o.pdi} is not in the PDIs list")
            devs.append(pdis[o.pdi])
    row["empty"] = sum(d.startswith("empty") for d in devs)
    sizes = [f"{prj}/{d}.pdi" for d in devs]
    if all(os.path.isfile(f) for f in sizes):
        row["loadpdi_bytes"] = sum(os.path.getsize(f) for f in sizes)
    return row, devs, os.path.basename(path)


def ctrl_counts(prj, entry, al):
    """Control counts of one sync_model Entry with a payload; and the per-epoch and per-lane detail."""
    ev = entry.events
    eps = sbx_model.epochs(prj, entry.name)
    epoch_of = {off: k for k, ep in enumerate(eps) for _a, off, _n in ep}
    pushes = [
        (i, x) for i, x in enumerate(ev) if isinstance(x, sync_model.Push) and x.control
    ]
    match, _pending, _stray = sync_sat.match_syncs(ev)
    lane_words = collections.Counter()
    lane_syncs = collections.defaultdict(set)  # shim column -> syncs
    epoch_syncs = collections.defaultdict(set)  # (epoch, shim column) -> syncs
    writes = collections.defaultdict(list)
    push_epoch = {}
    for i, x in pushes:
        lane_words[x.col] += sum(b.words for b in x.bds)
        ks = {epoch_of.get(b.off) for b in x.bds}
        if len(ks) != 1 or None in ks:
            raise SystemExit(
                f"{prj} {entry.name}: shim {x.col} push BDs at {[b.off for b in x.bds]} "
                "do not lie in one epoch of sbx_model's schedule"
            )
        k = ks.pop()
        push_epoch[i] = k
        writes[k] += x.writes
        if i in match:
            lane_syncs[x.col].add(match[i])
            epoch_syncs[(k, x.col)].add(match[i])
    transfers = sum(len(x.bds) for _i, x in pushes)
    if transfers != sum(len(ep) for ep in eps):
        raise SystemExit(
            f"{prj} {entry.name}: {transfers} control BDs in the TXN vs "
            f"{sum(len(ep) for ep in eps)} transfers in ctrlpkt_to_dma.mlir"
        )
    enable = [bool(writes[k]) and all(map(is_enable, writes[k])) for k in range(len(eps))]
    busiest, ep_awaits, crit = [], [], 0
    for k, ep in enumerate(eps):
        per = collections.Counter()
        for alloc, _off, n in ep:
            per[al[alloc][0]] += n
        busiest.append(max(per.values()))
        lanes_k = [len(s) for (kk, _c), s in epoch_syncs.items() if kk == k]
        ep_awaits.append(sum(lanes_k))
        crit += max(lanes_k, default=0)
    all_syncs = {match[i] for i, _x in pushes if i in match}
    en_syncs = {match[i] for i, _x in pushes if i in match and enable[push_epoch[i]]}
    counts = {
        "ctrl_pushes": len(pushes),
        "ctrl_awaits": len(all_syncs),
        "crit_awaits": crit,
        "enable_awaits": len(en_syncs),
        "transfers": transfers,
        "epochs": len(eps),
        "enable_epochs": sum(enable),
        "busiest_words_sum": sum(busiest),
        "max_lane_words": max(lane_words.values(), default=0),
        "ctrl_bytes": 4 * entry.payload_words,
    }
    detail = {
        "busiest_words": busiest,
        "epoch_awaits": ep_awaits,
        "epoch_enable": enable,
        "lanes": {
            c: {"ctrl_awaits": len(lane_syncs[c]), "ctrl_words": lane_words[c]}
            for c in sorted(lane_words)
        },
    }
    return counts, detail


def collect(path, entries=None):
    """(pairs, rows, extra). rows: dicts with 'entry' (the label), 'kind' (init | entry) and 'elf', in order."""
    pairs = resolve(path)
    rows, extra = [], {}
    for elf, prj in pairs:
        cname, cfg = config_of(prj)
        inst = {i["id"]: i for i in cfg["instance"]}
        order = [i["id"] for i in cfg["instance"]]
        names = list(entries) if entries else [n for n in order if n != "init"]
        bad = [n for n in names if n not in inst or n == "init"]
        if bad:
            raise SystemExit(f"{prj}: not a runtime entry of {cname}: {bad}")
        ctrl = sorted(
            {n for n in names if "ctrl_packet_file" in inst[n]}
            if cname == CONFIGS[0]
            else set()
        )
        loaded = {e.name: e for e in sync_model.load(prj, ctrl).runlist} if ctrl else {}
        al = sbx_model.allocs(prj) if ctrl else {}
        stem = os.path.basename(elf)[: -len(".elf")] if elf else os.path.basename(prj)
        for n in (["init"] if "init" in inst else []) + names:
            row, devs, txn = txn_counts(prj, cfg, inst, n)
            label = f"{stem}:{n}" if len(pairs) > 1 else n
            row.update(entry=label, kind="init" if n == "init" else "entry", elf=elf)
            extra[label] = {"loadpdi_devices": devs, "txn": txn, "prj": prj}
            if n in loaded:
                c, d = ctrl_counts(prj, loaded[n], al)
                row.update(c)
                extra[label].update(d)
            rows.append(row)
    return pairs, rows, extra


def total(rows):
    body = [r for r in rows if r["kind"] == "entry"]
    t = {"entry": "TOTAL"}
    for f in FIELDS[1:]:
        vals = [r[f] for r in body if f in r]
        t[f] = sum(vals) if vals else NA
    return t


def summary(rows, pairs):
    body = [r for r in rows if r["kind"] == "entry"]
    return {
        "elfs": len(pairs),
        "entries": len(body),
        "ctrl_entries": sum("epochs" in r for r in body),
        "enable_entries": sum(r.get("enable_epochs", 0) > 0 for r in body),
    }


def write_csv(rows):
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(FIELDS)
    for r in rows:
        w.writerow([r.get(f, NA) for f in FIELDS])


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("path")
    ap.add_argument("--entries")
    ap.add_argument("--json")
    ap.add_argument("--resets", action="store_true")
    ap.add_argument("--vs")
    a = ap.parse_args(argv)
    ents = a.entries.split(",") if a.entries else None
    pairs, rows, extra = collect(a.path, ents)
    sha = {e: hashlib.sha256(open(e, "rb").read()).hexdigest() for e, _p in pairs if e}
    tot, summ = total(rows), summary(rows, pairs)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(
                {
                    "pairs": pairs,
                    "sha256": sha,
                    "rows": [dict(r, **extra[r["entry"]]) for r in rows],
                    "total": tot,
                    "summary": summ,
                },
                f,
                indent=1,
            )
    if a.vs:
        _p2, rows2, _x2 = collect(a.vs, ents)
        other = {r["entry"]: r for r in rows2}
        if set(other) != {r["entry"] for r in rows}:
            raise SystemExit(
                f"--vs: entry labels differ: {sorted(set(other) ^ {r['entry'] for r in rows})}"
            )
        delta = []
        for r in rows:
            o = other[r["entry"]]
            d = {"entry": r["entry"]}
            for f in FIELDS[1:]:
                d[f] = r[f] - o[f] if f in r and f in o else NA
            delta.append(d)
        write_csv(delta)
        return 0
    if a.resets:
        for e, p in pairs:
            print(f"ELF {e or '-'} sha256 {sha.get(e, '-')} PRJ {p}")
        for r in rows:
            devs = extra[r["entry"]]["loadpdi_devices"]
            print(
                f"{r['entry']} loadpdi={r['LOADPDI']} empty={r['empty']} "
                f"devices={';'.join(devs) or '-'}"
            )
        init = [r for r in rows if r["kind"] == "init"]
        body = [r for r in rows if r["kind"] == "entry"]
        lp, em = [r["LOADPDI"] for r in body], [r["empty"] for r in body]
        print(
            f"RESETS init_loadpdi={sum(r['LOADPDI'] for r in init)} "
            f"init_empty={sum(r['empty'] for r in init)} "
            f"entry_loadpdi={min(lp)}-{max(lp)} entry_empty={min(em)}-{max(em)}"
        )
        return 0
    write_csv(rows + [tot])
    print(
        f"SUMMARY elfs={summ['elfs']} entries={summ['entries']} "
        f"ctrl_entries={summ['ctrl_entries']} enable_entries={summ['enable_entries']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Tests.**
  - `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools.ArmCounts`:
    9 tests OK. The plan's dry run gave 9/9, and review round 2 reproduced them.
  - The full suite: `OK` with T0 + 9.

- [ ] **Step 5: Acceptance on the recorded cases** (offline). Rung preamble, then `cd $T`.

```bash
R18=../../18-reconfig-scaling
for d in d1_r18_off_ps0 d1_r18_off_ps1 d1_r18_column_ps0 d1_r18_column_ps1 d1_r18_span_ps0 d1_r18_span_ps1 g1_r18_off_ps1 g1_r18_column_ps1 g1_r18_span_ps1; do
  python3 arm_counts.py $R18/$d --json $TMPDIR/p1a_$d.json > $TMPDIR/p1a_$d.csv; echo "$d rc=$?"
done > $TMPDIR/p1a_rc.txt; grep -vc 'rc=0' $TMPDIR/p1a_rc.txt
python3 - <<'PY'
import json, os
T = os.environ["TMPDIR"]
for d in ["d1_r18_off_ps0", "d1_r18_off_ps1", "d1_r18_column_ps0", "d1_r18_column_ps1", "d1_r18_span_ps0",
          "d1_r18_span_ps1", "g1_r18_off_ps1", "g1_r18_column_ps1", "g1_r18_span_ps1"]:
    j = json.load(open(f"{T}/p1a_{d}.json"))
    r = next(x for x in j["rows"] if x["entry"] == "config_1")
    print(d, r["epochs"], r["transfers"], r["ctrl_awaits"], r["crit_awaits"], r["enable_awaits"], r["enable_epochs"],
          r["ctrl_bytes"], r["busiest_words"] if r["epochs"] < 10 else "-", r["busiest_words_sum"], r["max_lane_words"])
PY
python3 arm_counts.py $R18/d1_r18_off_ps0 --vs $R18/d1_r18_off_ps1 --entries config_1 > $TMPDIR/p1a_vs_sched.csv; cat $TMPDIR/p1a_vs_sched.csv
L=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/llama_run
python3 arm_counts.py $L/build_elf_c0/ctrlpkt_parallel --json $TMPDIR/p1a_llama_par.json > $TMPDIR/p1a_llama_par.csv; tail -n 2 $TMPDIR/p1a_llama_par.csv
python3 -c "import json,collections; j=json.load(open('$TMPDIR/p1a_llama_par.json')); print(collections.Counter(r['entry'].split('_')[1] for r in j['rows'] if r['kind']=='entry' and r['enable_epochs']==0))"
python3 arm_counts.py $L/build_elf_c0/expand > $TMPDIR/p1a_llama_expand.csv; tail -n 2 $TMPDIR/p1a_llama_expand.csv
python3 arm_counts.py $L/build_elf_c0/expand --resets | tail -n 1
python3 arm_counts.py ../../17-whole-array-matmul/rv2_w32_c8 --resets | tail -n 1
python3 arm_counts.py ../../17-whole-array-matmul/rv2_lpdi_c8 --resets | tail -n 1
python3 arm_counts.py $R18/d1_r18_off_ps1 --resets | tail -n 1
python3 arm_counts.py ../../20-decode-union/bw > $TMPDIR/p1a_r20_bw.csv; tail -n 1 $TMPDIR/p1a_r20_bw.csv
python3 arm_counts.py ../../20-decode-union/bw --resets > $TMPDIR/p1a_r20_bw_resets.txt; tail -n 1 $TMPDIR/p1a_r20_bw_resets.txt
python3 arm_counts.py $R18/d1_r18_off_ps1 --entries config_1 | sed -n 2p
```

  Expected (`config_1`):

  | arm | epochs | transfers | ctrl_awaits | crit | enable_awaits | enable_epochs | ctrl_bytes | busiest words | busiest_sum | max_lane |
  |---|---|---|---|---|---|---|---|---|---|---|
  | d1_r18_off_ps0 | 287 | 287 | 287 | 287 | 32 | 32 | 68384 | - | 17096 | 2137 |
  | d1_r18_off_ps1 | 3 | 128 | 24 | 3 | 8 | 1 | 68384 | [1873, 12, 252] | 2137 | 2137 |
  | d1_r18_column_ps0 | 112 | 112 | 112 | 112 | 8 | 8 | 39776 | - | 9944 | 1243 |
  | d1_r18_column_ps1 | 3 | 112 | 24 | 3 | 8 | 1 | 39776 | [988, 3, 252] | 1243 | 1243 |
  | d1_r18_span_ps0 | 98 | 98 | 98 | 98 | 1 | 1 | 31432 | - | 7858 | 1243 |
  | d1_r18_span_ps1 | 4 | 98 | 18 | 4 | 1 | 1 | 31432 | [295, 693, 3, 252] | 1243 | 1243 |
  | g1_r18_off_ps1 | 2 | 128 | 16 | 2 | 0 | 0 | 68384 | [1885, 252] | 2137 | 2137 |
  | g1_r18_column_ps1 | 2 | 112 | 16 | 2 | 0 | 0 | 39776 | [991, 252] | 1243 | 1243 |
  | g1_r18_span_ps1 | 4 | 98 | 18 | 4 | 1 | 1 | 31432 | [295, 693, 3, 252] | 1243 | 1243 |

  - The dry run measured every cell. The two busiest readings coincide on every shim-parallel arm here, and differ on the serial arms.
  - `--vs` serial minus shim-parallel on `config_1`:
    - Δ`bd_writes` +159 (303 − 144), Δ`pushes` +263 (303 − 40);
    - Δ`ctrl_awaits` +263 (287 − 24), Δ`crit_awaits` +284 (287 − 3);
    - Δ`transfers` +159.

    These are the per-lever host-op deltas that reqs I-3 asks for. The sort lever (Task B) and the split lever
    (Task E) are measured the same way.
  - Llama `ctrlpkt_parallel` TOTAL per token:
    - ctrl_awaits 4668, crit_awaits 934, enable_awaits 483, epochs 934, transfers 16881;
    - ctrl_bytes 6659820, cp_write_bytes 865904;
    - `SUMMARY elfs=1 entries=322 ctrl_entries=322 enable_entries=290`. The 32 without an enable epoch are
      `Counter({'StridedCopy': 16, 'Repeat': 16})`.
    - This resolves D:248: 290 configurations have an enable epoch, and they pay 483 enable awaits (one per
      enabling column), not 290.
  - Llama shipped `expand`:
    - `sequence` row: LOADPDI 322, empty 322, cp_write_bytes 3315128, control fields `n/a`;
    - `RESETS init_loadpdi=0 init_empty=0 entry_loadpdi=322-322 entry_empty=322-322`: one empty-image reset per
      reconfiguration.
  - Resets:
    - write32: `RESETS init_loadpdi=1 init_empty=1 entry_loadpdi=0-0 entry_empty=0-0`;
    - loadpdi: `RESETS init_loadpdi=0 init_empty=0 entry_loadpdi=1-1 entry_empty=0-0`;
    - ctrlpkt rung 18: `RESETS init_loadpdi=1 init_empty=0 entry_loadpdi=0-0 entry_empty=0-0`.
  - Rung 20 `bw/` (an existing N-ELF plain-full-ELF set: 12 standalone expand ELFs; review round 2 m7):
    `SUMMARY elfs=12 entries=12 ctrl_entries=0 enable_entries=0`, rows `<stem>:<entry>`, control fields `n/a`, and
    `RESETS init_loadpdi=0 init_empty=0 entry_loadpdi=2-2 entry_empty=2-2`. Every standalone expand ELF carries
    two empty-image resets per entry, which answers T11's "a second at the end" (TK:108) for rung 20.
  - One-time setup's size (m9): the `init` row of `d1_r18_off_ps1` has `LOADPDI` 1 and `loadpdi_bytes` 4144 (the
    overlay PDI). The llama shipped `sequence` row loads 118,496 B of empty images per token.
  - Any other value is a finding, explained before the commit.

- [ ] **Step 6: The rung 18 whole-context incumbents (reqs I-1, T11 "blockwrites").**

```bash
cd ../../18-reconfig-scaling
make BUILDDIR=wc_r18_bw COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=warm EXPAND=1 all > $TMPDIR/wc_bw_build.log 2>&1; echo "bw rc=$?"
make BUILDDIR=wc_r18_warm COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=warm all > $TMPDIR/wc_warm_build.log 2>&1; echo "warm rc=$?"
cd ../19-ctrl-multicast-bench/tools
for d in wc_r18_bw wc_r18_warm; do python3 arm_counts.py ../../18-reconfig-scaling/$d > $TMPDIR/p1a_$d.csv; tail -n 1 $TMPDIR/p1a_$d.csv; python3 arm_counts.py ../../18-reconfig-scaling/$d --resets > $TMPDIR/p1a_${d}_resets.txt; tail -n 1 $TMPDIR/p1a_${d}_resets.txt; done
grep -c ',n/a' $TMPDIR/p1a_wc_r18_bw.csv
L=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/llama_run
grep -q -- '--ctrlpkt-merge-enable' $L/build_elf/ctrlpkt_parallel/fused_op.elf.aiecc_options 2>/dev/null && \
  { python3 arm_counts.py $L/build_elf/ctrlpkt_parallel > $TMPDIR/p1a_llama_g1.csv; tail -n 2 $TMPDIR/p1a_llama_g1.csv; } || echo "no llama G1 build"
```

  Expected:
  - Both builds `rc=0`: eight `full_c<i>_warm_n16[_bw].elf`, each with its `.prj` and a `full_elf_config.json`.
  - `SUMMARY elfs=8 ...`, with rows labelled `full_c<i>_...:<entry>`.
  - `blockwrites`: every entry has at least 1 `empty`; 2 is expected, as rung 20 `bw/` shows (Step 5). The count is
    recorded as T11's blockwrites line.
  - `warm`: every entry has one LOAD_PDI, naming its own design's device, and `empty` 0.
  - Every control field is `n/a`.
  - The llama G1 line runs only if G1 Task 7 built it. Its totals are recorded against the G1 census.
  - A `.prj` without a config JSON (the build dumps none) is a finding. The tool then refuses it; it does not guess.

- [ ] **Step 7: README.** Append to `$R/19-ctrl-multicast-bench/README.md`:

```markdown
## Per-arm counts (`arm_counts.py`, paper T5 and T11)

`tools/arm_counts.py <prj|elf|build dir>` prints one row per entry (and `main:init`) of any built arm -- a
`--reconfig-method` fold, a whole-context set of N full ELFs, or llama's shipped expand build -- with the TXN op
counts by kind, pushes, shim BD writes, CP write bytes and empty-image LOAD_PDIs, and, for control-packet entries,
control pushes, total awaits (token-paired by `sync_sat.match_syncs`), critical-path awaits (per epoch the busiest
lane's awaits, summed), enable awaits, transfers, epochs (`sbx_model.epochs`), enable epochs, the busiest lane's
words summed over epochs and the busiest lane's total, and the control bytes; a field an arm does not define is
`n/a`. `--resets` lists each entry's LOAD_PDIs and the devices they name with the ELF's sha256; `--vs OTHER` prints
the per-entry delta of two arms (a lever's Δpushes, Δbd_writes, Δawaits). The tool's docstring defines every term.
It reproduces rung 18's README counts (287 serial transfers; 3 / 128 and [1873, 12, 252] shim-parallel), reads G1
builds (`g1_r18_off_ps1`: 16 total / 2 critical-path awaits against 24 / 3, no enable epoch), and counts a llama
token at 290 configurations with an enable epoch of 322 (483 enable awaits; the other 32 are StridedCopy and Repeat)
and the shipped expand build at 322 empty-image resets and 3,315,128 CP write bytes.
```

- [ ] **Step 8: Ledger** `## Task A`: the table, the `--vs` line, the llama and incumbent lines, and the T11 reset
  table. The T11 table has one row per arm with its dispatch model (reqs m-6):
  - union ELF: `main:init` once, one dispatch per reconfiguration;
  - wholectx: one context per configuration;
  - llama shipped: one fused dispatch per token.

  Then `pre-commit run --hook-stage pre-push --files $T/arm_counts.py $T/test_tools.py
  $R/19-ctrl-multicast-bench/README.md`.
- [ ] **Step 9: Commit** `reconfig: arm_counts -- per-entry counts of any built arm (T5) and its resets (T11)`.

**Risks.**
- `sync_model.load` refuses some control inputs (for example a runtime-set BD word). Then `arm_counts` exits with the
  refusal: the counts come from the gate's own reading, or not at all.
- Llama `ctrlpkt_parallel` takes about 75 s (measured).
- A plain full-ELF JSON can name another device's TXN. The tool prefers `npu_insts_full_elf_main_<entry>.bin` and
  records which file it read (`extra[...]["txn"]`).

---

### Task B: `--ctrlpkt-sort-tiles=auto|on` (T3 = spec K1)

**Files:**
- Modify: `tools/aiecc/CommandLineOptions.h` (after `parallelShims` `:436-446`; the M0 comment `:461-466`)
- Modify: `tools/aiecc/IRTransforms.h` (`getExpandLoadPdiPipeline` `:1164-1224`, the gate `:1210`)
- Modify: `tools/aiecc/aiecc.cpp` (after `mergeEnableFlag` `:1412-1413`; the expand lambda `:1427-1436`)
- Modify: `$R/common/common.mk` (after the M0 block `:97-106`)
- Modify: `$R/18-reconfig-scaling/Makefile` (`elf_tag` `:146`)
- Test: `test/aiecc/ctrlpkt_sort_tiles_flag.mlir` (new)
- Modify: `$R/18-reconfig-scaling/README.md`; `$R/docs/ctrl-delivery-cleanup-spec.md`

**Interfaces:**
- Produces:
  - aiecc `--ctrlpkt-sort-tiles=auto|on` (default `auto`; effective only with `--reconfig-method=ctrlpkt`);
  - `make SORT=on`;
  - rung 18 tag `_sort`, on ctrlpkt serial `off` only.
- Consumes: `aie-sort-control-packets-by-tile`, unchanged: a stable sort that partitions at the first core enable
  (`AIESortControlPacketsByTile.cpp:31-68`).
  - Batching contiguous same-tile packets into one DMA is upstream #2604 (`becbe4033`, an ancestor of HEAD).
  - The sort makes a tile's packets contiguous, so that batching yields one transfer per tile per phase.

- [ ] **Step 1: Write the failing lit test** `test/aiecc/ctrlpkt_sort_tiles_flag.mlir`:

```mlir
//===- ctrlpkt_sort_tiles_flag.mlir ----------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// K1 (cleanup spec; FK1). --ctrlpkt-sort-tiles=auto is today's rule -- the
// tile sort runs under shim-parallel delivery or multicast only -- so a serial
// `off` build with `auto` is identical to one without the flag. `on` sorts under
// serial delivery too: its control payload is the sorted stream a shim-parallel
// build ships, while the unsorted serial payload differs from it, and it stays
// serial (no BD-chain push). (REQUIRES: peano -- the fixture compiles its cores,
// as every aiecc test of this suite that builds a full ELF.)

// RUN: rm -rf %t && mkdir -p %t
// RUN: aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-parallel-shims=false --dump-intermediates --full-elf-name=%t/unset.elf --tmpdir=%t/unset.prj --output-dir=%t/unset_out %S/Inputs/reconfig_twodevice_a.mlir %S/Inputs/reconfig_twodevice_b.mlir
// RUN: aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-parallel-shims=false --ctrlpkt-sort-tiles=auto --dump-intermediates --full-elf-name=%t/auto.elf --tmpdir=%t/auto.prj --output-dir=%t/auto_out %S/Inputs/reconfig_twodevice_a.mlir %S/Inputs/reconfig_twodevice_b.mlir
// RUN: aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-parallel-shims=false --ctrlpkt-sort-tiles=on --dump-intermediates --full-elf-name=%t/on.elf --tmpdir=%t/on.prj --output-dir=%t/on_out %S/Inputs/reconfig_twodevice_a.mlir %S/Inputs/reconfig_twodevice_b.mlir
// RUN: aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --dump-intermediates --full-elf-name=%t/par.elf --tmpdir=%t/par.prj --output-dir=%t/par_out %S/Inputs/reconfig_twodevice_a.mlir %S/Inputs/reconfig_twodevice_b.mlir

// FK1: `auto` changes neither the instructions nor the payload.
// RUN: cmp %t/unset.prj/npu_insts_full_elf_main_configs_1.bin %t/auto.prj/npu_insts_full_elf_main_configs_1.bin
// RUN: cmp %t/unset.prj/npu_insts_full_elf_main_configs_2.bin %t/auto.prj/npu_insts_full_elf_main_configs_2.bin
// RUN: cmp %t/unset.prj/full_elf_main_configs_1.ctrlpkt.bin %t/auto.prj/full_elf_main_configs_1.ctrlpkt.bin
// RUN: cmp %t/unset.prj/full_elf_main_configs_2.ctrlpkt.bin %t/auto.prj/full_elf_main_configs_2.ctrlpkt.bin

// `on`: the serial payload is the sorted stream the shim-parallel build ships ...
// RUN: cmp %t/on.prj/full_elf_main_configs_1.ctrlpkt.bin %t/par.prj/full_elf_main_configs_1.ctrlpkt.bin
// RUN: cmp %t/on.prj/full_elf_main_configs_2.ctrlpkt.bin %t/par.prj/full_elf_main_configs_2.ctrlpkt.bin
// ... and not the unsorted one (the fixture's stream is not already sorted).
// RUN: not cmp -s %t/unset.prj/full_elf_main_configs_1.ctrlpkt.bin %t/on.prj/full_elf_main_configs_1.ctrlpkt.bin

// `on` stays serial.
// RUN: FileCheck %s --check-prefix=SERIAL --input-file=%t/on.prj/ctrlpkt_to_dma.mlir
// SERIAL-NOT: aiex.dma_start_bd_chain_for
// SERIAL: aiex.npu.dma_memcpy_nd
// SERIAL-NOT: aiex.dma_start_bd_chain_for
```

- [ ] **Step 2: Run it** after `ninja -C build`: `lit -v build/test/aiecc/ctrlpkt_sort_tiles_flag.mlir`.
  Expected: FAIL at the third RUN (`--ctrlpkt-sort-tiles`: unknown command line argument).

- [ ] **Step 3: The option and the M0 comment** in `CommandLineOptions.h`. After `parallelShims`'s
  `cl::init(true));` (`:446`):

```cpp

// K1 (cleanup spec): the tile sort (aie-sort-control-packets-by-tile). `auto`
// (the default) runs it under shim-parallel delivery or multicast, as before
// this option; `on` runs it under serial delivery too, so a serial arm is
// measured at matched sort (serial `off` is otherwise the one unsorted arm).
// The sort makes each tile's packets contiguous; batching a contiguous
// same-tile run into one DMA is upstream #2604 (becbe4033), so a sorted serial
// stream ships one transfer per tile per phase. A no-op without
// --reconfig-method=ctrlpkt.
enum class CtrlpktSortTiles { Auto, On };
inline cl::opt<CtrlpktSortTiles> ctrlpktSortTiles(
    "ctrlpkt-sort-tiles",
    cl::desc("Control-packet tile sort (ctrlpkt method only)"),
    cl::values(clEnumValN(CtrlpktSortTiles::Auto, "auto",
                          "Sort under shim-parallel delivery or multicast "
                          "(default)"),
               clEnumValN(CtrlpktSortTiles::On, "on",
                          "Sort under every schedule, serial included")),
    cl::init(CtrlpktSortTiles::Auto));
```

  Replace the M0 comment's last lines (`:463-466`, from "extra times. Both add host operations ..."):

```cpp
// extra times. enable-waves adds drains (one epoch per extra wave) at an
// unchanged operation count; ctrl-id-repeats adds host operations at an
// unchanged epoch count; both leave the payload unchanged -- see
// aie-ctrl-packet-to-dma's `enable-waves` and aie-dma-to-npu's
// `ctrl-id-repeats`.
```

- [ ] **Step 4: The gate.** In `IRTransforms.h`:
  - give `getExpandLoadPdiPipeline` a last parameter `bool sortTiles = false`;
  - change `:1210` to `if (ctrlPkt && (parallelShims || multicast || sortTiles)) {` (the dedup stays under
    `if (multicast)`);
  - append to its comment (after `:1187`):

```cpp
//
// `sortTiles` (K1, --ctrlpkt-sort-tiles=on) runs the tile sort under serial
// delivery too, so a serial arm is compared at matched sort; false (auto)
// leaves the gate as it was, so the default pipeline is unchanged.
```

  In `aiecc.cpp`, after `mergeEnableFlag` (`:1413`):

```cpp
  // K1: --ctrlpkt-sort-tiles=on widens the tile-sort gate to serial delivery
  // (getExpandLoadPdiPipeline); auto leaves it as it was.
  bool sortTilesFlag = ctrlpktSortTiles == CtrlpktSortTiles::On &&
                       method == ReconfigMethod::Ctrlpkt;
```

  The expand lambda (`:1427-1436`) becomes:

```cpp
                        [ctrlPkt, resetFree, selfClear, withReset,
                         parallelShimsFlag, sortTilesFlag,
                         ctrlMcast = ctrlpktMulticastName(ctrlpktMulticast)](
                            mlir::MLIRContext *ctx, mlir::ModuleOp) {
                          return getExpandLoadPdiPipeline(
                              ctx, ctrlPkt, resetFree, selfClear, withReset,
                              parallelShimsFlag, ctrlMcast, sortTilesFlag);
                        }}))
```

  `grep -rn getExpandLoadPdiPipeline tools lib python` shows no other caller (verified at HEAD: only
  `aiecc.cpp:1433`).

- [ ] **Step 5: Rung knobs.** In `common.mk`, after the M0 block (`:106`):

```make

# K1 (cleanup spec): SORT=on sorts the control packets by tile under serial
# delivery too (aiecc --ctrlpkt-sort-tiles=on), so a serial arm is compared at
# matched sort. auto (default) adds no flag. Rung 18 tags its serial off arm
# _sort; rungs 17, 19 and 20 track it in their flag stamps.
SORT ?= auto
ifeq ($(filter auto on,$(SORT)),)
$(error SORT must be auto or on (got '$(SORT)'))
endif
ifeq ($(SORT),on)
aiecc_flags += --ctrlpkt-sort-tiles=on
endif
```

  In the rung 18 Makefile, before `elf_tag` (`:146`):

```make
# SORT=on (common.mk) changes only the ctrlpkt serial off arm (every other
# ctrlpkt arm already sorts), so only that arm is tagged _sort.
sort_tag := $(if $(and $(filter ctrlpkt,$(METHOD)),$(filter 0,$(PARALLEL)),$(filter off,$(CTRL_MCAST)),$(filter on,$(SORT))),_sort)
```

  and `elf_tag := $(tag)$(par_tag)$(bw_tag)$(mcast_tag)$(sort_tag)`.

- [ ] **Step 6: Install, the lit test, the suite.**

```bash
ninja -C build install > $TMPDIR/p1_ninja_b.log 2>&1; echo rc=$?
lit -v build/test/aiecc/ctrlpkt_sort_tiles_flag.mlir > $TMPDIR/p1b_lit_k1.log 2>&1; tail -n 3 $TMPDIR/p1b_lit_k1.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion > $TMPDIR/p1_lit_b.log 2>&1; tail -n 6 $TMPDIR/p1_lit_b.log
```

  - Expected: PASS; L0 + 1, 0 FAIL. The exec reviewer reproduced every RUN with a scratch aiecc: 29 sorted vs 34
    unsorted serial memcpys.
- [ ] **Step 7: Review before builds.** A fresh reviewer reads `git diff -- tools programming_examples test` against
  this task and spec K1. The reviewer asks: can `auto` reach a different pipeline for any method/flag combination?
  Can `on` enable the dedup? A finding gets a red-then-green lit case.
- [ ] **Step 8: Builds** (rung preamble).

```bash
grep -v '^#' $TMPDIR/p1_arms.txt | xargs -P4 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=p1b_$1 "${@:2}" all > $TMPDIR/p1b_build_$1.log 2>&1; echo "p1b $1 rc=$?"' > $TMPDIR/p1b_build_rc.txt
F18="COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt"
for a in "off_ps1 CTRL_MCAST=off PARALLEL=1" "column_ps0 CTRL_MCAST=column PARALLEL=0" "column_ps1 CTRL_MCAST=column PARALLEL=1" "span_ps0 CTRL_MCAST=span PARALLEL=0" "span_ps1 CTRL_MCAST=span PARALLEL=1"; do
  set -- $a; n=$1; shift
  (cd 18-reconfig-scaling && make BUILDDIR=k1_r18_${n}_on $F18 "$@" SORT=on all > $TMPDIR/k1_build_$n.log 2>&1; echo "k1 $n rc=$?")
done > $TMPDIR/k1_build_rc.txt
(cd 18-reconfig-scaling && make BUILDDIR=k1_r18_off_ps0_sort $F18 CTRL_MCAST=off PARALLEL=0 SORT=on all > $TMPDIR/k1_build_off_ps0.log 2>&1; echo "k1 off_ps0 rc=$?") >> $TMPDIR/k1_build_rc.txt
(cd 19-ctrl-multicast-bench && make BUILDDIR=k1_r19_c2_off_ps0_n1 COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=0 SORT=on all > $TMPDIR/k1_build_r19.log 2>&1; echo "k1 r19 rc=$?") >> $TMPDIR/k1_build_rc.txt
cat $TMPDIR/p1b_build_rc.txt $TMPDIR/k1_build_rc.txt | grep -c 'rc=0'; cat $TMPDIR/p1b_build_rc.txt $TMPDIR/k1_build_rc.txt | grep -v 'rc=0'
ls 18-reconfig-scaling/k1_r18_off_ps0_sort/*.elf
```

  Expected: 83 `rc=0`; `overlay_8_ctrlpkt_n16_par_sort.elf`.

- [ ] **Step 9: FK1 and FK1b.**

```bash
bash $TMPDIR/p1_ident.sh p1b > $TMPDIR/p1b_identity.txt; tail -n 1 $TMPDIR/p1b_identity.txt; grep -v ' identical$' $TMPDIR/p1b_identity.txt
for n in off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do echo "$n $(python3 $T/artifact_diff.py 18-reconfig-scaling/d1_r18_$n 18-reconfig-scaling/k1_r18_${n}_on | head -n 1)"; done > $TMPDIR/k1_fk1b.txt; cat $TMPDIR/k1_fk1b.txt
```

  Expected: `SUMMARY identical=76 other=0` (FK1), and five `identical` (FK1b). Any difference is a defect in the gate.

- [ ] **Step 10: The sorted serial arm, offline, and every dispatched dir gated.**

```bash
python3 $T/arm_counts.py 18-reconfig-scaling/k1_r18_off_ps0_sort --json $TMPDIR/k1_r18_counts.json > $TMPDIR/k1_r18_counts.csv
python3 -c "import json; j=json.load(open('$TMPDIR/k1_r18_counts.json')); print([(r['entry'], r['transfers'], r['epochs'], r['ctrl_awaits'], r['crit_awaits'], r['enable_epochs'], r['ctrl_bytes']) for r in j['rows'] if r['kind']=='entry'][:2])"
python3 $T/arm_counts.py 18-reconfig-scaling/k1_r18_off_ps0_sort --vs 18-reconfig-scaling/d1_r18_off_ps0 --entries config_1 > $TMPDIR/k1_vs.csv; cat $TMPDIR/k1_vs.csv
for e in 1 2 3 4 5 6 7 8; do cmp 18-reconfig-scaling/k1_r18_off_ps0_sort/*.prj/full_elf_main_config_$e.ctrlpkt.bin 18-reconfig-scaling/d1_r18_off_ps1/*.prj/full_elf_main_config_$e.ctrlpkt.bin && echo "config_$e payload = shim-parallel payload"; done
python3 $T/arm_counts.py 19-ctrl-multicast-bench/k1_r19_c2_off_ps0_n1 | tail -n 3
for d in "18 k1_r18_off_ps0_sort" "18 p1b_r18_off_ps0" "19 k1_r19_c2_off_ps0_n1"; do bash $TMPDIR/p1_gate.sh $d; done > $TMPDIR/k1_gates.txt; cat $TMPDIR/k1_gates.txt
```

  Expected:
  - Rung 18 `config_1`/`config_2`: transfers 128, epochs 128, ctrl_awaits 128, crit_awaits 128, enable_epochs 32,
    bytes 68384. This is D:229's 287 → 128, now a same-arm pair.
  - `--vs` sorted minus unsorted: Δtransfers −159, Δbd_writes −159, Δpushes −159, Δctrl_awaits −159. The sort
    lever moves BD writes one for one with awaits; the split lever (E) does not (reqs I-3).
  - Eight "payload = shim-parallel payload" lines (bytes identical, only reordered: the correction for D:229's
    "nearly identical", reqs m-3). The exec reviewer measured 8/8. A missing line is decoded and explained before
    the device.
  - Rung 19 `config_1` transfers equal those of `d1_r19_c2_off_ps1` (23).
  - Every gate line `rc=0`, including the health control `p1b_r18_off_ps0` (exec I4).
- [ ] **Step 11: Device** (detached, Global Constraints).

```bash
cat > $TMPDIR/k1_dev.sh <<'SH'
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
bash $T/c_batch.sh pre k1a || exit 1
bash $T/c_run1.sh 19 k1_r19_c2_off_ps0_n1 "COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=0 SORT=on" "WARMUP=0 ITERS=1 TIMEOUT=10000" k1a; rc=$?; echo "first exit=$rc"
bash $T/c_batch.sh post k1a || exit 1
[ $rc = 0 ] || exit 1
cat > $T/k1_devrun.txt <<'EOF'
18 p1b_r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 |
18 k1_r18_off_ps0_sort COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 SORT=on |
EOF
bash $T/g1_devbatch.sh $T/k1_devrun.txt k1b
SH
```

  - Start with `run_in_background: true`: `bash $TMPDIR/k1_dev.sh > $TMPDIR/k1_dev.out 2>&1`.
  - Expected in `k1_dev.out`: `first exit=0`, two `PASS` lines, `post=0`.
  - `p1b_r18_off_ps0` is identical to `d1_` and unsorted: the health control on the same design.
  - The rung 18 host has no single-entry mode, so `k1_r18_off_ps0_sort`'s first run is its batch line. That is a
    stated deviation: the change's first run is the rung 19 one-entry run above.
- [ ] **Step 12: Records.**
  - Rung 18 README section "Tile sort under serial delivery (K1, 2026-09-2x)". It records:
    - the knob and the tag, FK1 76/76, FK1b 5/5;
    - 287 → 128 transfers and awaits on `config_1`, and the `--vs` deltas;
    - payload equality with the shim-parallel build, the gates, the device PASS;
    - that it closes the confound of "Correction (2026-09-25)";
    - the matched-sort 2×2 map for D:175 (reqs m-4): serial off = `SORT=on PARALLEL=0 CTRL_MCAST=off`, serial column
      = `PARALLEL=0 CTRL_MCAST=column` (the multicast arms already sort), shim-parallel off/column = `PARALLEL=1`.
  - Spec: a dated "K1 as built" note under Revision 5 item 6, with the #2604 relation.
  - Ledger `## Task B`.
- [ ] **Step 13: Commit** `reconfig: --ctrlpkt-sort-tiles=auto|on -- the tile sort for serial delivery (K1)`, after
  `pre-commit`.

**Risks.** The aiecc lit test compiles four small full ELFs (about 1 min). A mistyped `SORT` is a make error, as
rung 18's `CTRL_MCAST` guard is.

---

### Task C: rung 18 hygiene: the serial tag and the campaign driver

**Files:**
- Modify: `$R/18-reconfig-scaling/Makefile`: comments `:135-140`, `par_tag` `:140`, `elf_tag` `:146`.
- Modify: `$R/18-reconfig-scaling/run_campaign.sh`:
  - preconditions `:19-24`;
  - `JOBS` comment `:28-31`;
  - `OUT` `:39-40`;
  - the health gate `:46-51`;
  - the sweep `:83-86`.
- Modify: `$R/common/common.mk`: `aiecc_flags` `:88`, `fullsweep` `:204-209`.
- Modify: `$T/artifact_diff.py`: header `:5-12`, `main` `:58-79`.
- Modify: `$T/test_tools.py` (class `ArtifactDiff` after `ArmCounts`); `$R/18-reconfig-scaling/README.md` (`:425-427`).

**Interfaces:**
- Produces:
  - rung 18 ELF names `..._ser[...]` on ctrlpkt `PARALLEL=0` (was `_par`); the host `--tag` follows (`$(elf_tag)`);
  - `artifact_diff.py --map OLD=NEW`;
  - `AIECC_JOBS=N` (common.mk: aiecc `-j N`, default none);
  - `run_campaign.sh`: `OUT` defaults to `$TMPDIR/r18_campaign`, it pipes no device command, and it keeps
    common.mk's aiecc flags.
- Measured: only file names change for the 6 rung 18 arms. The common.mk edits leave every default `aiecc_flags`
  text unchanged, so no other rung's artifact can change; Task E's 76-arm identity re-measures that.

- [ ] **Step 1: The host command before the edit** (for Step 7):

```bash
cd 18-reconfig-scaling
for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do
  f=$(grep " r18_$n " $TMPDIR/p1_arms.txt | cut -d' ' -f3-)
  make -n BUILDDIR=p1b_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' > $TMPDIR/p1c_cmd_before_$n.txt; done; cd ..
wc -l $TMPDIR/p1c_cmd_before_*.txt | tail -n 1
```

  Expected: 6 lines in total (the `p1b_` dirs are up to date, so `make -n` prints only the run line).

- [ ] **Step 2: The failing tests.** In `test_tools.py`, after `ArmCounts`:

```python
class ArtifactDiff(unittest.TestCase):
    """artifact_diff.py --map compares a renamed artifact by content (plan p1 Task C)."""

    def arm(self, root, tag, change=False):
        prj = fixture("off4")
        d = os.path.join(root, tag.strip("_"))
        os.makedirs(f"{d}/x{tag}.prj")
        shutil.copy(prj[: -len(".prj")] + ".elf", f"{d}/x{tag}.elf")
        b = f"{prj}/npu_insts_full_elf_main_config_1.bin"
        with open(b, "rb") as f:
            data = f.read()
        if change:
            data = data[:-1] + bytes([data[-1] ^ 1])
        with open(f"{d}/x{tag}.prj/{os.path.basename(b)}", "wb") as f:
            f.write(data)
        return d

    def diff(self, *args):
        r = subprocess.run(
            ["python3", f"{HERE}/artifact_diff.py", *args], capture_output=True, text=True
        )
        return r.returncode, r.stdout.strip()

    def test_map_compares_a_renamed_artifact_by_content(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            a, b = self.arm(t, "_par"), self.arm(t, "_ser")
            rc, out = self.diff(a, b)
            self.assertEqual(rc, 1)
            self.assertIn("elf only in old: x_par.elf", out)
            self.assertEqual(self.diff("--map", "_par=_ser", a, b), (0, "identical"))

    def test_map_still_reports_a_content_change(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            a, b = self.arm(t, "_par"), self.arm(t, "_ser", change=True)
            rc, out = self.diff("--map", "_par=_ser", a, b)
            self.assertEqual(rc, 1)
            self.assertRegex(out, r"^bin ")
```

  Run them. Expected: the first is red on the old `main`, which reads `--map` as the old dir (the exec reviewer
  confirmed this).

- [ ] **Step 3: `--map`.**
  - Add `import argparse`.
  - Add to the header comment `#   python3 artifact_diff.py [--map OLD=NEW ...] <old build dir> <new build dir>`
    and: "`--map` compares an old-side ELF (and its .prj) whose name contains OLD with the new-side ELF named with
    NEW in its place: an artifact rename is measured by content."
  - Replace `main` (`:58-79`) with:

```python
def renamed(name, maps):
    """`name` with each OLD=NEW of --map substituted, in order."""
    for m in maps:
        old, new = m.split("=", 1)
        name = name.replace(old, new)
    return name


def main(argv=None):
    ap = argparse.ArgumentParser(description="build identity of two build dirs of one arm")
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--map", action="append", default=[], metavar="OLD=NEW")
    a = ap.parse_args(argv)
    bad = [m for m in a.map if "=" not in m]
    if bad:
        ap.error(f"--map needs OLD=NEW: {bad}")
    old, new, diffs, ren = a.old, a.new, [], {}
    for e in sorted(names(old, "*.elf")):
        r = renamed(e, a.map)
        if r in ren:
            diffs.append(f"--map sends {ren[r]} and {e} to {r}")
        ren[r] = e
    eo, en = set(ren), names(new, "*.elf")
    diffs += [f"elf only in old: {ren[e]}" for e in sorted(eo - en)]
    diffs += [f"elf only in new: {e}" for e in sorted(en - eo)]
    if not en:
        diffs.append("no .elf in new dir")
    for e in sorted(eo & en):
        oe = ren[e]
        diffs += elf_diffs(read(os.path.join(old, oe)), read(os.path.join(new, e)))
        po, pn = os.path.join(old, oe[:-4] + ".prj"), os.path.join(new, e[:-4] + ".prj")
        bo, bn = names(po, "*.bin"), names(pn, "*.bin")
        if not bn:
            diffs.append(f"no .bin in {pn}")
        diffs += [f"bin only in old: {b}" for b in sorted(bo - bn)]
        diffs += [f"bin only in new: {b}" for b in sorted(bn - bo)]
        for b in sorted(bo & bn):
            if read(os.path.join(po, b)) != read(os.path.join(pn, b)):
                diffs.append(f"bin {b}")
    print("\n".join(diffs) if diffs else "identical")
    sys.exit(1 if diffs else 0)
```

  Without `--map` the pairing, the messages and the exit code are unchanged. The tests pass; the suite is `OK`.

- [ ] **Step 4: The tag.** Replace rung 18 Makefile `:135-140` with:

```make
# ELF/artifact name carries method (arm_tag) + the serial schedule, so serial vs
# shim-parallel ctrlpkt build side by side: ctrlpkt PARALLEL=0 (serial) tags
# _ser, as rung 17 does; shim-parallel carries no schedule tag. (Until
# 2026-09-2x the serial arm was tagged _par, a copy of rung 15's PARALLEL=1 tag
# with the condition inverted.) Geometry is NOT in the name (see clean note
# above). Built from arm_tag (NOT tag): rung 15 never independently sweeps
# NELEM/PAD, so tag's _n<NELEM>/_pad suffixes would just be clutter there.
ser_tag  := $(if $(filter 0,$(PARALLEL)),$(if $(filter ctrlpkt,$(METHOD)),_ser))
```

  and `elf_tag := $(tag)$(ser_tag)$(bw_tag)$(mcast_tag)$(sort_tag)`.

- [ ] **Step 5: The campaign driver** (exec M2). In `common.mk`:
  - `:88` becomes `aiecc_flags := --no-progress$(if $(AIECC_JOBS), -j $(AIECC_JOBS))`. Unset, the text is
    `--no-progress` as before, so every flag stamp is unchanged.
  - Precede it with the comment `# AIECC_JOBS=N adds aiecc -j N (bounds build RSS; run_campaign.sh sets it).`
  - `fullsweep`'s loop body (`:206-208`) becomes this; the device command's output goes to a file, never into a
    pipe:

```make
	@mkdir -p $(BUILDDIR); for v in $(VALUES); do \
	  $(MAKE) --no-print-directory $(VAR)=$$v run > $(BUILDDIR)/fullsweep_run_$(VAR)_$$v.log 2>&1; \
	  grep METRICS $(BUILDDIR)/fullsweep_run_$(VAR)_$$v.log | sed "s/^/$(VAR)=$$v /" ; \
	  $(MAKE) --no-print-directory $(VAR)=$$v sizes 2>/dev/null | grep SIZES | sed "s/^/$(VAR)=$$v /" ; \
	done
```

  In `run_campaign.sh`:
  - `:22` becomes `#   - \`source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh\` (sets TMPDIR), then cd here.`
  - The `JOBS` comment `:28-31` becomes:
    `# JOBS bounds aiecc's -j parallel-compile threads => bounds peak build RSS. Passed as AIECC_JOBS (common.mk adds -j to aiecc_flags), so common.mk's own flags (MERGE_ENABLE, SORT, PROBE_*) are kept.`
  - Delete `:39` (`OUT=...`) and insert this after the argument loop (`:40`):

```bash
OUT=${OUT:-${TMPDIR:?set TMPDIR (source tmp/env.sh) or pass OUT=<dir>}/r18_campaign}
```

  The health gate (`:46-50`) becomes:

```bash
# ---- health gate (the device command is never piped: redirect, then read the file) ----
xrt-smi validate --run gemm > "$OUT/health_validate.log" 2>&1
if ! grep -q "PASSED" "$OUT/health_validate.log"; then
  echo "!! device health gate FAILED (xrt-smi validate --run gemm; $OUT/health_validate.log) -- STOP, do not run." >&2
  exit 1
fi
```

  The sweep (`:83-86`) becomes:

```bash
    make $ma $GEOM AIECC_JOBS="$JOBS" VAR="$VAR" VALUES="$VALUES" fullsweep > "$f.log" 2>&1
    { echo "# arm=$arm axis=$VAR shim=$shim geom=$GEOM $ma -j$JOBS $(date +%F_%T)"; grep -E "METRICS|SIZES" "$f.log"; } > "$f"
    cat "$f"
```

  Test it offline with a stub `xrt-smi` (no device):

```bash
for s in pass fail; do mkdir -p $TMPDIR/p1c_stub_$s; done
printf '#!/bin/bash\necho "Validation completed: PASSED"\n' > $TMPDIR/p1c_stub_pass/xrt-smi
printf '#!/bin/bash\necho "Validation completed: FAILED"\n' > $TMPDIR/p1c_stub_fail/xrt-smi
chmod +x $TMPDIR/p1c_stub_*/xrt-smi
cd 18-reconfig-scaling; bash -n run_campaign.sh; echo "syntax rc=$?"
PATH=$TMPDIR/p1c_stub_pass:$PATH bash run_campaign.sh OUT=$TMPDIR/p1c_rc_pass ARMS=bogus > $TMPDIR/p1c_rc_pass.log 2>&1; echo "pass rc=$? $(grep -c "unknown arm 'bogus'" $TMPDIR/p1c_rc_pass.log)"
PATH=$TMPDIR/p1c_stub_fail:$PATH bash run_campaign.sh OUT=$TMPDIR/p1c_rc_fail ARMS=bogus > $TMPDIR/p1c_rc_fail.log 2>&1; echo "fail rc=$?"
env -u TMPDIR PATH=$TMPDIR/p1c_stub_pass:$PATH bash run_campaign.sh ARMS=bogus > $TMPDIR/p1c_rc_notmp.log 2>&1; echo "no-TMPDIR rc=$?"
env -u TMPDIR PATH=$TMPDIR/p1c_stub_pass:$PATH bash run_campaign.sh OUT=$TMPDIR/p1c_rc_out ARMS=bogus > /dev/null 2>&1; echo "OUT-arg rc=$?"
grep -n 'xrt-smi.*|\|run.*| *grep\|aiecc_flags=' run_campaign.sh ../common/common.mk; cd ..
```

  Expected:
  - `syntax rc=0`;
  - `pass rc=0 1`, `fail rc=1`, `no-TMPDIR rc=1`, `OUT-arg rc=0`;
  - the last grep prints nothing (no piped device command, no `aiecc_flags=` override).

- [ ] **Step 6: Build and measure** (rung preamble).

```bash
grep '^18 ' $TMPDIR/p1_arms.txt | xargs -P3 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=p1c_$1 "${@:2}" all > $TMPDIR/p1c_build_$1.log 2>&1; echo "p1c $1 rc=$?"' > $TMPDIR/p1c_build_rc.txt; grep -c 'rc=0' $TMPDIR/p1c_build_rc.txt
ls 18-reconfig-scaling/p1c_r18_*_ps0/*.elf
for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do
  echo "$n $(python3 $T/artifact_diff.py --map _n16_par=_n16_ser 18-reconfig-scaling/d1_r18_$n 18-reconfig-scaling/p1c_r18_$n | head -n 1)"; done > $TMPDIR/p1c_identity.txt; cat $TMPDIR/p1c_identity.txt
cd 18-reconfig-scaling; for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do
  f=$(grep " r18_$n " $TMPDIR/p1_arms.txt | cut -d' ' -f3-)
  make -n BUILDDIR=p1c_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' > $TMPDIR/p1c_cmd_after_$n.txt
  echo "$n $(diff <(sed 's/_par"/_ser"/; s/_par_mcast/_ser_mcast/; s/p1b_/X_/g' $TMPDIR/p1c_cmd_before_$n.txt) <(sed 's/p1c_/X_/g' $TMPDIR/p1c_cmd_after_$n.txt) > /dev/null && echo cmd-follows || echo cmd-DIFF)"; done; cd ..
```

  Expected:
  - 6 `rc=0`;
  - `overlay_8_ctrlpkt_n16_ser.elf`, `..._ser_mcast.elf`, `..._ser_mcast_span.elf`;
  - six `identical`: no `.bin` and no non-noise ELF byte changed;
  - six `cmd-follows`: the command differs only by `--tag "..._ser..."`.
- [ ] **Step 7: Gate and device** (detached).

```bash
bash $TMPDIR/p1_gate.sh 18 p1c_r18_off_ps0 > $TMPDIR/p1c_gates.txt; cat $TMPDIR/p1c_gates.txt
cat > $TMPDIR/p1c_dev.sh <<'SH'
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
bash $T/c_batch.sh pre p1ca || exit 1
bash $T/c_run1.sh 18 p1c_r18_off_ps0 "COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0" "WARMUP=0 ITERS=1 TIMEOUT=10000" p1ca; rc=$?; echo "first exit=$rc"
bash $T/c_batch.sh post p1ca || exit 1
[ $rc = 0 ] || exit 1
printf '18 p1c_r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 |\n' > $T/p1c_devrun.txt
bash $T/g1_devbatch.sh $T/p1c_devrun.txt p1c
SH
```

  - Expected: 4 gate lines `rc=0`.
  - Start `bash $TMPDIR/p1c_dev.sh > $TMPDIR/p1c_dev.out 2>&1` detached. Expected `first exit=0`, one `PASS`,
    `post=0`.
- [ ] **Step 8: Records.**
  - Rung 18 README: replace `:426-427` ("as before the knob, the `PARALLEL=0` artifacts carry `_par` in their name")
    with: "the `PARALLEL=0` artifacts carry `_ser`. Until 2026-09-2x they carried `_par`; the rename changed file
    names only (`artifact_diff.py --map _n16_par=_n16_ser`, 6/6 identical), and dirs built before it keep the old
    names."
  - Add, in the run_campaign description: "`run_campaign.sh` pipes no device command (validate and every `make run`
    go to files) and passes `-j` as `AIECC_JOBS`; it was checked with a stub `xrt-smi`, not run on the device."
  - Ledger `## Task C`. **From here `MAP18="--map _n16_par=_n16_ser"`.**
- [ ] **Step 9: Commit** `reconfig: rung 18 -- the serial arm is tagged _ser; run_campaign and fullsweep never pipe a device command`,
  after `pre-commit`.

**Risks.**
- Old rung 18 dirs keep `_par` names and are file references only.
- `common.mk`'s `sweep.py` targets (`sweep`, `stats`, `padsweep`) call `make run` through Python and were not
  audited for pipes here. They are not used by this plan.

---

### Task D: the rung 18 ctrlpkt data-only floor (claim #18)

**Files:**
- Modify: `$R/18-reconfig-scaling/Makefile`: knobs before `overlay_sel` `:116-119`; `elf_tag` `:146`; `run_args`
  `:173-175`; the "Arms" comment `:19-34`.
- Modify: `$R/18-reconfig-scaling/test.cpp`: usage `:28-36`; after `:126`; the union model `:138-190`, `:212-233`.
- Modify: `$T/sbx_model.py` (`design_device` `:49-61`); `$T/test_tools.py` (`DesignDevice` `:646-693`).
- Modify: `$R/18-reconfig-scaling/README.md`; `$R/19-ctrl-multicast-bench/README.md`.

**Interfaces:**
- Produces:
  - `make DATA=1` (ctrlpkt union arms only; a make error otherwise): `--data-only-entries`, tag `_data`;
  - `DATA_ENTRY=0|1` (run knob, default `$(DATA)`);
  - `sbx_model.design_device(prj, "<entry>_cfg|_data|_clr")` → the device of `<entry>`.
- Consumes: aiecc `--data-only-entries` (`CommandLineOptions.h:480-491`) and `Config::data_entry`
  (`common/harness.h:221,279-280`).
- **Scope of the floor (reqs I-7).**
  - This is the ctrlpkt floor: the data path alone, as the outline defines it (O:71).
  - Per-method floors for warm, blockwrites and write32 are not built, for two reasons:
    - the draft's "null reconfiguration" (D:209) is a different arm per method: a zero-write configuration through
      each method's own dispatch;
    - D:217's floor-subtracted ratios against warm and blockwrites need those arms.

    See "Out of scope" for what they would take. The README says so too.

- [ ] **Step 1: Before the edit** (exec I3), the host commands for Step 6:

```bash
cd 18-reconfig-scaling; for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do f=$(grep " r18_$n " $TMPDIR/p1_arms.txt | cut -d' ' -f3-)
  make -n BUILDDIR=p1c_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' > $TMPDIR/p1d_cmd_before_$n.txt; done; cd ..; wc -l $TMPDIR/p1d_cmd_before_*.txt | tail -n 1
```

  Expected: 6 (the `p1c_` dirs are up to date).

- [ ] **Step 2: The failing test** in `DesignDevice`:

```python
    def test_part_entry_loads_its_parent_design_device(self):
        # A --data-only-entries part (_cfg, _data, _clr) is split off after
        # materialization, so npu_materialized.mlir has no sequence of its own:
        # it loads its parent entry's design device (plan p1 Task D).
        prj = fixture("span")
        base = sbx_model.entries(prj)[0]
        want = sbx_model.design_device(prj, base)
        for part in sbx_model.PARTS:
            self.assertEqual(sbx_model.design_device(prj, base + part), want)
        with self.assertRaises(SystemExit):
            sbx_model.design_device(prj, base + "_bogus")
```

  Expected: FAIL ("no runtime sequence 'config_1_cfg' in the main device").

- [ ] **Step 3: `design_device`.** Replace `sbx_model.py:49-61` with:

```python
def design_device(prj, entry):
    """The design (config) device runtime entry `entry` loads: the one
    npu.load_pdi target of its sequence in npu_materialized.mlir that is not
    a control overlay. Zero or several candidates is an error naming them. A
    --data-only-entries part (`<entry>_cfg`, `_data`, `_clr`) is split off
    after materialization, so it has no sequence there: it loads its parent
    entry's design device."""
    text = open(f"{prj}/npu_materialized.mlir").read()
    base = next((entry[: -len(s)] for s in PARTS if entry.endswith(s)), None)
    try:
        seq = seq_text(text, entry)
    except SystemExit:
        if base is None:
            raise
        seq = seq_text(text, base)
    refs = re.findall(r"npu\.load_pdi \{device_ref = @(\w+)", seq)
    cands = sorted({r for r in refs if not r.startswith(OVERLAY)})
    if len(cands) != 1:
        raise SystemExit(
            f"{entry}: {'AMBIGUOUS' if cands else 'NO'} design device: "
            f"{', '.join(cands) or '(load_pdi targets: ' + ', '.join(refs) + ')'}"
        )
    return cands[0]
```

  Test and suite: PASS, `OK`. Then:

```bash
python3 $T/sync_sat.py $(ls -d 17-whole-array-matmul/fl_col8/*.prj) --entries sequence_cfg,sequence_data,sequence_clr > $TMPDIR/p1d_fl_col8_ss.log 2>&1; echo rc=$?; tail -n 1 $TMPDIR/p1d_fl_col8_ss.log
```

  - Expected: `rc=0`, `sync_sat: GREEN entries=3 findings=0 ...`. The plan's dry run and the exec review both gave
    this.
  - A RED is analysed before any `DATA` arm reaches the device.

- [ ] **Step 4: The Makefile.** After `mcast_flag` (`:115`):

```make
# DATA -- compile knob (ctrlpkt union arms): 1 adds aiecc --data-only-entries,
# so the ELF also carries main:config_<i>_cfg / _data / _clr, each config entry
# split into its configuration, its data path and its teardown (the ctrlpkt
# floor, as rung 17's DATA; per-method floors for the other methods are not
# built). Tagged _data (rung 18 has no aiecc flag stamp). DATA_ENTRY -- run
# knob (default $(DATA)): 1 passes --data-entry 1, so the host times
# main:config_<i>_data between untimed _cfg and _clr dispatches; 0 times
# main:config_<i> (on the same ELF). Empty counts as 0.
DATA       ?= 0
DATA_ENTRY ?= $(DATA)
data_on    := $(filter-out 0,$(strip $(DATA)))
ifneq ($(data_on),)
ifneq ($(METHOD),ctrlpkt)
$(error DATA=1 needs METHOD=ctrlpkt: the data-only entries split a ctrlpkt union entry)
endif
endif
data_flag  := $(if $(data_on),--data-only-entries)
data_tag   := $(if $(data_on),_data)
```

  - `overlay_sel` (`:119`) becomes
    `--get-full-elf --reconfig-method=$(METHOD) $(strip $(par_flag) $(mcast_flag) $(data_flag))`.
  - `elf_tag` becomes `$(tag)$(ser_tag)$(bw_tag)$(mcast_tag)$(sort_tag)$(data_tag)`.
  - Append `$(if $(filter-out 0,$(strip $(DATA_ENTRY))), --data-entry 1)` to the last line of `run_args`.
  - "Arms" gets
    `#   DATA     0 | 1  -- ctrlpkt only: --data-only-entries (config_<i>_cfg/_data/_clr; _data tag); DATA_ENTRY=1 times _data.`

- [ ] **Step 5: The host.**
  - Usage (`:28-36`): add `[--data-entry D]` to the synopsis, and this line:
    `//     D          1 = per config, dispatch main:config_<i>_cfg (untimed), time main:config_<i>_data, dispatch main:config_<i>_clr (untimed); union model, a DATA=1 build`.
  - After `const bool wholectx = (cfg.model == "wholectx");` (`:126`):

```cpp
  if (wholectx && cfg.data_entry) {
    fprintf(stderr, "--data-entry needs the union model (a DATA=1 overlay)\n");
    return 2;
  }
```

  After `std::vector<xrt::ext::kernel> k_cfg;` (`:149`):

```cpp
    // --data-entry: main:config_<i>_cfg / _clr, dispatched untimed around each
    // timed main:config_<i>_data (aiecc --data-only-entries, DATA=1).
    std::vector<xrt::ext::kernel> k_part_cfg, k_part_clr;
    auto timed_name = [&](int i) {
      return cfg.data_entry ? cfg_name(i) + "_data" : cfg_name(i);
    };
```

  In `measure_init`:
  - `k_cfg.emplace_back(*context, cfg_name(i));` becomes `k_cfg.emplace_back(*context, timed_name(i));`;
  - after `double setup_us = us_since(t);`, before `if (!ki)`, insert:

```cpp
        if (cfg.data_entry) { // untimed lookups, as rung 17
          k_part_cfg.clear();
          k_part_clr.clear();
          for (int i = 1; i <= Ncfg; i++) {
            k_part_cfg.emplace_back(*context, cfg_name(i) + "_cfg");
            k_part_clr.emplace_back(*context, cfg_name(i) + "_clr");
          }
        }
```

  Replace the step's `b.measure("run", ...)` block (`:229-233`) with:

```cpp
          auto part = [&](xrt::ext::kernel &kp, const char *what) {
            xrt::run r(kp);
            bind(r);
            b.require(timed_dispatch(r, timeout_ms).completed, what);
          };
          if (cfg.data_entry)
            part(k_part_cfg[i - 1], "main:config_i_cfg did not complete");
          b.measure("run", [&]() -> DispatchResult {
            xrt::run r(k_cfg[i - 1]);
            bind(r);
            return timed_dispatch(r, timeout_ms);
          });
          if (cfg.data_entry)
            part(k_part_clr[i - 1], "main:config_i_clr did not complete");
```

  `rpt.lat_detail` (`:142-144`) becomes:

```cpp
    rpt.lat_detail = [Ncfg, &cfg] {
      return std::string(cfg.data_entry ? "main:config_i_data" : "main:config_i") +
             " run total / " + std::to_string(Ncfg);
    };
```

  - "did not complete" is a `c_run1.sh` stop string: a hung part stops the batch (exit 4).
  - `clang -std=c++17 -fsyntax-only -I/opt/xilinx/xrt/include 18-reconfig-scaling/test.cpp; echo rc=$?` gives rc 0.
    The exec reviewer measured rc 0.

- [ ] **Step 6: Build and measure** (rung preamble).

```bash
grep '^18 ' $TMPDIR/p1_arms.txt | xargs -P3 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=p1d_$1 "${@:2}" all > $TMPDIR/p1d_build_$1.log 2>&1; echo "p1d $1 rc=$?"' > $TMPDIR/p1d_build_rc.txt
F18="COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off"
for p in 0 1; do (cd 18-reconfig-scaling && make BUILDDIR=dt_r18_off_ps$p $F18 PARALLEL=$p DATA=1 all > $TMPDIR/dt_build_$p.log 2>&1; echo "dt ps$p rc=$?"); done >> $TMPDIR/p1d_build_rc.txt
grep -c 'rc=0' $TMPDIR/p1d_build_rc.txt; ls 18-reconfig-scaling/dt_r18_off_ps*/*.elf
(cd 18-reconfig-scaling && make METHOD=write32 DATA=1 -n all 2>&1 | grep -c 'DATA=1 needs METHOD=ctrlpkt')
for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do echo "$n $(python3 $T/artifact_diff.py --map _n16_par=_n16_ser 18-reconfig-scaling/d1_r18_$n 18-reconfig-scaling/p1d_r18_$n | head -n 1)"; done > $TMPDIR/p1d_identity.txt; cat $TMPDIR/p1d_identity.txt
cd 18-reconfig-scaling; for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do f=$(grep " r18_$n " $TMPDIR/p1_arms.txt | cut -d' ' -f3-)
  diff <(sed 's/p1c_/X_/g' $TMPDIR/p1d_cmd_before_$n.txt) <(make -n BUILDDIR=p1d_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' | sed 's/p1d_/X_/g') > /dev/null && echo "$n cmd-same" || echo "$n cmd-DIFF"; done; cd ..
for p in 0 1; do d=18-reconfig-scaling/dt_r18_off_ps$p; ref=$(ls -d 18-reconfig-scaling/p1d_r18_off_ps$p/*.prj); prj=$(ls -d $d/*.prj)
  PYTHONPATH=$T python3 -c "import sync_model; print(len(sync_model.runlist('$prj')))"
  for e in 1 2 3 4 5 6 7 8; do cmp -s $prj/npu_insts_full_elf_main_config_$e.bin $ref/npu_insts_full_elf_main_config_$e.bin && cmp -s $prj/full_elf_main_config_$e.ctrlpkt.bin $ref/full_elf_main_config_$e.ctrlpkt.bin && echo same || echo DIFF; done | sort | uniq -c; done
```

  Expected:
  - 8 `rc=0`; the floor ELFs `overlay_8_ctrlpkt_n16_ser_data.elf` and `overlay_8_ctrlpkt_n16_data.elf`; the write32
    refusal once;
  - six `identical`; six `cmd-same` against the pre-edit commands;
  - 32 runtime entries per floor build;
  - `8 same` twice (measured, not gated; the exec reviewer measured 8/8). So `DATA_ENTRY=0` on the floor ELF times
    the default arm.
- [ ] **Step 7: Gates** on the dispatched runlists:

```bash
PARTS=$(python3 -c "print(','.join(f'config_{i}{s}' for i in range(1, 9) for s in ('_cfg', '_data', '_clr')))")
FULL=$(python3 -c "print(','.join(f'config_{i}' for i in range(1, 9)))")
for p in 0 1; do bash $TMPDIR/p1_gate.sh 18 dt_r18_off_ps$p $PARTS; bash $TMPDIR/p1_gate.sh 18 dt_r18_off_ps$p $FULL | grep sync_sat; done > $TMPDIR/dt_gates.txt; cat $TMPDIR/dt_gates.txt
python3 $T/arm_counts.py 18-reconfig-scaling/dt_r18_off_ps1 --entries config_1_cfg,config_1_data,config_1_clr > $TMPDIR/dt_counts.csv; cat $TMPDIR/dt_counts.csv
```

  - Expected: every line `rc=0`. The exec reviewer measured `GREEN entries=24` on PARTS for both schedules.
  - `config_1_data` has `n/a` control fields.
  - `_cfg` holds the config and enable epochs, and `_clr` the teardown. Recorded.
- [ ] **Step 8: Device** (detached).

```bash
cat > $TMPDIR/dt_dev.sh <<'SH'
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
bash $T/c_batch.sh pre dta || exit 1
bash $T/c_run1.sh 18 dt_r18_off_ps0 "COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 DATA=1" "DATA_ENTRY=1 WARMUP=0 ITERS=1 TIMEOUT=10000" dta; rc=$?; echo "first exit=$rc"
bash $T/c_batch.sh post dta || exit 1
[ $rc = 0 ] || exit 1
cat > $T/dt_devrun.txt <<'EOF'
18 dt_r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 DATA=1 | DATA_ENTRY=1
18 dt_r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 DATA=1 | DATA_ENTRY=0
18 dt_r18_off_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=1 DATA=1 | DATA_ENTRY=1
18 dt_r18_off_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=1 DATA=1 | DATA_ENTRY=0
EOF
bash $T/g1_devbatch.sh $T/dt_devrun.txt dtb
SH
```

  - Start `bash $TMPDIR/dt_dev.sh > $TMPDIR/dt_dev.out 2>&1` detached.
  - Expected: `first exit=0`, four `PASS`, `post=0`.
  - Stated deviation: the rung 18 host has no single-entry mode, so the first run is one pass of 8 configurations
    (24 dispatches).
  - Latencies are single invocations: recorded, not compared.
- [ ] **Step 9: Records.**
  - Rung 18 README section "ctrlpkt floor instrument (claim #18)": the knobs, 6/6 identity, the unchanged command,
    32 entries, the gates, the device PASS.
  - The same section states: "This is the ctrlpkt data-path floor only. Per-method floors (warm, blockwrites,
    write32: the same dispatch with a null reconfiguration, D:209) are not built, so D:217's floor-subtracted
    ratios against warm and blockwrites cannot be computed from this rung yet."
  - Rung 19 README: `design_device` for part entries, and the `fl_col8` result. Ledger `## Task D`.
- [ ] **Step 10: Commit** `reconfig: rung 18 DATA=1 -- the ctrlpkt data-only floor, and sync_sat reads part entries`,
  after `pre-commit`.

**Risks.** A sync_sat gap on part entries would stop D's device steps; E does not depend on D.

---

### Task E: the split-await probe (T4, matched-await pair)

**Files:**
- Modify: `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` (`AIECtrlPacketToDma` options, `:371-391`)
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp`:
  - `TileGroup` `:433-449`;
  - `buildGroups` `:507-508`;
  - `emitOne` `:660-664`;
  - `emitPhase` `:674-678`;
  - the calls at `:812`, `:833`, `:836` and `:863`.
- Modify: `tools/aiecc/CommandLineOptions.h` (after `ctrlpktProbeCtrlIdRepeats` `:473-478`), `tools/aiecc/IRTransforms.h`
  (`getCtrlPktToDmaPipeline` `:1307-1334`), `tools/aiecc/aiecc.cpp` (`:1416-1421`, `:1455-1461`)
- Modify: `$R/common/common.mk` (after `SORT`)
- Test: `test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir` (new); `$T/test_tools.py`
  (`Artifacts.test_split_waves_are_epochs`)
- Modify: `$R/18-reconfig-scaling/README.md`

**Interfaces:**
- Produces:
  - `aie-ctrl-packet-to-dma{split-await=k}` (0 or 1 = today);
  - hidden aiecc `--ctrlpkt-probe-split-await=k`;
  - `make PROBE_SPLIT=k`.

  Each is labelled *a T4 measurement probe, not a supported option*.
- **Semantics (controller ruling 1; reqs C-1).**
  - In every phase p (config, the unmerged enable phase, teardown), column c with n_{p,c} BDs gets
    k_{p,c} = max(1, min(k, n_{p,c})) sub-chains; sub-chain j holds BDs [⌊j·n/k_{p,c}⌋, ⌊(j+1)·n/k_{p,c}⌋).
  - Wave j of a phase pushes sub-chain j of every column with k_{p,c} > j, in first-seen column order, then awaits
    them all.
  - Per entry:
    - control awaits = Σ_p Σ_c k_{p,c};
    - epochs = critical-path awaits = Σ_p max_c k_{p,c};
    - transfers and payload unchanged.
- **The matched-await pair.**
  - At k ≥ 6 on rung 18 (6/4/6 BDs per column), each lane pays 16 awaits, one per tile group across all phases, and
    the arm pays 8 × 16 = 128 in total.
  - That equals sorted serial's 128 per-tile awaits (`k1_r18_off_ps0_sort`, Task B), with 16 critical-path awaits
    against serial's 128. This is D:171 C3(iii), "awaits once per tile like sorted serial … *N/n* awaits each".
- **Interactions.**
  - **merge-enable:** the merged enables ride the config phase's last sub-chain, so each enable follows every config
    BD of its column in stream order, with drains between earlier sub-chains. G1's argument holds. The teardown is
    split as usual.
  - **enable-waves:** they compose. The waves probe groups columns into W drained waves (outer), and each wave's
    chains are split (inner).
  - **Not split:** a phase carrying a cross-column prefix (emitted as today); serial delivery. Skipping is per
    phase: on span only the prefix phase stays unsplit, and its enable and teardown phases split (review round 2
    m4: span k=8 `config_1` awaits 26 → 66, epochs 4 → 9). No span split arm is built or dispatched here.
  - **BD budget:** each awaited sub-chain returns its BD ids (`AIEAssignRuntimeSequenceBDIDs.cpp:204-239`).
  - **Waves are global barriers** (reqs m-2): wave j+1 waits for the slowest column of wave j. The model's unit is
    the wave (critical-path await). T6 reads `crit_awaits` and per-lane counts from `arm_counts --json`, not k.

- [ ] **Step 1: Write the failing lit test** `test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir`:

```mlir
//===- ctrl_pkt_to_dma_split_await.mlir ------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// T4 measurement probe (not a supported option): split-await=k cuts each
// column's chain in EVERY phase (config, enable, teardown) into min(k, its BDs
// in that phase) awaited sub-chains of near-equal BD count. Wave j of a phase
// pushes the j-th sub-chain of every column that has one, then awaits them all.
// BD offsets and lengths are unchanged. Merged enables (merge-enable) ride the
// config phase's last sub-chain; with enable-waves, the column waves are outer
// and the split inner; a phase with a cross-column prefix is not split. (The
// K2, K8 and W2 runs print "expected remark ... was not produced" for
// @split_plain's merge remark on stderr and exit 0: that annotation is for the
// ME run, the one with --verify-diagnostics.)

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=2" --split-input-file | FileCheck %s --check-prefix=K2
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=8" --split-input-file | FileCheck %s --check-prefix=K8
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=2 enable-waves=2" --split-input-file | FileCheck %s --check-prefix=W2
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true merge-enable=true split-await=2" --split-input-file --verify-diagnostics | FileCheck %s --check-prefix=ME
// k = 0 and k = 1 are today's emission, byte for byte:
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" --split-input-file -o %t.k0
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true split-await=1" --split-input-file -o %t.k1
// RUN: diff %t.k0 %t.k1
// A phase with a cross-column prefix is not split (prefix-before-residual).
// prefix_rest_column has a rest chain after the prefix batch, so deleting the
// guard changes its emission (prefix_disjoint alone would not show it):
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" -o %t.r0
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_rest_column.mlir -aie-ctrl-packet-to-dma="parallel-shims=true split-await=4" -o %t.r4
// RUN: diff %t.r0 %t.r4
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_disjoint.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" -o %t.p0
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_disjoint.mlir -aie-ctrl-packet-to-dma="parallel-shims=true split-await=4" -o %t.p4
// RUN: diff %t.p0 %t.p4
// Serial delivery has no chains to split:
// RUN: aie-opt %s -aie-ctrl-packet-to-dma --split-input-file -o %t.s0
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="split-await=4" --split-input-file -o %t.s4
// RUN: diff %t.s0 %t.s4

// Column 0: config rows 2, 3, 4 (offsets 0, 3, 6), enables rows 2, 3 (15, 18),
// teardown rows 2, 3 (24, 27). Column 1: config rows 2, 3 (9, 12), enable row 2
// (21), teardown row 2 (30).
// k=2: config col 0 -> [0] [3, 6], col 1 -> [9] [12]; enable col 0 -> [15]
// [18], col 1 -> [21]; teardown col 0 -> [24] [27], col 1 -> [30].
// K2-LABEL: aie.device(npu2) @split_plain
// K2: aie.bd_chain @[[A0:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 0 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[A1:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 9 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[B0:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 3 len = 3)
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 6 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[B1:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 12 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[E0:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 15 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[E1:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 21 len = 3)
// K2-NEXT: aie.end
// K2: aie.bd_chain @[[F0:.*]](
// K2: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 18 len = 3)
// K2-NEXT: aie.end
// K2: aiex.dma_start_bd_chain_for @[[A0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// K2-NEXT: aiex.dma_start_bd_chain_for @[[A1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_start_bd_chain_for @[[B0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_start_bd_chain_for @[[B1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// The enable phase is split too: [15] with [21], then [18] alone.
// K2-NEXT: aiex.dma_start_bd_chain_for @[[E0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_start_bd_chain_for @[[E1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_start_bd_chain_for @[[F0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: arith.constant 42
// And the teardown: [24] with [30], then [27] alone.
// K2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: arith.constant 43

// k=8 is capped per column and phase: config col 0 -> 3 sub-chains, col 1 ->
// 2, so the config's third wave is column 0's alone; enable and teardown as k=2.
// K8-LABEL: aie.device(npu2) @split_plain
// K8: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K8-NEXT: aiex.dma_await_task
// K8-NEXT: arith.constant 42

// split and enable-waves compose: the config as k=2; the enable phase in two
// column waves (column 0, then column 1), column 0's wave split in two.
// W2-LABEL: aie.device(npu2) @split_plain
// W2: aiex.dma_start_bd_chain_for
// W2-NEXT: aiex.dma_start_bd_chain_for
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_start_bd_chain_for
// W2-NEXT: aiex.dma_start_bd_chain_for
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// W2-NEXT: aiex.dma_await_task
// W2-NEXT: arith.constant 42

aie.device(npu2) @split_plain {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_4 = aie.tile(0, 4) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 4194304 : ui32, data = array<i32: 102>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    // expected-remark @below {{keeps its enable epoch: core (0, 2) not proved gated}}
    aiex.control_packet {address = 2301952 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3350528 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3146240 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}

// -----

// Every enable proved (merge-enable): each column's enables end its config
// phase's LAST sub-chain, after every config BD of its column; no enable phase;
// the teardown is split as in K2.
// ME-LABEL: aie.device(npu2) @split_gated
// ME: aie.bd_chain @[[G0:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 0 len = 3)
// ME-NEXT: aie.end
// ME: aie.bd_chain @[[G1:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 9 len = 3)
// ME-NEXT: aie.end
// ME: aie.bd_chain @[[H0:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 3 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 6 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 15 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 18 len = 3)
// ME-NEXT: aie.end
// ME: aie.bd_chain @[[H1:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 12 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 21 len = 3)
// ME-NEXT: aie.end
// ME: aiex.dma_start_bd_chain_for @[[G0]](
// ME-NEXT: aiex.dma_start_bd_chain_for @[[G1]](
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_start_bd_chain_for @[[H0]](
// ME-NEXT: aiex.dma_start_bd_chain_for @[[H1]](
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: arith.constant 42
// ME-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// ME-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col1_mm2s_chan0
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: aiex.dma_start_bd_chain_for {{.*}}@ctrlpkt_col0_mm2s_chan0
// ME-NEXT: aiex.dma_await_task
// ME-NEXT: arith.constant 43

aie.device(npu2) @split_gated {
  %tile_0_0 = aie.tile(0, 0)
  %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_3 = aie.tile(0, 3) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_0_4 = aie.tile(0, 4) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_0 = aie.tile(1, 0)
  %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_shim_chan = 0 : i32}
  %tile_1_3 = aie.tile(1, 3) {ctrl_pkt_shim_chan = 0 : i32}
  aie.runtime_sequence @m() {
    aiex.control_packet {address = 2097152 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3145728 : ui32, data = array<i32: 101>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 4194304 : ui32, data = array<i32: 102>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651584 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 36700160 : ui32, data = array<i32: 201>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 2301952 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3350528 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35856384 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 3146240 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
```

  In `test_tools.py`, class `Artifacts`:

```python
    def test_split_waves_are_epochs(self):
        # T4: a column-parallel phase issued in two drained waves (column 0's
        # chain pushed and awaited, then the others) is one epoch more over the
        # same transfers: schedule's rule (an epoch ends when nothing is in
        # flight) needs no change for the split-await probe.
        prj = fixture("off4")
        base = sbx_model.epochs(prj, "config_1")

        def edit(t):
            i = t.index("aie.runtime_sequence @config_1(")
            aw = re.compile(r"\n[^\n]*aiex\.dma_await_task\(%0\)[^\n]*").search(t, i)
            t = t[: aw.start()] + t[aw.end() :]
            push = re.compile(r"\n[^\n]*%0 = aiex\.dma_start_bd_chain_for[^\n]*").search(t, i)
            return t[: push.end()] + aw.group(0) + t[push.end() :]

        with Planted(prj, edit) as p:
            got = sbx_model.epochs(p, "config_1")
        self.assertEqual(len(got), len(base) + 1)
        self.assertEqual(sorted(x for e in got for x in e), sorted(x for e in base for x in e))
```

  The addresses of the new packets:
  - (0, 3) enable: `3 << 20 | 0x32000` = 3350528;
  - (0, 3) teardown: `3 << 20 | 0x200` = 3146240.

- [ ] **Step 2: Run them.**
  - The lit test fails (`split-await` unknown).
  - `test_split_waves_are_epochs` passes already. It pins that `sbx_model` needs no change (the plan's dry run
    passed it).

- [ ] **Step 3: The pass option.** In `AIEXPasses.td`, after `clEnableWaves` (`:384-389`):

```
    Option<"clSplitAwait", "split-await", "unsigned", /*default=*/"0",
           "T4 measurement probe, not a supported option: in every phase "
           "(config, enable, teardown), cut each column's chain into this "
           "many awaited sub-chains at BD (tile) boundaries, capped at the "
           "column's BDs in that phase (0 or 1: one chain). Sub-chain j of "
           "every column is pushed, then all are awaited, before sub-chain "
           "j+1: the payload and its BDs are unchanged, and each lane pays one "
           "await per sub-chain. Merged enables (merge-enable) ride the config "
           "phase's last sub-chain; with enable-waves the column waves are "
           "outer and the split inner; a phase with a cross-column prefix is "
           "not split (on span only its prefix phase: its enable and "
           "teardown phases split).">,
```

- [ ] **Step 4: The emission.**
  - In `TileGroup`, after `bool xcolPrefix;` (`:448`):

```cpp
          // The BD carries core enables (packets at or after the first core
          // enable of the leading run). Under merge-enable such BDs follow
          // their column's config BDs in configGroups; the split-await probe
          // keeps them on the column's last config sub-chain.
          bool enable = false;
```

  - In `buildGroups` (`:507-508`):

```cpp
              cur.push_back({col, row, src, ddrOffset, sz, shimChan, allocName,
                             mcastId, xcolPrefix, splitAtEnable && sawEnable});
```

  - Insert after `emitOne` (after `:664`):

```cpp
        // T4 probe (split-await): one phase's column chains in k awaited
        // sub-chains. A column's BDs are cut into min(k, their count)
        // contiguous runs of near-equal BD count; with tailEnables (the config
        // phase, under merge-enable) its enable BDs instead join its last run,
        // so each enable still follows every config BD of its column in stream
        // order. Wave j pushes the j-th run of every column that has one, in
        // first-seen column order, then awaits them all: the lanes stay
        // parallel and each lane pays one await per run. Offsets and lengths
        // are unchanged, so the payload and one-BD-one-tile hold. k <= 1 is
        // emitOne, byte for byte.
        auto emitSplit = [&](std::vector<TileGroup> &groups, bool tailEnables) {
          if (clSplitAwait <= 1) {
            emitOne(groups);
            return;
          }
          std::vector<int> cols;
          std::map<int, std::vector<TileGroup>> bodyOf, tailOf;
          for (auto &g : groups) {
            if (!llvm::is_contained(cols, g.srcCol))
              cols.push_back(g.srcCol);
            (tailEnables && g.enable ? tailOf : bodyOf)[g.srcCol].push_back(g);
          }
          std::map<int, std::vector<std::vector<TileGroup>>> runsOf;
          size_t waves = 0;
          for (int c : cols) {
            std::vector<TileGroup> &body = bodyOf[c];
            size_t n = body.size();
            size_t k = std::max<size_t>(
                1, std::min<size_t>(static_cast<size_t>(clSplitAwait), n));
            auto &runs = runsOf[c];
            for (size_t j = 0; j < k; ++j)
              runs.emplace_back(body.begin() + j * n / k,
                                body.begin() + (j + 1) * n / k);
            runs.back().insert(runs.back().end(), tailOf[c].begin(),
                               tailOf[c].end());
            waves = std::max(waves, k);
          }
          for (size_t j = 0; j < waves; ++j) {
            std::vector<TileGroup> wave;
            for (int c : cols)
              if (j < runsOf[c].size())
                wave.insert(wave.end(), runsOf[c][j].begin(),
                            runsOf[c][j].end());
            emitOne(wave);
          }
        };
```

  - `emitPhase` (`:674-678`) gains the flag, and its no-prefix branch splits:

```cpp
        auto emitPhase = [&](std::vector<TileGroup> &groups, bool tailEnables) {
          if (llvm::none_of(groups,
                            [](const TileGroup &g) { return g.xcolPrefix; })) {
            emitSplit(groups, tailEnables);
            return;
          }
```

    The prefix branch below is unchanged: its `emitOne` calls keep a prefix phase unsplit.
  - The calls:
    - `:812` `emitPhase(configGroups);` → `emitPhase(configGroups, /*tailEnables=*/true);`;
    - `:833` (enable-waves) `emitOne(wave);` → `emitSplit(wave, /*tailEnables=*/false);`;
    - `:836` `emitPhase(enableGroups);` → `emitPhase(enableGroups, /*tailEnables=*/false);`;
    - `:863` `emitPhase(teardownGroups);` → `emitPhase(teardownGroups, /*tailEnables=*/false);`.
  - Why every wave is non-empty: a column with n > 0 BDs has runs of at least ⌊n/k⌋ ≥ 1 BD, and a column seen only
    through tail enables has one run holding them.
  - The no-prefix path at k ≤ 1 is `emitOne(groups)` as before, so the default emission is unchanged. The lit
    `k0/k1` diff and Step 8's 76 arms measure it.

- [ ] **Step 5: aiecc and common.mk.** In `CommandLineOptions.h`, after `ctrlpktProbeCtrlIdRepeats`:

```cpp
// T4 measurement probe (not a supported option): hidden, opt-in, ctrlpkt-gated
// like the M0 probes. Cuts each column's chain in every phase into N awaited
// sub-chains over an unchanged payload -- see aie-ctrl-packet-to-dma's
// `split-await`.
inline cl::opt<unsigned> ctrlpktProbeSplitAwait(
    "ctrlpkt-probe-split-await",
    cl::desc("T4 measurement probe, not a supported option: cut each column's "
             "chain in every phase into N awaited sub-chains at BD boundaries "
             "(aie-ctrl-packet-to-dma split-await)"),
    cl::init(0), cl::Hidden);
```

  - `getCtrlPktToDmaPipeline` gains a last parameter `unsigned splitAwait = 0`, and after the `enableWaves` append:

```cpp
  if (splitAwait > 1)
    pipelineStr += " split-await=" + std::to_string(splitAwait);
```

  - Its comment gains: "`splitAwait` threads --ctrlpkt-probe-split-await into `split-await` (T4 measurement probe),
    appended only when > 1, so the default pipeline string is unchanged."
  - In `aiecc.cpp`, after `ctrlIdRepeatsFlag` (`:1419-1421`):

```cpp
  unsigned splitAwaitFlag = method == ReconfigMethod::Ctrlpkt
                                ? ctrlpktProbeSplitAwait.getValue()
                                : 0;
```

  and the call at `:1459-1460` becomes
  `getCtrlPktToDmaPipeline(&context, parallelShimsFlag, mergeEnableFlag, enableWavesFlag, splitAwaitFlag)`.

  `common.mk`, after the `SORT` block:

```make

# T4 measurement probe (paper T4; not a supported option): PROBE_SPLIT=k cuts
# each column's chain in every phase into k awaited sub-chains (capped at its
# BDs in the phase) over an unchanged payload. 0 or 1 adds no flag. Fresh
# BUILDDIR per setting on rungs 18 and 20.
ifneq ($(filter-out 0 1,$(PROBE_SPLIT)),)
aiecc_flags += --ctrlpkt-probe-split-await=$(PROBE_SPLIT)
endif
```

- [ ] **Step 6: Install, tests, suites.**

```bash
ninja -C build install > $TMPDIR/p1_ninja_e.log 2>&1; echo rc=$?
lit -v build/test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir > $TMPDIR/p1e_lit_split.log 2>&1; tail -n 3 $TMPDIR/p1e_lit_split.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion > $TMPDIR/p1_lit_e.log 2>&1; tail -n 6 $TMPDIR/p1_lit_e.log
(cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/p1_tools_e.log 2>&1; tail -n 3 $TMPDIR/p1_tools_e.log)
```

  Expected: the split test PASSes; lit L0 + 2, 0 FAIL; tools `OK`, T0 + 9 + 2 + 1 + 1.
- [ ] **Step 7: Review before builds.** A fresh reviewer reads the Task E diff against Semantics and Review Focus 3-4.
  The reviewer asks:
  - can a sub-chain end inside a tile's run?
  - can a merged enable precede a config BD of its column?
  - can the probe act on a prefix phase, or on the default path?

  To show the prefix test is live, the reviewer applies, in a scratch build, the mutation that routes a probe-enabled
  prefix phase to the split: in `emitPhase`, `if (llvm::none_of(groups, ...))` → `if (llvm::none_of(groups, ...) ||
  clSplitAwait > 1)`. The `r0/r4` diff (`prefix_rest_column`) must fail; review round 2 measured it red, and
  `prefix_disjoint` stays green under it. Deleting the guard outright is not a test: it breaks k=0 and k=4 alike, so
  `r0` still equals `r4` (review round 2 I3). A finding gets a red-then-green lit case.
- [ ] **Step 8: Builds, identity, the formula, the matched pair.**

```bash
grep -v '^#' $TMPDIR/p1_arms.txt | xargs -P4 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=p1e_$1 "${@:2}" all > $TMPDIR/p1e_build_$1.log 2>&1; echo "p1e $1 rc=$?"' > $TMPDIR/p1e_build_rc.txt
F="COLS=8 ROWS=4 NUM=8 METHOD=ctrlpkt CTRL_MCAST=off"
cd 18-reconfig-scaling
for k in 2 4 8; do make BUILDDIR=s${k}_r18_off_ps1 $F PAD=0 PARALLEL=1 PROBE_SPLIT=$k all > $TMPDIR/s${k}_build.log 2>&1; echo "s$k rc=$?"; done > $TMPDIR/p1e_probe_rc.txt
make BUILDDIR=me1_r18_off_ps1 $F PAD=0 PARALLEL=1 MERGE_ENABLE=1 all > $TMPDIR/me1_build.log 2>&1; echo "me1 rc=$?" >> $TMPDIR/p1e_probe_rc.txt
make BUILDDIR=s4me_r18_off_ps1 $F PAD=0 PARALLEL=1 MERGE_ENABLE=1 PROBE_SPLIT=4 all > $TMPDIR/s4me_build.log 2>&1; echo "s4me rc=$?" >> $TMPDIR/p1e_probe_rc.txt
make BUILDDIR=p4k_r18_off_ps0 $F PAD=4000 PARALLEL=0 all > $TMPDIR/p4k0_build.log 2>&1; echo "p4k ps0 rc=$?" >> $TMPDIR/p1e_probe_rc.txt
for k in 1 2 4 8; do make BUILDDIR=s${k}_r18_off_ps1_p4k $F PAD=4000 PARALLEL=1 PROBE_SPLIT=$k all > $TMPDIR/s${k}p4k_build.log 2>&1; echo "s$k p4k rc=$?"; done >> $TMPDIR/p1e_probe_rc.txt
cd ../19-ctrl-multicast-bench
make BUILDDIR=p1e_r19_c2_off_ps1_n1 COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=1 all > $TMPDIR/p1e_r19n1_build.log 2>&1; echo "r19 k1 rc=$?" >> $TMPDIR/p1e_probe_rc.txt
make BUILDDIR=s2_r19_c2_off_ps1_n1 COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=1 PROBE_SPLIT=2 all > $TMPDIR/s2r19_build.log 2>&1; echo "s2 r19 rc=$?" >> $TMPDIR/p1e_probe_rc.txt
cd ..
cat $TMPDIR/p1e_build_rc.txt $TMPDIR/p1e_probe_rc.txt | grep -c 'rc=0'; cat $TMPDIR/p1e_build_rc.txt $TMPDIR/p1e_probe_rc.txt | grep -v 'rc=0'
MAP18="--map _n16_par=_n16_ser" bash $TMPDIR/p1_ident.sh p1e > $TMPDIR/p1e_identity.txt; tail -n 1 $TMPDIR/p1e_identity.txt; grep -v ' identical$' $TMPDIR/p1e_identity.txt
python3 $T/artifact_diff.py 18-reconfig-scaling/g1_r18_off_ps1 18-reconfig-scaling/me1_r18_off_ps1 | head -n 1
for k in 2 4 8; do out=$(python3 $T/artifact_diff.py 18-reconfig-scaling/p1e_r18_off_ps1 18-reconfig-scaling/s${k}_r18_off_ps1)
  echo "s$k bins=$(echo "$out" | grep -c '^bin npu_insts_full_elf_main_config_[1-8]\.bin$') other=$(echo "$out" | grep -v '^bin npu_insts_full_elf_main_config_[1-8]\.bin$' | grep -v '^elf size \|^elf \.' | wc -l)"; done
```

  Expected:
  - 76 + 12 = 88 `rc=0`.
  - `SUMMARY identical=76 other=0`: the cumulative default identity of B-E, every arm.
  - `me1` identical to `g1_r18_off_ps1`.
  - `s2`/`s4`/`s8`: `bins=8 other=0`. Exactly the eight `main:config_<i>` instruction bins differ, plus ELF size
    or section lines; no `.ctrlpkt.bin`, and no "only in" line (exec M1).
  - `PROBE_SPLIT=1` adds no flag, so `s1_r18_off_ps1_p4k` is the PAD-4000 default build and its series' k=1
    reference.

  The formula check, with the script:

```bash
cat > $TMPDIR/p1_split_check.py <<'PY'
# usage: p1_split_check.py <k> <arm, k = 1> <arm, k> <non-merged k = 1 arm> [--merged]
# The split-await probe cuts every phase's column chains (config, enable, teardown) into min(k, n_{p,c}) sub-chains,
# n_{p,c} being column c's BDs in phase p (the epochs of the non-merged k = 1 arm, which has no prefix phase). Per
# entry: the payload is byte-identical to the k = 1 arm's and the transfers are equal; the control awaits are
# sum_p sum_c min(k, n_{p,c}); the epochs and the critical-path awaits are sum_p max_c min(k, n_{p,c}). --merged: the
# arm is a merge-enable build, whose enables ride the config phase's last sub-chain, so the reference's enable epoch
# is not a phase. OK/BAD per entry and a SUMMARY line; exit 1 on any BAD.
import collections, sys
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import arm_counts, sbx_model
k, a, b, ref = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
merged = "--merged" in sys.argv[5:]
body = lambda path: [(r, x) for rows, xs in [arm_counts.collect(path)[1:]] for r in rows if r["kind"] == "entry" for x in [xs[r["entry"]]]]
bad = n = 0
for (ra, xa), (rb, xb), (rr, xr) in zip(body(a), body(b), body(ref)):
    e = rr["entry"]
    assert ra["entry"] == rb["entry"] == e, (ra["entry"], rb["entry"], e)
    al = sbx_model.allocs(xr["prj"])
    phases = [ep for ep, en in zip(sbx_model.epochs(xr["prj"], e), xr["epoch_enable"]) if not (merged and en)]
    kk = [[min(k, v) for v in collections.Counter(al[alloc][0] for alloc, _o, _n in ep).values()] for ep in phases]
    want_aw, want_ep = sum(map(sum, kk)), sum(map(max, kk))
    same = all(open(f"{x['prj']}/full_elf_main_{e}.ctrlpkt.bin", "rb").read() == open(f"{xa['prj']}/full_elf_main_{e}.ctrlpkt.bin", "rb").read() for x in (xb,))
    ok = (same and rb["transfers"] == ra["transfers"] and rb["ctrl_awaits"] == want_aw
          and rb["epochs"] == want_ep and rb["crit_awaits"] == want_ep)
    bad += not ok; n += 1
    print("OK" if ok else "BAD", e, f"phases={[sorted(p) for p in kk]} awaits {ra['ctrl_awaits']}->{rb['ctrl_awaits']} (want {want_aw})",
          f"epochs {ra['epochs']}->{rb['epochs']} crit {rb['crit_awaits']} (want {want_ep}) payload={'same' if same else 'DIFF'}")
print(f"SUMMARY k={k} entries={n} bad={bad}")
sys.exit(1 if bad else 0)
PY
cd 18-reconfig-scaling
for k in 2 4 8; do python3 $TMPDIR/p1_split_check.py $k p1e_r18_off_ps1 s${k}_r18_off_ps1 p1e_r18_off_ps1 > $TMPDIR/s${k}_check.txt; sed -n 1p $TMPDIR/s${k}_check.txt; tail -n 1 $TMPDIR/s${k}_check.txt; done
python3 $TMPDIR/p1_split_check.py 4 me1_r18_off_ps1 s4me_r18_off_ps1 p1e_r18_off_ps1 --merged > $TMPDIR/s4me_check.txt; sed -n 1p $TMPDIR/s4me_check.txt; tail -n 1 $TMPDIR/s4me_check.txt
for k in 2 4 8; do python3 $TMPDIR/p1_split_check.py $k s1_r18_off_ps1_p4k s${k}_r18_off_ps1_p4k s1_r18_off_ps1_p4k > $TMPDIR/s${k}p4k_check.txt; tail -n 1 $TMPDIR/s${k}p4k_check.txt; done
cd ../19-ctrl-multicast-bench
python3 $TMPDIR/p1_split_check.py 2 p1e_r19_c2_off_ps1_n1 s2_r19_c2_off_ps1_n1 p1e_r19_c2_off_ps1_n1 > $TMPDIR/s2r19_check.txt; tail -n 1 $TMPDIR/s2r19_check.txt
cd ..
python3 $T/arm_counts.py 18-reconfig-scaling/s8_r18_off_ps1 --entries config_1 --json $TMPDIR/s8_counts.json > /dev/null
python3 -c "import json; a=json.load(open('$TMPDIR/k1_r18_counts.json')); b=json.load(open('$TMPDIR/s8_counts.json')); ra=next(r for r in a['rows'] if r['entry']=='config_1'); rb=b['rows'][-1]; print('sorted serial', ra['ctrl_awaits'], ra['crit_awaits'], '| s8', rb['ctrl_awaits'], rb['crit_awaits'], sorted(v['ctrl_awaits'] for v in rb['lanes'].values()))"
python3 $T/arm_counts.py 18-reconfig-scaling/s8_r18_off_ps1 --vs 18-reconfig-scaling/p1e_r18_off_ps1 --entries config_1 > $TMPDIR/s8_vs.csv; cat $TMPDIR/s8_vs.csv
```

  Expected:
  - Every `SUMMARY ... bad=0`: 8 entries on rung 18, 1 on rung 19. The rung 19 check (exec M7) shows the
    first-run arm really splits, before the device.
  - `config_1`, with `phases` 6/4/6 on every column. The critical-path awaits equal the epochs:

    | build | ctrl_awaits | epochs |
    |---|---|---|
    | k=1 (`p1e`) | 24 | 3 |
    | s2 | 48 | 6 (2+2+2) |
    | s4 | 96 | 12 (4+4+4) |
    | s8 (effective k = 6/4/6, the tiles per column in each phase) | 128 | 16 (6+4+6) |
    | me1 → s4me (merged; phases config 6 and teardown 6) | 16 → 64 | 2 → 8 |

  - PAD 4000: the same counts over its own k=1 build.
  - **The matched pair** (the arm is `s8`, whose effective k is 6/4/6 = tiles per column per phase; `PROBE_SPLIT=6`
    would be byte-identical, since the probe caps at the BDs per column):
    `sorted serial 128 128 | s8 128 16 [16, 16, 16, 16, 16, 16, 16, 16]`. The total awaits
    are equal (128 = 128, one per tile group). Each of the 8 lanes pays 16 = N/n, and the critical path is 16 against
    128.
  - `s8 --vs p1e` on `config_1`, the whole op bundle one lever moves (review round 2 m3): ΔW +104 (the queue
    pushes), ΔMW +104 (one controller-id maskwrite per push), ΔSYNC +104, Δpushes +104, Δctrl_awaits +104,
    Δcp_write_bytes +832, Δenable_epochs +3 (the enable phase becomes 4 epochs, not a defect), Δbd_writes 0,
    Δtransfers 0, Δbusiest_words_sum 0. The split lever moves pushes and awaits at constant BD writes; the sort lever
    (Task B) moves BD blockwrites one for one with its awaits (reqs I-3).

- [ ] **Step 9: Gates** on every dispatched dir (exec I4), `g1_order.py` on the merged arm, and overlaps scoped to
  Task E (exec M4):

```bash
EDIRS="p1e_r18_off_ps0 p1e_r18_off_ps1 s2_r18_off_ps1 s4_r18_off_ps1 s8_r18_off_ps1 s4me_r18_off_ps1 p4k_r18_off_ps0 s1_r18_off_ps1_p4k s2_r18_off_ps1_p4k s4_r18_off_ps1_p4k s8_r18_off_ps1_p4k"
for d in $EDIRS; do bash $TMPDIR/p1_gate.sh 18 $d; done > $TMPDIR/p1e_gates.txt
bash $TMPDIR/p1_gate.sh 19 s2_r19_c2_off_ps1_n1 >> $TMPDIR/p1e_gates.txt
grep -vc 'rc=0' $TMPDIR/p1e_gates.txt; grep -v 'rc=0' $TMPDIR/p1e_gates.txt
for d in $EDIRS s2_r19_c2_off_ps1_n1; do cat $TMPDIR/p1g_${d}_ov.tsv; done | grep -vc '^#'
python3 $TMPDIR/g1_order.py $(ls -d 18-reconfig-scaling/s4me_r18_off_ps1/*.prj) | tail -n 1
```

  Expected:
  - 0 non-`rc=0` lines across the 12 dirs (sync_sat GREEN, deliver PASS, wormhole SAFE, reach PASS).
  - Overlap count 0.
  - `SUMMARY entries_with_data=8 bad=0` from `g1_order.py`. The exec reviewer measured `bad=0` on a scratch `s4me`.
  - sync_sat needs no change: every sub-chain push issues a token and is awaited in its own entry, the M0 waves
    shape (80/80 GREEN, g1 ledger Task 8).
  - A RED keeps the arm off the device; sync_sat is extended only with a planted red/green test pair.
- [ ] **Step 10: Device** (detached). First runs for the change (rung 19, one entry) and for the new size (PAD-4000
  serial, exec M6), then the batch.

```bash
cat > $TMPDIR/p1e_dev.sh <<'SH'
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
F="COLS=8 ROWS=4 NUM=8 METHOD=ctrlpkt CTRL_MCAST=off"
bash $T/c_batch.sh pre s2a || exit 1
bash $T/c_run1.sh 19 s2_r19_c2_off_ps1_n1 "COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=1 PROBE_SPLIT=2" "WARMUP=0 ITERS=1 TIMEOUT=10000" s2a; r1=$?; echo "first r19 exit=$r1"
[ $r1 = 0 ] && { bash $T/c_run1.sh 18 p4k_r18_off_ps0 "$F PAD=4000 PARALLEL=0" "WARMUP=0 ITERS=1 TIMEOUT=10000" s2a; r2=$?; echo "first p4k exit=$r2"; }
bash $T/c_batch.sh post s2a || exit 1
[ "$r1" = 0 ] && [ "$r2" = 0 ] || exit 1
cat > $T/p1e_devrun.txt <<EOF
18 p1e_r18_off_ps0 $F PAD=0 PARALLEL=0 |
18 p1e_r18_off_ps1 $F PAD=0 PARALLEL=1 |
18 s2_r18_off_ps1 $F PAD=0 PARALLEL=1 PROBE_SPLIT=2 |
18 s4_r18_off_ps1 $F PAD=0 PARALLEL=1 PROBE_SPLIT=4 |
18 s8_r18_off_ps1 $F PAD=0 PARALLEL=1 PROBE_SPLIT=8 |
18 s4me_r18_off_ps1 $F PAD=0 PARALLEL=1 MERGE_ENABLE=1 PROBE_SPLIT=4 |
18 p4k_r18_off_ps0 $F PAD=4000 PARALLEL=0 |
18 s1_r18_off_ps1_p4k $F PAD=4000 PARALLEL=1 PROBE_SPLIT=1 |
18 s2_r18_off_ps1_p4k $F PAD=4000 PARALLEL=1 PROBE_SPLIT=2 |
18 s4_r18_off_ps1_p4k $F PAD=4000 PARALLEL=1 PROBE_SPLIT=4 |
18 s8_r18_off_ps1_p4k $F PAD=4000 PARALLEL=1 PROBE_SPLIT=8 |
EOF
bash $T/g1_devbatch.sh $T/p1e_devrun.txt p1e
SH
```

  - Start `bash $TMPDIR/p1e_dev.sh > $TMPDIR/p1e_dev.out 2>&1` detached.
  - Expected: `first r19 exit=0`, `first p4k exit=0`, 11 `PASS`, `post=0`.
  - That is the acceptance "device PASS at 8x4 PAD 0 and one larger PAD" (TK:68), including the matched-await arm
    `s8`.
- [ ] **Step 11: Records.**
  - Rung 18 README section "Split-await probe (T4, a measurement probe)". It records:
    - the definition (all phases) and the lit cases;
    - 76/76 identity;
    - the `p1_split_check` table;
    - the matched pair (128 = 128 total; 16 per lane; 16 vs 128 critical-path);
    - the lever deltas, the gates, the device table.

    Latency is not measured here: it is campaign E6.
  - State that k=8 is 6/4/6 per phase on rung 18, so the series is effectively {1, 2, 4, 6} (reqs m-1).
  - Ledger `## Task E`.
- [ ] **Step 12: Commit** `reconfig: T4 probe -- --ctrlpkt-probe-split-await=k (every phase's column chains in k awaited sub-chains, payload unchanged)`,
  after `pre-commit`.

**Risks.**
- The requirements map marks E "adjacent" to the multicast work (the same emitter as span). The probe skips every
  prefix phase and changes no default build. Tell the user in the task report.
- On designs with uneven columns the per-lane counts differ. `arm_counts --json` reports them, and T6 reads
  `crit_awaits` and the lanes.

---

### Task F: T14 offline: one-shim chained vs column-parallel on one design (builds only)

**Files:** `$R/19-ctrl-multicast-bench/README.md` (a section). Builds only; no code.

**Interfaces:**
- Consumes:
  - rung 19 `CTRL_MCAST=xroute` (`planXroute`, `AIEGenerateColumnControlOverlay.cpp:241-268`, which sources every
    non-lowest-column core from the lowest column's shim, on globally unique ids);
  - `SORT=on` (B), for C3(i)'s sorted serial N (reqs m-5);
  - `arm_counts`.
- Produces: the three T14 arms (D:239: one-shim chained, column-parallel, serial) at `COLS=2` and `COLS=4`, their
  counts, and the COLS=4 id-budget verdict.
- **Merge-enable stays off**, per the requirements map (M:49, M:138). G1 never merges an xroute config, so leaving it
  on would confound the arms.
- **The device run and the G1-vs-xroute question wait for the user** (see "Out of scope").

- [ ] **Step 1: Builds** (rung preamble). COLS=2 reuses the read-only `d1_r19_xroute_ps1`, `d1_r19_c2_off_ps0` and
  `d1_r19_c2_off_ps1` (`COLS=2 NUM=2`, one design) as file references.

```bash
cd 19-ctrl-multicast-bench
make BUILDDIR=t14_r19_c2_off_ps0_sort COLS=2 NUM=2 CTRL_MCAST=off PARALLEL_SHIMS=0 SORT=on all > $TMPDIR/t14_c2_sort.log 2>&1; echo "c2 sort rc=$?"
for a in "xroute_ps1 CTRL_MCAST=xroute PARALLEL_SHIMS=1" "off_ps1 CTRL_MCAST=off PARALLEL_SHIMS=1" "off_ps0 CTRL_MCAST=off PARALLEL_SHIMS=0" "off_ps0_sort CTRL_MCAST=off PARALLEL_SHIMS=0 SORT=on"; do
  set -- $a; n=$1; shift; make BUILDDIR=t14_r19_c4_$n COLS=4 NUM=2 "$@" all > $TMPDIR/t14_c4_$n.log 2>&1; echo "c4 $n rc=$?"; done
grep -h -i 'controller id\|controller-id\|unique' $TMPDIR/t14_c4_xroute_ps1.log | head -n 5
make BUILDDIR=t14_r19_c8_xroute_ps1 COLS=8 NUM=2 CTRL_MCAST=xroute PARALLEL_SHIMS=1 all > $TMPDIR/t14_c8_xroute.log 2>&1; echo "c8 xroute rc=$?"
grep -h -i 'controller id\|controller-id\|unique' $TMPDIR/t14_c8_xroute.log | head -n 5
cd ..
```

  - Expected: `c2 sort rc=0`, and `c4 off_ps1`/`off_ps0`/`off_ps0_sort rc=0`.
  - `c4 xroute_ps1`: either `rc=0` (the id budget fits at COLS=4) or a fail-loud from
    `getGloballyUniqueControllerId`. The first grep lines are recorded verbatim. Either outcome is the result TK:170
    asks to confirm before 10-01.
  - `c8 xroute`: expected to fail loud in `getGloballyUniqueControllerId` (review round 2 I4). Its message, with the
    id count it needed against the ids available, is recorded verbatim as the evidence for D:246's `[verify]` ("about
    25 usable … at least 35"). If it builds, that refutes D:246's "one shim cannot address the array". Either way it
    gets a feed row (Task G) and, if it builds, joins Step 2's census.

- [ ] **Step 2: Counts and the lane census.**

```bash
cat > $TMPDIR/t14_lanes.py <<'PY'
# usage: t14_lanes.py <prj>: for config_1, per lane (shim column), the core tiles (row >= 2) its control pushes write.
import collections, sys
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import sync_model
e = sync_model.load(sys.argv[1], ["config_1"]).runlist[0]
lanes = collections.defaultdict(set)
for x in e.events:
    if isinstance(x, sync_model.Push) and x.control:
        lanes[x.col] |= {(w.col, w.row) for w in x.writes if w.row >= 2}
for c in sorted(lanes):
    print(f"lane {c}: {len(lanes[c])} core tiles {sorted(lanes[c])}")
PY
for d in d1_r19_xroute_ps1 d1_r19_c2_off_ps1 d1_r19_c2_off_ps0 t14_r19_c2_off_ps0_sort t14_r19_c4_xroute_ps1 t14_r19_c4_off_ps1 t14_r19_c4_off_ps0 t14_r19_c4_off_ps0_sort t14_r19_c8_xroute_ps1; do
  [ -d 19-ctrl-multicast-bench/$d ] && ls 19-ctrl-multicast-bench/$d/*.elf > /dev/null 2>&1 || { echo "$d: not built"; continue; }
  python3 $T/arm_counts.py 19-ctrl-multicast-bench/$d --entries config_1 --json $TMPDIR/t14_$d.json > $TMPDIR/t14_$d.csv
  python3 -c "import json; r=json.load(open('$TMPDIR/t14_$d.json'))['rows'][-1]; print('$d', r['transfers'], r['ctrl_awaits'], r['crit_awaits'], r['epochs'], r['busiest_words_sum'], r['max_lane_words'], r['ctrl_bytes'])"
  python3 $TMPDIR/t14_lanes.py $(ls -d 19-ctrl-multicast-bench/$d/*.prj); done > $TMPDIR/t14_counts.txt; cat $TMPDIR/t14_counts.txt
for d in t14_r19_c2_off_ps0_sort t14_r19_c4_xroute_ps1 t14_r19_c4_off_ps1 t14_r19_c4_off_ps0 t14_r19_c4_off_ps0_sort; do [ -d 19-ctrl-multicast-bench/$d ] && bash $TMPDIR/p1_gate.sh 19 $d; done > $TMPDIR/t14_gates.txt; cat $TMPDIR/t14_gates.txt
```

  Expected:
  - `xroute_ps1`: lane 0 writes every core tile, and every other lane writes no core tile. That is the single core
    chain on the source shim (rung 19 README :586-617: "column 1's carries only its shim").
  - `off_ps1`: lane c writes only column c's cores.
  - The serial sorted arm's transfers equal `off_ps1`'s.
  - Every gate line `rc=0`. These gates are recorded for the user's later device run, not used for one here.
  - Recorded, not predicted: the counts per arm (transfers, total and critical-path awaits, epochs, both busiest
    readings, bytes). They are C3's N (serial sorted), the one-shim E, and the column-parallel bytes per lane.
- [ ] **Step 3: Records and commit.**
  - Rung 19 README section "T14 offline: one-shim chained, column-parallel, serial (COLS=2, 4)": the table, the lane
    census, the COLS=4 and COLS=8 id-budget verdicts (the COLS=8 message verbatim), and "device run pending the
    user's decision on G1 and xroute".
  - Ledger `## Task F`.
  - Commit `reconfig: T14 offline -- rung 19 xroute/column/serial counts at COLS=2 and 4 (no device)`, after
    `pre-commit`.

---

### Task G: whole-plan review, and the feed for the paper workspace

- [ ] **Step 1: Review.** A fresh reviewer reads every commit of this plan (`git log 91a4f4147..HEAD`), the ledger and
  the READMEs against this plan. The reviewer confirms:
  - every changed arm's device PASS is in a ledger table;
  - every identity claim matches a file in `$TMPDIR`;
  - no README number lacks its ledger source.

  Findings are fixed and re-reviewed until a round finds none.
- [ ] **Step 2: The feed** (reqs I-4 and the draft-sentence list; controller ruling 4).
  - Append a section "Feed for the paper workspace (P1, 2026-09-2x)" to the workspace vault's
    `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian/3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md`.
  - **Never edit the paper workspace's files.**
  - One row per sentence, with the draft line (r5, obsidian `11f1ec2`), the problem, and the measured replacement
    value with its ledger source. The values marked (A), (B) and (E) are filled from those tasks' ledger sections.

```markdown
## Feed for the paper workspace (P1, 2026-09-2x)

Draft r5 (ctrl-pkt-paper-0 obsidian 11f1ec2). Values from mlir-aie <hash> ($TMPDIR/p1_ledger.md). This vault does not
edit the paper workspace; the paper session applies what it adopts.

| draft line | sentence (abridged) | problem | measured replacement |
|---|---|---|---|
| D:151, D:101, D:49, D:158-159, D:45/52 | "E = 2", "configuration epoch, then enable epoch", "awaits once per chain per batch" | every shim-parallel reconfiguration also drains a teardown epoch | rung 18 8x4 off: 3 epochs (config, enable, teardown), span 4, G1 2; column-parallel 24 total / 3 critical-path awaits per reconfiguration (A) |
| D:63, D:231 | "Await: … each costs c_aw"; "slopes that agree" | total and critical-path awaits differ under the split (per lane), and the two levers move different host ops per await | define A as critical-path awaits; per lever: sort Δawaits = Δbd_writes = Δpushes = −159; split s8 (effective k 6/4/6) ΔW = ΔMW = ΔSYNC = Δpushes = Δawaits = +104, Δcp_write_bytes +832, Δbd_writes 0 (B, E) |
| D:171, D:246 | "k = tiles per column awaits once per tile like sorted serial" | holds with the probe splitting every phase | s8, effective k 6/4/6 (the tiles per column in each phase): 128 total awaits = sorted serial 128; 16 per lane; 16 vs 128 critical-path (E) |
| D:246 | "about 25 usable, while sourcing all 32 cores from one shim needs at least 35 [verify]" | the id ceiling was unconfirmed | rung 19 COLS=8 xroute build: the `getGloballyUniqueControllerId` message verbatim with its id counts, or "builds", which refutes the sentence (F) |
| D:228, D:254 | "k ∈ {1, 2, 4, 8}", "k ∈ {1, 8}" | k = 8 is capped at the tile groups per column | rung 18 series is {1, 2, 4, 6}; label by count or plot against awaits (E) |
| D:229 | "287 to 128 transfers … at nearly identical bytes" | bytes are identical | 287 → 128 transfers and awaits, 68384 B both, payload identical to shim-parallel's, same arm (B) |
| D:248 | "290 of the 322 … each pays one enable await" | one enable await per enabling column per enable epoch | 290 configurations with an enable epoch; 483 enable awaits per token; G1 removes them where proved (A; G1 census) |
| D:209, D:217 | "Per method, … null reconfiguration"; "floor-subtracted, the ratios are …" | only the ctrlpkt data-path floor exists | ctrlpkt floor `_data` on rung 18 (D); per-method null-switch floors not built, so the floor-subtracted ratios vs warm/blockwrites are not computable yet |
| D:219 | Table 3 resets / one-time setup / CP write bytes | now counted per arm | llama shipped: 322 empty-image resets (118,496 B loaded) and 3,315,128 CP write bytes per token; ctrlpkt column-parallel: 0 resets per reconfiguration, overlay load once (rung 18: 4144 B), 865,904 CP write bytes + 6,659,820 control payload bytes per token; rung 20 standalone expand ELFs: 2 empty-image resets per entry (A); the T11 table below |
| D:175 | "{serial, column-parallel} × {multicast off, on} at matched sort" | available | the 2×2 map in rung 18 README (B) |
| D:141 / Fig. 5b | "busiest lane" | two readings | busiest_words_sum (per-epoch maxima, what the barriers enforce) and max_lane_words; both printed (A) |
| M:106-122 (requirements map §4) | G1-stale sentences (D:45, D:66, D:95, D:127, D:104/131, D:374-376) | as listed there | as listed there, with G1's device result |
```

  Below the feed table, copy the T11 reset table from `$TMPDIR/p1_ledger.md` `## Task A` (review round 2 m6; TK:108
  "a table in the lab with op counts per entry and the ELF hashes"). One row per arm: rung 18 ctrlpkt serial and
  shim-parallel, rung 17 write32 and loadpdi, rung 18 warm and blockwrites (wholectx), rung 20 `bw/`, llama
  `ctrlpkt_parallel` and shipped `expand`. Columns: dispatch model, init LOAD_PDIs and devices, init `loadpdi_bytes`,
  per-entry LOAD_PDIs (min-max), per-entry empty (min-max), per-entry op counts by kind (min-max), ELF sha256 (from
  `arm_counts --resets`).

  Commit in the vault worktree (message "ctrl-pkt: P1 feed for the paper workspace"). Also add a dated Progress
  entry and the hub Status, with the mlir-aie hashes. Then merge `main` into the workspace branch and
  `vault-land obsidian ctrl-pkt-reconf-bcast-0`, as the G1 plan's Task 13 does.

---

## Falsifier map

| id | where it is shown red (or measured) |
|---|---|
| FK1 (`auto` changes a build) | lit `ctrlpkt_sort_tiles_flag.mlir` (unset vs `auto`); Task B Step 9 (76 arms) |
| FK1b (`on` changes an already-sorting arm) | Task B Step 9 (5 arms) |
| `on` does not sort | lit `not cmp` and `cmp` vs shim-parallel; Task B Step 10 (287 → 128, payload = shim-parallel) |
| the rename changes content | `ArtifactDiff.test_map_still_reports_a_content_change`; Task C Step 6 |
| run_campaign pipes or loses flags | Task C Step 5 (stub `xrt-smi`, grep) |
| `DATA` unset changes a build or the host command | Task D Step 6 (6 arms; commands against the pre-edit capture) |
| a part entry resolves to no or the wrong device | `DesignDevice.test_part_entry_loads_its_parent_design_device` |
| split k=1 changes emission | lit `diff %t.k0 %t.k1`; Task E Step 8 (76 arms) |
| a probe-enabled prefix phase routed to the split | lit `diff %t.r0 %t.r4` on `prefix_rest_column`, red under the mutation `none_of(...) \|\| clSplitAwait > 1` (Task E Step 7; review round 2 I3); `diff %t.p0 %t.p4` (not sensitive to it). Splitting inside the prefix branch is undetected and harmless (adds drains only) |
| a merged enable ahead of its column's config | lit `ME`; `p1_split_check --merged` on `s4me`; `g1_order.py` |
| the split changes payload, transfers or more than the TXN | Task E Step 8 (`bins=8 other=0`, `p1_split_check` payload) |
| awaits or epochs off the per-phase formula | `p1_split_check.py` (per entry, per k, both PADs, rung 19) |
| the matched pair not matched | Task E Step 8 (s8 total = sorted serial total) |
| schedule merges drained waves | `Artifacts.test_split_waves_are_epochs` |
| arm_counts miscounts | `ArmCounts` (9 tests); Task A Step 5 table and llama totals |
| an incumbent field fabricated | `ArmCounts.test_incumbent_rows` (`n/a`); Task A Step 6 |

## Paper requirement → task → acceptance

| draft (r5) / task-list line | task | acceptance here |
|---|---|---|
| D:219 "Table 3 … resets per reconfiguration; one-time setup; CP write bytes; transfers, awaits, epochs; busiest-lane and total bytes" | A (T5, T11) | every arm incl. warm, blockwrites (wholectx) and llama shipped: resets, init row, `cp_write_bytes`, total and critical-path awaits, epochs, both busiest readings; dispatches per program as a ledger column |
| D:161 "*N* = 128 (sorted) against *E* = ⟨T5⟩, with ⟨T5⟩ KB against ⟨T5⟩ KB on the busiest lane" | A, B | E = 3 (2 under G1); busiest [1873, 12, 252] words; N = 128 on the sorted serial build |
| D:248 "290 of the 322 … each pays one enable await" | A | 290 configurations with an enable epoch; 483 enable awaits per token (feed row) |
| D:229 "*Tile sort* … 287 to 128 transfers" | B | `k1_r18_off_ps0_sort`: 128 transfers, same bytes, device PASS; the D:363 fallback is no longer needed |
| D:175 "{serial, column-parallel} × {multicast off, on} at matched sort" | B | the four arms exist; the map is in the rung 18 README; the 2×2 run is T12 |
| TK:45-48 "arms must be what the paper says they are … the `_par` tag lands on the serial artifact" | C | `_ser`; 6/6 identical under the map; host tag follows; device PASS |
| D:209 "Per method, the same dispatch with a null reconfiguration" | D (partial) | the ctrlpkt data-path floor only, device PASS. D:217's floor-subtracted ratios need per-method null-switch arms (out of scope; feed row) |
| D:228 "each column-parallel chain is cut into *k* ∈ {1, 2, 4, 8} awaited sub-chains over a byte-identical payload" | E | k=1 identical; k ∈ {2, 4, 8}: payload identical, per-phase formula, device PASS at PAD 0 and 4000 |
| D:171, D:246 "with *k* = tiles per column, column-parallel awaits once per tile like sorted serial … *N/n* awaits each" | E | s8, effective k 6/4/6 = tiles per column: 128 total awaits = sorted serial 128; 16 per lane = 128/8; 16 critical-path vs 128 |
| D:246 "one shim cannot address the array" (id ceiling, `[verify]`; TK:170) | F | COLS=8 xroute build: fail-loud message and id counts recorded, or the sentence refuted |
| D:254 "size … crossed with *k* ∈ {1, 8}" | E | PAD 0 and 4000 series built and PASS; the sweep is T12 |
| D:213 "the split-await pair, the PAD step, CP writes at two sizes, and the reset pair" | E, A | the probe; `crit_awaits`, `cp_write_bytes` and resets for the fit (T6) |
| D:239, TK:170 "all three arms use that same design"; "confirm … before 10-01" | F | the three arms at COLS=2 and 4 built and counted; COLS=4 and COLS=8 id budget verdicts; device pending the user |

## Spec coverage (cleanup spec K1)

| spec | task |
|---|---|
| `--ctrlpkt-sort-tiles=auto\|on`, auto = today, default unchanged | B Steps 3-5, 9 |
| a `cl::opt` lit test shows `auto` byte-identical (FK1) | B Step 1 |
| `on` in serial mode changes the payload order; deliver.py matches by construction | B Steps 1, 10 |
| credit upstream #2604 and state the relation | B Interfaces, the option comment, Step 12 |
| no hang class beyond the gate's | B Step 10 gates, Step 11 device |

## Out of scope

| item | reason | needs the user |
|---|---|---|
| T2 dispatch-fair blockwrites fold (P0, due 09-30) | it adds a value to the serialized method contract (`CommandLineOptions.h:45,419-429`), which IRON may pass | **Question for the user:** "Name the dispatch-fair blockwrites method: `--reconfig-method=blockwrites` (per-entry `@empty` reset + full config as CP writes, no shared init)? It is an additive enum value." Due 09-30 (TK:52) |
| T14 device run, and G1 for xroute | xroute is a multicast/overlay mode, and G1 never merges an xroute config (`srcCol != col`) | **Question for the user:** "Run the three T14 arms (Task F builds) on device with merge-enable off, or first extend G1 so that an xroute column's enables ride column 0's stream?" Due before 10-01 (TK:170, fallback D:370) |
| E3p′ arrival probe (P0) | a new probe design (about 0.5 d) | no. Next plan, before the 10-01 abstract |
| T13 net freeze, and T5's counts of rule slots and drains per net (TK:120) | a user decision on the multicast code; the counts follow the freeze | yes (net freeze) |
| T10: the per-token `main:init` state in llama run metadata (TK:103; M:47) | a `20-*/tools/llama_timing.py` field plus llama runs; independent of this plan's rung work | no. Next plan |
| T9 / T9b: rung 20 `METHOD=write32` (M:46) | a rung 20 Makefile knob and 12-class builds; not on this plan's path | no. Next plan |
| E3 poison arms for claim #5 (TK:141) | needs poison-state host code in rung 18 `test.cpp` and a design for "left dirty" | no. Next plan |
| claim #11 folded-enable falsifier (TK:147) | a probe that skips G1's proof; wedge risk on an early core start | yes |
| T6 `critical_path.py`, T7 `select_delivery.py`, T8 regret | offline Python that consumes A and E | no. Next plan, before the campaign |
| T15 / E3s await split by trace | feasibility first: a shim trace competes for channels and ids the overlay pins | no |
| T16 rung 17 incumbent arms | after T2 | with T2 |
| T17 pinning cost (`corpus_sweep --pin`) | independent | no |
| T18 diff-only CP arm | the draft's own fallback (the byte-headroom bound) | no |
| per-method floors (warm, blockwrites, write32) for D:209/D:217 | each needs a null-switch configuration for its own dispatch: a gen.py `--null` design (zero-write or identical config), the whole-context and write32 builds of it, and host runs per method. About 0.5 d and a campaign block | no. Next plan |
| llama cross-column byte share (TK:179) | a follow-up `arm_counts` column; its definition (bytes outside columns 0-1) is llama-specific | no |
| amd-iron llama arms | done: the 3 commits are on the local bare as `ctrl-pkt-reconf-bcast-0-llama` (`cd256e3`); T1's llama part is complete | no |

## Risks (whole plan)

- **Build time:** about 193 builds. B and E each rebuild all 76 arms for identity.
- **Three installs** (Task 0, B, E). Each makes every rung 20 dir a file reference.
- **G1 overlap:** the start gate keeps every P1 step, Task A included, behind G1/M0's work in this worktree.
- **sync_sat on part entries** (D) may surface a gap. D then stops before the device; E does not depend on D.
- **The whole-context `full_elf_config.json`** is assumed to be dumped by rung 18's standalone builds, as the llama
  plain full ELF does. If one is missing, `arm_counts` refuses it (Task A Step 6).

---

## Review round 1

Two reviews of `91a4f4147`; every finding adopted, with the controller's rulings.

| finding | disposition |
|---|---|
| reqs C-1: the matched-await arm had 64 vs 128 awaits | E splits every phase (ruling 1); s8 = 128 = sorted serial; merge-enable and enable-waves interactions defined (compose) |
| reqs I-1: incumbents unreadable | `arm_counts` reads `full_elf_config.json` prjs and N-ELF sets, prefers the main device's TXN, prints `n/a`; wholectx builds and llama shipped in Task A |
| reqs I-2: CP write bytes | `cp_write_bytes` |
| reqs I-3: which await; lever op confound | `ctrl_awaits` and `crit_awaits`; `--vs` deltas; terms in the docstring; Task B/E lever deltas; feed row for D:63 |
| reqs I-4: E = 2 contradicted | feed row (Task G) |
| reqs I-5: enable awaits | `enable_awaits`; llama 483 |
| reqs I-6: busiest readings | `busiest_words_sum` and `max_lane_words` |
| reqs I-7: per-method floors | stated in D and the README; out-of-scope row with what it takes; requirement row marked partial |
| reqs I-8: out-of-scope list; T14 offline | rows added; Task F; T2 and T14 questions stated; amd-iron row updated |
| reqs m-1 … m-8 | series {1, 2, 4, 6} stated (E, feed); waves as the model's unit (E); identical bytes (B, feed); 2×2 map (B); T14 serial sorted (F); dispatches column (A); amd-iron done; s4me and W2 kept |
| exec C1: sequencing against G1 | Task 0 Step 0 start gate; Global Constraints "Start gate" |
| exec I1: installs | three installs; aiecc relink expected |
| exec I2: vacuous prefix falsifier | `prefix_rest_column` diff added |
| exec I3: vacuous cmd-same | pre-edit capture (D Step 1) |
| exec I4: ungated dispatched dirs; g1_order | every dispatched dir gated; `g1_order.py` on s4me |
| exec M1 … M8 | M1 identity filter; M2 stub test, pipes and `AIECC_JOBS`; M3 gate log names; M4 overlap scope; M5 detached device steps; M6 first runs added (C, PAD 4000) or deviations stated (B, D); M7 rung 19 split check with a k=1 NUM=1 reference; M8 `with open`, no `|| exit 1` outside scripts, the lit stderr note, `REQUIRES: peano` kept (suite convention) |

## Review round 2

`.superpowers/sdd/paper-reqs/p1-review-r2.md`, of `3733b30f4`: no Critical, 4 Important, 9 Minor, all folded in.

| finding | disposition |
|---|---|
| I1: the start gate's `pgrep` matches itself | alternatives bracketed (`test[.]exe`, `[x]rt-smi`, `[l]lama_npu`, `[r]econfig_correctness`); measured `no device command` in a quiet shell (Task 0 Step 0) |
| I2: pre-gate Task A edits files G1 Tasks 13-14 commit | simplified: Task A runs after the start gate too; every pre-gate allowance removed (Global Constraints, Task 0, Task A Steps 4-9, Risks), including the llama run (m5) |
| I3: the prefix-guard falsifier is stale | Task E Step 7 prescribes the `none_of(...) \|\| clSplitAwait > 1` mutation, red on `prefix_rest_column`; Review Focus 4 and the falsifier row reworded; the prefix-branch split noted as undetected and harmless |
| I4: D:246's id ceiling | Task F builds COLS=8 xroute (expected fail-loud), records the message and id counts; feed and requirement rows added |
| m1: ancestor check names revision 1 | Step 0 checks the plan file's last commit (`git log -1 --format=%H -- <plan>`) and that the plan file is clean, and ledgers the hash |
| m2: matched-pair label | `s8` labelled effective k = 6/4/6 (tiles per column per phase) wherever the pair is cited; `PROBE_SPLIT=6` noted as byte-identical |
| m3: the split's whole op bundle | Step 8 and the D:63 feed row: ΔW, ΔMW, ΔSYNC, Δpushes, Δawaits +104, Δcp_write_bytes +832, Δenable_epochs +3, Δbd_writes 0, Δbusiest 0 |
| m4: prefix skipping is per phase | Semantics and the option text: on span only the prefix phase stays unsplit (span k=8 26 → 66 awaits) |
| m5: pre-gate llama run | gone with I2 |
| m6: T11 table in the lab | Task G copies the T11 reset table (with sha256) into the vault lab note |
| m7: rung 20 `bw/` as an incumbent case | Task A Step 5: 12 ELFs, `entry_empty=2-2`; Step 6 expects 2 for rung 18 blockwrites |
| m8: T0 double count | the parenthetical dropped |
| m9: one-time setup size | new field `loadpdi_bytes` (PDI file sizes loaded); `init` 4144 B on rung 18; llama shipped 118,496 B; a unit-test assertion; the D:219 feed row |
