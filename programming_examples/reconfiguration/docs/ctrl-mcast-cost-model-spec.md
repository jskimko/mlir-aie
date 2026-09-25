<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# A cost model of in-band control-multicast delivery (research sub-project A, design spec)

**Status (2026-09-25).** A0 executed. The pre-registered gate reads `does_not_pay lo=0.0012 hi=0.0040`: control
multicast does not pay on decode in shim-parallel delivery (column against shim-parallel off, 178 configurations per
token), and B and C go to the user for re-scoping before A1. The gate ran at n = 221 per arm, the frozen instrument's
power n (n_A1), not n from the largest per-arm median sd (`power_n(80.4, 1)`, ~101k invocations per arm) (execution
ruling 12; at an upper bound of 0.40% a larger n only narrows the interval). The serial off-against-multicast contrasts
recorded beside the gate are confounded with the tile sort (serial off is the only unsorted arm); see the
corrections in the rung 18 and rung 20 READMEs. Results: `../20-decode-union/README.md`, "The A0 gate on decode";
the frozen protocol is in `../17-whole-array-matmul/README.md`, "Frozen latency protocol (A0)".

**Status.** Decided design, 2026-09-24 (user). It builds on `xcol-multicast-spec.md`, which stays the authority for the
switch budgets (§1), the constraints every step honours (§5) and the falsifier discipline (§6), and on
`xcol-multicast-groups-spec.md` for the multicast groups it measures. The design was revised through 26 rounds of
converging independent review, each finding checked against the record; the last round found no decision-level
issue. The vault record, including the review's findings and dispositions, is `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md`.

**Research sequence (user, 2026-09-24): A, then B, then C.**
- **A** (this spec): a measured, validated cost model of in-band control-multicast delivery.
- **B**: a regime where reconfiguration binds (decode), with real time saved against what is delivered today.
- **C**: automatic choice of multicast sets (groups, nets, source shims), using A's model as its objective.

**Ordering.** A0 decides whether A1 proceeds as specified or A, B and C are re-scoped with the user. It does not change
A1's space. A's measurements come before B's demonstration.

## Facts the design rests on (measured, re-checked)
- **Critical path.** Per-epoch busiest-shim bytes are flat across group widths at C=8: 2424-2448 words for column,
  w2, g3 and span, while total bytes differ by 4.7-14.6 KB. This is why widths never resolved, and why column equals
  span (118.5 vs 117.5 us).
- **Confounded drain contrasts.** The two recorded "drain" contrasts both moved critical-path bytes too:
  g3_ps1 vs d_g3_ps1 (1224 words) and d_g4 vs d3_g4 (471 words).
- **Issue order.** A shim-parallel epoch's chains are issued serially by the command processor: one blockwrite plus
  one address patch per BD, then a push. Each chain is awaited by its own sync. Per arm at C=8 that is 1-8 chains and
  1-56 BDs per epoch (54-128 BDs per arm). Issue order is fixed by the compiler (group source first, then
  ascending columns); no knob permutes it.
- **Noise.**
  - It is per invocation: arms in one repetition are uncorrelated (median r -0.04).
  - An invocation takes under a second.
  - A protocol or warm-up offset of 33-48 us separates warmup 1 / iters 6 from warmup 5 / iters 30 on the same ELF.
    Byte-identical ELFs read about 50 us apart across sessions.
  - Builds are deterministic (identical flags give an identical md5).
- **Incumbents** (rung 18, 8x4, per switch, measured at warmup 1 / iters 6, so offset-contaminated): ctrlpkt shim-parallel 119 us, write32 328, blockwrites 398, loadpdi
  2224. What ships in decode is blockwrites (`--expand-load-pdis`). write32 is the resident-overlay incumbent.
  - Rung 18 also has a PAD axis, at 4x4 without multicast: write32 201 -> 1653 us and ctrlpkt shim-parallel
    96/99/105/123/153/216 us for PAD 0/1000/2000/4000/8000/16000 (nonlinear: ~3 us per 1000 PAD at first, ~7.5 at large
    PAD). PAD is identical on every core, so under multicast it rides the prefix (PAD=1000: +24000 B for off, +6000 B
    for multicast).
  - Rung 17 C=8 serial: off 1691, column 595, span 391 us (smoke).
