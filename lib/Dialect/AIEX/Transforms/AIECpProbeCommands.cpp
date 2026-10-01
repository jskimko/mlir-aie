//===- AIECpProbeCommands.cpp ----------------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// Measurement probe (not a supported option): add `count` CP commands of one
// kind to every `<name>_cfg` runtime sequence, each leaving the array as the
// configuration leaves it (the model handoff's M5 and M5c).
//
//===----------------------------------------------------------------------===//

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIEX/IR/AIEXDialect.h"
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h"

#include "mlir/Dialect/Arith/IR/Arith.h"
#include "mlir/Dialect/MemRef/IR/MemRef.h"
#include "mlir/IR/Builders.h"
#include "mlir/Pass/Pass.h"

namespace xilinx::AIEX {
#define GEN_PASS_DEF_AIECPPROBECOMMANDS
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h.inc"
} // namespace xilinx::AIEX

using namespace mlir;
using namespace xilinx;
using namespace xilinx::AIEX;

namespace {

// Core tile STREAM_SWITCH_MASTER_CONFIG_DMA0: a plain configuration register.
constexpr uint32_t kCoreSwitchMasterDma0 = 0x3F004;
// Shim DMA_MM2S_1_CTRL: the channel control register of a shim channel the
// rung's data path does not use (reset value 0).
constexpr uint32_t kShimMm2s1Ctrl = 0x1D218;
// Shim DMA_BD15_0: the first word of the last shim BD.
constexpr uint32_t kShimBd15 = 0x1D1E0;

uint32_t colOf(uint32_t a) { return a >> 25; }
uint32_t rowOf(uint32_t a) { return (a >> 20) & 0x1F; }
uint32_t offOf(uint32_t a) { return a & 0xFFFFF; }

std::optional<uint32_t> constOf(Value v) {
  if (auto c = v.getDefiningOp<arith::ConstantOp>())
    if (auto i = dyn_cast<IntegerAttr>(c.getValue()))
      return (uint32_t)i.getInt();
  return std::nullopt;
}

// The first write32 / maskwrite32 / blockwrite of the device that writes
// `addr`, or null.
Operation *writtenByDevice(AIE::DeviceOp device, uint32_t addr) {
  Operation *written = nullptr;
  device.walk([&](Operation *o) {
    std::optional<uint32_t> a;
    if (auto w = dyn_cast<NpuWrite32Op>(o))
      a = constOf(w.getAddress());
    else if (auto m = dyn_cast<NpuMaskWrite32Op>(o))
      a = constOf(m.getAddress());
    else if (auto bw = dyn_cast<NpuBlockWriteOp>(o)) {
      uint32_t s = bw.getAddress();
      auto words = bw.getDataWords();
      if (!written && words && addr >= s &&
          addr < s + 4 * words.getNumElements())
        written = o;
    }
    if (!written && a && *a == addr)
      written = o;
  });
  return written;
}

struct AIECpProbeCommandsPass
    : xilinx::AIEX::impl::AIECpProbeCommandsBase<AIECpProbeCommandsPass> {
  void runOnOperation() override {
    if (clKind.empty())
      return;
    if (!llvm::is_contained(
            {"write", "mask", "maskshim", "bw", "bd", "bdpatch", "sync"},
            clKind)) {
      getOperation().emitError()
          << "cp-probe-commands: unknown kind '" << clKind << "'";
      return signalPassFailure();
    }
    for (auto device : getOperation().getOps<AIE::DeviceOp>()) {
      // The data path's first shim BD write with its host-address patch (the
      // bd/bdpatch source), searched over every sequence of the device.
      NpuBlockWriteOp bdSrc;
      NpuAddressPatchOp patchSrc;
      device.walk([&](NpuAddressPatchOp p) {
        if (bdSrc)
          return;
        for (Operation *o = p->getPrevNode(); o; o = o->getPrevNode())
          if (auto bw = dyn_cast<NpuBlockWriteOp>(o)) {
            if (rowOf(bw.getAddress()) == 0) {
              bdSrc = bw;
              patchSrc = p;
            }
            return;
          }
      });
      SmallVector<AIE::RuntimeSequenceOp> cfgs;
      StringRef suffix = clKind == "sync" ? "_data" : "_cfg";
      for (auto seq : device.getOps<AIE::RuntimeSequenceOp>())
        if (seq.getSymName().ends_with(suffix))
          cfgs.push_back(seq);
      // check every part against the unmodified device first (the guards
      // run only then: the apply round sees earlier parts' additions), then
      // add
      for (bool apply : {false, true})
        for (auto seq : cfgs)
          if (failed(rewrite(device, seq, bdSrc, patchSrc, apply)))
            return signalPassFailure();
    }
  }

  LogicalResult rewrite(AIE::DeviceOp device, AIE::RuntimeSequenceOp seq,
                        NpuBlockWriteOp bdSrc, NpuAddressPatchOp patchSrc,
                        bool apply) {
    Block &body = seq.getBody().front();
    OpBuilder b(seq.getContext());

    // sync: copies of the _data part's last sync right after it, each a
    // sync on a chain that has already completed.
    if (clKind == "sync") {
      NpuSyncOp src;
      for (Operation &o : body)
        if (auto s = dyn_cast<NpuSyncOp>(&o))
          src = s;
      if (!src)
        return seq.emitError() << "cp-probe-commands: no npu.sync in the part";
      if (!apply)
        return success();
      b.setInsertionPointAfter(src);
      for (int i = 0; i < clCount; ++i)
        b.clone(*src.getOperation());
      return success();
    }

    if (clKind == "write" || clKind == "mask" || clKind == "maskshim") {
      NpuWrite32Op src;
      for (Operation &o : body)
        if (auto w = dyn_cast<NpuWrite32Op>(&o)) {
          auto a = constOf(w.getAddress());
          if (a && rowOf(*a) >= 2 && offOf(*a) == kCoreSwitchMasterDma0 &&
              constOf(w.getValue())) {
            src = w;
            break;
          }
        }
      if (!src)
        return seq.emitError() << "cp-probe-commands: no write32 to a core "
                                  "tile's STREAM_SWITCH_MASTER_CONFIG_DMA0";
      uint32_t addr = *constOf(src.getAddress());
      uint32_t value = *constOf(src.getValue());
      if (clKind == "maskshim") {
        addr = (colOf(addr) << 25) | kShimMm2s1Ctrl;
        value = 0;
        // the target must be a register nothing in the device writes
        if (Operation *w = apply ? nullptr : writtenByDevice(device, addr)) {
          auto d = seq.emitError() << "cp-probe-commands: maskshim target "
                                   << addr << " is written by the design";
          d.attachNote(w->getLoc()) << "written here: " << *w;
          return d;
        }
      }
      if (!apply)
        return success();
      b.setInsertionPointAfter(src);
      auto c = [&](uint32_t v) {
        return arith::ConstantOp::create(b, src.getLoc(),
                                         b.getI32IntegerAttr(v))
            .getResult();
      };
      for (int i = 0; i < clCount; ++i) {
        if (clKind == "write")
          NpuWrite32Op::create(b, src.getLoc(), c(addr), c(value), nullptr,
                               nullptr, nullptr);
        else
          NpuMaskWrite32Op::create(b, src.getLoc(), c(addr), c(value),
                                   c(0xFFFFFFFF), nullptr, nullptr, nullptr);
      }
      return success();
    }

    if (clKind == "bw") {
      NpuBlockWriteOp src;
      for (Operation &o : body)
        if (auto bw = dyn_cast<NpuBlockWriteOp>(&o))
          if (bw.getDataWords() &&
              (int)bw.getDataWords().getNumElements() >= clWords) {
            src = bw;
            break;
          }
      if (!src)
        return seq.emitError() << "cp-probe-commands: no blockwrite of at "
                               << clWords << " words or more";
      if (!apply)
        return success();
      // the source's first `words` words, in a global of their own
      auto words = llvm::to_vector(src.getDataWords().getValues<APInt>());
      words.resize(clWords);
      auto type = MemRefType::get({clWords}, b.getI32Type());
      std::string name =
          ("cp_probe_bw_" + seq.getSymName() + "_" + Twine(clWords)).str();
      b.setInsertionPoint(seq);
      memref::GlobalOp::create(
          b, src.getLoc(), name, b.getStringAttr("private"), type,
          DenseIntElementsAttr::get(
              RankedTensorType::get({clWords}, b.getI32Type()), words),
          /*constant=*/true, /*alignment=*/nullptr);
      b.setInsertionPointAfter(src);
      for (int i = 0; i < clCount; ++i) {
        auto g = memref::GetGlobalOp::create(b, src.getLoc(), type, name);
        NpuBlockWriteOp::create(b, src.getLoc(), src.getAddressAttr(), g,
                                nullptr, nullptr, nullptr);
      }
      return success();
    }

    // bd / bdpatch: the data path's BD written to shim BD 15 of the same
    // column, never pushed; bdpatch adds the BD's host-address patch.
    if (!bdSrc)
      return seq.emitError()
             << "cp-probe-commands: no shim BD blockwrite with an address "
                "patch in the device";
    uint32_t bd = (colOf(bdSrc.getAddress()) << 25) | kShimBd15;
    if (Operation *w = apply ? nullptr : writtenByDevice(device, bd)) {
      auto d = seq.emitError()
               << "cp-probe-commands: shim BD 15 is written by the design";
      d.attachNote(w->getLoc()) << "written here: " << *w;
      return d;
    }
    uint32_t patchWord = patchSrc.getAddr() - bdSrc.getAddress();
    auto type = cast<MemRefType>(bdSrc.getData().getType());
    auto global = bdSrc.getData().getDefiningOp<memref::GetGlobalOp>();
    if (!global)
      return seq.emitError() << "cp-probe-commands: the BD source's data is "
                                "not a memref.get_global";
    if (!apply)
      return success();
    b.setInsertionPointToEnd(&body);
    for (int i = 0; i < clCount; ++i) {
      auto g = memref::GetGlobalOp::create(b, bdSrc.getLoc(), type,
                                           global.getName());
      NpuBlockWriteOp::create(b, bdSrc.getLoc(), b.getUI32IntegerAttr(bd), g,
                              nullptr, nullptr, nullptr);
      if (clKind == "bdpatch") {
        auto plus = arith::ConstantOp::create(b, patchSrc.getLoc(),
                                              b.getI32IntegerAttr(0));
        NpuAddressPatchOp::create(
            b, patchSrc.getLoc(), b.getUI32IntegerAttr(bd + patchWord),
            /*addr_val=*/Value(), patchSrc.getArgIdxAttr(), plus);
      }
    }
    return success();
  }
};

} // namespace

std::unique_ptr<OperationPass<ModuleOp>> AIEX::createAIECpProbeCommandsPass() {
  return std::make_unique<AIECpProbeCommandsPass>();
}
