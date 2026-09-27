# Plan review r1 -- safety / soundness of G1 (ctrl-delivery-plan-g1-m0.md @ 080c8135f)

Reviewer axis: can G1 ship a merge that starts a core on half-landed state, or hang the device.
Method: read the plan, the spec's Revision 5, Hardware-safety gate, G1 and Falsifiers sections, and the code on
the hand-off path. Then re-ran the aiecc input-with-addresses pass prefix offline (`aie-opt`: place-tiles ...
objectFifo-stateful-transform, objectFifo-unroll, column-control-overlay, assign-lock-ids) on the shipped
`config_union.mlir` of `c0_r18_off_ps1`, `c0_r20_off_ps1`, `c0_r19_c2_off_ps1`, `c0_r19_dma_f4_off_ps1`,
`c0_r17_c8_column_ps1` and on llama `build_elf/ctrlpkt_parallel/fused_op_fused.mlir`. That gives the IR at the
checker's insertion point (in the session scratchpad, not the repo). Nothing tracked was modified, and no device
command was run.

**Verdict: no Critical found.** On every shipped design I checked, the checker's rules give a sound verdict. The
hand-off carries the proof without losing it or adding it wrongly. The merge condition is conservative, and the
Softmax argument holds on the artifact path. Four Important findings follow. Three are generic holes in the
checker's soundness with no shipped instance; the fourth is a gap in the device procedure. All of them should be
fixed before Task 5's review closes, because the spec puts the whole G1 safety case on the checker ("The safety
rests on the checker; a device PASS only admits it").

## Important

### I1. The checker accepts gating or pre-gate locks on another tile of the same column (and DMA locks on another tile). Once the drain is gone, their initial value is not ordered before the core's enable.
- Evidence:
  - Plan Task 1 `walk()` checks only `u.getLockOp().getTileOp().getCol() != col` (plan lines 628-629). A lock on
    tile (c, r±1) (AIE-ML shared memory: the objectFifo shared-memory path puts a consumer's lock on the
    producer's tile) passes.
  - `gates()` then trusts that lock's `init` attribute.
  - The payload is what writes that init (`AIERT.cpp:681-711`: zero-all on core tiles, then explicit inits). It
    rides the column chain to a different endpoint than the core's enable. The spec's own landing rule orders
    writes only "where their trail is shared". A write to (c, r+1) is still between (c, r)'s and (c, r+1)'s
    switches when the enable exits at (c, r).
  - The self-clear teardown resets DMA channels only, never locks (`AIEExpandLoadPdi.cpp:306-314` ->
    `AIEToConfiguration.cpp:900-930`, `resetDataDmaChannels`). So the lock still holds the previous
    configuration's value at that point, typically an objectFifo producer lock's depth (2) under a reused ID.
  - Result: a core (0,3) whose gating acquire is on (0,4)'s lock (init 0, released by a proved core (0,4)) can
    pass its "gate" on the stale value before host data and before the other columns land. That is exactly the
    G1 hazard. A pre-gate non-gating acquire on a neighbour lock has the same flaw, plus a lost decrement when the
    init lands after it.
  - The same flaw exists in `bdFed`: a memtile DMA may acquire a neighbour memtile's lock, which rides another
    column's chain.
- Shipped instances: none. The llama `op0_RMSNorm` core (0,3) and the rung 20 `rmsnorm_config` core (0,3) do
  acquire `out1_0_0_cons_lock_0` on (0,2), but only after an own-tile gate (`in2_weights_0_relay_cons_cons_lock_0`
  on (0,3)). Every shipped core's first acquire is on its own tile, and no shipped `aie.mem` or `aie.memtile_dma`
  uses a foreign lock (scan of the six pre-check dumps).
- Fix:
  - Require every lock acquired up to and including the gating acquire to be on the core's own tile (not merely
    its column).
  - In `bdFed`, require the BD's acquire lock to be on the DMA's own tile.
  - Add lit cases `unproved_neighbour_row_lock` (core (0,3) gating on a (0,4) lock released by a proved (0,4)
    core) and `unproved_neighbour_memtile_lock`.
  - Extend FG1-c's wording to "a gating lock on another tile".
  - No shipped proof is lost.

