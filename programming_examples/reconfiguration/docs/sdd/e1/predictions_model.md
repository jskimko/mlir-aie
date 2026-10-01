# Model handoff: registered predictions (vault `1-maps/ctrl-pkt/paper-inband-reconfig-handoff-model.md`)

Each section is committed before its campaign; the commit's timestamp is the registration. Results go to
`e1md<N>_result.txt` and the vault report note `paper-inband-reconfig-report-model`, refutations first.

## MD0 (M0): the phase primitive (`e1md0_arms_w5.txt`; prediction `model_process/e1md0_prediction.txt`)

- **Mechanism (new, measurement probe):** aiecc `--ctrlpkt-probe-phase-primitive=k` (make `PROBE_PHASES=k`, needs
  `DATA=1`), pass `aie-ctrlpkt-probe-phase-primitive` (lit `test/dialect/AIEX/ctrlpkt_probe_phase_primitive{,_error}.mlir`),
  run on the `--data-only-entries` edge, so the payload and the DMA lowering both see it. Every `config_<i>_cfg` part's
  control packets become k rounds of one one-word packet per column (round p: the column's shim tile if p even, its memory
  tile if odd; the first write the configuration sends there, cut to its first word, so after one dispatch it changes
  nothing). `PROBE_SPLIT=k` makes each round one awaited phase over every column. Host: `CFG_ENTRY=1` (`--cfg-entry 1`)
  times `config_<i>_cfg` alone, timing-only.
- **Checked offline:** a k=2, n=2 build's `config_2_cfg` holds 2 epochs x 2 lanes, 4 transfers of 3 words (header, control
  word, one data word), 4 pushes, 4 syncs; the full `config_2` entry is unchanged. Device smoke (k=2, n=2): 55 us median,
  PASS, 0 timeouts; validate and the kernel journal clean before and after.
- **Grid:** k ∈ {0, 1, 2, 4, 8} x n ∈ {1, 2, 4, 8}, COLS = PARTITION = n, ROWS=1, PAD 0, CPR-G (PARALLEL=1 MERGE_ENABLE=1);
  `nop` per n (EMPTY_ENTRY on the k=0 build); merged-sync arms (`PROBE_MSYNC=1`: one CP sync op per phase over all n
  columns, V1 device-proven to consume one token per column) at n ∈ {2, 4, 8}, k ∈ {1, 8}, standing in for the handoff's
  "await only the last column" (that would leave n-1 tokens unconsumed per phase: sync_sat forbids it, and stale tokens let
  a later phase go early); A/A `aa_md0_n8_k8`. 26 fresh builds, 26/26 rc=0 (`counts/md0_build_tally.txt`); gates
  (`counts/md0_gates.txt`): sync_sat 26/26 (+ parts 26/26), deliver, wormhole, reach 26/26; g1_order red only on `_data`
  parts.
- **Positive control (registered):** at every n, k=1 − k=0 has a CI above 0; else the instrument cannot see a phase.
- **Prediction (v2 simulator, both alternatives; above the k=0 entry, us; full table in the prediction file):** per phase
  ~2.5 (A) / 2.4 (B) at n=1, 3.0 / 2.4 at n=2, 3.9 / 3.7 at n=4, 5.7 / 6.2 at n=8; linear in k. The merged-sync arms:
  sim2 waits a multi-column sync on its first column only (a known limit), so their predictions are not a test of the sync.
  **Refuted** for each v2 phase factor (R, wake, ccmd, cmw, cpatch on the push path) whose measured counterpart lies outside
  its interval (lab-ctrl-model-process: leave-one-campaign-out spread).
- Run: `lv_campaign.py e1md0_arms_w5.txt 20 2109 e1md0 --tally --validate`; log `clk_meta` (MP-NPU, H clock) before and after.

## T1 (final handoff): new geometries, every path (`e1t1_arms_w5.txt`; prediction `model_process/e1t1_prediction.txt`)

- **Fresh test of the frozen model** (v5, paper vault `0fc49ed`, `3-lab/ctrl-pkt/assets/model-process/v5/`): ROWS=3 x COLS
  in {3, 6}, partition 8, NUM=8, PAD 0. Neither ROWS=3 nor 3 or 6 columns is in the development set. Every path: CTE, CTE-T,
  RTE, naive CPR, CPR-G, CPR-M1, CPR-M8, with run-only floors (RTE has none) and an A/A on CPR-M1 R3C6. 26 fresh builds,
  26/26 rc=0. Device smoke at R3C3 (one rep per label, `lv_campaign ... e1t1smoke`): 13/13 PASS, validate post PASSED.
