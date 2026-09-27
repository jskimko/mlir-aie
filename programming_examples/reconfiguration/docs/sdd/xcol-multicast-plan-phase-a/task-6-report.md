# Task 6 report: per-group source shim (spec step 1)

Status: DONE
Commit: 887f7a9fa `reconfig: span source shim is a parameter; the prefix is issued, drained and serialized per source shim`
BASE: 9eb7dcb18

## Implementation

Steps 3-5 and 8 follow the brief's code, located by the quoted text:
- `AIEPasses.td`: added the `clSpanSrcCol` / `span-src-col` int option (default -1) after `clMulticast`.
- `AIEGenerateColumnControlOverlay.cpp`:
  - Added the `< -1` and "requires multicast=span" checks directly after the unknown-mode check.
  - `spanSrcCol` now takes the option value, falling back to the lowest core column, and is range-checked against
    `getTargetModel().columns()`.
  - The span comment now names the source column in place of "the lowest core column".
- aiecc:
  - `CommandLineOptions.h`: added `--ctrlpkt-span-src-col` (default -1).
  - `IRTransforms.h`: added the `ctrlpktSpanSrcCol` parameter, and the overlay pipeline string carries
    `span-src-col={2}`.
  - `aiecc.cpp`: added the lambda capture `spanSrc` and the "requires --ctrlpkt-multicast=span" check. It sits next to
    the multicast/method check and returns 1, which matches the surrounding convention.
- `AIECtrlPacketDedupMulticast.cpp`: a tile with `ctrl_pkt_mcast_src_col` adds `src` to its group's `issueCols`.
- `AIECtrlPacketToDma.cpp`:
  - Added `mcastSrcColOf` and `issueCol(col,row,mcastId)`.
  - The serial batch alloc and the sync column use `issueCol`.
  - `buildGroups` reads `mcastId` before computing `src = issueCol(...)`.
  - The merge key now includes `cur.back().srcCol == src`.
  - `emitPhase` emits prefixes grouped per source column (`std::map`, ascending), each group pushed and awaited in
    turn, then the rest.
  - The two comments that described the old behaviour (the emitPhase preamble and the `srcCol` field note) now
    describe the new one.
- Rung 19 `Makefile`: the `SPAN_SRC_COL ?= -1` knob sits directly after `overlay_sel :=`, which comes after the
  include.

## Deviations (with reasons)

1. **Diagnostic cast: `<< (int)clSpanSrcCol`.** The brief has `<< clSpanSrcCol`. Streaming the pass `Option<int>` into
   the diagnostic printed a garbage byte (`span-src-col \xNN is not a column`) for `span-src-col=-3`, so the value
   is cast.
2. **Added a 4th RUN (`NEG`, `span-src-col=-3`)** to `column_control_overlay_span_src_col.mlir`. It covers the `< -1`
   branch and the cast from deviation 1. It was added after the step-2 red run, so it has no red-before record. It is
   red on the base binary ("no such option").
3. **Formatter changes (clang-format, folded in).**
   - `IRTransforms.h`: the pipeline string literal is split across two lines.
   - `AIECtrlPacketToDma.cpp`: one comment line re-wrapped.
   - After the format I rebuilt and re-ran every check (lit, all 21 arms, step 8). The final run happened after
     deviation 1 as well.
4. **Header lines** are padded to 80 columns in the LLVM style. The brief names only the header of a source test.
5. **Overlay test device.** No existing test uses `multicast=span`, so, per the ruling, the test uses the fallback
   device: npu2, with `aie.core` on (0,2) and (1,2). The RUN pipeline comes from `column_control_overlay_whole_array.mlir`
   (`route-shim-to-tile-ctrl=true`).

## TDD evidence

**Step 2 RED** (`$TMPDIR/t6_red.log`, current binary): `grep -cE "^FAIL"` = **4**.
- `column_control_overlay_span_src_col`: `error: <Pass-Options-Parser>: no such option span-src-col`. Run separately
  on the old binary, RANGE and MODE also fail: FileCheck rc 1 on "no such option", so they are not vacuous.
- `ctrl_pkt_to_dma_span_src_col` fails at line 18:12 (SERIAL, first memcpy):
  `SERIAL: expected string not found in input`.
- `ctrl_pkt_to_dma_prefix_per_source` fails at line 17:19: `PARALLEL-NEXT: is not on the line after the previous match`.
- `ctrlpkt_dedup_multicast_foreign_src` fails at line 16:11: `CHECK: expected string not found`, because no
  `ctrl_pkt_xcol_prefix` tag is added.

