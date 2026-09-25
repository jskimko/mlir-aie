//===- AIESplitDataEntries.cpp ---------------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// On the `aiex.entry_device`-marked host device, after load_pdi expansion and
// self-clear insertion, an expanded reconfiguring entry has the shape
//
//   load_pdi*  control_packet+  <data path>  control_packet+
//   (preamble) (configuration)  (DMA tasks)  (self-clear teardown)
//
// This pass partitions each such entry `<name>` into three sibling runtime
// sequences beside it: `<name>_cfg` (the configuration run), `<name>_data`
// (the data path: no control_packet, load_pdi, npu.write32, npu.blockwrite or
// npu.maskwrite32 at any depth) and `<name>_clr` (the teardown run).
// Dispatched in that order they run the entry's own ops, without its load_pdi
// preamble, so `<name>_data` alone is a data-path-only entry: the per-arm
// floor instrument. The boundaries are the
// maximal leading and trailing control-packet runs. An entry without that
// shape is left unsplit with a warning naming it. A no-op for a module with no
// marked entry device.
//
//===----------------------------------------------------------------------===//

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIEX/IR/AIEXDialect.h"
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h"

#include "mlir/Dialect/MemRef/IR/MemRef.h"
#include "mlir/Pass/Pass.h"

#include "llvm/ADT/STLExtras.h"
#include "llvm/ADT/SmallVector.h"

namespace xilinx::AIEX {
#define GEN_PASS_DEF_AIESPLITDATAENTRIES
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h.inc"
} // namespace xilinx::AIEX

#define DEBUG_TYPE "aiex-split-data-entries"

using namespace mlir;
using namespace xilinx;

namespace {

// Half-open op-index ranges of one entry's entry block: [cfgBegin, dataBegin)
// is the configuration run, [dataBegin, clrBegin) the data path and
// [clrBegin, size) the teardown run.
struct Parts {
  size_t cfgBegin, dataBegin, clrBegin;
};

bool isCtrl(Operation *op) { return isa<AIEX::NpuControlPacketOp>(op); }

// The cfg -> data -> clr boundaries of `ops`, or the reason it has no such
// shape.
FailureOr<Parts> findParts(ArrayRef<Operation *> ops, std::string &why) {
  size_t n = ops.size(), i = 0;
  while (i < n && isa<AIEX::NpuLoadPdiOp>(ops[i]))
    ++i;
  Parts p{i, i, n};
  while (p.dataBegin < n && isCtrl(ops[p.dataBegin]))
    ++p.dataBegin;
  while (p.clrBegin > p.dataBegin && isCtrl(ops[p.clrBegin - 1]))
    --p.clrBegin;
  if (p.dataBegin == p.cfgBegin) {
    why = "no leading control-packet run";
    return failure();
  }
  if (p.clrBegin == p.dataBegin) {
    why = "no data-path ops between the control-packet runs";
    return failure();
  }
  if (p.clrBegin == n) {
    why = "no trailing control-packet run";
    return failure();
  }
  for (size_t k = p.dataBegin; k < p.clrBegin; ++k) {
    WalkResult w = ops[k]->walk([](Operation *op) {
      return isa<AIEX::NpuControlPacketOp, AIEX::NpuLoadPdiOp,
                 AIEX::NpuWrite32Op, AIEX::NpuBlockWriteOp,
                 AIEX::NpuMaskWrite32Op>(op)
                 ? WalkResult::interrupt()
                 : WalkResult::advance();
    });
    if (w.wasInterrupted()) {
      why = "a control_packet, load_pdi or register write inside the data "
            "path";
      return failure();
    }
  }
  return p;
}

// A clone of `s` named `name` keeping only the entry-block ops with index in
// [begin, end), inserted by `b`. Assumes the kept ops take no SSA operand
// defined by an op of another part.
void emitPart(OpBuilder &b, AIE::RuntimeSequenceOp s, StringRef name,
              size_t begin, size_t end) {
  auto c = cast<AIE::RuntimeSequenceOp>(b.clone(*s));
  c.setSymName(name);
  SmallVector<Operation *> ops = llvm::map_to_vector(
      c.getBody().front(), [](Operation &op) { return &op; });
  // Reverse program order: a value's users go before its producer.
  for (size_t k = ops.size(); k-- > 0;)
    if (k < begin || k >= end)
      ops[k]->erase();
}

struct AIESplitDataEntriesPass
    : xilinx::AIEX::impl::AIESplitDataEntriesBase<AIESplitDataEntriesPass> {
  void runOnOperation() override {
    for (auto dev : getOperation().getOps<AIE::DeviceOp>()) {
      if (!dev->hasAttr(AIEX::kEntryDeviceAttr))
        continue;
      // A reconfiguring entry holds a load_pdi or a control_packet.
      SmallVector<AIE::RuntimeSequenceOp> seqs;
      for (auto s : dev.getOps<AIE::RuntimeSequenceOp>())
        if (!s.getBody().empty() &&
            llvm::any_of(s.getBody().front(), [](Operation &op) {
              return isa<AIEX::NpuLoadPdiOp, AIEX::NpuControlPacketOp>(op);
            }))
          seqs.push_back(s);
      OpBuilder b(dev.getBody()->getTerminator());
      for (auto s : seqs) {
        SmallVector<Operation *> ops = llvm::map_to_vector(
            s.getBody().front(), [](Operation &op) { return &op; });
        std::string why;
        FailureOr<Parts> p = findParts(ops, why);
        if (failed(p)) {
          s.emitWarning() << "aiex-split-data-entries: runtime sequence '"
                          << s.getSymName() << "' is not cfg -> data -> clr ("
                          << why << "); not split";
          continue;
        }
        StringRef name = s.getSymName();
        emitPart(b, s, (name + "_cfg").str(), p->cfgBegin, p->dataBegin);
        emitPart(b, s, (name + "_data").str(), p->dataBegin, p->clrBegin);
        emitPart(b, s, (name + "_clr").str(), p->clrBegin, ops.size());
      }
    }
  }
};

} // namespace

std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
xilinx::AIEX::createAIESplitDataEntriesPass() {
  return std::make_unique<AIESplitDataEntriesPass>();
}
