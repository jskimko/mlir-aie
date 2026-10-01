# Spine handoff: registered predictions (vault `1-maps/ctrl-pkt/paper-inband-reconfig-handoff-spine.md`)

Each section is committed before its campaign runs; the commit's timestamp is the registration. Results go to
`e1sp<N>_result.txt` and the vault report note `paper-inband-reconfig-report-spine`, refutations first.

## SP1 (item 1): every path against columns reconfigured, one campaign (`e1sp1_arms_w5.txt`, `contrasts_sp1.json`)

- **Shape.** Rung 18 Micro, ROWS=4, NUM=8, PAD=0, partition held at 8 columns (PARTITION unset: the design device is
  `npu2`), COLS 1/2/4/8. E1 protocol: `lv_campaign.py e1sp1_arms_w5.txt 20 2107 e1sp1 --tally --validate` (seeded
  interleave, gap60, 20 fresh-process reps, WARMUP=5, ITERS=30, sentinel on every validated dispatch, validate before
  and after, default power mode, host idle checked at start, middle and end).
- **Arms (paper name = label).** CTE = `cte` (fused_bw), CTE-T = `w32` (write32), RTE = `rte` (loadpdi fold, one
  context), naive CPR = `fcp` (fused_cp), CPR-G = `pg1`, CPR-M1 = `pcolg1`, CPR-M8 = `pm8`, CTE without its empty loads =
  `ctenr` (timing-only, F1a-r). `_fl` = DATA=1 DATA_ENTRY=1 run-only floor for cte, w32, fcp, pg1, pcolg1, pm8 (loadpdi
  refuses DATA=1; ctenr shares cte's). A/A `aa_pcolg1_C8`. RTE-X is not run (optional in the handoff).
- **CPR-M8 below 8 columns.** `CTRL_MCAST=span` with no `SPAN_GROUPS` is one multicast group of every core column
  (`AIEGenerateColumnControlOverlay`, option `span-groups` unset), so span width = COLS: at C8 it is C6's `w8`
  (`0-7`); at C1 it is degenerate, and its counts equal CPR-M1's (below). The drain merge is on (default since S1).
- **Builds.** 56 dirs `18-reconfig-scaling/e1_sp1_*`, fresh from scratch (`arms_build.sh`, `make clean` then
  `make ... all`, 4-wide, AIECC_JOBS=4) at mlir-aie `e001884a6` with the toolchain rebuilt at that commit: 56/56 rc=0.
- **Offline admission (`arms_offline.sh`).** counts 56/56 rc=0 (`counts/e1_sp1_*`). sync_sat, deliver and reach green
  on every ctrlpkt dir (fcp: wormhole and reach green). g1_order: every BAD line is a `config_<i>_data` part (no
  control by construction), 0 others. wormhole: green on pg1/pcolg1 and pm8_C1, RED on pm8 C2/C4/C8 (+_fl): the drain
  merge (default since S1) chains the rest with the prefix, and wormhole is order-blind; `deps.py` (the order-aware
  check that replaces it for merged epochs, rung 18 README S2) reads ACYCLIC on all 8 pm8 dirs.
- **Counts (entry config_2; epochs / critical awaits / busiest lane words / control bytes / BD writes / CP write
  bytes / empty loads):**

| arm | C1 | C2 | C4 | C8 |
|---|---|---|---|---|
| cte | - / - / - / - / 2 / 4080 / 2 | - / - / - / - / 4 / 8160 / 2 | - / - / - / - / 8 / 16320 / 2 | - / - / - / - / 16 / 32640 / 2 |
| w32 | - / - / - / - / 2 / 4416 / 0 | - / - / - / - / 4 / 8832 / 0 | - / - / - / - / 8 / 17664 / 0 | - / - / - / - / 16 / 35328 / 0 |
| rte | - / - / - / - / 2 / 76 / 0 | - / - / - / - / 4 / 152 / 0 | - / - / - / - / 8 / 304 / 0 | - / - / - / - / 16 / 608 / 0 |
| fcp | 35 / 35 / 1885 / 7624 / 37 / 1476 / 0 | 63 / 63 / 1885 / 15152 / 67 / 2672 / 0 | 119 / 119 / 1885 / 30208 / 127 / 5064 / 0 | 231 / 231 / 1885 / 60320 / 247 / 9848 / 0 |
| pg1 | 2 / 2 / 2137 / 8632 / 25 / 884 / 0 | 2 / 2 / 2137 / 17168 / 42 / 1448 / 0 | 2 / 2 / 2137 / 34240 / 76 / 2576 / 0 | 2 / 2 / 2137 / 68384 / 144 / 4832 / 0 |
| pcolg1 | 2 / 2 / 1243 / 5056 / 23 / 820 / 0 | 2 / 2 / 1243 / 10016 / 38 / 1320 / 0 | 2 / 2 / 1243 / 19936 / 68 / 2320 / 0 | 2 / 2 / 1243 / 39776 / 128 / 4320 / 0 |
| pm8 | 2 / 2 / 1243 / 5056 / 23 / 820 / 0 | 3 / 3 / 1243 / 8824 / 36 / 1264 / 0 | 3 / 3 / 1243 / 16360 / 62 / 2136 / 0 | 3 / 3 / 1243 / 31432 / 114 / 3880 / 0 |
| ctenr | - / - / - / - / 2 / 4080 / 0 | - / - / - / - / 4 / 8160 / 0 | - / - / - / - / 8 / 16320 / 0 | - / - / - / - / 16 / 32640 / 0 |

- **The registered claim (the handoff's).** CPR-M1 has the lowest per-column slope of every arm: for each other arm a,
  `SP1 claim a-pcolg1 slope` (per-rep least-squares raw slope over COLS 1/2/4/8, a minus pcolg1, bootstrap 95% CI) lies
  above 0. **Refuted** if any arm's CI includes or lies below 0; the refuting arms are listed first in the result.
- **The model's own expectation (C0 constants, `epoch_issue`, above the floor; registered beside the claim, not the
  claim).** Above-floor prediction per COLS 1/2/4/8 and its slope:
  - pg1 11.6 / 15.7 / 24.3 / 41.4 us, slope +4.26 us/col
  - pcolg1 11.3 / 14.9 / 22.7 / 38.3 us, slope +3.87 us/col
  - pm8 11.3 / 14.3 / 21.3 / 35.4 us, slope +3.47 us/col
  - So the model expects the claim's **pm8 leg to fail** (pm8 − pcolg1 slope about −0.4 us/col: span drops more
    words per added column than column multicast) and the pg1 leg to be small (+0.4 us/col). Both are below the
    resolution C3 showed for its closest pair (`X4 claim p-pg1 slope` +0.40 [+0.14, +0.54]), so either may also read
    as a CI containing 0. The CP and serial paths (cte, w32, rte, fcp, ctenr) are outside the model's scope; C3/F1a
    put their raw slopes at 22-70 us/col above CPR-G's, so those legs are expected to hold.
  - Raw slopes include the floor's own growth (C3: `X4 pg1_fl us per column` +1.16): the raw pcolg1 slope is expected
    near 3.9 + 1.2 = 5.1 us/col (C3 measured pg1 at +4.91 [+4.61, +5.21] raw).
