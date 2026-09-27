<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Rung 19 -- column control-multicast device make-or-break

The DEVICE make-or-break (P28 gating) for **column control multicast** on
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

`CTRL_MCAST=column` (default) makes `aiecc` thread Task 4's
`--ctrlpkt-multicast=column` into the `AIEGenerateColumnControlOverlay` pass,
so the column's control delivery leg (shim MM2S -> TileControl) collapses to ONE
multi-dest `packet_flow` (a column vertical multicast spine).
`CTRL_MCAST=off` is the byte-identical per-tile single-dest baseline.

`aiecc` did not forward this option before (its overlay-pass pipeline string is
hardcoded in `tools/aiecc/IRTransforms.h`); this rung's task added the
`--ctrlpkt-multicast` aiecc flag (`tools/aiecc/CommandLineOptions.h`) plus a fix
so `AIEGenerateColumnControlOverlay` stamps the trunk shim channel on EVERY
multicast-group tile (not just the representative) -- without which the column
build fails downstream in `AIECtrlPacketToDma` (`column resolves to multiple shim
channels`).

## Build + run

```sh
# offline overlay + host, then the gated timed cycle over config 1..NUM
make -C programming_examples/reconfiguration/19-ctrl-multicast-bench METHOD=ctrlpkt
make -C programming_examples/reconfiguration/19-ctrl-multicast-bench run   # health-gate first!

# the per-tile single-dest control BASELINE (proves the design/geometry deliver)
make -C programming_examples/reconfiguration/19-ctrl-multicast-bench CTRL_MCAST=off run
```

The interface was renamed on 2026-09-22 to call the mechanism by what it is, a
multicast (one stream to a selected subset of tiles): `--control-broadcast=within-col`
is now `--ctrlpkt-multicast=column`, `--ctrlpkt-parallel-columns` is
`--ctrlpkt-parallel-shims`, and this rung's `CTRL_BCAST` is `CTRL_MCAST`
(artifacts tagged `_mcast`). The prefix-cap probe (`--control-broadcast-max-prefix`,
`BCAST_MAX_PREFIX`) was removed afterwards: it existed only for the flow-control
experiment below, whose conclusion the BD root cause superseded. Sections below use
the new names throughout, including for runs taken before the rename.

`CLASS=dma|switch` reconfigures a different class on the same design (see
"Class coverage" below); `make bdcheck` is the free offline BD check.

`run` dispatches `main:config_1..NUM` in turn after `main:init` stands up the
resident overlay, re-arming the input and the sentinel before each. `test.cpp`
POISON-prefills the output, fills a DISTINCT input per core row, and classifies
each row's output slice: `== in+11*i` DELIVERED, `== POISON` transport-incomplete
(which row localizes the freeze), else mis-delivery. The configs are cycled by
the shared measurement engine (`reconf_bench` in `common/harness.h`): `WARMUP`
untimed then `ITERS` timed passes, every dispatch -- warmup included -- gated
on the per-row check, so the reported latency counts only correct dispatches.
The first failing dispatch prints its per-row classification and STOPS the run
with no `METRICS` line -- no retry (no `xrt-smi reset` on this box).
`xrt-smi validate` is the device-liveness health gate and WORKS on this box as of
XRT 2.25.0 (it needed a validation archive the box lacked on the earlier stack).
It is independent of this design, so it separates "the whole NPU is wedged" from
"this column is wedged" -- which the `off` arm cannot. The `CTRL_MCAST=off` arm on
the same design remains the stronger control for the resource actually under
suspicion: same column, same shim channel, same overlay machinery. Use both.

A wedged reconfigure leaves its command in flight, which XRT surfaces either as
a non-completed wait or as a THROW from `wait()`, and destroying a run in that
state aborts the process. `test.cpp` catches the throw and deliberately leaks the
run object on the wedge path, because the per-row sentinel read-back is the one
diagnostic this rung exists to produce.

### Latency knobs: `PAD` and the statistics targets

`PAD=N` (with `PADTILE=core`) gives every core a zero-initialized N-int32 buffer,
so each config also writes N words into every core's data memory; the result is
unchanged. The pad is identical on every core, so under `CTRL_MCAST=column` it
rides the multicast prefix and is written once per column rather than once per
tile: `PAD` sweeps the multicast SAVING, not only the payload. Fanout 4, NUM=2,
config 1 `ctrlpkt.bin`:

| PAD | off | column | saving |
|---|---|---|---|
| 0 | 8632 | 5056 | 3576 |
| 1000 | 32632 | 11056 | 21576 |

`PAD=0` emits byte-identically to a build without the knob, for every class and
for `gen.py --const` (which takes `--pad` too). `make stats` / `padstats` run the
common statistics sweep; this rung's design knobs ride along in its sub-makes.

Smoke (2026-09-22, fanout 4, NUM=2, PAD=1000, default power mode, 1 warmup + 6
timed): both arms deliver every row on every dispatch, `off` median 103 us
[97% CI 79-172], `column` 75 us [72-132]. The intervals overlap and the clock is
not pinned, so this is a liveness check, not a latency result.

## Class coverage (2026-09-22, npu2, ctrlpkt, NUM=4 and 8) — DELIVERS FOR EVERY CLASS

`CLASS=core|dma|switch` (gen.py `--class`) picks which reconfiguration class
config `i` varies on the same fanout design:

