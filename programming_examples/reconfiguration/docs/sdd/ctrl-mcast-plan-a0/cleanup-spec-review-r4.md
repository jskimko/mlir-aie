# Review round 4: ctrl-delivery-cleanup-spec.md (commit e78679945)

Independent review, 2026-09-25. It was read-only: no builds, no device runs, no subagents, and no edits except this
file. Source paths are relative to `mlir-aie/`. Spec line numbers refer to
`programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md` at e78679945. I used these artifacts:
- `tmp/llama_run/build_elf/ctrlpkt_parallel{,_span}/` and `ctrlpkt/fused_op_fused.mlir.d/`, decoded with
  `tmp/audit/cov/txn.py`. This includes the CDO words of `cdo_ctrl_pkt_overlay/*_init.bin` and `cdo_main/`.
- `18-reconfig-scaling/pr_{off_ps0,span_ps1}` and `17-whole-array-matmul/b0_r17_c2_span_ps1`.
- `20-decode-union/{build_single,u_*}`.

**Verdict: needs another revision.** The revision is short and targeted. Nothing is Critical, and round 3's
dispositions are carried out in the text. Four Important findings change what gets built:
- **I1.** The host-MMIO rule's claim about shipped arms is false. The register layer cannot see the counterexample.
- **I2.** The G2 refusal sits on one of two paths that turn a config into control packets.
- **I3.** No existing host can run G3's three-entry device case.
- **I4.** The LOAD_PDI model ("image reset to the PDI's CDO") does not match the overlay CDO, which uses a masked
  write. It would also erase the stale bits that G3's image diff must list.

None of these requires rethinking a design. A focused check of the four fixes is enough; the whole document does not
need another review.

---

## Per-item check of the round-3 dispositions

| r3 | disposition in the text | checked against | result |
|---|---|---|---|
| C1 token-less rule | :93-100, scope row :162, FT1b :517, checkpoint :151-152 | llama `op0_RMSNorm_0` and `op1_GEMV_1` TXN: data pushes `W 0x1d21c=0x0` and `W 0x1d214=0x1` are token-less; control chains are all token-issuing (`0x80000000`) and awaited | fixed. FT1b can go red: no shipped control push is token-less, so a planted one is distinguishable. See m3 for a queue-coupling gap in the assumption |
| I1 landing rule split | :111-125, FT4b-x/-s :146-150, :522-523 | the text; llama TXN (maskwrite right before its push; all pushes of an epoch before its syncs) | the split is made, and FT4b-x/FT4b-s now match the two rules. The claim that justifies the MMIO rule's harmlessness is false (**I1**). The escape clause is undefined (m6) |
| I2 refuse every ShimDMAOp; payload task-queue writes; FT1c | :88-91, :266-272, :518 | `AIERT.cpp:608-647` (token at :641), :1152-1170; `AIEToConfiguration.cpp:841-866` | the refusal is widened in G2's text. FG2r still says "token-issuing" (m4). The refusal site misses the `--get-ctrlpkt` path (**I2**) |
| I3 push-to-sync interval | :129-136 | `xaie2pgbl_params.h:18677-18680` | fixed |
| I4 S1 condition (iv) | :325-331, FS1b :535 | `AIECtrlPacketToDma.cpp:642-663` (`decodePinnedRoutes` in `treeOf`), `deliver.py:96-106` | fixed. It is stricter than needed for non-member tiles (m11) |
| I5 tool inputs | :72-84, :133-136, FT5/FT6 :524-525 | artifacts on disk; `AIEDmaToNpu.cpp:163-207`; `AIETargetModel.cpp:116-150` | mostly fixed. The CDO semantics are wrong (**I4**). The PDI set does not match the shipped builds (m1). The rung 17-20 order input is not an artifact (m2). The seed-file timing is unstated (m7) |
| I6 G3 first-run designs | :245-250, :172-180 | rung 18 `pr_off_ps0` shim-0 connects, rung 20 host `--entry`, rung 17 C=2 span TXN | the single-entry case is feasible: all 291 rung 17 and 9 rung 18 physical files have `DMA : 1, North : 7`, and rung 17 has one entry. The three-entry case has no host (**I3**) |
| m1-m11 | :104-109, :348, :213-218, :336-337, :277-283, :219-221, :369-371, :66-69, :161, :122-124, :164 | text and source | all carried out. m1's "compared in full" relies on an unstated initial value for bits 15:13 (covered by **I4**'s DEFVAL fix) |

