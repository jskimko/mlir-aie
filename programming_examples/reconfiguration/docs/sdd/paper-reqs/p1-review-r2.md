# P1 plan review, round 2 (paper requirements and executability)

Plan: `programming_examples/reconfiguration/docs/paper-evidence-plan-p1.md` at `3733b30f4` ("review round 1 folded in").
Paper sources: ctrl-pkt-paper-0 obsidian `11f1ec2` (tasks, draft r5, outline). Reviewer: read-only on tracked files,
no device commands. All scratch work is in `/tmp/claude-1000/p1r2/`. G1/M0 was still running offline llama gates
(`llama_gates.sh` on `build_elf/`) during the review. No device command was running.

**Verdict: no Critical. 4 Important, 9 Minor.** Task E's new all-phase C++ compiles under the build's `-Werror` flags.
Its lit test passes all 16 RUNs, and every invariant and count the plan claims reproduces on real rung 18/19 builds
(below). The Important findings are a start gate that always stops, a pre-gate collision with G1 Task 13's commit, a
stale prefix-guard falsifier, and one cheap paper gap (the D:246 id ceiling).

## What I ran (evidence for the verdict)

**Task E C++ (priority a).** I applied Steps 3-5 verbatim to scratch copies of `AIEXPasses.td`,
`AIECtrlPacketToDma.cpp`, `CommandLineOptions.h`, `IRTransforms.h` and `aiecc.cpp`, then:
- regenerated `AIEXPasses.h.inc` with `mlir-tblgen`;
- compiled `AIECtrlPacketToDma.cpp` with the exact `compile_commands.json` line (`-Werror=sign-compare -Werror=unused
  ...`) and `aiecc.cpp` the same way: rc 0, no warnings;
- relinked scratch `aie-opt` and `aiecc` against a copy of `libAIEXTransforms.a`.

Results:
- **Lit** (`ctrl_pkt_to_dma_split_await.mlir`, extracted from the plan): all 16 RUNs rc 0 (with
  `MLIR_AIE_INSTALL_DIR` set, as lit does). K2, K8, W2 and ME match, and the `k0/k1`, `r0/r4`, `p0/p4` and `s0/s4` diffs
  are empty. The header note is accurate: without `--verify-diagnostics`, aie-opt still prints "expected remark ... was
  not produced" and exits 0.
- **Default path unchanged.** `split-await=1` on `d1_r18_off_ps1`'s `npu_expanded.mlir` equals the recorded
  `ctrlpkt_to_dma.mlir` byte for byte (with debuginfo; only a trailing newline differs). The same holds for
  `merge-enable=true` against `g1_r18_off_ps1`.
- **TLAST / one-BD-one-tile invariant.** For every entry and every column, the concatenated `(offset, len)` BD
  sequence across all pushes is identical to k=1's (`colseq.py`). Measured on:
  - `off` k=2/4/8 (1024 BDs both sides);
  - merged k=4/8;
  - `span` k=8;
  - `column` k=8.

  No BD is split, merged or reordered within its column. The split only inserts drains.
- **BD budget.** Max BDs per chain falls: off 6→3/2/1 (k=2/4/8), merged 10→6/5, column 7→1. Span stays 6, from its
  unsplit prefix phase. The full per-device lowering (materialize chains, substitute allocations,
  `aie-assign-runtime-sequence-bd-ids`, DMA-tasks-to-NPU, dma-to-npu) succeeds at k=2/4/8 and on merged k=4/8.
- **Await and epoch accounting, rung 18 8x4 off.** `config_1` at k=8: 128 pushes, 16 per shim column on all 8 lanes.
  Whole-module await deltas are +192/+576/+832 = 8 entries × (24/72/104), as the plan's 48/96/128 predicts.
- **Scratch aiecc builds** (scratch copies of rungs 18/19 and common.mk with the `PROBE_SPLIT` block):

  | build | sync_sat | deliver | wormhole | reach | overlap | other |
  |---|---|---|---|---|---|---|
  | r18 `s8` (PROBE_SPLIT=8) | GREEN entries=8 | PASS | SAFE | PASS | 0 | `artifact_diff` vs `d1_r18_off_ps1`: `bins=8 other=0` (plus one `elf size` line) |
  | r18 `s4me` (MERGE_ENABLE=1 PROBE_SPLIT=4) | GREEN entries=8 | PASS | SAFE | PASS | 0 | `g1_order.py`: `SUMMARY entries_with_data=8 bad=0` |
  | r19 `COLS=2 NUM=1 PROBE_SPLIT=2` | GREEN entries=1 | PASS | SAFE | PASS (168 flows) | 0 | |

