//===- AIEGenerateColumnControlOverlay.cpp ----------------------*- C++ -*-===//
//
// Copyright (C) 2024 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "aie/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.h"
#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIE/Transforms/AIEPasses.h"
#include "aie/Dialect/AIE/Transforms/AIEPathFinder.h"

#include "mlir/IR/Attributes.h"
#include "mlir/Pass/Pass.h"

#include "llvm/ADT/DenseSet.h"
#include "llvm/ADT/SetVector.h"
#include "llvm/ADT/SmallSet.h"
#include "llvm/Support/MathExtras.h"

#include <map>
#include <set>
#include <utility>

namespace xilinx::AIE {
#define GEN_PASS_DEF_AIEGENERATECOLUMNCONTROLOVERLAY
#define GEN_PASS_DEF_AIEASSIGNTILECTRLIDS
#include "aie/Dialect/AIE/Transforms/AIEPasses.h.inc"
} // namespace xilinx::AIE

#define DEBUG_TYPE "aie-generate-column-control-overlay"

using namespace mlir;
using namespace xilinx;
using namespace xilinx::AIE;

// Delegate to AIETargetModel::getTileToControllerIdMap.
DenseMap<AIE::TileID, int>
getTileToControllerIdMap(bool clColumnWiseUniqueIDs,
                         const AIETargetModel &targetModel) {
  return targetModel.getTileToControllerIdMap(clColumnWiseUniqueIDs);
}

// AIE arch-specific row id to shim dma mm2s channel mapping. All shim mm2s
// channels were assumed to be available for control packet flow routing (i.e.
// not reserved by any aie.flow circuit-switched routing).
DenseMap<int, int> getRowToShimChanMap(const AIETargetModel &targetModel,
                                       WireBundle bundle) {
  DenseMap<int, int> rowMap;
  SmallVector<int>
      thresholdsToNextShimChannel; // a list of thresholds on the number of
                                   // control ports that the ith shim channel
                                   // could connect to, before advancing to
                                   // the next shim channel in round robin
  TileID shimTile = {0, 0};
  while (!targetModel.isShimNOCTile(shimTile.col, shimTile.row)) {
    shimTile.col++;
    if (shimTile.col == targetModel.columns()) {
      shimTile.col = 0;
      shimTile.row++;
    }
    assert(shimTile.col != targetModel.columns() ||
           shimTile.row != targetModel.rows());
  }

  int numShimChans = targetModel.getNumSourceShimMuxConnections(
      shimTile.col, shimTile.row, AIE::WireBundle::DMA);
  for (int i = 1; i < numShimChans + 1; i++)
    thresholdsToNextShimChannel.push_back(targetModel.rows() / numShimChans *
                                          i);

  if (bundle == WireBundle::DMA) { // Ctrl packets
    int shimChanIdx = 0;
    for (int r = 0; r < targetModel.rows(); r++) {
      if (r >= thresholdsToNextShimChannel[shimChanIdx])
        shimChanIdx++;
      rowMap[r] = shimChanIdx;
    }
  } else if (bundle == WireBundle::South) { // TCT
    for (int r = 0; r < targetModel.rows(); r++)
      rowMap[r] = 0;
  }

  return rowMap;
}

