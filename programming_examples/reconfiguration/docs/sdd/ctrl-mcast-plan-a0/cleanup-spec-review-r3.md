# Review round 3: ctrl-delivery-cleanup-spec.md (commit 363157c4c)

Independent review, 2026-09-25. It was read-only: no builds, no device runs, no subagents, and no edits except this
file. Source paths are relative to `mlir-aie/`. Spec line numbers refer to
`programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md` at 363157c4c. The artifacts I used:
- `tmp/llama_run/build_elf/{ctrlpkt_parallel,ctrlpkt_parallel_span}/fused_op_fused.mlir.d/`, decoded with the coverage
  audit's `tmp/audit/cov/txn.py`;
- `18-reconfig-scaling/pr_span_ps1`;
- 695 `input_physical.mlir` files under `programming_examples/reconfiguration`.

**Verdict: needs another revision.** One finding blocks the plan (C1). Round 2's dispositions are mostly carried out
in the text. Some of the new material is wrong or cannot be built as written:
- The token layer, as written, is red on every shipped entry, so G3's gate can never pass (C1).
- FT4b's expected verdict contradicts the landing rule it cites (I1).
- The G2 refusal misses a token source that a `ShimDMAOp` creates (I2).
- The Controller_ID invariant is checked at the wrong moment (I3).
- S1's conditions omit the one property its order argument rests on (I4).
- The tool's inputs do not include things its checks need (I5).
- G3's third device case names only llama (I6).

---

## Per-item check of the round-2 dispositions

| r2 | disposition | checked against | result |
|---|---|---|---|
| I1 FT4 | FT4a + FT4b | spec :89-94, :104-108, :448-449; the llama TXN (maskwrite always right before its push, pushes of an epoch before its syncs) | FT4a can go red. FT4b's "RED under the landing rule" is inconsistent with the rule's own assumption (**I1**) |
| I2 G2 refusal | unconditional, at `generateAndInsertConfigOps` | `AIEToConfiguration.cpp:841-866`; `AIERT.cpp:608-647, 1118` | the site exists and would refuse no shipped build (0 of 695 physical files and 0 lit tests have `aie.shim_dma(` under ctrl-pkt output). Narrowing it to "token-issuing" channels misses array-side pushes (**I2**) |
| I3 S1 soundness | (i)-(iii), FS1b | `AIECtrlPacketToDma.cpp:666-732`; `deliver.py:96-106` | (i)-(iii) are right but not sufficient (**I4**). FS1b can go red: `deliver.py` compares each tile's sequence against the pre-dedup reference, and its ORDER check catches the cross-sourced case |
| I4 S1 trade-off | knob until measured | spec :269-276 | fixed |
| I5 G3 device state | image diff, FG3d, 3-entry case | spec :178-199 | fixed in the offline part. The device case has no named non-llama design or host (**I6**) |
| I6 G3 seed | AIERT on overlay, allowed set, FT5 | `AIEToConfiguration.cpp:714-740` | fixed. Merge precedence against in-block packets is unstated (m6). FT5 needs an artifact the input list excludes (**I5**) |
| I7 tool semantics | landing rule, LOAD_PDI, inputs, keys, id source, shipped reds | spec :68-113 | mostly fixed. The token-less rule reds every entry (**C1**). The expected-id source is MLIR, which the spec excludes as an input (**I5**). No CDO decoder exists (**I5**) |
| I8 scope | honest-scope table | spec :115-124 | fixed. FG1b is an order check, not data-path coverage (m9) |
| I9 step 2 | reworded; `--timeout` named | `18-reconfig-scaling/test.cpp:36`, `19-ctrl-multicast-bench/test.cpp:55` | fixed. Rung 17 and rung 20 hosts also take `--timeout` (`17-whole-array-matmul/test.cpp:30,38`, `20-decode-union/test.cpp:29`), which matters for I6 |
| M1-M8 | — | spec text | all fixed |

