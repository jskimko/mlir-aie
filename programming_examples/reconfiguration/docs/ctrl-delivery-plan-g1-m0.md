<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Delivery cleanup: G1 (the enable-epoch drain) and M0 (the cost of a drain and of an operation) (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:**
- **G1.** An opt-in `--ctrlpkt-merge-enable` removes a configuration's enable epoch (its drain, its pushes and its
  awaits) wherever a new compiler checker proves that every core the configuration enables waits on host-fed data
  before any side effect. It is verified offline and passed on device, rungs first, llama last, and its latency effect
  is measured and reported.
- **M0.** The latency cost of one drain at a fixed operation count, and of one host operation at a fixed number of
  epochs, measured on rung 18 8x4 and rung 17 C=8 with two measurement probes.

**Scope:**
- This plan covers the first kept item of the cleanup spec's revision 5 (G1) and the measurement M0 that runs beside
  every kept item.
- Out of scope, each waiting on its own precondition (vault topic `topic-delivery-overheads`, "Task list
  (2026-09-26)"):
  - V2 (the teardown drain) and V4 (the per-token `main:init`) wait on `sync_sat.py`'s cross-entry extension and on
    attributing the rung 20 12-class timeout. No step here starts either.
  - S2 (span's post-prefix epoch) waits on circuit-mode masters in the hop check.
  - V1 (one wait per epoch) and K1 (the serial tile-sort knob) come later.

**Architecture:**
- **The checker (`aie-ctrlpkt-core-start-check`, new, AIEX).** It runs inside aiecc's input-with-addresses pipeline
  when `--ctrlpkt-merge-enable` is given. It runs after objectFifo lowering and before `AIESCFToControlFlow`, so core
  bodies still hold `scf.for` and `aie.use_lock`, and data movement is still unrouted `aie.flow` / `aie.packet_flow`
  plus `aie.shim_dma_allocation`. For each core it:
  - finds the gating acquire: the first blocking acquire in program order that cannot succeed on the lock's initial
    value (`init < v`);
  - refuses any side effect before it (store, load, call, release, stream or cascade op, `scf.if`,
    `scf.index_switch`), any lock on another tile, and any core whose tile a runtime-sequence host write targets;
  - walks every releaser of the gating lock back to a shim MM2S channel that the runtime sequence drives (through
    S2MM BDs, flows, memtile relays and other proved cores).

  A proved core gets the unit attribute `ctrl_pkt_core_gated`; an unproved one gets a remark that names the reason.
  The attribute survives `patchCoreElfFiles`, which copies every core attribute onto the stub
  (`tools/aiecc/IRTransforms.h:218-219`).
- **The hand-off.**
  - `AIEExpandLoadPdi` generates each configuration's control packets from its config device. There it copies the
    core's proof onto that core's enable packet (the only place the link from packet to core exists,
    `AIEExpandLoadPdi.cpp:139,209`).
  - `AIECtrlPacketDedupMulticast` keeps the proof on a merged enable only if every member's enable had it.
- **The merge (`aie-ctrl-packet-to-dma{merge-enable=true}`).** Per configuration, all or nothing. The enable
  groups are appended to the config groups, so each column's enables ride the tail of its own config chain and the
  enable epoch disappears, only if:
  1. every packet from the first enable on is a core enable carrying the proof;
  2. every config and enable BD is issued from its own column's shim (`srcCol == col`);
  3. no BD carries a cross-column prefix.

  Otherwise the configuration keeps its enable epoch, with a remark. Off and column-multicast configurations can
  merge. A configuration with a cross-column prefix (span's cross-column groups) never does; a span configuration
  whose groups are all single-column has no prefix and may merge (review r2-exec I3). Xroute and array do not merge while any tile's BDs issue from
  another column; an array group with no residual outside its source column passes, and that is safe, because one
  shim's stream then carries both the configuration and the enable. This is the spec's condition (1), enforced on
  the BDs actually emitted. Serial delivery has no phases and is untouched.
- **The M0 probes** are measurement probes, not supported options: hidden aiecc flags, documented as probes.
  - `--ctrlpkt-probe-enable-waves=W` delivers the enable phase's column chains in W drained waves. The same pushes
    and awaits are reordered, so each extra wave adds one drain at an unchanged operation count.
  - `--ctrlpkt-probe-ctrl-id-repeats=K` emits every token-issuing push's controller-id `maskwrite32` K extra times
    (same register, same value). That adds host operations at an unchanged number of epochs and unchanged payload.
- **Rung plumbing.** `common/common.mk` maps `MERGE_ENABLE=1`, `PROBE_WAVES=W` and `PROBE_IDREP=K` to those aiecc
  flags, for rungs 17-20.

**Tech Stack:** C++17 (MLIR passes, aiecc), lit/FileCheck, Python 3 (unittest, the rung 19 tools), GNU make, XRT and
`xrt-smi`.

**Spec:** `programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md`:
- "Revision 5" first: its criterion, the kept list, the preconditions of later plans;
- then "G1";
- "Hardware-safety gate" and its scope table;
- "Constraints", "Verification and measurement", "Falsifiers" (FG1, FG1b).

Parent constraints: `xcol-multicast-spec.md` §5 and §6. The safety gate is `sync_sat.py`: rung 19 `tools/`, rung 19
README "`sync_sat.py` checkpoint".

## Global Constraints

- **Environment.**
  - Every shell starts with `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh`, which sets
    `TMPDIR=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp`. Scratch files go under `$TMPDIR`.
  - The repo is `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie`, branch `ctrl-pkt-reconf-bcast-0`. Paths
    are relative to it unless absolute.
  - `R` = `programming_examples/reconfiguration`; `T` = `$R/19-ctrl-multicast-bench/tools`.
  - The ledger is `$TMPDIR/g1_ledger.md`: every task appends a `## Task N` section with its numbers.
- **Toolchain:** `ninja -C build install > $TMPDIR/g1_ninja_<task>.log 2>&1`. Every build a device step or a
  comparison uses must postdate `install/bin/aie-opt` and `install/bin/aiecc`.
- **Lit suite:** `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
  build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion`. New lit tests
  go under `test/dialect/AIEX`.
- **Tools suite:** `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`.
  It was 160 tests at `2e4b83b90` (rung 19 README); Task 0 re-measures it as T0.
- **Before every commit:** `source $TMPDIR/env.sh; pre-commit run --hook-stage pre-push --files <changed files>`.
  Commit messages are a subject line only, prefixed `reconfig: `, with no AI trailer. Commit when a task is done,
  not per step.
- **Identity is a measurement** (memory "identity is a measurement"; spec "Constraints"):
  - `$T/artifact_diff.py` (or `cmp` of the `.bin` files for llama) lists every build a change touches.
  - Each changed build is explained, gated and device-run. An unexplained change is a defect.
  - A comparison is always the same arm with the same flags, before (`c0_`) and after (`d1_`, `g1_`, `m0_`).
    Never compare against an `off` sibling (memory "oracle reference = same build").
  - Being byte-identical is never a reason to narrow a design.
- **Default off:** without `--ctrlpkt-merge-enable` and the probe flags, every build is byte-identical to its `c0_`
  (spec G1: "Default off: every existing build byte-identical"), measured in Task 6.
- **Device safety** (spec "Hardware-safety gate", parent §5):
  - A predicted hang (`sync_sat.py` RED, or any gate red) means no device run.
  - `sync_sat.py` checks every runlist a device step dispatches first, with the same entries on the same build. Its
    green is necessary, not sufficient.
  - Every device batch is bracketed by `bash $TMPDIR/c_batch.sh pre <tag>` and `post <tag>` (validate to a file, 3
    PASSED; the kernel journal after a cursor; any new amdxdna, TDR or timeout line stops the batch).
  - Never pipe a device command (no `| head`, `grep -m`, `timeout`, `sed` on `xrt-smi`, `test.exe`, `llama_npu.py`
    or `reconfig_correctness.py`). Redirect to a file and filter the file.
  - Never interrupt one either. Interrupting is the known wedge trigger, above all for the validate command. Let
    every device command finish; if one hangs or the device stops responding, stop the plan and tell the user. No
    reboot-window ask is needed; there is no device reset.
- **A device run** is `bash $TMPDIR/c_run1.sh <rung> <dir> "<make flags>" "<run vars>" <tag>`. It does a real
  `make all` that must print no `==>` line, then starts the `./test.exe` command that `make -n run` prints, directly
  in the build dir. Never `make run`.
- **Failures, one rule** (as in `c_run1.sh` and `campaign.py`):
  - These stop the batch with no re-run: a dispatch timeout, a nonzero rc with no completed mismatch, a new driver
    line, validate below 3, or NOT RUN (exit 3). A timeout also stops the plan.
  - Only a completed mismatch (exit 5) gets one re-run: a pass then is INTERMITTENT, a second failure stops.
- **Order:**
  - Within a batch, a design's serial (`ps0`) arm runs before its shim-parallel (`ps1`) arm.
  - Shim-parallel runs only where `wormhole.py` is SAFE and `sync_sat.py` is GREEN.
  - The first run of each change is one entry, with the host `--timeout`.
  - Never llama first: the rung hosts with `--timeout MS` come first.
- **Baselines are read-only.**
  - The 76 `c0_*` rung dirs (`chmod -R a-w`, Plan 1a Task 0) and the six llama `build_elf/<m>` dirs were built at
    mlir-aie `421299b7e`. `lib`, `include` and `tools` are unchanged from there to `2e4b83b90`, and every `c0_` ELF
    postdates the install (checked 2026-09-26; re-checked in Task 0).
  - Never rebuild into a baseline. `c_run1.sh` refuses a `c0_` dir unless `ALLOW_C0=1`, and a planned baseline run
    names it.
- **Builds stay inside the workspace** (P37).
- **Default power mode only.** Never propose, request or run `xrt-smi configure --pmode`.
  - Latency is reported, not gated (memory "refine by reader expectation": a measurement never decides whether an
    item is kept).
  - Protocol: the frozen protocol (rung 17 README "Frozen latency protocol (A0)"; `$TMPDIR/a0_protocol.json`):
    `WARMUP=20 ITERS=30`, `SAMPLES=` per dispatch, q10 per invocation for shim-parallel arms, arms interleaved in a
    seeded shuffle per repetition, paired differences with a bootstrap 95% interval (`$T/lat_stats.py`).
  - Raw samples are persisted and parsed offline (R105).
  - The record states that the clock was not pinned.
- **Flag and toolchain tracking per rung.** Rung 18 has no aiecc flag stamp. Rungs 17, 19 and 20 have `cmp`-guarded
  flag stamps (rung 20: `UFLAGSTAMP`, `20-decode-union/Makefile:76-94`), and rung 20's `union.elf` also depends on the
  aiecc binary (`$(AIECC_BIN)`, `:79,94`). Every rung lists `common/common.mk` as a prerequisite of its designs and
  `test.exe`. Hence:
  - every build with a new flag set goes into a fresh `BUILDDIR` named after that flag set (`d1_`, `g1_`, `m0_<...>`);
  - **after Task 3 edits `common.mk` (and the install changes), a `c0_` dir is a file reference only** (for
    `artifact_diff.py`, `sbx_model`, `sync_sat.py`), never a make or run target: a `make all` there would rebuild. The
    run-time reference arms are the `d1_` dirs, which Task 6 Step 2 proves byte-identical to their `c0_`;
  - **a dir's make flags are its build flags, every time it is named**: a `d1_<name>` arm uses its `g1_arms.txt`
    flags; a `g1_<name>` arm uses its `g1_arms.txt` flags plus `MERGE_ENABLE=1`; an `m0_` arm uses its `m0_arms.txt`
    flags. Otherwise a stamp rewrite fails in a read-only dir (NOT RUN) or rebuilds the wrong design in a writable one;
  - a reinstall after Task 6 makes every rung 20 `d1_`/`g1_`/`m0_` dir stale (via `$(AIECC_BIN)`): rebuild into fresh
    dirs and re-gate them.
- **Done means a device PASS** on every changed arm. Offline gates only admit an arm to the device.

## Budget

- **Builds:**
  - 76 rung arms twice (`d1_` default, `g1_` merge);
  - 24 M0 probe arms;
  - 4 llama builds at about 20 min each (one default-identity, three G1).
- **Disk:** about 170 GB new: 3 llama arms at 42 GB, the transient default-identity arm, and the rung dirs. At least
  200 GB free is checked in Task 0.
- **Device:**
  - Task 9: 4 first runs (`off` and `column`, each `ps0` then `ps1`) plus every changed rung arm (rung 20: 12
    classes per changed arm);
  - Task 10: 3 llama correctness runs;
  - Task 11: 20 probe correctness runs, then 13 × 60 rung 18 and 13 × 60 rung 17 C=8 invocations;
  - Task 12: 4 × 60 rung 18, 4 × 60 rung 20 and 3 × 2 × 10 llama invocations.
- **Every device command runs to completion.** Nothing interrupts, kills or pipes one.

## Review Focus

1. **A configuration where some enables are proved and some are not.** It must keep its whole enable epoch. A
   partial merge removes no drain, and it lets a proved core start while an unproved one's configuration may still
   be landing. Pinned in Task 3 (`merge_partial` case of `ctrl_pkt_to_dma_merge_enable.mlir`).
2. **A column-multicast enable merged from several members, one of them unproved.** The dedup keeps only the
   representative's packet, so the proof must be the AND over members; otherwise the unproved member starts early
   under a proof it never had. Pinned in Task 2 (`dedup_one_member_unproved` in `ctrlpkt_dedup_core_gated.mlir`).
3. **A gating lock whose releaser is a DMA fed by a packet flow** (auto-packetized data, llama and rung 17 both use
   it). The walk must follow `aie.packet_flow` sources, neither refusing ("no source") nor accepting unchecked.
   Pinned in Task 1 (`proved_packet_flow_relay` case).
4. **A loop before the gating acquire whose trip count is not a positive constant.** The loop may not run, so no
   acquire in it dominates what follows: unprovable. Pinned in Task 1 (`unproved_dynamic_loop` case).
5. **A probe build at its null setting** (`PROBE_WAVES=1`, `PROBE_IDREP=0`) must be byte-identical to `c0_`. Otherwise
   the probe changed something besides the variable it sweeps, and M0's slopes would absorb it. Pinned in Task 8
   Step 2.

---

## Files

| file | responsibility | task |
|---|---|---|
| `include/aie/Dialect/AIE/IR/AIEDialect.h` | `kCtrlPktCoreGatedAttr = "ctrl_pkt_core_gated"` | 1 |
| `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td`, `AIEXPasses.h` | the checker pass; `merge-enable` and `enable-waves` on `aie-ctrl-packet-to-dma`; `ctrl-id-repeats` on `aie-dma-to-npu` | 1, 3, 4 |
| `lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp` (new), `CMakeLists.txt` | the checker | 1 |
| `lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp` | the proof copied from a config device's core to its enable packet | 2 |
| `lib/Dialect/AIEX/Transforms/AIECtrlPacketDedupMulticast.cpp` | the proof ANDed over a merged enable's members | 2 |
| `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` | the merge; the enable-waves probe | 3, 4 |
| `lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp` | the controller-id repeat probe | 4 |
| `tools/aiecc/CommandLineOptions.h`, `tools/aiecc/aiecc.cpp`, `tools/aiecc/IRTransforms.h` | `--ctrlpkt-merge-enable`; hidden `--ctrlpkt-probe-enable-waves`, `--ctrlpkt-probe-ctrl-id-repeats` | 3, 4 |
| `$R/common/common.mk` | `MERGE_ENABLE`, `PROBE_WAVES`, `PROBE_IDREP` | 3, 4 |
| `test/dialect/AIEX/ctrlpkt_core_start_check.mlir`, `ctrlpkt_expand_core_gated.mlir`, `ctrlpkt_dedup_core_gated.mlir`, `ctrl_pkt_to_dma_merge_enable.mlir`, `ctrl_pkt_to_dma_enable_waves.mlir`, `dma_to_npu_ctrl_id_repeats.mlir` (new) | lit tests | 1-4 |
| `$T/test_tools.py` | FG1b: a forced cross-shim enable merge on the span fixture is an ORDER hazard | 3 |
| rung 17/18/19/20 READMEs; the cleanup spec (a "G1 and M0 as built" note); vault | records | 13 |

---

### Task 0: baselines, suites and the arm list

**Files:** none tracked. Writes `$TMPDIR/g1_ledger.md` and `$TMPDIR/g1_arms.txt`.

**Interfaces:**
- Consumes:
  - Plan 1a's `$TMPDIR/c1_arms.txt` (76 lines: `<rung> <name> <make flags>`);
  - the `c0_*` dirs;
  - the llama baselines;
  - `$TMPDIR/c_run1.sh`, `$TMPDIR/c_batch.sh`, `$TMPDIR/c_llama_stamp.py`, `$TMPDIR/llama_stamp_<m>.txt`,
    `$TMPDIR/a0_protocol.json`.
- Produces:
  - L0 (lit) and T0 (tools);
  - `$TMPDIR/g1_arms.txt` (a copy of `c1_arms.txt`: the arm list of this plan);
  - `rdir`, the rung-to-dir shell function every later loop defines the same way.

- [ ] **Step 1: State, suites, freshness.**

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
git log --oneline -1; git status --short --untracked-files=no | wc -l
ninja -C build install > $TMPDIR/g1_ninja_t0.log 2>&1; echo rc=$?; grep -c 'Building\|Linking' $TMPDIR/g1_ninja_t0.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion > $TMPDIR/g1_lit_t0.log 2>&1; tail -n 6 $TMPDIR/g1_lit_t0.log
(cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/g1_tools_t0.log 2>&1; tail -n 3 $TMPDIR/g1_tools_t0.log)
git log --oneline 421299b7e..HEAD -- lib include tools | wc -l
R=programming_examples/reconfiguration
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
grep -v '^#' $TMPDIR/c1_arms.txt | while read rung name flags; do
  newest=$(ls -t $R/$(rdir $rung)/c0_$name/*.elf 2>/dev/null | head -n 1)
  [ -n "$newest" ] && [ "$newest" -nt install/bin/aie-opt ] && [ "$newest" -nt install/bin/aiecc ] || echo "STALE-OR-MISSING $rung $name"
done | tee $TMPDIR/g1_t0_fresh.txt | wc -l
for m in ctrlpkt ctrlpkt_column ctrlpkt_span ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do
  [ $TMPDIR/llama_run/build_elf/$m/fused_op.elf -nt install/bin/aiecc ] || echo "LLAMA STALE $m"; done
cp $TMPDIR/c1_arms.txt $TMPDIR/g1_arms.txt; grep -vc '^#' $TMPDIR/g1_arms.txt
df -h /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0 | tail -1
```

  Expected:
  - HEAD is this plan's commit, and 0 tracked files are modified.
  - The ninja install is a no-op (0 `Building`/`Linking` lines).
  - Lit: 0 FAIL; record Total Discovered as L0.
  - Tools: `OK`; record the count as T0 (160 at `2e4b83b90`).
  - 0 commits touch `lib include tools` since `421299b7e`.
  - 0 stale-or-missing baselines, and no `LLAMA STALE` line.
  - 76 arm lines.
  - At least 200 GB free (Task 7 holds three new llama arms at 42 GB each, plus one default-identity arm).
  - Write all of it to `$TMPDIR/g1_ledger.md` under `## Task 0`.

  If a baseline is stale, stop: the `c0_` dirs are no longer the pre-change reference, and the user decides whether
  to rebuild them.

- [ ] **Step 2: Device health, no runs.**
  - Run `xrt-smi validate > $TMPDIR/g1_validate_t0.log 2>&1; grep -ac PASSED $TMPDIR/g1_validate_t0.log`.
  - Expected: 3. Ledger it.

---

### Task 1: the precondition checker (FG1)

**Files:**
- Modify: `include/aie/Dialect/AIE/IR/AIEDialect.h` (next to `kCtrlPktXcolPrefixAttr`, `:64-69`)
- Modify: `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td`, `include/aie/Dialect/AIEX/Transforms/AIEXPasses.h`
- Create: `lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp`; add it to `lib/Dialect/AIEX/Transforms/CMakeLists.txt`
- Test: `test/dialect/AIEX/ctrlpkt_core_start_check.mlir`

**Interfaces:**
- Produces:
  - `AIE::kCtrlPktCoreGatedAttr` (`"ctrl_pkt_core_gated"`), a unit attribute on `aie.core` meaning "proved";
  - the pass `aie-ctrlpkt-core-start-check` (on `AIE::DeviceOp`) and `xilinx::AIEX::createAIECtrlPktCoreStartCheckPass()`;
  - on each unproved core, a remark `ctrl-pkt merge-enable: core (C, R) not proved gated: <reason>`.

**The rule** (spec G1, "Precondition" and "Decidability"; each clause is one check below):
- *Gating acquire.* The first acquire, walking the core body in program order, that cannot succeed on the lock's
  initial value.
  - An acquire (`AcquireGreaterEqual v` or acquire-equal `Acquire v`) gates only when `init < v`. With
    `init >= v`, a decrementing acquire elsewhere can bring the value to `v` with no release at all, so
    acquire-equal on `init > v` is not a gate (review r1-safety I2).
  - `init` is the lock's `init` attribute. If there is none, a lock on a tile that has a core counts as 0, because
    the configuration's `initLocks` zeroes the locks of tiles with a core (`lib/Targets/AIERT.cpp:681-711`, the
    `!isShimTile() && getCoreOp()` guard at `:684`). Any other lock with no init is unknown, and unknown is
    unprovable.
  - The value must be a constant.
  - A non-blocking acquire (`blocking = NonBlocking`) does not wait, so it is refused.
- *Program order.* The walk goes through the body's top-level ops.
  - It enters an `scf.for` only when its lower and upper bounds are constant ops with `lb < ub` (the body runs at
    least once).
  - Allowed before the gating acquire:
    - ops with no memory effect and no region (index math, constants);
    - non-gating acquires on a lock on the core's own tile.
  - Anything else is unprovable: a store or load, a call (external kernels included), a release, a stream or
    cascade op, `scf.if`, `scf.index_switch`, any other region op, or reaching the end of the body.
  - A core given as `elf_file` is unprovable.
- *Own tile.* Every lock the core acquires up to and including the gating one is on the core's own tile (review
  r1-safety I1). A neighbour tile's lock init is written by that tile's own packets. Those share the chain with
  the core's enable, but arrival at two different tiles is not ordered, and the self-clear teardown does not reset
  locks, so the neighbour lock could still hold the previous configuration's value.
- *No host write to the core's tile.* A core whose tile a runtime-sequence `aiex.npu.write32`, `maskwrite32` or
  `blockwrite` addresses (by `column`/`row` attributes, or through a buffer symbol on that tile), or whose gating
  lock an `aiex.set_lock` writes, is unprovable in this plan. Host MMIO and stream packets are unordered on
  hardware. The llama `op9_Softmax` RTP locks are this case; see Task 7 Step 4.
- *Host-fed release.* Every releaser of the gating lock must be host-fed:
  - A core releaser: that core is itself proved (recursively; a cycle is unprovable).
  - An S2MM BD releaser completes only when data arrives. So every source of that (tile, DMA channel) must be
    host-fed, where the sources are `aie.flow` with a DMA destination and `aie.packet_flow` destinations:
    - A shim source is host-fed if an `aie.shim_dma_allocation` names that (shim, MM2S, channel), so the runtime
      sequence drives it, and that shim has no static `aie.shim_dma`.
    - A memtile or tile MM2S source is host-fed if every BD on that channel is host-fed.
  - An MM2S BD (as a releaser, or as a source) runs only after its acquire. So its first acquire must be enabled
    (`acq_en`), be on the BD's own tile, gate, and have a host-fed lock (recursively).
    - A BD's own-tile lock init and its channel start are in that tile's own configuration, in stream order. So a
      relay DMA in another column cannot start before its lock init lands, even with that column's configuration
      still in flight.
  - No releaser at all is unprovable.

"Issued after the delivery epochs" holds by construction in the lowering. `AIECtrlPacketToDma` clones the
application ops (the data pushes) after the config phase, and that is unchanged by the merge (`:747-776`). Task 6
checks it on every changed build.

- [ ] **Step 1: The attribute and the pass definition.**

  In `AIEDialect.h`, after `kCtrlPktXcolPrefixAttr`:

```cpp
// kCtrlPktCoreGatedAttr: set by aie-ctrlpkt-core-start-check on an aie.core it
// proves waits on host-fed data before any side effect (G1's precondition), and
// copied by aie-expand-load-pdi onto that core's enable control packet;
// aie-ctrl-packet-to-dma{merge-enable} merges a configuration's enables into its
// config chains only when every enable carries it.
constexpr llvm::StringLiteral kCtrlPktCoreGatedAttr = "ctrl_pkt_core_gated";
```

  In `AIEXPasses.td`, after `AIECtrlPacketDedupMulticast`:

```
def AIECtrlPktCoreStartCheck
    : Pass<"aie-ctrlpkt-core-start-check", "AIE::DeviceOp"> {
  let summary = "Prove each core waits on host-fed data before any side effect "
                "(the precondition of --ctrlpkt-merge-enable)";
  let description = [{
    Runs after objectFifo lowering and before SCF-to-CF, under
    --ctrlpkt-merge-enable. For each aie.core: the gating acquire is the first
    blocking acquire in program order whose value exceeds the lock's initial
    value; nothing with a memory effect, no release, call or region op other
    than an scf.for with constant bounds lb < ub may precede it; every lock
    acquired up to it is on the core's own tile; no runtime-sequence host write
    targets the core's tile; and every releaser of the gating lock is host-fed:
    a proved core, an S2MM BD whose channel's every flow source is a
    runtime-driven shim MM2S channel or a host-fed MM2S channel, or an MM2S BD
    whose enabled own-tile acquire gates on a host-fed lock. A lock a runtime
    sequence sets with aiex.set_lock is not host-fed here. A proved core gets
    the unit attribute `ctrl_pkt_core_gated`; an unproved one gets a remark
    naming the reason.
  }];
  let constructor = "xilinx::AIEX::createAIECtrlPktCoreStartCheckPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}
```

  In `AIEXPasses.h`, beside the other constructors:

```cpp
std::unique_ptr<mlir::OperationPass<AIE::DeviceOp>>
createAIECtrlPktCoreStartCheckPass();
```

- [ ] **Step 2: Write the failing lit test.**
  - Every case is one `aie.device(npu2)`, split by `// -----`.
  - Build each case from the shape of rung 18's `input_with_addresses.mlir` (config 1, col 0: memtile relay, core
    `%core_0_2`, `aie.mem`), with the core body in `scf` form (the pass runs before SCF-to-CF).
  - The first case is written out in full; each later case says what differs from it.
  - An implementer who finds a case rejected by an IR verifier (not by the checker) adjusts only the scaffolding
    (for FG1-c, the neighbour-column direction to one `isLegalMemAffinity` accepts, `AIETargetModel.cpp:822-836`),
    never the property under test.

```mlir
// RUN: aie-opt --aie-ctrlpkt-core-start-check --split-input-file --verify-diagnostics %s | FileCheck %s

// proved_memtile_relay: shim MM2S 1 (runtime-driven) -> memtile S2MM 0 -> memtile MM2S 0 -> tile S2MM 0; the core's
// first acquire is on the consumer lock (init 0), then a producer acquire, then the store.
// CHECK-LABEL: @proved_memtile_relay
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_memtile_relay {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}
```

  The later cases, each a copy of `proved_memtile_relay` with only the listed change:

  | case | change | expected |
  |---|---|---|
  | `proved_cross_column_feed` | shim and memtile in column 1 (`aie.tile(1, 0)`, `aie.tile(1, 1)`), core in column 0 (the rung 20 / llama GEMV relay shape) | `{ctrl_pkt_core_gated}` |
  | `proved_packet_flow_relay` | the shim→memtile leg is `aie.packet_flow(0) { aie.packet_source<%shim, DMA : 1> aie.packet_dest<%mt, DMA : 0> }` and the allocation is `aie.shim_dma_allocation @in(%shim, MM2S, 1, <pkt_type = 0, pkt_id = 0>)` (Review Focus 3) | `{ctrl_pkt_core_gated}` |
  | `proved_producer_core` | a second core on `aie.tile(0, 3)` is gated like the first (its own feed on another channel) and releases a lock `%x` on the consumer's tile (0,2) (init 0; a core may release its south neighbour's lock, `AIETargetModel.cpp:834`), which the first core acquires first instead of `%icons`: the core-to-core shape, with the gate on the consumer's own tile (review r2-safety I1) | both cores `{ctrl_pkt_core_gated}` |
  | FG1-a `unproved_store_first` | `memref.store` moved before the first acquire | `expected-remark {{core (0, 2) not proved gated: a side effect before the gating acquire: memref.store}}` |
  | FG1-b `unproved_produce_first_store` | the first acquire is `%oprod` (init 1, acquire ≥ 1: does not gate), then the store, then `%icons` | `expected-remark {{a side effect before the gating acquire: memref.store}}` |
  | FG1-c `unproved_neighbour_column_lock` | the core on `aie.tile(1, 2)` acquires first a lock on `aie.tile(0, 2)` (init 0) released by tile (0,2)'s S2MM BD | `expected-remark {{core (1, 2) not proved gated: a lock on another tile}}` |
  | `unproved_same_column_other_tile_lock` (review r1-safety I1) | the core on `aie.tile(0, 3)` acquires first a lock on `aie.tile(0, 2)` (init 0) released by tile (0,2)'s S2MM BD fed from the shim | `expected-remark {{core (0, 3) not proved gated: a lock on another tile}}` |
  | `unproved_acquire_equal_init_above` (review r1-safety I2) | the first acquire is `aie.use_lock(%iprod, Acquire, %c1_i32)` on `%iprod` (init 1, so `init < v` fails: not a gate), then the store | `expected-remark {{a side effect before the gating acquire: memref.store}}` |
  | `unproved_nonblocking` | the first acquire carries `NonBlocking` (`aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32, NonBlocking)`) | `expected-remark {{a non-blocking acquire}}` |
  | `unproved_host_write32` | the runtime sequence holds `%a = arith.constant 1024 : i32`, `%v = arith.constant 0 : i32`, `aiex.npu.write32(%a, %v) {column = 0 : i32, row = 2 : i32} : i32, i32` (a host write to the core's tile; this tree's spelling, review r2-exec M2) | `expected-remark {{a host MMIO write to the core's tile}}` |
  | `unproved_bd_acq_disabled` | the memtile MM2S BD's acquire carries `{acq_en = false}` | `expected-remark {{a BD acquire that does not wait}}` |
  | FG1-d `unproved_ungated_producer_core` | as `proved_producer_core`, but the producer core stores before its first acquire | the producer: `expected-remark {{core (0, 3) not proved gated: a side effect}}`; the consumer: `expected-remark {{core (0, 2) not proved gated: released by core (0, 3), not proved}}` |
  | `unproved_host_set_lock` | the runtime sequence `aie.runtime_sequence @seq() { aiex.set_lock(%icons, 1) }` also sets the gating lock, with no other host op | `expected-remark {{released by a host set_lock (runtime parameter)}}` |
  | `unproved_call_first` | `func.func private @k(memref<4xi32>)` declared in the device and `func.call @k(%ob)` before the first acquire (rung 17's `zero_i32` shape) | `expected-remark {{a side effect before the gating acquire: func.call}}` |
  | `unproved_dynamic_loop` | two sub-cases: the `scf.for` upper bound is `%ub = arith.addi %c4, %c0 : index` (effect-free, allowed before the loop, but not a constant op: `getConstantIntValue` does not fold it), and a zero-trip `scf.for %i = %c1 to %c0` (Review Focus 4) | both: `expected-remark {{a loop that may not run before the gating acquire}}` |
  | `unproved_static_shim` | an `aie.shim_dma(%shim) { ... }` region added on the shim (a statically configured MM2S) | `expected-remark {{a shim MM2S channel the runtime sequence does not drive}}` |

  Each unproved case also carries `// CHECK-NOT: ctrl_pkt_core_gated` for its core, and the test runs
  `--verify-diagnostics`, so a missing remark fails.
  - The checker emits its remark at the `aie.core` op. So the annotation is `// expected-remark @below {{...}}` on
    the line just before `%core = aie.core(...)`, per core.
  - **If the checker rejects a case for a reason other than the property that case tests, stop and report it.
    Never relax a checker rule to make a test pass** (review r2-safety I1): the rules are the safety argument.
  - Use each op's printed syntax from an existing test (`grep -rn 'aiex.npu.write32\|acq_en' test/`) for the host
    write and `acq_en` cases; the property is what is fixed, not the literal spelling.

- [ ] **Step 3: Run it to confirm it fails.** Do not rebuild after Step 1 (a `.td` constructor with no definition
  fails to link). Run `lit -v build/test/dialect/AIEX/ctrlpkt_core_start_check.mlir` against the existing build.
  Expected: FAIL, with aie-opt's `Unknown command line argument '--aie-ctrlpkt-core-start-check'`.

- [ ] **Step 4: Write the pass.** `lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp`:

```cpp
//===- AIECtrlPktCoreStartCheck.cpp ----------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// The precondition of --ctrlpkt-merge-enable (cleanup spec, G1): a core may be
// enabled at the tail of its own column's config chain, before the other
// columns' configurations have drained, only if it cannot do anything before
// host-fed data reaches it, and that data is issued after every delivery
// epoch. This pass proves it per core and marks a proved core
// `ctrl_pkt_core_gated`; aie-expand-load-pdi carries the mark to the core's
// enable packet and aie-ctrl-packet-to-dma merges only fully marked
// configurations.
//
//===----------------------------------------------------------------------===//

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIE/IR/AIETargetModel.h"
#include "aie/Dialect/AIEX/IR/AIEXDialect.h"
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h"

#include "mlir/Dialect/Arith/IR/Arith.h"
#include "mlir/Dialect/SCF/IR/SCF.h"
#include "mlir/Dialect/Utils/StaticValueUtils.h"
#include "mlir/Interfaces/SideEffectInterfaces.h"
#include "mlir/Pass/Pass.h"

#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/DenseSet.h"
#include "llvm/Support/FormatVariadic.h"

#include <map>
#include <optional>
#include <set>
#include <string>

namespace xilinx::AIEX {
#define GEN_PASS_DEF_AIECTRLPKTCORESTARTCHECK
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h.inc"
} // namespace xilinx::AIEX

using namespace mlir;
using namespace xilinx;
using namespace xilinx::AIE;

namespace {

// std::nullopt: proved; otherwise the reason it is not.
using Verdict = std::optional<std::string>;

struct Checker {
  DeviceOp device;
  const AIETargetModel &tm;

  DenseMap<Value, SmallVector<UseLockOp>> releases; // every Release of a lock
  DenseSet<Value> hostSet;                          // locks an aiex.set_lock writes
  // (tile, MM2S?, channel) -> the BD blocks of that channel's chains.
  std::map<std::tuple<Operation *, bool, int>, SmallVector<Block *>> chanBlocks;
  DenseMap<Block *, std::pair<bool, int>> blockChan; // BD block -> (MM2S?, channel)
  // (tile, S2MM channel) -> sources (tile, MM2S channel); a null tile is a
  // non-DMA source port.
  std::map<std::pair<Operation *, int>,
           SmallVector<std::pair<Operation *, int>>>
      dmaSources;
  std::set<std::pair<Operation *, int>> hostMM2S; // runtime-driven shim MM2S
  DenseSet<Operation *> staticShims;              // shims with an aie.shim_dma
  std::set<std::pair<int, int>> hostTiles; // tiles a runtime-sequence MMIO write targets
  std::string hostUnresolved; // why a host op's target is unknown ("" if none)

  DenseMap<Operation *, Verdict> coreMemo;
  DenseMap<Value, Verdict> lockMemo;
  DenseSet<Operation *> coreBusy;
  DenseSet<Value> lockBusy;

  void collect() {
    device.walk([&](UseLockOp u) {
      if (u.release())
        releases[u.getLock()].push_back(u);
    });
    device.walk([&](AIEX::SetLockOp s) { hostSet.insert(s.getLock()); });
    device.walk([&](Operation *op) {
      if (!isa<AIEX::NpuWrite32Op, AIEX::NpuMaskWrite32Op, AIEX::NpuBlockWriteOp>(op))
        return;
      std::optional<int> col, row;
      if (auto c = op->getAttrOfType<IntegerAttr>("column"))
        col = c.getInt();
      if (auto r = op->getAttrOfType<IntegerAttr>("row"))
        row = r.getInt();
      if (auto b = op->getAttrOfType<FlatSymbolRefAttr>("buffer"))
        if (auto buf = device.lookupSymbol<BufferOp>(b.getValue())) {
          col = buf.getTileOp().getCol();
          row = buf.getTileOp().getRow();
        }
      if (col && row)
        hostTiles.insert({*col, *row});
      else
        hostUnresolved = "a host MMIO write not resolved to a tile";
    });
    // Any other runtime-sequence op that can touch device state and is not a
    // data-movement op is outside the model: refuse the device's cores.
    device.walk([&](RuntimeSequenceOp seq) {
      for (Operation &op : seq.getBody().front())
        if (!isa<AIEX::NpuWrite32Op, AIEX::NpuMaskWrite32Op,
                 AIEX::NpuBlockWriteOp, AIEX::SetLockOp,
                 AIEX::DMAConfigureTaskForOp, AIEX::DMAStartTaskOp,
                 AIEX::DMAAwaitTaskOp, AIEX::DMAFreeTaskOp,
                 AIEX::NpuDmaMemcpyNdOp, AIEX::NpuDmaWaitOp, AIEX::NpuSyncOp,
                 AIEX::NpuLoadPdiOp>(op) &&
            !isMemoryEffectFree(&op) && hostUnresolved.empty())
          hostUnresolved = llvm::formatv("an unmodelled runtime-sequence op: {0}",
                                         op.getName().getStringRef())
                               .str();
    });
    device.walk([&](ShimDMAOp s) { staticShims.insert(s.getTile().getDefiningOp()); });
    auto chains = [&](Operation *dma, Operation *tile) {
      dma->walk([&](DMAStartOp s) {
        bool mm2s = s.isSend();
        int ch = s.getChannelIndex();
        SmallVector<Block *> work{s.getDest()};
        DenseSet<Block *> seen;
        while (!work.empty()) {
          Block *b = work.pop_back_val();
          if (!seen.insert(b).second)
            continue;
          chanBlocks[{tile, mm2s, ch}].push_back(b);
          blockChan[b] = {mm2s, ch};
          if (auto nb = dyn_cast<NextBDOp>(b->getTerminator()))
            work.push_back(nb.getDest());
        }
      });
    };
    device.walk([&](MemOp m) { chains(m, m.getTile().getDefiningOp()); });
    device.walk([&](MemTileDMAOp m) { chains(m, m.getTile().getDefiningOp()); });
    device.walk([&](FlowOp f) {
      if (f.getDestBundle() != WireBundle::DMA)
        return;
      Operation *src = f.getSourceBundle() == WireBundle::DMA
                           ? f.getSource().getDefiningOp()
                           : nullptr;
      dmaSources[{f.getDest().getDefiningOp(), (int)f.getDestChannel()}]
          .push_back({src, (int)f.getSourceChannel()});
    });
    device.walk([&](PacketFlowOp p) {
      SmallVector<std::pair<Operation *, int>> srcs;
      for (auto s : p.getOps<PacketSourceOp>())
        srcs.push_back({s.getBundle() == WireBundle::DMA
                            ? s.getTile().getDefiningOp()
                            : nullptr,
                        (int)s.getChannel()});
      for (auto d : p.getOps<PacketDestOp>())
        if (d.getBundle() == WireBundle::DMA)
          for (auto s : srcs)
            dmaSources[{d.getTile().getDefiningOp(), (int)d.getChannel()}]
                .push_back(s);
    });
    device.walk([&](ShimDMAAllocationOp a) {
      if (a.getChannelDir() == DMAChannelDir::MM2S)
        hostMM2S.insert({a.getTile().getDefiningOp(), (int)a.getChannelIndex()});
    });
  }

  static std::optional<int> constant(UseLockOp u) {
    if (auto c = u.getValue().getDefiningOp<arith::ConstantOp>())
      if (auto i = dyn_cast<IntegerAttr>(c.getValue()))
        return (int)i.getInt();
    return std::nullopt;
  }

  // Whether an acquire cannot succeed on the lock's initial value (init < v:
  // with init >= v a decrementing acquire elsewhere can reach v with no
  // release); nullopt if the value or the initial value is unknown.
  std::optional<bool> gates(UseLockOp u) {
    std::optional<int> v = constant(u);
    LockOp l = u.getLockOp();
    TileOp t = l.getTileOp();
    std::optional<int> init;
    if (auto i = l.getInit())
      init = *i;
    else if (!t.isShimTile() && t.getCoreOp())
      init = 0; // initLocks zeroes the locks of tiles with a core (AIERT.cpp:684)
    if (!v || !init)
      return std::nullopt;
    return *init < *v;
  }

  static bool nonBlocking(UseLockOp u) {
    return u.getBlocking() && *u.getBlocking() == LockBlocking::NonBlocking;
  }

  // Walk one block in program order until the gating acquire (sets `gate`).
  Verdict walk(Block &b, Operation *tile, UseLockOp &gate) {
    for (Operation &op : b) {
      if (auto u = dyn_cast<UseLockOp>(op)) {
        if (u.release())
          return std::string("a release before the gating acquire");
        if (u.getLockOp().getTileOp().getOperation() != tile)
          return std::string("a lock on another tile");
        if (nonBlocking(u))
          return std::string("a non-blocking acquire");
        std::optional<bool> g = gates(u);
        if (!g)
          return std::string("a lock value or initial value that is not a constant");
        if (*g) {
          gate = u;
          return std::nullopt;
        }
        continue; // a non-gating acquire of an own-tile lock
      }
      if (auto f = dyn_cast<scf::ForOp>(op)) {
        std::optional<int64_t> lb = getConstantIntValue(f.getLowerBound());
        std::optional<int64_t> ub = getConstantIntValue(f.getUpperBound());
        if (!lb || !ub || *lb >= *ub)
          return std::string("a loop that may not run before the gating acquire");
        return walk(*f.getBody(), tile, gate);
      }
      if (op.hasTrait<OpTrait::IsTerminator>())
        break;
      if (op.getNumRegions() == 0 && isMemoryEffectFree(&op))
        continue;
      return llvm::formatv("a side effect before the gating acquire: {0}",
                           op.getName().getStringRef())
          .str();
    }
    return std::string("no gating acquire");
  }

  Verdict coreProved(CoreOp core) {
    Operation *key = core.getOperation();
    if (auto it = coreMemo.find(key); it != coreMemo.end())
      return it->second;
    if (!coreBusy.insert(key).second)
      return std::string("a cycle through a core");
    Verdict v;
    UseLockOp gate;
    TileOp t = core.getTileOp();
    if (core.getElfFile())
      v = std::string("a core given as elf_file");
    else if (!hostUnresolved.empty())
      v = hostUnresolved;
    else if (hostTiles.count({t.getCol(), t.getRow()}))
      v = std::string("a host MMIO write to the core's tile");
    else if ((v = walk(core.getBody().front(), t.getOperation(), gate)))
      ;
    else
      v = lockFed(gate.getLock());
    coreBusy.erase(key);
    return coreMemo[key] = v;
  }

  // An MM2S BD runs only after its acquire, which must be enabled, on the BD's
  // own tile (its init and the channel start land in that tile's stream order),
  // and gate on a host-fed lock.
  Verdict bdFed(Block *b) {
    Operation *tile = b->getParentOp()->getOperand(0).getDefiningOp();
    for (UseLockOp u : b->getOps<UseLockOp>())
      if (u.acquire() || u.acquireGE()) {
        if (!u.getAcqEn() || nonBlocking(u))
          return std::string("a BD acquire that does not wait");
        if (u.getLockOp().getTileOp().getOperation() != tile)
          return std::string("a BD acquire of another tile's lock");
        TileOp bt = cast<TileOp>(tile);
        if (hostTiles.count({bt.getCol(), bt.getRow()}))
          return std::string("a host MMIO write to a relay DMA's tile");
        std::optional<bool> g = gates(u);
        if (!g || !*g)
          return std::string("a BD whose acquire does not wait");
        return lockFed(u.getLock());
      }
    return std::string("a BD with no acquire");
  }

  // An S2MM BD completes only when data arrives on its channel.
  Verdict s2mmFed(Operation *tile, int ch) {
    auto it = dmaSources.find({tile, ch});
    if (it == dmaSources.end() || it->second.empty())
      return std::string("an S2MM channel no flow feeds");
    for (auto [src, sch] : it->second) {
      if (!src)
        return std::string("an S2MM channel fed from a non-DMA port");
      if (cast<TileOp>(src).isShimTile()) {
        if (!hostMM2S.count({src, sch}) || staticShims.contains(src))
          return std::string("a shim MM2S channel the runtime sequence does not drive");
        continue;
      }
      auto cb = chanBlocks.find({src, true, sch});
      if (cb == chanBlocks.end())
        return std::string("an MM2S source channel with no BD chain");
      for (Block *b : cb->second)
        if (Verdict v = bdFed(b))
          return v;
    }
    return std::nullopt;
  }

  Verdict lockFed(Value lock) {
    if (auto it = lockMemo.find(lock); it != lockMemo.end())
      return it->second;
    if (!lockBusy.insert(lock).second)
      return std::string("a cycle through a lock");
    Verdict v = lockFedImpl(lock);
    lockBusy.erase(lock);
    return lockMemo[lock] = v;
  }

  Verdict lockFedImpl(Value lock) {
    if (hostSet.contains(lock))
      return std::string("released by a host set_lock (runtime parameter)");
    auto it = releases.find(lock);
    if (it == releases.end())
      return std::string("no releaser");
    for (UseLockOp r : it->second) {
      if (auto c = r->getParentOfType<CoreOp>()) {
        if (Verdict v = coreProved(c)) {
          TileOp t = c.getTileOp();
          return llvm::formatv("released by core ({0}, {1}), not proved",
                               t.getCol(), t.getRow())
              .str();
        }
        continue;
      }
      auto bc = blockChan.find(r->getBlock());
      if (bc == blockChan.end())
        return std::string("a releaser outside a core or a DMA BD chain");
      Operation *dma = r->getParentOp();
      Operation *tile = dma->getOperand(0).getDefiningOp();
      Verdict v = bc->second.first ? bdFed(r->getBlock())
                                   : s2mmFed(tile, bc->second.second);
      if (v)
        return v;
    }
    return std::nullopt;
  }
};

struct AIECtrlPktCoreStartCheckPass
    : xilinx::AIEX::impl::AIECtrlPktCoreStartCheckBase<
          AIECtrlPktCoreStartCheckPass> {
  void runOnOperation() override {
    DeviceOp device = getOperation();
    Checker c{device, device.getTargetModel()};
    c.collect();
    device.walk([&](CoreOp core) {
      TileOp t = core.getTileOp();
      if (Verdict v = c.coreProved(core)) {
        core->removeAttr(kCtrlPktCoreGatedAttr);
        core.emitRemark() << "ctrl-pkt merge-enable: core (" << t.getCol()
                          << ", " << t.getRow() << ") not proved gated: " << *v;
      } else {
        core->setAttr(kCtrlPktCoreGatedAttr, UnitAttr::get(&getContext()));
      }
    });
  }
};

} // namespace

std::unique_ptr<OperationPass<DeviceOp>>
xilinx::AIEX::createAIECtrlPktCoreStartCheckPass() {
  return std::make_unique<AIECtrlPktCoreStartCheckPass>();
}
```

  Notes for the implementer:
  - **Accessor names** are from `AIEOps.td` and `AIEX.td` at `2e4b83b90`: `FlowOp` source/dest/bundle/channel,
    `PacketSourceOp`/`PacketDestOp` tile/bundle/channel, `DMAStartOp::isSend/getChannelIndex/getDest`,
    `ShimDMAAllocationOp` tile/channel_dir/channel_index, `SetLockOp::getLock`, `UseLockOp::getLockOp`, the
    runtime-sequence op classes of the allow-list (`DMAConfigureTaskForOp`, `DMAStartTaskOp`, `DMAAwaitTaskOp`,
    `DMAFreeTaskOp`, `NpuDmaMemcpyNdOp`, `NpuDmaWaitOp`, `NpuSyncOp`, `NpuLoadPdiOp`; review r2-safety m2: an op
    outside it, such as `rtp_write` or `update_from_scratchpad`, refuses the device's cores),
    `UseLockOp::getBlocking` (optional `LockBlocking`) and `getAcqEn` (`AIEOps.td:1582-1583`), `TileOp::getCoreOp`,
    `NpuWrite32Op`/`NpuMaskWrite32Op`/`NpuBlockWriteOp`. If one differs, use the generated accessor for the same
    operand; the logic stays.
  - **The runtime-sequence allow-list.** If Task 6's census shows a shipped core refused for "an unmodelled
    runtime-sequence op" that is pure data movement (it writes no register a core, lock or DMA reads), add that op
    to the allow-list with a lit case, and record it. An op that writes device state stays refused.
  - **An MM2S BD's release lock is not walked:** a release there only frees a buffer.
  - **An S2MM BD's own acquire (the producer lock) is not required to gate:** the BD cannot complete before its
    data arrives.

- [ ] **Step 5: Build and run the test.**

```bash
ninja -C build install > $TMPDIR/g1_ninja_t1.log 2>&1; echo rc=$?
lit -v build/test/dialect/AIEX/ctrlpkt_core_start_check.mlir > $TMPDIR/g1_lit_t1.log 2>&1; tail -n 3 $TMPDIR/g1_lit_t1.log
```

  Expected: `rc=0`; PASS. Then show FG1 can go red:
  - In `walk`, replace the final `return llvm::formatv("a side effect before the gating acquire: {0}", ...)` with
    `continue;`, then rebuild and rerun.
  - FG1-a, FG1-b and `unproved_call_first` must now FAIL (they get the attribute).
  - Restore it, rebuild, rerun: PASS. Ledger both results.
  - The verdicts on real designs come from aiecc in Task 6 (the pass runs there before SCF-to-CF). The dumped
    `input_with_addresses.mlir` is already in CF form, so it is not a valid input for this pass.

- [ ] **Step 6: Commit** `reconfig: aie-ctrlpkt-core-start-check -- G1's precondition, proved per core (FG1)`.

---

### Task 2: the proof reaches the enable packet (dedup AND)

**Files:**
- Modify: `lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp` (after `generateAndInsertConfigOps`, `:209`)
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketDedupMulticast.cpp` (the prefix loop, `:141-149`)
- Test: `test/dialect/AIEX/ctrlpkt_expand_core_gated.mlir`, `test/dialect/AIEX/ctrlpkt_dedup_core_gated.mlir`

**Interfaces:**
- Consumes: `AIE::kCtrlPktCoreGatedAttr` (Task 1).
- Produces:
  - after `aie-expand-load-pdi{ctrl-pkt=true}`, each core-enable `aiex.control_packet` whose config-device core
    carries the attribute carries it too;
  - after `aie-ctrlpkt-dedup-multicast`, a merged enable carries it only if every member's did;
  - the legalize pass leaves a 1-word enable untouched (`AIETxnToControlPacket.cpp:88-94` splits only packets over
    4 words), so it keeps the attribute.

- [ ] **Step 1: Write the failing tests.**
  - `ctrlpkt_expand_core_gated.mlir`: run `aie-opt --aie-expand-load-pdi="ctrl-pkt=true" %s | FileCheck %s` on a
    module with `@ctrl_pkt_overlay` and a config device with two cores, `(0,2)` carrying `{ctrl_pkt_core_gated}` and
    `(0,3)` not. No existing expand test has both an overlay and cores (review r1-exec I4). Build the module from
    `test/Passes/expand-load-pdi/error_require_lowered_core.mlir` (a config device with a lowered core) plus the
    `@ctrl_pkt_overlay` device and host sequence of `test/Passes/expand-load-pdi/self_clear_full_protocol.mlir`. Do
    not give the cores `elf_file` stubs: expansion then fails in `XAie_LoadElf`. Without them the enables are still
    emitted (data 1 at 2301952 and 3350528; review r2-exec I6).
    - The Core_Control enable to (0,2) has the attribute.
    - The one to (0,3) does not.
    - Match the enable as the control packet at local offset 0x32000 with data `1`, the npu2 Core_Control encoding
      `isCoreEnableControlPacket` uses.

```mlir
// CHECK: aiex.control_packet {address = [[A02:[0-9]+]] : ui32, {{.*}}ctrl_pkt_core_gated{{.*}}data = array<i32: 1>
// CHECK-NOT: ctrl_pkt_core_gated
```

    The implementer derives the two addresses (col 0, row 2 / row 3, offset 0x32000) with the target model's
    address encoding and writes them literally.
  - `ctrlpkt_dedup_core_gated.mlir`: run `aie-opt --aie-ctrlpkt-dedup-multicast %s | FileCheck %s`. Copy
    `test/dialect/AIEX/ctrlpkt_dedup_multicast.mlir`'s first case (`:19-43`, one column group of two members) twice.
    Add an identical Core_Control enable (data `1`) for each member at the end of the entry: address 2301952 for
    (0,2) and 3350528 for (0,3) (`col << 25 | row << 20 | 0x32000`). The case has none, and the dedup buckets enables
    separately (`AIECtrlPacketDedupMulticast.cpp:253-257`):
    - `dedup_all_proved`: both enables carry `ctrl_pkt_core_gated`, so the surviving one has it and `mcast_pkt_id`.
    - `dedup_one_member_unproved` (Review Focus 2): only the representative's carries it, so the survivor must not.

- [ ] **Step 2: Run them to confirm they fail.** Expected:
  - the expand test FAILS (no attribute on any packet);
  - `dedup_all_proved` PASSES already (the representative keeps its attributes);
  - `dedup_one_member_unproved` FAILS.

- [ ] **Step 3: The expand hand-off.** In `AIEExpandLoadPdi.cpp`:
  - add `#include "aie/Dialect/AIEX/Utils/CtrlPktUtils.h"`;
  - record the op before the generated ones just before the `generateAndInsertConfigOps` call:

```cpp
  Operation *beforeGen = loadPdiOp->getPrevNode();
```

  and after its success check:

```cpp
  // G1 hand-off: aie-ctrlpkt-core-start-check marks the config device's proved
  // cores; the link from a control packet to its core exists only here (the
  // load_pdi is erased below), so carry the mark onto each core's enable.
  if (ctrlPkt) {
    llvm::DenseSet<std::pair<int, int>> gated;
    referencedDevice.walk([&](AIE::CoreOp c) {
      if (c->hasAttr(AIE::kCtrlPktCoreGatedAttr))
        gated.insert({c.getTileOp().getCol(), c.getTileOp().getRow()});
    });
    if (!gated.empty())
      for (Operation *o = beforeGen ? beforeGen->getNextNode()
                                    : &loadPdiOp->getBlock()->front();
           o != loadPdiOp.getOperation(); o = o->getNextNode())
        if (auto cp = dyn_cast<NpuControlPacketOp>(o);
            cp && isCoreEnableControlPacket(cp) &&
            gated.contains({(int)cp.getColumnFromAddr(), (int)cp.getRowFromAddr()}))
          cp->setAttr(AIE::kCtrlPktCoreGatedAttr, builder.getUnitAttr());
  }
```

- [ ] **Step 4: The dedup AND.** In `AIECtrlPacketDedupMulticast.cpp`'s prefix loop:

```cpp
    for (size_t i = 0; i < prefix; ++i) {
      NpuControlPacketOp rep = perTile[0][i];
      rep->setAttr("mcast_pkt_id", b.getUI32IntegerAttr(spareId));
      for (unsigned t = 1; t < n; ++t) {
        NpuControlPacketOp dup = perTile[t][i];
        // The merged packet enables every member: it keeps the merge-enable
        // proof only if every member's copy had it.
        if (!dup->hasAttr(AIE::kCtrlPktCoreGatedAttr))
          rep->removeAttr(AIE::kCtrlPktCoreGatedAttr);
        dup.erase();
      }
    }
```

- [ ] **Step 5: Build, run both tests, and run the lit suite.** Expected: both PASS; the suite gives L0 + 3 (Task 1
  and Task 2 tests) with 0 FAIL.

- [ ] **Step 6: Commit** `reconfig: merge-enable proof -- carried to each core's enable packet, ANDed over a multicast enable`.

---

### Task 3: the merge, the aiecc flag and FG1b

**Files:**
- Modify: `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` (`AIECtrlPacketToDma` options, `:365-370`)
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` (after `buildGroups`, `:512`)
- Modify: `tools/aiecc/CommandLineOptions.h` (beside `--ctrlpkt-parallel-shims`, `:441-446`),
  `tools/aiecc/IRTransforms.h` (`getInputWithAddressesPipeline`, `:776-900`; `getCtrlPktToDmaPipeline`,
  `:1292-1302`), `tools/aiecc/aiecc.cpp` (`:1066-1079`, `:1402-1444`)
- Modify: `programming_examples/reconfiguration/common/common.mk` (after `aiecc_flags := --no-progress`, `:88`)
- Test: `test/dialect/AIEX/ctrl_pkt_to_dma_merge_enable.mlir`; `$T/test_tools.py`

**Interfaces:**
- Consumes: enable packets carrying `ctrl_pkt_core_gated` (Task 2).
- Produces:
  - `aie-ctrl-packet-to-dma{merge-enable=true}`;
  - aiecc `--ctrlpkt-merge-enable` (default off; effective only with `--reconfig-method=ctrlpkt`): it adds
    `aie-ctrlpkt-core-start-check` before `AIESCFToControlFlow` and sets `merge-enable=true`;
  - `make MERGE_ENABLE=1` on rungs 17-20;
  - the remark `ctrl-pkt merge-enable: configuration keeps its enable epoch: <reason>`, at the first enable packet
    of a configuration that does not merge.

- [ ] **Step 1: Write the failing lit test** `ctrl_pkt_to_dma_merge_enable.mlir`.
  - RUN lines: `aie-opt -aie-ctrl-packet-to-dma="parallel-shims=true merge-enable=true" --split-input-file
    --verify-diagnostics %s | FileCheck %s`, and a second RUN with `merge-enable=false` and prefix `OFF`.
  - Start every case from `test/dialect/AIEX/ctrl_pkt_to_dma_parallel_shims.mlir` case 1 (config chains on two
    columns, then enables at offsets 12 and 15, then teardown). Add `ctrl_pkt_core_gated` to enable packets as
    each case says:

  | case | input | expected (merge-enable=true) |
  |---|---|---|
  | `merge_all_proved` | both enables carry the attribute | per column, one chain whose last BD is the enable; one push per column, then the two awaits (one epoch); no second push/await group before the teardown. `OFF`: today's two phases |
  | `merge_partial` (Review Focus 1) | only column 0's enable carries it | unchanged from today (config phase, enable phase); `expected-remark {{keeps its enable epoch: core (1, 2) not proved gated}}` |
  | `merge_column_mcast` | the enable of a column group is one packet with `mcast_pkt_id` and the attribute; the rest as case 1 | merged (the within-column multicast issues from its own column) |
  | FG1b-lit `merge_span_prefix` | copy `ctrl_pkt_to_dma_prefix_disjoint.mlir`'s case and append a Core_Control enable (`col << 25 \| row << 20 \| 0x32000`, data `1`, with the attribute) for every member tile (its packets hold none, review r1-exec I4) | unchanged: the enable keeps its epoch; `expected-remark {{keeps its enable epoch: a cross-column multicast prefix (span)}}` |
  | `merge_cross_sourced` | case 1 with `ctrl_pkt_src_col = 0` on `%tile_1_2`/`%tile_1_3` (an xroute shape with no prefix; review r2-exec I5: the span fixture has a prefix and would report the span reason), both enables carrying the attribute | unchanged; `expected-remark {{tile (1, 2) is issued from column 0}}` |
  | `merge_no_enables` | case 1 with the enable packets removed | identical to `OFF` (nothing to merge, no remark) |

  For `merge_all_proved`, the CHECK sequence (in the style of `ctrl_pkt_to_dma_parallel_shims.mlir:76-94`):

```mlir
// CHECK-LABEL: @merge_all_proved
// CHECK: aie.bd_chain @[[C0:.*]](
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 0 len = {{[0-9]+}})
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 12 len = 3)
// CHECK-NEXT: aie.end
// CHECK: aie.bd_chain @[[C1:.*]](
// CHECK: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 15 len = 3)
// CHECK-NEXT: aie.end
// CHECK: aiex.dma_start_bd_chain_for @[[C0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// CHECK-NEXT: aiex.dma_start_bd_chain_for @[[C1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: arith.constant 42
```

  - The BD print form is `aie.dma_bd(%x : memref<?xi32> offset = N len = M)`
    (`ctrl_pkt_to_dma_parallel_shims.mlir:45-66`).
  - The enable BDs (offsets 12 and 15 in case 1) end each column's chain, and the app op (`arith.constant 42`)
    follows the one await group directly, so no enable phase sits between them.
  - The implementer adjusts the offsets and the app op to case 1's actual text; the order of the lines is the
    property.
  - The merge remark is emitted at the configuration's first enable `aiex.control_packet`, so its annotation is
    `// expected-remark @below {{...}}` on the line before that packet.

- [ ] **Step 2: Run it.** Expected: FAIL (`merge-enable` is not an option of the pass).

- [ ] **Step 3: The option and the merge.** In `AIEXPasses.td`, `AIECtrlPacketToDma` options:

```
    Option<"clMergeEnable", "merge-enable", "bool", /*default=*/"false",
           "G1: in a configuration whose every enable carries the "
           "ctrl_pkt_core_gated proof and whose every control BD is issued "
           "from its own column's shim (no cross-column prefix), append each "
           "column's enables to its config chain, so the configuration has no "
           "enable epoch; any other configuration keeps its enable epoch, with "
           "a remark.">,
```

  In `AIECtrlPacketToDma.cpp`, after `buildGroups(runStart, runEnd, true, configGroups, enableGroups);`:

```cpp
        // G1 (merge-enable): a core's enable may ride the tail of its own
        // column's config chain -- stream order within one shim's chain lands
        // it after that core's configuration where their trails are shared --
        // when every enable carries the core-start proof (the core waits on
        // host-fed data, issued after every delivery epoch) and every BD rides
        // its own column's shim, so no core's configuration comes from another
        // stream. A column-multicast enable (spare id) then follows the
        // members' residuals (native ids) with no drain between: that relies on
        // the spare-id and native-id control routes sharing one trail to each
        // member, which the pinned overlay gives and deliver.py's ORDER check
        // (two routes to a tile in one epoch) verifies per build. All or
        // nothing per configuration: a partial merge removes no drain.
        if (clMergeEnable && !enableGroups.empty()) {
          std::string why;
          Operation *where = runStart;
          bool inEnable = false;
          for (Operation *o = runStart; o != runEnd && why.empty();
               o = o->getNextNode()) {
            auto cp = cast<NpuControlPacketOp>(o);
            bool isEnable = isCoreEnableControlPacket(cp);
            if (isEnable && !inEnable)
              where = o;
            inEnable |= isEnable;
            if (!inEnable)
              continue;
            if (!isEnable)
              why = "a non-enable control packet after the first enable";
            else if (!cp->hasAttr(AIE::kCtrlPktCoreGatedAttr))
              why = llvm::formatv("core ({0}, {1}) not proved gated",
                                  cp.getColumnFromAddr(), cp.getRowFromAddr())
                        .str();
          }
          for (auto *gs : {&configGroups, &enableGroups})
            for (auto &g : *gs)
              if (why.empty() && g.xcolPrefix)
                why = "a cross-column multicast prefix (span)";
              else if (why.empty() && g.srcCol != g.col)
                why = llvm::formatv("tile ({0}, {1}) is issued from column {2}",
                                    g.col, g.row, g.srcCol)
                          .str();
          if (why.empty()) {
            configGroups.insert(configGroups.end(), enableGroups.begin(),
                                enableGroups.end());
            enableGroups.clear();
          } else {
            where->emitRemark()
                << "ctrl-pkt merge-enable: configuration keeps its enable "
                   "epoch: "
                << why;
          }
        }
```

  - Include `llvm/Support/FormatVariadic.h` if the file does not already.
  - `emitPhase(enableGroups)` on an empty vector pushes nothing (`pushColumnChains` finds no column), so the two
    `emitPhase` calls stay as they are.
  - Update the "Two-phase per-column chained emission" comment (`:735-746`) to say that under merge-enable a proved
    configuration has one phase, and why. Correct its "Peak live control BDs per column is the physical tile count
    (<= 6)" sentence: under merge-enable a column's chain holds its config BDs plus its enable BDs (measured worst
    case 10: rung 18 `off`, rung 19 `dma_f4_off`, rung 20 `off` `gemv_rope`, 6 + 4).
  - `pushColumnChains` orders chains by first-seen column (`:556-597`), so appended enables land after every config
    BD of their column.
  - The chain now carries up to the config BDs plus the column's enable BDs (up to 10 on a 4-core `off` column).
    `AIEAssignRuntimeSequenceBDIDs` stays the fail-loud on a real over-budget.

- [ ] **Step 4: aiecc.** In `CommandLineOptions.h`, beside `parallelShims`:

```cpp
inline cl::opt<bool> ctrlpktMergeEnable(
    "ctrlpkt-merge-enable",
    cl::desc("G1 (opt-in): remove a configuration's enable epoch where "
             "aie-ctrlpkt-core-start-check proves every core it enables waits "
             "on host-fed data first (shim-parallel ctrlpkt only; a "
             "configuration it cannot prove keeps its enable epoch, with a "
             "remark)"),
    cl::init(false));
```

  (the style of the neighbouring options, `inline cl::opt` with `namespace cl = llvm::cl`, `CommandLineOptions.h:39,441`;
  no option there uses a `cl::cat`).
  - `IRTransforms.h`: give `getInputWithAddressesPipeline` a trailing `bool ctrlpktMergeEnable = false`. Just before
    `pm->addPass(xilinx::AIEX::createAIESCFToControlFlowPass());` (`:898`):

```cpp
  // G1's precondition, proved while core bodies still hold scf.for and the
  // data movement is still unrouted flows; the verdict rides on the core.
  if (ctrlpktMergeEnable)
    pm->nest<DeviceOp>().addPass(X::createAIECtrlPktCoreStartCheckPass());
```

  - Give `getCtrlPktToDmaPipeline` a `bool mergeEnable = false` and append ` merge-enable=true` inside the braces
    when set, so the default string is byte-identical.
  - `aiecc.cpp`:
    - pass `ctrlpktMergeEnable.getValue() && method == ReconfigMethod::Ctrlpkt` into both, next to
      `parallelShimsFlag` (`:1402-1444`);
    - capture it in the `withAddresses` lambda (`:1049-1079`), beside `ctrlMcast` / `spanSrc` / `spanGroups`. The
      local `method` is declared later (`:1347`), so compute the flag before `:1049` from the global
      `reconfigMethod == ReconfigMethod::Ctrlpkt` (as `:2290` does) and capture that value.
  - The option does nothing without shim-parallel delivery, since the serial path has no phases. That is stated in
    its description, and it is accepted rather than refused: a no-op is not a misbehaving combination.
- [ ] **Step 5: common.mk.** After `aiecc_flags := --no-progress`:

```make
# G1 (cleanup spec): MERGE_ENABLE=1 removes each proved configuration's enable
# epoch (aiecc --ctrlpkt-merge-enable). Rungs 18 and 20 do not track aiecc flags:
# build it in a fresh BUILDDIR.
ifeq ($(MERGE_ENABLE),1)
aiecc_flags += --ctrlpkt-merge-enable
endif
```

- [ ] **Step 6: FG1b in the tools suite** (spec: "under span with G1 on, a cross-column enable merged into one
  column's chain: the order oracle, `deliver.py`, must be red"). The span fixture's `@config_1`
  (`build_t0d_span/overlay_2_ctrlpkt_c2_span.prj/ctrlpkt_to_dma.mlir:758-796`) holds, in order:
  1. the prefix phase's 7 pushes and their awaits;
  2. the post-prefix phase (`%7` col 0, `%8` col 1) and its awaits;
  3. the span enable push (`%9`, col 0) and its await;
  4. the data.

  A forced merge drops the awaits of group 2, so the enable (a multicast from shim 0 to members in both columns)
  is in flight with column 1's residual from shim 1. The plant finds the enable push as the last control push
  (alloc `ctrlpkt_...`) before the first non-control push, not by line number (review r1-exec C3: dropping the
  first await group re-tests `test_planted_undrained_prefix_is_red` instead). In `$T/test_tools.py`, beside that
  test:

```python
    def test_fg1b_forced_span_enable_merge_is_order(self):
        # FG1b: the span enable merged into the post-prefix epoch (the awaits
        # just before the enable push removed) rides with column 1's residual
        # from another shim: the order oracle must call it an ORDER hazard, the
        # cross-shim merge the lowering must never make.
        def merge_enable(text):
            i = text.index("aie.runtime_sequence @config_1(")
            end = text.index("aie.runtime_sequence", i + 1) if "aie.runtime_sequence" in text[i + 1 :] else len(text)
            lines = text[i:end].split("\n")
            push = [n for n, l in enumerate(lines) if "aiex.dma_start_bd_chain_for" in l]
            ctrl = [n for n in push if "@ctrlpkt_" in lines[n]]
            data_ops = ("aiex.dma_configure_task_for", "aiex.dma_start_task", "aiex.npu.dma_memcpy_nd")
            first_data = next(n for n, l in enumerate(lines)
                              if (n in push and "@ctrlpkt_" not in l) or (any(o in l for o in data_ops) and "@ctrlpkt_" not in l))
            enable = max(n for n in ctrl if n < first_data)
            prev = max(n for n in ctrl if n < enable)
            keep = [l for n, l in enumerate(lines) if not (prev < n < enable and "aiex.dma_await_task" in l)]
            assert len(keep) < len(lines), "no await between the post-prefix pushes and the enable push"
            return text[:i] + "\n".join(keep) + text[end:]

        with Planted(fixture("span"), merge_enable) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("ORDER", out)

    def test_fg1b_control_harmless_edit_is_green(self):
        # FG1b's control: a plant through the same harness that changes the
        # text but not the schedule is green, so the ORDER above comes from the
        # merged enable, not from the harness.
        with Planted(fixture("span"), lambda t: t.replace("aie.runtime_sequence @config_1(", "// fg1b control\n    aie.runtime_sequence @config_1(", 1)) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 0, out)
```

  - `Planted` raises if an edit changes nothing (`test_tools.py:175-177`), so the control uses a comment line.
  - On the real fixture the first data op is a `dma_configure_task_for` (review r2-exec I2), which `first_data`
    covers. With it, the edit finds the `%9` push, and `deliver.py` reports ORDER at tiles (1,2) and (1,3),
    checked offline in round 2.

- [ ] **Step 7: Build, run the new lit test, the lit suite and the tools suite.**

```bash
ninja -C build install > $TMPDIR/g1_ninja_t3.log 2>&1; echo rc=$?
lit -v build/test/dialect/AIEX/ctrl_pkt_to_dma_merge_enable.mlir > $TMPDIR/g1_lit_t3a.log 2>&1; tail -n 3 $TMPDIR/g1_lit_t3a.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion > $TMPDIR/g1_lit_t3.log 2>&1; tail -n 6 $TMPDIR/g1_lit_t3.log
(cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/g1_tools_t3.log 2>&1; tail -n 3 $TMPDIR/g1_tools_t3.log)
```

  Expected: the new test PASSES; lit L0 + 4 with 0 FAIL; tools T0 + 2 OK.

- [ ] **Step 8: Commit** `reconfig: --ctrlpkt-merge-enable -- a proved configuration's enables ride its config chains (G1, FG1b)`.

---

### Task 4: the M0 probes

**Files:**
- Modify: `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` (`AIECtrlPacketToDma` and `AIEDmaToNpu` options)
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` (the `emitPhase(enableGroups)` call, `:748`)
- Modify: `lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp` (`PushQueuetoWrite32Pattern`, `:147-205`; the pass,
  `:911`)
- Modify: `tools/aiecc/CommandLineOptions.h`, `tools/aiecc/IRTransforms.h` (`getCtrlPktToDmaPipeline`,
  `getPerDeviceDmaLoweringPipeline` `:1268-1283`), `tools/aiecc/aiecc.cpp`
- Modify: `programming_examples/reconfiguration/common/common.mk`
- Test: `test/dialect/AIEX/ctrl_pkt_to_dma_enable_waves.mlir`, `test/dialect/AIEX/dma_to_npu_ctrl_id_repeats.mlir`

**Interfaces:**
- Produces:
  - `aie-ctrl-packet-to-dma{enable-waves=W}`, where 0 or 1 means today's single enable epoch;
  - `aie-dma-to-npu{ctrl-id-repeats=K}` (0 = today);
  - hidden aiecc `--ctrlpkt-probe-enable-waves=W` and `--ctrlpkt-probe-ctrl-id-repeats=K`;
  - `make PROBE_WAVES=W PROBE_IDREP=K`.

  Both probes are labelled in every description as *M0 measurement probes, not supported options* (the cost-model
  spec's "Probe knob (a named toolchain task, a measurement probe, not a supported option)",
  `ctrl-mcast-cost-model-spec.md:221-225`).

- [ ] **Step 1: Write the failing lit tests.**
  - `ctrl_pkt_to_dma_enable_waves.mlir`: RUN with `parallel-shims=true enable-waves=2` on a four-column copy of
    `ctrl_pkt_to_dma_parallel_shims.mlir` case 1 (enables on columns 0-3).
    - Expected: the enable phase is two groups, (push col0, push col1, await, await) then (push col2, push col3,
      await, await).
    - The same total number of `dma_start_bd_chain_for` and of `dma_await_task` ops as with `enable-waves=0`: a
      second RUN (prefix `ONE`) with `enable-waves=0`, and in both RUNs a `CHECK-COUNT-N` / `ONE-COUNT-N` over the whole
      sequence for each op (N from case 1's config + enable + teardown chains, written literally), followed by a
      `CHECK-NOT` of the op (review r1-exec I4: a count of 4 would match config pushes too).
    - The `ONE` RUN shows the enable phase as one group (four pushes, then four awaits), matched line by line
      after the config phase's awaits.
    - A third RUN with `enable-waves=8` gives four waves of one column (W is capped at the column count).
  - `dma_to_npu_ctrl_id_repeats.mlir`: `aie-opt --aie-dma-to-npu="ctrl-id-repeats=2"` on a device with one
    `aiex.npu.push_queue` carrying `issue_token = true`.
    - Expected: three `aiex.npu.maskwrite32` with the same address, value and mask, then the queue `write32`. Each
      repetition creates fresh `arith.constant`s, so match the maskwrites with `{{%.*}}` operands and check the
      constants' values (`arith.constant <ctrl offset>`, `<id << 8>`, `7936` for 0x1F00) with `CHECK-DAG` per
      repetition, not as literally identical lines (review r2-exec M8).
    - A second RUN with no option gives exactly one maskwrite (`CHECK-COUNT-1` then `CHECK-NOT`).

- [ ] **Step 2: Run them.** Expected: FAIL (unknown options).

- [ ] **Step 3: Enable waves.** Option:

```
    Option<"clEnableWaves", "enable-waves", "unsigned", /*default=*/"0",
           "M0 measurement probe, not a supported option: deliver the enable "
           "phase's column chains in this many drained waves of consecutive "
           "columns (capped at the column count; 0 or 1: one epoch). The same "
           "pushes and awaits are reordered, so each extra wave adds one drain "
           "at an unchanged operation count.">,
```

  Replace `emitPhase(enableGroups);` with:

```cpp
        // M0 probe (enable-waves): the enable phase in W drained waves of
        // consecutive columns, first-seen order. A span enable (one prefix
        // chain) is left as it is.
        if (clEnableWaves > 1 && !enableGroups.empty() &&
            llvm::none_of(enableGroups,
                          [](const TileGroup &g) { return g.xcolPrefix; })) {
          std::vector<int> cols;
          for (auto &g : enableGroups)
            if (!llvm::is_contained(cols, g.srcCol))
              cols.push_back(g.srcCol);
          size_t per = llvm::divideCeil(
              cols.size(), std::min<size_t>(clEnableWaves, cols.size()));
          for (size_t w = 0; w * per < cols.size(); ++w) {
            std::set<int> in(cols.begin() + w * per,
                             cols.begin() + std::min(cols.size(), (w + 1) * per));
            std::vector<TileGroup> wave;
            for (auto &g : enableGroups)
              if (in.count(g.srcCol))
                wave.push_back(g);
            emitOne(wave);
          }
        } else {
          emitPhase(enableGroups); // then enable (enable-last barrier)
        }
```

- [ ] **Step 4: Controller-id repeats.** Option on `AIEDmaToNpu`:

```
  let options = [
    Option<"clCtrlIdRepeats", "ctrl-id-repeats", "unsigned", /*default=*/"0",
           "M0 measurement probe, not a supported option: emit each "
           "token-issuing push's controller-id maskwrite32 this many extra "
           "times (same register, same value), adding host operations at an "
           "unchanged number of epochs and unchanged payload.">,
  ];
```

  - Give `PushQueuetoWrite32Pattern` an `unsigned repeats` member, set from its constructor
    (`PushQueuetoWrite32Pattern(MLIRContext *context, unsigned repeats = 0, PatternBenefit benefit = 1)`).
  - Wrap the `NpuMaskWrite32Op::create(...)` call (`:197-202`) in `for (unsigned k = 0; k <= repeats; ++k)`.
  - In the pass, register it as `patterns.insert<PushQueuetoWrite32Pattern>(&getContext(), clCtrlIdRepeats);`
    (find the existing registration in `AIEDmaToNpuPass::runOnOperation`).

- [ ] **Step 5: aiecc and common.mk.**
  - Two hidden options, beside `ctrlpktMergeEnable`:

```cpp
inline cl::opt<unsigned> ctrlpktProbeEnableWaves(
    "ctrlpkt-probe-enable-waves",
    cl::desc("M0 measurement probe, not a supported option: deliver the "
             "enable phase in N drained waves (aie-ctrl-packet-to-dma "
             "enable-waves)"),
    cl::init(0), cl::Hidden);
inline cl::opt<unsigned> ctrlpktProbeCtrlIdRepeats(
    "ctrlpkt-probe-ctrl-id-repeats",
    cl::desc("M0 measurement probe, not a supported option: repeat each token "
             "push's controller-id maskwrite N extra times (aie-dma-to-npu "
             "ctrl-id-repeats)"),
    cl::init(0), cl::Hidden);
```

  - `getCtrlPktToDmaPipeline` gains `unsigned enableWaves = 0` and appends ` enable-waves=N` only when N > 1.
  - `getPerDeviceDmaLoweringPipeline` gains `unsigned ctrlIdRepeats = 0`. With 0 it adds
    `createAIEDmaToNpuPass()` as today. Otherwise it parses `aie-dma-to-npu{ctrl-id-repeats=N}` into the nested
    device pass manager at the same position.
  - aiecc passes each value only under ctrlpkt (`method == ReconfigMethod::Ctrlpkt` where `method` is in scope, the
    global `reconfigMethod` elsewhere). Every other caller of
    `getPerDeviceDmaLoweringPipeline` keeps the default (grep its callers).
  - common.mk:

```make
# M0 measurement probes (not supported options; cleanup spec revision 5, M0):
# PROBE_WAVES=W splits the enable epoch into W drained waves at an unchanged op
# count; PROBE_IDREP=K repeats every token push's controller-id maskwrite K extra
# times at an unchanged epoch count. Fresh BUILDDIR per setting on rungs 18, 20.
ifneq ($(filter-out 0 1,$(PROBE_WAVES)),)
aiecc_flags += --ctrlpkt-probe-enable-waves=$(PROBE_WAVES)
endif
ifneq ($(filter-out 0,$(PROBE_IDREP)),)
aiecc_flags += --ctrlpkt-probe-ctrl-id-repeats=$(PROBE_IDREP)
endif
```

  So `PROBE_WAVES=1` / `PROBE_IDREP=0` add no flag, and a null-setting build is identical by construction (Task 8
  Step 2 still measures it).

- [ ] **Step 6: Build, run both tests, the lit suite.** Expected: both PASS; L0 + 6, 0 FAIL.
- [ ] **Step 7: Commit** `reconfig: M0 probes -- enable-epoch waves and controller-id repeats (measurement only)`.

---

### Task 5: whole-change review before any build campaign

**Files:** none.

- [ ] **Step 1: Independent review of Tasks 1-4's diff** (`git diff 2e4b83b90..HEAD -- lib include tools
  programming_examples/reconfiguration/common test $T/test_tools.py`), by a fresh reviewer.
  - Brief it with this plan's Architecture, the spec's G1 section, and the Review Focus.
  - Ask it to try to break the checker's soundness: construct an IR case the checker proves in which a core could
    act before host data. Also ask whether the merge condition admits any enable whose core's configuration rides
    another shim.
  - A found hole is fixed with a lit case that is red before and green after. Nothing is built until the review is
    clean (P27: "no finding" is an acceptable answer).
- [ ] **Step 2:** Ledger the review and its dispositions.

---

### Task 6: rung builds, default identity, G1 identity and the offline gates

**Files:** none tracked. Writes `$TMPDIR/g1_changed.txt`, `$TMPDIR/g1_devrun.txt` and `$TMPDIR/g1_t6_table.txt`.

**Interfaces:**
- Consumes: Task 3's `MERGE_ENABLE`, the `c0_*` dirs (as file references only), `$TMPDIR/g1_arms.txt`.
- Produces:
  - `d1_<name>` (default flags, new toolchain) and `g1_<name>` (`MERGE_ENABLE=1`) for all 76 arms;
  - the changed list;
  - per changed arm: epochs before and after, the configurations merged and kept, and the remark reasons;
  - the device run list, every line carrying its dir's build flags (Global Constraints).

Every step runs from `programming_examples/reconfiguration` with:

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration
T=19-ctrl-multicast-bench/tools
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
export -f rdir
```

- [ ] **Step 1: Build both sets,** four at a time.

```bash
grep -v '^#' $TMPDIR/g1_arms.txt | xargs -P4 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=d1_$1 "${@:2}" all > $TMPDIR/d1_build_$1.log 2>&1; echo "d1 $1 rc=$?"' > $TMPDIR/d1_build_rc.txt
grep -v '^#' $TMPDIR/g1_arms.txt | xargs -P4 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=g1_$1 MERGE_ENABLE=1 "${@:2}" all > $TMPDIR/g1_build_$1.log 2>&1; echo "g1 $1 rc=$?"' > $TMPDIR/g1_build_rc.txt
grep -c 'rc=0' $TMPDIR/d1_build_rc.txt $TMPDIR/g1_build_rc.txt; grep -hv 'rc=0' $TMPDIR/d1_build_rc.txt $TMPDIR/g1_build_rc.txt
```

  - Expected: 76 + 76 `rc=0`.
  - A build failure is a finding: record the log's error in the ledger. Stop if it is in `g1_` code paths (a checker
    crash, a BD-ID over-budget from the longer chains). Such a failure is a defect to root-cause, not an arm to drop.
  - Proved cores carry the attribute into the per-core compile modules, so every `g1_` build recompiles its cores.
    Their ELFs are expected byte-identical: Step 3's identity on the unchanged arms is where a difference would
    show.

- [ ] **Step 2: Default identity.** It must be all identical (spec G1: "Default off: every existing build
  byte-identical").

```bash
grep -v '^#' $TMPDIR/g1_arms.txt | while read rung name flags; do d=$(rdir $rung)
  echo "$name $(python3 $T/artifact_diff.py $d/c0_$name $d/d1_$name 2>&1 | tail -n 1)"; done > $TMPDIR/d1_identity.txt
grep -vc ' identical$' $TMPDIR/d1_identity.txt; grep -v ' identical$' $TMPDIR/d1_identity.txt
```

  - `artifact_diff.py` prints exactly `identical`, or one line per difference (`:13,78`).
  - Expected: 0 non-identical.
  - Any difference is a defect in the default path: stop and root-cause it (R57). The code is only supposed to act
    on attributes and options the default never sets.
  - From here the `d1_` dirs are the run-time reference arms (Global Constraints).

- [ ] **Step 3: G1 identity and its prediction,** predicted from each arm's make flags, not its name (review
  r1-exec I1: rung 19's `r19_{core,dma,switch,full}_*` arms are column multicast without "column" in the name).
  - Predicted `changed` iff all of:
    - the rung is 18, 19 or 20;
    - the arm is shim-parallel (rung 18 `PARALLEL=1`; rungs 19 and 20 `PARALLEL_SHIMS` not `0`, default on);
    - the mode is `off` or `column` (`CTRL_MCAST` on rungs 18 and 19, rung 19 defaulting to `column`
      (`19-ctrl-multicast-bench/Makefile:43`); `MODE` on rung 20);
    - or the mode is `span` and some entry of its `c0_` build has no prefix phase, i.e. exactly 3 epochs with cores
      (review r2-exec I3). A single-column span group has its source column as its own column, so no BD carries a
      cross-column prefix and every BD issues from its own column. On c0 that is rung 20 `r20_span_ps1`
      (`rmsnorm`, `transpose`). Rung 18 span and rung 19 span arms have 4 epochs in every entry, so they stay
      `same`.
  - Otherwise predicted `same`:
    - serial arms (no phases);
    - xroute and array arms. An array arm whose members have no residual BD outside the source column
      passes the merge condition (every BD from its own column) and may merge. That is safe, since one shim's
      stream then carries both the configuration and the enable. It is recorded as an explained change, not a
      defect (review r1-safety M4);
    - rung 17. Every rung 17 core takes a non-gating producer acquire and then a buffer switch or a call before
      its gating acquire, so its reason is the first effectful op, recorded as the build reports it.

```bash
cat > $TMPDIR/g1_predict.py <<'PY'
# usage: g1_predict.py < g1_arms.txt: "<rung> <name> changed|same" from the make flags (plan Task 6 Step 3)
import sys
for line in sys.stdin:
    if not line.strip() or line.startswith("#"):
        continue
    rung, name, *flags = line.split()
    kv = dict(f.split("=", 1) for f in flags if "=" in f)
    par = kv.get("PARALLEL", "0") == "1" if rung == "18" else kv.get("PARALLEL_SHIMS", "1") != "0"
    mode = kv.get("MODE") if rung == "20" else kv.get("CTRL_MCAST", "column" if rung == "19" else "off")
    if rung in ("18", "19", "20") and par and mode == "span":
        print(rung, name, "span?")  # resolved below from the c0 epochs
    else:
        print(rung, name, "changed" if rung in ("18", "19", "20") and par and mode in ("off", "column") else "same")
PY
python3 $TMPDIR/g1_predict.py < $TMPDIR/g1_arms.txt > $TMPDIR/g1_pred0.txt
while read rung name pred; do
  if [ "$pred" = "span?" ]; then prj=$(ls -d $(rdir $rung)/c0_$name/*.prj | head -n 1)
    n3=$(python3 -c "import sys; sys.path.insert(0,'$T'); import sbx_model, sync_model; print(sum(len(sbx_model.epochs('$prj', e)) == 3 for e in sync_model.runlist('$prj')))")
    pred=$([ "$n3" -gt 0 ] && echo changed || echo same); fi
  echo "$rung $name $pred"; done < $TMPDIR/g1_pred0.txt > $TMPDIR/g1_pred.txt
while read rung name pred; do d=$(rdir $rung)
  v=$(python3 $T/artifact_diff.py $d/c0_$name $d/g1_$name 2>&1 | tail -n 1); got=$([ "$v" = identical ] && echo same || echo changed)
  echo "$rung $name pred=$pred got=$got"; done < $TMPDIR/g1_pred.txt > $TMPDIR/g1_identity.txt
awk '{print $3, $4}' $TMPDIR/g1_identity.txt | sort | uniq -c
awk '$4 == "got=changed" {print $1, $2}' $TMPDIR/g1_identity.txt > $TMPDIR/g1_changed.txt; wc -l < $TMPDIR/g1_changed.txt
```

  - Expected: every `pred=changed` got changed and every `pred=same` got same.
  - A mismatch either way is explained before anything else: an array arm per the rule above, or a mode default
    read wrongly (correct the predictor and record it). An arm whose change the design does not explain is a
    defect.
  - **The proof census, read from the artifact.** The attribute set before SCF-to-CF survives on `aie.core` in the
    dumped `input_with_addresses.mlir` of each `g1_` `.prj`. Count the cores with and without
    `ctrl_pkt_core_gated` there. `physical_with_elfs` is in memory only, never dumped (review r1-exec I7).
  - Take the reasons from the build log:
    `grep -o 'not proved gated: .*\|keeps its enable epoch: .*' $TMPDIR/g1_build_<name>.log | sort | uniq -c`.
    - aiecc prints MLIR remarks through its diagnostic handler. If a log holds no remark while the artifact shows
      unproved cores, aiecc is dropping remarks. Record that, and take the reasons by rerunning that one arm's
      aiecc command by hand with `--mlir-print-ir-before=aie-ctrlpkt-core-start-check` into `$TMPDIR`, then
      running `aie-opt --aie-ctrlpkt-core-start-check` on that dump.
    - Expected census:
      - rung 17: every core unproved, "a side effect before the gating acquire: <op>";
      - span arms: "a cross-column multicast prefix (span)" for their prefix entries; their single-column entries
        merge;
      - rungs 18, 19, 20 `off`/`column`: every core proved. Any `not proved` there is traced to its core.

- [ ] **Step 4: Epochs per changed arm, before and after,** from `sbx_model.epochs` on every entry:

```bash
cat > $TMPDIR/g1_epochs.py <<'PY'
# usage: g1_epochs.py <c0 prj> <g1 prj>: per entry, epochs before -> after; a summary line.
import sys
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import sbx_model, sync_model
a, b = sys.argv[1], sys.argv[2]
ents = sync_model.runlist(b)
drop = keep = other = 0
for e in ents:
    x, y = len(sbx_model.epochs(a, e)), len(sbx_model.epochs(b, e))
    drop += x - y == 1; keep += x == y; other += x - y not in (0, 1)
    print(e, x, "->", y)
print(f"SUMMARY entries={len(ents)} one_fewer={drop} same={keep} other={other}")
PY
while read rung name; do d=$(rdir $rung); pa=$(ls -d $d/c0_$name/*.prj | head -n 1); pb=$(ls -d $d/g1_$name/*.prj | head -n 1)
  python3 $TMPDIR/g1_epochs.py $pa $pb > $TMPDIR/g1_epochs_$name.txt; echo "$name $(tail -n 1 $TMPDIR/g1_epochs_$name.txt)"; done < $TMPDIR/g1_changed.txt > $TMPDIR/g1_epochs.txt; cat $TMPDIR/g1_epochs.txt
```

  - `sync_model.runlist` is the entry list `sync_sat.py` uses, so the same entries are counted and checked.
  - Expected:
    - every entry with cores is `one_fewer` (on c0, rung 18/19/20 entries have 3 epochs);
    - entries without cores (rung 20's `repeat`, 2 epochs) are `same`;
    - `other` is 0.
  - An entry with cores that kept its epoch has a remark saying why (Step 3).

- [ ] **Step 5: Offline gates on every changed arm,** on the runlists its device run will dispatch:
  - rungs 18 and 19: the JSON runlist;
  - rung 20: each class singly, one process per class on device.

```bash
while read rung name; do d=$(rdir $rung); prj=$(ls -d $d/g1_$name/*.prj | head -n 1)
  if [ $rung = 20 ]; then
    for cls in $(python3 -c "import sys; sys.path.insert(0,'$T'); import sync_model; print(' '.join(sync_model.runlist('$prj')))"); do
      python3 $T/sync_sat.py $prj --entries $cls --overlap $TMPDIR/g1_ov_${name}_$cls.tsv > $TMPDIR/g1_ss_${name}_$cls.log 2>&1; echo "$name $cls ss rc=$? $(tail -n 1 $TMPDIR/g1_ss_${name}_$cls.log)"; done
  else python3 $T/sync_sat.py $prj --overlap $TMPDIR/g1_ov_$name.tsv > $TMPDIR/g1_ss_$name.log 2>&1; echo "$name ss rc=$? $(tail -n 1 $TMPDIR/g1_ss_$name.log)"; fi
  python3 $T/deliver.py $prj > $TMPDIR/g1_dl_$name.log 2>&1; echo "$name deliver rc=$?"
  python3 $T/wormhole.py $prj > $TMPDIR/g1_wh_$name.log 2>&1; echo "$name wormhole rc=$? $(tail -n 1 $TMPDIR/g1_wh_$name.log)"
  python3 $T/reach.py $prj > $TMPDIR/g1_rc_$name.log 2>&1; echo "$name reach rc=$?"
done < $TMPDIR/g1_changed.txt > $TMPDIR/g1_gates.txt
grep -vc 'rc=0' $TMPDIR/g1_gates.txt; grep -v 'rc=0' $TMPDIR/g1_gates.txt; cat $TMPDIR/g1_ov_*.tsv 2>/dev/null | grep -vc '^#'
```

  - Expected:
    - every line `rc=0`: sync_sat GREEN, deliver PASS, wormhole SAFE, reach PASS;
    - the overlap lists are empty on every rung arm, as at the Plan 1a checkpoint.
  - `deliver.py`'s ORDER check (a tile reached in one epoch from two shims or over two routes) is what verifies, per
    build, that a merged column-multicast enable and the members' native-id residuals share one trail (review
    r1-safety M5).
  - A red keeps that arm off the device and is a finding (resolved or scoped in writing, never tuned away).
  - The `g1_..._ps0` health-control arms (Task 9) are byte-identical to their `c0_`, which was GREEN per class at
    the Plan 1a checkpoint. They inherit that verdict and are not re-run here, the same argument as Task 8's W1
    nulls (review r1-safety M7).

- [ ] **Step 6: "Data after the delivery epochs," checked on the artifact with the token pairing** (review
  r1-safety I4). For every changed arm and every entry, every control push issued before the first data push must
  be matched (by `sync_sat.match_syncs`, the token layer's own FIFO pairing) to a sync that also comes before the
  first data push.

```bash
cat > $TMPDIR/g1_order.py <<'PY'
# usage: g1_order.py <prj>: per entry, is every control push before the first data push or host register write closed
# by its matched sync before it? prints BAD lines and a summary.
import sys
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import sync_model, sync_sat
m = sync_model.load(sys.argv[1])
bad = n = 0
for e in m.runlist:
    ev = e.events
    # the first data push or host register write: nothing of the application may precede the delivery epochs
    first_data = next((i for i, x in enumerate(ev) if (isinstance(x, sync_model.Push) and not x.control) or isinstance(x, sync_model.HostWrite)), None)
    if first_data is None:
        continue
    n += 1
    if not any(isinstance(x, sync_model.Push) and x.control for x in ev[:first_data]):
        bad += 1; print("BAD", e.name, "no control push before the first data push or host write"); continue
    match, _, _ = sync_sat.match_syncs(ev)
    for i, x in enumerate(ev[:first_data]):
        if isinstance(x, sync_model.Push) and x.control and not (i in match and match[i] < first_data):
            bad += 1; print("BAD", e.name, "control push", i, "not closed before data push", first_data); break
print(f"SUMMARY entries_with_data={n} bad={bad}")
PY
while read rung name; do prj=$(ls -d $(rdir $rung)/g1_$name/*.prj | head -n 1); echo "$name $(python3 $TMPDIR/g1_order.py $prj | tail -n 1)"; done < $TMPDIR/g1_changed.txt > $TMPDIR/g1_order.txt; cat $TMPDIR/g1_order.txt
```

  - The API is `sync_model.load(prj)` → `Model` with `.runlist` of `Entry(name, events)`; `Push` has `.control`
    and `.token`; `match_syncs(ev)` returns (push index → sync index, pending, stray) (`sync_model.py:82-153`,
    `sync_sat.py:91-112`).
  - Expected: `bad=0` on every changed arm. A token-less control push would show as unmatched, a BAD. The token
    layer already refuses those, so a BAD here is a finding.

- [ ] **Step 7: The device list.** Write `$TMPDIR/g1_devrun.txt`, one line per run:
  `<rung> <dir> <make flags> | <run vars>`.
  - The make flags are the dir's build flags: `g1_arms.txt`'s flags plus `MERGE_ENABLE=1` for every `g1_` dir
    (review r1-exec C2).
  - Order: rung 19 → 18 → 20, narrow before wide.
  - For each rung, first that design's `g1_..._ps0` arm (identical to `c0_`; a health control on the same rung,
    R109), then its changed `ps1` arms.
  - For rung 20, one line per class (`ENTRY=<cls>`) per changed arm. Rung 20's 12-class list is never dispatched
    in one context: its TDR at `main:gemv_ffn_rms` is unattributed (rung 19 README), and no step here needs it.
  - Include only arms whose Step 5 gates all passed.

  Then make every `g1_` and `d1_` dir read-only (`chmod -R a-w`). Show that a no-op `make all` passes there with
  `rc=0 steps=0` on one `d1_` and one `g1_` arm per rung, each with its own build flags (as Plan 1a Task 0 Step 3).
  An intended rebuild goes to a re-gated `g1b_` copy.
- [ ] **Step 8: Ledger** the tables (identity counts, the census, epochs, gates, order).

---

### Task 7: llama builds, gates and the Softmax argument

**Files:** none tracked.

**Interfaces:**
- Consumes: the six llama baselines in `$TMPDIR/llama_run/build_elf/<m>` (read-only, stamped).
- Produces:
  - `build_elf/<m>` rebuilt with `--ctrlpkt-merge-enable` for `ctrlpkt_parallel`, `ctrlpkt_parallel_column`,
    `ctrlpkt_parallel_span`, with the baselines moved to `build_elf_c0/<m>`;
  - their stamps `$TMPDIR/llama_stamp_g1_<m>.txt`;
  - one default-identity arm (`ctrlpkt_parallel_column` rebuilt with the default flags, into a scratch location,
    compared and deleted);
  - the gates;
  - the Softmax pre-device argument.

- [ ] **Step 1: Default identity on llama (one arm).**
  - `ctrlpkt_parallel_column` exercises the dedup, the sort and the parallel lowering, the code paths this plan
    touched.
  - Build it with `AIECC_EXTRA_FLAGS=--dump-intermediates` into a copy location: move the baseline aside
    temporarily as Plan 1a Task 15 Step 6 does (open the top dir only, move, close, assert).
  - Build, compare every `.bin` in `fused_op_fused.mlir.d` with `cmp`, then delete the rebuild and move the
    baseline back.
  - Expected: 0 differing files. A difference stops the plan (R57).
- [ ] **Step 2: The G1 builds.**

```bash
cd $TMPDIR/llama_run; source $TMPDIR/llama_env.sh
[ "$(git -C /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt rev-parse HEAD)" = "$(cat $TMPDIR/c0_amd_iron_head.txt)" ] || { echo "amd-iron moved: stop"; exit 1; }
mkdir -p build_elf_c0
for m in ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do
  chmod u+w build_elf/$m && mv build_elf/$m build_elf_c0/$m && chmod a-w build_elf_c0/$m
  [ ! -e build_elf/$m ] && [ -d build_elf_c0/$m ] || { echo "$m: move failed, stop"; exit 1; }; done
R20=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union/tools
export AIECC_EXTRA_FLAGS="--dump-intermediates --ctrlpkt-merge-enable"
python3 $R20/llama_build_only.py ctrlpkt_parallel > $TMPDIR/g1_llama_build_ctrlpkt_parallel.log 2>&1; echo "ctrlpkt_parallel rc=$? $(tail -n 1 $TMPDIR/g1_llama_build_ctrlpkt_parallel.log)"
for m in ctrlpkt_parallel_column ctrlpkt_parallel_span; do echo $m; done | xargs -P2 -I{} bash -c \
  'python3 '$R20'/llama_build_only.py {} > $TMPDIR/g1_llama_build_{}.log 2>&1; echo "{} rc=$? $(tail -n 1 $TMPDIR/g1_llama_build_{}.log)"'
for m in ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do
  python3 $TMPDIR/c_llama_stamp.py $m build_elf/$m && cp build_elf/$m/fused_op.elf.aiecc_options $TMPDIR/llama_stamp_g1_$m.txt; done
```

  Expected:
  - Each log ends `[build-only] <m> fused decode compiled in <N>s` with N > 600.
  - Three `STAMP-OK` (the stamp now ends with `--ctrlpkt-merge-enable`).
  - From here, tools that read llama baselines take `XCOL_LLAMA=$TMPDIR/llama_run/build_elf_c0`.
- [ ] **Step 3: Identity, epochs, remarks, gates.**

```bash
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools
for m in ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do a=build_elf_c0/$m/fused_op_fused.mlir.d b=build_elf/$m/fused_op_fused.mlir.d
  n=0; for f in $a/*.bin; do cmp -s $f $b/$(basename $f) || n=$((n+1)); done; echo "$m differing_bins=$n"
  python3 $TMPDIR/g1_epochs.py $a $b | tail -n 1
  grep -o 'not proved gated: .*\|keeps its enable epoch: .*' $TMPDIR/g1_llama_build_$m.log | sort | uniq -c
  python3 $T/sync_sat.py $b --overlap $TMPDIR/g1_ov_llama_$m.tsv > $TMPDIR/g1_ss_llama_$m.log 2>&1; echo "$m ss rc=$? $(tail -n 1 $TMPDIR/g1_ss_llama_$m.log)"
  python3 $TMPDIR/g1_order.py $b | tail -n 1
done > $TMPDIR/g1_llama_gates.txt 2>&1; cat $TMPDIR/g1_llama_gates.txt
mkdir -p $TMPDIR/a0_llama_g_keep && cp -p $TMPDIR/a0_llama_g_*.log $TMPDIR/a0_llama_g_keep/   # llama_gates.sh writes $TMPDIR/a0_llama_g_<tool>_<m>.log: keep the recorded A0 / Plan 1a logs
bash /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union/tools/llama_gates.sh > $TMPDIR/g1_llama_order_gates.txt 2>&1; tail -n 20 $TMPDIR/g1_llama_order_gates.txt
mkdir -p $TMPDIR/g1_llama_g && cp -p $TMPDIR/a0_llama_g_*.log $TMPDIR/g1_llama_g/ && cp -p $TMPDIR/a0_llama_g_keep/*.log $TMPDIR/
python3 $T/deliver.py build_elf/ctrlpkt_parallel/fused_op_fused.mlir.d > $TMPDIR/g1_llama_deliver_ctrlpkt_parallel.log 2>&1; echo "deliver rc=$?"
```

  Expected:
  - `ctrlpkt_parallel_span`: changed. `one_fewer` is the span entries with no prefix phase (3 epochs on c0: about 97
    per token, `op0_RMSNorm` 33, `op3_RoPE` 16, `op4_RoPE` 16, `op10_Transpose` 16, `op9_Softmax` 16) minus the 16
    `op9_Softmax` entries, so about 81 (review r2-exec I3). The exact number is recorded.
  - `ctrlpkt_parallel` and `ctrlpkt_parallel_column`: changed. `one_fewer` counts the entries with cores except the
    16 `op9_Softmax` entries per token. The spec counts 290 enable drains per token, so about 274; the exact number
    is recorded, and any gap from "entries with cores minus 16" is traced to its remark.
  - The proof census is read from `build_elf/<m>/fused_op_fused.mlir.d/input_with_addresses.mlir` (cores with and
    without `ctrl_pkt_core_gated`), since aiecc's remarks may not reach iron's build log (review r2-exec M3).
    Expected: every core proved except `op9_Softmax`'s. Its reason, where the log carries it, is `a host MMIO write
    to the core's tile`: the parameter `write32` to its own-tile buffer is tested before the lock walk. Its
    `set_lock` rule would refuse it too (review r2-exec I4).
  - sync_sat GREEN; `bad=0`; `llama_gates.sh` reach PASS and wormhole SAFE; deliver PASS.
  - The overlap list is unchanged from the Plan 1a checkpoint: `op9_Softmax` locks 4 and 5 only.
- [ ] **Step 4: The Softmax pre-device argument** (review r1-safety: `aie-lower-scratchpad-parameters`,
  `IRTransforms.h:800`, puts both `set_lock`s and the parameter `write32` in `@op9_Softmax`'s own runtime sequence,
  and no other llama device and no rung has host MMIO) (spec G1: "G1's pre-device argument then addresses the
  host-MMIO-vs-payload slack on that lock"). Write it into the ledger, and into rung 19's README in Task 13:
  - The checker refuses a core whose tile a runtime-sequence host write targets (the parameter `write32` to its
    own-tile buffer), and also any core whose gating lock a host `set_lock` releases. Both rules refuse
    `op9_Softmax`'s core, so every `op9_Softmax` configuration keeps its enable epoch. Step 3's census and epoch
    count show it on the artifact.
  - The RTP race's slack is therefore unchanged: the enable epoch's extra drain and host round trip between the
    config drain and the RTP writes.
  - G1 neither shrinks nor removes it, and the race stays a recorded finding in shipped code, as scoped at the
    Plan 1a checkpoint.
  - Admitting host-rooted gates would need an argument that the payload's lock init lands before the host's
    `set_lock`. That is future work, not claimed here.
- [ ] **Step 5:** Make the three G1 llama dirs read-only; ledger.

---

### Task 8: M0 probe builds and their offline checks

**Files:** none tracked. Writes `$TMPDIR/m0_arms.txt` and `$TMPDIR/m0_t8_table.txt`.

**Interfaces:**
- Consumes: Task 4's `PROBE_WAVES` and `PROBE_IDREP`.
- Produces: the `m0_*` builds and, per build, epochs, TXN op counts and gates.

**The arms** (shim-parallel only, since drains are a shim-parallel concept; `off` and `column`, whose enable phase
has one chain per column; span's enable phase is one chain, so it has nothing to split):
- rung 18 8x4 (`COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1`), `CTRL_MCAST=off|column`, each with:
  - `W1` (`PROBE_WAVES=1`, the null);
  - `W2`, `W4`, `W8` (enable epoch in 2, 4, 8 waves: config epochs 3 → 4, 6, 10);
  - `K4`, `K16` (`PROBE_IDREP=4|16` at W1).

  That is 12 builds.
- rung 17 C=8 (`COLS=8 PARALLEL_SHIMS=1`), `CTRL_MCAST=off|column`, each with `W1`, `W2`, `W4`, `W8`, `K4`, `K16`:
  12 builds. Two K levels on each rung, so the op arms' monotonicity check means something there too (review r1-exec
  M8).

- [ ] **Step 1: Build.**

```bash
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration
{ for m in off column; do for v in "w1 PROBE_WAVES=1" "w2 PROBE_WAVES=2" "w4 PROBE_WAVES=4" "w8 PROBE_WAVES=8" "k4 PROBE_IDREP=4" "k16 PROBE_IDREP=16"; do set -- $v
    echo "18 m0_r18_${m}_$1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 CTRL_MCAST=$m $2"; done; done
  for m in off column; do for v in "w1 PROBE_WAVES=1" "w2 PROBE_WAVES=2" "w4 PROBE_WAVES=4" "w8 PROBE_WAVES=8" "k4 PROBE_IDREP=4" "k16 PROBE_IDREP=16"; do set -- $v
    echo "17 m0_r17_c8_${m}_$1 COLS=8 PARALLEL_SHIMS=1 CTRL_MCAST=$m $2"; done; done; } > $TMPDIR/m0_arms.txt
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; esac; }; export -f rdir
xargs -P4 -L1 bash -c 'cd $(rdir $0) && make BUILDDIR=$1 "${@:2}" all > $TMPDIR/m0_build_$1.log 2>&1; echo "$1 rc=$?"' < $TMPDIR/m0_arms.txt > $TMPDIR/m0_build_rc.txt
grep -c 'rc=0' $TMPDIR/m0_build_rc.txt
```

  Expected: 24 `rc=0`.
- [ ] **Step 2: The null probe is the baseline** (Review Focus 5).
  - `artifact_diff.py` compares `m0_r18_<m>_w1` against `c0_r18_<m>_ps1`, and `m0_r17_c8_<m>_w1` against
    `c0_r17_c8_<m>_ps1`.
  - Expected: identical, all four. A difference stops M0: the probe changed something besides its variable.
- [ ] **Step 3: Each probe moves only its own variable.** Per build and entry:
  - epochs from `sbx_model.epochs`;
  - TXN op counts by opcode from `txn_decode.py` (the decoder's op list for each entry's `.ctrltext` / instruction
    binary);
  - payload bytes from the `.ctrlpkt.bin` size.

  Write `$TMPDIR/m0_check.py` against the decoders' real API (`sync_model.load`/`instances`/`_local`,
  `txn_decode.decode_file` → the op list (`decode(bytes)` → `(header, ops)`), `op.kind` in `W, BW, MW, SYNC, PATCH,
  ...`, `sbx_model.words`;
  review r1-exec I2):

```python
# usage: m0_check.py <w1 prj> <probe prj> <waves> <repeats>: per entry, epochs, TXN op counts by kind and payload
# words, probe vs w1; exit 1 unless the probe moved exactly its own variable.
import collections, sys
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import sbx_model, sync_model, txn_decode
a, b, W, K = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])


def ops(prj, e):
    inst, _ = sync_model.instances(prj)
    return collections.Counter(op.kind for op in txn_decode.decode_file(sync_model._local(prj, inst[e]["TXN_ctrl_code_file"])))


def enable_cols(entry):
    # the control pushes of the second push group (groups split by syncs): the enable phase of a W1 (c0-equivalent) entry
    groups, cur = [], []
    for x in entry.events:
        if isinstance(x, sync_model.Push) and x.control:
            cur.append(x.col)
        elif isinstance(x, sync_model.Sync) and cur:
            groups.append(cur); cur = []
    return set(groups[1]) if len(groups) > 1 else set()


ma = {e.name: e for e in sync_model.load(a).runlist}
ok = True
for e in sync_model.runlist(b):
    ea, eb = len(sbx_model.epochs(a, e)), len(sbx_model.epochs(b, e))
    oa, ob = ops(a, e), ops(b, e)
    pa, pb = len(sbx_model.words(a, e)), len(sbx_model.words(b, e))
    tokens = sum(isinstance(x, sync_model.Push) and x.token and x.source == "host" for x in ma[e].events)
    want_ops = oa.copy(); want_ops["MW"] += K * tokens
    want_ep = ea + (min(W, len(enable_cols(ma[e]))) - 1 if W > 1 else 0)
    good = eb == want_ep and ob == want_ops and pa == pb
    ok &= good
    print(e, f"epochs {ea}->{eb} (want {want_ep})", f"ops {dict(oa)} -> {dict(ob)}", f"token_pushes={tokens} extra_MW={ob['MW'] - oa['MW']} (want {K * tokens})", f"payload_words {pa}->{pb}", "OK" if good else "BAD")
sys.exit(0 if ok else 1)
```

  - Measured on `c0_r18_off_ps1` `config_1` (review r1-exec): `BW 144, PATCH 144, W 40, MW 32, SYNC 32`. That
    gives 32 token pushes, one controller-id `MW` each, so K=16 adds 512 `MW` per entry.
  - For the wave probes, the expected op counts by kind equal those of W1. BD IDs may be reassigned, so blockwrite
    *contents* may differ, and only counts by kind are compared.
  - Expected: every W and K build `OK`:
    - W2/W4/W8 give epochs +1/+3/+7 per entry (8 enable columns), identical op counts and identical payload;
    - K4/K16 give identical epochs, `MW` + K × (token pushes), and identical payload.
  - Ledger the per-entry ops added (K × token pushes): M0's per-op slope divides by this number.
  - The driver (review r2-exec M6), every probe arm against its W1 null:

```bash
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration
while read rung dir flags; do case $dir in *_w1) continue;; esac
  v=${dir##*_}; case $v in w*) W=${v#w}; K=0;; k*) W=1; K=${v#k};; esac
  d=$( [ $rung = 17 ] && echo 17-whole-array-matmul || echo 18-reconfig-scaling )
  a=$(ls -d $d/${dir%_*}_w1/*.prj | head -n 1); b=$(ls -d $d/$dir/*.prj | head -n 1)
  python3 $TMPDIR/m0_check.py $a $b $W $K > $TMPDIR/m0_check_$dir.txt; echo "$dir W=$W K=$K rc=$?"
done < $TMPDIR/m0_arms.txt | tee $TMPDIR/m0_check_rc.txt
```

    Expected: every line `rc=0`.

- [ ] **Step 4: Gates on every `m0_` build except the W1 nulls** (identical to `c0_`): `sync_sat.py` GREEN, deliver,
  wormhole SAFE, reach, the same commands as Task 6 Step 5. Then make the `m0_` dirs read-only.

---

### Task 9: G1 on device, rungs

**Files:** none.

**Interfaces:**
- Consumes: `$TMPDIR/g1_devrun.txt` (every line gated, every line carrying its dir's build flags).
- Produces: `$TMPDIR/g1_dev_table.txt`.

- [ ] **Step 1: The first runs, one entry each, for both merge shapes** (review r1-safety I3). The smallest changed
  design with a one-entry host is a rung 20 class.
  - `$X`: the first class, in `sync_model.runlist` order on `g1_r20_off_ps1`, whose entry lost its enable epoch
    (Task 6 Step 4's per-entry list).
  - `$Y`: the same on `g1_r20_column_ps1`. The column merge (the dedup's proof AND, and a multicast enable at the
    chain tail) is a second mechanism, so it gets its own one-entry first run.
  - Ledger both.

```bash
X=<class>; Y=<class>; bash $TMPDIR/c_batch.sh pre g1a || exit 1
bash $TMPDIR/c_run1.sh 20 g1_r20_off_ps0 "MODE=off PARALLEL_SHIMS=0 MERGE_ENABLE=1" "ENTRY=$X WARMUP=0 ITERS=1 TIMEOUT=10000" g1a; echo "exit=$?"
bash $TMPDIR/c_run1.sh 20 g1_r20_off_ps1 "MODE=off PARALLEL_SHIMS=1 MERGE_ENABLE=1" "ENTRY=$X WARMUP=0 ITERS=1 TIMEOUT=10000" g1a; echo "exit=$?"
bash $TMPDIR/c_run1.sh 20 g1_r20_column_ps0 "MODE=column PARALLEL_SHIMS=0 MERGE_ENABLE=1" "ENTRY=$Y WARMUP=0 ITERS=1 TIMEOUT=10000" g1a; echo "exit=$?"
bash $TMPDIR/c_run1.sh 20 g1_r20_column_ps1 "MODE=column PARALLEL_SHIMS=1 MERGE_ENABLE=1" "ENTRY=$Y WARMUP=0 ITERS=1 TIMEOUT=10000" g1a; echo "exit=$?"
bash $TMPDIR/c_batch.sh post g1a
```

  - Run one command at a time, and check each exit before the next: 0 continues; 5 gets one re-run; 3, 4 or a second
    5 stops, and the post bracket runs.
  - Expected: all four exit 0 (`result=PASS`, 0 timeouts), and both brackets exit 0.
- [ ] **Step 2: Every changed arm.** Inside `c_batch.sh pre g1b` / `post g1b`, one line of `g1_devrun.txt` at a time,
  in order, with the line's make flags and its run vars: the default `WARMUP=1 ITERS=6 TIMEOUT=60000`, plus
  `ENTRY=` for rung 20.
  - The one rule applies after each run.
  - Expected: every run exits 0, and both brackets exit 0. Record `$TMPDIR/g1_dev_table.txt` (arm, entries, rc,
    timeouts, result).

---

### Task 10: G1 on llama, device

**Files:** none.

- [ ] **Step 1: Before the first llama run.**
  - amd-iron is unchanged (Task 7 Step 2's check).
  - `python3 $TMPDIR/c_llama_stamp.py <m> build_elf/<m> $TMPDIR/llama_stamp_g1_<m>.txt` exits 0 for the arm,
    under `AIECC_EXTRA_FLAGS="--dump-intermediates --ctrlpkt-merge-enable"`. A `STAMP-BAD` arm is NOT RUN, because
    iron would recompile inside the device command.
- [ ] **Step 2: Correctness, `ctrlpkt_parallel` first, then `ctrlpkt_parallel_column`,** each inside its own
  `c_batch.sh` bracket (`g1l`, `g1l2`):

```bash
source $TMPDIR/llama_env.sh; cd $TMPDIR/llama_run; export AIECC_EXTRA_FLAGS="--dump-intermediates --ctrlpkt-merge-enable"
Rl=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt/iron/applications/llama_3.2_1b
m=ctrlpkt_parallel
python3 $TMPDIR/c_llama_stamp.py $m build_elf/$m $TMPDIR/llama_stamp_g1_$m.txt || { echo "$m NOT RUN: stamp"; exit 3; }
bash $TMPDIR/c_batch.sh pre g1l || exit 1
python $Rl/reconfig_correctness.py llama-dummy/model.safetensors llama-dummy/tokenizer.model --reconfig-method $m --out $TMPDIR/llama_logits_g1_$m.npy > $TMPDIR/g1l_$m.log 2>&1; echo "rc=$? compiled=$(grep -ac 'aiecc\|Compiling' $TMPDIR/g1l_$m.log)"
python3 -c "import numpy as n; print('bit-identical', n.array_equal(n.load('$TMPDIR/llama_logits_expand.npy'), n.load('$TMPDIR/llama_logits_g1_$m.npy')))"
bash $TMPDIR/c_batch.sh post g1l
```

  - Expected: `STAMP-OK`, `rc=0 compiled=0`, `bit-identical True`, and both brackets exit 0.
  - The llama host has no dispatch timeout, so a hang blocks it: never interrupt it, stop and tell the user.
  - A nonzero rc stops with no re-run. A completed run with `bit-identical False` is a mismatch and gets one re-run.
  - A failure because the run cannot write into the read-only dir means stop and report (the protection needs
    another form).
- [ ] **Step 3: `ctrlpkt_parallel_span`,** in its own bracket (`g1l3`), the same command and checks (review r2-exec
  I3: its single-column entries merge, so it is a changed arm).
- [ ] **Step 4:** Ledger `$TMPDIR/g1_llama_correct.txt`.

---

### Task 11: M0 on device, and the campaign

**Files:** none.

**Interfaces:**
- Consumes: the gated `m0_` builds, and `d1_r18_off_ps1` (the A/A partner, byte-identical to `c0_r18_off_ps1` by
  Task 6 Step 2).
- Produces:
  - `$TMPDIR/cp_m0r18.txt` and `$TMPDIR/cp_m0r17.txt`, with the raw `.samples` files;
  - the offline parse `$TMPDIR/m0_result.txt`.

- [ ] **Step 1: Correctness of each probe build, one run each** (the probes are new sequences).
  - Inside `c_batch.sh pre m0a` / `post m0a`, run `bash $TMPDIR/c_run1.sh <rung> <dir> "<the dir's m0_arms.txt
    flags>" "WARMUP=0 ITERS=1 TIMEOUT=10000" m0a` for every non-W1 arm.
  - Order: rung 18 `off` W2, W4, W8, K4, K16, then `column`, then rung 17 the same way.
  - **A recorded deviation from the one-entry first run** (review r1-safety M6). The rung 18 host dispatches its
    eight configurations per pass and rung 17 has one entry, so a rung 18 probe's first run is one pass. That is
    accepted because:
    - each probe only adds drains between chains of an epoch that is already drained, or repeats an identical
      write;
    - `sync_sat.py` is GREEN on every probe build (Task 8 Step 4);
    - the W2 run is checked before W4.
  - Expected: every run exits 0.
- [ ] **Step 2: The campaigns, frozen protocol, interleaved and paired.** Each rung has its own arms file.
  - The rung 18 file includes the `W1` null and one A/A partner, `d1_r18_off_ps1`, run with its own build flags. A
    `c0_` dir cannot be a campaign arm after Task 3 (Global Constraints; review r1-exec C1).

```bash
{ for m in off column; do for v in w1 w2 w4 w8 k4 k16; do echo "18 m0_r18_${m}_$v $(grep " m0_r18_${m}_$v " $TMPDIR/m0_arms.txt | cut -d' ' -f3-) WARMUP=20 ITERS=30"; done; done
  echo "18 d1_r18_off_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=1 WARMUP=20 ITERS=30"; } > $TMPDIR/m0_r18_campaign_arms.txt
{ for m in off column; do for v in w1 w2 w4 w8 k4 k16; do echo "17 m0_r17_c8_${m}_$v $(grep " m0_r17_c8_${m}_$v " $TMPDIR/m0_arms.txt | cut -d' ' -f3-) WARMUP=20 ITERS=30"; done; done
  echo "17 d1_r17_c8_off_ps1 COLS=8 CTRL_MCAST=off PARALLEL_SHIMS=1 WARMUP=20 ITERS=30"; } > $TMPDIR/m0_r17_campaign_arms.txt
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration
for l in $(cut -d' ' -f2 $TMPDIR/m0_r18_campaign_arms.txt); do f=$(grep " $l " $TMPDIR/m0_r18_campaign_arms.txt | cut -d' ' -f3-); (cd 18-reconfig-scaling && make BUILDDIR=$l $f all > $TMPDIR/m0_noop_$l.log 2>&1; echo "$l rc=$? steps=$(grep -c '==>' $TMPDIR/m0_noop_$l.log)"); done
for l in $(cut -d' ' -f2 $TMPDIR/m0_r17_campaign_arms.txt); do f=$(grep " $l " $TMPDIR/m0_r17_campaign_arms.txt | cut -d' ' -f3-); (cd 17-whole-array-matmul && make BUILDDIR=$l $f all > $TMPDIR/m0_noop_$l.log 2>&1; echo "$l rc=$? steps=$(grep -c '==>' $TMPDIR/m0_noop_$l.log)"); done
cd 19-ctrl-multicast-bench/tools
bash $TMPDIR/c_batch.sh pre m0r18 || exit 1
python3 campaign.py $TMPDIR/m0_r18_campaign_arms.txt --reps 60 --seed 1818 --tag m0r18 --samples > $TMPDIR/m0r18_campaign.out 2>&1; echo rc=$?; tail -n 1 $TMPDIR/cp_m0r18.txt
bash $TMPDIR/c_batch.sh post m0r18
bash $TMPDIR/c_batch.sh pre m0r17 || exit 1
python3 campaign.py $TMPDIR/m0_r17_campaign_arms.txt --reps 60 --seed 1717 --tag m0r17 --samples > $TMPDIR/m0r17_campaign.out 2>&1; echo rc=$?; tail -n 1 $TMPDIR/cp_m0r17.txt
bash $TMPDIR/c_batch.sh post m0r17
```

  - Before the campaigns, every arm must give `rc=0 steps=0` in its no-op `make all` (the loops above). An arm that
    would rebuild would come back NOTRUN inside the campaign, and campaign.py stops on that.
  - **n = 60 repetitions per arm**, from rung 18's own numbers (review r1-exec I6). On the existing
    `cp_r18_pr_{off,column}_ps1` samples (30 reps, 240 samples per invocation):
    - the per-arm q10 sd is 3.8 us, and the sd of a paired difference is 4.8 us;
    - at n = 60, a paired median difference's 95% half-width is about 1.5 us;
    - so the W8 − W1 per-drain slope's half-width is about 0.22 us;
    - K16 adds 512 operations per entry, so the per-operation half-width is about 3 ns.

    Rung 17's A0 calibration (sd 3.749 us per invocation, 30 samples per invocation) is a different quantity: rung
    18's q10 is taken over 240 samples mixing its eight configurations. These are design numbers, not expectations
    of the result.
  - Expected: `CAMPAIGN DONE` for both, every invocation PASS, and every bracket exits 0. A timeout stops the
    campaign with no re-run (campaign.py's rule).
- [ ] **Step 3: Parse offline** (R105: the samples are on disk; the parse never runs inside the loop).
  - Write `$TMPDIR/m0_parse.py` with `lat_stats`: `read_samples`, `invocation_stats(...)["q10"]`, `paired(a, b)`
    over dicts keyed by repetition, as in Plan 1a Task 17 Step 2's inline parse.
  - Per rung and mode, per repetition, take the invocation q10. Paired differences:
    - **Drain:** for W in {2, 4, 8}, `D_W = q10(W) − q10(W1)` per repetition; per-drain cost = median over
      repetitions of `D_W / (added drains)`, with a bootstrap 95% interval (`lat_stats.paired` on the scaled pairs).
      The added drains are the epoch increase Task 8 Step 3 measured (1, 3, 7 with eight enable columns).
    - **Linearity (reported):** the three per-drain estimates side by side, and an OLS slope of the paired
      differences on added drains (0, 1, 3, 7) with a repetition fixed effect.
    - **Operation:** `D_K = q10(K) − q10(W1)`; per-op cost = `D_K / (K × token pushes per entry)`, with its
      interval. K4 and K16 on each rung also show linearity.
    - **A/A:** `d1_r18_off_ps1` − `m0_r18_off_w1`, and `d1_r17_c8_off_ps1` − `m0_r17_c8_off_w1` (review r2-exec M4). Its interval must contain 0 (the two builds are identical). A
      nonzero A/A means the instrument is not sound for this campaign, and is reported as such.
    - **Sibling check (R106):** the op arms must move the metric monotonically in K. If they do not, the per-op null
      is not trusted.
  - Write `$TMPDIR/m0_result.txt`: per rung and mode, the per-drain and per-op costs with intervals, n, sign counts,
    the A/A, and the statement that the clock was not pinned (default power mode).
  - **What the drain number is** (review r1-exec I5; R71). Splitting the enable epoch into waves adds a host sync
    round trip per wave. It also serializes the enable chains' transfers, which otherwise overlap across the eight
    shims. So the measured quantity is the cost of an *enable-epoch drain, including its un-overlapped chain time*:
    about `RT + Te` per extra wave (host round trip plus one column's enable-chain time). G1 saves
    `RT + max Tc + max Te - max(Tc + Te)`, which is `RT` on rung 18's identical columns. So the M0 drain is an
    upper bound on G1's saving per configuration, and Task 12 reports its reading as the range `[RT, RT + Te]`
    (review r2-exec I7).
    - Report `off` (4 enable BDs per column) and `column` (1 per column) side by side. Their difference is read as
      the transfer component, a hypothesis labelled as one.
    - The operation is a pre-push `maskwrite32`. A config-epoch drain also loses config overlap, and other op kinds
      may cost differently. No other drain or op inherits these numbers.

---

### Task 12: G1's latency effect, paired (reported, not gated)

**Files:** none.

The reference arms are the `d1_` dirs (byte-identical to `c0_`, Task 6 Step 2), each with its own build flags. The
G1 arms are the `g1_` dirs with their flags plus `MERGE_ENABLE=1` (Global Constraints; review r1-exec C1, C2).

- [ ] **Step 1: Rung 18.**
  - Arms: `d1_r18_<m>_ps1` and `g1_r18_<m>_ps1` for `m` in `off`, `column`, each line `18 <dir> <g1_arms.txt flags
    for r18_<m>_ps1>[ MERGE_ENABLE=1] WARMUP=20 ITERS=30`.
  - Run the no-op `make all` check on each arm first (as Task 11 Step 2), then the campaign: 60 repetitions,
    seed 1819, tag `g1r18`, inside a `c_batch.sh` bracket.
  - Parse offline: `g1 − d1` q10 per mode, paired, with interval and signs.
  - Next to it, the M0 reading, labelled a model reading, not a measurement: a range for the 1 enable-epoch drain
    removed per configuration. The upper end is Task 11's per-drain cost for the same mode (`RT + Te`). The lower
    end subtracts the `Te` estimate (the `off` − `column` per-drain difference, scaled per enable BD). Plus the removed controller-id
    `MW` count (counted from the TXN as in Task 8 Step 3) × the per-`MW` cost. Other removed op kinds (the enable
    pushes' `W`, the `SYNC`s) are listed by count with no cost attached, since no measured cost covers them
    (review r1-exec M7).
- [ ] **Step 2: Rung 20** (one class per mode): `$X` for `off` and `$Y` for `column`, both from Task 9 Step 1.
  - Arms: `d1_r20_<m>_ps1` and `g1_r20_<m>_ps1` (flags `MODE=<m> PARALLEL_SHIMS=1`, plus `MERGE_ENABLE=1` for
    `g1_`), with `ENTRY=<class> WARMUP=20 ITERS=30`.
  - 60 repetitions, the same no-op check first, parsed the same way.
- [ ] **Step 3: Llama** (`ctrlpkt_parallel`, `ctrlpkt_parallel_column`, `ctrlpkt_parallel_span`), c0 against G1,
  interleaved.
  - **Write `$TMPDIR/g1_llama_ab.py`** from Plan 1a Task 18 Step 3's full listing (`ctrl-delivery-plan-1a.md`, the
    `g3_llama_ab.py` block; that script was specified, never produced, review r1-exec I3). Change:
    - the version names `c0`/`g3` → `c0`/`g1`, and the output to `$TMPDIR/g1_llama_ab.txt`;
    - `ARMS` to the three arms;
    - the stamp reference per version: `llama_stamp_<m>.txt` for c0, `llama_stamp_g1_<m>.txt` for g1;
    - `AIECC_EXTRA_FLAGS` per version: `--dump-intermediates` for c0, `--dump-intermediates --ctrlpkt-merge-enable`
      for g1. It is used both in the stamp check and in the device command's environment.

    Everything else stays: the per-invocation stamp check, the hash before and after, stop with no re-run, and
    leaving `build_elf/<m>` pointing at the G1 build at the end.
  - **Move the G1 builds aside first.** Task 7 left them at `build_elf/<m>`. For each arm: `chmod u+w build_elf/$m
    && mkdir -p build_elf_g1 && mv build_elf/$m build_elf_g1/$m && chmod a-w build_elf_g1/$m`, then assert that
    `build_elf/$m` is gone and `build_elf_g1/$m` exists. The script's symlink then switches `build_elf/<m>` between
    `../build_elf_c0/<m>` and `../build_elf_g1/<m>`.
  - Record the modes first (`stat -c '%a %n' build_elf_{c0,g1}/*/fused_op.elf`).
  - Run it under `source $TMPDIR/llama_env.sh`, inside `c_batch.sh pre g1ab` / `post g1ab`, with
    `python3 $TMPDIR/g1_llama_ab.py > $TMPDIR/g1_llama_ab.out 2>&1`. 10 repetitions, as there.
  - Expected: `AB DONE`, and the paired differences recorded as measured. If the first symlinked invocation
    recompiles or fails, stop the campaign, restore the directory, and record that llama's latency effect was not
    measured and why.
- [ ] **Step 4:** Ledger all three, with the M0 reading beside each.

---

### Task 13: records

**Files:**
- Modify: `$R/18-reconfig-scaling/README.md` (a section "M0: the cost of a drain and of an operation"; a section
  "G1: merge-enable")
- Modify: `$R/17-whole-array-matmul/README.md` (M0 at C=8; G1: no change, and why)
- Modify: `$R/19-ctrl-multicast-bench/README.md` (a section "G1 (merge-enable): checker, merge, gates and device";
  the Softmax argument; FG1 / FG1b test names)
- Modify: `$R/20-decode-union/README.md` (G1 per class)
- Modify: `$R/docs/ctrl-delivery-cleanup-spec.md` (a dated "G1 and M0 as built" note under "Revision 5": the
  mechanism and its deviations from the G1 section)
- Vault (the workspace branch worktree `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian`, never `~/obsidian`):
  - `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md`: a dated Progress entry;
  - `1-maps/ctrl-pkt/ctrl-pkt.md`: Status;
  - `0-notes/ctrl-pkt/topic-delivery-overheads.md`: the task list's item 1.1 done and item 2 done.

- [ ] **Step 1: Repo READMEs,** written from the ledger (single source: the numbers live in the rung README; the
  vault links to them, D6).
  - The G1 sections: the rule, the checker's reasons census, the identity table (d1: 76/76 identical; g1:
    predicted vs got), epochs per changed arm, the gates, the device table, the Softmax argument, and the paired
    latency with the M0 reading.
  - The M0 section: the probe definitions (labelled as probes), the arms, the null-probe identity, the per-entry
    variables moved, n, and the results with intervals and scope.
  - The deviations from the spec's G1 text, stated positively:
    - host-`set_lock`-rooted gates are unprovable in this build;
    - the merge is all-or-nothing per configuration;
    - no strict mode: nothing consumes one, and every unproved core gets a remark;
    - xroute and array keep the epoch through the own-column condition.
- [ ] **Step 2: Commit** `reconfig: G1 and M0 -- records (rung READMEs, spec note)`, after `pre-commit`.
- [ ] **Step 3: Vault.**
  - Progress entry, hub Status, topic task list (with the mlir-aie hash).
  - Merge `main` into the workspace branch and resolve (P20), then `vault-land obsidian ctrl-pkt-reconf-bcast-0`.

---

### Task 14: whole-branch review

- [ ] A fresh reviewer reads every commit of this plan (`git log 2e4b83b90..HEAD`) and the records against the spec
  and this plan. It confirms:
  - every changed arm's device PASS is in the table;
  - the identity claims match the files;
  - no number in a README lacks its ledger source;
  - the Softmax argument is on the artifact.

  Findings are fixed and re-reviewed until a round finds none (R10).

---

## Falsifier map

| id | where it is shown red |
|---|---|
| FG1-a (a core that starts without waiting on host data) | Task 1: `unproved_store_first`; the guard defeated in Step 5 makes it prove |
| FG1-b (Produce-acquire first, then a store) | Task 1: `unproved_produce_first_store` |
| FG1-c (a gating lock in a neighbour column) | Task 1: `unproved_neighbour_column_lock` |
| a gating lock on another tile of the same column | Task 1: `unproved_same_column_other_tile_lock` |
| acquire-equal on `init > v` taken as a gate | Task 1: `unproved_acquire_equal_init_above` |
| an acquire that does not wait (non-blocking; BD `acq_en = false`) | Task 1: `unproved_nonblocking`, `unproved_bd_acq_disabled` |
| a host MMIO write to the core's tile | Task 1: `unproved_host_write32` |
| FG1-d (a lock released by an ungated core) | Task 1: `unproved_ungated_producer_core` |
| FG1b (a cross-column enable merged) | Task 3: the lowering refuses (`merge_span_prefix`, `merge_cross_sourced`), and `deliver.py` is RED (ORDER) on a forced merge (`test_fg1b_forced_span_enable_merge_is_order`), with a harmless plant through the same harness GREEN (`test_fg1b_control_harmless_edit_is_green`) |
| partial proof merges | Task 3: `merge_partial` |
| a multicast enable keeps a proof one member lacks | Task 2: `dedup_one_member_unproved` |
| the default path changed | Task 6 Step 2 (76 arms) and Task 7 Step 1 (llama) |
| a probe moves more than its variable | Task 8 Steps 2-3 |
| the latency instrument | Task 11 Step 3: the A/A and the op-arm sibling check |

## Spec coverage

| spec (G1, Revision 5 M0, gate) | task |
|---|---|
| opt-in `--ctrlpkt-merge-enable` | 3 |
| enable destination inside its shim's stream; spanning shims keep the epoch | 3 (the own-column condition), FG1b |
| the precondition per configuration (gating acquire, host-fed release, own column, side effects) | 1 |
| host `write32`/`set_lock`-rooted gate and the Softmax slack | 1 (unprovable), 7 Step 4 |
| decidability: after objectFifo lowering, before core-to-standard; verdict as an attribute; external call and `elf_file` unprovable | 1, 3 |
| a configuration it cannot prove keeps its epoch, with a remark | 3 |
| default off, byte-identical | 6 Step 2, 7 Step 1 |
| FG1, FG1b red | 1, 3 |
| the checker green on the gated rung cores | 6 Step 3 (rungs 18, 19, 20 prove; rung 17 does not, reason recorded) |
| one epoch fewer per proved configuration | 6 Step 4, 7 Step 3 |
| `sync_sat.py` green on every dispatched runlist | 6 Step 5, 7 Step 3, 8 Step 4 |
| device PASS on every arm the option changes | 9, 10 |
| M0: drain slope at a fixed op count, op slope at a fixed epoch count, rung 18 and rung 17 C=8, paired, interleaved, default power mode, frozen protocol | 4, 8, 11 |
| every kept item measured and reported | 12 |

## Review round 1

Two independent reviews of `080c8135f`, on separate axes:
- `.superpowers/sdd/ctrl-delivery-plan-g1-m0/plan-review-r1-safety.md`: G1 safety and soundness, no Critical;
- `plan-review-r1-exec.md`: executability and measurement validity, 3 Critical.

Every finding is adopted.

| finding | disposition |
|---|---|
| exec C1: `c0_` dirs go stale for make after Task 3 (`common.mk`, and the aiecc binary for rung 20), so campaign arms on them are NOTRUN | Global Constraints: `c0_` is a file reference only after Task 3; the `d1_` dirs are the run-time references (Tasks 11, 12); a no-op make check before each campaign; rung 20's flag and binary tracking corrected |
| exec C2: `g1_` device runs omitted `MERGE_ENABLE=1` | Global Constraints: a dir's make flags are its build flags; Tasks 6 Step 7, 9 and 12 carry them |
| exec C3: FG1b dropped the prefix awaits (a re-test of an existing hazard); its control could not reach `deliver.py` | Task 3 Step 6: drops the awaits just before the enable push, located as the last control push before data; a harmless-edit control test |
| exec I1: the rung 19 predictor keyed on names | Task 6 Step 3: predicted from the make flags (`g1_predict.py`) |
| exec I2: invented helper APIs | Task 6 Step 6 (`g1_order.py`) and Task 8 Step 3 (`m0_check.py`) rewritten on `sync_model.load`, `match_syncs`, `txn_decode.decode_file`, `sbx_model.words` |
| exec I3: `g3_llama_ab.py` never produced; `build_elf_g1` never created | Task 12 Step 3: write it from Plan 1a's listing; move the G1 builds aside first |
| exec I4: lit fixtures without enables; unmatched CHECKs; a count that also matched config pushes | Tasks 2, 3, 4: enables added; the BD print form and a `CHECK-NEXT` to the app op; whole-sequence counts |
| exec I5: the wave probe's drain includes lost enable-chain overlap | Task 11 Step 3: the measured quantity is defined as an enable-epoch drain including it; `off` and `column` side by side; Task 12 uses the same definition |
| exec I6: design numbers borrowed from rung 17's single-arm sd | Task 11 Step 2: rung 18's paired sd 4.8 us, half-width about 1.5 us at n = 60 |
| exec I7: census read a file that is not dumped | Task 6 Step 3: `input_with_addresses.mlir` |
| exec M1, M2 (option category; `method` out of scope) | Tasks 3, 4: `inline cl::opt` with no category; the global `reconfigMethod` captured |
| exec M3 (an unreachable message) | Task 1: removed |
| exec M4 (rung 17's reason) | Task 6 Step 3: the first effectful op, recorded as reported |
| exec M5 (`llama_gates.sh` overwrites A0 logs) | Task 7 Step 3: kept aside and restored |
| exec M6 (`$T` in Task 6) | Task 6 preamble defines it |
| exec M7 (per-op cost applied to every op kind) | Task 12 Step 1: only removed `MW`s are costed; other kinds listed by count |
| exec M8 (one K level on rung 17) | Task 8: rung 17 K4 added |
| exec M9 (the stale "<= 6 BDs" comment) | Task 3 Step 3: corrected (worst case 10) |
| exec M10 (a reinstall after Task 6) | Global Constraints: rebuild into fresh dirs and re-gate |
| exec M11, M12 (hypotheses: core recompiles; array may merge) | Task 6 Steps 1 and 3: stated, and caught by the identity measurement |
| safety I1: a lock on another tile of the same column accepted | Task 1: every lock up to the gate, and every BD acquire, on its own tile; lit case |
| safety I2: acquire-equal with `init > v` taken as a gate | Task 1: gate iff `init < v`; lit case |
| safety I3: no one-entry first run for the column merge | Task 9 Step 1: `g1_r20_column_ps0`/`ps1` one-entry runs |
| safety I4: the order check was weaker than the claim | Task 6 Step 6: every pre-data control push closed by its matched sync before the first data push |
| safety M1 (non-blocking acquire; `acq_en = false`) | Task 1: refused; lit cases |
| safety M2 (host MMIO lock writes not caught) | Task 1: a core whose tile a runtime-sequence MMIO write targets is unprovable; lit case |
| safety M3 (zeroing applies to tiles with a core) | Task 1: `getCoreOp()` guard |
| safety M4 (array may merge, safely) | Task 6 Step 3: stated as an explained change |
| safety M5 (same-trail dependency of the column merge) | Task 3 merge comment; Task 6 Step 5: `deliver.py`'s ORDER check verifies it per build |
| safety M6 (M0 first runs not one entry) | Task 11 Step 1: a recorded deviation with its argument |
| safety M7 (ps0 controls without their own sync_sat run) | Task 6 Step 5: inheritance stated |
| safety M8 (keep rung 20's 12-class list off the device) | Task 6 Step 7: stated |

## Review round 2

Two fresh independent reviews of `7c844a50a`:
- `.superpowers/sdd/ctrl-delivery-plan-g1-m0/plan-review-r2-safety.md`: no Critical, 1 Important, 5 Minor;
- `plan-review-r2-exec.md`: no Critical, 7 Important, 8 Minor.

No Critical in either, so review has converged. Every finding is adopted.

The safety reviewer re-derived the checker's verdicts on the dumped insertion-point IR, with the round-1 rules:
- r18 off 256/256 cores proved;
- r20 off 76/76;
- r19 c2 off 8/8, and dma_f4 off 16/16;
- r17 C=8 column 0/32 (`zero_i32` before the gate);
- llama `ctrlpkt_parallel` 102/103 (only `op9_Softmax`).

| finding | disposition |
|---|---|
| safety I1: `proved_producer_core` gated on another tile's lock | Task 1: the lock is on the consumer's tile, released by the producer core; the rule "never relax a checker rule to pass a test" added |
| safety m2: host ops outside the named list pass; relay DMA tiles unchecked | Task 1: a runtime-sequence allow-list (anything else refuses the device's cores); the host-tile check applied to relay DMAs |
| safety m3: the order check ignored host writes | Task 6 Step 6: starts at the first data push or host write, and requires a control push before it |
| safety m1, m4, m5 (held; hypothesis; wording) | m5 fixed (own-tile comment); m1 and m4 need no change |
| exec I1: `m0_check.py` indexed the op list twice | Task 8 Step 3 fixed; a driver loop added (M6) |
| exec I2: the FG1b locator found no data push on the real fixture | Task 3 Step 6: data ops include `dma_configure_task_for` (checked offline: ORDER at (1,2), (1,3)) |
| exec I3: single-column span entries merge | Architecture, Task 6 Step 3 (span predicted from the c0 epochs), Task 7 (about 81 llama span entries), Task 10 Step 3 and Task 12 Step 3 (llama span device-run and measured), Budget |
| exec I4: Softmax's remark is the host-MMIO one | Task 7 Steps 3-4: both rules refuse it; the census is read from the artifact |
| exec I5: `merge_cross_sourced` built on a span fixture | Task 3: built from case 1 with `ctrl_pkt_src_col` |
| exec I6: `elf_file` stubs break the expand test | Task 2: no stubs |
| exec I7: the M0 drain is an upper bound on G1's saving | Task 11 Step 3 and Task 12 Step 1: the reading is a range `[RT, RT + Te]` |
| exec M1-M8 | the empty-enable guard in the wave probe; this tree's `npu.write32` spelling; the llama census from `input_with_addresses.mlir`; a rung 17 A/A arm; `$Y` for column in Task 12; the `m0_check` driver; aie-opt's actual message and no rebuild in Task 1 Step 3; regex CHECKs for the repeated maskwrites |

