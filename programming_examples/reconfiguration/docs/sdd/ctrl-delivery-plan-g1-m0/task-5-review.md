# Task 5 Step 1: adversarial review of 718e2603e..115fb65fe (G1 merge-enable, M0 probes)

Reviewer: independent, read-only. The tools were install/bin/aie-opt (built 13:26; the last commit, 115fb65fe at
13:27, changes comments only) and lit on single files. Scratch reproducers are in `/tmp/claude-1000/g1t5/`. I ran no
device commands.

## Verdict

- **No Critical finding.** I could not build any IR from what the rung 17-20 or llama pipelines emit that the
  checker wrongly proves.
- **One Important soundness hole**, latent: no current arm has the shape. The checker models only the runtime
  sequences of the device it checks. So a host MMIO write placed in the caller's sequence (the `aiex.configure`
  region, or the main sequence) goes unseen, even when it writes the core's gating lock.
- **One Minor soundness hole**, crafted only. `aievec.upd` is declared `Pure` but loads memory, so a load of another
  column's buffer before the gating acquire is proved.
- **Hand-off, default-off and probes:** a few Minor notes; none unsafe.
- **Merge condition (question 2):** a null result.
- The six new lit tests pass (`lit -s` on the six files: 6/6).

## Findings

### I1 (Important, latent): a host write in the caller's runtime sequence is outside the checker's model