- **The plan's `p1_split_check.py`, run verbatim:**
  - s8 vs `d1_r18_off_ps1`: `phases=[[6]*8,[4]*8,[6]*8] awaits 24->128 epochs 3->16 crit 16 payload=same`,
    `SUMMARY k=8 entries=8 bad=0`.
  - s4me (merged; ref `d1_r18_off_ps1`): `awaits 16->64 epochs 2->8 crit 8 payload=same`, `bad=0`.
  - r19 s2: `awaits 12->18 epochs 3->6 crit 6`, `bad=0`.
- **`arm_counts` on s8:** `ctrl_awaits 128, crit_awaits 16, enable_awaits 32, lanes [16]*8`. So the matched pair is
  128 = sorted serial's 128 (the plan's aie-opt what-if; the sorted build itself needs Task B), 16 per lane = N/n, and
  16 against 128 critical-path.
- **`s8 --vs d1_r18_off_ps1` on config_1:** Δpushes +104, Δctrl_awaits +104, Δbd_writes 0, Δtransfers 0, as the plan
  expects. See m3 for the other columns.
- `Artifacts.test_split_waves_are_epochs` passes on the unchanged `sbx_model` (the plan's Step 2 claim).

**Task A `arm_counts` (priority b).** I extracted `arm_counts.py`, `built()` and `ArmCounts` from the plan into a
scratch copy of `$T`. The copy needs `REPO` pinned in `regmap.py` and `sync_sat.py`, because `REPO` is relative to the
file (see I2).
- `ArmCounts` 9/9 OK, plus `test_split_waves_are_epochs`.
- Acceptance cells reproduced exactly for `d1_r18_off_ps0` (287/287/287/287/32/32/68384, sums 17096/2137),
  `d1_r18_off_ps1` (3/128/24/3/8/1, [1873, 12, 252]), `g1_r18_off_ps1` (2/128/16/2/0/0, [1885, 252]), `d1_r18_span_ps1`
  and `d1_r18_column_ps1`. Pushes are 303/40, matching the `--vs` expectation.
- **Llama TXN override.** `build_elf_c0/expand`'s JSON names `npu_insts_full_elf_op0_RMSNorm_sequence.bin`. The main
  TXN is self-contained: 7675 pushes, against 299 across all the per-op TXNs. `arm_counts` reads the main TXN and gives
  the plan's row: LOADPDI 322, empty 322, cp_write_bytes 3315128, control fields `n/a`.
- **Real multi-ELF plain-full-ELF set:** `20-decode-union/bw/` (12 ELFs + `.prj` with `full_elf_config.json`).
  `SUMMARY elfs=12 entries=12 ctrl_entries=0`, rows labelled `<stem>:<entry>`, all control fields `n/a`. `--resets`
  gives `entry_loadpdi=2-2 entry_empty=2-2`: every standalone expand ELF carries two empty-image resets (see m7).

## Round-1 fixes: did they land?

| round-1 finding | landed? | note |
|---|---|---|
| reqs C-1 (matched pair 64 vs 128) | yes, verified | s8 = 128 total, 16/lane, 16 crit (scratch build) |
| reqs I-1 (incumbents) | yes, verified | llama expand, rung 20 `bw` set, rung 17 w32/lpdi tests |
| reqs I-2 … I-8, m-1 … m-8 | yes | terms, `--vs`, enable_awaits, both busiest readings, floors out of scope, feed rows |
| exec C1 (start gate) | landed, but broken | the `pgrep` line self-matches (I1) |
| exec I1 (installs) | yes | |
| exec I2 (vacuous prefix falsifier) | landed, but the prescribed mutation no longer goes red under revision 2 | I3 |
| exec I3 (pre-edit command capture) | yes | C Step 1, D Step 1 |
| exec I4 (gate every dispatched dir; g1_order) | yes, verified | g1_order `bad=0` on scratch s4me |
| exec M1 … M8 | yes | M7's rung 19 check reproduces |

## Important

**I1. The start gate's `pgrep` always matches itself, so Step 0 always prints "GATE: a device command is running --
stop".**
- Evidence: from the Bash tool, `pgrep -af 'test\.exe|xrt-smi|llama_npu|reconfig_correctness'` returned rc 0 and
  printed the tool's own wrapper (`/bin/bash -c source .../shell-snapshots/... `). The wrapper's argv carries the whole
  command text, and the literal `xrt-smi` in the pattern matches it.
- Effect: the plan cannot start honestly. An executor may "work around" the gate by hand, which defeats it.
- Fix: bracket each alternative so the pattern text cannot match itself:
  `pgrep -af 'test[.]exe|[x]rt-smi|[l]lama_npu|[r]econfig_correctness'`. This also keeps the literal `xrt-smi` out of
  the command, so the device-guard hook never has to judge it. Alternatively, run Step 0 from a script file.

**I2. Task A's pre-gate steps edit tracked files that G1 Tasks 13-14 commit and review in the same worktree.**
- The plan lets Task A's offline steps run before the gate. Those steps edit tracked `$T/test_tools.py` (Step 1) and
  append to `$R/19-ctrl-multicast-bench/README.md` (Step 7).
- G1 Task 13 modifies and commits that same README ("G1 (merge-enable): checker, merge, gates and device"). Its
  `git add` would sweep P1's uncommitted "Per-arm counts" section into G1's records commit, and pre-commit would run
  over it.
- G1 Task 14's whole-branch review would also see P1's uncommitted diffs.
- Fix: before the gate, do Task A in a scratch copy of `$T`. Pin `REPO` in the copy: `regmap.py:15` and its users
  resolve `third_party/aie-rt` relative to the file, and I had to patch that. Land `arm_counts.py`, the `test_tools.py`
  edits and the README section only after Step 0 passes. Alternatively, state that pre-gate Task A touches no tracked
  file and creates only `arm_counts.py`, keeping its tests in `$TMPDIR` until the gate.

**I3. The prefix-guard falsifier is stale for revision 2 (Step 7, Review Focus 4, Falsifier map row "the split applied
to a prefix phase").**
- The plan says that if the reviewer deletes the `none_of(... xcolPrefix)` guard, the `r0/r4` diff "must fail", and
  that `prefix_rest_column` "catches a removed guard".
- In revision 2 that guard is the pre-existing one, now routing to `emitSplit`. Deleting it (condition → `true`) breaks
  the k=0 run the same way as the k=4 run: both lose prefix batching. Measured with a scratch aie-opt:
  `prefix_rest_column` r0 == r4, `prefix_disjoint` p0 == p4. **Not caught.**
- The mutation that does model "the probe acts on a prefix phase" is `if (llvm::none_of(...) || clSplitAwait > 1)`. It
  is caught by `prefix_rest_column` (r0 ≠ r4) but not by `prefix_disjoint`.
- A mutation that splits inside the prefix branch (`emitOne` → `emitSplit` on batches and `after`) is not caught by
  either fixture. It is benign, since it only adds drains and keeps prefix-before-rest.
- Fix:
  - Step 7 prescribes the `|| clSplitAwait > 1` mutation (red on `r0/r4`).
  - Review Focus 4 and the Falsifier row say "a probe-enabled prefix phase routed to the split".
  - Optionally add the batch-internal case as a documented, harmless non-detection.

**I4. D:246's id ceiling is not confirmed. TK:170 asks for it ("confirm the ceiling against source before 10-01").**
- D:246 carries `[verify]`: about 25 usable ids against ≥ 35 needed to source 32 cores from one shim, hence "one shim
  cannot address the array".
- Task F builds xroute at COLS=2 and 4 only. The COLS=4 verdict does not test the full-width claim the draft makes.
- Fix (cheap, offline): in F Step 1, also attempt `make BUILDDIR=t14_r19_c8_xroute_ps1 COLS=8 NUM=2 CTRL_MCAST=xroute
  PARALLEL_SHIMS=1 all`, expecting the `getGloballyUniqueControllerId` fail-loud.
  - Record its id count verbatim as the D:246 evidence.
  - Add a feed row for D:246.
  - If it unexpectedly builds, that refutes the draft sentence, so a row is needed either way.

## Minor

- **m1. The gate's ancestor check names the wrong commit.** Step 0 checks `91a4f4147`, which is revision 1. Check the
  revision being executed (`3733b30f4`, or the revision-3 commit once review round 2 is folded in).
- **m2. The matched-pair arm label.** The arm is `s8`, but its effective k is 6/4/6 (D:171 "k = tiles per column").
  Either build `PROBE_SPLIT=6`, which should be byte-identical to s8 (the probe caps at 6), or label s8 as k_eff = tiles
  per column everywhere the pair is cited. The feed row D:228/D:254 already states the {1, 2, 4, 6} series.
- **m3. Record the whole op bundle the split moves.** `s8 --vs` also shows ΔW +104, ΔMW +104 (the controller-id
  maskwrite per push), ΔSYNC +104, Δcp_write_bytes +832 and Δenable_epochs +3 (the enable phase becomes 4 epochs), with
  Δbusiest_words_sum 0.
  - Put these in Step 8's expected line and the D:63/D:231 feed row. T6 then sees what one extra await costs in CP
    ops, and an `enable_epochs` of 4 is not read as a defect.
  - The sort lever's bundle differs: it moves BD blockwrites too.
- **m4. Prefix skipping is per phase.** On `span` k=8, the prefix phase is unchanged (max chain stays 6), but the enable
  and teardown phases split: config_1 awaits 26→66, epochs 4→9.
  - Correct per the semantics, but the option text and README should say "on span, only the prefix phase stays
    unsplit".
  - No span split arm is built, so nothing is dispatched on this path.
- **m5. The pre-gate llama run.** `arm_counts` on llama `ctrlpkt_parallel` (about 75 s of CPU, Step 5) is allowed
  before the gate, although builds are deferred because they load the CPU during G1 Task 12's latency campaign. Defer
  it with the other post-gate items, or state why one core for 75 s is acceptable.
- **m6. T11's accept wants "a table in the lab with op counts per entry and the ELF hashes".** Task A puts it in the
  ledger, and Task G's vault feed carries only the D:219 row. Copy the T11 table (per arm: init/entry LOAD_PDIs, empty,
  devices, sha256) into the vault entry.
- **m7. Use rung 20 `bw/` as an existing incumbent case.** It is a real N-ELF plain-full-ELF set that `arm_counts`
  reads today, so add it as a pre-gate acceptance case: the wholectx builds wait for the gate, and the only multi-ELF
  unit test uses fold prjs. It also shows standalone expand ELFs carry two empty resets per entry: T11's "second reset
  at the end" question, already answerable for rung 20.
- **m8. Drop a stale parenthetical.** Task 0 Step 1's "(if Task A has already committed, T0 includes its tests)" makes
  E's `T0 + 9 + 2 + 1 + 1` double-count. Task A cannot commit before Task 0 Step 1 (its commit follows its post-gate
  Step 6), so drop it.