**Citations verified correct:**
- `AIEToConfiguration.cpp`: :561-576, :623-627, :714-740, :803-806 (`finalizeRecordedTransaction` at :804), :841-845.
- `AIEDmaToNpu.cpp`: :163-207, :187-199.
- `AIERT.cpp`: :608-647, :681-711, :781, :793, :877-895, :919-923, :1008.
- `TxnEncoding.h`: :151-161.
- `AIEExpandLoadPdi.cpp`: :155-158, :205-211.
- `AIEGenerateColumnControlOverlay.cpp`: :1143-1147.
- `AIECreatePathFindFlows.cpp`: :127-129, :1154-1155, :1270-1271, :1318-1344.
- `AIECtrlPacketToDma.cpp`: :714, :724, :732, :738.
- `xaie2pgbl_params.h`: :19156 (Mux_Config), :19176 (Demux_Config).
- Both `--timeout` lines.

**Citations that are off:** see m1-m3.

**Inventory.** No number changed since round 2. The llama span epoch structure agrees with rows 1 and 2:
- 177 + 16 = 193 configurations have a post-prefix epoch, holding columns {0,1}.
- 97 + 32 configurations have none.
- `ctrlpkt_parallel_span/.../ctrlpkt_to_dma.mlir`, per sequence:

  ```
  0,2..7 | 0,1 | 0 | all     x177
  0,2..7 | 0,1 | 0 | 0..3    x16
  all | 0 | 0                x97
  all | 0                    x32
  ```

---

## Critical

### C1. The token layer's rule for token-less pushes is red on every shipped entry, so G3's gate (and every later gate) cannot pass
**Evidence.**
- The token-layer rule (spec :75-77) says: "a token-less push must be shown ordered and complete before its entry
  ends (by a later awaited push on the same channel queue)". The parenthesis is the only proof method given.
- Shipped IRON runtime sequences push their input MM2S BDs without a token and await only the output S2MM. Decoded
  llama TXN (`ctrlpkt_parallel`, `npu_insts_full_elf_main_op1_GEMV_1.bin`):
  - `W 0x1d21c=0x0`, `W 0x1d214=0x1` are token-less MM2S1/MM2S0 pushes;
  - `M 0x1d200`, `W 0x1d204=0x80000002` is the S2MM0 push with its token;
  - the syncs are on S2MM only.
- Over the whole runlist: 4706 token-less pushes per token. 2393 of them (all on MM2S1, in every op class) have no
  later token-issuing push on the same (column, queue) within their entry. The MM2S0 ones happen to be covered by
  the teardown chain on the control channel.
- The spec itself says:
  - a red on a shipped arm "is recorded as a finding and never tuned away" (:109-110);
  - G3's obligation is "`sync_sat.py` green across the llama runlist and every rung arm" (:190).
- Those two statements plus C1 make G3's gate unsatisfiable by construction, and every later item's gate reuses the
  tool.
- The hazard the rule targets is real only for **control** transfers and for pushes an item changes (V2's dropped
  teardown drain). A data MM2S push that is still running at entry end is the design's data-plane contract: the
  output await implies the input was consumed. The cleanup does not change that contract.

**Fix.**
- Scope the rule to control transfers, which the tool identifies as sbx_model does: transfers on the argument whose
  BDs cover the shipped payload. Also apply it to any push whose token or ordering an item changes.
- Classify token-less data pushes as "data plane: assumed complete by the entry's awaited output". Label this as an
  assumption, list it in the scope table, and report the per-arm count.
- Add a planted positive: a token-less **control** push with no later awaited push on its queue must be RED.
- In Plan 1a, run the tool on all shipped arms and record the results **before** G3 is implemented. A shipped red
  of this kind is then found at the tool's checkpoint, not as a blocked G3.

---

## Important

### I1. FT4b's "RED under the landing rule" contradicts the landing rule, and the "latent race" is real only under a rule the spec does not state
**Evidence.**
- The landing rule (:89-94) makes a payload write pending "from its BD's start until at least its chain's drain".
  It then says: "That it has landed by the drain is an assumption, labelled as one."
