# Independent review: delivery-cost probe campaign (design, before spec)

Reviewer: independent, read-only (2026-09-25). No device runs, no builds. Sources read: the cost-model spec
(`programming_examples/reconfiguration/docs/ctrl-mcast-cost-model-spec.md`, cited `spec:<line>`), rung 17 README
"Frozen latency protocol (A0)" and floor instrument (`r17:<line>`), rung 18 README (`r18:<line>`), rung 18 `test.cpp`,
rung 20 README correction and audit (`r20:<line>`), vault `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md` (`vault:<line>`).

## 0. Verdict in one paragraph

None of A, B or C alone. Recommended: **C' + A' + two targeted interactions** (not B's factorial).
- **C' (isolated unit costs, large doses, small n):** per-op-type issue cost and the per-drain round trip with no
  array payload, dosed in the hundreds to thousands so each effect is 10-100x the invocation noise. Cheap, clean,
  and it supplies the *prior* the in-situ campaign is tested against.
- **A' (in-situ dose-response on rung 18, one term at a time):** drains, redundant ops, sort-forced serial, each a
  wide-dose line; fitted slopes compared to C' (a transfer test, not a re-fit).
- **Two interactions only, each tied to a named mechanism:** (i) redundant ops *exposed* (before the first push) vs
  *in the shadow* (after the last push, before the syncs) -- a hinge titration that directly measures how much
  stream time the issue hides; (ii) chain order (heavy first vs last) x PAD (3 levels) -- the knee from issue-bound
  to byte-bound. These answer the only interaction question the paper needs ("does issue hide the words, and until
  when?"). B's drains x ops x order full factorial spends 2-4x on interactions nobody predicts.
- **Plus the floor, measured, on the same rung** (the largest bar in the waterfall, currently unmeasured on rung 18).
The paper figure this buys: a per-reconfiguration waterfall whose bars are measured unit costs x audited counts,
with the residual shown, and a roofline-style plot placing real workloads left of the knee -- which *explains* the A0
gate outcome (multicast removes bytes; the time is in the floor, the issue and the waits).

## 1. Which design, and what the figures are

### 1.1 Why not A, B or C as proposed
- **A alone:** k = 0,1,2,4,8 is the right shape for drains (~3 us/unit) but far too small for ops (~70-90 ns/op per
  the audit fit, `r20:442`): 8 ops = ~0.7 us, below the ~1 us detectable at z = 2.8 with n = 221 (`r17:` "Statistic",
  q10 sd 3.749 us). Doses must be scaled per term to the expected unit cost (section 2). A also leaves the interaction
  that the hypothesis *is* (H2, "words hidden under issue", `r20:439`) untested except by chain order.
- **B:** a full factorial estimates drains x ops and drains x order interactions that have no proposed mechanism; its
  one mechanistic interaction (ops hidden behind in-flight streams) is better measured as a titration (below), which
  gives a *location* (the hinge = stream time) rather than a sign. Drop the factorial.
- **C alone:** isolated costs may not transfer (the CP may pipeline differently when DMAs are busy; a sync's wait
  depends on what is outstanding). C is the prior; A' is the test that it transfers. This is exactly the structure a
  skeptical reviewer wants: *predict in situ from isolated units, then check*.

### 1.2 Noise budget is not the constraint; doses are
- Frozen instrument: W=20, I=30, q10, between-invocation sd 3.749 us; n = 221 for a 1 us single contrast
  (`r17:` "Statistic"). The brief's "20-30 invocations for ~1 us" is 1 SE, not detection at z = 2.8; correct this
  in the spec text.
- For a dose-response line the relevant precision is the slope SE = sigma * sqrt(2) / sqrt(n * sum (k - kbar)^2)
  (paired differences to k=0 within a repetition). With k = {0,1,2,4,8} (sum = 40) and n = 30: SE ~ 0.12 us/drain
  (vs ~3 us expected, 25x). With ops doses d = {0,64,128,256,512} and n = 30: SE ~ 2 ns/op (vs ~80 ns). So **n = 30
  per arm suffices for every line**; n = 221 is needed only for the single contrasts (chain order at PAD 0,
  held-out arm pairs). Device time for the whole campaign is hours, not days (rung 18 invocation ~2 s).
- Hard rule: every line's arms run in one interleaved, blocked-randomized campaign. Byte-identical ELFs read ~50 us
  apart across sessions (`spec:44-45`), so absolute levels (the floor especially) are session-bound; slopes are the
  transferable quantities.

### 1.3 Figures and tables that would carry the paper
- **Fig. 1 -- waterfall of one reconfiguration, measured units x audited counts.** Three stacked bars side by side:
  rung 18 shim-parallel off (115.4 us), column (113.4), span (104.7); a fourth for one llama 8-core configuration; a
  fifth (separate axis) serial off (832 us) vs sort-forced serial off vs serial column. Segments: (a) dispatch floor
  (host submit + CP start + completion; measured, 1.4 below), (b) CP issue by op type (blockwrite, address_patch,
  write32, maskwrite32, sync issue) = C'/A' unit cost x count from the audit, (c) drain waits = t_drain x drained
  epochs, (d) exposed words = max(0, critical-chain stream - its issue slack) from the hinge, (e) **residual =
  measured - sum, drawn explicitly with its CI**. A back-of-envelope with the audit's own numbers already shows the
  story: ~300-330 ops x ~80 ns = ~25 us, 3 drains x ~3 us = ~9 us, the busiest-shim epoch 1873 words (`r18:440`) at
  the exposed rate implied by rung 18's PAD axis (~1.6 KB/us per shim, `r18:394-402` with `r18:307-344`) = ~4.7 us,
  if exposed at all; the rest (~75 us) is floor. On rung 17 C=8 column the floor instrument measured data-only 67.5
  us of 116 us (`r17:` floor, full - data +49.96 us). Multicast shrinks only segment (d) (and a few BDs in (b)):
  that is the A0 result, explained.
- **Fig. 2 -- configuration roofline for in-band delivery** (the spec's positioning, `spec:324`). x: critical-chain
  words per epoch (or words per shim per configuration); y: floor-subtracted delivery time. Two ceilings: a flat
  issue ceiling (ops x t_op + drains x t_drain, computed per build) and a byte slope (words / BW_exposed); the knee is
  where streaming exceeds issue. Points: the PAD x chain-order arms (section 2.4), rung 17 arms, the 12 decode
  designs, llama configurations, and the incumbents (blockwrites/write32, whose own ceiling is CP register-write
  bandwidth -- the "Configuration Wall" regime, `spec:310-311`). Every real workload left of the knee = "multicast
  pays only right of the knee" becomes a predictive, falsifiable claim, and it names B's regime (large per-config
  deltas, `spec:177-179`).
- **Fig. 3 -- dose-response small multiples**, one panel per term (drains; redundant maskwrite32; redundant
  blockwrite+patch pairs; exposed vs shadowed ops showing the hinge at 2-3 PAD levels; serial transfers at fixed
  bytes), each with the C' isolated slope as a dashed reference line and a linearity check (residuals by dose).
- **Fig. 4 -- predicted vs measured, held out:** rung 17 arms, the A0 union per-class figures, llama L1/L2 tokens,
  per model form, identity line and the pre-registered margin band.
- **Table 1 -- unit costs** (t_op per type, t_drain in parallel and per serial transfer, BW_exposed per shim,
  floor), each with CI, source probe, isolated vs in situ.
- **Table 2 -- model comparison** (held-out error per form, `spec:217-219`).
- **Table 3 -- serial decomposition:** unsorted off / sorted off / sorted column / sorted span; the sort's share vs
  multicast's own share -- this closes the correction owed in `r18:470-483`, `r20:375-388`.

## 2. The four terms: manipulation, what is fixed, confound, doses

Every probe build must pass `deliver.py`, `reach.py`, `wormhole.py` and, before the device, an `artifact_diff.py`
(or TXN-level op diff) against its own k=0 build showing **only the intended ops changed** -- the probe's identity
claim is a measurement (memory: identity is a measurement; oracle = same build).

### 2.1 Drains (+k at fixed bytes, BDs, chains)
- **Manipulation:** split the enable epoch (rung 18 off: the 12-word middle epoch, 3 words per chain, `r18:440`;
  `spec:222-223`) into 1, 2, 4, 8 sub-epochs -> k = 0, 1, 3, 7. The audit says one sync per chain (`r20:432-433`), so
  the split *reorders* push and sync ops rather than adding any: the op multiset, BDs, chains and bytes are
  identical; only when the CP waits changes. Verify this on the TXN before running (if the split adds syncs, the dose
  is "drains + sync ops" and C' must supply t_sync to subtract).
- **More dose, second position:** also split the tail epoch (252 words, `r18:440`) -> k up to 14, and report the
  per-drain cost *separately* by position. A drain's wait includes the completion latency of what is outstanding;
  if the two positions disagree, the model needs t_drain(bytes outstanding), not a constant. This is the transfer
  check for the llama enable drains (290 per token, `r20:426-427`).
- **Confound to rule out:** lost overlap. The enable epoch's chains are 3 words, so predicted overlap loss ~0; a
  **held-out falsifier arm** splits the *config* epoch between the heavy chain and the rest, where the issue-order
  form predicts drain + lost overlap; it must be predicted, not fit.
- **Positive control:** C's isolated drain (tiny 1-BD chain, push + sync, k tiny chains) and, independently, the
  serial per-transfer cost at fixed bytes from 2.3 (2.90 us/transfer for serial off, `r18:462-463`). If t_drain
  (parallel) ~ t_transfer (serial) ~ ~3 us, one constant explains both schedules -- a strong, simple paper claim.

### 2.2 Issued ops by type (at fixed traffic)
- **Manipulation (in situ):** d redundant, idempotent ops, one type per line: (i) maskwrite32 re-writing the value
  it just wrote; (ii) blockwrite + address_patch pairs re-issuing an already-written, not-yet-pushed BD (same id,
  same content) or writing an unused shim BD slot. Doses d = 0, 64, 128, 256, 512 (d x ~80 ns = 0-40 us). Place the
  dose in the **prologue, before the first push**: exposed by construction, so the slope is t_op.
- **Hold fixed:** bytes, BDs pushed, chains, epochs, order of everything else.
- **Confounds:** (a) TXN size: every op also adds instruction bytes the CP fetches from DDR, so t_op includes fetch;
  separate "per op" from "per instruction word" in C' by dosing blockwrites of two payload lengths; (b) target:
  real ops target shim BD registers; dose the same targets (a write to a core tile crosses a different path); (c)
  idempotence must be checked on device by the correctness oracle (PASS) and offline by the op diff.
- **In C':** a runtime sequence with no chains, only d ops of one type (write32 to a scratch register, maskwrite32,
  blockwrite to an unused BD, address_patch), d up to ~4096; n = 20 is enough (effect hundreds of us). This gives
  per-type costs with no overlap question at all. sync cannot be dosed alone (it needs an outstanding task); it is
  measured only as part of a drain.
- **Interaction worth its cost:** the same ops placed **after the last push, before the syncs** (in the shadow of
  the streams). Prediction of the issue-order form (`spec:213-214`): flat until d x t_op exceeds the critical chain's
  slack, then slope t_op. The hinge location d* gives the critical chain's stream time directly (a per-word rate
  where it matters, in situ). Run at PAD = 0 and two larger PADs; d* must move with the heavy chain's words. This is
  the most informative single probe for H2 and is cheap (same knob, another insertion point).

### 2.3 The tile sort in serial delivery
- **Manipulation:** serial off with `AIESortControlPacketsByTile` forced (`IRTransforms.h:1203`, a knob that does not
  exist, `r18:482-483`). Rung 18 config_1: 287 -> 128 transfers at the same packets.
- **Hold fixed / verify offline:** the packet multiset and total words must be identical (sorting reorders packets
  and re-cuts BD boundaries); if header or padding words change, report the delta and subtract with BW_exposed.
- **Confound:** this is not a separate mechanism; it is the serial analog of term 1 (every serial transfer is a
  drained transfer, `spec:216`). It is the cleanest per-transfer cost at fixed bytes available (a 159-transfer dose,
  ~460 us predicted, `r18:478`). Present it that way. Per-transfer cost differs across arms (2.90 / 3.53 / 3.31 us,
  `r18:462`), so check whether cost per transfer depends on transfer size (a second dose: sort-forced + BD splitting
  to 200 transfers gives a 3-point line 128/200/287 at fixed bytes).
- **Arms:** unsorted off, sorted off, sorted column, sorted span (Table 3). Sorted off vs sorted column is
  multicast's own serial effect, currently unmeasured (`r20:384-385`).
- **Precondition:** no serial statistic is frozen (`r17:` "No serial A/A", `vault:201-202`). Run the serial A/A
  first (minutes) and freeze a serial statistic (trimmed mean, because serial sums, `spec:76`).
- **Decision is nearly free:** if the forced sort PASSes and is faster, sorting unconditionally is a one-line
  toolchain change; it corrects the serial incumbent, which matters for B's "serial-only" candidate (`spec:179`).

### 2.4 Words vs issue (heaviest chain last)
- **Manipulation:** permute chain issue order within the heavy epoch: heavy chain first (compiler default:
  group source first, then ascending columns, `spec:39-40`) vs last, fixed bytes, BDs, chains, epochs (`spec:223-224`).
- **Cannot be isolated at PAD 0 as proposed, only as a tiny contrast.** The heavy chain carries 1873 words
  (~4.7 us at the rung 18 exposed rate); moving it last exposes at most ~stream time minus the issue of the chains
  after it. Predicted effect is a few us -- a single contrast needing n >= 221, with the null ambiguous (hidden, or
  just small). Fix: **cross order x PAD (0, 4000, 16000)** so the heavy chain's stream spans below, near and far above
  the issue of the others. Prediction under "bytes hidden": the order effect is ~0 at PAD 0 and grows with PAD once
  the stream exceeds the slack; under "bytes exposed" it is ~ stream time at every PAD. This gives Fig. 2's knee and
  is a real falsifier. Pre-compute the predicted effect per PAD from C' + the hinge before running; set n from it.
- **Confounds:** wormhole safety can change with issue order (packet interleaving across shims); re-run
  `wormhole.py` on each permutation. Under multicast the pad rides the prefix once (`spec:51-52`, `r17:` positive
  control, ~1.2 us step at PAD 4000), so run order x PAD under **off** (per-core pad, bytes on every chain) and one
  column arm as a check.

## 3. What is missing for a publishable claim (ranked by value per device-hour)

1. **The floor on rung 18 (and an empty-sequence dispatch).** Highest value, lowest cost. Rung 18 times one
   `xrt::run` per configuration from the host (`18-reconfig-scaling/test.cpp:385-388`), so every figure includes host
   submit, CP start and completion. The `DATA=1` / `DATA_ENTRY=1` floor instrument exists on rung 17 (`r17:` floor);
   port it (or add a `_data`-only and an empty runtime sequence entry). Without it the waterfall's largest bar is an
   unexplained residual. Also time `_cfg` alone: it is the delivery-only measurement the model is about.
2. **C' isolated unit costs** (section 2.2): per op type, per instruction word, per tiny drain. Minutes of device
   time; makes every in-situ number a test instead of a fit.
3. **A direct, exposed per-word rate, and which resource sets it.** Single chain, nothing else to issue, COLS=1,
   PAD sweep; then the same words sent to 1 tile vs 4 tiles on one shim, off vs column. The record's numbers do not
   agree on the rate: rung 18's 4x4 PAD axis implies ~1.6 KB/us per shim at large PAD (`r18:394-402`), while the
   rung 17 positive control recovers ~1.2 us for ~6 KB (`r17:` positive control), several times faster -- consistent
   with the latter being hidden, but unmeasured. Whether the byte ceiling is the shim DMA, the stream, or per-tile
   control-packet ingestion decides whether multicast can *ever* pay (it relieves only the shim side). This is the
   missing roofline slope.
4. **The hinge titration and order x PAD** (2.2, 2.4): the mechanism evidence for H2.
5. **Held-out validation on real workloads, largely from existing data.** The A0 gate's per-class interval block
   (n = 221, frozen protocol) and llama L1/L2 are already measured; predict them from Table 1 with no fitting
   (Fig. 4). Only rung 17 arms need new runs. Llama tokens are one fused sequence per token (`spec:108`), so the
   per-dispatch floor does not apply there -- a real, useful test of the decomposition.
6. **Column scaling (COLS = 1, 2, 4, 8) under the frozen protocol.** CP issue is serial across shims (scales with
   total ops) while streams are per shim (scale with per-shim words); the ceilings move differently with COLS. The
   existing width data are smoke, offset-contaminated (`spec:47`). Moderate cost, strong figure.
7. **Incumbents on the same axes** (blockwrites, write32 re-measured frozen, `spec:124-125`): places the paper against
   "The Configuration Wall" and "Unlocking the AMD NPU" on one plot. Cheap if bundled with item 6.
8. **Device-side timestamps** (AIE trace on shim MM2S task start/finish, or a CP timestamp if exposed). Would make
   the decomposition direct rather than by subtraction; but trace uses a shim channel and packet rules against the
   4-rules-per-port budget and may perturb delivery. Only if cheap to try; not on the critical path.

**Drop:** B's full factorial; per-type op lines in situ beyond one or two types (do types in C'); dose k beyond 7-14
for drains; span routing-churn and flat-grouping probes (those are fixes, `vault:224-227`, not unit-cost probes; test
them as held-out predictions after the fix); rung 19 as a fit anchor (keep as hypothesis generator, `spec:287-288`).

