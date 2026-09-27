# Review round 2: ctrl-delivery-cleanup-spec.md (commit 4afbb6058)

Independent review, 2026-09-25. Read-only: no builds, no device runs, no edits except this file, no subagents.
Source paths are relative to `mlir-aie/`. Built artifacts come from
`tmp/llama_run/build_elf/ctrlpkt_parallel/fused_op_fused.mlir.d/` (`input_physical.mlir`,
`ctrlpkt_expanded_seq_main_op1_GEMV_1.mlir`). Spec line numbers refer to
`programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md` at 4afbb6058.

**Verdict: needs another revision. The revision is small and targeted.** No finding is Critical. The round-1
Critical items are closed:
- G3 now seeds the fold and has a tagger.
- S1 and G1 are re-scoped.

What is still wrong:
- One falsifier cannot go red as specified: FT4 (I1).
- One gate cannot be implemented as written: G2's refusal "unless `sync_sat.py` proves" (I2).
- S1's merge rule is unsound outside the single-source case (I3), and it can make span slower (I4).
- G3 changes device register state in ways the value-identity check cannot see (I5). Its seed domain and seed
  source are unspecified (I6).
- The new tool leaves several things undefined: its in-flight semantics, its LOAD_PDI semantics and its input
  artifacts (I7).
- The gate claims to cover G1 and G4, but the tool cannot say anything about their hang class (I8).
- Step 2's "short timeout" does not do what it implies (I9).

---

## Per-item check of the round-1 dispositions

| r1 finding | disposition claimed | checked against | result |
|---|---|---|---|
| C1 fold clears bit 10 | overlay-seeded fold, value identity, FT3/FG3b, two-entry run | `AIEToConfiguration.cpp:576, 623-627` (fold), `:726-744` (in-block seed only) | fixed for the mux write. Seed domain/source unspecified (I6); device-state divergence not covered (I5) |
| C2 no connect tagged | tagger at shim-mux creation | `AIECreatePathFindFlows.cpp:1155, 1271` (only setters), `:1318-1344` (connect created per DMA-sourced `packet_rules`, untagged); `input_physical.mlir` op1 `switchbox_0_0` `packet_rules(South : 3)` = 2 overlay rules + data rule `(31, 0)` | fixed. The mixed case is real on llama and is correctly defined. Tag readers: see G3 section |
| C3 S1 saves a chain | rows 1/2, FS1, obligations rewritten | `AIECtrlPacketToDma.cpp:715-733` | fixed. New soundness/latency issues (I3, I4) |
| C4 G1 cross-column enable | enables spanning shims keep the epoch; FG1b | `AIECtrlPacketDedupMulticast.cpp:255-257` | fixed |
| I1 G2 scope | within-sequence, recount after G3, invalidation list | — | fixed. Placement of the invalidation rule is unstated (M3) |
| I2 G2 gate | register citation, FT4, loud refusal | `xaie2pgbl_params.h:18672-18680`; `AIEDmaToNpu.cpp:163-207` | citation fixed. FT4 cannot go red (I1). The refusal clause cannot be implemented (I2) |
| I3 S2 criterion | acyclic resource graph, 3 plants | spec :202-208 | fixed |
| I4 S3 | investigate, two steps, fallback | spec :216-229 | fixed |
| I5 S4 | spares, stamps, budgets, keeps epoch | `AIECtrlPacketDedupMulticast.cpp:181-183` | fixed |
| I6 G1 precondition | gating acquire, transitive, own column | spec :260-268 | mostly fixed; residual gaps (M4) |
| I7 token correction | moved to V2, token layer, NO-TOKEN taught | `sbx_model.py:317-419` (docstring confirms per-entry, no never-awaited check) | fixed. Token-layer wording (M5); BD-slot reuse (I7c) |
| I8 hang classes | the safety-gate section | spec :58-92 | adopted, but it overclaims coverage (I8, I9) |
| I9 H1 | reader def, ELF-derived, FH1 | spec :276-281 | fixed |
| I10 G4 | agent-idle rule, FG4 | `AIERT.cpp:681-711` | fixed |
| M1-M9 | — | row 7, row 4, `IRTransforms.h:1203`, `deliver.py:30-38`, `AIEExpandLoadPdi.cpp:205-211` | fixed; citations verified |

