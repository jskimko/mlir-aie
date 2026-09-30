//===- AIECtrlPacketToDma.cpp -----------------------------------*- C++ -*-===//
//
// Copyright (C) 2024 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.h"
#include "aie/Dialect/AIE/Transforms/AIEPathFinder.h"
#include "aie/Dialect/AIEX/IR/AIEXDialect.h"
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h"
#include "aie/Dialect/AIEX/Utils/CtrlPktUtils.h"

#include "mlir/Dialect/Arith/IR/Arith.h"
#include "mlir/IR/Attributes.h"
#include "mlir/IR/IRMapping.h"
#include "mlir/Pass/Pass.h"

#include "llvm/ADT/TypeSwitch.h"
#include "llvm/Support/FormatVariadic.h"

#include <algorithm>
#include <map>
#include <optional>
#include <set>
#include <tuple>

namespace xilinx::AIEX {
#define GEN_PASS_DEF_AIECTRLPACKETTODMA
#define GEN_PASS_DEF_AIECTRLPACKETINFERTILES
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h.inc"
} // namespace xilinx::AIEX

#define DEBUG_TYPE "aie-ctrl-packet-to-dma"

using namespace mlir;
using namespace xilinx;
using namespace xilinx::AIE;
using namespace xilinx::AIEX;

// Control-packet transfer size in i32 words: the payload (data element count or
// explicit length) plus the control info word and the packet header.
static int64_t ctrlPacketSize(NpuControlPacketOp op) {
  int64_t sz = 0;
  auto data = op.getData();
  auto length = op.getLength();
  if (data)
    sz = data->size();
  else if (length)
    sz = *length;
  sz++; // Ctrl info word
  sz++; // Packet header
  return sz;
}

struct AIECtrlPacketInferTilesPass
    : xilinx::AIEX::impl::AIECtrlPacketInferTilesBase<
          AIECtrlPacketInferTilesPass> {
  void runOnOperation() override {
    DeviceOp device = getOperation();
    const auto &targetModel = device.getTargetModel();
    OpBuilder devBuilder = OpBuilder::atBlockBegin(device.getBody());

    // The tile -> controller-id map depends only on the target model; build it
    // once for the whole device rather than once per control packet.
    auto tileIDMap = getTileToControllerIdMap(true, targetModel);
    auto sequenceOps = device.getOps<AIE::RuntimeSequenceOp>();
    for (auto f : sequenceOps) {
      auto ctrlPktOps = f.getOps<AIEX::NpuControlPacketOp>();
      for (auto ctrlPktOp : ctrlPktOps) {
        auto tOp = TileOp::getOrCreate(devBuilder, device,
                                       (int)ctrlPktOp.getColumnFromAddr(),
                                       (int)ctrlPktOp.getRowFromAddr());
        // Assign controller id
        if (tOp->hasAttr("controller_id"))
          continue;
        auto pktInfoAttr = AIE::PacketInfoAttr::get(
            tOp->getContext(), /*pkt_type*/ 0,
            /*pkt_id*/ tileIDMap[{tOp.colIndex(), tOp.rowIndex()}]);
        tOp->setAttr("controller_id", pktInfoAttr);
      }
    }
  }
};

