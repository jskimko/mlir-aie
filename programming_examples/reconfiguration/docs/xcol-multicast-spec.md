<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Cross-column control multicast under the switch slot limits (design spec)

**Status.** Decided design, 2026-09-22. It was converged over six rounds of independent audit (evidence, design,
safety) of an initial six-lever analysis. The decision session and its record are in the vault:
`3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md`. This file is the design the implementation plans argue from
(`xcol-multicast-plan-phase-a.md` implements Phase A).

**Goal.** A cross-column control multicast that is general (any group shape, any design), clean (each change at the
layer that owns the invariant) and as scalable as the hardware allows (up to the whole 8 x 4 npu2 core array,
several groups, every configuration's routes co-resident), with switch slot budgets treated as the first-order
constraint.

## 1. The budgets a control multicast consumes

| budget | limit | source | notes |
|---|---|---|---|
| packet rules | 4 per switch slave port; a rule is a 5-bit id + 5-bit mask | aie-rt `xaie2pgbl_params.h` SLOT0..3; no packet-type field | binds first in every measured build |
| msels | 4 per arbiter; a master port listens to exactly one arbiter | slot MSEL 2 bits; master CONFIGURATION 7 bits (`xaie_ss.c`) | at most 4 destination sets per overlap component of a switchbox |
| channels | 6 North, 4 East/West, 4 South per link | target model | the toolchain's connectivity table locks memtile North/South to the same channel number (`AIETargetModel.cpp` memtile branch; not verified against hardware), so a class can change channel only at a shim or compute switch |
| id space | 5 bits per trunk | toolchain convention except the shim id | native ids repeat per column; spare ids are device-global today |
| deadlock | grants held to end of packet; a control BD is one TLAST-delimited worm of hundreds of words | patent text; upstream #3702 comment | concurrent worms that share arbiters at two or more points can cycle |

A rule matches only the packet id. At a slave port, rules = sum over next-hop destination sets (classes) of the cubes
each class needs. Ids set the cubes per class; routing sets the classes. So ids can bring a port down to its class
count and never below it.

## 2. What the measurements established

The figures behind these statements are recorded in the rung 19 README, section "Cross-column decision evidence",
with how each was produced.

- **Allocator defect.** The amsel loop (`AIECreatePathFindFlows.cpp`, the `if (hasOverlap) { ... break; }` search)
  takes the first overlapping amsel as a partial match and never tries an exact match later in the map. Upstream has
  the same loop. In the partial-match branch an exhausted arbiter returns -1 unchecked, and that is the segfault seen
  on a four-group input. A port already bound to another arbiter is skipped silently (`assignPortsToAmsel`), which
  drops a fork branch.
- **Rules bind before msels.** The two-group test (`kk0`) loses its msel error under exact-match-first and still fails
  `packet rules exceed the 4-slot limit (4 + 1)` at the source shim's DMA input. A four-group test forces a 5-set
  overlap component on the route the router chose.
- **Pinning mode matters.** The whole-array matmul at 4 columns fails `span` under the default adapt pinning (4 + 1 at
  the source shim) and routes at 4 rules under blind pinning. Blind pinning has never run on device.
- **Ids buy one rule per hot port.** Rung 17 `span` goes 4 -> 3 on every device with relabelled ids (routing only).
- **Spare ids are device-global.** `pickSpareCtrlPktId` avoids every `packet_flow` id in the device. With one
  sub-group per column that exhausts the usable ids at about 2 groups on 8 columns.
- **Splitting a class works only at the source shim.** It was measured on the real router. A fork at the memtile is
  illegal in the toolchain's connectivity table (locked channels; hardware unverified). At the shim, the 4-column
  `array` overflow goes 5 -> 4 on all devices, with no headroom; the joint count on the shared shim port was checked
  by hand and by a synthetic builder input, since the emulation emits two rule blocks there. Rung 17 fails,
  because counted jointly at the shim port the trunk's cube also covers the split id, giving 5.
- **Packet-group assignment defect.** In `Pathfinder::addFlow`, a flow that overlaps an existing flow only at a
  destination takes the maximum group id over all flows, not the overlapped flow's group. Two pinned trees that
  share a cell are then counted as over capacity.
  - Phase A measurement: the failure is two defects. The group partition in `addFlow`, including the same-source
    early return, which takes no account of destinations; and a tree's own fan-out counted as circuit use in
    `accountEdge`. Both are fixed; see the rung 19 README, "Cross-column Phase A", "Router correctness: packet
    groups".
- **Order holds along one path only.** The lowering drains a prefix only when a group's residuals come from more than
  one shim. Anything that sends one member's prefix and residual down two paths needs a drain.
- **Prefix issue column.** The lowering issues a tile's packets from `ctrl_pkt_src_col` or the tile's own column. A
  span prefix leaves from the representative's shim, which is the group's source only because span's source is the
  lowest core column.
- **Payload structure: one prefix, then one residual, by construction.**
  - Per tile, configuration is emitted as: program load (core disable, DMA reset, program memory), then locks, buffers
    and BDs, then the stream switch last (`AIERT.cpp`, `configureSwitches` at the end of init), then one core-enable
    write.
  - The sort reorders across tiles but keeps each tile's own order (a stable sort by (col, row)).
  - So in a group whose cores share program and setup, every member is identical up to its first stream-switch write,
    and its residual is entirely stream-switch writes. That was measured on every real design decoded (rungs 15, 17
    and 19).
  - Heterogeneous cores (different programs or setup) break the prefix into several common/divergent rounds.
  - Some common writes sit at different positions across members, 1-9 per group, because lower rows carry extra
    pass-through connects.
  - Teardown is never deduped: the dedup buckets it with configuration (`AIECtrlPacketDedupMulticast.cpp`, the
    cfg/ena split), so it always falls after the residual.

## 3. Design, in dependency order

**Step 0: instruments and router correctness** (before any behaviour change).
- 0d: offline tools under rung 19 `tools/`.
  - A delivery oracle compares every tile's received write sequence with the same build's control stream before
    multicast dedup, regenerated from the dumped `npu_materialized.mlir` by aiecc's expand, legalize and sort passes
    without the dedup. It walks each BD's first header from its issuing shim channel through the routed rules, amsels
    and mastersets. The reference is independent of the dedup, the DMA lowering and the routing. It does not check
    materialize, expand, legalize or sort, which it shares with the shipped stream. A per-tile (`off`) build is not a
    valid reference, because the overlay routes change the configurations' switch writes.
  - It also flags a tile reached twice by one walk (a duplicate delivery).
  - An order check flags a tile reached over two paths within one phase.
  - A multi-match check flags an id that matches more than one rule on a route it walks, naming the port and the
    device. Ports no control route reaches are not checked.
  - A wormhole deadlock check builds the bipartite graph of concurrent worms and the (switchbox, arbiter) resources
    they hold. A tree worm holds every arbiter on every branch. Packet data flows and completion/TCT legs are always
    concurrent unless data quiescence is proven. Any cycle is unsafe. The check is a sound, CONSERVATIVE
    over-approximation of the wait-for graph: it ignores acquisition order, so two same-direction worms sharing two
    arbiters are reported too. A precise ordered wait-for check is deferred until the conservative one blocks a
    schedule the design needs.
  - Every check is shown able to go red on planted defects, including the historical BD-merge defect.
- 0a + 0b (shared router): exact-match-first; the silent skip and the unchecked -1 amsel become errors.
- 0c (shared router): the semantics chosen here are that a flow joins, and merges, every group whose flows share one
  of its destinations. It changes behaviour, so it ships with a test that is red on the old code and a before/after
  report, and any changed artifact goes to the user before it lands.

**Step 1: per-group source shim** (fork: overlay, dedup, lowering). The group's source column is a parameter
(`--ctrlpkt-span-src-col`, default the lowest core column). The prefix is issued from the source shim on both
schedules. The drain applies whenever the prefix source differs from any member's residual shim. Prefixes from
different source shims are delivered one source at a time, always. This is stricter than serializing only sources
whose trees share an arbiter, and it costs up to about C prefix phases per reconfiguration; relaxing it needs the
deadlock check inside the compiler. A source hosting two or more groups still overflows until step 2.

**Step 2: splitting a source's classes** (gated on F2a' and F2b). 2a keys routing trees by (source, class) so the rule
builder counts a split source port jointly. 2b is a legalizer that runs only on overflow, puts a class on a parallel
channel chosen at the shim switch, and drains the class it splits off. It must also cover bus merges and the memtile
South port shared with data. It is evaluated after 3a and 0c. Negotiated rip-up in the shared router (an estimated
500-800 lines, with no convergence guarantee) is the heavier fallback.

