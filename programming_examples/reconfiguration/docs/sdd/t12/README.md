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

## Results under the RunPool host (campaign `t12e`, mlir-aie `1b7a0ae5b` hosts over the `3a6616cd6` ELFs, 2026-09-28)
- **Setup.** T12's 60 labels plus `g_lpdi_P0` / `n_lpdi_P0` (`t12e_arms.txt`), 40 reps, seed 2028, through
  `lv_campaign.py`, with the same protocol as `t12d`. Each build dir kept T12's host as `test.exe.t12host`. Only
  `test.exe` was rebuilt, and all 48 dirs' ELFs are byte-identical to T12's.
- **Outcome.** 2480/2480 PASS on the first try; validate 3/3 before and after. The kernel journal has only a USB
  headset and a Bluetooth mouse connecting at 12:09, with no NPU or driver lines. A/A: gap60 median -0.3 us, natural
  -0.5.
- **Output.** `t12e_result.txt`: levels, the paired contrasts and the extra lines.
- **Reading across campaigns.** Contrasts are paired within one campaign. Absolute levels also moved between `t12d`
  and `t12e` by more than the paired host A/B explains (write32 375 -> 307 us against an A/B of -15), so part of that
  shift is session-to-session. The host effect on its own is the A/B in the rung 18 README, "Correction
  (2026-09-28)".

| claim | `t12d` (old host) | `t12e` (RunPool host), gap60 median [95%] |
|---|---|---|
| **Headline** `pg1` - `bw` | 119.2 vs 396.4 us: -69%, 3.3x | 107.3 vs 366.2 us, paired -260.3 [-260.8, -258.0]: **-71%, 3.4x**; vs `warm` 2360 us: **22x** |
| **C1** write32 - blockwrites | -21.6 us (-5%) | -55.6 [-57.5, -53.1] (-15%). With the packaging offset below removed, about -28 us (-8%) is the reset itself (derived) |
| **C2** sorted serial - write32 | +37 | +96.5 [+92.8, +99.3] |
| **C3** parallel - sorted serial | -288 (chaining 83% / concurrency 17%) | -292.5 [-294.2, -289.9]. From levels (not paired): chaining `pcs` - `sser` -245 (84%), concurrency `p` - `pcs` -47 (16%) |
| **C3** matched awaits `ps8` - `sser` | 192.6 vs 413.2 | -222.2 [-225.2, -220.0] (182.3 vs 406.7) |
| **C4** width C8 - C1 (P0 / P4000) | ~+35 | +34.1 / +31.2 (about 4.5 us per column); rows R4 - R1 +16.6 / +32.6 |
| **C5** multicast R4 (P0 / P4000) | -1.2 / -20.9 | -2.6 [-5.9, -1.6] / -15.5 [-17.3, -13.5]; R2 P4000 -10.4; R1 ~0; COLS 1 R4 P4000 -18.2 |
| **C6 / study 1** `s8` - `k1` at P0 / 4000 / 8000 | a constant +53 | **+63.1 / +55.1 / +47.0**: additive (above the 35 us max-model threshold), but it falls about 16 us from P0 to P8000 |
| **Merged enable** `pg1` - `p` | -3.4 | -6.7 [-8.4, -5.2] |
| **Packaging offset** `warm` - loadpdi fold, P0 | not measured (the fold was broken); null floors +0.4 | **+27.8 [+19.5, +34.7]** (natural gap +24.6); null floors -1.5 [-2.9, +0.8] |
| loadpdi fold `lpdi_P0` | FAIL | **2336.5 us** per switch |

- **What changes for the paper.**
  1. The headline holds, and grows slightly (-71%, 3.4x).
  2. The null floors do not show the packaging offset: a real switch between whole contexts costs about 28 us more than
     the same PDI reload inside one context. That offset is part of C1, and C1 changes from "-5%, little alone" to
     -15% raw and about -8% once the offset is removed.
  3. C6's additive term is not constant in payload.
  4. C2 and the merged enable are larger than `t12d` measured.

## E3 correctness falsifiers (2026-09-28)
The handoff asked for each one-line reason's falsifier to be re-run where it fails safely (a completed mismatch), and
for the rest to be recorded with their commits (M°).

| obligation removed | recorded failure | status |
|---|---|---|
| memtile DMA reset | 24 mismatches, no timeout (rung 11) | **re-run on device**: probe `PROBE_NODMARESET=1`, ctrlpkt and write32 each FAIL 24 mismatches 2/2; default PASS (rung 11 README) |
| pinning (`--ctrlpkt-pinned-overlay=off`) | command timeout: control never arrives | **re-run on device (2026-09-28)**: `test_whole_array_matmul.py` (whole-array matmul, 2x4). Pinning on: PASS, result correct. Pinning off: the dispatch fails with a firmware TDR (`aie2_tdr_detect`, kernel 13:51:48); validate green after, so the device recovered on its own |
| circuit-connect teardown (packet-only teardown) | rung 09: FAIL at 8 and 16 reconfigurations. The record says "corrupt" in the README and "wedges" in the Makefile | **re-run on device**: probe `PROBE_NOCIRCUIT=1`, ctrlpkt NUM 4 PASS, NUM 8 FAIL 42 mismatches, NUM 16 FAIL 96; write32 NUM 16 FAIL 89; defaults PASS. The mode is a completed mismatch |
| one tile per control BD (merged tiles) | "all-zero output" (code comment only) | **re-run on device**: probe `PROBE_MERGETILES=1`, rung 18 2x4 NUM=4, shim-parallel and serial: both wedge (TDR); default PASS. The mode is a wedge, not all-zero output |
| routing id in the BD key (two runs in one BD) | ~4.1 s TDR, every row poisoned (rung 19) | **re-run on device**: probe `PROBE_MERGEIDS=1`, rung 19 column multicast, fanout 3: 0/3 rows, TDR; fanout 4: 0/4, TDR; defaults deliver 3/3 and 4/4. Reproduced |
| positional-prefix dedup (offset-keyed) | device wedge | M°: introduced `fb7d54ab1`, fixed `b48554a01`; lit `ctrlpkt_dedup_multicast.mlir` |
| masked-write fold (read-modify-write) | no recorded device mode | **re-run on device**: probe `PROBE_UNFOLDMASK=1` with the fold removed from every masked write: rung 11 `NUM=4 OVERPRODUCE=8` and rung 18 2x4 shim-parallel both wedge (TDR) on the first dispatch; defaults PASS. The load-bearing site is a register with two masked fields in one block: the shim mux word gets 1024 then a second field, folded to 17408, unfolded 16384, which clears the first route. A first probe that unfolded only the self-clear DMA reset pulse passed, because every next configuration rewrites the fields that pulse zeroes. Lit: `shim_mux_unfolded_maskwrite_probe.mlir` |

