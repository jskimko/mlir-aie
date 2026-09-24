<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Chains no prefix orders join the first prefix epoch: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** in the shim-parallel schedule, a phase that carries cross-column multicast prefixes stops making chains
wait that no prefix orders. A remaining ("rest") column chain whose source column holds no tile of any prefix tree
in the phase, and which configures only tiles of its own column, is pushed with the first prefix batch instead of after
it. `g4_ps1` (`SPAN_GROUPS=0-3` on 8 columns) then drains its enable phase once instead of twice (5 epochs -> 4).

**Architecture:**
- **Where.** `AIECtrlPacketToDma`'s shim-parallel `emitPhase`, after the shared-prefix batching
  (`xcol-multicast-plan-shared-prefix-drain.md`). Today every chain in `rest` waits for every prefix batch.
- **Rule.** A drain orders only what depends on it. A rest chain depends on the phase's prefixes if its source
  column contains a tile of the union `U` of the phase's prefix trees (its path may share a switch with a prefix,
  and every tile it configures in its own column could be one a prefix writes), or if it configures a tile outside
  its own column (a cross-sourced tile, `ctrl_pkt_src_col`, whose route crosses other columns). Together the two
  clauses also exclude a chain that configures a tree tile: such a tile is either in the chain's own column, which is
  then a tree column, or cross-sourced. Independent chains
  join the first
  batch; dependent chains keep today's position after the last batch. The shared drain is the special case where
  every rest chain is dependent.
- **Unknown trees.** If any batch is `alone` (a source with no decodable pinned route), `U` is incomplete and every
  rest chain stays dependent: no merge on missing evidence.
- **Per column.** Independence is decided per source column, so a column's chain moves whole; no column is split into
  two chains.
- **Not touched by the rule** (so predicted unchanged; a prediction, not a requirement). The serial schedule; phases without a prefix; the config -> enable barrier; teardown (never
  deduplicated, so never has a prefix); every build where each rest column meets a prefix tree.
- **Gate.** `wormhole.py` on every changed build (real switchboxes, data in flight, completion-token legs);
  `deliver.py` for order.

**Tech Stack:** C++ (MLIR pass in `lib/Dialect/AIEX/Transforms`), lit/FileCheck, Python 3 (rung 19 tools), GNU make,
XRT, `xrt-smi`.

**Spec:** the design above, agreed with the user on 2026-09-24. "Generic" means workload-independent; the rule
touches only control delivery and never an application op. The general form was chosen over a narrow one that drops
a phase's last prefix drain only when the whole rest is independent. It argues from
`xcol-multicast-groups-spec.md` §5 and the parent `xcol-multicast-spec.md` §5 (constraints, device discipline) and
§6 (falsifiers). The evidence is in the rung 17 README, "Latency: a drain against a byte", and in vault
`lab-ctrl-mcast-latency` (2026-09-24): a drain costs about 4 us. An offline check of `g4_ps1` with its enable prefix
moved into the per-tile enable epoch was wormhole SAFE and deliver PASS, and the same move applied to config went
UNSAFE.

## Global Constraints

- **Done means a device PASS** (parent §5): every arm whose build changes must pass on device.
- **Predicted change set** (offline predictor `$TMPDIR/d3_predict.py`, a model, not the gate): 10 shim-parallel
  builds, namely rung 17 `g0_r17_c2_span_ps1`, `g0_r17_c2_spanblind_ps1`, `g0_r17_c4_span_ps1`,
  `g0_r17_c4_spanblind_ps1`, `g3a_ps1`, `g4_ps1`, and rung 19 `g0_r19_span22_ps1`, `g0_r19_span41_ps1`,
  `g0_r19_span51_ps1`, `g0_r19_src1_ps1`.
- **Identity is a measurement, not a gate.** `artifact_diff.py` over every build says exactly which builds the change
  touched, so that each one is gated and run on device, and it checks the predictor. A build is never kept or refused
  for being byte-identical. An unpredicted change is traced to its cause: if the rule explains it and the gates pass,
  it joins the run list; only a change the rule does not explain is a defect.