**Citations re-verified correct:**
- `AIEToConfiguration.cpp`: :714-740 seed loop, :804, :841-866, :896, :928.
- `AIERT.cpp`: :608-647, :641, :681-711 (initLocks resets every core tile's 16 locks), :877-895, :1042-1101 (the DMA
  reset walks only `MemOp`/`MemTileDMAOp`, never a shim, so the claim "payload never writes 0x1D200-0x1D21C"
  holds).
- `AIEDmaToNpu.cpp`: :163-207, :187-199, :200-201.
- `TxnEncoding.h`: :151-161.
- `AIEExpandLoadPdi.cpp`: :155-158, :205-211.
- `AIECtrlPacketToDma.cpp`: :601-605, :642-663, :704-733, :735-748.
- `xaie2pgbl_params.h`: :19156 (Mux_Config: South3 = 0xC00, South7 = 0xC000).

**Inventory, designs, plan order, falsifiers, verification and gate scope.** I cross-read them.
- Rows 1, 2, 3, 6 and N1 agree with S1, S2, G1, G2, G3 and the plan order.
- Every design falsifier (FG3-FG3d, FG2r, FG2, FG4, FK1, FS1-FS4, FG1, FG1b, FH1) appears in the table.
- The tool falsifiers FT1-FT6 are all budgeted in Plan 1a.
- The gate preamble names every item's hang class except S3's (m13).
- The only cross-section inconsistencies found are FG2r against G2 (m4), and "rungs 15-18 alternate" against the
  shipped artifacts (m1).

---

## Critical

None.

---

## Important

### I1. "No shipped host write targets a register a payload writes" is false: llama's Softmax RTP handshake host-writes core lock registers that the config payload also writes. The register layer is scoped so that the tool cannot see it.
**Evidence.**
- The spec says (:119-121): "shipped arms are unaffected, since no shipped host write targets a register a payload
  writes (host: shim BDs, queues, channel ctrl; payload: mux, demux, switch registers)".
- Host writes by (row, offset), over every llama entry, in `ctrlpkt_parallel`, `ctrlpkt_parallel_span` and
  `ctrlpkt`:
  - besides shim `0x1D000` BDs and `0x1D200-0x1D21C`, there are **row-2 write32s to `0x1400` (16 per token) and to
    `0x1F040`/`0x1F050` (32 per token)**;
  - these are in `op9_Softmax_*`. In `op9_Softmax_9` they are ops 50, 52 and 53, after the enable epoch's sync (op 49)
    and before the output sync (op 61);
  - `0x1F040` and `0x1F050` are core-tile locks 4 and 5, and `0x1400` is data memory: this is the RTP handshake.
- The config payload writes the same register. `ctrlpkt_expanded_seq_main_op9_Softmax_9.mlir` has
  `aiex.control_packet {address = 2224192 (0x21F040), data = 0}` and then `data = 2`: initLocks' zero-then-init
  (`AIERT.cpp:681-711`).
- By the spec's own MMIO rule (:117-119), the host lock set is therefore not ordered after the payload's lock
  zero/init, which was issued in an earlier epoch of the same entry. That is the FT4b-x race class in shipped code.
  If the init lands after the host's set, the core waits on its RTP lock forever and the output sync hangs. This is a
  data-path hang the scope table does not list.
- `sync_sat.py` stays green only because its register layer (:108-109) covers shim mux/demux/DMA ctrl/queue and
  overlay switch registers, not locks or data memory. So the Plan 1a checkpoint would be green for the wrong reason.
- The spec's own falsifier FT4b-x calls this pattern a latent race. The shipped instance goes unrecorded.
- Items that shrink the slack between the config drain and these host writes are exposed to the same class without
  a gate:
  - G1 removes the enable epoch, which today adds a second host round trip before the RTP writes;
  - V2 changes entry boundaries.

**Fix.**
- Replace the claim with a check. Beyond the register layer, the tool lists every address that is written both by a
  host write32/maskwrite32/blockwrite and by a payload write in an earlier epoch of the same entry, on every arm. The
  per-arm list is recorded at the Plan 1a checkpoint.
- The llama Softmax RTP locks are recorded as a known instance of the FT4b-x class. Either scope them in writing
  (the stream-landing assumption plus the enable epoch's extra drain) or give them a red. They must not pass silently.
- Add the class to the scope table: "host MMIO vs payload on registers outside the register layer (locks, data
  memory)". Name G1 as an item that changes its slack, so G1's pre-device argument must address it.
