# Task 14: whole-branch review (plan ctrl-delivery-plan-g1-m0)

Reviewer: fresh, read-only on tracked files, no device dispatch, no subagents. 2026-09-26.
Scope: `718e2603e..c78faa101` (13 commits), the SDD ledger `progress.md`, the numbers ledger
`$TMPDIR/g1_ledger.md` and the result files next to it.

## Verdict

**No Critical.** One Important (a records claim), and a set of Minor items. The code is correct as one unit, as
far as I can read it. Every changed arm has a device PASS on file. The identity claims hold on the files I
spot-checked, and the Softmax argument shows on the artifact.

## What I checked, and the outcome

1. **Device PASS on every changed arm.**
   - `g1_identity.txt`: 19 `pred=changed got=changed`, 57 `pred=same got=same`, no mismatch.
   - `g1_dev_table.txt`: 71/71 PASS, validate 3 before and after, 0 kernel lines, `stop=0`.
     - All 14 changed rung 19 arms are there (ps0 control plus ps1).
     - Rung 18 `off`/`column` ps0 and ps1.
     - Rung 20 `off`/`column`/`span`: a ps0 `rmsnorm` control plus all 12 classes on ps1 (3 x 13 = 39).
   - The ledger records the Task 9 Step 1 first runs (four, all PASS).
   - Llama: `g1l_run.out`, `g1l_run_ctrlpkt_parallel_column.out` and `g1l_run_ctrlpkt_parallel_span.out` each show
     rc=0, compiled=0, `bit-identical True`, validate 3/3, 0 kernel lines.
   - **Confirmed.**
2. **Identity claims.** I ran `artifact_diff.py` under `env.sh`:

   | arm | c0 vs d1 | c0 vs g1 |
   |---|---|---|
   | `r18_off_ps1` | identical | 8 `config_*.bin` + elf size differ (changed, as claimed) |
   | `r18_off_ps0` | identical | identical (serial, as claimed) |
   | `r19_xroute_ps1` | identical | identical (kept epoch, as claimed) |
   | `r19_core_f3_ps1` | identical | changed (as claimed) |
   | `r20_span_ps1` | identical | only `rmsnorm.bin` and `transpose.bin` differ, matching the README's single-column span claim |
   | `r17_c8_column_ps1` | identical | identical (as claimed) |

   **Confirmed.**
3. **Numbers in the new README sections and the spec note, against the sources.**
   - Rung 17 M0 table and levels, rung 18 M0 table and levels, and both A/As match `m0_result.txt` digit for digit.
   - The rung 18 and rung 20 G1 tables match `g1_result_r18.txt` and `g1_result_r20.txt`.
   - The llama A/B deltas, intervals and signs match `g1_llama_ab.txt`. I also recomputed the llama levels from the
     60 raw `g1ab_*.disp` files (the median of the per-invocation medians of `d[4:32]`): 106443/105900,
     106194/105791 and 107157/106999, exactly as in the README.
   - The census rows match `g1_census.txt`: r18 256/256; r19 40 arms at 8/10/12/16/24/32 cores, all proved; r20
     76/76; r17 0/N over 24 arms; the kept-epoch reasons and their counts (r18 span 8, r20 span 9, the r19
     xroute/array and span22/41/51/src1 rows).
   - Epochs match `g1_epochs*.txt`, including rung 20 span's per-class 3->2 / 4->4 / 2->2.
   - The llama `.bin` counts, one_fewer/same and 102/103 match `g1_llama_gates_*.txt`.
   - The TXN op counts, payload words, 683 `.bin`, 32 token pushes and the r20 2397 words come from the ledger.
   - Percentages check out: -0.45%, -0.34%, ~10%.
   - Exceptions: I1, M1, M2, M3 and M4 below.
4. **The Softmax argument is on the artifact.** `g1_llama_gates_<m>.txt` lists "kept-epoch entries by op" with
   `op9_Softmax 16` on all three arms. `g1_llama_epochs_<m>.txt` has exactly 16 `op9_Softmax` entries, all `3 -> 3`,
   on each arm. The overlap is still `op9_Softmax` 0x1f040/0x1f050 only. **Confirmed.**
5. **Code as one unit.** Details under "Code notes" below.
   - The six new lit files pass (`lit` on them in `build/`; lit's config probed the NPU on startup, and nothing was
     dispatched).
   - Both FG1b unittests pass.
   - None of the 13 commit messages has a trailer. All are a subject line only, prefixed `reconfig:`.
6. **Measured vs hypothesis.** Every model reading is labelled "a model, not a measurement" or "Hypothesis,
   untested". The single-invocation latencies are labelled "not measurements". The labels are correct. M2 and M3 are
   about the arithmetic inside the labelled readings, not about the labels.

## Findings

### Important

