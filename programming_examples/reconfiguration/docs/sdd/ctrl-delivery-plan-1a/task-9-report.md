# Task 9 report: rung 20 `--entries A,B,A`, the campaign re-run rule, the device runner

**Status: BLOCKED.** The device stopped the batch at run 9 of 14, the pre-G3 control on the 12-class list.
- Run: `h9_r20_off_ps0`, `ENTRIES=<all12>`.
- Positions 1-9 completed and matched their references. Position 10, `main:gemv_ffn_rms`, timed out, and the driver
  logged a TDR.
- Validate after the batch still gives 3 PASSED. But there are 14 new amdxdna/TDR lines, so the batch is stopped.
- Nothing was retried. Runs 10-14 were not run.
- Runs 1-8 all PASS: every `A,B,A` arm (six) plus the one-entry `ENTRIES=A` and `ENTRY=A` runs.

## Commits
- `7444edaee reconfig: campaign.py -- a timeout stops the campaign without a re-run`
- `0533d6117 reconfig: rung 20 host -- --entries A,B,A: several classes in order in one context`
  - The host was committed although the task is blocked. The host is what exposes the finding, and every run of the
    new code paths that went to the device passed.
  - The README records the TDR as found.
  - Amend or revert it if you rule otherwise.

## Step 0: campaign.py, the one re-run rule
- `test_campaign_stops_after_second_failure` is replaced by two tests: `test_campaign_timeout_stops_without_rerun`
  and `test_campaign_mismatch_gets_one_rerun`. Both are the brief's code, formatted by black.
- RED: `Ran 177 tests ... FAILED (failures=1)`: `AssertionError: Lists differ: ['a', 'a'] != ['a']`.
- The rule went in between the PASS `break` and the `t == 2` stop. It checks `mism` on the log. Then
  `if to != 0 or not mism:` writes `STOP ... (timeout or no completed check: no re-run)` and returns False.
- The module docstring now states the rule.
- GREEN: `Ran 177 tests in 12.969s OK`. That is 176 at BASE + 1: one test removed, two added. The brief's
  "T0 + 44" is an old count, as Task 8 already noted.
- pre-commit: all hooks pass.

## Steps 1-4: host
- **RED**, checked on `c0_r20_off_ps1/test.exe`: both pre-device commands give `rc=2 error: unknown option --entries`.
- **Implementation** (`test.cpp`), following controller ruling 1 (F6):
  - The per-class code is shared: `ClassRun`, `load_class(c, ra, need_ref)`, `stand_up_class`, `bind_class`,
    `poison_class`, `dispatch_class` (poison + timed dispatch) and `check_class` (read back + compare).
  - `--entry X` is a one-class `ClassRun` served by these same helpers. Its `--ref`, init/warm and header code stays
    in `main`. Its behaviour is kept as it was:
    - it prints the first mismatch once;
    - after a timeout the pass is not aborted.
  - `run_entries` is the brief's code with the review IDs taken out of the comments. It uses the helpers.
  - My reading of F6: "the same load/poison/compare helpers" means shared helpers. I did not fold the `--entry`
    bench into `run_entries`, because its warm and untimed-dispatch init and its `--bw`/`--ref` modes differ from
    `--entries`.
  - `load_class` now also prints the `wrote <inputs> (N bytes, seed 1234)` line, as `--entry` did before.
- **Makefile:**
  - The brief's `ENTRIES`/`comma` block, with the REF check kept once.
  - `run_desc` reads `$(or $(ENTRIES),$(ENTRY)) from ...`.
  - `run_args` takes `$(if $(ENTRIES),--entries $(ENTRIES),--entry $(ENTRY))`.
- **h9 builds:** each of the six `cp -a c0_X h9_X && chmod -R u+w` copies ran `make all`. Each rebuilt only
  `==> clang h9_r20_<m>_ps<s>/test.exe`, with rc 0 and no warnings.
