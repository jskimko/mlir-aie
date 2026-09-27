# Spot-check: round-4 review fixes in ctrl-delivery-cleanup-spec.md (commit e8e0fe47a)

Read-only, no builds/device/subagents. Verified against review r4 (I1-I4, m1-m13) and against source.

## Finding verdicts

- **I1** (false "no shipped host write targets a payload register" claim) — ADDRESSED. Claim removed; new
  "Host/payload overlap report" (:126-136) lists per-arm host/payload address overlaps, names the llama Softmax
  RTP locks (0x21F040/0x21F050) as a live FT4b-x instance scoped in writing, and requires G1/V2 to argue the slack
  (:135-136). Scope-table row added (:197). G4's agent-idle rule now lists the host as a lock writer via "the
  overlap report" (:346). G1's precondition text states the host-written-lock root is valid only if the write
  follows the delivery epochs, else unprovable (:478-482). New falsifier FT7 added (:582).
- **I2** (G2 refusal covers only one config->control-packet path) — ADDRESSED. Refusal moved to
  `AIELegalizeControlPacket`, cited as shared by both the ctrl-pkt expand pipeline and `--get-ctrlpkt`'s
  `getControlPacketPipeline` (:307-318). FG2r updated to "any `ShimDMAOp`... through either... entry point" (:588),
  fixing m4 too.
- **I3** (no host can drive G3's three-entry case) — ADDRESSED. G3's device-state section now specifies a rung 20
  host mode `--entries A,B,A` over the union ELF, budgeted in Plan 1a, pair named from `input_physical.mlir`
  showing South7 set/untouched/re-used (:282-291). Plan 1a order section includes the host mode (:536-537).
- **I4** (CDO/LOAD_PDI reset model wrong for masked writes, would hide G3's stale bits) — ADDRESSED. LOAD_PDI now
  applies CDO records over the current image under their mask; unwritten registers default to aie-rt DEFVAL
  (labelled assumption); both "CDO over current" and "DEFVAL, then CDO" firmware models are evaluated, with G3's
  image diff explicitly read under "CDO over current" — the model that preserves stale bits (:121-125, :153-159).
  FT5 compares under the record's mask (:580); FT6 expects (mask 0xC00, value 0x400) (:581).
- **m1-m13** — all ADDRESSED, each matching its round-4 disposition-table entry and cited spec text:
  m1 PDI-set-from-TXN (:81-84), m2 rung order input (:78-80), m3 MM2S0 queue-coupling rule + FT8 (:108-112, :583),
  m4 FG2r "any ShimDMAOp" (:588), m5 ps0-before-parallel for G2/G3/G4 (:212-213, :282), m6 escape clause deleted,
  cross-command ordering stated as assumption (:143-148, confirmed no orphan "shown to have landed first" text
  remains), m7 seed file writer/location/absence-before-G3 (:88-91), m8 controller-id flag stated (:164-171),
  m9 G1 host-lock-root wording (:478-482), m10 elision as post-rewrite block walk (:325-326), m11 (iv) kept, merge
  count reported first (:380-382), m12 "of cols 0-1" (:367), m13 S3 named arbiter class in gate preamble (:70).

## Source citations re-verified

All correct against current tree:
- `AIETxnToControlPacket.cpp:147-175` — exactly the `AIELegalizeControlPacketPass` struct.
- `IRTransforms.h:1196-1199` — the `if (ctrlPkt && !resetFree)` block adding `createAIELegalizeControlPacketPass()`.
- `IRTransforms.h:1326-1339` — `getControlPacketPipeline`: transaction -> `AIETxnToControlPacket` ->
  `AIELegalizeControlPacket`, matches exactly.
- `aiecc.cpp:1573` — the `getControlPacketPipeline(...)` call site under `--get-ctrlpkt`.
- `AIETargetModel.cpp:116-150` — `getTileToControllerIdMap`, `rows() <= 6` vs sequential-assignment branches.
- `AIEPasses.td:567` — `column-wise-unique-ids` option, default `"true"`.
- `AIEDmaToNpu.cpp:175-199` — the `controller_id` attr preference with fallback to the deterministic map.
- `20-decode-union/test.cpp:4` (one class per invocation) and `:28` (`--entry C` usage) — both match.

## New problems introduced

None that undermine the fixes. One cosmetic gap: new falsifiers FT7 (:582) and FT8 (:583) are not cross-referenced
inline from their home paragraphs ("Host/payload overlap report" :126-136, and the token-layer MM2S0 rule
:108-112) or from the Step-1 bulleted falsifier list (:173-184), unlike FT1-FT4b/FT5. This matches a pre-existing
gap (FT6 has the same lack of inline reference since round 3) rather than a new inconsistency — not blocking.

## Verdict: ready for plans
