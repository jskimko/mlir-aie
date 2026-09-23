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
`--cols` flag (`COLS` in the Makefile): 2 is the device-verified fixture; 4 and 8 widen
it into offline congested vehicles (`N` grows with `COLS` to hold `N % (n*cols) == 0` --
64 up to 4 columns, 128 at 8). One `aiecc --get-full-elf --reconfig-method=ctrlpkt` call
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
(which routes only under blind pinning), still needs a host that drives four columns.

## Gates

```
make run         # device: dense 2-column matmul via ctrlpkt (auto-packetize + freeze), C = A @ B
make wall        # negative gate: AUTOPKT=0 -> per-column shim-MM2S wall
make wall-auto   # positive gate: auto-packetize (default-on) routes the same design
```

`run`/`wall`/`wall-auto` refuse at `COLS != 2` (parse-time `$(error ...)`): `test.cpp` is
sized for the `COLS=2` device fixture, so the `COLS=4|8` vehicles below are compile-only.
The micro-tile and `M/K` are pinned in `gen.py` for a bounded device test; the mechanism
(one boundary-packetized shim leg per column + freeze) is column-count independent.

## Knobs

| knob | values | default | effect |
|---|---|---|---|
| `COLS` | 2, 4, 8 | 2 | `n_aie_cols` (`gen.py --cols`). 2 is the device-verified fixture; 4 and 8 are offline congested vehicles (`run`/`wall`/`wall-auto` refuse them). |
| `CTRL_MCAST` | off, column, span, array | off | `--ctrlpkt-multicast=<mode>` -- control-packet multicast grouping (aiecc `--help`). |
| `PIN` | adapt, blind, off | adapt | `--ctrlpkt-pinned-overlay=<mode>` -- control-overlay pinning mode. |
| `PARALLEL_SHIMS` | 1, 0 | 1 | control delivery schedule: 1 shim-parallel, 0 serial (`--ctrlpkt-parallel-shims=false`; artifacts `overlay_1_ctrlpkt_ser.*`, and `make run` finds them). |

`BUILDDIR` (default `build`) lets every `COLS`/`CTRL_MCAST`/`PIN`/`PARALLEL_SHIMS`
combination build out of this one rung dir with no collisions, e.g.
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
row 5 and descends column 1. It does not run along the shim row, because data
holds those channels. With its prefix phase (rung 19 README, step 3) `span`
multicasts across both columns, 22.7% below `column`.

## COLS=4|8 offline congested vehicles (2026-09-23, npu2, compile-only)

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
| 4 | span | adapt | fails: `aie.packet_rules` slave port rules exceed the 4-slot limit (4 + 1) |
| 4 | span | blind | builds |
| 8 | off | adapt | builds |
| 8 | column | adapt | builds |
| 8 | span | adapt | builds |

At `COLS=4`, `span`'s cross-column net (the same shape that routes at `COLS=2`) pushes a
slave port over aiecc's 4-slot packet-rule ceiling under adaptive pinning; `PIN=blind`
clears it. At `COLS=8` the same `span` net builds under the default `PIN=adapt`.