- Check rungs 17-20 in the same pass.

### I2. The G2 refusal is placed on only one of the two config-to-control-packet paths
**Evidence.**
- The refusal is at `generateAndInsertConfigOps` "for control-packet output" (:266-270). It is reached with
  `outputType == ControlPacket` only from `AIEExpandLoadPdi.cpp:205-211`.
- `aiecc --get-ctrlpkt` uses `getControlPacketPipeline` (`tools/aiecc/IRTransforms.h:1328-1339`,
  `aiecc.cpp:1573`). That pipeline runs `convert-aie-to-transaction`, i.e. `generateAndInsertConfigOps` with
  **Transaction** output, then `AIETxnToControlPacket` and `AIELegalizeControlPacket`.
- A `ShimDMAOp` in a device compiled this way becomes payload writes to the shim BD, channel ctrl and task-queue
  registers without passing the refusal.
- The path is used by `test/npu-xrt/ctrl_packet_reconfig{,_1x4_cores,_4x1_cores,_elf}` and
  `add_one_ctrl_packet_col_overlay`. None of them has an `aie.shim_dma` today, so nothing shipped is exposed.
- G2's elision, though, applies in `AIEDmaToNpu` to every build. So "this makes the field's only other writer
  unreachable, so no tool proof is needed" (:270) is not true of the compiler as a whole.

**Fix.** Refuse at a site both paths share. The best place is `AIELegalizeControlPacket`: it is added by both
pipelines (`IRTransforms.h:1198-1199` and :1338). It refuses any control packet whose address is a shim DMA BD,
channel ctrl or task-queue register (shim tile, `0x1D000-0x1D21C`). Those are also the registers the host writes,
which closes the MMIO-vs-payload conflict on them structurally. Alternatively, refuse in both
`generateAndInsertConfigOps` callers. FG2r's lit test covers both entry points.

### I3. G3's three-entry device case cannot be run by any existing host
**Evidence.**
- The case (:247-249) is: entry (1) sets 0x4400; entry (2) uses neither MM2S1 nor data on MM2S0 on that shim;
  entry (3) is entry 1 again. It is to be built "from two rung 18 configs or rung 20 `single` classes".
- Rung 18: in `pr_off_ps0/.../input_physical.mlir`, every one of `config_1..8` has the same shim-0 mux:
  `DMA:0->North:3`, `DMA:1->North:7`, `North:2->DMA:0`. No shipped rung 18 pair provides entry (2).
- Rung 20: the host runs one class per process (`20-decode-union/test.cpp:4, 28`, `--entry C`). The `build_single`
  classes are separate ELFs, each with its own `main:init`. A sequence A, B, A inside one hardware context is not
  something the host can issue. The union ELF (`u_*`) holds every class, but the host still dispatches one.
- Parent §5 says "an arm whose host cannot drive it is not done until the host can". This case is the only device
  evidence for the device-state change G3 makes (stale South7 bits persisting).

**Fix.** Budget the host work in Plan 1a, before G3's device step. Two options:
- a rung 20 host mode `--entries A,B,A` over the union ELF, keeping the per-dispatch `--timeout`; or
- a rung 18 `gen.py` variant with heterogeneous configs (one config without the MM2S1 leg).

Name the chosen pair from the built `input_physical.mlir`. The pair must show the South7 bit set in (1), untouched
in (2), and re-used in (3).

### I4. The CDO/LOAD_PDI model is wrong for the overlay's masked Mux_Config write, and a reset model would hide G3's stale bits
**Evidence.**
- `cdo_ctrl_pkt_overlay/ctrl_pkt_overlay_aie_cdo_init.bin`, and the same in `cdo_main/`, writes every shim's
  Mux_Config as a **CDO mask write**. The record is command `0x40107`: address `0x0,0x?01F000`, mask `0xC00`,
  value `0x400`. It sets only the South3 field (`xaie2pgbl_params.h:19156-19174`) and leaves South7 (`0xC000`) as it
  was.
- The spec says (:127-128) that with LOAD_PDI "applied", the "image [is] reset to that PDI's decoded CDO". For a
  masked write this is undefined. Read as "reset to zero, then apply the CDO", it clears South7 on every
  `main:init`. The stale `0x4400 -> 0x4000` persistence across tokens that G3's image diff (:239-240, FG3d) must
  list would then disappear from the model.
