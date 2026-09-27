# Plan review r2: executability and measurement validity

Plan: `programming_examples/reconfiguration/docs/ctrl-delivery-plan-g1-m0.md` at `7c844a50a`.

Method: everything below was run offline. Nothing was run on the device, and no tracked file was changed.
- The plan's helper scripts were pulled out of the plan text into a scratch dir and run against the existing
  `c0_*` prjs and the llama baselines.
- The FG1b plant was run through the real `Planted` harness and `deliver.py` on `build_t0d_span`.
- The lit-case IR was parsed with the installed `aie-opt`.
- The expand path was run offline (`aie-opt --aie-expand-load-pdi`).
- Accessors and line references were checked against this tree.
- The Task 11 design statistics were recomputed from the `cp_r18_pr_*` samples.

Verdict: **no Critical, 7 Important, 8 Minor.** The round-1 exec fixes are mostly correct. Two of the new
helpers break on first contact (m0_check.py, the FG1b plant). There is one substantive wrong prediction: span
arms whose entries have no cross-column prefix will merge, which affects llama span and rung 20 span.

## Round-1 fixes verified

| r1 item | check | result |
|---|---|---|
| I1 predictor | `g1_predict.py < c1_arms.txt` | runs; 18 changed (r19 core/dma/switch/full ps1 ×12, r19 dma_f4_off/c2_off ps1, r18 off/column ps1, r20 off/column ps1), 58 same. Flag-based, as intended. See I3 below for the span exception |
| I2 g1_order | run on c0 prjs of r18/r19/r20 and on llama `ctrlpkt_parallel_column` | executes; `bad=0` everywhere (llama: 322 entries, 4 s) |
| I2 g1_epochs | c0 prj as both args | executes; r18/r19/r20 off/column: every entry 3 epochs, r20 `repeat` 2; llama `ctrlpkt_parallel`: 290 entries at 3 epochs, 32 at 2, 16 Softmax, so the expected "about 274" is exactly 290 − 16 (about 2 min per llama arm) |
| I2 m0_check | c0 prj as both args, W=1 K=0 | **crashes** (Important I1); with the one-token fix: OK on r18 off/column and r17 C=8 off/column; r18 off `config_1` BW 144, PATCH 144, W 40, MW 32, SYNC 32, token pushes 32, as the plan states; `enable_cols` = 8 on all four |
| C1/C2 flags | `c_run1.sh`, `campaign.py` | both run `make BUILDDIR=<dir> <flags> all` and refuse any `==>` (NOT RUN); `c_run1.sh` refuses `c0_*` without `ALLOW_C0=1`. Rung 20's `UFLAGSTAMP` + `$(AIECC_BIN)` confirmed (`Makefile:76-94`); rung 18 has no stamp. The "a dir's flags are its build flags" rule is correct and necessary |
| C3 FG1b | plant through `Planted` + `deliver.py` | the drop-the-awaits-before-the-enable idea is right, but the locator **raises StopIteration** on this fixture (Important I2); with the fix: `%9` (col 0) found, the awaits of `%7`/`%8` dropped, `deliver.py` rc=1 `ORDER epoch 1 tile (1, 2)/(1, 3): 2 unordered routes`; control plant rc=0 PASS |
| I4 lit fixtures | fixtures read, IR parsed | `merge_cross_sourced` and the expand fixture are still wrong (Important I5, I6); the rest are sound |
| I6 statistics | recomputed from `cp_r18_pr_{off,column}_ps1_rep1..30_r1.samples` | per-arm q10 sd 3.807 / 3.818 us, paired sd 4.787 us (240 samples per invocation). 1.96·1.25·4.79/√60 = 1.52 us; /7 = 0.22 us; /512 = 3.0 ns. Correct |
| I7 census file | `input_with_addresses.mlir` is the output of the pipeline the checker runs in | correct |
| M1/M2 aiecc | `CommandLineOptions.h:418` global `reconfigMethod`; local `method` at `aiecc.cpp:1347`; `parallelShimsFlag` `:1402`; `withAddresses` lambda `:1049-1079`; `getCtrlPktToDmaPipeline` / `getPerDeviceDmaLoweringPipeline` each have one caller (`:1440`, `:1444`); `getInputWithAddressesPipeline` one caller (`:1075`) | correct |

