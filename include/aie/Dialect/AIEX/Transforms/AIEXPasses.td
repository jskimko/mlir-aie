//===- AIEPasses.td ----------------------------------------*- tablegen -*-===//
//
// Copyright (C) 2019-2022 Xilinx, Inc.
// Copyright (C) 2022-2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#ifndef AIEX_PASSES
#define AIEX_PASSES

include "mlir/Pass/PassBase.td"

def AIEXToStandard : Pass<"aiex-standard-lowering", "mlir::ModuleOp"> {
  let summary = "Lower AIEX operations";
  let description = [{

    AIEX Npu Ops are removed.

  }];

  let constructor = "xilinx::AIEX::createAIEXToStandardPass()";
  let dependentDialects = [
    "mlir::func::FuncDialect",
    "mlir::memref::MemRefDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEDecomposeLargeDmaBd
    : Pass<"aie-decompose-large-dma-bd", "AIE::DeviceOp"> {
  let summary = "Decompose oversized non-contiguous ND DMA transfers";
  let description = [{
    Splits `aiex.npu.dma_memcpy_nd` ops and task-path `aie.dma_bd` ops (inside
    `aiex.dma_configure_task` / `aiex.dma_configure_task_for`) whose constant
    ND wrap/stride encoding exceeds the hardware buffer-descriptor field limits
    (and that cannot be linearized because the access is non-contiguous) into
    one or more hardware-legal ND transfers that move exactly the same data.

    On the task path, multiple sub-patterns are linked with `aie.next_bd`
    blocks inside the configure region; `bd_id` / `next_bd_id` are left for
    later passes to assign.

    Two techniques are used: dimension factoring (split an oversized dimension
    of size N=a*b across a free dimension slot) is preferred, falling back to
    slicing an oversized dimension into ceil(N/limit) sub-transfers with
    adjusted offsets. Contiguous oversized patterns are left untouched; they are
    handled by canonicalization to linear mode.
  }];

  let constructor = "xilinx::AIEX::createAIEDecomposeLargeDmaBdPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "mlir::memref::MemRefDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIESCFToControlFlow : Pass<"aie-scf-to-control-flow", "mlir::ModuleOp"> {
  let summary = "Lower scf to cf everywhere except inside runtime sequences";
  let description = [{
    Converts structured control flow (`scf`) to unstructured control flow
    (`cf`) throughout the module, with one exception: `scf` operations nested
    inside an `aie.runtime_sequence` are left untouched.

    A runtime sequence is `NoTerminator` and is lowered to a flat NPU
    instruction stream that has no notion of branches; its loops are instead
    resolved by the dedicated runtime-sequence lowering path (loop unrolling
    for compile-time-constant trip counts, or the dynamic EmitC path
    otherwise). Running the generic `convert-scf-to-cf` over a runtime
    sequence would both violate its `NoTerminator` block invariant (the ops
    following a lowered loop end up in a terminator-less block) and feed the
    flat NPU emitter control-flow ops it silently drops -- a miscompile.

    This pass is therefore a drop-in replacement for `convert-scf-to-cf` in
    pipelines that contain runtime sequences: core/host `scf` is lowered to
    `cf` as usual (e.g. before `aie-standard-lowering`), while runtime-sequence
    control flow is preserved for its own lowering.
  }];

  let constructor = "xilinx::AIEX::createAIESCFToControlFlowPass()";
  let dependentDialects = [
    "mlir::cf::ControlFlowDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIECreateCores : Pass<"aie-create-cores", "AIE::DeviceOp"> {
  let summary = "Create CoreOp, MemOp, and FlowOp of AIE dialect";
  let description = [{
    Lower toplevel 'call' operations with implicit data movement into
    aie.core, aie.mem, and aie.flow operations with explicit data
    movement.  The tile tile associated with the operations is inferred
    based on the aie.x and aie.y attributes of the call operation. e.g.:
    ```
    func.func @aie_task(%arg0: memref<256xi32>, %arg1: i32) -> () {
      ...
      return
    }
    %a = constant 0 : i32
    func.call @aie_task(%buf, %a) { aie.x = 1, aie.y = 1 } : (memref<256xi32>, i32) -> ()

    ```
    will result in:
    ```
    %0 = AIE.tile(1, 1)
    %1 = AIE.buffer(%0) : memref<256xi32>
    %2 = AIE.buffer(%0) : memref<1xi32>
    %c0_i32 = constant 0 : i32
    %5 = AIE.core(%0) {
      ...
    }
    ```
    In this case, each argument to aie_task results in an explicit buffer accessed by the core.

  }];

  let constructor = "xilinx::AIEX::createAIECreateCoresPass()";
  let dependentDialects = [
    "mlir::func::FuncDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIECreateLocks : Pass<"aie-create-locks", "AIE::DeviceOp"> {
  let summary = "Generate physical lock ops from logical lock (token) ops";
  let description = [{
    Tokens represent high-level buffer synchronization through a sequence of
    pipeline stages.  This pass lowers token operations into physical aie.lock
    operations.
  }];

  let constructor = "xilinx::AIEX::createAIECreateLocksPass()";
}


def AIEBroadcastPacket : Pass<"aie-lower-broadcast-packet", "AIE::DeviceOp"> {
  let summary = "Replace combination of broadcast and packet-switch by packet-flow";
  let description = [{
    Replace combination of broadcast and packet-switch by packet-flow
  }];

  let constructor = "xilinx::AIEX::createAIEBroadcastPacketPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEMulticast : Pass<"aie-lower-multicast", "AIE::DeviceOp"> {
  let summary = "Lower AIE.multicast operation to AIE.flow operations";
  let description = [{
    This pass replaces AIE.multicast operation with the equivalent number of AIE.flow
    operations. The lowered AIE.flow operations have the same source port but different
    destinations.
  }];

  let constructor = "xilinx::AIEX::createAIELowerMulticastPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIELowerMemcpy : Pass<"aie-lower-memcpy", "AIE::DeviceOp"> {
  let summary = "Lower aie.memcpy operations to Flows and DMA programs";
  let description = [{
    aie.memcpy operations are an experimental high-level abstraction which
    move data from one buffer to another.
    This pass lowers them into appropriate aie.flow and aie.mem operations.
  }];

  let constructor = "xilinx::AIEX::createAIELowerMemcpyPass()";
  let dependentDialects = [
    "mlir::func::FuncDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEDmaToNpu : Pass<"aie-dma-to-npu", "AIE::DeviceOp"> {
  let summary = "";
  let description = [{

  }];

  let constructor = "xilinx::AIEX::createAIEDmaToNpuPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "mlir::func::FuncDialect",
    "mlir::memref::MemRefDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
  let options = [
    Option<"clCtrlIdRepeats", "ctrl-id-repeats", "unsigned", /*default=*/"0",
           "M0 measurement probe, not a supported option: emit each "
           "token-issuing push's controller-id maskwrite32 this many extra "
           "times (same register, same value), adding host operations at an "
           "unchanged number of epochs and unchanged payload.">,
  ];
}

def AIENpuToCert : Pass<"aie-npu-to-cert", "mlir::ModuleOp"> {
  let summary = "transform aiex.npu operations to aiex.cert operations";
  let description = [{
    This pass transforms low level aiex.npu operations contained in
    aie.runtime_sequence operations into aiex.cert operations enclosed in
    aiex.cert.job operations. The write32, maskwrite32, blockwrite and sync
    operations are supported.

    Referenced devices are absorbed into cert.section operations and removed
    from the output, keeping only the main device.
  }];

  let options = [
    Option<"deviceName", "device-name", "std::string", /*default=*/"\"main\"",
           "Name of the main device to emit (other devices are removed after absorption)">
  ];

  let constructor = "xilinx::AIEX::createAIENpuToCertPass()";
  let dependentDialects = [
    "mlir::func::FuncDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIECertPages : Pass<"cert-legalize-pages", "AIE::DeviceOp"> {
  let summary = "Split cert jobs to fit into 8k pages";
  let description = [{
    This pass splits cert jobs into smaller jobs that fit into 8k pages.
    It is used to ensure that the generated code does not exceed the page size
    limit of the aiebu tools and cert firmware.
  }];

  let constructor = "xilinx::AIEX::createAIECertPagesPass()";
  let dependentDialects = [
    "mlir::func::FuncDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEMaterializeBDChains : Pass<"aie-materialize-bd-chains", "AIE::DeviceOp"> {
  let summary = "Concretize aie.bd_chain ops at aiex.start_task use sites";
  let description = [{
    Inlines pre-defined `aie.bd_chains` at `aiex.start_task` use sites to become `aiex.dma_configure_task` and `aiex.dma_start_task` ops.
  }];

  let constructor = "xilinx::AIEX::createAIEMaterializeBDChainsPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEMaterializeRuntimeSequences : Pass<"aie-materialize-runtime-sequences", "mlir::ModuleOp"> {
  let summary = "Turn `aiex.configure` into configuration primitives and inline `aiex.run` calls";
  let description = [{
    Turns top-level `aiex.configure` into load PDI firmware instructions that set up the requested configuration.

    Inlines calls to other runtime sequences using `aiex.run` into the calling runtime sequence, resolving references within them to the device containing the definition.

    This pass requires ObjectFIFOs to be lowered first; apply the ObjectFIFO stateful transform before applying this pass.
  }];

  let constructor = "xilinx::AIEX::createAIEMaterializeRuntimeSequencesPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEAssignRuntimeSequenceBDIDs : Pass<"aie-assign-runtime-sequence-bd-ids", "AIE::DeviceOp"> {
  let summary = "Assign IDs to Buffer Descriptors Configured in the Runtime Sequence";

  let constructor = "xilinx::AIEX::createAIEAssignRuntimeSequenceBDIDsPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEUnrollRuntimeSequenceLoops
    : Pass<"aie-unroll-runtime-sequence-loops", "AIE::DeviceOp"> {
  let summary = "Unroll constant-bound loops in runtime sequences";
  let description = [{
    Fully unrolls `scf.for` loops with compile-time-constant trip counts that
    appear inside `aie.runtime_sequence` bodies.

    Runs before `aie-assign-runtime-sequence-bd-ids` so BD-ID allocation sees
    straight-line IR: configure operations in each loop iteration can receive
    individual BD IDs after unrolling.

    Runtime-bound loops (non-constant trip count) are left in place for the
    dynamic EmitC lowering path.
  }];

  let constructor = "xilinx::AIEX::createAIEUnrollRuntimeSequenceLoopsPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "mlir::scf::SCFDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIELowerDynamicBDPool
    : Pass<"aie-lower-dynamic-bd-pool", "AIE::DeviceOp"> {
  let summary = "Lower runtime-bound DMA task allocation to a runtime BD free-list pool";
  let description = [{
    The dynamic counterpart to `aie-assign-runtime-sequence-bd-ids`. That pass
    requires straight-line IR and rejects runtime-bound `scf.for`; this pass
    handles the runtime-bound case by keeping the loop rolled and drawing buffer
    descriptor IDs from a per-tile runtime free-list pool.

    For each `dma_configure_task` it inserts an `aiex.dma_bd_pool_pop` and routes
    the popped SSA `bd_id` into the BD's lowering; each `dma_free_task` and the
    recycling half of a `dma_await_task` becomes an `aiex.dma_bd_pool_push` of
    the matching ID (matched through the def-use / scf.for iter_args chain).

    Runs only on the dynamic EmitC path, after `aie-unroll-runtime-sequence-
    loops` has removed every constant-trip loop, so any surviving `scf.for` is
    genuinely runtime-bound. v1 supports single-BD tasks; multi-BD chains under a
    runtime loop are diagnosed.
  }];

  let constructor = "xilinx::AIEX::createAIELowerDynamicBDPoolPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "mlir::scf::SCFDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEDMATasksToNPU : Pass<"aie-dma-tasks-to-npu", "AIE::DeviceOp"> {
  let summary = "Lower configured DMA tasks to NPU instructions";

  let constructor = "xilinx::AIEX::createAIEDMATasksToNPUPass()";
  let dependentDialects = ["mlir::arith::ArithDialect", "mlir::ub::UBDialect",
                           "xilinx::AIE::AIEDialect",
                           "xilinx::AIEX::AIEXDialect",
  ];
}

def AIESubstituteShimDMAAllocations : Pass<"aie-substitute-shim-dma-allocations", "AIE::DeviceOp"> {
  let summary = "Replace symbolic references to `aie.shim_dma_allocation` ops with their `(tile, direction, channel)` triple";

  let constructor = "xilinx::AIEX::createAIESubstituteShimDMAAllocationsPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIECtrlPacketToDma : Pass<"aie-ctrl-packet-to-dma", "AIE::DeviceOp"> {
  let summary = "Lowers npu.control_packet op to npu.dma_memcpy_nd op";

  let constructor = "xilinx::AIEX::createAIECtrlPacketToDmaPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
  let options = [
    Option<"clParallelShims", "parallel-shims", "bool", /*default=*/"false",
           "Schedule the leading-run per-tile control DMAs as two phases "
           "(issue all config BDs, one join barrier, then the enable BDs) so "
           "independent per-column shim channels overlap (requires the "
           "ctrl-pkt overlay).">,
    Option<"clMergeEnable", "merge-enable", "bool", /*default=*/"false",
           "G1: in a configuration whose every enable carries the "
           "ctrl_pkt_core_gated proof and whose every control BD is issued "
           "from its own column's shim (no cross-column prefix), append each "
           "column's enables to its config chain, so the configuration has no "
           "enable epoch; any other configuration keeps its enable epoch, with "
           "a remark.">,
    Option<"clEnableWaves", "enable-waves", "unsigned", /*default=*/"0",
           "M0 measurement probe, not a supported option: deliver the enable "
           "phase's column chains in up to this many drained waves, each a "
           "group of ceil(C/W) consecutive columns (C = the column count, "
           "W = this option); fewer than W waves when W does not divide C, "
           "and 0 or 1 give one epoch. The same pushes and awaits are "
           "reordered, so each extra wave adds one drain at an unchanged "
           "operation count.">,
    Option<"clSplitAwait", "split-await", "unsigned", /*default=*/"0",
           "T4 measurement probe, not a supported option: in every phase "
           "(config, enable, teardown), cut each column's chain into this "
           "many awaited sub-chains at BD (tile) boundaries, capped at the "
           "column's BDs in that phase (0 or 1: one chain). Sub-chain j of "
           "every column is pushed, then all are awaited, before sub-chain "
           "j+1: the payload and its BDs are unchanged, and each lane pays one "
           "await per sub-chain. Merged enables (merge-enable) ride the config "
           "phase's last sub-chain; with enable-waves the column waves are "
           "outer and the split inner; a phase with a cross-column prefix is "
           "not split (on span only its prefix phase: its enable and "
           "teardown phases split).">,
    Option<"clColumnSeq", "column-seq", "bool", /*default=*/"false",
           "T12 measurement probe, not a supported option: deliver every "
           "phase's column chains one column at a time, each pushed and "
           "awaited before the next column's (column-sequential chained "
           "delivery). The BDs, payload and awaits are unchanged; only the "
           "lanes stop overlapping. A phase with a cross-column prefix is "
           "not affected.">,
    Option<"clMergeSync", "merge-sync", "unsigned", /*default=*/"0",
           "V1 probe, not a supported option: 0 (default) awaits each "
           "column's chain of a phase with its own sync. 1 replaces a phase's "
           "per-column awaits with one aiex.npu.sync per run of consecutive "
           "columns on one shim MM2S channel (column_num = the run's length), "
           "then frees each chain's BD ids. 2 is the semantics discriminator: "
           "as 1, then one single-column sync for every column of a run but "
           "its first, which hangs if the merged sync consumed one token per "
           "column.">,
    Option<"clDrainMerge", "drain-merge", "bool",
           /*default=*/"true",
           "Under span, a group's base (the writes common to every tile of a "
           "multicast group) leaves from one source shim and each member's "
           "residual from its own column's shim. Order holds only within one "
           "shim stream, so a phase with a cross-column base pushes the base "
           "batches, drains them, then pushes the residual chains. With "
           "drain-merge (the default) the residual chains that would wait "
           "ride the first base batch instead, removing the drain, when no "
           "waiting residual writes an address a base writes on the same tile "
           "(the tile itself or any member of the base's multicast group). "
           "The check is all or nothing per phase: on any conflict the phase "
           "keeps its drain and the pass emits a remark. A base switch write "
           "still in flight cannot misroute a residual packet because the "
           "control overlay is pinned (fixed demand in the router) and no "
           "configuration changes an overlay field. false keeps every drain "
           "(the ablation). Phases without a cross-column base have no drain "
           "and are unaffected.">,
    Option<"clProbeMergeTiles", "probe-merge-tiles", "bool",
           /*default=*/"false",
           "E3 falsifier probe, not a supported option: let one BD (or serial "
           "batch) carry contiguous packets of different tiles on the same "
           "channel and routing id, breaking one tile per BD. The switch "
           "routes a whole BD by its first header, so the other tiles' "
           "packets reach the first tile.">,
    Option<"clProbeMergeRoutingIds", "probe-merge-routing-ids", "bool",
           /*default=*/"false",
           "E3 falsifier probe, not a supported option: drop the routing id "
           "from the BD (and serial batch) key, so a representative tile's "
           "multicast prefix and its native residual share one BD and the "
           "residual rides behind the multicast header.">,
  ];
}

def AIESortControlPacketsByTile
    : Pass<"aie-sort-control-packets-by-tile", "AIE::DeviceOp"> {
  let summary = "Group control packets by destination tile so each tile's "
                "config packs into one linear shim DMA.";
  let description = [{
    Within each runtime sequence, partition the LEADING control-packet run at
    the first core-enable write, stable-sort each region (config, enable) by
    destination tile (column, then row), and concatenate
    [sorted config | sorted enable]. Core-enables stay a trailing phase within
    that leading run (preserving enable-last). Making each tile's packets
    contiguous lets AIECtrlPacketToDma pack them into one linear shim DMA
    (fewer, longer transfers) instead of many short BDs fragmented by the
    interleaved arrival order, at the same per-tile delivery granularity. The
    reorder is behavior-preserving (the control-packet writeset is delivery-
    order-invariant across tiles). Runs at the shared control-packet producer
    so both the emitted ctrlpkt payload and the DMA offsets see the new order.
  }];
  let constructor = "xilinx::AIEX::createAIESortControlPacketsByTilePass()";
  let dependentDialects = ["xilinx::AIEX::AIEXDialect", "xilinx::AIE::AIEDialect"];
}

def AIECtrlPacketDedupMulticast
    : Pass<"aie-ctrlpkt-dedup-multicast", "AIE::DeviceOp"> {
  let summary = "Collapse a column control-multicast group's COMMON control "
                "packets to one multicast-id packet; keep per-tile routing "
                "residuals.";
  let description = [{
    Runs at the shared control-packet producer, AFTER
    `aie-sort-control-packets-by-tile` (which makes each tile's packets
    contiguous + identically ordered across the group). Per column, per
    multicast group (recovered from the overlay's `ctrl_pkt_mcast_group` tile
    stamps = members + spare id), the N per-tile control-packet blocks are
    aligned BY LOCAL OFFSET (`addr & 0xFFFFF`), not by index. A position is
    COMMON iff every member's packet there has the same opcode + same local
    offset + same length + byte-identical data (only the col/row upper address
    bits may differ); else UNIQUE. Each COMMON position collapses to ONE packet
    tagged `mcast_pkt_id` = the group's spare id (rides the shared multicast
    flow); each UNIQUE position stays per-tile on its native id (the routing
    residual). The byte-compare IS the equivalence guard; a divergent UNIQUE
    write that does NOT resolve to a stream-switch register
    (`RegisterDatabase::lookupRegisterByOffset`) is unsafe to multicast and
    fails loud, as does any non-alignable block (differing offset sequence).
    A single forward walk (delete + tag only, never reorder) preserves program
    order and the config/enable phase boundary. No-op unless the overlay stamped
    a group (i.e. under `multicast=column`).
  }];
  let constructor = "xilinx::AIEX::createAIECtrlPacketDedupMulticastPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIECtrlPktCoreStartCheck
    : Pass<"aie-ctrlpkt-core-start-check", "mlir::ModuleOp"> {
  let summary = "Prove each core waits on host-fed data before any side effect "
                "(the precondition of --ctrlpkt-merge-enable)";
  let description = [{
    Runs after objectFifo lowering and before SCF-to-CF, under
    --ctrlpkt-merge-enable. A module pass: a device's host ops include those
    of any runtime sequence in the module that configures it or loads its PDI.
    For each aie.core of each aie.device: the gating acquire is the first
    blocking acquire in program order whose value exceeds the lock's initial
    value; no release precedes it, nor a memory effect except on a guarded
    buffer, nor a call except to an external function whose memref arguments
    are guarded buffers on a core with no stream or cascade source (a region
    op before it is checked op by op; an scf.for descended into must have
    constant bounds lb < ub). A guarded buffer is on the core's tile, named by
    no other op but DMA BDs that each wait on an own-tile lock that cannot
    succeed on its initial value and that only this core releases, and no core
    of another device in the module, on another tile, names a buffer or lock
    of the core's tile. Every lock
    acquired up to it is on the core's own tile; no runtime-sequence host write
    targets the core's tile; and every releaser of the gating lock is host-fed:
    a proved core, an S2MM BD whose channel's every flow source is a
    runtime-driven shim MM2S channel or a host-fed MM2S channel, or an MM2S BD
    whose enabled own-tile acquire gates on a host-fed lock. A lock a runtime
    sequence sets with aiex.set_lock is not host-fed here. A proved core gets
    the unit attribute `ctrl_pkt_core_gated`; an unproved one gets a remark
    naming the reason.
  }];
  let constructor = "xilinx::AIEX::createAIECtrlPktCoreStartCheckPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIECtrlPacketInferTiles : Pass<"aie-ctrl-packet-infer-tiles", "AIE::DeviceOp"> {
  let summary = "Infer aie.tile ops from aiex.control_packet addresses";

  let constructor = "xilinx::AIEX::createAIECtrlPacketInferTilesPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIELowerSetLock : Pass<"aie-lower-set-lock", "AIE::DeviceOp"> {
  let summary = "Lowers all aiex.set_lock operations to npu.write32Op";

  let constructor = "xilinx::AIEX::createAIELowerSetLockPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIELowerDmaChannelReset : Pass<"aie-lower-dma-channel-reset", "AIE::DeviceOp"> {
  let summary = "Lowers aiex.dma_channel_reset(_for) to npu.maskwrite32 + re-arm";
  let description = [{
    Two concerns, one pass (kept together like the other reset lowerings):

    - Each `aiex.dma_channel_reset_for @fifo` is first expanded, via the fifo's
      `aie.objectfifo_rearm_binding`, into the resident re-arm of its non-shim
      channels: an `aiex.dma_channel_reset` per channel, an `aiex.set_lock` per
      producer/consumer lock, and an `aiex.npu.push_queue` START_QUEUE re-push
      per channel (head BD id + repeat read straight off the binding, populated
      by `--aie-assign-bd-ids`).
    - Every `aiex.dma_channel_reset` -- standalone or just emitted above -- is
      then lowered to the `aiex.npu.maskwrite32` reset pulse.

    The emitted `set_lock` / `push_queue` are lowered later by
    `--aie-lower-set-lock` / `--aie-dma-to-npu`, so run this before them.
  }];
  let constructor = "xilinx::AIEX::createAIELowerDmaChannelResetPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIELowerCoreReset : Pass<"aie-lower-core-reset", "AIE::DeviceOp"> {
  let summary = "Lowers all aiex.core_reset operations to npu.maskwrite32";
  let constructor = "xilinx::AIEX::createAIELowerCoreResetPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEVerifyRuntimeRearm : Pass<"aie-verify-runtime-rearm", "AIE::DeviceOp"> {
  let summary = "Experimental, opt-in: reject an aiex.dma_channel_reset whose "
                "objectFIFO lock is never re-armed (a necessary, not sufficient, "
                "condition for a safe reset)";
  let constructor = "xilinx::AIEX::createAIEVerifyRuntimeRearmPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIELowerScratchpadParameters : Pass<"aie-lower-scratchpad-parameters", "mlir::ModuleOp"> {
  let summary = "Lower scratchpad parameter ops and emit parameter-sync preambles";
  let description = [{
    Lowers `aiex.scratchpad_parameter` and `aiex.read_scratchpad_parameter`
    ops into concrete scratchpad-based communication between host and AIE
    cores.

    Assigns globally-unique state table indices to every
    `aiex.scratchpad_parameter` in the module (indices in [0, 32), since the
    scratchpad is a single hardware resource shared by all PDIs loaded by a
    runtime sequence). Creates per-core buffers for each
    `aiex.read_scratchpad_parameter` usage. Automatically emits a
    parameter-sync preamble driven by the `emit_parameter_sync_preamble`
    attribute on `aie.core` and `aie.runtime_sequence`:
    - In each qualifying core: inserts `aie.lock` + `aie.use_lock(Acquire, 1)`.
    - In each qualifying runtime sequence: inserts `aiex.npu.create_scratchpad`,
      per-parameter `aiex.npu.write32` + `aiex.npu.update_from_scratchpad`,
      and `aiex.set_lock` for each core lock.

    Sets a `kind` attribute on each `aiex.scratchpad_parameter` based on how
    it is used: `core` if read by `aiex.read_scratchpad_parameter`, `addr` if
    used as a DMA `offset_parameter`. A parameter may not be used as both.

    Optionally emits a `params.txt` file describing every parameter in the
    module (name, global state_table_idx, type, and kind).
  }];

  let constructor = "xilinx::AIEX::createAIELowerScratchpadParametersPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
    "mlir::arith::ArithDialect",
    "mlir::memref::MemRefDialect",
  ];
  let options = [
    Option<"outputParamsFile", "output-params-file", "std::string",
           /*default=*/"\"\"",
           "Path to write the parameter layout file to.">
  ];
}

def AIETransformBfpTypes : Pass<"aie-transform-bfp-types", "AIE::DeviceOp"> {
  let summary = "Transform bfp types to standard builtin types";

  let description = [{
      Lowers bfp types to standard builtin types.
      Adapts operations as necessary to accomodate for bfp data movement.
  }];

  let constructor = "xilinx::AIEX::createAIETransformBfpTypesPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIETxnToControlPacket : Pass<"aie-txn-to-ctrl-packet", "AIE::DeviceOp"> {
  let summary = "Convert transaction operations to control packet operations";

  let constructor = "xilinx::AIEX::createAIETxnToControlPacketPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIELegalizeControlPacket : Pass<"aie-legalize-ctrl-packet", "AIE::DeviceOp"> {
  let summary = "Legalize control packet operations for target";

  let constructor = "xilinx::AIEX::createAIELegalizeControlPacketPass()";
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEExpandLoadPdi : Pass<"aie-expand-load-pdi", "mlir::ModuleOp"> {
  let summary = "Expand load_pdi operations to explicit configuration sequences";
  let description = [{
    This pass transforms `load_pdi { device_ref = @device }` operations.

    By default (`ctrl-pkt = false`), each op is replaced with:
    1. A `load_pdi { device_ref = @empty_N }` op (loading an empty device,
       which causes a device reset).
    2. A sequence of `aiex.npu.write32`/`aiex.npu.blockwrite` ops that
       configure the device.

    With `ctrl-pkt = true`, each op is replaced with:
    1. A `load_pdi { device_ref = @ctrl_pkt_overlay }` op, which loads the
       column control packet overlay needed to stream further configuration
       as control packets.
    2. A sequence of `aiex.npu.control_packet` ops that configure the device.

    The configuration operations are generated by converting the referenced
    device's configuration to a transaction binary and then disassembling it
    into MLIR operations.

    This pass is intended to run after runtime sequence materialization
    (i.e., after `aiex.configure` ops have been turned into
    `aiex.npu.load_pdi`).
  }];

  let constructor = "xilinx::AIEX::createAIEExpandLoadPdiPass()";
  let dependentDialects = [
    "mlir::memref::MemRefDialect",
        "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
  let options =
      [Option<"clCtrlPkt", "ctrl-pkt", "bool", /*default=*/"false",
              "If true, lower each load_pdi to an @ctrl_pkt_overlay load_pdi "
              "followed by aiex.npu.control_packet ops instead of write32/"
              "blockwrite ops with an empty-device reset.">,
       Option<"clResetFree", "reset-free", "bool", /*default=*/"false",
              "If true, deliver each write32-mode config as a reset-free "
              "direct-write arm: skip the @empty init preload (unless "
              "with-reset restores it) and run the per-config self-clear "
              "teardown even without a resident overlay. Applies to write32 "
              "delivery only; a no-op under ctrl-pkt.">,
       Option<"clWithReset", "with-reset", "bool", /*default=*/"false",
              "For the reset-free arm: also emit the @empty whole-column reset "
              "preload (carried in the shared main:init slot). Default off = "
              "reset-free (the firmware resets the partition on context "
              "teardown).">,
       Option<"clSelfClear", "self-clear", "bool", /*default=*/"false",
              "If true, append the full per-config self-clear teardown "
              "protocol: disable the exclusively-data switch ports each "
              "config enabled (config ports minus overlay ports), tear down "
              "the config's circuit-switch connects (aie.connect), and reset "
              "the config's active non-shim DMA channels (assert/deassert "
              "Ctrl.Reset). Under ctrl-pkt this keeps the persistent resident "
              "overlay from accruing stream-switch bindings across "
              "reconfigurations; under reset-free (which is overlay-free) "
              "this is deadlock-avoidance instead, clearing the config's own "
              "data/DMA state so the next config does not wedge. Each of the "
              "three teardowns is independently demand-scoped, so it is empty "
              "(a no-op) for a config that does not use that class of "
              "resource (e.g. a pure-DMA reconfig emits no switch/circuit "
              "disables). Delivered in the same transport as the config "
              "(control packets under ctrl-pkt, direct writes under "
              "reset-free).">,
       Option<"clProbeNoDmaReset", "probe-no-dma-reset", "bool",
              /*default=*/"false",
              "E3 falsifier probe, not a supported option: omit self-clear's "
              "DMA channel reset and keep the rest of self-clear, to show the "
              "reset is load-bearing (the next config then runs on a channel "
              "still holding the previous config's queued work).">,
       Option<"clProbeNoCircuitTeardown", "probe-no-circuit-teardown", "bool",
              /*default=*/"false",
              "E3 falsifier probe, not a supported option: omit self-clear's "
              "circuit-connect teardown and keep the rest of self-clear "
              "(packet-only teardown), to show it is load-bearing (stale "
              "circuit routes accrue on the resident switchboxes).">,
       Option<"clProbeNoPortTeardown", "probe-no-port-teardown", "bool",
              /*default=*/"false",
              "E3 falsifier probe, not a supported option: omit self-clear's "
              "packet-switch teardown (master-port, slave-port and data "
              "rule-slot disables) and keep the rest of self-clear, circuit "
              "disables included, to show it is load-bearing (stale packet "
              "ports and rule slots accrue on the resident switchboxes).">,
       Option<"clProbeNoEmptyLoad", "probe-no-empty-load", "bool",
              /*default=*/"false",
              "E1 F1a-r measurement probe, not a supported option: under "
              "write32 delivery emit no @empty reset load_pdi, neither the "
              "per-config preload nor the trailing opposite-parity append, "
              "keeping the configuration writes. The partition is then never "
              "reset between configurations (the result need not be correct); "
              "CTE minus this arm is the reset CTE pays. Inert under "
              "ctrl-pkt (the resident-overlay preload is kept) and under "
              "reset-free (which already skips the preload).">,
       Option<"clProbeFixedResetParity", "probe-fixed-reset-parity", "bool",
              /*default=*/"false",
              "v6 RL-c measurement probe, not a supported option: under "
              "write32 delivery every per-config @empty reset load_pdi names "
              "@empty_0 instead of alternating @empty_0/@empty_1 by load "
              "index, so consecutive resets in a sequence repeat one PDI "
              "address (the firmware's same-address skip). Each such reset is "
              "followed by a write32 of 0 to column 0's shim DMA_MM2S_1_CTRL "
              "(its reset value) so the load_pdi canonicalizer, which erases "
              "back-to-back identical loads, keeps every repeat. The trailing "
              "opposite-parity append still ends each sequence on @empty_1. "
              "Timing-only: a skipped reset leaves the array unreset.">,
       Option<"clProbeUnfoldedMaskWrite", "probe-unfolded-maskwrite", "bool",
              /*default=*/"false",
              "E3 falsifier probe, not a supported option: lower every masked "
              "write (the config's and the self-clear DMA reset's) to control "
              "packets without the read-modify-write fold, so each writes its "
              "masked value as the whole word and clears the bits an earlier "
              "write in the same block set (e.g. a second shim-mux field "
              "clears the first); to show the fold is load-bearing. Applies "
              "to ctrl-pkt output only.">,
  ];
}

def AIESplitConfigureEntries
    : Pass<"aie-split-configure-entries", "mlir::ModuleOp"> {
  let summary = "Explode a multi-configure runtime sequence into per-config "
                "entries";
  let description = [{
    On the `aiex.entry_device`-marked host device (the reconfiguration entry
    device synthesized by the `--reconfig-method` fold), IRON's
    `OperatorSequence` lowering emits a SINGLE `aie.runtime_sequence` whose body
    holds MANY `aiex.configure @opK { ... aiex.run @sequence(subviews) }` ops in
    schedule order (one per decode step; the same referenced device repeats).

    This pass explodes that single sequence into N `aie.runtime_sequence`s, one
    per top-level `aiex.configure`, preserving program (schedule) order. Each new
    sequence:
      * takes the SAME block-argument signature as the original (the subviews
        inside each configure re-reference the new sequence's own arguments), and
      * holds exactly ONE `aiex.configure`.

    The new sequences are named `<referenced-device-symbol>_<block-order-index>`
    so occurrences of a repeated device stay unique and the index records the
    original schedule position. This restores the one-configure-per-sequence
    shape the downstream union machinery (`applyReconfigMethod`,
    `aie-expand-load-pdi` self-clear) assumes.

    Only the marked device is touched; config-template devices and their
    offset-agnostic bodies are left untouched. A no-op if no device carries the
    marker.
  }];

  let constructor = "xilinx::AIEX::createAIESplitConfigureEntriesPass()";
  let dependentDialects = [
    "mlir::memref::MemRefDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIEApplyReconfigMethod
    : Pass<"aie-apply-reconfig-method", "mlir::ModuleOp"> {
  let summary = "Synthesize the shared reconfig init and normalize per-config "
                "load_pdi re-arm";
  let description = [{
    On the `aiex.entry_device`-marked host device of a `--reconfig-method` fold,
    synthesize the single shared standup `init` runtime_sequence and normalize
    each per-config entrypoint's `npu.load_pdi` re-arm, according to the
    delivery method recorded in the marker's `reconfig_method` key
    (loadpdi | write32 | ctrlpkt -- the pass's sole input, no options).

    ctrlpkt / write32 each carry exactly one materialized `load_pdi` per
    entrypoint: a shared `init` is synthesized (cloned from the overlay for
    ctrlpkt, from the truncated first entrypoint for write32) and every
    entrypoint's own re-arm is stripped (the in-band self-clear supplies each
    per-config reset). loadpdi keeps each entrypoint's sole self-reset load_pdi
    and synthesizes no `init`. An out-of-contract load_pdi count fails loud.

    Runs AFTER per-device DMA lowering and PDI-id assignment (distinct from
    `aie-split-configure-entries`, which runs earlier on the pre-materialize
    `aiex.configure` monolith). A no-op if no device carries the marker.
  }];

  let constructor = "xilinx::AIEX::createAIEApplyReconfigMethodPass()";
  let dependentDialects = [
    "mlir::memref::MemRefDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIESplitDataEntries
    : Pass<"aiex-split-data-entries", "mlir::ModuleOp"> {
  let summary = "Partition each reconfiguring entry into `<name>_cfg`, "
                "`<name>_data` and `<name>_clr` siblings";
  let description = [{
    Partition every runtime sequence that holds an `aiex.npu.load_pdi` or an
    `aiex.control_packet` (a reconfiguring entry) into sibling runtime
    sequences beside it; the original is kept. A configuration op is an
    `aiex.control_packet`, `aiex.npu.write32`, `aiex.npu.maskwrite32` or
    `aiex.npu.blockwrite`, so the in-band (control packets) and out-of-band
    (register writes) deliveries both split. A memory-effect-free,
    region-free value producer (a constant, `memref.get_global`, a buffer
    view) runs nothing: it does not end a run and is cloned into every part
    that uses it.

    The entry shape is `preamble config+ data config*`, plus a trailing
    `load_pdi*` in the plain flow. The preamble is any run of `load_pdi` and
    `npu.create_scratchpad` ops and floating producers.
      * `<name>_cfg`: the leading configuration run. It always keeps the
        preamble's `npu.create_scratchpad` (it is not cloned into `_data`);
      * `<name>_data`: every op between the runs (the data path), holding no
        configuration op or load_pdi at any depth;
      * `<name>_clr`: the trailing configuration run and, in the plain flow,
        any trailing load_pdis (the self-clear teardown). It is omitted when
        empty.

    The host device depends on the marker. If a device carries
    `aiex.entry_device`, only that device is split (the fold flow, after
    load_pdi expansion and self-clear insertion) and the preamble's load_pdi
    ops are dropped from the parts. If no device carries it (the plain
    flow), every device with a sequence holding a load_pdi is split, the
    preamble joins `_cfg` and trailing load_pdis join `_clr`. A sequence
    without the shape (no leading configuration run, no data-path op, a
    configuration op or load_pdi inside the data part, or an SSA value shared
    across parts) is left unsplit with a warning naming it. Each host device
    also gains one `nop` runtime sequence with no arguments and no ops (the
    empty-dispatch floor). aiecc runs the pass under `--data-only-entries`,
    before control-packet DMA lowering.
  }];

  let constructor = "xilinx::AIEX::createAIESplitDataEntriesPass()";
  let dependentDialects = [
    "mlir::memref::MemRefDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIECtrlPktProbePhasePrimitive
    : Pass<"aie-ctrlpkt-probe-phase-primitive", "mlir::ModuleOp"> {
  let summary = "M0 measurement probe: replace each `_cfg` part's control "
                "packets by rounds of one minimal packet per column";
  let description = [{
    Measurement probe, not a supported option (the model handoff's phase
    primitive). In every runtime sequence named `<name>_cfg` (the parts of
    `aiex-split-data-entries`), the control packets are replaced by `phases`
    rounds; each round holds one one-word write packet per column, in the
    columns' first-seen order. Round p of a column writes its shim tile (row 0)
    when p is even and its memory tile (row 1) when p is odd, so packets of
    consecutive rounds never coalesce into one BD. Each packet is the first
    write the configuration sends to that tile, cut to its first data word:
    it rewrites a value the configuration writes, so after one dispatch it
    changes nothing. With `aie-ctrl-packet-to-dma` `split-await` equal to
    `phases`, each round is one awaited phase over every column. `phases` = 0
    leaves the part without control packets; -1 (default) changes nothing. A
    column without a write to both its shim and its memory tile is an error.
    With `words` = W > 1 (T-R2), each round's packet per column becomes
    ceil(W/4) packets of up to four data words, all to the round's tile, so the
    column's chain in that round is one BD carrying W data words. Each
    rewrites the first data words of the configuration's first write to that
    tile at least four words long (an error if there is none). The shim gets
    only one-word writes, so with W > 1 the rounds alternate the memory tile
    (row 1, even rounds) and the first core tile (row 2, odd rounds). A packet
    keeps its source's `mcast_pkt_id` (set by `aie-ctrlpkt-dedup-multicast` on
    a multicast group's common writes), so under control multicast a round to
    the core tile is one multicast chain to every member of the group. Under
    span multicast a member column whose writes to that tile the dedup moved
    into the group's source column gets no packet of its own (the source's
    multicast chain reaches it); a missing write is an error only when no
    column's write to that row is multicast. With `columns` = N > 0, only
    columns below N get rounds; the other columns' packets are dropped, so
    each round awaits those N columns alone (0, the default: every column).
  }];
  let constructor = "xilinx::AIEX::createAIECtrlPktProbePhasePrimitivePass()";
  let options = [
    Option<"clPhases", "phases", "int", /*default=*/"-1",
           "Rounds of one minimal packet per column in each _cfg part; -1 "
           "leaves every part unchanged.">,
    Option<"clWords", "words", "int", /*default=*/"1",
           "Data words per column per round (T-R2), in packets of up to four "
           "words to the round's tile.">,
    Option<"clColumns", "columns", "int", /*default=*/"0",
           "Only columns below N get rounds; the others' packets are "
           "dropped (0: every column).">,
  ];
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

def AIECpProbeCommands : Pass<"aie-cp-probe-commands", "mlir::ModuleOp"> {
  let summary = "M5/M5c measurement probe: add CP commands of one kind to each "
                "`_cfg` part";
  let description = [{
    Measurement probe, not a supported option (the model handoff's M5 and
    M5c). Runs after DMA lowering. In every runtime sequence named
    `<name>_cfg` (the parts of `aiex-split-data-entries`) it adds `count`
    commands of one `kind`, each leaving the array as the configuration
    leaves it:
      write     write32 copies of the part's first write to a core tile's
                STREAM_SWITCH_MASTER_CONFIG_DMA0 (same value), right after it;
      mask      the same register and value as maskwrite32, mask 0xFFFFFFFF;
      maskshim  maskwrite32 of 0 (its reset value) to DMA_MM2S_1_CTRL of that
                column's shim tile, which nothing in the device writes;
      bw        blockwrite copies of the first `words` words of the part's
                first blockwrite of at least `words` words, right after it;
      bd        the data path's first shim BD (the blockwrite an address patch
                follows) written to shim BD 15 of its column, never pushed, at
                the part's end; BD 15 must be unwritten by the device;
      bdpatch   as bd, each followed by that BD's host-address patch;
      sync      (v6 P2, in every `<name>_data` part instead) copies of the
                part's last npu.sync right after it: syncs on a chain that
                has already completed.
    An empty `kind` (default) changes nothing.
  }];
  let constructor = "xilinx::AIEX::createAIECpProbeCommandsPass()";
  let options = [
    Option<"clKind", "kind", "std::string", /*default=*/"\"\"",
           "write | mask | maskshim | bw | bd | bdpatch | sync; empty changes "
           "nothing.">,
    Option<"clCount", "count", "int", /*default=*/"0",
           "Commands added to each _cfg part.">,
    Option<"clWords", "words", "int", /*default=*/"4",
           "kind=bw: words per added blockwrite.">,
  ];
  let dependentDialects = [
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
    "mlir::arith::ArithDialect",
    "mlir::memref::MemRefDialect",
  ];
}

def AIEXInlineTraceConfig : Pass<"aie-inline-trace-config", "AIE::DeviceOp"> {
  let summary = "Inline trace configuration and generate NPU writes";
  let description = [{
    Replaces aie.trace.start_config operations by:
    1. Looking up the referenced trace.config symbol
    2. Resolving register/field names using RegisterDatabase
    3. Encoding bitfield values
    4. Merging multiple field writes to same register
    5. Generating aiex.npu.write32 operations with col/row preserved
  }];

  let constructor = "xilinx::AIEX::createAIEXInlineTraceConfigPass()";
  let dependentDialects = [
    "mlir::arith::ArithDialect",
    "xilinx::AIE::AIEDialect",
    "xilinx::AIEX::AIEXDialect",
  ];
}

#endif