- **Decode at build 2048 (vault lab-decode-ffn-fold:416-422, :489-494), delivered as blockwrites.** Pre-fold runlist:
  322 configurations per token, dispatch min about 120 ms, reconfiguration about 28 ms (about 23%; estimated, not
  measured end to end). Folded runlist: 178 configurations, dispatch min about 108.8 ms (measured). The prompt-512
  figures (86-88 ms, 81 ms) come from a 4x-smaller attention build that the record calls wrong for the model as
  delivered; they are not used. Per configuration at build 2048: glue about 68 us, GEMV reconfigure about 136 us
  (estimated, :422).
- **Multicast increment on the matmul (the gate's prior).** Rung 17 C=8 shim-parallel campaign (warmup 5, iters 30,
  10 paired repetitions): off - column +18.5 us [+14.0, +21.0], 9+/1-; the best multicast arm 18-22.5 us below off (unpaired medians of medians).
  This is not the "~10 us x cores" reconfiguration cost. (The smoke table's 182 vs 172 us is offset-contaminated and
  not used.)

## A0: scout (before any A1 device campaign; budget below)
Order: A0.1 (instrument) first, because every other A0 number depends on its frozen protocol.
1. **Instrument, then an A/A.**
   - Host changes:
     - persist every dispatch's sample with its index and a nanosecond timestamp;
     - log host load;
     - no builds run during a campaign.
   - The A/A is one arm under two names (builds are deterministic, so a second build dir adds nothing), run as a
     warmup x iters grid: W in {1, 5, 20}, I = 30.
   - W is set where the per-index curve flattens. W and I are frozen before anything else is measured.
   - The statistic is pre-registered per schedule: the lowest between-invocation sd among min, q10, q25 and median.
     The median contrast is always reported too. For serial, a statistic that adds up (trimmed mean).
   - Power sets n: at about 4.8 us sd, a 1 us term needs about 360 invocations per arm (about 6 min). Campaigns use
     blocked randomization against drift.
   - Within-process alternation is prototyped only as an A/A (two contexts of one ELF, PASS on every dispatch, short
     timeout), adopted only if it shows a shared in-process offset; otherwise randomized interleaving stays.
   - **Positive control, before anything is gated or fit.** After W and I are frozen: a PAD step at COLS=1 (all byte
     models coincide there, and BDs are constant across PAD), its size measured in a separate high-n calibration block,
     then required to be recovered within 2 SE (split sample) in two statistics: A0.1's pre-registered statistic, at
     A1's n (A0.1's power-calculated n, fixed here), and the median, at the gate's planned n (this half runs after A0.3, whose designs' median sd sets that n,
     and before the gate). Rung 18 gives only the
     step's order of magnitude. Failure rule, one per statistic, each first allowed a fix inside A0.1's budget:
     - failure in A0.1's statistic: A stops and reports; nothing is gated or fit;
     - failure only in the median: the gate outcome is "undetermined (median instrument failed)" (below); fits in
       A0.1's statistic may proceed only on the user's go, labelled as such, and B and C's ranking claims are limited
       to that statistic.
     A1 repeats the recovery at its own n under the same rule.
2. **Floor instrument (named task).** A data-path-only entry of the same overlay ELF (control transfers stripped),
   measured interleaved with its arm, so each arm's floor is its own. If it can't be built, the floor is fit per
   (workload, COLS) as a fixed effect and per-overlay offsets are reported as unexplained.