## 4. Pre-registration

- **Statistic.** Shim-parallel: q10 (frozen, `r17:` "Statistic"), median reported beside it. Serial: freeze from a
  serial A/A first; trimmed mean preferred because the serial model sums (`spec:76`). **Additivity check:** a
  waterfall adds quantile differences only if the arms differ by a shift; pre-register a shift test (paired QQ of an
  arm vs its k=0 over the 240 per-reconfiguration samples) and, if it fails, draw the waterfall in the trimmed mean
  and report q10 as the fit statistic.
- **n.** Dose-response lines: n = 30 paired repetitions per arm, blocked-randomized, all arms of a line in one
  campaign (slope SEs in 1.2). Single contrasts (order at PAD 0, held-out pairs): n = 221. C': n = 20 per dose.
  Positive control (the rung 17/19 PAD step, `r17:`) re-run at the start of each campaign and recovered within 2 SE,
  per `spec:81-91`; failure stops the campaign.
- **Model forms, compared on held-out error only** (not in-sample fit):
  (M0) floor + total bytes; (M1) floor + drains; (M2) floor + a x ops + b x drains (additive, words ignored);
  (M3) M2 + c x critical-path words; (M4) the issue-order max form (`spec:213-214`), with t_op and t_drain fixed
  from C' (zero free parameters beyond BW_exposed), and (M4') the same with free parameters. M4 with C'-fixed units
  predicting in situ within margin is the strongest claim available; M4' winning while M4 fails means the units do not
  transfer, which is itself reported. Hinge vs linear for the shadow line by held-out d.
