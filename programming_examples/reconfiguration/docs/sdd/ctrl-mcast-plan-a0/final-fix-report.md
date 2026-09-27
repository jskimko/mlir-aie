# Final fix wave: ctrl-mcast plan A0 (final-review-report.md, Ruling 14)

No device runs. Every figure written comes from existing records, logs or samples. The one new number (the
bimodality split) is an offline parse of the interval block's existing `.samples`, and it is labelled that way.

## Commits
- mlir-aie (branch ctrl-pkt-reconf-bcast-0, subject-only, `pre-commit run --hook-stage pre-push` clean on each):
  - `781d527f3` reconfig: rung 20 tools -- the A0 analysis, token and llama scripts behind the recorded figures
  - `fd2a8ebff` reconfig: records -- serial multicast contrasts are confounded with the tile sort; interval-block modes; denominators; gate n in the spec status
  - `20e72a66e` reconfig: rung 17/18/20 minors -- empty DATA is 0, CTRL_MCAST refuses other modes, union and bw ELFs depend on aiecc, the rung 17 header names the timed entry
- amd-iron-ctrlpkt (branch ctrl-pkt-reconf-bcast-0-llama, local): `cd256e3` iron: rebuild the fused ELF when its aiecc options change; README: minimum toolchain
- Vault worktree `obsidian/`: edited, **not committed** (the controller commits and lands it).

## C1: serial contrasts confounded with the tile sort (records)
- Verified: `tools/aiecc/IRTransforms.h:1203` reads `if (ctrlPkt && (parallelShims || multicast))` and adds
  `AIESortControlPacketsByTile`.
- `18-reconfig-scaling/README.md:466`: the headline sentence gains "(confounded with the tile sort; see the correction
  below)". `:470`: a new dated correction (2026-09-25) with:
  - the measured contrasts (+443.4, +502.9 us);
  - the confound in transfer counts (287 unsorted against 128 sorted; 112 = 112, 98 = 98);
  - the inference: ~460 us from the sort ((287-128) x 2.9), multicast's own share ~50 us for column and ~90-100 us
    for span, flagged as arithmetic on counts because per-transfer cost differs (2.90 / 3.53 / 3.31);
  - the missing arm: serial off with the sort forced.
- `20-decode-union/README.md:370`: the L2 headline gains the same parenthetical. `:375`: a new dated correction with:
  - the measured contrasts (+129032.3 us, 38.5%; +119770.5 us, 35.8%);
  - the transfer counts 29595 -> 16881 (sort, -43%), then 16881 -> 16109 (column, -4.6%) and -> 17203 (span, +1.9%);
  - the inference: 12714 of column's 13486 removed transfers (94%) are the sort's, and all of span's;
  - the missing arm.
- The spec Status (`docs/ctrl-mcast-cost-model-spec.md:8-16`) names the confound and points to both corrections.
- Vault:
  - `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md:180`: a dated correction paragraph in the 2026-09-25 entry.
  - The same note's line 177 ("The reading", the serial claim) gains the parenthetical, and the frontmatter verdict
    (line 8) gains "(Corrected 2026-09-25: ...)".
  - `1-maps/ctrl-pkt/ctrl-pkt.md:10`: the 2026-09-25 Latest callout gets the correction appended.
  - All vault edits are additive: no original sentence is deleted.

## I1: amd-iron fused-ELF cache ignored flags
- `iron/common/compilation/base.py`:
  - `_full_elf_aiecc_options` (:715) holds every option except `-j`: the reconfig flags, `AIECC_EXTRA_FLAGS`,
    `extra_flags`, and the trace `--get-input-with-addresses`. It is the list the rule already built, moved into one
    place. The rule passes `-j` plus that list, in unchanged order.
  - `_full_elf_options_stamp` (:730) is `<elf>.aiecc_options`.
  - The rule deletes the stamp before aiecc and writes it after a successful compile (:775).
  - `FullElfArtifact.is_available_in_filesystem` (:354) requires the mtime check AND a matching stamp. A missing stamp
    means a rebuild, so every pre-existing `build_elf/<method>/` ELF, including any built before e48f885, rebuilds
    once.
  - Ruling: `-j` is excluded because it does not change the ELF, and including it would cost a ~20-minute llama
    rebuild on an `AIECC_JOBS` change. The cost if wrong: a build that does depend on `-j` goes unnoticed.