| class | per-config knob | held |
|---|---|---|
| `core` (default) | add constant, `out = in + 11*i` | DMA, route |
| `dma` | every core's output `dimensionsToStream`, rung 03's `PATTERNS[(i-1) % 4]` on a 16-element slice (`NELEM=16`) | add = 100, route |
| `switch` | core `r` consumes input slice `(r + i-1) % FANOUT` | add = 100, DMA, the set of controlled rows |
| `full` | all three at once (rung 08's composition): `out = in[(r+i-1) % FANOUT][order_i] + 11*i` (`NELEM=16`) | the set of controlled rows |

The switch class is a ROTATION, not rung 04's walk: a walk moves the one source
tile per config, which leaves no multi-tile group to multicast to; a rotation
keeps the group fixed and moves only the memtile->core routes. `CLASS=core` emits
byte-identical designs to the pre-knob generator (fanout 2 and 4, configs 1-2).

```sh
make CLASS=dma FANOUT=4 NUM=4 bdcheck run
make CLASS=dma FANOUT=4 NUM=4 CTRL_MCAST=off run
```

**Delivery (NUM=4).** All 18 arms (3 classes x fanout 2/3/4 x `column`/`off`) deliver
on all 4 configs, every row, one dispatch per config. Adjacent configs produce
different outputs on every row (the DMA arms cycle identity / 4x4 / 2x8 / 8x2
transposes, the switch arms rotate which row's input each core reads), so a
stale config reads as MIS-DELIVERY rather than passing. `xrt-smi validate`
passed before and after.

**Composition and repeated reconfiguration (NUM=8).** All 24 arms (`core`,
`dma`, `switch`, `full` x fanout 2/3/4 x `column`/`off`) deliver on all 8
configs, every row; `xrt-smi validate` passed before and after. Eight configs
cycle the DMA patterns and the switch rotation past their period, so config 5
returns every `dma` arm and the fanout-2/4 `switch` arms to config 1's exact
state after three others; every `full` config changes the add, the layout and
the source row at once, so a config applied only in part reads as a wrong value.
`make bdcheck` checks every config of the overlay (8 x 24, 0 violations).

**Serial delivery (`PARALLEL_SHIMS=0`, NUM=8).** Multicast now also works with
`--ctrlpkt-parallel-shims=false`. All 24 arms deliver on all 8 configs, every
row, `xrt-smi validate` before and after. With multicast on, the serial and
shim-parallel payloads are byte-identical (96 of 96 configs), so the saving is
the same. Two changes made this work. The per-tile sort and the dedup now run
whenever multicast is on, not only under shim-parallel delivery; before, serial
delivery built the multicast routes but shipped the full per-tile payload. And
the serial lowering batches control packets on the tile AND the routing id, as
the shim-parallel lowering's BD key already did. Without the second change the
serial path fuses the representative's 295-word multicast run with its 24-word
residual into one 319-word transfer -- the same fusion that wedged fanout >= 3
in the shim-parallel path -- which `make bdcheck` flags (it reads serial
`dma_memcpy_nd` transfers as well as BD chains).

**Saving and shape** (config 1; every config is the same size):

| class | fanout | payload off -> mcast | prefix / member | where the per-config delta lives |
|---|---|---|---|---|
| core | 2 / 3 / 4 | 4328->3136 (-27.5%) / 6432->4048 (-37.1%) / 8632->5056 (-41.4%) | 69 | core program memory -- in the prefix |
| dma | 2 / 3 / 4 | 5144->3544 (-31.1%) / 7656->4456 (-41.8%) / 10264->5464 (-46.8%) | 86 | core-tile DMA BDs -- in the prefix |
| switch | 2 / 3 / 4 | identical to core | 69 | core-tile stream-switch registers -- in the residual |

`class_shape.py <off.prj> <column.prj> NUM` produces the attribution. In
every class the residual is ONLY core-row stream-switch writes (24 / 48 / 80
packets at fanout 2 / 3 / 4); program memory, locks, core control and DMA BDs
are identical across members and multicast.

* **DMA is not per-tile.** Every member runs the same pattern with the same
  buffer addresses and locks, so its BD writes are byte-identical across tiles
  and the DMA delta rides the multicast. Its larger prefix (86 vs 69) is mostly
  the 16-element loop's bigger core program (42 vs 25 program-memory writes),
  not the DMA delta (6 writes per tile), so the extra saving is not a DMA effect.
* **Switch deltas stay per-tile.** A reroute rewrites which switch registers each
  core writes (58 of 64 differing writes at fanout 4 are a different register in
  the same position) without changing how many, so the prefix is untouched and
  the saving equals core's. The multicast never carries the switch delta itself.

**BD invariant.** `make bdcheck` (`check_bd_ids.py`) walks each config's shipped
payload packet by packet and asserts every BD starts on a packet boundary and
carries one packet id: 0 violations and full coverage on every arm. It goes
red (1 violation, also on a later config) when the recorded pre-fix fusion -- the 295-word multicast
BD merged with the representative's 36-word native residual -- is injected.

## Result (2026-09-22, npu2, ctrlpkt) — DELIVERS AT EVERY FANOUT

| fanout | configs | `CTRL_MCAST=column` | `CTRL_MCAST=off` | payload off -> mcast |
|---|---|---|---|---|
| 2 | 1 | 2/2 DELIVERED | 2/2 DELIVERED | 4328 -> 3136 (-27.5%) |
| 3 | 1 | 3/3 DELIVERED | 3/3 DELIVERED | 6432 -> 4048 (-37.1%) |
| 4 | 1 | 4/4 DELIVERED | 4/4 DELIVERED | 8632 -> 5056 (-41.4%) |
| 4 | 2 | 4/4 on BOTH configs | -- | (doubles exactly) |

Within-column control multicast now covers **all four** of npu2's core rows, across
multiple configs, and the payload saving the mechanism exists for is realizable at
every fanout. The `off` baseline is byte-identical to before this fix.

**The wall was ours, in the BD layer.** Everything below this line up to the root
cause section is the investigation that got there; the fanout>=3 wedge it describes
is FIXED and those intermediate verdicts are superseded. See
"Root cause: BD boundary must follow the ROUTING ID" below.

### The emission is shape-correct at every fanout

Offline, from `ctrlpkt_expanded_seq_main_config_1.mlir` and the shipped
`full_elf_main_config_1.ctrlpkt.bin`:

| fanout | ctrl packets (off) | (mcast) | multicast prefix | per-tile residual | payload bytes off -> mcast |
|---|---|---|---|---|---|
| 2 | 268 | 199 | 69 | 130 (65/member) | 4328 -> 3136 (-27.5%) |
| 3 | 397 | 259 | 69 | 190 (63/member) | 6432 -> 4048 (-37.1%) |
| 4 | 534 | 327 | 69 | 258 (65/member) | 8632 -> 5056 (-41.4%) |

The multicast prefix is a CONSTANT 69 packets and the residual is ~64 packets per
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

### The ceiling is not a driver-stack artifact (XRT 2.25.0 re-run)

> **SUPERSEDED** by the root cause below (BD/routing-id boundary). Kept as the
> investigation record: what it eliminated still holds, its verdict does not.


The whole table above was taken on the pre-2.25.0 stack, and the named suspect --
completion/TCT accounting -- lives in exactly the layer that then changed. So the
wall was re-derived rather than inherited. The box was updated to XRT `2.25.0`
(built 2026-09-22 08:27, hash `3923b2b5`), amdxdna `2.25.0_20260922` (`31c01f20`),
NPU firmware `1.1.2.65`; every arm was rebuilt from a removed `build_*` dir, and
`test.exe` resolves `libxrt_coreutil.so.2` to the new install.

The rebuild reproduces the recorded emission EXACTLY -- 199/268, 259/397, 327/534
control packets and 3136/4328, 4048/6432, 5056/8632 payload bytes at fanout
2/3/4 -- so the design is byte-for-byte the one that produced the table and the
stack is the only variable that moved.

| fanout | configs | `column` | `off` | vs. old stack |
|---|---|---|---|---|
| 2 | 1 | 2/2 DELIVERED | -- | same |
| 2 | 2 | 2/2 on BOTH configs | -- | same |
| 3 | 1 | **0/3 -- every row POISON, wedged** | 3/3 DELIVERED | same |
| 4 | 1 | **0/4 -- every row POISON, wedged** | 4/4 DELIVERED | same |

Identical at every point. `xrt-smi validate` passed before the campaign and after
each wedge (gemm 51.0 TOPS, latency 51-52 us, throughput 70.5-83.0 kop/s), so the
device stayed healthy throughout and no wedge poisoned it.

**What this buys.** The fanout-2 ceiling is a property of the mechanism, not of
the driver stack it was discovered on -- the verdict is now cross-validated on an
axis orthogonal to the one that produced it. It also weakens the standing suspect:
XRT, the kernel driver and the firmware were all replaced and the behavior did not
move by a single row, which is hard to reconcile with a defect owned by driver-side
completion accounting (it does not exonerate that layer -- an unchanged code path
inside it could still own the wall -- but it is no longer the first place to look).

**A new lead.** `timed_dispatch` issues ONE `run.wait(60000 ms)`, yet both wedges
returned non-completed after ~4.1 s (4119840 us at fanout 3, 4076972 us at fanout
4) and took the TIMEOUT path, not the throw path. The host budget did not expire;
something below it drove the command to a terminal non-completed state early, and
the two fanouts agree to within 1%, which looks like a fixed watchdog rather than
a race. The host discards the `ert_cmd_state` -- printing it would name the
runtime's own verdict on the command, and that is the cheapest next probe.

### Root cause: the trunk supports exactly ONE fork point

> **SUPERSEDED** by the root cause below (BD/routing-id boundary). Kept as the
> investigation record: what it eliminated still holds, its verdict does not.


"Fanout 2" was never the real variable. On contiguous rows the destination count,
the fork count, the highest row touched and the trunk depth all move together --
in a linear column a multicast's fork count is always `dests - 1` -- so every
earlier statement conflated four candidate causes. `--depth D > FANOUT` separates
them: it lifts the LAST controlled core to row `1+D` and leaves the rows below it
as pass-throughs, holding the destination and fork counts while the trunk gets
deeper.

| dests | rows | forks | pass-throughs | result |
|---|---|---|---|---|
| 2 | 2,3 | 1 | 0 | DELIVERS |
| 2 | 2,4 | 1 | 1 (row 3) | DELIVERS |
| 2 | 2,5 | 1 | 2 (rows 3,4) | DELIVERS |
| 3 | 2,3,4 | 2 | 0 | **WEDGES** |
| 3 | 2,3,5 | 2 | 1 (row 4) | **WEDGES** |
| 4 | 2,3,4,5 | 3 | 0 | **WEDGES** |

A two-destination trunk delivers at EVERY span, including rows 2..5 across the
whole column with two pass-through hops. A three-destination trunk wedges at
every geometry tried. So trunk depth, span, pass-through hops, row identity and
the 3-/4-core design are all cleared; what remains is the **number of fork points
on the control multicast trunk, and the supported number is one**.

Every destination starves (all rows POISON), not just the ones past the second
fork, which is what head-of-line blocking at the FIRST fork looks like: the
switchbox cannot release a multicast packet until every master in the set accepts
it, so a stalled second fork backpressures the first and the whole trunk stops.
*Why a second chained fork stalls is a hypothesis, not a measured fact* -- the
device gives no finer signal than the driver's TDR timeout, which reports no
fatal error and no exception.

**This is an efficiency ceiling, not a capability wall.** The mechanism is not
dead at 3+ tiles: a column can carry SEVERAL single-fork trunks (two spare ids,
two trunks, two tiles each) to cover 4 tiles at a 2x dedup instead of 4x. That is
the obvious next rung, and it needs no new capability -- only more spare ids.

Reproduce: `make FANOUT=2 DEPTH=4 run` (delivers, rows 2 and 5) against
`make FANOUT=3 DEPTH=4 run` (wedges, rows 2, 3 and 5).

### The ceiling is STRUCTURAL, not flow control

> **SUPERSEDED** by the root cause below (BD/routing-id boundary). Kept as the
> investigation record: what it eliminated still holds, its verdict does not.


The natural reading of a stalled fork chain is backpressure: a switchbox cannot
release a multicast packet until every master in the set accepts it, so a stalled
second fork would throttle the first and the trunk would seize once enough
packets were in flight. That predicts a payload threshold. There is none.

A prefix-cap probe (`--control-broadcast-max-prefix=N`, since removed) capped the
multicast positional prefix at N packets per aligned block; positions past the
cap stay per-tile on their native ids, byte-wise indistinguishable from a
divergent position, so every member's applied stream is unchanged and only the
multicast payload shrinks. `N=0` is uncapped and verified byte-identical to the
recorded build.

| fanout | cap | packets on the trunk | result |
|---|---|---|---|
| 3 | uncapped | 69 | WEDGES |
| 3 | 1/block | **2** | **WEDGES** |

A 34x smaller multicast payload wedges identically -- same all-rows-POISON, same
~4.1 s TDR. **A two-fork trunk cannot deliver even one packet per block.** The
defect is in the route, not in what flows through it, so congestion, buffering
and head-of-line blocking are all out.

Taken with the geometry sweep above, the isolation is: a control-packet multicast
trunk carrying **more than one fork point does not deliver on this hardware, at
any payload size and any geometry**, while the identical routing is emitted
correctly and a single-fork trunk delivers across the full column height.

What remains unseparated, and would need switchbox register-level visibility that
`xrt-smi` does not expose (its only AIE report is `aie-partitions`):
1. the hardware/firmware does not support chained packet-multicast forks on the
   TileControl path at all;
2. the chained-fork masterset is mis-ENCODED at the register level while looking
   correct in MLIR (decode by round-trip before trusting the encoding);
3. every fork in every failing arm lands on the SAME arbiter+msel index
   (`a5m3`), so two chained forks may alias on that index -- confounded with
   having two forks at all, and separable only by forcing one fork onto a
   different amsel.

(3) is the cheapest next probe. None of them change the engineering conclusion:
one fork per trunk, and cover a column with several trunks.

### The deadlock model, and what the multicast assumed

> **SUPERSEDED** by the root cause below (BD/routing-id boundary). Kept as the
> investigation record: what it eliminated still holds, its verdict does not.


Four facts about the control-packet substrate, from the toolchain's own sources,
govern what a multicast can do here:

* **Ids are tile ADDRESSES.** `AIEAssignTileCtrlIDs` gives each controlled tile a
  5-bit controller id and a control packet's routing id IS that id; the overlay
  fails loud rather than bake id 0, because an unaddressed control route wedges
  in-band delivery.
* **Delivery** is shim DMA -> TileControl with `keep_pkt_header = true`, so the
  consuming tile sees the id the packet arrived under.
* **The payload** ships as ONE `bd_chain` per column, **one BD per tile**, over a
  single shim channel, `issue_token = true` -> exactly ONE chain-tail TCT.
* **Completion** is that one token. The overlay can route each tile's CTRL port
  South as a per-row completion leg, but `route-shim-to-tct` defaults to
  `shim-only` and `aiecc` never overrides it, so **core rows have no return
  path**. The host waits on the shim chain draining, nothing else.

The last two are the deadlock. A multicast fork is synchronised -- a switchbox
cannot release a packet until EVERY master in the set accepts it -- so one
destination that never accepts stops the trunk, the chain never drains, the one
token is never issued, and the host blocks forever. That is the ~4 s TDR with no
fatal error and no exception. `AIEAssignRuntimeSequenceBDIDs` already guards this
failure class ("TCT imbalances that deadlock the host") on the runtime-sequence
side; nothing does the equivalent reasoning for the multicast case.

**What the cited proof actually proved.** `AIEGenerateColumnControlOverlay`
describes the fold as "exactly the proven `pinned_adapt_coherent` topology". That
proof is `test/dialect/AIE/pinned_adapt_coherent.mlir` -- a FileCheck on emitted
MLIR asserting the shim drives one coherent control master. It carries 4
TileControl dests and 3 forks and has **never been run on hardware**. Nor is
there precedent elsewhere: every multi-dest TileControl `packet_flow` in this
tree is a compile-time test or this rung's own build output, so there was no
working reference to strip down from.

**Which reframes the question.** The multicast rides a SPARE id chosen to address
no tile (so a member's residual is not absorbed into the multicast masterset and
cross-written), which means every destination must accept a packet it is not
addressed to. That assumption carries the whole mechanism and is verified nowhere
except against our own router -- so **two destinations working may be the anomaly**,
and "may a TileControl port be one of several synchronised multicast destinations
at all?" is a SPEC question, not another sweep. Read the AIE2P control-packet
handler reference before more probing.

The deadlock-free directions being explored (ranked, with costs) are recorded in
the vault topic note `topic-control-broadcast`; the cheapest two are the per-row
completion leg -- a default of our own mechanism that has never been varied -- and
tiling several single-fork trunks across a column, whose shape is already
device-proven.

### Round-trip decode: the registers are correct; the arbiter split is the difference

> **SUPERSEDED** by the root cause below (BD/routing-id boundary). Kept as the
> investigation record: what it eliminated still holds, its verdict does not.


Two more hypotheses died here, and the survivor gained register-level support.

**The spare id was outside the vetted space (fixed; not the cause).**
`getTileToControllerIdMap` states its controller-id combinations are "chosen to
avoid packet flow deadlock due to single-level LUT bit-masking on packet header",
and every id it hands out is >= 7. `pickSpareCtrlPktId` scanned up from 1 and
picked **id 1** -- never re-vetted against that property -- which degraded the
switchbox rule COVER: a sparse low id forces a wide mask (`mask=1`, i.e. EVERY
ODD id, at the memtile; `mask=3` at a core row). The scan now runs DOWN from 31
and never below 7, so the spare lands in the high cluster the controller ids
already occupy. Spare id is now 28 and the covers are exact (`mask=31 val=28` at
both fork tiles). **Fanout 3 still wedges; fanout 2 still delivers.** Kept as
hygiene -- it removes a real hazard the pathfinder has a guard for -- but it is
NOT a fix.

**The resident overlay's registers are programmed correctly.**
The overlay's switchbox config is programmed by `ctrl_pkt_overlay.pdi` at
`main:init`. Decoding that PDI's column-0 stream-switch writes against the AM025
register database (`Configuration[6:0] = {msel_enable[6:3], arbiter[2:0]}`):

| row 3 master | fanout 2 (delivers) | fanout 3 (wedges) |
|---|---|---|
| `Tile_Ctrl` | `0x45` -> **arb 5**, msels {3} | `0x4D` -> **arb 5**, msels {0,3} |
| `North` | `0x44` -> **arb 4**, msels {3} | `0x55` -> **arb 5**, msels {1,3} |

Every fork is correct in silicon-facing registers: at fanout 3 rows 2 and 3, both
`Tile_Ctrl` and `North` carry **msel 3 on arbiter 5**, so the fork's two masters
share one amsel exactly as a multicast requires. No dropped destination, no
over-claiming slot mask, `Master_Enable`/`Packet_Enable` set throughout, and
**zero mixed-arbiter mastersets out of 288** -- so the `AIERT.cpp` last-arbiter-
wins hazard (upstream #3708's bug class) cannot be biting. What we emit is what
gets programmed; "MLIR-correct but register-wrong" is dead.

**What the decode DOES show** is the one structural difference, independent of
the MLIR: fanout 2 splits row 3's two master ports across **arbiters 4 and 5**;
fanout 3 puts **both on arbiter 5**, with three slots (msel 0, 1, 3) feeding it.
That is the oversubscribed-arbiter regime, confirmed at register level.

### The surviving hypothesis: arbiter grant held until TLAST

> **SUPERSEDED** by the root cause below (BD/routing-id boundary). Kept as the
> investigation record: what it eliminated still holds, its verdict does not.


Upstream PR #3702, "Avoid sharing a stream-switch arbiter between packet flows
that can deadlock" (merged 2026-09-10), is **absent from this tree** (no
`test/create-packet-flows/arbiter_*.mlir`, no hazard analysis in
`AIECreatePathFindFlows.cpp`, local `main` at `b20636491`). Its problem statement:
an arbiter "grants one slave port at a time and **holds the grant until tlast**",
so a stalling flow blocks a co-tenant that still has to leave the switchbox --
described as hanging a real workload on npu2, and explicitly invisible to static
packet-flow analysis.

This is the only hypothesis still standing, and it explains what the others could
not: why payload size is irrelevant (grant-driven, not volume-driven), and why
fanout 2 delivers at *every* span (its terminating row gets an arbiter split).

Note the earlier "STRUCTURAL, not flow control" verdict was reached on evidence
that swapped XRT, the driver and the firmware but **never the compiler** -- the
one layer #3702 touches. The byte-identical re-emission cited as proof the design
did not move is equally proof the arbiter assignment did not move.

**Local arbiter separation is not expressible.** `MasterSetOp::verify` enforces
"a master port can only be tied to one arbiter", and `assignPortsToAmsel` pins a
port on first claim. At a fork the multicast necessarily shares `TileControl:0`
with that row's residual and `North:k` with the transit residuals, so port sharing
forces the arbiter. Testing the hypothesis therefore requires the compiler fix,
not a local knob.

### Root cause: BD boundary must follow the ROUTING ID, not just the address

The ctrlpkt path already documents a hardware routing REQUIREMENT in
`AIECtrlPacketToDma.cpp`: a shim control BD is ONE TLAST-delimited AXI-stream
packet, and the stream switch routes all of it "to a single tile by the first
header after the preceding TLAST" (AIE2P ArchSpec 4.3.2 / 3.7.5 / 4.3.3). Hence
one BD per tile -- "merging even 2 tiles/BD fails" -- and the stated invariant
that **per-tile BD boundaries align exactly with the pkt_id boundaries**.

Control multicast silently broke that invariant. `buildGroups` keys BD merging on
the packet's ADDRESS `(col,row)`, while the dedup retags a common packet's
`mcast_pkt_id` to the group's spare id and leaves its address on the
representative tile. So the representative's block is:

```
tile(0,2)  MCAST-28  x68     <- multicast prefix, spare multicast id
tile(0,2)  native    x12     <- the representative's OWN residual, native id
```

Same address, different destination SET -- and they coalesced into ONE 331-word
BD. Routed by its first header, that BD delivers the representative's residual to
EVERY member of the multicast group, cross-writing each one's stream-switch
routing with tile (0,2)'s.

The fix is to make the routing id part of the BD key, for exactly the reason the
tile is: packets sharing a BD must share a destination.

```
 if (arch == AIE2p && !cur.empty() &&
     cur.back().col == col && cur.back().row == row &&
     cur.back().mcastId == mcastId)      // <-- added
```

That 331-word BD now splits into 295 (multicast) + 36 (native), exactly at the id
boundary, and every BD again holds a single `(tile, id)` run. Without a multicast
every id is -1, the condition is unchanged, and the p2p path is byte-identical --
verified against the pre-fix `off` build.

**Why fanout 2 masked it.** The cross-written residual is the representative's
switchbox routing. At fanout 2 the single other member receives its own residual
immediately afterwards and overwrites the damage before anything needs the trunk
again. At fanout 3+ the clobber lands on tiles whose own residuals still have to
traverse a trunk that was just reconfigured underneath them, so delivery stops and
the column never drains -- the ~4.1 s TDR with every row still POISON.

This also explains every earlier negative result: payload size was irrelevant
(a scope error, not congestion), the emitted routing and the programmed registers
were correct (the error is which stream carries them), it survived the XRT/driver/
firmware swap (it is in what we emit), and the `off` arm was always fine (no
multicast id, so the boundaries never diverged).

## Cross-column control, step 1 (2026-09-22, npu2, ctrlpkt) — EAST/WEST DELIVERS

The first make-or-break for a cross-column (`array`) multicast: can a control
packet leave one column's shim, cross East/West into another column, and
reconfigure a core there? No control route in the tree had ever done it. Step 1
tests transport alone: one single-dest flow per tile, no multicast fork.

`COLS=C` repeats the `FANOUT` core rows in columns `0..C-1`, all fed and drained
through column 0's memtile, so only the controlled cores span columns (`COLS=1`
is byte-identical to the single-column generator). `CTRL_MCAST=xroute`
(experimental) makes the overlay source every controlled core from the lowest
such column's shim:

- Controller ids repeat per column (the overlay's column-wise-unique id map), so
  column 1's row-2 core and column 0's row-2 core would route on the same id
  from one shim. Each cross-sourced core therefore gets its own id, planned
  once per module so every device stamps the same id: now its entry in the
  target model's globally-unique table (see step 2). The step-1 runs below used
  the first picker, the highest free id, as the multicast spare is chosen. It is written as
  the tile's `controller_id`, which the later id-assignment and lowering passes
  keep.
- The tile is also stamped `ctrl_pkt_src_col`. `AIECtrlPacketToDma` then issues
  all of its packets from that column's shim: its BDs join that column's chain
  (shim-parallel) or its transfers and completion syncs name that column
  (serial). Without the stamp the source is the address column, as before.

`off` and `column` are unchanged: rebuilt with the new toolchain, all 144 `.bin`
files (control payloads, instruction streams, CDOs) of six arms (`COLS=1` and
`2`, padded, serial and shim-parallel) are byte-identical to pre-change builds.
The ELFs differ only in the 26 bytes that also differ between two builds from
one toolchain.

Fanout 2 per column, `COLS=2`, NUM=2 (cores (0,2), (0,3), (1,2), (1,3)):

| arm | column 1's cores are fed from | result |
|---|---|---|
| `off` | column 1's shim, ids 27 / 29 | all 4 rows every dispatch |
| `xroute`, shim-parallel | column 0's shim, ids 28 / 25 | all 4 rows every dispatch |
| `xroute`, serial | column 0's shim, ids 28 / 25 | all 4 rows every dispatch |

Before the device, on the built artifact: every device carries the four flows
from `shim_noc_tile_0_0`; column 0's chains carry ids 28 and 25 in both phases
while column 1's carries only its shim; every serial transfer syncs on the
column it was issued from (84 of 84, a checker shown to catch a planted
mismatch); `bdcheck` passes. The router climbs column 0, turns East at row 3
(id 25 into (1,3)'s control port) and turns South in column 1 for id 28.
`xrt-smi validate` passes before and after.

```sh
make COLS=2 CTRL_MCAST=off NUM=2 run
make COLS=2 CTRL_MCAST=xroute NUM=2 bdcheck run
make COLS=2 CTRL_MCAST=xroute NUM=2 PARALLEL_SHIMS=0 run
```

The ids above were the first picker's (highest free). Step 2 replaced it with the
target model's globally-unique table, so column 1's cores now route on 22 / 23;
`xroute` was rebuilt and re-run on device with those ids and still delivers.

## Cross-column control, step 2 (2026-09-22, npu2, ctrlpkt) — THE EAST/WEST FORK DELIVERS

`CTRL_MCAST=array` (experimental) sources control the same way as `xroute` and
also folds every controlled core, across columns, into ONE multicast group: one
multi-dest flow on a spare id from the source column's shim to every core, plus
each core's residual flow on its own id. The dedup recovers a group by (source
column, spare id) with member TILES, so it can span columns. The source column
keeps two `column` groups apart when both columns picked the same spare.

**Ids decide whether the routes fit.** A switchbox slave port holds four
mask/value rules, and the pathfinder already finds a minimum cover of each port's
ids, so the rule count is set by the ids, not the router. The first `array` build
overflowed a port on column 0's trunk (5 rules): the first picker had given
column 1's cores 25 and 28, which reach the same next hop but differ in two bits,
so they could not share a rule once the spare joined them. The fix takes a
cross-sourced core's id from the target model's globally-unique table (its
vetted per-column set, exposed as `getGloballyUniqueControllerId` because the
whole-device map aborts beyond four columns). The build then fits, and an id that
is outside the table or collides fails loud.

Fanout 2 per column, `COLS=2`, NUM=2 (config 1 control payload):

| arm | payload | result |
|---|---|---|
| `off` | 8440 B | all 4 rows every dispatch |
| `column` (one spine per column) | 6056 B (-28.2%) | built, not re-run here |
| `array`, shim-parallel | 4864 B (-42.4%) | all 4 rows every dispatch |
| `array`, serial | 4864 B | all 4 rows every dispatch |

The routed tree (id 28) forks at (0,2) North + control, at (0,3) **East** +
control, at (1,3) South + control, and ends at (1,2). The multicast prefix now
crosses the fabric once for both columns. `column` ships it once per column
(276 multicast-tagged packets, against 138 for `array`).

**Across four columns.** `COLS=4 FANOUT=1` (one core per column) overflows a
slave port again, this time because of the SPARE: the spare picker takes the
highest free id (28), which splits the source column's own `{29,30,31}` into two
rules. With the spare forced to 24 (a throwaway environment override, removed
afterwards) it builds, and the one tree, forking East at (0,2), (1,2) and (2,2),
delivers every row on every dispatch (payload 4864 B vs 8440 B for `off`, which
also passes). So spare selection needs the same care as the cross-sourced ids.
It is not done yet: the committed picker still fails this arm at build time.

`off` and `column` stay byte-identical (all `.bin` files of four arms against
step-1 builds). The toolchain reproduces the device-run `array` build exactly.
`xrt-smi validate` passes after the runs.

This design routes every core's data through column 0's memtile (6 channels each
way), so it holds at most 5 controlled cores. A full 2x4 needs per-column data
legs.

```sh
make COLS=2 CTRL_MCAST=array NUM=2 bdcheck run
make COLS=2 CTRL_MCAST=array NUM=2 PARALLEL_SHIMS=0 run
```

## Cross-column control, step 3 (2026-09-22, npu2, ctrlpkt) — ONE NET, PER-COLUMN RESIDUALS, A PREFIX PHASE

A single trunk cannot scale: every id on it must be distinct, and 5 bits leave
about 25 usable ids for a whole array. `CTRL_MCAST=span` (experimental) keeps each
tile's residual on its own column's trunk with its native id, and sends only the
common prefix across columns, as ONE multicast flow from the lowest core column's
shim on the trunk channel control already uses.

- **The dedup** groups members by the column that sources the prefix
  (`ctrl_pkt_mcast_src_col`), and tags a group's prefix packets
  (`ctrl_pkt_xcol_prefix`) when its residuals come from more than one shim.
- **The shim-parallel lowering** delivers a tagged phase in two: every prefix BD,
  drained, then the rest (then enable). Order holds only within one shim's
  stream, and the prefix leaves a different shim than most residuals. Serial
  delivery needs no change: it awaits every transfer in program order, and the
  sort puts the source column first.

| shape | control payload (`off` / `column` / `span`) | max rules on a port | device |
|---|---|---|---|
| 2 columns x 2 cores | 8440 / 6056 / **4864 B** | 4 | PASS, both schedules |
| 1 core in each of 4 columns | 8440 / - / **4864 B** | 4 | PASS |
| 1 core in each of 5 columns | 10640 / - / **5968 B** | 4 | PASS |

- These shapes use native ids and the default spare picker.
- The 4x1 arm is one that `array` overflows. The 5-column arm is one that
  `array`'s id table cannot express at all.
- `bdcheck` passes on each arm, and every serial transfer awaits the column it
  was issued from.
- `off`, `column`, `xroute` and `array` stay byte-identical (every `.bin` file of
  six arms).

**The net is whatever the router finds free.** In these near-empty arrays it runs
along the members' row, or along the shim row for 5 columns, but opens its own
vertical channels beside the other columns' trunks. It shares every hop with
column 0's trunk, because the router merges all flows from one source port into
one routing tree. So at column 0 the spare id sits in the same slave port as the
trunk's ids: 4 rules there, no headroom. Giving the prefix its own channels from
the same shim DMA channel means keying the router's trees by (source, class),
not by source alone.

On a congested real workload (rung 17, the whole-array matmul), `span` also
delivers a correct C at 11532 B, against 14916 B for `column` and 35220 B for
`off`.

```sh
make COLS=4 FANOUT=1 CTRL_MCAST=span NUM=2 bdcheck run
make COLS=2 FANOUT=2 CTRL_MCAST=span NUM=2 PARALLEL_SHIMS=0 run
```

**Both schedules at 4x1 and 5x1 (2026-09-23).** The table's 4x1 and 5x1 arms had run shim-parallel only. They
were rebuilt with the current toolchain, serial and shim-parallel:
`make BUILDDIR=build_v_span_c<C>f1_ps<0|1> COLS=<C> FANOUT=1 CTRL_MCAST=span NUM=2 PARALLEL_SHIMS=<0|1> all bdcheck`.
- 4x1 shim-parallel is identical to the device-run build (`build_pp_c4f1`; ELF within the mask below).
- 5x1 changed since its device run (`build_pp_c5f1`). The multicast prefix is unchanged (138 packets per config on
  spare 28). The residual's stream-switch writes land on other port registers (core-tile and memtile switches in
  columns 0-4), with 16 fewer packets per config: 5968 B -> 5872 B. That is the design's routes being re-picked,
  consistent with the router fixes (spec 0c) that re-pick circuit channels; not bisected.

All four pass `bdcheck`, `deliver.py`, `wormhole.py` (SAFE) and `reach.py` (228 flows). On device, serial first,
`xrt-smi validate` passing before and after:

| arm | schedule | result | timeouts | latency per reconf (med / min) |
|---|---|---|---|---|
| `build_v_span_c4f1_ps0` | serial | PASS, both configs, every row gated per dispatch | 0 | 129 / 117 us |
| `build_v_span_c5f1_ps0` | serial | PASS, both configs, every row gated per dispatch | 0 | 165 / 134 us |
| `build_v_span_c4f1_ps1` | shim-parallel | PASS, both configs, every row gated per dispatch | 0 | 86 / 67 us |
| `build_v_span_c5f1_ps1` | shim-parallel | PASS, both configs, every row gated per dispatch | 0 | 122 / 74 us |

`span` now delivers on both schedules at 2x2, 4x1 and 5x1. Latency: warmup 1, iters 6, clock not pinned.

`tools/` holds the offline readers these sections used on a built `.prj`:
- `net_stats.py`: max rules per slave port (every port at the max), packet channels by direction, and the route of
  one id, for `@ctrl_pkt_overlay` (default), one `--device NAME`, or `--all` devices.
- `route_ids.py`: the switchbox rules matching given ids.
- `ctrl_flows.py`: delivery flows per device.
- `chain_ids.py`: the packet ids per shim BD chain.
- `phase_order.py`: the push/await order of one config.
- `serial_sync.py`: that each serial transfer on a `@ctrlpkt_col<C>_` alloc awaits its own column. It sees no
  other alloc and always exits 0, so it reports nothing on rung 17 (control on `B_L3L2_*`); `sbx_model.schedule`
  pairs every serial transfer with its sync.

The correctness instruments beside them (`sbx_model.py`, `deliver.py`, `wormhole.py`, `router_diff.py` and their
tests in `test_tools.py`) are described in "Cross-column Phase A" below, section "Correctness instruments in
`tools/`".

## Cross-column decision evidence (2026-09-22, offline, npu2)

These are the measurements behind `../docs/xcol-multicast-spec.md`. That spec is the design the cross-column work
argues from, and `../docs/xcol-multicast-plan-phase-a.md` implements its first phase. Every figure is offline: a
routed or lowered artifact read back, never a device run. The session's scratch scripts are not committed; each
entry names its method.

**The whole-array matmul at 2, 4 and 8 columns** (rung 17's generator with `n_aie_cols` widened; N = max(64, 16 x
cols); adapt pinning unless stated):