**I1. "128 runs, all rc 0" counts 19 superseded order runs whose output is BAD.**
- Where: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md:1746`. Source: `g1_ledger.md` Task 6
  Step 5.
- `g1_gates.txt` (14:23:17) has 128 lines: 52 sync_sat, 19 each of deliver, wormhole and reach, and **19 order
  lines**.
- Those order lines are from the first, wrong `g1_order.py`. Each reads `bad=<every entry>`, for example
  `r20_off_ps1 order rc=0 SUMMARY entries_with_data=12 bad=12`. The rc is 0 only because the script never exits
  nonzero on BAD.
- The valid order result is `g1_order.txt` (14:24:00, 19/19 `bad=0`), written after the script was fixed (14:23:45).
- So the README's "128 runs, all rc 0" silently takes in 19 runs that were superseded and that show BAD. A reader who
  checks it against the file finds BAD lines under an "all rc 0" claim.
- Fix:
  - Reword the README to: "109 gate runs, all pass (`sync_sat.py` GREEN on 52 ..., deliver/wormhole/reach 19 each);
    order check 19/19 `bad=0` (`g1_order.txt`)".
  - Correct the ledger line the same way.
  - Mark the 19 stale order lines in `g1_gates.txt` as superseded, or delete them.
  - Optional: have `g1_order.py` exit 1 on any BAD, so its rc means something.

### Minor

**M1. The spec note overstates llama default identity.**
- Where: `programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md:94`, "Default off: 76/76 rung arms
  and llama byte-identical".
- Only one llama arm was measured, `ctrlpkt_parallel_column` (0 of 683 `.bin`), which is the plan's Task 7 Step 1
  design. The rung 20 README states it precisely.
- Fix: "... and llama (`ctrlpkt_parallel_column`, 0 of 683 `.bin`) byte-identical".

**M2. The rung 18 G1 "M0 reading" mixes modes and has no lower end.**
- Where: `18-reconfig-scaling/README.md:569-573`.
- The text says the saving is "worth between RT and RT + Te". The ~2.8-3.5 us it then gives is column's upper end
  (1.8 + 1.0) next to off's upper end (2.5 + 1.0). It is not a per-mode [RT, RT + Te] range, which the plan (Task 12
  Step 1) asked for: the lower end subtracts the Te estimate.
- As a result:
  - "`off` matches (-3.5 us)" really means off sits at its upper end.
  - "`column`'s -11.0 us exceeds the reading about 3x" is about 3.8x against column's own reading (~2.9 us).
- Fix: give each mode its own range, for example off roughly [2.6, 3.5] us and column roughly [2.6, 2.9] us, using
  Te ~0.2 us per enable BD from the ~0.6 us off-column difference over 3 extra BDs, or say that only the upper end is
  shown. Then change "about 3x" to "about 4x (vs column's ~2.9 us)".
- The ledger's Task 12 line carries the same arithmetic; update it too.

**M3. "Per drain, RT + Te is ~2.0-2.5 us" leaves out the column figures.**
- Where: `18-reconfig-scaling/README.md:543`; also `17-whole-array-matmul/README.md:483`, "in line with the ~2.0-2.5
  us rung 18 reads".
- Rung 18 column reads OLS 1.788, W2 1.755, W4 1.843 and W8 1.947 us.
- Fix: "~1.8-2.5 us (column ~1.8-1.95, off ~2.4-2.5 by OLS/W8)". The same imprecision is in the ledger's readings
  line.

**M4. The llama M0 reading claims the measured value "lies inside the [RT, RT + Te] range" with no lower end
computed.**
- Where: `20-decode-union/README.md:504-506`.
- Only an upper end (~0.6-0.7 ms) is given, so "inside" is not shown.
- Fix: either compute the lower end (274 x (RT + 2 MW), with RT = the per-drain figure minus the Te estimate), or
  write "below the upper end (~0.7 ms)".

**M5. The README quotes a code phrase that this change removed.**
- Where: `19-ctrl-multicast-bench/README.md:1659` quotes `AIECtrlPacketToDma.cpp`, "the one load-bearing barrier".
- The same branch reworded that comment to "the load-bearing barrier by default" (`AIECtrlPacketToDma.cpp:795`).
- Fix: quote the current text, or cite the line.

**M6. Temporal wording in new comments ("today's") goes against D18.**
- Where:
  - `lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp:154-155` and `:208-209` ("0 ... is today's single write");
  - `tools/aiecc/IRTransforms.h` (getCtrlPktToDmaPipeline doc, "0 or 1 is today's single epoch");
  - lit headers in `ctrl_pkt_to_dma_enable_waves.mlir` ("today's behavior") and `dma_to_npu_ctrl_id_repeats.mlir`
    ("today's single maskwrite32").
- Fix: "the default single write/epoch".

**M7. A comment reflow artifact.**
- Where: `AIECtrlPacketToDma.cpp:528-529`, "verifies per build. All or" / "nothing per configuration".
- Fix: reflow.

**M8. `ctrl-id-repeats` loops forever at `UINT_MAX`.**
- Where: `AIEDmaToNpu.cpp:210`, `for (unsigned k = 0; k <= repeats; ++k)`.
- It is a hidden probe and unreachable in practice.
- Fix: `for (unsigned k = 0; k < repeats + 1ull; ++k)`, or cap the option.

**M9. The `enable-waves` option text does not mention fewer waves.**
- Where: `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` (`enable-waves`) says "capped at the column count".
- When W does not divide the column count, the phase gets fewer than W waves (8 columns: W = 5-7 give 4). The rung
  18 README says so; the option text does not.
- Fix: add one clause to the option text.

**M10. A measured number in a code comment has no ledger source.**
- Where: `AIECtrlPacketToDma.cpp:808-810`, "measured worst case 10: rung 18 `off`, rung 19 `dma_f4_off`, rung 20
  `off` `gemv_rope`, 6 + 4".
- No ledger line or result file records it.
- Fix: add the count, and how it was measured, to the ledger's Task 6 section, or drop "measured" from the comment.

## Triage of the SDD ledger's deferred minors

| deferred item | disposition |
|---|---|
| T1: hand-written switchbox/connect routes and kernel lock intrinsics by hardware id are outside the model | Documented in the rung 19 README "Known limits" and the spec note. **Acceptable.** |
| T2: no test for "rep unproved, dup proved" | Stated in Known limits. The logic is trivially safe: the representative never gains the attribute, and the dedup only removes it (`AIECtrlPacketDedupMulticast.cpp:148-151`). **Acceptable.** |
| T3: merge comment and remark wording (folded into Task 4) | The current comment says "issued from its representative's own column". **Addressed.** |
| T4: "representative" also used for plain xroute single tiles; merge comment paraphrases | Cosmetic; the comment is accurate enough for readers. **Acceptable.** |
| T5 M2: waves < W when W does not divide the column count | In the rung 18 README; not in the option text (M9). **Acceptable.** |
| T5 M3: a legalize split drops the attribute | In Known limits (safe direction; a core enable is one word). **Acceptable.** |
| T5: zero-length S2MM hypothesis | Fixed: `s2mmLength` refuses it, with lit `unproved_s2mm_zero_length`. **Addressed.** |
| T5: nested entries; host-device buffer symbol in a configuring sequence | In Known limits (conservative refusal). **Acceptable.** |
| T5+: CommandLineOptions.h comment said both probes keep epochs | Fixed in `9a84bf590` ("Each moves one variable and keeps the payload unchanged"). **Addressed.** |

None of them needs fixing before merge.

## Code notes

Checked, with no finding:

- **The checker** (`AIECtrlPktCoreStartCheck.cpp`).
  - The gate is the first blocking own-tile acquire with `init < v`. A lock with no init counts as init 0 only on
    tiles that have a core; any other unknown init refuses the core.
  - Before the gate, the walk enters only a `scf.for` that provably runs, with the unsigned comparison honoured. It
    refuses:
    - any release;
    - any other region op;
    - any op with effects;
    - a Pure op with a memref operand, unless it is ViewLike.
  - Indirect lock values refuse every core of the device. Unmodelled runtime-sequence ops and unresolved host
    targets refuse every core too.
  - `lockFed` requires every releaser to be host-fed:
    - a proved core; a cycle through a core refuses;
    - an S2MM BD with a positive constant length whose sources are all runtime-driven shim MM2S channels (not a
      static `shim_dma`), or MM2S channels whose every BD passes `bdFed`;
    - an MM2S BD that passes `bdFed`: its acquire is blocking, enabled, on its own tile, not host-written, gating,
      and on a host-fed lock.
  - A releaser inside a runtime-sequence BD falls into "outside a core or a DMA BD chain" and refuses, which is
    conservative.
  - As a module pass it has no cross-device race.
- **The hand-off** (`AIEExpandLoadPdi.cpp:218-236`). It scans exactly the ops generated between the preload (or the
  previous op) and the `load_pdi`. It keys on (col, row) from the packet address and marks only core-enable packets.
- **The dedup AND.** Correct in both directions.
- **The merge** (`AIECtrlPacketToDma.cpp:516-572`).
  - It enforces all three conditions over the config and enable groups, all or nothing, with the remark at the first
    enable.
  - `pushColumnChains` keeps vector order per `srcCol`, so each enable follows its column's config BDs.
  - The waves probe guards on `!enableGroups.empty()` and no prefix, so merged configurations and span are
    untouched.
- **The aiecc and `common.mk` plumbing.**
  - The default pipeline strings are unchanged. Merge and waves are appended only when set, and ctrl-id-repeats
    swaps in a parsed pass only when nonzero.
  - All three are gated on `--reconfig-method=ctrlpkt`.
  - `PROBE_WAVES` in {0, 1} and `PROBE_IDREP=0` add no flag, which is consistent with the byte-identical W1 nulls.
- **The premise the proof rests on.** "Host-fed data is issued after every delivery epoch" is verified per build by
  the workspace `g1_order.py`, and the README says so. Structurally, the lowering emits app ops only after the config
  phase's awaits. The premise is not a repo tool. Promoting `g1_order.py` into `$T`, with a test, would make it
  reproducible. That is optional and not a finding.
