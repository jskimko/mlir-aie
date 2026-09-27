# Review: ctrl-delivery-plan-1a.md (fc621fe62) against ctrl-delivery-cleanup-spec.md (e8e0fe47a)

Reviewer: independent, read-only (no builds, no device runs, no edits besides this file). Date 2026-09-25.

**Verdict: needs revision.** There are 2 Critical and 8 Important findings. The spec coverage is complete and nothing
out of scope is included. The task order is sound: the checkpoint comes before any G3 change, and the toolchain is
rebuilt before every artifact comparison. Most falsifiers go red for the right reason. The Critical findings are:

- a host bug that would crash the first three-entry device run;
- a register-map hole that silently removes the shim-row stream switch from the register layer.

The shim-row hole also undercuts the plan's compensation for its main spec deviation.

## Critical

**C1. `run_entries` indexes its list 1-based as if it were 0-based: the three-entry device run hits undefined
behaviour (plan 2322-2323, 2352-2353).**
- `step_pass` calls `step(b, i)` for `i = 1..steps` (`common/harness.h:873-879`). The plan's step does
  `ClassRun &c = classes[slot[s]]`.
- For `--entries A,B,A` it therefore dispatches B, then A, then reads `slot[3]` past the end of the vector. That is
  undefined behaviour while a hardware context is open.
- The first real use is Task 9 Step 6, on device. The G3 three-entry case (Task 16 Step 3) never dispatches A first,
  so it does not test (1) sets / (2) untouched / (3) reused.
- The error message also prints the wrong list position.

**Fix:**
- Use `classes[slot[s - 1]]` and report position `s`.
- Add a pre-device self-check that prints the dispatch order, e.g. `--dry-order` printing `main:A main:B main:A`
  and exiting before `device.emplace`. Pin it in Task 9 Step 4.

**C2. `regmap` never sees the shim tile's stream switch, so the register layer and `OVERLAY-ROUTE` skip the shim row
(plan 635, 704-707, 1481-1483, 1502-1506).**
- `PREFIX["shim"] = "XAIE2PGBL_NOC_MODULE_"`. The shim stream-switch registers, however, are
  `XAIE2PGBL_PL_MODULE_STREAM_SWITCH_*` (verified: 418 `PL_MODULE` master-config macros, e.g.
  `PL_MODULE_STREAM_SWITCH_MASTER_CONFIG_TILE_CTRL 0x3F000` and `..._SLAVE_SOUTH_3_SLOT0 0x3F250`).
- So `is_switch_reg("shim", off)` is always False. `_in_domain` drops every row-0 switch register, and
  `overlay_invariants` skips the overlay CDO's shim-switch records.
- The spec's register layer requires "the overlay's switch master/slot/rule registers on control routes". The shim
  switchbox is the first hop of every control route, and it is where G3's shared South:3 (data + overlay rules)
  lives.
- No test can notice: `test_shim_registers` only asserts `is_switch_reg("shim", MUX)` is False.
- Likewise `PREFIX["core"]` omits `XAIE2PGBL_MEMORY_MODULE_`, where a core tile's locks and DMA live. That affects
  names and DEFVALs, not the domain.

**Fix:**
- Make `PREFIX` a tuple per tile type: shim → (`NOC_MODULE_`, `PL_MODULE_`), core → (`CORE_MODULE_`,
  `MEMORY_MODULE_`), mem → (`MEM_TILE_MODULE_`). Fail loudly if two macros of one tile type share an offset.
- Add assertions:
  - `is_switch_reg("shim", 0x3F250)`;
  - `registers("shim")[0x3F000] == "STREAM_SWITCH_MASTER_CONFIG_TILE_CTRL"`;
  - on the r17 fixture, `overlay_invariants(m)` holds row-0 `OVERLAY-ROUTE` keys.
- Re-state Task 6 Step 4 so this lands before the fixture green assertion.

## Important

