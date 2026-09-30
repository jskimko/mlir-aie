<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Rung 18 — reconfiguration scaling benchmark

Verbatim clone of rung 15 (`gen.py`/`test.cpp`/`Makefile`) used as the base for scaling
studies (Task 1).

## Purpose

Rung 15 is the single-point measurement rung: one fixed geometry, all six arms, `make stats`
over the `NUM` (reconfiguration-count) axis. Rung 17 is a real-workload *correctness* stress
test: one geometry, a dense tiled-BD matmul, device-verified. Rung 18 is neither -- it is a
**trivial-compute latency/size probe that scales the geometry itself**: `COLS` (array width),
`ROWS` (array height), and the per-config payload size (`PAD`), to see how each delivery
mechanism's shipped overlay size and per-reconfiguration payload grow, independent of the
underlying compute (`out = in + 11*i`, the same trivial add-chain oracle as rung 15). It
reuses rung 15's design/arms verbatim (Task 1) and adds only the `--pad`/`--pad-tile` knob
(Task 3) and the `sizesweep`/`padsweep` axis-sweep targets (Tasks 5-7).

## Arms

Same six arms as rung 15 (see `15-multicore-reconfig/README.md` for the full design/arms/
usage description, which applies unchanged here):

| arm | `make` invocation | model | mechanism |
|---|---|---|---|
| `warm` | `METHOD=warm` | wholectx | N separate full ELFs kept resident in a pool, PDI reload per switch (baseline "loadpdi") |
| `warm` blockwrites | `METHOD=warm EXPAND=1` | wholectx | as `warm`, but `--expand-load-pdis` swaps the PDI reload for an `@empty` reset + direct write32/blockwrite (baseline "write32") |
| `loadpdi` | `METHOD=loadpdi` | union fold | out-of-band full PDI reload per switch |
| `write32` | `METHOD=write32` | union overlay | persistent overlay, config via direct register writes |
| `ctrlpkt` | `METHOD=ctrlpkt` | union overlay | persistent overlay, config as baked control packets |
| `ctrlpkt` parallel | `METHOD=ctrlpkt PARALLEL=1` | union overlay | `--ctrlpkt-parallel-shims`: overlap per-column shim deliveries (1 BD/tile) |
| `cold` | `METHOD=cold` | wholectx | N separate full ELFs, a fresh `hw_context` created+destroyed on every switch (whole-context cold-start ceiling) |

`warm`/`warm` blockwrites/`cold` are the "whole-context" baselines (N separate full ELFs, no union
fold); the other four are the union-overlay arms (one folded ELF, `main:config_i` per switch).

## Sweep axes

| axis | knob | values swept | fixed | note |
|---|---|---|---|---|
| COLS (SHIM=1) | `TWO_INPUTS=0` | 1 2 4 8 | ROWS=4 NUM=2 | single shim-ingress/column; builds and runs to the full 32-core array |
| COLS (SHIM=2) | `TWO_INPUTS=1` | 1 2 4 8 | ROWS=4 NUM=2 | two shim-ingress/column; with the broadcast topology (Task 13) builds and runs to the full COLS=8 array, device-proven at COLS=8 (Phase 0 Gate A). The offline-sizes table below now covers COLS=8 too (Task 14 re-collection, all six arms). |
| ROWS | `ROWS` | 1 2 3 4 | COLS=4 NUM=2 TWO_INPUTS=0 | |
| PAD | `--pad`/`PAD` | 0 1000 2000 4000 8000 16000 | ROWS=4 COLS=4 NUM=2 TWO_INPUTS=0 | per-core `dense<0>` zero-init buffer (Task 3) |

`ROWS` and `PAD` were swept only at `TWO_INPUTS=0`: at collection time the `TWO_INPUTS=1` `COLS`
cap was a `COLS`-specific MemTile-DMA-budget finding (Task 2) tied to the pre-rework split
topology, not evidence of a general per-arm `ROWS`/`PAD` constraint. The broadcast rework (Task
13, `e1189a8`) has since removed that cap entirely, so there is no longer a topology reason to
skip `ROWS`/`PAD` at SHIM=2 -- duplicating every axis at both shim variants would still double
the offline build count without (so far) a qualitatively new finding, so the SHIM=2 `ROWS`/`PAD`
sweeps remain future work, not blocked by anything.

## Phase 0 device smoke