- FT6 (:525) asks the decoder to "recover the overlay's 0x400 Mux_Config word". What the CDO holds is a (mask,
  value) pair, not a word.
- FT5 compares the decoded seed with `ctrl_pkt_overlay_seed.json`, whose value is the full word 0x400 folded from 0.
  That comparison must be made under the CDO's mask.
- Registers that no PDI writes (for example Controller_ID bits 15:13, which the host never writes, while :106 says
  the tool compares 15:8 in full) have no stated initial value.

**Fix.**
- A LOAD_PDI applies the CDO's records over the current image: masked records apply their mask, full records the
  whole word.
- Registers written by no decoded record start at aie-rt's DEFVAL. This is labelled an assumption.
- Whether firmware resets the partition on a (non-repeated) LOAD_PDI is unverified. Evaluate both models:
  "CDO over current" and "DEFVAL, then CDO". This goes alongside the existing applied/skipped pair.
- FT6: the decoder recovers (mask 0xC00, value 0x400) on every shim. FT5: compare under the CDO mask.

---

## Minor

- **m1. PDI set.**
  - In llama and in rung 18 `pr_span_ps1`, the config JSON `PDIs` list holds only `main.pdi` and
    `ctrl_pkt_overlay.pdi`.
  - The only LOAD_PDI in either TXN is `main:init`'s: id 21 in llama, id 10 in rung 18; rung 17 `b0_r17_c2_span_ps1`
    uses id 3.
  - So "rungs 15-18 alternate `ctrl_pkt_overlay.pdi` and `ctrl_pkt_overlay_copy.pdi`" (:79-80), and G3's "rung
    15-18 builds, whose per-config LOAD_PDI …" (:200-201), do not describe the shipped rung 18 arms.
  - Fix: take the PDI set from the LOAD_PDI ids in the TXN, resolved through `PDIs`, and fail loudly on an
    unresolved id. Name which builds actually alternate.
- **m2. Runlist order for rungs 17-20.** "the order the host program issues" (:77) is not an artifact. Rung 17 and
  rung 18 also have `ctrl_pkt_overlay_config.json` (rung 18: `init, config_1..8`). The hosts cycle entries by
  argument: rung 18 `N` and iterations, rung 20 one `--entry`. State the order input per rung as the JSON instance
  list plus the host's cycling rule, as a tool argument.
- **m3. Queue coupling in the data-plane assumption.**
  - Control and data share the MM2S0 queue. In llama `op0_RMSNorm_0`, the data push `W 0x1d214=0x1` (BD 1,
    token-less) precedes the teardown push `W 0x1d214=0x80000000` on the same queue. Rung 17 C=2 span is the same.
  - The control sync therefore depends on the data BD completing. The assumption (:97-98) only says data completes
    "by the entry's awaited output". That holds today, because the teardown sync follows the output sync.
  - Add a token-layer rule: a control push queued behind a token-less data push on the same queue is RED unless its
    sync follows the entry's awaited output. This matters for V2.
- **m4.** FG2r (:530) says "a token-issuing `ShimDMAOp`". The refusal (:266-268) is on every `ShimDMAOp`. Make FG2r
  "any `ShimDMAOp`", on both entry points (I2).
- **m5. Serial first.** Parent §5 says "runs use the serial per-batch path first". G3's device list (:245-250), and
  G2's and G4's first runs, do not say to run the ps0 arm of the chosen design first. S2 records a deviation, which
  implies the rule applies elsewhere. State it.
- **m6. MMIO rule wording.**
  - "unless a later payload of the same (shim, trail) is shown to have landed first" (:118-119): no stated rule can
    show a payload landing before an MMIO write, so the clause never applies. Delete it, or define what shows it.
  - Also state whether entry k's payload writes are ordered before entry k+1's host MMIO. The rule is scoped to
    "the entry", and the cross-command case is otherwise open.
- **m7. Seed file.**
  - Name the writer (a pass option on `aie-expand-load-pdi`, or aiecc) and the location (the `.prj` dir).
  - The Plan 1a checkpoint runs before G3, when no seed file exists. Say that the tool treats the file as absent
    there, and that FT5 applies to post-G3 builds.