**Step 3: spares.** 3a is a cover-aware, cube-aligned spare picker. 3b reuses spares per column, with the alias check
in the compiler (extend the false-packet-id-match guard) and shim ids exempt.
- 3a is implemented (Phase B1, 2026-09-23): the spare is the free id >= 7 whose exclusion costs the controlled
  columns' id clusters the fewest cubes, scored with the router's own cover; ties go to the highest id. It moves the
  spare in every multicast build, and every changed arm passed on device (F3 below). The score groups ids by each
  tile's column; cross-sourced ids that ride another column's trunk (`array`) are not grouped with that trunk. It
  models the source-shim port, where the spare is its own class; at a memtile or core trunk port the spare rides
  inside the trunk class against the tile's own id, which the score does not model (rung 19 README, "Cross-column
  Phase B1").

**Step 4: group search.** Greedy decomposition with the router as the legality oracle, at most 3G + 1 compiles, in a
canonical order. The fallback ladder per group is span -> decomposed -> column -> per-tile, so the result is never
worse than `column` in bytes (it is not Pareto in phases: span adds drained phases). Configurations with identical groups share one id and route.

**Unclaimed payload savings** (Phase B or later):
- **Teardown dedup.** Teardown mirrors the residual and is never multicast.
- **Multi-round dedup** for heterogeneous groups. It saves about 21% on a variant with a different constant per row,
  and 0.7-4% on homogeneous designs, where the extra rounds likely cost more than they save. Each round costs a
  multicast/unicast switch, and under `span` its own drained phase.
