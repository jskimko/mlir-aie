# E1: the reproducer campaigns (registration)

Plan: `docs/paper-eval-plan-e1.md`. Spec: vault `1-maps/ctrl-pkt/paper-inband-reconfig-handoff-eval.md`
at vault commit `7c33062` (2026-09-28). This directory registers C1-C5 before any E1 campaign dispatch: arm maps, counts, contrasts and
predictions (plan Task 11). The device campaigns are plan Task 12.

## Campaign commit
- **Registration and campaign commit:** the commit that adds this README with the arm maps, contrasts, counts and
  predictions (subject "reconfig: E1 registration -- ..."). Its hash is recorded by the next commit, which touches
  only this line: see "Registered at" below.
- **Builds:** every `e1_*` dir named below was built fresh at mlir-aie `73bf944ba`, on 2026-09-28/29.
  - The installed toolchain (`install/bin/aiecc`, 22:25) is from `24332a89b`'s compiler sources, the last change to
    `lib/`, `include/` and `tools/`.
  - After `73bf944ba` only the Python gate tools (`d47b658ce`) and this directory change; neither is a build input.
  - Rung Makefiles: rung 18 `b5b89ae6e` (DATA_ENTRY defaults to 0 under EMPTY_ENTRY=1); rung 11 `73bf944ba` (honours
    BUILDDIR).
- No build, Makefile, harness or test.cpp edit is allowed from here until the campaigns end.
- **Registered at:** mlir-aie `cfbaae763` (2026-09-29; fix round 1 of the registration `656e1656d`), before any E1 campaign dispatch. C1-C5 run at this commit.

## Task 12 Step 0: rebuild at the campaign commit
- **Campaign commit:** mlir-aie `1a850fa98` (2026-09-29). Every build dir named in `c*_arms.txt` and `c5_falsifiers.txt`
  (C0-C3, C5, C6, C7) was rebuilt from scratch at it (`make BUILDDIR=<dir> clean`, then `make ... all`, 4-wide, rung 18
  and 11 with `AIECC_JOBS=4`, rungs 17 and 19 without): **383/383 rc=0** (`counts/rebuild_tally_t12.txt`). The C5
  `c5_noport_w32` cell is `# N/A` (byte-identical to `c5_r17def_w32`) and is not built. Why: Task 11b edited
  gen.py/test.cpp/harness.h after C1-C3 were built.
- **Offline gates** (`counts/gates_t12.txt`; the Task 11 `gate_one.sh` suite), on the C1-C3, C6, C7 dirs (C5 apart, below):
  sync_sat 306/306, deliver 306/306, reach 314/314 (fused_cp dirs included, wormhole and reach only), sync_sat on the DATA=1
  parts 39/39 green. g1_order: 225 green
  and 24 red, all 24 the expected `_data` parts of DATA=1 floors (`bad_excluding_data_parts=0`, with the rung 17
  `sequence_data` pattern for the 4 matmul floors). wormhole: 287 green, 27 red = the 27 PROBE_S2 dirs, where
  `deps.py` (`counts/deps_s2_t12.txt`) reads **27/27 ACYCLIC**. C5 default cells green; C5 probes red where the planted
  defect is visible offline (information, as in the first registration).
- **Counts** regenerated (`arm_counts --model6 --json`, rc=0 on all 383 dirs except the C5 `noautopkt` probe, which has
  an unroutable id by construction and never had counts). Against the registered ones (265 JSON files), **the only
  differences are the new per-epoch fields `epoch_lanes` and `epoch_crit_awaits`**: every count and every table
  and model6 CSV is unchanged. The `sha256` of the ELFs differs on 216 of 265 rebuilt ELFs (bytes are not
  reproducible across rebuilds), with identical counts.
- **Readiness** (`counts/ready_t12.txt`): every C0-C3, C5, C6, C7a, C7p_L3, C7b_L3 arm line, 654/654 READY (`make ... all` prints
  no `==>`).
- **From here: no edit to common.mk, Makefiles, harness, test.cpp or gen.py, and no heavy CPU work while a campaign runs.**

## Task 12 Step 0a-0c: C0 run, model form, profiled predictions
- **C0 on device** (2026-09-29 11:06-11:38, seed 2100, `e1c0`): 107/107 labels 40/40 PASS, validate PASSED before and after, kernel
  journal clean. Results `e1c0_result.txt`; constants `c0_constants.json`/`.txt` (mlir-aie `1fe5d3e31`).
- **Model form:** the epoch schedule (`epoch_issue`), constants as profiled; reasons, rejected candidates and the overhead check are in the
  vault lab note `lab-ctrl-mcast-cost-model`, entry "2026-09-29 -- E1 Task 12 Step 0" (vault `33c08cb`).