Accessors checked against `AIEOps.td` / `AIEX.td`: all correct.
- `UseLockOp::getBlocking()` returns `std::optional<LockBlocking>`, and the enum has `NonBlocking`/`Blocking`.
- `getAcqEn()` is a `bool` with default true; `acquire/acquireGE/release`; `getLockOp()`.
- `LockOp::getTileOp/getInit`; `TileOp::getCoreOp`; `BufferOp::getTileOp`; `CoreOp::getElfFile/getTileOp`.
- `DMAStartOp` is a terminator with `isSend/getChannelIndex/getDest`; `NextBDOp::getDest`.
- `ShimDMAAllocationOp` has `tile`, `channel_dir` and `channel_index` (i64).
- `FlowOp` and `PacketSourceOp`/`PacketDestOp` have tile/bundle/channel operands; `PacketFlowOp` is SingleBlock, so it has `getOps`.
- `NpuWrite32Op`/`MaskWrite32`/`BlockWrite` have optional `buffer` (FlatSymbolRef), `column` and `row` attributes.
- `AIEX::SetLockOp::getLock`; `DeviceOp::getTargetModel`.

Lit IR:
- `proved_memtile_relay` parses as written.
- The `NonBlocking`, `{acq_en = false}` and acquire-equal (`Acquire`) variants parse.
- A runtime sequence with `aiex.npu.write32(...) {column, row}` plus `aiex.set_lock(%icons, 1)` parses.

Other facts:
- No rung design (r17/18/19/20 c0) has any host `npu.write32/maskwrite32/blockwrite/set_lock` at input-with-addresses time, and none has an `aie.shim_dma` region or an `elf_file` core. So the host-write and static-shim refusals cannot fire on rungs.
- The rung 18/19/20 core bodies start their loop with a consumer (init 0) acquire, which is consistent with "every core proved".
- The first acquire of rung 17 is the `C_L1L2` producer lock, followed by `collapse_shape` (effect-free) and then the buffer switch or `zero_i32` call, as stated.

---

## Important

### I1. `m0_check.py` crashes: `txn_decode.decode_file` already returns the op list.

Evidence:
- `txn_decode.py:81-82` is `def decode_file(path): return decode(open(path,"rb").read())[1]`.
- The plan's `ops()` then indexes `[1]` again, which yields one `Op`.
- Running it on each of the four c0 prjs gives `TypeError: 'Op' object is not iterable`.

Fix: `collections.Counter(op.kind for op in txn_decode.decode_file(sync_model._local(prj, inst[e]["TXN_ctrl_code_file"])))`.
- With that one change, the script runs and prints OK on `c0_r18_{off,column}_ps1` and `c0_r17_c8_{off,column}_ps1` (W=1, K=0).
- Also correct the plan's API note (Task 8 Step 3): `decode_file → ops`, and `decode(bytes) → (header, ops)`.

### I2. The FG1b plant raises `StopIteration` on the actual span fixture, and the plan's fallback names the wrong op.

Evidence: in `build_t0d_span/.../ctrlpkt_to_dma.mlir` `@config_1`, every `dma_start_bd_chain_for` names
`@ctrlpkt_*`: `%0..%9` before the data and `%12`/`%13` (teardown) after it. The data is
`aiex.dma_configure_task_for @a1_shim_alloc` + `dma_start_task`. So
`next(n for n in push if "@ctrlpkt_" not in lines[n])` has no candidate, and the test errors instead of failing.
The plan's hint ("if the first data op is a `dma_memcpy_nd` ... extend `first_data`") names an op that is not
there.

Fix (verified): take `first_data` as the first line that is a non-`@ctrlpkt_` chain push, a `dma_configure_task_for`,
or a `dma_memcpy_nd`.
- Then `enable` = `%9` (col 0) and `prev` = `%8`, and 2 awaits are dropped.
- `deliver.py` returns rc=1 with `ORDER epoch 1 tile (1, 2)` and `(1, 3)` in both `ctrl_pkt_overlay` and `config_1_config`.
- The comment-line control returns rc=0 PASS.

### I3. Span arms without a cross-column prefix in some entries will merge. The plan predicts "same" for all span, and schedules no device run for llama span.