- **Device safety** (parent §5):
  - `xrt-smi validate` to a file before and after each batch.
  - Shim-parallel arms only where `wormhole.py` is SAFE.
  - A failed arm gets one re-run: a pass then is INTERMITTENT, a second failure stops the batch.
  - Never pipe `xrt-smi` or a `test.exe`; never `make run`.
  - A device run is a `make ... all` with no `==>` line, then the `test.exe` command `make -n ... run` prints
    (`tmp/g_run1.sh`).
- **Latency:** default power mode, never set `--pmode` (user, 2026-09-24). Arms interleaved in a seeded random order
  per repetition, paired differences, raw logs persisted and parsed offline.
- **Toolchain:** `ninja -C build install > $TMPDIR/d3_ninja_<task>.log 2>&1`. Keep the pre-change binaries as
  `$TMPDIR/aie-opt.d3base` and `aiecc.d3base`. Builds must postdate `install/bin/aie-opt`.
- **Lit suite:** `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
  build/test/dialect/AIEX build/test/aiecc`. Baseline: 386 = 375 PASS + 1 XFAIL + 10 UNSUPPORTED.
- **Tools suite:** `cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=..
  XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools` (44 OK). Rebuild the fixtures per the rung 19
  README recipe first if they predate `install/bin/aie-opt`.
- **Before every commit:** `pre-commit run --hook-stage pre-push --files <changed files>`. Commits are subject-only.
- **Ledger:** every deviation is a `Ruling:` line in the plan's SDD ledger.
- **Scratch** under the workspace `tmp/` (`$TMPDIR`); source `<workspace>/tmp/env.sh` in every shell.

## Review Focus

- **A rest chain in a column the tree passes through** (the source column's own trunk, or a tree that leaves its
  range): it must stay dependent. Pinned by `ctrl_pkt_to_dma_prefix_rest_column.mlir`.
- **A cross-sourced rest chain** (free source column, free target, tree columns in between): it must stay dependent.
  Pinned by `ctrl_pkt_to_dma_prefix_rest_xsrc.mlir`.
