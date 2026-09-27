# Task 7 facts sheet (controller-verified; the record argues from this)

All offline. Nothing ran on device in Phase A. Commits (mlir-aie, branch ctrl-pkt-reconf-bcast-0):
- 27ec701e6 rung 17 COLS=4|8 offline vehicles + CTRL_MCAST/PIN knobs (Task 1)
- b70b99ef1, 9c4b48226 delivery/order oracle (Task 2)
- 11df66988, 1f3297c78 wormhole deadlock check (Task 3)
- 9eb7dcb18 amsel allocator: exact match first; fail loud on unreachable master port / exhausted arbiter (Task 4)
- 887f7a9fa span source shim parameter (Task 6)
- c55973a7c, b0a8fad93 packet group join + own fan-out accounting (Task 5, landed after the user's decision)

## Task 1 (rung 17 vehicle)
Build matrix: every arm rc 0 except c4 span: `exceed the 4-slot limit (4 + 1)`; c4 span PIN=blind rc 0 — reproduces the decision-session measurements. KOBJ_EMITTED matmul_i16_i32_5013e89c.o differs from the Makefile's KOBJ (pre-existing; noted in rung 17 README).

## Task 2 tools (rung 19 tools/)
- sbx_model.py: routed switchbox model of a device in input_physical.mlir; all-paths walk (walk / walk_all).
- deliver.py: per-tile received write sequence vs the same build's pre-dedup stream (aie-opt on npu_materialized.mlir with aiecc's expand + legalize + sort, minus dedup — verified equal to getExpandLoadPdiPipeline minus dedup). Flags: MIXED-ID (BD == pkt-id), UNMATCHED, MULTIMATCH (walked ports only), NONCONTROL, EXIT, NO-MUX, LOOP, DUPLICATE (per port and per tile, incl. branches rejoining before a tile), ORDER (tile reached from two shims or two routes in one epoch), NO-ENTRIES, ENTRY-MISMATCH, sequence differences.
- Planted defects, each red for its own string: BD fusing a multicast prefix with the representative's own residual (historical merge defect: MIXED-ID + sequences differ), prefix pushed on a non-source shim (UNMATCHED), catch-all rule (MULTIMATCH), dropped id-28 rule (UNMATCHED), TileControl masterset retargeted (NONCONTROL), dropped prefix await (ORDER), branch rejoin (DUPLICATE), back edge (LOOP), shim South master (EXIT), removed shim_mux connect (NO-MUX), dropped serial npu.syncs (ORDER; no single sync of 42 creates a hazard, 4 needed), empty/mismatched payload set.
- Real builds green: rung 19 span, span_ser (serial), col4, off4; rung 17 span, column (unnamed runtime sequence; control on data-named alloc B_L3L2_*).
- Known limits: npu.sync ends a serial epoch regardless of which column/channel it waits on (could hide a serial ORDER hazard; serial is the device-first path); ORDER keys sources by alloc name (errs red); MULTIMATCH covers walked ports only; the opcode is not compared.

## Task 3 tool (wormhole.py)
- Conservative bipartite worm-resource cycle check per epoch: control worms (union per shim alloc, all branches), data worms (every non-control rule of `{entry}_config`, always in flight), completion-token legs (TileControl-sourced control flows). Control worms and TCT legs are walked on BOTH ctrl_pkt_overlay and the config device, resources unioned.
- Verdicts: 13 prjs SAFE / 0 UNSAFE (rung 19 span, span_ser, col4, off4; rung 17 c2/c4/c8 x off/column/span except c4 span which has no prj, c4 spanblind). The only shared resource seen: rung 17 c2 arms, ctl:B_L3L2_1_shim_alloc and data1 both hold arbiter 4 at (1,0) — one resource cannot close a cycle.
- Shown red on real fixtures: dropped prefix await in rung 19 span -> CYCLE closed by ctl:ctrlpkt_col1_mm2s_chan0 (arbiter 5 at (1,2) and (1,3)); overlay-only amsel re-encode in rung 17 column -> CYCLE (would be SAFE on a config-only walk).
- Caveats (soundness): SAFE is weak evidence — current schedules never share two resources; TCT legs present are only shim host-return legs (one resource each, cannot close a cycle); no core-tile TCT legs in any build; tile control-port -> response/TCT wait-for coupling not modelled; data worms take only data-flagged rules; slave-FIFO buffering argued, not proven.

## Task 4 (allocator, spec 0a + 0b)
- Three lit tests: amsel_exact_match_first (kk0: msel error gone, still `(4 + 1)`), amsel_exhausted_arbiter (kk4: clean error; base printed it then segfaulted, so `CHECK-NOT: Stack dump` was added — the plan's version was green on the old binary), amsel_port_other_arbiter (base emitted id 3's amsel only on North:3, East branch dropped; now `packet flow cannot reach master port East:3`).
- router_diff: only the three new files differ; lit: no new failures; 21 artifact arms byte-identical except PDI header bytes 152-155/204-207 and ELF .note.xrt.UID, which differ between two builds from the same binary (build noise, measured).

