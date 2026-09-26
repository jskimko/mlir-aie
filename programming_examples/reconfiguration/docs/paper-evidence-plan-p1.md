<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Paper evidence, increment 1: per-arm counts, the serial tile sort, rung 18 hygiene, the rung 18 floor, the split-await probe (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal.** Five increments the paper draft needs from this repo, each a task with its own commit:
- **A (T5 + T11).** `arm_counts.py`: exact per-entry counts of a built arm, read from its artifacts.
- **B (T3 = spec K1).** `--ctrlpkt-sort-tiles=auto|on`, so a serial arm can be timed at matched sort.
- **C (T1, rung part).** Rung 18's serial artifact tag matches its mode (`_ser`), and `run_campaign.sh` stops
  writing outside the workspace.
- **D (claim #18).** A rung 18 data-only floor (`DATA=1`), as rung 17 has.
- **E (T4).** A hidden measurement probe `--ctrlpkt-probe-split-await=k` that varies the awaits per lane at a fixed
  payload.

**Scope.**
- This plan covers items A-E of `.superpowers/sdd/paper-reqs/paper-requirements-map.md` §5, in that order.
- Out of scope: see "Out of scope" at the end. Each entry gives its reason, and the entries that need the user say
  so.

**Architecture.**
- **A.** A new CLI, `$T/arm_counts.py`, composes the readers the safety gate already trusts:
  - `txn_decode` gives op kinds, pushes, BD writes and LOAD_PDIs;
  - `sync_model` gives the control pushes and the payload writes they deliver;
  - `sync_sat.match_syncs` pairs control awaits to their pushes;
  - `sbx_model.epochs` gives transfers, epochs and busiest-shim words.

  An enable epoch is one whose every payload write is a core enable (Core_Control bit 0 on a core tile). `--resets`
  lists the LOAD_PDIs of each entry and the devices they name, with the ELF's sha256. It adds no new model of the
  hardware.
- **B.** `CtrlpktSortTiles::On` is OR'd into the one gate that decides whether `aie-sort-control-packets-by-tile`
  runs (`tools/aiecc/IRTransforms.h:1210`). `auto` passes `false`, so the default pipeline is unchanged.
  - Rung knob: `SORT=on` in `common/common.mk`.
  - Rung 18 tags the one arm the knob changes (serial `off`) as `_sort`.
- **C.** Rung 18 Makefile only: `par_tag` → `ser_tag` (`_ser` on `PARALLEL=0`, as rung 17 does).
  - Identity is measured by content: `artifact_diff.py` gains `--map OLD=NEW`.
  - `run_campaign.sh` defaults `OUT` to `$TMPDIR` and stops piping `xrt-smi validate` into `grep -q`.
- **D.** Rung 18 gains:
  - `DATA=1`: aiecc `--data-only-entries`, tagged `_data`;
  - `DATA_ENTRY=1`: the host flag `--data-entry 1`, where `test.cpp` times `main:config_<i>_data` between untimed
    `_cfg` and `_clr` dispatches.

  `sbx_model.design_device` resolves a part entry to its parent's design device, so `sync_sat.py` can gate the
  dispatched runlist. Today it refuses one; measured on rung 17 `fl_col8`: "no runtime sequence 'sequence_cfg'".
- **E.** `aie-ctrl-packet-to-dma{split-await=k}` cuts each column's config chain into min(k, config BDs of that
  column) sub-chains of near-equal BD count.
  - Wave j pushes sub-chain j of every column, then awaits them all, so the lanes stay parallel.
  - Offsets and lengths are unchanged, so the payload and the one-BD-one-tile rule hold.
  - Merged enables (G1) ride a column's last sub-chain.
  - Phases carrying a cross-column prefix are not split.
  - The enable phase and the teardown are not split.

  Hidden aiecc flag `--ctrlpkt-probe-split-await=k`; rung knob `PROBE_SPLIT=k`.

**Tech stack:** C++17 (MLIR passes, aiecc), lit/FileCheck, Python 3 (unittest, the rung 19 tools), GNU make, XRT and
`xrt-smi`.

**Inputs:**
- requirements map (§1 rows T1, T3, T4, T5, T11, #18; §5 order);
- paper feed `/home/kimko/aie2p-gmk/ctrl-pkt-paper-0/obsidian/1-maps/ctrl-pkt/paper-inband-reconfig-tasks.md` (TK)
  and `-draft.md` (D, r5);
- cleanup spec `docs/ctrl-delivery-cleanup-spec.md` "K1" (:406-415) and FK1 (:644);
- format model `docs/ctrl-delivery-plan-g1-m0.md`;
- ledger `$TMPDIR/g1_ledger.md`.

**Facts verified offline for this plan (2026-09-26):**
- All at HEAD `e031c3712`, read-only, scratch in `$TMPDIR/p1_plan_whatif`.
- Rung 18 `config_1`, reproduced from `d1_` with `sbx_model`, matches README :440-444:
  - `off` serial: 287 epochs = 287 transfers;
  - `off` shim-parallel: 3 / 128, busiest words [1873, 12, 252];
  - `column`: 3 / 112, [988, 3, 252];
  - `span`: 4 / 98, [295, 693, 3, 252];
  - bytes 68384 / 39776 / 31432.
- Control awaits: 287 (serial `off`), 24 (`off`/`column` ps1), 18 (`span` ps1); 16 on `g1_r18_{off,column}_ps1`,
  whose enable epoch is gone.
- The aie-opt what-if of the serial pipeline on `d1_r18_off_ps0/npu_materialized.mlir` gives `config_1` memcpys
  287 without the sort and 128 with it.
- Llama `build_elf_c0/ctrlpkt_parallel`: 322 entries, 290 with an enable epoch. The 32 without are the 16
  `StridedCopy` and 16 `Repeat` entries, which have no cores.
- Rung 18 per-column config BDs are 6 on every column (shim, memtile, 4 cores). k=8 is therefore capped at 6, which
  is D:246's "k equal to the tiles per column".
- The ELF holds no artifact name string, so a rename changes file names only.
- Dry runs of this plan's Python in `$TMPDIR/p1_plan_whatif`, against the fixtures:
  - `arm_counts.py`, the `ArmCounts` tests and `test_split_waves_are_epochs`: 8/8 OK;
  - the `--map` tests and the part-entry test: 3/3 OK;
  - `sync_sat.py` with the new `design_device`, on `fl_col8` parts: `GREEN entries=3 findings=0`.

  The dry runs reproduce every number in Task A Step 5 except llama, which was checked with the same logic:
  290 / 322.

## Global Constraints

Reused from `ctrl-delivery-plan-g1-m0.md` "Global Constraints", with this plan's names.

- **Environment.**
  - Every shell starts with `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh`
    (`TMPDIR=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp`). Scratch files go under `$TMPDIR`.
  - The repo is `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie`, branch `ctrl-pkt-reconf-bcast-0`. Paths
    are relative to it unless absolute.
  - `R` = `programming_examples/reconfiguration`; `T` = `$R/19-ctrl-multicast-bench/tools`.
  - The ledger is `$TMPDIR/p1_ledger.md`: every task appends a `## Task X` section with its numbers.
- **Toolchain:** `ninja -C build install > $TMPDIR/p1_ninja_<task>.log 2>&1`.
  - Tasks B and E install once, before their builds.
  - **No install after a task's build campaign has started.** A later install makes that task's rung 20 dirs stale
    (via `$(AIECC_BIN)`), and every dir becomes a file reference only.
- **Lit suite:** `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
  build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion`.
- **Tools suite:** `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`.
- **Before every commit:** `source $TMPDIR/env.sh; pre-commit run --hook-stage pre-push --files <changed files>`.
  - Commit messages are a subject line only, prefixed `reconfig: `, with no AI trailer.
  - One commit per task, when the task is done (for A-E, after its device PASS; for A, after its acceptance). The
    commit includes the task's README section.
- **Identity is a measurement.**
  - `$T/artifact_diff.py` lists every build a change touches, always the same arm with the same flags.
  - The reference is `d1_<arm>`: read-only, built at `e031c3712`, and 76/76 identical to `c0_` (g1 ledger
    Task 6).
  - After Task C, rung 18 serial arms compare with `--map _n16_par=_n16_ser`.
  - An unexplained change is a defect. Being byte-identical is never a reason to narrow a design.
- **Device safety.**
  - A red gate (`sync_sat.py` RED, `deliver.py`, `wormhole.py` UNSAFE, `reach.py`) means no device run.
  - `sync_sat.py` runs on the runlist the device step dispatches, with the same entries. Its green is necessary, not
    sufficient.
  - Every device batch is bracketed by `bash $TMPDIR/c_batch.sh pre <tag>` / `post <tag>`: validate 3 PASSED, and
    no new amdxdna/TDR/timeout kernel line.
  - Never pipe a device command (`xrt-smi`, `test.exe`). Redirect to a file and filter the file.
  - Never interrupt a device command. If one hangs, stop the plan and tell the user. Do not ask for a reboot window.
- **A device run** is `bash $TMPDIR/c_run1.sh <rung> <dir> "<make flags>" "<run vars>" <tag>`.
  - It does a real `make all` that must print no `==>` line, then runs the `./test.exe` command that `make -n run`
    prints. Never `make run`.
  - A list of runs goes through `bash $TMPDIR/g1_devbatch.sh <list> <tag>`: lines are
    `<rung> <dir> <flags> | <runvars>`, default `WARMUP=1 ITERS=6 TIMEOUT=60000`, brackets included.
- **Failures, one rule.** Exit 0 continues.
  - Exit 5 (a completed mismatch) gets exactly one re-run: a pass then is INTERMITTENT, a second failure stops.
  - Exit 3 (NOT RUN) or 4 (timeout / no completed check) stops the batch with no re-run.
  - A timeout also stops the plan.
- **Order.**
  - Within a batch, a design's serial arm runs before its shim-parallel arm.
  - The first run of each change is the smallest design, one entry where the host allows it
    (`WARMUP=0 ITERS=1 TIMEOUT=10000`).
- **Baselines are read-only.** `c0_*`, `d1_*`, `g1_*` and `m0_*` are file references only:
  - `common.mk` changed after they were built (G1 plan "Flag and toolchain tracking"), so a `make` there rebuilds;
  - this plan changes `common.mk` again (B, E) and the rung 18 Makefile (B, C, D).

  Every build goes into a fresh `BUILDDIR`, named in this plan.
- **Flag tracking per rung.** Rungs 17, 19 and 20 have `cmp`-guarded aiecc flag stamps; rung 18 has none. So:
  - rung 18 names every knob that changes its ELF (`_sort`, `_data`, as it names `_mcast`);
  - `PROBE_SPLIT` builds go into a fresh dir per setting, like the M0 probes;
  - a dir's make flags are its build flags every time it is named.
- **Default power mode only.** Never propose, request or run `xrt-smi configure --pmode`. Latency is not a gate in
  this plan; every device step is a correctness run.
- **Done means a device PASS** on every arm a task changes. Offline gates only admit an arm to the device.
- **Builds stay inside the workspace.**

## Budget

- **Builds** (about 184):

  | task | builds |
  |---|---|
  | A | none |
  | B | 76 default + 5 FK1b + 2 sorted arms |
  | C | 6 |
  | D | 6 + 2 floor arms |
  | E | 76 default + 1 merge reference + 4 PAD-0 probes + 5 PAD-4000 arms + 1 rung 19 first-run arm |

- **Disk:** about 55 GB. Task 0 checks that at least 150 GB is free.
- **Device** (about 22 correctness runs):

  | task | runs |
  |---|---|
  | B | 3 |
  | C | 1 |
  | D | 5 |
  | E | 12 |

  No latency campaign.

## Review Focus

1. **`--ctrlpkt-sort-tiles=auto` changes a build (FK1).**
   - A reordered or duplicated gate would move the sort or the dedup for some arm.
   - Pinned by lit `test/aiecc/ctrlpkt_sort_tiles_flag.mlir` (the unset and `auto` TXN and payload `cmp`
     identical) and by Task B Step 5 (76/76 identical against `d1_`).
2. **`SORT=on` on an arm that already sorts changes it (FK1b).** For example, `on` also enabling the dedup, or
   reordering the passes. Pinned by Task B Step 6: five rung 18 arms with `SORT=on`, identical to `d1_`.
3. **A split sub-chain puts a merged enable ahead of a config BD of its column.** The split must also not break a
   tile's BD. Either breaks G1's stream-order argument or the TLAST rule. Pinned by:
   - lit `ctrl_pkt_to_dma_split_await.mlir` prefix `ME` (the enable is the last BD of the column's last sub-chain);
   - `p1_split_check.py` in Task E Step 8 (transfers equal, payload identical, awaits and epochs match the formula).
4. **The split applied to a span prefix phase,** which would break prefix-before-residual. Pinned by lit `diff` on
   `ctrl_pkt_to_dma_prefix_disjoint.mlir` (split-await=4 identical to none).
5. **`arm_counts.py` miscounts the awaits or the enable epochs.** Three ways:
   - counting the data syncs as control awaits;
   - counting a G1 merged epoch as an enable epoch;
   - missing serial enables.

   Pinned by `ArmCounts.test_merge_enable_drops_the_enable_epoch` (d1 12 → g1 10 awaits, 1 → 0 enable epochs) and
   `test_serial_counts`, plus the Task A acceptance: 24 / 16 awaits on rung 18, and 290 of 322 on llama.

---

## Files

| file | responsibility | task |
|---|---|---|
| `$T/arm_counts.py` (new) | per-entry counts; `--resets`; importable `collect()` | A |
| `$T/test_tools.py` | `ArmCounts` (A); `ArtifactDiff` (C); `DesignDevice.test_part_entry_loads_its_parent_design_device` (D); `Artifacts.test_split_waves_are_epochs` (E) | A, C, D, E |
| `$R/19-ctrl-multicast-bench/README.md` | section "Per-arm counts (`arm_counts.py`)"; the part-entry note | A, D |
| `tools/aiecc/CommandLineOptions.h` | `--ctrlpkt-sort-tiles` (B); the M0 comment fix (B); hidden `--ctrlpkt-probe-split-await` (E) | B, E |
| `tools/aiecc/IRTransforms.h` | `getExpandLoadPdiPipeline(..., sortTiles)` (B); `getCtrlPktToDmaPipeline(..., splitAwait)` (E) | B, E |
| `tools/aiecc/aiecc.cpp` | `sortTilesFlag` (B); `splitAwaitFlag` (E) | B, E |
| `$R/common/common.mk` | `SORT` (B); `PROBE_SPLIT` (E) | B, E |
| `test/aiecc/ctrlpkt_sort_tiles_flag.mlir` (new) | FK1 lit | B |
| `$R/18-reconfig-scaling/Makefile` | `sort_tag` (B); `ser_tag` (C); `DATA`, `DATA_ENTRY`, `data_tag` (D) | B, C, D |
| `$R/18-reconfig-scaling/run_campaign.sh` | `OUT` default; the health gate without a pipe | C |
| `$T/artifact_diff.py` | `--map OLD=NEW` | C |
| `$R/18-reconfig-scaling/test.cpp` | `--data-entry` on the union model | D |
| `$T/sbx_model.py` | `design_device` for `_cfg` / `_data` / `_clr` parts | D |
| `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` | `split-await` option | E |
| `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` | `TileGroup::enable`; the split waves | E |
| `test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir` (new) | T4 lit | E |
| `$R/18-reconfig-scaling/README.md` | sections K1, the tag note, the floor, the split probe | B, C, D, E |
| `$R/docs/ctrl-delivery-cleanup-spec.md` | a dated "K1 as built" note under Revision 5 | B |

---

### Task 0: state, suites, the arm list, helpers

**Files:** none tracked. Writes `$TMPDIR/p1_ledger.md`, `$TMPDIR/p1_arms.txt`, `$TMPDIR/p1_ident.sh`,
`$TMPDIR/p1_gate.sh`.

- [ ] **Step 1: State and suites.**

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
git log --oneline -1; git status --short --untracked-files=no | wc -l
ninja -C build install > $TMPDIR/p1_ninja_t0.log 2>&1; echo rc=$?; grep -c 'Building\|Linking' $TMPDIR/p1_ninja_t0.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion > $TMPDIR/p1_lit_t0.log 2>&1; tail -n 6 $TMPDIR/p1_lit_t0.log
(cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/p1_tools_t0.log 2>&1; tail -n 3 $TMPDIR/p1_tools_t0.log)
cp $TMPDIR/g1_arms.txt $TMPDIR/p1_arms.txt; grep -vc '^#' $TMPDIR/p1_arms.txt
R=programming_examples/reconfiguration; ls -d $R/*/d1_r1[789]_* $R/20-decode-union/d1_r20_* | wc -l
df -h /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0 | tail -1
```

  Expected:
  - HEAD is this plan's commit (the controller commits it on `e031c3712`), with 0 tracked files modified.
  - The install is a no-op (0 `Building`/`Linking`).
  - Lit: 0 FAIL; record Total Discovered as L0.
  - Tools: `OK`; record the count as T0.
  - 76 arm lines and 76 `d1_` dirs.
  - At least 150 GB free.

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
# deliver, wormhole and reach on the dir's one .prj; one "<dir> <gate> rc=<rc> <last line>" line each. Offline only.
R=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration; T=$R/19-ctrl-multicast-bench/tools
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
prj=$(ls -d $R/$(rdir $1)/$2/*.prj); [ "$(echo "$prj" | wc -l)" = 1 ] || { echo "$2 NO-UNIQUE-PRJ"; exit 1; }
L=$TMPDIR/p1g_$2${3:+_e}
python3 $T/sync_sat.py $prj ${3:+--entries $3} --overlap ${L}_ov.tsv > ${L}_ss.log 2>&1; echo "$2 sync_sat rc=$? $(tail -n 1 ${L}_ss.log)"
for g in deliver wormhole reach; do python3 $T/$g.py $prj > ${L}_$g.log 2>&1; echo "$2 $g rc=$? $(tail -n 1 ${L}_$g.log)"; done
SH
chmod +x $TMPDIR/p1_ident.sh $TMPDIR/p1_gate.sh
bash $TMPDIR/p1_ident.sh d1 | tail -n 1
```

  Expected: `SUMMARY identical=76 other=0`, since `d1_` compared with itself is the helper's own null test.

- [ ] **Step 3: Ledger** `## Task 0`: HEAD, L0, T0, free space.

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
- Modify: `$T/test_tools.py` (imports `:9-19`; new helper after `r17c` `:83-91`; new class `ArmCounts` before
  `class NetStats` `:772`)
- Modify: `$R/19-ctrl-multicast-bench/README.md` (a new last section)

**Interfaces:**
- Produces:
  - `python3 arm_counts.py <prj|elf|build dir> [--entries a,b] [--json FILE] [--resets]`;
  - `arm_counts.collect(path, entries=None) -> (elf, prj, rows, extra)`, which Task E uses;
  - `arm_counts.resolve`, `arm_counts.is_enable`, `arm_counts.CORE_CONTROL`.
- Consumes: `txn_decode.decode_file`/`tile_of`, `sync_model.instances`/`runlist`/`load`/`_local`/`_pdi_device`/
  `QUEUES`/`BD_BASE`/`BD_END`/`Push`, `sync_sat.match_syncs` (`sync_sat.py:91-112`), `sbx_model.epochs`/`allocs`
  (`sbx_model.py:275-316`), `regmap.tile_type`.

- [ ] **Step 1: Write the failing tests.**
  - Add `import arm_counts`, `import regmap` and `import sync_model` to the imports of `test_tools.py`, in
    alphabetical order.
  - After `r17c`, add the helper:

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

  - Before `class NetStats`, add the class:

```python
class ArmCounts(unittest.TestCase):
    """arm_counts.py (paper T5/T11): counts read from the emitted artifacts, never modelled."""

    def row(self, prj, entry="config_1"):
        _elf, _prj, rows, extra = arm_counts.collect(prj)
        r = next(x for x in rows if x["entry"] == entry)
        return dict(r, **extra[entry])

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
            for prj in ("rung/x.prj", "llama/fused_op_fused.mlir.d"):
                os.makedirs(f"{t}/{prj}")
                open(f"{t}/{prj}/ctrl_pkt_overlay_config.json", "w").close()
            open(f"{t}/rung/x.elf", "w").close()
            open(f"{t}/llama/fused_op.elf", "w").close()
            want = (f"{t}/rung/x.elf", f"{t}/rung/x.prj")
            self.assertEqual(arm_counts.resolve(f"{t}/rung"), want)
            self.assertEqual(arm_counts.resolve(f"{t}/rung/x.prj/"), want)
            self.assertEqual(arm_counts.resolve(f"{t}/rung/x.elf"), want)
            self.assertEqual(
                arm_counts.resolve(f"{t}/llama"),
                (f"{t}/llama/fused_op.elf", f"{t}/llama/fused_op_fused.mlir.d"),
            )
            open(f"{t}/rung/y.elf", "w").close()
            with self.assertRaises(SystemExit):
                arm_counts.resolve(f"{t}/rung")

    def test_column_parallel_counts(self):
        prj = fixture("off4")
        r = self.row(prj)
        want = dict(W=12, BW=25, MW=11, SYNC=11, PATCH=25, LOADPDI=0, ctrl_pushes=10,
                    ctrl_awaits=10, transfers=23, epochs=3, enable_epochs=1, ctrl_bytes=8632)
        self.assertEqual({k: r[k] for k in want}, want)
        al, busiest = sbx_model.allocs(prj), []
        for ep in sbx_model.epochs(prj, "config_1"):
            per = {}
            for alloc, _off, n in ep:
                per[al[alloc][0]] = per.get(al[alloc][0], 0) + n
            busiest.append(max(per.values()))
        self.assertEqual(r["busiest_words"], busiest)
        self.assertEqual(r["busiest_words_sum"], sum(busiest))
        self.assertEqual(sum(v["ctrl_awaits"] for v in r["lanes"].values()), 10)
        self.assertLessEqual(r["transfers"], r["bd_writes"])

    def test_serial_counts(self):
        # Serial: every control transfer is its own awaited epoch.
        r = self.row(fixture("span_ser"))
        self.assertEqual(
            (r["transfers"], r["epochs"], r["ctrl_awaits"], r["ctrl_pushes"]),
            (21, 21, 21, 21),
        )
        self.assertEqual(r["enable_epochs"], 1)

    def test_merge_enable_drops_the_enable_epoch(self):
        # G1 on rung 19 COLS=2 off: the enables ride the config chains -- one
        # epoch and two control awaits fewer, same transfers and payload.
        d = self.row(built("d1_r19_c2_off_ps1"))
        g = self.row(built("g1_r19_c2_off_ps1"))
        self.assertEqual((d["epochs"], d["enable_epochs"], d["ctrl_awaits"]), (3, 1, 12))
        self.assertEqual((g["epochs"], g["enable_epochs"], g["ctrl_awaits"]), (2, 0, 10))
        self.assertEqual((g["transfers"], g["ctrl_bytes"]), (d["transfers"], d["ctrl_bytes"]))

    def test_cli_summary_and_resets(self):
        prj = fixture("off4")
        r = subprocess.run(
            ["python3", f"{HERE}/arm_counts.py", prj], capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0].split(",")[:3], ["entry", "W", "BW"])
        self.assertEqual(lines[-1], "SUMMARY entries=2 ctrl_entries=2 enable_entries=2")
        r = subprocess.run(
            ["python3", f"{HERE}/arm_counts.py", prj, "--resets"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("init loadpdi=1 empty=0 devices=ctrl_pkt_overlay", r.stdout)
        self.assertIn("config_1 loadpdi=0 empty=0 devices=-", r.stdout)
        self.assertIn(
            "RESETS init_loadpdi=1 init_empty=0 entry_loadpdi=0-0 entry_empty=0-0",
            r.stdout,
        )

    def test_resets_per_method(self):
        # T11: write32 resets once, in main:init (the empty image); loadpdi
        # reloads the configuration image in its entry.
        _e, _p, rows, extra = arm_counts.collect(r17c("rv2_w32_c8"))
        self.assertEqual((rows[0]["LOADPDI"], rows[0]["empty"]), (1, 1))
        self.assertEqual(extra["init"]["loadpdi_devices"], ["empty_0"])
        self.assertEqual(rows[1]["LOADPDI"], 0)
        _e, _p, rows, extra = arm_counts.collect(r17c("rv2_lpdi_c8"))
        self.assertEqual(extra["sequence"]["loadpdi_devices"], ["sequence_config"])
```

- [ ] **Step 2: Run them.** Expected: an ImportError (`No module named 'arm_counts'`).

- [ ] **Step 3: Write `$T/arm_counts.py`.**

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Per-arm counts of a built overlay, read from its emitted artifacts (paper tasks T5 and T11).

  python3 arm_counts.py <prj | elf | build dir> [--entries a,b,...] [--json FILE] [--resets]

Input: a .prj dir; an .elf (its sibling <name>.prj, or llama's <name>_fused.mlir.d); or a build dir holding exactly
one .elf. Rows: main:init (all zeros when the ELF has none, as the loadpdi fold), then every runtime entry in
ctrl_pkt_overlay_config.json order (or --entries).

Every entry, any method, from its TXN (txn_decode):
  W BW MW SYNC PATCH LOADPDI  op counts by kind; SYNC is the entry's awaits; other = SCRATCH, UPDREG, PREEMPT
  pushes           host writes to a shim task-queue register (each starts a BD chain)
  bd_writes        8-word shim BD blockwrites (control and data)
  empty            LOAD_PDIs naming an empty image (a reset of the array); --resets names every LOAD_PDI's device
Every entry with a control payload (ctrlpkt), from the safety gate's own readers (sync_model, sync_sat, sbx_model):
  ctrl_pushes      pushes whose BDs lie on the control argument
  ctrl_awaits      syncs that the token layer's FIFO pairing (sync_sat.match_syncs) matches to a control push
  transfers        control BDs executed; one BD is one tile's TLAST-delimited packet run (rung 18 README's "BDs")
  epochs           sbx_model.epochs: groups of control transfers in flight together, each ended by a drain
  enable_epochs    epochs whose every payload write is a core enable (Core_Control bit 0 on a core tile)
  busiest_words_sum  sum over epochs of the most control words one shim streams in that epoch
  ctrl_bytes       the control payload's size
--json adds per-epoch busiest words and, per lane (shim column), the control awaits and words. TOTAL sums the
runtime entries, not init. SUMMARY counts the entries, those with control, and those with an enable epoch.
--resets prints each entry's LOAD_PDIs and the devices they name, with the ELF's sha256 (T11).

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
KINDS = ("W", "BW", "MW", "SYNC", "PATCH", "LOADPDI")
CTRL_FIELDS = (
    "ctrl_pushes",
    "ctrl_awaits",
    "transfers",
    "epochs",
    "enable_epochs",
    "busiest_words_sum",
    "ctrl_bytes",
)
FIELDS = ("entry",) + KINDS + ("other", "pushes", "bd_writes", "empty") + CTRL_FIELDS


def resolve(path):
    """(elf or None, prj) for a .prj dir, an .elf, or a build dir with exactly one .elf."""
    p = os.path.abspath(path.rstrip("/"))
    if os.path.isfile(f"{p}/ctrl_pkt_overlay_config.json"):
        elf = p[: -len(".prj")] + ".elf" if p.endswith(".prj") else ""
        return (elf if os.path.isfile(elf) else None), p
    if os.path.isdir(p):
        elfs = glob.glob(f"{p}/*.elf")
        if len(elfs) != 1:
            raise SystemExit(f"{p}: {len(elfs)} .elf files; name the .elf or the .prj")
        p = elfs[0]
    if p.endswith(".elf"):
        base = p[: -len(".elf")]
        for prj in (base + ".prj", base + "_fused.mlir.d"):
            if os.path.isfile(f"{prj}/ctrl_pkt_overlay_config.json"):
                return p, prj
    raise SystemExit(f"{path}: no .prj with ctrl_pkt_overlay_config.json")


def is_enable(w):
    """A payload write that enables a core: Core_Control with bit 0 set, on a core tile."""
    return regmap.tile_type(w.row) == "core" and w.offset == CORE_CONTROL and bool(w.value & 1)


def txn_counts(prj, inst, name):
    """Counts from one entry's TXN, any method; and the devices its LOAD_PDIs name."""
    ops = txn_decode.decode_file(
        sync_model._local(prj, inst[name]["TXN_ctrl_code_file"])
    )
    kinds = collections.Counter(o.kind for o in ops)
    row = {k: kinds.get(k, 0) for k in KINDS}
    row["other"] = sum(n for k, n in kinds.items() if k not in KINDS)
    row["pushes"] = row["bd_writes"] = 0
    for o in ops:
        if o.kind not in ("W", "BW"):
            continue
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
    devs = [sync_model._pdi_device(prj, o.pdi) for o in ops if o.kind == "LOADPDI"]
    row["empty"] = sum(d.startswith("empty") for d in devs)
    return row, devs


def ctrl_counts(prj, entry, al):
    """Control counts of one sync_model Entry with a payload; and the per-epoch and per-lane detail."""
    ev = entry.events
    eps = sbx_model.epochs(prj, entry.name)
    epoch_of = {off: k for k, ep in enumerate(eps) for _a, off, _n in ep}
    pushes = [
        (i, x) for i, x in enumerate(ev) if isinstance(x, sync_model.Push) and x.control
    ]
    match, _pending, _stray = sync_sat.match_syncs(ev)
    lanes = collections.defaultdict(lambda: [0, 0])  # shim column -> [control awaits, control words]
    closing, writes = {}, collections.defaultdict(list)
    for i, x in pushes:
        lanes[x.col][1] += sum(b.words for b in x.bds)
        if i in match:
            closing.setdefault(match[i], x.col)
        ks = {epoch_of.get(b.off) for b in x.bds}
        if len(ks) != 1 or None in ks:
            raise SystemExit(
                f"{prj} {entry.name}: shim {x.col} push BDs at {[b.off for b in x.bds]} "
                "do not lie in one epoch of sbx_model's schedule"
            )
        writes[ks.pop()] += x.writes
    for col in closing.values():
        lanes[col][0] += 1
    transfers = sum(len(x.bds) for _i, x in pushes)
    if transfers != sum(len(ep) for ep in eps):
        raise SystemExit(
            f"{prj} {entry.name}: {transfers} control BDs in the TXN vs "
            f"{sum(len(ep) for ep in eps)} transfers in ctrlpkt_to_dma.mlir"
        )
    busiest = []
    for ep in eps:
        per = collections.Counter()
        for alloc, _off, n in ep:
            per[al[alloc][0]] += n
        busiest.append(max(per.values()))
    counts = {
        "ctrl_pushes": len(pushes),
        "ctrl_awaits": len(closing),
        "transfers": transfers,
        "epochs": len(eps),
        "enable_epochs": sum(
            1 for k in range(len(eps)) if writes[k] and all(map(is_enable, writes[k]))
        ),
        "busiest_words_sum": sum(busiest),
        "ctrl_bytes": 4 * entry.payload_words,
    }
    detail = {
        "busiest_words": busiest,
        "lanes": {
            c: {"ctrl_awaits": a, "ctrl_words": w} for c, (a, w) in sorted(lanes.items())
        },
    }
    return counts, detail


def collect(path, entries=None):
    """(elf, prj, rows, extra): rows[0] is main:init, then the runtime entries."""
    elf, prj = resolve(path)
    inst, _order = sync_model.instances(prj)
    names = sync_model.runlist(prj, entries)
    ctrl = sorted({n for n in names if "ctrl_packet_file" in inst[n]})
    loaded = {e.name: e for e in sync_model.load(prj, ctrl).runlist} if ctrl else {}
    al = sbx_model.allocs(prj) if ctrl else {}
    rows, extra = [], {}
    for n in ["init"] + names:
        if n == "init" and "init" not in inst:  # e.g. the loadpdi fold: no shared init
            row, devs = {k: 0 for k in KINDS + ("other", "pushes", "bd_writes", "empty")}, []
        else:
            row, devs = txn_counts(prj, inst, n)
        row["entry"] = n
        extra[n] = {"loadpdi_devices": devs}
        if n in loaded:
            c, d = ctrl_counts(prj, loaded[n], al)
            row.update(c)
            extra[n].update(d)
        rows.append(row)
    return elf, prj, rows, extra


def summary(rows):
    body = rows[1:]
    return {
        "entries": len(body),
        "ctrl_entries": sum("epochs" in r for r in body),
        "enable_entries": sum(r.get("enable_epochs", 0) > 0 for r in body),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("path")
    ap.add_argument("--entries")
    ap.add_argument("--json")
    ap.add_argument("--resets", action="store_true")
    a = ap.parse_args(argv)
    elf, prj, rows, extra = collect(a.path, a.entries.split(",") if a.entries else None)
    sha = hashlib.sha256(open(elf, "rb").read()).hexdigest() if elf else None
    total = {"entry": "TOTAL"}
    for f in FIELDS[1:]:
        total[f] = sum(r.get(f, 0) for r in rows[1:])
    summ = summary(rows)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(
                {
                    "prj": prj,
                    "elf": elf,
                    "sha256": sha,
                    "rows": [dict(r, **extra[r["entry"]]) for r in rows],
                    "total": total,
                    "summary": summ,
                },
                f,
                indent=1,
            )
    if a.resets:
        print(f"ELF {elf or '-'} sha256 {sha or '-'}")
        print(f"PRJ {prj}")
        for r in rows:
            devs = extra[r["entry"]]["loadpdi_devices"]
            print(
                f"{r['entry']} loadpdi={r['LOADPDI']} empty={r['empty']} "
                f"devices={';'.join(devs) or '-'}"
            )
        lp, em = [r["LOADPDI"] for r in rows[1:]], [r["empty"] for r in rows[1:]]
        print(
            f"RESETS init_loadpdi={rows[0]['LOADPDI']} init_empty={rows[0]['empty']} "
            f"entry_loadpdi={min(lp)}-{max(lp)} entry_empty={min(em)}-{max(em)}"
        )
        return 0
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(FIELDS)
    for r in rows + [total]:
        w.writerow([r.get(f, "") for f in FIELDS])
    print(
        f"SUMMARY entries={summ['entries']} ctrl_entries={summ['ctrl_entries']} "
        f"enable_entries={summ['enable_entries']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests and the suite.** Expected: the 7 `ArmCounts` tests PASS; the suite gives `OK` with
  T0 + 7.

- [ ] **Step 5: Acceptance on the recorded cases** (rung preamble, then `cd $T`).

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
    print(d, r["epochs"], r["transfers"], r["ctrl_awaits"], r["enable_epochs"], r["ctrl_bytes"],
          r["busiest_words"] if r["epochs"] < 10 else "-", j["summary"])
PY
L=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/llama_run
python3 arm_counts.py $L/build_elf_c0/ctrlpkt_parallel --json $TMPDIR/p1a_llama_par.json > $TMPDIR/p1a_llama_par.csv; tail -n 1 $TMPDIR/p1a_llama_par.csv
python3 -c "import json,collections; j=json.load(open('$TMPDIR/p1a_llama_par.json')); print(collections.Counter(r['entry'].split('_')[1] for r in j['rows'][1:] if r.get('enable_epochs',0)==0))"
python3 arm_counts.py ../../17-whole-array-matmul/rv2_w32_c8 --resets > $TMPDIR/p1a_w32_resets.txt; tail -n 1 $TMPDIR/p1a_w32_resets.txt
python3 arm_counts.py ../../17-whole-array-matmul/rv2_lpdi_c8 --resets > $TMPDIR/p1a_lpdi_resets.txt; tail -n 1 $TMPDIR/p1a_lpdi_resets.txt
python3 arm_counts.py $R18/d1_r18_off_ps1 --resets > $TMPDIR/p1a_r18_resets.txt; tail -n 1 $TMPDIR/p1a_r18_resets.txt
grep -q -- '--ctrlpkt-merge-enable' $L/build_elf/ctrlpkt_parallel/fused_op.elf.aiecc_options 2>/dev/null && \
  { python3 arm_counts.py $L/build_elf/ctrlpkt_parallel > $TMPDIR/p1a_llama_g1.csv; tail -n 1 $TMPDIR/p1a_llama_g1.csv; } || echo "no llama G1 build yet"
```

  Expected (`config_1`: epochs, transfers, ctrl_awaits, enable_epochs, ctrl_bytes, busiest):

  | arm | epochs | transfers | ctrl_awaits | enable_epochs | ctrl_bytes | busiest words |
  |---|---|---|---|---|---|---|
  | d1_r18_off_ps0 | 287 | 287 | 287 | 32 | 68384 | - |
  | d1_r18_off_ps1 | 3 | 128 | 24 | 1 | 68384 | [1873, 12, 252] |
  | d1_r18_column_ps0 | 112 | 112 | 112 | 8 | 39776 | - |
  | d1_r18_column_ps1 | 3 | 112 | 24 | 1 | 39776 | [988, 3, 252] |
  | d1_r18_span_ps0 | 98 | 98 | 98 | 1 | 31432 | - |
  | d1_r18_span_ps1 | 4 | 98 | 18 | 1 | 31432 | [295, 693, 3, 252] |
  | g1_r18_off_ps1 | 2 | 128 | 16 | 0 | 68384 | [1885, 252] |
  | g1_r18_column_ps1 | 2 | 112 | 16 | 0 | 39776 | [991, 252] |
  | g1_r18_span_ps1 | 4 | 98 | 18 | 1 | 31432 | [295, 693, 3, 252] |

  - Every rung 18 summary is `entries=8 ctrl_entries=8`.
  - Llama: `SUMMARY entries=322 ctrl_entries=322 enable_entries=290`. The 32 without an enable epoch are
    `Counter({'StridedCopy': 16, 'Repeat': 16})`. This resolves "290 of the 322" (D:248, TK:174): 290 is the number
    of configurations with an enable epoch. The other 32 enable no core.
  - Resets:
    - write32: `RESETS init_loadpdi=1 init_empty=1 entry_loadpdi=0-0 entry_empty=0-0`;
    - loadpdi: `init_loadpdi=0 ... entry_loadpdi=1-1 entry_empty=0-0`;
    - ctrlpkt rung 18: `init_loadpdi=1 init_empty=0 entry_loadpdi=0-0 entry_empty=0-0`.
  - The llama G1 line runs only if the G1 plan's Task 7 has built it. Its `enable_entries` is recorded against the G1
    census, not predicted here.
  - Any difference from the table is a finding: the tool or the README is wrong, and it is explained before the
    commit.

- [ ] **Step 6: README.** Append to `$R/19-ctrl-multicast-bench/README.md`:

```markdown
## Per-arm counts (`arm_counts.py`, paper T5 and T11)

`tools/arm_counts.py <prj|elf|build dir>` prints, per runtime entry (and `main:init`), the TXN op counts by kind,
pushes, shim BD writes, empty-image LOAD_PDIs and, for control-packet entries, control pushes, control awaits
(token-paired by `sync_sat.match_syncs`), transfers, epochs (`sbx_model.epochs`), enable epochs (every payload write
a core enable), the busiest-shim words summed over epochs and the control bytes; `--json` adds the busiest words per
epoch and the awaits and words per lane; `--resets` lists each entry's LOAD_PDIs and the devices they name with the
ELF's sha256. It reproduces rung 18's README counts (287 serial transfers; 3 / 128 and [1873, 12, 252] shim-parallel;
column and span likewise), reads G1 builds (`g1_r18_off_ps1`: 2 epochs, 0 enable epochs, 16 control awaits against
24), and counts llama's shim-parallel token at 290 configurations with an enable epoch of 322 (the other 32 are the
StridedCopy and Repeat entries, which enable no core).
```

- [ ] **Step 7: Ledger** `## Task A`: the table, the llama line, the reset lines. Then
  `pre-commit run --hook-stage pre-push --files $T/arm_counts.py $T/test_tools.py $R/19-ctrl-multicast-bench/README.md`.
- [ ] **Step 8: Commit** `reconfig: arm_counts -- per-entry counts of a built arm (T5) and its resets (T11)`.

**Risks.**
- `sync_model.load` refuses some input that `sbx_model` accepts, for example a runtime-set BD word on a control push.
  Then `arm_counts` exits with the refusal. That is intended: the counts come from the same reading as the safety
  gate, or not at all.
- On llama, runtime is about 70 s, dominated by `sbx_model.epochs` re-reading `ctrlpkt_to_dma.mlir` per entry.
  Measured: 66 s for the 322 epochs.

---

### Task B: `--ctrlpkt-sort-tiles=auto|on` (T3 = spec K1)

**Files:**
- Modify: `tools/aiecc/CommandLineOptions.h`:
  - after `parallelShims` (`:436-446`);
  - the M0 comment (`:461-466`).
- Modify: `tools/aiecc/IRTransforms.h`:
  - `getExpandLoadPdiPipeline` (`:1164-1224`);
  - the gate at `:1210`.
- Modify: `tools/aiecc/aiecc.cpp`:
  - after `mergeEnableFlag` (`:1412-1413`);
  - the expand lambda (`:1427-1436`).
- Modify: `$R/common/common.mk` (after the M0 block, `:97-106`)
- Modify: `$R/18-reconfig-scaling/Makefile` (`elf_tag`, `:146`)
- Test: `test/aiecc/ctrlpkt_sort_tiles_flag.mlir` (new)
- Modify: `$R/18-reconfig-scaling/README.md`; `$R/docs/ctrl-delivery-cleanup-spec.md`

**Interfaces:**
- Produces:
  - aiecc `--ctrlpkt-sort-tiles=auto|on` (default `auto`; effective only with `--reconfig-method=ctrlpkt`);
  - `make SORT=on`;
  - the rung 18 tag `_sort`, on ctrlpkt serial `off` only.
- Consumes: `aie-sort-control-packets-by-tile`, unchanged. The batching of contiguous same-tile packets into one DMA
  is upstream #2604 (`becbe4033`, an ancestor of HEAD).
  - The sort makes a tile's packets contiguous, so that batching gives one transfer per tile per phase.
  - The sort preserves same-tile order (`std::stable_sort`), and it partitions at the first core enable
    (`AIESortControlPacketsByTile.cpp:31-68`).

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
// serial (no BD-chain push).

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

- [ ] **Step 2: Run it** (`lit -v build/test/aiecc/ctrlpkt_sort_tiles_flag.mlir` after `ninja -C build`).
  Expected: FAIL on the third RUN (`--ctrlpkt-sort-tiles=auto`: unknown command line argument).

- [ ] **Step 3: The option and the M0 comment** in `CommandLineOptions.h`. Insert after `parallelShims`'s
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

  Replace the M0 comment's last three lines (`:463-466`, "extra times. Both add host operations at an unchanged
  epoch count and unchanged payload -- see ..."). Requirements map §4, "minor code note".

```cpp
// extra times. enable-waves adds drains (one epoch per extra wave) at an
// unchanged operation count; ctrl-id-repeats adds host operations at an
// unchanged epoch count; both leave the payload unchanged -- see
// aie-ctrl-packet-to-dma's `enable-waves` and aie-dma-to-npu's
// `ctrl-id-repeats`.
```

- [ ] **Step 4: The gate.**
  - In `IRTransforms.h`, give `getExpandLoadPdiPipeline` a last parameter `bool sortTiles = false`.
  - Change `:1210` to `if (ctrlPkt && (parallelShims || multicast || sortTiles)) {`. The dedup inside stays under
    `if (multicast)`.
  - Append this paragraph to the function's comment (after `:1187`):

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

  `grep -n getExpandLoadPdiPipeline tools lib python` must show no other caller. At HEAD there is none besides
  `aiecc.cpp:1433`.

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

  Then set `elf_tag := $(tag)$(par_tag)$(bw_tag)$(mcast_tag)$(sort_tag)`.

- [ ] **Step 6: Install, the lit test, the lit suite.**

```bash
ninja -C build install > $TMPDIR/p1_ninja_b.log 2>&1; echo rc=$?
lit -v build/test/aiecc/ctrlpkt_sort_tiles_flag.mlir > $TMPDIR/p1b_lit_k1.log 2>&1; tail -n 3 $TMPDIR/p1b_lit_k1.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion > $TMPDIR/p1_lit_b.log 2>&1; tail -n 6 $TMPDIR/p1_lit_b.log
```

  - Expected: the new test PASSes; L0 + 1 discovered, 0 FAIL.
  - If the `not cmp` line fails, the fixture's stream is already sorted. That is a finding about the fixture, not a
    pass. Replace the input pair with `reconfig_uniform_a.mlir` / `reconfig_uniform_b.mlir` and re-run. If both
    pairs are sorted, record it and rely on rung 18 for the "on changes order" evidence (Step 8).
- [ ] **Step 7: Review before builds.** A fresh reviewer reads `git diff -- tools programming_examples test` against
  this task and spec K1. The review asks two things:
  - Can `auto` reach a different pipeline string or pass order than HEAD for any method/flag combination?
  - Can `on` enable the dedup?

  A finding gets a lit case that is red before the fix and green after.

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

  Expected: 83 `rc=0`, and the ELF is `overlay_8_ctrlpkt_n16_par_sort.elf`.

- [ ] **Step 9: FK1 and FK1b.**

```bash
bash $TMPDIR/p1_ident.sh p1b > $TMPDIR/p1b_identity.txt; tail -n 1 $TMPDIR/p1b_identity.txt; grep -v ' identical$' $TMPDIR/p1b_identity.txt
for n in off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do echo "$n $(python3 $T/artifact_diff.py 18-reconfig-scaling/d1_r18_$n 18-reconfig-scaling/k1_r18_${n}_on | head -n 1)"; done > $TMPDIR/k1_fk1b.txt; cat $TMPDIR/k1_fk1b.txt
```

  - Expected: `SUMMARY identical=76 other=0` (FK1, every arm), and five `identical` lines (FK1b).
  - Any difference is a defect in the gate: stop and root-cause.

- [ ] **Step 10: The sorted serial arm, offline.**

```bash
python3 $T/arm_counts.py 18-reconfig-scaling/k1_r18_off_ps0_sort --json $TMPDIR/k1_r18_counts.json > $TMPDIR/k1_r18_counts.csv
python3 -c "import json; j=json.load(open('$TMPDIR/k1_r18_counts.json')); print([(r['entry'], r['transfers'], r['epochs'], r['ctrl_awaits'], r['enable_epochs'], r['ctrl_bytes']) for r in j['rows'][1:3]])"
for e in 1 2 3 4 5 6 7 8; do cmp 18-reconfig-scaling/k1_r18_off_ps0_sort/*.prj/full_elf_main_config_$e.ctrlpkt.bin 18-reconfig-scaling/d1_r18_off_ps1/*.prj/full_elf_main_config_$e.ctrlpkt.bin && echo "config_$e payload = shim-parallel payload"; done
python3 $T/arm_counts.py 19-ctrl-multicast-bench/k1_r19_c2_off_ps0_n1 | tail -n 3
python3 $T/arm_counts.py 19-ctrl-multicast-bench/d1_r19_c2_off_ps1 --entries config_1 | sed -n 3p
bash $TMPDIR/p1_gate.sh 18 k1_r18_off_ps0_sort > $TMPDIR/k1_gates.txt; bash $TMPDIR/p1_gate.sh 19 k1_r19_c2_off_ps0_n1 >> $TMPDIR/k1_gates.txt; cat $TMPDIR/k1_gates.txt
```

  Expected:
  - Rung 18 `config_1` (and `config_2`): transfers 128, epochs 128, ctrl_awaits 128, enable_epochs 32, bytes 68384.
    This is the acceptance "`on` + serial gives 128 transfers at 8x4 PAD 0" (D:229).
  - Eight "payload = shim-parallel payload" lines: the sorted serial stream is the parallel build's stream.
    - A missing line is decoded packet by packet and explained before the device.
    - The payload is sort-determined, and the two arms share the overlay.
  - Rung 19: the `config_1` transfers equal those of `d1_r19_c2_off_ps1` (23).
  - Every gate line `rc=0`: `sync_sat: GREEN`, deliver PASS, wormhole SAFE, reach PASS. Deliver's reference always
    sorts (`deliver.py:35-38`), so it matches by construction (spec K1: a shared sort bug is invisible to that
    oracle; the device run is the check).
- [ ] **Step 11: Device.** First run, then the batch.

```bash
bash $TMPDIR/c_batch.sh pre k1a || exit 1
bash $TMPDIR/c_run1.sh 19 k1_r19_c2_off_ps0_n1 "COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=0 SORT=on" "WARMUP=0 ITERS=1 TIMEOUT=10000" k1a; echo "exit=$?"
bash $TMPDIR/c_batch.sh post k1a
cat > $TMPDIR/k1_devrun.txt <<'EOF'
18 p1b_r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 |
18 k1_r18_off_ps0_sort COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 SORT=on |
EOF
bash $TMPDIR/g1_devbatch.sh $TMPDIR/k1_devrun.txt k1b > $TMPDIR/k1b_batch.txt 2>&1; cat $TMPDIR/k1b_batch.txt
```

  - `p1b_r18_off_ps0` is the health control: identical to `d1_` (Step 9) and unsorted, on the same design.
  - Expected: `exit=0`, then two `PASS` lines, `post=0`.
- [ ] **Step 12: Records.**
  - Rung 18 README, a section "Tile sort under serial delivery (K1, 2026-09-2x)". It records:
    - the knob and the tag;
    - FK1 76/76, FK1b 5/5;
    - 287 → 128 transfers on `config_1`;
    - payload equality with the shim-parallel build;
    - the gates and the device PASS;
    - that the serial-sorted arm closes the confound of README "Correction (2026-09-25)".
  - Spec: a dated note under Revision 5 item 6, "K1 as built", with the #2604 relation stated.
  - Ledger `## Task B`.
- [ ] **Step 13: Commit** `reconfig: --ctrlpkt-sort-tiles=auto|on -- the tile sort for serial delivery (K1)`, after
  `pre-commit`.

**Risks.**
- The aiecc lit test needs peano (`REQUIRES: peano`) and four compiles, about 1-2 min.
- The `SORT` guard adds a `make` error for a mistyped value. That is intended: rung 18's `CTRL_MCAST` guard does the
  same.

---

### Task C: rung 18 hygiene: the serial tag and the campaign output

**Files:**
- Modify: `$R/18-reconfig-scaling/Makefile`: the comments `:135-140`, `par_tag` `:140`, `elf_tag` `:146`.
- Modify: `$R/18-reconfig-scaling/run_campaign.sh`: preconditions `:19-24`, `OUT` `:39`, the health gate `:46-51`.
- Modify: `$T/artifact_diff.py`: header `:5-12`, `main` `:58-79`.
- Modify: `$T/test_tools.py`: class `ArtifactDiff` after `ArmCounts`.
- Modify: `$R/18-reconfig-scaling/README.md`: the note at `:425-427`.

**Interfaces:**
- Produces:
  - rung 18 ELF names `overlay_<N><tag>_ser[...]` on ctrlpkt `PARALLEL=0` (was `_par`); the host `--tag` follows,
    since it is `$(elf_tag)`;
  - `artifact_diff.py --map OLD=NEW`;
  - `run_campaign.sh` `OUT` defaults to `$TMPDIR/r18_campaign`.
- Measured: only file names change. Every `.bin` and the ELF (up to its known noise) is identical under the map.

- [ ] **Step 1: The host command before the edit** (for Step 6):

```bash
cd 18-reconfig-scaling
for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do
  f=$(grep " r18_$n " $TMPDIR/p1_arms.txt | cut -d' ' -f3-)
  make -n BUILDDIR=p1b_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' > $TMPDIR/p1c_cmd_before_$n.txt; done; cd ..
wc -l $TMPDIR/p1c_cmd_before_*.txt | tail -n 1
```

  Expected: 6 lines in total (one command per arm, from the Task B dirs, which are up to date at this point).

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
        data = open(b, "rb").read()
        if change:
            data = data[:-1] + bytes([data[-1] ^ 1])
        open(f"{d}/x{tag}.prj/{os.path.basename(b)}", "wb").write(data)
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

  Run them. Expected: the first fails at the `--map` call (rc 2: unrecognized argument, since `main` reads
  `sys.argv`, or 1 with "elf only" lines); the second fails the same way.

- [ ] **Step 3: `--map`.**
  - Add `import argparse` to `artifact_diff.py`.
  - Extend the header comment with the line
    `#   python3 artifact_diff.py [--map OLD=NEW ...] <old build dir> <new build dir>` and one sentence:
    "`--map` compares an old-side ELF (and its .prj) whose name contains OLD with the new-side ELF named with NEW in
    its place: an artifact rename is measured by content."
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

  Without `--map` the output is unchanged: the same pairing, messages and exit code. The tests pass; the suite is
  `OK`.

- [ ] **Step 4: The tag.** In the rung 18 Makefile, replace `:135-140` with:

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

  and set `elf_tag := $(tag)$(ser_tag)$(bw_tag)$(mcast_tag)$(sort_tag)`.

- [ ] **Step 5: `run_campaign.sh`.**
  - Replace the precondition line `:22` with
    `#   - \`source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh\` (sets TMPDIR), then cd here.`
  - Replace `:39` with:

```bash
OUT=${OUT:-${TMPDIR:?set TMPDIR (source tmp/env.sh)}/r18_campaign}
```

  Replace the health gate `:46-50` with this version, which never pipes a device command:

```bash
# ---- health gate (the device command is never piped: redirect, then read the file) ----
xrt-smi validate --run gemm > "$OUT/health_validate.log" 2>&1
if ! grep -q "PASSED" "$OUT/health_validate.log"; then
  echo "!! device health gate FAILED (xrt-smi validate --run gemm; $OUT/health_validate.log) -- STOP, do not run." >&2
  exit 1
fi
```

  - `bash -n 18-reconfig-scaling/run_campaign.sh` gives rc 0.
  - The script is not run in this plan: it is a campaign driver, and it starts a device command.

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
  echo "$n $(diff <(sed 's/_par"/_ser"/; s/_par_mcast/_ser_mcast/' $TMPDIR/p1c_cmd_before_$n.txt | sed 's/p1b_/p1c_/g') <(sed 's/p1b_/p1c_/g' $TMPDIR/p1c_cmd_after_$n.txt) > /dev/null && echo cmd-follows || echo cmd-DIFF)"; done; cd ..
```

  Expected:
  - 6 `rc=0`.
  - The three serial ELFs are `overlay_8_ctrlpkt_n16_ser.elf`, `..._ser_mcast.elf` and `..._ser_mcast_span.elf`.
  - Six `identical` lines: under the map, no `.bin` and no non-noise ELF byte changes, so only file names changed.
  - Six `cmd-follows`: the host command differs from before only by `--tag "..._ser..."` in place of `_par`.
    The shim-parallel commands are unchanged.

- [ ] **Step 7: Device.** The renamed serial arm, so the host finds the renamed ELF:

```bash
printf '18 p1c_r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 |\n' > $TMPDIR/p1c_devrun.txt
bash $TMPDIR/g1_devbatch.sh $TMPDIR/p1c_devrun.txt p1c > $TMPDIR/p1c_batch.txt 2>&1; cat $TMPDIR/p1c_batch.txt
```

  Expected: one `PASS`, `post=0`.

- [ ] **Step 8: Records.**
  - Rung 18 README: replace the sentence at `:426-427` ("as before the knob, the `PARALLEL=0` artifacts carry `_par`
    in their name") with: "the `PARALLEL=0` artifacts carry `_ser`. Until 2026-09-2x they carried `_par`. The
    rename changed file names only (`artifact_diff.py --map _n16_par=_n16_ser`, 6/6 identical), and the dirs built
    before it keep the old names."
  - Ledger `## Task C`.
  - **From here, `MAP18="--map _n16_par=_n16_ser"` for every rung 18 identity against `d1_`.**
- [ ] **Step 9: Commit** `reconfig: rung 18 -- the serial arm is tagged _ser; run_campaign writes under TMPDIR and never pipes validate`,
  after `pre-commit`.

**Risks.**
- Existing `c0_`/`d1_`/`g1_`/`m0_`/`pr_` rung 18 dirs keep `_par` names, and a `make` there would build a
  second, renamed ELF beside them. They are file references only (Global Constraints). `campaign.py` and
  `c_run1.sh` derive the tag from `make -n run`, so the dir's current Makefile decides.
- Vault or lab text that names `_par` rung 18 ELFs is left as history. The rung 18 README note carries the mapping.

---

### Task D: the rung 18 data-only floor (claim #18)

**Files:**
- Modify: `$R/18-reconfig-scaling/Makefile`:
  - knobs before `overlay_sel` (`:116-119`);
  - `elf_tag` (`:146`);
  - `run_args` (`:173-175`);
  - the header "Arms" comment (`:19-34`).
- Modify: `$R/18-reconfig-scaling/test.cpp`: usage `:28-36`; the union model `:138-190`, `:212-233`; a `wholectx`
  guard after `:126`.
- Modify: `$T/sbx_model.py`: `design_device` `:49-61`.
- Modify: `$T/test_tools.py`: `DesignDevice` `:646-693`.
- Modify: `$R/18-reconfig-scaling/README.md`; `$R/19-ctrl-multicast-bench/README.md` (the part-entry note).

**Interfaces:**
- Produces:
  - `make DATA=1` (ctrlpkt union arms only; a make error otherwise), which adds aiecc `--data-only-entries` and the
    tag `_data`;
  - `DATA_ENTRY=0|1` (run knob, default `$(DATA)`): `--data-entry 1` to the host;
  - `sbx_model.design_device(prj, "<entry>_cfg|_data|_clr")` resolves to the design device of `<entry>`.
- Consumes: aiecc `--data-only-entries` (`CommandLineOptions.h:480-491`, `IRTransforms.h` `getSplitDataEntriesPipeline`)
  and `Config::data_entry` (`common/harness.h:221,279-280`).

- [ ] **Step 1: The failing test** in `DesignDevice`:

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

  Run it. Expected: FAIL (SystemExit "no runtime sequence 'config_1_cfg' in the main device").

- [ ] **Step 2: `design_device`.** Replace `sbx_model.py:49-61` with:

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

  `PARTS` is module-level (`:238`), read at call time. Run the test and the suite. Expected: PASS; `OK`.

  Then gate the recorded rung 17 floor build, which passed on device (rung 17 README :436-452), with the new
  resolution:

```bash
python3 $T/sync_sat.py $(ls -d 17-whole-array-matmul/fl_col8/*.prj) --entries sequence_cfg,sequence_data,sequence_clr > $TMPDIR/p1d_fl_col8_ss.log 2>&1; echo rc=$?; tail -n 1 $TMPDIR/p1d_fl_col8_ss.log
```

  - Expected: `rc=0`, `sync_sat: GREEN entries=3 findings=0 ...` (the plan's dry run gave exactly this).
  - A RED is a finding about sync_sat on part entries (for example, the missing per-entry `load_pdi` of rung 17's
    `sequence`). It is analysed before any rung 18 `DATA` arm reaches the device.

- [ ] **Step 3: The Makefile.** After `mcast_flag` (`:115`):

```make
# DATA -- compile knob (ctrlpkt union arms): 1 adds aiecc --data-only-entries,
# so the ELF also carries main:config_<i>_cfg / _data / _clr, each config entry
# split into its configuration, its data path and its teardown (the floor
# instrument, as rung 17's DATA). Tagged _data (rung 18 has no aiecc flag
# stamp). DATA_ENTRY -- run knob (default $(DATA)): 1 passes --data-entry 1, so
# the host times main:config_<i>_data between untimed _cfg and _clr
# dispatches; 0 times main:config_<i> (on the same ELF). Empty counts as 0.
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
  - Append `$(if $(filter-out 0,$(strip $(DATA_ENTRY))), --data-entry 1)` to the last line of `run_args` (after
    `$(if $(SAMPLES), --samples $(SAMPLES))`).
  - In the header "Arms" block add:
    `#   DATA     0 | 1  -- ctrlpkt only: --data-only-entries (config_<i>_cfg/_data/_clr; _data tag); DATA_ENTRY=1 times _data.`

- [ ] **Step 4: The host.**
  - Usage lines (`:28-36`): add `[--data-entry D]` to the synopsis, and this line:
    `//     D          1 = per config, dispatch main:config_<i>_cfg (untimed), time main:config_<i>_data, dispatch main:config_<i>_clr (untimed); union model, a DATA=1 build`.
  - After `const bool wholectx = (cfg.model == "wholectx");` (`:126`):

```cpp
  if (wholectx && cfg.data_entry) {
    fprintf(stderr, "--data-entry needs the union model (a DATA=1 overlay)\n");
    return 2;
  }
```

  In the union block, after `std::vector<xrt::ext::kernel> k_cfg;` (`:149`):

```cpp
    // --data-entry: main:config_<i>_cfg / _clr, dispatched untimed around each
    // timed main:config_<i>_data (aiecc --data-only-entries, DATA=1).
    std::vector<xrt::ext::kernel> k_part_cfg, k_part_clr;
    auto timed_name = [&](int i) {
      return cfg.data_entry ? cfg_name(i) + "_data" : cfg_name(i);
    };
```

  In `measure_init`'s measured lambda:
  - `k_cfg.emplace_back(*context, cfg_name(i));` becomes `k_cfg.emplace_back(*context, timed_name(i));`;
  - right after `double setup_us = us_since(t);`, and before `if (!ki)`, insert:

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

  In the step lambda, replace the `b.measure("run", ...)` block (`:229-233`) with:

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

  - "did not complete" is one of `c_run1.sh`'s stop strings, so a hung part stops the batch (exit 4) and is never
    re-run.
  - Syntax-check the host alone (Step 5 builds it for real):

```bash
clang -std=c++17 -fsyntax-only -I/opt/xilinx/xrt/include 18-reconfig-scaling/test.cpp; echo rc=$?
```

  Expected: rc 0.

- [ ] **Step 5: Build** (rung preamble). The 6 default arms and the 2 floor arms:

```bash
grep '^18 ' $TMPDIR/p1_arms.txt | xargs -P3 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=p1d_$1 "${@:2}" all > $TMPDIR/p1d_build_$1.log 2>&1; echo "p1d $1 rc=$?"' > $TMPDIR/p1d_build_rc.txt
F18="COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off"
for p in 0 1; do (cd 18-reconfig-scaling && make BUILDDIR=dt_r18_off_ps$p $F18 PARALLEL=$p DATA=1 all > $TMPDIR/dt_build_$p.log 2>&1; echo "dt ps$p rc=$?"); done >> $TMPDIR/p1d_build_rc.txt
grep -c 'rc=0' $TMPDIR/p1d_build_rc.txt; ls 18-reconfig-scaling/dt_r18_off_ps*/*.elf
(cd 18-reconfig-scaling && make METHOD=write32 DATA=1 -n all 2>&1 | grep -c 'DATA=1 needs METHOD=ctrlpkt')
```

  Expected:
  - 8 `rc=0`.
  - The floor ELFs are `overlay_8_ctrlpkt_n16_ser_data.elf` and `overlay_8_ctrlpkt_n16_data.elf`.
  - The write32 refusal prints once.
- [ ] **Step 6: Identity, the host command, the floor build's structure.**

```bash
for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do echo "$n $(python3 $T/artifact_diff.py --map _n16_par=_n16_ser 18-reconfig-scaling/d1_r18_$n 18-reconfig-scaling/p1d_r18_$n | head -n 1)"; done > $TMPDIR/p1d_identity.txt; cat $TMPDIR/p1d_identity.txt
cd 18-reconfig-scaling; for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do f=$(grep " r18_$n " $TMPDIR/p1_arms.txt | cut -d' ' -f3-)
  diff <(make -n BUILDDIR=p1c_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' | sed 's/p1c_/X_/g') <(make -n BUILDDIR=p1d_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' | sed 's/p1d_/X_/g') > /dev/null && echo "$n cmd-same" || echo "$n cmd-DIFF"; done; cd ..
for p in 0 1; do d=18-reconfig-scaling/dt_r18_off_ps$p; ref=$(ls -d 18-reconfig-scaling/p1d_r18_off_ps$p/*.prj); prj=$(ls -d $d/*.prj)
  PYTHONPATH=$T python3 -c "import sync_model; print(len(sync_model.runlist('$prj')))"
  for e in 1 2 3 4 5 6 7 8; do cmp -s $prj/npu_insts_full_elf_main_config_$e.bin $ref/npu_insts_full_elf_main_config_$e.bin && cmp -s $prj/full_elf_main_config_$e.ctrlpkt.bin $ref/full_elf_main_config_$e.ctrlpkt.bin && echo same || echo DIFF; done | sort | uniq -c; done
```

  Expected:
  - Six `identical` lines and six `cmd-same` lines: `DATA` unset changes neither the artifacts nor the host
    command.
  - Each floor build lists 32 runtime entries: `config_1..8`, each with `_cfg`, `_data`, `_clr`.
  - Each floor build's `config_<i>` TXN and payload are the same as the default arm's (`8 same`), measured, not
    gated. So `DATA_ENTRY=0` on the floor ELF times the default arm.
- [ ] **Step 7: Gates** on the runlists the device dispatches:

```bash
PARTS=$(python3 -c "print(','.join(f'config_{i}{s}' for i in range(1, 9) for s in ('_cfg', '_data', '_clr')))")
FULL=$(python3 -c "print(','.join(f'config_{i}' for i in range(1, 9)))")
for p in 0 1; do bash $TMPDIR/p1_gate.sh 18 dt_r18_off_ps$p $PARTS; bash $TMPDIR/p1_gate.sh 18 dt_r18_off_ps$p $FULL | grep sync_sat; done > $TMPDIR/dt_gates.txt; cat $TMPDIR/dt_gates.txt
python3 $T/arm_counts.py 18-reconfig-scaling/dt_r18_off_ps1 --entries config_1_cfg,config_1_data,config_1_clr > $TMPDIR/dt_counts.csv; cat $TMPDIR/dt_counts.csv
```

  Expected:
  - Every line `rc=0` (sync_sat GREEN on both runlists, deliver PASS, wormhole SAFE, reach PASS).
  - `config_1_data` has no control columns (no payload).
  - `config_1_cfg` holds the config and enable epochs, and `config_1_clr` the teardown epoch. Recorded.
- [ ] **Step 8: Device.** The first run is one pass of the serial floor, then the batch.

```bash
bash $TMPDIR/c_batch.sh pre dta || exit 1
bash $TMPDIR/c_run1.sh 18 dt_r18_off_ps0 "COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 DATA=1" "DATA_ENTRY=1 WARMUP=0 ITERS=1 TIMEOUT=10000" dta; echo "exit=$?"
bash $TMPDIR/c_batch.sh post dta
cat > $TMPDIR/dt_devrun.txt <<'EOF'
18 dt_r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 DATA=1 | DATA_ENTRY=1
18 dt_r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0 DATA=1 | DATA_ENTRY=0
18 dt_r18_off_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=1 DATA=1 | DATA_ENTRY=1
18 dt_r18_off_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=1 DATA=1 | DATA_ENTRY=0
EOF
bash $TMPDIR/g1_devbatch.sh $TMPDIR/dt_devrun.txt dtb > $TMPDIR/dtb_batch.txt 2>&1; cat $TMPDIR/dtb_batch.txt
```

  - The rung 18 host has no single-entry mode. Its smallest run is one pass of 8 configurations, which is 24
    dispatches under `--data-entry`.
  - Expected: `exit=0`, four `PASS` lines, `post=0`.
  - Latencies are single invocations (not measurements). Recorded, not compared: the floor is measured in the
    campaign (T12).
- [ ] **Step 9: Records.**
  - Rung 18 README, a section "Floor instrument (claim #18)". It records:
    - the knobs;
    - the 6/6 default identity and the unchanged command;
    - the 32 entries;
    - the gates;
    - the device PASS;
    - the definition: the floor is the data path alone. The draft's "null reconfiguration" floor for CP arms is a
      different arm, not built here (see "Out of scope").
  - Rung 19 README, under the tools section: one sentence on `design_device` for part entries, and the rung 17
    `fl_col8` sync_sat result.
  - Ledger `## Task D`.
- [ ] **Step 10: Commit** `reconfig: rung 18 DATA=1 -- the data-only floor (config_<i>_data), and sync_sat reads part entries`,
  after `pre-commit`.

**Risks.**
- sync_sat on part entries may surface a real model gap (Step 2). That blocks D's device steps, not A-C.
- `DATA_ENTRY=0` on the floor ELF runs the full entries of a 32-entry ELF. The ELF is larger than the default; that
  is harmless (the host looks up only the entries it dispatches).

---

### Task E: the split-await probe (T4)

**Files:**
- Modify: `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` (`AIECtrlPacketToDma` options, `:371-391`)
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp`:
  - `TileGroup` `:433-449`;
  - `buildGroups` `:507-508`;
  - `emitPhase(configGroups)` `:812`.
- Modify: `tools/aiecc/CommandLineOptions.h` (after `ctrlpktProbeCtrlIdRepeats`, `:473-478`),
  `tools/aiecc/IRTransforms.h` (`getCtrlPktToDmaPipeline`, `:1307-1334`), `tools/aiecc/aiecc.cpp` (`:1416-1421`,
  `:1455-1461`)
- Modify: `$R/common/common.mk` (after `SORT`)
- Test: `test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir` (new); `$T/test_tools.py`
  (`Artifacts.test_split_waves_are_epochs`)
- Modify: `$R/18-reconfig-scaling/README.md`

**Interfaces:**
- Produces:
  - `aie-ctrl-packet-to-dma{split-await=k}` (0 or 1 = today);
  - hidden aiecc `--ctrlpkt-probe-split-await=k`;
  - `make PROBE_SPLIT=k`.
- Labelled everywhere as *a T4 measurement probe, not a supported option*, as the M0 probes are.
- Semantics:
  - For each column c with n_c config BDs, the probe makes k_c = max(1, min(k, n_c)) sub-chains. Sub-chain j holds
    BDs [⌊j·n_c/k_c⌋, ⌊(j+1)·n_c/k_c⌋).
  - The column's merged enables are appended to its last sub-chain.
  - Wave j pushes sub-chain j of every column with k_c > j, in first-seen column order, then awaits them all.
  - Per entry: config-phase awaits grow by Σ_c (k_c − 1), and epochs grow by max_c k_c − 1.
  - Transfers and payload are unchanged.
- Interactions:
  - **With merge-enable (G1):** merged enables ride the last sub-chain, so each enable still follows every config
    BD of its column in stream order, now with drains between earlier sub-chains. G1's argument holds unchanged.
  - **With enable-waves (M0):** they compose. Split acts on the config phase and waves on the enable phase. Under a
    merge there is no enable phase, so waves are a no-op, as today.
  - **Not applied:** to a phase carrying a cross-column prefix (the whole config phase is emitted as today), to the
    unmerged enable phase, or to the teardown.
  - **BD budget:** each awaited sub-chain returns its BD ids (`AIEAssignRuntimeSequenceBDIDs.cpp:204-239`), so the
    peak of live BDs per shim does not grow.

- [ ] **Step 1: Write the failing lit test** `test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir`:

```mlir
//===- ctrl_pkt_to_dma_split_await.mlir ------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// T4 measurement probe (not a supported option): split-await=k cuts each
// column's config chain into min(k, its config BDs) awaited sub-chains of
// near-equal BD count. Wave j pushes the j-th sub-chain of every column that
// has one, then awaits them all. BD offsets and lengths are unchanged. Merged
// enables (merge-enable) ride a column's last sub-chain. The enable phase and
// the teardown are not split.

// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=2" --split-input-file | FileCheck %s --check-prefix=K2
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=8" --split-input-file | FileCheck %s --check-prefix=K8
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true split-await=2 enable-waves=2" --split-input-file | FileCheck %s --check-prefix=W2
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true merge-enable=true split-await=2" --split-input-file --verify-diagnostics | FileCheck %s --check-prefix=ME
// k = 0 and k = 1 are today's emission, byte for byte:
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" --split-input-file -o %t.k0
// RUN: aie-opt %S/ctrl_pkt_to_dma_parallel_shims.mlir -aie-ctrl-packet-to-dma="parallel-shims=true split-await=1" --split-input-file -o %t.k1
// RUN: diff %t.k0 %t.k1
// A phase with a cross-column prefix is not split (prefix-before-residual):
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_disjoint.mlir -aie-ctrl-packet-to-dma="parallel-shims=true" -o %t.p0
// RUN: aie-opt %S/ctrl_pkt_to_dma_prefix_disjoint.mlir -aie-ctrl-packet-to-dma="parallel-shims=true split-await=4" -o %t.p4
// RUN: diff %t.p0 %t.p4
// Serial delivery has no chains to split:
// RUN: aie-opt %s -aie-ctrl-packet-to-dma --split-input-file -o %t.s0
// RUN: aie-opt %s -aie-ctrl-packet-to-dma="split-await=4" --split-input-file -o %t.s4
// RUN: diff %t.s0 %t.s4

// Column 0 configures rows 2, 3, 4 (offsets 0, 3, 6); column 1 rows 2, 3
// (offsets 9, 12); enables at 15 (col 0) and 18 (col 1); teardown at 21, 24.
// k=2: column 0 -> [0] [3, 6]; column 1 -> [9] [12].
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
// K2: aiex.dma_start_bd_chain_for @[[A0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0 {{{.*}}issue_token = true{{.*}}}
// K2-NEXT: aiex.dma_start_bd_chain_for @[[A1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_start_bd_chain_for @[[B0]]({{.*}}) for {{.*}}@ctrlpkt_col0_mm2s_chan0
// K2-NEXT: aiex.dma_start_bd_chain_for @[[B1]]({{.*}}) for {{.*}}@ctrlpkt_col1_mm2s_chan0
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// The enable phase is not split.
// K2-NEXT: aiex.dma_start_bd_chain_for
// K2-NEXT: aiex.dma_start_bd_chain_for
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: aiex.dma_await_task
// K2-NEXT: arith.constant 42

// k=8 is capped per column: column 0 -> 3 sub-chains, column 1 -> 2, so the
// third wave is column 0's alone.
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
// K8-NEXT: arith.constant 42

// split and enable-waves compose: two config waves, then two enable waves.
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
    aiex.control_packet {address = 35856384 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}

// -----

// Both enables proved (merge-enable): each column's enable is the last BD of
// its LAST sub-chain, after every config BD of its column; no enable phase.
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
// ME-NEXT: aie.end
// ME: aie.bd_chain @[[H1:.*]](
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 12 len = 3)
// ME: aie.dma_bd(%{{.*}} : memref<{{.*}}> offset = 18 len = 3)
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
    aiex.control_packet {address = 35856384 : ui32, ctrl_pkt_core_gated, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
    %c42_i32 = arith.constant 42 : i32
    aiex.control_packet {address = 2097664 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    aiex.control_packet {address = 35651840 : ui32, data = array<i32: 0>, opcode = 0 : i32, stream_id = 0 : i32}
    %c43_i32 = arith.constant 43 : i32
  }
  aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
  aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
} {has_ctrl_pkt_overlay = true}
```

  In `test_tools.py`, class `Artifacts`, add:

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

- [ ] **Step 2: Run them.**
  - The lit test fails: `split-await` is an unknown option.
  - `test_split_waves_are_epochs` passes already. It pins that no sbx_model change is needed; it is not a red test.
    It lives here so a future edit of `schedule` that merged waves would fail.

- [ ] **Step 3: The pass option.** In `AIEXPasses.td`, after `clEnableWaves` (`:384-389`):

```
    Option<"clSplitAwait", "split-await", "unsigned", /*default=*/"0",
           "T4 measurement probe, not a supported option: cut each column's "
           "config chain into this many awaited sub-chains at BD (tile) "
           "boundaries, capped at the column's config BDs (0 or 1: one "
           "chain). Sub-chain j of every column is pushed, then all are "
           "awaited, before sub-chain j+1: the payload and its BDs are "
           "unchanged, and each lane pays one await per sub-chain. Merged "
           "enables (merge-enable) ride a column's last sub-chain; a phase "
           "with a cross-column prefix, the enable phase and the teardown are "
           "not split.">,
```

- [ ] **Step 4: The emission.**
  - In `TileGroup` (after `bool xcolPrefix;`, `:448`):

```cpp
          // The BD carries core enables (packets at or after the first core
          // enable of the leading run). Under merge-enable such BDs follow
          // their column's config BDs in configGroups; the split-await probe
          // keeps them on the column's last sub-chain.
          bool enable = false;
```

  - In `buildGroups`, the `push_back` (`:507-508`) becomes:

```cpp
              cur.push_back({col, row, src, ddrOffset, sz, shimChan, allocName,
                             mcastId, xcolPrefix, splitAtEnable && sawEnable});
```

  - Replace `emitPhase(configGroups); // config first, fully drained` (`:812`) with:

```cpp
        // T4 probe (split-await): each column's config chain in k awaited
        // sub-chains. A column's config BDs are cut into min(k, their count)
        // contiguous runs of near-equal BD count; its merged enables
        // (merge-enable) join its last run, so each enable still follows every
        // config BD of its column in stream order. Wave j pushes the j-th run
        // of every column that has one, in first-seen column order, then
        // awaits them all: the lanes stay parallel and each lane pays one
        // await per run. Offsets and lengths are unchanged, so the payload and
        // one-BD-one-tile hold. A phase with a cross-column prefix is emitted
        // as it is (prefix-before-residual), as the enable-waves probe leaves
        // a span enable.
        if (clSplitAwait > 1 && !configGroups.empty() &&
            llvm::none_of(configGroups,
                          [](const TileGroup &g) { return g.xcolPrefix; })) {
          std::vector<int> cols;
          std::map<int, std::vector<TileGroup>> cfgOf, enaOf;
          for (auto &g : configGroups) {
            if (!llvm::is_contained(cols, g.srcCol))
              cols.push_back(g.srcCol);
            (g.enable ? enaOf : cfgOf)[g.srcCol].push_back(g);
          }
          std::map<int, std::vector<std::vector<TileGroup>>> runsOf;
          size_t waves = 0;
          for (int c : cols) {
            std::vector<TileGroup> &cfg = cfgOf[c];
            size_t n = cfg.size();
            size_t k = std::max<size_t>(
                1, std::min<size_t>(static_cast<size_t>(clSplitAwait), n));
            auto &runs = runsOf[c];
            for (size_t j = 0; j < k; ++j)
              runs.emplace_back(cfg.begin() + j * n / k,
                                cfg.begin() + (j + 1) * n / k);
            runs.back().insert(runs.back().end(), enaOf[c].begin(),
                               enaOf[c].end());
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
        } else {
          emitPhase(configGroups); // config first, fully drained
        }
```

  - Every wave is non-empty: a column with n > 0 BDs has runs of at least ⌊n/k⌋ ≥ 1 BD, and a column seen only
    through its enables has one run holding them.
  - `pushColumnChains` builds one chain per column per wave, and its per-column channel check still applies.

- [ ] **Step 5: aiecc and common.mk.** In `CommandLineOptions.h`, after `ctrlpktProbeCtrlIdRepeats`:

```cpp
// T4 measurement probe (not a supported option): hidden, opt-in, ctrlpkt-gated
// like the M0 probes. Cuts each column's config chain into N awaited
// sub-chains over an unchanged payload -- see aie-ctrl-packet-to-dma's
// `split-await`.
inline cl::opt<unsigned> ctrlpktProbeSplitAwait(
    "ctrlpkt-probe-split-await",
    cl::desc("T4 measurement probe, not a supported option: cut each column's "
             "config chain into N awaited sub-chains at BD boundaries "
             "(aie-ctrl-packet-to-dma split-await)"),
    cl::init(0), cl::Hidden);
```

  - `getCtrlPktToDmaPipeline` gains a last parameter `unsigned splitAwait = 0`, and after the `enableWaves` append:

```cpp
  if (splitAwait > 1)
    pipelineStr += " split-await=" + std::to_string(splitAwait);
```

  - Its comment gains: "`splitAwait` threads --ctrlpkt-probe-split-await into `split-await` (T4 measurement
    probe), appended only when > 1, so the default pipeline string is unchanged."
  - In `aiecc.cpp`, after `ctrlIdRepeatsFlag` (`:1419-1421`):

```cpp
  unsigned splitAwaitFlag = method == ReconfigMethod::Ctrlpkt
                                ? ctrlpktProbeSplitAwait.getValue()
                                : 0;
```

  and the call at `:1459-1460` becomes
  `getCtrlPktToDmaPipeline(&context, parallelShimsFlag, mergeEnableFlag, enableWavesFlag, splitAwaitFlag)`.

  In `common.mk`, after the `SORT` block:

```make

# T4 measurement probe (paper T4; not a supported option): PROBE_SPLIT=k cuts
# each column's config chain into k awaited sub-chains (capped at the column's
# config BDs) over an unchanged payload. 0 or 1 adds no flag. Fresh BUILDDIR per
# setting on rungs 18 and 20.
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

  Expected: the split test PASSes; lit L0 + 2, 0 FAIL; tools `OK`, T0 + 7 + 2 + 1 + 1.
- [ ] **Step 7: Review before builds.** A fresh reviewer reads the Task E diff against this task's Semantics and
  Review Focus 3-4. The review asks three things:
  - Can a sub-chain end inside a tile's run of packets?
  - Can a merged enable precede a config BD of its column?
  - Can the probe act on a prefix phase or on the default path?

  A finding gets a lit case that is red before the fix and green after.
- [ ] **Step 8: Builds, identity, the formula.**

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
cd ..
(cd 19-ctrl-multicast-bench && make BUILDDIR=s2_r19_c2_off_ps1_n1 COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=1 PROBE_SPLIT=2 all > $TMPDIR/s2r19_build.log 2>&1; echo "s2 r19 rc=$?") >> $TMPDIR/p1e_probe_rc.txt
cat $TMPDIR/p1e_build_rc.txt $TMPDIR/p1e_probe_rc.txt | grep -c 'rc=0'; cat $TMPDIR/p1e_build_rc.txt $TMPDIR/p1e_probe_rc.txt | grep -v 'rc=0'
MAP18="--map _n16_par=_n16_ser" bash $TMPDIR/p1_ident.sh p1e > $TMPDIR/p1e_identity.txt; tail -n 1 $TMPDIR/p1e_identity.txt; grep -v ' identical$' $TMPDIR/p1e_identity.txt
python3 $T/artifact_diff.py 18-reconfig-scaling/g1_r18_off_ps1 18-reconfig-scaling/me1_r18_off_ps1 | head -n 1
for k in 2 4 8; do python3 $T/artifact_diff.py 18-reconfig-scaling/p1e_r18_off_ps1 18-reconfig-scaling/s${k}_r18_off_ps1 | grep -v '^bin npu_insts_full_elf_main_config_[1-8]\.bin$\|^elf ' | wc -l; done
```

  Expected:
  - 76 + 11 = 87 `rc=0`.
  - `SUMMARY identical=76 other=0`: the cumulative default identity of B-E against `d1_`, every arm.
  - `me1` identical to `g1_r18_off_ps1`: the merge path is unchanged by B and E.
  - Three `0` lines: a probe build differs from its k=1 build only in the eight `main:config_<i>` instruction bins
    and the ELF sections that hold them. No `.ctrlpkt.bin` differs; payload identity is checked again below.
  - `PROBE_SPLIT=1` adds no flag (`filter-out 0 1`), so `s1_r18_off_ps1_p4k` is the default PAD-4000 build, the k=1
    reference of its series.

  The formula check:

```bash
cat > $TMPDIR/p1_split_check.py <<'PY'
# usage: p1_split_check.py <k> <prj or dir, k = 1> <prj or dir, k> <non-merged k = 1 prj or dir giving n_c>
# Per entry: the payload is byte-identical; the transfers and enable epochs are equal; the control awaits grow by
# sum_c (min(k, n_c) - 1) and the epochs by max_c min(k, n_c) - 1, n_c being column c's config BDs (the first epoch
# of the non-merged reference, which has no prefix). OK/BAD per entry and a SUMMARY line; exit 1 on any BAD.
import collections, sys
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import arm_counts, sbx_model
k, a, b, ref = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
_, pa, ra, _ = arm_counts.collect(a)
_, pb, rb, _ = arm_counts.collect(b)
_, pr, _, _ = arm_counts.collect(ref)
al, bad = sbx_model.allocs(pr), 0
for x, y in zip(ra[1:], rb[1:]):
    e = x["entry"]
    assert e == y["entry"], (e, y["entry"])
    n = collections.Counter(al[alloc][0] for alloc, _o, _n in sbx_model.epochs(pr, e)[0])
    kk = [min(k, v) for v in n.values()]
    want_aw, want_ep = x["ctrl_awaits"] + sum(v - 1 for v in kk), x["epochs"] + max(kk) - 1
    same = open(f"{pa}/full_elf_main_{e}.ctrlpkt.bin", "rb").read() == open(f"{pb}/full_elf_main_{e}.ctrlpkt.bin", "rb").read()
    ok = (same and y["transfers"] == x["transfers"] and y["enable_epochs"] == x["enable_epochs"]
          and y["ctrl_awaits"] == want_aw and y["epochs"] == want_ep)
    bad += not ok
    print("OK" if ok else "BAD", e, f"n_c={sorted(n.values())} awaits {x['ctrl_awaits']}->{y['ctrl_awaits']} (want {want_aw})",
          f"epochs {x['epochs']}->{y['epochs']} (want {want_ep}) payload={'same' if same else 'DIFF'}")
print(f"SUMMARY k={k} entries={len(ra) - 1} bad={bad}")
sys.exit(1 if bad else 0)
PY
cd 18-reconfig-scaling
for k in 2 4 8; do python3 $TMPDIR/p1_split_check.py $k p1e_r18_off_ps1 s${k}_r18_off_ps1 p1e_r18_off_ps1 > $TMPDIR/s${k}_check.txt; sed -n 1p $TMPDIR/s${k}_check.txt; tail -n 1 $TMPDIR/s${k}_check.txt; done
python3 $TMPDIR/p1_split_check.py 4 me1_r18_off_ps1 s4me_r18_off_ps1 p1e_r18_off_ps1 > $TMPDIR/s4me_check.txt; sed -n 1p $TMPDIR/s4me_check.txt; tail -n 1 $TMPDIR/s4me_check.txt
for k in 2 4 8; do python3 $TMPDIR/p1_split_check.py $k s1_r18_off_ps1_p4k s${k}_r18_off_ps1_p4k s1_r18_off_ps1_p4k > $TMPDIR/s${k}p4k_check.txt; tail -n 1 $TMPDIR/s${k}p4k_check.txt; done
cd ..
```

  Expected:
  - Every `SUMMARY ... entries=8 bad=0`.
  - `config_1` lines, with `n_c=[6, 6, 6, 6, 6, 6, 6, 6]` in every case:

    | build | awaits | epochs |
    |---|---|---|
    | s2 | 24 → 32 | 3 → 4 |
    | s4 | 24 → 48 | 3 → 6 |
    | s8 | 24 → 64 (capped at 6 per column) | 3 → 8 |
    | s4me | 16 → 40 | 2 → 5 |

  - PAD 4000: the same increments over its own k=1 build.
  - This is the acceptance "identical control payload, k× awaits per config epoch". The config epoch's awaits are
    8 → 16 / 32 / 48: 2×, 4×, 6× (the cap at 6 = tiles per column, D:246).

- [ ] **Step 9: Gates** on every probe arm, and on the new PAD-4000 designs:

```bash
for d in s2_r18_off_ps1 s4_r18_off_ps1 s8_r18_off_ps1 s4me_r18_off_ps1 p4k_r18_off_ps0 s1_r18_off_ps1_p4k s2_r18_off_ps1_p4k s4_r18_off_ps1_p4k s8_r18_off_ps1_p4k; do bash $TMPDIR/p1_gate.sh 18 $d; done > $TMPDIR/p1e_gates.txt
bash $TMPDIR/p1_gate.sh 19 s2_r19_c2_off_ps1_n1 >> $TMPDIR/p1e_gates.txt
grep -vc 'rc=0' $TMPDIR/p1e_gates.txt; grep -v 'rc=0' $TMPDIR/p1e_gates.txt; cat $TMPDIR/p1g_*_ov.tsv 2>/dev/null | grep -vc '^#'
python3 $T/arm_counts.py 19-ctrl-multicast-bench/s2_r19_c2_off_ps1_n1 | tail -n 3
```

  Expected:
  - 0 non-`rc=0` lines: sync_sat GREEN, deliver PASS, wormhole SAFE, reach PASS on all 10.
  - The overlap lists are empty, as for every rung arm at the Plan 1a checkpoint.
  - The rung 19 counts are recorded.
  - sync_sat needs no change: every sub-chain push issues a token and is awaited in its own entry. The token layer's
    FIFO pairing and the register layer's landing-at-own-sync are per push, which is the M0 enable-waves shape
    that gated 80/80 GREEN (g1 ledger Task 8).
  - A RED is a finding: that arm stays off the device, and sync_sat is extended only with a planted red/green test
    pair.
- [ ] **Step 10: Device.** The first run, then the batch (serial health control first on each design).

```bash
bash $TMPDIR/c_batch.sh pre s2a || exit 1
bash $TMPDIR/c_run1.sh 19 s2_r19_c2_off_ps1_n1 "COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=1 PROBE_SPLIT=2" "WARMUP=0 ITERS=1 TIMEOUT=10000" s2a; echo "exit=$?"
bash $TMPDIR/c_batch.sh post s2a
F="COLS=8 ROWS=4 NUM=8 METHOD=ctrlpkt CTRL_MCAST=off"
cat > $TMPDIR/p1e_devrun.txt <<EOF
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
bash $TMPDIR/g1_devbatch.sh $TMPDIR/p1e_devrun.txt p1e > $TMPDIR/p1e_batch.txt 2>&1; cat $TMPDIR/p1e_batch.txt
```

  - Expected: `exit=0`, then 11 `PASS` lines, `post=0`.
  - This is the acceptance "device PASS at 8x4 PAD 0 and one larger PAD" (TK:68).
  - PAD 4000 is within the proven range: rung 18 built and ran `COLS=4` up to PAD 16000, and rung 19 `pc_p4000`.
- [ ] **Step 11: Records.**
  - Rung 18 README, a section "Split-await probe (T4, a measurement probe)". It records:
    - the definition;
    - the lit cases;
    - the 76/76 identity;
    - the `p1_split_check` table (awaits and epochs per k, payload same);
    - the gates;
    - the device table;
    - that latency is not measured here (the campaign's E6 block).
  - Ledger `## Task E`.
- [ ] **Step 12: Commit** `reconfig: T4 probe -- --ctrlpkt-probe-split-await=k (k awaited sub-chains per column chain, payload unchanged)`,
  after `pre-commit`.

**Risks.**
- The requirements map marks E "adjacent" to the multicast work: the same emitter as span. The probe skips every
  prefix phase and changes no default build. Tell the user in the task report, as the map asks.
- A lane's k is capped at its config BDs. On designs with uneven columns, the per-lane await counts differ.
  `arm_counts --json` reports them per lane, and the model (T6) must read A_i per lane, not k.

---

### Task F: whole-plan review and the vault record

- [ ] A fresh reviewer reads every commit of this plan (`git log e031c3712..HEAD`), the ledger and the READMEs
  against this plan. The reviewer confirms:
  - every changed arm's device PASS is in a ledger table;
  - every identity claim matches a file in `$TMPDIR`;
  - no README number lacks its ledger source.

  Findings are fixed and re-reviewed until a round finds none.
- [ ] Vault (the workspace worktree `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian`, never `~/obsidian`):
  - a dated Progress entry in the ctrl-pkt lab note, with the mlir-aie hashes;
  - hub Status;
  - in the paper workspace's task list, T1 (rung part), T3, T4, T5, T11 and #18 marked with their commit and the
    one-line acceptance. That list is written by the paper session: send it the list, not an edit.

---

## Falsifier map

| id | where it is shown red (or measured) |
|---|---|
| FK1 (`auto` changes a build) | lit `ctrlpkt_sort_tiles_flag.mlir` (unset vs `auto` `cmp`); Task B Step 9 (76 arms) |
| FK1b (`on` changes an arm that already sorts) | Task B Step 9 (5 rung 18 arms) |
| `on` does not sort | lit `not cmp` (unsorted vs `on`) and `cmp` (`on` vs shim-parallel); Task B Step 10 (287 → 128; payload = shim-parallel) |
| the rename changes content | `ArtifactDiff.test_map_still_reports_a_content_change`; Task C Step 6 (6 arms) |
| `DATA` unset changes a build or the host command | Task D Step 6 (6 arms, 6 commands) |
| a part entry resolves to no or the wrong device | `DesignDevice.test_part_entry_loads_its_parent_design_device` (the bogus suffix still fails) |
| split k=1 changes emission | lit `diff %t.k0 %t.k1`; Task E Step 8 (76 arms) |
| the split applied to a prefix phase | lit `diff %t.p0 %t.p4` |
| a merged enable ahead of its column's config | lit prefix `ME`; Task E Step 8 `s4me` |
| the split changes payload or transfers | Task E Step 8 artifact_diff filter and `p1_split_check.py` |
| awaits or epochs off the formula | `p1_split_check.py` (per entry, per k, both PADs) |
| schedule merges drained waves | `Artifacts.test_split_waves_are_epochs` |
| arm_counts counts data syncs, or a merged epoch as enable | `ArmCounts.test_merge_enable_drops_the_enable_epoch`, `test_serial_counts`; Task A Step 5 table |

## Paper requirement → task → acceptance

| draft (r5) / task-list line | task | acceptance here |
|---|---|---|
| D:219 "Table 3 … dispatches per program; resets per reconfiguration; one-time setup; CP write bytes; transfers, awaits, epochs; busiest-lane and total bytes" | A (T5, T11) | `arm_counts` rows and `--resets`; the rung 18 README table reproduced (Task A Step 5) |
| D:161 "On Micro-8x4 at PAD 0 the same rows read *N* = 128 (sorted) against *E* = ⟨T5⟩, with ⟨T5⟩ KB against ⟨T5⟩ KB on the busiest lane" | A, B | E = 3 (2 under G1); busiest [1873, 12, 252] words; N = 128 on the sorted serial build |
| D:248 "290 of the 322 configurations enable cores, and each pays one enable await [verify]" | A | 290 entries with an enable epoch of 322; the 32 are StridedCopy/Repeat. The sentence should say "one enable drain" (map §4) |
| D:229 "*Tile sort* acts on serial. It cuts Micro-8x4 at PAD 0 from 287 to 128 transfers per reconfiguration, at nearly identical bytes" | B | `k1_r18_off_ps0_sort`: 128 transfers, same 68384 bytes, device PASS. The pair is now same-arm, so the D:363 fallback is no longer needed |
| D:175 "{serial, column-parallel} × {multicast off, on} at matched sort" | B | serial `off` sorted exists. The 2×2 is a campaign step (T12) |
| TK:45-48 "arms must be what the paper says they are … Rung 18 … the `_par` tag lands on the serial artifact" | C | `_ser` on serial; 6/6 identical under the map; the host tag follows; device PASS |
| D:209 "*Floor.* Per method, the same dispatch with a null reconfiguration; we report dispatch minus floor"; D:217 "floor-subtracted, the ratios are …" | D | the ctrlpkt floor `main:config_<i>_data` on rung 18, default identical, device PASS. The CP-arm null switch is out of scope |
| D:228 "*Split await* … each column-parallel chain is cut into *k* ∈ {1, 2, 4, 8} awaited sub-chains over a byte-identical payload" | E | k=1 identical (76/76 and lit); k ∈ {2, 4, 8}: payload identical, awaits and epochs per formula, device PASS at PAD 0 and 4000 |
| D:171, D:246 "with *k* = tiles per column, column-parallel awaits once per tile like sorted serial" | E | k=8 capped at 6 = tiles per column on rung 18: 48 config awaits = 128 − 32 − 48 (the sorted serial config transfers) |
| D:254 "sweeps size … crossed with *k* ∈ {1, 8} on column-parallel" | E | PAD 0 and PAD 4000 series built and PASS. The size sweep itself is T12 |
| D:213 "the split-await pair, the PAD step, CP writes at two sizes, and the reset pair" | E, A | the probe exists; its counts come from `arm_counts` for the fit (T6) |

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
| T2 `--reconfig-method=blockwrites` fold | adds a value to the serialized method contract (`CommandLineOptions.h:45,419-429`), which IRON may pass; the name must be confirmed first | yes |
| E3p′ arrival probe | a new probe design (about 0.5 d); not in this increment's list; next plan | no |
| T14 one-shim chained arm (`xroute`) | xroute is a multicast/overlay mode; whether G1 should cover xroute (to un-confound the arm) is a design decision | yes |
| T13 multicast net freeze | a user decision on the multicast code (MC) | yes |
| T6 `critical_path.py`, T7 `select_delivery.py`, T8 regret | offline Python that consumes A (and E); the next plan, due before the campaign | no |
| T15 / E3s await split by trace | feasibility first: a shim trace competes for channels and ids the overlay pins | no |
| T16 rung 17 incumbent arms | after T2 | with T2 |
| T17 pinning cost (`corpus_sweep --pin`) | independent; separate plan | no |
| T18 diff-only CP arm | the draft's own fallback (the byte-headroom bound) | no |
| amd-iron push (3 commits of `ctrl-pkt-reconf-bcast-0-llama`) | an IRON push | yes |
| #18's null-switch arm for CP methods (a zero-write configuration) | a new gen.py mode and arm; D gives the ctrlpkt data floor only | no |
| llama cross-column byte share (TK:179) | a follow-up `arm_counts` column; its definition (bytes outside columns 0-1) is llama-specific | no |
| `SORT=on` arms on rungs 17, 19, 20 beyond the first-run arm | not needed by the draft; the knob works there (flag stamps) | no |

## Risks (whole plan)

- **Build time:** about 184 builds; rung 20 is the slowest. B and E each carry a full 76-arm identity set, because
  their C++ and `common.mk` changes can touch every arm.
- **Two installs** (B, E). E's install makes B's rung 20 dirs stale, but those are never run after B.
- **sync_sat on part entries** (D Step 2) may surface a real gap. D then stops before the device; E does not depend
  on D.
- **Payload equality of sorted serial vs shim-parallel** (B Step 10) is expected from the shared expand pipeline. A
  difference is decoded and explained before any device run of `k1_`.
- **The first-run rule** can be met only as one pass on rung 18 (8 configurations), for D. It is one entry on rung 19
  (B, E).
