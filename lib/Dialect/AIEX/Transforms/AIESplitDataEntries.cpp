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
// or `npu.blockwrite`. A memory-effect-free, region-free value producer
// (`arith.constant`, `memref.get_global`, a data-path buffer view such as
// `memref.subview` / `memref.reinterpret_cast`) runs nothing: it does not end
// a run, and it is cloned into each part that uses it. So a
// runtime-parameter write (`npu.write32 {buffer = @__param_*}`, which the
// lowering places after the data path's buffer views) still closes the
// leading configuration run, and its `npu.update_from_scratchpad` opens the
// data path.
//
// The entry shape is `preamble config+ data config*`, plus a trailing
// `load_pdi*` in the plain flow. The preamble is any run of `load_pdi` and
// `npu.create_scratchpad` ops and floating producers (a scratchpad-parameter
// design's entry opens with its create_scratchpad, before or after the
// load_pdi, and a hoisted constant of its parameter write).
//   - `_cfg` is the leading configuration run. It always keeps the preamble's
//     `npu.create_scratchpad`, in the marked flow too (where the load_pdis of
//     the preamble are dropped): the op makes XRT allocate the run's
//     scratchpad BO and has the command processor copy the host's parameter
//     values in, so the entry's host-side parameter writes land in `_cfg`'s
//     scratchpad, and `_data`'s `update_from_scratchpad` reads the command
//     processor's copy, which `_cfg` refreshed just before. It is not also
//     cloned into `_data`: llama's part-by-part token (`_cfg`, `_data`,
//     `_clr` dispatched in order) matches the fused entry's logits bit for bit
//     with it in `_cfg` alone. `_data` dispatched without its `_cfg` reads the
//     last parameter values the command processor loaded.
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

// One entry's split: [0, cfgBegin) is the preamble, [cfgBegin, dataBegin) the
// leading configuration run, [dataBegin, clrBegin) the data path and
// [clrBegin, size) the teardown run (empty when there is none). `in` gives
// each op's parts as a mask (bit 0 `_cfg`, 1 `_data`, 2 `_clr`; 0 dropped).
// It differs from the op's range for the preamble and for floating value
// producers, which are cloned into every part that uses them.
struct Parts {
  size_t cfgBegin, dataBegin, clrBegin;
  SmallVector<unsigned> in;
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

// A floating value producer: memory-effect-free, region-free and used (a
// data-path buffer view such as memref.subview / reinterpret_cast, or a
// constant). It runs nothing, so it may sit anywhere before its users: it
// takes its users' part and does not end a run.
bool floats(Operation *op) {
  return mlir::isMemoryEffectFree(op) && op->getNumRegions() == 0 &&
         !op->use_empty();
}

// The cfg -> data -> clr split of `ops`, or the reason it has no such shape.
// `plain`: the preamble joins `_cfg` and trailing load_pdis join the teardown
// run; otherwise the preamble's load_pdis are dropped (its create_scratchpad
// is always kept, in `_cfg`).
FailureOr<Parts> findParts(ArrayRef<Operation *> ops, std::string &why,
                           bool plain) {
  size_t n = ops.size(), i = 0;
  // The preamble: load_pdis and create_scratchpad, and any floating producer
  // among them (the lowering hoists a runtime-parameter write's constant to
  // the top of the entry).
  auto inPreamble = [](Operation *op) {
    return isa<AIEX::NpuLoadPdiOp, AIEX::NpuCreateScratchpadOp>(op) ||
           floats(op);
  };
  while (i < n && inPreamble(ops[i]))
    ++i;
  Parts p{i, i, n, SmallVector<unsigned>(n, 0)};
  while (p.dataBegin < n &&
         (inConfigRun(ops[p.dataBegin]) || floats(ops[p.dataBegin])))
    ++p.dataBegin;
  while (p.clrBegin > p.dataBegin &&
         (inConfigRun(ops[p.clrBegin - 1]) || floats(ops[p.clrBegin - 1]) ||
          (plain && isa<AIEX::NpuLoadPdiOp>(ops[p.clrBegin - 1]))))
    --p.clrBegin;
  if (llvm::none_of(ops.slice(p.cfgBegin, p.dataBegin - p.cfgBegin),
                    isConfigOp)) {
    why = "no leading configuration run";
    return failure();
  }
  if (p.clrBegin == p.dataBegin) {
    why = "no data-path ops between the configuration runs";
    return failure();
  }
  for (size_t k = 0; k < n; ++k) {
    bool kept = plain || isa<AIEX::NpuCreateScratchpadOp>(ops[k]);
    p.in[k] = k < p.cfgBegin    ? (kept ? 1u : 0u)
              : k < p.dataBegin ? 1u
              : k < p.clrBegin  ? 2u
                                : 4u;
  }
  llvm::DenseMap<Operation *, size_t> index;
  for (size_t k = 0; k < n; ++k)
    index[ops[k]] = k;
  // A floating producer goes to every part its users are in (users come after
  // it, so a reverse walk settles chains such as subview -> reinterpret_cast).
  Block *block = ops.empty() ? nullptr : ops.front()->getBlock();
  for (size_t k = n; k-- > 0;) {
    if (!floats(ops[k]))
      continue;
    unsigned m = 0;
    for (Operation *u : ops[k]->getUsers())
      if (Operation *top = block->findAncestorOpInBlock(*u))
        m |= p.in[index.lookup(top)];
    if (m)
      p.in[k] = m;
  }
  for (size_t k = p.cfgBegin; k < n; ++k) {
    if (!(p.in[k] & 2u) || floats(ops[k]))
      continue;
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
  // value an op of another part (or the dropped preamble) defines.
  for (size_t k = 0; k < n; ++k) {
    WalkResult w = ops[k]->walk([&](Operation *op) {
      for (Value v : op->getOperands()) {
        auto it = index.find(v.getDefiningOp());
        if (it != index.end() && (p.in[k] & ~p.in[it->second]))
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

// A clone of `s` named `name` keeping only the entry-block ops whose mask has
// bit `want`, inserted by `b`. Assumes every kept op's SSA operands are kept.
void emitPart(OpBuilder &b, AIE::RuntimeSequenceOp s, StringRef name,
              ArrayRef<unsigned> in, unsigned want) {
  auto c = cast<AIE::RuntimeSequenceOp>(b.clone(*s));
  c.setSymName(name);
  SmallVector<Operation *> ops = llvm::map_to_vector(
      c.getBody().front(), [](Operation &op) { return &op; });
  // Reverse program order: a value's users go before its producer.
  for (size_t k = ops.size(); k-- > 0;)
    if (!(in[k] & (1u << want)))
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
        emitPart(b, s, (name + "_cfg").str(), p->in, 0);
        emitPart(b, s, (name + "_data").str(), p->in, 1);
        if (p->clrBegin < ops.size())
          emitPart(b, s, (name + "_clr").str(), p->in, 2);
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