| cols | `off` | `column` | `span` | `span`, blind pinning | `array` |
|---|---|---|---|---|---|
| 2 | 35220 B, max 4 rules | 14916 B, 4 | 11532 B, 4 | 11568 B, 4 | fails, 4 + 1 rules |
| 4 | 94080 B, 3 | 35328 B, 4 | **fails, 4 + 1** at the source shim's DMA input | 20496 B, 4 | fails, msels and rules |
| 8 | 188976 B, 3 | 71472 B, 4 | 37200 B, 4 | 38304 B, 4 | fails, no globally-unique controller id |

- Method: aiecc `--get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=<mode>`, then `tools/net_stats.py` on
  every device of the routed `input_physical.mlir`. Payload is the size of `full_elf_main_sequence.ctrlpkt.bin`.
- At 2 columns the generated design is byte-identical to rung 17's `design_c1.mlir`.
- The 4-column `span` overflow holds, at one port, the column-0 cores (split into two rules by spare 28), the shim's
  own id 15, the spare, and the packetized data leg.
- Data never uses the shim-row East/West channels in the `off` and `column` builds.

**Ids.** Rung 17 `span` goes from 4 to 3 rules per port on every device with relabelled controller and spare ids.
Method: ids rewritten in the pre-routing checkpoint, then the real pathfinder. This is routing only; the lowering was
not run.

**Class split** (method: the multicast class's `packet_flow` re-keyed onto the same physical source port with its own
hand-pinned tree, then the real pathfinder and rule builder):
- A fork at the memtile does not route. The toolchain's connectivity table locks memtile North/South to the same
  channel.
- Rung 19's 4-column `array` overflow, class {7, 17, 22} split at the shim: routes on all 4 devices under 4 channel
  choices. The hot port goes from 5 rules to 4, with no headroom.
- Rung 17 `span`, split at the shim: needs 5 rules on the overlay and 6 in `sequence_config`, counted jointly on the
  shared shim port, because the trunk's cube also covers the split id.

**Router allocator** (method: synthetic multi-group `packet_flow` designs through `aie-opt
--aie-create-pathfinder-flows`):
- Two groups: `arbiter 5 has used up all its msels` plus `packet rules exceed the 4-slot limit (4 + 1)`. With
  exact-match-first amsel reuse (a patched scratch build) only the rule error remains. The lit corpus (73 RUN lines)
  is byte-identical under that patch.
- Four groups: a 5-set overlap component at one switchbox, and a crash (rc 139) from an unchecked invalid amsel.

**Payload structure** (method: each build's pre-dedup control stream, regenerated from `npu_materialized.mlir` by the
expand + legalize + sort passes; member tiles aligned per group and phase; C = common at the same position, D =
divergent, in writes):

| design | config | enable | teardown |
|---|---|---|---|
| rung 19 core / dma / switch / full, fanout 4, 8 configs | C68-85 D16 | C1 | C1 D15-16 |
| rung 19 `span` 2x2 / 5x1 | C68 D16 | C1 | C1 D15 / D16 |
| rung 17 at 2 / 4 / 8 columns | C162-225 D14-32 | C1 | C1 D13-31 |
| rung 15, 2 x 4 | C68 D16 | C1 | C1 D15 |
| rung 15 variant, a different constant per row | **C5 D1 C1 D77** | C1 | C1 D15 |

- Tools, in `tools/payload/`:
  - `expand.sh <prj> <out>` regenerates the pre-dedup stream, sorted as aiecc sorts it and in natural order.
  - `drive.py <name> <out>.sorted.mlir [--off] [--nat <out>.nat.mlir]` prints the per-design summary.
  - `segs.py` holds the segment and saving analysis.
  - `rounds.py` prints the order-preserving round structure.
  - `extra.py` checks the sort's effect, reorder safety and repeated writes.
  - Example: `drive.py core_f4 ...` on `buildR_core_f4_column` gives 288 extra words (2.8%).
- The heterogeneous variant is rung 15's `gen.py` with the per-core body's constant `add_k` replaced by
  `add_k + 1000 * r` (r = the core's row), so every core's program differs.
- Every real design is one common prefix followed by one per-tile residual.
- The residual is entirely stream-switch writes.
- Dedup across several rounds, or ignoring order, would save 0.7-4% more on these designs.
- Heterogeneous cores break the prefix. On the variant, a multi-round dedup would save 21%.

## Cross-column Phase A (2026-09-23, offline, npu2) -- instruments, router correctness, per-group source shim

Phase A is `../docs/xcol-multicast-plan-phase-a.md`: step 0 (instruments and router correctness) and step 1 (a
per-group source shim) of `../docs/xcol-multicast-spec.md`. Every result in this section is offline: a built or
routed artifact read back, a lit test, or a router run. Nothing in Phase A ran on device.

| commit | what |
|---|---|
| `27ec701e6` | rung 17 `COLS=4\|8` offline vehicles and `CTRL_MCAST` / `PIN` knobs (see rung 17 README) |
| `b70b99ef1`, `9c4b48226` | delivery and order oracle (`deliver.py`) |
| `11df66988`, `1f3297c78` | wormhole deadlock check (`wormhole.py`) |
| `9eb7dcb18` | amsel allocator: exact match first; loud failure on an unreachable master port and an exhausted arbiter |
| `887f7a9fa` | span source shim as a parameter (`SPAN_SRC_COL`) |
| `c55973a7c`, `b0a8fad93`, `892a763d7` | packet groups: a flow joins the groups sharing its destinations; a tree's own fan-out is not circuit use |
| `a8e3b7c18` | `deliver.py` walks the design device too; serial `npu.sync`s pair by (column, channel); design-device resolution; `reach.py` |

The rung 17 vehicle builds every arm with rc 0 except `COLS=4 CTRL_MCAST=span`, which fails with `exceed the 4-slot
limit (4 + 1)`; its `PIN=blind` arm builds. This reproduces the decision-session measurements.

### Correctness instruments in `tools/`

Each instrument reads a built `.prj` offline and is shown red on planted defects before any green verdict is taken
from it.

- **`sbx_model.py`** models the routed stream switches of one device in `input_physical.mlir` and the control
  transfers of one runtime entry in `ctrlpkt_to_dma.mlir`. It walks every path a packet id takes (`walk`,
  `walk_all`) and the routed reach of a declared flow (`reach`). `schedule` groups an entry's control transfers
  into epochs: a chain push is in flight until its `dma_await_task`; a serial `dma_memcpy_nd` until an `npu.sync`
  on its own shim (column, MM2S channel), its operands resolved through their `arith.constant`s. Each such sync
  consumes the oldest token-issuing transfer on that channel, and a sync that matches no in-flight transfer is
  ignored. `design_device` names the design device an entry loads: the one `npu.load_pdi` target of its sequence
  in `npu_materialized.mlir` other than the control overlay, or an error naming the candidates (`AMBIGUOUS`, `NO`).
  `deliver.py`, `wormhole.py` and `reach.py` share it.
- **`deliver.py <prj> [--device NAME]`** proves delivery and order. It walks every runtime entry on
  `ctrl_pkt_overlay` AND on the design device the entry loads (rung 19 `config_<i>_config`, rung 17
  `sequence_config`, rung 16 `baseline_1`): the switches run the design device's routes once its switch writes land.
  Delivery and the sequence comparison must hold on each device, and each problem names its device
  (`config_1 [ctrl_pkt_overlay]: ...`). `--device` walks that one device instead. For every entry it rebuilds
  the write sequence each tile's control port receives and compares it with the SAME build's control stream before
  multicast dedup. That reference is `aie-opt` on the build's `npu_materialized.mlir` with aiecc's expand, legalize
  and sort passes and without the dedup; it equals `getExpandLoadPdiPipeline` minus the dedup. So the oracle checks
  the dedup, the DMA lowering and the routing, and takes materialize, expand, legalize and sort as given (reference
  and payload share them). It compares address and data. Besides sequence differences it flags:

  | flag | meaning |
  |---|---|
  | `MIXED-ID` | a transfer carries more than one packet id (the BD == packet-id invariant) |
  | `UNMATCHED` | no rule at a port matches the id |
  | `MULTIMATCH` | several rules at a walked port match the id |
  | `NONCONTROL` | a route ends at a master other than TileControl |
  | `EXIT` | a route leaves the array |
  | `NO-MUX` | a shim DMA channel has no `shim_mux` connect |
  | `LOOP` | a route returns to a port it has left |
  | `DUPLICATE` | a packet reaches a port, or a tile, twice (including branches that rejoin before a tile) |
  | `ORDER` | a tile is reached in one epoch from two shims or over two routes, where nothing orders the writes |
  | `NO-ENTRIES`, `ENTRY-MISMATCH` | the payload set is empty, or differs from the main device's runtime sequences |
  | `UNCLOSED` | a serial control transfer that no `npu.sync` on its (column, MM2S channel) closes |
  | `STRAY-SYNC` | a serial `npu.sync` with no token-issuing transfer in flight on its (column, MM2S channel): it would wait forever |
  | `NO-TOKEN` | a serial control transfer without `issue_token = true`: no sync can close it |
  | `UNRESOLVED-SYNC` | an `npu.sync` whose operands do not resolve to constants while control is in flight |
  | `NO-ALLOC` | a control transfer whose metadata names no MM2S `shim_dma_allocation` |

- **`wormhole.py <prj> [--config-device NAME]`** is a conservative deadlock check. A switch arbiter holds its grant
  until the end of a packet, and a control transfer is one packet, so a worm holds every (switchbox, arbiter) on
  every branch of its route at once. Per epoch it builds the bipartite graph worm -- resource and reports every cycle
  a control worm closes; no cycle means no wait-for cycle. The worms are: one control worm per shim alloc (the union
  of its transfers, all branches); every non-control rule of the config device as a data worm, always in
  flight; and every completion-token leg (a control flow sourced at a TileControl port). Control worms and
  completion-token legs are walked on both `ctrl_pkt_overlay` and the config device, and hold the union of their
  resources. The config device is the design device the entry loads (`sbx_model.design_device`; rung 16:
  `baseline_1`), printed per entry; `--config-device` overrides it. The schedule's problems (`UNCLOSED`) are
  findings.
- **`reach.py <prj>`** checks routed reach against declared destinations. For every (source, id) `packet_flow` of
  every device, including the main one, the ports the routed switches deliver that id to from that source (every
  master that is not a neighbour link, and a shim South master into the DMA its `shim_mux` connects) must be
  exactly the flow's declared destinations. A routed port no flow declares is `EXTRA`; a declared one the routes
  miss is `MISSING`, with the `UNMATCHED` ports that stopped it. rc 0 when every reach matches.
- **`net_check.py <prj> [--range a-b]`** checks where each multicast net runs (groups spec §4). A group is the member
  tiles sharing one spare and one source column (`ctrl_pkt_mcast_src_col`, else the tile's own column); its column
  range comes from the device's `ctrl_pkt_span_groups`, else from its members' lowest to highest column. It walks the
  spare from the source shim's control channel (the allocation in the source column whose `pkt_id` is the spare, on
  any device of `ctrlpkt_to_dma.mlir`) on every device of `input_physical.mlir`, masked rules included, and reports
  `EW-ABOVE-SHIM` for an East or West master above row 0, `OUT-OF-RANGE` for a hop outside the group's columns, and
  the walk's own problems. `--range` overrides the range of a build's one group (a test hook). Red on rung 17
  `COLS=4 span` (East at rows 3 and 4) and `COLS=2 span` (East at row 5); green on `COLS=8 span` and every `column`
  build. Planted: a spare rule widened to a cube that still matches it stays green (48 hops); a cube that does not
  match goes red (`UNMATCHED`, 44 hops); an East master on a row-2 multicast amsel is `EW-ABOVE-SHIM`.
- **`router_diff.py <old aie-opt> <new aie-opt> [test root]`** runs every lit input that mentions
  `--aie-create-pathfinder-flows` through two binaries with the pass alone and reports each file whose stdout,
  stderr or exit code differs. It is the coarse net for a router change; the lit suite is the fine one.
- **`txn_decode.py`** decodes and encodes a TXN control-code binary into ops (`W`/`MW`/`BW`/`PATCH`/`SYNC`/`LOADPDI`/
  `UPDREG`) and reads a tile address into (col, row, offset), byte-exact on round trip. No CLI; a library for
  `sync_model.py` and the tools below it.
- **`cdo_decode.py`** decodes a PDI's CDO records (`pdi_records`) and checks the overlay's Mux_Config invariant
  (`mux_ok`, mask 0xC00 value 0x400) over its shim columns. No CLI; a library for `sync_model.py` and `sync_sat.py`.
- **`regmap.py`** is the shim/memtile/core register map -- offsets, field masks, DEFVALs, and the stream-switch
  master/slave/slot register layout, read from `xaie2pgbl_params.h` -- plus the Controller_ID rule
  (`controller_id`). No CLI; a library for `sync_model.py` and `sync_sat.py`.
- **`sync_model.py`** builds each runtime entry's ordered events (host register writes, shim task-queue pushes with
  their resolved BD chains, syncs, LOAD_PDIs) from its TXN and control payload, resolving a control push's payload
  writes to the tiles its packets reach (`sbx_model`'s walk). Register or queue state it cannot model precisely (a
  run-time-set critical BD word, a repeated control push, …) is refused rather than guessed. No CLI; a library for
  `sync_sat.py`.
