# E1 second registration: qualitative predictions (C0, C6, C7)

Spec: vault `1-maps/ctrl-pkt/paper-inband-reconfig-handoff-eval.md` at vault commit `354daf0`, the "Amendment 2" blockquote.
Plan: `docs/paper-eval-plan-e1.md`, "Revision 4" and Task 11c. The quotes below are verbatim from that commit.

**No predicted times are in this file.** Per the spec ("Predictions first"), each arm's predicted time comes from C0's
profiled constants (`e1_profile.py` on C0, then `model_fit.py predict-profiled`). It is committed as
`predictions_profiled.txt` after C0 and before C1's first dispatch (plan Task 12 Step 0c). For C7, the constants are
profiled per load level (C7p_L0-3) and the predictions are committed before C7b. The Task 11 `predictions.md` still
covers C1-C5.

## C0: profiling and model form (no outcome is predicted; C0 chooses the form)

The form is chosen from these readings, before any prediction is committed:

> - **X5 primitives become P0** (one near-empty transfer + await = the round trip; the empty-image reset), and the profiling scripts (X3b awaits at fixed bytes, X3a PAD sweep, X4 width, X5) ship in the artifact, each printing its constant with a CI.
> - **MF: settle the model's form before recording predictions (2026-09-28, author: "update the model if it is lacking").** The additive form (floor + round trip × critical awaits + lane rate × words above a knee + issue × columns + cost × BD writes) is contradicted by `t12e`: 10 extra awaits cost +63.1 / +55.1 / +47.0 µs at PAD 0 / 4000 / 8000, so an await gets cheaper with payload, and the record says the knee's mechanism is not established. A per-epoch max(round trip, lane) form is also out: at PAD 8000 it predicts the s8 split nearly free (≈ 50 µs lane in 8 segments of ≈ 6 µs ≈ one round trip), against +47 measured. Derive the form from the epoch schedule (the CP writes and starts each column's chain in turn; chains stream concurrently; the drain waits for the slowest), then choose between candidates with two discriminating sweeps:
>   1. **The knee against columns:** CPR PAD sweep (fine steps through the knee) at `COLS` ∈ {1, 2, 4, 8}. If the lane hides under the CP's issue of the other columns' chains, the knee grows with columns; if under the round trip, it does not.
>   2. **The await cost against payload:** segments per chain k ∈ {1, 2, 4, 8} at PAD ∈ {0, 1600, 4096, 8000}; how much of each added await overlaps streaming.
>   - Also profile the BD cost directly (chains that differ only in BD count at fixed words) and take the floor from the run-only floor arm.
>   - Record which form the data picks and why, in the lab note, before any prediction is committed.

The primitives and the P1 profiling predictions that C0 reads (spec, P1 items 1 and 3):
> 1. **X3b: awaits at fixed bytes.** `p` at PAD 0 with k ∈ {1, 2, 4, one per tile}, paired. Today k = 2 and 4 are single runs only. The prediction is linear in k with a slope ≈ RTT; the refuter is a slope that is not significant.

> 3. **X5: primitives.** One shim-DMA start plus await with a tiny payload (the RTT), and one empty-image load (the partition reset), each with median and CI. The prediction is RTT ≫ the CP's per-word cost.

How C0 reads them:
- MF-1 (`mf1_C<c>_P<p>`, CPR, COLS 1/2/4/8): the knee per COLS is `model_fit.py knee` on level − `mf1_C<c>_fl`
  against busiest-lane words (`counts/`). The additive form predicts the same knee at every COLS; the epoch form
  (`epoch_issue`) predicts a knee that grows with columns.
- MF-2 (`mf2_k<k>_P<p>`): per PAD, the per-rep slope against critical awaits (x from `counts/`). A slope that falls
  with PAD is the overlap that `t12e` shows (+63.1 / +55.1 / +47.0 us for 10 awaits at PAD 0 / 4000 / 8000).
- X3b at PAD 0 is MF-2's PAD-0 row (`rtt_x3b` in `c0_profile_spec.json`), and the X5 round trip is `rtt_fl` − `rtt_nop`.
  Task 11b could not resolve `_data > nop` from single runs (a gap of at most ~1 us). If the paired CI includes 0, the
  primitive does not carry the per-await cost; the X3b slope and the PROBE_WAVES slope are then the readings the model
  uses, and the lab note says so.

## C6: span width

> - **Span comes back** (it was under "Not needed"): add `span` beside `off` and `column` in MC-1 at `ROWS` ∈ {2, 4} × `PAD` ∈ {0, 1600, 4096, P_max}, and in MC-2 on the whole-array matmul. The read-out per point is which of the three is measured fastest, the model's pick, and the time lost when they differ.
> - **Span's explanation (author, 2026-09-28):** the paper shows span and explains it, whether or not it wins. Add (i) `COLS` ∈ {1, 8} at `ROWS=4`, `PAD=P_max`, `off` and `column`: does the per-column cost grow with payload (host-memory bandwidth binding)? `t12e` says no up to PAD 4000 (+34.1 / +31.2 µs); (ii) span with and without the drain merge (S2) at each MC-1 span point, with the drain count per point; (iii) per span build: rule slots used at the source trunk, BD writes and host operations against `column`. Prediction: span never beats column in this regime (lane time is equal; its saving is host reads, which do not bind); refuted by any span win, in which case report which resource binds.
> - **Span width and the host-bandwidth experiment (HB; author, 2026-09-28, final).** The paper presents multicast as **span of width w**, uniform groups of w adjacent columns (`--ctrlpkt-span-groups`), width 1 = today's `column`. **No grouping search and no non-uniform partitions.**
>   - **Arms.** Widths 1, 2, 4, 8 (and `off`), drain merge on/off for w > 1, on Micro-8x4 (`ROWS` ∈ {2, 4} × `PAD` ∈ {0, 1600, 4096, P_max}) and the whole-array matmul. Counts per arm: host bytes read, busiest-lane words per epoch, drains, rule slots at each source trunk, BD writes, host operations.

Refuters, as the spec states them:
- **Any span win**, i.e. a span arm (w2/w4/w8, with or without s2) measured faster than `col` at the same (ROWS, PAD)
  or on the matmul. The paired diff `span - col` has a CI entirely below 0. If this happens, report which resource
  binds, from explanation items (i)-(iii).
- **A width > 1 winning without load:** C6 is the unloaded condition, so a win there refutes the HB prediction too.

The counts each reading uses (offline, `counts/`):
- host bytes read, busiest-lane words per epoch, drains, rule slots per source trunk, BD writes and host operations
  per arm: `c6_counts.txt`;
- (ii) drains with and without S2: `c6_counts.txt`, columns `drains` and `crit_awaits`;
- (iii) span against `col` at the same point: `c6_vs_column.txt`.

## C7: host bandwidth (HB)

>   - **Host-memory load.** STREAM on the CPU cores (threads pinned) at 0 and 3 intensities; record its achieved bandwidth per level. It is an aggressor, not a measurement; no NPU-side throttle is assumed. **Escalation:** if the apparatus check below reads zero at STREAM's heaviest level, add a GPU streaming co-runner before concluding; the CPU alone may not reach the bandwidth at which the NPU's lanes contend.
>   - **Apparatus check first:** width-1 multicast at `PAD=P_max`, `COLS` 1 vs 8, per load level, read as (8 lanes − 1 lane) loaded minus unloaded (a package-power clock drop slows both alike). If it is zero even after escalation, report that and stop HB: wider nets have nothing to win on this SoC.
>   - **Profile the model's constants at every load level,** then commit each arm's predicted time and the predicted best width before the timed runs.
>   - **Prediction.** No width > 1 beats width 1 without load; under load, a width > 1 gains only if the check is nonzero. Refuted by a width > 1 winning without load.

Run order and stop rule (in each C7 map's header):
1. C7a, the apparatus check, runs first. The check at level L is (`hbL_C8` − `hbL_C1`) − (`hb0_C8` − `hb0_C1`), paired
   (`contrasts_c7a.json`).
2. If it reads zero (CI includes 0) at STREAM's heaviest level, escalate to a GPU streaming co-runner (the SoC's
   integrated GPU, c5:00.0). "Heaviest" means the highest logged triad bandwidth, which is level 2 (~117 GB/s), not
   level 3 (Task 11b).
3. If it is still zero, report that and stop HB. C7p and C7b are not run.
4. Otherwise run C7p_L0-3 (C0's map at each level), profile the constants per level, and commit each arm's predicted
   time and the predicted best width. Then run C7b_L0-3 (C6's grid at each level).

Refuter: **a width > 1 winning without load** (C6, or C7b_L0).

## Declared before the data (review fix round 1, controller rulings)

1. **Profiling and judging overlap.** `profile_judge_overlap.txt` (`profile_judge_overlap.py`) lists the 95 judged
   arm lines (C1-C3, C6, C7a, C7b_L0-3) that share a configuration with a C0 profiling arm, with the constants each such
   C0 arm feeds. A configuration is the same rung, knobs, PAD, ROWS, COLS and NUM. `model_fit.py predict-profiled
   --overlap profile_judge_overlap.txt` reports its **headline** error over the arms not listed, labeled "held-out
   configurations". The all-arms figures are printed beside it and labeled as such. Selection accuracy and regret are
   reported both ways too.
2. **Levels across campaigns.** A predicted time is the model's above-floor prediction, with every constant from C0,
   plus the **judged campaign's own run-only floor**. Every arm of one geometry has an op-identical `_data` stream
   (Task 4), so any same-geometry floor measures the same data path. The floor is chosen by
   `model_fit.judged_floor` (controller ruling, fix round 1):
   1. the arm's own `<label>_fl`;
   2. else, among the campaign's `_fl` arms of the arm's geometry, the one that matches the most of METHOD, PARALLEL,
      PARALLEL_SHIMS and MERGE_ENABLE;
   3. on a tie, the geometry's CPR floor (ctrlpkt, PARALLEL=1, MERGE_ENABLE=1). If there are several CPR floors, the
      one with delivery off is used, then the first label;
   4. no floor of that geometry in the campaign, or a tie with no CPR floor, is an error. A floor never comes from
      another geometry or another campaign.

   The missing floors were added to the maps:
   - C2a gains `mm_c2_fl`, `mm_c4_fl` and `mm_c8_fl` (rung 17 CPR, DATA=1) for MC-2's matmul widths.
   - C7a gains `hb<L>_C1_fl` / `hb<L>_C8_fl` per load level. Rule 1 pairs each check arm with its own level's floor.

   With these, every judged map resolves. For example, C1's `pw2`/`pw4` tie on `p_fl`/`pcs_fl`/`ps8_fl` and get
   `pg1_fl`, and C2a's `mcB_*` get `pg1_fl`. The registered number is the above-floor prediction (`above_floor_us`).
   C0's own floors appear only in the provisional predictions-first record, and are never taken from another rung.
3. **The knee at the low end.** MF-1 adds ROWS=1 points, where the busiest lane starts at 559 words at every COLS
   (ROWS=4: 2137). This lets the knee be placed below 2137 words.
   - If `model_fit.knee` reads `at_grid_edge` at the low end (K = 0), the knee is reported as "<= 559 words"
     (the lowest lane of the points fitted).
   - Sweep 1 (the knee against columns) is then read from the lane slope's onset only.
   - The knee points of both ROWS are each taken over their own geometry's floor and net of BD
     (level - floor - bd*bd_writes).
4. **Selection.** The candidates are the CPR deliveries: off, column, and span w=<w> with or without S2. A/A labels
   (`aa_*`) are never candidates. A pick is judged by its delivery, not its label.
