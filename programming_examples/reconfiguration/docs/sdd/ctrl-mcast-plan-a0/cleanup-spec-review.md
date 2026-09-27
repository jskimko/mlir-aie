# Review: ctrl-delivery-cleanup-spec.md (commit 75a50edf4)

Independent review, 2026-09-25. Read-only: no builds, no device runs, no subagents. Source paths are relative to
`mlir-aie/`. Artifact counts come from `tmp/llama_run/build_elf/ctrlpkt_parallel/fused_op_fused.mlir.d/`
(`input_physical.mlir`, `ctrlpkt_npu_lowered.mlir`, `ctrlpkt_expanded_seq_main_*.mlir`), parsed with inline
python. Nothing was written to disk except this file.

Verdict: **not ready for plans.** G3 as written breaks control delivery on device and could wedge the NPU (C1).
G3's premise that the skip copies an existing, working tag check is false (C2). S1's proof obligation cannot go
green (C3). G1 has an unguarded hazard under span and array multicast (C4). G2's scope and its safety gate are
both misdirected (I1, I2). S2's order-aware criterion as worded is unsound (I3). S3 is presented as a design,
but it is an unproven feasibility question (I4).

---

## Critical

### C1. G3 as specified clears the overlay's control mux bit, so the next configuration's control delivery hangs
**Evidence.**
- Control packets cannot do a masked write. `emitControlPacketOps` folds every MASKWRITE into a full-word write
  against a running `regState` (`lib/Conversion/AIEToConfiguration/AIEToConfiguration.cpp:561-576, 617-627`).
- `regState` is seeded only from `NpuControlPacketOp`s earlier in the same runtime-sequence block (:714-740). It
  is never seeded from the resident overlay (the `main:init` LOAD_PDI).
- `XAie_EnableShimDmaToAieStrmPort` is a `XAie_MaskWrite32` on Mux_Config (`third_party/aie-rt/driver/src/pl/xaie_plif.c:652-697, 776`).
  - Mux_Config is 0x1F000, with SOUTH3 at bit 10 and SOUTH7 at bit 14 (`global/xaie2pgbl_params.h:19156-19167`).
- In the built llama config devices, the shim mux block holds the overlay's connect first and the data connect
  second:
  ```
  %shim_mux_0_0 = aie.shim_mux(...) {
    aie.connect<DMA : 0, North : 3>   // overlay control trunk, untagged
    aie.connect<DMA : 1, North : 7>   // data
  ```
  (`input_physical.mlir`, shim_mux_0_0 .. 2_0).
  - Today the fold emits 0x400 and then 0x4400. This is the coverage audit's "1609 cases 0x400 -> 0x4400"
    (overhead-coverage-report.md:41).
  - If the overlay connect is skipped, the data connect folds against 0 and emits a **full write of 0x4000**. That
    write clears SOUTH3 = DMA0 -> North3, which is the control trunk.
- What happens next: the next configuration's control chain on that shim's MM2S channel 0 has no path into the
  array. The DMA stalls, its completion token never returns, and the `npu.sync` waits forever (ERT timeout). No
  reset exists, so the likely outcome is a TDR or wedge (MEMORY: never-truncate-device-commands, 2026-09-22 TDR).
- Answer to review question 3:
  - The teardown does **not** clear the mux. `disableDataSwitches` walks only switchboxes, and says "Circuit-switch
    connects, shim muxes, and cascade are left untouched" (`lib/Targets/AIERT.cpp:919-923`).
  - `resetDataDmaChannels` skips shims (:1027-1031).
  - So the re-enable is not load-bearing because of the teardown. It **is** load-bearing because of the
    read-modify-write fold: it is what keeps bit 10 set in every later full-word Mux_Config write of the same
    configuration.
  - The same applies to rung 15-18 builds, where each configuration is preceded by a real overlay LOAD_PDI
    (`lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp:152-194`). The fold never sees that LOAD_PDI either.

**Fix to the spec.**
- G3's change becomes: "skip the overlay's mux connect **and** seed the control-packet fold's `regState` with
  the resident overlay's register image (at least Mux_Config and Demux_Config of every shim), so that a surviving
  data mux write still carries the overlay bits."