- **`sync_sat.py <prj> [--entries a,b,...] [--rules both|stream] [--overlap FILE] [--trace C,R,OFF ...]`** is the
  offline sync-satisfiability gate over `sync_model`'s events: a token layer (host pushes and syncs matched into a
  per-queue FIFO), a register layer (an image of value sets under all four LOAD_PDI models, the overlay invariants,
  the hop-presence walk) and a host/payload overlap report (every address a host write touches after a payload
  write to it in the same entry, at the same or an earlier epoch -- event order, a conservative superset of the
  spec's "earlier epoch" list; run-time-unknown writes included and marked). Prints RED findings and a summary
  line; exits 0 green, 1 red, 2 on an input error.
- **`test_tools.py`** holds the unit tests and the planted-defect tests. The artifact tests read built fixtures and
  FAIL, never skip, when the fixture variables are unset.

```sh
# fixtures (rung 19 dir, then rung 17 dir)
b() { n=$1; shift; make BUILDDIR=build_t0d_$n NUM=2 "$@" all; }
b span     CTRL_MCAST=span   COLS=2 FANOUT=2 PARALLEL_SHIMS=1
b span_ser CTRL_MCAST=span   COLS=2 FANOUT=2 PARALLEL_SHIMS=0
b col4     CTRL_MCAST=column COLS=1 FANOUT=4 PARALLEL_SHIMS=1
b off4     CTRL_MCAST=off    COLS=1 FANOUT=4 PARALLEL_SHIMS=1
(cd ../17-whole-array-matmul && for m in span column; do
  make BUILDDIR=build_t0d_r17$m CTRL_MCAST=$m build_t0d_r17$m/overlay_1_ctrlpkt.elf; done)
(cd ../17-whole-array-matmul && make BUILDDIR=d_g3_ps1 COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-3/4-7 PARALLEL_SHIMS=1 all)
(cd ../17-whole-array-matmul && make BUILDDIR=d3_g4_ps1 COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-3 PARALLEL_SHIMS=1 all)
(cd ../16-shared-shim-channel && make all)   # rung 16 build/ (XCOL_R16, default: beside XCOL_R17)
# the suite
cd tools && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools -v
```

**Planted defects.** Each plant is asserted red for its own string:

| plant | red for |
|---|---|
| a BD fusing a multicast prefix with the representative's own residual (the merge defect of the fanout-3 wedge) | `MIXED-ID`, and the member sequences differ |
| the prefix pushed on a non-source shim | `UNMATCHED` |
| a catch-all rule | `MULTIMATCH` |
| the id-28 rule dropped | `UNMATCHED` |
| a TileControl masterset retargeted | `NONCONTROL` |
| the prefix await dropped | `ORDER` |
| a branch that rejoins | `DUPLICATE` |
| a back edge | `LOOP` |
| a shim South master added | `EXIT` |
| a `shim_mux` connect removed | `NO-MUX` |
| the serial `npu.sync`s dropped | `ORDER` (no single sync of the 42 creates the hazard; 4 are needed) |
| one serial `npu.sync` moved to channel 1 (`span_ser`) | `UNCLOSED` on `ctrlpkt_col0_mm2s_chan0`, and `ORDER` (wormhole: `UNCLOSED`) |
| a copy of `config_1`'s first MM2S `npu.sync` inserted before it (`span_ser`) | `STRAY-SYNC` |
| `config_1`'s first control transfer without `issue_token = true` (`span_ser`) | `NO-TOKEN` |
| a control rule dropped from rung 17's `sequence_config` only | `sequence [sequence_config]: UNMATCHED`; the overlay walk stays clean |
| a second design-device `npu.load_pdi` (rung 16) | `AMBIGUOUS design device: baseline_1, bogus_2` (deliver and wormhole) |
| an extra DMA master on (0,2)'s control amsel (`col4`, reach) | `EXTRA [(0, 2, 'DMA', 1)]` |
| the id-28 overlay rule dropped (`span`, reach), a `sequence_config` rule dropped (rung 17, reach) | `MISSING`, with `UNMATCHED` |
| an empty or mismatched payload set | `NO-ENTRIES`, `ENTRY-MISMATCH` |
| the prefix await dropped in rung 19 `span` (wormhole) | a cycle closed by `ctl:ctrlpkt_col1_mm2s_chan0` (arbiter 5 at (1,2) and (1,3)) |
| an overlay-only amsel re-encode in rung 17 `column` (wormhole) | a cycle; a config-only walk would call it SAFE |

Each new plant was run red against the tools before `a8e3b7c18`: the old `deliver.py` passes the channel-moved sync
and the `sequence_config`-only dropped rule (`PASS (0 problems)`), and the old `wormhole.py` stops on rung 16 with
`no device 'config_1_config'`.

**Real builds, green.** `deliver.py` (both devices) and `reach.py` pass on rung 19 `span`, `span_ser` (serial),
`col4` and `off4`, on rung 17 `span` and `column` (an unnamed runtime sequence, with control on the data-named
alloc `B_L3L2_*`), and on rung 16; `wormhole.py` resolves rung 16's `baseline_1` without flags and is SAFE.

**What the oracle covers, and its limits.**
- A serial transfer is closed only by an `npu.sync` on its own (column, MM2S channel); syncs pair with the oldest
  token-issuing transfer on the channel in issue order, which is the order a channel's completion tokens return.
- `ORDER` keys sources by alloc name; the error direction is red.
- `MULTIMATCH` covers the walked ports.
- The control opcode is taken as given; address and data are compared.

### Wormhole verdicts

| prj | verdict |
|---|---|
| rung 19 `build_t0d_span`, `build_t0d_span_ser`, `build_t0d_col4`, `build_t0d_off4` | SAFE |
| rung 17 `build_c2_off`, `build_c2_column`, `build_c2_span` | SAFE |
| rung 17 `build_c4_off`, `build_c4_column`, `build_c4_spanblind` | SAFE |
| rung 17 `build_c8_off`, `build_c8_column`, `build_c8_span` | SAFE |

13 SAFE, 0 UNSAFE, so there is nothing to classify (0 false alarms, 0 latent hazards). `build_c4_span` has no prj: it
fails at build. The one shared resource seen is in the rung 17 `c2` arms: `ctl:B_L3L2_1_shim_alloc` and `data1` both
hold arbiter 4 at (1,0). One resource cannot close a cycle.

What a SAFE verdict rests on:
- It is weak evidence: no current schedule makes two worms share two resources, so the check has not met a real
  two-resource share. Concurrent cross-column schedules (Phase B) are where it bites.
- The completion-token legs present are shim host-return legs, one resource each; no build has a core-tile leg.
- The coupling from a tile's control port to its response or completion-token wait-for is not modelled.
- Data worms take the data-flagged rules.
- Slave-FIFO buffering is argued, not proven.

### Router correctness: the amsel allocator (spec 0a, 0b)

Three lit tests in `test/create-packet-flows/`, each red on the base router:

| test | base router | this router |
|---|---|---|
| `amsel_exact_match_first` | `arbiter 5 has used up all its msels`, plus `(4 + 1)` | only `(4 + 1)`: exact-match reuse removes the msel error; the rule budget stays |
| `amsel_exhausted_arbiter` | prints the error, then segfaults | a clean error (`CHECK-NOT: Stack dump`) |
| `amsel_port_other_arbiter` | emits id 3's amsel on North:3 only; the East branch is dropped | `packet flow cannot reach master port East:3` |

`router_diff.py` differs on the three new files only, and lit has no new failures. The 21 artifact arms are
byte-identical except PDI header bytes 152-155 and 204-207 and the ELF `.note.xrt.UID`, which also differ between two
builds from the same binary (build noise, measured; root cause not traced).

### Router correctness: packet groups (spec 0c) -- two defects

The spec's "packet-group assignment defect" is two bookkeeping defects in the pathfinder, each fixed at its own site
and each with its own lit test, red on a binary that lacks that fix.

1. **Group partition (`Pathfinder::addFlow`).** A flow added to an existing source's tree took the same-source early
   return without comparing destinations, and a new flow took the maximum group id. Pinned control trees ending at
   the same TileControl ports therefore landed in different groups, and `accountEdge` forbade them to share a cell.
   The fix: a packet flow joins, and merges, the groups of every flow sharing one of its destinations, on both paths.
   It applies to data flows as well as control. Test: `test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir`.
2. **Own fan-out counted as circuit use (`accountEdge`).** The row/column packet-id stamp (upstream #3472) made a
   tree's own second fan-out branch count as circuit use, so a group-mate on the cell reached 2 against capacity 1.
   The fix: the id stamp records the flow's per-iteration stamp, and a cell is free to a flow of the same group when
   the id is absent or is this flow's own stamp. Two different flows with the same id still count as circuit use, so
   #3472's `same_id_shared_link` passes. Test: `test/dialect/AIE/pathfinder_packet_own_fanout.mlir`.

**Evidence.** Patch experiments confirm each fix separately (variants B, AB, C and CB). On the decision session's
audit inputs:

| input | base router | this router |
|---|---|---|
| `e01` | `Unable to find a legal routing` | routes legally (fix 1) |
| `ss4` | `Unable to find a legal routing` | routes legally (fix 2) |
| `v1` | `Unable to find a legal routing` | routes legally (fixes 1 and 2) |
| `ss3`, `vn`, `vs` | fail | fail on an input alias: their South:3 source is the shim DMA:0 slave, so the rule builder sees two rule blocks there |
| `v2`, `v2c` | fail | fail on an illegal hand-pinned memtile cell (0,1) South:2 -> North:1 (the toolchain locks memtile North/South to the same channel); keeping the channel routes |

Trees in different groups that share a cell but no destination fail on both routers; the reduced repros in the next
paragraph are such a case. Groups are the router's sharing model, and cross-group sharing is refused by design;
relaxing it is a redesign.

**A deferral, overturned.** The first pass deferred this fix at its cause-check gate. It reduced the cross-group
failure to a minimal repro whose failing trees declared no shared destination, which a join on destinations cannot
reach, and it found the other failure (the `ss3` shape) to be within-group accounting, outside the planned fix. An
independent check traced the first reading to the reduction: the repro's declared `packet_dest` lines had been
trimmed while it kept the full 8-destination pinned tree, so its declared destinations did not match its pinned
route. On the unreduced inputs the join routes `e01`, and the within-group accounting is defect 2. The lesson: a
reduction keeps its declared destinations consistent with its pinned route.

**Lit.** Two upstream-derived inputs change:
- `test_congestion_flow_pktflow_cascade_all_in_one`: the join merges data flows 0-7 (they pairwise share tile DMA:0
  destinations) into one group. The new routing is checked legal and fully connected (32 circuits, 9 packet flows,
  every flow reaches every declared destination); one CHECK line changes (`tile_3_1` circuit `North:3 -> DMA:2`
  becomes `North:0 -> DMA:2`), and the rule count goes 51 -> 57.
- `amsel_exact_match_first` gains one flow, `packet_flow(2)` (0,0) DMA:0 -> (1,1) TileControl:0, so its input still
  overflows 4 rules.

The lit suite is 287 tests: 286 PASS, 1 XFAIL (`badswitchbox_dmanoc-vc1902`), 0 FAIL.

**Artifacts.** Of 23 arms, 11 are identical (mask as above): rung 19 `build_t0d_{span,span_ser,col4,off4}`,
`build_t4_array`, `build_t4_xroute`, `build_t6_src1_ps1`, `build_t6_src1_ps0`; rung 17 `build_c4_span` (the same
`(4 + 1)` failure); rungs 15 and 18. The 12 that change all deliver (`deliver.py` 0 problems), stay SAFE under
`wormhole.py`, and have 0 legality violations on every device:

| arm | overlay max rules (ports at max), base -> fixed | all devices | counts | cause |
|---|---|---|---|---|
| rung 17 `build_t0d_r17span`, `build_c2_span` | 4 (1) -> 4 (1) | 4 (4) -> 4 (4) | overlay rules/mastersets 114/101 -> 113/100 | the own fan-out shares its branch channel; design circuits re-pick channels |
| rung 17 `build_t0d_r17column`, `build_c2_off`, `build_c2_column` | unchanged | unchanged | `sequence_config` connects 92 -> 93 | circuit channel re-pick |
| rung 17 `build_c4_off`, `build_c4_column` | unchanged | unchanged | `sequence_config` connects 187 -> 182 | circuit channel re-pick |
| rung 17 `build_c8_off`, `build_c8_column` | unchanged | unchanged | `sequence_config` connects 417 -> 416 | circuit channel re-pick |
| rung 17 `build_c8_span` | 4 (2) -> 4 (5) | 4 (6) -> 4 (15) | overlay rules/mastersets/amsels 164/150/141 -> 150/126/131 | merged groups and own fan-out sharing put the trunk on fewer channels |
| rung 17 `build_c4_spanblind` | 4 (1) -> 4 (1) | 4 (3) -> 4 (3) | 125/112/108 -> 121/108/106 | own fan-out sharing |
| rung 16 default build | 3 (8) -> 3 (8) | 3 (25) -> 3 (25) | equal | `baseline_1` shim (0,0): a circuit and one data packet flow move channel |

In the `off` and `column` arms the design devices' rule, masterset and amsel counts are equal; only circuit
connects move. These changes come with fix 2 (under fix 1 alone rung 16, `build_t0d_r17*` and the `off`/`column` arms
are identical). Rung 17 `build_c4_span` still fails `(4 + 1)`: that is the rule budget, which Phase B's class split
addresses. `build_c8_span` has less headroom: 5 overlay ports at the 4-rule maximum against 2 (15 against 6 over all
devices).

**Device status.** The device results of rung 17 (`off`, `column`, `span`) and rung 16 come from builds before these
router fixes. Their builds change, so they are device-verified again only after a re-run on device, serial path
first. The rung 19 arms checked here build byte-identically across the fixes (mask as above).

**Upstream.** Source reading of `gh-upstream/main` `661e5b6b1`: both defects and all three allocator defects are
present there. Upstream has no pinned routes.

### Per-group source shim: `SPAN_SRC_COL` (spec step 1)

`SPAN_SRC_COL=<col>` (aiecc `--ctrlpkt-span-src-col=<col>`, overlay pass option `span-src-col`) names the column
whose shim sources the `span` prefix; the default -1 is the lowest core column. It changes aiecc flags only, so give
each value its own `BUILDDIR`.
- The prefix is issued from the source shim under both schedules.
- It is drained whenever the source differs from any member's residual shim.
- Prefixes from different source shims are delivered one source at a time, with an await between sources.
- Out of range, negative, or without `CTRL_MCAST=span`: a clean error, at the pass and at aiecc.

Four lit tests go red to green (including the `PARALLEL` chain-name line). All 21 artifact arms are byte-identical
(mask as above).

```sh
make BUILDDIR=build_t6_src1_ps1 NUM=2 COLS=2 FANOUT=2 CTRL_MCAST=span SPAN_SRC_COL=1 PARALLEL_SHIMS=1 all
make BUILDDIR=build_t6_src1_ps0 NUM=2 COLS=2 FANOUT=2 CTRL_MCAST=span SPAN_SRC_COL=1 PARALLEL_SHIMS=0 all
```

| arm | build | `deliver.py` | `wormhole.py` |
|---|---|---|---|
| `build_t6_src1_ps1` (shim-parallel) | rc 0 | PASS, 0 problems | SAFE, 0 findings |
| `build_t6_src1_ps0` (serial) | rc 0 | PASS, 0 problems | SAFE, 0 findings |

In the shim-parallel build every member tile carries `ctrl_pkt_mcast_src_col = 1` (the default build carries 0), and
the config_1 prefix chain runs on `ctrlpkt_col1_mm2s_chan0`, pushed and awaited before the residual chains.

**Positive control.** The lowering and dedup without the source-shim change, on the same build, give `deliver.py`
RED with 12 problems: `UNMATCHED id 28 at (0,1) South:2`, and member tiles receive fewer writes than the reference
((0,2) 32 of 101). The prefix left from column 0's shim, where id 28 has no route.

**Coverage.** The range check runs when the design has cores. The tested source column holds cores; a source column
with no core is untested. With a single core and a foreign source column, an unused duplicate-id flow remains.

**Device result (2026-09-23, npu2).** Both arms were rebuilt with the current toolchain (the router fixes through
`892a763d7`) into `build_t6h_src1_ps{0,1}`: the control streams, instruction streams and `test.exe` are byte-identical
to `build_t6_src1_ps{0,1}`, and the ELFs differ only in the mask above. On the rebuilt arms `deliver.py` PASSES (0
problems), `wormhole.py` is SAFE (0 findings) and `reach.py` PASSES (228 flows, 0 mismatched), and every member
carries `ctrl_pkt_mcast_src_col = 1`. Serial first, one at a time, `xrt-smi validate` passing before and after
(XRT 2.25.0, amdxdna 2.25.0_20260922, NPU firmware 1.1.2.65):

| arm | schedule | result | timeouts | latency per reconf (med / min) |
|---|---|---|---|---|
| `build_t6h_src1_ps0` | serial | PASS, both configs, every row gated per dispatch | 0 | 114 / 111 us |
| `build_t6h_src1_ps1` | shim-parallel | PASS, both configs, every row gated per dispatch | 0 | 75 / 72 us |

Command: `cd <arm> && ./test.exe 2 --cols 4 --ccols 2 --depth 1 --n 4 --class core --tag "_ctrlpkt_c2_span[_ser]"
--pad 0 --warmup 1 --iters 6 --timeout 60000`, the command `make BUILDDIR=<arm> NUM=2 COLS=2 FANOUT=2 CTRL_MCAST=span
SPAN_SRC_COL=1 PARALLEL_SHIMS=<0|1> run` issues. Latency: warmup 1, iters 6, clock not pinned; a smoke figure.

### Open after Phase A

- F1 with two groups on whole_array `COLS=8` needs a multi-group interface (Phase B).
- Selecting each group's multicast net (spec section 7). Blind pinning is device-verified at two columns only (rung 17
  README, "Blind pinning on device"); spec section 8 also records that the point-to-point control routes stay
  co-resident.
- Pinned-route replay accounts a pinned tree under its representative packet id. With the join, a group-mate
  carrying the id of a non-representative pinned leg could share a link unflagged. Not demonstrated; the fix is to
  account replayed edges per leg id.
- PDI header bytes 152-155 and 204-207 differ between same-binary builds (root cause not traced).
- Device re-verification of rungs 16 and 17: done, all eight arms PASS (below).

### Serial arms of rungs 16 and 17: offline gate

Rungs 16 and 17 take `PARALLEL_SHIMS` (1 default, 0 = `--ctrlpkt-parallel-shims=false`, artifacts tagged `_ser`), so
the device session can run their serial path first. Each default build is byte-identical to the previous Makefile's
(masking PDI header bytes 152-155/204-207 and the ELF UID note): rung 17 `build_c2_off`, `build_c2_column`,
`build_c2_span` and rung 16 `build`. The comment-only edit to `AIECtrlPacketToDma.cpp` in `a8e3b7c18` leaves `router_diff.py` at 70
files, 0 differ, and rung 19 `build_t0d_span_ser` rebuilds byte-identical.

```sh
(cd ../17-whole-array-matmul && for m in off column span; do
  make BUILDDIR=build_ser_$m COLS=2 CTRL_MCAST=$m PARALLEL_SHIMS=0 all
  make BUILDDIR=build_c2_$m  COLS=2 CTRL_MCAST=$m all; done)
(cd ../16-shared-shim-channel && make BUILDDIR=build_ser PARALLEL_SHIMS=0 all && make all)
```

| arm | control transfers | `npu.sync` / chain pushes | `deliver.py` (overlay + design) | `wormhole.py` | `reach.py` |
|---|---|---|---|---|---|
| rung 17 `build_ser_off` | 77, one per epoch | 77 / 0 | PASS | SAFE | PASS (170 flows) |
| rung 17 `build_ser_column` | 34, one per epoch | 34 / 0 | PASS | SAFE | PASS (176 flows) |
| rung 17 `build_ser_span` | 32, one per epoch | 32 / 0 | PASS | SAFE | PASS (173 flows) |
| rung 17 `build_c2_off` | parallel | 0 / 12 | PASS | SAFE | PASS (170 flows) |
| rung 17 `build_c2_column` | parallel | 0 / 12 | PASS | SAFE | PASS (176 flows) |
| rung 17 `build_c2_span` | parallel | 0 / 12 | PASS | SAFE | PASS (173 flows) |
| rung 16 `build_ser` | 20, one per epoch | 20 / 0 | PASS | SAFE | PASS (169 flows) |
| rung 16 `build` | parallel | 0 / 10 | PASS | SAFE | PASS (169 flows) |

The design device walked is `sequence_config` (rung 17) and `baseline_1` (rung 16). These are offline verdicts. On
device (2026-09-23), all eight arms PASS with 0 timeouts, serial first, and `xrt-smi validate` passed before and
after the runs: rung 17 README, "Device result on the fixed router"; rung 16 README, the same section.

## Cross-column Phase B1 (2026-09-23, npu2) -- the cube-aware spare

Plan: `../docs/xcol-multicast-plan-phase-b1.md`; spec step 3a. The multicast spare id is now the free id that splits
the controlled columns' id clusters least, and every multicast build of rungs 17 and 19 was rebuilt and re-run on
device under it.

### The serial oracle's two open checks

`deliver.py` and `wormhole.py` now flag a serial `npu.sync` with nothing in flight on its (column, MM2S channel)
(`STRAY-SYNC`) and a serial control transfer without `issue_token = true` (`NO-TOKEN`); see the flag table above.
Each was run red on its planted defect first (the old oracle: `PASS (0 problems)` on both). The 15 serial arms already
device-verified pass unchanged (rung 17 `build_ser_*`, `build_blind_*_ps0`, `build_w_c{4,8}_*_ps0`; rung 19
`build_t6h_src1_ps0`, `build_v_span_c{4,5}f1_ps0`). `net_stats.py --all` reports every device of a build, and so
sees the design device, where rung 17's data legs merge.

### The gate: a spare sweep

A throwaway probe (never committed; reverted, `aie-opt` proven identical to the pre-probe binary, a baseline arm
rebuilt identical) forced each free spare from 7 to 31 on four designs, each built shim-parallel and gated with
`deliver.py`, `wormhole.py` and `reach.py`:

| design | builds and gates green with spare | overflows `(4 + 1)` | old pick | new pick |
|---|---|---|---|---|
| rung 17 `COLS=4 span` (adapt) | 7-14, 16-23 | 24, 25, 28 | 28 (fails) | 23 |
| rung 17 `COLS=2 span` | 7-14, 16-25, 28 | - | 28 | 23 |
| rung 17 `COLS=8 span` | 7-14, 16-25, 28 | - | 28 | 23 |
| rung 19 `COLS=5 FANOUT=1 span` | 7-14, 16-25, 28 | - | 28 | 23 |

15 is the shim's id, 26, 27 and 29-31 the column's controller ids. Ids 7, 9, 11-14, 17 and 19-23 give the lowest
maximum rules on every device of all four designs; 8, 10, 16, 18, 24 and 28 leave a second device at 4 in every
design that builds with them, and 25 in all but rung 17 `COLS=2`. The gate
was GREEN: some spare fits the target, and the cause of its overflow was the spare.

### The picker

`pickSpareCtrlPktId` keeps its avoid set (every controlled tile's id and every `aie.packet_flow` id in the device) and
scores each free id from 31 down to 7: the total, over the controlled columns, of the router's own cover
(`computeSubcubeCover`, now declared in `AIEPathFinder.h`) of that column's controlled ids with the candidate to avoid.
The lowest score wins; ties go to the highest id. Column 0's cluster {15, 26, 27, 29, 30, 31} has bit 3 set
throughout, so a spare with bit 3 clear (7, 16-23) leaves it one cube and 23 wins; 28 split it in two.
The score models the port where the spare is a class of its own beside the trunk, the source shim, which is where
the four-column `span` overflowed. It does not model a memtile or core trunk port, where the spare rides inside the
trunk class and the tile's own id (the memtile's 26) is what that class must avoid, nor does the shim's id 15 ride
the trunk. So the score ties spares the sweep separates: it scores 16 and 18 like 23, though they leave a second
device at 4 in every design, and scores 9 and 11-14 worse, though they are among the best. Of the builds here this
costs rung 17's 8-column `column`, whose later columns get 16 and 18 (see the step 2 census).
Lit: `column_control_overlay_spare_cube_aligned.mlir` (new) and `control_multicast_spare_avoids_data_id.mlir`
(re-planted: the data flow moved to 23, the spare expected 22) are red on the old binary and green on the new; the
suite is the Phase A baseline plus the new test (288: 287 PASS, 1 XFAIL). In each probe design the new build is
identical (`artifact_diff.py`) to the probe's forced-23 build.

### Regression: 54 arms

Every arm that uses a spare, both schedules: rung 19 `column` (CLASS core/dma/switch x FANOUT 2/3/4, NUM=4; CLASS=full
x FANOUT 2/3/4, NUM=8), `xroute`, `array`, `span` 2x2 / 4x1 / 5x1 and `SPAN_SRC_COL=1` (COLS 2-5, NUM=2); rung 17
`column` and `span` at COLS 2/4/8, blind `column`/`span` at 2 and `span` at 4. Baselines (`b0_*`) with the pre-change
toolchain, then `b1_*`:
- 2 identical: `xroute` (no multicast group);
- 50 changed, each only as a consequence of its spare (the spare id and the rules and switch writes it moves; one
  spare per column in `column` mode): 40 arms 28 -> 23; rung 17 2-column
  `column` and blind `column` 25,28 -> 22,23; 4-column `column` 23,24,25,28 -> 20-23; 8-column `column` 19-25,28 ->
  16-23; rung 19 `array` 28 -> 21;
- 2 newly building: rung 17 `COLS=4 span` adapt, both schedules (spare 23).

All 52 changed or new arms pass `deliver.py`, `wormhole.py` (SAFE) and `reach.py`, and rung 19's `bdcheck`. No
device's maximum rules per slave port rose; 192 device maxima fell from 4 to 3 (every device of every rung 19 `column`
and `span` arm, and 24 rung 17 devices).

