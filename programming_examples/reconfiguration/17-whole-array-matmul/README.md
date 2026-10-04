<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Rung 17 — whole-array matmul (dense multi-column auto-packetize)

The dense, real-workload stress of **auto-packetize + design-aware freeze** on device: the
`basic/matrix_multiplication/whole_array` matmul, at a small multi-column geometry, folded
through the in-band control-packet overlay and run on hardware.

Where rung 16 is a single-column demonstrator and rung 15's `TWO_INPUTS` arm is a
multi-column add with *linear* BDs, this rung is a real matmul with **tiled/strided BDs**
across **multiple columns** — the case historically suspected of the ctrlpkt "wedge." It
verifies that dense tiled-BD delivery over a shared shim channel is correct on silicon.

## What runs

`gen.py` extracts whole_array's MLIR via its `_build_design()` at `n_aie_rows=4`,
`M=K=64`, micro-tile `(m,k,n)=(8,4,16)` (the aie2p `i16->i32` kernel shape rung 13
device-verified), and compiles its matmul kernel (`--kernel-dir`). `n_aie_cols` is a
`--cols` flag (`COLS` in the Makefile): 1, 2, 4, 5, 6, 7 or 8 (below 4 the column count
must divide the 4 rows; from 5 up, A takes one shim per row). 1, 2, 4 and 8 run on device,
4 and 8 being the congested vehicles (`N` grows with `COLS` to hold `N % (n*cols) == 0` --
64 up to 4 columns, `16 * COLS` above). One `aiecc --get-full-elf --reconfig-method=ctrlpkt` call
folds the design into a self-contained overlay ELF (`main:init` + the design's
`main:sequence` config entry).

The kernel object gen.py's MLIR actually references is `matmul_i16_i32_5013e89c.o` at
every `COLS` value (the kernel shape, hence its digest, does not depend on `N`/`COLS`);
the Makefile's `KOBJ` variable names a different, pre-existing digest
(`matmul_i16_i32_37063c06.o`) that no rule ever produces, so the kernel-compile recipe
reruns on every build. Pre-existing, not a `COLS` regression.

Each column streams **A + B** into its memtile (2 shim MM2S per column) and fans to its 4
cores, so both shim channels per column are claimed for data. aiecc's **default-on
auto-packetize** packet-switches one shim-ingress leg per column (a warning names
`B_L3L2_0`, `B_L3L2_1`) so control ingress time-shares it; **default-on design-aware
freeze** pins the control masters so each column's data routes around them. Both are
required for the columns to deliver — see rung 15's freeze on/off A/B.

The host binds three flat row-major buffers — A (`M*K` i16), B (`K*N` i16), C (`M*N` i32) —
dispatches `main:init` then `main:sequence`, syncs C back, and checks
`C[i*N+j] == sum_k A[i*K+k] * B[k*N+j]`.

## Device result (n_aie_cols=2, AIE2P/npu2, `make run`)

```
whole-array-matmul (rung 17) -- 1 config(s) baked in ONE overlay ELF (main:sequence..1), 64x64 @ 64x64, warmup 1, iters 6, timeout 60000 ms
summary: 1 whole-array-matmul(s) cycled, 6 timed iter(s), 0 timeouts
  latency per reconf    med 324  min 306 us
METRICS ... result=PASS
```

PASS, 0 timeouts: the dense tiled matmul delivers its config and data over the
auto-packetized shared shim channels on both columns, and `C = A @ B` holds on device.

This result and the multicast table below are from builds before the pathfinder's
packet-group fixes (`c55973a7c`). The fixed router re-picks channels in the
`sequence_config` of every arm that builds, so the builds changed; the re-run below is the
device result for the current router.

## Device result on the fixed router (2026-09-23, COLS=2, npu2)

Every `COLS=2` arm, serial first and one at a time, on the builds that pass the offline gate
(`deliver.py` on the overlay and `sequence_config`, `wormhole.py`, `reach.py`; rung 19
README, "Serial arms of rungs 16 and 17: offline gate"; re-run green on these exact
artifacts just before the device session). XRT 2.25.0, amdxdna 2.25.0_20260922, NPU
firmware 1.1.2.65; `xrt-smi validate` passed before and after the runs.

| arm | `CTRL_MCAST` | schedule | result | timeouts | latency per reconf (med / min) |
|---|---|---|---|---|---|
| `build_ser_off` | off | serial | PASS | 0 | 538 / 307 us |
| `build_ser_column` | column | serial | PASS | 0 | 265 / 210 us |
| `build_ser_span` | span | serial | PASS | 0 | 210 / 204 us |
| `build_c2_off` | off | shim-parallel | PASS | 0 | 190 / 141 us |
| `build_c2_column` | column | shim-parallel | PASS | 0 | 148 / 122 us |
| `build_c2_span` | span | shim-parallel | PASS | 0 | 172 / 140 us |

PASS means every element of C matched the host reference. Latency is warmup 1, iters 6,
clock not pinned: a smoke figure, not a measurement.