## Task 5 (packet groups, spec 0c) — the defect is TWO router bookkeeping bugs, not one
- First pass deferred it; an independent check refuted the deferral: the reduced "no shared destination" repro had its declared packet_dest lines trimmed but kept the 8-destination pinned tree. Lesson: a reduction must keep declared destinations consistent with the pinned route.
- (a) GROUP PARTITION (Pathfinder::addFlow): a flow added to an existing source's tree took the same-source early return without comparing destinations; a new flow took the max group id. Pinned control trees ending at the same TileControl ports landed in different groups; accountEdge then forbade sharing. Fix: a packet flow joins and merges the groups of every flow sharing one of its destinations, on both paths. Full scope (data too) — the user rejected scoping it to control as diff-avoidance.
- (b) OWN FAN-OUT COUNTING (accountEdge): the row/column packet-id stamp from upstream #3472 made a tree's own second fan-out branch count as circuit use; a group-mate on the cell then reached 2 > capacity 1. Fix: the id stamp records the flow's per-iteration stamp; a cell is free when same group and the id is absent or this flow's own stamp. Two different flows with the same id still count as circuit use, so #3472's same_id_shared_link still passes.
- Evidence: each fix confirmed by patch experiments (variants B, AB, C, CB); audit inputs: e01 (a), ss4 (b), v1 (a+b) now route legally; ss3/vn/vs fail on an input alias (their South:3 source is the shim DMA:0 slave -> duplicate rules block), v2/v2c on an illegal hand-pinned memtile cell (0,1) South2->North1 (toolchain same-channel lock; keeping the channel routes). Minimal repros sharing a cell but no destination still fail — cross-group sharing is refused by design (groups are the router's sharing model; relaxing that is a redesign).
- Tests: pathfinder_packet_group_shared_cell (a), pathfinder_packet_own_fanout (b), each red on a binary lacking its own fix.
- Lit changes: upstream test_congestion_flow_pktflow_cascade_all_in_one — new routing verified legal and fully connected, one CHECK line changed (tile_3_1 circuit North:3 -> North:0 into DMA:2), rules 51 -> 57; amsel_exact_match_first gets one extra flow (packet_flow(2) (0,0) DMA:0 -> (1,1) TileControl:0) so the input still overflows 4 rules.
- Artifacts: 11 of 23 arms identical; 12 changed, all deliver PASS, wormhole SAFE, 0 legality violations. Changes: design-device channel re-picks in every rung 17 arm (sequence_config) and rung 16 (baseline_1) — circuits and one data packet flow move channel; counts unchanged in off/column. Overlay: c8_span consolidates onto fewer channels, ports at the 4-rule max 2 -> 5; c4_spanblind, span arms relabel. c4 span still fails `(4 + 1)`: the rule budget, which Phase B's class split addresses.
- Device consequence: rung 17 column/off and rung 16 were device-verified before these router fixes; their builds changed, so they must be re-run on device (serial path first) before being called device-verified again.
- Open: replayPinnedRoute accounts a pinned tree under its representative packetId; with the join, a group-mate carrying the id of a non-representative pinned leg could share a link unflagged (not demonstrated; fix: account replayed edges per leg id).
- Upstream (gh-upstream/main 661e5b6b1, source reading only): (a), (b) and all three Task 4 allocator defects are still present upstream; upstream has no pinned routes.

## Task 6 (span source shim, spec step 1, F1)
- `--ctrlpkt-span-src-col=<col>` / overlay `span-src-col` / rung 19 `SPAN_SRC_COL` (default -1 = lowest core column). Prefix issued from the source shim on both schedules; drained whenever the source differs from any member's residual shim; prefixes from different source shims delivered one source at a time (await between sources).
- Four lit tests red -> green (incl. PARALLEL chain-name line). Clean errors (out of range, negative, without multicast=span) at pass and aiecc level. All 21 arms byte-identical (mask above).
- F1 offline: rung 19 COLS=2 FANOUT=2 span SPAN_SRC_COL=1, both schedules: build rc 0, deliver PASS, wormhole SAFE. Positive control: pre-change lowering + dedup -> deliver RED, 12 problems (UNMATCHED id 28 at (0,1) South:2; members 32 of 101 writes) — the prefix left from column 0.
- Limits: range check runs only when the design has cores; a source column holding no core is untested; single core + foreign source column leaves an unused duplicate-id flow.

## Open for Phase B / later (in addition to the plan's list)
- F1 with two groups on whole_array C=8 (multi-group interface).
- Spec §7 net selection; §8 decisions (co-residency; blind pinning never device-run).
- Pinned-replay per-leg accounting (above). npu.sync channel-blindness in deliver.py (fix before trusting a serial PASS on new builds).
- PDI header bytes 152-155/204-207 nondeterministic between same-binary builds (root cause not traced).
- Device re-verification of the router-changed designs (rung 16, rung 17).
