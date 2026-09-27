# Plan review r2: safety and soundness of G1 (ctrl-delivery-plan-g1-m0.md @ 7c844a50a)

Axis: can G1 as planned start a core on half-landed state, or hang the device, now that round 1's fixes are
folded in?

Method:
- Read the plan (Tasks 1-3, 6, 7, 9-12, the round-1 table), the spec's G1 and Falsifiers sections, and the code on
  the path: `AIERT.cpp` (initLocks, addInitConfig, resetDataDmaChannels), `AIEToConfiguration.cpp:449-454`,
  `AIESortControlPacketsByTile.cpp`, `AIECtrlPacketDedupMulticast.cpp`, `AIECtrlPacketToDma.cpp:380-776`,
  `AIEExpandLoadPdi.cpp:120-215`, the AIEX host-op definitions, `deliver.py`, `sync_model.py` and `sync_sat.py`.
- Reused round 1's pre-check dumps (the IR at the checker's insertion point, in the session scratchpad):
  `r18_prechk.mlir`, `pc_092484.mlir` (r20 off), `pc_6bd3e5.mlir` (r19 c2), `pc_b279cc.mlir` (r19 dma_f4),
  `pc_d3e231.mlir` (r17 c8 column) and `llama_prechk.mlir`.
- Ran on those dumps a regex re-implementation of the plan's Task 1 rules (`sim_checker.py`, scratchpad). It covers
  own-tile gate, `init < v`, non-blocking and `acq_en`, own-tile BD acquire, S2MM sources through `aie.flow` and
  every `aie.packet_flow` source, runtime-driven shim allocation, static-shim refusal, core recursion, host
  `set_lock` and host MMIO. It is an approximation: `scf.for` bounds are assumed constant, which they are in every
  dump (`%c0 to %c9223372036854775807`), and view ops count as effect-free.
- Nothing tracked was modified. No device command was run.

**Verdict: no Critical.**
- Each round-1 safety fix is present and correct in the plan's code.
- The own-tile and host-write rules do not wrongly reject any shipped design.
- The "BD's own tile" ordering argument holds in the code.
- One Important finding: two Task 1 lit cases contradict the own-tile rule, and the natural way to make them pass
  weakens that rule. Five Minor findings follow.

## (a) Round-1 fixes, verified

| fix | plan location | check |
|---|---|---|
| I1 own-tile locks | `walk()` compares the lock's tile op with the core's (plan ~l.630); `bdFed()` compares the lock's tile with the DMA's tile | Correct. Every acquire up to and including the gate is checked, gating or not. Remaining nit: the comment "a non-gating acquire of an own-column lock" should say own-tile (Minor m5). |
| I2 `init < v` | `gates()` returns `*init < *v` for both acquire kinds | Correct. Reaching v from below needs a Release, and the walk traces every Release (`releases` collects every `UseLockOp` release in the device, including ones in `func.func` and runtime-task regions; those are refused as "a releaser outside a core or a DMA BD chain"). |
| M1 non-blocking and `acq_en` | `nonBlocking()` in `walk` and `bdFed`; `!u.getAcqEn()` in `bdFed` | Correct. `UseLockOp` has `OptionalAttr<LockBlocking>:$blocking` and `DefaultValuedOptionalAttr<BoolAttr,"true">:$acq_en` (`AIEOps.td:1579-1583`). |
| M2 host MMIO tile refusal | `collect()` gathers write32, maskwrite32 and blockwrite by `column`/`row` or by `buffer` | Attribute names are right (`AIEX.td:817-819, 924-926, 958-960`). At this stage write32 prints with SSA address and value plus a `buffer` attribute (`llama_prechk.mlir:7925`). The buffer resolves: `__param_softmax_vector_size_0_2_0` is an `aie.buffer(%tile_0_2)` with that `sym_name` (`:7885`). No misfire: the rung dumps have 0 host MMIO ops; llama has one write32 and one update_from_scratchpad, both in `@op9_Softmax`, which the set_lock refuses anyway. Coverage gap: m2. |
| M3 zeroing only on tiles with a core | `gates()`: `!t.isShimTile() && t.getCoreOp()` | Matches `AIERT.cpp:684`. `initLocks` writes every explicit init, including 0 (`:700-706`, `getInit()` optional). So a memtile lock with no `init` stays unknown, and unknown is refused. Correct. |
| I4 order check | Task 6 Step 6 `g1_order.py`, via `match_syncs` | The API matches (`sync_sat.py:91-112`, `Push.control`, `Push.token`, `source == "host"`). Its coverage is narrower than the disposition table states: m3. |
| Task 3 merge condition | the all-or-nothing loop plus the `xcolPrefix` and `srcCol != col` sweep | Correct. With neither present, `emitPhase` takes `emitOne` (`AIECtrlPacketToDma.cpp:612-617`), one push-all/await-all. `pushColumnChains` keys on `srcCol` and keeps group order (`:556-566`), so the appended enables follow every config BD of their column. |
| Dedup AND | Task 2 Step 4, in `dedupPhase`'s prefix loop | Enables go through the same `dedupPhase` (`AIECtrlPacketDedupMulticast.cpp:253-261`), so the AND covers them. A member with no enable gives `minLen = 0`, so there is no merge and no loss. |
| ExpandLoadPdi stamping | Task 2 Step 3 | `beforeGen` is taken after the preload `load_pdi` is created, so the range is exactly the generated ops for this load. Keying on (col, row) of the same config device's cores is sound. |

