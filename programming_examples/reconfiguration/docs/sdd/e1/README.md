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
- **Not registered here** (need a ruling and their own registration): the handoff's amendment 2 and its later
  additions. These are span of width w in MC-1/MC-2, the HB host-bandwidth experiment, the MF model-form sweeps
  (knee against columns; await cost against payload), and every reproducer arm's predicted time from profiled
  constants.
- **C4 Llama builds:** the session needs its arms built at the campaign commit. The x8 builds (`$TMPDIR/x8/run`,
  20:18-20:23) predate `24332a89b`'s install (22:25).
  - Rebuild into `$TMPDIR/e1/c4` (`c4_llama.py` docstring), or show them identical to a fresh build, before C4.
  - Llama's builds are outside `e1_*`, so they are not in the tallies above.
