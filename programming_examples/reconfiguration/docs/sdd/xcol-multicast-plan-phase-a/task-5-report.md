# Task 5 report: packet-group assignment (0c)

Status: DONE
Outcome: **DEFERRED: cause not addressed by join-on-destination** (step 1 cause check)
Commit: none. I made no C++ change. The working tree is clean at HEAD 9eb7dcb18.
Old binary: `$TMPDIR/aie-opt.t4`, a copy of `install/bin/aie-opt` at 9eb7dcb18. `cmp` shows the install is unchanged.

## Summary

The step 1 gate passes: several reductions still fail on `aie-opt.t4` with `Unable to find a legal routing`. The cause
check fails. The audit's measured failure has two parts:
- the ss3 input fails for a reason group assignment does not touch;
- the cross-group failure (e01 / v1 / vn) reduces to a minimal repro whose failing trees share **no** destination.

Join-on-destination does not reach either one, so under the binding gate I stopped before step 2.

## Method

1. I copied `install/bin/aie-opt` to `$TMPDIR/aie-opt.t4`.
2. I ran every `*_pin.mlir` input in `tmp/audit/r5_split/` through `aie-opt.t4 --aie-create-pathfinder-flows`:
   - ss3_pin, ss4_pin (identical to ss3), v1_pin, vn_pin, v2_pin, v2c_pin and e01_pin fail with `Unable to find a legal routing`;
   - base_pin routes.
3. I reduced each input with a ddmin over the top-level ops of one device (`$TMPDIR/t5/red.py`), then greedily removed
   individual `packet_dest` lines and tile/device attributes. I kept the pinned-route annotations verbatim.
4. For diagnosis only, I rebuilt `build/bin/aie-opt` (not the install) with two temporary `LLVM_DEBUG` prints:
   - each flow's `packetGroupId` at findPaths;
   - each `accountEdge` call that takes the circuit branch (`usedCapacity++`), with the cell's group and whether the id
     was already present.

   A second reducer predicate ("cross") required the `Unable` error **and** a cross-group circuit count on a cell that
   `findPaths` reports over capacity. Afterwards I reverted the prints (`git checkout`) and rebuilt `build/bin/aie-opt`
   at HEAD. Every repro below fails identically on `aie-opt.t4` and on the rebuilt HEAD `build/bin/aie-opt`.

## Reduction trail and cause-check evidence

### A. ss3 (the input the brief names): same-group failure. 0c is not involved.

`ss3_pin.mlir`, main device: 113 items reduce to 2 flows (`$TMPDIR/t5/repro_ss3_samegroup.mlir`), then to one
destination each (`repro_ss3_samegroup_1dest.mlir`):
- `packet_flow(28)`: `(0,0) South:3 -> (0,2) TileControl:0`, pinned to the class tree;
- `packet_flow(27)`: `(0,0) DMA:0 -> (0,2) TileControl:0`, pinned to the trunk tree.

The two flows **do** share destination (0,2) TileControl:0, and the old `addFlow` already puts them in **one group**. The
debug print shows `grp 0` for both. In the unreduced main device both are `grp 1`.

The overflowing cell is `(0,3) South5 -> TileControl0`, with `used_capacity = 2`:
- The trunk tree fans `South5` out to `North4` and `TileControl0`.
- `accountEdge` stamps the packet id on the whole row and column of every cell it shares. The trunk's second branch
  therefore finds its own id 27 already present (`idPresent 1`) and is counted as circuit use (+1).
- The class flow's share of the same cell then leaves `packetFlowCount > 0`, which the end-of-group fixup turns into
  another +1. That makes 2.