- Proof obligations to add:
  1. Every remaining Mux_Config/Demux_Config write is byte-identical in value to today's. The 1609 writes stay
     0x4400, and only the 2576 overlay-only packets disappear (2576 x 3 words).
  2. An offline register-state simulation, from `main:init` through the whole runlist and run twice for steady
     state, shows Mux_Config bit 10 set on every shim at every control push. The coverage audit's `state.py`
     already simulates this.
- Falsifiers to add:
  - **FG3b**: a naive skip (no seeding) is RED on (2) and on the value-identity check. Plant it and show it red.
  - FG3 alone checks absence. That check is green on the dangerous implementation.
- Device gate: (2) must be green before any device run. The first device run is a single entry whose config uses
  shim MM2S1 for data (a 0x4400 case) followed by a second entry on the same shim, before the full regression.

### C2. G3's premise is false: nothing tags `ConnectOp`s (including shim-mux connects) `is_ctrl_pkt_overlay`
**Evidence.**
- The only setters of the attribute in the tree are MasterSetOp (`lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp:1155`)
  and PacketRuleOp (:1271). A grep over lib/, tools/, python/ and include/ finds no other `setAttr("is_ctrl_pkt_overlay"`.
- The shim-mux connect for a DMA-sourced packet flow is created untagged at `AIECreatePathFindFlows.cpp:1318-1331`.
  The built IR confirms it: `grep -c 'aie.connect.*is_ctrl_pkt_overlay' input_physical.mlir` = 0.
- So the spec's "Today `AIERT.cpp` skips overlay-tagged switchbox connections ... (:781)" describes dead code. The
  check at :781, and the teardown check at :1008, never fire. "Apply the same `is_ctrl_pkt_overlay` skip to
  shim-mux connections" would be a no-op, and FG3 would stay red with no explanation.
- Related: a data flow on shim MM2S0 needs the same `DMA:0 -> North:3` connect as the control trunk. The llama data
  path uses MM2S0 on some shims (audit report §1a). So one ConnectOp can serve both, and "overlay-owned" is not a
  per-op property.

**Fix to the spec.**
- G3 needs a tagger. At the shim-mux conversion (`AIECreatePathFindFlows.cpp:1307-1331`), tag the connect when the
  PacketRulesOp it replaces carries overlay-tagged rules (tagged at :1271).
- Define the mixed case: the connect is shared with a data flow on the same channel. Skipping it is then correct
  only with the C1 seeding.
- Correct the "Today" sentence: connect skips exist in code but never fire.
- Add a lit test showing the tag appears on the overlay mux connect and not on a pure-data mux connect.

### C3. S1 does not remove an epoch; its proof obligation "one fewer epoch per affected configuration" cannot go green, and FS1 is ill-posed
**Evidence.**
- Today's span op1 has epoch 0 = 7 chains, with col 0 = prefix only and col 1 absent, and epoch 1 = col 0 residual
  + col 1 residual (audit report :51-52).
- `emitPhase` marks a rest chain dependent when its source column is in `treeCols` (`AIECtrlPacketToDma.cpp:715-733`).
  The prefix tree covers col 1 cores, so col 1 stays dependent after S1 ("Other columns keep the current rule
  until S2").
- So after S1 the post-prefix epoch still exists, holding col 1 alone. What S1 saves per 8-core configuration is:
  - one chain;
  - one push (with its maskwrite and token);
  - one sync;
  - and it moves col 0's 6 BDs off the post-drain critical path.
- Inventory row 1 ("span's source-column drain, 193 drains / token, in: S1") is therefore wrong. The 193 drains
  go away only when S1 and S2 both land.

**Fix to the spec.**
- Row 1 becomes "span's split of the source column into its own post-prefix chain: 193 chains/pushes/syncs per token".
- Row 2 carries the 193 epochs, and those are removed by S2.
- S1's proof obligation becomes: chains and syncs per affected configuration drop by 1, and epochs are unchanged.
- FS1 becomes: "S1's lowering still emits col 0's residual as a separate chain after the drain (chain count
  unchanged)".