- **Any batch without a route:** no rest chain moves. Pinned by `ctrl_pkt_to_dma_prefix_rest_noroute.mlir`.
- **A transport cycle between an independent chain and a prefix through data or completion-token worms:** not
  excluded by the rule. Pinned by `wormhole.py` on every changed build (Task 2), and by the tools test in Task 2,
  whose planted side (the prefix epoch's await dropped) must go red.
- **The serial path and single-phase builds drifting:** pinned by Task 2's identity over every other build.

---

### Task 0: baselines

**Files:** none.

- [ ] **Step 1:** Save the toolchain, record the lit baseline, and record the predicted change set and the current
  epochs of `g4_ps1`.

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
cp install/bin/aie-opt $TMPDIR/aie-opt.d3base && cp install/bin/aiecc $TMPDIR/aiecc.d3base
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc \
  > $TMPDIR/d3_lit_base.log 2>&1; tail -n 5 $TMPDIR/d3_lit_base.log
cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools
python3 -c "
import sbx_model
p='../../17-whole-array-matmul/d_g4_ps1/overlay_1_ctrlpkt.prj'
print('d_g4_ps1', [sum(n for *_,n in ep)*4 for ep in sbx_model.epochs(p,'sequence')])"
ls -l --time-style=+%T ../../17-whole-array-matmul/d_g4_ps1/*.elf ../../../../install/bin/aie-opt
git -C ../../../.. diff 54607c4a8..HEAD --stat -- lib include
cat $TMPDIR/d3_predict.txt $TMPDIR/d3_predict19.txt | grep CHANGES
```

Expected: 386 discovered (375 PASS, 1 XFAIL); `d_g4_ps1 [4884, 99276, 12, 192, 11172]`; the 10 predicted builds
above. The `d_` reference builds predate
`install/bin/aie-opt` (a same-source restore rebuild after the shared-drain review fix): the `git diff` over `lib`
and `include` must be empty, which is what lets them stand as references. Ledger all four.

### Task 1: rest chains that no prefix orders join the first batch

**Files:**
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` (`emitPhase`, after the batch packing; and the
  two-phase comment above `emitPhase(configGroups)`)
- Create: `test/dialect/AIEX/ctrl_pkt_to_dma_prefix_rest_free.mlir`, `ctrl_pkt_to_dma_prefix_rest_column.mlir`,
  `ctrl_pkt_to_dma_prefix_rest_xsrc.mlir`,
  `ctrl_pkt_to_dma_prefix_rest_noroute.mlir` (one case per file)

**Interfaces:**
- Consumes: `emitPhase`'s `batches` (`Batch{groups, tiles, alone}`) and `rest`; `TileGroup::{col, row, srcCol}`.
- Produces: no new interface. The emitted sequence changes only for a phase with a prefix whose rest has an
  independent column.

- [ ] **Step 1: Write the four lit tests.** Start each from `ctrl_pkt_to_dma_prefix_noroute.mlir`: one device,
  `RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s`, and group 23 sourced at column 0
  on tile (0,2) with the group 0-1 pinned route of `ctrl_pkt_to_dma_prefix_disjoint.mlir` (copy the array verbatim;
  its tiles are (0,0..5), (1,0), (1,1), (1,2)). Drop the second group. Add one rest packet (a `control_packet` with no
  `mcast_pkt_id` and no `ctrl_pkt_xcol_prefix`) per case, the tiles and allocations it needs, and the checks below.
  Control addresses: column in bits 25 and up, row in bits 20 and up ((2,2): 69206016; (1,3): 36700160; (1,2):
  35651584).
  - **`rest_free`**: the rest packet targets (2,2), issued from column 2 (`%tile_2_0`, alloc
    `@ctrlpkt_col2_mm2s_chan0`, `ctrl_pkt_shim_chan = 0` on (2,2)). Column 2 holds no tree tile, so it joins the
    prefix epoch:

```
// CHECK: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// CHECK-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: aiex.dma_await_task
```

  - **`rest_column`**: the rest packet targets (1,3), issued from column 1 (`%tile_1_0`, alloc
    `@ctrlpkt_col1_mm2s_chan0`, `ctrl_pkt_shim_chan = 0 : i32` on `%tile_1_3`). Column 1 holds tree tiles, so it
    waits:

```
// CHECK: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
// CHECK-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col1_mm2s_chan0
// CHECK-NEXT: aiex.dma_await_task
```

  - **`rest_xsrc`**: replace group 23 with group 22 sourced at column 2 on tile (2,2), flow 22 carrying the group 2-3
    pinned route of `ctrl_pkt_to_dma_prefix_disjoint.mlir` (tiles in columns 2-3; alloc `@ctrlpkt_col2_mm2s_chan0` on
    `%tile_2_0`). The rest packet targets (4,2) (address 136314880), issued from column 1 through
    `ctrl_pkt_src_col = 1 : i32` on `%tile_4_2` (alloc `@ctrlpkt_col1_mm2s_chan0` on `%tile_1_0`, which carries
    `ctrl_pkt_shim_chan = 0 : i32`). Source column 1 and target (4,2) are both outside the tree, but the route from
    shim 1 to column 4 crosses tree columns 2-3, so it waits. Checks: `col2`, await, `col1`, await.
  - **`rest_noroute`**: `rest_free` with the `ctrl_pkt_pinned_route` removed from flow 23. The tree is unknown, so the
    rest waits. Same checks as `rest_column`, with `col2` in the third line.

- [ ] **Step 2: Run them and watch `rest_free` fail.** The other three are today's behaviour and pass.

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
T=build/test/dialect/AIEX/ctrl_pkt_to_dma_prefix_rest
lit -v ${T}_free.mlir ${T}_column.mlir ${T}_xsrc.mlir ${T}_noroute.mlir > $TMPDIR/d3_t1_red.log 2>&1; grep -E "^(PASS|FAIL)" $TMPDIR/d3_t1_red.log
```

  Expected: `rest_free` FAILs at its first `CHECK-NEXT`; the other three PASS.

- [ ] **Step 3: Implement.** In `emitPhase`, replace the final two emission lines (`for (auto &b : batches)
  emitOne(b.groups);` and `emitOne(rest);`) with:

```cpp
          // A rest chain waits for the prefixes only if one orders it: its
          // source column holds a tile of a prefix tree (its path may share a
          // switch with a prefix, and a prefix may write the tiles it
          // configures there), or it configures a tile outside its own column
          // (a cross-sourced tile, whose route crosses other columns). A rest
          // multicast stays inside its source column, so its representative
          // stands for its members. Any other chain is pushed with the first
          // batch.
          // A batch with no decodable route leaves the trees unknown, so then
          // every rest chain waits. Decided per source column, so a column's
          // chain is never split.
          bool treesKnown = true;
          std::set<int> treeCols;
          for (auto &b : batches) {
            treesKnown &= !b.alone;
            for (auto &t : b.tiles)
              treeCols.insert(t.col);
          }
          std::set<int> dependentCols;
          for (auto &g : rest)
            if (!treesKnown || treeCols.count(g.srcCol) || g.srcCol != g.col)
              dependentCols.insert(g.srcCol);
          std::vector<TileGroup> after;
          for (auto &g : rest)
            (dependentCols.count(g.srcCol) ? after : batches.front().groups)
                .push_back(g);
          for (auto &b : batches)
            emitOne(b.groups);
          emitOne(after);
```

  - `batches` is non-empty here: `emitPhase` returned early when the phase has no prefix.
  - Rewrite the two-phase comment's "(enable-last is the one load-bearing barrier -- enables only after all config
    has landed)" to "(enable-last is the one load-bearing barrier: enables are issued only after every config chain
    has drained, i.e. its tail completion token has returned; arrival at the tile is not awaited)". The drain is a
    shim-side token (independent review, 2026-09-24).
  - Add a sentence to the `emitPhase` comment block after "each batch is one push-all/await-all": "Rest chains that
    no prefix orders are pushed with the first batch (below)."
  - The header comment above `emitPhase` ("delivers every prefix BD first, grouped into batches ..., each batch
    drained, then the rest") becomes: "... each batch drained, then the rest that a prefix orders; rest chains no
    prefix orders ride the first batch".

- [ ] **Step 4: Run the tests, the old prefix tests and the suite.**

```bash
ninja -C build install > $TMPDIR/d3_ninja_t1.log 2>&1; echo rc=$?
T=build/test/dialect/AIEX/ctrl_pkt_to_dma_prefix
lit -v ${T}_rest_free.mlir ${T}_rest_column.mlir ${T}_rest_xsrc.mlir ${T}_rest_noroute.mlir ${T}_disjoint.mlir \
  ${T}_overlap.mlir ${T}_noroute.mlir ${T}_noroute_first.mlir ${T}_two_spares.mlir ${T}_per_source.mlir \
  > $TMPDIR/d3_t1_green.log 2>&1; grep -cE "^PASS" $TMPDIR/d3_t1_green.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc \
  > $TMPDIR/d3_t1_suite.log 2>&1; tail -n 5 $TMPDIR/d3_t1_suite.log
```

  Expected: 10 PASS; suite 390 = 386 + 4, same XFAIL.

- [ ] **Step 5: Prove each negative case pins its own clause.** In a scratch copy of the pass, drop one disjunct at a
  time, rebuild, and run the four `rest_*` tests: without `!treesKnown`, only `rest_noroute` FAILs; without
  `treeCols.count(g.srcCol)`, only `rest_column`; without `g.srcCol != g.col`, only `rest_xsrc`. Each FAIL is at the
  first `CHECK-NEXT`, and `rest_free` passes throughout. Restore the pass, rebuild, re-run Step 4's ten tests (10
  PASS). Ledger the three results.

- [ ] **Step 6: Commit.**

```bash
git add lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp test/dialect/AIEX/ctrl_pkt_to_dma_prefix_rest_{free,column,xsrc,noroute}.mlir
git commit -m "ctrlpkt-to-dma: rest chains no prefix orders join the first prefix epoch"
```

### Task 2: offline -- identity, the changed arms, gates

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (class `Deadlock` gains
  one artifact test)

**Interfaces:**
- Consumes: Task 1's toolchain; `$TMPDIR/d_t2_src.txt` (62 builds, `<rung> <name> <flags>`); the three builds made
  since: `17 d_w2_ps0|d_w2_ps1 COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-1/2-3/4-5/6-7 PARALLEL_SHIMS=0|1` and
  `17 d_off8_ps1 COLS=8 CTRL_MCAST=off PARALLEL_SHIMS=1`.
- Produces: `$TMPDIR/d3_t2_gates.txt` (the `tmp/g_batch.sh` grep format:
  `<name> net_check=<rc> deliver=<rc> wormhole=<rc> reach=<rc> groups: ...`), `$TMPDIR/d3_t2_table.txt`, and the run
  list `$TMPDIR/d3_devrun.txt` (`<rung> <name> <flags>`, exact build flags).

- [ ] **Step 1: Identity.** Build the 65-build list, rebuild each into `d3_<base name>` (strip a leading `d_`), and
  diff against the build it came from.

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration
{ sed 's/ \([^ ]*\) / d_\1 /' $TMPDIR/d_t2_src.txt
  echo "17 d_w2_ps0 COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-1/2-3/4-5/6-7 PARALLEL_SHIMS=0"
  echo "17 d_w2_ps1 COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-1/2-3/4-5/6-7 PARALLEL_SHIMS=1"
  echo "17 d_off8_ps1 COLS=8 CTRL_MCAST=off PARALLEL_SHIMS=1"; } > $TMPDIR/d3_t2_src.txt; wc -l < $TMPDIR/d3_t2_src.txt  # 65
xargs -P4 -L1 sh -c 'n=d3_${1#d_}; cd $([ "$0" = 17 ] && echo 17-whole-array-matmul || echo 19-ctrl-multicast-bench) && make BUILDDIR=$n $(echo "$@" | cut -d" " -f2-) all > $TMPDIR/d3_t2_$n.log 2>&1; echo "$n rc=$?"' \
  < $TMPDIR/d3_t2_src.txt > $TMPDIR/d3_t2_rc.txt 2>&1
grep -c 'rc=0' $TMPDIR/d3_t2_rc.txt; grep -L '==>  aiecc' $TMPDIR/d3_t2_d3_*.log   # 65; no file listed
: > $TMPDIR/d3_t2_ident.txt
while read -r rung name flags; do d=$([ $rung = 17 ] && echo 17-whole-array-matmul || echo 19-ctrl-multicast-bench)
  python3 19-ctrl-multicast-bench/tools/artifact_diff.py $d/$name $d/d3_${name#d_} > /dev/null 2>&1 && r=identical || r=changed
  echo "$name $r" >> $TMPDIR/d3_t2_ident.txt; done < $TMPDIR/d3_t2_src.txt
grep -c identical $TMPDIR/d3_t2_ident.txt; grep changed $TMPDIR/d3_t2_ident.txt
```

  Expected: 65 `rc=0`; 55 identical; changed exactly the 10 predicted (`d_` prefixed). A mismatch either way is
  traced before continuing: an unpredicted change the rule explains is admitted to Steps 2-5 (gated, then run on
  device) and the predictor is corrected; a change the rule does not explain is a defect. A predicted build that stays
  identical is a finding about the predictor.

- [ ] **Step 2: Epochs of the changed builds.** For each changed build, print `sbx_model.epochs` bytes per epoch
  before and after (rung 19: every entry of `sbx_model.entries`). Expected: `d3_g4_ps1 [4884+x, 99276-x, 204, 11172]`
  (four epochs: the enable phase in one), where `x` is the columns 4-7 config moved into the prefix epoch. The other
  nine keep their epoch count, and only bytes move from the rest epoch to the prefix epoch.

- [ ] **Step 3: Gates** on the 10 changed builds: `deliver.py`, `wormhole.py` (SAFE) and `reach.py` rc 0, and
  `net_check.py` rc equal to its `d_` reference's (this pass does not change routing; 7 of the 10 references already
  fail it with `EW-ABOVE-SHIM`, as the rung 19 README records for unconstrained span builds). Each build has one `.prj` (rung 19: `overlay_2_ctrlpkt_*.prj`).

```bash
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration; TL=19-ctrl-multicast-bench/tools
: > $TMPDIR/d3_t2_gates.txt
grep changed $TMPDIR/d3_t2_ident.txt | while read -r name _; do
  rung=$(grep " $name " $TMPDIR/d3_t2_src.txt | cut -d' ' -f1); d=$([ $rung = 17 ] && echo 17-whole-array-matmul || echo 19-ctrl-multicast-bench)
  n=d3_${name#d_}; p=$(ls -d $d/$n/*.prj); line=$n
  for t in net_check deliver wormhole reach; do python3 $TL/$t.py $p > $TMPDIR/d3_t2_${t}_$n.log 2>&1; line="$line $t=$?"; done
  g=$(python3 -c "import sys; sys.path.insert(0,'$TL'); import net_check; print(' '.join('%d@%d[%d-%d]'%x for x in net_check.groups('$p')))" 2>/dev/null)
  echo "$line groups: $g" >> $TMPDIR/d3_t2_gates.txt; done
cat $TMPDIR/d3_t2_gates.txt
```

  Expected: 10 lines; `deliver`, `wormhole`, `reach` 0; `net_check` 0 for `d3_g4_ps1`, `d3_g3a_ps1`,
  `d3_g0_r19_span51_ps1` and 1 for the other seven (compare with the same loop run on the `d_` references). Write
  `d3_t2_gates.txt`. A build that is UNSAFE is a finding against the rule. Record
  which chain and resource close the cycle, take the build off the run list, and stop to report: the rule is meant
  to exclude this.

- [ ] **Step 4: Pin the shape in the tools suite.** Add to `Deadlock`:

```python
    def test_independent_rest_joins_prefix_epoch_and_is_safe(self):
        # rung 17 SPAN_GROUPS=0-3 on 8 columns: columns 4-7 hold no prefix
        # tree tile, so their enable chains ride the prefix epoch; the enable
        # phase is one epoch and the wormhole check finds no cycle.
        prj = r17c("d3_g4_ps1")
        eps = sbx_model.epochs(prj, "sequence")
        self.assertEqual(len(eps), 4)
        rc, out = run("wormhole.py", prj)
        self.assertEqual(rc, 0, out)
        self.assertIn("SAFE (0 findings)", out)

        # red side: the prefix epoch's await dropped keeps the prefix in
        # flight with the residuals, which the check must call a cycle
        def edit(text):
            return re.sub(
                r"\n[^\n]*aiex\.dma_await_task\(%0\)[^\n]*", "", text, count=1
            )

        with Planted(prj, edit) as p:
            rc, out = run("wormhole.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("UNSAFE", out)
```

  Run it against `d_g4_ps1` first (5 epochs: FAIL), then `d3_g4_ps1` (PASS). Rebuild the fixtures if stale and run
  the whole tools suite: 45 OK.

- [ ] **Step 5: Table and run list.** `d3_devrun.txt` = the 10 changed builds under their `d3_` names, each with its
  exact build flags from `d3_t2_src.txt`, rung 17 first, `d3_g4_ps1` first of all.

- [ ] **Step 6: Commit** the test.

```bash
git add programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py
git commit -m "reconfig: rung 19 tools -- independent rest chains ride the prefix epoch and stay wormhole-safe"
```

### Task 3: device runs

**Files:** none modified.

- [ ] **Step 1:** Copy `tmp/d_batch.sh` to `tmp/d3_batch.sh`. It reads `$TMPDIR/d3_devrun.txt`, greps
  `$TMPDIR/d3_t2_gates.txt`, and writes `$TMPDIR/d3_t3_batch_ps$S.txt` and `d3_t3_line_*`. Keep the
  `log=$T/g_t8_run_${name}_r$try.log` line (the file `g_run1.sh` writes; the `d3_` names keep it unique). Diff the
  copy against `d_batch.sh`, check one arm's `test.exe` command with `make -n`, and check that `make all` prints no
  `==>` for every arm.
- [ ] **Step 2:** `xrt-smi validate > $TMPDIR/d3_t3_validate_pre.log 2>&1`; 3 PASSED.
- [ ] **Step 3:** `tmp/d3_batch.sh 1 ""`. Expected: every arm rc 0, `0 timeouts`, `result=PASS`.
- [ ] **Step 4:** `xrt-smi validate > $TMPDIR/d3_t3_validate_post.log 2>&1`; write `$TMPDIR/d3_t3_table.txt`.

### Task 4: latency, paired

**Files:** none modified.

- [ ] **Step 1:** Copy `tmp/d_lat_campaign.sh` to `tmp/d3_lat_campaign.sh` with its arm file, order files, summary
  file and line files renamed `d3_lat_*`, and its run tag `_d3lat_rep${k}_r$try`. Arms in `$TMPDIR/d3_lat_arms.txt`,
  each with `WARMUP=5 ITERS=30`: `d_g4_ps1` and `d3_g4_ps1` (the drain removed), `d_g3a_ps1` and `d3_g3a_ps1`
  (config overlap only).
- [ ] **Step 2:** Validate, run 10 repetitions, validate. Every invocation must PASS.
- [ ] **Step 3:** Parse offline with a copy of `tmp/d_lat_parse.py` as `tmp/d3_lat_parse.py`: its glob reads
  `g_t8_run_*_d3lat_rep*_r*.log` and its filename regex becomes `g_t8_run_(.+)_d3lat_rep(\d+)_r(\d+)\.log`; `BYTES`/`DRAINS` hold the four arms (from Task 2 Step 2's epochs); the pairs are
  `paired('d_g4_ps1','d3_g4_ps1', ...)` and `paired('d_g3a_ps1','d3_g3a_ps1', ...)`. Expected:
  `d_g4 - d3_g4` near the measured drain cost (about +4 us); `d_g3a - d3_g3a` (48 bytes moved) expected unresolved. Report an
  interval that includes 0 as unresolved.

### Task 5: records

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`: a paragraph "Independent rest
  chains" at the end of "Shared prefix drain": the rule, the unknown-tree fallback, the change set, identity, gates,
  device and the paired latency.
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/README.md`: one line under "Latency: a drain
  against a byte" with the `g4` pair.
- Vault (workspace worktree): `3-lab/ctrl-pkt/lab-ctrl-mcast-latency.md` Progress entry; `1-maps/ctrl-pkt/ctrl-pkt.md`
  Latest line and ranking.

- [ ] **Step 1:** Write the sections from the Task 2-4 tables.
- [ ] **Step 2:** Commit mlir-aie: `git commit -m "reconfig: independent rest chains -- results, device runs and latency"`.
- [ ] **Step 3:** Vault: commit, merge `main`, `catalog-check`, `vault-land obsidian ctrl-pkt-reconf-bcast-0`. End
  with a fresh whole-branch review of this plan's commits.