- **Decision rules to builds** (token denominators as in A0; per-configuration counts from the audit, `r20:394-405`):
  - **Enable-drain merge** (`r20:426-427`, 290 drains/token): build if predicted token saving lower bound
    (t_drain_lo x 290) >= 0.5% of the shim-parallel token (~0.53 ms, i.e. t_drain_lo >= ~1.8 us). Span's unforced
    drain (+193/token) under the same rule, conditional on its deadlock proof.
  - **Op cuts** (repeated maskwrite, 26 ops per 8-core config; one sync per chain): build if (t_op_lo x ops removed
    per token) >= 0.5% of the token; with ~80 ns and ~8.4k maskwrites/token (26 x 322) that is ~0.7 ms, so this is
    decidable from C' alone before the in-situ lines.
  - **Span fixes / multicast work:** only if the order x PAD line shows bytes exposed at the byte volumes decode
    actually has (Fig. 2: a real workload right of the knee). If every real workload is left of the knee, multicast
    work stops and B is re-scoped to byte-bound workloads.
  - **Tile sort in serial:** ship unconditionally if forced-sort serial PASSes and is faster (sign on n = 30).
  - **On-device lock-sequenced delivery pipeline** (`vault:227`): justified only if (drains + sync-issue + op issue)
    >= a pre-registered share (e.g. 30%) of floor-subtracted delivery on the real workloads *and* the floor is not the
    dominant term of the token-level cost; if the floor dominates, the pipeline targets the wrong term and dispatch
    batching comes first.
  - Pre-register the 0.5% threshold for compiler-only changes and keep 2% (the A0 gate, `spec:136`) for large builds;
    the user sets both.

