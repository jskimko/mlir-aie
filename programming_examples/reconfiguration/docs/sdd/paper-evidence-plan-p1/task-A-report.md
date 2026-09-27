# Task A report: `arm_counts.py` (T5) and `--resets` (T11)

Status: DONE. Commit `d978bc451` "reconfig: arm_counts -- per-entry counts of any built arm (T5) and its resets (T11)".

## Implementation

Files:
- Created `$T/arm_counts.py` verbatim from the brief's Step 3 code (docstring, `config_of`, `resolve`, `is_enable`,
  `txn_file`, `txn_counts`, `ctrl_counts`, `collect`, `total`, `summary`, `write_csv`, `main`).
- Modified `$T/test_tools.py`:
  - added `import arm_counts`, `import regmap`, `import sync_model` to the import block (alphabetical, kept
    `deliver`/`sbx_model`/`wormhole` in place).
  - added `built(name)` immediately after `r17c` (matches the brief's :83-91 anchor: found `r17c` ending at line 88
    in the pre-edit file).
  - added `class ArmCounts(unittest.TestCase)` immediately before `class NetStats`, verbatim from the brief's
    Step 1 code (9 test methods).
- Modified `$R/19-ctrl-multicast-bench/README.md`: appended the "Per-arm counts (`arm_counts.py`, paper T5 and T11)"
  section verbatim from the brief's Step 7 text, as the new last section.

`pre-commit run --hook-stage pre-push` (`black`) reformatted `arm_counts.py` and `test_tools.py` for line width only
(wrapped a few multi-line dict/tuple literals); no logic changed. Re-ran the full test suite after the reformat:
still 171/171 OK. Re-ran pre-commit: all hooks Passed.

## TDD red/green

- Step 2 (RED): `XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools.ArmCounts`
  before `arm_counts.py` existed &rarr; `ModuleNotFoundError: No module named 'arm_counts'` (exact brief expectation).
- Step 4 (GREEN): same command after writing `arm_counts.py` &rarr; `Ran 9 tests in 0.518s / OK`.
- Full suite: `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`
  &rarr; `Ran 171 tests in 7.973s / OK` (162 T0 + 9 new ArmCounts tests). Re-verified after black's reformat:
  `Ran 171 tests in 7.855s / OK`.

## Step 5: acceptance on the recorded cases (offline)

All 9 `arm_counts.py $R18/<d> --json ...` calls: `rc=0` for every dir (`grep -vc 'rc=0' ... ` = 0).

`config_1` table (every column reproduced exactly against the brief):

| arm | epochs | transfers | ctrl_awaits | crit | enable_awaits | enable_epochs | ctrl_bytes | busiest words | busiest_sum | max_lane |
|---|---|---|---|---|---|---|---|---|---|---|
| d1_r18_off_ps0 | 287 | 287 | 287 | 287 | 32 | 32 | 68384 | - | 17096 | 2137 |
| d1_r18_off_ps1 | 3 | 128 | 24 | 3 | 8 | 1 | 68384 | [1873, 12, 252] | 2137 | 2137 |
| d1_r18_column_ps0 | 112 | 112 | 112 | 112 | 8 | 8 | 39776 | - | 9944 | 1243 |
| d1_r18_column_ps1 | 3 | 112 | 24 | 3 | 8 | 1 | 39776 | [988, 3, 252] | 1243 | 1243 |
| d1_r18_span_ps0 | 98 | 98 | 98 | 98 | 1 | 1 | 31432 | - | 7858 | 1243 |
| d1_r18_span_ps1 | 4 | 98 | 18 | 4 | 1 | 1 | 31432 | [295, 693, 3, 252] | 1243 | 1243 |
| g1_r18_off_ps1 | 2 | 128 | 16 | 2 | 0 | 0 | 68384 | [1885, 252] | 2137 | 2137 |
| g1_r18_column_ps1 | 2 | 112 | 16 | 2 | 0 | 0 | 39776 | [991, 252] | 1243 | 1243 |
| g1_r18_span_ps1 | 4 | 98 | 18 | 4 | 1 | 1 | 31432 | [295, 693, 3, 252] | 1243 | 1243 |

`--vs` serial minus shim-parallel on `config_1` (`d1_r18_off_ps0 --vs d1_r18_off_ps1`, `config_1` row of the
emitted CSV): `bd_writes=159` (Δ+159, brief: 303−144), `pushes=263` (Δ+263, brief: 303−40), `ctrl_awaits=263`
(Δ+263, brief: 287−24), `crit_awaits=284` (Δ+284, brief: 287−3), `transfers=159` (Δ+159). All match the brief's
expected deltas exactly.

Llama `ctrlpkt_parallel` TOTAL per token (`build_elf_c0/ctrlpkt_parallel`, run took ~65 s):
- ctrl_awaits 4668, crit_awaits 934, enable_awaits 483, epochs 934, transfers 16881;
- ctrl_bytes 6659820, cp_write_bytes 865904;
- `SUMMARY elfs=1 entries=322 ctrl_entries=322 enable_entries=290`;
- The 32 entries without an enable epoch: `Counter({'StridedCopy': 16, 'Repeat': 16})`.
- All values match the brief exactly (D:248 resolution: 290 configurations have an enable epoch, paying 483 enable
  awaits total, not 290).

