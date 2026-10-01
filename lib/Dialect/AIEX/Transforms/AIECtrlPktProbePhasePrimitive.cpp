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

  // The first write packet of the sequence to (col, row), or null.
  static NpuControlPacketOp firstWrite(ArrayRef<NpuControlPacketOp> pkts,
                                       int col, int row) {
    for (auto p : pkts)
      if ((int)p.getColumnFromAddr() == col && (int)p.getRowFromAddr() == row &&
          p.getOpcode() == 0 && p.getData() && !p.getData()->empty())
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
    for (auto p : pkts)
      if (!llvm::is_contained(cols, (int)p.getColumnFromAddr()))
        cols.push_back((int)p.getColumnFromAddr());
    SmallVector<std::array<NpuControlPacketOp, 2>> targets;
    for (int c : cols) {
      std::array<NpuControlPacketOp, 2> t = {firstWrite(pkts, c, 0),
                                             firstWrite(pkts, c, 1)};
      if (!t[0] || !t[1])
        return seq.emitError()
               << "probe-phase-primitive: column " << c
               << " has no write packet to its "
               << (t[0] ? "memory tile (row 1)" : "shim tile (row 0)");
      targets.push_back(t);
    }

    // Each new packet rewrites one word with the value the configuration
    // writes there (its first data word), so after the first dispatch the
    // write changes nothing. It routes to the tile's own controller id.
    OpBuilder b(pkts.front());
    for (int p = 0; p < clPhases; ++p)
      for (auto &t : targets) {
        NpuControlPacketOp src = t[p % 2];
        auto np = cast<NpuControlPacketOp>(b.clone(*src.getOperation()));
        np.setDataAttr(b.getDenseI32ArrayAttr({(*src.getData())[0]}));
        np->removeAttr("length");
        np->removeAttr("mcast_pkt_id");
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