- **Order-insensitive dedup.** It is safe only when the reordered writes touch distinct registers. It is unsafe where
  a register is rewritten with different data, such as lock values or the core reset pulse.

**Steps 5-8.** 5: native id re-coding, only where hot ports remain at 4. 6: second shim DMA channel (2x at the source
port; needs the pinned-replay double-count fix and the deadlock check). 7: first-match rule priority as an optional device test (patent-only evidence). 8: two-level headers (parked).

**Branch.** If step 2's gate is red on the target designs, step 6 moves up to directly after step 3.

## 4. Ceiling (modelled)

With step 2 in place: about 3-5 heterogeneous groups per shim-row fork switchbox, summed over co-resident
configurations. The limits are the msel budget per overlap component and spare-cube fragmentation, both toolchain
limits rather than hardware ones. Without step 2: one heterogeneous group per source-shim DMA channel, two with step
6, with hot ports at exactly 4.

## 5. Constraints every step honours

- **Order:** a member's prefix lands before its residual, and BD boundary == packet-id boundary.
- **Coverage:** whole-array control coverage, and every configuration's routes co-resident in one pinned overlay.
- **Coexistence with data:** the congested regime (rung 17 and its wider variants) is the design point.
- **No regressions:** existing modes stay byte-identical unless a step states otherwise and reports every diff with
  its cause. Failures are loud, and no fork branch is dropped silently.
- **Device safety:** runs use the serial per-batch path first. A concurrent schedule runs only where the deadlock
  check is green with data included. Never build a deliberate cycle on device. Run `xrt-smi validate` to a file
  before and after. Never pipe `xrt-smi` or a `test.exe` into an early-exiting consumer.
