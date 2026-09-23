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

`tools/` holds the offline readers these sections used on a built `.prj`:
- `net_stats.py`: max rules per slave port, packet channels by direction, and the route of one id.
- `route_ids.py`: the switchbox rules matching given ids.
- `ctrl_flows.py`: delivery flows per device.
- `chain_ids.py`: the packet ids per shim BD chain.
- `phase_order.py`: the push/await order of one config.
- `serial_sync.py`: that each serial transfer awaits its own column.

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

## Offline multicast masterset check (independent)

`gen.py --emit-ctrl-spine` emits a standalone hand-authored control MULTICAST
spine + its FileCheck lines; `make checkspine` / `make spinesweep` lower it through
the control-freeze + pathfinder passes and prove the N destinations collapse onto
ONE `is_ctrl_pkt_overlay` masterset at the shim (a genuine switchbox multicast).
This is the routing-substrate proof, independent of the device design above.