**I1. FT4a goes red for the wrong reason, and FT4b-x's `stream` assertion fails as written (1424-1435).**
- The planted control push is on column 1 (`push(1, 0, control=True, ...)`), but only column 0 gets `repair()`.
- `Controller_ID`'s DEFVAL is 0 (`xaie2pgbl_params.h:18758`), so `ctrl_id` reports `CTRL-ID` on column 1's own
  token push whether or not the payload write is planted.
- FT4a is therefore red with or without its plant: it is vacuous.
- `test_ft4b_x`'s `regs(e, "stream") == []` returns `["CTRL-ID"]`, so Task 6 Step 4 cannot reach "T0 + 27, OK".

**Fix:**
- Insert `SM.HostWrite(1, 0, 0x1D210, 0xF00, 0x1F00, "MW")` before each `push(1, ...)`.
- Add the control that makes FT4a meaningful: the same entry without `zero_ctrl` is `[]`.
- Assert that the finding names shim 0 (`"shim 0" in detail`).

**I2. Ruling (a): the compensation does not cover what the deviation gives up (826-831, 3687-3690).**
- `OVERLAY-ROUTE` does compare two different artifacts, the overlay CDO bytes and the payload bytes. It proves the
  resident overlay's switch registers are not clobbered at each packet. It does **not** prove that the walk's trails
  (from the design device in `input_physical.mlir`, named via `npu_materialized.mlir`) are the routes the registers
  implement.
- Packet destinations, and so which tile's register every payload write hits, are the compiler's own claim checked
  against itself. Pathfinder→AIERT switch-emission errors and replay mismatches are invisible.
- With C2, the shim row is not even checked for intactness.
- This matters more for the later items the tool gates: S1-S4 change routes.
- The spec is binding ("Intermediate MLIR is not an input"). A recorded deviation is not an approved one.

**Fix:**
- Either get the user's ruling on the deviation before Task 4, and narrow the claim to "destinations are trusted
  from MLIR; `OVERLAY-ROUTE` proves intactness only" in Tasks 10 and 19;
- or add a hop-vs-image check (about 60 lines on top of regmap after C2): at each control packet, for every hop
  `(c, r, slave b:ch, amsel)` of the walked trail,
  - the current image holds an enabled slot on that slave port whose (id, mask) matches the packet id and whose msel
    and arbiter are the hop's;
  - the exit master port's config enables that msel.

  Port → register names come from aie-rt (`STREAM_SWITCH_SLAVE_<B>_<n>_SLOT<k>`). This makes the destinations
  follow from CDO + TXN + payload bytes. Plant a red: drop one slot write from a fixture overlay CDO record list.

**I3. Some runlists run on device without the offline check that must precede them.**
- Task 9 Step 6 (2522-2528) runs `ENTRIES=$A,$B,$A` on `c0_r20_{column,span}_ps{0,1}`, but Step 5 (2517) runs
  sync_sat on `c0_r20_off_ps1` only.
- Task 17 Step 1 (3466-3467) runs rung 20 as one 12-class list per process. Tasks 10 and 15 check only per-class
  lists and ABA (2591-2592, 3316).

**Fix:**
- In Task 9 Step 5, run `sync_sat.py --entries $A,$B,$A` on all six `c0_r20_*` arms.
- In Tasks 10 and 15, add the exact 12-class JSON-order list per rung 20 arm.
- Or run rung 20 per class in Task 17, as the README campaign did.

**I4. `run_entries` keeps dispatching after a timeout (2339-2359).**
- `b.measure` returns `completed` and the step ignores it. After a hung `npu.sync`, the process queues B and the
  second A (and further passes) behind it, which enlarges the blast radius the first run is meant to limit.

**Fix:**
- In the step and the init measure, if `!completed`, throw `std::runtime_error("dispatch timed out; stopping")`.
  `run_engine` catches it and reports `errored`, and no further dispatch is issued.
- Consider the same guard in the shared harness in a separate change.

**I5. The re-run rule contradicts itself for hangs (86-88 vs 3430-3431, 3468, 3525, 3563-3583).**
- The global rule gives any failed arm one re-run.
- Task 16 correctly forbids re-running a timeout.
- Task 17 Step 1, Task 18 Step 2 and `g3_llama_ab.py` (`for t in (1, 2)`) re-run any failure, timeouts included.