Citations I verified, all correct:
- `AIERT.cpp`: :781, :793, :842-855, :877-895, :919-923, :1008, :608-647, :681-711.
- `AIECreatePathFindFlows.cpp`: :1155, :1271, :1318-1344.
- `AIEToConfiguration.cpp`: :561-576, :714-740.
- `TxnEncoding.h`: :151-161.
- `AIEX.td`: :1066.
- `IRTransforms.h`: :1203.
- `AIECtrlPacketToDma.cpp`: :524-553, 565-596, 704-748.
- `wormhole.py`: :5-18.
- `AIEPinControlOverlay.cpp`: :162-199.

Inventory: every row's number and class matches the audit and coverage reports:
- 2576 = 322 x 8.
- 4835 = 967 x 5.
- 967 + 1609 = 2576.
- 3.4k of 7741/7637.
- 26 = 18 + 8.
- 104 = 80 + 24.

One label is wrong: N1/G3's "a bug fix" (M1).

---

## Critical

None.

---

## Important

### I1. FT4 cannot go red on today's pipeline as specified, so G2's offline gate is vacuous
**Evidence.**
- FT4 (spec :83-84, :347) plants "a config whose control payload writes a token-issuing shim DMA channel ctrl
  register (Controller_ID = 0 at the next push)".
- The register layer checks "the pushing channel's Controller_ID ... equals the id its sync expects" at each push
  (spec :78-79).
- Today every token-issuing push is immediately preceded by the host maskwrite that sets bits 12:8
  (`AIEDmaToNpu.cpp:163-207`). The tool applies that maskwrite before the push. So on the planted config
  Controller_ID is correct at the push, and the tool is **green**.
- FT4 goes red only if one of two things holds:
  - (a) the plant also removes the maskwrite, which is G2's form;
  - (b) the tool treats the in-flight payload write as possibly landing after the host maskwrite. A drain proves
    that the DMA has finished reading, not that the packet has arrived (`AIECtrlPacketToDma.cpp:735-741`:
    "arrival at the tile is not awaited").
- Neither is specified.

**Fix.**
- Define FT4 as two plants:
  - FT4a: the payload write plus G2's elision, which must be RED.
  - FT4b: the payload write with today's repair maskwrite. Its verdict follows the tool's arrival semantics (I7a).
    Under conservative arrival semantics FT4b is RED too, and that is the argument for G2's refusal. Record it as
    a latent race in today's code, not as a tool false positive.

### I2. G2's refusal "unless `sync_sat.py` proves the field restored" cannot be implemented, and the proof it asks for does not exist
**Evidence.**
- Spec :148-150. The compiler cannot consult a post-build Python tool.
- Also, no offline tool can prove that the field is restored:
  - the payload write arrives some time after its DMA read;
  - the host maskwrite is an MMIO write executed by the command processor;
  - nothing orders the two (I1(b)).
- No shipped design is exposed:
  - grep over `programming_examples/reconfiguration` and the ctrl-pkt lit tests finds no `aie.shim_dma(`;
  - llama writes no control packet into 0x1D200-0x1D21C (round 1, I2).

**Fix.**
- Make the refusal unconditional and structural:
  - AIEExpandLoadPdi (ctrl-pkt, `skipCtrlPktOverlay`) or AIERT under ctrl-pkt output errors on any `ShimDMAOp`
    whose channel is token-issuing (the control channel or any pushed data channel) in a config device.
  - Add a lit test that is red on today's code, where the refusal is absent.
- Drop the `sync_sat.py` exception.
- Keep "carry the field in the fold" as the recorded follow-up. It still would not close the arrival race, and
  the spec should say so.
- Answer to the focus question: taking the refusal over the I2 carry-the-id option is **safe** (it is
  conservative, and nothing shipped is refused). It is also **justified**: carrying the id in the fold fixes the
  payload value but not its arrival order.

### I3. S1's merge rule is unsound when a phase has more than one prefix batch or cross-sourced tiles
**Evidence.**
- Spec :183-184: "a rest chain whose shim channel is the prefix's own shim channel is appended to the prefix
  chain".
- `emitPhase` builds several batches whenever prefix trees from different source shims overlap
  (`AIECtrlPacketToDma.cpp:667-702`). Rest chains wait for **all** batches (`:726-733`, `emitOne(after)` runs
  last).