The original two-shim-ingress-per-column design (`gen.py`'s `two_inputs` branch)
`.split()` **both** inputs into `ROWS` distinct per-core streams through each
column's memtile (~9 memtile MM2S/column: 4 a-split + 4 b-split + 1 o-join). At
`COLS=8` that overflows the npu2 MemTile DMA channel budget (a column memtile has
only 6 MM2S channels), so `ROWS=4 COLS=8 TWO_INPUTS=1` failed to place
(`no MemTile ... DMA channel(s) free`). A prior investigation also found the
serial ctrlpkt arm wedging on device past `COLS=2` at that split topology.

**Both problems were topology artifacts, not device limits.** The `two_inputs`
branch was reworked (Task 13) to **BROADCAST** each of the two ingress legs to the
column's `ROWS` cores instead of `.split()`ing them: each leg is now one memtile
MM2S fanned out to the 4 cores via the switchbox (3 memtile MM2S/column: a-bcast +
b-bcast + o-join, down from ~9), mirroring `whole_array`'s B-input broadcast. Each
core acquires the whole `col_ty` buffer and reads its own row slice
`a_col[r*chunk : (r+1)*chunk]`, so the host oracle `out_c[e] = a_c[e] + b_c[e] +
11*i` is **unchanged** (`test.cpp` untouched). Both legs still pin to the column's
shim (row 0), so the ctrlpkt fold still auto-packetizes one leg per column -- the
contention/wedge probe is preserved, it just no longer overflows the memtile or
wedges. This lets the full `ROWS=4 COLS=8 TWO_INPUTS=1` array (32 cores, 2 shim
ingress/column) build **and** run on device.

Phase 0 is gated as **two device gates**, now both at the full 32-core array:

- **Gate A** (full-array two-shim-ingress contention): `ROWS=4 COLS=8
  TWO_INPUTS=1` (32 cores, 2 shim ingress/column -> auto-packetize one leg per
  column + design-aware freeze), ctrlpkt serial + parallel.
- **Gate B** (full-array single-shim-ingress scale): `ROWS=4 COLS=8 TWO_INPUTS=0
  NUM=4` (32 cores, 1 shim ingress/column, single-input), ctrlpkt serial.

**Current status: both gates PASS, 0 timeouts.** `xrt-smi validate --run gemm`
PASSED (TOPS 51.0) before any build/run.

Gate A build (`ROWS=4 COLS=8 METHOD=ctrlpkt TWO_INPUTS=1`) emits the expected
auto-packetize warnings (one per contended shim-ingress column, e.g. `objectFifo
'b1_0' ... 2 circuit shim-ingress legs on column 0 leave no free channel for the
control overlay`) and builds `build/overlay_<N>_ctrlpkt_n16.elf` + `build/test.exe`.
Both the ctrlpkt-serial and ctrlpkt-parallel arms ran on device from `build/` and
PASSED with 0 timeouts across all 32 cores (oracle `out = a + b + 11*i`), at both
`NUM=2` and `NUM=4`.

Gate B build (`ROWS=4 COLS=8 METHOD=ctrlpkt TWO_INPUTS=0 NUM=4`) produced the
single-input overlay + `build/test.exe`; the ctrlpkt-serial arm PASSED with 0
timeouts across all 32 cores (oracle `out = in + 11*i`).

| Gate | Geometry | Arm | Result | Median (us) |
|---|---|---|---|---|
| A | ROWS=4 COLS=8 TWO_INPUTS=1 NUM=2 | ctrlpkt serial | PASS, 0 timeouts | 841 |
| A | ROWS=4 COLS=8 TWO_INPUTS=1 NUM=2 | ctrlpkt parallel | PASS, 0 timeouts | 255 |
| A | ROWS=4 COLS=8 TWO_INPUTS=1 NUM=4 | ctrlpkt serial | PASS, 0 timeouts | 822 |
| B | ROWS=4 COLS=8 TWO_INPUTS=0 NUM=4 | ctrlpkt serial | PASS, 0 timeouts | 846 |

**Findings:** with the broadcast topology the two-input (2 shim ingress/column)
design now builds and runs correctly at the **full 32-core `COLS=8` array** under
ctrlpkt (both serial and parallel), 0 timeouts -- the earlier `COLS>=6` build cap
and the >2-column serial wedge were both artifacts of the `.split()`-heavy memtile
topology, not the auto-packetize mechanism. The single-input design (Gate B) also
runs to the full `COLS=8` width. The parallel arm's bounded-wave emission cuts the
per-reconfigure latency ~3.3x (255 vs 841 us) at this geometry. The offline-sizes
SHIM=2 sweep below has since been re-collected (Task 14) through the full `COLS=8`
under this same broadcast topology, all six arms -- it corroborates these device
gates with a consistent, linear offline size/BD trend all the way to the full
array (no cap, no build failures).

## Pad axis validation

Offline check that the `--pad` knob (a per-core `dense<0>` zero-init buffer,
`pad_tile=core` default) actually inflates the delivered per-config payload
that `make sizes` measures, rather than being RLE-compressed away to a no-op.
`ROWS=2 COLS=2 NUM=2`, i.e. 4 cores, so `PAD=8000` adds `8000 i32 x 4 bytes x 4
cores = 128000` bytes of raw init data.

| Arm | PAD=0 payload_bytes | PAD=8000 payload_bytes | delta (bytes) |
|---|---|---|---|
| ctrlpkt | 17180 | 209836 | +192656 |
| loadpdi | 7616 | 135680 | +128064 |

Both arms rise with PAD, on the expected order (loadpdi's delta, 128064 B, is
the raw 128000 B of init data plus ~64 B of PDI framing; ctrlpkt's delta,
192656 B, is ~1.5x the raw data -- control-packet delivery has non-zero
per-write header/opcode overhead on top of the payload). **No non-splat
(`np.arange`) init was needed** -- `dense<0>` is NOT RLE-compressed away in
either arm's image; `gen.py` is unchanged.

Getting a genuine (non-stale) PAD=8000 build surfaced two Makefile issues:

- `GEN_FLAGS` referenced `$(PADTILE)` with immediate (`:=`) expansion on a line
  that runs *before* `include ../common/common.mk` (which sets
  `PADTILE ?= core`), so `$(PADTILE)` was empty at definition time and every
  `PAD>0` build silently passed a bare `--pad-tile` (no argument) to `gen.py`
  -- **fixed here** (this task) by making `GEN_FLAGS` a recursively-expanded
  (`=`) variable so `$(PADTILE)` resolves at use time, after `common.mk` has
  set the default.
- `build/design_c%.mlir` is not tagged/keyed by PAD (only the final
  `overlay_*.elf`/`.prj` names are), so re-running `make PAD=<new value>`
  without an intervening `make clean` reuses the stale, already-built design
  MLIR from the previous PAD value -- the generator (and therefore aiecc)
  never actually re-runs. This is why an initial same-session PAD=0 -> PAD=8000
  sweep (one `make clean` before the whole loop, not between each build)
  measured byte-identical `overlay_bytes`/`payload_bytes` across PAD values --
  a build-plumbing artifact, not RLE compression. The table above was measured
  with `make clean` before **every** build/PAD combination, sidestepping the
  bug for this table; the bug itself was **fixed properly in a follow-on task**
  by a `GEN_FLAGS`-and-`NELEM` stamp file (`build/.genflags`, wired into
  `common.mk`'s shared `design_c%.mlir` pattern rule as an explicit
  prerequisite) that forces `gen.py` to re-run exactly when the flag *values*
  change, so a same-session axis sweep with no inter-point `make clean` now
  also regenerates the design correctly (see the offline scaling sweeps below,
  all of which rely on that stamp within each axis loop).

## Offline scaling sweeps

Collected with `make clean` before each (arm, axis, SHIM) sweep (Task 7's `GEN_FLAGS` stamp
makes a same-session axis sweep -- no `make clean` between points -- rebuild designs
correctly; the upfront `make clean` here is just belt-and-suspenders). `NUM=2` (two configs
folded/built) throughout, so `overlay_bytes` is a 2-config union ELF (`loadpdi`/`write32`/
`ctrlpkt`/`ctrlpkt` parallel) or two separate full ELFs (`warm`/`warm` blockwrites, one per
config). `payload_bytes`/`ctrlpkt`/`bds` are all **per-config** (config 1) and do not depend
on `NUM`.

**wholectx payload note (approximated, not a gap):** `warm`/`warm` blockwrites build N
standalone full ELFs (Task 1's `--standalone` variant), not a folded union overlay, so
`common/sizes.py`'s default `SIZE_OVERLAY` (the union-overlay name) does not resolve, and its
`payload_bytes` formula (which looks for a `config_<i>_config.pdi` in the `.prj`) does not
apply either -- a standalone build has no such file, because the whole ELF *is* the one
config, self-loaded via its own embedded PDI (`main.pdi` in the `.prj`) or, under `EXPAND=1`,
via direct write32/blockwrite ops (`npu_insts_full_elf_main_config_1.bin`, the same file
`sizes.py` uses for the union `write32` arm's payload). The `warm`/`warm` blockwrites rows
below extract `payload_bytes` from those two files directly via a throwaway collection script
(`tmp/r18_wholectx_sizes.py`, not a `sizes.py` change), which is the semantically-correct
number for each arm's actual reload/blockwrite cost, just not routed through `sizes.py`'s CLI.

### COLS axis, SHIM=1 (`TWO_INPUTS=0`, `ROWS=4 NUM=2`)

| arm | COLS | overlay_bytes | payload_bytes | ctrlpkt | bds |
|---|---|---|---|---|---|
| warm | 1 | 9016 | 7584 | 0 | 50 |
| warm | 2 | 16568 | 14784 | 0 | 100 |
| warm | 4 | 31672 | 29200 | 0 | 200 |
| warm | 8 | 61896 | 58016 | 0 | 400 |
| warm blockwrites | 1 | 19768 | 10140 | 0 | 48 |
| warm blockwrites | 2 | 37112 | 20232 | 0 | 96 |
| warm blockwrites | 4 | 71848 | 40416 | 0 | 192 |
| warm blockwrites | 8 | 141288 | 80784 | 0 | 384 |
| loadpdi | 1 | 50424 | 7584 | 0 | 100 |
| loadpdi | 2 | 95016 | 14784 | 0 | 200 |
| loadpdi | 4 | 184264 | 29200 | 0 | 400 |
| loadpdi | 8 | 362728 | 58016 | 0 | 800 |
| write32 | 1 | 26104 | 12204 | 0 | 96 |
| write32 | 2 | 50600 | 24392 | 0 | 192 |
| write32 | 4 | 99592 | 48768 | 0 | 384 |
| write32 | 8 | 197592 | 97520 | 0 | 768 |
| ctrlpkt | 1 | 43520 | 15820 | 534 | 96 |
| ctrlpkt | 2 | 73568 | 30380 | 1060 | 192 |
| ctrlpkt | 4 | 133744 | 59500 | 2112 | 384 |
| ctrlpkt | 8 | 254080 | 117740 | 4216 | 768 |
| ctrlpkt parallel | 1 | 36080 | 12324 | 534 | 96 |
| ctrlpkt parallel | 2 | 58384 | 23224 | 1060 | 192 |
| ctrlpkt parallel | 4 | 102976 | 45024 | 2112 | 384 |
| ctrlpkt parallel | 8 | 192224 | 88624 | 4216 | 768 |

`overlay_bytes`/`payload_bytes`/`bds` all scale linearly in `COLS` for every arm (independent
column pipelines add a fixed per-column slice); `loadpdi` has the smallest per-config payload
(raw PDI only) and `ctrlpkt` serial the largest (control-packet framing on top of the same
data), with `ctrlpkt` parallel cutting serial `ctrlpkt`'s payload by ~20-25% via its 1-BD/tile
consolidation, matching the `parallel-ctrlpkt-columns` device finding.

### COLS axis, SHIM=2 (`TWO_INPUTS=1`, `ROWS=4 NUM=2`)

Re-collected in full for Task 14 (all six arms, `COLS` 1/2/4/8) under the broadcast topology
(Task 13, `e1189a8`). The earlier COLS<=4 numbers (collected pre-rework, under the
`.split()`-heavy topology) are superseded and no longer shown -- the topology change shifted
every metric, not just added a COLS=8 row, so the whole table below was regenerated rather than
appended to.

| arm | COLS | overlay_bytes | payload_bytes | ctrlpkt | bds |
|---|---|---|---|---|---|
| warm | 1 | 9416 | 7840 | 0 | 43 |
| warm | 2 | 17400 | 15312 | 0 | 86 |
| warm | 4 | 33304 | 30224 | 0 | 172 |
| warm | 8 | 65160 | 60064 | 0 | 344 |
| warm blockwrites | 1 | 20488 | 10576 | 0 | 40 |
| warm blockwrites | 2 | 38584 | 21104 | 0 | 80 |
| warm blockwrites | 4 | 74744 | 42160 | 0 | 160 |
| warm blockwrites | 8 | 147096 | 84272 | 0 | 320 |
| loadpdi | 1 | 52584 | 7840 | 0 | 86 |
| loadpdi | 2 | 99384 | 15312 | 0 | 172 |
| loadpdi | 4 | 192840 | 30224 | 0 | 344 |
| loadpdi | 8 | 379896 | 60064 | 0 | 688 |
| write32 | 1 | 26664 | 12456 | 0 | 80 |
| write32 | 2 | 51720 | 24896 | 0 | 160 |
| write32 | 4 | 101848 | 49776 | 0 | 320 |
| write32 | 8 | 202136 | 99536 | 0 | 640 |
| ctrlpkt | 1 | 45584 | 16704 | 574 | 88 |
| ctrlpkt | 2 | 77488 | 32148 | 1140 | 176 |
| ctrlpkt | 4 | 141312 | 63036 | 2272 | 352 |
| ctrlpkt | 8 | 268992 | 124812 | 4536 | 704 |
| ctrlpkt parallel | 1 | 37936 | 13208 | 574 | 88 |
| ctrlpkt parallel | 2 | 62048 | 24992 | 1140 | 176 |
| ctrlpkt parallel | 4 | 110304 | 48560 | 2272 | 352 |
| ctrlpkt parallel | 8 | 206880 | 95696 | 4536 | 704 |

Same linear-in-`COLS` trend and arm ordering as SHIM=1, and every arm now builds cleanly through
the full `COLS=8` (the split-topology MemTile-DMA-budget cap that stopped this table at `COLS=4`
was removed by the broadcast rework). `overlay_bytes`/`payload_bytes` are only ~1.02-1.08x larger
than the matching SHIM=1/COLS point (the two broadcast legs' extra per-column buffer/framing) --
a much smaller margin than the pre-rework split topology's ~1.3-1.4x. `bds` is actually *lower*
than the matching SHIM=1 point at every COLS (e.g. ctrlpkt: 704 vs 768 at COLS=8): the reworked
two-input path broadcasts both legs (one memtile MM2S/leg, `ROWS` cores fan out via the
switchbox), while the single-input path (`TWO_INPUTS=0`, untouched by Task 13) still `.split()`s
its one ingress leg into `ROWS` per-core descriptors, so two broadcast legs end up issuing fewer
total DMA descriptors than the one split leg.

### ROWS axis (`TWO_INPUTS=0`, `COLS=4 NUM=2`)

| arm | ROWS | overlay_bytes | payload_bytes | ctrlpkt | bds |
|---|---|---|---|---|---|
| warm | 1 | 10424 | 7952 | 0 | 56 |
| warm | 2 | 17336 | 14864 | 0 | 104 |
| warm | 3 | 24376 | 21904 | 0 | 152 |
| warm | 4 | 31672 | 29200 | 0 | 200 |
| warm blockwrites | 1 | 21992 | 11808 | 0 | 48 |
| warm blockwrites | 2 | 38056 | 20960 | 0 | 96 |
| warm blockwrites | 3 | 54632 | 30496 | 0 | 144 |
| warm blockwrites | 4 | 71848 | 40416 | 0 | 192 |
| loadpdi | 1 | 56776 | 7952 | 0 | 112 |
| loadpdi | 2 | 98248 | 14864 | 0 | 208 |
| loadpdi | 3 | 140488 | 21904 | 0 | 304 |
| loadpdi | 4 | 184264 | 29200 | 0 | 400 |
| write32 | 1 | 30472 | 14208 | 0 | 96 |
| write32 | 2 | 51976 | 24960 | 0 | 192 |
| write32 | 3 | 75016 | 36480 | 0 | 288 |
| write32 | 4 | 99592 | 48768 | 0 | 384 |
| ctrlpkt | 1 | 53488 | 20476 | 564 | 96 |
| ctrlpkt | 2 | 79472 | 33100 | 1048 | 192 |
| ctrlpkt | 3 | 106224 | 46108 | 1564 | 288 |
| ctrlpkt | 4 | 133744 | 59500 | 2112 | 384 |
| ctrlpkt parallel | 1 | 42704 | 15504 | 564 | 96 |
| ctrlpkt parallel | 2 | 62032 | 24960 | 1048 | 192 |
| ctrlpkt parallel | 3 | 82112 | 34800 | 1564 | 288 |
| ctrlpkt parallel | 4 | 102976 | 45024 | 2112 | 384 |

Also linear in `ROWS` for every arm (each added core contributes a fixed BD/payload
increment); the same arm ordering (`loadpdi` smallest, `ctrlpkt` serial largest, `ctrlpkt`
parallel below serial) holds across the `ROWS` axis exactly as it did across `COLS`.

### PAD axis (`TWO_INPUTS=0`, `ROWS=4 COLS=4 NUM=2`)

| arm | PAD | overlay_bytes | payload_bytes | ctrlpkt | bds |
|---|---|---|---|---|---|
| warm | 0 | 31672 | 29200 | 0 | 200 |
| warm | 1000 | 95928 | 93456 | 0 | 200 |
| warm | 2000 | 159928 | 157456 | 0 | 200 |
| warm | 4000 | 287928 | 285456 | 0 | 200 |
| warm | 8000 | 543928 | 541456 | 0 | 200 |
| warm | 16000 | 1055928 | 1053456 | 0 | 200 |
| warm blockwrites | 0 | 71848 | 40416 | 0 | 192 |
| warm blockwrites | 1000 | 200360 | 104672 | 0 | 192 |
| warm blockwrites | 2000 | 328360 | 168672 | 0 | 192 |
| warm blockwrites | 4000 | 584360 | 296672 | 0 | 192 |
| warm blockwrites | 8000 | 1096360 | 552672 | 0 | 192 |
| warm blockwrites | 16000 | 2120360 | 1064672 | 0 | 192 |
| loadpdi | 0 | 184264 | 29200 | 0 | 400 |
| loadpdi | 1000 | 569800 | 93456 | 0 | 400 |
| loadpdi | 2000 | 953800 | 157456 | 0 | 400 |
| loadpdi | 4000 | 1721800 | 285456 | 0 | 400 |
| loadpdi | 8000 | 3257800 | 541456 | 0 | 400 |
| loadpdi | 16000 | 6329800 | 1053456 | 0 | 400 |
| write32 | 0 | 99592 | 48768 | 0 | 384 |
| write32 | 1000 | 228104 | 113024 | 0 | 384 |
| write32 | 2000 | 356104 | 177024 | 0 | 384 |
| write32 | 4000 | 612104 | 305024 | 0 | 384 |
| write32 | 8000 | 1124104 | 561024 | 0 | 384 |
| write32 | 16000 | 2148104 | 1073024 | 0 | 384 |
| ctrlpkt | 0 | 133744 | 59500 | 2112 | 384 |
| ctrlpkt | 1000 | 331440 | 158124 | 6112 | 384 |
| ctrlpkt | 2000 | 523440 | 254124 | 10112 | 384 |
| ctrlpkt | 4000 | 907440 | 446124 | 18112 | 384 |
| ctrlpkt | 8000 | 1675440 | 830124 | 34112 | 384 |
| ctrlpkt | 16000 | 3211440 | 1598124 | 66112 | 384 |
| ctrlpkt parallel | 0 | 102976 | 45024 | 2112 | 384 |
| ctrlpkt parallel | 1000 | 294976 | 141024 | 6112 | 384 |
| ctrlpkt parallel | 2000 | 486976 | 237024 | 10112 | 384 |
| ctrlpkt parallel | 4000 | 870976 | 429024 | 18112 | 384 |
| ctrlpkt parallel | 8000 | 1638976 | 813024 | 34112 | 384 |
| ctrlpkt parallel | 16000 | 3174976 | 1581024 | 66112 | 384 |

`bds` stays constant across `PAD` for every arm (padding is init data, not a new DMA
descriptor), while `overlay_bytes`/`payload_bytes` grow ~linearly with `PAD` and `ctrlpkt`
count grows with it too (more elements need more control-packet writes to deliver them) --
generalizing Task 6's ctrlpkt/loadpdi-only pad-axis finding to all six arms and confirming
`dense<0>` padding is never RLE-compressed away regardless of delivery mechanism.

## Phase 2 device latency (scaling)

On-device median reconfiguration latency (`lat_med_us`, us/switch), Strix (NPU2). Union arms at
`NUM=16`; whole-context arms (`warm`/`blockwrites`/`cold`) at `NUM=8` (per-switch latency is
NUM-invariant). `WARMUP=1 ITERS=6` within-run CI; every point verified `result=PASS` (126/126).
The `ROWS` sweep here is at **`COLS=8`** (full array width), unlike the `COLS=4` offline-size
table above. Builds were fanned out in parallel (one `build_<qual>/` per point via the
`BUILDDIR` knob), device runs serialized.

### COLS axis, SHIM=1 (`ROWS=4 TWO_INPUTS=0`) -- us/switch
| arm | 1x4 | 2x4 | 4x4 | 8x4 |
|---|--:|--:|--:|--:|
| loadpdi | 381 | 640 | 1508 | 2224 |
| write32 | 105 | 140 | 202 | 328 |
| ctrlpkt | 182 | 270 | 457 | 822 |
| ctrlpkt parallel | 82 | 73 | 98 | 119 |
| warm | 409 | 705 | 1422 | 2424 |
| blockwrites | 216 | 250 | 290 | 398 |
| cold | 78684 | 75286 | 78749 | 79804 |

### COLS axis, SHIM=2 (`ROWS=4 TWO_INPUTS=1`) -- us/switch
| arm | 1x4 | 2x4 | 4x4 | 8x4 |
|---|--:|--:|--:|--:|
| loadpdi | 370 | 622 | 1205 | 2428 |
| write32 | 106 | 141 | 211 | 337 |
| ctrlpkt | 176 | 268 | 451 | 837 |
| ctrlpkt parallel | 66 | 73 | 98 | 128 |
| warm | 406 | 659 | 1368 | 2172 |
| blockwrites | 210 | 244 | 309 | 413 |
| cold | 76430 | 77371 | 75994 | 80473 |

### ROWS axis (`COLS=8 TWO_INPUTS=0`) -- us/switch
| arm | 1x8 | 2x8 | 3x8 | 4x8 |
|---|--:|--:|--:|--:|
| loadpdi | 689 | 1238 | 1983 | 2513 |
| write32 | 143 | 206 | 259 | 320 |
| ctrlpkt | 393 | 540 | 676 | 815 |
| ctrlpkt parallel | 105 | 112 | 116 | 119 |
| warm | 778 | 1477 | 1925 | 2494 |
| blockwrites | 256 | 300 | 343 | 392 |
| cold | 76358 | 77704 | 76435 | 77449 |

### PAD axis (`ROWS=4 COLS=4 TWO_INPUTS=0`) -- us/switch
| arm | 0 | 1000 | 2000 | 4000 | 8000 | 16000 |
|---|--:|--:|--:|--:|--:|--:|
| loadpdi | 1162 | 1196 | 1207 | 1239 | 1297 | 1403 |
| write32 | 201 | 271 | 344 | 492 | 782 | 1653 |
| ctrlpkt | 453 | 496 | 531 | 580 | 698 | 894 |
| ctrlpkt parallel | 96 | 99 | 105 | 123 | 153 | 216 |
| warm | 1285 | 1226 | 1536 | 1273 | 1332 | 1441 |
| blockwrites | 260 | 371 | 448 | 578 | 862 | 1731 |
| cold | 79604 | 78437 | 79522 | 76567 | 79404 | 80222 |

Reads: `cold` is the whole-context ceiling (~76-80 ms/switch, flat vs geometry/payload -- dominated
by `hw_context` create/destroy), ~670x slower than `ctrlpkt` parallel at the full 8x4 array.
`ctrlpkt` parallel stays flat with both width (73-128 us) and depth (105-119 us) and scales best
with payload; `write32` is the fastest serial method; `loadpdi`/`warm` (full reload / resident
whole-context) track together as the reload baselines.

## Scope note

All four axis/SHIM combinations prioritized by the collection plan were completed: `COLS` at
SHIM=1 and SHIM=2 (all six arms), `ROWS` at SHIM=1 (all six arms), `PAD` at SHIM=1 (all six
arms) -- 24 sweeps, no gaps. `ROWS`/`PAD` were deliberately not repeated at SHIM=2 (see
"Sweep axes" above). Device-latency sweeps (Phase 2) are recorded in "Phase 2 device latency"
above: all four axes across seven arms (incl. `cold`), `ROWS` at `COLS=8`, 126/126 PASS.

## Control multicast on pure reconfiguration (2026-09-25, npu2, 8x4)

`CTRL_MCAST=off|column|span` (ctrlpkt only, default `off`) passes `--ctrlpkt-multicast=<mode>`, the rung 19 knob.
`off` passes nothing, so an `off` build's aiecc command is the one from before the knob: three `make -n run` texts
(ctrlpkt `PARALLEL=0`, ctrlpkt `PARALLEL=1`, write32) are byte-identical, and a rebuild of an existing ctrlpkt
build is identical under `artifact_diff.py`. The mode is in the artifact name (`_mcast`, `_mcast_span`), so a mode
change is a new target. `SAMPLES=<path>` reaches the host as `--samples`, and `campaign.py` runs rung 18 arms.
`PARALLEL=0` passes `--ctrlpkt-parallel-shims=false` (serial); the `PARALLEL=0` artifacts carry `_ser`. Until
2026-09-26 they carried `_par`; the rename changed file names only (`artifact_diff.py --map _n16_par=_n16_ser`, 6/6
identical), and dirs built before it keep the old names. `run_campaign.sh` pipes no device command (validate and
every `make run` go to files) and passes `-j` as `AIECC_JOBS`, so `MERGE_ENABLE`, `SORT` and the `PROBE_*` flags
still reach aiecc; it was checked with a stub `xrt-smi`, not run on the device.

Six arms at the full array with trivial compute (`out = in + 11*i`), eight configurations cycled:

```sh
make BUILDDIR=pr_<mode>_ps<p> COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=<mode> PARALLEL=<p> all
```

**Offline gates and structure.** All six build; `deliver.py` PASS (0 problems), `reach.py` PASS (560 / 640 / 570
flows for off / column / span), `wormhole.py` SAFE (0 findings) on every arm. Maximum packet rules on a port: 3
(off, span), 4 (column). The payload is the same for every configuration of an arm; epochs and BDs are
`sbx_model` on `config_1`:

| mode | bytes / config | serial: epochs = BDs | shim-parallel: epochs / BDs | shim-parallel busiest-shim words per epoch |
|---|---|---|---|---|
| off | 68384 | 287 | 3 / 128 | 1873, 12, 252 |
| column | 39776 (-42%) | 112 | 3 / 112 | 988, 3, 252 |
| span | 31432 (-54%) | 98 | 4 / 98 | 295, 693, 3, 252 |

**Device.** Smoke runs, serial first: all PASS. Campaign `r18`: 30 repetitions x 6 arms, W=20 I=30, 180/180 PASS
on the first run, `xrt-smi validate` 3/3 before and after. Default power mode. The per-invocation statistic is the
median over its 240 per-reconfiguration samples (30 iterations x 8 configurations); the table gives the median over
invocations.

| mode | serial (us) | shim-parallel (us) | serial - shim-parallel, paired (us) |
|---|---|---|---|
| off | 832.0 | 115.4 | 716.8 |
| column | 395.2 | 113.4 | 278.8 |
| span | 324.2 | 104.7 | 217.2 |

| paired contrast | serial (us) [95%] | shim-parallel (us) [95%] |
|---|---|---|
| off - column | **+443.4** [421.5, 457.0], 30+/0- | +3.67 [1.47, 6.54] |
| off - span | **+502.9** [498.8, 514.4] | +9.87 [8.79, 10.66] |

Serial latency per drained transfer (the serial median over `config_1`'s 287 / 112 / 98 epochs): 2.90 us (off),
3.53 us (column), 3.31 us (span).

Under serial delivery multicast removes more than half of the reconfiguration (off - column 443.4 us of 832.0)
(confounded with the tile sort; see the correction below), and the serial arms order by drained transfers
(287 > 112 > 98). Under shim-parallel delivery, where every mode drains 3-4 times, the same multicast saves 3.67 us
(column) and 9.87 us (span) of ~115 us.

**Correction (2026-09-25): the serial contrasts are serial off (unsorted) against serial multicast (sorted).** aiecc
runs `AIESortControlPacketsByTile` only when shim-parallel delivery or multicast is on
(`tools/aiecc/IRTransforms.h:1203`), so serial `off` is the only arm of the six without the tile sort.
- Measured: off - column +443.4 us, off - span +502.9 us (serial, the table above).
- The confound, in transfer counts: serial column and serial span drain as many transfers as their sorted
  shim-parallel builds have BDs (112 = 112, 98 = 98), while serial off drains 287 against the 128 BDs of its sorted
  shim-parallel build. Most of the transfers serial multicast removes are removed by the sort: 287 -> 128, against
  128 -> 112 (column) and 128 -> 98 (span).
- Inferred, not measured: at off's 2.90 us per serial transfer the sort alone accounts for ~460 us
  ((287 - 128) x 2.9), about the whole off - column gap; multicast's own share is ~50 us for column (16 transfers at
  2.9-3.5 us) and ~90-100 us for span (30 transfers). The per-transfer cost differs between arms (2.90 / 3.53 /
  3.31 us), so this split is arithmetic on counts, not a decomposition of the latency.
- The arm that separates them, not built: serial `off` with the tile sort forced (an aiecc knob that does not exist
  yet), timed against serial off and serial column.

## M0: the cost of a drain and of an operation (2026-09-26, npu2, 8x4)

The latency of one drained epoch at a fixed operation count, and of one host operation at a fixed number of epochs
(cleanup spec, "Revision 5", item 7). It explains the measured effect of each kept delivery item and gates nothing.
Rung 17 C=8 carries the same measurement (rung 17 README, "M0 at C=8").

**Two measurement probes, not supported options.** Hidden aiecc flags, ctrlpkt shim-parallel only, reached through
`common/common.mk`:
- `PROBE_WAVES=W` (`--ctrlpkt-probe-enable-waves=W`) delivers the enable phase's column chains in W drained waves of
  consecutive columns. The same pushes and awaits are reordered, so each extra wave adds one drain at an unchanged
  operation count. When W does not divide the number of enabling columns the phase gets fewer than W waves (8 columns:
  W = 5-7 give 4); the arms here use 2, 4 and 8 on 8 columns.
- `PROBE_IDREP=K` (`--ctrlpkt-probe-ctrl-id-repeats=K`) emits every token-issuing push's controller-id `maskwrite32`
  K extra times (same register, same value): host operations at an unchanged number of epochs and unchanged payload.

**Arms.** `COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1`, `CTRL_MCAST=off` and `column`, each at
`PROBE_WAVES` = 1, 2, 4, 8 and `PROBE_IDREP` = 4, 16 (12 arms, `m0_r18_<mode>_{w1,w2,w4,w8,k4,k16}`), plus
`d1_r18_off_ps1` (no probe) for an A/A against `m0_r18_off_w1`.

**Null identity.** At their null settings the probes change nothing: `m0_r18_off_w1` and `m0_r18_column_w1` are
byte-identical to `c0_r18_off_ps1` and `c0_r18_column_ps1` (`artifact_diff.py`).

**What each probe moves, per entry** (TXN decode of `config_1`; 8 enabling columns, 32 token-issuing pushes per
entry). `off` at the null setting: 144 blockwrites, 144 patch ops, 32 maskwrites, 40 writes, 32 syncs, 17096 payload
words.
- W = 2, 4, 8: +1, +3, +7 epochs per entry; the op counts of every kind and the payload are identical.
- K = 4, 16: the epochs and the payload are identical; +K x 32 maskwrites (+128, +512).

The 10 non-null probe arms (20 with rung 17's) pass `sync_sat.py` (GREEN), `deliver.py`, `wormhole.py` (SAFE) and
`reach.py`, and passed on device (single invocations) before the campaign.

**Campaign** `m0r18`: 13 arms x 60 repetitions, seed 1818, arms interleaved in a seeded shuffle per repetition; the
frozen protocol (rung 17 README, "Frozen latency protocol (A0)"): `WARMUP=20 ITERS=30`, q10 per invocation over the
per-reconfiguration samples, paired differences per repetition with a bootstrap 95% interval (`lat_stats.paired`).
Every invocation passed; `xrt-smi validate` 3/3 before and after, 0 kernel lines. Default power mode; the clock was
not pinned.

| mode | per drain, W2 (1 added) | W4 (3 added) | W8 (7 added) | OLS slope (180 pairs) | per maskwrite, K4 (128 added) | K16 (512 added) |
|---|---|---|---|---|---|---|
| off | +3.915 us [+3.381, +4.679], 51+/9- | +1.72 us [+1.563, +2.002], 52+/8- | +2.509 us [+2.396, +2.615], 60+/0- | +2.393 us | +171.6 ns [+161.9, +179.8], 60+/0- | +123.8 ns [+122.5, +125], 60+/0- |
| column | +1.755 us [+1.379, +2.151], 48+/12- | +1.843 us [+1.424, +2.1], 49+/11- | +1.947 us [+1.878, +2.014], 60+/0- | +1.788 us | +142.4 ns [+137.4, +144.7], 60+/0- | +121.6 ns [+120.4, +122.6], 60+/0- |

Each per-drain figure is the paired `wW - w1` difference divided by the drains added; each per-maskwrite figure
the paired `kK - w1` difference divided by the maskwrites added. The OLS slope is fitted through the origin over the
three W arms' paired differences. Levels (median q10): `off` w1/w2/w4/w8 107.98 / 112.39 / 113.48 / 125.88 us,
k4/k16 130.02 / 171.29 us; `column` 104.95 / 106.79 / 111.04 / 118.75 us, 123.21 / 167.62 us. The op arms are
monotone in K on both modes. A/A (`d1_r18_off_ps1` - `m0_r18_off_w1`, identical builds): +0.1855 us [-0.595, +0.98],
31+/29-, contains 0.

**What "a drain" and "an op" are here.**
- **A drain** is an enable-epoch drain *including its un-overlapped chain time*: splitting the enable phase adds one
  host round trip (RT) and exposes the enable chains that no longer overlap the other waves' (Te). So the figure is
  RT + Te, and an **upper bound on what removing one enable epoch saves** (G1): removing the enable epoch saves
  between RT and RT + Te per configuration, depending on how much of the enable chains the config chains hide.
- **An op** is a pre-push controller-id `maskwrite32`. Other host op kinds (pushes, syncs, BD writes) are not
  measured.

**Readings (hypotheses, labelled).**
- Per drain, RT + Te is ~1.8-2.5 us (column ~1.8-1.95, off ~2.4-2.5 by OLS/W8). The `off` - `column` difference
  (~0.6 us on this rung; 4 enable BDs per column against 1) would be the Te share.
- On `off` the W2 per-drain figure is larger than W4's and W8's: the first split may lose the most enable-chain
  overlap, i.e. the cost is nonlinear in W. Not tested.
- Per pre-push maskwrite ~110-125 ns at K16. K4 reads higher on this rung (small-K nonlinearity or a fixed cost);
  reported, not explained.

## G1 on rung 18 (2026-09-26, npu2, 8x4)

`MERGE_ENABLE=1` (aiecc `--ctrlpkt-merge-enable`; rung 19 README, "G1: merge-enable") on the 8x4 arms. The checker
proves all 256 cores on every arm. Serial arms are untouched, and `span` keeps its enable epoch (a cross-column
prefix), so `g1_r18_off_ps1` and `g1_r18_column_ps1` are the two changed builds; every other arm is byte-identical to
its `c0_`. Both pass every offline gate, and all four `g1_` `off`/`column` arms passed on device (rung 19 README).

**What it removes per configuration** (TXN decode of `config_1`, `c0_` -> `g1_`): epochs 3 -> 2; per enabling column
one push (a write), its controller-id `maskwrite32` and its sync, i.e. writes -8, maskwrites -8, syncs -8. Payload
unchanged (17096 words `off`, 9944 `column`). Every one of the 8 configurations drains 3 -> 2 epochs.

**Paired result** (campaign `g1r18`: `d1_` and `g1_` `off`/`column` `ps1`, 60 repetitions, seed 1819, the frozen
protocol, q10 per invocation; `xrt-smi validate` 3/3, 0 kernel lines; default power mode, clock not pinned):

| mode | `d1_` level (us) | `g1_` level (us) | `g1_` - `d1_` (us) [95%], sign |
|---|---|---|---|
| off | 109.09 | 104.99 | **-3.480** [-4.060, -2.715], 11+/49- |
| column | 105.28 | 94.69 | **-10.989** [-11.380, -9.830], 1+/59- (~10%) |

**M0 reading (a model, not a measurement).** Per configuration G1 removes one enable-epoch drain, worth between RT
and RT + Te. Splitting each mode's upper-end drain figure (~1.8-1.95 us `column`, ~2.4-2.5 us `off`) with
Te ~0.2 us per enable BD (the ~0.6 us `off` - `column` per-drain difference over 3 extra enable BDs per column,
`off` 4 against `column` 1) gives a per-mode [RT, RT + Te]; plus 8 maskwrites at ~0.12 us (~1.0 us): `off` roughly
[2.6, 3.5] us, `column` roughly [2.6, 2.9] us in all. The removed pushes' and syncs' own issue cost is not
separately measured.
- `off` matches (-3.5 us, its own upper end).
- `column`'s -11.0 us exceeds the reading about 4x (vs column's ~2.9 us). **Hypothesis, untested:** under column
  multicast the columns' config chains are unequal (the shared prefix against a per-column residual), so the saving's
  `max Tc + max Te - max(Tc + Te)` term is nonzero: the merged enables of the columns that finish early overlap the
  later columns' configuration. **Refuted** by the sweeps below: `off` at `ROWS=2`, which has no multicast and
  equal chains, saves the most.

## G1 saving against fan-out and payload (2026-09-26, npu2)

Two paired campaigns asked why G1 saves ~11 us on `column` at `ROWS=4` against ~3.5 us on `off`. Builds are
`fx_r18_R<rows>_<mode>_<d1|g1>` (`COLS=8 NUM=8 PAD=0`) and `fp_r18_P<pad>_<d1|g1>` (`off`, `COLS=8 ROWS=1 NUM=8`).
`MERGE_ENABLE=1` is the only difference within a pair, and every configuration removes the same ops (writes -8,
maskwrites -8, syncs -8, one epoch). Every arm passed `sync_sat.py`, `deliver.py`, `wormhole.py`, `reach.py`, the G1
order check (bad=0), and a device run. The `fx_r18_R4_*` TXNs are byte-identical to the `d1_`/`g1_` campaign builds
(32/32). Campaigns: `fxr18` (12 arms, 60 reps, seed 1826) and `fpr18` (24 arms, 40 reps, seed 1827), interleaved,
frozen protocol, q10 per invocation, with the per-invocation median as a secondary reading; `xrt-smi validate` 3/3
before and after, 0 kernel lines; default power mode.

**Fan-out** (`fxr18`; lane = the longest per-column control lane, words):

| ROWS | lane `off` / `column` | saving `off`, q10 [95%] | saving `column`, q10 [95%] | saving by median, `off` / `column` |
|---|---|---|---|---|
| 1 | 559 / 559 | -4.72 [-5.19, -4.04] | -5.26 [-6.34, -4.89] | -4.7 / -6.4 |
| 2 | 1061 / 763 | -13.79 [-14.27, -12.69] | -9.83 [-13.04, -9.00] | -13.0 / -12.7 |
| 4 | 2137 / 1243 | -3.76 [-4.78, -2.87] | -10.40 [-11.53, -7.00] | -4.6 / -8.8 |

`ROWS=4` reproduces `g1r18`. `ROWS=1` is the control (`column` and `off` send the same words), and it saves about 5 us
in both modes. By median, `ROWS=2` saves ~13 us in both modes; the q10 gap there comes from `column` d1's lower mode
crossing the 10th percentile. Only `ROWS=4` separates the modes. Multicast's own gain (`column` - `off`) is -3.1 us
without G1 and -8.4 us with it at `ROWS=4`, and zero within noise at `ROWS=1` and 2.

**Payload at a fixed topology** (`fpr18`, one core per column):

| PAD | lane | d1 / g1 q10 (us) | saving q10 [95%] | saving by median [95%] |
|---|---|---|---|---|
| 0 | 559 | 87.4 / 82.1 | -5.23 [-6.74, -4.51] | -5.37 [-6.50, -4.87] |
| 100 | 709 | 88.5 / 82.8 | -5.53 [-7.01, -4.64] | -5.80 [-6.86, -5.03] |
| 200 | 859 | 88.8 / 83.6 | -5.23 [-5.96, -4.76] | -5.85 [-6.71, -5.47] |
| 300 | 1009 | 87.6 / 82.6 | -4.77 [-5.99, -3.58] | -5.27 [-6.91, -4.05] |
| 400 | 1159 | 88.3 / 82.7 | -5.56 [-6.70, -5.24] | -5.78 [-6.45, -4.95] |
| 600 | 1459 | 89.0 / 83.8 | -4.97 [-5.64, -4.14] | -4.94 [-5.81, -3.19] |
| 800 | 1759 | 88.4 / 82.9 | -5.40 [-6.04, -4.13] | -5.23 [-6.51, -4.14] |
| 1200 | 2359 | 88.4 / 82.8 | -5.53 [-6.15, -4.91] | -5.49 [-6.06, -4.21] |
| 1600 | 2959 | 90.5 / 83.2 | -7.28 [-8.39, -6.52] | -8.47 [-10.15, -6.52] |
| 2400 | 4159 | 95.2 / 90.1 | -3.47 [-5.01, -1.15] | -2.79 [-4.23, -0.97] |
| 3200 | 5359 | 108.5 / 93.8 | -13.27 [-16.26, -11.53] | -14.73 [-15.86, -14.39] |
| 4800 | 7759 | 108.6 / 97.0 | -10.06 [-13.91, -6.22] | -12.05 [-12.79, -11.34] |

**What the sweeps establish.**
- **G1's own cost is constant: about 5.3 us per configuration.** It holds from 559 to 2359 lane words at a fixed
  topology, and at `ROWS=1` in both modes. That is about the M0 reading of what G1 removes (one drain, ~2.4 us, plus
  24 host ops at ~0.12 us each), about 6% of the ~88 us entry.
- **Up to ~2400 lane words, the latency doesn't track payload.** d1 stays at 87-89 us from 559 to 2359 words, so
  control transfer is off the host-visible critical path in that range.
- **The large readings come from a step penalty, not from multicast.** Latency steps by ~10-20 us between ~3000 and
  ~5400 lane words, then stays flat: P3200 and P4800 read the same although P4800 carries 2400 more words per lane.
  The step also appears with more cores per column (`ROWS=2`, and `ROWS=4` `column`). Wherever it appears, the G1
  arm pays less of it, which gives savings of 8-15 us. The op structure (BDs, pushes, awaits) is identical across
  the step, and each arm's whole sample distribution (about 20 us wide) shifts as a unit rather than splitting into
  two levels.
- **Not attributed:** the source of the step, and why removing the enable drain avoids part of it. Candidates
  include a firmware slow path for long waits, a host-memory or IOMMU effect on the payload or instruction buffer,
  and a data-phase interaction. Host-side dispatch timing cannot separate these; device-side timestamps (trace)
  could.

**Trace attempt (stopped).** IRON's `Program.enable_trace` on one configuration (`config_2`, core trace on all 8
cores, PAD=3200) folds cleanly under `--reconfig-method=ctrlpkt`: 54 extra writes, one trace BD and one push. But the
fold prepends delivery to the design's runtime sequence, so the trace setup and its start broadcast run after the
config and enable drains. The trace would see only the data phase, not the window G1 changes. Seeing delivery needs
trace setup hoisted ahead of the delivery epochs (or made resident in the overlay), a per-entry trace buffer in the
host, and a `sync_sat.py` model of the unawaited trace push. Not built; nothing was run on device.

## Tile sort under serial delivery (K1, 2026-09-26)

`--ctrlpkt-sort-tiles=auto|on` (ctrlpkt only, default `auto`) widens `AIESortControlPacketsByTile`'s gate
(`tools/aiecc/IRTransforms.h:1210`) to serial delivery: `auto` keeps today's rule (the sort runs under
shim-parallel delivery or multicast only), `on` runs it under serial delivery too. `make SORT=on` reaches it
through `common.mk`; on rung 18 only the ctrlpkt serial `off` arm is tagged `_sort` (every other ctrlpkt arm
already sorts), so `k1_r18_off_ps0_sort` is the one new build, compared against `d1_r18_off_ps0`.

**Identity.** `auto` changes nothing it did not already change: FK1, 76/76 (`p1b_` against `d1_`). `on` on the
five arms that already sort (`off_ps1`, `column`/`span` `ps0`/`ps1`) is byte-identical to their `d1_`: FK1b, 5/5.

**The sorted serial arm, offline** (`k1_r18_off_ps0_sort`, `config_1`/`config_2`): 128 transfers, 128 epochs, 128
ctrl_awaits, 128 crit_awaits, 32 enable_epochs, 68384 ctrl bytes. This is "Correction (2026-09-25)"'s inferred
287 -> 128 (unsorted serial's transfer count against its sorted shim-parallel sibling's BD count), now a same-arm
pair: `arm_counts.py --vs` against `d1_r18_off_ps0` (sorted minus unsorted, `config_1`) gives writes, blockwrites,
maskwrites, syncs, patch ops, pushes, bd_writes, ctrl_awaits, crit_awaits, transfers and epochs all -159;
cp_write_bytes -6360; payload bytes unchanged (0). The sort moves BD writes one for one with awaits; it does not
touch the bytes it reorders.

**Payload equality with the shim-parallel build.** Every one of the sorted serial arm's 8 configurations'
`.ctrlpkt.bin` is byte-identical to the corresponding `d1_r18_off_ps1` (shim-parallel) config: 8/8. Sorted serial
ships the same payload, reordered, that shim-parallel ships; unsorted serial does not (the K1 lit test's `not
cmp`).

**Rung 19 cross-check.** `k1_r19_c2_off_ps0_n1` (`COLS=2 NUM=1 CTRL_MCAST=off PARALLEL_SHIMS=0 SORT=on`):
`config_1` transfers = 23, equal to `d1_r19_c2_off_ps1`'s.

**Gates.** `sync_sat.py` GREEN and `deliver.py`/`wormhole.py`/`reach.py` clean on `k1_r18_off_ps0_sort`,
`p1b_r18_off_ps0` (the unsorted health control, byte-identical to `d1_` and dispatched alongside it) and
`k1_r19_c2_off_ps0_n1`.

**Device.** The rung 19 one-entry arm (`k1_r19_c2_off_ps0_n1`) ran first and PASSED -- the change's first run,
since rung 18's host has no single-entry mode. The batch then ran `p1b_r18_off_ps0` (unsorted health control) and
`k1_r18_off_ps0_sort` (sorted), both PASS: single `WARMUP=1 ITERS=6` invocations, not a campaign, medians 854 us
and 455 us respectively -- reported as PASS-with-medians, not as a measured speedup. `xrt-smi validate` 3/3
before and after, no new amdxdna/TDR/timeout kernel line.

**Closes the confound.** "Correction (2026-09-25)" above named the missing arm: serial `off` with the tile sort
forced, "an aiecc knob that does not exist yet". `k1_r18_off_ps0_sort` is that arm, now built, identity-checked,
gated and PASS on device, so the sort's share of the serial off - column / off - span gap has a matched-sort arm
to read against rather than resting on the correction's inferred 287 -> 128 split.

**Matched-sort map.** For the paper's serial/shim-parallel x off/column contrasts, the build that sorts every
arm in the pair:

| delivery | multicast off | multicast column |
|---|---|---|
| serial | `SORT=on PARALLEL=0 CTRL_MCAST=off` | `PARALLEL=0 CTRL_MCAST=column` (multicast arms already sort) |
| shim-parallel | `PARALLEL=1` | `PARALLEL=1` |

Shim-parallel sorts under either multicast setting without `SORT`; only the serial `off` cell needs it.

## ctrlpkt floor instrument (claim #18, 2026-09-26, npu2, 8x4)

`DATA=1` (ctrlpkt only; any other `METHOD` is refused) passes `--data-only-entries`, which splits every
configuration entry `main:config_<i>` into `main:config_<i>_cfg` (the config and enable epochs), `_data` (the data
movement alone) and `_clr` (the teardown), beside the unchanged plain entries; the artifact carries `_data`.
`DATA_ENTRY=1` makes the host time only `main:config_<i>_data`, dispatching `_cfg` before it and `_clr` after it
untimed, and checks the output once per configuration as before; `DATA_ENTRY=0` on the same ELF times the plain
entry. Default builds are unchanged: rebuilt, the six arms are identical to their earlier builds (`artifact_diff.py
--map _n16_par=_n16_ser`, 6/6) and the host command is unchanged (6/6). A floor build has 32 runtime entries, and its
plain `config_1..8` TXN and payload are identical to the default build's (8/8, both schedules), so `DATA_ENTRY=0` on
the floor ELF times the default arm. `sync_sat.py` is GREEN on the 24 part entries and on the 8 plain ones, and
`deliver.py`, `wormhole.py` and `reach.py` pass, on both schedules. On device every arm passes; as single
invocations, not a campaign, the data-only entry reads 61 us (serial) and 86 us (shim-parallel) against 866 us and
120 us for the full entry.

This is the ctrlpkt data-path floor only. Per-method floors (warm, blockwrites, write32: the same dispatch with a null
reconfiguration) are not built, so floor-subtracted ratios against warm and blockwrites cannot be computed from this
rung yet.

## Split-await probe (paper T4, 2026-09-26, npu2, 8x4)

`PROBE_SPLIT=k` (aiecc `--ctrlpkt-probe-split-await=k`, a measurement probe, not a supported option; `0` and `1`
add no flag) cuts every phase's column chains (config, enable, teardown) into `min(k, n)` awaited sub-chains, `n`
being that column's BDs in the phase, at BD boundaries: the payload is unchanged and every BD is still one tile's
packet. Sub-chain `j` of every column is pushed together and awaited before `j+1`, so the lanes stay parallel. A
cross-column prefix phase is not split; with merge-enable the merged enables ride the config phase's last
sub-chain; with the enable-waves probe the waves are outer and the split inner. Default builds are unchanged (every
arm identical, 76/76), a merge-only build is identical to its G1 build, and `s2`/`s4`/`s8` differ from the default
only in the eight configurations' instruction binaries.

On `config_1` (`arm_counts.py`; every entry of every build checked against the formula, total awaits
`sum_p sum_c min(k, n_{p,c})` and epochs `sum_p max_c min(k, n_{p,c})`, BDs per column 6/4/6 in config/enable/teardown):

| build | awaits | epochs = critical-path awaits |
|---|---|---|
| default (`k=1`) | 24 | 3 |
| `s2` | 48 | 6 |
| `s4` | 96 | 12 |
| `s8` (effective k 6/4/6) | 128 | 16 |
| merged `me1` -> `s4me` | 16 -> 64 | 2 -> 8 |

PAD 4000 gives the same counts over its own `k=1` build. **The matched-await pair:** sorted serial (`SORT=on`,
"Tile sort under serial delivery") pays 128 awaits on `config_1`, all on the critical path; `s8` pays the same 128
awaits, 16 on each of the 8 lanes, with 16 on the critical path. The split lever moves pushes and awaits at constant
BD writes (`s8` minus default: queue pushes, controller-id maskwrites and syncs +104 each, CP write bytes +832, BD
writes 0, transfers 0); the sort lever moves BD writes one for one with its awaits. `sync_sat.py`, `deliver.py`,
`wormhole.py` and `reach.py` pass on every dispatched build, and the merged split arm's order check is clean.

On device every build passes (rung 19 one-entry first run, the PAD-4000 serial arm's first run at 8x4, then 11
arms). As single six-iteration medians, not a campaign: default 116 us, `s2` 145, `s4` 172, `s8` 207, `s4me` 149;
PAD 4000 156/180/206/231 us for k=1/2/4/8. For the matched pair, `s8` read 207 us where sorted serial read 455 us in
its own single run: an indication, to be measured paired, not a result.

## V1: one wait per epoch (merged multi-column sync, 2026-09-27, npu2, 8x4)

`PROBE_MSYNC=1` (aiecc `--ctrlpkt-probe-merge-sync=1`, pass option `merge-sync`) replaces each control phase's
per-column awaits with one `aiex.npu.sync` per run of consecutive columns on one shim MM2S channel (`column_num` = the
run's length), then frees the chains' BD ids. `PROBE_MSYNC=2` is a semantics discriminator: the merged sync, then a
redundant single-column sync for every column of the run but its first. Default off is byte-identical: `ms0_` against
the `fx_r18_R4_*_d1` builds, 0 of 16 TXN and payloads differ. `sbx_model.schedule` now closes a chain by a sync on its
queue, single- or multi-column, as well as by its await, so `deliver.py`, `wormhole.py` and `arm_counts.py` read
merged syncs.

**Semantics (device).** `ms1_r18_off` passes. `ms2_r18_off` times out (48 timeouts, 56 driver TDR reports, validate
3/3 after). So a sync with `column_num = 8` consumed one completion token from each of the 8 columns; the
discriminator's redundant syncs found none. This holds for the only case the compiler emits: every covered column has
exactly one outstanding token on that channel, since a phase pushes one chain per column and the previous phase is
closed. That is the semantics `sync_sat.py` assumed. `ms2` is RED in `sync_sat.py`, `deliver.py` and `wormhole.py`,
as designed; it ran on purpose.

**Scope.** Every shim-parallel arm of rungs 17-20 (38 builds, `v1_`): all four gates GREEN (152/152). On device, 71/71
PASS: rungs 17-19, and all 12 rung 20 classes on each of `off`, `column` and `span`. Per configuration, rung 18 `off`
goes from 32 to 11 syncs (3 control plus 8 data).

**Paired result** (`v1r18b`, 8 arms, 60 reps, seed 1829, frozen protocol; validate 3/3, 0 kernel lines):

| mode | V1 alone, q10 [95%] | V1 on G1, q10 [95%] | G1 alone, q10 [95%] |
|---|---|---|---|
| off | -0.43 [-0.88, +0.35] | +0.74 [+0.21, +1.25] | -7.54 [-8.05, -5.24] |
| column | -0.75 [-1.16, -0.30] | +0.09 [-0.52, +1.19] | -6.17 [-9.13, -5.24] |

**Reading.** Merging 21 syncs per configuration has no latency effect. The cost of a drain is one round trip to the
slowest chain's completion, not a per-column wait, which is consistent with M0's per-drain cost. V1 stays a probe.
(G1 here reads -7.5/-6.2 us against -3.5/-11.0 in `g1r18`: the configuration-dependent step of "G1 saving against
fan-out and payload" again.)

## S2: span's post-prefix epoch merged (2026-09-27, npu2)

The drain merge pushes span's dependent rest chains with the first prefix batch. It was measured here as the probe
`PROBE_S2=1` (then aiecc `--ctrlpkt-probe-merge-post-prefix`, pass option `merge-post-prefix`). It is now the default
under `--reconfig-method=ctrlpkt` (pass option `drain-merge`, default true): `PROBE_S2=1` is a no-op kept for old build
recipes, and `NO_DRAIN_MERGE=1` (aiecc `--ctrlpkt-no-drain-merge`) keeps every drain, which reproduces the S2-off
builds below. The compiler merges a phase only if no rest chain writes an address that a prefix reaching the same tile
writes (the prefix's multicast group members). Otherwise the phase keeps its epoch, with a remark. Per configuration,
epochs go from 4 to 3. The measurements below are of the probe, before it became the default.

**Offline gate.**
- **`deps.py` (new, spec S2 step 1).** An order-aware resource-dependency check: an edge from each (switchbox, arbiter)
  to the next on the same branch, over the control worms and completion-token legs of one epoch; a cycle must come
  from two or more worms. Its FS2 plants pass: an opposite-order pair and a three-worm rotation are cyclic, a
  same-direction climb is acyclic. It is acyclic on every merged epoch. For S2 arms it replaces the order-blind
  `wormhole.py`, which reports shared arbiters regardless of order (red on 10 of 11). Data worms are not in flight
  during configuration epochs, since the host starts data only after the enable epoch.
- **`deliver.py` ORDER is address-aware.** Unordered routes into a tile are a hazard only if their writes overlap, one
  enables the core (`Core_Control` with bit 0 set; the configuration's opening disable is not an enable), or a DMA
  task-queue write meets a BD or lock write on the other route. The tool suite's merge plants (FG1b, the undrained
  prefix, the dropped serial syncs, the wrong-channel sync) stay RED.
- **`sync_sat.py`** (register layer, both landing orders): GREEN on every S2 arm.
- **Rung 20 span.** The unguarded probe was RED (`deliver.py`): the member residual rewrites 4 DMA channel control
  registers and `Core_Control` that the prefix also writes, so the spec's premise ("0 residual addresses appear in the
  prefix") holds on rungs 17-19 but not on rung 20's llama-derived classes. The guard keeps the drain in exactly those
  2 of 13 entries, and the guarded build is GREEN.

**Device.** All 11 shim-parallel span arms (rungs 17, 18, 19, and rung 20's 12 classes) PASS. The guarded rungs 17-19
builds are TXN-identical to the probe builds that passed.

**Paired result** (`s2r`, 60 reps, seed 1830; validate 3/3, 0 kernel lines):

| arm | S2 - default, q10 [95%] | median [95%] |
|---|---|---|
| rung 18 span (8x4) | -3.56 [-5.32, -1.98], 10+/50- | -1.40 [-2.08, -0.64] |
| rung 17 span C=8 | -3.66 [-4.72, -2.65], 10+/50- | -3.36 [-4.09, -2.67] |

About one drain per configuration, which is M0's reading.

## Every mechanism, baseline and refined, in one campaign (2026-09-27, npu2, 8x4)

Ten arms built from one tree (`u_*`), gated, device-checked (10/10), then interleaved in campaign `umech`: 60 reps,
seed 1831, frozen protocol, q10 per invocation (median beside); validate 3/3 before and after, 0 kernel lines.

| mechanism | baseline (us) | refinement | refined (us) | refined - baseline, q10 [95%] |
|---|---|---|---|---|
| serial `off` | 801.84 | K1 (tile sort) | 400.38 | -402.88 [-409.74, -400.81] |
| serial `column` | - | (sorted by construction) | 354.09 | -45.41 against sorted serial `off` |
| shim-parallel `off` | 108.87 | G1 | 107.27 | -2.92 [-3.56, -1.96] |
| shim-parallel `column` | 105.34 | G1 | 100.00 | -6.00 [-10.11, -5.30] |
| shim-parallel `span` | 103.13 | S2 | 100.51 | -4.19 [-6.85, -1.64] |
| blockwrites (whole context) | 357.62 | - | - | - |

Between mechanisms (paired, q10):
- shim-parallel `off` vs sorted serial: **-289.81 us (-72%)**;
- `column` vs `off`: -2.66 at baseline, **-7.95 with G1 on both** (-7.4%);
- serial `column` vs sorted serial `off`: -45.41 (-11%);
- `span`+S2 vs `column`+G1: +0.01 [-1.17, +4.32], equal;
- `column`+G1 vs blockwrites: -257.99 (-72%).

## Where multicast pays: the regime sweep (2026-09-27, npu2, 8x4)

`off` vs `column`, each d1 and G1, at PAD 0-1600 (`rg_P<pad>_<mode>_<d1|g1>`, 24 arms). Gates 96/96, device 24/24.
Campaign `rgr18`: 40 reps, seed 1832; validate 3/3, 0 kernel lines. q10 (us); lane = the busiest lane's words (`off`/`column`).

| PAD | lane | off d1 | off G1 | col d1 | col G1 | column - off, d1 [95%] | column - off, G1 [95%] |
|---|---|---|---|---|---|---|---|
| 0 | 2137/1243 | 108.4 | 105.2 | 104.9 | 97.4 | -3.1 [-3.8, -2.1] | -10.2 [-10.9, -9.5] |
| 100 | 2737/1393 | 112.1 | 106.9 | 105.0 | 99.3 | -5.7 [-7.4, -4.2] | -10.3 [-12.2, -6.4] |
| 200 | 3337/1543 | 112.6 | 108.8 | 105.3 | 102.6 | -7.5 [-7.7, -4.9] | -9.2 [-12.9, -6.5] |
| 400 | 4537/1843 | 114.7 | 109.0 | 104.7 | 99.8 | -10.2 [-10.6, -9.4] | -9.8 [-11.3, -7.7] |
| 800 | 6937/2443 | 118.3 | 114.8 | 105.3 | 102.8 | -11.2 [-14.2, -10.0] | -12.4 [-14.5, -11.3] |
| 1600 | 11737/3643 | 130.1 | 121.9 | 110.1 | 103.8 | -20.4 [-21.0, -19.0] | -18.8 [-20.8, -16.8] |

**Model.** Above a knee, latency grows with the busiest lane at **1.71 us per 1000 words** (`off`+G1 fit,
102.2 + 1.71 w/1000, over 2137-11737 words). Below it, latency is flat, which is why `column` (lanes 1243-3643) barely
moves. So multicast pays in proportion to the lane words it removes above the knee.
- Without G1, it pays nothing at small lanes (-3 us at 2137 words): the enable drain hides the shorter lane.
- With G1, it pays -10 us even at PAD 0.

**Llama prediction from this model alone.** From each configuration's busiest lane (`arm_counts.py` on the llama
builds): `off` has 170,719 words per token above a 2400-word knee (the `fpr18` knee), and `column` has 1782. So the
predicted `column` - `off` is 1.71 x 168,937 / 1000 = **288 us per token**. The measured value, both refined, is **290 us
per token**. With a 2000-2137-word knee the prediction is 368-409 us.

**Span and group selection, bounded.** Under `column`, only 33 llama configurations exceed the knee, all
single-column RMSNorm (2454 words, 99% of the payload on one lane), so no cross-column grouping can shorten them. The
best possible grouping beyond `column`, however chosen, is worth at most 3 us per token (26 us with a 2000-word knee):
under 0.03%. Actual span removes none of those words (span - column = 0).

## Knee vs per-BD: the discriminating arm (2026-09-27, offline; device run pending)

On `rgr18` (ROWS=4), `column` differs from `off` in two ways at once: fewer busiest-lane words and 16 fewer BD writes
per configuration (144 -> 128, with transfers and patches moving with them; pushes, syncs, awaits and epochs equal).
Both a lane-words-above-the-knee term and a per-BD term then fit llama's `column` - `off` (288 vs ~300-460 us per
token; llama `column` removes 772 BDs per token), so that data cannot choose between them. At ROWS=2, within-column
multicast removes lane words and **no BDs** (`fx_r18_R2`: 96/96). So a ROWS=2 PAD sweep varies only the words above
the knee.

Builds `kd_R2_P<pad>_<mode>_g1` (`COLS=8 ROWS=2 NUM=8 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1`, PAD 0/800/1600/3200/4800,
`off`/`column`; 10 arms). On every one of the 8 configurations of every pair, `arm_counts.py` gives identical W, BW,
MW, SYNC, PATCH, pushes, BD writes, control pushes, total and critical-path awaits, transfers and epochs. Only the
lane words and the control bytes differ. Gates 50/50: `sync_sat.py` GREEN, `deliver.py` PASS, `wormhole.py` SAFE,
`reach.py` PASS, G1 order bad=0. PAD 0 reproduces `fx_r18_R2_{off,column}_g1` (33/33 TXN and payload bins
identical), which `fxr18` measured at zero multicast gain within noise.

Predictions, registered before any device run (`config_1` lanes; knee 2400 words, 1.71 us per 1000 words):

| PAD | lane `off` / `column` | words above knee removed | knee model: `column` - `off` (us) | per-BD model (us) |
|---|---|---|---|---|
| 0 | 1061 / 763 | 0 | 0 | 0 |
| 800 | 3461 / 1963 | 1061 | -1.8 | 0 |
| 1600 | 5861 / 3163 | 2698 | -4.6 | 0 |
| 3200 | 10661 / 5563 | 5098 | -8.7 | 0 |
| 4800 | 15461 / 7963 | 7498 | -12.8 | 0 |

- **Reading.** A saving that grows to about -13 us at PAD 4800 supports the knee term. A flat zero supports the
  per-BD term: `column`'s rung 18 and llama gains then come from removed BDs, not from lane words.
- **Caveat.** The unattributed 10-20 us step (~3000-5400 lane words, "G1 saving against fan-out and payload") lies
  inside this sweep for `off` at PAD 800-1600 and for `column` at PAD 1600-3200. Read the PAD 3200 and 4800 pairs,
  where both arms are at or past it, as the primary contrast.
- **Protocol for the device run.** Same as `rgr18`: interleaved, 40 reps, q10 with median beside, `xrt-smi validate`
  before and after.

### Result: campaign `kdr18` (2026-09-27, npu2)

Device check first (`g1_devbatch.sh`, one run per arm, host timeout): 10/10 PASS. Campaign `kdr18`: 10 arms, 40
reps, seed 1833, interleaved, `rgr18` protocol. 400/400 invocations PASS. `xrt-smi validate` 3/3 before and after,
0 kernel lines.

`column` - `off`, paired over the 40 reps (bootstrap 95%). neg/pos is how many reps favour `column`.

| PAD | words above the knee removed | knee prediction | q10 [95%] | neg/pos | median [95%] |
|---|---|---|---|---|---|
| 0 | 0 | 0 | -0.0 [-2.1, +0.4] | 20/20 | -1.0 [-3.9, +0.1] |
| 800 | 1061 | -1.8 | -4.2 [-5.0, -2.3] | 31/9 | -2.0 [-5.4, +0.1] |
| 1600 | 2698 | -4.6 | -8.7 [-11.3, -7.3] | 36/4 | -9.5 [-12.4, -8.4] |
| 3200 | 5098 | -8.7 | -12.7 [-14.4, -9.5] | 40/0 | -10.7 [-11.5, -9.6] |
| 4800 | 7498 | -12.8 | -20.3 [-21.8, -17.9] | 40/0 | -13.6 [-15.1, -11.9] |

Fitting the saving against the words removed above the knee:
- by median, **1.72 us per 1000 words** (intercept -1.7), matching the `rgr18` slope of 1.71;
- by q10, 2.55 (intercept -0.8). The q10 reading is inflated by the unattributed step: `column` q10 falls from
  104.9 us at PAD 3200 to 101.4 us at PAD 4800.

- **The per-BD-only model is refuted.** With no BD, op, await or epoch removed, multicast saves up to 14-20 us, and
  the saving grows with the lane words it removes above the knee.
- **The knee term is established independently of BD count.** Its slope reproduces on a second topology.
- **Still open: rung 18 ROWS=4 at PAD 0.** There `column` saves ~10 us with the merged enable while removing no
  words above the knee, but 16 BDs. The knee does not explain that residual.
- **A per-BD term, if real, does not transfer.** Adding one of ~0.4 us per BD to the knee term would over-predict
  llama (~600 us against the measured 290). So that residual is either specific to ROWS=4 (for example, the step
  or multimodality noted for `ROWS=4 column`) or much smaller per BD than it looks.

### The ROWS=4 PAD-0 residual is mode occupancy, not a shift (2026-09-27, offline, existing samples)

Question: is `column`'s ~10 us (q10) saving at ROWS=4 PAD 0 with G1, which removes 16 BDs and no words above the knee,
the multimodality noted above? Method: per-dispatch samples of `rgr18` (`rg_P0_*_g1`), `fxr18` (`fx_r18_R4_*_g1`) and
`umech` (`u_par_{off,col}_g1`), against the ROWS=2 control pairs (`fx_r18_R2_*_g1`, `kd_R2_P0_*_g1`). The scripts are
workspace `tmp/mm_analyze.py` and `mm_occ.py`, output in `mm_result.txt`.

**Both ROWS=4 arms sit on the same latency levels, about 104 and 113 us.** `column` also has a rare fast level at
~93 us, absent from `off`. What differs is how often each arm lands on each level. It reproduces in all three
campaigns:

| campaign | `off`: fast / low / high | `column`: fast / low / high | level medians fast / low / high, `off` vs `column` (us) |
|---|---|---|---|
| `rgr18` | 0 / 15 / 85% | 11 / 46 / 43% | - / 104.2 / 113.0 vs 93.2 / 103.6 / 113.9 |
| `fxr18` | 0 / 17 / 83% | 11 / 47 / 42% | - / 104.1 / 112.1 vs 93.2 / 103.8 / 113.7 |
| `umech` | 0 / 17 / 82% | 8 / 46 / 45% | - / 104.0 / 113.0 vs 93.0 / 103.3 / 114.0 |

- **Occupancy varies by invocation, not by configuration.** The share of dispatches on the high level ranges
  63-98% per invocation for `off` and 12-75% for `column` (q10-q90). It is flat across configurations 2-8; the first
  configuration of each pass is 60-96% high in both arms.
- **The contrast depends on the statistic, because each statistic picks a level differently.** `column` - `off` on
  `rgr18` is: min -8.5, q10 -10.2, q25 -7.0, median -6.8, mean **-4.6** [-6.2, -1.7]. `fxr18` and `umech` give
  -8.4 / -8.0 by q10 and -4.0 / -4.0 by mean. The mean is the expected-latency effect: about 40% of dispatches move
  down ~9 us, plus the fast level.
- **The ROWS=2 control is also two-level** (~87 and ~101 us), with equal occupancy in both arms. Its contrast is 0
  under every statistic.

**Reading.** The ROWS=4 residual is not a per-BD cost. `column` changes the probability that a dispatch lands on the
faster of two fixed latency levels. It does not move the levels themselves. The expected-latency effect is ~4 us, not
10. The source of the levels, and why `column` at ROWS=4 lowers the high-level share, are not attributed. It may be
the same phenomenon as the 10-20 us step (whole distributions moving between levels), but that is untested.

**Consequences.**
- q10 contrasts on ROWS=4 arms (`rgr18`, `fxr18`, `umech`, `g1r18`) overstate effects that change level occupancy.
  G1's "-11 us on `column`" is one of them.
- The `rgr18` fit slope depends on the statistic: 1.26 us/1000 words by mean, 1.80 by median, 1.70 by q10. `kdr18`
  (ROWS=2) is robust: 1.58 by mean, 1.71 by median. That is the one to cite. The llama prediction scales with the slope
  (1.58 -> 266 us per token; 1.71 -> 288; measured 290).
- For the paper: report the mean or the median, with level occupancy, for any sweep that crosses a level, and never
  q10 alone.

### The step and the levels are one phenomenon: occupancy of discrete latency levels (2026-09-27, offline)

Question: are the ROWS=4 levels (~104/113 us) the same thing as the 10-20 us payload step? Existing per-dispatch
samples were used, configurations 2-8 only (configuration 1 sits high in every arm): `fpr18` (ROWS=1 `off`, PAD 0-4800,
d1/G1), `kdr18` (ROWS=2) and `rgr18` (ROWS=4). Scripts: workspace `tmp/step_levels.py` (histograms and peaks, output
in `step_levels.txt`) and an inline occupancy and persistence check (same folder).

- **Latency is discrete.** Every arm's distribution is a mixture of peaks about 10-14 us apart. On ROWS=1 d1, for
  example: at PAD 0-1200, 88-89 us (50-60%) plus 94 and a minor 103 (6-15%); at PAD 1600, 91 (47%) and 104 (25%); at
  PAD 2400, ~100 (53%); at PAD 3200-4800, ~110-115.
- **The step is occupancy moving up that ladder.** The level the step moves into is already present, as a minor
  peak, below the step: 103 us on ROWS=1, 101 on ROWS=2 PAD 0. Mass leaves the low level as payload grows. In the
  step region the distribution is a mixture (PAD 1600 d1: median 95 us, between peaks at 91 and 104). **This
  corrects "whole distributions shift rather than splitting"** in "G1 saving against fan-out and payload".
- **Same signature as the ROWS=4 levels.** Measured as the share of dispatches at or above the valley between
  levels:

  | arm | runs mixing both levels (10-90% high) | high share across runs, min / median / max | P(next dispatch on the same level): measured vs independent |
  |---|---|---|---|
  | ROWS=1 d1 PAD 1600 (step) | 34/40 | 8 / 33 / 100% | 0.75 vs 0.51 |
  | ROWS=2 `off` PAD 1600 (step) | 39/40 | 26 / 54 / 91% | - |
  | ROWS=4 `off` PAD 0 | 23/40 | 50 / 86 / 99% | 0.84 vs 0.73 |
  | ROWS=4 `column` PAD 0 | 40/40 | 13 / 40 / 81% | 0.66 vs 0.52 |

  Levels mix within a run, occupancy varies strongly from run to run (a slowly varying state), and consecutive
  dispatches tend to stay on one level. That holds both in the step region and at ROWS=4.
- **G1 moves the levels; payload and multicast move occupancy.** On ROWS=1 at PAD 0, G1 turns the 88/94/103 levels
  into 82/89/97-98, down ~5-6 us each, with occupancy nearly unchanged (57/30% vs 55/33%). That is a removed cost.
  Payload (the step) and `column` at ROWS=4 instead change which level a dispatch lands on.

**Reading.** The step, the ROWS=4 levels and `column`'s ROWS=4 residual are one phenomenon: latency levels roughly
10-14 us apart, whose occupancy rises with busiest-lane payload and falls under `column` at ROWS=4, and varies from run
to run. The cause of the levels is not attributed. Their spacing and their persistence across consecutive dispatches
point to something that holds a state across dispatches, on the host side or in firmware (inference, untested). Host
dispatch timing cannot say more.

**Implications.**
- The knee's 1.7 us/1000 words is an average over occupancy moving up the ladder, not a bandwidth term. That is
  consistent with it being robust under the mean and median on `kdr18`, and with its level-crossing sensitivity to
  q10.
- Contrasts should be read as mean latency, with occupancy reported beside them. A saving that moves levels (G1) and
  one that moves occupancy (multicast, payload) are different kinds of claim.

## What the latency levels are: the NPU's idle state between dispatches (2026-09-28, npu2)

**Question.** What produces the discrete latency levels, the 10-20 us payload step, and the ROWS=4 `column` residual
recorded above? Investigated over ten device campaigns (`lv1`-`lv10`, 2256 invocations, all PASS, `xrt-smi validate`
3/3 around each, no driver kernel lines). The driver is workspace `tmp/lv_campaign.py`, which wraps the unchanged
`campaign.run_arm` and adds host-side conditions per invocation. Analyses are `tmp/lv*_analyze.py`,
`ts_analyze.py`, `split_analyze.py`, `gap_analyze.py` and `step_levels.py`; results are `tmp/lv*_result.txt`. The
lab note `lab-ctrl-mcast-cost-model` has the step-by-step log. Builds: `lv_R1_P{0,1600,3200}_d1`, `lv_R1_P0_g1` and
`lv_R4_P0_{off,column}_g1`, byte-identical (33/33 bins) to the device-passed `fp_r18`/`rg` builds, plus the data-only
builds `lv_R1_P0_d1_data` and `lv_R4_P0_off_g1_data` (`DATA=1`; plain entries TXN-identical, 8/8) and the `kd_R2_*`
arms.

**Harness instrumentation** (`common/harness.h`, env-gated; default output unchanged):
- `HARNESS_TSTAMP=1` writes `<samples>.ts` with each dispatch's start time, the time until `start()` returned, and
  the waiter's CPU after `wait()`.
- `HARNESS_PREGAP_US=G` busy-waits G us before each timed `start()`. The host CPU stays busy while the NPU idles G us
  longer.

**The account.**
1. **A dispatch's latency depends on how long the NPU was idle before it.** Two tiers (`lv7`, paired median against
   G=0):
   - **Shallow tier.** Latency rises over ~10-40 us of idle and then plateaus: data-only +22 us, R1 +13, R4 `off`
     +8, R4 `column` +10-12. The plateau is largest where the dispatch has the least leading work to hide the exit
     behind, which is why the level gap shrinks with configuration size.
   - **Deep tier.** At >= 160-320 us of idle, a mode 100-200 us higher appears in part of the dispatches.
2. **The submit is not involved.** `start()` returns in a flat 4-6 us; the levels live entirely in the wait
   (`lv4`).
3. **Reconfiguration is not involved.** Data-only dispatches, with no control packets, show the same levels
   (`lv4`).
4. **Rung 18's own gap sits on the shallow threshold.** Rung 18 dispatches once per configuration, and between
   dispatches the host does untimed work: `xrt::run` construction and bind, destruction, output check, input prep.
   That takes ~28-58 us, and it grows with control payload (~1.7 us per 1000 busiest-lane words on `off`; `column`,
   with less payload, has a shorter gap). The probability of the high level rises across a common threshold of
   ~31-33 us of idle on every arm (`lv3`, natural gaps):

   | arm | median natural gap (us) | P(high) near it |
   |---|---|---|
   | R1 PAD 0 | 28.2 | ~0.2-0.3 |
   | R1 PAD 1600 | 32.3 | ~0.8 |
   | R4 `column` | 33.4 | ~0.4-0.6 |
   | R4 `off` | 35.4 | ~0.9 |
   | R1 PAD 3200 | 36.1 | ~0.9 |

   That explains the levels (a dispatch either finds the NPU in the shallow state or not), the step (payload pushes
   the gap across the threshold), the ROWS=4 `column` residual (a shorter gap), persistence and run-to-run variation
   (the host's speed state), and the effect of host CPU load (`lv5` spinner on CPU 29: R1 +13 us; `lv6` memory
   loads: R1 +18 us by median). A busier host lengthens the gap.
5. **The idle state is probably NPU clock gating.** The driver's default power mode enables it (`aie2_pm.c`,
   `POWER_MODE_DEFAULT`: `AIE2_CLK_GATING_ENABLE`; the performance and turbo modes disable it). That is an inference
   from the driver source and the idle-time dependence. The direct test, a power mode without clock gating, was not
   run, by the standing rule not to set the power mode.
6. **Excluded as the cause:**
   - host C-state exits: all CPUs or CPU 29 kept busy; cpuidle entries per invocation vs occupancy |r| <= 0.3;
   - the waiter's placement: pinning to the IRQ CPU, its sibling, the same CCD or the other CCD changes means by at
     most 4 us and leaves the levels;
   - kernel-worker scheduling: `schedstat` wake-to-run 24-31 ns;
   - XRT user-space polling: the wait is a blocking `DRM_IOCTL_AMDXDNA_WAIT_CMD`;
   - NPU clock scaling: the level gap does not grow with work, and extra firmware ops (M0 K16, +63 us) leave the
     spacing and occupancy unchanged.
7. **A separate, smaller effect.** A background DRAM-streaming load removes the rare long outliers (sd 6-7 against
   14-29 us); a cache-resident load does not. It is a DRAM-idle effect, not attributed further.

**Multicast under fixed occupancy** (`lv10`, 15 reps; G1 on both arms; paired `column` - `off`; gap60 holds every
dispatch in the shallow state):

| point | words removed above 2400 | base, median [95%] | gap60, median [95%] | gap60, mean [95%] | knee model |
|---|---|---|---|---|---|
| R2 PAD 0 | 0 | -1.97 [-5.48, +6.01] | +0.16 [-0.67, +0.81] | -2.67 [-5.07, -0.11] | 0 |
| R2 PAD 3200 | 5098 | -11.23 [-15.39, -8.81] | -7.12 [-8.89, -1.29] | -3.92 [-9.91, +3.13] | -8.7 |
| R2 PAD 4800 | 7498 | -14.87 [-17.60, -13.53] | -10.65 [-11.54, -9.22] | -8.10 [-13.22, -1.57] | -12.8 |
| R4 (8x4) PAD 0 | 0 | -4.80 [-7.23, -0.95] | -1.60 [-3.38, +4.48] | -2.54 [-6.33, +3.21] | 0 |

- **The lane term survives fixed occupancy.** Multicast still saves ~7-11 us at large payload, ~1.4 us per 1000
  words removed above the knee, against 1.7-2.0 at natural gaps. The llama prediction from the fixed-occupancy slope
  is ~240 us per token, against the measured 290. The knee model is consistent with llama to within ~20%.
- **At 8x4 PAD 0 (the headline point) multicast's real gain is small.** With occupancy fixed, `column` + G1 saves
  ~1.6-2.5 us, and the CI includes 0. The `umech` -7.95 us (q10) and the "G1 unmasks multicast" reading (-2.7 -> -8.0)
  are mostly occupancy: `column`'s shorter host gap. G1's own saving is a level shift (`fpr18`, M0: the modes move
  together), so it is real.
- **Where the numbers transfer.** Llama runs 322 configurations inside one fused dispatch per token, so it has no
  per-configuration idle gaps and pays at most one wake-up per token, equally in every arm. Rung 18 contrasts transfer
  to it only when measured with occupancy fixed.

### Correction (2026-09-28): the idle state is not NPU clock gating, and not host C-states

The user set the NPU power mode to turbo (`xrt-smi examine`: "turbo"), which per `aie2_pm.c` disables clock gating.
Two campaigns ran under turbo (diagnostic only; the paper protocol stays in the default mode).
- **`lv11`: the gap sweep and the multicast pairs.** Everything is faster, by 7-25 us at natural gaps (R4 `off` 112
  -> 87 us, data-only 58 -> 51). But **the idle penalty persists**: +12 to +18 us at G >= 60 (default mode +8 to
  +26). The deep tier (>= 160 us) persists too.
- **`lv12`: a ticker on every CPU.** `tmp/ticker.c` sleeps 25 us with 1 ns timer slack, which drives host C2/C3
  entries to 0 at negligible load. **The penalty persists** (pre-gap plus ticker against base: data-only +20, R1 +20,
  R4 +10-17 us). What the ticker removes is the spread: sd 14-40 -> 3.5-7 us, one level per arm. Base plus ticker
  reads a few us higher, likely the tickers' own timer interrupts.

So the gap-dependent penalty is an NPU/SoC-side idle behaviour that neither the driver's power mode nor host idle
states control. Candidates are NPU firmware idle handling and the SoC fabric or memory path; the unit is not
attributed. Host idle states account for the run-to-run spread. The earlier kworker exclusion was incomplete:
`schedstat` run_delay begins after the woken CPU leaves idle, so it does not see idle-exit latency. The occupancy
account and every fixed-occupancy number above stand. With occupancy fixed under turbo and the ticker, R4 PAD 0
`column` - `off` is -0.5 us (tick) and -2.6 us (pre-gap plus ticker), consistent with `lv10`.

## The loadpdi fold on XRT 2.25: an in-sequence `load_pdi` does not reload (2026-09-28, npu2)

`METHOD=loadpdi` at 8x4 (`t12_lpdi_P0`, built at `3a6616cd6`) fails correctness: configuration 1 passes and
configurations 2-8 mismatch, every dispatch at ~85 us. A real PDI load costs ~2 ms (Phase 2: 2224 us per switch at
8x4). So no in-sequence `load_pdi` takes effect; configuration 1 passes because its image is the one on the array
after context creation. `lpdi_N1` passes for the same reason. Every run below completed with mismatches (no
timeout, validate green before and after, no kernel lines).

The cause is in the runtime stack installed 2026-09-22 (XRT 2.25.0 with its `aiebu-asm`, amdxdna
`2.25.0_20260922`, the `npu.dev.sbin` firmware of that date), not in the compiler:

| run | built by | result |
|---|---|---|
| `t12_lpdi_P0` (8x4, 8 PDIs) | `3a6616cd6` | config 1 ok, 2-8 FAIL, ~85 us |
| same ELF, each config PDI re-made with its own bif `image id` (`0x1c000001`..`08`) | `3a6616cd6` + bootgen/aiebu-asm | same: config 1 ok, 2-8 FAIL |
| rung 02 loadpdi (one core, 8 PDIs) | `a74a345db` | config 1 ok, 2-8 FAIL, ~53 us (passed at ~900 us on 2026-09-17) |
| rung 02 loadpdi | `8840f556e` (the Phase 2 compiler, rebuilt) | same: config 1 ok, 2-8 FAIL, ~60 us |

- The control code is correct: each `main:config_i` opens with `load_pdi` opcode 8 carrying its own id (config 1 id 2,
  config 2 id 3, ...), and the ELF config JSON maps ids 1-9 to `main.pdi` and the eight config PDIs.
- Rung 02 from the Phase 2 compiler is byte-identical to today's in its control code, its JSON and six of its eight
  PDIs (PDIs 3 and 4 differ by 8 bytes each). Configurations 5-8 carry identical bytes in both builds and fail in both.
- Re-assembling the shipped ELF from its saved `ctrl_pkt_overlay_config.json` reproduces it byte for byte, so the
  image-id variant differs only in the id and checksum bytes of each PDI.
- A shared bif image id does not explain it (row 2).
- Which component of the 2026-09-22 stack skips the load (XRT's ELF handling, `aiebu-asm`, the driver or the
  firmware) is not split: no pre-update ELF survives, and the old packages are not installed.

`rung 17 rv2_lpdi_c8`, named as a positive control in the handoff, is a `NUM=1` build that was never run on device, so
it does not discriminate. The upstream `test/npu-xrt/loadpdi` has one PDI, which context creation loads anyway, so it
cannot detect a skipped `load_pdi` either.

T12 takes the packaging offset from the null floors instead (`docs/sdd/t12/README.md`). The loadpdi arm stays out of
the campaign until the runtime reloads PDIs in sequence again. Artifacts: `tmp/lp1_*` to `tmp/lp4_*` (the device
logs), `lpdi_imgid/` (the image-id variant).

### Correction (2026-09-28): the cause is a fresh `xrt::run` per dispatch; fixed in the harness

The section above blamed the runtime stack. That is wrong. `--reconfig-method=loadpdi` works on this machine; what
broke is our host pattern under XRT >= 2.23.

- **Mechanism.** Every host built a new `xrt::run` for each dispatch. Since XRT commit `bb63c3165` (2026-01-23,
  "Fix patching logic when xrt::module is shared across different kernel instances", first in the 2.23 line), each
  `xrt::run` owns the buffers of the PDIs its entry loads (`xrt_module.cpp:486-495` at tag `2.25.0`) and frees them
  with the run. The next run's PDI buffer comes back at the same device address, and the firmware skips a
  `load_pdi` whose PDI address matches the last one loaded, even when the PDI id differs. XRT 2.21, which the old
  machine ran, cached the PDI buffers per ELF module (one address per PDI for every run).
- **Evidence.** A two-entry split of `test/npu-xrt/reconfigure_loadpdi` (no `--reconfig-method`) reproduces it. With
  a new run per dispatch, `seq_b` returns `seq_a`'s result every time. XRT's post-patch control-code dump
  (`[Debug] xrt_debug=true, dump_control_codes=true`) shows ids 2, 3, 2, 3 all patched to PDI address `0x4028000`.
  With one run per entry kept alive, or with the previous run held alive, the addresses are `0x4028000` /
  `0x4038000` and every dispatch is correct. Every upstream `test/npu-xrt` loadpdi test either loads all its PDIs
  inside one dispatch or loads `@empty` first, so none covers this case.
- **Fix.** `common/harness.h` `RunPool`: one `xrt::run` per entry, created in the timed init and re-started on every
  dispatch, with its args bound on the first dispatch. Every rung host (01-13, 15-20) uses it for every re-dispatched
  entry, including the warm resident pool and rung 20's timed class. `cold` and warm's cap-overflow slot stand up a
  fresh context per switch, so their run is created inside the timed `create`.
- **Protocol additions.**
  - `init_us` stays the total and now includes run creation. `METRICS` adds `init_ctx_us`, `init_kernel_us`,
    `init_run_us` and `init_dispatch_us`.
  - Warm-up passes are recorded as `pass = -2 - w` in the samples file, outside every statistic.
  - `first_start_us` is each entry's warm-up-pass-0 dispatch minus its timed median, median over entries. It is one
    sample minus a median, so it is noisy and can come out negative.
- **Device check (every host, every method it supports).** 57/57 arms PASS: rungs 01-13, 16 and 19 (loadpdi, write32,
  ctrlpkt as supported), 15 and 18 at 2x4 (loadpdi, write32, ctrlpkt, warm, cold, blockwrites; 18 also `DATA=1`),
  17 ctrlpkt, and 20 union and blockwrites. The loadpdi fold passes on rung 18 8x4 with T12's own ELF at 2348 us per
  switch (Phase 2 on XRT 2.21: 2224). Rung 02 loadpdi passes at 149 us. Validate was green before and after every
  batch, with no kernel lines. Rungs 01, 10, 12 and 13 cannot run loadpdi: their hosts require `main:init`, which a
  loadpdi fold does not have (pre-existing, unchanged here).
- **What it changes in the timings.** A fresh run also syncs all its buffers (instruction, control-packet, PDI)
  inside its first `start()`, so the old hosts timed that sync on every dispatch. Paired A/B at 8x4 on T12's ELFs:
  T12's host against the new host, 20 reps, seeded shuffle, gap60, `WARMUP=20 ITERS=30`, 240/240 PASS. Values are the
  median over reps of the per-invocation median, in us:

  | arm | old host | new host | new - old [95% CI] |
  |---|--:|--:|---|
  | `pg1_P0` (shim-parallel + merged enable) | 125.9 | 114.7 | -10.8 [-14.3, -2.9] |
  | `pg1_P4000` | 150.5 | 133.5 | -13.9 [-18.4, -11.3] |
  | `sser_P0` (sorted serial) | 435.0 | 429.6 | -4.8 [-12.2, -1.3] |
  | `w32_P0` | 381.1 | 365.4 | -15.4 [-34.1, +4.4] |
  | `bw_P0` (whole-context blockwrites) | 413.0 | 432.7 | +15.7 [-14.6, +23.9] |
  | `warm_P0` | 2487.4 | 2483.1 | -1.3 [-10.5, +18.5] |

  The ctrlpkt arms drop by 5-14 us, the most where the control-packet buffers are largest. The other arms move within
  their intervals. T12's absolute numbers and its ctrlpkt-vs-incumbent contrasts therefore carry this host overhead
  and are re-measured under the new protocol. Artifacts: `tmp/ab_out/` (samples), `tmp/ab_parse.py`,
  `tmp/fx2_dev/` and `tmp/fx3_dev/` (the device check), `tmp/nx_split*/` (the reproduction and its dumps).
- **Addendum (2026-09-28): rungs 01, 10, 12 and 13 run loadpdi.** Their hosts now look up `main:init` with
  `optional_kernel` (`common/harness.h`), as rungs 02-09, 11, 15, 18 and 19 already treated it as optional. A
  loadpdi fold has no `main:init`, so its warm-up and init dispatch are skipped. On device, all three methods pass
  on all four rungs (12/12), with loadpdi at 144 us on rung 01 (8 configs). Rungs 10, 12 and 13 have one config
  (`NUM=1`): their PDI loads on the first dispatch (`first_start_us` about 290-340 us), and every later dispatch
  re-runs an already-loaded PDI (about 90 us).
- **Addendum (2026-09-28): leak-on-wedge guard in the shared harness.**
  - A dispatch that does not complete leaves its command in flight, and destroying the last `xrt::run` handle to it
    aborts the process ("xrt::run destructed while command is still in progress") before any read-back or report.
  - `timed_dispatch` now leaks one copy of the handle (copies share one command) when `wait()` times out or throws,
    and sets `dispatch_wedged()`. The engine then stops at the next step boundary, so nothing more is dispatched onto
    the wedged context, and the report ends FAIL with "stopped: a dispatch did not complete". Warm-up timeouts count
    in the summary too.
  - Rung 19's own leak is folded into the harness.
  - On device: rung 18's merged-tile E3 probe went from the abort (rc 134) to a clean FAIL report. Rung 19's
    merged-routing-id probe still prints its per-row poison localization. The full sweep passes 60/60 arms on the
    guarded hosts, and the formatted hosts are byte-identical to the swept binaries.