- Also state that S1 applies only to shim-parallel lowering. Serial span has no chains; say what S1 means there,
  or that it does not apply.

### C4. G1 under span/array multicast: the enable is a cross-column multicast, so appending it to "its column's chain" can enable col 1 cores before col 1's configuration arrives
**Evidence.**
- Under span the enable epoch is "1 / 1 (one multicast from col0)" (audit report :53). The dedup runs on the
  enable phase too (`AIECtrlPacketDedupMulticast.cpp:256-257`).
- G1's change is "each column's enable is appended to that column's own config chain". A span enable sourced at
  col 0 lands on col 0's chain.
- Col 1's config (its PM, BDs and locks) rides col 1's shim, and nothing orders the two shims. So a col 1 core can
  be enabled with a partially written program memory.
- The precondition ("first blocking action acquires a lock that only host data releases") does not protect this.
  A core running half-loaded PM does not execute its lock acquire reliably.
- This is the same cross-shim ordering defect the parent spec's oracle plants (F0d: "a prefix and residual in one
  epoch over two routes").

**Fix to the spec.**
- G1 applies only to enables whose delivery stays inside one shim's stream: per-column p2p, or a column-mode
  multicast. Any enable packet whose destination set spans shims keeps the enable epoch. This is decided by the
  compiler, with a remark.
- Planted falsifier **FG1b**: under span with G1 on, the order oracle is RED if a cross-column enable is merged.
- Also state G1's behaviour under serial delivery, where there are no chains.

---

## Important

### I1. G2's scope is unstated and the obvious reading over-promises by about 2x; cross-entry elision needs a different safety argument
**Evidence.**
- Spec: "7637 maskwrites per llama token ... only 16 distinct (register, value) pairs". Change: "within one
  runtime sequence".
- I parsed `ctrlpkt_npu_lowered.mlir` (341 sequences, 7741 maskwrites; the file's count differs slightly from the
  TXN count). Only **3372 (44%)** repeat the last value on the same register within their own sequence.
  - Per 8-core configuration it is 26 maskwrites, 10 of them elidable (145 entries).
  - Per 1-2-core configuration it is 11 maskwrites, 2 elidable (113 entries).
  - The 16 distinct pairs over the whole token would give about 7600 elided, but only with cross-entry elision.
- Cross-entry elision has to argue that the register survives across runlist commands and firmware dispatch. It
  must also cover `aiex.npu.preempt` context switches (`include/aie/Dialect/AIEX/IR/AIEX.td:204, 1066`) and
  LOAD_PDI (partition reconfiguration).
- G3 removes 967 chains per token, each with its own maskwrite. That changes G2's baseline.

**Fix to the spec.**
- State the scope: within-sequence.
- State the predicted count after G3 (recompute from artifacts). The pre-G3 figure is about 3.4k per token.
- List cross-entry elision as a separate investigation, needing a firmware/runtime contract on register
  persistence across commands and preemption.
- Define invalidation. The last-written map is cleared at:
  - any `npu.load_pdi`;
  - any `npu.preempt`;
  - any `write32`, `blockwrite` or `maskwrite32` with a non-constant or buffer-relative address;
  - region or loop boundaries in the sequence (restrict elision to straight-line blocks);
  - any control-packet payload write whose tile-local address is a DMA channel ctrl register of that shim
    (see I2).

### I2. G2's gate checks the wrong property: the field is plainly state, and the real hazard is other writers of that register
**Evidence.**
- Controller_ID is a plain configuration field (bits 12:8) of the shim DMA channel ctrl register. It sits next to
  PAUSE_STREAM, PAUSE_MEM, ENABLE_OUT_OF_ORDER and FOT_MODE (`third_party/aie-rt/driver/src/global/xaie2pgbl_params.h:18672-18763`).
  Writing it triggers nothing, so the "state vs action" question is already answered by the register reference.