- Suppose col 0's residual is appended to batch 1's prefix chain, and a later batch's prefix tree also covers a
  col-0 member tile. The residual then lands before that prefix. This violates the parent's order constraint
  (§5 "a member's prefix lands before its residual").
- Multi-group, multi-source phases are planned (parent F1 and F4s: whole_array C=8, "two groups from two source
  shims are delivered one source at a time").
- Separately, today's rule keeps a rest chain dependent when `g.srcCol != g.col`, i.e. a cross-sourced tile
  (`:726-727`). A column chain is never split (`:721-722`). So if col 0's chain carries a cross-sourced tile, S1
  would move that tile's writes ahead of the drain onto a different route than its prefix took. That is exactly
  parent F0d's "prefix and residual ... over two routes" case, and S1's text does not exclude it.

**Fix.** State S1's condition precisely: append col c's rest chain to the prefix chain on c's shim only if all of
the following hold:
- (i) c is a prefix source in this phase;
- (ii) no other batch's tree contains a tile that c's chain configures;
- (iii) c's chain has no cross-sourced tile (`srcCol == col` for every group).

Otherwise keep today's rule. Add FS1b: a planted two-batch phase with overlapping trees, and a cross-sourced
col-0 tile, where the order oracle must go RED if S1 merges.

### I4. S1 can lengthen span's critical path; "what it saves" is one-sided
**Evidence.**
- Today (spec :180-182, audit report :51-52):
  - epoch 0 is col 0's prefix (1 BD) together with the non-dependent rest chains;
  - after the drain, col 0's residual and col 1's residual stream in parallel on two shims.
  - Critical path ~ prefix + max(res0, res1).
- After S1:
  - epoch 0 is prefix + res0 on one shim;
  - col 1 waits for that whole chain.
  - Critical path ~ prefix + res0 + res1.
- The spec says S1 "moves col 0's 6 BDs off the post-drain critical path" and that chain length "matters only if
  col 0's chain becomes the longest of its epoch" (:185-188). But col 0's chain now sets the drain col 1 waits on,
  so col 1's streaming is serialized behind col 0's. What S1 saves is one push, one maskwrite and one sync. What it
  costs is res0's streaming time on the dependency path.
- Which one wins depends on whether issue or streaming is exposed. The prior audit found streaming mostly hidden
  on llama, but not on rung 17 or serial-heavy arms.

**Fix.**
- Restate S1's effect as a trade-off: -1 push, maskwrite and sync, against res0's words added before col 1's
  start.
- Make S1's adoption conditional on a paired device measurement on rung 17 span and llama span, or ship it as a
  knob until S2 decides.
- Otherwise "every feature at its best" can be violated by S1 itself.

### I5. G3 changes device register state that value identity of the emitted writes cannot see
**Evidence.**
- Today every configuration emits the overlay connect in every column. In the 967 overlay-only chains that is a
  **full-word** write of 0x400 (fold against 0).
- The teardown never clears the mux (`AIERT.cpp:919-923`). So today each of those writes also **clears** bits a
  previous configuration set:
  - op1_GEMV writes 0x4400 on shims 0-7 (`input_physical.mlir` :3800-4400: `DMA : 1, North : 7` on every shim);
  - op0_RMSNorm's cols 1-7 then write 0x400, clearing bit 14.
- After G3 those writes are gone, and bit 14 (DMA1 -> South7) stays set through configurations that do not use it.
- The emitted values are entry-independent (the seed is the overlay image, spec :120-121), but the **device state**
  is no longer: Mux_Config after entry k depends on earlier entries. This partly gives up row 17's entry
  independence for Mux_Config.
- It is very likely harmless: NPU shims have no PL, and an idle MM2S1 drives nothing. But the spec asserts no such
  argument. The obligation "every remaining Mux/Demux write is value-identical ... only the 2576 overlay-only
  packets disappear" (:125-126) is green on it by construction.

**Fix.**
- Add to G3 a device-image obligation: `sync_sat.py`'s register layer diffs the simulated register image, today
  vs G3, at every push and packet across the runlist (twice, steady state), and lists every differing field (the
  expected result is Mux_Config stale DMA bits only).
- Add a written argument for why each differing field is inert.
- Make the device's second minimal case three entries on one shim:
  1. an entry that sets 0x4400;
  2. an entry that uses neither MM2S1 nor data MM2S0 on that shim;
  3. the first entry again.
- Include a column where the overlay connect is shared with data on MM2S0: llama op1 `switchbox_0_0`
  `packet_rules(South : 3)` holds the data rule `(31, 0)`.

### I6. G3's seed: its domain and its source are unspecified; the tool shares the compiler's seed source
**Evidence.**
- Seed domain.
  - The fold resolves every MASKWRITE against `regState.lookup` (`AIEToConfiguration.cpp:625`). Seeding
    "the overlay's register image" (spec :118-120) changes a folded value wherever the image has a key that a
    config or teardown maskwrites.
  - I checked every aie-rt entry point AIERT calls. The masked writes are: shim Mux/Demux (`xaie_plif.c:697, 758`);
    Core_Control enable/reset/unreset (`xaie_core_aieml.c:90`, `xaie_core.c:232, 276`); DMA channel reset and
    enable (`xaie_dma.c:976, 1292`); BD address update (`xaie_dma_aieml.c:2240, 2296`); and deterministic merge
    (`xaie_ss.c:1005`, unused by AIERT).
  - Every stream-switch master, slave and slot write is a full `XAie_Write32`.
  - The overlay device holds only switchbox master/slave/rule state and `shim_mux { connect<DMA : 0, North : 3> }`:
    no cores, locks, demux or DMA (`input_physical.mlir` :46531-end).
  - **Today, then, the intersection is Mux_Config only, and value identity holds for every folded register.** That
    is the answer to focus 1, but it is contingent. If the image were taken from the overlay **PDI/CDO**, which can
    carry partition/clock/reset writes, or if a future overlay gains a demux (TCT) or DMA setting, other folded
    values would silently change.
- Seed source.
  - The spec seeds the compiler from "the overlay device's own configuration". The tool's register layer is seeded
    from "the overlay device's own configuration" too (:75-76).
  - A wrong image would therefore make both agree: a common-mode error. The device executes `main:init`'s LOAD_PDI
    of the overlay PDI (id 21, coverage report N5), not the IR.
- Plumbing. The seed must reach all three conversions that share a block, because they all fold through
  `finalizeRecordedTransaction` (`AIEToConfiguration.cpp:803-839, 841-935`): config, switch-disable and DMA reset.

**Fix.**
- Define the seed as AIERT on the `@ctrl_pkt_overlay` device (skip=false), folded from 0, **restricted to the
  registers the three conversions can maskwrite** (today: shim Mux_Config/Demux_Config). Anything beyond that
  must fail loudly.
- Make the identity obligation cover the whole control-packet stream: every surviving packet byte-identical, only
  the 2576 overlay mux packets removed. It should not be limited to Mux/Demux.
- Seed `sync_sat.py`'s register layer by decoding the overlay CDO actually loaded
  (`cdo_ctrl_pkt_overlay/*.bin`), and cross-check it against the compiler's image. A mismatch is RED.

### I7. `sync_sat.py` is not yet specified tightly enough to be built to a definite verdict
Gaps, each of which changes the verdict:

- **(a) Arrival semantics.**
  - A payload write is "in flight" between its chain's push and some point, but the spec does not say which point.
  - A drain proves DMA completion, not arrival (I1).
  - Within an epoch, writes from different columns land in no defined order relative to one another or to other
    columns' pushes.
  - State the model: a write is pending from the moment its BD starts until at least its chain's drain, and the
    checks must hold for **both** "landed" and "not landed" while it is pending.
  - State whether landing by the drain is an assumption, and label it as one if so.
  - A write that cuts its own chain's route must be flagged at the next packet of the **same** chain. The naive G3
    skip's 0x4000 is written in the sh group, which comes **first** in the chain. So it stalls the current chain,
    not "the next control chain" as spec :108-109 says. FT3 must be checked in-chain.
- **(b) LOAD_PDI semantics.**
  - Firmware caches a repeated load of the same PDI as a no-op (`AIEExpandLoadPdi.cpp:155-158`). That is why rung
    15-18 alternate overlay and copy. Yet `main:init` reloads the same PDI 21 every token (coverage N5).
  - The layer must evaluate its invariants both with each LOAD_PDI applied and with it skipped. Otherwise it
    assumes a reset the firmware may not perform.
- **(c) What the device executes.**
  - Name the inputs:
    - the decoded TXN of each entry, from the ELF's `.ctrltext` or `npu_insts_full_elf_*.bin`, as the coverage
      audit's `txn.py` does;
    - the control payload binary (`*.ctrlpkt.bin`) for packet contents;
    - the runlist order per arm. For llama that order is `ctrl_pkt_overlay_config.json`. For rungs 17-20 it is
      what the host program issues.
  - Reading intermediate MLIR (`ctrlpkt_to_dma.mlir`, as `sbx_model` does) leaves BD-ID assignment, TXN encoding
    and ELF assembly unverified.
- **(d) Key layout.**
  - Shim Mux_Config (0x1F000) and core lock registers share the same tile-local offset (locks 0x1F000-0x1F050,
    coverage N2).
  - Key the image by (col, row, offset) with the tile type.
  - Take the field maps (Mux South2/3/6/7, Demux, Controller_ID) from `xaie2pgbl_params.h`.
- **(e) "Expected controller id".** A sync carries no id. Name the source: the shim's `controller_id` attr, or
  `getTileToControllerIdMap` (`AIEDmaToNpu.cpp:187-199`).
- **(f) Shipped arms red today.** "GREEN on every shipped arm today, unchanged" (:84) is a prediction. Say that a
  red on a shipped arm is recorded as a finding (e.g. the FT4b race) and is never tuned away.

### I8. The gate lists G1 and G4 among the items it covers, but `sync_sat.py` says nothing about their hang class
**Evidence.**
- Spec :59-63 puts G4 ("a lock that no longer fences a live DMA") and G1 under "every such item passes both
  steps".
- The tool's two layers check token pairing and a fixed register set: mux, demux, channel ctrl and control-route
  switch registers.
- G1 and G4 fail through **data-path** starvation:
  - a core started early or on a stale lock value;
  - an S2MM data await that never completes because the kernel never produces.
- The token layer can pair the 8 data awaits with their pushes, but it cannot show those DMAs ever complete. So
  both items would pass step 1 with no evidence.

**Fix.**
- Per item, name the offline check that actually covers its hang class:
  - G1: its precondition checker;
  - G4: the per-pattern agent classification plus FG4;
  - V3: a patch/relocation equivalence check.
- State that `sync_sat.py` green is necessary, not sufficient, for them.
- List what the tool does not cover:
  - data-path completion;
  - arbiter deadlock (`wormhole.py`);
  - shim BD-slot reuse across entries while a token-less chain is still running (V2's dropped teardown drain lets
    the next entry's BD writes overwrite live BDs);
  - shim task-queue and TCT FIFO depth;
  - IOVA/DDR_PATCH correctness;
  - the driver's ERT chain packing, at most 4 in flight (coverage §a).

### I9. Step 2's "run-wait timeout set short" does not reduce wedge risk; it only shortens the time to the TDR path
**Evidence.**
- Spec :89-91. On a hung `npu.sync`, returning from `run.wait(timeout)` still leaves the command stuck in
  firmware.
- Process exit or context teardown then makes the driver abort it. That is the path that preceded the
  2026-09-22 TDR and driver hang (MEMORY: never-truncate-device-commands). No reset exists.
- Step 2's real protection is that step 1 predicts no hang. The one-entry scope limits blast radius; it does not
  prevent a hang.

**Fix.**
- Reword step 2:
  - it limits blast radius and makes the failure attributable;
  - a predicted hang means no device run;
  - capture `dmesg` with `xrt-smi validate` before and after;
  - schedule first runs when a reboot is acceptable.
- Name the host knob. Does rung 15-18's `test.exe` or the llama host expose a run-wait timeout? If not, drop the
  clause.
- Name the smallest design per item. G3's first entry must itself contain a 0x4400 case, because the seeding
  matters in the first entry (I7a).

---

## Minor

- **M1. Label.** "(bug fix)" for G3 (spec :49, :96) overclaims. Today's emission is correct: the re-emitted write
  keeps bit 10 through the fold. It is an overhead removal that also changes device state (I5).
- **M2. Tagger readers and identity.** Readers of `is_ctrl_pkt_overlay` on connects: AIERT's switchbox skips
  (:781, :1008, switchbox connects only) and nothing else in `lib`, `tools`, `include` or `python`. The Python
  tools match rules only (`sbx_model.py:97`, `route_ids.py:20`), and their connect regexes (`sbx_model.py:111,
  115`, `test_tools.py:485`) are unanchored, so an attribute suffix still matches. The passes that read shim-mux
  connects run before the pathfinder creates them or ignore attributes (`AIEAutoPacketizeControlIngress.cpp:132`,
  `AIEGenerateColumnControlOverlay.cpp:870`, `AIEPinControlOverlay.cpp:109`). Placement at `:1318-1344` is right:
  the rules are tagged at :1271 earlier in the same function, and there is one connect per DMA-sourced
  `packet_rules` block. The circuit-flow mux path (`:127`) cannot carry control and needs no tag. However,
  the tag changes the printed IR of **every** build (write32 and reset-free included, and the overlay device).
  "Only builds that pass skipCtrlPktOverlay=true change" (:127) holds for TXN and payload only. Say so, so that
  `artifact_diff.py`'s IR diffs are expected.
- **M3. G2 placement.** The invalidation rule "any control-packet payload write to that shim's DMA channel ctrl
  registers" (:148) needs the payload contents. Those are gone by the time AIEDmaToNpu sees `npu.push_queue`. Name
  the pass, or rely on I2's structural refusal, which makes this invalidation unreachable.
- **M4. G1 precondition, decidability.**
  - Name the pipeline stage (the `aie.core` region after objectFifo lowering, before core-to-standard) and how
    the verdict reaches AIECtrlPacketToDma (a device or tile attribute).
  - Define "first in program order" as the acquire that dominates every side-effecting op on every path.
  - Treat calls to external kernels, and cores with only `elf_file`, as unprovable.
  - crt0 and static initialization touch the core's own data memory before `main`. They are own-column and
    harmless, but they are outside "the analysis". Say so.
- **M5. Token-layer wording.** "Marked deliberately unawaited and then no later sync ... can consume it" (:70-72)
  can never hold on a control channel, because the next entry syncs on the same key. Simplify it:
  - every token-issuing push is awaited within its entry;
  - a token-less push must be shown ordered and complete before the entry ends. For the BD-slot question, see I8.
- **M6. Seed edge case.** Under `pin=off`, per-config control routes may differ from the standalone overlay's
  (`AIEPinControlOverlay.cpp:124-128`). The overlay mux channel is fixed per column (`ctrl_pkt_shim_chan`), so the
  mux seed is still right. The tagger should still assert that the tagged connect's channel equals the column's
  `ctrl_pkt_shim_chan`, and fail loudly if not.
- **M7. S1, sh/mt order (focus 5).** Putting the prefix first is safe and justified. In today's span, col 0's sh
  and mt already follow the prefix in time (post-prefix epoch), so S1 keeps that order and changes only chaining.
  The shim-switch writes in sh, including the 0x4400 mux write and data slots above the overlay's, cannot disturb
  the prefix's overlay ports.
- **M8. G3 text.** "the next control chain on that channel cannot enter the array" (:108-109) should read "the
  rest of the current chain". See I7a. It makes the naive skip hang in a single entry.

---

## Per-focus answers

1. **G3 value identity.** It holds for every folded register today, because the overlay image intersects the
   maskwritten registers only at Mux_Config (I6). Nothing else seeded is ever maskwritten: switch writes are full
   `Write32`, and the overlay has no core, lock, DMA or demux state. What remains open:
   - the seed domain must be pinned down;
   - the seed source must be independent for the tool;
   - device state diverges on stale Mux bits (I5).
   The tagger placement is right, and no other code reads the tag (M2).
2. **`sync_sat.py`.** It is not yet buildable to a definite verdict (I7). FT4 cannot go red (I1). It does not
   cover data-path completion, arbiter deadlock, BD-slot reuse, queue/FIFO depth, IOVA, firmware PDI caching or
   the driver's chain semantics (I7b, I8).
3. **First device runs.** The scope is right: one entry, then a minimal pair. The timeout does not mitigate
   (I9). G3's second case needs three entries with a shared-channel column (I5).
4. **G1 precondition.** It is sound in intent, decidable at a named stage with dominance, and falsifiable by
   FG1/FG1b. Gaps are in M4.
5. **S1 prefix-first:** safe (M7), but the merge condition is unsound beyond one batch or with cross-sourced tiles
   (I3), and it can be slower (I4). **G2 refusal:** safe and justified, but make it unconditional and structural
   (I2).
6. **Order.** The plan order is right. Only overclaims are M1 and the gate's coverage claim for G1/G4 (I8). No
   inventory number is wrong.