## 5. Risks to transfer

- **The floor does not transfer.** Rung 18 pays a host dispatch per configuration (`test.cpp:385-388`); decode runs
  a fused sequence per token (`spec:108`). Rung 18's floor must never enter a per-token prediction; the llama tokens are
  the test of whether the non-floor terms transfer.
- **Session offsets and DVFS.** Default power mode, clock not pinned (`r17:` protocol); byte-identical ELFs read ~50
  us apart across sessions (`spec:44-45`). CP-cycle unit costs (ns/op) may scale with the CP clock under a heavier
  real load. Replicate C' in two sessions and under the llama's load (interleaved with a llama invocation) and report
  the spread; claim slopes, not absolute levels.
- **Drain position dependence.** The enable epoch's 3-word chains are the gentlest case; real drains wait on
  heavier outstanding work. Mitigated by the two-position drain line (2.1).
- **Homogeneous rung 18.** Every core identical, all 8 columns carry cores; llama places cores in columns 0-1 with 8
  data shims (`r20:407-408`). Per-shim issue and critical-chain structure differ; validate on llama and the decode
  union, not only rung 17.
- **Trivial compute.** No overlap of delivery with compute exists on rung 18; if any real sequence issues the next
  configuration's BDs while compute runs, part of the issue is hidden there too. Check the decode sequence's op order.
- **Probe artifacts.** Redundant ops may be coalesced or behave differently from real ops (target, posted vs
  non-posted path); issue-order permutations can change wormhole safety; the tile-sort knob may change more than
  order. Each probe gets an op-level diff against its own k=0 build, a wormhole re-check and a device PASS; one
  re-run per failed arm; `xrt-smi validate` around each batch; never truncate device commands (`spec:328-333`).
- **Multiple comparisons.** Many lines and contrasts; pre-register which contrasts are confirmatory (the unit costs,
  the hinge, order x PAD, the held-out predictions) and label the rest exploratory.