### I2. Acquire-equal gating is unsound when init > v.
- Evidence:
  - `gates()` returns `init != v` for `Acquire` (plan line 619).
  - AIE2 `Acquire` waits for the value to equal v. From init > v, any decrementing acquire lowers the value to v
    with no Release op at all: a DMA BD's `AcquireGreaterEqual`, or another core's (or the same core's pre-gate)
    non-gating acquire.
  - `lockFedImpl` walks only `releases`, so it never sees that path. Example: lock init 2, core `Acquire(L,1)`,
    and a BD `AcquireGreaterEqual(L,1)` that fires at configuration time. Checker: proved. Hardware: the core
    runs before host data.
- Shipped instances: none. The only `Acquire` in the shipped designs is `op9_Softmax`'s lock 4, with init 0 < 1.
- Fix: a lock gates iff `init < v` for both actions (reaching v from below needs a Release, which the walk
  checks). Add a lit case `unproved_acquire_equal_above`.

### I3. The column-multicast merge gets no one-entry first run.
- Evidence:
  - Task 9 Step 1 runs one entry only on `g1_r20_off_ps0` and `g1_r20_off_ps1`. The column arms first reach the
    device in Step 2, as full rung 19 JSON runlists (order 19 -> 18 -> 20, Task 6 Step 7).
  - Column G1 is a distinct mechanism: the dedup's proof AND, and a multicast enable on the spare id at the chain
    tail, after each member's native-id residual.
  - The spec's step 2 asks for "one entry of the smallest design that exercises the change", then the second
    minimal case, then regressions.
- Fix: add `g1_r20_column_ps0` then `g1_r20_column_ps1` one-entry runs to Step 1, on the first column class that
  lost its epoch in Task 6 Step 4, with `TIMEOUT=10000`, inside `g1a`.

### I4. The artifact check of "data after every delivery epoch" is weaker than the claim G1 rests on.
- Evidence: `g1_order.py` (Task 6 Step 6) marks an entry good if at least one sync follows the last control push
  before the first data push. It does not check that every token-issuing control push's matching sync precedes
  the first data push, and it ignores host MMIO (set_lock, write32).
- Status: the lowering does emit push-all then await-all before cloning the app ops
  (`AIECtrlPacketToDma.cpp:589-594,747-776`), so the property holds by construction today. But this check is the
  only artifact verification of G1's load-bearing premise.
- Fix: use `sync_model`'s token pairing. For each control push before the first MM2S data push or host MMIO
  write, require its matching sync index to be lower than that event's index.

## Minor

- **M1. Acquires that do not wait count as gates.**
  - A BD acquire with `acq_en = false` does not wait (`AIERT.cpp:341`, lock_acq_enable). A core `use_lock` with
    `NonBlocking` does not wait either. Both are treated as gates.
  - None shipped (0 occurrences in all dumps).
  - Fix: refuse both, in `walk` and in `bdFed`.
- **M2. Host MMIO lock releases are not in `hostSet`.**
  - `hostSet` holds only `aiex.set_lock`. A runtime-sequence `aiex.npu.write32`, `maskwrite32` or `blockwrite`
    to a lock register (or to a core's memory) is not treated as a host root.
  - Verified: the rung 17-20 `config_union.mlir` files have 0 host writes. In llama, after
    `aie-lower-scratchpad-parameters`, only `op9_Softmax` has any: `write32 {buffer}`, `update_from_scratchpad`,
    and `set_lock` x2.
  - The overlap report would list such a write, since initLocks zeroes every core-tile lock.
  - Fix: decode MMIO addresses into `hostSet`, or refuse any core whose tile a runtime-sequence MMIO writes.
- **M3. A lock with no init is treated as 0 on any core tile, but only tiles with a core get zeroed.**
  - `gates()` uses `tm.isCoreTile`. `initLocks` zeroes only tiles that have a core (`AIERT.cpp:684`:
    `!isShimTile() && getCoreOp()`), so a coreless compute tile used as a DMA relay keeps its stale value.
  - None shipped (every DMA-used lock has an init).
  - Fix: use `t.getCoreOp()`.
- **M4. "Array never merges" is not strictly true.**
  - An array group whose members have no residual BD emits only the representative's BDs, with
    `srcCol == col`, so condition 2 passes.
  - It is safe (one shim's stream carries both the member's configuration and its enable, on one spare-id trail).
    But the Task 6 predictor may mispredict. State it.
- **M5. The column merge depends on same-trail ordering, which the plan does not state.**
  - Under column multicast, the multicast enable (spare id) now follows the member's native-id residual with no
    drain between them. That relies on the spare-id and tile-id routes sharing one trail.
  - Verified on `c0_r18_column_ps1/.../input_physical.mlir`: `packet_flow(23)` (spare id) and
    `packet_flow(27)`/`(29)`/`(30)` carry an identical `ctrl_pkt_pinned_route`.
  - Today's device PASSes do not exercise this direction (today the drain separates residual and enable).
  - Fix: state the dependency in the merge comment. Optionally, a Task 6 check that every control flow of a
    column has the same pinned route.
- **M6. The M0 probe first runs are not one entry.**
  - They are full rung 18 eight-config passes (Task 11 Step 1), and no ps0 sibling runs first.
  - Low risk: the probes add drains or repeated identical maskwrites, and `sync_sat` gates them.
  - Fix: record the deviation, or make the first probe run a one-entry build.
- **M7. The ps0 health controls run without their own `sync_sat` run.**
  - The `g1_*_ps0` arms (Task 9, rung 20 `$X`) are not in `g1_changed.txt`, so Task 6 Step 5 skips them.
  - They are byte-identical to `c0_`, which was GREEN per class at the Plan 1a checkpoint.
  - Fix: state the inheritance explicitly, as Task 8 Step 4 does for the W1 nulls.
- **M8. Keep rung 20's multi-class list off the device.**
  - The plan never dispatches rung 20's 12-class list. The unattributed TDR at `main:gemv_ffn_rms` happened on a
    list `sync_sat` calls GREEN (rung 19 README, lines 1624-1628). Keep it that way, and say so in Task 9.

## Checked and holding (evidence)

- **Softmax (Q4).**
  - `aie-lower-scratchpad-parameters` runs first in the pipeline (`IRTransforms.h:800`).
  - It emits `aiex.set_lock(%lock_0_2,1)` and `set_lock(%lock_0_2_0,1)` into `@op9_Softmax`'s own runtime
    sequence.
  - The core's first acquire is `aie.use_lock(%lock_0_2, Acquire, 1)` on lock 4, init 0. It gates, then hits
    `hostSet`, so the remark reads "released by a host set_lock", as Task 7 expects. Its configuration keeps its
    enable epoch.
  - No other llama device has host MMIO, and the rungs have none. G1 does not shrink the slack of any
    configuration that has a host/payload overlap.
- **Hand-off (Q3), each hop.**
  - The checker runs in `withAddresses`, on all devices (`pm->nest<DeviceOp>`).
  - `physical`, then `physicalWithElfs`: `patchCoreElfFiles` copies every attribute (`IRTransforms.h:218-219`).
  - The npu lowering input is `physicalWithElfs` under `loadPdiToCtrlPkt` (`aiecc.cpp:1348-1354`).
  - Split-configure and materialize do not touch config-device cores. Materialize's collision check compares tile
    attributes only (`AIEMaterializeRuntimeSequences.cpp:259-281`), and the plan adds no tile attribute.
  - `AIEExpandLoadPdi` looks up `referencedDevice` in the same module (`:137`), so its core stubs carry the
    attribute.
  - Legalize splits only packets over 4 words.
  - Sort moves ops (`moveAfter`, `AIESortControlPacketsByTile.cpp:69-74`), so attributes are preserved.
  - Dedup keeps the representative, and the plan ANDs the proof over members.
  - Result: not vacuous, and not wrongly present.
- **Merge condition (Q2).**
  - One chain per `srcCol`, with a single-channel fail-loud (`AIECtrlPacketToDma.cpp:556-597`).
  - Span is excluded by the `xcolPrefix` test. Cross-sourced tiles are excluded by `srcCol != col`.
  - Mixed-issuer groups get `xcolPrefix` from the dedup (`AIECtrlPacketDedupMulticast.cpp:266-274`).
  - The enables form a trailing block (the sort partitions at the first enable).
  - Appended enables come after every config BD of their column.
- **Insertion-point IR (Q1).**
  - Core bodies are `scf.for` (with or without `iter_args`) with constant bounds, and the first body op is an
    `AcquireGreaterEqual` on an own-tile consumer lock (init 0) in every llama, rung 18, rung 19 and rung 20 core.
  - Rung 17 cores call `zero_i32` first, so they are unprovable, as predicted.
  - No `aie.dma(...)` form, `aie.shim_dma`, `acq_en` or `NonBlocking` appears in any shipped design.
- **Device procedure (Q5).**
  - Brackets, never piping, never interrupting, serial before parallel, rungs with `--timeout` before llama, and
    `sync_sat` per dispatched runlist (per class on rung 20) are all present. The exceptions are I3, M6 and M7.
