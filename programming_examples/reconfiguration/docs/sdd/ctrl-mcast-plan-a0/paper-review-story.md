# Paper review: story, structure and figures (FPGA symposium, 10 pp + refs, two-column)

Reviewer angle: author/editor. Read-only. Sources cited as `rNN` = `programming_examples/reconfiguration/NN-*/README.md`
section names; `audit` = rung 20 README "Audit of multicast delivery overhead"; `probe` = `probe-design-review.md`.
M = measured on device, correctness-gated. H = hypothesis/fit. X = must be measured before submission.

## 0. The one-paragraph pitch (what the paper claims)

Spatial accelerators reconfigure far more often than their toolchains assume: the shipped Llama 3.2 1B decode on
the AMD NPU reconfigures the array 322 times per token. Today each reconfiguration is a whole-context reload or a
host-driven register stream. We propose **in-band, delta reconfiguration**: a resident configuration overlay is
loaded once, and every subsequent configuration ships only its register delta as control packets over the array's
own packet-switched stream network, issued from every column's shim DMA in parallel, generated automatically by the
compiler from ordinary per-configuration designs. On the full 8x4 array it reconfigures in ~115 us, flat in array
width, against ~2.2 ms for PDI reload and ~400 us for the shipped delivery (M, smoke protocol; X under the frozen
protocol); on Llama decode it cuts 18.0 ms (17%) per token with bit-identical logits (M). Feature ablations show
that the value is carried by **shim-parallel delivery** (7.2x over serial in-band), not by payload reduction: control
multicast cuts 42-65% of the bytes but under parallel delivery moves time by 1-9%, because delivery time is
per-transfer issue and waits, not bytes. The two features remove the same cost, so they substitute; we identify the
regime where multicast still pays.

The paper's intellectual contribution is that last sentence plus the design-considerations section: *what a
packet-switched control plane on a spatial array actually costs, and which hardware constraints shape it*. The raw
speedup is the hook; the ablation and the cost decomposition are what make it an FPGA paper rather than a tool note.

## 1. Narrative arc

1. **Problem (why reconfiguration binds).** Reconfiguration count grows with operator-level scheduling (322/token on
   decode; the fold still leaves 178). Per-reconfiguration cost is ~10 us x cores and comparable to compute for glue
   ops (vault `lab-fold-reconfig-collapse`: SiLU 74 us reconfig vs 12 us compute). Whole-context reload is 2.2 ms at
   8x4 and grows linearly with width (r18 Phase 2 COLS table).
2. **Insight.** The array already has a packet-switched network that can address every tile's registers, and a DMA
   at every column's shim. Configuration is data; ship it like data, only the delta, and in parallel.
3. **Mechanism.** Overlay (loaded once) + delta (control packets) + self-clear teardown + epoch/drain discipline;
   compiler fold from N ordinary designs (incl. real IRON operators); optional control multicast (column, span).
4. **Design considerations.** The hardware constraints that decide what is legal and what is cheap (section 4 below).
5. **Ablations.** Five switchable features on one geometry, one protocol; which features carry the value.
6. **Mechanism win.** Scaling in width, depth, payload vs the three incumbents.
7. **End to end.** Llama decode: 17% of the token, bit-identical, plus the decode union and the pre-registered gate.
8. **Lessons.** Delivery is issue- and barrier-bound; bytes are a secondary axis; multicast and parallelism
   substitute; a barrier costs as much as tens of KB (H); correctness instruments are mandatory for in-band control.

## 2. Section outline and page budget (10.0 pp)