3. **Decode's own designs (named task, shared by 4 and 5).** The 12 distinct designs of decode's folded runlist
   (amd-npu `llama-fold/decode-ffn-fold/demo_fullforward_folded2.py`, `AFOLDS=scale,softmax,rope,strided,kv`, build
   2048): RMSNorm (1 column), GEMVRoPE, GEMVKV, Repeat (memtile forward, no core), GEMVScale, Transpose (2 columns),
   GEMVSoftmax, GEMV (attention output), ElementwiseAdd, GEMVRMSNorm, GEMVSwiGLURes and the out-head GEMV, dispatched
   17, 16 x 10 and 1 times per token (178). Their MLIR is generated offline from amd-iron's operators and folded with
   `aiecc --reconfig-method=ctrlpkt` over the per-design modules (the multi-input fold rung 17 uses; amd-iron's own
   path always passes `--expand-load-pdis`). They are IRON
   designs already run on device in amd-npu (`llama-fold/decode-ffn-fold`); the workspace carries its own amd-npu and amd-iron clones
   (builds stay inside the workspace; cloned 2026-09-24 on the workspace branch from `temporal-fold`, which holds the
   integrated runlist, commit `1d0c0f4`). Nothing builds them with ctrlpkt today (decode delivers `--expand-load-pdis`),
   so this is a build, not a read. The output is a **per-design fold result** (with the failing stage for each design
   that does not fold): decode mixes 8-, 2- and 1-column designs and a core-less memtile design, and a union mixing
   widths is untested, so folding may split. (At 178 configurations the runlist has no runtime parameters and the
   out-head is in the same fused sequence; the RTP ops are folded away.) Per configuration class (a distinct design x shape, from the integrated runlist), the A0.3
   design is decode's own if it folds, otherwise the class is *proxied* by a candidate set of `programming_examples`
   proxies (GEMV, eltwise, rope or swiglu; same width where one exists): every proxy that passes that class's payload
   band, at least two where available. Every step below says "the A0.3 designs". The fallback checks below (payload band, 28 ms timing check, mapping bracket) apply to proxied classes only,
   weighted by their dispatched counts. Primary = no proxied class; full fallback = every class proxied. **A design that
   does not fold is itself a finding for B.**
   The union is sized by distinct designs; the numerator is weighted by dispatched counts (178 per token, split by
   class, summing to 178).
