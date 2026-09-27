# Final fix wave report (relayed by the controller from the implementer's hand-back)

HEAD 988410537; commits a8e3b7c18 (tools, tests, M1 comment) and 988410537 (Makefiles, READMEs). git status clean.

1. deliver.py walks both devices (I1): by default each entry on ctrl_pkt_overlay and on the design device it loads; prints `<entry>: walked ctrl_pkt_overlay, <design>`. Walk problems, ORDER and the sequence comparison checked per device, tagged `<entry> [<device>]: ...`. MIXED-ID and schedule problems once per entry. `--device NAME` walks just that device. received() takes the epochs; MIXED-ID moved to mixed_ids().
2. npu.sync pairing (sbx_model.schedule): epochs() wraps schedule() and exits on schedule problems. A sync's column, row, direction, channel resolved from its SSA arith.constant operands (attribute form accepted). Only MM2S syncs (direction 1, row 0) count. A sync consumes the oldest token-issuing transfer on its (col, chan); queue holds control transfers on the payload argument plus data memcpys with issue_token = true, looked up via allocs(). A sync with no matching in-flight transfer is ignored. New problems: UNCLOSED, UNRESOLVED-SYNC, NO-ALLOC. Parallel path unchanged. Old epochs() and new schedule() identical with 0 problems on all 55 entries (rung 19 t0d/t4/t6, rung 17 c*/t0d, rung 16).
3. Config-device resolution (M2): sbx_model.design_device(prj, entry) = the single npu.load_pdi target in the entry's sequence in npu_materialized.mlir whose name does not start with ctrl_pkt_overlay; else exits naming candidates (AMBIGUOUS / NO design device). wormhole.py uses it, prints `<entry>: config device X`; --config-device overrides. deliver.py uses it. (ctrlpkt_to_dma.mlir sequences only load the overlay, hence npu_materialized.mlir.)
4. tools/reach.py <prj>: stdlib, sibling header; uses sbx_model.Device (gained tiles, rmux, flows, reach(src, pid)); checks every device incl. main; lists EXTRA / MISSING / UNMATCHED; rc 0 only if all match. Flow counts agree with the reviewer's fr_reach.py on every fixture.
5. Tests: 26 -> 35, final run 35 OK. Red run (final tests vs HEAD~ tools, $TMPDIR/fw/red_final.log): 9 failures, 1 error.
   (a) dropped walked control rule in rung 17 sequence_config only: old PASS (0 problems); new `sequence [sequence_config]: UNMATCHED ...`, overlay walk clean.
   (b) first serial npu.sync in span_ser moved channel 0 -> 1: old PASS; new `config_1: UNCLOSED control transfer @1168+12 on ctrlpkt_col0_mm2s_chan0` + `[ctrl_pkt_overlay]: ORDER`; wormhole also UNCLOSED. (The unclosed transfer is the last column-0 one: each later sync consumes the transfer before its own.)
   (c) reach.py green on span, span_ser, col4, off4, rung 17 span/column, rung 16; extra DMA master on (0,2) -> EXTRA [(0, 2, 'DMA', 1)]; dropped overlay id-28 rule and dropped sequence_config rule each -> MISSING + UNMATCHED.
   (d) rung 16 without flags: deliver walks ctrl_pkt_overlay, baseline_1 and passes; wormhole uses baseline_1, SAFE; old wormhole stops with `no device 'config_1_config'`. Planted second load_pdi -> AMBIGUOUS in both.
   Rung 16 fixture from XCOL_R16 or 16-shared-shim-channel next to XCOL_R17; missing fixture raises AssertionError. Existing dropped-syncs assertion updated to the new tag `config_1 [ctrl_pkt_overlay]: ORDER epoch 2 ...`, passes.
6. M1: "...is emitted as one push-all/await-all phase." ninja rc 0; router_diff t5fix1 vs install 70/0; rung 19 build_t0d_span_ser rebuilt fresh vs .base: t4_mask OK (162 files each).
7. PARALLEL_SHIMS knob (I2): rung 17 and 16 `PARALLEL_SHIMS ?= 1` (rung 19 pattern); 0 under ctrlpkt adds --ctrlpkt-parallel-shims=false; `_ser` tag on elf/prj names and run_args --tag. Rung 16 gained BUILDDIR ?= build, every hard-coded build/ -> $(BUILDDIR); grep leaves only prose lines. Byte identity (old Makefile build -> .base, new Makefile rebuild, t4_mask): OK for rung 17 build_c2_off, build_c2_column, build_c2_span and rung 16 build. make -n shows --ctrlpkt-parallel-shims=false only on the serial arm.

Offline gate:
| arm | syncs / chain pushes | deliver (overlay + design) | wormhole | reach |
|---|---|---|---|---|
| r17 build_ser_off | 77 / 0 | PASS | SAFE | PASS (170 flows) |
| r17 build_ser_column | 34 / 0 | PASS | SAFE | PASS (176 flows) |
| r17 build_ser_span | 32 / 0 | PASS | SAFE | PASS (173 flows) |
| r17 build_c2_off | 0 / 12 | PASS | SAFE | PASS (170 flows) |
| r17 build_c2_column | 0 / 12 | PASS | SAFE | PASS (176 flows) |
| r17 build_c2_span | 0 / 12 | PASS | SAFE | PASS (173 flows) |
| r16 build_ser | 20 / 0 | PASS | SAFE | PASS (169 flows) |
| r16 build | 0 / 10 | PASS | SAFE | PASS (169 flows) |
Serial arms: schedule gives exactly one transfer per epoch, 0 problems. Design devices walked: sequence_config (rung 17), baseline_1 (rung 16). Serial prjs 17-whole-array-matmul/build_ser_<mode>/overlay_1_ctrlpkt_ser.prj, 16-shared-shim-channel/build_ser/overlay_1_ctrlpkt_ser.prj; each test.exe built.
8. READMEs: rung 19 Phase A section (commit row, instrument updates, new plant rows, sync-blindness limit removed, "Serial arms of rungs 16 and 17: offline gate" subsection, serial_sync.py marked vacuous/superseded); rung 17 PARALLEL_SHIMS row + device note points at build_ser_* first; rung 16 Knobs table + device note `make BUILDDIR=build_ser PARALLEL_SHIMS=0 run` first.
9. pre-commit default and pre-push passed on every touched file; black reformatted three tool files before the first commit; suite rerun green.

Moved build dirs (under $TMPDIR/fw, nothing deleted): prev/r17/ (previous build_c2_{off,column,span} + .base; rung-dir .base now = fresh old-Makefile builds), prev/r16/ (previous build + build.base), r19_span_ser.base_prev.

Concerns (non-blocking): sync pairing assumes per-(col, MM2S chan) completion tokens return in issue order (FIFO); a sync spanning column_num > 1 is applied to each column in range. serial_sync.py still in tree, vacuous (documented). design_device excludes names starting with ctrl_pkt_overlay; rung 19 config_2 loads ctrl_pkt_overlay_copy (not in input_physical.mlir), so deliver walks only ctrl_pkt_overlay for it, as before. No device commands run.