| # | section | pp | content |
|---|---|---|---|
| 1 | Introduction | 1.0 | pitch, 4 contributions, headline numbers, Fig. 1 teaser (right column) |
| 2 | Background and motivation | 0.9 | NPU (AIE2P) array: 8 cols x (4 core + memtile + shim) rows; stream switches, packet ids, shim DMAs, control packets; how reconfiguration ships today (PDI reload; `--expand-load-pdis` blockwrites); reconfiguration counts in decode (322, 178 folded) |
| 3 | Mechanism | 1.6 | overlay + delta; control packets from shim DMA; serial vs shim-parallel schedule (one DMA chain per column, epochs); tile sort; self-clear; control multicast (column prefix, span prefix phase, groups); compiler flow (`aiecc --reconfig-method=ctrlpkt`, multi-design fold, auto-packetize); Fig. 2 |
| 4 | Design considerations | 1.5 | the six constraints of section 4 below, each as constraint -> consequence -> what the compiler does; Table 1 |
| 5 | Methodology | 0.5 | device, default power mode, interleaved paired campaigns, frozen instrument (W=20, I=30, A/A, positive control, n), correctness gates (per-config poison oracle, differential oracle vs blockwrites, offline delivery/deadlock/reachability checks) |
| 6 | Mechanism evaluation | 2.2 | 6.1 incumbents and scaling (Fig. 3); 6.2 feature ablation (Fig. 4); 6.3 where the time goes (Fig. 5) |
| 7 | End-to-end: Llama 3.2 1B decode | 1.0 | Fig. 6; decode union per class; the pre-registered gate as one paragraph |
| 8 | Lessons and limits | 0.6 | substitution, regime map, cost of barriers, what in-band cannot rewrite, compile time, overlay size |
| 9 | Related work | 0.5 | FPGA partial reconfiguration (ICAP bandwidth, PR controllers, bitstream compression and differential bitstreams), CGRA configuration networks and context switching, config caching/multicast in CGRAs, NPU runtime work |
| 10 | Conclusion | 0.2 | |

Rationale: sections 3-4 are the "proposal" half (3.1 pp) and 6-7 the evidence half (3.2 pp), which matches the
user's framing. Related work stays short but must cover FPGA PR literature explicitly: the audience will read this
as "partial reconfiguration for an AIE array" and the natural comparison is ICAP-limited PR, differential bitstreams
and configuration-memory multicast/compression in CGRAs.

## 3. Figures and tables (6 figures + 2 tables; ~2.2 pp of floats)

**Fig. 1 (teaser, 1 col).** One bar pair per scale point, log-y us/reconfiguration at 8x4: loadpdi 2224, warm
2424, blockwrites (shipped) 398, write32 328, ctrlpkt serial 822, **ctrlpkt shim-parallel 119**; inset: Llama
token, blockwrites 124.6 ms vs ctrlpkt shim-parallel 106.5 ms. Proves: the headline in one glance. (r18 Phase 2
COLS 8x4; r20 L1/L2.) X: re-measure every arm in one frozen-protocol campaign (see section 6, item 1).

**Fig. 2 (mechanism diagram, 1 col or 2-col half height).** Left: the 8x4 array with overlay (host PDI once) and
per-configuration deltas flowing from 8 shims up 8 columns (shim-parallel), vs one shim serially walking tiles.
Right: a column multicast tree (one prefix packet stream with a spare id forking to 4 cores + per-tile residuals on
native ids) and a span prefix crossing columns on the shim row then up each column. Annotate epochs and drains.
Proves nothing; teaches the three delivery modes, epochs, prefix/residual. This figure is mandatory: without it the
ablation axes are unreadable.

**Fig. 3 (mechanism scaling, 2-col, three panels).** us/reconfiguration (log-y) vs (a) COLS 1,2,4,8 at ROWS=4;
(b) ROWS 1-4 at COLS=8; (c) PAD bytes per core 0-16000 at 4x4. Lines: loadpdi, warm, blockwrites, write32, ctrlpkt
serial, ctrlpkt shim-parallel (cold omitted: flat ~78 ms, mention in text). Existing data: r18 Phase 2 tables
(smoke, W=1 I=6, 126/126 PASS). Proves: shim-parallel in-band is the only method flat in width (73-128 us) and depth
(105-119 us), and it has the smallest payload slope (96 -> 216 us over 16 KB/core vs write32 201 -> 1653). The
takeaway line: every host-driven method scales with the number of tiles because one command processor issues every
write; in-band delivery scales with the busiest column. X: re-collect under the frozen protocol (smoke reads
33-48 us high, r17 "drain against a byte" correction).