**Why the all-or-nothing rule closes the "invisible releaser" class.** The checker cannot see a lock released
from C code (raw lock-id intrinsics) or through a lock passed into a `func.call`. A core that does either before
its own gate is refused, because of the call, and then its whole configuration keeps its epoch. A core that does it
after its gate does it after host data. And every core of a configuration device gets an enable
(`AIERT.cpp:1189-1199`). So in any merged configuration, every core that could run the hidden release is itself
proved. No hole.

## (b) New or remaining holes

### Important

**I1. `proved_producer_core` (and FG1-d, which copies it) contradicts the own-tile rule. Making it pass means
weakening the rule.**
- Evidence:
  - Plan, Task 1 Step 2 table: "a second core on `aie.tile(0, 3)` ... releases a lock `%x` on tile (0,3) (init 0)
    that the first core acquires first instead of `%icons` ... expected: both cores `{ctrl_pkt_core_gated}`".
  - The first core is on (0,2). Its first acquire is on a (0,3) lock. The plan's own `walk()` returns "a lock on
    another tile" for it, so the case fails in Step 5.
  - FG1-d (`unproved_ungated_producer_core`) expects the consumer's reason to be "released by core (0, 3), not
    proved", but it gets "a lock on another tile". The case goes red for the wrong reason, or an implementer
    "fixes" the expectation.
  - Step 2 lets the implementer adjust scaffolding only for cases rejected by an IR *verifier*. Here the checker
    rejects the case, and the least-effort fix is to relax `walk()` back to a column test. That reopens round 1's I1
    (neighbour-tile lock init not ordered before the enable, stale value after self-clear).
- Fix:
  - Put `%x` on the consumer's own tile: `aie.lock(%t, 4) {init = 0}` on (0,2), released by the core on (0,3). A
    core may release its south neighbour's lock (`AIE2TargetModel::isLegalMemAffinity`, `AIETargetModel.cpp:834`:
    `IsMemSouth && !isMemTile`). Do the same in FG1-d.
  - Add to Step 2: "a case the checker rejects for a reason other than the property it tests is a plan defect: stop
    and report; never relax a checker rule to pass a case".
  - Optionally add `unproved_producer_releases_own_lock`: the consumer gates on a lock of the producer's tile, and
    must get "a lock on another tile". That pins the rule directly on the core-to-core shape.

### Minor

