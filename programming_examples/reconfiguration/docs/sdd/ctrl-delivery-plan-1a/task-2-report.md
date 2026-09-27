# Task 2 report: the CDO decoder and PDI resolution (FT6)

## What was implemented

- Created `$T/cdo_decode.py` (rung 19 `tools/`): a CDO v2 decoder for the PDIs a TXN's LOADPDI ops load.
  - `Record = namedtuple("Record", "kind addr mask value")`, `kind` in `"W"` (full write, mask 0xFFFFFFFF) or
    `"MW"` (masked write).
  - `decode(b) -> list[Record]`: walks the CDO v2 word stream (5-word header: length 4, magic `CDO\0`, version
    0x200, record-word count, checksum), decodes record 0x108 (addr_hi, addr_lo, value) as `"W"` and 0x107
    (addr_hi, addr_lo, mask, value) as `"MW"`; a length-255 record header defers its length to the next word;
    0x111 (zero-length) is skipped; any other record id raises `ValueError` naming the id, never silently
    skipped (Hardware-safety gate: an unmodelled record must fail loudly, e.g. a DMA write 0x105).
  - `pdi_records(prj, pdi_id) -> list[Record]`: resolves `pdi_id` through
    `ctrl_pkt_overlay_config.json`'s `xrt-kernels[0].PDIs` list to a PDI file's basename, reads
    `bif_<name>.bif` for its CDO files in bif order, and decodes each from `cdo_<name>/<basename>` inside
    `prj` (files are resolved by basename since the JSON and `.bif` carry absolute paths from the original
    build dir). An unresolved `pdi_id` raises `SystemExit` naming the id and the PDIs list.
  - `overlay_mux(records) -> dict[col, (mask, value)]`: the masked records on shim (row 0) Mux_Config
    (offset 0x1F000), keyed by column via `txn_decode.tile_of`.
  - `mux_ok(records, cols) -> bool`: true iff every column in `cols` has `(0xC00, 0x400)` (FT6's check).
- Appended to `$T/test_sync_sat.py`: `import re`, `import cdo_decode`; helper `overlay_shim_cols(prj)`
  (the overlay device's shim tile columns from `input_physical.mlir`); class `Cdo` with
  `test_ft6_overlay_mux_records`, `test_cdo_unmodelled_record_fails`, `test_pdi_unresolved_id_fails` — verbatim
  from the brief, with review-round IDs stripped from the comments per the controller's comment rule.

## RED evidence

With `cdo_decode.py` moved aside, `test_tools` (which star-imports `test_sync_sat`) fails to import:

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools -v
...
ModuleNotFoundError: No module named 'cdo_decode'
FAILED (errors=1)
```

## GREEN evidence

```
$ cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 81 tests in 5.497s
OK
```

81 = T0 (75) + 6 (Task 1's 3 + Task 2's 3), matching the brief's expected count. The three new tests:

```
test_cdo_unmodelled_record_fails (test_sync_sat.Cdo.test_cdo_unmodelled_record_fails) ... ok
test_ft6_overlay_mux_records (test_sync_sat.Cdo.test_ft6_overlay_mux_records) ... ok
test_pdi_unresolved_id_fails (test_sync_sat.Cdo.test_pdi_unresolved_id_fails) ... ok
```

`test_ft6_overlay_mux_records` confirms FT6 directly: `mux_ok` is `True` over all 8 overlay shim columns of
rung 17's `column` fixture (PDI id 3, `build_t0d_r17column/overlay_1_ctrlpkt.prj`) before the plant, and
`False` after planting `value=0` on the middle column's Mux_Config record — i.e. the check does go red on a
real regression, not just pass unconditionally.

Manual inspection of the fixture (`build_t0d_r17column`, PDI id 3): 324 CDO records total (316 `"W"`, 8
`"MW"`), and `overlay_mux()` resolves exactly one Mux_Config record per shim column 0-7, every one
`(mask=0xC00, value=0x400)`. Spot-checked `pdi_records` also runs clean (no unmodelled-record error) on
rung 17's `span` fixture (332 records, same 8/8 Mux_Config match); `columnblind`/`spanblind` builds don't
have an `overlay_1_ctrlpkt.prj` at that path, so they weren't in scope for this check.

## Pre-commit

```
$ pre-commit run --hook-stage pre-push --files \
    programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/cdo_decode.py \
    programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py
```

First run: `black` reformatted both files (wrapped a long `raise ValueError` line in `cdo_decode.py`, and
wrapped the `overlay_shim_cols` file-read chain and the planted-record list comprehension and
`assertRaisesRegex` call in `test_sync_sat.py` to line length). Second run: all hooks Passed (REUSE
compliance, copyright header format, no merge/case conflicts, no large files, EOF/whitespace/line-ending
checks). Re-ran the full test suite after the reformat: still 81 tests, OK.

## Files changed

- New: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/cdo_decode.py`
- Modified: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py`

## Self-review

- Matched the brief's code and tests verbatim, except: stripped the "Review Focus 1" review-ID comment per
  the controller's comment rule (kept the rationale — "a DMA write (0x105) is not modelled"); let black
  reformat the two brief-verbatim long lines to satisfy the repo's formatting hook.
- Confirmed the fixture's overlay PDI id (3) directly against `ctrl_pkt_overlay_config.json`'s `PDIs` list
  before relying on it, per the brief's instruction.
- Confirmed `decode()`'s length-255 continuation-word path and the 0x111 skip are both exercised by the real
  fixture (162 `bin` records across `_elfs`/`_init`/`_enable`), not just by the synthetic unmodelled-record
  test.
- No concerns. The unmodelled-record and unresolved-PDI-id checks both fail loudly as required (`ValueError`
  naming the record id; `SystemExit` naming the PDI id and the list), never skip.

## Concerns

None.
