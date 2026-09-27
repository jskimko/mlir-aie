# Task 1 report: aie-ctrlpkt-core-start-check (FG1)

Status: DONE_WITH_CONCERNS (minor; see Concerns)
Commit: bdf3844ae reconfig: aie-ctrlpkt-core-start-check -- G1's precondition, proved per core (FG1)

## What was implemented
- `AIE::kCtrlPktCoreGatedAttr = "ctrl_pkt_core_gated"` in AIEDialect.h after kCtrlPktXcolPrefixAttr (brief text verbatim).
- Pass def `AIECtrlPktCoreStartCheck` (`aie-ctrlpkt-core-start-check`, on AIE::DeviceOp) in AIEXPasses.td after
  AIECtrlPacketDedupMulticast; constructor declared in AIEXPasses.h; source added to the AIEXTransforms CMake list.
- lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp: the brief's code. Every accessor and every allow-list
  class name compiled as written (checked against AIEX.td: DMAConfigureTaskForOp, DMAStartTaskOp, DMAAwaitTaskOp,
  DMAFreeTaskOp, NpuDmaMemcpyNdOp, NpuDmaWaitOp, NpuSyncOp, NpuLoadPdiOp, NpuWrite32Op, NpuMaskWrite32Op,
  NpuBlockWriteOp, SetLockOp all exist under those names). Deviations, none of them logic changes:
  - removed the unused `const AIETargetModel &tm` member and its include (gcc warned about the aggregate init
    `Checker c{device, device.getTargetModel()}`); Checker now has `explicit Checker(DeviceOp)`.
  - trailing member comments moved onto their own lines so clang-format output stays readable.
- test/dialect/AIEX/ctrlpkt_core_start_check.mlir: 18 split cases (license header added for the REUSE hook).