- **Checks in `h9_r20_off_ps1`:**
  - `--entries gemv_kv,nosuch,gemv_kv`: rc=2 `error: cannot read ../build_gen/manifest_nosuch.txt`
  - `--entry gemv_kv --entries gemv_kv`: rc=2 `error: --entry and --entries are exclusive`
  - `--entries gemv_kv --bw 1`: rc=2 `error: --entries runs the union ELF only (no --bw, no --ref)`
  - `--entries gemv_kv,repeat,gemv_kv --dry-order 1`: rc=0 `order: main:gemv_kv main:repeat main:gemv_kv`, ORDER-OK
  - An extra check, `--entries ,`: rc=2 `error: --entries is empty`
  - `make -n ... ENTRIES=gemv_kv,repeat,gemv_kv run` prints `./test.exe 1 --tag union --entries
    gemv_kv,repeat,gemv_kv ...`.
  - `ENTRIES=nosuch` stops with `*** ENTRIES: nosuch is not a class of build_gen/manifest.json. Stop.` (rc 2).
  - Extra: `ENTRY`+`ENTRIES` gives `ENTRY and ENTRIES are exclusive`, and `BW=1 ENTRIES=` gives
    `ENTRIES runs union.elf only (no BW=1)`.
  - `artifact_diff` between each c0 build and its h9 copy: `identical` for all six.
- **F6 check: the `--entry` messages are unchanged.** The same 9 pre-device invocations were run with the baseline
  `c0_r20_off_ps1/test.exe` and with the rebuilt `h9_r20_off_ps1/test.exe`, and their output plus rc compared with
  `cmp`. All 9 are **SAME**:
  - no args
  - `--entry` with no value
  - no `--refdir`
  - `--ref 1` without `--bw`
  - an unknown class
  - no reference
  - a reference of the wrong size
  - an inputs file of the wrong size
  - an inputs file of the wrong size with `--bw 1`

  The scratch refdirs are under `$TMPDIR/c9_f6/`.
- **pre-commit** (clang-format etc.) passes and leaves `test.cpp` unchanged: its md5 is the same before and after.
  So the binary on the device is the committed source.