- New test `iron/tests/compilation/full_elf_options_stamp.py` (6 tests, aiecc stubbed, no device). It covers the stamp
  equalling the options passed, a missing stamp, another mapping in the same path, `AIECC_EXTRA_FLAGS` both ways,
  `AIECC_JOBS` ignored, and a failed build leaving no stamp.
  - `python -m pytest -q iron/tests/compilation` -> `100 passed` (70 before, plus 6 tests x 5 conftest iterations).
  - Planted defect (override disabled): `8 failed, 4 passed` at `--iterations 1`. The tests go red.
- The stale comment at `iron/tests/compilation/full_elf_reconfig_options.py:64-66` now reads "(aiecc's default,
  passed explicitly)".
- `iron/applications/llama_3.2_1b/README.md`:
  - :55 names the minimum toolchain: mlir-aie `ctrl-pkt-reconf-bcast-0` at or after `1a01d5491`
    (`--ctrlpkt-parallel-shims` defaults on, `--ctrlpkt-multicast` exists).
  - :98-100 describe the options stamp.
- `black --check` clean on all three .py files.

## I2: interval-block bimodality (record)
- Offline parse (`20-decode-union/tools/interval_modes.py`, committed; per-invocation median via
  `lat_stats.read_samples`, split at the histogram trough). Output:
  ```
  gemv_rope off1: low 95/221 modes 264.8|276.1 (sep 11.3); column1: low 113/221 modes 263.9|276.7 (sep 12.8)
  transpose off1: low 113/221 modes 111.4|123.8 (sep 12.4); column1: low 115/221 modes 111.5|123.9 (sep 12.4)
  gemv_softmax off1: low 96/221 modes 258.7|269.5 (sep 10.7); column1: low 129/221 modes 257.8|270.7 (sep 12.9)
  gemv_attn_out off1: low 107/221 modes 241.3|253.3 (sep 12.0); column1: low 120/221 modes 240.9|254.0 (sep 13.1)
  rmsnorm off1: low 109/221 modes 71.6|77.9 (sep 6.4); column1: low 117/221 modes 71.7|77.9 (sep 6.2)
  gemv_kv off1: low 100/221 modes 187.6|193.3 (sep 5.7); column1: low 114/221 modes 186.5|192.1 (sep 5.6)
  count-weighted mean of paired differences 319.9 us/token = 0.350% of 91414.0
  ```
  - This reproduces the review's 0.35%.
  - The difference of level medians, count-weighted from the README table, is 680.1 us = 0.744%, which reproduces
    the review's 0.74%.
- `20-decode-union/README.md:289`: a paragraph giving the modes (10.7-13.1 us on four classes, ~6 us on two) and the
  arm-dependent low-mode occupancy. It explains why the level columns are not contrasts and the paired median is
  within-mode. It gives both robustness figures and says the structure bears on A1's n and statistic, not on A0's
  paired gate.

## I3: scripts committed (`programming_examples/reconfiguration/20-decode-union/tools/`)
- All 11 named scripts are committed under their tmp names, plus `interval_modes.py`. Each has the license header and
  is black-clean.
- Path changes:
  - The mlir-aie tool and manifest paths derive from `__file__`.
  - `DECODE_FOLD_DIR`, `LLAMA_DIR`, `DECODE_ENV` and `RECONFIG_ENV` are env vars that default to the current
    workspace paths.
  - `a0_token_campaign.sh` runs the driver from its own dir.
  - `llama_gates.sh` cds to the rung 19 tools relative to itself.
- Docstrings that named plan tasks now describe the block the script reads.
- Behaviour check: each offline parser, old (tmp) against committed, over the existing data. Stdout is byte-identical
  for `a0_t10_gate_in.py`, `a0_t10_sel_parse.py sel`, `a0_t4_aa_parse.py`, `a0_t4_pc_parse.py pccal|pcrec|pcmed`,
  and `llama_timing_parse.py L1|L2`. The JSON outputs rewritten by those runs (`a0_gate_in.json`,
  `a0_gate_report.json`, `a0_t10_sel.json`, `a0_aa_grid.json`, `a0_pc_*.json`) are byte-identical to the pre-run
  backups in `tmp/i3bak/`.
  - The committed gate producer ends `does_not_pay lo=0.0012 hi=0.0040`.
  - `net_stats_max.py` on `a0_t7_ns_u_off_ps1.log` gives `4 mem_tile_1_1 South:2`, the same as tmp.
  - `bash -n` passes on both .sh files.
  - Device scripts (`a0_token_driver.py`, `a0_token_campaign.sh`, `llama_timing.py`) were not run.
- `20-decode-union/README.md`:
  - The gate outcome line names `tools/a0_t10_gate_in.py` and its pairing.
  - The bimodality paragraph names `interval_modes.py`.
  - The max-rules sentence names `net_stats_max.py`.
  - A new section at :449, "Analysis scripts (`tools/`)", tables each script, its kind (offline or device) and the
    figures it produces.
