# E1 registered predictions (C1-C5)

Registered with the arm maps, counts and contrasts before any E1 campaign dispatch (the commit is in `README.md`).
Quoted blocks are copied verbatim from the handoff (vault `1-maps/ctrl-pkt/paper-inband-reconfig-handoff-eval.md`
at vault commit `7c33062`, 2026-09-28). Each is followed by:
- the counts it uses, from `counts/` (`arm_counts.py --model6` plus the main table's `bd_writes`, `ctrl_bytes` and
  `ctrl_awaits`; config_1's row unless stated; rung 18's eight configurations have equal counts);
- the numbers to compare against;
- the contrast names in `contrasts_<campaign>.json`.

Superseded for the model report by the profiled predictions of plan revision 4 (Task 12 Step 0c); this registration's qualitative predictions stand.

**Not here:** the P0-5 Llama prediction. It is fitted after C1-C3 (plan Task 12 Step 4).

**Protocol constants.** 1x PAD = **350** (`make sizesweep VAR=PAD VALUES="0 300 350 400"` on `pg1`; busiest lane
2137 / 3937 / 4241 / 4537 words, so +2104 at 350 is the nearest to +2137). **P_max = 16048** (compile bisection,
64-word resolution: 16048 builds and 16112 fails with "allocated buffers exceeded available memory"; ROWS 1, 2 and
4 all build at 16048). Each core keeps 336 words: a 256-word stack, 28 words of I/O buffers and a 52-word .data
region (`e1_pmax_R4_16048`'s `ldScripts_*.ld.script`).

## Open item (not a prediction): the floors
Task 4's four `_data` floors (w32 116, fbw 89, fcp 72, ctrlpkt 66 us, single smoke runs) differed by 66-116 us,
yet their `_data` streams are op-identical (16 W, 16 BW, 8 MW, 8 SYNC, 608 B). C1 measures all ten `_fl` floors
and all ten `_nop` floors paired, at gap60 (contrasts `floor <a>_fl-pg1_fl` and `nop <a>_nop-pg1_nop`).
- If the paired floors agree (every CI includes 0), each arm's own `_fl` is subtracted as registered.
- If they still differ, the difference is attributed before any floor-subtracted number is quoted. Candidates are
  the untimed `_cfg` dispatched before each timed `_data` (its tail, e.g. core start, may still run) and the
  method's host path. The fallback is one floor per geometry (`pg1_fl`).

In either case the raw ratio is reported beside the floor-subtracted one (`e1_analyze.py` prints both).

## C1: the ladder (P0-1, P0-2, P0-3), X5, X6 (`c1_arms.txt`, `contrasts_c1.json`)

### P0-1 (plan section 4)
> - **Prediction** (plan §4), to commit first:
>   - CPR is below every shipped arm.
>   - L0 − L1 ≈ reset (X5) + overlay re-install words.
>   - L1 − L2 ∝ transfers removed × RTT. It is ≈ 0 if #3332 already batches same-tile writes; state which.
>   - L3 shrinks the await term by transfers/columns.
>   - L4 leaves one drain per epoch.
>   - L5 ≈ one RTT.
>   - L6 cuts bytes sharply and time little.
>   - 2×2 A (Y00 `sser`, Y10 `pcs`, Y01 `ps8`, Y11 `p`) is strongly sub-additive. The `t12e` levels give I ≈ +178 us.

> The refuter is either a CPR-versus-baseline CI that includes 1, or a step with no significant change where the plan does not predict ≈ 0. "Together they remove all of it" is judged against the residual floor (the X3a slope × busiest-lane words + the X5 RTT × epochs), not against zero.

Counts (config_1):

| arm | awaits_crit | epochs | transfers | total_words | lane_words | resets | bd_writes | ctrl_awaits |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| L0 `fcp` | 231 | 231 | 231 | 15080 | 1885 | 1 | 247 | 231 |
| L1 `user` | 287 | 287 | 287 | 17096 | 2137 | 0 | 303 | 287 |
| L2 `sser` | 128 | 128 | 128 | 17096 | 2137 | 0 | 144 | 128 |
| L3 `pcs` | 24 | 24 | 128 | 17096 | 2137 | 0 | 144 | 24 |
| L4 `p` | 3 | 3 | 128 | 17096 | 2137 | 0 | 144 | 24 |
| L5 `pg1` | 2 | 2 | 128 | 17096 | 2137 | 0 | 144 | 16 |
| L6 `pcolg1` | 2 | 2 | 112 | 9944 | 1243 | 0 | 128 | 16 |
| S `fbw` | 0 | 0 | 0 | 8160 | 8160 | 1 | 16 | 0 |
| S `w32` | 0 | 0 | 0 | 8832 | 8832 | 0 | 16 | 0 |
| 2x2A `ps8` | 16 | 16 | 128 | 17096 | 2137 | 0 | 144 | 128 |
| X5 `pw2` | 4 | 4 | 128 | 17096 | 2137 | 0 | 144 | 24 |
| X5 `pw4` | 6 | 6 | 128 | 17096 | 2137 | 0 | 144 | 24 |
|  `warm` | 0 | 0 | 0 | 0 | 0 | 0 | 16 | 0 |
|  `bw` | 0 | 0 | 0 | 8160 | 8160 | 2 | 16 | 0 |

| step | Δ (b − a), config_1: awaits_crit, epochs, transfers, total_words, lane_words, resets, bd_writes |
|---|---|
| L0→L1 `fcp`→`user` | awaits_crit +56, epochs +56, transfers +56, total_words +2016, lane_words +252, resets -1, bd_writes +56 |
| L1→L2 `user`→`sser` | awaits_crit -159, epochs -159, transfers -159, total_words +0, lane_words +0, resets +0, bd_writes -159 |
| L2→L3 `sser`→`pcs` | awaits_crit -104, epochs -104, transfers +0, total_words +0, lane_words +0, resets +0, bd_writes +0 |
| L3→L4 `pcs`→`p` | awaits_crit -21, epochs -21, transfers +0, total_words +0, lane_words +0, resets +0, bd_writes +0 |
| L4→L5 `p`→`pg1` | awaits_crit -1, epochs -1, transfers +0, total_words +0, lane_words +0, resets +0, bd_writes +0 |
| L5→L6 `pg1`→`pcolg1` | awaits_crit +0, epochs +0, transfers -16, total_words -7152, lane_words -894, resets +0, bd_writes -16 |

What each step is compared against:
- **L0 → L1** (`fcp` → `user`, #3332 on a resident overlay):
  - Transfers and awaits go *up* by 56 and words by 2016. That is `user`'s self-clear teardown, which #3332 does not
    emit; #3332 instead resets and reloads the overlay on every reconfiguration (1 effective reset per entry).
  - The configuration packets are identical (Task 3), so `user` is #3332's stream on a resident overlay plus
    self-clear. It is kept as L1, and these count differences are the record.
  - Prediction: L0 − L1 ≈ X5 reset (`w32`'s `init_dispatch`) + the overlay re-install (`ctrl_pkt_overlay_copy` PDI
    load) − 56 x RTT. Positive.
  - Derived: overlay re-install = (L0 − L1) − S1, contrast `overlay reinstall (fcp-user)-(fbw-w32)`.
- **L1 → L2** (`user` → `sser`): **#3332 does not batch same-tile writes.** Unsorted serial delivery sends 287
  transfers against the sorted 128 (#3332's own fold: 231 against 128). So L1 − L2 ≈ 159 transfers x serial RTT.
  The `t12e` serial per-await cost, (406.7 − 65.0) / 128 = 2.67 us, gives ≈ +425 us. Its ratio L1/L2 is > 1.
- **L2 → L3** (`sser` → `pcs`): critical awaits 128 → 24, bytes and transfers unchanged. `t12e`: −245 us
  (406.7 → 161.6).
- **L3 → L4** (`pcs` → `p`): 24 → 3 critical awaits, one drain per epoch, at an unchanged payload. `t12e`: −47 us.
- **L4 → L5** (`p` → `pg1`): 3 → 2 epochs. ≈ one RTT: −1.8 to −2.5 us (M0) up to −5.3 us (`t12e` refit's
  per-await coefficient); `t12e` −7.6.
- **L5 → L6** (`pg1` → `pcolg1`): total words −7152 (−42%), busiest lane −894, BD writes −16, transfers −16, awaits
  unchanged. Its lane (2137) is below both knee estimates, so the time saving is only the BD term: 16 x 0.22 ≈
  −3.5 us (`t12e` −3.9).
- **CPR against shipped:** `pg1` < `fbw`, `warm` and `fcp`, with every ratio CI below 1 (contrasts `P4 pg1/fbw`,
  `P4 pg1/fcp`, `P4 pg1/warm`). `t12e` bw 366, warm 2360, pg1 107.
- **2x2 A:** I ≈ +178 us (`t12e`: (114.9 − 182.3) − (161.6 − 406.7) = +177.7), strongly sub-additive; contrast
  `2x2A I (sser,pcs,ps8,p)`.
- **S1, S2, S3:**
  - S1 `fbw` − `w32` > 0, the reset: 1 effective @empty reset per entry (`counts/e1_fbw.resets.txt`: 2 @empty loads
    per entry, alternating devices) and fbw 8160 against w32 8832 CP words. `t12d`: −21.6, whole-context packaging.
  - S2 `w32` − `sser` < 0 (`t12e` −100).
  - S3 `fcp` − `fbw` > 0: #3332 pays 231 serial awaits against blockwrites' CP writes (Task 2 single runs 968
    against 365 us).

### P0-2
> **Acceptance.** It runs in the P0-1 campaign and its reset count is recorded. If one-context packaging cannot be built on rung 18, keep the whole-context arm together with warm and the loadpdi fold, so that the offset is measured in the same campaign, and record why.

- One-context blockwrites is `fbw` (`METHOD=fused_bw`, built). Resets: 2 @empty LOAD_PDIs per entry, 1 effective
  per entry (`counts/e1_fbw.resets.txt`, `e1_fbw.model6.csv`).
- The whole-context `bw` (`METHOD=warm EXPAND=1`) is kept beside it: `bw` − `fbw` is the packaging offset.

### P0-3
Both floors for all 11 P0-1 arms:
- `fcp` `user` `sser` `pcs` `p` `pg1` `pcolg1` `fbw` `w32` `ps8` have `_fl` (DATA_ENTRY=1) and `_nop`
  (EMPTY_ENTRY=1, the same build).
- `warm`'s run-only floor is `warm_N1` (NUM=1: the same context and PDI repeated). warm has no empty-dispatch floor:
  the whole-context host's dispatch is a context switch. It is stated as such.

### X5 (P1-3; P0 under amendment 2)
> **X5: primitives.** One shim-DMA start plus await with a tiny payload (the RTT), and one empty-image load (the partition reset), each with median and CI. The prediction is RTT ≫ the CP's per-word cost.

- RTT = the per-wave slope over `p`, `pw2`, `pw4` (contrast `X5 RTT per wave (p, pw2, pw4)`). Counts: critical
  awaits 3 / 4 / 6 at an unchanged payload (17096 words, 128 transfers).
- `PROBE_WAVES=1` is a no-op in common.mk (`filter-out 0 1`), so W=1 is `p` itself.
- Predicted slope: 1.8-2.5 us per wave (M0).
- Partition reset = `w32`'s `init_dispatch`, a pure `@empty` load, in every `w32` run's report.
- The CP's per-word cost is `w32`'s level over its 8832 CP words (≈ 0.027 us per word from `t12e`'s (306.7 −
  65.0) / 8832); RTT ≫ that per-word cost.

### X6 (P1-5)
> 5. **X6: overlay cost.**
>    - Steady-state kernel time with the configuration resident, standalone against under the pinned overlay, on Micro-8x4 and the matmul.
>    - The matmul's packetized leg against a circuit control.
>    - The install time (from the RunPool setup split).
>    - Hops changed, rule slots used and legs packetized.
>    - The prediction is within noise. A significant slowdown must be amortized in X8.

- Micro-8x4: `pg1_fl` against `w32_fl`, with the same data path. The contrasts are `X6 pg1_fl-w32_fl` and the ratio
  `X6 pg1_fl/w32_fl (floors: _nop)`.
- Matmul: `r17cp_fl` against `r17w32_fl`. Rung 17 at its default geometry (COLS=2), DATA=1, timed DATA_ENTRY=1.
  - write32 keeps the circuit leg, so this pair is also the packetized-leg-against-circuit control.
  - Rung 17 had no DATA method gate to lift: `METHOD=write32 DATA=1` builds as is, with a split
    `sequence_cfg/_data/_clr` and `nop`.
- Offline counts: `counts/x6_routing.txt` (`x6_routing.py`, standalone = the write32 fold's config devices, overlay =
  the ctrlpkt fold's). Prediction: within noise, so every X6 CI includes 0.
- Install time: the `init_ctx`, `init_kernel`, `init_run` and `init_dispatch` laps in every run's report, tabulated
  per arm from C1's logs.

## C2a: MC-1 regime map and MC-2 matmul (`c2a_arms.txt`, `contrasts_c2a.json`)

C2 is split into C2a (MC-1 + MC-2, 77 labels) and C2b (P0-6 + X3b, 33 labels), because one session would be 110
labels x 40 reps. Each campaign has an A/A pair (`aa_mc`, `aa_anc`) and the shared anchor arm, `ROWS=4 PAD=0` in both
modes: `mc_R4_{off,col}_P0` in C2a and `anc_{off,col}` in C2b, both on `e1_pg1` / `e1_pcolg1`. MC-1 and MC-2 share
C2a.

### MC-1 (P0-8)
> - **Prediction (commit before the run).** Saving = 0 below the knee, then the lane slope × words removed above it, plus 0.22 µs per BD removed. Use both knee estimates on record (2000-2400 words from `rgr18`/`kdr18`; 4100 from the `t12e` joint fit) and state which the data picks. The saving grows with rows and is flat in width.
> - **Refuted if** the saving tracks total bytes removed below the knee, is nonzero at 1 row, or depends on width.

> - **Negative control.** At 1 row a column has one core, so there is nothing to replicate. Confirm the off/column counts at `ROWS=1` are identical, or nearly; the saving must then be zero within its CI. If the counts differ, record how.

Predicted saving (column − off, us; negative = column faster) per point, from the counts:
- saving = −[slope x (max(0, lane_off − K) − max(0, lane_col − K)) + 0.22 x (BD_off − BD_col)];
- three (K, slope) settings: the `rgr18`/`kdr18` knee at both ends of its 2000-2400 range with `t12e`'s
  ~1.15 us per 1000 words, and the C6 refit's knee 4100 with its 0.88.

The data picks the knee through `model_fit.py knee` on level − geometry floor.

| point | lane off → col | total words off → col | BD off → col | K=2000, 1.15 us/1000 | K=2400, 1.15 us/1000 | K=4100, 0.88 us/1000 |
|---|---|---|---|---:|---:|---:|
| R1 P0 | 559 → 559 | 4472 → 4472 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R1 P100 | 709 → 709 | 5672 → 5672 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R1 P200 | 859 → 859 | 6872 → 6872 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R1 P400 | 1159 → 1159 | 9272 → 9272 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R1 P800 | 1759 → 1759 | 14072 → 14072 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R1 P1600 | 2959 → 2959 | 23672 → 23672 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R1 P4096 | 6703 → 6703 | 53624 → 53624 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R1 P8000 | 12559 → 12559 | 100472 → 100472 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R1 P16048 | 24631 → 24631 | 197048 → 197048 | 72 → 72 | -0.0 | -0.0 | -0.0 |
| R2 P0 | 1061 → 763 | 8488 → 6104 | 96 → 96 | -0.0 | -0.0 | -0.0 |
| R2 P100 | 1361 → 913 | 10888 → 7304 | 96 → 96 | -0.0 | -0.0 | -0.0 |
| R2 P200 | 1661 → 1063 | 13288 → 8504 | 96 → 96 | -0.0 | -0.0 | -0.0 |
| R2 P400 | 2261 → 1363 | 18088 → 10904 | 96 → 96 | -0.3 | -0.0 | -0.0 |
| R2 P800 | 3461 → 1963 | 27688 → 15704 | 96 → 96 | -1.7 | -1.2 | -0.0 |
| R2 P1600 | 5861 → 3163 | 46888 → 25304 | 96 → 96 | -3.1 | -3.1 | -1.5 |
| R2 P4096 | 13349 → 6907 | 106792 → 55256 | 96 → 96 | -7.4 | -7.4 | -5.7 |
| R2 P8000 | 25061 → 12763 | 200488 → 102104 | 96 → 96 | -14.1 | -14.1 | -10.8 |
| R2 P16048 | 49205 → 24835 | 393640 → 198680 | 96 → 96 | -28.0 | -28.0 | -21.4 |
| R4 P0 | 2137 → 1243 | 17096 → 9944 | 144 → 128 | -3.7 | -3.5 | -3.5 |
| R4 P100 | 2737 → 1393 | 21896 → 11144 | 144 → 128 | -4.4 | -3.9 | -3.5 |
| R4 P200 | 3337 → 1543 | 26696 → 12344 | 144 → 128 | -5.1 | -4.6 | -3.5 |
| R4 P400 | 4537 → 1843 | 36296 → 14744 | 144 → 128 | -6.4 | -6.0 | -3.9 |
| R4 P800 | 6937 → 2443 | 55496 → 19544 | 144 → 128 | -8.7 | -8.7 | -6.0 |
| R4 P1600 | 11737 → 3643 | 93896 → 29144 | 144 → 128 | -12.8 | -12.8 | -10.2 |
| R4 P4000 | 26137 → 7243 | 209096 → 57944 | 144 → 128 | -25.2 | -25.2 | -20.1 |
| R4 P4096 | 26713 → 7387 | 213704 → 59096 | 144 → 128 | -25.7 | -25.7 | -20.5 |
| R4 P8000 | 50137 → 13243 | 401096 → 105944 | 144 → 128 | -45.9 | -45.9 | -36.0 |
| R4 P16048 | 98425 → 25315 | 787400 → 202520 | 144 → 128 | -87.6 | -87.6 | -67.9 |
| C1 R4 P0 | 2137 → 1243 | 2158 → 1264 | 25 → 23 | -0.6 | -0.4 | -0.4 |
| C1 R4 P4000 | 26137 → 7243 | 26158 → 7264 | 25 → 23 | -22.2 | -22.2 | -17.1 |
| unmerged R4 P0 | 2137 → 1243 | 17096 → 9944 | 144 → 128 | -3.7 | -3.5 | -3.5 |
| unmerged R4 P1600 | 11737 → 3643 | 93896 → 29144 | 144 → 128 | -12.8 | -12.8 | -10.2 |
| unmerged R4 P4000 | 26137 → 7243 | 209096 → 57944 | 144 → 128 | -25.2 | -25.2 | -20.1 |

- **Pairs** (`counts/mc_pairs.txt`):
  - ROWS=1: every pair is identical in every count, as the negative control requires.
  - ROWS=2: only `ctrl_bytes` and the busiest lane differ (as `kdr18`).
  - ROWS=4, and COLS=1: BD writes, transfers and CP bytes also drop, by 16 at COLS=8 and by 2 at COLS=1.
  - So the 4-row points cannot attribute a saving to bytes alone; the BD and lane terms are fitted jointly.
- **Refuters.** A 1-row saving CI that excludes 0 (`MC-1 save R1 P*`). A saving below the knee that tracks total
  words removed, not the BD term. A width dependence: the `width: save(C8)-save(C1) P0/P4000` CI excludes 0.
  - The width test needs care. Width leaves the lane term unchanged (the same busiest lane at COLS 1 and 8), but
    the BD term scales with columns: 16 against 2 BDs removed, so the formula predicts save(C8) − save(C1) ≈ −3.1 us
    at both PADs.
  - So "flat in width" reads as the lane part: a width interaction within ≈ −3 us of 0 is the BD term, not a
    refutation.
- **Reported:** the smallest PAD per ROWS whose saving CI excludes 0 (`first_excl0`); the rows interactions
  (`rows: save(R4)-save(R1)`, which grows with PAD); and 2x2 B (below).

### 2x2 B (P2, moved into MC-1)
> **2×2 B above the knee.** `p` and `pcol` (unmerged) at the PAD above the knee used for `pg1`/`pcolg1`, in one campaign with all four cells. The prediction is additive (the CI on I includes 0). At PAD 0 the `t12e` levels already give I ≈ +1.2.

- Cells: `mcB_off_P*` (p), `mc_R4_off_P*` (pg1), `mcB_col_P*` (pcol) and `mc_R4_col_P*` (pcolg1), at PAD 0, 1600
  and 4000.
- Prediction: every `2x2B I P*` CI includes 0.
- R4 PAD 4000 is added to the map for this reason, and for the width control.

### MC-2 (P0-8): the whole-array matmul, rung 17
> - **Prediction (commit before the run),** from MC-1's committed model and the matmul's counts.

MC-1 and MC-2 share C2a, so this prediction comes **from a pre-C2 model**. The headline model is the **C6 refit**,
the same one the MC-1 table's K=4100 column uses:
- 55.8 us + 5.47 us per critical await + 0.88 us per 1000 busiest-lane words above 4100 + 1.23 us per column +
  0.22 us per BD write (`docs/sdd/t12/c6_refit.txt`);
- awaits and columns are equal within each off/column pair, so the predicted saving is
  −[0.00088 x (max(0, lane_off − 4100) − max(0, lane_col − 4100)) + 0.22 x (BD_off − BD_col)].

| width | lane off → col | BD off → col | awaits_crit off, col | **predicted saving col − off, C6 refit (us)** | context: MC-1 formula at K=2000 / 2400 (1.15 us/1000) | context: 3-term t12e fit (K=9300) |
|---|---|---|---|---:|---|---:|
| C2 | 4401 → 1863 | 48 → 44 | 3, 3 | **−1.1** | −3.6, −3.2 | −0.9 |
| C4 | 5940 → 2268 | 88 → 80 | 3, 3 | **−3.4** | −6.0, −5.8 | −1.9 |
| C8 | 6108 → 2436 | 160 → 144 | 3, 3 | **−5.3** | −7.7, −7.7 | −3.7 |

- **Acceptance is judged against the C6-refit column.** The paired saving per width (`MC-2 save C2/C4/C8`) is set
  beside −1.1 / −3.4 / −5.3 us.
- Two other columns are labelled context only:
  - the MC-1 formula at the handoff's other knee, 2000-2400;
  - a new 3-term fit on `t12e`: `model_fit.py fit` on `counts/t12e_points.json`, output
    `counts/t12e_refit.txt`: 5.32 us per await + 0.232 per BD + 0.00096 per word above K=9300, LOO worst 96%.
    Its knee lies above every matmul lane, so it reduces to the BD term.
- A refit from MC-1 is not used, because MC-1 and MC-2 share C2a.

Correctness is gated by rung 17's own check.

## C2b: P0-6 knee (write32, `sser`, `p`) and X3b (`c2b_arms.txt`, `contrasts_c2b.json`)

### P0-6
> - **Prediction.**
>   - CPR is flat to a knee, then linear with the busiest lane's slope (`t12e`: ~1.15 us per 1000 words; C6 refit: knee ~4100 words).
>   - Serial rises from PAD 0.
>   - The write32 slope is the CP byte rate.

> The refuter is either time tracking total bytes at PAD 0, or multicast saving significant time below the knee.

PAD ∈ {0, 1x = 350, 700, 1400, 2800, 5600 (16x), 4096, P_max = 16048}. Busiest lane and total words per point
(config_1):

| PAD | w32 lane / total | sser lane / total | p lane / total |
|---:|---|---|---|
| 0 | 8832 / 8832 | 2137 / 17096 | 2137 / 17096 |
| 350 | 20032 / 20032 | 4241 / 33928 | 4241 / 33928 |
| 700 | 31232 / 31232 | 6337 / 50696 | 6337 / 50696 |
| 1400 | 53632 / 53632 | 10537 / 84296 | 10537 / 84296 |
| 2800 | 98432 / 98432 | 18937 / 151496 | 18937 / 151496 |
| 4096 | 139904 / 139904 | 26713 / 213704 | 26713 / 213704 |
| 5600 | 188032 / 188032 | 35737 / 285896 | 35737 / 285896 |
| 16048 | 522368 / 522368 | 98425 / 787400 | 98425 / 787400 |

- The CPR arms (`pg1`, `pcolg1`) are in MC-1, on the same PAD grid plus 100-800.
- **Serial rises from PAD 0:** `P0-6 sser P350-P0` > 0.
- **The write32 slope is the CP byte rate:** each PAD word adds 32 CP words (one per core; the table: 8832 →
  20032 at PAD 350). `t12e`: (534.1 − 306.7) / 1600 = 0.142 us per PAD word, and (866.3 − 534.1) / 2400 = 0.138 up
  to PAD 4000. That is ≈ 4.4 ns per CP data word, linear over the whole range. It is well under the 0.027 us per word
  at PAD 0, where the words are register writes, not blockwrite data.
  Contrast: `P0-6 w32 us per PAD word (all)`; predicted 0.14.
- **`p`:** flat to a knee, then the lane slope (1.15 us per 1000 lane words, 6 lane words per PAD word ≈ 0.0069 us per
  PAD word above it).

### X3b (P1-1)
> 1. **X3b: awaits at fixed bytes.** `p` at PAD 0 with k ∈ {1, 2, 4, one per tile}, paired. Today k = 2 and 4 are single runs only. The prediction is linear in k with a slope ≈ RTT; the refuter is a slope that is not significant.

| label | k | awaits_crit | epochs | transfers | lane_words |
|---|---:|---:|---:|---:|---:|
| `p` | 1 | 3 | 3 | 128 | 2137 |
| `ps2` | 2 | 6 | 6 | 128 | 2137 |
| `ps4` | 4 | 12 | 12 | 128 | 2137 |
| `ps6` | 6 | 16 | 16 | 128 | 2137 |
| `ps8` | 8 | 16 | 16 | 128 | 2137 |

- k=1 is `p` itself (`PROBE_SPLIT=1` adds no flag).
- `ps6` is byte-identical to C1's `ps8` (`artifact_diff.py`): the split is capped at a column's BDs per phase, so
  both reach one await per tile (16 critical). The X3b points are critical awaits 3, 6, 12 and 16.
- **Prediction:** linear in critical awaits, with a slope ≈ RTT = M0's recorded 1.8-2.5 us per drain; the refuter is
  a slope CI that includes 0.
- Contrasts: `X3b us per k` and `X3b us per critical await`.

## C3: X4 column scaling (`c3_arms.txt`, `contrasts_c3.json`)
> 2. **X4: column scaling.**
>    - Seven arms: blockwrites (one context), write32, #3332, `sser`, `pcs`, `p` and `pg1`, each at {1, 2, 4, 8} columns, 4 rows, with the partition held at 8 columns (confirm that `COLS<8` does this).
>    - Predictions: serial and column-sequential are linear in columns. Parallel and CPR are nearly flat. Blockwrites is a flat reset plus a term linear in tiles.
>    - **Flag:** `t12e` CPR already reads 73.4/76.1/84.9/107.3 us, which is roughly linear. The paper must set its "nearly flat" threshold before this runs, and report crossovers honestly.

- **Registered ruling:** no flatness threshold. X4 reports every arm's level per COLS and its per-column slope with
  CIs, as measured.
- **The one registered claim: CPR scales best.** For each other arm, `X4 claim <a>-pg1 slope` has a bootstrap CI
  above 0.
  - An arm whose CI includes 0, or lies below it, is flagged first, as a refutation.
  - Crossovers in level (an arm cheaper than CPR at some COLS, `X4 <a>-pg1 C<c>`) are reported as measured.
- The paper's wording follows the measured curve (`t12e` CPR: 73.4 → 107.3 us, not flat).
- The partition stays full npu2 at every COLS: gen.py uses the current device (`t12_wC1_w32_P0/design_c1.mlir:2`).
- Counts per COLS (critical awaits / busiest lane / total words / BD writes):

| arm | C1 awaits_crit / lane / total / bd | C2 awaits_crit / lane / total / bd | C4 awaits_crit / lane / total / bd | C8 awaits_crit / lane / total / bd |
|---|---|---|---|---|
| `fbw` | 0 / 1020 / 1020 / 2 | 0 / 2040 / 2040 / 4 | 0 / 4080 / 4080 / 8 | 0 / 8160 / 8160 / 16 |
| `w32` | 0 / 1104 / 1104 / 2 | 0 / 2208 / 2208 / 4 | 0 / 4416 / 4416 / 8 | 0 / 8832 / 8832 / 16 |
| `fcp` | 35 / 1885 / 1906 / 37 | 63 / 1885 / 3788 / 67 | 119 / 1885 / 7552 / 127 | 231 / 1885 / 15080 / 247 |
| `sser` | 23 / 2137 / 2158 / 25 | 38 / 2137 / 4292 / 42 | 68 / 2137 / 8560 / 76 | 128 / 2137 / 17096 / 144 |
| `pcs` | 10 / 2137 / 2158 / 25 | 12 / 2137 / 4292 / 42 | 16 / 2137 / 8560 / 76 | 24 / 2137 / 17096 / 144 |
| `p` | 3 / 2137 / 2158 / 25 | 3 / 2137 / 4292 / 42 | 3 / 2137 / 8560 / 76 | 3 / 2137 / 17096 / 144 |
| `pg1` | 2 / 2137 / 2158 / 25 | 2 / 2137 / 4292 / 42 | 2 / 2137 / 8560 / 76 | 2 / 2137 / 17096 / 144 |

- Shapes, as counts predict them:
  - `sser` and `pcs` add awaits linearly in columns.
  - `p` and `pg1` keep their awaits constant; only issue and BD writes grow.
  - `w32`, `fbw` and `fcp` add CP words (fcp also awaits) linearly in tiles.

## C5: falsifiers (P0-7, `c5_falsifiers.txt`)
> - **Prediction.** Every probe fails at some count, and the default build always passes.

> **How it will be read.** Table 1. A probe that passes at 16 moves its duty to "leave dirty". Absence of failure over the orderings is evidence, not proof.

- Expected modes per cell are in `c5_falsifiers.txt` (E3 and Task 6). Probe builds against their defaults:
  `counts/c5_probe_diff.txt`. A probe identical to its default has a vacuous cell, recorded N/A.
- The rung 18 port cell is N/A for that reason (Task 6).

## Amendment 2 items not registered here
The handoff's amendment 2 and its 2026-09-28 additions are not in this registration:
- span of width w in MC-1 and MC-2;
- HB, the host-bandwidth experiment;
- MF, the model-form sweeps;
- every reproducer arm's predicted time from profiled constants.

Task 11's brief and rulings do not include them. They need a controller ruling and, if adopted, a separate
registration before their own campaign.