Each arm ran as `cd <arm> && ./test.exe 1 --tag "_ctrlpkt[_ser]" --warmup 1 --iters 6
--timeout 60000`, the command `make run` issues (`make -n run`), not through `make run`
itself. At the time the Makefile named the kernel object by a hard-coded digest
(`matmul_i16_i32_37063c06.o`) that gen.py no longer emitted (the design links
`matmul_i16_i32_5013e89c.o`), so the kernel target never existed and every `make all`
rebuilt the kernel and the overlay ELF. The kernel rule now writes `.kernel.stamp` and
the ELF depends on that (rungs 12 and 13 had the same stale digest and take the same fix).
Rebuilding the six arms under it reproduces the device-run artifacts: the control streams
and `test.exe` are byte-identical, and the ELFs differ only in PDI header bytes 152-155 /
204-207 and the `.note.xrt.UID` descriptor. A second `make all` then rebuilds nothing, so
`make run` runs the existing build.

## Blind pinning on device (2026-09-23, COLS=2, npu2)

`PIN=blind` pins the control overlay without seeing the design's data routes. This is its first
device run. Every mode on both schedules, built with the current toolchain, serial first and
one at a time; `xrt-smi validate` passed before and after:

```sh
make BUILDDIR=build_blind_<mode>_ps<0|1> COLS=2 CTRL_MCAST=<mode> PIN=blind PARALLEL_SHIMS=<0|1> run
```

| arm | schedule | result | timeouts | latency per reconf (med / min) |
|---|---|---|---|---|
| `build_blind_off_ps0` | serial | PASS | 0 | 684 / 318 us |
| `build_blind_column_ps0` | serial | PASS | 0 | 456 / 216 us |
| `build_blind_span_ps0` | serial | PASS | 0 | 223 / 188 us |
| `build_blind_off_ps1` | shim-parallel | PASS | 0 | 130 / 115 us |
| `build_blind_column_ps1` | shim-parallel | PASS | 0 | 132 / 121 us |
| `build_blind_span_ps1` | shim-parallel | PASS | 0 | 128 / 110 us |

PASS means every element of C matched the host reference. Latency: warmup 1, iters 6, clock
not pinned; a smoke figure. Every blind arm differs from its adapt sibling (`build_c2_<mode>`,
`build_ser_<mode>`) in the ELF and the control and instruction streams, so this runs the blind
routes, not a copy of adapt. The `main:sequence` control stream is 12 B shorter than adapt
in each mode. Before the run each arm passed `deliver.py` (overlay and `sequence_config`),
`wormhole.py` (SAFE) and `reach.py` (170 / 176 / 173 flows for `off` / `column` / `span`).

