# Paper review, evaluation and ablations angle

Reviewer seat: evaluation methodology. Read-only. Sources: rung 15, 17, 18 and 20 READMEs, progress.md,
audit-mcast-overhead-report.md, and the workspace `tmp/` log mtimes (used for the device-hour estimates). "Measured"
means a device number with a known protocol. "Inferred" means arithmetic on measured counts. "Hypothesis" means a
fit or an untested mechanism.

## 0. Bottom line

1. **None of the incumbent numbers can go into a paper table as they stand.** Rung 15 (W=5 I=30) and the rung 18
   Phase 2 sweep (W=1 I=6, smoke) predate the frozen protocol. They were also built with the toolchain as of the
   ladder import (8840f556e, 2026-09-17), not today's aiecc. Rung 15 ctrlpkt shim-parallel at 8x4 reads 253 us,
   and rung 18 reads 119 us (smoke) and 115.4 us (frozen) for what the READMEs call the same arm. That 2.2x gap
   is unexplained, so the only safe fix is to rebuild every arm with one aiecc commit and time it in one
   interleaved campaign.
2. **The headline should be against blockwrites (the method that ships today), not cold or loadpdi.** Measured
   floor-inclusive at 8x4 with trivial compute, blockwrites is 392-398 us per reconfiguration and ctrlpkt
   shim-parallel is 115 us (3.4x). Both numbers come from mixed protocols. Floor-subtracted it is probably
   6-8x, but that is inferred: rung 18's floor has not been measured. loadpdi (~2.2 ms) and cold (~79 ms) are
   context rows only.
3. **The feature that carries the value is shim-parallel delivery, and it only exists in-band.** Serial
   ctrlpkt (832 us) is slower than host register writes (write32, 326 us). Control packets win only because each
   column's shim can deliver its own column in parallel. The paper's ablation has to show this directly (serial
   in-band loses, parallel in-band wins), and it has to separate the tile sort, which the current arms fold into
   both the multicast and the parallel steps.
4. **Multicast is a payload feature, not a latency feature, under shim-parallel delivery.** It cuts bytes by 42-65%
   but saves only 3.7-9.9 us of 115 us on rung 18 and 0.13% of a llama token. There is one honest place it might
   pay: configurations heavy in identical content (the PAD sweep, a big SPMD kernel). That is unmeasured under
   shim-parallel at 8x4 and is the highest-value new mechanism figure.
5. **For the end-to-end result, keep llama decode at 322 configurations per token**, the operating point amd-iron
   ships: 124.6 ms/token with blockwrites against 106.5 ms/token with ctrlpkt shim-parallel, -17%, i.e. 8.03 to
   9.39 tokens/s, with bit-identical logits. Add two things it lacks: the reconfiguration share of the token (from
   per-class data-only floors) and a context-length sweep, since the reconfiguration share shrinks as attention
   grows.
6. **Re-measurement budget: about 4-5 device-hours, one day on the device**, plus about 1 day of builds (llama
   ctrlpkt arms take ~21 min each). Section 5 lists the blocks.

## 1. Protocol audit of every existing number

