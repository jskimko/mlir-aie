<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Disjoint multicast groups share a prefix drain: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** in the shim-parallel schedule, the common prefixes of multicast groups whose routed trees are disjoint are
pushed together and drained once per phase, instead of one source shim at a time. The two-group 8-column matmul then
drains as often as one-group `span` (4 epochs, not 6), so the later width sweep compares widths, not barrier counts.

**Architecture:**
- **Where.** `AIECtrlPacketToDma`'s `emitPhase` (shim-parallel path only). Today it groups prefix BDs by source
  column (`prefixBySrc`) and emits one push-all/await-all per source, then the rest.
- **Rule.** Source columns are packed first-fit, in ascending column order, into batches whose prefix trees are
  pairwise tile-disjoint. Each batch is one push-all/await-all. Tile-disjoint trees share no switch, so no arbiter.
  The serialization exists because two prefix worms that share arbiters at two switchboxes can each hold one and
  wait for the other (the `emitPhase` comment), and disjoint trees rule that out.
- **Trees.** A group's tree is the tile set of the `ctrl_pkt_pinned_route` on the device's `aie.packet_flow(<spare>)`
  sourced at the group's source shim, decoded with `AIE::decodePinnedRoutes`. The route is what the pathfinder replays
  under adaptive and blind pinning. A group whose flow has no decodable route (`PIN=off`, hand-written IR) goes in a
  batch of its own, which is today's behaviour.
- **Unchanged.** The serial schedule, every phase with at most one prefix source (so every build with at most one
  cross-column group), the config -> enable barrier and the residual phase.
- **Gate.** `wormhole.py` checks the merged epoch against the real routed switchboxes, with the config device's data
  flows in flight and the completion-token legs. It does not use the pinned routes, so it is independent of the
  lowering's rule. `deliver.py` checks order.

**Tech Stack:** C++ (MLIR pass in `lib/Dialect/AIEX/Transforms`), CMake, lit/FileCheck, Python 3 (rung 19 tools),
GNU make, XRT, `xrt-smi`.

