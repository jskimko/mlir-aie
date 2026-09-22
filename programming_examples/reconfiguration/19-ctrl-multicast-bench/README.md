<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Rung 19 -- within-column control-multicast device make-or-break

The DEVICE make-or-break (P28 gating) for **within-column control multicast** on
npu2 (AIE2P): can a real overlay whose control DELIVERY leg multicasts the
reconfigure to N core tiles in one column actually DELIVER the control payload to
all N rows? A refutation (it does not deliver / it wedges) is a first-class
result, not a failure.

## The design

`gen.py` emits ONE resident reconfigure design:

```
shim(0,0) --1 MM2S--> memtile(0,1) --split--> FANOUT cores (0,2)..(0,1+FANOUT)
FANOUT cores --join--> memtile(0,1) --1 S2MM--> shim(0,0)
```

Each core does the SAME pure in-core scalar `out = in + 11*i` (rung 18's oracle,
NO external kernel), so every controlled core receives IDENTICAL reconfigure
content -- the precondition that makes ONE control-packet MULTICAST a
semantically valid delivery vehicle. Column 0 has exactly one shim ingress + one
egress leg, so the resident control overlay gets a clean shim channel (no
auto-packetize contention) and the ctrlpkt per-column bd_chain resolves to a
single channel.

`--fanout N` sets the number of controlled core rows (rows 2..1+N; npu2 has 4
core rows, so N in 1..4). npu2 is row 0 shim, row 1 memtile, rows 2..5 cores.

## The flag and how it is wired

`CTRL_BCAST=within-col` (default) makes `aiecc` thread Task 4's
`--control-broadcast=within-col` into the `AIEGenerateColumnControlOverlay` pass,
so the column's control delivery leg (shim MM2S -> TileControl) collapses to ONE
multi-dest `packet_flow` (a within-column vertical multicast spine).
`CTRL_BCAST=off` is the byte-identical per-tile single-dest baseline.

`aiecc` did not forward this option before (its overlay-pass pipeline string is
hardcoded in `tools/aiecc/IRTransforms.h`); this rung's task added the
`--control-broadcast` aiecc flag (`tools/aiecc/CommandLineOptions.h`) plus a fix
so `AIEGenerateColumnControlOverlay` stamps the trunk shim channel on EVERY
multicast-group tile (not just the representative) -- without which the within-col
build fails downstream in `AIECtrlPacketToDma` (`column resolves to multiple shim
channels`).

## Build + run

```sh
# offline overlay + host, then ONE device dispatch of config 1
make -C programming_examples/reconfiguration/19-ctrl-multicast-bench METHOD=ctrlpkt
make -C programming_examples/reconfiguration/19-ctrl-multicast-bench run   # health-gate first!

# the per-tile single-dest control BASELINE (proves the design/geometry deliver)
make -C programming_examples/reconfiguration/19-ctrl-multicast-bench CTRL_BCAST=off run
```

`run` dispatches `main:config_1..NUM` in turn after `main:init` stands up the
resident overlay, re-arming the input and the sentinel before each. `test.cpp`
POISON-prefills the output, fills a DISTINCT input per core row, and classifies
each row's output slice: `== in+11*i` DELIVERED, `== POISON` transport-incomplete
(which row localizes the freeze), else mis-delivery. ONE dispatch per config and
the first failing config STOPS the run -- no retry (no `xrt-smi reset` on this
box). `xrt-smi validate --run gemm` is the intended health gate but needs a
validation archive this box does not have; the `CTRL_BCAST=off` arm on the same
design is the health gate used instead, and it is the stronger control anyway --
same column, same shim channel, same overlay machinery.

A wedged reconfigure leaves its command in flight, which XRT surfaces either as
a non-completed wait or as a THROW from `wait()`, and destroying a run in that
state aborts the process. `test.cpp` catches the throw and deliberately leaks the
run object on the wedge path, because the per-row sentinel read-back is the one
diagnostic this rung exists to produce.

## Result (2026-09-22, npu2, ctrlpkt)

| fanout | configs | `CTRL_BCAST=within-col` | `CTRL_BCAST=off` (per-tile baseline) |
|---|---|---|---|
| 2 | 1 | 2/2 DELIVERED | 2/2 DELIVERED |
| 2 | 2 | 2/2 on BOTH configs | -- |
| 3 | 1 | **0/3 -- every row POISON, dispatch wedged** | 3/3 DELIVERED |
| 4 | 1 | **0/4 -- every row POISON, dispatch wedged** | 4/4 DELIVERED |

So the within-column control broadcast **delivers at fanout 2 and survives
multiple configs** (config 2 genuinely reprograms both rows to `out=in+22`; a
stale config 1 would read as a mismatch against the re-armed sentinel), and
**wedges at fanout >= 3**: `main:init` completes, `main:config_1` never does, and
EVERY row stays POISON -- the reconfigure reaches no core at all, not a partial
or crossed delivery. The same design delivers per-tile at every fanout, so the
failure is in the BROADCAST, not the 3-/4-core geometry. Device health was
re-verified with the `off` arm after each wedge.

This supersedes the 2026-09-17 entry (multicast wedged at fanout 2, `0/2`): the
common-positional-prefix dedup fixed that case, and the wall moved to fanout 3.

### The emission is shape-correct at every fanout

Offline, from `ctrlpkt_expanded_seq_main_config_1.mlir` and the shipped
`full_elf_main_config_1.ctrlpkt.bin`:

| fanout | ctrl packets (off) | (bcast) | broadcast prefix | per-tile residual | payload bytes off -> bcast |
|---|---|---|---|---|---|
| 2 | 268 | 199 | 69 | 130 (65/member) | 4328 -> 3136 (-27.5%) |
| 3 | 397 | 259 | 69 | 190 (63/member) | 6432 -> 4048 (-37.1%) |
| 4 | 534 | 327 | 69 | 258 (65/member) | 8632 -> 5056 (-41.4%) |

The broadcast prefix is a CONSTANT 69 packets and the residual is ~64 packets per
member at every fanout -- the same shape that works at fanout 2 -- and the routed
overlay forks the spare multicast id to TileControl and North at every
intermediate row (`ctrlpkt_npu_lowered.mlir`). So the wedge is not the dedup's
shape and not a lost routing fork; what changes past fanout 2 is only the number
of destinations the control trunk must serve. NUM=2 doubles both arms exactly, so
the per-config saving holds across configs.

The durable record for this line -- the standing verdict, the per-entry history
and the mechanism's rationale -- is the vault lab note `lab-ctrl-multicast-microbench`
(vault `3-lab/ctrl-pkt/`; topic `topic-control-broadcast`, hub `ctrl-pkt`). This README stays the
engineering tracker: what the rung is, how to build and run it, and what the runs
returned.

## Offline multicast masterset check (independent)

`gen.py --emit-ctrl-spine` emits a standalone hand-authored control MULTICAST
spine + its FileCheck lines; `make checkspine` / `make spinesweep` lower it through
the control-freeze + pathfinder passes and prove the N destinations collapse onto
ONE `is_ctrl_pkt_overlay` masterset at the shim (a genuine switchbox multicast).
This is the routing-substrate proof, independent of the device design above.