**Fix:**
- State once, in Global Constraints, that the following stop the batch with no re-run: a timeout, a nonzero
  `rc` with no completed mismatch, any new amdxdna/TDR kernel line, or validate below 3 (79 says validate must give
  3 but not that anything less stops).
- Only a completed output mismatch gets one re-run.
- Apply this in `c_run1.sh`'s callers and in `g3_llama_ab.py`.

**I6. The lit gate misses the suites the G3 changes touch (66-71, 3042-3045, 3151, 3275).**
- The suite omits `build/test/Passes` (9 expand-load-pdi and fold tests, including `switchbox_config*.mlir`,
  `self_clear_full_protocol.mlir` and `write32-*`) and `build/test/Targets`.
- Tasks 12-14 change the expand-load-pdi fold and AIERT, yet only `convert_maskwrite_rmw.mlir` is run, by hand.

**Fix:**
- Add `build/test/Passes build/test/Targets build/test/Conversion` to the suite command, and measure L0 with them
  in Task 0.
- Ruling (d) is otherwise acceptable: `test/dialect/AIE` already holds pass tests such as
  `pinned_control_overlay_two_configs.mlir`. Once Passes is in the suite, the three expand-load-pdi tests are better
  placed beside `convert_maskwrite_rmw.mlir` in `test/Passes/expand-load-pdi`.

**I7. The three-entry pair can be vacuous (2484-2490, 2504, 2520).**
- `idle(s, x)` accepts a class B whose config has no `shim_mux_X_0` at all. Such a B writes nothing to X's
  Mux_Config before G3 either, so the case cannot show G3's state change ("0x400 after B" pre-G3).
- The plan takes `head -n 1` and gives no instruction if Step 5's trace disagrees.

**Fix:**
- Require `"aie.connect<DMA : 0, North : 3>" in block(s, f"shim_mux_{x}_0")` for B, so B writes the overlay-only
  0x400 before G3.
- Iterate the candidates until the pre-G3 trace is `{0x4400}`, `{0x400}`, `{0x4400}`. Stop and report if none is.

**I8. The llama A/B can overwrite its own baseline (3549-3553, 3565-3577).**
- If `llama_npu.py` decides to rebuild while `build_elf/<m>` points at `build_elf_c0/<m>`, it compiles with the G3
  toolchain into the c0 directory before the log grep notices. The before/after comparison is then lost, and the
  "c0" arm silently becomes a G3 build.

**Fix:**
- Before the campaign, `chmod -R a-w build_elf_c0/<m>` and record `sha256sum` of each `fused_op.elf`, so a rebuild
  fails instead of overwriting.
- Check the hash before and after every invocation, and stop on a change. Restore permissions in `finally`.
- Related: rung 20 build dirs depend on `$(AIECC_BIN)` (`20-decode-union/Makefile:94`). Every `c0_r20_*` is stale
  after Task 11's install, and a plain `make all` there would silently rebuild it with the new toolchain.
  `c_run1.sh` refuses such a rebuild (good), but say so and never run `make all` in a `c0_r20_*` dir after Task 11.

## Minor

- **M1 (178).** Each llama arm is 42 GB (measured), not about 32. Six old + six new + the expand copy is about
  550 GB; 1.4 TB is free, so it is fine. Correct the number and the threshold.
- **M2.** Give the build-hours and device-hours up front.
  - Builds: 76 arms three times (c0, t13, g3), plus 3 × 4 sample arms and 7 llama builds at about 20 min, two at a
    time.
  - Device: Task 9 about 6 runs, Task 16 6 runs, Task 17 about 76 arms plus a 60-invocation rung 18 campaign,
    Task 18 6 correctness runs plus 60 llama invocations.
  - A reboot-acceptable window has to cover Tasks 16 onward.
- **M3 (2551-2556), ruling (c).** Accepted: verified that `dmesg` exits 1 for this user and that
  `journalctl -k -b --no-pager` returns kernel lines (4619 lines, 2320 amdxdna; the user is in `adm`). The line-count
  diff is fragile under journal rotation. Use `journalctl -k -b --show-cursor` before and `--after-cursor=<c>` after.
  Also bracket Task 17 Step 2 and Task 18 Step 3 with the kernel log, not only validate.
