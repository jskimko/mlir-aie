<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Rung 18 CTRL_MCAST increment -- report

Commit: `72beba31e4b525e8ff7a68d57701b7b830afe450` -- "reconfig: rung 18 -- CTRL_MCAST
knob (control multicast on the scaling rung); campaign runner knows rung 18"

## Changes

- `programming_examples/reconfiguration/18-reconfig-scaling/Makefile`:
  - `CTRL_MCAST ?= off` (new knob, alongside `PARALLEL`). `off` (default) or unset never
    reaches aiecc (`mcast_on`/`mcast_flag` gate on `METHOD=ctrlpkt` AND `CTRL_MCAST !=
    off`), so an off build's aiecc invocation is textually unchanged from before this
    knob existed.
  - `mcast_flag := $(if $(mcast_on),--ctrlpkt-multicast=$(CTRL_MCAST))`, folded into
    `overlay_sel` via `$(strip $(par_flag) $(mcast_flag))` (the `strip` avoids a stray
    double space when both are empty -- see identity evidence below).
  - `mcast_tag := $(if $(mcast_on),_mcast$(if $(filter span,$(CTRL_MCAST)),_span))`,
    folded into `elf_tag` (rung 19's `_mcast` convention; span additionally tags
    `_span` so column/span/off never share an ELF name). No separate flags-stamp file
    was added: like `PARALLEL`, the mode is baked into the artifact name, so a mode
    change is a new build target and rebuilds on its own (rung 18 has no per-ELF
    flags stamp to hook, per the brief's fallback instruction).
  - `geom_args` (fed to `make sweep`/`make stats` sub-makes) now carries
    `CTRL_MCAST=$(CTRL_MCAST)` alongside `PARALLEL`.
  - `run_args` now forwards `$(if $(SAMPLES), --samples $(SAMPLES))` (empty when
    `SAMPLES` is unset, matching rungs 17/19). `SAMPLES ?=` already lives in
    `common.mk`; rung 18's `test.cpp` includes the shared `common/harness.h`, which
    parses `--samples` (`cfg.samples_path`, `harness.h:220,273`), so the host
    understands the flag with no rung 18 host changes.
  - Header comment documents the new arm value.
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/campaign.py`:
  added `"18": "18-reconfig-scaling"` to `RUNG`.

## Identity evidence (CTRL_MCAST off/unset)

- `make -n METHOD=ctrlpkt PARALLEL=0 run`, `make -n METHOD=ctrlpkt PARALLEL=1 run`,
  `make -n METHOD=write32 run`: captured before and after the edit, `diff` reports no
  difference for all three (byte-identical dry-run text, including the `--samples`
  addition producing no visible text when `SAMPLES` is unset).
- Rebuilt an existing ctrlpkt build (`build_t4`, defaults: METHOD=ctrlpkt PARALLEL=0
  ROWS=4 COLS=8 NUM=8 PAD=0) into a fresh dir (`verify_identity`) with the edited
  Makefile: `python3 19-ctrl-multicast-bench/tools/artifact_diff.py build_t4
  verify_identity` -> `identical`.
- The `$(strip ...)` wrapping `overlay_sel`'s `$(par_flag) $(mcast_flag)` was
  necessary: a bare `$(par_flag) $(mcast_flag)` would have left a second stray space
  in the aiecc command line whenever both are empty (off, PARALLEL=1), which would
  have shown up as a textual (not semantic) diff in `make -n run`.

## Tools suite

`XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest
test_tools` from `19-ctrl-multicast-bench/tools`: **75 OK**, both before (baseline)
and after the `campaign.py` edit.

## The 6 arms: COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt

Build dirs `pr_<mode>_ps<p>` (mode = off/column/span, p = PARALLEL 0/1), all under
`18-reconfig-scaling/`. All 6 builds and all 3 offline gates (deliver.py, reach.py,
wormhole.py) PASS/SAFE -- no failures to record.

| arm | .elf | .prj | build | deliver.py | reach.py | wormhole.py | max rules/port |
|---|---|---|---|---|---|---|---|
| off_ps0 | overlay_8_ctrlpkt_n16_par.elf | overlay_8_ctrlpkt_n16_par.prj | OK | PASS (0 problems) | PASS (560 flows, 0 mismatched) | SAFE (0 findings) | 3 |
| off_ps1 | overlay_8_ctrlpkt_n16.elf | overlay_8_ctrlpkt_n16.prj | OK | PASS (0 problems) | PASS (560 flows, 0 mismatched) | SAFE (0 findings) | 3 |
| column_ps0 | overlay_8_ctrlpkt_n16_par_mcast.elf | overlay_8_ctrlpkt_n16_par_mcast.prj | OK | PASS (0 problems) | PASS (640 flows, 0 mismatched) | SAFE (0 findings) | 4 |
| column_ps1 | overlay_8_ctrlpkt_n16_mcast.elf | overlay_8_ctrlpkt_n16_mcast.prj | OK | PASS (0 problems) | PASS (640 flows, 0 mismatched) | SAFE (0 findings) | 4 |
| span_ps0 | overlay_8_ctrlpkt_n16_par_mcast_span.elf | overlay_8_ctrlpkt_n16_par_mcast_span.prj | OK | PASS (0 problems) | PASS (570 flows, 0 mismatched) | SAFE (0 findings) | 3 |
| span_ps1 | overlay_8_ctrlpkt_n16_mcast_span.elf | overlay_8_ctrlpkt_n16_mcast_span.prj | OK | PASS (0 problems) | PASS (570 flows, 0 mismatched) | SAFE (0 findings) | 3 |

(.prj paths are `18-reconfig-scaling/pr_<mode>_ps<p>/<overlay_elf .prj>` per row above.
No aiecc build warnings in any of the 6 build logs. `deliver.py`/`reach.py` run on all
6; `wormhole.py` run on all 6, PASS on the ps1 arms as required and PASS on ps0 too.)

## Bytes / epochs / BDs / busiest-shim words (offline, via sbx_model)

Per-config ctrlpkt payload size is uniform across all 8 configs of each arm (the
designs are structurally identical, only the add-constant differs):

| arm | bytes/config | total (8 configs) | ports w/ rules |
|---|---|---|---|
| off_ps0 / off_ps1 | 68384 | 547072 | 56 |
| column_ps0 / column_ps1 | 39776 | 318208 | 56 |
| span_ps0 / span_ps1 | 31432 | 251456 | 79 |

`sbx_model.epochs`/`schedule` for entry `config_1` (one representative config; PARALLEL
changes only the delivery schedule, not the payload):

| arm | epochs | BDs (transfers) | busiest-shim words per epoch |
|---|---|---|---|
| off_ps0 (serial) | 287 | 287 | mostly 177/54/48/12-window values, one 444-word run of 8 epochs, tail of small per-epoch bursts (12-60) -- see raw dump |
| off_ps1 (parallel) | 3 | 128 | [1873, 12, 252] |
| column_ps0 (serial) | 112 | 112 | repeating [21, 552, 295, 48, 36, 24, 12] x8, then [3]x8, then [12,120,48,36,24,12]x8 |
| column_ps1 (parallel) | 3 | 112 | [988, 3, 252] |
| span_ps0 (serial) | 98 | 98 | repeating [21,552,295,48,36,24,12] x7 (one column's 295 dropped after the first), then [3], then [12,120,48,36,24,12]x8 |
| span_ps1 (parallel) | 4 | 98 | [295, 693, 3, 252] |

(Full busiest-shim-words-per-epoch lists for the serial arms are long (98-287 entries,
one value per epoch); this table gives the shape. Raw values are reproducible via
`tools/sbx_model.py`'s `schedule()`/`allocs()`/`words()` against each `.prj` above.)

Column and span multicast collapse the serial delivery epoch count from 287
(off, unicast per tile) to 112 (column) / 98 (span), and shrink per-config
ctrlpkt bytes from 68384 to 39776 (column, -42%) / 31432 (span, -54%). The
parallel arms (`_ps1`) always schedule into 3-4 epochs regardless of mode,
since `--ctrlpkt-parallel-shims` overlaps per-column shim deliveries
independent of the control-delivery leg's fan-out; multicast still shrinks
the parallel busiest-shim epoch's word count (off_ps1 1873 -> column_ps1 988
-> span_ps1 693 peak, on the shim-delivery epoch).

## Dry-run test.exe lines (W=20 I=30, each arm)

```
off_ps0:    cd pr_off_ps0 && ./test.exe 8 --cols 8 --n 16 --two-inputs 0 --pad 0 --tag "_ctrlpkt_n16_par" --warmup 20 --iters 30 --timeout 60000 --model union --cap 32
off_ps1:    cd pr_off_ps1 && ./test.exe 8 --cols 8 --n 16 --two-inputs 0 --pad 0 --tag "_ctrlpkt_n16" --warmup 20 --iters 30 --timeout 60000 --model union --cap 32
column_ps0: cd pr_column_ps0 && ./test.exe 8 --cols 8 --n 16 --two-inputs 0 --pad 0 --tag "_ctrlpkt_n16_par_mcast" --warmup 20 --iters 30 --timeout 60000 --model union --cap 32
column_ps1: cd pr_column_ps1 && ./test.exe 8 --cols 8 --n 16 --two-inputs 0 --pad 0 --tag "_ctrlpkt_n16_mcast" --warmup 20 --iters 30 --timeout 60000 --model union --cap 32
span_ps0:   cd pr_span_ps0 && ./test.exe 8 --cols 8 --n 16 --two-inputs 0 --pad 0 --tag "_ctrlpkt_n16_par_mcast_span" --warmup 20 --iters 30 --timeout 60000 --model union --cap 32
span_ps1:   cd pr_span_ps1 && ./test.exe 8 --cols 8 --n 16 --two-inputs 0 --pad 0 --tag "_ctrlpkt_n16_mcast_span" --warmup 20 --iters 30 --timeout 60000 --model union --cap 32
```

(Generated via `make -n BUILDDIR=pr_<mode>_ps<p> COLS=8 ROWS=4 NUM=8 PAD=0
METHOD=ctrlpkt CTRL_MCAST=<mode> PARALLEL=<p> WARMUP=20 ITERS=30 run`; every tag is
distinct, confirming the 6 arms never collide in `build/`. NOT run -- no device runs
were made, per the constraints.)

## Concerns

- No build or gate failures occurred, so there was nothing to characterize as a
  refutation for this increment.
- The `_ps1` (PARALLEL=1) epoch counts (3-4) come from `--ctrlpkt-parallel-shims`
  overlapping shim deliveries; they don't by themselves show whether CTRL_MCAST=span
  is safe under parallel shims for a real device run -- that's exactly what the
  campaign controller's device step (wormhole-gated, already SAFE offline) is for.
  This increment stops at the offline gates as instructed.
- The build box had unrelated, unaffiliated `aiecc` jobs (`llama_run/build_elf/...`)
  running concurrently throughout this session, consuming most CPU; none of my builds
  failed, but wall-clock time per arm build was inflated by that contention.
- Busiest-shim-word figures are per-epoch peaks across shims (max over columns), not
  a full per-shim breakdown; the raw `sbx_model` epoch lists (reproducible from the
  `.prj` dirs) hold the complete per-transfer detail if a finer-grained read is
  needed later.