- **Done means a device PASS:** a step, or any increment that changes an emitted artifact, is done only when every
  arm it changes has passed on device. Offline gates (the oracle, the deadlock check, legality) decide whether an arm
  is fit to run on device; they do not close it. An arm whose host cannot drive it is not done until the host
  can (rung 17's host drives `COLS=2|4|8` since 2026-09-23).

## 6. Falsifiers (each must be shown able to go red)

| id | step | falsifier |
|---|---|---|
| F0d | 0d | oracle red on planted artifacts: a BD fusing a multicast prefix with a residual (the historical merge defect), a prefix issued from a non-source shim, and a prefix and residual in one epoch over two routes; deadlock check red on opposite-order, cross-branch and control-vs-data sharing, green on worms sharing at most one resource |
| F0 | 0a+0b | lit corpus and rung 15-19 artifacts byte-identical (every diff reported with its cause); `kk0` loses "has used up all its msels" and still fails "packet rules exceed the 4-slot limit (4 + 1)"; `kk4` fails loudly without a crash |
| F0c | 0c | gated: a minimal repro of the measured pinned-tree failure, red on the old code, whose failing trees share a destination (else 0c does not address it and is deferred); then before/after rule counts and deadlock verdicts on rung 17, rung 19 and whole_array C=2/4/8 |
| F1 | 1 | a group whose source is not its lowest column: oracle red on the pre-step-1 code, green after; two groups from two source shims are delivered one source at a time. Two such groups on whole_array C=8 needs a multi-group interface and moves to Phase B. |
| F2a' | 2a | the joint shim-port count reproduces rung 17's 5 (overlay) / 6 (sequence_config) and the 4-column `array` shim port's 3, with its hot port at 4 |
| F2b | 2b | the order check red on an undrained split, green drained; whole_array C=4 `span` under adapt routes; rung 17 split fits after 3a; builds that fit are byte-identical. After 3a (Phase B1): whole_array C=4 `span` under adapt routes and passes on device without a split; its source-shim port remains at 4 rules, one cube per class (trunk, shim id, multicast, data leg), so the split is still what gives it headroom |
| F3 | 3 | a planted spare alias rejected by the compiler; byte-identity where global spares fit. Amended (user decision, 2026-09-23, re-pick everywhere): 3a's spare may change in every multicast build; each change is reported with its cause and passes on device. Measured: 50 of 54 regression arms changed, only as a consequence of the spare, and all pass on device; the planted-alias half is evidenced by the re-planted `control_multicast_spare_avoids_data_id.mlir` (red on the old picker, green on 3a) |
| F4s | 4 | whole_array C=8 with 2-6 arbitrary groups (groups <= source channels if step 2's gate is red): rules <= 4, overlap components <= 4 sets, oracle and deadlock check green, at least one shape beats `column` bytes |
| F5, F6 | 5, 6 | hot-port count before/after native re-coding; rung 17 prefix-on-second-channel routed through the real pipeline with the replay fix |
| FD | device | serial per-batch path first, concurrent only where the deadlock check is green with data; never a deliberate cycle |

## 7. Open design item: selecting each multicast net

Steps 0-8 settle the multicast mechanism: grouping, dedup, lowering, source shim and routing legality. They do not
settle which net each group rides. Today that is whatever the router produces under the pinning mode:
- adapt routes around configuration data;
- blind ignores the data.

Across the measured builds, that choice has gone along the members' row, along the shim row and over the top of the
array. A general `span` or `array` needs a strategy that selects, per group:

- **the source shim or shims:** one per column (parallel shims), a few (partial cross-column) or one (a full bus);
- **the net's shape:** a structural net (for example the shim-row bus) or a design-aware one routed around data;
- **how it meets the column trunks:** merged into them, which costs channels but adds about one rule with aligned
  ids, or on its own verticals, which costs about 2 of the roughly 3 free North channels per column at 8 columns.

The objective trades DRAM bytes (a prefix stored once per source), shim parallelism, drained phases and channel use.
All of it is subject to the switch budgets of §1 and to the deadlock check. The candidates are nets the
overlay-pinning seam can pin. The Phase A instruments are the judge: legality from the router, delivery and order
from the oracle, and safety from the deadlock check.

**Where the built modes sit (recorded 2026-09-23, user).** `column` forms one multicast group per column, each fed
by that column's own shim. `span` and `array` each form ONE group for the whole design: one net from one source shim
(the lowest core column, or `--ctrlpkt-span-src-col` for `span`; `AIEGenerateColumnControlOverlay.cpp`). So `span` and
`array` are the single-net extreme of the space, which is what verifying the mechanism needs. They are not a proposed
operating point. Finding good multicast sets (which tiles form each group, how many nets, which source shims) is a
later task. It needs the multi-group interface first.

This is a design-space exploration with research value of its own. It follows Phase A and has no plan yet. Whether
step 4's group search and net selection are one search or two nested ones is part of the item.

## 8. Decisions (the user's)

- **Decided (2026-09-23): the point-to-point control routes stay co-resident in the overlay** loaded by `main:init`.
  Control packets arrive over those routes, and a route cannot be reconfigured by the packets it is carrying, so no
  configuration's control packets may rewrite them. Only the multicast routes could be rewritten per configuration,
  over the resident point-to-point routes. That option is open, and three conditions would bind it, none of them
  tested:
  - a multicast net's rules are written, and settled, before any prefix rides it, never over the net itself;
  - where the multicast shares a slave port or arbiter with the live point-to-point trunk, its rule, msel and
    masterset writes land on a switch that is forwarding control traffic, which needs its own device test;
  - the rewrite adds switch writes to every reconfiguration, against the payload the multicast saves.
- Blind pinning: device-verified (2026-09-23) at two columns (rung 17 `COLS=2 PIN=blind`, every mode, both
  schedules) and on the 4-column `span` that routed only under blind pinning before 3a (rung 17 `COLS=4 CTRL_MCAST=span
  PIN=blind`, both schedules). Other wide blind builds have not run.