## Step 5: the three-entry case
- `c9_pair.py` (the brief's code) on `c0_r20_off_ps1/union.prj` gives 189 candidates.
- The first candidate traced matched, and it is the only one traced:
  `gemv_rope rmsnorm 1: {0x4400} {0x400} {0x4400}`.
  - Trace, over/apply, pass 0, `(1,0) MUX_CONFIG`: init 0x400, gemv_rope 0x4400, rmsnorm 0x400, gemv_rope 0x4400.
- **Chosen: A=gemv_rope, B=rmsnorm, X=1**, written to `$TMPDIR/c9_pair.txt`.
- Evidence from `input_physical.mlir` (in `$TMPDIR/c9_pair_evidence.txt`):
  - gemv_rope `shim_mux_1_0` = {`DMA : 0, North : 3`; `DMA : 1, North : 7`; `North : 2, DMA : 0`;
    `North : 3, DMA : 1`}.
  - rmsnorm `shim_mux_1_0` = {`DMA : 0, North : 3`} only.
  - rmsnorm `switchbox_1_0` `packet_rules(South : 3)` has only `is_ctrl_pkt_overlay` rules (24/24, 31/15) and no
    `South : 3` connect.
- **Gates**, run on all six `c0_r20_*`:

  | check | result |
  |---|---|
  | sync_sat `A,B,A` | 6/6 GREEN (entries=3, findings=0) |
  | sync_sat `A` | 6/6 GREEN |
  | sync_sat all12 | 6/6 GREEN (entries=12, findings=0) |
  | wormhole, off/column/span ps1 | SAFE (0 findings) each |

  - all12 = `rmsnorm,gemv_rope,gemv_kv,repeat,gemv_scale,transpose,gemv_softmax,gemv_attn_out,residual_add,
    gemv_ffn_rms,gemv_ffn_swr,gemv_out_head`, written to `$TMPDIR/c10_r20_all12.txt`.
  - Logs: `$TMPDIR/c9_ss_{aba,a,all12}_<m>_<s>.log`, `c9_wormhole_<m>.log`, and the summary `c9_gate.log`.

## Step 6: device
- Scratch scripts, uncommitted:
  - `$TMPDIR/c_run1.sh` and `$TMPDIR/c_batch.sh`, verbatim from the brief. Neither pipes a device command.
  - A driver, `$TMPDIR/c9_device.sh`, that runs the 14 runs in the brief's order with the exit-code rule.
  - All of it ran as one detached background job, output to `$TMPDIR/c9_device.log`, polled from the foreground.
    Nothing was killed, piped or `timeout`-wrapped.
- Reading of "the same" (ruling 4): step 4's "The same on the other five arms" means `ENTRIES=$A,$B,$A`, with
  `WARMUP=0 ITERS=1 TIMEOUT=10000`, on each of the other five arms.
- Batch `c9d`:
  - **pre: `validate pre: 3`**, rc 0, journal cursor saved.

  | # | arm | vars | exit | outcome line |
  |---|---|---|---|---|
  | 1 | h9_r20_off_ps0 | ENTRIES=gemv_rope | 0 | `order: main:gemv_rope` ... `result=PASS`, 0 timeouts, lat 1570 us |
  | 2 | h9_r20_off_ps0 | ENTRY=gemv_rope | 0 | `result=PASS`, 0 timeouts, lat 1629 us |
  | 3 | h9_r20_off_ps0 | ENTRIES=A,B,A | 0 | `order: main:gemv_rope main:rmsnorm main:gemv_rope` ... PASS, lat 1367 us |
  | 4 | h9_r20_off_ps1 | ENTRIES=A,B,A | 0 | same order line, PASS, lat 289 us |
  | 5 | h9_r20_column_ps0 | ENTRIES=A,B,A | 0 | same, PASS, lat 405 us |
  | 6 | h9_r20_column_ps1 | ENTRIES=A,B,A | 0 | same, PASS, lat 274 us |
  | 7 | h9_r20_span_ps0 | ENTRIES=A,B,A | 0 | same, PASS, lat 739 us |
  | 8 | h9_r20_span_ps1 | ENTRIES=A,B,A | 0 | same, PASS, lat 278 us |
  | 9 | h9_r20_off_ps0 | ENTRIES=all12 | **4** | rc=2; `order: main:rmsnorm ... main:gemv_out_head`; `error: main:gemv_ffn_rms (list position 10) timed out; no further dispatch`; `STOP: timeout or no completed check` |
  | 10-14 | off_ps1, column_ps0, column_ps1, span_ps0, span_ps1 | all12 | not run | batch stopped |

  - Each `c_run1` pre-`make all` rebuilt nothing: 0 `==>` lines, no NOT RUN.
  - **post: `validate post: 3`.** New kernel lines: 14. Driver complaints: 14. `POST rc=1`.
    - The 14 lines are one event at 02:47:20: `amdxdna ... aie2_tdr_detect: TDR timeout detected`, then the firmware
      health report.
    - Health report: Context ID 15, DPU PC 0xffffffff, TXN OP ID 0xffffffff, Context PC 0x28b060ad. The fatal-error
      fields are all 0, and the timed-out sub command ID is 0.
- Journal-line counts per batch: 14 new kernel lines after the cursor, all 14 from amdxdna/TDR.
- Validate counts: 3 before and 3 after.
- Logs:
  - `$TMPDIR/c9_device.log` (driver)
  - `$TMPDIR/c9d_run{1..9}_t1.log` (per run)
  - `$TMPDIR/c9d_kmsg_new.log`, `$TMPDIR/c9d_validate_pre.log`, `$TMPDIR/c9d_validate_post.log`
  - `$TMPDIR/c9d_*_pre_*.log` (the make-all no-op checks)

## Step 7
- The README has a new subsection, "Several classes in one context (`ENTRIES=`)". It gives:
  - the usage and its purpose (G3's three-entry case);
  - the pair and its trace evidence;
  - the device outcome as found, including the run 9 TDR.
- Committed with the host, as 0533d6117.
- Task 9 results are appended to `$TMPDIR/c_ledger.md`.

## Concerns / for the controller
1. **The 12-class pre-G3 control hangs on off_ps0 at `gemv_ffn_rms` after 9 other classes in one context.**
   - sync_sat is GREEN on that list.
   - Each class passes alone on this build (README, 36/36 on `u_*_ps0`).
   - Positions 1-9, including `residual_add` right before it, completed and matched.
   - So this looks like a cross-class sequencing hazard on the shipped pre-G3 serial build that sync_sat does not
     model. That is exactly what this control exists to separate from G3.
   - A lead only, not checked: the README audit notes that serial `off` skips the tile sort, and union
     `gemv_ffn_rms` serial has 151 transfers against 88 BDs.
   - Not yet excluded: a host cause specific to `--entries`. Candidates are the 12 classes' buffers all being
     allocated at once, and `main:init` binding `classes[0]`'s buffers. The one-class and `A,B,A` runs of the same
     code passed on all six arms.
   - Your decision: what to run next. Options are a shorter prefix list, or the same list on a ps1 arm. Any of them
     is a new device run and needs your go-ahead after this TDR.
2. The `--entry` path still queues its pass compare after a timed-out dispatch, as before. Ruling F6 said its
   behaviour stays unchanged. Only `--entries` stops after a timeout.
3. Of the 189 candidate pairs, only the first was traced, because it matched. The others are untested.
