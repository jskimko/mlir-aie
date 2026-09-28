# T12 — the paper's frozen evidence campaign (registered 2026-09-28, before any device run)

The paper workspace's request is vault `paper-inband-reconfig-handoff-impl` (2026-09-27). It is amended by vault
`paper-inband-reconfig-findings-2026-09-28` §3.

- **Campaign commit:** mlir-aie `c227b873e`; all 47 builds `t12_<arm>` in rung 18. `t12_arms.txt` holds the arm map;
  the `counts/` CSVs are from `arm_counts.py`.
- **Offline gates:** 175/175. That covers `sync_sat`, `deliver`, `wormhole` and `reach` on every ctrlpkt arm (the
  part entries too on the `DATA=1` floor arms) and the G1 order check (27/27, bad=0).
- **Protocol:**
  - default power mode;
  - `HARNESS_PREGAP_US=60` for every arm (fixed occupancy), with the P0 headline block also at the natural gap;
  - interleaved, 40 reps, a seeded shuffle, `WARMUP=20 ITERS=30`;
  - per-invocation mean and median (q10 beside it);
  - paired bootstrap 95%;
  - `xrt-smi validate` bracket and a kernel-journal check.

## Registered predictions
The quantitative predictions are `t12_predictions.json` / `.txt`, from `t12_predict.py`, for the shim-parallel
arms under gap60. The model takes its parameters from pre-T12 data only; its header lists them.

Qualitative predictions, all under gap60:

| test | prediction | refuted if |
|---|---|---|
| **Matched-await (C3)** | `ps8_P0` (16 critical awaits, 128 total) ~217 us, about half of sorted serial `sser_P0` (128 critical, ~400 us); `ps8_P0` - `p_P0` ~ +91 us | - |
| **Study 1 (await x size)** | additive: `pg1s8` - `pg1` ~ +70 us at PAD 0, 4000 and 8000 | the PAD 8000 difference is < 35 us (the max model: awaits hidden under lane time) |
| **Study 2 (width x rows)** | ~7.5 us per column at both sizes; PAD 4000 - PAD 0 constant across widths (the per-column lane is unchanged); rows raise time through the busiest lane above ~2400 words | - |
| **Matched-words point** | `wR1m_pg1` (lane 2137 = R4's, 72 BDs) ~ R1 PAD 0, not R4 | - |
| **Study 3 (multicast x rows)** | `off` - `column` saving: R1 0/0 us, R2 0/9.5, R4 5.6/33.9 (PAD 0/4000); at COLS 1 R4 0.7/29.1; grows with rows, roughly flat with width | the saving is flat in rows |
| **Incumbents** | `w32_P0` < `bw_P0` (reset removed; C1 "little alone"); `sser_P0` > `w32_P0` (C2); `pg1_P0` ~ 1/3 of `bw_P0` (headline) | - |

The packaging offset is `warm` - `lpdi` fold. The floors are ctrlpkt `DATA=1` and `warm_N1`/`lpdi_N1` (NUM=1:
same-context and same-PDI repeat). write32 and whole-context blockwrites cannot express a null reconfiguration:
every entry rewrites the full configuration.

## Amendment (2026-09-28): campaign restarted at `3a6616cd6`, with the column-sequential arm
- **Why the first run stopped.** The first launch (`t12c`, at `c227b873e`) stopped at rep 5 with NOTRUN, before any
  dispatch. I briefly edited `common/common.mk` while it ran, so one invocation's `make all` saw a stale `test.exe`.
  The campaign's no-rebuild guard refused it, and validate was 3/3. Its reps 1-4 are discarded.
- **What changed.** The column-sequential probe landed as `3a6616cd6` (`--ctrlpkt-probe-column-seq`,
  `PROBE_COLSEQ=1`; default emission byte-identical, lit 71/71). All arms were rebuilt at that commit and compared bin
  for bin with the gated, device-checked `c227b873e` builds (below). The campaign `t12d` runs at `3a6616cd6`.
- **New arm `pcs_P0`:** column-parallel's per-column chains, the same BDs, payload and awaits, one column at a time.
  - Counts: 24 awaits, all on the critical path (3 phases x 8 columns), against `p_P0`'s 3.
  - **Prediction (registered before its device run):** my model gives ~205-273 us: `p_P0` + 21 extra sequential
    drains x (per-drain cost 2.5-7 us + exposed chain time ~1.2 us). The paper's advisor estimate is ~185 us.
  - **Reading:** serial -> column-sequential is the chaining step; column-sequential -> parallel is the concurrency
    step.

## Results (campaign `t12d`, mlir-aie `3a6616cd6`, 2026-09-28, npu2, default power mode)

60 labels x 40 reps, seed 2013. **2400/2400 PASS**, with each dispatch's correctness check. `xrt-smi validate` 3/3
before and after, 0 kernel lines. A/A drift -0.5 us (gap60) and -0.0 us (natural), both CIs including 0. Parsed:
`t12d_result.txt`, `t12d_result_extra.txt`. Predicted against measured: `t12_pred_vs_meas.txt`.

Unless stated, every figure is gap60, the median of per-invocation medians, paired over reps, bootstrap 95%. q10 and
the mean are in the parsed files.

**Headline (8x4, PAD 0)**
- Column-parallel + merged enable: **119.2 us** [118.9, 124.1].
- Against blockwrites (396.4 us): **-273 us (-69%, 3.3x)**; -277 at the natural gap.
- Against the warm context switch (2410 us per switch): **-2289 us (20x)**.
- With within-column multicast: 118.4 us, -278.5 against blockwrites.

**C1-C3**

| claim | contrast | result |
|---|---|---|
| C1 | write32 - blockwrites | -21.6 us [-25.6, -10.7] (-5%); -76.8 at the natural gap (-20%) |
| C1 | packaging offset (null floors `warm_N1` - `lpdi_N1`) | +0.4 us [-0.8, +1.3]: none, so the C1 pair needs no correction |
| C2 | sorted serial - write32 | +37.1 us [+35.4, +41.2]; +144 at the natural gap |
| C3 | parallel (k=1) - sorted serial | -288 us (-70%) |
| C3 split | chaining: column-sequential - sorted serial | **-238.5 us (83%)** [-243.3, -237.6] |
| C3 split | concurrency: parallel - column-sequential | **-49.8 us (17%)** [-51.0, -47.5] |
| C3 matched awaits | `ps8` (128 awaits over 8 lanes) - sorted serial (128 on one lane) | -221 us (192.6 against 413.2) |
| C3 | `ps8` - k=1 | +67 us |

Column-sequential measured 173.1 us. The prediction was 205-273 (my model) and ~185 (advisor).

**Merged enable (ablation):** -3.4 us [-5.0, -2.2] (`off`) and -3.5 (`column`); -4.4 at the natural gap.

**C5, multicast** (merged enable on both):

| point | gap60 | natural gap |
|---|---|---|
| 8x4 PAD 0 | -1.2 us [-3.4, -0.5] | -7.1 |
| PAD 1600 | -8.5 | - |
| PAD 4000 | -20.9 | - |
| serial | -23.0 | - |

**Study 1 (await x size):** `s8` - k=1 is +52.7 / +54.4 / +53.4 us at PAD 0 / 4000 / 8000. **Constant, so the
awaits are additive, not hidden under lane time (max).** The registered additive shape holds; the refutation clause
(< 35 us at PAD 8000) is not met. The size was predicted at +70.

**Study 2 (width x rows)**
- **Width:** COLS 1 -> 8 adds +35.1 us at PAD 0 and +39.9 at PAD 4000, about 5 us per column (predicted 7.5). It is
  not flat in width. The PAD cost is nearly width-independent (C1 +19.7, C8 +25.9).
- **Rows:** R4 - R1 is +19.7 at PAD 0 and +39.2 at PAD 4000.
- **Matched words:** R4 PAD 0 against R1 PAD 1052, with the same busiest lane (2137 words): +19.9 us. So tile count
  costs ~0.28 us per BD beyond the busiest lane.
- **Knee slope** at 8x4 with the merged enable, gap60: ~1.15 us per 1000 busiest-lane words above 2400 (119 -> 174
  us over 2137 -> 50137 words).
- **write32 width:** COLS 1 -> 8 adds +278 us, against ctrlpkt's +35.

**Study 3 (multicast x rows), `column` - `off` saving:**

| geometry | PAD 0 | PAD 4000 |
|---|---|---|
| R1 | +0.5 | +0.2 |
| R2 | +0.5 | -14.8 |
| R4 | -1.2 | -20.9 |
| COLS 1, R4 | -1.2 | -19.7 |

**The saving grows with rows and is flat with width, the registered shape.** The model over-predicted its size
(R4 PAD 4000: 34).

**Model (C6).** The registered model, with parameters from pre-T12 data only, errs 5.7% by median (worst 19.5%) over
the 30 shim-parallel arms. It over-predicts the lane slope (1.5 against 1.15), the per-column term (7.5 against 5)
and the multicast saving at large lanes.

**Llama (E4, `l3_llama.py`, 20 interleaved reps, default per-token `main:init`).** 60/60 PASS, no recompiles,
validate 3/3, 0 kernel lines.
- Shipped: 124.6 ms/token.
- **Column-parallel + merged enable against shipped: -18.66 ms/token [-18.80, -18.44] (-14.98%)**, 20/20 negative.
- With within-column multicast: -18.60 ms (-14.94%).
- **`column` - `parallel` (both merged enable), paired in one session: -102 us/token [-164, -12].** The earlier 290
  was the difference of two separate pairs; the knee model's 237-289 over-predicts this by 2-3x.
- **Correctness:** logits bit-identical to shipped for both arms (`l3_correct.sh`), and the rebuilt shipped path
  matches the earlier reference.

**E3 (correctness)**
- **Offline:** the gate suite, including the planted BD-merge defects (red as required), passes 180/180 at the
  campaign commit. The merged-enable checker's negative controls pass in lit
  (`ctrlpkt_core_start_check.mlir`, `ctrlpkt_expand_core_gated.mlir`).
- **Device falsifiers:** not re-run. Only pinning-off has a flag (`--ctrlpkt-pinned-overlay=off`), and it works by
  forcing a command timeout. The others were historical defects, since fixed, recorded at their commits. With no
  device reset available, re-running wedge-inducing tests unattended was declined. Poison tests are not built.

**Not built:** the loadpdi fold fails correctness on current firmware (see the device check); the arrival probe
(optional).

## Correction (2026-09-28): the loadpdi failure and a host-side overhead in every T12 number
The loadpdi fold failure was the harness, not the firmware: a fresh `xrt::run` per dispatch lets XRT >= 2.23 reuse
the previous run's PDI buffer address, and the firmware then skips the load. The same pattern also timed a full
buffer sync inside every dispatch's `start()`. The hosts now keep one run per entry (rung 18 README, "Correction
(2026-09-28)"). A paired A/B on T12's own ELFs (20 reps, gap60) moves the ctrlpkt arms by -5 to -14 us
(`pg1_P0` -10.8 [-14.3, -2.9]); `w32`, `bw` and `warm` move within their intervals. T12's figures stand as measured
under the old host; the campaign is re-run under the new protocol.
