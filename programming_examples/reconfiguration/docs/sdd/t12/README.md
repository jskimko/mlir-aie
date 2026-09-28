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