### On device

| arm | spare (b0 -> b1) | serial med / min us | shim-parallel med / min us |
|---|---|---|---|
| `r19_core_f2` | 28 -> 23 | PASS, 100 / 99 | PASS, 56 / 55 |
| `r19_core_f3` | 28 -> 23 | PASS, 108 / 104 | PASS, 67 / 58 |
| `r19_core_f4` | 28 -> 23 | PASS, 115 / 113 | PASS, 71 / 69 |
| `r19_dma_f2` | 28 -> 23 | PASS, 106 / 102 | PASS, 63 / 54 |
| `r19_dma_f3` | 28 -> 23 | PASS, 112 / 109 | PASS, 70 / 68 |
| `r19_dma_f4` | 28 -> 23 | PASS, 108 / 107 (re-run; the first run wedged) | PASS, 72 / 70 |
| `r19_full_f2` | 28 -> 23 | PASS, 104 / 103 | PASS, 67 / 65 |
| `r19_full_f3` | 28 -> 23 | PASS, 110 / 109 | PASS, 68 / 66 |
| `r19_full_f4` | 28 -> 23 | PASS, 110 / 108 | PASS, 76 / 64 |
| `r19_switch_f2` | 28 -> 23 | PASS, 109 / 102 | PASS, 66 / 66 |
| `r19_switch_f3` | 28 -> 23 | PASS, 104 / 102 | PASS, 66 / 58 |
| `r19_switch_f4` | 28 -> 23 | PASS, 115 / 113 | PASS, 72 / 68 |
| `r19_array` | 28 -> 21 | PASS, 138 / 122 | PASS, 68 / 67 |
| `r19_span22` | 28 -> 23 | PASS, 126 / 107 | PASS, 76 / 72 |
| `r19_src1` | 28 -> 23 | PASS, 137 / 122 | PASS, 76 / 73 |
| `r19_span41` | 28 -> 23 | PASS, 148 / 124 | PASS, 106 / 76 |
| `r19_span51` | 28 -> 23 | PASS, 151 / 138 | PASS, 72 / 70 |
| `r17_c2_column` | 25,28 -> 22,23 | PASS, 199 / 196 | PASS, 92 / 81 |
| `r17_c2_columnblind` | 25,28 -> 22,23 | PASS, 184 / 166 | PASS, 90 / 85 |
| `r17_c2_span` | 28 -> 23 | PASS, 210 / 177 | PASS, 89 / 84 |
| `r17_c2_spanblind` | 28 -> 23 | PASS, 185 / 177 | PASS, 85 / 83 |
| `r17_c4_column` | 23,24,25,28 -> 20,21,22,23 | PASS, 300 / 263 | PASS, 94 / 77 |
| `r17_c4_span` | none (build failed) -> 23 | PASS, 258 / 246 | PASS, 98 / 94 |
| `r17_c4_spanblind` | 28 -> 23 | PASS, 258 / 222 | PASS, 116 / 116 |
| `r17_c8_column` | 19,20,21,22,23,24,25,28 -> 16,17,18,19,20,21,22,23 | PASS, 396 / 378 | PASS, 119 / 109 |
| `r17_c8_span` | 28 -> 23 | PASS, 362 / 349 | PASS, 108 / 104 |

All 52 arms PASS, 0 timeouts, every row gated per dispatch; serial first, one arm at a time, shim-parallel only on
SAFE arms (all were); `xrt-smi validate` passed before, after, and between every stop (XRT 2.25.0, amdxdna
2.25.0_20260922, firmware 1.1.2.65). Latency: warmup 1, iters 6, clock not pinned; a smoke figure.

One wedge, not reproduced. The first run of `r19_dma_f4_ps0` (spare 23) wedged on `config_1`: timeout after 2.06 s,
0 of 4 rows delivered, every row still poisoned. Its routes are identical to `r19_core_f4_ps0`'s, which passed on
the same spare minutes before; its payload differs from the spare-28 baseline's only in the spare's bytes (same size,
172 bytes differ). Three single runs followed, `validate` green between each: `r19_core_f4_ps0` again, PASS;
`b0_r19_dma_f4_ps0` (spare 28), PASS; `r19_dma_f4_ps0` again, PASS. The rest of the batch ran with one re-run
allowed per arm and needed none. So the arm has one wedge in two runs and its baseline one pass in one run; the
cause is not attributed. The baseline's run reported `init_us=4791`, against about 41000 in every other run
(unexplained).

### The step 2 decision

Ports still at 4 rules on any device, from each build's `aie.packet_rules` (serial and shim-parallel builds give the
same census), on every changed or new arm: none on rung 17 `COLS=8 span`, rung 19 `span` 2x2 / 4x1 / 5x1, or any
rung 19 `column` arm or rung 17 `column` arm below 8 columns except the one listed. The rest:

| build | port | classes | the fourth rule |
|---|---|---|---|
| rung 17 `COLS=2 span` | `sequence_config` memtile (1,1) South:2 | 3 | the trunk takes 2 cubes around the memtile's own id 26, plus the data leg (id 1); unchanged by the spare |
| rung 17 `COLS=2 column` | `sequence_config` memtile (1,1) South:2 | 3 | the trunk takes 2 cubes around the memtile's own id 26 (the spares 22, 23 fold into one), plus the data leg (id 1); 4 in b0 too |
| rung 17 `COLS=8 column` | memtile (7,1) South:0 and (5,1) South:5, both devices | 2 | the trunk {27, 29, 30, 31} plus its column's spare (16, 18) takes 3 cubes around the memtile's own id 26; column 6's spare 17 folds into the trunk at 3 rules. 4 in b0 too. The score's memtile gap (above) |
| rung 17 `COLS=4 span` | `sequence_config` shim (0,0) South:3 | 4, one cube each | trunk, shim id 15, multicast (spare 23) and data leg 0 on the source port |
| rung 19 `array` 2 columns | tile (0,3) South:5, every device | 4, one cube each | trunk North, cross-sourced ids East, own id, multicast fork |
| rung 19 `array` 2 columns | tile (0,2) South:2, every device | 3 | spare 21 sits in the cube column 1's ids 22, 23 join on column 0's trunk |

Verdict: **3a clears the target, but step 2 is still needed.** The target builds and passes on device on both
schedules, and two of the remaining hot ports hold a trunk class and a multicast class on one port at one cube each,
where no id choice lowers the count. The next plan is step 2, F2a' first, with those two ports (rung 17 `COLS=4 span`
shim (0,0) South:3 and rung 19 `array` tile (0,3) South:5) as its gate designs. The `array` tile (0,2) port is a gap in
the picker's proxy: it scores clusters by each tile's column, while `array`'s cross-sourced ids ride column 0's
trunk. Scoring by the trunk (the tile's `ctrl_pkt_src_col`) would move that spare out of the cube; that is a
hypothesis, not built. The 8-column `column` ports are the other gap: a score that covers each trunk's ids plus the
spare against the memtile's own id would avoid 16 and 18 there (free ids 7, 9 and 11-14 remain); also a hypothesis.

## Multicast groups (2026-09-23, npu2) -- column ranges on shim-row nets

Spec `../docs/xcol-multicast-groups-spec.md`, plan `../docs/xcol-multicast-plan-groups.md`. A build can split its real
cores into contiguous column-range multicast groups, each sourced from its lowest column's shim, each on its own spare,
with its net kept on the shim row and then up each member column. `column` and `span` are the two ends.

**Interface.** aiecc `--ctrlpkt-span-groups=<a-b/c/...>` (with `--ctrlpkt-multicast=span` and
`--reconfig-method=ctrlpkt`, not with `--ctrlpkt-span-src-col`); overlay pass option `span-groups=`, appended to the
pipeline string only when set; rung knob `SPAN_GROUPS` in rungs 17 and 19 (rung 17 also gained `SPAN_SRC_COL`). The
overlay records the canonical string (sorted, a single column written `a`) as the device attribute
`ctrl_pkt_span_groups` on every participating device and on `@ctrl_pkt_overlay`. Columns in no group get per-tile
delivery. Rejected, each message naming the canonical string: a malformed group, a column outside the device,
overlapping groups, a reversed range, a group with fewer than two real cores ("omit column N for per-tile delivery"),
the option without `multicast=span` and with `span-src-col` (lit `column_control_overlay_span_groups_errors.mlir`,
aiecc `reconfig_span_groups_guard.mlir`).

**Measured, as the spec asked.** `/` and `-` pass through the MLIR pass-option parser intact: `span-groups=0-1/2-3` and
the unsorted `3/2/0-1` parse (the latter canonicalizes to `0-1/2/3`), and rung 17 `SPAN_GROUPS=0-3/4-7` through aiecc
records `"0-3/4-7"` on all three devices. The source stamp covers every member: `b1_r17_c8_span_ps1` has 96 member
tiles and 96 carry `ctrl_pkt_mcast_src_col = 0`.

**The net.** With `ctrl_pkt_span_groups` on the overlay device, the adaptive capture's East/West penalty above row 0
is raised from 1e6 to 1e9 (`kShimRowOnlyPenalty`). It is soft, so `net_check.py` gates every group arm under
`PIN=adapt`. Lit `pin_control_overlay_span_groups_shim_row.mlir`: four cores on row 2 route East along row 2 unset,
and along the shim row with `span-groups=0-3` (walked: all four cores reached, East masters only at (0..2,0), in both
the overlay and the replayed config device).

**G0 and G1 (binary identity, `artifact_diff.py`).**

| falsifier | arms | result |
|---|---|---|
| G0 | 52 `span`/`column` arms of the Phase B1 regression (rungs 17 and 19, both schedules), rebuilt `g0_*` vs `b1_*` | 52 identical |
| G0 | lit suite | 376 -> 380 discovered: the 4 new tests; 369 PASS, 1 XFAIL, 10 UNSUPPORTED; `router_diff.py` 0 of 71 differ; 52 overlay runs (13 lit inputs x 4 option sets) old vs new `aie-opt` identical |
| G1 width 1 | rung 17 `COLS=8 SPAN_GROUPS=0/1/2/3/4/5/6/7` vs `column`, both schedules | identical |
| G1 width 8 | rung 17 `COLS=8 SPAN_GROUPS=0-7` vs unset `span`, both schedules | **changed** (traced below); device PASS |

G1 width 8 is missed. The pre-pinning IR is identical up to the provenance attribute. The overlay capture differs in
exactly the seven pinned trees on source shim (0,0) DMA:0: the spare 23 and column 0's residuals, which share that
source port (the scope spec §4 predicts for constrained arms). Both nets pass `net_check.py`; the shim-row East/West
channel moves from 2 to 3, and at column 7 the spare climbs on its own North:1 instead of merging into the trunk's
North:0. Maximum rules per device stay 3, with one fewer port at 3 on each device; control payload 37152 -> 37248 B.
The only input difference is the attribute, so the raised penalty is the cause. The costs were not shown tied, so
this is recorded as a capture change, not tie drift.

**G3a, G3, G4 (rung 17, `PIN=adapt`).** Offline gates (`net_check`, `deliver`, `wormhole`, `reach`) all green on every
arm, wormhole SAFE; no build overflowed. G3a's red side: `net_check.py` on unconstrained `b1_r17_c4_span_ps{0,1}` fails,
East masters at rows 3 and 4.

| arm | groups | spares @ source | max rules seq / overlay | control payload | prediction | device ps0 / ps1 |
|---|---|---|---|---|---|---|
| G3a `COLS=4 SPAN_GROUPS=0-3` | 1 | 23 @ 0 | 4 / 3 | 20688 B (unconstrained 20352) | shim (0,0) South:3 stays 4 in `sequence_config`: met | PASS / PASS |
| G3 `COLS=8 SPAN_GROUPS=0-3/4-7` | 2 | 23 @ 0, 22 @ 4 | 4 / 3 | 41952 B | shim (4,0) South:3 goes 3 -> 4: met | PASS / PASS |
| G4 `COLS=8 SPAN_GROUPS=0-3` | 1, columns 4-7 per-tile (unstamped) | 23 @ 0 | 3 / 3 | 115536 B | - | PASS / PASS |
| G1 w8 `COLS=8 SPAN_GROUPS=0-7` | 1 | 23 @ 0 | 3 / 3 | 37248 B | - | PASS / PASS |

For scale at `COLS=8`: `column` 71424 B, unset `span` 37152 B. Device: `xrt-smi validate` 3/3 before, between and after
the batches; serial arms first; every arm passed on its first run, 0 timeouts. Smoke latency medians (warmup 1, iters
6, clock unpinned): serial G3a 260, G4 499, G3 457, G1 w8 422 us; shim-parallel 146, 189, 192, 138 us. No arm
overflowed, so these builds give step 2 no new gate design; G3a and G3 each hold a source port at 4 rules.

**Harness.** Every ELF of rungs 17 and 19 now depends on a per-ELF stamp of its exact aiecc flags
(`$(BUILDDIR)/.aiecc_<elf>`), so a compile-only knob rebuilds it (rung 17 README, "Stale ELF"). The tools suite had
been passing on stale fixtures: six planted tests hard-coded spare 28, which the Phase B1 picker moved to 23, and the
fixtures were last rebuilt before the picker. Rebuilt now, they failed under the unchanged test file; they now read
the fixture's spare from its stamps (43 tests OK).

### Shared prefix drain (2026-09-24)

Plan `../docs/xcol-multicast-plan-shared-prefix-drain.md` (mlir-aie `54607c4a8`). In the shim-parallel schedule,
`AIECtrlPacketToDma`'s `emitPhase` packs the prefix source columns of a phase first-fit, in ascending column order,
into batches whose trees share no tile, and gives each batch one push-all/await-all. A tree is the tile set of the
`ctrl_pkt_pinned_route` on the spare flow sourced at the group's source shim (adaptive and blind pinning both write
it). A source with no decodable route (`PIN=off`, hand-written IR) gets a batch of its own. A source column that
carries prefixes on two spares is an error. The serial schedule, a phase with one prefix source, the config -> enable
barrier and the residual phase are unchanged. Disjoint trees exclude a cycle between the prefixes only; `wormhole.py`
on each changed build is what excludes a longer one through data or completion-token worms. Lit
`ctrl_pkt_to_dma_prefix_{disjoint,overlap,noroute,noroute_first,two_spares}.mlir` (routes taken by round trip from
`pin_control_overlay_span_groups_shim_row.mlir` with `span-groups=0-1/2-3`); `overlap` and `noroute` were shown red
with every source forced into the first batch, and `noroute_first` (a routed source after a no-route one) with the
no-route batch's guard dropped.

**Identity.** The groups plan's 62 builds (56 `g0_*`/`g1w*` regression arms and the 6 `g3a`/`g3`/`g4` arms), rebuilt:
61 identical under `artifact_diff.py`, and only `g3_ps1` changed, the one arm with two prefix sources in a phase. Lit
suite 381 -> 386 discovered (the 5 new tests), 375 PASS, 1 XFAIL, 10 UNSUPPORTED.

**Drained epochs** (rung 17, `COLS=8`, bytes pushed per epoch, decoded with `sbx_model.epochs`):

| arm | groups | epochs | per epoch |
|---|---|---|---|
| `g3_ps1` (before) | `0-3/4-7` | 6 | 4884, 4884, 21060, 12, 12, 11100 |
| `d_g3_ps1` | `0-3/4-7` | 4 | 9768, 21060, 24, 11100 |
| `g1w8_ps1` (one group) | `0-7` | 4 | 4884, 21156, 12, 11196 |
| `d_w2_ps1` | `0-1/2-3/4-5/6-7` | 4 | 19536, 21132, 48, 11172 |

In `d_g3_ps1`'s trees, spare 23 from (0,0) and spare 22 from (4,0) cover 24 tiles each, columns 0-3 and 4-7. In
`d_w2` the four trees are adjacent (each meets the next at neighbouring shims), share no tile, and merge into one
epoch per phase. Column 4's prefix rides `A_L3L2_2_shim_alloc`, the shim channel it shares with data.

**Gates and device.** `net_check`, `deliver`, `wormhole` (SAFE, 0 findings) and `reach` pass on `d_g3_ps1`,
`d_w2_ps0` and `d_w2_ps1`. Maximum rules per slave port are 4 in `sequence_config` (the source shims' South:3: (4,0)
for `d_g3`, (2,0), (4,0), (6,0) for `d_w2`) and 3 on the overlay; nothing overflowed. `xrt-smi validate` passed 3/3
before, between and after the batches; serial first; every arm passed on its first run, 0 timeouts.

| arm | schedule | device | smoke latency med / min (us) |
|---|---|---|---|
| `d_w2_ps0` | serial | PASS | 518 / 454 |
| `d_g3_ps1` | shim-parallel | PASS | 143 / 127 |
| `d_w2_ps1` | shim-parallel | PASS | 165 / 148 |

The latencies are smoke (warmup 1, iters 6, clock unpinned) and support no comparison; the groups plan's `g3_ps1`
read 192 / 162 us on another day.

**Independent rest chains (2026-09-24).** Plan `../docs/xcol-multicast-plan-independent-chains.md` (mlir-aie
`2a91f4182`). In a phase with prefixes, a rest column chain waits for the prefix batches only if a prefix orders it:
its source column holds a tile of the union of the phase's prefix trees, or it configures a tile outside its own
column (cross-sourced, `ctrl_pkt_src_col`). Every other rest chain is pushed with the first batch, and a column's
chain moves whole. If any batch has no decodable route the trees are unknown and every rest chain waits. The shared
drain is the case where every rest chain is dependent. Lit `ctrl_pkt_to_dma_prefix_rest_{free,column,xsrc,noroute}.mlir`;
`rest_free` was red before the change, and dropping each of the three clauses in turn turns only its own test red
(`noroute`, `column`, `xsrc`).