**Spec:** `programming_examples/reconfiguration/docs/xcol-multicast-groups-spec.md` §5 ("Relaxing the drain is a
separate, later increment. It is gated on the wormhole check with data included"), under the parent
`xcol-multicast-spec.md` §5 (constraints, device discipline) and §6 (falsifiers). The rule above (tile-disjoint
pinned trees, first-fit, fallback to one batch per source) is this plan's design decision. It was agreed with the user
on 2026-09-24: "disjoint tasks should share a drain". The same conversation declined ASAP overlap of prefixes with
residuals, and a size threshold for multicasting a small phase (a DSE knob).

## Global Constraints

- **Done means a device PASS** (parent §5): every arm whose build changes must pass on device. Offline gates only
  admit an arm to the device.
- **No regressions:** every arm with at most one prefix source per phase is binary-identical (`artifact_diff.py`:
  every `.bin` equal, ELF within the build-noise mask). That is every existing arm except `g3_ps1`.
- **Device safety** (parent §5, FD):
  - `xrt-smi validate` to a file before and after each batch.
  - Serial arms first, one at a time.
  - Shim-parallel arms only where `wormhole.py` is SAFE.
  - A failed arm gets one re-run (user's standing approval): a pass then is INTERMITTENT, and a second failure stops
    the batch.
  - Never pipe `xrt-smi`, a `test.exe` or `make run`.
  - A device run is a `make ... all` with no `==>` line, then the `test.exe` command `make -n ... run` prints, started
    directly (`tmp/g_run1.sh`, `tmp/g_batch.sh` from the groups plan).
- **Toolchain:** `ninja -C build install > $TMPDIR/d_ninja_<task>.log 2>&1`. Builds must postdate
  `install/bin/aie-opt` and `aiecc`. Keep the pre-change binaries as `$TMPDIR/aie-opt.dbase` and `aiecc.dbase`.
- **Lit suite:** `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
  build/test/dialect/AIEX build/test/aiecc`. Baseline after the groups plan: 381 = 370 PASS + 1 XFAIL + 10
  UNSUPPORTED.
- **Tools suite:** `cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=..
  XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools` (43 tests OK after the groups plan).
- **Before every commit:** `pre-commit run --hook-stage pre-push --files <changed files>` must pass. Commits are
  subject-only, no trailers.
- **Scratch** under the workspace `tmp/` (`$TMPDIR`); source `<workspace>/tmp/env.sh` in every shell.

## Review Focus

- **A prefix group with no pinned route** (`PIN=off`, or IR without the attribute): it must keep a batch of its own,
  never merge on missing evidence. Pinned by Task 1's `NOROUTE` lit case and the unchanged
  `ctrl_pkt_to_dma_prefix_per_source.mlir`.
- **Adjacent groups** (one ends at column 3, the next is sourced at column 4): the trees meet at neighbouring shims but
  share no tile, so they merge. Pinned by Task 2's width-2 arm (four trees, each adjacent to the next) and its
  `wormhole.py` verdict.
- **Overlapping trees** (a net that leaves its range, or two groups routed through one switch): they must not merge.
  Pinned by Task 1's `OVERLAP` lit case.
- **The route read from the wrong device or flow** (the lowering runs per device; the spare's flow must be the one
  sourced at the group's source shim on that device). Pinned by Task 1 Step 6, which reads the attributes on the main
  device of `g3_ps1`, and by Task 2's epoch counts.
- **The serial path drifting.** Pinned by Task 2's identity check on every `_ps0` arm.

---

### Task 0: baselines

**Files:** none.

- [ ] **Step 1:** Save the toolchain and record the lit baseline and the current epochs of the arms this plan
  changes.

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
cp install/bin/aie-opt $TMPDIR/aie-opt.dbase && cp install/bin/aiecc $TMPDIR/aiecc.dbase
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc \
  > $TMPDIR/d_lit_base.log 2>&1; tail -n 5 $TMPDIR/d_lit_base.log
cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools
python3 -c "
import sbx_model
for x in ('g3_ps1','g1w8_ps1'):
    p='../../17-whole-array-matmul/%s/overlay_1_ctrlpkt.prj'%x
    print(x, [sum(n for _,_,n in ep)*4 for ep in sbx_model.epochs(p,'sequence')])"
```

Expected: 381 discovered (370 PASS, 1 XFAIL). `g3_ps1 [4884, 4884, 21060, 12, 12, 11100]` and
`g1w8_ps1 [4884, 21156, 12, 11196]`. Record both lines in the ledger.

### Task 1: prefix batches by pinned-tree disjointness

**Files:**
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` (`emitPhase`, about lines 603-630; include
  `aie/Dialect/AIE/Transforms/AIEPathFinder.h`)
- Modify: `lib/Dialect/AIEX/Transforms/CMakeLists.txt` (`LINK_LIBS PUBLIC` gains `AIETransforms`; that library
  links no AIEX library, so there is no cycle)
- Create: `test/dialect/AIEX/ctrl_pkt_to_dma_prefix_disjoint.mlir`

**Interfaces:**
- Consumes: `AIE::decodePinnedRoutes(mlir::Attribute) -> std::vector<std::pair<PathEndPoint, SwitchSettings>>`,
  `AIE::kPinnedRouteAttr` (`include/aie/Dialect/AIE/Transforms/AIEPathFinder.h`); `TileGroup::{srcCol, mcastId,
  xcolPrefix}`.
- Produces: no new interface. The emitted sequence changes only for a phase with two or more prefix sources whose
  trees are tile-disjoint.

- [ ] **Step 1: Generate the test's routes by round trip, not by hand.** A pinned route is a compiler-emitted
  encoding, so take real ones. Route two disjoint two-column groups with the groups plan's shim-row input:

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
aie-opt test/dialect/AIE/pin_control_overlay_span_groups_shim_row.mlir \
  -aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true emit-standalone-overlay=true multicast=span span-groups=0-1/2-3" \
  | aie-opt -aie-pin-control-overlay="mode=adapt" > $TMPDIR/d_t1_routes.mlir
grep -n "ctrl_pkt_mcast_group\|aie.packet_flow(2[0-9])" $TMPDIR/d_t1_routes.mlir | head
```

  Copy, from the first device, the `ctrl_pkt_pinned_route` of the spare flow sourced at `shim_noc_tile_0_0` (group
  `0-1`) and of the one sourced at `shim_noc_tile_2_0` (group `2-3`), with their spare ids. Ledger the two arrays.
  Check that the decoded tile sets are disjoint. The first array's tiles are the tuples after element 4 (see
  `encodePinnedRoute`); list them in the ledger.

- [ ] **Step 2: Write the lit test** `ctrl_pkt_to_dma_prefix_disjoint.mlir`. Start from
  `ctrl_pkt_to_dma_prefix_per_source.mlir` and rename its spares to the two from Step 1 (`<s0>` for group 0-1 with
  source column 0, `<s2>` for group 2-3 with source column 2). Put the member tiles at (0,2) and (2,2), and the allocs
  on columns 0 and 2. Add the two routed spare flows:

```mlir
  aie.packet_flow(<s0>) {
    aie.packet_source<%tile_0_0, DMA : 0>
    aie.packet_dest<%tile_0_2, TileControl : 0>
  } {ctrl_pkt_pinned_route = [<array from Step 1, group 0-1>], keep_pkt_header = true, priority_route = true}
  aie.packet_flow(<s2>) {
    aie.packet_source<%tile_2_0, DMA : 0>
    aie.packet_dest<%tile_2_2, TileControl : 0>
  } {ctrl_pkt_pinned_route = [<array from Step 1, group 2-3>], keep_pkt_header = true, priority_route = true}
```

  Use three RUN lines over three `-split-input-file` cases:
  - **`DISJOINT`**: both routes as generated. Both prefix pushes come before a single await pair:

```
// DISJOINT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
// DISJOINT-NEXT: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col2_mm2s_chan0
// DISJOINT-NEXT: aiex.dma_await_task
// DISJOINT-NEXT: aiex.dma_await_task
```

  - **`OVERLAP`**: the `<s2>` flow carries group 0-1's array, so its tile set equals the first tree's. The order stays
    one source at a time (push, await, push, await), exactly as `prefix_per_source.mlir` checks today.
  - **`NOROUTE`**: the `<s2>` flow has no `ctrl_pkt_pinned_route`. One source at a time, as above.

- [ ] **Step 3: Run it and watch `DISJOINT` fail.** `OVERLAP` and `NOROUTE` pass, since they are today's behaviour.

```bash
lit -v build/test/dialect/AIEX/ctrl_pkt_to_dma_prefix_disjoint.mlir > $TMPDIR/d_t1_red.log 2>&1; grep -E "^(PASS|FAIL)|error:" $TMPDIR/d_t1_red.log | head
```

  Expected: FAIL at a `DISJOINT-NEXT` line (an await after the first push).

- [ ] **Step 4: Implement.** In `emitPhase`, replace the per-source loop over `prefixBySrc`:

```cpp
          // Prefixes from different source shims share one drain only when
          // their routed trees share no tile, so no switch arbiter: a switch
          // arbiter holds its grant until the end of a packet, so two prefix
          // packets streaming at once that share arbiters at two switchboxes
          // can each hold one and wait for the other. A tree is the tile set of
          // the spare flow's pinned route from the source shim; a source with
          // no decodable route is delivered on its own. Sources are packed
          // first-fit in ascending column order; each batch is one
          // push-all/await-all.
          auto treeOf = [&](int srcCol, int spare) -> std::optional<std::set<TileID>> {
            for (auto flow : device.getOps<AIE::PacketFlowOp>()) {
              if (flow.IDInt() != spare)
                continue;
              for (auto src : flow.getOps<AIE::PacketSourceOp>()) {
                auto tile = cast<AIE::TileOp>(src.getTile().getDefiningOp());
                if (tile.colIndex() != srcCol || tile.rowIndex() != 0)
                  continue;
                std::set<TileID> tiles;
                for (auto &[ep, settings] :
                     AIE::decodePinnedRoutes(flow->getAttr(AIE::kPinnedRouteAttr)))
                  for (auto &[coords, setting] : settings)
                    tiles.insert(coords);
                if (tiles.empty())
                  return std::nullopt;
                return tiles;
              }
            }
            return std::nullopt;
          };
          struct Batch {
            std::vector<TileGroup> groups;
            std::set<TileID> tiles;
            bool alone = false;
          };
          std::vector<Batch> batches;
          for (auto &[srcCol, gs] : prefixBySrc) {
            auto tree = treeOf(srcCol, gs.front().mcastId);
            Batch *fit = nullptr;
            if (tree)
              for (auto &b : batches)
                if (!b.alone &&
                    llvm::none_of(*tree, [&](TileID t) { return b.tiles.count(t); })) {
                  fit = &b;
                  break;
                }
            if (!fit) {
              batches.push_back({});
              fit = &batches.back();
              fit->alone = !tree;
            }
            fit->groups.insert(fit->groups.end(), gs.begin(), gs.end());
            if (tree)
              fit->tiles.insert(tree->begin(), tree->end());
          }
          for (auto &b : batches)
            emitOne(b.groups);
          emitOne(rest);
```

  - Keep the existing comment on `emitPhase` above, and rewrite its "one source shim at a time" sentence to say
    "grouped into batches of sources whose trees share no tile".
  - `emitOne` pushes the chains in the order of its groups, so one batch keeps ascending source order.
  - Every prefix BD of one source carries the group's spare in `mcastId`; check it with an `assert` on `gs` before the
    lookup.
  - Add `#include "aie/Dialect/AIE/Transforms/AIEPathFinder.h"`, and `AIETransforms` to the AIEX transforms
    `LINK_LIBS`.

- [ ] **Step 5: Run the test, the lit suite, and `prefix_per_source`.**

```bash
ninja -C build install > $TMPDIR/d_ninja_t1.log 2>&1; echo rc=$?
lit -v build/test/dialect/AIEX/ctrl_pkt_to_dma_prefix_disjoint.mlir build/test/dialect/AIEX/ctrl_pkt_to_dma_prefix_per_source.mlir \
  > $TMPDIR/d_t1_green.log 2>&1; grep -E "^(PASS|FAIL)" $TMPDIR/d_t1_green.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc \
  > $TMPDIR/d_t1_suite.log 2>&1; tail -n 5 $TMPDIR/d_t1_suite.log
```

  Expected: both PASS; the suite is 382 = Task 0's baseline plus 1, same XFAIL.

- [ ] **Step 6: Read the route on the real device.** In `g3_ps1`'s `ctrlpkt_to_dma.mlir` main device (the device the
  pass lowered), confirm that `aie.packet_flow(23)` sourced at `shim_noc_tile_0_0` and `aie.packet_flow(22)` sourced at
  `shim_noc_tile_4_0` each carry a `ctrl_pkt_pinned_route`, and that the decoded tile sets are disjoint. A two-line
  Python decode of the arrays, following `encodePinnedRoute`, is enough. Ledger the two tile counts.

- [ ] **Step 7: Commit.**

```bash
git add lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp lib/Dialect/AIEX/Transforms/CMakeLists.txt test/dialect/AIEX/ctrl_pkt_to_dma_prefix_disjoint.mlir
git commit -m "ctrlpkt-to-dma: prefixes of groups with tile-disjoint pinned trees share one drain"
```

### Task 2: offline -- identity, the changed arms, a width-2 arm, gates

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (class `Deadlock` gains
  one artifact test)

**Interfaces:**
- Consumes: Task 1's toolchain; the groups plan's build lists `$TMPDIR/g_t6_list.txt` (56 arms) and
  `$TMPDIR/g_t7_list.txt` (6 arms).
- Produces: `$TMPDIR/d_t2_table.txt` and the device run list `$TMPDIR/d_devrun.txt` (`<rung> <name> <flags>`, serial
  first).

- [ ] **Step 1: Identity.** Rebuild the 62 arms of `g_t6_list.txt` and `g_t7_list.txt` into `d_<name>` with the new
  toolchain (the groups plan's `xargs -P4` command, with `d_` in place of `g_`), and `artifact_diff.py <g build>
  d_<name>` on each. Here `<g build>` is `g0_*`, `g1w*`, `g3a_*`, `g3_*` or `g4_*`. Expected: 61 identical and
  `d_g3_ps1` changed. Any other change is a finding: trace it before continuing.

- [ ] **Step 2: The changed arm's epochs.** Run Task 0's epoch print on `d_g3_ps1`. Expected: `[9768, 21060, 24,
  11100]`, four epochs, the two prefixes of each phase in one epoch, as many as `g1w8_ps1`.

- [ ] **Step 3: A width-2 arm** (four sources, each tree adjacent to the next): rung 17 `COLS=8 CTRL_MCAST=span
  SPAN_GROUPS=0-1/2-3/4-5/6-7`, both schedules, into `d_w2_ps{0,1}`. Expected: both build. A rule overflow is recorded
  as a step 2 gate design and the arm leaves the device list. The `ps1` epochs show the four prefixes in one epoch per
  phase (four epochs in total). Anything else is a finding: record which sources split, and why, from their tile sets.

- [ ] **Step 4: Gates** on `d_g3_ps1`, `d_w2_ps0` and `d_w2_ps1`: `net_check.py`, `deliver.py`, `wormhole.py` (SAFE)
  and `reach.py`, all rc 0. Record the spares and sources per group, and the maximum rules per device
  (`net_stats.py --all`).

- [ ] **Step 5: Pin the merged shape in the tools suite.** Add to `Deadlock`:

```python
    def test_merged_disjoint_prefixes_are_one_epoch_and_safe(self):
        # rung 17 two groups (0-3/4-7) after the shared drain: both prefix
        # chains in one epoch, and the wormhole check (real switchboxes, data in
        # flight) finds no cycle in it.
        prj = r17c("d_g3_ps1")
        allocs = [sorted({a for a, _, _ in ep}) for ep in sbx_model.epochs(prj, "sequence")]
        self.assertIn(["A_L3L2_2_shim_alloc", "ctrlpkt_col0_mm2s_chan0"], allocs)
        rc, out = run("wormhole.py", prj)
        self.assertEqual(rc, 0, out)
        self.assertIn("SAFE (0 findings)", out)
```

  Take the second alloc name from Step 2's output (column 4's prefix rides the shim channel it shares with data;
  `A_L3L2_2_shim_alloc` in `g3_ps1`), and ledger it. Run it against the previous build to watch it fail: point `r17c`
  at `g3_ps1` for one run (the two prefixes are in separate epochs there), then restore `d_g3_ps1`. Run the whole
  tools suite.

- [ ] **Step 6: Write the table and the run list:** `d_w2_ps0`, then `d_g3_ps1`, `d_w2_ps1`.

- [ ] **Step 7: Commit** the test.

```bash
git add programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py
git commit -m "reconfig: rung 19 tools -- merged disjoint prefix epoch is one epoch and wormhole-safe"
```

### Task 3: device runs

**Files:** none modified.

- [ ] **Step 1:** Point `tmp/g_batch.sh` at `$TMPDIR/d_devrun.txt` and `$TMPDIR/d_t2_table.txt` (a copy,
  `tmp/d_batch.sh`). Check one arm's extracted `test.exe` command with `make -n`, and check that `make all` prints no
  `==>`.
- [ ] **Step 2:** `xrt-smi validate > $TMPDIR/d_t3_validate_pre.log 2>&1`; 3 PASSED.
- [ ] **Step 3:** The serial arm `d_w2_ps0`. Expected: rc 0, `0 timeouts`, `result=PASS`.
- [ ] **Step 4:** Validate, then the shim-parallel arms `d_g3_ps1` and `d_w2_ps1` (SAFE only).
- [ ] **Step 5:** `xrt-smi validate > $TMPDIR/d_t3_validate_post.log 2>&1`; write `$TMPDIR/d_t3_table.txt`.

### Task 4: records

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`: a subsection "Shared prefix drain"
  under "Multicast groups", covering the rule, the fallback, the epoch counts before and after (`g3_ps1` 6 -> 4, `w2`),
  the identity result, the gates and the device table. Label latency as smoke.
- Modify: `programming_examples/reconfiguration/docs/xcol-multicast-groups-spec.md` §5 "Not changed here": one status
  line saying the drain relaxation for disjoint groups is done, with a pointer.
- Vault (workspace worktree): `3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md`, a dated Progress entry;
  `1-maps/ctrl-pkt/ctrl-pkt.md`, the Latest line and the ranking. The next step is the latency instrument on rung 17
  with the clock pinned.

- [ ] **Step 1:** Write the sections from the Task 2 and Task 3 tables.
- [ ] **Step 2:** Commit mlir-aie: `git commit -m "reconfig: shared prefix drain -- results and device runs"`.
- [ ] **Step 3:** Vault: commit, merge `main` into the branch, `catalog-check`, `vault-land obsidian
  ctrl-pkt-reconf-bcast-0`. End with a fresh whole-branch review of this plan's commits.