struct AIEAssignTileCtrlIDsPass
    : xilinx::AIE::impl::AIEAssignTileCtrlIDsBase<AIEAssignTileCtrlIDsPass> {
  void getDependentDialects(DialectRegistry &registry) const override {
    registry.insert<AIEDialect>();
  }
  void runOnOperation() override {
    DeviceOp device = getOperation();
    const auto &targetModel = device.getTargetModel();

    if (targetModel.getTargetArch() == AIEArch::AIE1)
      return; // Disable this pass for AIE1; AIE1 support NYI.

    // Collect all TileOps in columns occupied by the design.
    llvm::MapVector<AIE::TileID, AIE::TileOp> tiles;
    llvm::SmallSet<int, 1> occupiedCols;
    for (auto tile : device.getOps<AIE::TileOp>()) {
      int colIndex = tile.colIndex();
      int rowIndex = tile.rowIndex();
      tiles[{colIndex, rowIndex}] = tile;
      occupiedCols.insert(colIndex);
    }

    auto tileIDMap =
        getTileToControllerIdMap(clColumnWiseUniqueIDs, targetModel);
    for (int col : occupiedCols) {
      SmallVector<AIE::TileOp> tilesOnCol;
      for (auto &[tId, tOp] : tiles) {
        if (tId.col != col)
          continue;
        tilesOnCol.push_back(tOp);
      }

      for (auto tOp : tilesOnCol) {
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

struct AIEGenerateColumnControlOverlayPass
    : xilinx::AIE::impl::AIEGenerateColumnControlOverlayBase<
          AIEGenerateColumnControlOverlayPass> {
  void getDependentDialects(DialectRegistry &registry) const override {
    registry.insert<AIEDialect>();
    registry.insert<memref::MemRefDialect>();
  }

  // (col, MM2S chan) -> symbol name of the data aie.shim_dma_allocation that
  // already claims it, across every participating device in the module (not
  // just the device currently being processed). Rebuilt at the start of
  // every runOnOperation() call; see the comment where it's populated.
  std::map<std::pair<int, int>, StringRef> moduleDataAllocByColChan;

  // (col, MM2S chan) reserved by a circuit-switched aie.flow / aie.packet_flow
  // on ANY participating device. Control ingress must avoid these (a circuit
  // monopolizes the physical channel; it cannot time-share with control the
  // way a data shim_dma_allocation can). Built module-wide -- not per device --
  // so the standalone `@ctrl_pkt_overlay` device and every config device pick
  // the SAME channel for a controlled tile; a per-device scan would let a
  // config that carries the circuit relocate while a sibling that does not
  // keeps the mandated channel, so the resident overlay and config delivery
  // would target different channels and wedge. Rebuilt each runOnOperation().
  std::set<std::pair<int, int>> moduleCircuitOccupiedByColChan;

  // (col, row) of every tile that carries an aie.core PROGRAM on some
  // PARTICIPATING config device -- the REAL reconfiguration-with-content cores.
  // The overlay is a UNION that also pads a column with whole-array COVERAGE
  // tile clones (cloneMissingTiles) which have NO core: those are not
  // reconfigured by a given config and must NOT be folded into the column
  // multicast group (else the group's dest set over-delivers config content to
  // idle coverage cores AND the downstream dedup finds nothing common on the
  // shared id -- a coverage member contributes zero packets, so the "present on
  // ALL members" offset key fails and dedup no-ops). The column multicast
  // group for a column is therefore {that column's control tiles} INTERSECT
  // this set; a core-row tile absent from it stays a single-dest identity
  // route. Built module-wide (union across participating devices, whose own
  // cores are still present at this pass stage -- cloneMissingTiles clones only
  // TileOps, never their cores) so every device (incl. the standalone
  // @ctrl_pkt_overlay skeleton, which holds only clones) folds the SAME set of
  // real cores. Rebuilt each runOnOperation().
  std::set<std::pair<int, int>> moduleCoreTiles;

  // multicast=xroute|array (experimental East/West feasibility): the lowest
  // column holding a real reconfiguration core sources the control of EVERY
  // real core (moduleCoreTiles), so each core outside it is reached by an
  // East/West control route from that column's shim. Controller ids repeat per
  // column (column-wise-unique), so a cross-sourced core would share its
  // routing id with the source column's tile in the same row. Each takes its
  // GLOBALLY-unique id instead -- the target model's per-column set, chosen so
  // that ids sharing a route stay coverable by few mask/value rules (a
  // switchbox slave port has four). Ids picked by value alone scatter across
  // bit patterns: one column-1 pair (25, 28) took a rule each on column 0's
  // trunk and overflowed a slave port once a multicast id joined them. The id
  // must be unused by every tile's column-wise id and every packet_flow in
  // every participating device; a core outside the globally-unique table, or
  // a collision, fails loud. Planned once per module so every device (and the
  // standalone overlay) stamps the same ids. Rebuilt each runOnOperation().
  int xrouteSrcCol = -1;
  std::map<std::pair<int, int>, int> xrouteIds;

  // multicast=span (experimental): the multicast groups, each a source column
  // and the member columns whose real cores join its multicast, and the real
  // cores that join a group sourced in ANOTHER column. Unlike xroute/array, a
  // member keeps its native id and its residual flow on its own column's
  // trunk; only the multicast flow crosses columns. Without span-groups there
  // is one group of every core column; with it, one group per column range,
  // sourced at its lowest column. spanGroupOfCol maps a member column to its
  // group. Rebuilt each runOnOperation().
  struct SpanGroup {
    int src;
    std::set<int> cols;
  };
  SmallVector<SpanGroup> spanGroups;
  llvm::DenseMap<int, int> spanGroupOfCol;
  std::set<std::pair<int, int>> spanMembers;

  // span-groups "a-b/c/..." -> ranges in the order given. Returns the first
  // token that is not `a` or `a-b` (decimal), or "" when every token parses.
  static std::string parseSpanGroups(StringRef s,
                                     SmallVector<std::pair<int, int>> &out) {
    SmallVector<StringRef> toks;
    s.split(toks, '/');
    for (StringRef tok : toks) {
      auto [a, b] = tok.split('-');
      bool ranged = tok.contains('-');
      int lo, hi;
      if (a.empty() || a.getAsInteger(10, lo) ||
          (ranged && (b.empty() || b.getAsInteger(10, hi))))
        return tok.str();
      out.push_back({lo, ranged ? hi : lo});
    }
    return "";
  }

  // Canonical span-groups string: groups sorted by lowest column, a single
  // column written `a`.
  static std::string canonicalSpanGroups(SmallVector<std::pair<int, int>> r) {
    llvm::sort(r);
    std::string out;
    for (auto [a, b] : r) {
      if (!out.empty())
        out += "/";
      out += std::to_string(a);
      if (b != a)
        out += "-" + std::to_string(b);
    }
    return out;
  }

  LogicalResult planXroute(ArrayRef<DeviceOp> participating) {
    xrouteSrcCol = -1;
    xrouteIds.clear();
    if (moduleCoreTiles.empty())
      return success();
    xrouteSrcCol = moduleCoreTiles.begin()->first; // ordered by (col, row)
    DeviceOp first = participating.front();
    const auto &tm = first.getTargetModel();
    llvm::SmallSet<int, 32> used;
    for (auto &[tid, id] : getTileToControllerIdMap(true, tm))
      used.insert(id);
    for (auto dev : participating)
      dev.walk([&](AIE::PacketFlowOp f) { used.insert(f.IDInt()); });
    for (auto &ct : moduleCoreTiles) {
      if (ct.first == xrouteSrcCol)
        continue;
      std::optional<int> id =
          tm.getGloballyUniqueControllerId({ct.first, ct.second});
      if (!id || used.count(*id))
        return first->emitOpError("multicast=")
               << clMulticast << ": core (" << ct.first << ", " << ct.second
               << ") has no globally-unique controller id free of the "
                  "column-wise ids and packet flows";
      xrouteIds[ct] = *id;
      used.insert(*id);
    }
    return success();
  }

  void runOnOperation() override {
    ModuleOp module = getOperation();
    OpBuilder builder(module.getContext());

    if (clMulticast != "off" && clMulticast != "column" &&
        clMulticast != "xroute" && clMulticast != "array" &&
        clMulticast != "span") {
      module.emitError("aie-generate-column-control-overlay: unknown multicast "
                       "mode '")
          << clMulticast
          << "' (expected 'off', 'column', 'xroute', 'array' or 'span')";
      return signalPassFailure();
    }
    if (clSpanSrcCol < -1) {
      module.emitError("aie-generate-column-control-overlay: span-src-col ")
          << (int)clSpanSrcCol << " is not a column of the device";
      return signalPassFailure();
    }
    if (clSpanSrcCol >= 0 && clMulticast != "span") {
      module.emitError("aie-generate-column-control-overlay: span-src-col "
                       "requires multicast=span");
      return signalPassFailure();
    }
    // span-groups: parse and check what needs no device here; the column,
    // overlap and core-count checks follow once the real cores are known.
    SmallVector<std::pair<int, int>> spanRanges;
    std::string spanGroupsStr;
    auto spanGroupsError = [&]() {
      return module.emitError(
                 "aie-generate-column-control-overlay: span-groups '")
             << spanGroupsStr << "': ";
    };
    if (!clSpanGroups.empty()) {
      std::string bad = parseSpanGroups(clSpanGroups, spanRanges);
      spanGroupsStr = bad.empty() ? canonicalSpanGroups(spanRanges)
                                  : clSpanGroups.getValue();
      if (clMulticast != "span") {
        spanGroupsError() << "span-groups requires multicast=span";
        return signalPassFailure();
      }
      if (clSpanSrcCol >= 0) {
        spanGroupsError() << "span-groups and span-src-col are exclusive";
        return signalPassFailure();
      }
      if (!bad.empty()) {
        spanGroupsError() << "span-groups: malformed group '" << bad << "'";
        return signalPassFailure();
      }
      for (auto [a, b] : spanRanges)
        if (a > b) {
          spanGroupsError()
              << "span-groups: range " << a << "-" << b << " is reversed";
          return signalPassFailure();
        }
    }

    // Gather source devices in module order. Skip a previously-generated
    // overlay device so the pass is idempotent on its own output.
    SmallVector<DeviceOp> sourceDevices;
    for (auto dev : module.getOps<DeviceOp>()) {
      if (dev.getSymName() == "ctrl_pkt_overlay")
        continue;
      sourceDevices.push_back(dev);
    }

    // Devices that receive the overlay: those that have not opted out via
    // `needs_ctrl_pkt_overlay = false`.
    SmallVector<DeviceOp> participating;
    for (auto dev : sourceDevices) {
      if (deviceOptedOut(dev)) {
        if (clEmitStandaloneOverlay) {
          dev->setAttr(kHasCtrlPktOverlayAttr, builder.getBoolAttr(false));
        }
        continue;
      }
      participating.push_back(dev);
    }

    // Module-wide index of shim MM2S channels already claimed by a design's
    // own data aie.shim_dma_allocation, keyed by (col, chan). A baked multi-
    // config overlay module (aiecc's unionConfigDesigns, used by
    // --reconfig-method) keeps the control-issuing host device (no
    // tiles yet at this point in the pipeline) separate from each per-config
    // data-plane device; a later pass hoists each config's data allocation
    // into the host device so its own dma_memcpy_nd's `metadata` resolves,
    // but that hoist runs AFTER this pass. So a per-device SSA scan alone
    // (getAvailableShimChans) cannot see a sibling device's claim on the
    // physical shim channel it's about to route control onto. Built ONCE,
    // here, from the ORIGINAL participating devices before any device is
    // touched, so freshly-created ctrlpkt_... allocations never pollute it.
    moduleDataAllocByColChan.clear();
    for (auto dev : participating)
      for (auto allocOp : dev.getOps<AIE::ShimDMAAllocationOp>())
        if (allocOp.getChannelDir() == AIE::DMAChannelDir::MM2S)
          moduleDataAllocByColChan[{allocOp.getTileOp().colIndex(),
                                    (int)allocOp.getChannelIndex()}] =
              allocOp.getSymName();

    // Module-wide index of shim MM2S channels reserved by circuit-switched
    // routing, unioned across all participating devices (see the member's
    // comment for why module-wide). A channel is circuit-occupied iff a
    // circuit aie.flow reserves it, regardless of a co-emitted data
    // aie.shim_dma_allocation (a circuit objectFifo shim input emits both;
    // the alloc must not mask the circuit reservation, else control lands on
    // a circuit-mode slave port -- invalid, single SlvPktEn bit).
    moduleCircuitOccupiedByColChan.clear();
    for (auto dev : participating) {
      const auto &tm = dev.getTargetModel();
      for (auto tile : dev.getOps<AIE::TileOp>()) {
        if (!tm.isShimNOCTile(tile.colIndex(), tile.rowIndex()))
          continue;
        auto avail = getAvailableShimChans(dev, tile, WireBundle::DMA,
                                           /*isShimMM2S=*/true);
        int numChans = tm.getNumSourceShimMuxConnections(
            tile.colIndex(), tile.rowIndex(), WireBundle::DMA);
        for (int c = 0; c < numChans; c++) {
          bool circuit = avail.occupiedByCircuit.count(c) > 0;
          if (circuit)
            moduleCircuitOccupiedByColChan.insert({tile.colIndex(), c});
        }
      }
    }

    // Module-wide set of (col, row) tiles that carry an aie.core PROGRAM on
    // some participating config device -- the real reconfiguration cores,
    // distinct from whole-array coverage tile clones (which have no core). The
    // column multicast fold intersects a column's control tiles with this
    // set so the multicast net covers only the tiles actually reconfigured (see
    // the member's comment). Built here, before any device is touched;
    // cloneMissing- Tiles never adds a core, so the union stays the real cores.
    moduleCoreTiles.clear();
    for (auto dev : participating)
      for (auto coreOp : dev.getOps<AIE::CoreOp>())
        moduleCoreTiles.insert(
            {coreOp.getTileOp().colIndex(), coreOp.getTileOp().rowIndex()});

    if ((clMulticast == "xroute" || clMulticast == "array") &&
        failed(planXroute(participating)))
      return signalPassFailure();

    // multicast=span: without span-groups, the source column's shim
    // (span-src-col, by default the lowest core column) sources ONE multicast
    // to every real core. With span-groups, each column range is a group of
    // the real cores in its columns, sourced at its lowest column; cores in no
    // group get per-tile delivery. Either way each core keeps its residual on
    // its own column's trunk.
    spanGroups.clear();
    spanGroupOfCol.clear();
    spanMembers.clear();
    if (!clSpanGroups.empty() && !participating.empty()) {
      int columns = participating.front().getTargetModel().columns();
      for (auto [a, b] : spanRanges)
        if (b >= columns) {
          spanGroupsError() << "span-groups: column " << (a >= columns ? a : b)
                            << " is not a column of the device";
          return signalPassFailure();
        }
      SmallVector<std::pair<int, int>> sorted(spanRanges);
      llvm::sort(sorted);
      for (size_t i = 1; i < sorted.size(); i++)
        if (sorted[i].first <= sorted[i - 1].second) {
          spanGroupsError()
              << "span-groups: groups overlap at column " << sorted[i].first;
          return signalPassFailure();
        }
      for (auto [a, b] : sorted) {
        int lo = a, hi = b;
        int cores = llvm::count_if(moduleCoreTiles, [&](auto &ct) {
          return ct.first >= lo && ct.first <= hi;
        });
        if (cores < 2) {
          std::string g = canonicalSpanGroups({{a, b}});
          spanGroupsError()
              << "span-groups: group " << g << " has " << cores << " real core"
              << (cores == 1 ? "" : "s") << "; omit column"
              << (a == b ? " " : "s ") << g << " for per-tile delivery";
          return signalPassFailure();
        }
        SpanGroup grp{a, {}};
        for (int c = a; c <= b; c++)
          grp.cols.insert(c);
        spanGroups.push_back(grp);
      }
    } else if (clMulticast == "span" && !moduleCoreTiles.empty()) {
      int src = clSpanSrcCol >= 0 ? (int)clSpanSrcCol
                                  : moduleCoreTiles.begin()->first;
      if (src >= participating.front().getTargetModel().columns()) {
        module.emitError("aie-generate-column-control-overlay: span-src-col ")
            << src << " is not a column of the device";
        return signalPassFailure();
      }
      SpanGroup grp{src, {}};
      for (auto &ct : moduleCoreTiles)
        grp.cols.insert(ct.first);
      spanGroups.push_back(grp);
    }
    for (auto [i, g] : llvm::enumerate(spanGroups)) {
      for (int c : g.cols)
        spanGroupOfCol[c] = i;
      for (auto &ct : moduleCoreTiles)
        if (g.cols.count(ct.first) && ct.first != g.src)
          spanMembers.insert(ct);
    }

    // A standalone `@ctrl_pkt_overlay` device references a single overlay
    // shape, so every participating device must expose the same set of tiles
    // for that shape to be identical across them.
    if (clEmitStandaloneOverlay)
      shareTilesAcrossDevices(participating);

    // Apply the overlay in-place to participating devices.
    for (auto dev : participating) {
      if (failed(applyOverlayToDevice(dev)))
        return signalPassFailure();
      if (clEmitStandaloneOverlay)
        dev->setAttr(kHasCtrlPktOverlayAttr, builder.getBoolAttr(true));
      if (!clSpanGroups.empty())
        dev->setAttr(kCtrlPktSpanGroupsAttr,
                     builder.getStringAttr(spanGroupsStr));
    }

    // Emit standalone `@ctrl_pkt_overlay` device.
    if (clEmitStandaloneOverlay) {
      if (failed(createOverlayDevice(module, builder, participating))) {
        return signalPassFailure();
      }
      if (!clSpanGroups.empty())
        if (auto overlay = module.lookupSymbol<DeviceOp>("ctrl_pkt_overlay"))
          overlay->setAttr(kCtrlPktSpanGroupsAttr,
                           builder.getStringAttr(spanGroupsStr));
    }
  }

  // Collect the union of tiles across `devices`, recording one prototype
  // TileOp per tile so its attributes can be copied when the tile is cloned.
  static void
  collectTileUnion(ArrayRef<DeviceOp> devices,
                   llvm::SmallSetVector<AIE::TileID, 8> &unionTiles,
                   llvm::DenseMap<AIE::TileID, AIE::TileOp> &prototypeTile) {
    for (auto dev : devices)
      for (auto tOp : dev.getOps<AIE::TileOp>()) {
        AIE::TileID id{tOp.colIndex(), tOp.rowIndex()};
        unionTiles.insert(id);
        if (!prototypeTile.contains(id))
          prototypeTile[id] = tOp;
      }
  }

  // Clone every tile in `unionTiles` not already present in `device`, copying
  // the prototype's attributes so downstream passes that compare attribute
  // dictionaries (e.g. AIEMaterializeRuntimeSequences) match.
  static void cloneMissingTiles(
      DeviceOp device, const llvm::SmallSetVector<AIE::TileID, 8> &unionTiles,
      const llvm::DenseMap<AIE::TileID, AIE::TileOp> &prototypeTile) {
    llvm::SmallSet<AIE::TileID, 8> existing;
    for (auto tOp : device.getOps<AIE::TileOp>())
      existing.insert({tOp.colIndex(), tOp.rowIndex()});
    OpBuilder b = OpBuilder::atBlockBegin(device.getBody());
    for (auto id : unionTiles) {
      if (existing.contains(id))
        continue;
      b.clone(*prototypeTile.lookup(id).getOperation());
    }
  }

  // Give every device in `devices` the union of their tiles, so an overlay
  // routed onto any of them has the same shape (routes, shim_dma_allocations).
  static void shareTilesAcrossDevices(ArrayRef<DeviceOp> devices) {
    llvm::SmallSetVector<AIE::TileID, 8> unionTiles;
    llvm::DenseMap<AIE::TileID, AIE::TileOp> prototypeTile;
    collectTileUnion(devices, unionTiles, prototypeTile);
    for (auto dev : devices)
      cloneMissingTiles(dev, unionTiles, prototypeTile);
  }

  // Emit a standalone `@ctrl_pkt_overlay` device holding only the overlay and
  // the union of tiles it references. Downstream consumers compile it on its
  // own to ship a reconfigure-only PDI.
  LogicalResult createOverlayDevice(ModuleOp module, OpBuilder &builder,
                                    ArrayRef<DeviceOp> participating) {
    if (participating.empty())
      return success();

    // All participating devices must share the same target.
    DeviceOp firstDev = participating.front();
    auto refDevice = firstDev.getDevice();
    for (auto dev : llvm::drop_begin(participating)) {
      if (dev.getDevice() != refDevice) {
        return dev->emitOpError(
            "cannot generate a single standalone ctrl_pkt_overlay device: "
            "participating devices have mismatched target architectures.");
      }
    }

    if (module.lookupSymbol("ctrl_pkt_overlay")) {
      return module.emitOpError(
          "a symbol named `ctrl_pkt_overlay` already exists in the module; "
          "cannot create a standalone ctrl_pkt_overlay device.");
    }

    builder.setInsertionPointToEnd(module.getBody());
    Location loc = firstDev.getLoc();
    auto overlayDevice = AIE::DeviceOp::create(
        builder, loc, refDevice, builder.getStringAttr("ctrl_pkt_overlay"));
    overlayDevice.getRegion().emplaceBlock();
    builder.setInsertionPointToEnd(&overlayDevice.getRegion().front());
    AIE::EndOp::create(builder, loc);

    // Populate the overlay device with the union of tiles referenced across
    // participating devices, then route the overlay onto it.
    llvm::SmallSetVector<AIE::TileID, 8> unionTiles;
    llvm::DenseMap<AIE::TileID, AIE::TileOp> prototypeTile;
    collectTileUnion(participating, unionTiles, prototypeTile);
    cloneMissingTiles(overlayDevice, unionTiles, prototypeTile);

    // allowCrossDeviceDataShare=false: this standalone device is a bare
    // routing skeleton -- createOverlayDevice only clones TILES from
    // `participating` (see cloneMissingTiles), never their data
    // aie.shim_dma_allocations, so it can never locally carry the shared
    // symbol moduleDataAllocByColChan would point it at. It is also the
    // device baked as `main:init`'s resident PDI, which -- unlike the
    // control-issuing host device that later gets a config's data allocation
    // hoisted into it -- needs its OWN dedicated ctrlpkt_... allocation to
    // correctly bring up the shim DMA queue for a channel it routes control
    // over, even when that same physical channel is shared with data
    // elsewhere in the module.
    if (failed(applyOverlayToDevice(overlayDevice,
                                    /*allowCrossDeviceDataShare=*/false)))
      return failure();

    overlayDevice->setAttr(kHasCtrlPktOverlayAttr, builder.getBoolAttr(true));
    return success();
  }

  // Apply the column-control overlay to `device` in place. Returns failure on
  // a routing conflict. `allowCrossDeviceDataShare` gates whether a shim
  // channel already claimed by a data aie.shim_dma_allocation on a SIBLING
  // device (moduleDataAllocByColChan) may be shared with control on THIS
  // device; false for the standalone `@ctrl_pkt_overlay` device (see its call
  // site in createOverlayDevice).
  LogicalResult applyOverlayToDevice(DeviceOp device,
                                     bool allowCrossDeviceDataShare = true) {
    const auto &targetModel = device.getTargetModel();
    OpBuilder builder = OpBuilder::atBlockTerminator(device.getBody());

    if (targetModel.getTargetArch() == AIEArch::AIE1)
      return success(); // Disable this pass for AIE1; AIE1 support NYI.

    // Idempotency: a device may already carry this overlay when the pass is
    // applied a second time -- the reconfigure flow pre-applies the overlay
    // with `aie-opt -aie-generate-column-control-overlay` and then runs aiecc,
    // whose input pipeline runs this pass again
    // (test/npu-xrt/ctrl_packet_reconfig, test/aiecc/cpp_ctrlpkt). Re-applying
    // would double the control flows and, for a whole-array column with no data
    // allocation to share, hit the channel-already-reserved check below. A
    // control route to a tile's TileControl port is unique to this overlay (no
    // other pass emits one before it), so its presence marks an
    // already-overlaid device: skip re-applying.
    for (auto pktFlow : device.getOps<AIE::PacketFlowOp>())
      for (auto destOp : pktFlow.getOps<AIE::PacketDestOp>())
        if (destOp.getBundle() == WireBundle::TileControl)
          return success();

    // Collect existing TileOps
    llvm::MapVector<AIE::TileID, AIE::TileOp> tiles;
    for (auto tile : device.getOps<AIE::TileOp>())
      tiles[{tile.colIndex(), tile.rowIndex()}] = tile;
    if (tiles.empty())
      return success();

    // Both widenings below are scoped to the control-packet configuration path
    // (`route-shim-to-tile-ctrl`); do not add tile declarations if the control
    // overlay was not requested, as to not congest routing needlessly.
    SmallVector<int> colsToCover;
    if (clRouteShimDmaToTileCTRL && clWholeArrayControlCoverage) {
      // Whole-array column coverage: cover every physical column of the device,
      // not just the occupied bounding box. The pathfinder routes config data
      // flows AFTER this pass runs, and it spills relay switchboxes into
      // columns outside the occupied span as a congestion detour (e.g. a
      // col0-only design whose vertical spine is full relays a flow out through
      // col1 and back). Those relays are reconfigured by control packets, so
      // they need a control route + a shim DMA allocation + a controller_id;
      // so every physical column must be covered, not just the occupied
      // bounding box (the pathfinder can spill a relay into an unoccupied
      // column). This is the column analogue of the
      // whole-array ROW coverage below. A design that never routes into a
      // column simply leaves its overlay control routes idle. On npu2 every
      // column's row-0 tile is a ShimNOC tile, so each covered column can host
      // control ingress.
      for (int col = 0; col < targetModel.columns(); col++)
        colsToCover.push_back(col);
    } else {
      // Occupied-column coverage. The default path for a non-control build;
      // also the whole-array-control-coverage=false ablation arm, which
      // reproduces the relay-spill no-route when data detours into an uncovered
      // column.
      for (auto &[tId, tOp] : tiles)
        if (!llvm::is_contained(colsToCover, tId.col))
          colsToCover.push_back(tId.col);
      // multicast=span: a group's source column issues its multicast even
      // when it declares no tile of its own.
      for (auto &g : spanGroups)
        if (!llvm::is_contained(colsToCover, g.src))
          colsToCover.push_back(g.src);
      // Columns the router configures outside the occupied ones (aiecc's tight
      // coverage finds them in the routed result and passes them back).
      if (clRouteShimDmaToTileCTRL)
        for (int col : clCoverColumns)
          if (col >= 0 && col < targetModel.columns() &&
              !llvm::is_contained(colsToCover, col))
            colsToCover.push_back(col);
      // Columns in ascending order, as whole-array coverage walks them: a
      // column-multicast spare id is the best id still free when its column is
      // processed, so the order fixes which column gets which spare, and every
      // device of the module must agree with the resident overlay on it.
      llvm::sort(colsToCover);
    }

    auto tileIDMap = getTileToControllerIdMap(true, targetModel);
    for (int col : colsToCover) {
      builder.setInsertionPointToStart(device.getBody());
      AIE::TileOp shimTile = TileOp::getOrCreate(builder, device, col, 0);
      if (clRouteShimDmaToTileCTRL)
        tiles[{col, 0}] = shimTile;

      if (clRouteShimCTRLToTCT == "all-tiles" ||
          clRouteShimCTRLToTCT == "shim-only") {
        // Get all tile ops on column col
        SmallVector<AIE::TileOp> tilesOnCol;
        for (auto &[tId, tOp] : tiles) {
          if (tId.col != col)
            continue;
          if (clRouteShimCTRLToTCT == "shim-only" && !tOp.isShimNOCorPLTile())
            continue;
          tilesOnCol.push_back(tOp);
        }

        if (failed(generatePacketFlowsForControl(
                builder, device, shimTile, AIE::WireBundle::South, tilesOnCol,
                AIE::WireBundle::TileControl, 0, tileIDMap, false,
                allowCrossDeviceDataShare)))
          return failure();
      }
      if (clRouteShimDmaToTileCTRL) {
        // Cover every row up to the tallest occupied row, not just the rows the
        // design declared in this column. Pathfinding routes data flows THROUGH
        // shim-input and pass-through columns, spilling relay switchboxes into
        // their upper rows; those relays are reconfigured by control packets,
        // so they need control routes and controller_ids too. Covering only a
        // column's declared rows left a shim-input column (declared shim at row
        // 0), so every physical row must be covered, not just a column's
        // declared rows.
        //
        // The cap is the full physical height (rows()-1), not the tallest
        // occupied row: the router graph spans all physical rows, so a relay
        // CAN in principle land above the occupied span (an asymmetry with the
        // whole-array COLUMN coverage above), and control for a column now
        // rides a single consolidated packet channel (one shim MM2S trunk
        // per column, not one channel per covered row), so covering more
        // rows no longer claims additional shim DMA channels, so broadening
        // to full height is safe.
        int maxRow = device.getTargetModel().rows() - 1;
        SmallVector<AIE::TileOp> tilesOnCol;
        for (int row = 0; row <= maxRow; row++) {
          // multicast=xroute|array: a cross-sourced core is delivered from the
          // source column's shim below, not from its own column's.
          if (xrouteIds.count({col, row}))
            continue;
          auto tOp = TileOp::getOrCreate(builder, device, col, row);
          tilesOnCol.push_back(tOp);
        }
        // multicast=xroute|array: the source column's delivery leg also carries
        // every cross-sourced core, each on its planned fresh controller id
        // (read back as the flow id by generatePacketFlowsForControl, and by
        // the later id-assignment and lowering passes, which keep an existing
        // controller_id) and stamped with the column whose shim issues it.
        // multicast=span: a group's source column's leg also names every
        // other member column's real core, as a multicast-only member
        // (groupControlTiles).
        for (auto &g : spanGroups)
          if (col == g.src)
            for (auto &ct : spanMembers)
              if (g.cols.count(ct.first))
                tilesOnCol.push_back(
                    TileOp::getOrCreate(builder, device, ct.first, ct.second));
        if (col == xrouteSrcCol)
          for (auto &[ct, id] : xrouteIds) {
            auto tOp =
                TileOp::getOrCreate(builder, device, ct.first, ct.second);
            tOp->setAttr("controller_id",
                         AIE::PacketInfoAttr::get(builder.getContext(),
                                                  /*pkt_type=*/0, id));
            tOp->setAttr(kCtrlPktSrcColAttr,
                         builder.getI32IntegerAttr(xrouteSrcCol));
            tilesOnCol.push_back(tOp);
          }

        if (failed(generatePacketFlowsForControl(
                builder, device, shimTile, AIE::WireBundle::DMA, tilesOnCol,
                AIE::WireBundle::TileControl, 0, tileIDMap, true,
                allowCrossDeviceDataShare)))
          return failure();
      }
    }
    return success();
  }

  // Return true when the user has explicitly disabled overlay generation for
  // this device via `needs_ctrl_pkt_overlay = false`.
  static bool deviceOptedOut(DeviceOp device) {
    auto attr = device->getAttrOfType<BoolAttr>("needs_ctrl_pkt_overlay");
    return attr && !attr.getValue();
  }

  // Looped-dest form: one aie.packet_flow with one aie.packet_source and a
  // loop of aie.packet_dest, one per tile in `dests` (all sharing destBundle /
  // destChannel). Mirrors AIEObjectFifoAllocate.cpp lowerPacketFlow (one
  // source, loop of dests). A single-element `dests` reproduces the prior
  // single-dest emission byte for byte; grouping multiple dests is the
  // multicast case (Task 4).
  AIE::PacketFlowOp
  createPacketFlowOp(OpBuilder &builder, Location loc, int &flowID,
                     Value source, xilinx::AIE::WireBundle sourceBundle,
                     uint32_t sourceChannel, ArrayRef<Value> dests,
                     xilinx::AIE::WireBundle destBundle, uint32_t destChannel,
                     mlir::BoolAttr keep_pkt_header = nullptr,
                     mlir::BoolAttr ctrl_pkt_flow = nullptr) {
    OpBuilder::InsertionGuard guard(builder);

    AIE::PacketFlowOp pktFlow = AIE::PacketFlowOp::create(
        builder, loc, flowID++, keep_pkt_header, ctrl_pkt_flow);
    Region &r_pktFlow = pktFlow.getPorts();
    Block *b_pktFlow = builder.createBlock(&r_pktFlow);
    builder.setInsertionPointToStart(b_pktFlow);
    AIE::PacketSourceOp::create(builder, loc, source, sourceBundle,
                                sourceChannel);
    for (Value dest : dests)
      AIE::PacketDestOp::create(builder, loc, dest, destBundle, destChannel);
    AIE::EndOp::create(builder, loc);
    return pktFlow;
  }

  // Single-dest form: delegates to the looped-dest variant with a one-element
  // dest list. Keeps existing callers unchanged.
  AIE::PacketFlowOp createPacketFlowOp(OpBuilder &builder, Location loc,
                                       int &flowID, Value source,
                                       xilinx::AIE::WireBundle sourceBundle,
                                       uint32_t sourceChannel, Value dest,
                                       xilinx::AIE::WireBundle destBundle,
                                       uint32_t destChannel,
                                       mlir::BoolAttr keep_pkt_header = nullptr,
                                       mlir::BoolAttr ctrl_pkt_flow = nullptr) {
    Value destList[] = {dest};
    return createPacketFlowOp(builder, loc, flowID, source, sourceBundle,
                              sourceChannel, ArrayRef<Value>(destList),
                              destBundle, destChannel, keep_pkt_header,
                              ctrl_pkt_flow);
  }

  // Result of a shim-channel occupancy scan: `availableShimChans` lists
  // channels free of any circuit-switched aie.flow or aie.packet_flow (these
  // remain hard-reserved -- sharing is not sound for them); `occupiedByData`
  // maps a channel already claimed by an existing aie.shim_dma_allocation
  // (typically a design's own data DMA) to that allocation's symbol, so
  // control-packet routing can reuse it instead of double-booking the
  // physical channel; `occupiedByCircuit` lists channels reserved by a
  // circuit-switched aie.flow specifically. A circuit objectFifo shim input
  // emits BOTH an aie.flow and an aie.shim_dma_allocation on the same
  // channel, so a channel can appear in both `occupiedByData` and
  // `occupiedByCircuit` -- the circuit reservation must not be masked by the
  // co-present data alloc, else control would land on a circuit-mode slave
  // port (invalid, single SlvPktEn bit).
  struct ShimChanAvailability {
    SmallVector<int> availableShimChans;
    DenseMap<int, StringRef> occupiedByData;
    DenseSet<int> occupiedByCircuit;
  };

  // Scan `shimTile`'s existing users to determine, per shim channel in
  // `shimWireBundle`/`isShimMM2S` direction, whether it is free, reserved by
  // a circuit-switched aie.flow or aie.packet_flow, or already claimed by an
  // aie.shim_dma_allocation that control packets may share.
  ShimChanAvailability getAvailableShimChans(DeviceOp device, TileOp shimTile,
                                             WireBundle shimWireBundle,
                                             bool isShimMM2S) {
    ShimChanAvailability result;
    DenseMap<int, Operation *> reservedChanUsers;
    const auto &targetModel = device.getTargetModel();
    AIE::DMAChannelDir wantDir =
        isShimMM2S ? AIE::DMAChannelDir::MM2S : AIE::DMAChannelDir::S2MM;

    for (auto *user : shimTile.getResult().getUsers()) {
      if (auto fOp = dyn_cast<AIE::FlowOp>(user)) {
        if (isShimMM2S && fOp.getSource() == shimTile &&
            fOp.getSourceBundle() == shimWireBundle) {
          reservedChanUsers[fOp.getSourceChannel()] = fOp;
          result.occupiedByCircuit.insert(fOp.getSourceChannel());
        } else if (!isShimMM2S && fOp.getDest() == shimTile &&
                   fOp.getDestBundle() == shimWireBundle) {
          reservedChanUsers[fOp.getDestChannel()] = fOp;
          result.occupiedByCircuit.insert(fOp.getDestChannel());
        }
      } else if (auto srcOp = dyn_cast<AIE::PacketSourceOp>(user)) {
        if (isShimMM2S && srcOp.getBundle() == shimWireBundle)
          reservedChanUsers[srcOp.channelIndex()] = srcOp;
      } else if (auto destOp = dyn_cast<AIE::PacketDestOp>(user)) {
        if (!isShimMM2S && destOp.getBundle() == shimWireBundle)
          reservedChanUsers[destOp.channelIndex()] = destOp;
      } else if (auto allocOp = dyn_cast<AIE::ShimDMAAllocationOp>(user)) {
        if (allocOp.getChannelDir() == wantDir)
          result.occupiedByData[(int)allocOp.getChannelIndex()] =
              allocOp.getSymName();
      } else if (auto muxOp = dyn_cast<AIE::ShimMuxOp>(user)) {
        // A hand-written aie.shim_mux (raw manual routing, with no
        // aie.shim_dma_allocation / aie.flow / aie.packet_flow to declare its
        // shim channel) hard-reserves that channel: it is a circuit route
        // control packets cannot time-share, so it must not be shared like a
        // data allocation. A connect<DMA : c, North : x> occupies MM2S chan c;
        // a connect<North : x, DMA : c> occupies S2MM chan c. The pathfinder
        // creates its own shim_mux ops only after this pass, so every shim_mux
        // present here is a design's own manual routing.
        for (auto connectOp : muxOp.getOps<AIE::ConnectOp>()) {
          if (isShimMM2S && connectOp.getSourceBundle() == shimWireBundle) {
            reservedChanUsers[connectOp.sourceIndex()] = muxOp;
            result.occupiedByCircuit.insert(connectOp.sourceIndex());
          } else if (!isShimMM2S &&
                     connectOp.getDestBundle() == shimWireBundle) {
            reservedChanUsers[connectOp.destIndex()] = muxOp;
            result.occupiedByCircuit.insert(connectOp.destIndex());
          }
        }
      }
    }
    int numShimChans = 0;
    if (isShimMM2S)
      numShimChans = targetModel.getNumSourceShimMuxConnections(
          shimTile.colIndex(), shimTile.rowIndex(), shimWireBundle);
    else
      numShimChans = targetModel.getNumDestShimMuxConnections(
          shimTile.colIndex(), shimTile.rowIndex(), shimWireBundle);
    for (int i = 0; i < numShimChans; i++) {
      if (!reservedChanUsers.count(i))
        result.availableShimChans.push_back(i);
    }

    return result;
  }

  // Choose ONE shim MM2S channel to carry a whole column's control. One packet
  // channel suffices (MAX_PACKET_STREAM_CAPACITY=32 >> rows/col).
  // Least-disturbing: prefer a channel with no design data alloc; else the
  // lowest channel not held by a circuit flow. Returns -1 only when every
  // channel is circuit-occupied.
  int chooseCtrlShimChan(const AIETargetModel &tm, WireBundle shimWireBundle,
                         TileOp shimTile) {
    int col = shimTile.colIndex();
    int numChans = tm.getNumSourceShimMuxConnections(col, shimTile.rowIndex(),
                                                     shimWireBundle);
    // Prefer a fully-free channel (no circuit AND no data alloc).
    for (int c = 0; c < numChans; c++)
      if (!moduleCircuitOccupiedByColChan.count({col, c}) &&
          !moduleDataAllocByColChan.count({col, c}))
        return c;
    // Else the lowest channel not held by a circuit flow (may share a data
    // alloc).
    for (int c = 0; c < numChans; c++)
      if (!moduleCircuitOccupiedByColChan.count({col, c}))
        return c;
    return -1;
  }

  // Partition the column's control tiles into multicast groups: every tile in
  // a group shares one control packet flow (one source, looped dests).
  //
  // Default (`multicast=off`) is the identity grouping -- one tile per
  // group -- so each group lowers to a single-dest flow, byte-identical to the
  // per-tile emission.
  //
  // `multicast=column` folds a column's REAL reconfiguration cores
  // (core-row tiles that carry an aie.core program on some participating config
  // device -- NOT whole-array coverage tile clones, which have no core) into
  // ONE group, so the delivery leg emits ONE multi-dest control
  // packet_flow (a vertical multicast spine) on a spare packet id, and every
  // member also keeps its own native-id flow. AIECtrlPacketDedupMulticast then
  // sends the members' common control packets once on the spare id and each
  // member's residual on its native id. Only applied to the ingress/MM2S
  // delivery leg
  // (`isShimMM2S`); shim/memtile control stay identity, and the S2MM/TCT
  // completion leg (isShimMM2S=false) stays per-tile so each row signals its
  // own done. A single-compute-tile column degrades to identity.
  //
  // `multicast=array` (experimental) folds the same way, but the source
  // column's control tiles include every cross-sourced core (see planXroute),
  // so its group spans columns: ONE multi-dest flow from the source column's
  // shim to every real core, forking East/West as well as North.
  SmallVector<SmallVector<AIE::TileOp>>
  groupControlTiles(const SmallVector<AIE::TileOp> &ctrlTiles,
                    bool isShimMM2S) {
    SmallVector<SmallVector<AIE::TileOp>> groups;
    // multicast=span folds only in a group's source column's leg (row 0 is
    // its shim), and only that group's member cores; every other column keeps
    // the identity grouping, i.e. residuals.
    const SpanGroup *legGroup = nullptr;
    if (clMulticast == "span" && !ctrlTiles.empty()) {
      AIE::TileOp head = ctrlTiles.front();
      for (auto &g : spanGroups)
        if (head.colIndex() == g.src)
          legGroup = &g;
    }
    bool spanSource = legGroup != nullptr;
    if ((clMulticast != "column" && clMulticast != "array" && !spanSource) ||
        !isShimMM2S) {
      for (auto tOp : ctrlTiles)
        groups.push_back({tOp});
      return groups;
    }
    // column: gather the column's REAL reconfiguration cores into one
    // multicast group; every other control tile stays its own identity group.
    // A tile joins the fold only if it is a core-row tile AND carries an
    // aie.core program on some participating config device (moduleCoreTiles).
    // Whole-array COVERAGE tile clones (cloneMissingTiles) sit on a core row
    // but have no core -- they are not reconfigured by any config, so folding
    // them would over-deliver config content to idle cores and make the
    // downstream dedup no-op (a coverage member contributes zero packets, so
    // nothing is common on the shared id). Excluded from the fold, a coverage
    // core-row tile keeps its single-dest IDENTITY control route. Under span,
    // a real core outside the leg's group is not folded either: it keeps an
    // identity route rather than silently merging groups.
    SmallVector<AIE::TileOp> computeGroup;
    SmallVector<SmallVector<AIE::TileOp>> identityGroups;
    for (auto tOp : ctrlTiles) {
      bool realReconfigCore =
          tOp.isCoreTile() &&
          moduleCoreTiles.count({tOp.colIndex(), tOp.rowIndex()}) > 0 &&
          (!legGroup || legGroup->cols.count(tOp.colIndex()));
      if (realReconfigCore)
        computeGroup.push_back(tOp);
      else
        identityGroups.push_back({tOp});
    }
    // Emit the compute multicast group first so its shared flow id and shim
    // alloc represent the spine; a lone core degrades to a plain identity
    // group.
    if (!computeGroup.empty())
      groups.push_back(computeGroup);
    // When >1 core folded into the multicast group, ALSO emit each core as its
    // own identity group: a native-id single-dest residual flow alongside the
    // shared multicast flow above. The dedup pass rides COMMON writes on the
    // multicast id and each tile's routing residual on its native id, so every
    // core must appear in BOTH flows. A lone core needs no residual (its single
    // flow already carries everything), so skip the split there to avoid a
    // duplicate same-id flow to the same dest.
    // A span member from another column is multicast-only here: its
    // residual rides its own column's trunk.
    if (computeGroup.size() > 1)
      for (auto core : computeGroup)
        if (!spanMembers.count({core.colIndex(), core.rowIndex()}))
          groups.push_back({core});
    for (auto &g : identityGroups)
      groups.push_back(g);
    return groups;
  }

  // column multicast: pick a SPARE control-packet id for the folded group's
  // shared flow -- an id in the 5-bit packet-id space NOT used by any
  // controlled tile on this column leg. Reusing a group member's controller_id
  // (the former group.front() id) let that member's per-core residual flow be
  // absorbed into the multicast masterset -> cross-write; a spare keeps every
  // native id (incl. the representative's) free for its residual.
  // Deterministic (the selection rule is in the body); never 0, the
  // unstamped-tile misroute sentinel (see AITargetNPU bake). The avoid-set
  // below makes the spare unique across the device, so each column's spare in
  // `column` mode differs from the earlier columns'. Returns -1 if no id in
  // 7..31 is free (fail loud at the call site).
  //
  // The avoid-set is BOTH the controlled tiles' controller_ids AND every
  // aie.packet_flow id already in the device. aie.packet_flow $ID is a single
  // flat id space shared by control AND data flows; under the shim-channel
  // sharing path (sharedWithData) a control flow and a data flow can key on the
  // same physical (tile,port), so a spare that aliases a low data-flow id (e.g.
  // 1) would silently conflate control and data on the switchbox rule table
  // (NOT fail-loud). ObjectFifo lowering (which materializes packet-switched
  // data flows) runs BEFORE this overlay pass, so the walk sees those data
  // flows.
  int pickSpareCtrlPktId(DeviceOp device,
                         const SmallVector<AIE::TileOp> &ctrlTiles,
                         const DenseMap<TileID, int> &tileIDMap) {
    llvm::SmallSet<int, 8> used;
    for (auto ct : ctrlTiles) {
      if (auto attr = ct->getAttrOfType<AIE::PacketInfoAttr>("controller_id"))
        used.insert((int)attr.getPktId());
      else if (auto it = tileIDMap.find({ct.colIndex(), ct.rowIndex()});
               it != tileIDMap.end())
        used.insert(it->second);
    }
    device.walk([&](AIE::PacketFlowOp f) { used.insert(f.IDInt()); });
    // Among the free ids >= 7 (the controller-id table's vetted space: every
    // id it hands out is >= 7, chosen against LUT bit-masking on the packet
    // header), take the one that splits the controlled columns' id clusters
    // least. The router covers each class of ids on a slave port with
    // (mask, value) cubes whose don't-cares are the ids absent from that port;
    // a spare inside a column's cluster rides that column's trunk ports and
    // forbids the cube that would cover the cluster whole. The score is the
    // cover size, summed over columns, of each column's controlled ids with the
    // candidate to avoid. Ties go to the highest id. The score models the
    // port where the spare is a class of its own beside the trunk (the source
    // shim). It does not model a memtile or core trunk port, where the spare
    // rides inside the trunk class and the tile's own id is what that class
    // must avoid; there a spare the score ties with the best can still cost the
    // port an extra cube.
    DenseMap<int, SmallVector<int, 4>> clusters;
    for (auto ct : ctrlTiles) {
      int id = -1;
      if (auto attr = ct->getAttrOfType<AIE::PacketInfoAttr>("controller_id"))
        id = (int)attr.getPktId();
      else if (auto it = tileIDMap.find({ct.colIndex(), ct.rowIndex()});
               it != tileIDMap.end())
        id = it->second;
      if (id >= 0)
        clusters[ct.colIndex()].push_back(id);
    }
    int idBits =
        llvm::Log2_32_Ceil(device.getTargetModel().getMaxPacketId() + 1);
    int best = -1, bestCost = 0;
    for (int id = 31; id >= 7; --id) {
      if (used.count(id))
        continue;
      llvm::SmallSet<int, 8> avoid;
      avoid.insert(id);
      int cost = 0;
      for (auto &c : clusters)
        cost += computeSubcubeCover(c.second, avoid, idBits).size();
      if (best < 0 || cost < bestCost) {
        best = id;
        bestCost = cost;
      }
    }
    return best;
  }

  // Create packet flows per col which moves control packets to and from shim
  // dma
  LogicalResult generatePacketFlowsForControl(
      OpBuilder builder, DeviceOp device, TileOp shimTile,
      WireBundle shimWireBundle, const SmallVector<AIE::TileOp> &ctrlTiles,
      WireBundle ctrlWireBundle, int coreOrMemChanId,
      DenseMap<TileID, int> tileIDMap, bool isShimMM2S,
      bool allowCrossDeviceDataShare = true) {
    int ctrlPktFlowID = 0;
    auto rowToShimChanMap =
        getRowToShimChanMap(device.getTargetModel(), shimWireBundle);
    // Get all available shim channels (plus any already claimed by a data
    // aie.shim_dma_allocation that control may share), to verify that the
    // channel mandated for each row is usable.
    auto shimChanAvailability =
        getAvailableShimChans(device, shimTile, shimWireBundle, isShimMM2S);
    auto &availableShimChans = shimChanAvailability.availableShimChans;
    auto &occupiedByData = shimChanAvailability.occupiedByData;
    int col = shimTile.colIndex();

    // Is `chan` already claimed by a data aie.shim_dma_allocation, either on
    // this device (occupiedByData, an SSA-based scan of shimTile's users) or
    // -- when `allowCrossDeviceDataShare` (false for the standalone
    // `@ctrl_pkt_overlay` device, see applyOverlayToDevice) -- on a sibling
    // device sharing the same physical shim tile column
    // (moduleDataAllocByColChan; needed for a baked multi-config overlay
    // module, where the control-issuing host device doesn't yet have its own
    // copy of a sibling config's data allocation at the point this pass
    // runs; see where moduleDataAllocByColChan is populated). Only meaningful
    // for the shim's MM2S leg -- the module-wide index is MM2S-only, matching
    // the direction control ever claims on the shim side (S2MM sharing isn't
    // a case this pass handles).
    auto sharedWithData = [&](int chan) {
      return occupiedByData.count(chan) ||
             (allowCrossDeviceDataShare && isShimMM2S &&
              moduleDataAllocByColChan.count({col, chan}));
    };

    // Single-trunk selection for the MM2S/ingress leg: the whole column's
    // control rides ONE shim DMA channel, computed once (independent of
    // row) instead of per-tile. Computed unconditionally but only consulted
    // when isShimMM2S below; harmless to compute for the S2MM leg too since
    // chooseCtrlShimChan only reads column-wide circuit/data-alloc state.
    int trunkChan = -1;
    if (isShimMM2S) {
      // CONSUME Stage-1's stamp when present. Stage-1's
      // AIEAutoPacketizeControlIngress stamps the union-chosen control trunk
      // channel K on this column's row-0 shim tile as `ctrl_pkt_shim_chan`,
      // and conforms each config to pin control's leg to that K. Stage-1's
      // choice is AUTHORITATIVE: it unions the data-pin / shim-mux
      // reservations across ALL configs -- knowledge this per-device recompute
      // lacks -- and, crucially, its "shareable channel" criterion treats a
      // packet leg's channel as co-tenantable by control (it deliberately puts
      // control on the packet trunk), whereas chooseCtrlShimChan below treats
      // any data alloc (packet included) as occupied and would flee to a free
      // channel. Those criteria legitimately diverge (e.g. a single packet
      // ingress leg with a free sibling channel), so recomputing here and
      // asserting agreement wrongly rejects a correct build. Consume K instead.
      if (auto kAttr =
              shimTile->getAttrOfType<IntegerAttr>(kCtrlPktShimChanAttr)) {
        trunkChan = (int)kAttr.getInt();
      } else {
        // No stamp: Stage-1 did not run (an isolated overlay unit test). Fall
        // back to the overlay's own channel choice, exactly as before.
        trunkChan = chooseCtrlShimChan(device.getTargetModel(), shimWireBundle,
                                       shimTile);
        // E3 probe (probe-no-autopacketize): past the wall, control takes
        // channel 0 and co-tenants the circuit data leg there.
        if (trunkChan < 0 && clProbeNoAutoPacketize)
          trunkChan = 0;
        if (trunkChan < 0) {
          device->emitOpError(
              "failed to generate column control overlay: all shim mm2s dma "
              "channels for column ")
              << col << " are reserved by circuit-switched flows, so control "
              << "packets cannot ingress to column " << col
              << "; free or packetize a shim ingress, or reduce the design's "
                 "shim circuit usage.";
          return failure();
        }
      }
      // Publish the resolved per-column channel on the shim tile (idempotent
      // when Stage-1 already stamped it) so AIECtrlPacketToDma reads it off
      // row 0 -- one trunk per column, no per-controlled-tile stamp.
      shimTile->setAttr(kCtrlPktShimChanAttr,
                        builder.getI32IntegerAttr(trunkChan));
    }

    builder.setInsertionPoint(device.getBody()->getTerminator());
    // Emit one control flow (and, for the ingress leg, one shim alloc) per
    // group. The identity grouping makes each group a single tile, so the
    // representative tile below is that one tile and the emission is
    // byte-identical to the former per-tile loop.
    auto ctrlTileGroups = groupControlTiles(ctrlTiles, isShimMM2S);
    for (auto &group : ctrlTileGroups) {
      // Representative tile: drives the flow id, shim-channel choice, and the
      // shim allocation. For the identity grouping it is the group's only
      // tile.
      AIE::TileOp tOp = group.front();
      if (tOp->hasAttr("controller_id"))
        ctrlPktFlowID =
            (int)tOp->getAttrOfType<AIE::PacketInfoAttr>("controller_id")
                .getPktId();
      else {
        // Fall back to the target-model tile->controller-id map. A tile that is
        // neither annotated nor present in the map has no legal control-packet
        // id: baking pkt_id 0 would misroute silently, so fail loud instead.
        auto it = tileIDMap.find({tOp.colIndex(), tOp.rowIndex()});
        if (it == tileIDMap.end()) {
          tOp.emitOpError("control overlay: tile has no controller_id and is "
                          "absent from the tile-to-controller-id map; cannot "
                          "assign a control-packet flow id");
          return failure();
        }
        ctrlPktFlowID = it->second;
      }
      // column multicast: the folded group's shared flow must NOT reuse a
      // member's native controller_id (else that member's residual flow is
      // absorbed into the multicast masterset -> cross-write). Swap in a spare
      // id; the dedup pass stamps mcast_pkt_id = this spare on COMMON packets
      // so AITargetNPU bakes it as the routing id. Only the real fold (size >
      // 1) is a multicast; identity/residual groups (size 1) keep their native
      // id, so multicast=off (all groups size 1) is byte-identical.
      if (isShimMM2S && group.size() > 1) {
        int spare = pickSpareCtrlPktId(device, ctrlTiles, tileIDMap);
        if (spare < 0) {
          device->emitOpError("column control multicast: no spare control-"
                              "packet id available on column ")
              << col << " (all 5-bit ids are claimed by controlled tiles); "
              << "cannot route the multicast common leg on a distinct id.";
          return failure();
        }
        ctrlPktFlowID = spare;
      }
      // Check shim channel availability. A channel already claimed by a data
      // aie.shim_dma_allocation is usable too -- control packets time-share
      // it with the data DMA (disjoint dispatches) instead of double-booking
      // a second allocation on the same physical channel. Only a channel
      // reserved by circuit-switched routing (aie.flow/aie.packet_flow), or
      // one that doesn't exist, is a hard failure.
      // Occupancy-aware channel choice for the MM2S/ingress leg: relocate off
      // a circuit-occupied mandated channel instead of hard-failing. The S2MM
      // leg keeps the fixed mandated channel and the original usability check.
      int chosenChan;
      if (isShimMM2S) {
        // The whole column rides the single trunk channel resolved above and
        // published on the shim tile; there is no per-controlled-tile stamp.
        chosenChan = trunkChan;
        // The whole column's control rides this one trunk channel, published
        // per-column on the shim tile above (the shimTile ctrl_pkt_shim_chan
        // stamp) and read back per-column by AIECtrlPacketToDma (ctrlChanByCol,
        // keyed by column). Every controlled tile in the column -- including
        // every column multicast dest -- resolves to that single channel,
        // so no per-controlled-tile ctrl_pkt_shim_chan stamp is needed. (An
        // earlier revision stamped each group member here to defeat a per-row
        // consumer fallback; that fallback was replaced by the per-column
        // resolve, making the per-tile stamp redundant IR.)
        // Hand the column multicast group down to the dedup pass: stamp the
        // shared flow id (the SPARE id swapped into ctrlPktFlowID above, NOT
        // any member's controller_id) on EVERY core in the folded group. The
        // dedup pass reads it to recover group membership + shared id, then
        // tags each COMMON packet with mcast_pkt_id = this spare (AITargetNPU
        // bakes it) and leaves each tile's routing residual on its native id.
        // Only the folded group (size > 1) is a real multicast;
        // identity/residual groups (size 1) carry no stamp.
        if (group.size() > 1)
          for (auto ct : group) {
            ct->setAttr("ctrl_pkt_mcast_group",
                        builder.getI32IntegerAttr(ctrlPktFlowID));
            // multicast=span: record the group's source column so the dedup
            // groups members across columns (their residuals stay home).
            if (!spanGroups.empty())
              ct->setAttr(
                  kCtrlPktMcastSrcColAttr,
                  builder.getI32IntegerAttr(
                      spanGroups[spanGroupOfCol.at(ct.colIndex())].src));
          }
      } else {
        chosenChan = rowToShimChanMap[tOp.rowIndex()];
        if (!llvm::is_contained(availableShimChans, chosenChan) &&
            !sharedWithData(chosenChan)) {
          device->emitOpError(
              "failed to generate column control overlay from shim dma to tile "
              "ctrl ports, because some shim mm2s dma channels were reserved "
              "from routing control packets.");
          return failure();
        }
      }

      // Snapshot this tile's control-flow id BEFORE createPacketFlowOp, which
      // post-increments ctrlPktFlowID (PacketFlowOp::create(..., flowID++,
      // ...)). The shim alloc below must carry the id of the flow it
      // represents, not the already-bumped next id.
      int allocPktId = ctrlPktFlowID;

      auto keep_pkt_header = builder.getBoolAttr(true);
      auto ctrl_pkt_flow = builder.getBoolAttr(true);
      if (isShimMM2S) {
        // Ingress leg: one shim source multicasts to every tile in the group.
        // For the identity grouping this is the single representative tile, so
        // the emitted dest is identical to the former single-dest call.
        SmallVector<Value> ctrlDests;
        for (auto ct : group)
          ctrlDests.push_back(ct.getResult());
        (void)createPacketFlowOp(builder, tOp.getLoc(), ctrlPktFlowID, shimTile,
                                 shimWireBundle, chosenChan, ctrlDests,
                                 ctrlWireBundle, coreOrMemChanId,
                                 keep_pkt_header, ctrl_pkt_flow);
      } else
        (void)createPacketFlowOp(builder, tOp.getLoc(), ctrlPktFlowID, tOp,
                                 ctrlWireBundle, coreOrMemChanId, shimTile,
                                 shimWireBundle, chosenChan, keep_pkt_header,
                                 ctrl_pkt_flow);

      // Generate shim dma alloc ops as handle for runtime sequence to pickup,
      // when issuing control packets
      if (shimWireBundle != WireBundle::DMA)
        continue;

      AIE::DMAChannelDir dir =
          isShimMM2S ? AIE::DMAChannelDir::MM2S : AIE::DMAChannelDir::S2MM;
      int chan = chosenChan;

      // This channel is already claimed by a data aie.shim_dma_allocation
      // (on this device, or a sibling device sharing the same physical shim
      // tile column): share it (control packets and data are temporally
      // disjoint -- config_N reconfigure dispatch vs. run) rather than
      // materializing a second allocation on the same physical (tile, dir,
      // chan), which the device silently rejects at PDI load.
      // AIECtrlPacketToDma resolves the shared symbol by (tile, dir, chan)
      // lookup, not by name -- and, for the cross-device case, by whatever a
      // later pass hoists onto this device (see moduleDataAllocByColChan).
      if (sharedWithData(chan))
        continue;

      std::string dma_name = "ctrlpkt";
      dma_name += "_col" + std::to_string(col);   // col
      dma_name += isShimMM2S ? "_mm2s" : "_s2mm"; // dir
      dma_name += "_chan" + std::to_string(chan); // chan

      // check to see if ShimDMAAllocationOp already exists
      if (device.lookupSymbol(dma_name))
        continue;

      // Mark control's own shim allocation as a packet occupant (control is
      // always a packet flow, id = allocPktId = this tile's control-flow id,
      // snapshotted above before the flow-id post-increment). This does NOT
      // feed DMAChannelAnalysis: that analysis is constructed once, in
      // AIEObjectFifoAllocate.cpp (assignChannels) via the
      // aie-objectfifo-allocate pass, which runs BEFORE this overlay pass
      // (see the pass order in tools/aiecc/IRTransforms.h), so it never
      // observes this alloc's $packet. It is also not read on control's own
      // issuance path: AIECtrlPacketToDma builds control's NpuDmaMemcpyNdOp
      // with an explicit null $packet of its own (control embeds its header
      // in the payload, so AIEDmaToNpu's enable_packet bit must stay off),
      // and that op's own attr -- not this alloc's -- is what AIEDmaToNpu
      // reads. Today this attribute is documentation: it records that the
      // channel carries a packet flow, consistent with every other
      // packet-class shim endpoint, and is the field
      // AIESubstituteShimDMAAllocations (DMAConfigureTaskForOp substitution)
      // would pick up if control were ever routed through that task-based
      // path instead.
      AIE::ShimDMAAllocationOp::create(
          builder, tOp.getLoc(), StringRef(dma_name), shimTile.getResult(), dir,
          chosenChan, /*plio=*/false,
          AIE::PacketInfoAttr::get(builder.getContext(), /*pkt_type=*/0,
                                   /*pkt_id=*/allocPktId));
    }
    return success();
  }

  // Get packet-flow op with the same source or destination
  AIE::PacketFlowOp getPktFlowWithSameSrcOrDst(DeviceOp device, TileOp srcTile,
                                               WireBundle srcBundle,
                                               int srcChan, TileOp destTile,
                                               WireBundle destBundle,
                                               int destChan) {
    AIE::PacketFlowOp result = nullptr;
    device.walk([&](AIE::PacketFlowOp fOp) {
      for (auto srcOp : fOp.getOps<AIE::PacketSourceOp>()) {
        if (srcOp.getTile() == srcTile && srcOp.getBundle() == srcBundle &&
            srcOp.channelIndex() == srcChan) {
          result = fOp;
          return;
        }
      }
      for (auto destOp : fOp.getOps<AIE::PacketDestOp>()) {
        if (destOp.getTile() == destTile && destOp.getBundle() == destBundle &&
            destOp.channelIndex() == destChan) {
          result = fOp;
          return;
        }
      }
    });
    return result;
  }
};

std::unique_ptr<OperationPass<DeviceOp>> AIE::createAIEAssignTileCtrlIDsPass() {
  return std::make_unique<AIEAssignTileCtrlIDsPass>();
}

std::unique_ptr<OperationPass<mlir::ModuleOp>>
AIE::createAIEGenerateColumnControlOverlayPass() {
  return std::make_unique<AIEGenerateColumnControlOverlayPass>();
}

void populateAIEColumnControlOverlay(DeviceOp &device) {}