| number(s) | source | protocol | confounds / defects | paper use |
|---|---|---|---|---|
| r18 8x4 CTRL_MCAST: serial off/column/span 832.0/395.2/324.2; shim-parallel 115.4/113.4/104.7 us | rung 18 README "Control multicast on pure reconfiguration"; progress L160 | **frozen** (W=20 I=30), 30 reps x 6 arms interleaved, per-invocation median over 240 samples, default pmode | **Tile sort**: serial off is the only unsorted arm (IRTransforms.h:1203), 287 vs 128 transfers, so serial off-column (+443) is ~460 us sort (inferred) and ~50 us multicast. The serial statistic is not frozen (no serial A/A, Ruling 6). Floor not measured. Current toolchain. | Shim-parallel rows usable. Serial off-vs-multicast rows usable only with the sorted-serial arm added. Re-run anyway inside the one campaign (cheap). |
| r18 Phase 2 sweeps (COLS/ROWS/PAD, 7 arms, e.g. 8x4 loadpdi 2224, write32 328, ctrlpkt 822, par 119, warm 2424, bw 398, cold 79804) | rung 18 README "Phase 2 device latency" | **smoke**: W=1 I=6, within-run CI, 1 invocation per point | The A/A shows W=1 reads 190.7 us on the first pass against a flat ~117 (rung 17 README), and smoke columns sit 33-48 us above campaign figures for the same ELF. The offset is arm-dependent (serial ctrlpkt smoke 822 vs frozen 832 shows none). Built at the import-era toolchain. No floor. | **Shape only** (linear in COLS/ROWS, parallel flat). No number goes in a table. |
| r15 4x8 NUM=16: cold 79008, warm 2262, bw 392, loadpdi 2209, write32 326, ctrlpkt 826, par 253; init us | rung 15 README | W=5 I=30, reps=10, median of medians, between-invocation bootstrap | W=5 still inside the transient (flat from ~pass 10). par 253 vs r18's 115-119 is unexplained (toolchain or geometry/TWO_INPUTS). init is one noisy sample. warm/bw are bimodal in resident count. | Replace. Keep the bimodal-warm and init observations as methodology notes. |
| r17 COLS=8 "drain vs byte" table (off 136.5, column 118.5, span 117.5, ...; "drain ~4 us", "0.16 us/KB") | rung 17 README | W=5 I=30, 10 reps, median | The drain contrasts also moved 471-1224 critical-path words, so they are **confounded** (the README's own correction). | **Cut** the unit costs. The levels can be replaced by one re-run. |
| r17 fl_col8 floor: full 115.97, data 67.48, full-data +49.96 us (q10) | rung 17 README "Floor instrument" | frozen, 10 reps, q10 | Column mode only; matmul, not rung 18. `_clr` runs on its own schedule, so the parts don't sum. | Usable as the rung 17 floor. Needs an off twin. |
| Frozen instrument: A/A, q10 sd 3.749, n=221, positive control +1.19 us | rung 17 README "Frozen latency protocol" | ps1 only | No serial A/A. The positive control is a ~1.2 us step. | Methods section (instrument validation). |
| r20 decode union gate: selection (5 reps) and interval (221 reps) per class; column saves 225 us/token; part (a) bw - ps_off 17797 us/token; gate `does_not_pay` 0.12-0.40% | rung 20 README "The A0 gate" | frozen W/I, median, paired | Interval medians are **bimodal** (6-13 us modes, occupancy differs by arm), so level columns are not contrasts. The 17.8 ms is a count-weighted sum of per-class unit dispatches, **not** an end-to-end folded ctrlpkt token. | Per-class part (a) is excellent: the per-configuration saving vs blockwrites on real operators. Keep the gate as a one-paragraph negative result. |
| Token denominator: folded blockwrites 109211 us | rung 20 README | token A/A, W=3 I=30, 20 invocations | Weaker completion check (logits finite). | Context only. |
| Llama L1 (322/token): expand 124556.7, ps1 off 106450.3, ps1 column 106320.0, ps1 span 107115.3 | rung 20 README "Llama 3.2 1B" | 20 reps x 7 arms interleaved, median of per-token dispatch over tokens 4-31, 32-token decode, prompt 8, dummy weights, default pmode | Three of the "serial" arms were duplicate ps1 builds (retracted: an A/A plus replicates). Dummy weights (timing is weight-independent; correctness shown bit-identical). One context length. | Keep: expand vs ps1 off (-18.07 ms, 0+/20-), ps1 column (+0.13%), span (-0.60%). Re-run inside the one campaign so it shares the toolchain commit. |
| Llama L2: serial off 334794 (sd 16397), serial column 208223, serial span 220003 | same, "Campaign L2" | 20 reps x 5 arms | Tile sort confound (29595 vs 16881 transfers). Serial off sd is 5% (noisy). | Serial off vs ps1 off is a clean (and large) shim-parallel-plus-sort effect. Serial multicast rows need the sorted-serial arm. |
| Payload bytes (-42..-65%), BDs, epochs, host ops | r18 table, audit §1c | offline, exact | none | Keep as structural columns. |
| Audit fit: ~70 ns/host op, ~3.2 us/drain, "words hidden under issue" | audit §3 | two-parameter fit to 2 contrasts | **Hypothesis**; the host-op cost interval is -40..150 ns. | Only as a stated hypothesis, or measure it (block M5). |

**Default power mode.** Never set or ask for `--pmode`. Every table states "default power mode, clocks not pinned".
Absolute levels move with DVFS state, which is what the W=1 transient (190.7 -> 117 us) looks like. Interleaving
arms per repetition, W=20 warmup and paired differences and ratios cancel this. Report ratios as the median of
per-repetition paired ratios with a bootstrap interval, never as a ratio of two independently taken medians.

**Floor.** Every rung 18 number includes dispatch plus trivial compute plus teardown. From rung 17 (67 us data
path including the matmul), the rung 18 floor is plausibly 60-75 us of the 115 us, but that is inferred. A
floor-subtracted headline needs this measured, and its invariance across arms checked (see M1).

## 2. The ablation ladder

Design: full array 8x4, rung 18, TWO_INPUTS=0 (no auto-packetize, so the data path stays as close to identical
as the builds allow), NUM=8 cycled, PAD=0 for the main ladder, same aiecc commit. Each step changes exactly one
thing against the step above it. The cumulative ladder is the paper's main figure: a waterfall in us per
reconfiguration, with floor and delivery stacked.

| step | arm (make) | feature isolated vs previous step | existing number (protocol) | status |
|---|---|---|---|---|
| C | `cold` | none: whole-context create/destroy per switch (context row, off-scale) | 79.8 ms (smoke) | re-run, n=10 |
| L0 | `warm` (wholectx, resident pool, PDI reload) | incumbent 1: firmware PDI reload | 2424 (smoke) / 2262 (r15) | re-run |
| L0' | `loadpdi` (union fold, PDI reload) | overlay fold alone, under PDI reload (expect about L0: the consistency check) | 2224 / 2209 | re-run |
| L1 | `warm EXPAND=1` = blockwrites | **delivery: PDI firmware -> host register writes**, whole config. This is the shipped incumbent. | 398 / 392 | re-run |
| L2 | `write32` (union overlay) | **resident overlay + delta only** (feature 2), same host-write delivery as L1 | 328 / 326 | re-run |
| L3 | `ctrlpkt PARALLEL=0 CTRL_MCAST=off` | **delivery: host writes -> in-band control packets**, serial, unsorted (feature 1) | 832.0 (frozen) | re-run. Expected to be *worse* than L2; the paper must say so. |
| L4 | serial off + forced tile sort | **tile sort** (feature 4) | none | **new aiecc knob** (force `AIESortControlPacketsByTile` without multicast or parallel). This is the only compiler change the ladder needs, and it closes the confound the final review raised. |
| L5 | `ctrlpkt PARALLEL=1 CTRL_MCAST=off` | **shim-parallel delivery** (feature 3), sort held on | 115.4 (frozen) | re-run |
| L6 | `PARALLEL=1 CTRL_MCAST=column` | **within-column multicast** (feature 5a) | 113.4, off-column +3.67 [1.47, 6.54] | re-run |
| L6' | `PARALLEL=1 CTRL_MCAST=span` (and `SPAN_GROUPS=0-3/4-7`) | cross-column multicast, an alternative to L6 (feature 5b) | 104.7, off-span +9.87 | re-run |
| S1 | `PARALLEL=0 CTRL_MCAST=column` | multicast under serial, measured from L4 (not L3) | 395.2 | re-run; contrast against L4 |
| S2 | `PARALLEL=0 CTRL_MCAST=span` | same, from L4 | 324.2 | re-run |
| F1 | L5 build with `DATA=1`, `data@` (DATA_ENTRY=1) | floor: dispatch + data path, no control | none on r18 | new arm, no new code |
| F2 | L6 build with `DATA=1`, `data@` | floor invariance across multicast mode | none | new arm |
| F3 | a floor for the incumbents: a wholectx `warm` ELF dispatched with one config repeated (PDI dedup, so no reload) | floor for L0/L1, to check against F1 | none | check that the harness allows it (NUM=1 or a repeat-config flag). If not, state that the incumbents' floor is assumed equal to F1 and why. |

Readings the ladder has to produce (expected directions only, from existing numbers):
- L1 -> L2 (~-66 us): resident overlay plus delta, host delivery.
- L2 -> L3 (+~500 us): in-band serial loses. Per-packet framing adds ~1.5x bytes (the PAD validation: 192656 vs
  128064 B), plus one sync per transfer.
- L3 -> L4 (inferred ~-460 us): the sort, which should be its own bar.
- L4 -> L5: the parallel step itself.
- L5 -> L6/L6' (-4 to -10 us): multicast, small.

Ablations that need no device, as design-consideration evidence:
- **Epoch/drain discipline (feature 6).** A per-design count of wormhole cycles that `wormhole.py` reports with the
  epochs merged, as the audit did for span epochs 0+1. This shows what the discipline prevents. It is a correctness
  result; don't dress it up as a latency ablation.
- **Rule budget / spare-id picker / pathfinder fixes (feature 5 support).** Routability in number of builds: which
  (COLS, mode, PIN) builds fail the 4-rules-per-port ceiling without the cube-aware spare (rung 17 README: COLS=4
  span failed under adapt with spare 28, and blind or cube-aware cleared it), plus max rules per port per arm (3 or
  4 on r18).
- **Oracles (feature 7).** Report as bugs caught: the planted defect on rung 20, and the stale-ELF and serial-mapping
  incidents the stamps now catch. Methods material, not a figure.
- **Compile time and overlay size** per arm. Llama ctrlpkt arms take ~1250-1340 s against 120 s for expand (with
  `--dump-intermediates`; re-time without it). A reviewer will ask about this. It costs no device time, so measure
  it.

## 3. Mechanism-only measurement: the biggest honest win

**Geometry.** The full 8x4 array (32 cores), 8 shims. That is where shim-parallel delivery has the most
independent paths and where the incumbents are slowest: blockwrites and write32 grow linearly in COLS, while
shim-parallel stays at 73-128 us across widths (smoke shape, rung 18). The width-scaling figure (COLS 1/2/4/8)
shows *why* the win is largest at full width. That makes it the mechanism's scaling argument, not a
cherry-picked point.

**Configuration content: three points, all labelled.**
1. Trivial (rung 18 PAD=0): 68 KB per configuration off. This isolates delivery overhead.
2. **A controlled content sweep** (rung 18 PAD = 0/2000/8000/16000 i32 per core at 8x4). At 4x4 (smoke) blockwrites
   rose 260 -> 1731 us and shim-parallel 96 -> 216 us, 8x floor-inclusive at PAD=16000. This is also where
   multicast can honestly pay under shim-parallel delivery: identical per-core content rides the column prefix once
   (the positive-control step shows the pad deduplicated). **Label it**: data-memory init stands in for heavy
   per-configuration content such as an SPMD kernel's program memory, constant tables or LUTs. It is not a claim
   about a specific workload.
3. Real content: the rung 17 whole-array matmul at COLS=8 (189 KB per configuration off) and the rung 20 per-class
   decode operators (part (a): blockwrites - shim-parallel off is 23-146 us per configuration on real IRON
   operators, n=221, frozen). Part (a) is the most defensible "real operator" mechanism number already in hand.

**Metrics, in this order.**
1. **Per-reconfiguration latency**, floor-inclusive (what the application sees) and delivery-only (full - F1).
   Report both, and state the headline ratio on both. Floor-inclusive against blockwrites is ~3.4x (existing, mixed
   protocol); delivery-only is ~6-8x if the floor is 60-75 us (inferred).
2. **Amortized** = init/N + per-switch, at N = 8, 16, 322. Init needs n >= 10 samples: rung 15's init was one
   sample, and wholectx init grows with N (748 ms for 16 blockwrites contexts vs 45 ms for the ctrlpkt overlay).
   The wholectx incumbents lose badly here, and the gap is real.
3. **A derived crossover figure** (model, labelled): the compute time per configuration at which reconfiguration
   is 10% of wall time, t_c = 9 x delivery-only latency. For example ~2.9 ms for blockwrites against ~0.4 ms for
   ctrlpkt, if the inferred floor holds. Place the rung 20 classes (70-9800 us per dispatch) on it: this links
   mechanism to workload without extra device time.
4. Structural columns: bytes, BDs, drained epochs, host ops per configuration (exact, offline).
5. **Energy: none.** The spec puts it out of scope and there is no validated power instrument. Say so. Do not
   present bytes as an energy proxy.

**Throughput** (reconfigurations/s) is 1/latency here, because dispatches are serialized, so it is not a separate
metric. Drop it or state it as the reciprocal.

## 4. End-to-end measurement

**Operating point.** 322 configurations per token is right as the primary point: it is the decode amd-iron ships,
and blockwrites is its shipped delivery. Report:
- ms/token and tokens/s: expand 124.6 ms (8.03 tok/s), ctrlpkt shim-parallel 106.5 ms (9.39 tok/s), +17%
  throughput;
- the reconfiguration share, the number a reviewer wants: token minus the data floor. The per-class `_data` entries
  of the rung 20 union already exist as a compile knob. Time them per class and count-weight them to get the
  compute floor per token. The share then reads "blockwrites X% -> ctrlpkt Y%". The rung 20 classes are the folded
  (178) decode's designs, not amd-iron's 322 runlist, so either build `DATA=1` for the llama arms (if amd-iron
  passes AIECC_EXTRA_FLAGS through; it has the hook) or state the floor as an estimate from the 178-configuration
  classes.

**Add:**
1. **Context-length sweep** (prompt 8 and two longer contexts, e.g. 512 and 2048, within the model's KV limit).
   The configuration count per token is constant while attention work grows, so the relative saving falls. Show the
   curve, not a single favourable point. This needs llama rebuilds per context if shapes change (build time, not
   device time).
2. **Serial with the forced sort** (L4 on llama), so the serial-vs-parallel e2e contrast (334.8 vs 106.5 ms) splits
   into sort and parallelism.
3. **The fold interaction (optional, strong if feasible).** The fold cuts configurations to 178. The per-class sum
   says ctrlpkt still saves 17.8 ms/token there, but that is a sum of unit dispatches, not an e2e token. If amd-npu's
   folded demo can load ctrlpkt ELFs, one e2e run turns "the two techniques compose" from an inference into a
   measurement. If it can't, present the sum as an estimate.
4. Prefill / time-to-first-token as a sanity row (few configurations, large compute: the expected ~0% effect is
   itself honest).
5. **Multicast e2e: report it, don't sell it.** Column saves +0.13%, span costs -0.60%; the audit explains both
   (drain count and host-issue bound, audit §3). One sentence plus the gate.

## 5. Re-measurement under one protocol

**Protocol, for every block:**
- One aiecc/mlir-aie commit, recorded, for every build. Rebuild everything, including rung 15-era arms.
- Frozen W=20 I=30. Seeded shuffle of all arms per repetition.
- `xrt-smi validate` 3/3 before and after each block. Serial arms smoked first. Never truncate device commands.
- Default power mode.
- Statistic: median of per-invocation medians for levels, paired differences and paired ratios for contrasts, q10
  alongside for shim-parallel. Report mode occupancy wherever bimodal (`interval_modes.py`).
- Correctness gate on every dispatch.
- **A serial A/A** (two builds of ps0 off, 20 reps) inside M1, to freeze the serial statistic that Ruling 6 left
  null.

Per-invocation wall time, measured from log mtimes: rung 18 campaign 180 invocations in 6.0 min, ~2.0 s each; rung
20 interval batch 2652 in 82 min, ~1.85 s; llama L1 140 in 24.5 min, ~10.5 s; llama L2 (serial) 100 in 22 min,
~13 s. Wholectx arms add init (a few 0.1 s). cold adds ~79 ms x 400 dispatches, ~32 s per invocation.

| block | what | arms | n | invocations | device-hours | priority |
|---|---|---|---|---|---|---|
| **M1** | ablation ladder, 8x4 PAD=0 | C, L0, L0', L1, L2, L3, L4, L5, L6, L6', S1, S2, F1, F2, F3 (15), plus a serial A/A pair | 30 (cold 10) | ~470 + 40 | **~0.5** (cold ~0.1 of it) | 1 |
| **E1** | llama 322 e2e, same commit | expand, ps1 off, ps1 column, ps1 span, serial off, serial off + sort, serial column | 20 | 140 | **~0.5** | 2 |
| **M2** | content sweep, 8x4 | PAD in {0, 2000, 8000, 16000} x {bw, write32, loadpdi, ps1 off, ps1 column, ps1 span, F1} | 20 | 560 | **~0.4** | 3 |
| **E2** | decode compute floor | rung 20 union, 12 classes `_data` (plus llama DATA=1 if it builds) | 20 | ~240-400 | **~0.2** | 4 |
| **M3** | width scaling, frozen | COLS in {1, 2, 4, 8} x {bw, write32, L4, ps1 off, ps1 column, F1} | 20 | 480 | **~0.3** | 5 |
| **M4** | real content, rung 17 COLS=8 matmul | ps1 off/column/span, ps0 off/column, floor off + column, plus the incumbents if rung 17 builds under METHOD=write32/loadpdi/EXPAND (check first) | 30 | ~300 | **~0.2** | 6 |
| **E3** | context-length sweep | 2 extra contexts x {expand, ps1 off, ps1 column} | 10 | 60 | **~0.3** | 7 |
| **A** | init/amortized | init reps for L0/L1/L2/L5 at N=8, 16 (from M1 logs if the host records init per invocation; otherwise 10 dedicated invocations per arm) | 10 | ~80 | **~0.1** | with M1 |
| M5 (optional) | unit-cost discriminators: +1 drain at fixed bytes/BDs (H1), +k redundant host ops (H5), heaviest chain last (H2) | 3 pairs | 221 (1-3 us terms) | 1326 | **~0.75** | 8 (needs compiler knobs) |

**Total: ~2.5 device-hours for M1-M4 + E1-E3 + A, ~3.3 with M5.** With validates, smokes, reruns and one block lost
to an intermittent, budget **4-5 device-hours, one day**. Builds dominate calendar time:
- llama: 7 arms x ~21 min, plus ~6 arms per extra context;
- rung 18: ~60 builds, parallelizable via BUILDDIR;
- the forced-sort knob: a small aiecc change with its own lit test, which has to pass device on every changed arm
  before it counts.

n justification: ladder steps and incumbent gaps are 10-700 us. At a between-invocation sd of ~4 us (shim-parallel)
to ~16 ms (serial llama), n=20-30 gives intervals far narrower than the effects. The rung 18 shim-parallel
multicast contrasts (3.7 / 9.9 us) were resolved at n=30. Only terms of 1-3 us (M5) need the power n = 221.

## 6. Cut or demote

- cold and loadpdi as headline baselines. Keep them as context rows ("670x vs cold" invites the strawman objection).
- "Serial multicast removes >50% / 38% of the token." It is mostly the sort, until L4 and S1 are measured.
- The drain ~4 us / ~27 KB unit costs (confounded), and the audit's 70 ns/op and 3.2 us/drain (a fit), unless M5
  measures them.
- The rung 15 table and the rung 18 Phase 2 smoke tables. Superseded by M1-M3; keep only their offline size tables
  (exact).
- L1's duplicate "serial" arms (they are an A/A plus replicates).
- Span as a recommended mode. It has three avoidable costs (audit §4). Keep it as the design-space point that shows
  why the drain discipline and routing churn matter.

## 7. Evaluation-side reviewer objections and the answer each needs

| objection | answer (evidence) |
|---|---|
| Baselines are strawmen | The headline is vs blockwrites (shipped) and write32 (the best host-write delivery on the same overlay), both re-run under the frozen protocol (M1). |
| Trivial compute inflates the ratio | Report floor-inclusive and delivery-only (F1-F3). Add real content (M4, rung 20 part (a)) and the crossover figure. |
| Gains come from the tile sort, not your mechanism | The L4 arm separates them. The sort is then a named feature with its own bar. |
| In-band control is slower than register writes | Yes when serial (L3 vs L2, measured). That is the design consideration: in-band pays only through shim-parallelism (L5). |
| Multicast doesn't matter | Agreed under shim-parallel delivery for this content. M2 shows where it does (heavy identical content), and the audit explains why it doesn't on llama (a host-issue bound, and early chains hiding bytes). |
| Noise, DVFS, warmup | A/A grid (W=1/5/20), positive control recovered at the gate's n, seeded interleaving, paired statistics, validate around every block, default pmode stated. |
| One workload, dummy weights | Timing doesn't depend on weights; logits are bit-identical to expand, and the check is shown able to go red. Add the rung 20 per-class operators and the rung 17 matmul. The context sweep (E3) shows how the saving scales. |
| Overlay setup cost | Amortized metric with repeated init samples (A). Overlay bytes (offline). |
| Compile time | Report it per arm without `--dump-intermediates`. It is ~10x expand on llama today, so this has to be addressed head-on. |
| Deadlock safety is asserted, not shown | Offline wormhole counts with epochs merged (cycles found) vs SAFE with the discipline, on every shipped arm. |

## 8. Prerequisite checks (offline, before any device time)

1. Confirm rung 18's timed interval per arm (does the wholectx arms' interval include the `@empty` reset?) so the
   ladder compares like with like.
2. Rung 18 `DATA=1` builds and `_data` rejects direct writes (it does: Task 5 fix), so F1/F2 work on ctrlpkt arms
   only. Settle F3 for the incumbents.
3. Rung 17 `METHOD=write32|loadpdi` and `EXPAND=1` build at COLS=8. If not, M4 is ctrlpkt-only plus rung 20 part (a).
4. Llama `DATA=1` via `AIECC_EXTRA_FLAGS`, and longer-context builds in amd-iron.
5. The forced-sort knob: lit test, `deliver.py` / `reach.py` / `wormhole.py` on L4, then device PASS before it
   counts.
6. Explain rung 15's par 253 vs rung 18's 115-119 (geometry, TWO_INPUTS, or toolchain). If the rebuild erases the
   gap, record that; if not, it is a finding the paper must address.
