//===- AIECtrlPktProbePhasePrimitive.cpp -----------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// Measurement probe (not a supported option): replace the control packets of
// every `<name>_cfg` runtime sequence by `phases` rounds of one minimal packet
// per column (the model handoff's phase primitive, M0).
//
//===----------------------------------------------------------------------===//

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIEX/IR/AIEXDialect.h"
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h"

#include "mlir/IR/Builders.h"
#include "mlir/Pass/Pass.h"

namespace xilinx::AIEX {
#define GEN_PASS_DEF_AIECTRLPKTPROBEPHASEPRIMITIVE
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h.inc"
} // namespace xilinx::AIEX

using namespace mlir;
using namespace xilinx;
using namespace xilinx::AIEX;

namespace {

struct AIECtrlPktProbePhasePrimitivePass
    : xilinx::AIEX::impl::AIECtrlPktProbePhasePrimitiveBase<
          AIECtrlPktProbePhasePrimitivePass> {
  void runOnOperation() override {
    if (clPhases < 0)
      return;
    for (auto device : getOperation().getOps<AIE::DeviceOp>())
      for (auto seq : device.getOps<AIE::RuntimeSequenceOp>()) {
        if (!seq.getSymName().ends_with("_cfg"))
          continue;
        if (failed(rewrite(seq)))
          return signalPassFailure();
      }
  }

  // The first write packet of the sequence to (col, row) with at least
  // minWords data words, or null.
  static NpuControlPacketOp firstWrite(ArrayRef<NpuControlPacketOp> pkts,
                                       int col, int row, size_t minWords) {
    for (auto p : pkts)
      if ((int)p.getColumnFromAddr() == col && (int)p.getRowFromAddr() == row &&
          p.getOpcode() == 0 && p.getData() && p.getData()->size() >= minWords)
        return p;
    return nullptr;
  }

  LogicalResult rewrite(AIE::RuntimeSequenceOp seq) {
    SmallVector<NpuControlPacketOp> pkts;
    for (Operation &o : seq.getBody().front())
      if (auto p = dyn_cast<NpuControlPacketOp>(&o))
        pkts.push_back(p);
    if (pkts.empty())
      return success();

    // Columns in first-seen order; each column's two targets: its shim tile
    // (row 0) and its memory tile (row 1), each the first write the
    // configuration sends there. Phase p writes target p % 2, so a column's
    // packets of consecutive phases go to different tiles and never coalesce
    // into one BD, at one column as at eight.
    SmallVector<int> cols;
    for (auto p : pkts) {
      int c = p.getColumnFromAddr();
      if ((clColumns <= 0 || c < clColumns) && !llvm::is_contained(cols, c))
        cols.push_back(c);
    }
    // words > 1 (T-R2) needs a four-word write per target to repeat; the shim
    // gets only one-word writes, so its rounds alternate the memory tile
    // (row 1) and the column's first core tile (row 2) instead.
    size_t minWords = clWords > 1 ? 4 : 1;
    int row0 = clWords > 1 ? 1 : 0;
    // Under span multicast the dedup keeps a group's common writes only in its
    // source column (tagged mcast_pkt_id), so another member column has no
    // write of its own to that row: its round rides the source's multicast
    // chain, and the column gets no packet of its own (a null target). A
    // missing write is an error unless some column's write to that row is
    // multicast.
    SmallVector<std::array<NpuControlPacketOp, 2>> targets;
    for (int c : cols)
      targets.push_back({firstWrite(pkts, c, row0, minWords),
                         firstWrite(pkts, c, row0 + 1, minWords)});
    for (int r = 0; r < 2; ++r) {
      bool multicast = llvm::any_of(targets, [&](auto &t) {
        return t[r] && t[r]->hasAttr("mcast_pkt_id");
      });
      for (auto [c, t] : llvm::zip(cols, targets))
        if (!t[r] && !multicast)
          return seq.emitError()
                 << "probe-phase-primitive: column " << c << " has no "
                 << minWords << "-word write packet to row " << row0 + r;
    }

    // Each new packet rewrites the first data words of its source with the
    // values the configuration writes there, so after the first dispatch the
    // write changes nothing. It keeps its source's route: the tile's own
    // controller id, or, for a source the multicast dedup tagged (a common
    // write of a multicast group), its mcast_pkt_id, so the packet rides the
    // group's multicast flow to every member. A round's packets to one tile
    // are contiguous, so they form one BD.
    OpBuilder b(pkts.front());
    int words = std::max(1, (int)clWords);
    for (int p = 0; p < clPhases; ++p)
      for (auto &t : targets) {
        NpuControlPacketOp src = t[p % 2];
        if (!src) // a span member: the source's multicast chain reaches it
          continue;
        for (int left = words; left > 0; left -= 4) {
          auto np = cast<NpuControlPacketOp>(b.clone(*src.getOperation()));
          np.setDataAttr(b.getDenseI32ArrayAttr(
              src.getData()->take_front(std::min(left, 4))));
          np->removeAttr("length");
        }
      }
    for (auto p : pkts)
      p.erase();
    return success();
  }
};

} // namespace

std::unique_ptr<OperationPass<ModuleOp>>
AIEX::createAIECtrlPktProbePhasePrimitivePass() {
  return std::make_unique<AIECtrlPktProbePhasePrimitivePass>();
}