- The hazard is a different writer that zeroes the field between two pushes:
  - `AIERT::pushToBdQueueAndEnable` writes the channel ctrl register for any `ShimDMAOp` in a config device, through
    `XAie_DmaWriteChannel` and `XAie_DmaChannelEnable` (`lib/Targets/AIERT.cpp:624-647, 1118`).
  - Under ctrl-pkt delivery that write becomes a control-packet full-word write. Its fold (C1 mechanism) does not
    know the host-side controller-id maskwrite, so it writes Controller_ID = 0.
  - Today the next push's maskwrite silently repairs the field. With G2 the repair is elided, the token goes to
    controller 0, and the sync hangs (the same failure the comment at `AIEDmaToNpu.cpp:171-182` describes as
    ERT_CMD_STATE_TIMEOUT).
- Llama is not exposed: no llama control packet addresses 0x1D200-0x1D21C (checked over all
  `ctrlpkt_expanded_seq_main_*.mlir`). Other designs with static shim DMAs would be.
- Minor: the location is `lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp:163-207`, not `lib/Conversion/...` "~:185-207".

**Fix to the spec.**
- Replace "first verify it is state, not an action" with the register-reference citation above.
- Make G2's gate an offline check: simulate each token-issuing push's channel ctrl register (host maskwrites,
  control-packet payload writes, LOAD_PDI resets) and confirm Controller_ID equals the expected id at every push.
  It must be red on a planted config carrying a `ShimDMAOp` on the control or data channel.
- Keep the device positive control, but after the offline gate.
- Recommended in addition: seed the fold with the controller-id field, or make the compiler refuse ctrl-pkt
  configurations that write shim DMA channel ctrl registers. That closes the latent bug G2 would otherwise expose.

### I3. S2's order-aware deadlock criterion as worded ("worms that acquire shared arbiters in the same order do not form a cycle") is pairwise and unsound
**Evidence.**
- The current check is sound because it is conservative: any bipartite worm-resource cycle is reported
  (`programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/wormhole.py:5-18, 29-47`).
- Pairwise order consistency does not imply freedom from deadlock with 3 or more worms. Example: A holds r1 and
  wants r2, B holds r2 and wants r3, C holds r3 and wants r1. Every pair either shares one resource or is
  consistently ordered.
- A multicast worm is a tree. It holds every branch at once and waits at a fork for the slowest branch, so its
  acquisition order is a partial order: root-to-leaf along each branch.
- This check replaces the soundness gate before a shim-parallel device run. An unsound relaxation here is a wedge
  risk.

**Fix to the spec.**
- Specify the criterion as: the union over all worms of the edges (held resource -> next resource on the same
  branch) is acyclic. Include data worms and TCT legs, which today's check already includes.
- FS2 should plant at least:
  1. an opposite-order pair (RED);
  2. a 3-worm rotating order in which each pair shares one resource (RED);
  3. two worms climbing the col-1 spine in the same direction (GREEN).
- The check must also agree with today's on every shipped arm.
- Require S2's merged-epoch arms to be cross-checked by the sbx model before device, and run first on the serial
  per-batch path (parent §5).

### I4. S3 is an unproven feasibility question, not an "in" design
**Evidence.**
- Control routes are pinned once across all configs (co-residence, parent §5). Under adapt, they are routed around
  the union of all configs' data demand (`lib/Dialect/AIE/Transforms/AIEPinControlOverlay.cpp:162-199`).
- Per-config data flows are then routed by the pathfinder with the pinned control replayed
  (`AIEPathFinder.cpp:1064-1106`).
- "Route the prefix after the existing flows are fixed at their off routes" reverses that order. The one span spare
  tree must fit on top of the off data routes of every configuration in the runlist (18 classes on llama) at the
  same time. It must also stay within the per-port 4-rule and per-arbiter msel budgets on ports it shares with
  data packet flows. Parent §6 F0 shows those budgets are already tight ("4 + 1", "used up all its msels").
- No mechanism exists today to pin data routes. It would need a two-pass compile that captures off's data
  solutions.