4. **Union-overlay feasibility, offline** (before the bound, which needs it for admissibility). The gate's union is the
   A0.3 designs only (decode's folding designs plus the proxies for the rest), in one `--reconfig-method=ctrlpkt --ctrlpkt-multicast={column,span}`
   build per mode; `deliver.py` (both devices), `wormhole.py`, `reach.py`, a rules-per-port histogram, and the failing
   gate and port recorded when it does not fit. A second union, the A0.3 designs plus rung 17's C=8 matmul, is built for the
   feasibility map and for C only; it never feeds the gate.

5. **Two-part bound.** Terms: the *pre-fold runlist* is 322 configurations per token (~120 ms); the *folded runlist*
   is 178 configurations per token at build 2048 (recorded dispatch minimum ~108.8 ms); both are delivered today as
   blockwrites (loadpdi plus `--expand-load-pdis`). Rung 18's incumbents are re-measured under the frozen protocol as
   context only; they feed nothing below. All device arms run under the frozen protocol, and the ~100 ms token
   dispatch gets its own short A/A for W/I.
   - **(a) Delivery without multicast.** On each A0.3 design (built at the build-2048 shapes), per configuration class:
     blockwrites vs ctrlpkt shim-parallel off on the A0.4 union ELF, and write32 (resident) as context. Floor-inclusive
     unless the incumbents' floor is measured. Each design's blockwrites delivery time per class is recorded.
   - **(b) The multicast increment.** Measured on the A0.4 union ELF itself (its per-configuration entries; off, column
     and span each as its own union build), because the union's routes, groups and spares are what the admitted overlay
     delivers; both schedules. Serial arms feed only the serial-only re-scope candidate. A bytes-based estimate is only a
     fallback, bracketed by both recorded per-KB slopes. Early upper bound: a design's increment cannot exceed its own
     shim-parallel-off delivery time. The transfer test takes its features from these same union builds.

   **Gate (pre-registered): one interval, one threshold (2%), three outcomes that partition it, plus four for when the
   interval cannot be computed or trusted.**
   - **Arms.** The multicast arm is the best admissible shim-parallel multicast arm: it passes A0.4 and the wormhole
     check, and is one multicast mode across all configuration classes (the union is built with one
     `--ctrlpkt-multicast` value). The comparator is the best deliverable non-multicast arm (its own union build passes `deliver.py`,
     `wormhole.py` and `reach.py`, as the multicast arm's does): shim-parallel off, or
     blockwrites (write32 is left out: resident-only and dominated, 328 vs 119 us on rung 18). Both are chosen in a
     separate selection block; the interval is computed on a fresh block; a later re-evaluation keeps these arms.
   - **Statistic.** The median, fixed here (not A0.1's choice), since B's saving accrues there. The minimum-based
     fraction is reported and decides nothing.
   - **Numerator.** The paired median saving of the multicast arm over the comparator, per configuration class,
     summed over the folded runlist's class counts (glue and GEMV counts at 178). When the comparator is blockwrites,
     the saving is reported split into part (a) and the multicast increment.
   - **Denominator: the comparator's token.** The measured per-token dispatch median of the folded runlist delivered as
     blockwrites; if the comparator is shim-parallel off, minus part (a)'s saving summed the same way.
     This is the only denominator; the unsubtracted token and the pre-fold figure (322 configurations, ~120 ms) are
     reported and decide nothing.
   - **Proxy representativeness (proxied classes only; either comparator, two-sided).** Classes that use decode's own
     design need no check.
     - *Payload, offline:* per configuration class, the proxies' control payload (total words, and per-core-identical
       words, which is what multicast removes) is compared with decode's own build-time configuration streams (decode
       delivers `--expand-load-pdis` blockwrites, so its streams can be read offline). The proxies must fall inside a
       pre-registered ratio band on both measures, on both sides.
     - *Timing, overstate side:* the all-class sum must not exceed 28 ms, the pre-fold runlist's whole reconfiguration
       share: the proxied classes' blockwrites delivery time plus the primary classes' measured blockwrites time, each
       weighted by the folded runlist's class counts (an upper bound on the folded runlist's ~17 ms estimated share, so
       it cannot trip on that estimate's noise). With no proxied class it is vacuous.
     - A failure on either side means the proxies misrepresent decode, which biases the numerator (and, for
       shim-parallel off, the denominator); it is a gate outcome, not a correction.
   - **Width.** Two pre-registered parts: the measurement interval (narrowed by n, with n from each arm's own
     median sd) and a mapping bracket (proxied classes only: each proxied class takes its smallest vs its largest
     candidate-proxy saving; with a single candidate, the class's payload-band ratio limits applied to that proxy's
     saving, so the bracket is never degenerate; part (a)'s interval
     included; n does not narrow it). Combination: with no proxied class the bounds are the measurement
     interval's; otherwise the lower bound is the smallest-proxy mapping at the measurement interval's low
     end (and, if the comparator is shim-parallel off, the least-subtracted denominator);
     the upper bound is the largest-proxy mapping at its high end, with the most-subtracted denominator. The fraction is a projection; B's own measurement is the end-to-end check.
   - **Lower bound above 2%:** multicast pays on decode; A1 proceeds as specified. If any design did not fold, this
     reads "pays on decode, conditional on closing the fold gap for <named designs>"; closing that gap is a named B
     prerequisite, taken to the user before B.
   - **Upper bound below 2%:** A0's result is "control multicast does not pay on decode in shim-parallel delivery".
     It is recorded, and B and C are re-scoped with the user before A1. Candidate B workloads for that discussion
     (each with its own denominator, none decided here): large per-configuration deltas (weight reload, wide kernels),
     narrower designs (C=4 multicast halved shim-parallel latency, smoke only, 206 -> 103 us), and serial-only delivery.
   - **No admissible multicast arm** (neither mode's union of the A0.3 designs fits, or none passes the wormhole
     check). With no proxied class A0's result is "control multicast is not deliverable on decode as a union overlay", with the failing gate and port
     recorded; B and C are re-scoped with the user before A1. With proxied classes it is "not deliverable for this union", and the gate is
     undetermined (to the user with the matmul prior and the A0.4 map).
   - **Proxies misrepresent decode (a proxied class failed representativeness, either side):** the gate is undetermined; in particular a
     below-2% interval is not recorded as a result; the decision goes to the user with the
     matmul prior and the A0.4 map.
   - **Median instrument failed (A0.1):** the gate is undetermined; the decision goes to the user with the matmul prior
     and the A0.4 map.
   - **Some class has neither its own design nor a candidate proxy within A0's budget:** the gate is undetermined; the decision goes to the user with the matmul prior and
     the A0.4 map.
   - **Straddles 2%:** A1 proceeds as specified, and the gate is re-evaluated on the A1 campaign's larger n for the same
     arms (budgeted inside A1's campaign week): above 2%, the first outcome; below, the second, applied before B (not before A1). If it still straddles at
     A1's n, for any reason (measurement width on either path, or the bracket for proxied classes), the decision goes to
     the user with both bounds, and B's own end-to-end measurement is the arbiter.
   - **Prior: undetermined.** On the matmul (rung 17 C=8 shim-parallel campaign), off - column on medians is
     +18.5 us [14.0, 21.0] per reconfiguration: x 178 against the 108.8 ms dispatch minimum, about 3.0% [2.3, 3.4]
     (break-even ~12.2 us per configuration). On minima it is 8 us (~1.3%), and the best of five arms 21 us (~3.4%,
     selection-biased). The statistic alone moves the prior across 2%, which is why it is fixed above; the comparator's
     token is shorter than 108.8 ms, which raises the fraction. Whether the matmul's increment carries over to decode's
     smaller glue and GEMV configurations is what (a), (b) and the mapping bracket measure. A below-2% outcome is a
     result, not a failure.

## A1: the model
- **Features (offline, per build):**
  - chains and BDs per epoch, and the issue-order critical path;
  - per-epoch busiest-shim and total bytes;
  - drained epochs (shim-parallel) or synced transfers (serial), defined per schedule;
  - max rules per port and hot ports, channels;
  - tree depth per group, a structural metric only: no latency term, since a hop costs ns;
  - stored control in DRAM (prefix copies plus residuals, summed over a workload's configurations).
  - New extractors for depth and stored control, each shown red on a planted case.
- **Form, fit per schedule.**
  - Shim-parallel: epoch time = max over chains k of (issue time of chains 0..k + bytes_k / BW_shim) + s0 + s1 x chains,
    where issue time counts per BD and s1 is the residual per-chain cost (the chain push and its sync).
    A term for total bytes over BW_shared is tested.
  - Serial: sum over transfers of (s' + bytes / BW_shim); a serial transfer is one BD, so s' carries its issue cost.
  - The floor comes from A0.2 (per arm), or is a per-(workload, COLS) fixed effect.
  - Pre-registered competitors: total bytes only, drains only, total + drains, critical-path + drains,
    critical-path + BDs, and the issue-order form.
- **Levers that vary one term at a time:**
  - **Probe knob (a named toolchain task, a measurement probe, not a supported option):** (i) insert k drains, split
    where the predicted overlap loss is about 0 (inside the enable epoch, whose chains carry 3 words), holding bytes,
    chains and BDs fixed; (ii) permute chain issue order (heavy chain first vs last) at fixed bytes, BDs, chains and
    epochs, the only clean test of the issue-order form. If (ii) is not built, s1 is merged into the per-chain issue
    cost and the report says per-chain and per-BD costs are separated only by FANOUT.
  - **Per-BD vs per-KB:** rung 19 COLS=1, FANOUT (BDs 14/17/21, small bytes change) x PAD (+1500 words per 1000 PAD at
    fixed BDs). The per-KB slope comes from PAD only.
  - **Per-shim vs shared bandwidth:** a PAD sweep under CTRL_MCAST=column at COLS=1|2|4 shim-parallel. PAD rides the
    prefix, so a span sweep cannot tell the two apart.
  - **Model discriminator, not a lever:** coverage k on rung 17 moves chains, BDs and total bytes together (18/20/22/24
    chains, 98-122 BDs); critical-path bytes step 2.8x from k=0 to 2 and are flat for k >= 2. It separates the
    critical-path-only models (flat past k=2) from the models that predict growth; total bytes and BDs stay collinear
    here, so telling those two apart comes from rung 19's FANOUT x PAD, checked on this contrast.
- **Validation (pre-registered):**
  - the error metric, margin and n come from A0;
  - held-out arms are placed where competing models diverge by at least 2.8 SE;
  - the positive control (A0.1) is repeated at campaign n; the calibration block and that step's arms stay out of the
    fit, and its PAD values are disjoint from the per-KB arms. A one-shim PAD step at C=8 is a held-out discriminator,
    not a control;
  - g3a stays as the standing null.
  - Rung 19 fits count only if they predict a rung 17 contrast.

## Exit criteria and budget
- **A is done** when: the frozen protocol and floor exist; each pre-registered competitor has been fit per schedule;
  held-out prediction errors with intervals are reported; the positive control was recovered in every statistic a reported fit or gate uses; the structural and
  feasibility map covers the rung 17 space; the heterogeneous variant's held-out arms are reported; and every device
  arm passed.
- **Heterogeneous variant not built within budget:** C's objective is labelled unvalidated on heterogeneous
  workloads, the busiest-shim claim rests on the homogeneous discriminators only, and C is re-scoped with the user.
- **Transfer.** The chosen form, fit without any A0.3-design data, predicts A0.5(b)'s contrasts on the A0.3 designs, in the fit statistic and (when that is not the median) in sign on
  the median, within the pre-registered margin. The A0.3 designs' floors are checked for
  overlay invariance first (or taken per arm), since off/column/span contrasts cancel only an invariant floor. If it fails, the model is labelled matmul-specific and C's objective is re-scoped; either way it is recorded.
- **Floor.** C optimizes delivery only. Pre-registered rule: the floor is overlay-invariant if the sd of per-arm floors
  (with its interval) is below half the smallest delivery contrast C must resolve. If not, a floor term from structural
  features (auto-packetized data legs, data channels shared with control, source column) is added and validated on
  held-out arms before C uses the model. If the per-arm floor entry (A0.2) could not be built, the substitute is the
  per-overlay held-out residual after the per-(workload, COLS) fixed effect, under the same rule; if it fails, C's
  ranking is reported as delivery-only with that residual as its error bar, and C is re-scoped with the user.
- **Statistic for B and C.** B's time saved accrues in the mean or median. If the fit statistic is not the median, the
  model's ranking must also hold on the median (every held-out pair C would decide agrees in sign at the margin); if
  not, C uses the median-fit form, after the same held-out validation.
- **Positive control failure.** See A0.1.
- **No validated form.** If no pre-registered competitor meets the margin on the held-out arms of a schedule, A
  reports "no validated delivery model at this margin" for that schedule, the contribution drops "validated" there,
  the transfer test is not run on a form that failed in-domain, and C is re-scoped with the user (for example C ranks
  by direct measurement, or uses the structural and feasibility map only).
- **Null outcomes are results.** If no form beats critical-path + drains, or the drain term is indistinguishable from
  0, that is recorded as the finding, and C's objective uses the simplest form that held.
- **Budget:** A0 about two weeks (instrument 2-3 days, floor entry and decode's designs about a week, bound and union check
  2 days); A1 about three weeks (probe knob about a week, heterogeneous variant about a week, campaigns about a week).
  Past that, stop and report.

## Space
- **Rung 17 (real, congested), both schedules, about 30 builds each:**
  - widths w = 1, 2, 4, 8;
  - unequal shapes 0-5/6-7, 0-6/7, 0-1/2-7;
  - coverage k = 0, 2, 4, 6 per-tile columns;
  - source controls at w=8 through the built `SPAN_SRC_COL`: 0 vs 7 (same depth), and 0 vs 3 (depth and a
    data-shared channel move together, reported as confounded);
  - blind pinning at w = 1, 8 and one shape;
  - COLS = 2, 4, 8;
  - `METHOD=write32` at COLS = 2, 4, 8 as the resident incumbent.
  - `AUTOPKT=0` is dropped: it does not build on rung 17.
- **Incumbents that don't fit rung 17** (loadpdi: no `main:init`, and NUM=1 dedups to a no-op; blockwrites: not a rung
  17 method) are taken from rung 18. Adding them to rung 17 (a NUM=2 alternating build and a host tolerant of a missing
  `main:init`) is a named task only if the model needs them on the matmul.
- **Rung 19 (synthetic, clean control channels, the prefix is nearly all the payload):** the per-BD/per-KB and
  bandwidth levers above. It generates hypotheses; it is not an anchor.
- **Heterogeneous workload (a named task, about a week):** a per-column-split variant, for example columns 0-3
  and 4-7 with different core content, on rung 17 or 19. The existing rung 15 per-row hand edit does not count: it
  stays homogeneous across columns, so it cannot exercise C's choice of column sets. Its arms are held-out
  discriminators, never in the fit: it is where per-column content moves one shim's bytes, so it separates the
  busiest-shim term from total bytes, and it holds the pairs C would decide (sign agreement on those pairs, on the
  median) as part of held-out validation, not only reporting: a margin miss routes to "No validated form", a sign
  disagreement to the statistic rule for B and C. Its builds pass `deliver.py` and the wormhole check like every
  other arm.
- **The full composition set (128 at C=8)** is enumerated offline only, for the structural and feasibility map
  (failing gate and port, defined per pinning mode). It is never in the latency fit.

## Metrics per arm
The structural features above, plus measured: latency (the pre-registered statistic, with the median), correctness
PASS, the floor (A0.2) reported per arm (auto-packetized data legs and span source choices can move it; see the
floor-invariance test), host-side time where the harness can split it, and compile time. Energy is out of scope:
there is no power instrument.

## Contribution and positioning
- **Prior art.**
  - Configuration multicast: CGRA row/column multicast (RoMultiC), Kojima FPL 2018, hierarchical context caches, and
    Tenstorrent's grid multicast in dispatch.
  - A configuration cost model: "The Configuration Wall" (arXiv 2511.10397) defines a configuration roofline
    (operation-to-configuration intensity, configuration bandwidth) for host-driven register writes.
  - AMD NPU reconfiguration cost: "Unlocking the AMD NPU" (FCCM 2025) measures avoiding full-array reconfiguration
    through write32-style instruction streams, without multicast; HeteroMosaic reports that datapath reconfiguration
    is expensive.
- **What A adds.**
  - Configuration delivered in-band on the same packet-switched wormhole fabric as application data, and multicast
    across columns;
  - under a hard budget of 4 rules per port and the msel limits;
  - kept deadlock-safe by an epoch/drain discipline, checked offline per build by the wormhole check;
  - with a latency model whose form is chosen by the pre-registered comparison, called validated only for the schedules
    where it meets the margin on held-out arms. The issue-order form is
    claimed only if it wins on held-out arms and the chain-order probe was built; the busiest-shim claim only if it
    beats total bytes on the discriminators.
  - This is framed as the configuration roofline extended to in-band multicast delivery.
- **B's novelty is the delivery, not the observation that reconfiguration binds.** No publication of in-band
  control-packet multicast on AIE was found; that rests on a search.

## Constraints
- Default power mode only; never `--pmode`.
- `xrt-smi validate` before and after each batch.
- Shim-parallel only where wormhole is SAFE; one re-run per failed arm; no reset exists.
- Done means a device PASS on every changed arm.
- Raw logs persisted and parsed offline.

## Record corrections owed (measured, independent of this design)
- Both recorded "drain" contrasts (g3_ps1 - d_g3_ps1 and d_g4_ps1 - d3_g4_ps1) also moved critical-path bytes.
- Smoke latencies (warmup 1, iters 6: rung 17 tables, rung 18's incumbents) sit 33-48 us above campaign figures for
  the same ELF.
- Add dated, additive corrections to the rung 17 and rung 19 READMEs and to vault lab-ctrl-mcast-latency.

## Appendix: carried to the plan
These were raised in review and settle no decision; the plan must write each one.
- Timing check: use each proxied class's largest candidate's blockwrites time; say whether per-class blockwrites time includes dispatch overhead; report the primary classes' measured blockwrites sum next to the ~17 ms estimate.
- Report label when a class has no band-passing candidate ("neither own design nor candidate" vs "misrepresent"); both undetermined.
- Build the own-designs-only union first: its failure alone establishes "not deliverable on decode"; record which design owns a failing port.
- Positive control's median half: after A0.5's selection block, before the fresh interval block; its n from the selected arms' median sd (or show COLS=1 sd comparable).
- Class definition = distinct design x shape from the integrated runlist (amd-npu commit 1d0c0f4), dispatched counts summing to 178; out-head / main_ctx handling; 1-2 column designs recorded as measured.
- Harness for per-configuration dispatch on the union ELF (OperatorSequence/AIEContext vs iron.Reconfiguration); direct token contrast reported alongside.
- Margin-derivation rule from A0.1's noise; held-out placement from provisional fits or feature-predicted divergence; the band ratio and payload definition (words, per-core-identical words, BDs, chains per class).
- Numerator: per-class median sum vs token-level median, report both; blockwrites-comparator saving split into (a) and the increment.
- PAD linearity inside the rung 17 / design byte range (piecewise competitor); PAD byte figures placed under rung 19.
- Keep A0 union-ELF builds (md5) for the straddle re-run; budget the re-run inside A1's campaign week.
- Citations: 4.8 us sd source/unit; 471-word and coverage-k decodes; 128 glue / 16 GEMV split; :423 line ref.
- Record corrections owed (rung 17/19 READMEs, vault lab-ctrl-mcast-latency): confounded "drain ~4 us" contrasts; smoke offset.