Record correction found on the way: vault `lab-ctrl-multicast-microbench` attributes the `72c9b54a2` wedge to the
offset-keyed collapse, but the dedup pass (`497eb0e41`) and offset keying (`fb7d54ab1`) came after it.

## C6 refit (HANDOFF problem 4, 2026-09-28, offline)
`c6_refit.py` fits the shim-parallel latency model to `t12e`: gap60 medians of the 30 shim-parallel arms. It
excludes the `DATA=1` floors and the column-sequential probe `pcs_P0`, which is a different delivery schedule. It
reports leave-one-out error, and the knee of a hinge model is chosen inside each fold. Output: `c6_refit.txt`. The llama
per-configuration counts are `counts/c6_llama_ctrlpkt_parallel{,_column}.csv` (`arm_counts.py` on T12's llama block
builds).

| model | knee (words) | LOO median / worst error | llama multicast predicted (us/token) |
|---|--:|---|--:|
| registered (pre-T12 parameters, not refit) | 2400 | 9.8% / 31.5% (in-sample) | -1354 |
| **hinge, refit** | 4100 | **2.0% / 6.4%** | -662 |
| hinge + per-tile term | 4100 | 2.1% / 6.5% | -603 |
| linear lane (no knee) | - | 2.2% / 7.1% | -946 |
| total payload words instead of busiest lane | - | 2.8% / 16.8% | -489 |

- **The refit hinge** is 55.8 us + 5.47 us per critical await + 0.88 us per 1000 busiest-lane words above 4100 +
  1.23 us per column + 0.22 us per BD write.
  - A per-tile term adds nothing once BD writes are in the model.
  - The knee is weakly identified: no knee is within 0.2 points of leave-one-out error.
  - The busiest lane beats total payload words (worst case 6.4% against 16.8%).
- **None of the models transfers to llama.** Within-column multicast removes 747,048 busiest-lane words and 1544
  BD writes per token, at unchanged awaits, so the rung-fitted lane cost predicts -490 to -950 us. The paired
  measurement is -102 us [-164, -12], which implies about 0.14 us per 1000 lane words against about 0.85 on the rung.
- **Reading:** in llama's fused per-token dispatch, most lane-delivery time is hidden, overlapped with work the
  per-configuration rung dispatch does not have. A model of llama needs an overlap term, and data that can fit it.

### Scope notes (2026-09-28, the user)
- **Poison tests are descoped.** Every dispatch is already gated on a sentinel-filled output buffer, so any leftover
  state that changes behaviour shows up as a mismatch. Poisoning register state directly would only test a claim
  about the whole address space, which the paper does not make. It stays an integration-test idea.
- **C6 models reconfiguration time.** The llama comparison above sets the rung model against a per-token delta. A
  token also contains compute, and in the fused dispatch delivery can overlap that compute, so the comparison does not
  test a model of reconfiguration time. The consistent check would be llama's own per-configuration reconfiguration
  time (for example through data-only entries); it is optional.

### E3 probes: how to run them (2026-09-28)
Every probe is a hidden `aiecc --ctrlpkt-probe-*` flag with a `PROBE_*` Makefile knob; build each in a fresh
`BUILDDIR`, or `make clean` first on rungs that build into `build/`. Lit tests:
`self_clear_{no_dma_reset,no_circuit_teardown,unfolded_maskwrite}_probe.mlir`,
`ctrl_pkt_to_dma_probe_{merge_tiles,merge_routing_ids}.mlir`. Every prefix in them fails on the other build's
output. Default emission is unchanged (T12 `pg1_P0` rebuilds byte-identical). The device logs are in
`tmp/e3_r11/`, `tmp/e3_pin/` and `tmp/e3b/`. Rung 18's host has no leak-on-wedge guard like rung 19's, so a
wedged dispatch ends in XRT's "xrt::run destructed while command is still in progress" abort instead of a
report. The device recovers each time (validate green after, one TDR per wedge).
Default emission after the probes: every compiler intermediate of `sser_P0` and `pg1_P0` matches T12's once the
build directory name is normalized. `pg1_P0`'s ELF is byte-identical. `sser_P0`'s differs by 25 bytes, all in the
embedded overlay PDI's header and checksum. Every PDI in the two builds differs by 4-8 header bytes, trivial ones
included (bootgen does not produce identical headers across builds), and the bifs are identical.