Evidence (c0 epochs via `g1_epochs.py`):
- **llama `ctrlpkt_parallel_span`:** 97 of 322 entries have 3 epochs (no prefix phase): op0_RMSNorm 33, op10_Transpose 16, op3_RoPE 16, op4_RoPE 16, op9_Softmax 16. The other 193 have 4 epochs and 32 have 2. These are single-column ops, where the span group's source column is the representative's own column. So no BD carries `ctrl_pkt_xcol_prefix`, and every BD has `srcCol == col`: the merge conditions (2) and (3) hold. Excluding Softmax (unprovable), **about 81 entries per decode will lose their enable epoch**.
- **rung 20 `r20_span_ps1`:** `rmsnorm` and `transpose` have 3 epochs (config chains on every column's own alloc, then awaits, then enable, then teardown). The other 9 have 4 and `repeat` has 2. `g1_r20_span_ps1` will be `got=changed` against `pred=same`.
- Rung 18 span and rung 19 span22/41/51/src1 are 4 epochs in every entry, so those stay same.

What breaks:
- Task 6 Step 3's predictor and census ("span arms: a cross-column multicast prefix (span)").
- Task 7 Step 3's Expected for span (`differing_bins=0`, `one_fewer=0`, "No device run").
- Task 10 Step 3 ("`ctrlpkt_parallel_span` is byte-identical ... no device run").
- The Budget (2 llama correctness runs).
- The Architecture sentence "Span (a cross-column prefix) never does".
- The identity measurement would catch the change, but the plan has no step that then device-runs the span llama arm. That violates "Done means a device PASS on every changed arm".

This is a high-confidence prediction from the c0 schedules, not yet measured on a g1 build. The fix:
- Predict per entry: an entry merges iff it has no prefix phase. Its c0 epoch count is 3 and it has cores.
- Mark `r20_span_ps1` predicted-changed.
- In Task 7, expect span to change, on about 81 entries.
- Add `ctrlpkt_parallel_span` to Task 10 (a third bracketed correctness run) and to the Budget.
- Include it in Task 12 or state why not.
- Reword the Architecture line: "a configuration with a cross-column prefix never merges; a span configuration whose groups are all single-column has none and may".

### I4. The Softmax remark is the host-MMIO one, not the `set_lock` one.

Evidence:
- In the llama `input_with_addresses.mlir`, `@op9_Softmax`'s runtime sequence holds `aiex.npu.write32(...) {buffer = @__param_softmax_vector_size_0_2_0}`.
- That buffer is `aie.buffer(%tile_0_2)`, the core's own tile, followed by `aiex.set_lock(%lock_0_2, 1)`.
- `coreProved` tests `hostUnresolved || hostTiles.count(...)` before it walks to the lock. So the remark is `a host MMIO write to the core's tile (or one not resolved to a tile)`.

Task 7 Step 3 expects `released by a host set_lock (runtime parameter)`, as the only reason. Step 4 and the Task 13 README
text argue from the `set_lock` rule. Safety is unaffected, because both rules refuse the core, and the epoch count
(274) is unchanged.

Fix: expect the MMIO reason in Task 7 Step 3, or accept either reason, and state in the Softmax argument that both
rules refuse this core. If the `set_lock` reason should be the one on record, order the checks lock-first.

### I5. `merge_cross_sourced` cannot produce its expected remark from the named fixture.

Evidence:
- `ctrl_pkt_to_dma_span_src_col.mlir` is a span case. Its tiles carry `ctrl_pkt_mcast_src_col` and its packets `ctrl_pkt_xcol_prefix`, not `ctrl_pkt_src_col`.
- The merge's second loop tests `g.xcolPrefix` before `srcCol != col`. So the remark is `a cross-column multicast prefix (span)`, and `expected-remark {{is issued from column}}` fails under `--verify-diagnostics`.
- The only test with `ctrl_pkt_src_col` (`ctrl_pkt_to_dma_prefix_rest_xsrc.mlir`) also has a prefix.

Fix: build the case from `ctrl_pkt_to_dma_parallel_shims.mlir` case 1.
- Put `ctrl_pkt_src_col = 0` on `%tile_1_2`/`%tile_1_3` (an xroute shape, with no prefix).
- Give both enables the attribute.
- The expected remark is then `tile (1, 2) is issued from column 0`.

### I6. The expand lit guidance ("give the cores `elf_file` stubs") makes the pass fail.

Evidence (offline):
- With `elf_file = "/nonexistent/core_0_2.elf"` on the config device cores, `aie-opt --aie-expand-load-pdi="ctrl-pkt=true"` fails with `XAie_LoadElf failed with XAIE_INVALID_ELF ... error: Failed to generate`.
- Without `elf_file` (the `error_require_lowered_core.mlir` shape), `addAieElfs` skips the cores. They still get Core_Control enables:
  - `address = 2301952, data = array<i32: 1>` and `address = 3350528, data = array<i32: 1>`;
  - these come after the `data = 2` / `data = 0` reset pair at the same addresses.
- So the test works with no ELF at all.

Fix: drop the `elf_file` instruction. Two config device cores, `(0,2)` with `{ctrl_pkt_core_gated}` and `(0,3)`
without, each with an `aie.end` body, plus an empty `@ctrl_pkt_overlay` device, is enough.

### I7. The M0 drain is an upper bound on what G1 removes, not "exactly" it (Task 11 Step 3, Task 12 Step 1).

With per-column config time `Tc`, enable time `Te` and host round trip `RT`, the three quantities are:

| quantity | expression |
|---|---|
| W1 enable epoch | `max Te + RT` |
| WW enable epoch, 8 equal columns | about `(8/W)` columns per wave, each wave `Te + RT` |
| M0 per extra wave (W8 − W1)/7 | about `RT + Te` |
| G1 saving | `RT + max Tc + max Te − max(Tc + Te)` |

For G1 the before is `max Tc + RT + max Te + RT` and the after is `max(Tc + Te) + RT`. On rung 18's identical columns
the G1 saving is exactly `RT`. The Task 12 "model reading" (drains removed × M0 per-drain cost) therefore
over-predicts by about one column's enable-chain transfer time. The claim "That is exactly what G1 removes" is wrong
in the case the plan measures.

The measurement is reported, not gated, so this does not block. The record would mislead a reader.

Fix:
- Report the model reading as a range `[RT, RT + Te]`, with the `off` − `column` difference (4 vs 1 enable BDs per column) as the `Te` estimate the plan already proposes.
- Or subtract an estimated `Te` from the payload size.
- Drop "exactly".

---

## Minor

- **M1. Enable-waves probe: a latent divide by zero.**
  - With `clEnableWaves > 1` and an empty `enableGroups` (any control-packet entry with no core enable, for example rung 20 `repeat` or a `_cfg`/`_clr` entry), `cols` is empty and `std::min(W, 0)` = 0, so `divideCeil(0, 0)` runs.
  - M0 only probes rungs 17/18, where every entry has enables, so it does not fire in this plan.
  - Guard it with `!enableGroups.empty()`.
- **M2. `unproved_host_write32` uses a spelling this tree rejects.** `aiex.npu.write32 {address = ..., value = ...}` fails with `expected '('`. This tree's form is `aiex.npu.write32(%a, %v) {column = 0 : i32, row = 2 : i32} : i32, i32`, with `%a`/`%v` as `arith.constant ... : i32`; that form parses. The plan tells the implementer to copy the spelling from a test, but it could just give the right one.
- **M3. The llama remark census may come back empty.** Task 7 Step 3 greps remarks from `g1_llama_build_<m>.log`, which is iron's build log, and aiecc's stderr may not reach it. Only the rung census has a fallback. Read the llama census from `build_elf/<m>/fused_op_fused.mlir.d/input_with_addresses.mlir` (count `ctrl_pkt_core_gated` on `aie.core`), which `--dump-intermediates` already writes.
- **M4. Rung 17 has no A/A arm.** `d1_r17_c8_off_ps1` (Task 6, flags `COLS=8 CTRL_MCAST=off PARALLEL_SHIMS=1`) is flag-for-flag identical to `m0_r17_c8_off_w1`, because `PROBE_WAVES=1` adds no aiecc flag. Adding it costs 60 invocations and gives rung 17's slopes the same instrument check as rung 18's.
- **M5. Task 12 Step 2 picks the wrong class for `column`.** It uses `$X` for both modes, but Task 9 defined `$Y` as the column-mode class. Use `$Y` for `column`, or state that `$X` also lost its epoch on `g1_r20_column_ps1`.
- **M6. `m0_check.py` has no driver loop.** Task 8 Step 3 has no loop pairing each probe dir with its W1 dir and its W/K arguments. Give one, for example parsing `m0_arms.txt` and mapping `w2` → `(2,0)` and `k16` → `(1,16)`.
- **M7. Task 1 Step 3's expected message is not aie-opt's.** aie-opt prints `Unknown command line argument '--aie-ctrlpkt-core-start-check'`, not `unknown command line flag`. The Step also must not rebuild after Step 1: with the `.td` constructor and no definition, the build fails to link. Say so.
- **M8. The repeated-maskwrite CHECK lines need regexes.** In `dma_to_npu_ctrl_id_repeats.mlir`, each repetition creates fresh `arith.constant`s, so the three maskwrites differ in SSA names. Match them on the constants' values, or with `{{%.*}}` regexes, not as literally identical lines.

## Not a finding (checked)

- `Planted` copies only `KEEP` + `.ctrlpkt.bin`, and `deliver.py` needs `aie-opt` on PATH, which the Global "source env.sh" gives.
- `artifact_diff.py` compares only the ELF and `.bin` files. So the checker's attribute in the intermediate MLIR of `ps0` arms does not break the "same" predictions.
- Rung 20's `all` never rebuilds `build_single`, so the parallel builds do not race there.
- `build_elf_c0/` already exists and is writable (it holds `expand/`), so Task 7's `mkdir -p` and `mv` work.
- The Task 7 Step 2 stamp check reads `AIECC_EXTRA_FLAGS` from the environment, which is exported in the same shell.
- The self-check lit counts L0+3/+4/+6 and T0+2 are consistent with the files each task adds.