- **Identity.** 65 builds rebuilt (the shared-drain plan's 62 plus `d_w2_ps0`, `d_w2_ps1`, `d_off8_ps1`): 55
  identical, and exactly the 10 predicted changed, all shim-parallel. Rung 17: `g0_r17_c2_span_ps1`,
  `g0_r17_c2_spanblind_ps1`, `g0_r17_c4_span_ps1`, `g0_r17_c4_spanblind_ps1`, `g3a_ps1`, `g4_ps1`. Rung 19:
  `g0_r19_span22_ps1`, `g0_r19_span41_ps1`, `g0_r19_span51_ps1`, `g0_r19_src1_ps1`. Lit suite 390 discovered (379
  PASS, 1 XFAIL, 10 UNSUPPORTED). Two tools-suite fixtures (`build_t0d_span`, `build_t0d_r17span`) changed too;
  each has the flags of a run-list arm.
- **Epochs.** `g4_ps1` (`SPAN_GROUPS=0-3` on 8 columns) goes from 5 epochs (4884 / 99276 / 12 / 192 / 11172 B) to 4
  (93480 / 10680 / 204 / 11172 B): columns 4-7 hold no tree tile, so their config (88596 B) rides the config prefix
  epoch and their enables ride the enable prefix epoch, which then drains once. The other nine keep their epoch
  count; only bytes move from the rest epoch to the prefix epoch (36-72 B per entry).
- **Gates.** `deliver`, `wormhole` (SAFE, 0 findings) and `reach` pass on all 10; `net_check` returns the same code
  as each build's reference (0 for `g4`, `g3a`, `span51`; 1, `EW-ABOVE-SHIM`, for the other seven, as before). The
  tools test `test_independent_rest_joins_prefix_epoch_and_is_safe` pins `g4`'s 4 epochs and SAFE, and goes UNSAFE
  with the prefix epoch's await dropped (45 tests OK).
- **Device.** `xrt-smi validate` 3/3 before and after. All 10 arms passed on their first run, 0 timeouts.
- **Latency** (rung 17 README, "Latency: a drain against a byte"). Unresolved at 10 paired repetitions: `g4`
  before - after +4.0 us [-2.5, +10.5], and the `g3a` contrast, which moves only 48 B, reads as large.

**Correction (2026-09-24, cost-model review).** The `d_g4_ps1` - `d3_g4_ps1` drain contrast above also moved
critical-path bytes (busiest-shim words per epoch, `sbx_model.epochs`, decoded 2026-09-24): `d_g4_ps1` 7320 words
against `d3_g4_ps1` 6849, a difference of 471 words. So the "+4.0 us" pairing above is a confounded contrast, not
a measured drain cost.

## Latency campaign tools (cost model A0, 2026-09-24)

Three tools in `tools/` carry the cost model's device campaigns (`../docs/ctrl-mcast-cost-model-spec.md`, "A0:
scout"). The frozen protocol they run under is in the rung 17 README, "Frozen latency protocol (A0)"; the gate's
result is in the rung 20 README.

- **`campaign.py <arms> --reps N --seed S --tag T [--samples]`** runs an interleaved device campaign. `<arms>` has
  one line per arm: `<rung> <name> <make vars>` (rungs 17, 18, 19, 20). Every repetition runs each arm once, in an
  order shuffled with seed `S*1000 + rep`. For each arm it:
  - runs `make BUILDDIR=<builddir> <vars> all` first; a non-zero exit or any `==>` line in its output (something
    was rebuilt) makes the arm `NOTRUN` (rc 3) without touching the device;
  - takes the `./test.exe` line from `make -n ... run` and starts it directly in the build dir; no such line is
    `NOTRUN` (rc 4);
  - writes the raw log, and with `--samples` the per-dispatch samples (`SAMPLES=` on the make line), to
    `$TMPDIR/cp_<T>_<label>_rep<k>_r<try>.*`.

  An arm passes on rc 0, 0 timeouts and `result=PASS`. A failure is re-run once: a pass then is logged
  `INTERMITTENT`, a second failure writes `STOP at rep=<k> <label>` and ends the campaign (exit 1). `NOTRUN` counts
  as a failure. The result lines go to `$TMPDIR/cp_<T>.txt`, which ends in `CAMPAIGN DONE` only when every arm
  passed. A name is a bare build dir or `label@builddir`: the label keys the logs, samples and result lines, and the
  build dir is `BUILDDIR=` and the `test.exe` cwd, so one ELF can be timed under several labels (rung 17's
  `full@fl_col8` and `data@fl_col8`; rung 20's per-class entries of one union).
- **`lat_stats.py`** is the statistics library. `read_samples` keeps the timed (`pass >= 0`), completed `run`
  samples of a `--samples` file; `invocation_stats` reduces one invocation to min, q10, q25, median, mean and a 10%
  trimmed mean; `pick_statistic` returns the one of min, q10, q25 and median with the lowest between-invocation sd;
  `paired` gives the median of the per-repetition differences, its bootstrap 95% interval (20000 resamples, seed 0)
  and the sign counts; `power_n(sd, effect)` is `ceil(2 (2.8 sd / effect)^2)`.
- **`gate.py <in.json>`** is the A0 gate, and it is the pre-registration: its rules were committed in `9978bdd71`
  before any gate measurement existed, and changing it needs the user's approval. It freezes:
  - the threshold, 2% (`THRESHOLD`); an input `threshold` that differs is an error;
  - the comparators, `ps_off` or `blockwrites`; anything else is an error;
  - the interval: numerator the count-weighted sum of per-class savings (low ends for the lower bound, high ends for
    the upper); denominator the comparator's token, minus, under `ps_off` only, the count-weighted per-class
    blockwrites-minus-`ps_off` delivery time (part (a)): the lower bound takes the token's high end minus part (a)'s
    low ends, the upper bound the token's low end minus part (a)'s high ends; a non-positive denominator is an error;
  - the order of the checks and the outcomes: `median_instrument_failed`, `class_missing`,
    `not_deliverable_for_union` / `no_admissible_arm`, `proxies_misrepresent`, then `pays` (lower bound above 2%;
    `pays_conditional` with the proxied designs named when a class is proxied), `does_not_pay` (upper bound below
    2%) or `straddle`.

  It prints `<outcome>` or `<outcome> lo=<f> hi=<f>`.

The suite has 8 latency tests (`Latency`: statistics, sample reading, blocked shuffling, the stop rule,
`label@builddir`, and `run_arm` against an injected runner, `NOTRUN` on `==>` and on a missing `test.exe` line) and
21 gate tests (`Gate`: every outcome, the frozen threshold, the comparator and `unfolded` refusals, the 2% boundary,
the denominator's sides with part (a) low != high, the proxied-class bracket): 75 tests OK.

## Offline multicast masterset check (independent)

`gen.py --emit-ctrl-spine` emits a standalone hand-authored control MULTICAST
spine + its FileCheck lines; `make checkspine` / `make spinesweep` lower it through
the control-freeze + pathfinder passes and prove the N destinations collapse onto
ONE `is_ctrl_pkt_overlay` masterset at the shim (a genuine switchbox multicast).
This is the routing-substrate proof, independent of the device design above.

## `sync_sat.py` checkpoint

`sync_sat.py` (`../docs/ctrl-delivery-cleanup-spec.md`, "Hardware-safety gate") is the offline safety gate for the
delivery-mechanism refinements kept by the cleanup spec's revision 5 (V2, G1, S2, V4 and V1): a token layer over
host TXN pushes and control-payload task-queue writes, matched per (column, row, direction, channel) into a FIFO,
that a sync consumes an unconsumed token, that every token-issuing push is awaited in its own entry, and that a
token-less control push is otherwise shown ordered before its entry ends (a token-less data push is assumed
complete by the entry's awaited output, the design's data-plane contract, counted rather than checked); a register
layer, an image of value sets keyed by (column, row, tile type, offset) over the shim Mux/Demux, DMA channel ctrl
and task-queue registers and the overlay's switch registers, evaluated under all four LOAD_PDI models (CDO over
current / DEFVAL-then-CDO, each with repeated loads applied and skipped) and checked against the overlay invariants
(control-trunk mux bit, Controller_ID) and a hop-presence walk of every packet's route against the decoded image
(a chain's packets see every value of each chain in flight with it, whichever was pushed first);
and a host/payload overlap report. Inputs: the TXN of every entry (`.ctrltext` / `npu_insts_full_elf_*.bin`), each
entry's control payload (`*.ctrlpkt.bin`), the runlist order per arm (the build's `ctrl_pkt_overlay_config.json`
instance order for llama and rungs 17-19; a tool argument for rung 20, one class or the ordered 12-class list), and
the PDIs the TXN's LOAD_PDI ops actually load, resolved through the config JSON's `PDIs` list and decoded from their
CDO records. The one intermediate-MLIR read is `input_physical.mlir`, used to walk a control push's payload writes
to the tiles its packets reach; every walked hop is checked against the decoded register image (implemented, no
other master at that hop carrying the packet, header kept), and a walk problem is a finding (`WALK`).

The falsifier suite (`test_sync_sat.py`) plants each hazard and requires the tool RED on it: FT1 a token-issuing
push never awaited (`test_ft1_unawaited`), FT1b a token-less control push with no later awaited push on its queue
(`test_ft1b_tokenless_control`), FT1c an orphan token from a payload task-queue write
(`test_ft1c_payload_token`, `test_ft1c_payload_push_without_token`), FT2 a sync with no token-issuing push
(`test_ft2_sync_without_token`), FT3 the naive control-trunk skip caught in-chain
(`test_ft3_mux_cleared_in_chain`, `test_ft3_naive_skip_on_fixture`), FT4a a payload write to a token-issuing shim
channel's ctrl register (`test_ft4a_payload_write_with_elided_repair`), FT4b-x the same write in an earlier epoch
than a later push, repaired by today's maskwrite -- RED under the host-MMIO rule, GREEN under the stream rule alone
(`test_ft4b_x_earlier_epoch_repaired`), FT4b-s the write in the pushing chain itself, RED under either rule
(`test_ft4b_s_pushing_chain_writes_its_ctrl`), FT6 the CDO decoder recovers the overlay's Mux_Config invariant
(`test_ft6_overlay_mux_records`), FT7 the overlap report carries the llama `op9_Softmax` lock addresses
(`test_ft7_softmax_lock4`), FT8 a control push queued behind a token-less data push whose sync precedes the entry's
awaited output (`test_ft8_control_behind_data`), FT9 a hop dropped from the decoded image
(`test_ft9_hop_removed_from_the_image`) and FT9b an extra master enabled at a walked hop
(`test_ft9b_extra_master_in_the_image`). Three more plant a hazard or an input fault: a transient Mux value in the
last packet of a chain pushed after another in the same epoch, RED whichever chain was pushed first
(`test_in_flight_values_do_not_depend_on_push_order`); a control-payload write into a shim DMA BD register, refused
as an input the model does not track (`test_payload_write_into_shim_bd_range_refused`); and a TXN the decoder
rejects, or a missing build, reported as an input error (exit 2), never as RED (exit 1)
(`test_cli_decoder_error_is_an_input_error`). (FT5, the seed cross-check against `ctrl_pkt_overlay_seed.json`, was
G3's only; it was removed with the rest of the image-diff surface when G3 was dropped.) All pass (tools suite: 160
tests).

**Per-arm results.** Every shipped rung 17-20 arm and the six llama arms are GREEN, zero findings. Green is
necessary, not sufficient: the spec's scope table names what the tool does not cover and what does (G1's core-start
class is G1's own precondition checker; V2's BD liveness across the entry boundary is a written argument; shim
task-queue and TCT FIFO depth and the driver's ERT chain packing are written arguments).
- Rungs 17-19 (70 arms): one `sync_sat.py` run per arm (its build's JSON instance order), 70/70 GREEN.
- Rung 20 (6 arms, `off`/`column`/`span` x `ps0`/`ps1`): each of the 12 `sync_model.runlist` classes singly, and
  the full 12-class list in that order, 13 runs per arm, 78/78 GREEN. The 148 rung runs take 4:25 wall time in all,
  run one after another.
- Llama (6 arms: `ctrlpkt`, `ctrlpkt_column`, `ctrlpkt_span`, `ctrlpkt_parallel`, `ctrlpkt_parallel_column`,
  `ctrlpkt_parallel_span`), one run each over the full 322-entry runlist, 6/6 GREEN:

  | arm | entries | tokenless_data | tokenless_data_unclosed | unknown_words | overlap | wall time |
  |---|---|---|---|---|---|---|
  | ctrlpkt | 322 | 4706 | 2393 | 32 | 2 | 3:37.39 |
  | ctrlpkt_column | 322 | 4706 | 2393 | 32 | 2 | 2:09.75 |
  | ctrlpkt_span | 322 | 4706 | 2393 | 32 | 2 | 2:03.33 |
  | ctrlpkt_parallel | 322 | 4706 | 2393 | 32 | 2 | 3:08.19 |
  | ctrlpkt_parallel_column | 322 | 4706 | 2393 | 32 | 2 | 1:56.50 |
  | ctrlpkt_parallel_span | 322 | 4706 | 2393 | 32 | 2 | 1:52.36 |

  Wall time is `/usr/bin/time -v`'s elapsed time per run, two runs at a time, on a 32-core host shared with the
  ad-hoc value-set measurement below.

  The token-less data counts match the audit's per-token figures (4706, 2393 unclosed) on every arm; they are an
  assumption's count, not something an item here changes.

**Overlap lists.** For every rung 17-20 arm, on every runlist run, the overlap report is empty: no address is
written by a host write32/maskwrite32/blockwrite after a payload write to it in an earlier or the same epoch of the
same entry. For each llama arm the report holds exactly one instance, at two addresses: `op9_Softmax`'s host writes
of core locks 4 and 5 (tile-local offset 0x1F040 / 0x1F050, column 0, row 2 -- 0x21F040 / 0x21F050 in the spec's
full-address form), recurring at all 16 `op9_Softmax` occurrences per token, after a payload write to the same
locks earlier in the entry (`initLocks` zeroes all 16 locks then inits lock 4, `AIERT.cpp:681-711`). Data memory
0x1400 of row 2, also host-written by the Softmax RTP handshake, is not in the report: no payload write reaches it,
so there is nothing for the host write to race. The report is event-order (a payload write earlier in the same
entry, at the same or an earlier epoch), a conservative superset of the spec's earlier-epoch list.

This is the FT4b-x race class, live in shipped code: on hardware the command processor's MMIO writes and stream
packets are unordered, so nothing shows the payload's lock-4 init lands before the host's set; if it does not, the
core waits on its RTP lock and the output sync hangs. It rests on: the enable epoch's extra drain and the host
round trip it buys between the config drain and the RTP writes, and the stream-landing assumption that a payload
write has landed by its chain's drain. **G1** (removes the enable epoch) and **V2** (moves the entry boundary) both
shrink or remove that slack and must address this lock pair in their pre-device argument; neither is scoped to
assume it away.

**Open finding: rung 20's 12-class list in one hardware context.** Dispatched in one hardware context (by a host
mode since removed, mlir-aie `0533d6117`), the 12-class list timed out with a driver TDR at position 10,
`main:gemv_ffn_rms`, on `c0_r20_off_ps0`'s writable copy (`h9_r20_off_ps0`); positions 1-9 completed and matched
their references. `sync_sat.py` is GREEN on that list. The cause is unexplained: a bug in that host mode, or state
carried across entries outside the tool's domain. It must be attributed before the tool gates V2 or V4.

**Known coverage limits.** Every shipped build carries exactly one `LOAD_PDI` (`main:init`'s); none of rungs 17-20
or llama has a per-configuration overlay reload, so the tool's four LOAD_PDI models (CDO-over-current /
DEFVAL-then-CDO, repeated loads applied or skipped) cannot diverge on any shipped arm -- that divergence is
exercised only by the unit tests' planted per-config loads. The repeat-skip models (a repeated load of the same PDI
skipped) are the "no overlay reload" model for V4, over the tracked register domain only; locks, BDs, program
memory and memtile state stay V4's own argument. No register ends an entry with more than one possible value in
its tracked image, in any of the 154 runs above, under any of the four models, in either pass: an ad-hoc
measurement, not CLI output (a `sync_sat.Walk` subclass that records the largest value set in the image after
every entry, run over the same runlists; the largest set is 1 everywhere).

**Labelled assumptions**, carried by every green result above:
- **Stream landing by drain.** A payload write on one chain lands by that chain's drain; a drain proves the DMA
  finished reading, not that the write arrived at the tile (`AIECtrlPacketToDma.cpp:735-741`). It is also the enable
  barrier's cross-shim assumption (within a column, enables already follow the config on the same stream).
- **Host MMIO vs payload.** A host write32/maskwrite32/blockwrite is not ordered after a payload write to the same
  address issued in any earlier epoch of the entry (unordered on hardware); across commands, entry k's payload
  writes are treated as landed before entry k+1's host MMIO, since the entry ends with awaited drains and the next
  command starts after it.
- **DEFVAL initial image.** A register the model has not yet seen starts at its aie-rt DEFVAL
  (`xaie2pgbl_params.h`), including Controller_ID bits 15:13, which nothing in the runlist ever writes.
- **Merged syncs.** A sync with `ncol` or `nrow` > 1 consumes one token per (column, row, direction, channel) key it
  covers. V1's investigation must confirm this before the tool's green counts for V1.
- **Tokens surviving command boundaries.** The TCT sync matches only (column, row, direction, channel), not the
  entry it belongs to; an unconsumed token left at an entry's end is carried into the next entry's FIFO rather than
  dropped, a conservative choice (firmware TCT state across runlist commands is unverified).

## G1: merge-enable (the enable-epoch drain, opt-in) (2026-09-26, npu2)

Under shim-parallel delivery every configuration drains its config chains, then pushes and drains its enable chains:
the enable epoch (`AIECtrlPacketToDma.cpp:795`, "the load-bearing barrier by default"). aiecc `--ctrlpkt-merge-enable`
(`MERGE_ENABLE=1` in `common/common.mk`, rungs 17-20) removes that epoch, with its drain, pushes and awaits, from a
configuration whose every enabled core provably waits on host-fed data before any side effect. The enables then ride
the tail of their own column's config chain. Off by default; serial delivery has no phases and is untouched. Spec:
`../docs/ctrl-delivery-cleanup-spec.md`, "G1" and the "G1 and M0 as built" note under "Revision 5"; plan:
`../docs/ctrl-delivery-plan-g1-m0.md`. Code: `718e2603e..e031c3712`.

**The checker, `aie-ctrlpkt-core-start-check`** (AIEX, `lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp`).
A module pass in aiecc's input-with-addresses pipeline, run only under the flag, after objectFifo lowering and before
SCF-to-CF, so core bodies still hold `scf.for` and `aie.use_lock` and data movement is still unrouted `aie.flow` /
`aie.packet_flow` plus `aie.shim_dma_allocation`. Per core:
- **The gating acquire** is the first blocking acquire in program order that cannot succeed on the lock's initial
  value (`init < v`; a lock with no `init` on a core tile starts at 0, since `initLocks` zeroes it). An
  acquire-equal on `init > v` is not a gate. A lock value or initial value that is not a constant refuses the core.
- **Before it** nothing may run that has a memory effect: no store, load, call, release, stream or cascade op, and no
  region op other than an `scf.for` with constant bounds `lb < ub` (the unsigned comparison for an unsigned loop),
  which the walk enters. An effect-free op with a memref operand is refused too (an op declared `Pure` can still read
  through one, `aievec.upd`), unless it is a view (`collapse_shape`, `subview`, `reinterpret_cast`, `cast`), which
  only computes an address.
- **Locks.** Every lock acquired up to the gate is on the core's own tile; a non-blocking acquire is refused. A lock
  reached through anything but a direct `aie.lock` result (an `arith.select`, an iter_arg, a function argument, a
  lock passed to a call) refuses every core of the device, since releases are keyed on the `aie.lock`.
- **Host ops.** No runtime-sequence `write32`, `maskwrite32` or `blockwrite` may target the core's tile (by its
  column/row, or its buffer symbol resolved in the device). The host ops read are those of every sequence in the
  same entry: the device's own, and any sequence in the module that configures it (`aiex.configure`) or loads its
  PDI (`aiex.npu.load_pdi`). A host `set_lock` of one of the device's locks makes that lock not host-fed; one of
  another device's locks counts as a host write to that lock's tile. The runtime sequence is modelled against an
  allow-list (`write32`, `maskwrite32`, `blockwrite`, `set_lock`, the `dma_*_task` ops, `npu.dma_memcpy_nd`,
  `npu.dma_wait`, `npu.sync`, `npu.load_pdi`, and effect-free ops; inside an `aiex.configure` region only
  `aiex.run` and effect-free ops): any other op, or a host op whose target is unresolved, refuses the device's cores.
- **Host-fed releasers.** Every releaser of the gating lock is host-fed: a proved core; an S2MM BD with a known,
  nonzero length (a zero-length BD is refused) on a channel whose every `aie.flow` / `aie.packet_flow` source is a
  runtime-driven shim MM2S channel (an `aie.shim_dma_allocation`, not a static `aie.shim_dma`) or a host-fed MM2S
  channel; or an MM2S BD whose acquire is blocking, enabled (`acq_en`), on its own tile (not host-written), gating
  (`init < v`) and on a host-fed lock. So the walk goes back through memtile relays, packet flows and other proved
  cores to the shim.