Llama shipped `expand` (`build_elf_c0/expand`):
- `sequence` row: `LOADPDI=322, empty=322, cp_write_bytes=3315128`, control fields all `n/a`. Matches.
- `RESETS init_loadpdi=0 init_empty=0 entry_loadpdi=322-322 entry_empty=322-322`. Matches.

Resets:
- write32 (`17-whole-array-matmul/rv2_w32_c8`): `RESETS init_loadpdi=1 init_empty=1 entry_loadpdi=0-0
  entry_empty=0-0`. Matches.
- loadpdi (`rv2_lpdi_c8`): `RESETS init_loadpdi=0 init_empty=0 entry_loadpdi=1-1 entry_empty=0-0`. Matches.
- ctrlpkt rung 18 (`d1_r18_off_ps1`): `RESETS init_loadpdi=1 init_empty=0 entry_loadpdi=0-0 entry_empty=0-0`.
  Matches.

Rung 20 `bw/` (12 standalone expand ELFs): `SUMMARY elfs=12 entries=12 ctrl_entries=0 enable_entries=0`, rows
`<stem>:<entry>`, control fields `n/a`, `RESETS init_loadpdi=0 init_empty=0 entry_loadpdi=2-2 entry_empty=2-2`.
Matches exactly (T11's "a second at the end" for rung 20).

One-time setup's size (m9): `init` row of `d1_r18_off_ps1` has `LOADPDI=1, loadpdi_bytes=4144` (the overlay PDI).
Matches.

No discrepancies found in Step 5 — every recorded value reproduced exactly on the first run.

## Step 6: rung 18 whole-context incumbents (built in this task, compile only)

Builds (new dirs `wc_r18_bw`, `wc_r18_warm` under `18-reconfig-scaling`, run detached in background, no device
commands):
- `make BUILDDIR=wc_r18_bw COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=warm EXPAND=1 all` &rarr; `bw rc=0`
- `make BUILDDIR=wc_r18_warm COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=warm all` &rarr; `warm rc=0`
- Both produced 8 ELFs each (`full_c1_warm_n16_bw.elf` ... `full_c8_warm_n16_bw.elf`, and the `_warm` set without
  `_bw`), each with a `.prj` and `full_elf_config.json`.

| build | elfs | entries | ctrl_entries | enable_entries | RESETS |
|---|---|---|---|---|---|
| wc_r18_bw | 8 | 8 | 0 | 0 | init_loadpdi=0 init_empty=0 entry_loadpdi=2-2 entry_empty=2-2 |
| wc_r18_warm | 8 | 8 | 0 | 0 | init_loadpdi=0 init_empty=0 entry_loadpdi=1-1 entry_empty=0-0 |

- Rows labelled `full_c<i>_warm_n16[_bw]:config_<i>`, matching the multi-ELF labelling contract.
- `blockwrites` (`wc_r18_bw`): every entry has `empty=2` (matches rung 20 `bw/`'s two empty-image resets per
  entry, recorded as T11's blockwrites line: `entry_empty=2-2`).
- `warm`: every entry has one LOAD_PDI (`entry_loadpdi=1-1`) naming its own design's device, `empty=0`
  (`entry_empty=0-0`). Matches.
- Every control field is `n/a` on both (`ctrl_entries=0`, confirmed via `grep -c ',n/a' $TMPDIR/p1a_wc_r18_bw.csv`
  = 9, one per data row).
- Llama G1 check: `$L/build_elf/ctrlpkt_parallel/fused_op.elf.aiecc_options` contains `--ctrlpkt-merge-enable`
  (G1 Task 7's build is present), so the llama G1 line ran:
  `TOTAL ctrl_awaits=4201, crit_awaits=660, enable_awaits=16, epochs=660, transfers=16881, ctrl_bytes=6659820,
  cp_write_bytes=862168`; `SUMMARY elfs=1 entries=322 ctrl_entries=322 enable_entries=16`. (No specific value was
  given by the brief for this line beyond "recorded against the G1 census" — recorded here for the ledger/G1
  cross-check: transfers and ctrl_bytes are unchanged from the un-merged `ctrlpkt_parallel` TOTAL, as expected
  since the merge only removes enable-epoch awaits/epochs, dropping enable_entries 290&rarr;16 and
  ctrl_awaits 4668&rarr;4201, crit_awaits 934&rarr;660, epochs 934&rarr;660.)

No `.prj` without a config JSON was seen; no findings from Step 6.

## Test totals

- `test_tools.ArmCounts`: 9/9 OK (matches brief).
- Full `test_tools` suite: 171/171 OK = 162 (T0) + 9 (new).
- `pre-commit run --hook-stage pre-push --files <3 changed files>`: all hooks Passed after black's one-time
  reformat.

## Files changed

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/arm_counts.py` (new)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (imports, `built()`,
  `class ArmCounts`)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md` (new last section)

Build-only artifacts left in the workspace (untracked, not committed, per the plan's "builds stay inside the
workspace" and Step 6 scope): `programming_examples/reconfiguration/18-reconfig-scaling/wc_r18_bw/`,
`.../wc_r18_warm/`.

## Concerns

None. Every acceptance value in Step 5 and Step 6 reproduced exactly on the first run; no tuning was needed and no
tool bug was found. `pre-commit`'s `black` hook reformatted the two Python files for line width on the first run
(cosmetic only, verified with `git diff` and a re-run of the full test suite); the second `pre-commit` run passed
clean before the commit.