- **M4 (1334-1343).** `sbx_model.schedule(ordered=)` is added but no caller passes `sync_sat.ordered_tokenless`, so
  the spec's "NO-TOKEN is taught" is half-wired. Wire it in `gate.py`, or state who passes it.
- **M5 (1963-1965).** `align` treats every pid-15 Mux_Config packet as removable. Restrict removal to base packets
  with no bit outside the seed (overlay-only), so a dropped data write cannot be absorbed. Today this relies on the
  counts plus `overlay_only`.
- **M6 (2131-2134).** `g3_diffs_ok` accepts any non-trunk Mux_Config diff. Also require the stale direction: new
  data-field bits ⊇ base bits at the same point.
- **M7 (2082-2089).** The image diff snapshots at control packets and entry ends. The spec says "at every push and
  packet". Add host-push snap points.
- **M8 (948-955).** `packet_list` treats every control packet as a write. Assert that the control header's
  operation field (bits 23:22) is a write, and fail loudly otherwise.
- **M9 (1621, 1666).** `rows=6` is hard-coded. Take it from the TXN header (word 0 bits 31:24 = numRows), since the
  spec says "the device's row count".
- **M10 (163-171).** Task 0 does not show that `install/` reflects HEAD. Run `ninja -C build install` and require a
  no-op before snapshotting.
- **M11.** After each toolchain change, spot-check `find <builddir> -newer install/bin/aiecc` on one artifact of each
  rebuilt arm.
- **M12 (1191).** The planted `t.replace(line, ..., 1)` in `test_sbx_no_token_accepts_ordered` edits the first
  occurrence in the whole file, which may belong to another entry. Edit within `seq_text`'s span.
- **M13 (1059).** `dev.walk_all` runs once per packet with no memo. Cache by `(device, col, chan, pid)`: llama is
  about 1.6M payload words.
- **M14 (2843-2846, 3055-3056).** The seed domain is "registers the overlay maskwrites". The spec says the registers
  the three conversions can maskwrite, intersected with the overlay image. The two are equivalent today; record the
  wording.
- **M15 (3055-3056).** Step 4 calls a Demux seed entry "a finding", although the spec allows Demux. Say "a finding
  if outside Mux/Demux; a Demux entry is recorded and FT5-checked".
- **M16 (1011).** `PREEMPT` has no modelled effect. State this in `sync_sat`'s docstring as an assumption, since
  G2/V6 treat it as a state boundary.
- **M17.** Rung 16 (`16-shared-shim-channel`, already a test fixture via `r16()`) is a small shared-channel design.
  It is worth listing as an optional offline and device arm beside rung 20's GEMV class, before llama op1.

## The writer's open rulings

- **(a) Packet destinations from `input_physical.mlir`.** The compensation is not sufficient. It checks intactness,
  not correspondence, so destinations are the compiler checked against itself, and with C2 even intactness skips the
  shim row. Fix per I2, or get an explicit user ruling.
- **(b) The 76-arm list.**
  - It is right-sized against the spec's scope ("rungs 17, 18, 19, 20 and the llama arms"): 54 B1 multicast arms,
    6 rung 17 `off`, 4 rung 19 `off`, 6 rung 18 8x4 and 6 rung 20 union arms (b1_regress.txt: 18 rung 17 + 36
    rung 19 lines, verified).
  - The rung 19 `off` coverage is thin (2 of the 12+ classes) but defensible.
  - Build cost is 3 × 76 builds. Consider keeping t13 at 76 (the identity is the point) but fixing the device list to
    exactly the changed arms, as Task 15 Step 5 already does.
- **(c) `journalctl -k -b` instead of dmesg.** Accepted (verified). Use a cursor (M3).
- **(d) Lit tests in `test/dialect/AIE(X)`.** Acceptable. The real gap is the suite scope (I6).

## Per-task checks