**m1. Checked and holding: the "BD's own tile" argument for cross-column relays.** Stated in the plan (Task 1,
"Host-fed release") and true in the code:
- `addInitConfig` runs `initLocks` for every tile first (`AIERT.cpp:1108`). Then come each tile's BD configs
  (`:1133-1150`), then the queue pushes and channel enables (`:1152-1181`), then the switches.
- `AIEToConfiguration.cpp:449-454` puts `addAieElfs` (which holds the core disable and DMA reset) before
  `addInitConfig`.
- The sort is a `std::stable_sort` by tile (`AIESortControlPacketsByTile.cpp:59-60`), so a tile's own order is
  kept.
- The dedup multicasts only a positional prefix and asserts each member's reconstructed stream equals its p2p
  stream (`AIECtrlPacketDedupMulticast.cpp:153-172`).
- The previous configuration's DMA channels are reset by its self-clear (`AIERT.cpp:1042-1103`), so no old channel
  can fire between the lock init and the channel start.
- Spare-id versus native-id trails within a column are verified per build by `deliver.py`'s ORDER check: two trails
  from one source reaching one tile in one epoch is red (`deliver.py:92-104`). The Task 6 Step 5 claim is correct.

**m2. The host-op list is default-allow.**
- `collect()` scans only write32, maskwrite32 and blockwrite. These host ops pass silently:
  - `aiex.npu.rtp_write` (a buffer symbol, typically a core-tile RTP buffer; `AIEX.td:765-770`);
  - `npu.update_from_scratchpad` (`buffer`/`column`/`row`; `:1129-1137`);
  - `npu.blockwrite_values` (an SSA address; `:982-984`);
  - `npu.writebd` and `push_queue` on a non-shim tile.
- The tile rule also covers only the core's own tile. A write32 to a relay memtile's lock register is not refused by
  `bdFed`.
- A host write to a core tile's buffer does lose slack under G1: the spec's "host-MMIO-vs-payload slack", since the
  enable epoch no longer sits between the config drain and the write.
- No shipped instance: the rungs have none, and llama has only Softmax's, whose configuration keeps its epoch.
  `sync_sat --overlap` on the TXN is a backstop for payload-overlapping writes.
- Fix:
  - Invert to default-deny. Any runtime-sequence op other than the data-movement set (`dma_configure_task_for`,
    `dma_start_task`, `dma_await_task`, `dma_free_task`, `npu.dma_memcpy_nd`, `npu.dma_wait`, `npu.sync`,
    `create_scratchpad`) either resolves to a tile, which goes into `hostTiles`, or sets `hostUnresolved`.
  - Refuse in `bdFed` and `s2mmFed` any DMA tile in `hostTiles`.
  - State in Task 6 Step 5 and Task 7 Step 3 that an overlap row in a configuration that merged is a red, not only
    an unexpected value.

**m3. `g1_order.py` is narrower than the round-1 disposition says.**
- It checks only control pushes before the first *data* push. It ignores `HostWrite` events, which `sync_model`
  models (`sync_model.py:115`). The round-1 I4 fix asked for "the first MM2S data push or host MMIO write", and the
  disposition row says adopted.
- Two blind spots:
  - A data push *before* the leading control run (a preamble, which `AIECtrlPacketToDma.cpp:402-409` clones in
    place) leaves no control push before `first_data`, so the entry passes silently.
  - A second configuration in the same entry is never examined.
- Shipped status is clean. Every rung 20 entry has control pushes only before the first data push except the
  teardown chains, one configuration per entry (checked with `sync_model.load` on `c0_r20_off_ps1`). The rungs
  have no host writes, and Softmax keeps its epoch.
- Fix:
  - Take the first event that is a non-control push or a `HostWrite`.
  - Require at least one control push before it, and every control push of the leading run closed before it.
  - Flag any entry whose control pushes after that event are not all teardown (or simply more than one leading run).
  - Correct the disposition row.

**m4. Host ops in another device's runtime sequence are invisible to the per-device checker.**
- The pass is nested on `DeviceOp`, and `hostSet`/`hostTiles` scan only that device.
- A `set_lock` or write32 in the main device's sequence (before materialize) targeting a config device's tile would
  not be seen.