- **Where:** `lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp:115-150` (the `hostTiles` / `hostSet` /
  `hostUnresolved` collection is `device.walk`, which sees only this device's sequences), and `:268-269`, where
  `coreProved` consults it.
- **Rule broken:** plan Task 1, "No host write to the core's tile": "a core whose tile a runtime-sequence
  `aiex.npu.write32`, `maskwrite32` or `blockwrite` addresses ... is unprovable".
- **Why it matters:** in every multi-configuration build, the host device's runtime sequence holds
  `aiex.configure @cfg { ...; aiex.run @seq }`, and `aiex.configure` takes `AnyRegion`
  (`include/aie/Dialect/AIEX/IR/AIEX.td:523-545`). `aie-materialize-runtime-sequences` inlines anything in that region
  or after it into the same TXN, right after `load_pdi` (checked below). The checker runs per config device in
  withAddresses, so a write32 there never reaches `hostTiles`.
- **Reproducer:** `/tmp/claude-1000/g1t5/h1_host_write_other_device.mlir`.
  - `@cfg` is the `proved_memtile_relay` device plus `@seq`, which contains one shim `dma_memcpy_nd`.
  - The host device `@main` writes `aiex.npu.write32(0x1F010, 1) {column = 0, row = 2}` twice: once inside
    `aiex.configure @cfg { ... aiex.run @seq }` and once after it.
  - 0x1F010 is `Lock1_value` of a core tile (`aie_registers_aie2.json`, module memory), which is `%icons`, the core's
    gating lock.
  - `aie-opt --aie-ctrlpkt-core-start-check` output: `aie.core ... } {ctrl_pkt_core_gated}`. **Proved.**
  - Adding `--aie-materialize-runtime-sequences` (`h1_mat.mlir`, lines 81-84) places the write in `@main`'s TXN:
    `load_pdi {device_ref = @cfg}`, then `npu.write32 {column = 0, row = 2}`, then the data `dma_memcpy_nd`.
  - So the host sets the gate by MMIO, which is the Softmax RTP class the rule refuses. Under merge it can release the
    core as soon as the single epoch's drain token returns, before other columns' packets have landed.
- **Exposure today: none.**
  - Every `c0_` input of rungs 17/18/19/20 (76 files scanned) has only `aiex.configure` / `aiex.run` in its host
    sequences.
  - The llama fused input (`amd-npu/llama-fold/decode-ffn-fold/build_elf/fused_op_fused.mlir.d`) adds only
    `memref.subview` / `reinterpret_cast`.
  - Its host writes (3, `@op9_Softmax`) are in the config device's own sequence, which the checker does see.
- **Why Important anyway:** the hole is in exactly the structure G1 exists for, and nothing in the build would notice.
- **Suggested fix:** make the host-op scan module-wide.
  - Refuse any core at a (col, row) that any runtime sequence in the module addresses, since coordinates are shared
    across configurations.
  - Treat any op in an `aiex.configure` region other than `aiex.run`, and any unmodelled op in a sequence that
    configures this device, as `hostUnresolved`.
  - Add the reproducer as a lit case.

### M1 (Minor, crafted only): `aievec.upd` is `Pure` but reads memory

- **Where:** the checker, `:228` (`op.getNumRegions() == 0 && isMemoryEffectFree(&op)` → allowed); the op
  declaration, `include/aie/Dialect/AIEVec/IR/AIEVecOps.td:222-226` (`AIEVec_UPDOp`, `Pure`, `AnyShaped:$source`).
- **Rule broken:** Task 1 lists "a store or load" as unprovable, and spec G1 requires that every buffer touched
  before the gate lie in the core's own column.
- **Reproducer:** `/tmp/claude-1000/g1t5/h2_aievec_upd_before_gate.mlir`.
  - The core is at (1,2), fed through column 0's shim and memtile. Before its gating acquire it runs
    `%x = aievec.upd %west_buf[%c0]`, where `west_buf` is on tile (0,2): its west neighbour, in column 0.
  - After the gate it stores `%x`.
  - Result: `{ctrl_pkt_core_gated}`, i.e. proved. The core reads column 0 memory that may not have landed yet, then
    acts on it.
- **Exposure:** `aievec.upd` still lowers on AIE2P (`AIEVecToLLVM.cpp:5734`, common patterns). But
  `convert-vector-to-aievec` emits it only for AIE1 (`VectorToAIEVecConversions.cpp:4925-4926`), so it appears only
  when hand-written. It is the only `Pure` AIEVec op with a memref operand.
- **Suggested fix:** in the pre-gate walk, refuse any op that has a memref or shaped operand, or allowlist dialects
  (arith / index / math, plus vector and aievec ops with no memref operand).

### M2 (Minor, probe): the enable-waves count is not W when W does not divide the column count

- **Where:** `AIECtrlPacketToDma.cpp:822-835`: `per = divideCeil(cols, min(W, cols))`.
- **Effect:** on 8 columns, W = 5, 6 or 7 all give 4 waves; on 4 columns, W = 3 gives 2. The option text says
  "this many drained waves".
- **The plan's arms are unaffected:** W ∈ {2, 4, 8} on 8 columns divide evenly, and `m0_check.py` counts epochs
  anyway. Either document "at most W" or refuse a W that does not divide.

### M3 (Minor, hand-off): the proof is silently lost when legalize splits an enable packet

- **Where:** `AIETxnToControlPacket.cpp:115-120`: `ControlPacketSplitPattern` recreates packets of more than 4 words
  without their discardable attrs.
- **Effect:** an enable packet over 4 words would lose `ctrl_pkt_core_gated`, and its configuration would keep the
  epoch. That direction is safe, and a Core_Control enable is one word, so this is not seen in practice. Noted
  because the brief asked whether the attr can be silently lost.

### H1 (hypothesis, not a finding): a zero-length S2MM BD

- An S2MM BD with `len = 0` releasing the gating lock verifies and is proved (`h3_len0.mlir`).
- The claim "completes only when data arrives" depends on what the hardware does with `Buffer_Length = 0`, which I
  have not confirmed. ObjectFifo lowering never emits it.
- If a zero-length BD completes with no data, the checker should refuse `len = 0` on S2MM releasers.

## Questions from the brief

### (1) Soundness at the aiecc position: null result except I1 and M1

I checked each item below at the real position: after `AIEAssignLockIDs`, the overlay, `AIELowerMulticast`,
`AIEBroadcastPacket` and buffer addressing, and before `AIESCFToControlFlow` (`IRTransforms.h:866-903`).

- **Dynamic objectFifos (`scf.index_switch`, iter_arg / select lock operands):** a device-wide refusal through
  `lockUnresolved` (tests `unproved_lock_*`).
- **`aie.use_lock` value operands:** a non-constant value is refused.
- **The AIE2 sign encoding** (`AIECoreToStandard.cpp:451-456`: `acquire` with a negative value is really
  acquire-greater-equal): every mismatch makes the checker call a real gate non-gating, never the reverse. That is
  conservative.
- **Lock aliasing (two `aie.lock` values with one hardware id):** would evade the SSA-keyed release map, but
  `AIEAssignLockIDs` rejects duplicates before the checker runs (`AIEAssignLockIDs.cpp:60-67`). Not reachable
  through aiecc.
- **Neighbour-memory sharing without locks, or neighbour buffers in DMA BDs:** these matter only after the gate.
  Before it, loads, stores and other-tile locks are refused (except M1).
- **Other cores:** every releasing core must itself be proved, and the merge requires every enable in the
  configuration to be proved.
- **Packet flows, broadcast (several destinations), memtile relays:** every source of the (tile, S2MM) is recorded
  and checked. A core-stream or non-DMA source is refused. Explicit `aie.switchbox` routing into an S2MM channel is
  not modelled, but on its own it yields "no flow feeds", which is a refusal.
- **Core-to-core stream puts/gets and cascade:** no MemoryEffect interface, so refused. `aie.tile` is the only
  `Pure` AIE op.
- **Runtime-sequence ops:**
  - A write32 whose address carries its own tile bits cannot evade the column/row attrs:
    `getAbsoluteAddress` masks the address to 20 bits (`AIEXDialect.cpp:903-911`).
  - `aiex.dma_configure_task` on a relay memtile is refused as unmodelled (`h4_runtime_task_on_relay.mlir`).
  - `dma_configure_task_for` can only name a shim, because `ShimDMAAllocationOp::verify` requires it.
- **crt0 / stack / .bss:** these stay on the core's own tile (`AIETargetLdScript.cpp:93-95`), so the spec's "own
  column, stated" holds.

### (2) Can an admitted enable depend on a packet that rides another shim or epoch? Null result

- Every config and enable BD must have `srcCol == col` and no `xcolPrefix` (`AIECtrlPacketToDma.cpp:549-561`).
  `pushColumnChains` groups by `srcCol` and keeps insertion order, so each column's enable BDs follow all of that
  column's config BDs on one shim.
- **xroute:** its members carry `kCtrlPktSrcColAttr`, so `srcCol != col` and the merge is refused.
- **span:** a cross-column group is tagged `xcolPrefix` and refused. A single-column group from another source column
  has `issueCol != col` and is refused too.
- **array:** a group from one shim stamps its members cross-sourced, so any member residual is refused. A member
  with no residual is configured and enabled entirely from the source shim.
- **Column-multicast enable after native-id residuals:** relies on the shared-trail assumption, which is documented
  at `:525-529` and checked per build by `deliver.py` ORDER. It is an assumption, not a proof, and correctly
  labelled.
- **Condition 1:** a partial or unproved enable anywhere in the run keeps the whole epoch (`:531-546`; the
  `merge_partial` test).

### (3) The attribute hand-off end to end

- **Checker:** clears a stale `ctrl_pkt_core_gated` from any core it cannot prove (`:405`), so a pre-stamped input
  cannot smuggle a proof in.
- **Physical stub:** `patchCoreElfFiles` copies every attr (`IRTransforms.h:217-218`). expand-load-pdi reads
  `npuLoweringInput` (physical or physicalWithElfs), and both carry it.
- **Expand-load-pdi:** stamps only core-enable packets inside `[beforeGen, loadPdi)`, keyed by the referenced
  device's (col, row). Both come from the same `TileOp` coordinates, so there is no relocation risk.
- **Sort:** moves ops, keeping attrs.
- **Dedup:** ANDs over the prefix members (`AIECtrlPacketDedupMulticast.cpp:146-151`). The pairing is positional,
  as for the payload.
- **Split data entries:** clones ops, keeping attrs.
- **Legalize:** can drop the attr (M3, safe direction).
- **Flag gating:** the checker and the merge are gated by the same condition, `ctrlpktMergeEnable && reconfigMethod
  == Ctrlpkt` (`aiecc.cpp:1043-1044`, `1412-1413`; `method` is `reconfigMethod`, `:1353`). So the merge never runs
  without the checker. No path found where the attr is wrongly present.

### (4) Default-off byte identity: null result by construction

- **Checker:** added only when the flag is set (`IRTransforms.h:901-902`).
- **ctrl-packet-to-dma pipeline string:** identical at the defaults (`:1320-1327`).
- **`getPerDeviceDmaLoweringPipeline`:** at 0 it adds `createAIEDmaToNpuPass()` as before, and
  `PushQueuetoWrite32Pattern` has one constructor call site (`AIEDmaToNpu.cpp:970`), so its signature change binds
  no stray argument. With 0 repeats the loop emits one write.
- **Merge and waves code:** under `clMergeEnable` / `clEnableWaves > 1` only.
- **Expand-load-pdi and dedup:** they only add or remove a discardable attr, and it does nothing when no core carries
  it.
- **`common.mk`:** `PROBE_WAVES` ∈ {0, 1} and `PROBE_IDREP = 0` add no flag.
- **Remaining item (plan's own caveat):** the `common.mk` edit itself makes rung dirs rebuild, which Task 6 measures.

### (5) Probe correctness: null result (plus M2)

- **Waves:** every column's chain appears in exactly one wave, with the same BDs and DDR offsets and one push plus
  one await each. Only drains are added.
  - BD ids may be reassigned, because fewer chains are live at once; op counts and payload are unchanged.
- **Repeats:** K + 1 identical `maskwrite32`s (same offset, data and mask) on every token-issuing push, control and
  data alike, as the option says.
  - The writes use distinct constants and carry side effects, so no CSE merges them.
  - No later pass dedups controller-id writes (G2 is not implemented).

## Recommendation

- Fixing I1, or at least pinning it as a lit case with a module-wide host-op scan, is advisable before G1 goes
  beyond the current arms.
- It does not block the Task 6+ campaign on the rung and llama arms as they stand, because none of them has a
  caller-side host write. Task 6 can confirm that per build with the same scan.
- M1 is a one-line hardening.
- M2 and M3 are documentation or safe-direction notes.