- **Reported beside the claim** (`contrasts_sp1.json`): levels with CI, floors, per-arm raw slopes, floor-subtracted
  slopes (flagged), every arm minus pcolg1 per COLS, raw and floor-subtracted ratios to pcolg1 at C8, the reset
  cte − ctenr per COLS (Figure 1(a)'s reset line), the multicast savings pcolg1 − pg1 and pm8 − pg1 per COLS, pm8 −
  pcolg1 per COLS, the floor gate (each arm's _fl − pcolg1_fl per COLS), the A/A, counts per arm per COLS (above).

## SP3 (item 3): the crossover below one column (`e1sp3_arms_w5.txt`, `contrasts_sp3.json`, `e1sp3_prediction.txt`)

- **Shape.** Rung 18 Micro, COLS=1, ROWS ∈ {1, 2, 4}, PAD ∈ {0, 400, 1600} words per core, NUM=8, partition held at 8
  columns. **One tile** = ROWS=1: one core tile with its memory tile and shim, the smallest configuration rung 18 emits
  (every design has a shim-to-memtile-to-core path). Arms CTE-T (`w32`), CTE (`cte`), CPR-G (`pg1`), CPR-M1 (`pcolg1`);
  CPR-M8 omitted (degenerate at one column); a DATA=1 floor per arm per point; A/A `aa_pcolg1_R1_P0`. E1 protocol:
  `lv_campaign.py e1sp3_arms_w5.txt 20 2108 e1sp3 --tally --validate`.
- **Builds.** 72 fresh dirs `e1_sp3_*` at mlir-aie `3ffb6c9a3` (build inputs identical to `e001884a6`: only docs/sdd and
  formatting changed): 72/72 rc=0. Offline (`counts/sp3_gates.txt`): sync_sat 36/36 (+ parts 18/18), deliver 36/36,
  wormhole 36/36, reach 36/36 on the ctrlpkt dirs; g1_order red only on `config_<i>_data` parts (18, 0 others).
- **The registered claim (the handoff's).** "Fastest everywhere" is **refuted** if CTE-T's paired advantage over CPR-M1
  holds at any point: `SP3 pcolg1-w32 R<r>_P<p>` with its CI above 0. A refutation is a result (the claim then reads
  "from <crossover> upward").
- **The model's prediction** (`sp3_predict.py`, committed with this section; above-floor µs):
  - CPR arms: epoch_issue, C0 constants. CP arms: T = floor + reset + c_op·(W+MW+BW ops) + c_word·(CP write words),
    reset 0 for CTE-T. c_word = 0.00435 µs/word (C2b write32 PAD sweep: PAD adds blockwrite data words only), c_op =
    0.0691 µs/op (C2b's P0 net of floor and words), reset = 77.7 µs (F1a-r rstream − nop). None of these campaigns runs
    an SP3 configuration. Check against SP1 (same configuration as R4 P0, measured above own floor): CTE-T 30.9 pred /
    29.8 meas, CTE 102.3 / 104.3, CPR-M1 11.3 / 13.4.
  - Predicted CPR-M1 − CTE-T: R1 +0.9 / −0.9 / −6.2; R2 −5.3 / −8.9 / −19.3; R4 −19.6 / −26.8 / −47.7 µs (PAD 0 /
    400 / 1600). **Predicted crossover: one tile at PAD ≈ 190 words per core**; CTE-T faster below it (by < 1 µs at
    PAD 0), CPR-M1 faster at every other point. CPR-M1 − CTE −75 to −119 µs everywhere (the reset dominates).
  - Known bias, stated now: in SP1 the model read CPR ~2-3 µs low at one column (C1: −2.1 to −2.8), so the measured
    crossover is expected at or above the predicted one (CTE-T ahead at R1 P0 by ~3 µs, possibly at R1 P400).
  - Drop test (words-only CP form, c_word_only = 0.0280 µs/word from the same P0 point) is printed beside; it moves
    the crossover to R1 between P0 and P400 for CTE-T and is reported, not registered.
