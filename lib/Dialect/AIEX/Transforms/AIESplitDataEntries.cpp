//===- AIESplitDataEntries.cpp ---------------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// --data-only-entries (opt-in): after load_pdi expansion and self-clear
// insertion, partition each reconfiguring entry `<name>` (a runtime sequence
// holding a load_pdi or a control_packet) of a host device into three sibling
// runtime sequences beside it, `<name>_cfg`, `<name>_data` and `<name>_clr`.
// Dispatched in that order they run the entry's own ops, so `<name>_data`
// alone is a data-path-only entry: the per-arm floor instrument. The entry
// itself is kept.
//
// A configuration op is a `control_packet`, `npu.write32`, `npu.maskwrite32`
// or `npu.blockwrite`. A memory-effect-free op (`arith.constant`,
// `memref.get_global`) belongs to the run of the op that uses it, provided
// every user of it is a configuration op.
//
// The entry shape is `load_pdi* config+ data config*`, plus a trailing
// `load_pdi*` in the plain flow.
//   - `_cfg` is the leading configuration run.
//   - `_data` is everything between the runs. It must contain no
//     configuration op or load_pdi at any depth; otherwise the entry is
//     unsplit with the warning.
//   - `_clr` is the trailing configuration run and any trailing load_pdis. It
//     is omitted when empty.
// An entry without that shape, or whose parts would share an SSA value, is
// left unsplit with a warning naming it.
//
// The host device. With a marker (`aiex.entry_device`), the marked device
// only; the load_pdi preamble is dropped from the parts (the fold's apply pass
// owns it). Without a marker in the module, every device with a sequence
// holding a load_pdi; the preamble joins `_cfg` (nothing downstream owns it,
// and `_cfg` is untimed).
//
// Each host device also gains one `nop` runtime sequence with no arguments and
// no ops: the empty-dispatch floor.
//
//===----------------------------------------------------------------------===//

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIEX/IR/AIEXDialect.h"
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h"

#include "mlir/Dialect/MemRef/IR/MemRef.h"
#include "mlir/Interfaces/SideEffectInterfaces.h"
#include "mlir/Pass/Pass.h"

#include "llvm/ADT/DenseMap.h"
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
// [clrBegin, size) the teardown run (empty when there is none).
struct Parts {
  size_t cfgBegin, dataBegin, clrBegin;
};

// A configuration op: the control packets of in-band delivery, or the direct
// register writes of out-of-band delivery (write32 / blockwrites).
bool isConfigOp(Operation *op) {
  return isa<AIEX::NpuControlPacketOp, AIEX::NpuWrite32Op,
             AIEX::NpuBlockWriteOp, AIEX::NpuMaskWrite32Op>(op);
}

// Part of a configuration run: a configuration op, or a side-effect-free
// value producer (arith.constant, memref.get_global) whose every user is one.
bool inConfigRun(Operation *op) {
  if (isConfigOp(op))
    return true;
  return mlir::isMemoryEffectFree(op) && !op->use_empty() &&
         llvm::all_of(op->getUsers(), isConfigOp);
}

