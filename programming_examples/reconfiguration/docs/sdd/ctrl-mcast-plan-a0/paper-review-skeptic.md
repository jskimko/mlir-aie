# Reviewer 2 (skeptic): trying to reject the ctrl-pkt reconfiguration paper

Date 2026-09-25. Read-only pass over the brief, rung 18 / 17 / 20 READMEs, the cost-model spec, the probe design review,
the final review, the audit summary in rung 20, and `git log main` for prior art. Citations: `r18` = 18-reconfig-scaling/
README.md, `r17` = 17-whole-array-matmul/README.md, `r20` = 20-decode-union/README.md, `spec` =
docs/ctrl-mcast-cost-model-spec.md, `final` = .superpowers/sdd/ctrl-mcast-plan-a0/final-review-report.md.
"M" = measured, "H" = hypothesis or arithmetic on counts, "-" = no evidence.

## 0. Verdict as the paper would be submitted from today's record: reject, resubmit

Three problems would sink it today. The rest can be fixed with evidence already in hand, or with small campaigns.

1. **The novelty boundary against upstream is not drawn.** mlir-aie `main` already has control-packet configuration
   (#1728, 2024-08), a column control overlay, ctrl-pkt reconfiguration board tests scaled to 4 columns (#1779/#1780),
   **tile batching of control packets on aie2p (#2604, 2025-09)**, which is feature 4, "the tile sort", and
   **`--load-pdi-to-ctrl-pkt`, a drop-in replacement of `load_pdi` by control packets (#3332, 2026-07, another author)**
   (`tools/aiecc/CommandLineOptions.h:158-163`). "A NEW reconfiguration mechanism: config as in-band control packets"
   is prior art as stated. The paper's claim has to be the *delta over #3332 and #2604*: the resident overlay with
   per-config deltas and self-clear, the multi-design fold, shim-parallel epoch delivery with an offline deadlock
   check, and multicast under the 4-rule budget. No measured arm is upstream's `--load-pdi-to-ctrl-pkt`. That is the
   closest prior-art baseline, and it is absent.
2. **The headline ratios mix protocols and sessions.** Rung 18 incumbents (blockwrites 398, write32 328, loadpdi 2224)
   are W=1/I=6 smoke figures. The record itself says these read 33-48 us high, and that byte-identical ELFs read about
   50 us apart across sessions (`spec` "Noise"; `r18` Phase 2). The ctrlpkt figures (115.4 / 113.4 / 104.7) come from
   the frozen W=20/I=30 campaign. A 50 us drift against a 115 us headline is not a rounding issue. Every speedup
   against an incumbent must come from one interleaved campaign.
3. **The attribution in the ablations is unresolved exactly where the thesis lives.** The paper says *in-band*
   delivery is what wins. The data say something narrower:
   - **Serial ctrlpkt is slower than host writes at every geometry** (M, smoke: 1x4 182 vs write32 105; 8x4 822 vs
     328, `r18` Phase 2).
   - The win appears only with **shim-parallel** delivery, and at one column it is modest (82 vs 105).
   - On llama, the win over shipped blockwrites (-18.0 ms/token, M, `r20` L1/L2) has never been split between the
     resident overlay/delta (feature 2) and in-band delivery (feature 1). The `write32` method exists in amd-iron's
     llama harness (`amd-iron-ctrlpkt/iron/common/compilation/base.py:647-649`), but it was never run.
   A reviewer will ask: "Is this a parallel-DMA trick that happens to use control packets, and is most of the
   end-to-end gain simply the resident overlay?" Today nothing measured answers that.

## 1. Objections, with what answers each

Legend: **Ans** = existing evidence answers it; **Exp** = a cheap experiment would; **Narrow** = the claim must shrink.

### A. Novelty and framing
| # | Objection | Status |
|---|---|---|
| A1 | In-band ctrl-pkt configuration, the column overlay, and tile batching are upstream prior art (#1728, #1779, #2604, #3332). | **Narrow + Exp.** Write the delta explicitly in the intro and related work. Add an arm for upstream `--load-pdi-to-ctrl-pkt` (whole-config ctrl-pkt, no resident delta) on rung 18 8x4, and on llama if it builds. This is also the clean ablation for feature 2 under in-band delivery. |
| A2 | The tile sort (feature 4) is #2604, not a contribution. Your serial `off` baseline is unsorted only because of your own gating (`IRTransforms.h:1203`). | **Ans (as a threat), Narrow.** Credit the sort to upstream. Drop "serial multicast removes >half" and "recovers 38%" as multicast claims (`final` C1; `r18`/`r20` corrections already say so). Add a `--ctrlpkt-sort-tiles` knob so serial off can be timed sorted (the discriminator named in `r18` correction). |
| A3 | Why is this at FPGA? It is an NPU compiler feature. | **Narrow.** Frame it as spatial-array or CGRA reconfiguration. Position it against FPGA partial reconfiguration (ICAP/PCAP bandwidth, ms-scale), CGRA context multicast (RoMultiC, Kojima FPL'18), "The Configuration Wall" roofline, and "Unlocking the AMD NPU" (FCCM'25, write32 streams) (`spec` Prior art). The prior-art search for in-band ctrl-pkt *multicast* on AIE is "a search" (`spec`), so state its scope. |
| A4 | Overlap with the fold paper (paper-temporal-fold-aliasing). | **Narrow.** The fold is the input substrate, cited, not a contribution. Say so, and make the llama gain explicitly "on top of the fold" (the pre-fold token uses 322 configs, the folded one 178; the two denominators must be labelled). |

### B. Baselines
| # | Objection | Status |
|---|---|---|
| B1 | Incumbents were not measured under the frozen protocol, in the same session (see 0.2). | **Exp, highest value.** Rung 18 8x4: blockwrites, write32, loadpdi, ctrlpkt ps0/ps1, interleaved, W=20 I=30, n=30. About one device-hour. |
| B2 | No write32 or loadpdi_union arm on llama. | **Exp, highest value.** amd-iron already has `write32`, `loadpdi`, `loadpdi_union`. Add them to `llama_timing.py` next to `expand` and `ctrlpkt_parallel`: 20 reps x 4 arms. This decides whether the 17% is overlay or delivery. If write32 is roughly equal to ctrlpkt_parallel on llama, the thesis becomes "resident overlay", and the in-band part is only a scaling argument at 8 columns (llama cores sit in columns 0-1, `r20` audit). |
| B3 | `cold` (80 ms, "670x") is a straw man. | **Narrow.** Keep it as context in a table, not as a headline. |
| B4 | Is `loadpdi` (2224 us) the best out-of-band path AMD offers? | **Ans, partly.** It is XRT's native PDI reload. `warm` (resident whole contexts) is similar (2424). #3332 is the missing in-band whole-config comparator (A1). |
| B5 | A tuned hand-written write32 stream (FCCM'25 style: batched blockwrites, deltas only) could match you. | **Exp/Narrow.** The `write32` union arm *is* the resident-delta write32 stream. Say so explicitly, and give its op count per config next to ctrlpkt's (the audit already has host-op counts). |

### C. Confounds and measurement validity
| # | Objection | Status |
|---|---|---|
| C1 | Per-reconfiguration latency includes the data path of a trivial kernel, so it is not "the mechanism". | **Ans on rung 17, Exp on rung 18.** On rung 17 C=8 column, the floor instrument measured full 115.97 vs data-only 67.48 us, so control costs about 50 us (M, `r17` floor). The rung 18 floor is not measured. Run `DATA=1` on rung 18 for off/column/span ps1, and for blockwrites/write32 if the split supports them. **Caveat:** the `_data` split rejects write32/blockwrite ops (`progress` Ruling after Task 5), so the incumbents' floor must come from a different construction, for example the same data path in an arm with an empty delta. |
| C2 | "Serial vs shim-parallel 7.2x" (832 vs 115) is inflated by the unsorted serial baseline. | **Ans (arithmetic), Narrow.** Serial column 395 vs ps column 113 gives about 3.5x at matched sort (M). Report the matched-sort ratio. The pure-sort arm (A2) closes the gap. |
| C3 | Multicast's contribution is null or negative, so why is it a headline feature? | **Ans.** Pre-registered gate: 0.12-0.40% of a token, below 2% (M, `r20` gate). Llama ps: column -0.13%, span +0.60% (M). Rung 18 ps: 3.67 / 9.87 us of 115 (M). Keep it as a *negative, explained* result, not as a win. The explanation (issue- and wait-bound, not byte-bound) is **H** until the probe campaign (`probe-design-review` C'+A') measures unit costs. |
| C4 | Default power mode and DVFS: arms with different duty cycles may see different clocks. | **Narrow + Ans, partly.** Arms are interleaved and paired, and A/A of identical builds contains 0 (M, `r20` L1 A/A +37.5 [-86, +173]). Do not set pmode (project rule). State "default pmode, paired interleaved". Report count-based metrics (ops, drains, BDs), which are clock-free, next to times. |
| C5 | The token-level figures are bimodal (12 us modes, `final` I2). | **Ans.** The gate is paired, and mean-of-differences and difference-of-medians agree (0.35%, 0.74%) (M, `r20` gate). Show the distributions, not only medians. |
| C6 | Serial `ctrlpkt` on llama in L1 was actually shim-parallel. | **Ans.** Corrected. L2 structural check: 0 bd_chains, memcpy_nd counts (M, `r20` L2). Report L2 only, and footnote the correction. |
| C7 | Does the overlay tax the application? It takes a shim MM2S channel per column, packetizes data legs, and changes routing. | **Exp.** The end-to-end llama number includes the net effect (M). Also time the per-class `_data` entries across ctrlpkt modes and against an unpacketized build (floor-invariance test, `spec` Metrics). Span's routing churn touched 43/48 switchboxes (M, audit), so a data-path penalty is plausible (H4). |
| C8 | Compile time: ctrlpkt llama arms take 1250-1340 s against 120 s for expand (M, `r20`). | **Narrow.** Report it, and say where it goes (dump, pathfinder, 322 payloads). A 10x build-time increase goes on the cost side. |

### D. Generality
| # | Objection | Status |
|---|---|---|
| D1 | One device (Strix npu2), one geometry family (up to 8x4). No npu1, no Versal AIE-ML. | **Narrow.** Claim AIE2P. Argue portability from the mechanism: the ctrl-port packet rules and the 4-rule slot limit are in aie-rt for every tile type (`topic-control-broadcast` l.124). No device evidence elsewhere; say so. |
| D2 | Trivial-compute microbenchmark. | **Ans, partly.** Rung 17 whole-array matmul (correctness, plus the floor), 12 real decode designs (rung 20), and llama end-to-end (M). The microbenchmark isolates the mechanism by design. Keep it, but label it. |
| D3 | Dummy weights and prompt 8. | **Ans for correctness and time invariance:** logits bit-identical across arms, and the check can go red (M, `r20` Correctness). Dense bf16 GEMV timing does not depend on values (H, standard). **Narrow for "% of token":** the denominator depends on context length (prompt 8 end-to-end vs build 2048 in the rung 20 gate). Report the absolute saving per config (about 56 us/config, 18 ms / 322) and per token, and give % only with its prompt length. |
| D4 | Llama uses at most 2 core columns (`r20` audit), so the 8-column parallelism story is not exercised end to end. | **Narrow/Exp.** Either admit it (and the 18 ms is then mostly not cross-column parallelism, which B2 will show), or add one 8-column workload end to end: rung 17 whole-array matmul in a multi-config loop, which is already device-verified. |
| D5 | Only one workload class (LLM decode). | **Narrow.** Say so. A second workload (for example a prefill or CNN runlist with many configs) is value, not a must. |
| D6 | Partial reconfiguration while other columns compute (the natural selling point of in-band) is never shown. | **Narrow.** Do not claim it. Epoch/drain delivery is between dispatches. |

### E. Safety and correctness claims
| # | Objection | Status |
|---|---|---|
| E1 | "Deadlock-safe by construction, checked offline": is the check sound? | **Narrow.** `wormhole.py` ignores acquisition order, and for span's merged epoch it reports cycles, so safety there is "unproven either way" (`r20` audit). Claim "no deadlock observed in N device runs, plus a conservative check with stated assumptions". Give the assumptions, say what it would miss, and show one planted-deadlock red case if one exists. |
| E2 | The oracles could be vacuous. | **Ans.** Per-config gate with poisoned outputs; planted-defect red on rung 20 (30 mismatches on a flipped byte); logits red at token 42 vs 1000; 180/180 and 7956/7956 PASS (M, `r18`, `r20`). This is among the strongest content. |
| E3 | Self-clear teardown: is it needed, and does it cost? | **Ans, partly.** The rung 11 falsifier shows it is load-bearing (M, README "DMA-class variants"). Cost: 929 teardown packets on rung 17 (M), and 63% of teardown words clear registers the next config rewrites (M, audit). That is a known inefficiency; state it. |

### F. "Engineering, not research"
- Much of the recorded "design considerations" is toolchain plumbing: Makefile stale builds, flag defaults, cache keys, msel budgets. A reviewer will skim it as a tool report.
- The research content is (i) a *delivery-cost decomposition*: floor + CP issue x ops + drain waits x epochs + exposed bytes, with the residual shown; (ii) the *finding* that in-band configuration on this fabric is issue- and wait-bound, so byte reduction (multicast, -42 to -65% bytes) does not pay while parallel issue does; and (iii) the constraint set a compiler must solve to make in-band delivery legal (4 rules/port, TLAST-by-first-header one BD per id run, wormhole epochs).
- (i) is H today. Without the unit-cost probes it reduces to "we tried multicast and it did not help".
- **Must:** measure the floor, t_drain, and t_op (per op type) on rung 18. Show a predicted-vs-measured waterfall on held-out arms: rung 17, the decode classes, llama. The `probe-design-review` C'+A' plan costs "hours, not days" of device time.

## 2. What the paper must contain to get past me
1. **An explicit novelty delta** against #1728 / #2604 / #3332 / FCCM'25, with **upstream `--load-pdi-to-ctrl-pkt` as a measured arm**.
2. **One interleaved frozen-protocol campaign** at 8x4, with all delivery arms: loadpdi, blockwrites, write32, upstream ctrl-pkt, ctrlpkt ps0 sorted/unsorted, ps1, ps1+column. Every headline ratio comes from it.
3. **The feature-attribution ladder on llama:** blockwrites -> write32 (overlay, host delivery) -> ctrlpkt ps0 (in-band, serial) -> ctrlpkt ps1 (parallel) -> +column. Each step is a paired contrast in ms/token and us/config.
4. **The rung 18 floor**, so "mechanism-only" numbers exist (the brief's "biggest win" is otherwise inflated by about 67 us of data path in every arm).
5. **A measured cost decomposition** (unit costs x audited counts, residual shown) that *predicts* the multicast null and the shim-parallel win on held-out arms. Without it, the ablation is descriptive.
6. **A threats section** that says: one device, AIE2P only; default pmode; dummy weights (timing-invariant, bit-identical logits); prompt-length-dependent denominators; llama uses 2 core columns; wormhole check assumptions; compile-time cost.

## 3. Cheap experiments, ranked by value per device-hour
1. **Llama write32 + loadpdi_union + expand + ctrlpkt_parallel**, 20 reps interleaved (about 1-2 h device; the builds are the cost, ~20 min each). Decides the thesis (B2).
2. **Rung 18 8x4 incumbents under the frozen protocol**, interleaved with ctrlpkt ps0/ps1 (about 1 h) (B1).
3. **Rung 18 floor (`DATA=1`)** for the ctrlpkt modes, and an empty-delta data-path arm for the incumbents (under 1 h) (C1).
4. **Upstream `--load-pdi-to-ctrl-pkt` arm** on rung 18 8x4, plus on llama if its harness can pass it (build work is small; device under 1 h) (A1).
5. **Sort-forced serial off** (a new aiecc knob, default unchanged) on rung 18 (under 1 h device) (A2/C2).
6. **Unit-cost probes** (t_drain, t_op by type, hinge), per `probe-design-review` (a few hours) (F).
7. **Rung 17 multi-config loop end to end at 8 columns** (D4): about 1 h, and only if item 1 shows the llama gain is not parallelism.
8. Lower value: the SHIM=2 ROWS/PAD sweeps, more multicast group widths, span fixes (the audit bounds span's best case below 0.1 ms/token over column, H).

## 4. Cut
- "670x vs cold" as a headline.
- Serial multicast "removes more than half" / "recovers 38%" (sort-confounded).
- Group-width and span-variant exploration beyond one sentence. It is null, and the explanation is the busiest-shim bytes being flat (M, `spec` Facts).
- Makefile, cache and flag-default war stories (a footnote or the artifact appendix).
- Offline size tables beyond one linear-scaling plot (`r18` offline sweeps). They restate linearity.
- Any "% of token" without its prompt length and without the fold stated.

## 5. Strongest as-is
- **Shim-parallel in-band delivery flat in array size:** 73-128 us over 1-8 columns and 105-119 us over 1-4 rows, against write32 105->328 and loadpdi 381->2224 (M, smoke; re-measure per B1). This is the scaling figure.
- **The PAD axis:** ctrlpkt ps1 96->216 us for PAD 0->16000, against write32 201->1653 and blockwrites 260->1731 (M, smoke, 4x4). This is the best pure-mechanism result: in-band parallel delivery has about 8x the effective configuration bandwidth of CP-issued writes at large deltas. Re-measure at 8x4 under the frozen protocol; it may be the paper's real headline.
- **End-to-end:** -18.0 ms/token (-17%) against the shipped blockwrites path on llama decode, with bit-identical logits and paired CIs [-18.2, -18.0] ms, 0+/20- (M, `r20` L1/L2). Strong, pending the attribution in B2.
- **A pre-registered negative result:** multicast cuts bytes 42-65% but pays under 0.4% of a token, with the gate frozen before the data and reproducible (`final` Strengths). Rare in this venue, and credible.
- **The correctness methodology:** per-config poisoned oracles, a planted defect, red-capable logits checks, thousands of PASS runs, and offline delivery/reachability/deadlock gates on every build.
- **The constraint story as compiler contributions:** a rule-aware spare packet-id picker under 4 rules/port, one BD per packet-id run for TLAST routing, and epoch/drain scheduling. These are what makes in-band multicast *legal*, independent of whether it pays.