This is a within-group defect in `accountEdge` (a tree's own fan-out is counted as a circuit). The groups are already
joined, so join-on-destination cannot change it.

### B. e01 / v1 / vn: cross-group failure. The minimal repro shares no destination.

`e01_pin.mlir` @sequence_config: 619 items, then 135 (tiles and flows only), then 3 flows by ddmin
(`repro_e01_shared_dest.mlir`), then the destination and attribute trims (`repro_e01_min_nodest.mlir`, 20 lines):
- `packet_flow(0)`: data, `(0,0) DMA:0 -> (0,1) DMA:1`;
- `packet_flow(28)`: `(0,1) South:2 -> (1,5) TileControl:0`, pinned (the hand tree);
- `packet_flow(27)`: `(0,0) DMA:0 -> (0,2) TileControl:0`, pinned (the trunk tree).

What happens:
- `addFlow` gives flow 0 group 0 and flow 28 group 1.
- Flow 27 is co-sourced with flow 0, so it merges through the same-source early return and stays in group 0.
- The pinned trees share cells `(0,2) North3->(0,3) South3`, `(0,3) South3->North3` and `(0,3) North3->(0,4) South3`.
  Each is counted twice (`grp 1 cellgrp 0 ... idPresent 0`, then `used_capacity = 2`).

The failing trees' destinations:
- the group 0 tree (flows 0 and 27): {(0,1) DMA:1, (0,2) TileControl:0};
- the group 1 tree (flow 28): {(1,5) TileControl:0}.

**They share no destination.** The unminimized `repro_e01_shared_dest.mlir` has flow 28 going to all eight class
tiles, including the shared (0,2). It has the same groups (0 and 1) and exactly the same three over-capacity cells.
So the shared destination is incidental to the failure.

v1 (the class unpinned; the router routes it from the memtile fork) reduces the same way (`repro_v1_min_nodest.mlir`).
Removing flow 28's (0,2) destination keeps the cross-group overflow. The minimal form's class goes only to
(1,5) TileControl:0.

In the full, unreduced e01 input the class does share four destinations with the trunk ((0,2)-(0,5) TileControl:0).
Join-on-destination would probably hide the failure there. But the reduction shows the cause is cross-group cell
sharing in `accountEdge` (AIEPathFinder.cpp ~841-860) between trees whose destinations need not overlap. The group
rule only covers the case where they happen to overlap.

### Other inputs

- v2_pin and v2c_pin fail before findPaths' first iteration (no over-capacity report), so this is a different failure.
- The audit's "null" case on identical cells (`vs_pin`) does **not** hit `Unable`. It routes and fails later with
  `packet switched source South3 cannot match another connect or masterset operation`, from the duplicate rule block
  at the shim. c4s_10 fails the same way.
- v0s3_in fails on the 4-slot limit.

## Not done (gated)

I made no step 2 change, so there is no test file, no router_diff, no lit comparison, no artifact rebuild, no
`t5_report.md` and no commit. The artifact `.base` dirs are untouched.

## Files

Repo: none changed. `git status` is clean. `build/bin/aie-opt` was rebuilt at HEAD after the diagnostic prints were
reverted; the install was not touched.

Scratch (`$TMPDIR/t5/`):
- `repro_ss3_samegroup.mlir` and `repro_ss3_samegroup_1dest.mlir`: finding A;
- `repro_e01_min_nodest.mlir`: minimal, cross-group, no shared destination;
- `repro_e01_shared_dest.mlir`: the same failure with an incidental shared destination;
- `repro_v1_min_nodest.mlir`;
- `red.py`: the ddmin with the plain and "cross" predicates;
- the per-input `*.t5` debug extracts.

## Concerns / for the controller and user

1. 0c stays a recorded defect, deferred to Phase B. Record it in Task 7. The recorded defect should be restated:
   - (i) the `addFlow` max-id / same-source-no-merge group assignment is real (flow 27 is kept out of flow 28's group);
   - (ii) but the router failure the audit measured comes from `accountEdge` treating any cross-group cell share as
     circuit use, and it happens with disjoint destinations too.

   A fix that addresses the cause would have to let trees in different groups share a cell, or merge groups on shared
   cells, not only on shared destinations. That is a different and wider semantic change than the spec's §3 0c.
2. Finding A is a separate `accountEdge` defect: a tree's own fan-out from one slave port is counted as circuit use,
   because the row/column id stamp makes its second branch look like a duplicate id. Together with any second flow
   in the same group sharing that cell, this overflows. The ss3 split therefore fails even with correct group
   assignment. Phase B's class split will hit this as well.
3. The user may want to judge whether the unminimized shared-destination repro (`repro_e01_shared_dest.mlir`) is
   enough to justify landing join-on-destination as a partial mitigation. I did not test that: the gate forbids the
   C++ change.

---

## Reopen (after the independent verifier, HEAD 887f7a9fa)

Outcome: **DECISION POINT: user review needed**. Status: DONE_WITH_CONCERNS.
Nothing is committed. The change is uncommitted in `lib/Dialect/AIE/Transforms/AIEPathFinder.cpp`, and the new test
`test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir` is untracked.

### The first cause check was wrong on e01

I accept the verifier's correction on the e01 half. `repro_e01_min_nodest` trimmed flow 28's declared `packet_dest`
lines but kept its 8-destination pinned tree. That tree still terminates at (0,2)-(0,5) TileControl:0, so "no shared
destination" held only in the declared IR, not in the routing. The ss3 half (defect (b), a within-group fan-out false
positive) stands.

### Step 1 again: repro with declared dests matching the pins

I rebuilt the repro from e01 @sequence_config with every flow whose source is (0,0) DMA:0 or (0,1) South:2, and
their declared destinations unchanged. I then checked the declared dests against the pins with
`$TMPDIR/t5/decpin.py`:
- data flow 0: (0,0) DMA:0 -> (0,1) DMA:1;
- class flow 28: (0,1) South:2 -> 8 TileControl dests, which match its pin's 8 TileControl terminals;
- trunk ids 15, 26, 27, 29, 30 and 31: each is (0,0) DMA:0 -> its own TileControl, and together they match the trunk
  pin's six terminals (0,0)-(0,5).

Result on `aie-opt.t4`: rc 1, `Unable to find a legal routing`. The overflow cells are (0,2) North3->(0,3) South3,
(0,3) South3->North3 and (0,3) North3->(0,4) South3.

**Cause check passes.** Flow 0 opens group 0 at (0,0) DMA:0. The trunk ids take the same-source early return and
stay in group 0, and the class opens group 1. The two trees share destinations (0,2)-(0,5) TileControl:0, and they
collide on (0,3) South:3->North:3.

I wrote this as `test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir`: the header, the invariant comment, and
`RUN: aie-opt --aie-create-pathfinder-flows %s | FileCheck %s`. The CHECKs are on `aie.switchbox(%tile_0_3)`:
- `amsel<5> (3)` is North:3's master;
- `packet_rules(South : 3)` carries `rule(31, 28, ...)` and `rule(31, 31, ...)` on that amsel.

RED on `aie-opt.t4`: rc 1, `Unable`, and FileCheck rc 2 (empty stdout).

### Steps 2-3

I applied the brief's step-2 code verbatim: the group-assignment block, the same-source loop, and `#include <set>`.
`ninja -C build install` rc 0. `lit -v` on the new test gives **PASS** (`$TMPDIR/t5.log`).

### Step 4: the full table is in `$TMPDIR/t5_report.md`

- **router_diff** (`$TMPDIR/t5_diff.log`): 69 files, 3 differ.
  - The new test: rc 1->0.
  - `amsel_exhausted_arbiter.mlir`: rc 1->0. The groups merge, so the arbiter no longer exhausts.
  - `test_congestion_flow_pktflow_cascade_all_in_one.mlir`: rc 0->0, but the routing differs.
- **lit** (`$TMPDIR/lit_t5.log`): 286 tests, 2 FAIL: `amsel_exhausted_arbiter` and
  `test_congestion_flow_pktflow_cascade_all_in_one`. `lit_t6.log` has 0 FAIL.
- **Artifacts**: 23 arms rebuilt from scratch. This includes `build_t6_src1_ps{1,0}`, whose `.base` copies come from
  Task 6's builds. 21 are identical (mod PDI header noise) with equal file lists. Two differ:
  - r17 `build_c8_span`: more ports now sit at the 4-rule max (2 -> 5).
  - r17 `build_c4_spanblind`: a channel relabel only, with the same max.

  Both are deliver PASS and wormhole SAFE before and after.
- **Audit inputs after the change**:
  - e01_pin now routes (rc 0).
  - ss3/ss4, v1, vn, v2 and v2c still fail with `Unable`, as expected: defect (b) remains.

### Concerns

1. The join also applies to plain data designs, outside control-overlay routing. It changes an upstream lit test's
   routing, and it removes the Task 4 exhausted-arbiter repro. Both need a user decision: rewrite the tests, or
   scope the join (for example to `controlOverlayRouting` or pinned compiles). Scoping would be a widening beyond
   the brief, so I did not do it.
2. Defect (b), the within-group fan-out counted as circuit use in `accountEdge`, is still open and blocks ss3/v1/vn.
3. clang-format is not on PATH in this env, and I ran no pre-commit because nothing is committed. Run pre-commit
   before any commit.
4. The diagnostic `LLVM_DEBUG` prints from the first pass were reverted before the reopen. The working tree holds
   only the brief's code.