- The churn may not even be capacity-driven. "43 of 48 differ" with an equal connect count (180) suggests
  negotiation sensitivity to the initial demand, not displacement. That points to a cheaper fix: seed the data
  routing with off's solution, or stabilise tie-breaking.

**Fix to the spec.**
- Reclassify S3 as "investigate -> design". Step 1 decomposes the 43 differing switchboxes into route changes vs
  msel/arbiter renumbering, and names the switchboxes the spare actually needs. Step 2 is a feasibility table for
  fixing the data routes against the rules/msel budgets.
- "Falling back loudly" needs a defined fallback: today's joint routing, with a remark.

### I5. S4 hides spare-id, overlay-stamp and rule-budget constraints, and does not remove span's cross-shim drain
**Evidence.**
- Each tile carries one group stamp, (source column, spareId), and dedup runs once per group
  (`AIECtrlPacketDedupMulticast.cpp:181-229, 256-257`). A two-level prefix needs two stamps per tile.
- It also needs two co-resident spare trees in the one pinned overlay: span's spare plus a per-column spare. Column
  mode uses 23 and 22 (audit report :39-40). Their rules share the col-0/col-1 spine ports, against the 4-slot and
  msel limits.
- Order: the per-column prefix on col 1's shim must land after span's cross-column prefix from col 0's shim. That is
  a cross-shim order, so the drain stays unless S2 clears it.

**Fix to the spec.**
- Add to S4:
  - spare-id availability;
  - the overlay change (two stamps per tile);
  - a rules/msel check for the combined overlay on rung 17 C=2/4/8 and on llama;
  - an explicit statement that S4 keeps the prefix epoch.
- FS4 (span words <= column) is right, but it should also report BDs and epochs, since span can ship fewer words
  and still be slower.

### I6. G1's precondition is neither sufficient nor well defined
**Evidence and gaps.**
- "First blocking action" is undefined.
  - IRON cores often first do a Produce acquire on their output fifo (lock init = depth, so it succeeds at once),
    then zero the buffer or compute.
  - Llama's GEMV happens to Consume first (`GEMV_M2048_K2048_col8_..._npu2.mlir`, core body:
    `objectfifo.acquire @B_L3L1_0(Consume, 1)`).
  - The rule must read "the first acquire whose success requires a release". Any side-effecting op before it (a
    store to a buffer, a stream put, a cascade) must also be inside the analysis.
- "A lock only host-fed data releases" must be transitive. The releaser may be a memtile DMA fed by a shim MM2S, or
  another core. The proof has to walk the BD and lock graph down to shim MM2S legs issued after the delivery
  epochs.
  - The spec's "(a shim S2MM/MM2S leg ...)" is wrong: an S2MM leg is output and releases no input lock.
- Cross-column resources: a core can acquire a lock or touch a buffer in a neighbour tile's memory module in
  another column, or use a cascade or circuit stream through another column. Those can run before the peer
  column's configuration (including its lock zero-then-init, `AIERT.cpp:684-706`) lands. The precondition must
  require every lock, buffer, cascade and stream a core touches before that first gated acquire to lie in its own
  column's chain. Otherwise that configuration keeps the epoch.
- The spec is internally inconsistent: "no core runs before its column is fully configured" vs "before every
  column's configuration has landed". Pick the second as the goal and the first as the mechanism.
- FG1 plants only "a core that starts without waiting on host data". Also plant:
  1. Produce-acquire first, followed by a store;
  2. a neighbour-column lock;
  3. a lock released by another core that is itself ungated;
  4. the C4 cross-column enable.
- A device PASS cannot show a race is absent. Say that G1's safety rests on the checker, and that the device run
  only admits it.

### I7. The token correction is attached to the wrong items, and FT1's check does not exist yet
**Evidence.**
- S1 (chain merge), S2 (epoch merge) and G1 (enable folded into the config chain) never drop an await while keeping
  its push. Each removes a push together with its await. The orphan-token hazard applies to V2 (the teardown
  drain) and to any future await drop.
- `sbx_model.schedule` flags NO-TOKEN, STRAY-SYNC and UNCLOSED (`19-ctrl-multicast-bench/tools/sbx_model.py:317-419`).
  It does **not** flag a chain push that is never awaited (`inflight` just stays non-empty), and it is per entry.