**Fig. 4 (feature ablation, 2-col, the centre of the paper).** Cumulative feature ladder at 8x4, one bar per arm,
us/reconfiguration, with bytes/config and drained transfers annotated on each bar:
loadpdi (no overlay) -> write32 (overlay, host writes) -> ctrlpkt serial unsorted (832.0) -> + tile sort (X) ->
+ shim-parallel (115.4) -> + column multicast (113.4) -> + span (104.7), and beside it the 2x2 inset
{serial, shim-parallel} x {off, column, span}: serial 832/395/324, parallel 115/113/105 (r18 "Control multicast on
pure reconfiguration", M, 180/180 PASS, paired CIs). Proves: which features carry the value, and that multicast's
effect collapses under parallel delivery (substitution). The tile-sort bar is the one missing cell; with it the
figure is clean, without it the serial multicast gain must be drawn as "sort + multicast, confounded" (see 5.3).

**Fig. 5 (where the time goes, 1 col).** A per-reconfiguration waterfall for rung 18 shim-parallel off/column/span:
dispatch floor | command-processor issue (ops x unit cost) | drains (epochs x unit cost) | exposed words |
residual, each bar measured unit cost x audited count, residual drawn with CI (probe section 1.3, Fig. 1 there).
Proves the mechanism explanation for the ablation: multicast shrinks only the words segment, which is mostly hidden.
Existing anchor: r17 floor instrument (COLS=8 column: full 116.0 vs data-only 67.5 us, +49.96 [46.7, 52.7], M).
X: floor on rung 18, per-op and per-drain unit costs. If the probes cannot land in time, replace Fig. 5 with a
two-bar floor split (data-only vs full) on rung 17 and rung 18 and move the waterfall to future work; do not draw
H-labelled bars as if measured.

**Fig. 6 (end-to-end, 1 col).** Llama 3.2 1B decode ms/token, 322 configurations: blockwrites 124.6, ctrlpkt
shim-parallel off 106.5, column 106.3, span 107.1, and serial off 334.8 / column 208.2 / span 220.0 as a broken-axis
group (r20 L1, L2; M; logits bit-identical to blockwrites on every arm). Secondary panel: the 12 decode classes,
per class `blockwrites - off` (part a, 23-146 us) next to `off - column` (-0.1 to +7.1 us) on the same axis (r20
interval block, 7956/7956 PASS). Proves: real workload, real saving, and the ablation's substitution reproduces on
real operators; the per-class panel makes the "multicast is 1-2 orders smaller than delivery method" point visually.

**Table 1 (design considerations, 1 col).** Rows = hardware constraints, columns = consequence / compiler response /
where it bites (section 4). Doubles as a checklist for anyone building a control plane on a packet-switched array.

**Table 2 (delivery methods, 1 col).** Per method: overlay/ELF bytes, init us, per-switch us, amortized at N=16,
payload/config, BDs, deterministic (CI width). Existing: r15 4x8 reps=10 table (init, amortized, CIs) and r18
offline sizes. Proves the init/amortization side: whole-context blockwrites has a 392 us steady state but ~748 ms
init for 16 resident contexts (r15), union overlay arms 45-64 ms init. Reviewers will ask about init and overlay
size; this table answers them in one place.

## 4. Design-considerations section: what to teach

Pick six. Each: the constraint (with the ArchSpec citation), why it matters, what the compiler does, what breaks if
you ignore it. These are what the FPGA reader takes home.

1. **A packet is routed by its first header after TLAST; one DMA BD is one packet stream.** So a BD may hold only
   one (tile, routing id) run. Consequence: BD count, not byte count, is the unit of delivery work. Teaching story
   (keep it to one paragraph): control multicast first "hit a fanout-2 ceiling" that looked like a structural fork
   limit; it was a representative tile's residual merged into the multicast prefix's BD and delivered to every
   member (r19 "Root cause: BD boundary must follow the ROUTING ID"). Lesson: the correctness invariant is a routing
   invariant, not an address invariant.
2. **Packet-id and rule budgets: 5-bit ids, 4 packet rules per slave port, per-arbiter msel budget.** Multicast
   needs a spare id per group; a badly placed spare splits a column's id cube and costs an extra rule, which is
   what overflowed the 4-column span. Compiler: cube-aware spare picker and pathfinder fixes (r19 Phase B1). This
   is the generalizable "routing tables are the scarce resource" lesson.
3. **Shim MM2S channel budget (2 per shim) shared with data.** The control ingress takes a channel; a 2-input
   circuit design has none left. Compiler: auto-packetize one data leg onto the packet network (r10 wall, r13, r17,
   r20: 8 legs per 8-column decode design). Teaches coexistence of control and data on one network.
4. **Order holds only within one stream.** Delivery from several shims has no cross-stream order, so the schedule
   is cut into epochs with drains (host-side waits). Drains are the dominant variable cost (r20 audit: span's extra
   drain per configuration; H1 ~3.2 us/drain). And a drain confirms the chain finished issuing, not that writes
   landed (r17 correction). Teaches why barriers, not bandwidth, price the control plane.
5. **Wormhole deadlock under concurrent control flows.** Multicast trees and co-resident routes share arbiters;
   the compiler checks every build offline (`wormhole.py`, SAFE on every shipped arm) and keeps prefix-before-residual
   order. Short: one paragraph plus the check in Table 1.
6. **What in-band cannot rewrite, and state that must be cleared.** Routes that carry the control stream itself are
   frozen in the overlay (design-aware freeze); DMA channels must be torn down between configurations (self-clear;
   the memtile falsifier in r11 shows the reset is load-bearing). One paragraph.

Cut from this section: msel allocator internals, blind vs adaptive pinning, group range syntax, the historical fork
investigation beyond one sentence.

## 5. Handling the negative and nuanced results (turn them into strength)

5.1 **Multicast's small e2e gain.** Frame multicast as an ablation axis, not the contribution. The finding is
*substitution*: under serial delivery multicast (with sort) removes 53-61% of a reconfiguration; under shim-parallel
delivery 3-9%; e2e +0.13% (column). This is a positive, falsifiable result about the cost structure ("delivery cost
is per-transfer issue and waits"), backed by a pre-registered gate (A0: `does_not_pay`, upper bound 0.40% vs 2%
threshold) — pre-registration is rare in this venue and reviewers reward it. Then give the regime where multicast
pays: serial or single-shim delivery (a column-constrained partition), payload-heavy deltas right of the issue/byte
knee. X: one PAD sweep on rung 18 with `CTRL_MCAST=off|column` under shim-parallel (r18 PAD axis already shows
shim-parallel off rising 96 -> 216 us, so bytes do become exposed at ~8-16 KB/core) turns this into a measured
crossover rather than a claim. This is the single highest-value new experiment for the narrative.

5.2 **Span slower e2e (-0.60%).** Present as a design lesson with its audited cause: span adds one drain per
8-core configuration (+193 drains per token) and routing churn (+1480 BDs/token), while saving bytes that were
hidden anyway (audit, M counts; H attribution). The point to make: a cross-column multicast buys bytes with a
barrier, and a barrier costs about as much as tens of KB (H; r17's "27 KB" contrast is confounded, so state it as
an estimate or measure it). On pure reconfiguration span is the fastest arm (104.7 us), so the sign depends on
geometry (8 cores in 2 columns vs 32 cores in 8): good material for "design considerations have workload-dependent
signs".

5.3 **The tile-sort confound.** Do not hide it; make it an ablation cell. Every serial multicast contrast compares
unsorted off with sorted multicast (aiecc sorts only with parallel or multicast). By transfer count the sort takes
287 -> 128 transfers at 8x4 and 29595 -> 16881 per token on llama; multicast then 128 -> 112 / 98. So the paper
reports "tile sort: ~2x on serial delivery, free" as its own feature (a cheap, generic win the ablation found). X:
the sort-forced serial off arm (an aiecc knob, small change) fills Fig. 4's missing bar; this is required, not
optional, because without it the serial column of Fig. 4 is uninterpretable and a careful reviewer will find the
confound from the build flags.

5.4 **Smoke vs frozen protocol, and rung 15 vs rung 18.** r15 (4x8, reps=10) has ctrlpkt shim-parallel at 253 us;
r18 Phase 2 has 119 us at 8x4 and r18 frozen has 115.4. The paper cannot print both. Re-run incumbents and ctrlpkt in
one interleaved frozen campaign and report only that (the brief lists this as unmeasured). Explain in methodology
why interleaving matters (byte-identical ELFs read ~50 us apart across sessions).

5.5 **Serial ctrlpkt is 2.7x the shipped blockwrites token.** Say it plainly: in-band delivery is only a win because
it parallelizes; a naive in-band control plane is worse than host writes. That strengthens the ablation's message.

## 6. Missing measurements, ranked by value per device-hour

1. **One frozen-protocol campaign of all methods at 8x4** (loadpdi, warm, blockwrites, write32, ctrlpkt serial,
   ctrlpkt shim-parallel; NUM=8; n=30, interleaved): headline numbers for Fig. 1, Table 2. ~1-2 device-hours.
2. **Sort-forced serial off** (needs the aiecc knob): fills Fig. 4. <1 device-hour plus a small compiler change
   (default off, byte-identical otherwise).
3. **Multicast crossover on the PAD axis** (rung 18, shim-parallel, off vs column vs span, PAD 0..16000, 4x4 and
   8x4): turns 5.1 into a measured regime map. ~2 device-hours.
4. **Floor on rung 18** (`DATA=1`): the largest waterfall bar; also answers "how much of 115 us is reconfiguration
   at all". <1 device-hour.
5. **Scaling lines (COLS, ROWS, PAD) under the frozen protocol**, all methods: Fig. 3 at publication quality.
   ~3-4 device-hours (serial arms dominate).
6. **Unit-cost probes** (per-drain, per-op dose-response, probe C'/A'): Fig. 5 bars. ~4-6 device-hours plus build
   work. Worth it only if 1-5 are done; otherwise Fig. 5 falls back to the floor split.
7. Nice-to-have: amortized picture on llama (init + overlay bytes per arm; offline mostly); compile time breakdown
   (ctrlpkt llama arm 1250-1340 s vs 120 s blockwrites — reviewers will ask; report it, and whether it is fold or
   pathfinder time).

## 7. What to cut (20 rungs -> the paper)

| keep as evidence | keep as one sentence | cut |
|---|---|---|
| r18 (ablation, scaling), r20 (decode union, gate, llama), r17 (floor instrument, real multi-column matmul correctness) | r01-09 class ladder ("every reconfiguration class, alone and combined, device-verified"), r11 (self-clear is load-bearing), r10/12/13/16 (coexistence, auto-packetize: folded into design consideration 3), r14 (jit path exists), r15 (only for init/amortization in Table 2), r19 (multicast correctness at every fanout; root-cause lesson) | the fanout ceiling investigation narrative, East/West step-by-step history, blind pinning, group width sweeps and shared-drain contrasts (confounded), the "drain vs byte" 27 KB figure as a measured claim, bimodality analysis (appendix/artifact only), cold arm beyond a mention, the temporal-fold paper's claims (cite as motivation only), q10 vs median statistic debate (one methodology sentence) |

The union overlay (12 decode designs folded into one overlay) stays as a compiler-scalability sentence in section 3
and as the vehicle of the gate in section 7; its offline map-union analysis is cut.

## 8. Likely reviewer objections and the answer

- *"Trivial compute; the micro-benchmark flatters you."* Rung 17 whole-array matmul at 8 columns, the 12 real decode
  operators, and the full Llama token (M), with the floor split showing how much is compute.
- *"Blockwrites is a strawman."* It is what ships (`--expand-load-pdis`); write32 on the same resident overlay is
  also included, and PDI reload is the vendor default.
- *"This is just DMA instead of CPU register writes."* The contribution is the constraints: routing-id-aligned BDs,
  id/rule budgets, coexistence with data on 2 shim channels, cross-stream ordering, deadlock checks, and a compiler
  that generates it from unmodified designs; and the ablation shows the naive DMA version (serial) is 2.7x worse
  than shipped.
- *"17% end to end is modest."* Decode's token is weight-read and compute bound; delivery-method part (a) is 17.8
  ms of 109 ms on the folded runlist; Amdahl bound stated explicitly; reconfiguration count reduction (fold,
  322 -> 178) is orthogonal and composes.
- *"Why keep multicast if it doesn't pay?"* It is the ablation that identifies the cost structure; it pays in a
  named regime (X item 3); and it cuts bytes 42-65%, which matters where bytes are exposed.
- *"Is in-band control safe?"* Per-config poison oracle, differential oracle byte-identical to blockwrites (84/84),
  planted defect goes red, offline delivery/deadlock/reachability checks on every arm, 7956/7956 gate invocations
  PASS, bit-identical logits.
- *"Measurement noise, DVFS."* Default power mode deliberately (deployment-realistic), interleaved paired design,
  A/A contains 0, positive control recovers a 1.2 us step.
- *"Confounded serial contrasts."* Addressed by the sort-forced arm (X item 2); stated in the text regardless.
- *"Generality beyond AMD NPU."* The constraints (header-routed packets, small routing tables, per-stream order,
  few ingress DMAs) are common to packet-switched CGRAs and NoC-based FPGAs; frame the lessons that way.
- *"Init cost and overlay size."* Table 2.

## 9. Title options

- "Reconfiguring a Spatial Accelerator over Its Own Data Network"
- "In-Band Delta Reconfiguration for AI Engine Arrays: Parallelism, Not Payload"
- "Configuration Is Data: Shim-Parallel Control-Packet Reconfiguration on the AMD NPU"

Recommended: the second; its subtitle is the ablation's finding and pre-empts the "multicast doesn't pay" objection.