struct AIECtrlPacketToDmaPass
    : xilinx::AIEX::impl::AIECtrlPacketToDmaBase<AIECtrlPacketToDmaPass> {
  void runOnOperation() override {
    DeviceOp device = getOperation();
    const auto &targetModel = device.getTargetModel();
    auto *ctx = device->getContext();
    auto loc = device->getLoc();

    if (targetModel.getTargetArch() == AIEArch::AIE1)
      return; // Disable this pass for AIE1; AIE1 support NYI.

    // Resolve control's shim allocation by physical (col, row, dir, chan)
    // rather than assuming the `ctrlpkt_col<col>_mm2s_chan<chan>` naming
    // convention: AIEGenerateColumnControlOverlay may have reused an
    // existing data aie.shim_dma_allocation (arbitrary symbol name) for a
    // channel shared between control and data instead of materializing a
    // `ctrlpkt_...` allocation of its own. Built once per device -- shim
    // allocations are already all present by this point in the pipeline.
    std::map<std::tuple<int, int, int, int>, StringRef> shimAllocByLoc;
    for (auto allocOp : device.getOps<AIE::ShimDMAAllocationOp>()) {
      AIE::TileOp tile = allocOp.getTileOp();
      shimAllocByLoc[{tile.colIndex(), tile.rowIndex(),
                      (int)allocOp.getChannelDir(),
                      (int)allocOp.getChannelIndex()}] = allocOp.getSymName();
    }

    // col -> the shim MM2S channel carrying this column's control-packet
    // ingress, published by AIEGenerateColumnControlOverlay on the column's
    // shim tile (row 0) as `ctrl_pkt_shim_chan`. A column's control rides ONE
    // trunk channel, so this is keyed by COLUMN (any tile carrying the attr
    // reports the same value). Read this instead of recomputing the fixed
    // round-robin map: occupancy-aware selection may have chosen a channel the
    // fixed map would not, and recomputing would resolve the wrong allocation
    // (dangling symbol) and wait on the wrong completion channel (host hang).
    std::map<int, int> ctrlChanByCol;
    for (auto tileOp : device.getOps<AIE::TileOp>())
      if (auto a = tileOp->getAttrOfType<IntegerAttr>(kCtrlPktShimChanAttr))
        ctrlChanByCol[tileOp.colIndex()] = (int)a.getInt();

    // The column whose shim issues a controlled tile's packets: its own column
    // unless the overlay stamped it cross-sourced (multicast=xroute), in which
    // case every one of its packets rides the source column's trunk -- the
    // chain, the channel and the completion sync all follow the source column.
    std::map<TileID, int> srcColOf;
    for (auto tileOp : device.getOps<AIE::TileOp>())
      if (auto a = tileOp->getAttrOfType<IntegerAttr>(kCtrlPktSrcColAttr))
        srcColOf[{tileOp.colIndex(), tileOp.rowIndex()}] = (int)a.getInt();
    auto srcCol = [&](int col, int row) {
      auto it = srcColOf.find({col, row});
      return it == srcColOf.end() ? col : it->second;
    };

    // multicast=span: a group's common packets (mcast_pkt_id) leave from the
    // group's source column, which need not be the representative's column.
    std::map<TileID, int> mcastSrcColOf;
    for (auto tileOp : device.getOps<AIE::TileOp>())
      if (auto a = tileOp->getAttrOfType<IntegerAttr>(kCtrlPktMcastSrcColAttr))
        mcastSrcColOf[{tileOp.colIndex(), tileOp.rowIndex()}] = (int)a.getInt();
    auto issueCol = [&](int col, int row, int mcastId) {
      if (mcastId >= 0)
        if (auto it = mcastSrcColOf.find({col, row}); it != mcastSrcColOf.end())
          return it->second;
      return srcCol(col, row);
    };

    // Resolve a controlled tile's shim MM2S channel and the allocation that
    // owns it: read the column's published control-ingress channel, then look
    // up whatever allocation owns that physical (col, 0, MM2S, chan) -- the
    // auto-generated `ctrlpkt_...` one, or a reused data allocation when the
    // channel is shared. Shared by the serial and shim-parallel delivery
    // paths so their source offsets agree.
    auto resolveShimAlloc = [&](int col) -> std::pair<int, std::string> {
      auto cIt = ctrlChanByCol.find(col);
      // AIEGenerateColumnControlOverlay always publishes the column's channel
      // on the shim tile. Fail loud in asserts builds if it is missing; default
      // to channel 0 in release so we still emit a best-effort reference rather
      // than crashing (mirrors the shim_dma_allocation guard below).
      assert(cIt != ctrlChanByCol.end() &&
             "control-packet column has no ctrl_pkt_shim_chan; "
             "AIEGenerateColumnControlOverlay should have published it");
      int shimChan = cIt != ctrlChanByCol.end() ? cIt->second : 0;

      auto it = shimAllocByLoc.find(
          {col, 0, (int)AIE::DMAChannelDir::MM2S, shimChan});
      std::string allocName;
      if (it != shimAllocByLoc.end()) {
        allocName = it->second.str();
      } else {
        // Should not happen: AIEGenerateColumnControlOverlay always
        // materializes or reuses an allocation for this channel. Fail loud in
        // asserts-enabled builds (a synthesized name here would dangle if no
        // matching allocation exists); fall back to the historical
        // deterministic name otherwise so a release build still emits a
        // best-effort reference rather than crashing.
        assert(false && "ctrl-packet channel has no shim_dma_allocation; "
                        "AIEGenerateColumnControlOverlay should have "
                        "materialized or reused one");
        allocName = "ctrlpkt";
        allocName += "_col" + std::to_string(col);
        allocName += "_mm2s";
        allocName += "_chan" + std::to_string(shimChan);
      }
      return {shimChan, allocName};
    };

    SmallVector<Operation *> erased;
    // Monotonic suffix keeping every emitted `aie.bd_chain` symbol unique
    // across phases and across runtime sequences on this device.
    int chainCounter = 0;
    auto sequenceOps = device.getOps<AIE::RuntimeSequenceOp>();
    for (auto f : sequenceOps) {

      auto controlPacketOps = f.getOps<AIEX::NpuControlPacketOp>();
      if (controlPacketOps.empty())
        continue;

      OpBuilder builder(f);

      IRMapping mapping;

      auto newSeq = AIE::RuntimeSequenceOp::create(
          builder, loc, f.getSymNameAttr(), BoolAttr{});
      newSeq.getBody().push_back(new Block);

      // Copy the arguments from the old sequence to the new one.
      for (auto arg : f.getBody().getArguments()) {
        // Add the argument to the new sequence.
        auto newArg = newSeq.getBody().addArgument(arg.getType(), arg.getLoc());
        // Replace all uses of the old argument with the new one.
        arg.replaceAllUsesWith(newArg);
        // Add the mapping for the argument.
        mapping.map(arg, newArg);
      }

      // Using dynamic shape for ctrl pkt stream.
      auto ctrlPktMemrefType = MemRefType::get(
          ShapedType::kDynamic, IntegerType::get(ctx, 32), nullptr, nullptr);
      auto newBlockArg = newSeq.getBody().addArgument(ctrlPktMemrefType, loc);

      builder.setInsertionPointToStart(&newSeq.getBody().front());

      Block &entry = f.getBody().front();

      // Opt-in overlay-gated parallel-shims delivery. Requires both the
      // `parallel-shims` option AND the ctrl-pkt overlay (the chained
      // schedule below relies on a resident control overlay giving each column
      // its own shim MM2S trunk): with either absent, fall through to the
      // unmodified serial per-(col,row) emission so flag-off stays
      // byte-identical. The engaged path delivers each column's per-tile
      // control BDs as one per-column `next_bd`-linked `aie.bd_chain` (one
      // linear BD per tile), issued with one push and one deferred await per
      // column per phase. The independent per-column shim MM2S channels overlap
      // because each column rides its own trunk; the config phase is drained
      // before the enable phase.
      bool engage =
          clParallelShims &&
          device->hasAttrOfType<BoolAttr>(kHasCtrlPktOverlayAttr) &&
          device->getAttrOfType<BoolAttr>(kHasCtrlPktOverlayAttr).getValue();

      if (!engage) {
        // ------------------------------------------------------------------
        // Existing serial path (flag off / no overlay): unchanged.
        // ------------------------------------------------------------------

        // Collect all npu.control_packet ops, grouped by location in
        // 'batches'
        struct BatchInfo {
          TileID tileId;
          int64_t startOffset;
          int64_t totalSize;
          std::string shimDmaAllocName;
          int shimChan;
          Operation *first;
          int mcastId;
        };
        std::vector<BatchInfo> batches;

        int64_t ddrOffset = 0;

        // First pass: collect and batch control packet operations
        bool new_batch = true;
        for (Operation &o : entry) {
          auto ctrlPktOp = dyn_cast<NpuControlPacketOp>(&o);

          // A non-control_packet op ends the current batch
          if (!ctrlPktOp) {
            new_batch = true;
            continue;
          }
          int col = ctrlPktOp.getColumnFromAddr();
          int row = ctrlPktOp.getRowFromAddr();

          int64_t ctrlPktSize = ctrlPacketSize(ctrlPktOp);
          // Routing id of this packet: the multicast id for a column-multicast
          // common packet, else -1 (the tile's own controller id). A batch is
          // one TLAST-delimited transfer routed by its first header, so it must
          // hold one destination: the same tile AND the same routing id, as
          // in the shim-parallel path's buildGroups.
          int mcastId = -1;
          if (auto mc =
                  ctrlPktOp->getAttrOfType<mlir::IntegerAttr>("mcast_pkt_id"))
            mcastId = (int)mc.getUInt();

          // Check if we can batch with the previous packet
          // The E3 falsifier probes drop the tile (probe-merge-tiles) or the
          // routing id (probe-merge-routing-ids) from the key.
          if (targetModel.getTargetArch() == AIEArch::AIE2p && !new_batch &&
              (clProbeMergeTiles ||
               batches.back().tileId == TileID{col, row}) &&
              (clProbeMergeRoutingIds || batches.back().mcastId == mcastId)) {
            // Add to existing batch
            batches.back().totalSize += ctrlPktSize;
          } else {
            // Start a new batch on the channel + allocation this tile resolves
            // to (shared with the shim-parallel path).
            auto [shimChan, shimDmaAllocName] =
                resolveShimAlloc(issueCol(col, row, mcastId));
            batches.push_back({TileID{col, row}, ddrOffset, ctrlPktSize,
                               shimDmaAllocName, shimChan, &o, mcastId});
            new_batch = false;
          }
          ddrOffset += ctrlPktSize;
        }

        // Second pass: emit batched operations in original order
        auto batchIt = batches.begin();

        for (Operation &o : entry) {
          auto ctrlPktOp = dyn_cast<NpuControlPacketOp>(&o);
          if (!ctrlPktOp) {
            builder.clone(o, mapping);
            continue;
          }

          // There are no more control packet batches to emit
          if (batchIt == batches.end())
            continue;

          // Check if this is the first packet of a new batch, otherwise skip
          // it.
          if (batchIt->first != &o)
            continue;

          int col = issueCol(batchIt->tileId.col, batchIt->tileId.row,
                             batchIt->mcastId);

          // Emit the batched DMA operation for this (col, row) pair
          const std::vector<int64_t> staticOffsets = {0, 0, 0,
                                                      batchIt->startOffset};
          const std::vector<int64_t> staticSizes = {1, 1, 1,
                                                    batchIt->totalSize};
          const std::vector<int64_t> staticStrides = {0, 0, 0, 1};

          SymbolRefAttr metadata = SymbolRefAttr::get(
              builder.getContext(), batchIt->shimDmaAllocName);
          NpuDmaMemcpyNdOp::create(
              builder, loc, newBlockArg, SmallVector<Value>{},
              SmallVector<Value>{}, SmallVector<Value>{},
              ArrayRef(staticOffsets), ArrayRef(staticSizes),
              ArrayRef(staticStrides), nullptr, metadata, 0, true, 0, 0, 0, 0,
              0, 0,
              /*burst_length=*/0,
              /*axcache=*/IntegerAttr(),
              /*offset_parameter=*/FlatSymbolRefAttr(),
              /*offset_state_table_idx=*/IntegerAttr());

          Value shimRow = AIEX::createConstantI32(builder, loc, 0);
          Value shimCol = AIEX::createConstantI32(builder, loc, col);
          Value dir = AIEX::createConstantI32(builder, loc, 1); // MM2S
          Value chan = AIEX::createConstantI32(builder, loc, batchIt->shimChan);
          Value col_num = AIEX::createConstantI32(builder, loc, 1);
          Value row_num = AIEX::createConstantI32(builder, loc, 1);
          AIEX::NpuSyncOp::create(builder, loc, shimCol, shimRow, dir, chan,
                                  col_num, row_num);
          ++batchIt;
        }
      } else {
        // ------------------------------------------------------------------
        // Overlay-gated two-phase per-column collapse (design correction:
        // scoped to the LEADING contiguous control-packet run only -- a real
        // ctrlpkt config sequence is not a pure control-packet run; an
        // overlay preamble (load_pdi) may lead it and an app-run plus a
        // teardown control-packet block legitimately follow. The app-run is
        // walked in place below (trailing-region loop): app ops are cloned
        // verbatim in program order, and each maximal run of teardown control
        // packets encountered along the way is delivered as its own parallel
        // phase -- a per-column bd_chain (buildGroups + emitPhase, the same
        // machinery used for the leading config run) issued and awaited right
        // there, in place, rather than hoisted out or left serial. This keeps
        // ordering intact w.r.t. any op following the teardown, and continues
        // the SAME program-order ddrOffset space so DMA source offsets stay
        // consistent with the .ctrldata payload (AIETargetNPU walks program
        // order).
        // ------------------------------------------------------------------

        // ctrlPacketSize / resolveShimAlloc are shared with the serial path
        // (the file-scope helper and the device-scope lambda above). A column
        // whose rows resolve to different channels is caught by the per-column
        // fail-loud guard in pushColumnChains (a per-column bd_chain requires
        // one channel per column), so a column's channel/alloc is well-defined
        // by its first tile.

        // Locate the leading contiguous control-packet run: skip any
        // preamble (e.g. a load_pdi standing up the overlay) to reach the
        // first control packet; the run ends at the first non-control op
        // after it (an app DMA, a teardown control-packet block, or the end
        // of the sequence).
        Operation *runStart = nullptr;
        for (Operation &o : entry)
          if (isa<NpuControlPacketOp>(&o)) {
            runStart = &o;
            break;
          }
        assert(runStart &&
               "controlPacketOps non-empty implies a leading control packet");

        Operation *runEnd = runStart;
        while (isa_and_nonnull<NpuControlPacketOp>(runEnd))
          runEnd = runEnd->getNextNode();

        // Clone the preamble (ops strictly before the leading run, if any)
        // verbatim, same as the serial path's unconditional clone-every-
        // non-control-op walk over the whole block.
        for (Operation &o : entry) {
          if (&o == runStart)
            break;
          builder.clone(o, mapping);
        }

        // Group the leading run into one linear DMA per controlled TILE
        // (col,row), partitioned at the first core-enable into a config region
        // and a trailing enable region. One BD per tile is a hardware routing
        // REQUIREMENT, not a heuristic: a shim control BD is one
        // TLAST-delimited AXI-stream packet, and the stream switch routes that
        // packet to a single tile by the first header after the preceding TLAST
        // (AIE2P ArchSpec sec.4.3.2 Master Port Drop Header; sec.3.7.5
        // TLAST_Suppress is a per-BD field). TLAST is a stream sideband, not a
        // payload word (sec.4.3.3), so the only way to raise TLAST at a tile
        // boundary is to end a BD there. A BD spanning >1 tile routes the whole
        // transfer to the first tile and leaves the rest unconfigured --
        // verified by decoding the payload (per-tile BD boundaries align
        // exactly with the pkt_id boundaries) and on device (collapsing to 1
        // BD/col yields all-zero output; merging even 2 tiles/BD fails).
        // Multiple contiguous SAME-tile packets still pack into one linear BD
        // (TLAST-suppressed between them, one terminal TLAST at the tile
        // boundary -- the throughput win the serial path already uses). Column
        // parallelism comes from one per-column `bd_chain` issued with
        // `issue_token` and a deferred completion await, which lets the
        // independent per-column shim MM2S channels overlap.
        struct TileGroup {
          int col;
          int row;
          int srcCol; // the column whose chain carries this BD (issueCol above)
          int64_t startOffset;
          int64_t totalSize;
          int shimChan;
          std::string allocName;
          // Effective ROUTING id of this BD's packets: the column multicast
          // spare id when the dedup retagged them, else -1 for a tile's native
          // controller id. Part of the BD key, not decoration -- see the merge.
          int mcastId;
          // The BD carries a cross-column multicast group's common prefix
          // (kCtrlPktXcolPrefixAttr), delivered in its own phase; see
          // emitPhase.
          bool xcolPrefix;
          // The BD carries core enables (packets at or after the first core
          // enable of the leading run). Under merge-enable such BDs follow
          // their column's config BDs in configGroups; the split-await probe
          // keeps them on the column's last config sub-chain.
          bool enable = false;
          // Tile-local word addresses this BD's packets write (the drain
          // merge's disjointness test between a rest chain and the prefixes;
          // filled only under drain-merge).
          std::set<uint32_t> addrs;
        };
        std::vector<TileGroup> configGroups, enableGroups;
        int64_t ddrOffset = 0;

        // Merge a control-packet run [begin,end) into per-tile TileGroups
        // (contiguous same-tile packets coalesce into one linear BD), advancing
        // the shared ddrOffset. When splitAtEnable, packets at/after the first
        // core-enable go to `enable`; otherwise everything goes to `primary`.
        auto buildGroups = [&](Operation *begin, Operation *end,
                               bool splitAtEnable,
                               std::vector<TileGroup> &primary,
                               std::vector<TileGroup> &enable) -> LogicalResult {
          bool sawEnable = false;
          for (Operation *o = begin; o != end; o = o->getNextNode()) {
            auto cp = cast<NpuControlPacketOp>(o);
            if (splitAtEnable && !sawEnable) {
              FailureOr<bool> isEnable = isCoreEnableControlPacket(cp);
              if (failed(isEnable))
                return failure();
              sawEnable = *isEnable;
            }
            std::vector<TileGroup> &cur =
                (splitAtEnable && sawEnable) ? enable : primary;
            int col = cp.getColumnFromAddr();
            int row = cp.getRowFromAddr();
            int64_t sz = ctrlPacketSize(cp);
            // Effective routing id: the dedup retags a COMMON packet with the
            // group's spare multicast id while leaving its ADDRESS on the
            // representative tile, so address and routing id no longer agree.
            int mcastId = -1;
            if (auto mc = cp->getAttrOfType<mlir::IntegerAttr>("mcast_pkt_id"))
              mcastId = (int)mc.getUInt();
            int src = issueCol(col, row, mcastId);
            auto [shimChan, allocName] = resolveShimAlloc(src);
            bool xcolPrefix = cp->hasAttr(AIE::kCtrlPktXcolPrefixAttr);

            // Merge only CONTIGUOUS same-tile packets into one linear BD, and
            // only on AIE2P: same-tile packing rides AIE2P TLAST_Suppress
            // (ArchSpec 3.7.5), which AIE2/npu1 lacks, so the serial path gates
            // the identical merge on AIE2P too (see the batching guard above)
            // and npu1 keeps one BD per packet. Any change of tile (or a re-
            // appearance after another tile) opens a new per-tile BD. No
            // column-contiguity is assumed, so no sort is needed.
            //
            // The routing id is part of the key for the same reason the tile
            // is. A BD is ONE TLAST-delimited packet and the switch routes all
            // of it by the FIRST header after the preceding TLAST, so packets
            // sharing a BD must share a destination. Under control-multicast
            // the representative tile's block is [common packets on the spare
            // MULTICAST id] followed by [its own residual on its NATIVE id] --
            // same address, different destination SET. Merging those on the
            // tile alone would put the residual behind a multicast header and
            // cross-write it to every member of the group. Splitting on the id
            // restores `BD boundary == pkt_id boundary`, the invariant the
            // per-tile rule above rests on. Without a multicast (every id -1)
            // the condition is unchanged, so the p2p path stays byte-identical.
            // The E3 falsifier probes drop the tile (probe-merge-tiles) or the
            // routing id (probe-merge-routing-ids) from the key.
            if (targetModel.getTargetArch() == AIEArch::AIE2p && !cur.empty() &&
                cur.back().srcCol == src &&
                (clProbeMergeTiles ||
                 (cur.back().col == col && cur.back().row == row)) &&
                (clProbeMergeRoutingIds || cur.back().mcastId == mcastId) &&
                cur.back().xcolPrefix == xcolPrefix)
              cur.back().totalSize += sz;
            else
              cur.push_back({col, row, src, ddrOffset, sz, shimChan, allocName,
                             mcastId, xcolPrefix, splitAtEnable && sawEnable});
            if (clDrainMerge) {
              uint32_t base = cp.getAddress() & 0xFFFFF;
              for (int64_t i = 0; i < sz - 2; ++i)
                cur.back().addrs.insert(base + 4 * static_cast<uint32_t>(i));
            }
            ddrOffset += sz;
          }
          return success();
        };

        if (failed(buildGroups(runStart, runEnd, /*splitAtEnable=*/true,
                               configGroups, enableGroups)))
          return signalPassFailure();

        // G1 (merge-enable): a core's enable may ride the tail of its own
        // column's config chain -- stream order within one shim's chain lands
        // it after that core's configuration where their trails are shared --
        // when every enable carries the core-start proof (the core waits on
        // host-fed data, issued after every delivery epoch): every BD is
        // issued from its representative's own column; a multicast whose
        // members lack residuals is then configured and enabled from that one
        // shim's stream, so still ordered. A column-multicast enable (spare
        // id) then follows the members' residuals (native ids) with no drain
        // between: that relies on the spare-id and native-id control routes
        // sharing one trail to each member, which the pinned overlay gives and
        // deliver.py's ORDER check (two routes to a tile in one epoch)
        // verifies per build. All or nothing per configuration: a partial
        // merge removes no drain.
        if (clMergeEnable && !enableGroups.empty()) {
          std::string why;
          Operation *where = runStart;
          bool inEnable = false;
          for (Operation *o = runStart; o != runEnd && why.empty();
               o = o->getNextNode()) {
            auto cp = cast<NpuControlPacketOp>(o);
            FailureOr<bool> isEnableOr = isCoreEnableControlPacket(cp);
            if (failed(isEnableOr))
              return signalPassFailure();
            bool isEnable = *isEnableOr;
            if (isEnable && !inEnable)
              where = o;
            inEnable |= isEnable;
            if (!inEnable)
              continue;
            if (!isEnable)
              why = "a non-enable control packet after the first enable";
            else if (!cp->hasAttr(AIE::kCtrlPktCoreGatedAttr))
              why = llvm::formatv("core ({0}, {1}) not proved gated",
                                  cp.getColumnFromAddr(), cp.getRowFromAddr())
                        .str();
          }
          for (auto *gs : {&configGroups, &enableGroups})
            for (auto &g : *gs)
              if (why.empty() && g.xcolPrefix)
                why = "a cross-column multicast prefix (span)";
              else if (why.empty() && g.srcCol != g.col)
                // g.srcCol names the column of this group's REPRESENTATIVE
                // tile -- the one whose shim stream this BD actually rides
                // (issueCol above) -- not a column tile (c, r) itself
                // belongs to.
                why = llvm::formatv("tile ({0}, {1}) is issued from column {2}",
                                    g.col, g.row, g.srcCol)
                          .str();
          if (why.empty()) {
            configGroups.insert(configGroups.end(), enableGroups.begin(),
                                enableGroups.end());
            enableGroups.clear();
          } else {
            where->emitRemark()
                << "ctrl-pkt merge-enable: configuration keeps its enable "
                   "epoch: "
                << why;
          }
        }

        // Build one column's `aie.bd_chain`: a linear no-dims `aie.dma_bd` per
        // controlled tile (offset/len drawn straight from the TileGroup, so the
        // payload words each BD reads are byte-identical to the serial memcpy
        // emission), `aie.next_bd`-linked head-to-tail, terminated by
        // `aie.end`. Each BD raises its own terminal TLAST (the default), which
        // is the per-tile routing the hardware requires; the whole column is
        // delivered by ONE queue-push that auto-advances the chain, one
        // completion sync. The chain def lives at device scope (before the new
        // sequence).
        auto buildColumnChain =
            [&](ArrayRef<TileGroup *> tiles) -> AIE::BDChainOp {
          OpBuilder devBuilder(newSeq);
          std::string name =
              "ctrlpkt_bd_chain_" + std::to_string(chainCounter++);
          auto chain = AIE::BDChainOp::create(devBuilder, loc,
                                              devBuilder.getStringAttr(name));
          Region &body = chain.getBody();
          Block *entry = devBuilder.createBlock(&body, body.begin(),
                                                {ctrlPktMemrefType}, {loc});
          Value chainArg = entry->getArgument(0);
          SmallVector<Block *> blocks;
          blocks.push_back(entry);
          for (size_t i = 1; i < tiles.size(); ++i)
            blocks.push_back(devBuilder.createBlock(&body, body.end()));
          for (size_t i = 0; i < tiles.size(); ++i) {
            devBuilder.setInsertionPointToEnd(blocks[i]);
            AIE::DMABDOp::create(devBuilder, loc, chainArg,
                                 (int)tiles[i]->startOffset,
                                 (int)tiles[i]->totalSize);
            if (i + 1 < tiles.size())
              AIE::NextBDOp::create(devBuilder, loc, blocks[i + 1]);
            else
              AIE::EndOp::create(devBuilder, loc);
          }
          return chain;
        };

        // Emit one `aiex.dma_start_bd_chain_for @chain(%payload) for @alloc`
        // per column (issue_token = true -> a single chain-tail TCT). Returns
        // the pushed task values so the caller can defer the awaits (all pushes
        // first, then all awaits) and let independent columns overlap.
        // (column, shim MM2S channel) of each task the last pushColumnChains
        // call pushed, in push order (the V1 merge-sync probe's sync keys).
        std::vector<std::pair<int, int>> pushedKeys;
        auto pushColumnChains =
            [&](std::vector<TileGroup> &groups) -> SmallVector<Value> {
          pushedKeys.clear();
          std::map<int, std::vector<TileGroup *>> byCol;
          std::vector<int> colOrder;
          for (auto &g : groups) {
            if (byCol.find(g.srcCol) == byCol.end())
              colOrder.push_back(g.srcCol);
            byCol[g.srcCol].push_back(&g);
          }
          SmallVector<Value> tasks;
          for (int col : colOrder) {
            auto &tiles = byCol[col];
            // Fail-loud: one `dma_start_bd_chain_for @chain(%payload) for
            // @alloc` runs on ONE shim DMA channel/alloc, so a column whose
            // rows resolved to different channels/allocations has no
            // well-defined single chain endpoint. resolveShimAlloc now keys on
            // the column alone (one published `ctrl_pkt_shim_chan` per column),
            // so every tile in a column resolves identically and this check is
            // a defensive invariant assertion -- it would only trip if a future
            // change reintroduced per-tile channel selection. Do not silently
            // pick the first tile's alloc.
            int chan0 = tiles.front()->shimChan;
            StringRef alloc0 = tiles.front()->allocName;
            for (auto *t : tiles)
              if (t->shimChan != chan0 || StringRef(t->allocName) != alloc0) {
                device.emitError()
                    << "control-packet column " << col
                    << " resolves to multiple shim channels/allocations; a "
                       "per-column bd_chain requires a single channel per "
                       "column";
                signalPassFailure();
                return tasks;
              }
            AIE::BDChainOp chain = buildColumnChain(tiles);
            auto startOp = AIEX::DMAStartBdChainForOp::create(
                builder, loc, builder.getIndexType(), chain.getSymName(),
                ValueRange{newBlockArg}, alloc0,
                /*issue_token=*/true, /*repeat_count=*/0);
            tasks.push_back(startOp.getResult());
            pushedKeys.emplace_back(col, chan0);
          }
          return tasks;
        };

        // One phase: push every column's chain (issue_token) then defer all
        // awaits, so independent per-column shim MM2S channels overlap.
        auto emitOne = [&](std::vector<TileGroup> &groups) {
          SmallVector<Value> tasks = pushColumnChains(groups);
          if (clMergeSync == 0) {
            for (Value t : tasks)
              AIEX::DMAAwaitTaskOp::create(builder, loc, t);
            return;
          }
          // V1 probe (merge-sync): one sync per run of consecutive columns on
          // one shim MM2S channel (row 0), column_num = the run's length. The
          // sync consumes the chains' tokens in hardware, so each chain is
          // then freed (not awaited) to return its BD ids to the allocator.
          std::vector<std::pair<int, int>> keys; // (chan, col)
          keys.reserve(pushedKeys.size());
          for (auto [col, chan] : pushedKeys)
            keys.emplace_back(chan, col);
          llvm::sort(keys);
          auto sync = [&](int col, int chan, int ncol) {
            AIEX::NpuSyncOp::create(
                builder, loc, AIEX::createConstantI32(builder, loc, col),
                AIEX::createConstantI32(builder, loc, 0),
                AIEX::createConstantI32(builder, loc, 1), // MM2S
                AIEX::createConstantI32(builder, loc, chan),
                AIEX::createConstantI32(builder, loc, ncol),
                AIEX::createConstantI32(builder, loc, 1));
          };
          for (size_t i = 0; i < keys.size();) {
            size_t j = i + 1;
            while (j < keys.size() && keys[j].first == keys[i].first &&
                   keys[j].second == keys[j - 1].second + 1)
              ++j;
            sync(keys[i].second, keys[i].first, static_cast<int>(j - i));
            if (clMergeSync == 2)
              for (size_t k = i + 1; k < j; ++k)
                sync(keys[k].second, keys[k].first, 1);
            i = j;
          }
          for (Value t : tasks)
            AIEX::DMAFreeTaskOp::create(builder, loc, t);
        };
        // T4 probe (split-await): one phase's column chains in k awaited
        // sub-chains. A column's BDs are cut into min(k, their count)
        // contiguous runs of near-equal BD count; with tailEnables (the config
        // phase, under merge-enable) its enable BDs instead join its last run,
        // so each enable still follows every config BD of its column in stream
        // order. Wave j pushes the j-th run of every column that has one, in
        // first-seen column order, then awaits them all: the lanes stay
        // parallel and each lane pays one await per run. Offsets and lengths
        // are unchanged, so the payload and one-BD-one-tile hold. k <= 1 is
        // emitOne, byte for byte.
        auto emitSplitCols = [&](std::vector<TileGroup> &groups,
                                 bool tailEnables) {
          if (clSplitAwait <= 1) {
            emitOne(groups);
            return;
          }
          std::vector<int> cols;
          std::map<int, std::vector<TileGroup>> bodyOf, tailOf;
          for (auto &g : groups) {
            if (!llvm::is_contained(cols, g.srcCol))
              cols.push_back(g.srcCol);
            (tailEnables && g.enable ? tailOf : bodyOf)[g.srcCol].push_back(g);
          }
          std::map<int, std::vector<std::vector<TileGroup>>> runsOf;
          size_t waves = 0;
          for (int c : cols) {
            std::vector<TileGroup> &body = bodyOf[c];
            size_t n = body.size();
            size_t k = std::max<size_t>(
                1, std::min<size_t>(static_cast<size_t>(clSplitAwait), n));
            auto &runs = runsOf[c];
            for (size_t j = 0; j < k; ++j)
              runs.emplace_back(body.begin() + j * n / k,
                                body.begin() + (j + 1) * n / k);
            runs.back().insert(runs.back().end(), tailOf[c].begin(),
                               tailOf[c].end());
            waves = std::max(waves, k);
          }
          for (size_t j = 0; j < waves; ++j) {
            std::vector<TileGroup> wave;
            for (int c : cols)
              if (j < runsOf[c].size())
                wave.insert(wave.end(), runsOf[c][j].begin(),
                            runsOf[c][j].end());
            emitOne(wave);
          }
        };
        // T12 probe (column-seq): the phase's columns one at a time, in
        // first-seen order, each column's chains (split-await's sub-chains
        // included) pushed and awaited before the next column's. Off, this is
        // emitSplitCols byte for byte.
        auto emitSplit = [&](std::vector<TileGroup> &groups, bool tailEnables) {
          if (!clColumnSeq) {
            emitSplitCols(groups, tailEnables);
            return;
          }
          std::vector<int> cols;
          for (auto &g : groups)
            if (!llvm::is_contained(cols, g.srcCol))
              cols.push_back(g.srcCol);
          for (int c : cols) {
            std::vector<TileGroup> one;
            for (auto &g : groups)
              if (g.srcCol == c)
                one.push_back(g);
            emitSplitCols(one, tailEnables);
          }
        };
        // A cross-column multicast prefix (xcolPrefix) comes from its group's
        // source shim while its members' residuals come from their own
        // columns' shims, and order holds only within one shim's stream. So a
        // phase that carries any prefix delivers every prefix BD first,
        // grouped into batches of sources whose trees share no tile, each
        // batch drained, then the rest that a prefix orders; rest chains no
        // prefix orders ride the first batch. The split keeps
        // each BD's DDR offset; only issue order and chaining change. A phase
        // without one is emitted by emitSplit: one push-all/await-all phase,
        // or split-await's sub-chain waves under the T4 probe. A prefix phase
        // is never split.
        auto emitPhase = [&](std::vector<TileGroup> &groups, bool tailEnables) {
          if (llvm::none_of(groups,
                            [](const TileGroup &g) { return g.xcolPrefix; })) {
            emitSplit(groups, tailEnables);
            return;
          }
          std::map<int, std::vector<TileGroup>> prefixBySrc;
          std::vector<TileGroup> rest;
          for (auto &g : groups)
            if (g.xcolPrefix)
              prefixBySrc[g.srcCol].push_back(g);
            else
              rest.push_back(g);
          // Prefixes from different source shims share one drain only when
          // their pinned trees share no tile, so no switch arbiter: a switch
          // arbiter holds its grant until the end of a packet, so two prefix
          // packets streaming at once that share arbiters at two switchboxes
          // can each hold one and wait for the other. Disjoint trees exclude
          // that between the prefixes; a longer cycle through other worms
          // (data, completion-token legs) is excluded per build by the
          // offline check of the emitted phase (the order-aware deps.py; the
          // order-blind wormhole.py does not gate a merged phase), not here. A
          // tree is the tile set of the spare flow's pinned route from the
          // source shim; a source with no decodable route is delivered on its
          // own. Sources are packed first-fit in ascending column order; each
          // batch is one push-all/await-all. Rest chains that no prefix
          // orders are pushed with the first batch, and under drain-merge (the
          // default) so are the ones that would wait, when no write is shared
          // (below).
          auto treeOf = [&](int srcCol,
                            int spare) -> std::optional<std::set<TileID>> {
            for (auto flow : device.getOps<AIE::PacketFlowOp>()) {
              if (flow.IDInt() != spare)
                continue;
              for (auto src : flow.getOps<AIE::PacketSourceOp>()) {
                auto tile = cast<AIE::TileOp>(src.getTile().getDefiningOp());
                if (tile.colIndex() != srcCol || tile.rowIndex() != 0)
                  continue;
                std::set<TileID> tiles;
                for (auto &[ep, settings] : AIE::decodePinnedRoutes(
                         flow->getAttr(AIE::kPinnedRouteAttr))) {
                  // Only the entry captured from this source shim.
                  if (ep.coords.col != srcCol || ep.coords.row != 0)
                    continue;
                  for (auto &[coords, setting] : settings)
                    tiles.insert(coords);
                }
                if (tiles.empty())
                  return std::nullopt;
                return tiles;
              }
            }
            return std::nullopt;
          };
          struct Batch {
            std::vector<TileGroup> groups;
            std::set<TileID> tiles;
            bool alone = false;
          };
          std::vector<Batch> batches;
          for (auto &[srcCol, gs] : prefixBySrc) {
            // A source column carries one group's prefix, on one spare.
            int spare = gs.front().mcastId;
            for (auto &g : gs)
              if (g.mcastId != spare) {
                device.emitError()
                    << "control-packet prefix source column " << srcCol
                    << " carries more than one multicast spare (" << spare
                    << " and " << g.mcastId
                    << "); a source column carries one group's prefix";
                signalPassFailure();
                return;
              }
            auto tree = treeOf(srcCol, spare);
            Batch *fit = nullptr;
            if (tree)
              for (auto &b : batches)
                if (!b.alone && llvm::none_of(*tree, [&](TileID t) {
                      return b.tiles.count(t);
                    })) {
                  fit = &b;
                  break;
                }
            if (!fit) {
              batches.push_back({});
              fit = &batches.back();
              fit->alone = !tree;
            }
            fit->groups.insert(fit->groups.end(), gs.begin(), gs.end());
            if (tree)
              fit->tiles.insert(tree->begin(), tree->end());
          }
          // A rest chain waits for the prefixes only if one orders it: its
          // source column holds a tile of a prefix tree (its path may share a
          // switch with a prefix, and a prefix may write the tiles it
          // configures there), or it configures a tile outside its own column
          // (a cross-sourced tile, whose route crosses other columns). A rest
          // multicast stays inside its source column, so its representative
          // stands for its members. Any other chain is pushed with the first
          // batch.
          // A batch with no decodable route leaves the trees unknown, so then
          // every rest chain waits. Decided per source column, so a column's
          // chain is never split.
          bool treesKnown = true;
          std::set<int> treeCols;
          for (auto &b : batches) {
            treesKnown &= !b.alone;
            for (auto &t : b.tiles)
              treeCols.insert(t.col);
          }
          std::set<int> dependentCols;
          // Drain merge (drain-merge, default on): a rest chain that would
          // wait rides the first batch instead when its writes commute with
          // every base's: no shared address (all or nothing per phase, so a
          // partial merge removes no drain). A base switch write still in
          // flight cannot misroute a rest packet: the control overlay is
          // pinned (fixed demand in the router) and no configuration changes
          // an overlay field, which CPR as a whole relies on; value order is
          // this address check, deadlock freedom the order-aware deps.py
          // check of the emitted phase.
          bool mergeRest = false;
          if (clDrainMerge) {
            // A prefix reaches the members of its multicast group: the tiles
            // stamped with its spare id whose prefix leaves from its source
            // column (as AIECtrlPacketDedupMulticast recovers the groups). A
            // rest chain conflicts with a prefix only on a tile both write.
            std::map<std::pair<int, int>, std::set<TileID>> members;
            for (auto t : device.getOps<AIE::TileOp>())
              if (auto a =
                      t->getAttrOfType<IntegerAttr>("ctrl_pkt_mcast_group")) {
                int src = t.getCol();
                if (auto sc = t->getAttrOfType<IntegerAttr>(kCtrlPktSrcColAttr))
                  src = (int)sc.getInt();
                else if (auto mc = t->getAttrOfType<IntegerAttr>(
                             kCtrlPktMcastSrcColAttr))
                  src = (int)mc.getInt();
                members[{src, (int)a.getInt()}].insert(
                    {t.getCol(), t.getRow()});
              }
            auto conflicts = [&](const TileGroup &r, const TileGroup &p) {
              TileID t{r.col, r.row};
              bool onTile =
                  (p.col == r.col && p.row == r.row) ||
                  (p.mcastId >= 0 && members[{p.srcCol, p.mcastId}].count(t));
              return onTile && llvm::any_of(r.addrs, [&](uint32_t a) {
                       return p.addrs.count(a) != 0;
                     });
            };
            mergeRest = llvm::none_of(rest, [&](const TileGroup &r) {
              return llvm::any_of(batches, [&](const auto &b) {
                return llvm::any_of(b.groups, [&](const TileGroup &p) {
                  return p.xcolPrefix && conflicts(r, p);
                });
              });
            });
            if (!mergeRest)
              device.emitRemark()
                  << "drain-merge: a rest chain writes an address a prefix "
                     "writes; the phase keeps its drain";
          }
          for (auto &g : rest)
            if (!mergeRest &&
                (!treesKnown || treeCols.count(g.srcCol) || g.srcCol != g.col))
              dependentCols.insert(g.srcCol);
          std::vector<TileGroup> after;
          for (auto &g : rest)
            (dependentCols.count(g.srcCol) ? after : batches.front().groups)
                .push_back(g);
          for (auto &b : batches)
            emitOne(b.groups);
          if (!after.empty())
            emitOne(after);
        };

        // Two-phase per-column chained emission. Config first, fully drained,
        // then the enable phase (enable-last is the load-bearing barrier by
        // default: enables are issued only after every config chain has
        // drained, i.e. its tail completion token has returned; arrival at the
        // tile is not awaited). Under merge-enable a proved configuration has
        // one phase: its enables were moved onto the tails of their columns'
        // config chains above and enableGroups is empty, so the second
        // emitPhase pushes nothing -- the core-start proof makes each core wait
        // on host-fed data issued after this epoch, which is what the barrier
        // guaranteed. Each phase pushes every column's next_bd chain, then
        // defers all completion syncs so the independent per-column shim MM2S
        // channels overlap. Peak live control BDs per column is the physical
        // tile count (<= 6, a shim + a memtile + <= 4 cores) by default; under
        // merge-enable a column's chain holds its config BDs plus its enable
        // BDs (measured worst case 10: 6 config + 4 enable BDs on a 4-core off
        // column, e.g. rung 18 `off`, rung 19 `dma_f4_off`, rung 20 `off`
        // `gemv_rope`). The allocator
        // (AIEAssignRuntimeSequenceBDIDs) remains the authoritative fail-loud
        // on real over-budget, counting ALL co-resident live BDs on the shim.
        emitPhase(configGroups,
                  /*tailEnables=*/true); // config first, fully drained
        // M0 probe (enable-waves): the enable phase in W drained waves of
        // consecutive columns, first-seen order; each wave's chains go through
        // emitSplit, so split-await (T4 probe) splits within a wave. A span
        // enable (one prefix chain) is left to emitPhase.
        if (clEnableWaves > 1 && !enableGroups.empty() &&
            llvm::none_of(enableGroups,
                          [](const TileGroup &g) { return g.xcolPrefix; })) {
          std::vector<int> cols;
          for (auto &g : enableGroups)
            if (!llvm::is_contained(cols, g.srcCol))
              cols.push_back(g.srcCol);
          size_t per = llvm::divideCeil(
              cols.size(), std::min<size_t>(clEnableWaves, cols.size()));
          for (size_t w = 0; w * per < cols.size(); ++w) {
            std::set<int> in(cols.begin() + w * per,
                             cols.begin() +
                                 std::min(cols.size(), (w + 1) * per));
            std::vector<TileGroup> wave;
            for (auto &g : enableGroups)
              if (in.count(g.srcCol))
                wave.push_back(g);
            emitSplit(wave, /*tailEnables=*/false);
          }
        } else {
          emitPhase(enableGroups,
                    /*tailEnables=*/false); // then enable (enable-last barrier)
        }

        // Trailing region = app-run ops interleaved with the teardown control-
        // packet run(s). Emit IN PROGRAM ORDER (like the serial path it
        // replaces): clone app ops verbatim; when a maximal run of teardown
        // control packets appears, deliver it in place as a parallel phase
        // (per-column chains, push-all/await-all) via the same buildGroups/
        // emitPhase used for config. Emitting in place (not hoisting to the
        // block end) preserves order w.r.t. any op that follows the teardown
        // (e.g. dma_free_task), so no clean-trailing assumption or guard is
        // needed. ddrOffset continues from the config/enable phases.
        for (Operation *o = runEnd; o;) {
          if (!isa<NpuControlPacketOp>(o)) {
            builder.clone(*o, mapping);
            o = o->getNextNode();
            continue;
          }
          Operation *end = o;
          while (isa_and_nonnull<NpuControlPacketOp>(end))
            end = end->getNextNode();
          std::vector<TileGroup> teardownGroups, teardownUnused;
          // teardownUnused is a throwaway: with splitAtEnable=false this
          // single-phase teardown never sets sawEnable, so the `enable`
          // output vector is never written.
          if (failed(buildGroups(o, end, /*splitAtEnable=*/false,
                                 teardownGroups, teardownUnused)))
            return signalPassFailure();
          emitPhase(teardownGroups, /*tailEnables=*/false);
          o = end;
        }
      }

      erased.push_back(f);
    }

    for (auto *e : erased)
      e->erase();
  }
};

std::unique_ptr<OperationPass<DeviceOp>>
AIEX::createAIECtrlPacketInferTilesPass() {
  return std::make_unique<AIECtrlPacketInferTilesPass>();
}
std::unique_ptr<OperationPass<DeviceOp>> AIEX::createAIECtrlPacketToDmaPass() {
  return std::make_unique<AIECtrlPacketToDmaPass>();
}