- A core given as `elf_file` is refused.

A proved core gets the unit attribute `ctrl_pkt_core_gated`; an unproved one gets a remark naming the reason.
`AIEExpandLoadPdi` copies a core's proof onto that core's enable packet, and `AIECtrlPacketDedupMulticast` keeps it
on a merged column-multicast enable only if every member's enable had it.

**The merge** (`aie-ctrl-packet-to-dma{merge-enable=true}`), per configuration, all or nothing. The enable groups
join the config groups only if:
1. every packet from the first enable on is a core enable carrying the proof;
2. every config and enable BD is issued from its own column's shim (`srcCol == col`);
3. no BD carries a cross-column prefix.

Otherwise the configuration keeps its whole enable epoch, with a remark at its first enable packet ("keeps its enable
epoch: <reason>"). Off and column-multicast configurations can merge. Span configurations with a cross-column prefix
never do; a span configuration whose groups are all single-column has no prefix and may merge (rung 20 `span`
`rmsnorm`, `transpose`). Xroute and array keep the epoch while any tile's BDs issue from another column.

**Checker census** (core attributes in `input_with_addresses.mlir`, every `g1_` arm):

| rung | arms | cores proved | kept-epoch remark (shim-parallel arms) |
|---|---|---|---|
| 18 | off, column, span x ps0/ps1 | 256/256 on every arm | span ps1: 8 configurations, "a cross-column multicast prefix (span)" |
| 19 | 40 arms | all, every arm (8-32 per arm) | xroute, array ps1: "tile (1, 2) is issued from column 0"; span22, span41, span51, src1 ps1: "a cross-column multicast prefix (span)" |
| 20 | off, column, span x ps0/ps1 | 76/76 on every arm | span ps1: 9 classes, "a cross-column multicast prefix (span)" |
| 17 | 24 arms | 0 on every arm | ps1: "core (0, 2) not proved gated" |

Rung 17's reason is "a side effect before the gating acquire: `scf.index_switch`": its core's first acquire is the
non-gating produce acquire on C, then it selects the output buffer and calls `zero_i32` before waiting on its input
(rung 17 README, "G1 (merge-enable) on this design"). Llama: 102 of 103 cores proved; `op9_Softmax` is refused
(below).

**Identity** (`artifact_diff.py`, each arm against its own `c0_` baseline):
- default path, `d1_` (no flag) against `c0_`: **76/76 identical**;
- `g1_` (`MERGE_ENABLE=1`) against `c0_`: **19 changed, 19 predicted**, 57 same as predicted, 0 mismatch. The 19: rung
  19 `core`, `dma`, `switch`, `full` at f2-f4 `ps1` (12), `dma_f4_off_ps1`, `c2_off_ps1`; rung 18 `off_ps1`,
  `column_ps1`; rung 20 `off_ps1`, `column_ps1`, `span_ps1`. Every serial arm, every kept-epoch arm and all of rung
  17 are byte-identical.

**Epochs per entry, `c0_` -> `g1_`** (TXN decode):

| arms | entries | one fewer (3 -> 2) | same |
|---|---|---|---|
| rung 19 `core`/`dma`/`switch` f2-f4 ps1, `dma_f4_off_ps1` | 4 each | 4 | 0 |
| rung 19 `full` f2-f4 ps1 | 8 each | 8 | 0 |
| rung 19 `c2_off_ps1` | 2 | 2 | 0 |
| rung 18 `off_ps1`, `column_ps1` | 8 each | 8 | 0 |
| rung 20 `off_ps1`, `column_ps1` | 12 each | 11 | 1 (`repeat`, no cores, 2 -> 2) |
| rung 20 `span_ps1` | 12 | 2 (`rmsnorm`, `transpose`) | 10 (4 -> 4, `repeat` 2 -> 2) |

No entry changed its epoch count any other way.

**Gates on the 19 changed arms** (109 gate runs (sync_sat, deliver, wormhole, reach), all pass; the order check
19/19 bad=0 (after fixing the first version of the check, which counted the delivery's own shim writes)):
`sync_sat.py` GREEN on 52 runs (rungs 18-19 one run per arm;
rung 20 each of the 12 classes on each of the three arms), with empty overlap lists; `deliver.py` PASS,
`wormhole.py` SAFE and `reach.py` PASS on each; and an order check (a workspace script, `g1_order.py`, not a repo
tool): in every entry the application's host writes (row > 0) follow the last delivery sync, the premise "host-fed
data is issued after every delivery epoch" rests on. It was shown RED on a planted data push before the last config
sync; 19/19 changed arms, and the `c0_` rung 18 and rung 20 arms, have none out of order.

**Device** (each run a real `make all` with no rebuild, then the `test.exe` line `make -n run` prints; `xrt-smi
validate` 3/3 before and after each batch, 0 new kernel lines). First runs, one entry each: `g1_r20_off_ps0`,
`g1_r20_off_ps1` (the first merged configuration on device), `g1_r20_column_ps0`, `g1_r20_column_ps1` (the first
column merge), `rmsnorm`, all PASS. Then **71/71 PASS on the first run** (0 re-runs, 0 intermittent): the 14 rung 19
designs `ps0` and `ps1`; rung 18 `off` and `column` `ps0` and `ps1`; rung 20 `off`, `column` and `span`, each a `ps0`
control (`rmsnorm`) and the 12 classes on `ps1`. Every changed rung arm has a device PASS; the three llama arms'
correctness is in the rung 20 README. Latencies in that batch are single invocations, not measurements.

**Softmax: the pre-device argument.** The `sync_sat.py` overlap report's one llama instance (above, "`sync_sat.py`
checkpoint") is `op9_Softmax`'s host writes of core locks 4 and 5, whose race slack is the enable epoch's drain plus
the host round trip between the config drain and the RTP writes. The checker refuses `op9_Softmax`'s core: its
runtime sequence carries `aiex.npu.create_scratchpad` (an op outside the allow-list), a host `write32` to its own
tile's buffer and a host `set_lock` on locks 4/5, each a refusal on its own. So every `op9_Softmax` configuration
keeps its enable epoch (16 per token, on all three G1 llama arms), and the slack is unchanged: G1 neither shrinks nor
removes it. Admitting host-rooted gates would need an argument that the payload's lock init lands before the host
`set_lock`; that is future work, not claimed here.

**Falsifiers.** `test/dialect/AIEX/ctrlpkt_core_start_check.mlir` (FG1), one device per case, each unproved case
checking its remark: a store before the gate (`unproved_store_first`, FG1-a), a produce acquire then a store
(`unproved_produce_first_store`, FG1-b), a gating lock in a neighbour column (`unproved_neighbour_column_lock`,
FG1-c) or on another tile of the same column (`unproved_same_column_other_tile_lock`), a lock released by an ungated
core (`unproved_ungated_producer_core`, FG1-d), acquire-equal on `init > v` (`unproved_acquire_equal_init_above`),
acquires that do not wait (`unproved_nonblocking`, `unproved_bd_acq_disabled`), host writes and host `set_lock`s in
the core's own and in configuring sequences (`unproved_host_write32`, `unproved_host_set_lock`,
`unproved_host_write_configuring_seq`, `unproved_host_write_in_configure`, `unproved_host_write_load_pdi_seq`,
`unproved_host_set_lock_configuring_seq`), loops that may not run (`unproved_dynamic_loop_ub`,
`unproved_dynamic_loop_zero_trip`, `unproved_unsigned_zero_trip`), indirect locks (`unproved_lock_select_acquire`,
`unproved_lock_select_release`, `unproved_lock_iter_arg_release`, `unproved_lock_func_arg_release`,
`unproved_lock_passed_to_call`), memref reads before the gate (`unproved_memref_read_before_gate`,
`unproved_unranked_memref_operand`), `unproved_call_first`, `unproved_static_shim` and `unproved_s2mm_zero_length`;
and the proved shapes (`proved_memtile_relay`, `proved_packet_flow_relay`, `proved_cross_column_feed`,
`proved_producer_core`, `proved_view_before_gate`, `proved_configure_run`, `proved_host_write_unrelated_device`). The
hand-off and the merge: `ctrlpkt_expand_core_gated.mlir`, `ctrlpkt_dedup_core_gated.mlir` (`dedup_all_proved`,
`dedup_one_member_unproved`) and `ctrl_pkt_to_dma_merge_enable.mlir` (`merge_all_proved`, `merge_column_mcast`,
`merge_partial`, `merge_span_prefix`, `merge_cross_sourced`, `merge_no_enables`). FG1b, in `tools/test_tools.py`: a
forced cross-shim enable merge on the span fixture is RED (ORDER) in `deliver.py`
(`test_fg1b_forced_span_enable_merge_is_order`), and a harmless plant through the same harness is GREEN
(`test_fg1b_control_harmless_edit_is_green`).

**Latency** (paired, `g1_` - `d1_`, reported, not gated; the frozen protocol, q10 per invocation, 60 repetitions,
default power mode, clock not pinned):
- rung 18 8x4: `off` **-3.480 us** [-4.060, -2.715], `column` **-10.989 us** [-11.380, -9.830] (rung 18 README, "G1
  on rung 18");
- rung 20 `rmsnorm`: `off` -1.959 us [-2.399, -1.159], `column` -2.264 us [-3.521, -1.550] (rung 20 README);
- llama, per token: `ctrlpkt_parallel` -478 us [-788, -188], `ctrlpkt_parallel_column` -357 us [-710, -205],
  `ctrlpkt_parallel_span` -181 us [-355, +101], unresolved (rung 20 README).

**Stated deviations from the spec's G1 text.**
- **Host-rooted gates are unprovable in this build.** A gating lock released by a host `set_lock`, or a core whose
  tile a host write targets, is refused; the spec's valid-root-plus-argument path is not built (the Softmax case
  above).
- **All or nothing per configuration.** A configuration with one unproved core keeps its whole enable epoch: a
  partial merge would remove no drain and would let a proved core start while an unproved one's configuration may
  still be landing.
- **No strict mode.** Nothing consumes one; every unproved core and every kept configuration gets a remark.
- **Xroute and array keep the epoch through the own-column condition** (condition 2 above, on the BDs actually
  emitted) rather than a destination-set rule. An array group with no residual outside its source column passes,
  which is safe: one shim's stream then carries both the configuration and the enable.
- **Single-column span groups merge.** The spec keeps every span enable; a span configuration with no cross-column
  prefix is a set of per-column chains and merges like `column`.
- **No side effect at all before the gate.** The spec admits own-column side effects inside the analysis; the
  checker refuses any, own-tile ones included (rung 17).

**Known limits.**
- Hand-written `aie.switchbox` / `aie.connect` routes and kernel lock intrinsics that name a lock by hardware id are
  outside the checker's model (it reads `aie.flow`, `aie.packet_flow` and `aie.use_lock`).
- Nested entries are not modelled: the same-entry host ops are the device's sequences and those that configure it
  or load its PDI.
- A host-device buffer symbol in a configuring sequence does not resolve in the configured device: its cores are
  refused (conservative).
- `ControlPacketSplitPattern` recreates a packet of more than 4 words without its attributes, so such an enable
  would lose its proof and keep the epoch (the safe direction; a core enable is one word).
- No lit case has an unproved representative with a proved duplicate in a multicast enable (`dedup_one_member_unproved`
  covers the other way round).

## Per-arm counts (`arm_counts.py`, paper T5 and T11)

`tools/arm_counts.py <prj|elf|build dir>` prints one row per entry (and `main:init`) of any built arm -- a
`--reconfig-method` fold, a whole-context set of N full ELFs, or llama's shipped expand build -- with the TXN op
counts by kind, pushes, shim BD writes, CP write bytes and empty-image LOAD_PDIs, and, for control-packet entries,
control pushes, total awaits (token-paired by `sync_sat.match_syncs`), critical-path awaits (per epoch the busiest
lane's awaits, summed), enable awaits, transfers, epochs (`sbx_model.epochs`), enable epochs, the busiest lane's
words summed over epochs and the busiest lane's total, and the control bytes; a field an arm does not define is
`n/a`. `--resets` lists each entry's LOAD_PDIs and the devices they name with the ELF's sha256; `--vs OTHER` prints
the per-entry delta of two arms (a lever's Δpushes, Δbd_writes, Δawaits). The tool's docstring defines every term.
It reproduces rung 18's README counts (287 serial transfers; 3 / 128 and [1873, 12, 252] shim-parallel), reads G1
builds (`g1_r18_off_ps1`: 16 total / 2 critical-path awaits against 24 / 3, no enable epoch), and counts a llama
token at 322 configurations, 290 of them with an enable epoch (483 enable awaits; the other 32 are StridedCopy and Repeat)
and the shipped expand build at 322 empty-image resets and 3,315,128 CP write bytes.

**Part entries (2026-09-26).** `sbx_model.design_device` resolves a split-off part entry (`<entry>_cfg`, `_data`,
`_clr`, from `--data-only-entries`) to its parent's design device when the entry has no sequence of its own, so
`sync_sat.py`, `deliver.py`, `wormhole.py` and `sync_model` read them; rung 17's `fl_col8` is GREEN on its three part
entries, and rung 18's floor builds on their 24.

## T14 offline: one-shim chained, column-parallel, serial (COLS=2, 3; 2026-09-26, builds only)

The paper's one-shim arm is `CTRL_MCAST=xroute` with shim-parallel delivery: every core of the non-lowest columns is
configured from the lowest column's shim on a globally unique controller id, so one lane carries every core's
chain. The three arms run on one design (cores only, fed from column 0's memtile), with merge-enable off (G1 never
merges an xroute configuration, so leaving it on would confound the arms). Counts on `config_1` (`arm_counts.py`),
and the core tiles each lane's control pushes write:

| COLS | arm | transfers | awaits | critical-path awaits | epochs | busiest lane (words) | control bytes | lanes |
|---|---|---|---|---|---|---|---|---|
| 2 | one-shim (`xroute`, shim-parallel) | 23 | 10 | 3 | 3 | 2089 | 8440 | lane 0: 4 cores |
| 2 | column-parallel (`off`, shim-parallel) | 23 | 12 | 3 | 3 | 1433 | 8440 | 2 lanes, 2 cores each |
| 2 | serial (`off`), unsorted | 42 | 42 | 42 | 42 | 1433 | 8440 | 2 lanes |
| 2 | serial (`off`), sorted (`SORT=on`) | 23 | 23 | 23 | 23 | 1433 | 8440 | 2 lanes |
| 3 | one-shim | 35 | 12 | 3 | 3 | 2622 | 12936 | lane 0: 6 cores |
| 3 | column-parallel | 35 | 14 | 3 | 3 | 1286 | 12936 | 3 lanes, 2 cores each |
| 3 | serial, unsorted | 67 | 67 | 67 | 67 | 1286 | 12936 | 3 lanes |
| 3 | serial, sorted | 35 | 35 | 35 | 35 | 1286 | 12936 | 3 lanes |
| 4 (`FANOUT=1`) | one-shim | 23 | 11 | 3 | 3 | 1387 | 8440 | lane 0: 4 cores |
| 4 (`FANOUT=1`) | column-parallel | 23 | 16 | 3 | 3 | 1099 | 8440 | 4 lanes, 1 core each |
| 4 (`FANOUT=1`) | serial, unsorted | 42 | 42 | 42 | 42 | 1099 | 8440 | 4 lanes |
| 4 (`FANOUT=1`) | serial, sorted | 23 | 23 | 23 | 23 | 1099 | 8440 | 4 lanes |

(The serial arms' busiest-lane column is the maximum over lanes of each lane's total; summed over their per-transfer
epochs it reads 2110 at COLS=2 and 3234 at COLS=3.) `sync_sat.py`, `deliver.py`, `wormhole.py` and `reach.py` pass on
every new build (for COLS=4 `FANOUT=1`: its one-shim busiest lane is 1423 summed over epochs, 1387 as a lane total).
At the default two cores per column (`FANOUT=2`) COLS=4 does not build for any arm: "no MemTile on the device has 1
input/8 output DMA channel(s) free", because column 0's memtile feeds every core (a data-path limit of this rung);
COLS=8 was attempted only for `xroute` and fails the same way (16 outputs), so the other arms there are inferred to.
At one core per column (`FANOUT=1`) the column-parallel and serial arms build at COLS=4 and COLS=6, but the one-shim
arm stops at COLS=6: "multicast=xroute: core (4, 2) has no globally-unique controller id free of the column-wise
ids and packet flows" -- the fifth core sourced from column 0's shim. So one shim sources 4 cores across 4 columns
and 6 cores across 3 columns, but not 5 across 6: the column-wise ids of the occupied columns and the packet flows
use up the id space before the core count reaches the paper's 32. This is the one-shim ceiling on this design, well
below the draft's estimate of about 25 usable ids. The device run of these arms is pending the user's decision on G1
and xroute.