Blind pinning at `COLS=2` is device-verified. The case that motivates it, `COLS=4 span`
(which routed only under blind pinning until Phase B1's spare picker), is in "Device result at
four and eight columns" below.

## The host takes `--cols` (2026-09-23)

`test.cpp` takes `--cols C` (1, 2, 4, 5, 6, 7 or 8), derives `N = max(64, 16 * C)`, and refuses
(exit 2, before any XRT call) a value outside {1, 2, 4, 5, 6, 7, 8}, a value that disagrees with its build dir's
`.genflags` (empty at `COLS=2`, ` --cols C` otherwise), and an ELF missing or older than
`.genflags`. A host `N` smaller than the build's would let the design DMA past B and C, so
`test.exe` runs from its build dir; `make run` passes `--cols $(COLS)`. The seven refusal
cases were run on a scratch build of the host, each exiting 2 with one error line.

The Makefile change rebuilt every `COLS=2` arm above. Each rebuild is identical to its
device-run build (`../19-ctrl-multicast-bench/tools/artifact_diff.py`: every `.bin`
byte-identical, the ELF within the build-noise mask), passes `deliver.py`, `wormhole.py`
(SAFE) and `reach.py`, and passes again on device with the new host, 0 timeouts, all
twelve (latency: warmup 1, iters 6, clock not pinned; a smoke figure):

| arm | schedule | result | timeouts | latency per reconf (med / min) |
|---|---|---|---|---|
| `build_ser_off` | serial | PASS | 0 | 331 / 319 us |
| `build_ser_column` | serial | PASS | 0 | 202 / 181 us |
| `build_ser_span` | serial | PASS | 0 | 213 / 186 us |
| `build_c2_off` | shim-parallel | PASS | 0 | 143 / 132 us |
| `build_c2_column` | shim-parallel | PASS | 0 | 188 / 147 us |
| `build_c2_span` | shim-parallel | PASS | 0 | 169 / 123 us |
| `build_blind_off_ps0` | serial | PASS | 0 | 604 / 305 us |
| `build_blind_column_ps0` | serial | PASS | 0 | 204 / 198 us |
| `build_blind_span_ps0` | serial | PASS | 0 | 206 / 197 us |
| `build_blind_off_ps1` | shim-parallel | PASS | 0 | 162 / 115 us |
| `build_blind_column_ps1` | shim-parallel | PASS | 0 | 134 / 123 us |
| `build_blind_span_ps1` | shim-parallel | PASS | 0 | 158 / 133 us |

**Red control.** The `build_c2_off` ELF under an eight-column host (`--cols 8`, from a
scratch dir whose `.genflags` names eight columns): the host's B and C buffers are twice what
the design uses (A is the same size), so the dispatch completes, and the oracle checks row stride 128 against a
result written at stride 64. It reports `FAIL! 6 mismatch(es)`, `result=FAIL`, 0 timeouts:
the oracle goes red when the host's width is wrong.

Device runs in this and the next section start `test.exe` directly, after a real `make ...
all` that rebuilt nothing (no `==>` line): `make run` would build and run in one command,
so a mistyped flag would run an ungated ELF. `make -n` / `make -q` cannot check this, since
the phony `force-genflags` prerequisite always reports work.

## Device result at four and eight columns (2026-09-23, npu2)

Every four- and eight-column arm, built with the current toolchain and green on
`deliver.py`, `wormhole.py` (SAFE) and `reach.py`; serial first, one at a time, four
columns before eight; `xrt-smi validate` passed before and after each batch (XRT 2.25.0,
amdxdna 2.25.0_20260922, NPU firmware 1.1.2.65):

```sh
make BUILDDIR=build_w_c<C>_<mode>_ps<S> COLS=<C> CTRL_MCAST=<mode> [PIN=blind] PARALLEL_SHIMS=<S> all
cd build_w_c<C>_<mode>_ps<S> && ./test.exe 1 --tag _ctrlpkt[_ser] --cols <C> --warmup 1 --iters 6 --timeout 60000
```

| COLS | mode | PIN | reach flows | serial (med / min) | shim-parallel (med / min) | `main:sequence` ctrlpkt.bin |
|---|---|---|---|---|---|---|
| 4 | off | adapt | 172 | PASS, 503 / 485 us | PASS, 206 / 150 us | 93840 B |
| 4 | column | adapt | 184 | PASS, 321 / 277 us | PASS, 103 / 81 us | 35088 B (-62.6%) |
| 4 | span | adapt | 175 | PASS, 258 / 246 us (Phase B1) | PASS, 98 / 94 us (Phase B1) | 20352 B (-78.3%) |
| 4 | span | blind | 175 | PASS, 252 / 241 us | PASS, 150 / 142 us | 20496 B (-78.2%) |
| 8 | off | adapt | 173 | PASS, 1691 / 843 us | PASS, 182 / 158 us | 188928 B |
| 8 | column | adapt | 197 | PASS, 595 / 401 us | PASS, 172 / 152 us | 71424 B (-62.2%) |
| 8 | span | adapt | 176 | PASS, 391 / 357 us | PASS, 174 / 141 us | 37152 B (-80.3%) |

PASS means every element of C matched the host reference, 0 timeouts. Latency: warmup 1,
iters 6, clock not pinned; a smoke figure. Payload is the shim-parallel build's
`full_elf_main_sequence.ctrlpkt.bin` size, percentages against `off` at the same width. The shim-parallel builds are identical
(`artifact_diff.py`) to the offline vehicles below (`build_c<C>_<mode>`, `build_c4_spanblind`),
which were built with the fixed router. The `COLS=4 span` adapt failure reproduced on that
toolchain on both schedules. The whole-array matmul now runs at eight columns, the full npu2
array, on both schedules and all three modes that build.

**Phase B1 (2026-09-23).** The multicast spare is now the free id that splits the controlled
columns' id clusters least (spec step 3a; rung 19 README, "Cross-column Phase B1"). Under it
the `COLS=4 span` adapt build fits: the old spare 28 sat inside column 0's cluster
{26, 27, 29, 30, 31} and split the trunk's rule at shim (0,0) in two; the new spare, 23, does
not. Its row above is from the Phase B1 builds (`b1_r17_c4_span_ps<S>`, spare 23). The change
moves the spare in every multicast build, so every rung 17 multicast arm was rebuilt
(`b1_r17_c<C>_<mode>[blind]_ps<S>`) and re-run on device: all 18 PASS, 0 timeouts, both
schedules. The other rows' figures are the pre-B1 builds; the B1 re-run figures are in the rung
19 README's Phase B1 device table.

## Gates

```
make run         # device: dense COLS-column matmul via ctrlpkt (auto-packetize + freeze), C = A @ B
make wall        # negative gate: AUTOPKT=0 -> per-column shim-MM2S wall
make wall-auto   # positive gate: auto-packetize (default-on) routes the same design
```

`wall`/`wall-auto` refuse at `COLS != 2` (parse-time `$(error ...)`): they are the
two-column shim-MM2S gates. `run` works at `COLS=2|4|8` and passes `--cols $(COLS)`; it
builds and runs in one command, so a recorded device result instead runs `test.exe` directly
after a `make all` that rebuilt nothing ("The host takes `--cols`").
The micro-tile and `M/K` are pinned in `gen.py` for a bounded device test; the mechanism
(one boundary-packetized shim leg per column + freeze) is column-count independent.

## Knobs

| knob | values | default | effect |
|---|---|---|---|
| `COLS` | 1, 2, 4, 5, 6, 7, 8 | 2 | `n_aie_cols` (`gen.py --cols`, host `--cols`). 1, 2, 4 and 8 run on device; `wall`/`wall-auto` refuse all but 2. |
| `CTRL_MCAST` | off, column, span, array | off | `--ctrlpkt-multicast=<mode>` -- control-packet multicast grouping (aiecc `--help`). |
| `PIN` | adapt, blind, off | adapt | `--ctrlpkt-pinned-overlay=<mode>` -- control-overlay pinning mode. |
| `SPAN_SRC_COL` | -1, a column | -1 | `--ctrlpkt-span-src-col=<col>` -- with `CTRL_MCAST=span`, the column whose shim sources the prefix (-1: the lowest core column). |
| `SPAN_GROUPS` | empty, `a-b/c/...` | empty | `--ctrlpkt-span-groups=<groups>` -- with `CTRL_MCAST=span`, contiguous column-range multicast groups, each sourced at its lowest column (rung 19 README, "Multicast groups"). |
| `PARALLEL_SHIMS` | 1, 0 | 1 | control delivery schedule: 1 shim-parallel, 0 serial (`--ctrlpkt-parallel-shims=false`; artifacts `overlay_1_ctrlpkt_ser.*`, and `make run` finds them). |

`BUILDDIR` (default `build`) lets every `COLS`/`CTRL_MCAST`/`PIN`/`PARALLEL_SHIMS`
combination build out of this one rung dir with no collisions. Within one `BUILDDIR`, a change to any
aiecc-only knob (`CTRL_MCAST`, `PIN`, `AUTOPKT`, `SPAN_SRC_COL`, `SPAN_GROUPS`) rebuilds the ELF through its flags stamp
("Stale ELF" below), e.g.
`make BUILDDIR=build_c4_span COLS=4 CTRL_MCAST=span build_c4_span/overlay_1_ctrlpkt.elf` or
`make BUILDDIR=build_ser_span CTRL_MCAST=span PARALLEL_SHIMS=0 run`.

## Control multicast on this design (2026-09-22, npu2, COLS=2)

The same fold with `make CTRL_MCAST=<mode>`. This is the congested regime for the
multicast work: data takes both shim input channels in each column, and control
rides an auto-packetized data leg.

| mode | routes? | max rules on a port (config / overlay) | control payload | device |
|---|---|---|---|---|
| `off` | yes | 4 / 3 | 35220 B | PASS |
| `column` | yes | 4 / 4 | 14916 B (-57.6%) | PASS |
| `array` | no: a slave port needs 5 rules | - | - | - |
| `span` (routing only, before the prefix phase) | yes | 4 / 4 | 35220 B | PASS |
| `span` | yes | - | 11532 B (-67.3%) | PASS |

PASS means every element of C matched the host reference. The per-tile build
already needs 4 rules at memtile (1,1), where control shares a port with the
packetized data leg. `span`'s cross-column net climbs column 0, crosses East at
row 5 and descends column 1. It does not run along the shim row, although data
does not use the shim-row East/West links (measured on the decoded `off` and
`column` builds, rung 19 README "Cross-column decision evidence"; an earlier
version of this line said data held them). With its prefix phase (rung 19 README, step 3) `span`
multicasts across both columns, 22.7% below `column`.

## COLS=4|8 offline congested vehicles (2026-09-23, npu2, compile-only)

These builds predate the host's `--cols`; their device results are in "Device result at four
and eight columns" above.

`make BUILDDIR=build_c<COLS>_<CTRL_MCAST> COLS=<cols> CTRL_MCAST=<mode>
build_c<COLS>_<CTRL_MCAST>/overlay_1_ctrlpkt.elf` for every `(COLS, CTRL_MCAST)` pair
below, plus one `PIN=blind` arm:

| COLS | CTRL_MCAST | PIN | result |
|---|---|---|---|
| 2 | off | adapt | builds |
| 2 | column | adapt | builds |
| 2 | span | adapt | builds |
| 4 | off | adapt | builds |
| 4 | column | adapt | builds |
| 4 | span | adapt | builds since Phase B1 (spare 23); before, fails: `aie.packet_rules` slave port rules exceed the 4-slot limit (4 + 1) |
| 4 | span | blind | builds |
| 8 | off | adapt | builds |
| 8 | column | adapt | builds |
| 8 | span | adapt | builds |

At `COLS=4`, `span`'s cross-column net (the same shape that routes at `COLS=2`) pushed a
slave port over aiecc's 4-slot packet-rule ceiling under adaptive pinning with spare 28;
`PIN=blind` cleared it, and since Phase B1 the cube-aware spare clears it under adapt too. At `COLS=8` the same `span` net builds under the default `PIN=adapt`.

## Multicast groups and the shim-row nets (2026-09-23, npu2)

**Where unset `span` nets run** (`net_check.py`, Phase B1 builds): `COLS=2` climbs column 0 and crosses East at row 5
(over the top), with the shim row free; `COLS=4` takes one shim-row hop to column 1, then turns East at rows 3 and 4;
`COLS=8` runs East along the shim row with no core-row hop. What decides between them is inferred, not measured.

**Group arms** (`SPAN_GROUPS`, adaptive pinning keeps a group's cross-column leg on the shim row): `COLS=4
SPAN_GROUPS=0-3`, `COLS=8 SPAN_GROUPS=0-3/4-7`, `COLS=8 SPAN_GROUPS=0-3` (columns 4-7 per-tile) and `COLS=8
SPAN_GROUPS=0-7` all pass on device on both schedules; `SPAN_GROUPS=0/1/.../7` is binary-identical to `column`. Tables
and the width-8 trace: rung 19 README, "Multicast groups".

**Stale ELF.** Measured 2026-09-23: a copy of a `span` build dir, run with `CTRL_MCAST=column`, did zero build steps
and kept the `span` artifact, because a knob that reaches only aiecc was in neither the ELF name nor its
prerequisites. Each ELF now depends on `$(BUILDDIR)/.aiecc_<elf>`, holding exactly its aiecc flags and rewritten only
when they change (the `.genflags` cmp pattern). `../common/test_flagstamp.sh <rung> <builddir> "<flags>" <KNOB=v>`
copies a build dir and runs real make twice with a no-op `aiecc` on `PATH` (`make -n` cannot test this: it counts
every stamp behind a phony prerequisite as remade): the same flags must run no aiecc step, the changed knob one.
Red before the fix (`same=0 changed=0` for `CTRL_MCAST`); green after for `CTRL_MCAST`, `PIN`, `AUTOPKT`,
`SPAN_SRC_COL`, `SPAN_GROUPS` here and `SPAN_SRC_COL`, `SPAN_GROUPS` in rung 19. A real rebuild with only
`CTRL_MCAST` changed is binary-identical to the device-run `column` build; toggling rung 19 between two ELF names in
one dir rebuilds neither. An existing build dir without a stamp rebuilds once.

## Latency: a drain against a byte (2026-09-24, npu2, COLS=8, shim-parallel)

What one drained epoch costs next to control payload, on device. Default power mode (clock not pinned), host wall
time of one `main:sequence` dispatch (config, enable, the matmul, teardown), every dispatch correctness-gated. Ten
repetitions; each runs the six arms once in a seeded random order, `WARMUP=5 ITERS=30` per invocation, so drift
hits each pair alike. The unit is the invocation's median; differences are paired within a repetition, with a
bootstrap 95% interval. Raw logs were persisted and parsed offline. All 60 invocations passed on their first run;
`xrt-smi validate` 3/3 before and after.

| arm | drains | control payload | median of medians (us) [95%] | min (us) |
|---|---|---|---|---|
| `off` | 3 | 188928 B | 136.5 [134.0, 139.0] | 115 |
| `column` | 3 | 71424 B | 118.5 [116.5, 121.5] | 107 |
| `span` 0-7 | 4 | 37248 B | 117.5 [114.0, 127.5] | 102 |
| groups 0-3/4-7, before the shared drain (`g3_ps1`) | 6 | 41952 B | 119.5 [118.0, 136.0] | 104 |
| groups 0-3/4-7, shared drain (`d_g3_ps1`) | 4 | 41952 B | 115.5 [112.0, 119.5] | 94 |
| groups 0-1/2-3/4-5/6-7 (`d_w2_ps1`) | 4 | 51888 B | 114.0 [112.0, 116.0] | 101 |

| contrast | what differs | paired median difference [95%] | sign |
|---|---|---|---|
| `g3_ps1` - `d_g3_ps1` | 2 drains only: routes and payload identical, only the sequence instructions differ | **+8.5 us** [+3.0, +15.5] | 8+ / 2- |
| `off` - `column` | +117504 B at 3 drains (routes differ too) | **+18.5 us** [+14.0, +21.0] | 9+ / 1- |
| `d_w2` - `span` 0-7 | +14640 B at 4 drains (groups differ) | -4.0 us [-15.0, +2.0], unresolved | 4+ / 6- |
| `d_g3` - `span` 0-7 | +4704 B at 4 drains (groups differ) | -3.0 us [-15.5, +2.5], unresolved | 3+ / 6- |

**Reading.** A drain costs about 4 us (8.5 us for two), and a control byte about 0.16 us per KB, so one drain
weighs about as much as 27 KB of payload. The payload differences between group widths (5-15 KB) predict 1-2 us,
below what this instrument resolves, so a width sweep here would measure drain counts. Every arm sits on a floor
of about 115 us (dispatch plus the matmul); control delivery moves it by at most about 20 us. The byte slope comes
from `off` against `column`, whose routes also differ, so it is an estimate, not a clean slope. The two drains
removed are the config prefix's (4884 B) and the enable prefix's (12 B); whether a drain's cost depends on its
payload is not separated.

**Where the drains sit** (main sequence, shim-parallel, read from `ctrlpkt_to_dma.mlir`). `column`: config, await;
enable (8 chains), await; the matmul's data tasks, await; teardown, await. `span` 0-7: config prefix, await; config
residual, await; enable (one 12 B multicast chain), await; the matmul; teardown, await. So every mode drains the
enable phase once; the drain multicast adds over `column` is the config prefix's. Delivering the enable phase per
tile instead of by multicast would change what that one drain carries, not how many drains there are.

**Correction (independent review, same day).** "Every mode drains the enable phase once" holds for `off`, `column`
and a single span group, not for every group build. `emitPhase` drains each prefix batch and then the rest, so a
build where some columns' enables are in a group and others' are not drains the enable phase twice: `g4_ps1`
(`SPAN_GROUPS=0-3`) pushes col0's 12 B enable prefix, drains, then columns 4-7's per-tile enables, drains
(`d_g4_ps1` epochs 4884 / 99276 / 12 / 192 / 11172 B). There, delivering the enable phase per tile would save a
drain. In the `column` build 5 of the 8 enable chains ride data-named shim allocs (`A_L3L2_1`, `A_L3L2_2`,
`A_L3L2_3`, `B_L3L2_1`, `B_L3L2_5`), not 6. The review also found that a drain confirms the shim chain finished
issuing (its tail task-complete token), not that the writes landed: where a member's residual and its enable leave
from different shims (span), config-before-enable at the tile rests on the host round trip outlasting stream
transit, not on stream order.

**Independent rest chains (same day, rung 19 README, "Shared prefix drain").** `g4_ps1` drains its enable phase
once now (5 epochs -> 4). Paired against the build before, 10 repetitions, same protocol: `d_g4` - `d3_g4` **+4.0 us**
[-2.5, +10.5], sign 7+ / 3-, unresolved. The `g3a` contrast, which moves only 48 B and no drain, reads +4.5 us
[-0.5, +10.0], so at this sample size the `g4` difference is not attributable to the drain. All 40 invocations
passed on their first run.

**Correction (2026-09-24, cost-model review).** Both recorded "drain" contrasts above also moved critical-path
bytes (busiest-shim words per epoch, `sbx_model.epochs`, decoded 2026-09-24): `g3_ps1` 3648 words against
`d_g3_ps1` 2424, a difference of 1224 words, and `d_g4_ps1` 7320 words against `d3_g4_ps1` 6849, a difference of
471 words. So "a drain costs about 4 us" and "one drain ~ 27 KB" above are confounded contrasts, not measured
drain costs. The smoke columns of the COLS tables (warmup 1, iters 6) sit 33-48 us above campaign figures
(warmup 5, iters 30) for the same ELF.

## Frozen latency protocol (A0) (2026-09-24, npu2, COLS=8)

The instrument the cost model's gate reads (`../docs/ctrl-mcast-cost-model-spec.md`, "A0: scout", step 1), frozen on
this rung before anything was gated. Default power mode (clock not pinned). Every dispatch is correctness-gated.
`SAMPLES=<path>` makes the host write one line per dispatch (`pass instance stream us completed`, nanosecond
resolution); an invocation's statistic is taken over its timed passes, and arms are compared as paired differences
within a repetition, with a bootstrap 95% interval (`../19-ctrl-multicast-bench/tools/lat_stats.py`). Campaigns ran
through `../19-ctrl-multicast-bench/tools/campaign.py`, arms interleaved in a seeded shuffled order per repetition.
`xrt-smi validate` passed 3/3 before and after every block.

**A/A grid.** Two builds of one arm, `aa_x` and `aa_y` (`COLS=8 CTRL_MCAST=column PARALLEL_SHIMS=1`), each run
`WARMUP` = W in {1, 5, 20} x 20 repetitions, `ITERS=30`, seed 41: 120/120 invocations PASS, 0 timeouts. The curve is
the per-timed-pass latency (median over a pass's instances, then over the 40 invocations at that W):

| W | first timed pass (us) | flat from pass | level (us) | first 5 passes (us) |
|---|---|---|---|---|
| 1 | 190.7 | ~12 | ~117 (last 10: 116.81) | 190.74, 184.92, 163.94, 153.83, 152.60 |
| 5 | 162.4 | ~10 | ~120.5 (last 10: 120.44) | 162.40, 160.90, 153.31, 145.68, 145.47 |
| 20 | 119.7 | no trend | last 10: 119.89 | 119.67, 121.31, 120.53, 119.39, 120.58 |

At W=20 the only excursion is one 132.0 us pass at index 8. **W=20 is frozen.** The plan's flatness rule (first 5
within 1 us of the last 10) misses at W=20 by 0.42 us at index 1, but the per-index median's bootstrap SE there is
3.09 us (n=40), so the rule is below the curve's own noise; the transient at W=1 and W=5 ends by dispatch ~13-15,
well before 20. `ITERS=30` is frozen with it.

**Statistic.** The candidate with the lowest between-invocation sd at W=20 (shim-parallel):

| statistic | min | q10 | q25 | median | trimmed mean | mean |
|---|---|---|---|---|---|---|
| between-invocation sd (us) | 4.385 | **3.749** | 4.168 | 4.298 | 4.567 | 7.491 |

**q10** is the pre-registered shim-parallel statistic. At 3.749 us a 1 us term needs **n = 221** invocations per arm
(`power_n(3.749, 1)`, z = 2.8); the median needs 290. Every A/A interval contains 0; at W=20, q10 +0.12 us
[-0.78, +1.66] (11+/9-) and median -0.08 us [-1.13, +0.75] (10+/10-). No serial A/A was run: no serial statistic is
frozen, and serial arms are reported in the median and the trimmed mean only.

**Build noise.** `aa_x` and `aa_y` differ in md5 (21 bytes: the PDI header bytes and the `.note.xrt.UID`
descriptor). `artifact_diff.py` reports them identical under its build-noise mask, so the A/A compares one arm.

**Positive control.** A known-size step on rung 19, `COLS=1 FANOUT=4 CTRL_MCAST=column PARALLEL_SHIMS=1`, `PAD=0`
against `PAD=4000` (`pc_p0`, `pc_p4000`), W=20 I=30:

| block | n (seed) | q10: PAD 4000 - PAD 0 (us) [95%], sign | median (us) [95%], sign |
|---|---|---|---|
| calibration | 663 (51) | +1.19 [0.97, 1.32], 467+/194-, SE 0.148 | +0.84 [0.59, 1.02], 436+/226-, SE 0.150 |
| recovery at n_A1 | 221 (52) | +1.22 [0.80, 1.82], 152+/69-, SE 0.291 | +0.97 [0.48, 1.35], 138+/83- |
| median half at the gate n | 221 (91) | +0.73 [0.34, 1.16], 145+/76- | +0.47 [0.175, 0.885], 135+/86-, SE 0.293 |

Calibration levels (q10): 68.3 us at `PAD=0`, 69.2 us at `PAD=4000`. All 1326 + 442 + 442 invocations passed.
- q10 recovered: |1.22 - 1.19| = 0.03 against a combined SE of 0.33.
- The median recovered at the gate's n (221): |0.47 - 0.84| = 0.37, 1.12 combined SE, below 2; its interval
  excludes 0. That block ran after the selection block and before the gate's interval block (rung 20 README).
- The step is ~1.2 us, not the plan's >= 10 us: under column multicast the pad rides the prefix once, so rung 18's
  per-core slope overstated it. A ~1.2 us step is the size of the 1 us term the model must resolve, and an instrument
  reading 0 would miss it by ~4 SE.

**Floor instrument.** `DATA=1` (compile knob) adds aiecc `--data-only-entries`: each reconfiguring entry is also
partitioned into three siblings, `<entry>_cfg` (the configuration control packets), `<entry>_data` (the data path:
DMA tasks, awaits, frees; no control packet, `load_pdi` or register write) and `<entry>_clr` (the self-clear
teardown). `DATA_ENTRY=1` (run knob, default `$(DATA)`) passes `--data-entry 1`: each pass dispatches `_cfg`
untimed, times `_data`, and dispatches `_clr` untimed; the oracle is unchanged. `DATA_ENTRY=0` on the same build
times `main:sequence`. With `DATA` unset the builds are identical to before (`artifact_diff.py` on four builds, and
five `make -n run` texts byte-identical).

`fl_col8` (`COLS=8 CTRL_MCAST=column DATA=1`): `sequence` is 1 `load_pdi` + 3215 config control packets + 104 data
ops + 929 teardown control packets, and `_cfg ++ _data ++ _clr` equals `sequence` after its `load_pdi`, op for op.
`deliver.py` PASS. `_clr` is delivered with its own DMA schedule, so the three parts do not sum to the full latency.
The first single `_data` invocation (W=1 I=3, 5 s timeout) passed: configuration survives the `_cfg` / `_data`
dispatch boundary. Campaign: arms `full@fl_col8` (`DATA_ENTRY=0`) and `data@fl_col8` (`DATA_ENTRY=1`), one ELF,
10 repetitions, seed 61, W=20 I=30, 20/20 PASS:

| contrast | q10 (us) [95%], sign | median (us) [95%] |
|---|---|---|
| full - data | **+49.96** [46.74, 52.65], 10+/0- | +49.72 [48.82, 51.59] |

Levels (q10): full 115.97 us, data 67.48 us. On this build the configuration and teardown control of one dispatch
add ~50 us to the ~67 us dispatch of the data path alone.

## M0 at C=8: the cost of a drain and of an operation (2026-09-26, npu2, shim-parallel)

The rung 18 measurement (rung 18 README, "M0: the cost of a drain and of an operation": the probes, what a drain and
an op are, the readings) repeated on this design at `COLS=8 PARALLEL_SHIMS=1`, `CTRL_MCAST=off` and `column`, each at
`PROBE_WAVES` = 1, 2, 4, 8 and `PROBE_IDREP` = 4, 16 (`m0_r17_c8_<mode>_{w1,w2,w4,w8,k4,k16}`), plus `d1_r17_c8_off_ps1`
for an A/A. Unlike the confounded "drain" contrasts above ("Latency: a drain against a byte" and its corrections),
each probe moves one variable: routes and payload are unchanged.

**Null identity.** `m0_r17_c8_off_w1` and `m0_r17_c8_column_w1` are byte-identical to `c0_r17_c8_off_ps1` and
`c0_r17_c8_column_ps1`.

**What each probe moves, per entry** (TXN decode of `sequence`; 8 enabling columns, 32 token-issuing pushes). `off`
at the null setting: 160 blockwrites, 160 patch ops, 32 maskwrites, 56 writes, 32 syncs, 47232 payload words. W = 2,
4, 8: +1, +3, +7 epochs, op counts of every kind and payload identical. K = 4, 16: epochs and payload identical,
+K x 32 maskwrites. The 10 non-null arms pass `sync_sat.py` (GREEN), `deliver.py`, `wormhole.py` (SAFE) and
`reach.py`, and passed on device (single invocations) before the campaign.

**Campaign** `m0r17`: 13 arms x 60 repetitions, seed 1717, the frozen protocol (`WARMUP=20 ITERS=30`, q10 per
invocation, paired per repetition, bootstrap 95%). Every invocation passed; `xrt-smi validate` 3/3 before and after.
The post-bracket journal had 12 new kernel lines, all a snapd auto-refresh at 17:28 (AppArmor profile reloads, loop
devices) and none from the driver: host noise during the campaign, which the interleaved, paired design absorbs.
Default power mode; the clock was not pinned.

| mode | per drain, W2 (1 added) | W4 (3 added) | W8 (7 added) | OLS slope (180 pairs) | per maskwrite, K4 (128 added) | K16 (512 added) |
|---|---|---|---|---|---|---|
| off | +3.764 us [+1.921, +4.63], 49+/11- | +1.937 us [+1.67, +2.291], 56+/4- | +2.233 us [+2.037, +2.376], 59+/1- | +2.12 us | +94.61 ns [+88.2, +105.5], 60+/0- | +107.7 ns [+106, +110.3], 60+/0- |
| column | +1.436 us [+1.11, +2.021], 45+/15- | +2.102 us [+1.543, +2.386], 55+/5- | +2.066 us [+1.886, +2.134], 59+/1- | +1.993 us | +115.7 ns [+111.5, +122.4], 59+/1- | +113.4 ns [+111.8, +114.4], 60+/0- |

Levels (median q10): `off` w1/w2/w4/w8 134.57 / 138.31 / 140.18 / 150.61 us, k4/k16 147.06 / 190.63 us; `column`
116.77 / 117.28 / 122.25 / 131.50 us, 132.93 / 175.61 us. The op arms are monotone in K on both modes. A/A
(`d1_r17_c8_off_ps1` - `m0_r17_c8_off_w1`, identical builds): -0.3845 us [-1.57, +0.8], 28+/32-, contains 0.

**Reading.** An enable-epoch drain, with its un-overlapped chain time (RT + Te), costs +2.12 us (`off`) and
+1.993 us (`column`) here by the OLS slopes, in line with the ~1.8-2.5 us rung 18 reads; as on rung 18, `off`'s W2
figure is the largest (the nonlinearity hypothesis in the rung 18 README). A pre-push `maskwrite32` costs +107.7 ns
(`off`) and +113.4 ns (`column`) at K16; unlike rung 18, K4 does not read higher than K16 on `off`.

## G1 (merge-enable) on this design: no change (2026-09-26)

`MERGE_ENABLE=1` (aiecc `--ctrlpkt-merge-enable`; rung 19 README, "G1: merge-enable") changes no rung 17 build: all
24 `g1_r17_*` arms are byte-identical to their `c0_` (serial arms have no enable phase; every shim-parallel
configuration keeps its enable epoch, remark "core (0, 2) not proved gated").

**Why: the checker proves no core** (0 of 8 / 16 / 32 on every arm). Reason: "a side effect before the gating
acquire: `scf.index_switch`". The core's first acquire is its produce acquire on the C buffer, which does not gate
(the lock starts at its depth); it then selects the output buffer (`scf.index_switch`) and calls `zero_i32` on it
before its first acquire that waits on host-fed input. The checker admits no side effect before the gate, own-tile
ones included, so no rung 17 configuration can merge.