| task | interfaces and commands (verified) | falsifier / red | issues |
|---|---|---|---|
| 0 | `b1_regress.txt` 54 arms; Makefile vars (`BUILDDIR`, `COLS`, `CTRL_MCAST`, `PARALLEL_SHIMS`, `PARALLEL`, `METHOD`, `PAD`, `MODE`) exist; 6 llama arms newer than `install/bin/aiecc`; `llama_logits_expand.npy`, `env.sh` and `llama_env.sh` exist | n/a | M1, M10, I6 (L0 scope) |
| 1 | opcodes and sizes match `TxnEncoding.h` and the audit `txn.py`; r17 TXN ops ⊆ {W, BW, MW, SYNC, PATCH}; round-trip holds | 0x84 raises | ok |
| 2 | CDO format verified on the r17 overlay (316 × 0x108, 8 × 0x107 (0xC00, 0x400) per column, 0x111 NOPs); PDI id 3 | FT6 plant flips `mux_ok` | ok |
| 3 | `controller_id` rule matches `AIETargetModel.cpp:100-148`; offsets 0x1D210/0x1D214/0x1D20C correct | n/a | **C2** |
| 4 | `sbx_model.design_device`, `Device.walk_all` and `seq_text` exist; BD word 0/7 fields match `:16307-16429` | runtime-BD and missing-BD refusals are meaningful | M8, M13, I2 |
| 5 | star import is safe (no class or helper collides with `test_tools`); `fixture`, `Planted` and `r17` exist | FT1, FT1b, FT1c, FT2, FT8 and `ncol` all red for the right reason (traced) | M4, M12 |
| 6 | domain and value-set logic traced | FT3 (synthetic and fixture) and FT4b-s correct | **I1**, C2 |
| 7 | CLI and overlap report; llama `ctrlpkt_parallel` has the JSON, bif and cdo | FT7 with a host-write removal control, meaningful | ok |
| 8 | seed-check and classifier tests correct | FT5, FG3d | M5-M7 |
| 9 | `RungArgs`, `take_rung_args`, `read_manifest`, `write_inputs`, `read_into`, `reconf_bench` and `timed_dispatch` exist; the Makefile `--timeout` is kept; 12 classes, 12 refs | pre-device rc 2 checks correct | **C1**, I3, I4, I7 |
| 10 | commands correct; .prj globs resolve (one .prj per build dir) | the checkpoint stops on red | I3 |
| 11 | `:1318-1344` rewrite site, `kCtrlPktShimChanAttr` (AIEDialect.h:42, set at `AIEGenerateColumnControlOverlay.cpp:1178`), `runOnPacketFlow` returns `LogicalResult`; only AIERT reads connect tags | lit red today | ok |
| 12 | `parseTransactionBinary` (static, Size in bytes), `generateTransactions` signature, `clCtrlPkt`/`clResetFree`, `getExpandLoadPdiPipeline` and aiecc `:1415` verified; aie-rt channel enable is `XAie_MaskWrite32` | FG3c lit | M14, M15 |
| 13 | `:726` seed site, `finalizeRecordedTransaction :804` with callers `:866/:896/:928`; the overlay connect precedes the data connect in r17 `input_physical.mlir` | lit red today (16384) | I6 |
| 14 | `skipCtrlPktOverlay` is in scope in `configureSwitches` (`:769`, ShimMux loop at `:877`) | FG3 lit; naive-skip probe never on device | ok |
| 15 | `artifact_diff` exit code and "identical"; `llama_build_only.py` and `llama_gates.sh` exist | FG3, FG3b and FG3d live | I3 |
| 16 | `c_run1.sh` refuses rebuilds and never pipes a device command | step 2 staged, ps0 first | I5 |
| 17 | `campaign.py` args, sample naming, `lat_stats.paired` | reported, not gated | I5, M3 |
| 18 | `reconfig_correctness.py` choices include every arm; `LLAMA_DISPATCH_LOG` exists | llama last | **I8**, I5 |
| 19-20 | vault note path exists; subject-only commits; no landing | n/a | ok |

Order and interfaces are otherwise consistent: names, dataclass field order, CLI last lines and file formats
produced in each task match what later tasks consume.