// The cfg -> data -> clr boundaries of `ops`, or the reason it has no such
// shape. `plain`: trailing load_pdis join the teardown run.
FailureOr<Parts> findParts(ArrayRef<Operation *> ops, std::string &why,
                           bool plain) {
  size_t n = ops.size(), i = 0;
  while (i < n && isa<AIEX::NpuLoadPdiOp>(ops[i]))
    ++i;
  Parts p{i, i, n};
  while (p.dataBegin < n && inConfigRun(ops[p.dataBegin]))
    ++p.dataBegin;
  while (p.clrBegin > p.dataBegin &&
         (inConfigRun(ops[p.clrBegin - 1]) ||
          (plain && isa<AIEX::NpuLoadPdiOp>(ops[p.clrBegin - 1]))))
    --p.clrBegin;
  if (p.dataBegin == p.cfgBegin) {
    why = "no leading configuration run";
    return failure();
  }
  if (p.clrBegin == p.dataBegin) {
    why = "no data-path ops between the configuration runs";
    return failure();
  }
  for (size_t k = p.dataBegin; k < p.clrBegin; ++k) {
    WalkResult w = ops[k]->walk([](Operation *op) {
      return isConfigOp(op) || isa<AIEX::NpuLoadPdiOp>(op)
                 ? WalkResult::interrupt()
                 : WalkResult::advance();
    });
    if (w.wasInterrupted()) {
      why = "a control_packet, load_pdi or register write inside the data "
            "path";
      return failure();
    }
  }
  // Each part is cloned on its own (emitPart), so no op of one part may use a
  // value an op of another part defines.
  auto part = [&](size_t k) {
    return k < p.dataBegin ? 0 : k < p.clrBegin ? 1 : 2;
  };
  llvm::DenseMap<Operation *, int> partOf;
  for (size_t k = 0; k < n; ++k)
    partOf[ops[k]] = part(k);
  for (size_t k = p.cfgBegin; k < n; ++k) {
    WalkResult w = ops[k]->walk([&](Operation *op) {
      for (Value v : op->getOperands()) {
        auto it = partOf.find(v.getDefiningOp());
        if (it != partOf.end() && it->second != part(k))
          return WalkResult::interrupt();
      }
      return WalkResult::advance();
    });
    if (w.wasInterrupted()) {
      why = "a value defined in one part and used in another";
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
    ModuleOp m = getOperation();
    // The plain flow: no device in the module carries the fold's marker.
    bool plain = llvm::none_of(m.getOps<AIE::DeviceOp>(), [](AIE::DeviceOp d) {
      return d->hasAttr(AIEX::kEntryDeviceAttr);
    });
    auto holds = [](AIE::RuntimeSequenceOp s, auto pred) {
      return !s.getBody().empty() && llvm::any_of(s.getBody().front(), pred);
    };
    auto isLoadPdi = [](Operation &op) { return isa<AIEX::NpuLoadPdiOp>(op); };
    for (auto dev : m.getOps<AIE::DeviceOp>()) {
      bool host =
          plain ? llvm::any_of(dev.getOps<AIE::RuntimeSequenceOp>(),
                               [&](auto s) { return holds(s, isLoadPdi); })
                : dev->hasAttr(AIEX::kEntryDeviceAttr);
      if (!host)
        continue;
      // A reconfiguring entry holds a load_pdi or a control_packet.
      SmallVector<AIE::RuntimeSequenceOp> seqs;
      for (auto s : dev.getOps<AIE::RuntimeSequenceOp>())
        if (holds(s, [](Operation &op) {
              return isa<AIEX::NpuLoadPdiOp, AIEX::NpuControlPacketOp>(op);
            }))
          seqs.push_back(s);
      OpBuilder b(dev.getBody()->getTerminator());
      for (auto s : seqs) {
        SmallVector<Operation *> ops = llvm::map_to_vector(
            s.getBody().front(), [](Operation &op) { return &op; });
        std::string why;
        FailureOr<Parts> p = findParts(ops, why, plain);
        if (failed(p)) {
          s.emitWarning() << "aiex-split-data-entries: runtime sequence '"
                          << s.getSymName() << "' is not cfg -> data -> clr ("
                          << why << "); not split";
          continue;
        }
        StringRef name = s.getSymName();
        emitPart(b, s, (name + "_cfg").str(), plain ? 0 : p->cfgBegin,
                 p->dataBegin);
        emitPart(b, s, (name + "_data").str(), p->dataBegin, p->clrBegin);
        if (p->clrBegin < ops.size())
          emitPart(b, s, (name + "_clr").str(), p->clrBegin, ops.size());
      }
      // The empty-dispatch floor: no arguments, no ops.
      auto nop = AIE::RuntimeSequenceOp::create(
          b, dev.getLoc(), b.getStringAttr("nop"),
          /*emit_parameter_sync_preamble=*/nullptr);
      nop.getBody().emplaceBlock();
    }
  }
};

} // namespace

std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
xilinx::AIEX::createAIESplitDataEntriesPass() {
  return std::make_unique<AIESplitDataEntriesPass>();
}