- **Prediction:** `t1_register.sh <v5 dir>` = `predict5.py constants_v5_frozen.json <prj> --entries config_1..config_8
  --floor-prj <arm>_fl --cycle`, alternatives A and B, per entry above the arm's own floor (RTE above main:nop, which
  predicts 0). Scored by the paper session on configs 2..8 against the arm's measured level minus its floor's level; never
  refitted.
- Run: `lv_campaign.py e1t1_arms_w5.txt 20 2112 e1t1 --tally --validate`; clocks before and after.

## H4 (final handoff): Llama per transition (`c4_parts.py --h4`; predictions `model_process/h4/`)

- **Arms:** CTE (amd-iron-ctrlpkt `fused_bw`, `c11ad39`: the loadpdi fold's union module split per configure block and built plainly with
  `--expand-load-pdis`), CTE-T (write32), CPR-G (ctrlpkt_parallel), CPR-M1 (ctrlpkt_parallel_column), CPR-M8 (ctrlpkt_parallel_span), every one
  built fresh at mlir-aie `a0a9ac14a`'s installed toolchain with `--data-only-entries --get=npu_materialized.mlir,input_physical.mlir`
  (`h4_build_all.sh`; run dir `tmp/e1/h4_do`). The dummy model's 322 entries over 19 configurations; each launch runs 32 normal tokens, then one
  token part by part (every entry's `_cfg` / `_data` / `_clr` standalone, in schedule order; logits bit-identical to a normal token, else STOP),
  then main:nop 64 times. 20 launches per arm, arms interleaved (seed 2111*1000 + k); validate and the kernel journal bracket the session.
- **Measurand (paper session's request):** per part, its dispatch minus the launch's nop median; `_cfg` and `_clr` reported separately and summed,
  `_data - nop` as the run-only reference; per-token sums against F1b's non-compute (CTE 21.6, CTE-T 14.6, CPR-G 4.5, CPR-M1 4.7, CPR-M8 4.2 ms).
  Splitting removes any overlap the fused token had (one dispatch per part). Analysis: `h4_analyze.py`.
- **Prediction (frozen v5, paper vault `0fc49ed` + reader fix `2a82b7e`):** `h4_register.sh <v5 dir> model_process/h4` = predict5.py
  constants_v5_frozen.json per arm over the split pass's dispatch order (`[init,] e_cfg, e_data, e_clr, ..., nop`, `--cycle`), per dispatch above
  main:nop; plus the fused token's entries in token order (`e1h4_prediction_fused_<arm>.txt`). Registered sums per token (cfg + clr, A / B, ms):
  CTE 39.2 / 38.6, CTE-T 18.8 / 12.8, CPR-G 6.5 / 6.7, CPR-M1 6.3 / 6.5; CPR-M8 in its file. Scored by the paper session; never refitted.
- Run: `c4_parts.py --h4 --reps 20 --tag e1h4`; clocks before and after.

## P3 and P5 (model handoff P, optional): predicted-change checks (`e1p_arms_w5.txt`; prediction `model_process/e1p_prediction.txt`)

- **P3:** CPR-G 4 x 8, PAD 4000 on column 0's cores only (`PAD_COLS=1`, gen.py `--pad-cols`), against PAD 0. Counts (config_2): the busiest column
  grows 2,137 -> 26,137 words and the total control bytes by exactly that column's 24,000 words. Registered change above floors (frozen v5):
  **+0.4 (A) / +2.6 (B) us**. A bytes-proportional reading would predict ~20 us.
- **P5:** CPR-M8 PAD 4096, span width 2 (`SPAN_GROUPS=0-1/2-3/4-5/6-7`) against width 8: registered change **+3.0 (A) / +3.5 (B) us**.
- **Refuted** per term if the measured paired change (arm - own floor, paired) lies outside the prediction by more than the development set's
  leave-one-campaign-out spread (the paper session's judgement; recorded here as raw numbers).
- Run: `lv_campaign.py e1p_arms_w5.txt 20 2121 e1p --tally --validate`; clocks before and after.