**The PARALLEL RUN of `ctrl_pkt_to_dma_span_src_col`, run alone on the old binary** (`$TMPDIR/t6_red_par.log`), fails on
the chain-name line:
```
ctrl_pkt_to_dma_span_src_col.mlir:24:14: error: PARALLEL: expected string not found in input
// PARALLEL: dma_start_bd_chain_for @[[P]](%arg0) : (memref<?xi32>) for @ctrlpkt_col1_mm2s_chan0
<stdin>:8:53: note: with "P" equal to "ctrlpkt_bd_chain_0"
<stdin>:23:25: note: possible intended match here
 %2 = aiex.dma_start_bd_chain_for @ctrlpkt_bd_chain_2(%arg0) ... for @ctrlpkt_col1_mm2s_chan0
```
The old output pushes `@ctrlpkt_bd_chain_0 ... for  @ctrlpkt_col0_mm2s_chan0`. The spellings in the PARALLEL CHECK
lines were copied from that run:
- `aie.bd_chain @ctrlpkt_bd_chain_0(`
- `aie.dma_bd(%arg0 : memref<?xi32> offset = 0 len = 6)`
- `for  @` (two spaces)

**Step 6 GREEN** (`$TMPDIR/t6.log`, final install): `grep -cE "^PASS"` = **4**.

## Clean-error evidence

Pass level: each case exits with rc 1 and a single error line.
- `span-src-col=9`: `error: aie-generate-column-control-overlay: span-src-col 9 is not a column of the device`
- `multicast=column span-src-col=1`: `error: aie-generate-column-control-overlay: span-src-col requires multicast=span`
- `span-src-col=-3`: `error: ... span-src-col -3 is not a column of the device`