## Lit cases (all as in the brief's table; scaffolding choices)
- proved_memtile_relay (full brief text), proved_cross_column_feed (shim/memtile in col 1), proved_packet_flow_relay,
  proved_producer_core (producer core (0,3) fed by shim MM2S 0 -> (0,3) S2MM 0, releases %x = lock(%t,4) init 0; the
  consumer's first acquire is %x in place of %icons). All get `{ctrl_pkt_core_gated}`.
- Unproved, each with CHECK-NOT: ctrl_pkt_core_gated and `expected-remark @below` on the core: FG1-a store_first,
  FG1-b produce_first_store, FG1-c neighbour_column_lock (core moved to (1,2); (0,2)'s lock is west of it, which
  isLegalMemAffinity accepts, so no direction change was needed), same_column_other_tile_lock (core moved to (0,3)),
  acquire_equal_init_above, nonblocking, host_write32, bd_acq_disabled, FG1-d ungated_producer_core (two remarks),
  host_set_lock, call_first, dynamic_loop (two device cases: unproved_dynamic_loop_ub via arith.addi and
  unproved_dynamic_loop_zero_trip `%c1 to %c0`), static_shim (aie.shim_dma MM2S 1 with an external_buffer BD).
- Every case parsed and verified before the pass existed (aie-opt --split-input-file, rc=0, no verifier errors),
  and every remark the checker emits is for the property the case tests (actual remark list checked, e.g.
  "core (1, 2) not proved gated: a lock on another tile", "core (0, 3) ... a side effect before the gating acquire:
  memref.store", "core (0, 2) ... released by core (0, 3), not proved"). No checker rule was relaxed.
- The test file is generated from $TMPDIR/gen_t1.py (scratch, not committed).

## TDD evidence
RED (before the .cpp existed, existing build):
  `lit -v build/test/dialect/AIEX/ctrlpkt_core_start_check.mlir`
  -> FAIL: `aie-opt: Unknown command line argument '--aie-ctrlpkt-core-start-check'.` (Failed: 1)
GREEN:
  `ninja -C build install > $TMPDIR/g1_ninja_t1.log 2>&1` -> rc=0, 0 warnings in the new file
  `lit -v build/test/dialect/AIEX/ctrlpkt_core_start_check.mlir` -> Total Discovered Tests: 1, Passed: 1 (100.00%)

## FG1 defeat (Step 5)
Replaced walk()'s final `return llvm::formatv("a side effect before the gating acquire: {0}", ...)` with
`continue;`, rebuilt (rc=0), reran: FAIL. Missing remarks: FG1-a (line 373), FG1-b (451),
acquire_equal_init_above (687), FG1-d producer (1007) and consumer (1022), call_first (1191). The pass output shows
`{ctrl_pkt_core_gated}` on the cores of unproved_store_first, unproved_produce_first_store,
unproved_acquire_equal_init_above, unproved_call_first and both cores of unproved_ungated_producer_core.
Restored the original file, rebuilt, reran: PASS. The defeated state was never committed.

## Lit suite
`lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX
build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion`
-> Total Discovered Tests: 654 (L0 653 + 1); Passed 643, Unsupported 10, Expectedly Failed 1; 0 FAIL.

## pre-commit
`pre-commit run --hook-stage pre-push --files <6 files>`: first run clang-format reformatted the .cpp and REUSE
flagged the test's missing license header; fixed both, re-run rc=0 (twice, stable). Rebuilt + retested after.

## Files changed
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/include/aie/Dialect/AIE/IR/AIEDialect.h
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/include/aie/Dialect/AIEX/Transforms/AIEXPasses.td
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/include/aie/Dialect/AIEX/Transforms/AIEXPasses.h
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/lib/Dialect/AIEX/Transforms/CMakeLists.txt
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/test/dialect/AIEX/ctrlpkt_core_start_check.mlir

## Self-review
- Rules match the brief clause by clause; code is the brief's verbatim modulo the two cosmetic deviations above.
- The checker fails closed everywhere I traced: a loop whose body has no gate returns "no gating acquire" rather
  than continuing past the loop; an unknown init, non-constant value, releaser outside a core/BD chain, missing
  flow, or non-DMA source is refused.

## Concerns (for Task 6's census, not blockers)
1. Allow-list coverage: `aiex.dma_configure_task` (AIE_DMAConfigureTaskOp, the non-`_for` variant),
   `aiex.npu.blockwrite_values`, `dma_bd_pool_pop/push`, and any op not effect-free (e.g. rtp_write) are outside the
   allow-list and refuse every core of the device. Conservative by design; Task 6 may see refusals from these.
2. aie.use_lock ops inside runtime-sequence DMA task bodies are collected as releases; if one releases a core's
   gating lock, the verdict is "a releaser outside a core or a DMA BD chain" (conservative).
3. unproved_dynamic_loop is two device cases with distinct names (`_ub`, `_zero_trip`), one per sub-case.

---

# Fix round 1

Commit: 0474492d9 reconfig: aie-ctrlpkt-core-start-check -- indirect lock operands and unsigned loops refused

## Changes (lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp)
- Critical 1 (fail closed): new `lockUnresolved` reason, set in collect() before any other walk:
  - any aie.use_lock or aiex.set_lock in the device whose lock operand is not directly an aie.lock result ->
    "a lock not resolved to aie.lock: <op>";
  - any aie.lock result with a user other than UseLockOp / AIEX::SetLockOp -> "a lock passed to a non-lock op: <op>".
  coreProved() checks it right after the elf_file check, before the walk, so every core of such a device is refused.
- Critical 2: `lockOf(Value)` = dyn_cast_or_null<LockOp>(defining op) replaces every u.getLockOp() (walk, gates,
  bdFed). walk/bdFed return "a lock not resolved to aie.lock" on null; gates returns nullopt. No getLockOp() is left.
- Important 1: the scf.for trip test compares as uint64_t when f.getUnsignedCmp() is set, signed otherwise.
- Minor: the MMIO-target walk sets hostUnresolved only when it is still empty (both walks now keep the first reason).

## Covering lit cases (added to test/dialect/AIEX/ctrlpkt_core_start_check.mlir; 24 split cases now)
- unproved_lock_select_release: core (0,3) releases %icons via arith.select (hole_select).
- unproved_lock_iter_arg_release: core (0,3) releases %icons via an scf.for iter_arg (hole_iter).
- unproved_lock_func_arg_release: func.func @rel(%l: index) releases its argument; core (0,3) calls it with %icons.
- unproved_lock_passed_to_call: %icons passed to an external func.call (the lock-user branch).
- unproved_lock_select_acquire: the core's first acquire goes through arith.select (crash_select).
- unproved_unsigned_zero_trip: `scf.for unsigned %i = %cm1 to %c0` holding the gate, store after it (hole_unsigned).
Each expects remarks on every core (both (0,2) and (0,3) where there are two) and CHECK-NOT ctrl_pkt_core_gated.

## RED (new test file, build of bdf3844ae)
`lit -v build/test/dialect/AIEX/ctrlpkt_core_start_check.mlir` -> Failed: 1. Per case (aie-opt on the single case):
  unproved_lock_select_release:   rc=0, (0,2) gated=1 (the hole)
  unproved_lock_iter_arg_release: rc=0, (0,2) gated=1
  unproved_lock_func_arg_release: rc=0, (0,2) gated=1
  unproved_lock_passed_to_call:   rc=0, (0,2) gated=1
  unproved_unsigned_zero_trip:    rc=0, gated=1, no remark
  unproved_lock_select_acquire:   rc=134, `Assertion isa<To>(Val) && "cast<Ty>() argument of incompatible type!"`
    (cast<LockOp> in getLockOp)

## GREEN
`ninja -C build install` rc=0 (no warnings in the file);
`lit -v build/test/dialect/AIEX/ctrlpkt_core_start_check.mlir` -> Passed: 1 (100.00%).
Reviewer reproducers on the fixed build (/tmp/claude-1000/g1rev):
  hole_select:   rc=0 gated=0, 2x "a lock not resolved to aie.lock: aie.use_lock"
  hole_iter:     rc=0 gated=0, 2x "a lock not resolved to aie.lock: aie.use_lock"
  crash_select:  rc=0 gated=0, 1x "a lock not resolved to aie.lock: aie.use_lock"
  hole_unsigned: rc=0 gated=0, 1x "a loop that may not run before the gating acquire"
The four proved cases stay proved (verify-diagnostics would fail on any unexpected remark).

## Suite / hooks
- lit suite (8 dirs): Total Discovered 654; Passed 643, Unsupported 10, Expectedly Failed 1; 0 FAIL.
- pre-commit pre-push on the 2 changed files: clang-format reflowed one formatv on the first run; second run rc=0.
  Rebuilt and retested after the reformat.

## Note
- A LockOp user check covers everything the reviewer listed; lock results used by any op other than
  use_lock/set_lock (in any shipped design) will now refuse that device's cores. Task 6's census will show whether
  any shipped design hits this.

---

# Task 5 fix round

Commit: 491ad7328 reconfig: aie-ctrlpkt-core-start-check -- module-wide host ops, memref reads before the gate, zero-length BDs refused
(on top of 115fb65fe). The subject says "module-wide" as instructed. The code follows the CORRECTION: it scans only the
sequences in the same entry, not every sequence in the module.

## Changes (lib/Dialect/AIEX/Transforms/AIECtrlPktCoreStartCheck.cpp)
- I1 (scope per the coordinator's CORRECTION: same entry, not every sequence in the module): new `collectHostOps()`
  replaces the device-local host-op walks.
  - The sequences in scope for device D are D's own aie.runtime_sequence ops, plus every runtime sequence in the
    parent ModuleOp that holds an `aiex.configure @D` or an `aiex.npu.load_pdi {device_ref = @D}`. It ignores sequences
    that neither belong to D nor reference it. (aiex.run is HasParent<ConfigureOp>, so the configure check covers it.)
  - In those sequences (walked recursively, configure regions included), write32/maskwrite32/blockwrite resolve their
    target by column/row, or by a buffer symbol looked up in D, and go into hostTiles. If unresolved, the reason is
    "a host MMIO write not resolved to a tile".
  - A set_lock on one of D's locks goes into hostSet, as before. A set_lock on another device's lock (a configuring
    host device's own lock) counts as a host write to that lock's (col, row).
  - Top-level ops of those sequences: the same allow-list as before, plus aiex.configure. Inside a configure region,
    only aiex.run and memory-effect-free ops are allowed. Anything else gives "an unmodelled op in an aiex.configure
    region: <op>".
  - Every host reason now keeps the first one found (`unresolved()` helper).
  - The pass stays a DeviceOp pass. It reads the parent module's runtime sequences (plain attribute and symbol-name
    reads, no symbol-table lookups across devices).
- M1: before the gate, an op that is effect-free but has a memref operand is refused with "a memref operand before the
  gating acquire: <op>". An op with an effect keeps its existing "a side effect ..." reason.
- H1 (conservative): an S2MM BD that releases the gating lock must have a constant, nonzero length.
  - The length is the dma_bd's constant len, or the static memref size when no len is given.
  - Refusal reasons: "a zero-length S2MM BD", "an S2MM BD whose length is not a constant", or "an S2MM BD block with
    no aie.dma_bd".

## Covering lit cases (8 new; 32 split cases total)
- proved_configure_run: a host device configures D and runs @seq, with no other host op. The core stays proved
  (no-regression case for multi-configuration builds).
- unproved_host_write_configuring_seq: write32 to (0,2) after the configure in the configuring sequence ->
  "a host MMIO write to the core's tile".
- unproved_host_write_in_configure: the h1 reproducer (write inside the configure region and after it) ->
  "an unmodelled op in an aiex.configure region: aiex.npu.write32".
- unproved_host_write_load_pdi_seq: a sequence with load_pdi {device_ref = @D} writes (0,2) -> "a host MMIO write to
  the core's tile".
- unproved_host_set_lock_configuring_seq: the configuring sequence set_locks its own device's lock on tile (0,2) ->
  "a host MMIO write to the core's tile".
- proved_host_write_unrelated_device: another device's sequence writes (0,2) without referencing D. D's core stays
  proved (the CORRECTION's case 2: llama-style per-op configs are not cross-refused).
- unproved_memref_read_before_gate: the h2 reproducer verbatim (device renamed) -> "core (1, 2) not proved gated:
  a memref operand before the gating acquire: aievec.upd".
- unproved_s2mm_zero_length: base case with the tile S2MM BD at len = 0 -> "a zero-length S2MM BD".

## RED (new test file, build of 115fb65fe before the fix)
`lit -v build/test/dialect/AIEX/ctrlpkt_core_start_check.mlir` -> Failed: 1. Six expected remarks were not produced,
and CHECK-NOT failed on the six unproved cases. Per case with aie-opt: every one of the 8 printed
`{ctrl_pkt_core_gated}` (gated=1). The two proved cases were already proved.

## GREEN
`ninja -C build install` rc=0 (no warnings in the file). `lit -v .../ctrlpkt_core_start_check.mlir` -> Passed: 1.
Reviewer reproducers (/tmp/claude-1000/g1t5):
- h1: gated=0, "an unmodelled op in an aiex.configure region: aiex.npu.write32".
- h2: gated=0, "a memref operand before the gating acquire: aievec.upd".
- h3: gated=0. The file also carries h1's @main writes, so the configure reason fires first; the zero-length reason
  alone is covered by unproved_s2mm_zero_length.

## Suite / hooks
- lit suite (8 dirs): Total Discovered 659; Passed 648, Unsupported 10, Expectedly Failed 1; 0 FAIL.
- pre-commit pre-push on the 2 files: clang-format reflowed on the first run, and the second run was rc=0. I rebuilt
  and retested after the reformat (the numbers above are from after it).

## Notes
- A set_lock of a configuring host device's own lock is refused at tile level ("host MMIO write" reason), because it
  cannot be keyed to one of D's lock Values. Tile level is at least as strict as per lock.
- The pass reads sibling devices' runtime sequences from a DeviceOp pass. They are read-only reads of ops that no
  other instance of this pass mutates (instances only set or remove attributes on aie.core ops).
- h4_runtime_task_on_relay.mlir in the reproducer dir was not part of this round's brief and was not addressed.

---

# Re-review fix round (module pass; view ops)

Commit: e031c3712 reconfig: aie-ctrlpkt-core-start-check -- a module pass; view ops allowed before the gate (on top of 4be7d53b2)

## Changes
- Important: `aie-ctrlpkt-core-start-check` is now `Pass<..., "mlir::ModuleOp">`.
  - AIEXPasses.td: the anchor changed, and the description says it is a module pass that scans the sequences that
    configure or load a device.
  - AIEXPasses.h: the declaration now returns `OperationPass<mlir::ModuleOp>`.
  - In the .cpp, runOnOperation walks the module's aie.device ops and runs `check(device)` on each: the same Checker
    as before, and collectHostOps still reads the parent module's sequences.
  - tools/aiecc/IRTransforms.h: `pm->addPass(X::createAIECtrlPktCoreStartCheckPass())` at module level, right before
    AIESCFToControlFlow. No device-nested pass can now run concurrently with the module scan.
- Minor 1: before the gate, ViewLikeOpInterface ops (collapse_shape, subview, reinterpret_cast, cast) are exempt from
  the memref-operand refusal. Effect-free non-view ops with a memref operand (aievec.upd) are still refused.
- Minor 2: the memref-operand match is now `BaseMemRefType`, which covers unranked memrefs.

## Covering lit cases (2 new; 34 split cases in total; the RUN line is unchanged, and aie-opt runs the module pass on
the implicit module)
- proved_view_before_gate: `memref.collapse_shape %vb [[0, 1]] : memref<2x2xi32> into memref<4xi32>` before the
  gate, with the store through it after the gate -> proved.
- unproved_unranked_memref_operand: `memref.cast %ob : memref<4xi32> to memref<*xi32>` (a view, allowed), then
  `memref.rank %u : memref<*xi32>` (effect-free, not a view, unranked operand) -> "a memref operand before the
  gating acquire: memref.rank". This covers both the view exemption and BaseMemRefType.
- unproved_memref_read_before_gate (aievec.upd) is unchanged and still passes.

## RED (build of 4be7d53b2 with the new test file)
`lit -v .../ctrlpkt_core_start_check.mlir` -> Failed: 1.
- proved_view_before_gate: unexpected remark "a memref operand before the gating acquire: memref.collapse_shape",
  so the CHECK for the attribute failed.
- unproved_unranked_memref_operand: unexpected remark "... memref.cast"; the expected memref.rank remark was not
  produced.

## GREEN
- `ninja -C build install` rc=0, with no warnings in the pass file.
- `lit -v .../ctrlpkt_core_start_check.mlir` -> Passed: 1.
- lit suite (8 dirs): Total Discovered 659; Passed 648, Unsupported 10, Expectedly Failed 1; 0 FAIL.
- `lit -s build/test/aiecc`: 89 discovered, 79 passed, 10 unsupported, 0 FAIL. No lit test exercises
  --ctrlpkt-merge-enable in aiecc.
- So I ran an offline aiecc smoke of the changed pipeline: rung 18's build_t4 design_c1..c8 copied to
  $TMPDIR/g1_modsmoke, `aiecc --no-progress --ctrlpkt-merge-enable --get-full-elf --reconfig-method=ctrlpkt
  --dump-intermediates ...`. It returned rc=0 and wrote smoke.elf. There were 0 "not proved gated" remarks, and
  `ctrl_pkt_core_gated` appears in the dumped per-core IR, so the module-level pass runs in the pipeline. No device
  command was run.
- pre-commit pre-push on the 5 changed files: rc=0.