- The orphan the spec describes crosses entries: it "satisfies the next entry's first sync". NO-TOKEN would also
  mark the proposed `issue_token=false` pushes as problems.
- That the hazard crosses command boundaries is itself an assumption: firmware TCT state across runlist commands is
  unverified (coverage report :119-124).

**Fix to the spec.**
- Move the correction under V2.
- Make FT1 a new cross-entry check in runlist order, planted red on a push-without-await.
- Teach NO-TOKEN to accept deliberate token-less pushes that are proven ordered.
- Label the cross-command hazard as a conservative assumption.

### I8. Hardware safety: the spec gates only deadlock; several items fail by "a sync never returns"
**Evidence.** Several items can leave an `npu.sync` or a DMA waiting forever, which means ERT timeout and a likely
TDR or wedge with no reset:
- G3 without seeding (C1);
- G2 with a clobbered controller id (I2);
- V1 with a misused MERGE_SYNC;
- V2 with an undrained teardown at command end;
- V3 with a dropped DDR_PATCH, so the DMA reads a stale IOVA (IOMMU fault);
- V4 with `main:init` removed while it is actually needed.

The constraints section lists only the deadlock check, `xrt-smi validate` and never piping a device command. None
of those prevents this class.

**Fix to the spec.**
- Add a constraint: every item gets a hang class. Items that can starve a sync need an offline sync-satisfiability
  proof before the device:
  - every sync has a token-issuing push on the same (col, dir, chan);
  - the channel's Controller_ID register is correct at the push;
  - the shim mux path of the control trunk is set.
- The first device run is a single minimal entry pair. Llama and the full regression come after.
- V1-V4 device controls need a written pre-device argument and a minimal design, never llama first.

### I9. H1: "32 entries read one" may undercount readers
**Evidence.** The coverage audit counts 32 CREATE_SCRATCHPAD and **48 UPDATE_REG** (coverage report :19, :21).
If UPDATE_REG reads the parameter BO, skipping those syncs gives stale parameters. That is a silent wrong answer,
not a hang.

**Fix to the spec.**
- Define "reads" as any TXN op referencing the scratchpad argument (CREATE_SCRATCHPAD, UPDATE_REG, DDR_PATCH on
  that arg).
- Derive the set from the ELF, not by name.
- Plant a falsifier: an entry that uses UPDATE_REG only and whose parameter changes per token must fail the output
  check when its sync is skipped.
- H1 lives in amd-iron: state its test (the "lit test red on today's lowering" rule cannot apply) and that it
  does not change the timed region.

### I10. G4: a zero-then-init lock write can act as a fence against stale agents
**Evidence.**
- `initLocks` resets and unresets the core, then zeroes all 16 locks, then writes the explicit inits
  (`AIERT.cpp:681-711`).
- Core DMA channels are not reset by the teardown (coverage report :25), and their per-config reset order relative
  to the lock writes is set elsewhere.
- If a previous configuration's DMA is still live between the zero and the init, the zero blocks it. With the zero
  elided, it can acquire a stale value and move data while the tile is being reconfigured. "State" is not decided
  by the register class alone.
- The mux 0x400 -> 0x4400 pattern overlaps G3's 1609 writes, so it must not be counted twice.

**Fix to the spec.**
- G4 may elide a superseded lock write only if every agent that can acquire that lock (the core, the tile's DMA
  channels, neighbours) is proven held in reset or idle between the two writes. Order the check after the DMA
  channel reset in the emitted stream.
- Take the mux pattern out of G4, since G3 with seeding covers it.

---

## Minor

- M1. Row 7 ("104 + 104 / config") counts data BDs as well: 80 control plus 24 data per 8-core configuration (audit
  :55, :63). Say so, or split the rows. V3 is about control BDs only.
- M2. Row 4 / V1: the 26 syncs per configuration are 18 control + 8 data (coverage report :115). V1 already says
  so, but the row should too.