aiecc level (in `$TMPDIR/t6w/aiecc`, rung 19's `design_c{1,2}.mlir`):
- `--ctrlpkt-multicast=column --ctrlpkt-span-src-col=1`: rc 1, output only
  `aiecc: --ctrlpkt-span-src-col requires --ctrlpkt-multicast=span`
- `--ctrlpkt-multicast=span --ctrlpkt-span-src-col=9`: rc 1, output
  `config_union.mlir:1:1: error: aie-generate-column-control-overlay: span-src-col 9 is not a column of the device`
  and then `aiecc: edge 'input_with_addresses.mlir' ... failed` / `aiecc: pipeline failed`. aiecc also dumps the
  module, as it does for any pass failure. There is no crash.

## Byte-identity table (`$TMPDIR/t6_ident.log`, final install)

Procedure:
1. `rm -rf <dir>` (the `.base` dir is kept).
2. Rebuild from scratch with the same knobs (`$TMPDIR/t6_arms.sh`, a wrapper around `t4_arms.sh`; logs in
   `$TMPDIR/t4_arms/<name>.t6.log`).
3. Run `t4_mask.py <dir>`. It masks only the PDI header bytes 152-155/204-207 and the ELF `.note.xrt.UID`.
4. Run `t6_only.sh <dir>`, which compares the `find -type f` lists on both sides.

The final run was after the formatter fold and after deviation 1. An earlier run, after the first build, gave the
same result.

| arm | result |
|---|---|
| r19 build_t0d_span (span, PS=1) | OK, lists equal |
| r19 build_t0d_span_ser (span, PS=0) | OK, lists equal |
| r19 build_t0d_col4 | OK, lists equal |
| r19 build_t0d_off4 | OK, lists equal |
| r19 build_t4_array (Review Focus) | OK, lists equal |
| r19 build_t4_xroute (Review Focus) | OK, lists equal |
| r17 build_t0d_r17span / build_t0d_r17column | OK, lists equal |
| r17 build_c2_off / c2_column / c2_span | OK, lists equal |
| r17 build_c4_off / c4_column | OK, lists equal |
| r17 build_c4_span (fails by design, rc 2) | OK, lists equal; error line identical to base: `config_union.mlir:9:3: error: 'aie.packet_rules' op slave port packet rules exceed the 4-slot limit (4 + 1).` |
| r17 build_c8_off / c8_column / c8_span | OK, lists equal |
| r17 build_c4_spanblind | OK, lists equal |
| r15 build | OK, lists equal |
| r16 build | OK, lists equal |
| r18 build_t4 | OK, lists equal |

All 21 arms pass `t4_mask` with OK, and no file exists on only one side. For scale, the raw (unmasked) differing
files are PDI/ELF noise only:
- r19 t0d_span: 2 of 161 files
- r17 c8_span: 2 of 404
- r15: 7 of 2990

The default source is the lowest core column, and the other modes never stamp `ctrl_pkt_mcast_src_col`, so no output
changes. The Makefile knob adds nothing at -1. The new pipeline-string token `span-src-col=-1` leaves no trace in any
artifact.

## Lit before/after

- Task 4 set (`create-packet-flows create-flows dialect/AIE dialect/AIEX`, `$TMPDIR/lit_t6.log`): 285 tests, 284
  passed, 1 expectedly failed. `diff lit_base.fail -` is empty. The count is 281 plus the 4 new tests.
- `build/test/aiecc` (`$TMPDIR/lit_t6_aiecc.log`): 88 tests, 78 passed, 10 unsupported, 0 failed. There is no
  baseline for this dir, but nothing fails.

## Step 8 (offline, no device commands)

Command: `NUM=2 COLS=2 FANOUT=2 CTRL_MCAST=span SPAN_SRC_COL=1`.

| arm | build rc | flag count (`ctrlpkt-span-src-col=1` in V=1 log) | deliver | wormhole |
|---|---|---|---|---|
| build_t6_src1_ps1 | 0 | 1 | rc 0, PASS (0 problems) | rc 0, SAFE (0 findings) |
| build_t6_src1_ps0 (serial) | 0 | 1 | rc 0, PASS (0 problems) | rc 0, SAFE (0 findings) |

In the ps1 build, every member tile carries `ctrl_pkt_mcast_src_col = 1`; the default build `build_t0d_span` carries 0.
The config_1 prefix chain is `@ctrlpkt_bd_chain_0 ... for  @ctrlpkt_col1_mm2s_chan0`, pushed and awaited before the
residual chains.

**Positive control:** HEAD `AIECtrlPacketToDma.cpp` and `AIECtrlPacketDedupMulticast.cpp` with steps 3-4 kept. I
rebuilt and then rebuilt `build_t6_src1_ps1` from scratch. The result is **RED**: deliver rc 1, `FAIL (12 problems)`
(`$TMPDIR/t6_pc_d1.log`):
```
config_1 [ctrl_pkt_overlay]: UNMATCHED id 28 at (0,1) South:2      (x2)
config_1: tile (0, 2) receives 32 writes, reference 101; sequences differ
config_1: tile (0, 3) receives 8 writes, reference 77; sequences differ
config_1: tile (1, 2) receives 16 writes, reference 85; sequences differ
config_1: tile (1, 3) receives 8 writes, reference 77; sequences differ
(config_2: the same 6 lines)
```
The prefix left from the column-0 shim, where id 28 has no route: the source leg is column 1's. wormhole was also rc
1, `UNSAFE (8 findings)`, all `UNMATCHED id 28 at (0,1) South:2`. I then restored step 5, rebuilt, and rebuilt both
arms; the table above is from that final state.

## Files changed

- M `include/aie/Dialect/AIE/Transforms/AIEPasses.td`
- M `lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp`
- M `lib/Dialect/AIEX/Transforms/AIECtrlPacketDedupMulticast.cpp`
- M `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp`
- M `tools/aiecc/CommandLineOptions.h`, `tools/aiecc/IRTransforms.h`, `tools/aiecc/aiecc.cpp`
- M `programming_examples/reconfiguration/19-ctrl-multicast-bench/Makefile`
- A `test/dialect/AIE/column_control_overlay_span_src_col.mlir`
- A `test/dialect/AIEX/ctrl_pkt_to_dma_span_src_col.mlir`
- A `test/dialect/AIEX/ctrl_pkt_to_dma_prefix_per_source.mlir`
- A `test/dialect/AIEX/ctrlpkt_dedup_multicast_foreign_src.mlir`

`pre-commit run --hook-stage pre-push --files <all 12>`: the first run reformatted with clang-format (folded in). The
final run was clean (rc 0).

## Self-review

- `issueCol` diverts only packets that carry `mcast_pkt_id` on tiles stamped `ctrl_pkt_mcast_src_col`, which happens
  only under span. Residuals, and every other mode, still go through `srcCol` (the xroute/array `ctrl_pkt_src_col`
  path is unchanged). This is confirmed by the byte-identical xroute and array arms.
- The `srcCol == src` merge key can split a BD only where the issuing shim differs. Before this change that happened
  only when `mcastId` differed as well, so the existing merges are unchanged.
- Prefix serialization is keyed per source column. With one source, `prefixBySrc` has one entry, so the emission is
  identical to the old `emitOne(prefix)`. The t0d_span arms confirm this.
- The dedup: when src equals the residual shim (column mode has no mcast src stamp; span's source column is itself
  among the issuers), inserting `src` adds nothing new. So a tag appears only when a new issuer shows up, as in the
  foreign-src case.
- The serial path's sync column now follows `issueCol`, which matches its alloc.

## Concerns

1. **Range check needs a core.** The overlay's upper-bound check runs only when `multicast=span` and the module has at
   least one core (it sits inside `if (clMulticast == "span" && !moduleCoreTiles.empty())`). With no cores,
   `span-src-col=99` is accepted silently, and the option then has no effect. This is the brief's placement; it is
   harmless but inconsistent.
2. **A source column with no core of its own is untested.** Nothing tests a `span-src-col` column that holds no core,
   for example `span-src-col=5` on a 2-column design. `groupControlTiles` folds the span group in the leg whose head
   is in `spanSrcCol`. With whole-array coverage, that column's leg exists and should fold the members, but no lit or
   end-to-end check covers it. Only in-span source columns were exercised (rung 19 `SPAN_SRC_COL=1`).
3. Two brief deviations, both small: the `(int)` cast in the diagnostic and the extra NEG RUN line.