- **Profiled predictions:** `predictions_profiled.txt`, mlir-aie **`98c8ff591`**, committed before C1's first dispatch.
- **Stage A review (mlir-aie `d60ced921`, vault `646cc8c`):** the registered predictions are unchanged (still `98c8ff591`); a header registers
  the column-vs-span pick as conditional on rtt < ~3 us; `predictions_profiled_rtt0.txt` is the rtt-clamped sensitivity (no pick changes);
  `e1_form_candidates.py` evaluates the per-geometry-K candidates, none meets the criterion, so the form stands.

## Files
| file | what |
|---|---|
| `c1_arms.txt` | C1: the ladder L0-L6 (P0-1), `fbw`/`w32`/`ps8`/`warm`/`bw`, A/A, X5 (`pw2`, `pw4`), both floors per arm (P0-3), X6 on the matmul (rung 17). 38 labels, 27 builds |
| `c2a_arms.txt` | C2a: MC-1 regime map (ROWS 1/2/4 x PAD 0..P_max, off/column), 2x2 B, width control, geometry floors, MC-2 (rung 17, COLS 2/4/8), A/A. 77 labels, 76 builds (anchors shared with C1) |
| `c2b_arms.txt` | C2b: P0-6 knee (w32, `sser`, `p` at PAD 0..P_max), X3b (`ps2`/`ps4`/`ps6` + `p`), anchors, A/A. 33 labels |
| `c3_arms.txt` | C3: X4 (7 arms x COLS 1/2/4/8, each with `_fl`), A/A. 57 labels |
| `c4_llama.py` | C4: the Llama session driver (P0-4; `--p1` adds #3332 and multicast). Unit test `test_c4_llama.py` |
| `c5_falsifiers.txt` | C5: 56 falsifier cells (probe x transport x count) with the expected modes and run order (P0-7) |
| `contrasts_c1/c2a/c2b/c3.json` | `e1_analyze.py` contrast specs; every label they name is in the map |
| `predictions.md` | the handoff's predictions verbatim per campaign, with the counts each uses and the numbers to compare |
| `counts/` | `arm_counts.py --model6 --json` per build dir (`<dir>.json`, `<dir>.model6.csv`), the main table (`<dir>.csv`), `summary.txt`, `mc_pairs.txt`, `x6_routing.txt`, `c5_probe_diff.txt`, `e1_<arm>.resets.txt`, the 3-term `t12e` fit shown as MC-2 context (`t12e_points.json`, `t12e_refit.{txt,json}`) |
| `x6_routing.py` | X6 offline routing counts: channel-agnostic reroutes (bundle to bundle) apart from channel relabellings, rule slots, legs packetized. Unit test `test_x6_routing.py` |
| `d_routes.py` | shared counts for D1-D3, read from routed modules: rule budget per design (busiest port, ports at 4, whether the tightest is a packetized port), packetized legs, circuit segments and reroutes, control-route reach per column. Unit test `test_d_routes.py` |
| `d2_autopkt_leg.py`, `d2_autopkt_leg.txt` | D2: the fewest-consumer leg (default) against `--ctrlpkt-probe-autopacketize-most` on every design with a choice (matmul 2/4/8 columns, Micro two-input, ml/bottleneck, Llama), rules on the shim and memtile South ports, each with multicast off and at width 1; headroom of every benchmark design; the designs that build only with auto-packetization. `d2_bottleneck_gen.py` makes the ml/bottleneck vehicle |
| `d1_placement.py`, `d1_placement.txt` | D1: no overlay, adapt and blind pinning per design (Micro rows 1/2/4, Micro two-input, matmul 2/4/8 columns, Llama): hops and circuit segments changed, rule budget, control reach; the designs where adapt and blind route data differently are the device candidates (knob `PIN=blind`, rungs 17, 18, 20) |
| `d3_single_hop.py`, `d3_single_hop.txt` | D3: the conservative wormhole check on the bare shim-to-core packet leg (`--ctrlpkt-probe-no-relay`, `PROBE_NORELAY=1`) against the relayed leg, rung 18 `TWO_INPUTS=1` at 2/4/8 columns, both schedules and multicast modes, with a positive control |
| `c5a_run.py` | C5a driver: the 50 random orderings (`orderings`) and the safe C5 cells (`cells <lines-file>`), never building (`make -o ../common/common.mk -o Makefile`), one device command at a time, output redirected. `e1c5_table1.txt`: Table 1 safe rows (expected beside observed, mismatch-vs-expected first), raw parsed tables `counts/e1c5a_*cells.txt`, `counts/e1c5a_orderings.txt` |
| `c5b_run.py`, `d3_device_result.txt` | C5b driver: the wedge-prone C5 cells (validate before and after each, journal captured, a wedge at count 4 fills 8/16 as "wedge at 4") and D3's bare-leg device probe (2 and 4 columns, both schedules). `e1c5_table1.txt` carries the C5b rows; `counts/e1c5b_cells.txt`, `counts/e1c5b_d3_cells.txt` |
| `d1_arms.txt`, `contrasts_d1.json`, `e1d1_device_result.txt` | D1 device check: adapt vs blind placement on the whole-array matmul at 4 and 8 columns (CPR-G dispatch and data-only floor, A/A), campaign `e1d1` (seed 2118), paired contrasts, prediction beside result |
| `mc3_place.py` | MC-3 placement (run after C2a's knee fit); unit test `test_mc3_place.py` |
| `e1_analyze.py` | analysis; this task added `slope`, `slope_diff` and `first_excl0` contrasts, and the labels a contrasts file lists under `num1` (NUM=1: `warm_N1`, rung 17) read config 1. Any other file with no config ≥ 2 is warned about, never silently read. Unit test `test_e1_analyze.py` |

## Arm-map format and running
- Each line is T12's format: `<rung> <label>@<builddir> COND=gap60 COLS=.. [ROWS=.. NUM=.. PAD=..] <knobs>
  WARMUP=20 ITERS=30`.
- `_fl` = the arm's DATA=1 build timed with `DATA_ENTRY=1`, the run-only floor. `_nop` = `EMPTY_ENTRY=1` on the same
  build, the empty dispatch.
- Plan Task 12 runs each map as `lv_campaign.py <map> 40 <seed> <tag> --tally --validate`:
  - seeds and tags: C1 2101 `e1c1`, C2a 2102 `e1c2a`, C2b 2103 `e1c2b`, C3 2104 `e1c3`;
  - then `e1_analyze.py <tag> contrasts_<cN>.json --out <tag>_result.txt`.
- **Readiness (offline, `$TMPDIR/e1t11/ready.txt`):** every line of the four maps and of C5 passes the campaign's
  no-rebuild guard (`make BUILDDIR=<dir> <flags> all` prints no `==>`) and names a `./test.exe` command: 261/261
  READY.
  - Rungs 17 and 19 stamp their aiecc flags, so they were built without `AIECC_JOBS`: the campaign's `make` must
    see the same flags.

## Protocol constants
- **1x PAD = 350:** the nearest of 300/350/400 to +2137 busiest-lane words on `pg1` (`sizesweep`).
- **P_max = 16048:** bisection to 64 words; 16112 overflows data memory; ROWS 1/2/4 all build at 16048. Each core
  keeps 336 words.
- Details: `predictions.md`.

## Ledgered decisions
- **C2 split** into C2a (MC-1 + MC-2) and C2b (P0-6 + X3b): 110 labels x 40 reps in one session was judged too
  large. MC-1 and MC-2 share C2a, so MC-2's prediction is from a pre-C2 model: the C6 refit (K=4100), the same one MC-1 uses. The 3-term `t12e` fit is labelled context only.
- **Merged PADs:**
  - MC-1's PAD grid adds 4000 at ROWS=4, so that the 2x2 B cells and the width control have a COLS=8 merged
    partner.
  - P0-6 uses {0, 350, 700, 1400, 2800, 5600, 4096, 16048}.
- **Probes that coincide:**
  - `PROBE_WAVES=1` and `PROBE_SPLIT=1` add no flag, so W=1 and k=1 are `p`.
  - `ps6` is byte-identical to `ps8`: the split is capped at 16 critical awaits.
- **C5:**
  - The rung 18 port cell is N/A (Task 6: all-circuit data); the port cell runs on rung 17.
  - Rung 17's write32 port probe is byte-identical to its default (`counts/c5_probe_diff.txt`), so its three cells are marked `# N/A` in-line and not run.
  - Pinning-off is on rung 17: the `PIN` knob exists only there (as E3).
  - Rung 17 is a NUM=1 fixture, so its count axis is ITERS dispatches.
  - Rung 11 is not in `campaign.RUNG`, so C5 runs by `make ... run` per cell, never through lv_campaign.
- **Gate adaptations** (`$TMPDIR/e1t11/gate_one.sh`, the T12 suite: `sync_sat`, and again on every part entry of a
  DATA=1 build; `deliver`, `wormhole`, `reach`; `g1_order` on MERGE_ENABLE=1):
  - fused_cp (#3332) gets `wormhole` and `reach` only. `sync_sat` reads a fold's JSON only, and `deliver`'s
    reference is the fold pipeline's stream with self-clear, which #3332 does not emit (768 "sequences differ" by
    construction). #3332's correctness is the device sentinel.
  - `g1_order` on a DATA=1 build flags each `config_i_data` part ("no control push before the first data push"),
    which carries no control by construction; those lines are excluded, and every other entry must be clean.
  - `deliver` and `wormhole` stopped at `main:nop` (no design device). Fixed in `d47b658ce` (nop is not a delivery
    entry); unit test added.
- **Counts:** `arm_counts --json` computed MODEL6 unconditionally and raised a KeyError on a partly control-bearing
  ELF (every DATA=1 ctrlpkt build). Guarded in `a52f26b00`: payload-free entries get zero control terms. Since fix round 1 the guard keys on the entry name (a part or `nop`), and a control entry without `crit_awaits` raises. It now runs
  on all 165 C1-C3 build dirs.

## Tallies
- **Builds (`counts/build_tally.txt`, force-added past the `build*` ignore): 207/207 rc=0, none refused.** All are fresh `e1_*` dirs.
  - The total covers the 165 C1-C3 dirs and the 42 C5 dirs, the latter including the two orderings builds
    (`e1_sub_{ctrlpkt,write32}`, rebuilt; Task 7's are kept as `*.t7`).
  - `e1_pmax_R4_16048` is kept from the bisection; `e1_x1sweep` is the 1x sizesweep.
- **Offline gates (`counts/gates.txt`): 640/640 green on the 139 control-packet measurement dirs** of C1-C3 (the
  ctrlpkt orderings build `e1_sub_ctrlpkt` included; the C5 defaults are counted separately below).
  - 131 each of `sync_sat`, `deliver`, `wormhole` and `reach` on METHOD=ctrlpkt, plus `wormhole` and `reach` on
    the 8 fused_cp dirs.
  - `sync_sat` on every part entry of the 23 DATA=1 ctrlpkt dirs.
  - `g1_order` on the 77 MERGE_ENABLE=1 dirs. The 8 DATA=1 merged floors show only their expected `_data`-part
    lines (`bad_excluding_data_parts=0`).
  - C5 defaults: 38/38 green.
  - C5 probes (18 dirs, 81 runs): red where the planted defect is visible offline (deliver on nocirc, mtiles,
    unfold, nodma, noport, mergeids; sync_sat on unfold and pinoff; all four on noautopkt). These are information,
    not a stop.
- **Readiness (`counts/ready.txt`): 261/261 READY.**
- **Counts:** `arm_counts --model6 --json` rc=0 on all 165 C1-C3 build dirs.

## Open items for the controller
- **Floors:** Task 4's floors differed at 66-116 us despite op-identical `_data` streams. C1 measures them paired.
  If they still differ, they are attributed before any floor-subtracted number is quoted (`predictions.md`).
- **Amendment 2** (span of width w, HB, the MF model-form sweeps, profiled predictions) is registered in the second
  registration below. The predicted times are not registered yet: they come from C0's constants (plan Task 12 Step 0c).
- **C4 Llama builds:** the session needs its arms built at the campaign commit. The x8 builds (`$TMPDIR/x8/run`,
  20:18-20:23) predate `24332a89b`'s install (22:25).
  - Rebuild into `$TMPDIR/e1/c4` (`c4_llama.py` docstring), or show them identical to a fresh build, before C4.
  - Llama's builds are outside `e1_*`, so they are not in the tallies above.

## Second registration (plan revision 4, Task 11c): C0, C6, C7

Spec: vault `1-maps/ctrl-pkt/paper-inband-reconfig-handoff-eval.md` at vault commit `354daf0`, the "Amendment 2"
blockquote (X5 P0; span and its explanation (i)-(iii); span width and HB; MF sweeps 1-2, BD cost and floor).
Plan: `docs/paper-eval-plan-e1.md`, "Revision 4" and Task 11c. Registered before any C0/C6/C7 dispatch.

- **Registered at:** mlir-aie `5805b3f70` (2026-09-29; review fix round 1 addendum of the second registration `1c29e95bc`, after `d78c55776`; recorded by the next commit, which touches only this line). C0, C6 and C7 run at this commit.
- **Builds:** 177 fresh dirs: 175 `e1_c0_*` / `e1_c6_*` (165 rung 18, 10 rung 17) and C2a's 2 rung 17 floors, 4-wide (`xargs -P 4`; rung 18 with
  `AIECC_JOBS=4`, rung 17 without, as its flag stamp needs). 148 were built at mlir-aie `7d57e156d`, and the 27 MF-1
  ROWS=1 dirs of fix round 1 at `afa597a95`. The build inputs are identical at the two commits: after `7d57e156d` only
  this directory and `docs/sdd/level-attribution/` change. No C1-C3 build is
  reused: see "Open items" (the C1-C3 dirs predate Task 11b's gen.py/test.cpp/harness.h edits).

| file | what |
|---|---|
| `c0_arms.txt` | C0, profiling and model form. 107 labels, 97 builds. X5 `rtt_fl`/`rtt_nop` (PRIM=rtt, write32 DATA=1), `pw1`/`pw2`/`pw4`, `w32` (the reset); MF-1 CPR at ROWS=4, PAD {0, 175, 350, 525, 700, 1050, 1400, 2800, 4096, 16048} x COLS {1, 2, 4, 8}, and at ROWS=1 (low lane, from 559 words), PAD {0, 200, 400, 800, 1600, 3200} x COLS {1, 2, 4, 8}, with `_fl`/`_nop` per geometry; MF-2 CPR x PROBE_SPLIT k {1, 2, 4, 8} x PAD {0, 1600, 4096, 8000} (k=1 at PAD 0/4096 = `mf1_C8_P0`/`mf1_C8_P4096`); BD cost, matched busiest lane at ROWS 1/2/4 (lo: `bdlo_R1_P1052`, `bdlo_R2_P359`, `mf1_C8_P0`, lane 2137/2139/2137, BD writes 72/96/144; hi: `bdhi_R1_P7452`, `bdhi_R2_P3559`, `mf2_k1_P1600`, lane 11737/11739/11737) with floors `mf1_R1_C8_fl`/`bd_R2_fl`/`mf1_C8_fl`; `mm8_fl` (rung 17 COLS=8 floor); A/A `aa_c0`. No two labels share a configuration except the A/A pair |
| `c0_profile_spec.json` | `e1_profile.py e1c0 c0_profile_spec.json --out constants_c0.json`: rtt, rtt_waves, rtt_x3b (MF-2's PAD 0 row against critical awaits 2/4/8/12), reset, bd (`bdlo` set), knee (MF-1 COLS=8 at ROWS 4 and 1, each point over its own floor and net of bd), issue (MF-1 ROWS=4 PAD 0 over the COLS knob), issue_epoch (all 64 MF-1 points; counts paths relative to this directory), floor per geometry keyed by `model_fit.geom_key` (`18:default` serves rung 18 only) |
| `profile_judge_overlap.txt` | `profile_judge_overlap.py`: the 104 judged arm lines (C1-C3, C6, C7a, C7b) sharing a configuration with a C0 arm, and the constants that arm feeds. `predict-profiled --overlap` puts the held-out configurations (not listed) in its headline, with all arms beside it. Test `test_profile_judge_overlap.py` |
| `c6_arms.txt` | C6, span width. 81 labels, 78 builds. CPR with off / col (width 1) / span w2, w4, w8, each without (`w<w>`) and with (`w<w>s2`, PROBE_S2=1) the drain merge, at rung 18 ROWS {2, 4} x PAD {0, 1600, 4096, 16048}, COLS=8; `c6_R2_fl`/`c6_R4_fl` (+ `_nop`); (i) `c6_C1_off/col_P16048` + `c6_C1_fl`; rung 17 whole-array matmul (COLS=8), the same 8 deliveries + `c6_mm_fl`; A/A `aa_c6` |
| `c7a_arms.txt` | C7a, the HB apparatus check, run first: width 1 at PAD=P_max, ROWS=4, COLS 1 vs 8, per load level 0-3 (`hb<L>_C1`, `hb<L>_C8`), with run-only floors `hb<L>_C1_fl`/`hb<L>_C8_fl` per level, + A/A. 17 labels on C6's builds. The header holds the stop rule |
| `c7p_L0..3_arms.txt` | C7p: C0's map at each load level (same labels, so `c0_profile_spec.json` and `contrasts_c0.json` apply) |
| `c7b_L0..3_arms.txt` | C7b: C6's grid at each load level (same labels; `contrasts_c6.json` applies) |
| `contrasts_c0/c6/c7a.json` | `e1_analyze.py` specs; every label they name is in its map |
| `e1_model_report.py`, `e1_model_report.txt`, `test_e1_model_report.py` | Task 12 stage C3, the cost model's report (offline): PREDICTION (C6 span widths, MatMul, C7b_g with the loaded constants, C1-C3 Micro held-out (1e), two held-out axes re-profiled from C0 subsets), PICK (exact/tie/miss and regret as C6/C7b_g read them), FIT (one sentence), drop-one-term. `e1_model_report.py report --out e1_model_report.txt`; `... profile` (needs the raw C0 campaign in `$TMPDIR`) writes the two held-out specs and constants. Scope: chained column-parallel only. Floor-subtracted figures sit beside raw ones (floors are arm-dependent) |
| `e1_d4_rtt.py`, `e1_d4_rtt.txt`, `test_e1_d4_rtt.py` | design-handoff D4, the round-trip term (offline): the profiled constants and their sources, the await term epoch_issue uses and the C6-grid critical awaits, drop-one and term-by-term steps on the arms that vary awaits (C1 ps8/pw2/pw4, C2b ps2/ps4/ps6, C0 CPR-G split ladder, C6 span vs merge) beside the paired measured contrasts, and C0 re-profiled with rtt := a slope reading. `e1_d4_rtt.py --out e1_d4_rtt.txt`; the paired contrasts and the re-profile read the raw campaigns in `$TMPDIR` and print n/a without them |
| `c0_profile_spec_rows4.json`, `c0_constants_rows4.json` | C0 re-profiled on its ROWS=4 labels only (bd carried from C0, named in its source), to predict C2a's ROWS 1/2 points. `c0_constants.json` is never overwritten |
| `c0_profile_spec_cols8.json`, `c0_constants_cols8.json` | C0 re-profiled on its COLS=8 labels only, to predict C3's COLS 1/2/4 CPR-G points. `e1_profile.py` gained a spec key `fixed` (a constant carried as given) with a unit test |
| `predictions_r4.md` | the spec's qualitative predictions and refuters for C0/C6/C7, verbatim at `354daf0`; no predicted times |
| `c6_counts.py` | per C6 arm: host bytes read, busiest-lane words (and per epoch), epochs, critical awaits, drains, rule slots per source trunk, tightest port, BD writes, host operations -> `counts/c6_counts.txt`; span minus column per count -> `counts/c6_vs_column.txt` (explanation (ii), (iii)). Unit test `test_c6_counts.py` |
| `counts/e1_c0_*`, `counts/e1_c6_*` | `arm_counts --model6 --json` (with the per-epoch fields) and the main table, per build dir |

- **HB co-runner:** each C7 line carries `COND=gap60+hb<L>+pin0,16`. `lv_campaign.py` (docs/sdd/level-attribution) starts
  `hb_stream.sh <L>` right before test.exe, after the campaign's no-build make, waits `HB_WARM_S` (3 s), stops it right
  after test.exe, and logs its bandwidth to `<log>.hb`. If the co-runner refused to start (a build is running), it does
  not run test.exe, and the campaign STOPs. `pin0,16` puts the host thread on core 0's two CPUs, which no STREAM level
  uses. Unit test `test_lv_campaign.py` (a fake runner and a fake STREAM binary). Map lines starting with `#` are
  headers, and lv_campaign skips them.
- **Seeds and tags (plan Task 12):**
  - C0 2100 `e1c0`; C6 2106 `e1c6`; C7a 2107 `e1c7a`;
  - C7b_L0-3 2108-2111 `e1c7b0`-`e1c7b3`; C7p_L0-3 2112-2115 `e1c7p0`-`e1c7p3`.
  - Order: C0 -> form choice (lab note) -> profiled predictions committed -> C1-C3 -> C6 -> C7a -> (check nonzero) C7p ->
    predictions per level committed -> C7b.
- **Readiness (`counts/ready_r4.txt`):** 396/396 READY (C0, C6, C7a, C7p_L3, C7b_L3 and the three C2a floor lines; the
  other C7 levels differ from L3 only in COND).
- **Added to C2a** (first registration's map): `mm_c2_fl`, `mm_c4_fl` (new builds `e1_mm_c2_fl`, `e1_mm_c4_fl`) and
  `mm_c8_fl` (on `e1_c0_mm8_fl`). These are rung 17 CPR run-only floors per MC-2 width, so `judged_floor` has a
  same-geometry floor for the matmul arms (`contrasts_c2a.json` levels and num1).
- **Offline gates (`counts/gates_r4.txt`, the Task 11 suite `gate_one.sh`, 4-10 wide): no arm refused.** There are
  175 control-packet dirs (every new dir except `e1_c0_rtt` and `e1_c0_w32`, which are write32).
  - `sync_sat`, `deliver` and `reach` are green on all 175, and `sync_sat` is green on every part entry of the 16
    DATA=1 dirs.
  - `g1_order` ran on the 172 MERGE_ENABLE=1 dirs. The only BAD lines are the 16 DATA=1 floors' data parts, which
    carry no control by construction: 12 rung 18 `config_<i>_data` parts and 4 rung 17 `sequence_data` parts. The
    exclusion pattern now names both (`^BAD (config_[0-9]+|sequence)_data ...`), so `bad_excluding_data_parts=0` on
    all 16.
  - `wormhole`: green on 146, red on the 27 PROBE_S2=1 dirs (24 rung 18, 3 rung 17). Their merged epoch 0 holds the
    prefix multicast and the rest chains together. wormhole.py is order-blind: it reports shared arbiters regardless of
    acquisition order. As the rung 18 README's S2 record rules, `deps.py`, the order-aware check, replaces it for S2
    arms: 27/27 ACYCLIC. S2 arms passed on device in that record and in Task 11b (`e1_sw2_ps1`).
- **Counts:** `arm_counts --model6 --json` rc=0 on all 175 dirs.
- **Tool fixes** (tests in `test_model_fit.py`, `test_e1_profile.py`, `test_lv_campaign.py`):
  - `model_fit.timed_rows` read no entry of a rung 17 build (its one timed entry is `sequence`, not `config_<i>`), so
    predict-profiled gave the matmul arms NaN. It now falls back to `sequence`, with a note.
  - Fix round 1:
    - **Floor keys.** Geometry keys come from `geom_key`: rung 17 is `17:R4C<COLS>`, the key the spec uses. A
      geometry with no key and no `<rung>:default` is an error, never another rung's default.
    - **Floors in levels.** Predicted times add the judged campaign's own run-only floor (`judged_floor`: own `_fl`,
      else the same-geometry floor matching the most schedule knobs, with ties going to the CPR floor; none is an
      error). The above-floor prediction is the registered number.
    - **Points.** A selection point keeps COND, so C7's load levels are separate points.
    - **issue.** The additive form's issue x is the COLS knob, as e1_profile's issue slope uses it.
    - **Candidates.** A/A labels are never candidates, and picks compare deliveries.
    - **Held out.** `--overlap` gives a held-out headline.
    - **e1_profile.** Knee points of several ROWS are fitted over their own floor and net of bd, and spec counts
      paths resolve against the spec's directory.
    - **lv_campaign.** hb stops STREAM when the device command raises or times out.

### Ledgered decisions (second registration)
- **C7 split** into C7a (apparatus check, first), C7p_L0-3 (profiling per level) and C7b_L0-3 (span grid per level), by
  the spec's order (check first; stop if zero; profile per level and commit predictions before the timed runs).
  - Each level's C7b is its own campaign (81 labels), so contrasts are within one level. The only loaded-against-unloaded
    reading is the apparatus check, and it lies inside C7a.
  - C7b carries the apparatus pair (`c6_C1_col_P16048`, `c6_R4_col_P16048`) as C6's explanation-(i) arms.
- **Width 1 = `CTRL_MCAST=column`;** w=8 is `SPAN_GROUPS=0-7` (one group), stated explicitly.
- **MF-1 grid:** 9 PADs through the knee (lane words 2137-26713 at COLS=8, ROWS=4), plus P_max.
  - Fix round 1 adds ROWS=1 at every COLS (lane words 559-5359), so the knee can be placed below 2137.
  - A knee at the grid's low edge is reported as "<= 559 words", and sweep 1 is then read from the lane slope's onset
    only (`predictions_r4.md`).
  - The knee estimates are 2000-4100 lane words at COLS=8.
- **MF-2:** k=8 caps at 12 critical awaits (the split is capped at the chain's BDs); x is critical awaits from the
  counts. k=1 at PAD 0/4096 is MF-1's COLS=8 build.
- **BD cost:** matched on busiest-lane words. R2's nearest PAD is 359 (lane 2139, 2 words over) and 3559 (11739). Total
  control bytes differ by 64 B (68384 vs 68448). The `hi` set checks that the BD cost does not depend on the lane.
- **PROBE_WAVES stays on unmerged `p`** (as C1): the waves split the enable epoch, which MERGE_ENABLE removes.

## Task 12 C4 (Llama end to end), 2026-09-30
- Builds and correctness: `c4_builds.txt`; campaigns at mlir-aie `8e9d4289b`, amd-iron-ctrlpkt `12fcfbd`. Results `e1c4_result.txt`; raw per-launch files `c4_raw/`; counts `counts/c4/`.
- Drivers: `c4_llama.py` (20 launches x 5 arms, `--first` for sub-campaign ranges), `c4_parts.py` (split pass), `c4_analyze.py`; wrappers `c4_build_all.sh`, `c4_correct.sh`.
- Helper scripts the C4 tools call, tracked beside them: `x8_build.sh` (build-only Llama fused decode ELF), `c_batch.sh` (validate plus kernel-journal bracket), `x8_parts.sh` (per-part dispatch and logits check). They need `TMPDIR` set to the workspace tmp dir, where the untracked workspace helpers `env.sh`, `llama_env.sh`, `x8_build_only.py` and `c_llama_stamp.py` live; `IRON_LLAMA` overrides the default `$TMPDIR/../amd-iron-ctrlpkt/iron/applications/llama_3.2_1b`.
- **The Llama arms need amd-iron-ctrlpkt commit `12fcfbd`** (branch `ctrl-pkt-reconf-bcast-0-llama`, in `~/git/amd-iron.git`): the IRON checkout that carries `--reconfig-method`, `IRON_RECONFIG_PARTS` and `reconfig_correctness.py`. Without it `c4_llama.py`, `c4_parts.py`, `c4_correct.sh` and `x8_parts.sh` do not run.

## Task 13 records (2026-09-30): result files without an earlier row
Findings note (vault): `1-maps/ctrl-pkt/paper-inband-reconfig-findings-2026-09-30.md`, refutations first. Every result file is one campaign or one offline table; contrasts are paired within it.

| file | what it is |
|---|---|
| `e1c1_result.txt`, `e1c2a_result.txt`, `e1c2b_result.txt`, `e1c2b_floorgate.txt`, `e1c3_result.txt`, `e1c3_floorgate.txt` | stage B results (C1 ladder and floors, C2a regime map and MatMul, C2b knee and awaits at fixed bytes, C3 columns) with their floor gates; the arm maps and contrast specs are named in the rows above |
| `judged_c1.txt`, `judged_c2a.txt`, `judged_c2b.txt`, `judged_c3.txt`, `predictions_profiled*.txt` | the model's prediction beside each judged campaign, and its picks (`_g` = the loaded constants) |
| `e1c6_result.txt`, `e1c6_floorgate.txt`, `c6_arms_w5.txt`, `c6_points.py`, `test_c6_points.py`, `contrasts_c6_pick.json` | C6, span width: the paired-defined fastest set, pick accuracy and regret per point (mlir-aie `31b418a00`, read-out regenerated at `afc521774`) |
| `e1c7a_result.txt`, `c7a_arms_w5.txt`, `contrasts_c7a.json` | C7a, the STREAM apparatus check: zero at every level |
| `e1c7a_gpu_result.txt`, `e1c7a_gpu_remainder.txt`, `c7a_gpu_arms_w5.txt`, `c7a_gpu_remainder.py`, `contrasts_c7a_gpu.json`, `contrasts_c7a_gpu_floor.json`, `hb_gpu.py`, `hb_stream.sh`, `test_hb_stream.py` | C7a GPU escalation: raw check, floor check and the per-rep floor-subtracted remainder (hbg +4.5 [+0.5, +8.2], hbg2 unresolved) |
| `e1c7pg_result.txt`, `c7pg_constants.json`, `c7pg_constants.txt`, `c7p_g_arms.txt`, `predictions_profiled_g.txt` | C7p_g: C0's profiling map under the GPU load; INCOMPLETE, n=18 of 20 reps (2 h cap); loaded constants, cross-session with C0 |
| `e1c7bg_result.txt`, `e1c7bg_floorgate.txt`, `c7b_g_arms.txt`, `contrasts_c7bg_pick.json` | C7b_g: the C6 grid under the GPU load; the width-shift claim is withdrawn; pick 2 exact, 5 tie, 2 miss |
| `c7b_L*_arms.txt`, `c7p_L*_arms.txt` | STREAM-level arm maps (level 0 = C0/C6 constants); levels 1-3 not run (C7a read zero) |
| `offline_counts.py`, `offline_counts.txt`, `test_offline_counts.py` | X.cap, X.host, X.diff, X.ids, X.compile, X.uniq; X.diff and Llama X.cap recomputed on the C4 builds (`42aadbd7e`): 19.3% / 30.5% |
| `orderings.py`, `test_orderings.py`, `c5a_run.py`, `test_c5a_run.py`, `e1c5a_cells.txt`, `e1c5a_supp*_cells.txt` | C5a: the 50 random orderings and the safe probe cells with the supplementary disambiguation runs |
| `llama_offline.txt`, `llama_split.md`, `mc3_c2a.txt`, `xctx*`, `pmax_bisect.txt`, `x1_sizesweep.txt`, `t12e_refit.*` | earlier offline reconciliations and side measurements named in the vault lab notes |