- **m9. D:219 "one-time setup".** The init row counts the overlay LOAD_PDI but not its size. `common/sizes.py` already
  reports overlay bytes. Either print the loaded PDI's size per LOAD_PDI, or state in the feed that setup bytes come
  from SIZES.

## Paper-requirement coverage (axis 1), after this round

| requirement | status |
|---|---|
| T4 accept: k=1 identical; payload identical; k× awaits; device PASS at PAD 0 and a larger PAD | k=1 verified; payload identical (verified); k× holds for k=2 and 4, and k=8 caps at 6/4/6 (stated, m2); device steps planned |
| D:171/D:246 matched-await pair | verified offline: 128 = 128, 16/lane, 16 vs 128 |
| T4 "update sbx_model and sync_sat" | not needed: `test_split_waves_are_epochs` passes; sync_sat GREEN on split builds of both rungs |
| T5 accept: rung 18 table, 287/128, 290 llama, incumbents | reproduced (rung 18, llama expand, rung 20 `bw`); fold blockwrites waits for T2 (out of scope, user question stated) |
| T11 | tool ready (`--resets`, sha256); table into the lab (m6) |
| T14 / D:239 | COLS=2/4 offline; full-width ceiling D:246 missing (I4) |
| T3 / D:229 / D:175 | covered (B) |
| D:209/D:217 floors | ctrlpkt only; per-method floors out of scope with a feed row |
