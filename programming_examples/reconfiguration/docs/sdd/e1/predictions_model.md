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