- Not committed because no script exists:
  - The rung 18 `r18` analysis (it was done inline).
  - The producer of `a0_token.json`, which the gate producer reads. Only `a0_t10_gate_in.py` references it; it was
    likely made inline from the `a0_tok_*` files.

## Minors
- M1: the spec Status (`docs/ctrl-mcast-cost-model-spec.md:8-16`) says the gate ran at n = 221 = n_A1 instead of
  n from the largest per-arm median sd (`power_n(80.4, 1)`, ~101k), cites execution ruling 12, and notes that a larger
  n only narrows the interval.
- M2:
  - `README.md:121-122` (ladder) reads "upper bound 0.40% of the comparator's token, shim-parallel off at 91.4 ms".
  - `20-decode-union/README.md:281` reads the same.
  - `:285` reads "0.1877% against a nominal 120 ms pre-fold token". Verified: the producer computes `num / 120000`.
- M3, rung 18 `Makefile:44-47`: `$(error)` unless CTRL_MCAST is exactly one of off, column or span, with a help comment
  at :29.
  - `make -n CTRL_MCAST=array run` -> `Makefile:46: *** CTRL_MCAST must be off, column or span (got 'array').  Stop.`
  - The same error for `xroute`, the empty value and `column span`.
- Rung 17 `Makefile:113-114`: `ifneq ($(filter-out 0,$(strip $(DATA))),)`, so an empty DATA counts as 0. Other
  non-zero values behave as before.
  - `diff <(make -n -B run) <(make -n -B DATA= run)`: identical.
  - Old Makefile with `DATA=`: `--data-only-entries` was added. That is the defect, and it is gone.
- Rung 17 `test.cpp:145-151`: `rpt.header` uses the timed entry (`main:sequence` or `main:sequence_data`).
  - Default header text unchanged.
  - The built binary carries the literal `" config(s) baked in ONE overlay ELF ("`.
  - No tool parses the header (grep).
- Rung 20 `Makefile:77-79,94,164`: `AIECC_BIN := $(shell command -v aiecc)` is a prerequisite of `union.elf` and of
  every bw ELF, with the comment updated.
  - `make -p -n` shows `.../install/bin/aiecc` in both prerequisite lists.
  - No union was rebuilt. install/bin/aiecc dates from 2026-09-25 00:18; every `u_*/union.elf` and `bw/*.elf` dates
    from 02:13-02:15, so the new prerequisite triggers nothing.
- M4 and M5: under I1.
- M6: see Rulings.
- M7 (L1 duplicate contrasts as replication) and T2's `SAMPLES` comment: not in this wave's list, left.

## Makefile identity checks
- Dry runs: `make -n -B` under the HEAD Makefile (a temporary copy in the rung dir) against the edited one:
  - rung 17: `run`, `BUILDDIR=aa_x run`, `DATA=1 run`, `DATA=1 DATA_ENTRY=0 run`,
    `COLS=8 MODE=column PARALLEL_SHIMS=0 run`: all IDENTICAL (22 lines).
  - rung 18: default `run`; `COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt` with CTRL_MCAST=off PARALLEL=0,
    column PARALLEL=1 and span PARALLEL=0; `METHOD=write32 run`: all IDENTICAL (27 lines).
  - rung 20: `u_off_ps1 ENTRY=rmsnorm run` (14), `bw BW=1 ENTRY=rmsnorm run` (78), `u_span_ps0 union` (10),
    `bw BW=1 all` (76): all IDENTICAL.
  - Only `DATA= run` differs, as intended.
- Without `-B`, rung 20's dry run adds a `test.exe` relink, because the edited Makefile is newer than test.exe. That is
  a host rebuild, not an ELF.
- Default builds (rung 17 default, rung 18 default 8x4 NUM=8 ctrlpkt serial), old against new Makefile, into scratch
  BUILDDIRs `ffx_old` and `ffx_new` (both rc 0): `artifact_diff.py ffx_old ffx_new` gives `identical` for both. The
  scratch dirs were removed.
- Tools suite: `Ran 75 tests ... OK`.

## Rulings
- **campaign.py's absolute `ROOT` (M6) left as is.** It is workspace-scoped by design: the campaign runner drives
  this workspace's builds and devices, and deriving it from `__file__` would silently point a copied checkout at
  its own builds. The cost if wrong: one edit when the tool runs from another checkout.
- `-j` is outside the amd-iron stamp (see I1).
- The committed scripts keep their tmp names, for traceability to the ledger. Their device scripts default to this
  workspace's paths through env vars.