- M3. The spec's S1 citation (`AIECtrlPacketToDma.cpp:704-733`) and G1 citation (:735-748) are correct. G3's
  :877-895 is correct. K1's `IRTransforms.h:1203` is correct. N1's 2576 = 322 x 8 and 4835 = 967 x 5 ops are
  consistent.
- M4. S1's argument ("residual writes land on switches the prefix worm has already left") is a claim, not
  evidence. Cite column mode's precedent instead: column chains sh, mt, prefix, residuals on one shim and passes on
  device.
  - Note one difference: S1 puts sh and mt **after** the prefix. Column puts them before (audit :82-84).
  - Either justify that order or keep column's order (sh, mt, prefix, residuals). The chain order is the group
    push order, not DDR offset (`AIECtrlPacketToDma.cpp:524-553, 565-596`).
- M5. S1 lengthens col 0's chain to 7 BDs (prefix + sh + mt + 4 cores). The comment at `AIECtrlPacketToDma.cpp:743-748`
  still says "<= 6". Column already reaches 7, so the budget is fine, but the plan should update the comment and
  rely on the `AIEAssignRuntimeSequenceBDIDs` fail-loud.
- M6. K1: add a `cl::opt` lit test showing that `auto` is byte-identical (FK1). State that `on` in serial mode
  changes the payload order, so deliver.py's reference pipeline (`deliver.py:33-37`, which always sorts) matches
  it by construction. That limits what the oracle can see: sort bugs are shared by reference and payload.
- M7. The decomposition puts H1 (another repo) and five investigations into Plan 1 alongside a correctness fix.
  Suggested order:
  - Plan 1a: G3 alone (with C1/C2), since every later count depends on it.
  - Plan 1b: G2 (recounted after G3), G4 and K1.
  - H1 and V1-V5 as independent tracks that do not block Plan 1's device verification.
  - Also note that an ablation campaign started after Plan 1 measures span before its Plan 2 fixes, which
    contradicts "every feature at its best" for span.
- M8. The Terms line says "serial delivery makes every transfer its own epoch". S1, S2, S4 and G1 should each say
  what happens in serial mode (not applicable, or how).
- M9. "Every build changes -> device PASS on every arm" (G3): write32 and reset-free builds pass
  `skipCtrlPktOverlay=false` (`AIEExpandLoadPdi.cpp:207-211`) and do not change. Say "every ctrl-pkt build".

---

## Per-item summary

| item | current behaviour matches code? | change correct/complete? | falsifier can go red? | classification |
|---|---|---|---|---|
| S1 | yes (:715-733) | order OK; saves a chain, not an epoch (C3) | FS1 ill-posed (C3) | in, after fixes |
| S2 | yes | criterion unsound as worded (I3) | FS2 too weak (I3) | in, gated |
| S3 | counts match audit | mechanism does not exist; multi-config fit (I4) | FS3 fine | should be investigate |
| S4 | yes (single stamp, :181-229) | hidden spare/stamp/budget; keeps drain (I5) | FS4 fine; add BDs and epochs | in, gated on budget |
| G1 | yes (:735-748) | xcol enable hazard (C4); precondition gaps (I6) | FG1 too narrow (I6) | opt-in OK after fixes |
| G2 | yes (AIEDmaToNpu.cpp:163-207; path wrong) | scope/count (I1); wrong gate (I2) | FG2 device-only; add offline gate | in, re-scoped |
| G3 | loop yes; "tagged skip" premise false (C2) | **breaks delivery** (C1) | FG3 green on the broken fix | in, after C1/C2 |
| G4 | counts from audit | lock-fence caveat (I10) | no falsifier listed; add one | in, gated |
| H1 | from audit | reader set may be wrong (I9) | none listed; add one | in |
| K1 | yes (IRTransforms.h:1203) | yes | FK1 yes | in |
| V1-V5 | from audit | hang-class gating missing (I8) | verdicts | investigate |
| token corr. | NO-TOKEN/STRAY-SYNC exist; orphan push not flagged | wrong items (I7) | FT1 needs a new tool | move to V2 |