- Under that assumption, a write stops being pending at its chain's drain.
- Where does today's repair maskwrite sit? In every entry the lowering emits, the maskwrite comes right before its
  push. All pushes of an epoch come before that epoch's syncs (decoded TXN above: `M …d210, W …d214` ×8, then
  `S` ×8). A config chain's payload write to a channel ctrl register is therefore drained before the next epoch's
  maskwrite on that channel. The payload write cannot come from a `ShimDMAOp` config write in the same epoch as a
  later push on that channel.
- So under the stated rule, FT4b is **GREEN** in the canonical placement: config epoch, then enable/data pushes.
  It is red only in two cases:
  - (a) a same-epoch placement, where the chain delivers a write to its own shim's pushing channel. Here no later
    repair exists at all: the maskwrite already ran before this push, so this is not a race with the repair;
  - (b) a model where host MMIO writes are **not** ordered after payload writes at a drain.
- (b) is physically defensible:
  - the TCT fires when the MM2S task finishes reading, and packets can still be in the switch fabric;
  - the host maskwrite travels the command processor's MMIO path, not the stream, so nothing orders the two.
- But (b) differs from the enable-barrier assumption the spec equates it with ("the same one today's enable barrier
  rests on"). Within a column, the enables ride the same stream behind the config packets, so stream order already
  holds. The drain assumption carries only the cross-shim case.
- The spec text says "green would mean the landing rule is not implemented" (:449). With the rule as written, green
  is exactly what a correct implementation produces.

**Fix.** Split the landing rule into two orderings, stated separately:
- **Stream vs stream.** A payload write has landed by its chain's drain (assumption, labelled; it is the enable
  barrier's cross-shim assumption).
- **Host MMIO vs payload.** A host write32/maskwrite32 is *not* ordered after a payload write to the same register
  that was issued in any earlier epoch of the entry. It is unordered unless a later payload from the same
  (shim, trail) is shown to have landed first. This is conservative. Shipped arms stay green, because no shipped
  host write targets a register a payload writes: host writes cover shim BDs, queues and channel ctrl, while payload
  shim writes cover mux, demux and switch registers.

Then state FT4b's placements and expected verdicts explicitly:
- FT4b-x, cross-epoch: RED under the MMIO rule, recorded as a latent race.
- FT4b-s, same-epoch/same-chain: RED under either rule, and no repair exists at all.

Drop "green would mean the landing rule is not implemented".

**Answer to the focus question.** The race is real hardware-wise, but only because host MMIO and stream packets are
unordered. The spec's landing rule, as written, would call it green. So today the "latent race" is an artifact of
an unstated rule, not of the stated one.

### I2. The G2 refusal is narrowed to "token-issuing" channels, but a config `ShimDMAOp` issues its own tokens from the array side
**Evidence.**
- `pushToBdQueueAndEnable` (`AIERT.cpp:608-647`, called for `ShimDMAOp` from `addInitConfig`, :1118 and :1160ff)
  does three things:
  - writes the channel's **Start_Queue** register, i.e. a push, with `enTokenIssue = row == 0 && S2MM` (:641);
  - on the in-order path, calls `XAie_DmaChannelEnable`, a maskwrite whose mask is 0 on AIE2P (`Enable = {0U}`,
    `xaie2pgbl_reginit.c:2143`). The control-packet fold turns it into a full-word write of the running value,
    which is 0 unseeded;
  - on the out-of-order path, calls `XAie_DmaWriteChannel`, a full channel descriptor (Controller_ID 0).
- Under control-packet output, the Start_Queue write is a **payload push**:
  - on any shim S2MM channel it issues a TCT that no host sync accounts for;
  - it does so whether or not the runtime sequence pushes that channel with a token.
- That leaves an orphan token that satisfies a later sync on the same (col, row, dir, chan) key early (the V2
  hazard). If Controller_ID is 0, the token is misrouted.
- The spec's refusal covers only "the column's control channel, or a data channel the runtime sequence pushes with a
  token" (:213-215). `generateAndInsertConfigOps` cannot see that second set: it receives only the config device,
  and the runtime sequence is in `@main`.
- The token layer reads only host TXN pushes (:75), so it would not see payload pushes either.

**Fix.**
- Make the refusal cover **every** `ShimDMAOp` in a config device under control-packet output. That is today's "may
  widen" option, made mandatory. It refuses nothing shipped (0/695 physical files; no lit test).
- Teach the token layer that a payload write to a shim Start_Queue register (0x1D204/0C/14/1C) with bit 31 set is a
  token-issuing push, and one without bit 31 is a token-less push.
- Add a falsifier: a planted payload Start_Queue write with bit 31 set is RED (orphan token).

### I3. The Controller_ID invariant is evaluated at the push, but the token is issued at task completion
**Evidence.**
- Invariants are checked "at every token-issuing push and every control packet" (:98-101).
- The Controller_ID field (`xaie2pgbl_params.h:18677-18680`: "Task-complete-token controller ID") is consumed when
  the task completes and the TCT is emitted. That happens after the push, while the chain runs.
- A payload write that lands between the push and completion changes the id in the token even though the field was
  correct at the push. This is exactly FT4b-s: a chain whose sh group, first in the chain, writes its own pushing
  channel's ctrl register.
- Whether the hardware samples the field at issue or at completion is not documented in the tree. The conservative
  reading is "any time up to completion".

**Fix.** Require the Controller_ID invariant to hold over the whole interval from the push to its matching sync,
with every payload write pending in that interval taken both landed and not landed. Say that the sampling point is
unverified, which is why the interval is used.

### I4. S1's conditions (i)-(iii) omit the property its order argument depends on: the prefix and the residual must reach each tile over the same trail
**Evidence.**
- S1's argument (:277-281) is that one shim MM2S channel delivers its chain in order.
- That holds per path. The prefix is a multicast on the spare's pinned tree. The residual is a unicast on the
  tile's own pinned control route.
- If the two trails diverge before a tile and re-converge at its control master, the residual can win arbitration
  there while the prefix's tail is still buffered on the longer or stalled branch.
- `deliver.py`'s ORDER check already treats "two trails from one source reaching one tile within one epoch" as
  unordered (`deliver.py:96-106`).
- Today span keeps the prefix and col 0's residual in different epochs, so the check never looks at that pair.
  After S1 it does. Column mode's device PASS is not a proof: its trees follow the column spine, while span's spare
  tree is routed across two columns.
- None of (i)-(iii) excludes diverging trails. The lowering would merge, and then `deliver.py` would go red on a
  legal-by-spec arm, or worse, pass by luck on the device.

**Fix.**
- Add (iv): every tile in c's chain is reached by c's prefix tree and by its own control route over the same trail.
  Decide it from the pinned routes at lowering time, where `decodePinnedRoutes` is already used at :642-663, or
  fail the merge.
- Extend FS1b with a planted diverging-trail tile: the lowering must not merge, and `deliver.py` must be red on a
  forced merge.
- Name `deliver.py` as "the order oracle" in FS1b and FG1b.

### I5. The tool's inputs do not include what three of its checks need
**Evidence.**
- **FT5 / seed cross-check (:87, :450).** It compares the CDO-decoded seed with "the compiler's overlay image".
  G3's seed is computed inside `generateAndInsertConfigOps` and is not written anywhere. The input list (:69-73)
  says "Intermediate MLIR is not an input".
- **CDO decoding.** `cdo_ctrl_pkt_overlay/*.bin` is CDO v2: a `CDO\0` header followed by command records. No CDO
  decoder exists in the repo or in `tmp/audit`: grep found none, and `bootgen`/`cdoutil` are not on the PATH. What
  the device actually loads is `ctrl_pkt_overlay.pdi` (id 21, `ctrl_pkt_overlay_config.json`), and rungs 15-18
  alternate it with `ctrl_pkt_overlay_copy.pdi`. The LOAD_PDI "applied" mode needs the image of every PDI a
  LOAD_PDI can name, not only the overlay's.
- **Expected controller id (:100-101).** "taken from the shim's `controller_id` attribute or
  `getTileToControllerIdMap`" is an MLIR attribute or a C++ function. Neither is an artifact input.
- **TXN decoder.** The coverage audit's `txn.py` lives in `tmp/audit/cov/`, a scratch directory, not in the repo.

**Fix.**
- G3 writes its seed as an artifact, e.g. `ctrl_pkt_overlay_seed.json` of (col, row, offset, value), and the tool
  reads it.
- The plan budgets a CDO decoder, with a unit test against the known 0x400 Mux_Config word. Its inputs are every
  PDI in the config JSON's `PDIs` list.
- The expected id is re-derived in Python from the deterministic map, cross-checked against the host maskwrite
  values in the TXN (today 0xF00, id 15, in every column). A disagreement is RED.
- The TXN decoder moves into `19-ctrl-multicast-bench/tools/`.

### I6. G3's first device cases: the shared-channel case is named only on llama, and step 2 names no smallest design
**Evidence.**
- Step 2 says the design is "named per item" (:130-131). G3's device obligation (:197-199) describes properties
  ("a first entry containing a 0x4400 case"; three entries on one shim) but names no design.
- The shared-overlay/data-on-MM2S0 column cited is llama op1 shim 0. The llama host (amd-iron) has no timeout knob
  named anywhere in the spec, and the first run of a device-state change should not be llama ("never llama first"
  is stated only for V1-V4).
- Rung 20 folds each decode design alone and its host takes `--timeout` (`20-decode-union/test.cpp:29`). So the
  GEMV class that carries the shared South:3 rules can likely run under step 2 on the rung 20 host, and rung 17/18
  designs can provide the 0x4400 case.

**Fix.**
- Name the designs:
  - step 2, single entry: a rung 18 or rung 17 config whose sh group folds to 0x4400;
  - three-entry case: two rung 18 configs, or rung 20 `single` classes, on one shim;
  - shared-channel case: rung 20's GEMV class, with the check that its `switchbox_0_0 packet_rules(South : 3)`
    carries data and overlay rules together.
- Name the rung 17 and rung 20 hosts' `--timeout`.
- State "never llama first" for every item, not only V1-V4.

---

## Minor

- **m1.** Two problems with the Controller_ID citations:
  - `xaie2pgbl_params.h` defines CONTROLLER_ID as bits 15:8, width 8, mask 0xFF00 (:18677-18680). The spec says
    "bits 12:8" (:84, :202). The lowering writes only 12:8 (`AIEDmaToNpu.cpp:200`, mask 0x1F00). The tool's field
    map should compare all of 15:8, so a payload that sets bits 15:13 is caught.
  - The cited range :18672-18763 stops at MM2S_0; MM2S_1_CTRL is at :18784. Cite :18672-18800.
- **m2.** `AIECtrlPacketToDma.cpp` "<= 6" comment: the spec says :743-748; it is at :742-746.
- **m3.** "`finalizeRecordedTransaction` … called from `generateAndInsertConfigOps`, :841-845" (:170-171). It is
  called from all three conversions (:866, :896, :928). The seed plumbing needs all three, as the text elsewhere
  says.
- **m4.** S1 says "Epochs are unchanged" (:271). `emitOne(after)` with an empty `after` emits nothing
  (`AIECtrlPacketToDma.cpp:601-605, 732`). So in a phase where c is the only dependent column, S1 removes an epoch.
  This is true on no shipped arm today: the llama span post-prefix epochs are all {0,1}, and rung 18 span's hold all
  8 columns. State the prediction per configuration: unchanged if another column depends, otherwise minus one. Also
  make FS1's "epochs unchanged" conditional the same way.
- **m5.** G2's invalidation list (:224-227) should also say two things:
  - a constant-address write32, maskwrite32 or blockwrite that covers the register updates or clears its entry;
  - `update_from_scratchpad` (UPDATE_REG, 48 per token, today targeting BD words such as 0x1D024) invalidates as an
    unknown-value write when its address matches.
- **m6.** G3 seed plumbing: say that in-block control packets override the overlay seed. The seed is the base, and
  the existing :726-740 map is laid on top. Otherwise the switch-disable and DMA-reset conversions could fold against
  the overlay value instead of the config's own write.
- **m7.** S2 says "run first on the serial per-batch path (parent §5)" (:301-302) but also "Serial span: not
  applicable" (:304). A merged epoch has no serial form. State what parent §5's "serial first" means for S2, or
  record the deviation.
- **m8.** The gate's item list (:61-66) omits K1 and S4:
  - K1 reorders serial transfers across tiles;
  - S4 adds a spare tree and an ordering constraint (arbiter class; `wormhole.py`).
  Name their hang classes, even if the answer is "none beyond the existing gates".
- **m9.** The scope table credits FG1b with covering data-path completion. FG1b is an order check. The data-path
  coverage for G1 is FG1 plus the precondition checker.
- **m10.** The landing rule's "both landed and not landed" should be stated per register as a value set: the value
  before the epoch, plus each pending write's value, with chain order where the trail is shared. Taken literally over
  subsets of pending writes it is exponential, and llama epochs hold thousands of payload words.
- **m11.** "The BD liveness counted per shim across the entry boundary" (scope table, V2 row) names no tool or owner.
  Say that it is part of V2's written argument or a named script.

---

## Per-focus answers

1. **Internal consistency.**
   - Rows 1, 2, 3, 6 and N1 match their designs, the order section and the falsifiers.
   - Inconsistencies:
     - FT4b vs the landing rule (I1);
     - S1's "epochs unchanged" vs `emitOne` (m4);
     - S2's serial step (m7);
     - the tool excludes MLIR yet takes the id source from it (I5);
     - G3's gate vs the token-less rule (C1).
2. **Can each falsifier go red?** Checked against the spec text and source, not run:
   - Yes: FT1, FT2, FT3 (in-chain, 0x4000 in the first group), FT4a, FG3, FG3b, FG3c, FG2r (no refusal today),
     FG4, FS1b (via `deliver.py`'s sequence comparison and ORDER check), FS2, FS3, FS4, FG1, FG1b, FH1.
   - FT4b: its stated expectation is wrong (I1).
   - FT5: needs the seed artifact (I5).
   - FG3d: yes, if the image diff exists.
   - FS1: red today only because the option is absent. Acceptable, but say so.
   - FK1: an identity check, not a planted red. Acceptable.
3. **The latent race.** It is physically real because MMIO and the stream are unordered. It does not follow from the
   landing rule as written, which calls the canonical placement green. See I1 for the rule split that makes FT4b
   honest.
4. **The G2 refusal site.** `AIEToConfiguration.cpp:841-845` exists and is reached for every ctrl-pkt config
   (`AIEExpandLoadPdi.cpp:209`). No shipped build would be refused: 0 `aie.shim_dma(` in 695 physical files, the
   llama arms and every lit test using control-packet output. It must cover every `ShimDMAOp` (I2).
5. **S1 (i)-(iii).** Each is necessary. Together they are not sufficient without same-trail delivery (I4).
6. **`sync_sat.py`.** It is buildable once C1, I1, I3 and I5 are fixed. The inputs that exist in the artifacts:
   - per-entry `npu_insts_full_elf_*.bin`;
   - `*.ctrlpkt.bin`;
   - `ctrl_pkt_overlay_config.json`: its `instance` order is the dispatch order, init then op0_RMSNorm_0 through
     op18_GEMV_321, 323 entries;
   - `cdo_*` and `*.pdi`.
   Missing: a CDO decoder, the seed artifact and an in-repo TXN decoder.
7. **Scope table.** It is honest, apart from m9 and m11. It should gain a row for the data-plane token-less push
   assumption (C1).
8. **First-run device safety.**
   - G3: design names missing (I6).
   - G2: FG2 has no named design. The refusal makes the offline gate sufficient for the payload hazard, so the
     first run is low-risk.
   - S1: behind a knob, rung 17 span. Fine once I4 is fixed.
   - G1: default off, and its checker carries the safety. Fine.
   - K1: no hang class stated (m8).
9. **Plan order.** It is right: the tool, then G3, then G2, G4, K1, then span, then G1. Add a tool-only checkpoint on
   the shipped arms before G3 (C1).