- Hypothesis: no instance. Every rung module has 0 such ops, and llama's are inside `@op9_Softmax`.
- Fix: collect host ops module-wide and key them by (col, row). Or state the assumption in the pass description and
  check it in Task 6's census.

**m5. Wording nits in the pass.**
- The comment "a non-gating acquire of an own-column lock" should say own-tile.
- The reason "a lock value or initial value that is not a constant" also covers "no init on a coreless tile". Say
  "unknown initial value" there, or the Task 6 census will mis-describe memtile cases.

## Checked: do shipped designs still prove (own-tile, bdFed own-tile, host-tile rules)

`sim_checker.py` on the pre-check dumps:

| design | proved / cores | unproved reason |
|---|---|---|
| r18 off 8x4 (8 configs) | 256 / 256 | |
| r20 off (12 configs) | 76 / 76 | |
| r19 c2 off | 8 / 8 | |
| r19 dma_f4 off | 16 / 16 | |
| r17 c8 column | 0 / 32 | `func.call @zero_i32` before the gate (as predicted) |
| llama `ctrlpkt_parallel` | 102 / 103 | `op9_Softmax` (host MMIO / set_lock) |

- Every relay path resolves with own-tile BD acquires on memtile locks with `init = 0`. This includes the
  cross-column GEMV relays and the packet-flow shim legs with several sources.
- So Task 6 Step 3's census expectation and Task 7 Step 3's "Softmax only" should hold. Task 6 measures it on the
  real pass.

## Checked: the other suspects named in the brief

- **A relay BD acquiring another lock of the same memtile.** Own tile, so its init lands before that memtile's
  channel start (m1). Any releaser of that lock is traced recursively: S2MM by data source, MM2S by its own gated
  acquire, core by proof. A neighbour memtile's lock is refused by `bdFed`.
- **Core-to-core.**
  - Shared-memory locks: handled by core recursion. Cycles are refused.
  - Stream and cascade: `get_stream`, `put_stream` and the cascade ops declare no memory-effect interface
    (`AIEOps.td:1764-1881`), so `isMemoryEffectFree` is false and they are refused before the gate.
  - A core-to-DMA flow source (`Core` bundle) gives a null source and is refused.
- **Packet flows with several sources.** Every `packet_source` is added for every DMA `packet_dest`
  (`dmaSources`), and each must be host-fed.
- **The overlay's shim channel shared with auto-packetized data.** The data S2MM counts it host-fed through the
  shared allocation. The control BDs on it carry only controller ids, which route to `Ctrl` ports, and the data on
  it is issued after the merged epoch's awaits. Sound.
- **Duplicate lock ids aliasing the gating lock.** `AIEAssignLockIDs.cpp:64-67` fails before the checker runs.
- **Proof survival.** The dedup, the sort (`moveAfter`) and legalize (a 1-word enable is untouched) keep or AND the
  attribute. A pass that recreated the enable op would drop it, which is the safe direction and shows in the census.
- **An array group with no residual merging** (plan Task 6 Step 3). Safe: a member's whole configuration and its
  enable ride one spare-id trail from one shim, and its gating lock is own-tile inside that stream.

## (c) Device procedure

- Round-1 I3 is folded in: Task 9 Step 1 runs one entry each for `off` and then `column`, ps0 before ps1,
  `TIMEOUT=10000`, inside `g1a`, one command at a time, with the one-failure rule.
- Brackets, no piping, no interrupting, rungs (with a host timeout) before llama, and `sync_sat` per dispatched
  runlist (per class on rung 20) are all present.
- Rung 20's 12-class list is never dispatched (Task 6 Step 7). The ps0 health controls inherit c0's GREEN, now
  stated. The M0 first-run deviation is recorded with its argument.
- Llama has no dispatch timeout, and a hang is handled by "stop, tell the user", consistent with memory "device
  robust, no reboot ask".
- No new procedure finding.