- **m8. Controller-id re-derivation.**
  - `getTileToControllerIdMap` depends on `columnWiseUniqueIDs` and on `rows() <= 6` (`AIETargetModel.cpp:116-150`).
  - The host maskwrite prefers the tile's `controller_id` attribute (`AIEDmaToNpu.cpp:175-186`). That attribute is
    stamped by `AIEAssignTileCtrlIDs`, whose `column-wise-unique-ids` option can be false.
  - State the flag the tool uses. The cross-check against the maskwrites will catch a mismatch, but a red there
    should be diagnosable.
- **m9. G1 root set.** The precondition's roots are shim MM2S legs (:421-422). A gating acquire released by a host
  write32 to a lock (llama Softmax locks 4/5, I1) is neither accepted nor excluded. Say that such a core is either
  unprovable, so it keeps its epoch (16 llama configs per token), or has a valid root only when the write follows the
  delivery epochs.
- **m10.** G2's elision "in AIEDmaToNpu (where the maskwrites are created)": the maskwrites are created inside
  DialectConversion patterns, which guarantee no visit order. Implement the elision as a walk over each lowered
  straight-line block after the rewrite.
- **m11.** S1 (iv) (:325-326) requires *every* tile in c's chain to share a trail with c's prefix tree. Only prefix
  members have a prefix-before-residual obligation. As written, the condition is safe but may block merges. The
  plan should report the predicted merge count per arm (rung 17 C=2 span, llama span) before implementing.
- **m12.** S1 "Today" (:317-319) says "epoch 0 holds col 0's prefix alone". On llama span, epoch 0 also holds the
  chains of cols 2-7 (`0,2..7 | 0,1 | …`). On rung 17 C=2 span, epoch 0 is col 0 alone and the post-prefix epoch
  holds all 8 columns (decoded TXN). Say "of cols 0-1".
- **m13.** The gate preamble (:61-69) names the hang classes of every item but S3. S3 becomes a design only after
  investigation, and its rerouting is arbiter class (`wormhole.py`). Name it.

---

## Per-focus answers

1. **Consistency across the document.**
   - Inventory, designs, plan order, falsifiers, verification and gate scope agree, except m4 (FG2r) and m1
     (PDI alternation).
   - The plan order is right. Plan 1a needs two more line items: the host mode (I3) and the shared-address report
     (I1).
2. **The control-scoped token rule and the data-plane assumption.**
   - The rule is stated where the token layer and the scope table can see it.
   - Two items silently depend on the data plane:
     - control syncs queued behind data BDs on MM2S0 (m3);
     - the host-MMIO-vs-payload race on locks and data memory, which is a data-path hang outside the register layer
       (I1). G1 changes its slack.
   - G4's agent analysis should also list host lock writes as writers (I1's list feeds it).
3. **Split landing rule, FT4b-x and FT4b-s.**
   - The verdicts follow from the rules as now stated: FT4b-x is RED only by the MMIO rule, and FT4b-s is RED by the
     interval check.
   - The rule's justification is false for shipped code (I1), and its escape clause is empty (m6).
4. **The new tool pieces.**
   - TXN decoder: exists (`tmp/audit/cov/txn.py`) and fails loudly on unknown opcodes.
   - CDO decoder: buildable. The records are v2: `0x30108` write, `0x40107` mask write. Its model and unit test must
     handle masks (I4).
   - Seed JSON: consistent once m7 is settled.
   - Controller-id re-derivation: consistent with `AIEDmaToNpu.cpp:187-199` (m8).
   - The PDI list and order inputs need m1 and m2.
5. **S1's four conditions.** Each is necessary, and together they are sufficient under the stream-order rule. (iv)
   is stricter than necessary (m11).
6. **G2 refusal of every config ShimDMAOp.** It refuses no shipped or test build: no lit test that runs a ctrl-pkt
   pipeline, and no reconfiguration physical file, has `aie.shim_dma`. It misses the `--get-ctrlpkt` path (I2).
7. **First-run designs.**
   - G3 single entry: feasible on rung 17 (one entry, `DMA:1->North:7` present).
   - G3 three-entry case: no host (I3).
   - Shared channel: rung 20 GEMV, feasible via `--entry`.
   - The serial arm first is not stated (m5).
   - S1 (rung 17 span), G1 (default off) and K1 are fine.
8. **Ready for plans?** Not yet. Revise I1-I4 (each a local text change plus a Plan 1a line item) and m1-m7, then
   check those spots only.
