//===- AIECtrlPktCoreStartCheck.cpp ----------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// The precondition of --ctrlpkt-merge-enable (cleanup spec, G1): a core may be
// enabled at the tail of its own column's config chain, before the other
// columns' configurations have drained, only if it cannot do anything before
// host-fed data reaches it, and that data is issued after every delivery
// epoch. This pass proves it per core and marks a proved core
// `ctrl_pkt_core_gated`; aie-expand-load-pdi carries the mark to the core's
// enable packet and aie-ctrl-packet-to-dma merges only fully marked
// configurations.
//
//===----------------------------------------------------------------------===//

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIEX/IR/AIEXDialect.h"
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h"

#include "mlir/Dialect/Arith/IR/Arith.h"
#include "mlir/Dialect/Func/IR/FuncOps.h"
#include "mlir/Dialect/SCF/IR/SCF.h"
#include "mlir/Dialect/Utils/StaticValueUtils.h"
#include "mlir/Interfaces/SideEffectInterfaces.h"
#include "mlir/Interfaces/ViewLikeInterface.h"
#include "mlir/Pass/Pass.h"

#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/DenseSet.h"
#include "llvm/Support/FormatVariadic.h"

#include <map>
#include <optional>
#include <set>
#include <string>

namespace xilinx::AIEX {
#define GEN_PASS_DEF_AIECTRLPKTCORESTARTCHECK
#include "aie/Dialect/AIEX/Transforms/AIEXPasses.h.inc"
} // namespace xilinx::AIEX

using namespace mlir;
using namespace xilinx;
using namespace xilinx::AIE;

namespace {

// std::nullopt: proved; otherwise the reason it is not.
using Verdict = std::optional<std::string>;

struct Checker {
  DeviceOp device;

  explicit Checker(DeviceOp device) : device(device) {}

  // Every Release of a lock.
  DenseMap<Value, SmallVector<UseLockOp>> releases;
  // Locks an aiex.set_lock writes.
  DenseSet<Value> hostSet;
  // (tile, MM2S?, channel) -> the BD blocks of that channel's chains.
  std::map<std::tuple<Operation *, bool, int>, SmallVector<Block *>> chanBlocks;
  // BD block -> (MM2S?, channel).
  DenseMap<Block *, std::pair<bool, int>> blockChan;
  // (tile, S2MM channel) -> sources (tile, MM2S channel); a null tile is a
  // non-DMA source port.
  std::map<std::pair<Operation *, int>,
           SmallVector<std::pair<Operation *, int>>>
      dmaSources;
  // Runtime-driven shim MM2S channels.
  std::set<std::pair<Operation *, int>> hostMM2S;
  // Shims with an aie.shim_dma.
  DenseSet<Operation *> staticShims;
  // Tiles a runtime-sequence MMIO write targets.
  std::set<std::pair<int, int>> hostTiles;
  // Why a host op's target is unknown ("" if none).
  std::string hostUnresolved;
  // Why a lock is not resolved to one aie.lock ("" if none). Releases and
  // set_locks are keyed on the aie.lock result, so a lock reached through any
  // other value (arith.select, an iter_arg, a function argument) would be
  // unseen: such a device's cores are all refused.
  std::string lockUnresolved;
  // Tiles whose core port or cascade is the source of a flow.
  DenseSet<Operation *> coreSends;
  // Tiles (col, row) whose buffers or locks a core of another device in the
  // module, on another tile, names.
  std::set<std::pair<int, int>> foreignReach;

  DenseMap<Operation *, Verdict> coreMemo;
  DenseMap<std::pair<Operation *, Operation *>, Verdict> bufferMemo;
  DenseMap<Value, Verdict> lockMemo;
  DenseSet<Operation *> coreBusy;
  DenseSet<Value> lockBusy;

  // The aie.lock a lock operand names, or null if it is not one directly.
  static LockOp lockOf(Value lock) {
    return dyn_cast_or_null<LockOp>(lock.getDefiningOp());
  }

  // Whether a runtime sequence runs in the same entry as this device: one of
  // the device's own, or one that configures it (aiex.configure) or loads its
  // PDI (aiex.npu.load_pdi). Sequences that neither belong to nor reference
  // the device run in other entries and are ignored.
  bool inScope(RuntimeSequenceOp seq) {
    if (seq->getParentOfType<DeviceOp>() == device)
      return true;
    StringRef name = device.getSymName();
    bool refs = false;
    seq.walk([&](Operation *op) {
      if (auto c = dyn_cast<AIEX::ConfigureOp>(op))
        refs |= c.getSymbol() == name;
      else if (auto l = dyn_cast<AIEX::NpuLoadPdiOp>(op))
        refs |= l.getDeviceRef() && *l.getDeviceRef() == name;
    });
    return refs;
  }

  void unresolved(std::string why) {
    if (hostUnresolved.empty())
      hostUnresolved = std::move(why);
  }

  // Host ops of every in-scope runtime sequence. An MMIO write targets the
  // tile its column/row attributes, or its buffer symbol resolved in this
  // device, name. A set_lock of one of this device's locks is recorded per
  // lock; one of another device's locks (a sequence that configures this
  // device) counts as a host write to that lock's tile, since tiles are shared
  // by coordinates across configurations.
  void collectHostOps() {
    SmallVector<RuntimeSequenceOp> seqs;
    if (auto module = device->getParentOfType<ModuleOp>())
      module.walk([&](RuntimeSequenceOp seq) {
        if (inScope(seq))
          seqs.push_back(seq);
      });
    else
      device.walk([&](RuntimeSequenceOp seq) { seqs.push_back(seq); });
    for (RuntimeSequenceOp seq : seqs) {
      seq.walk([&](Operation *op) {
        if (auto s = dyn_cast<AIEX::SetLockOp>(op)) {
          LockOp l = lockOf(s.getLock());
          if (!l)
            unresolved("a host set_lock not resolved to aie.lock");
          else if (l->getParentOfType<DeviceOp>() == device)
            hostSet.insert(s.getLock());
          else
            hostTiles.insert({l.getTileOp().getCol(), l.getTileOp().getRow()});
          return;
        }
        if (!isa<AIEX::NpuWrite32Op, AIEX::NpuMaskWrite32Op,
                 AIEX::NpuBlockWriteOp>(op))
          return;
        std::optional<int> col, row;
        if (auto c = op->getAttrOfType<IntegerAttr>("column"))
          col = c.getInt();
        if (auto r = op->getAttrOfType<IntegerAttr>("row"))
          row = r.getInt();
        if (auto b = op->getAttrOfType<FlatSymbolRefAttr>("buffer"))
          if (auto buf = device.lookupSymbol<BufferOp>(b.getValue())) {
            col = buf.getTileOp().getCol();
            row = buf.getTileOp().getRow();
          }
        if (col && row)
          hostTiles.insert({*col, *row});
        else
          unresolved("a host MMIO write not resolved to a tile");
      });
      // Any other runtime-sequence op that can touch device state and is not a
      // data-movement op is outside the model: refuse the device's cores.
      for (Operation &op : seq.getBody().front()) {
        if (auto c = dyn_cast<AIEX::ConfigureOp>(op)) {
          // Inside a configure region only aiex.run (its sequence is scanned
          // on its own) and effect-free ops are modelled.
          c.getBody().walk([&](Operation *in) {
            if (in == c.getOperation() || in->getParentOp() != c)
              return;
            if (!isa<AIEX::RunOp>(in) && !isMemoryEffectFree(in))
              unresolved(llvm::formatv("an unmodelled op in an aiex.configure "
                                       "region: {0}",
                                       in->getName().getStringRef())
                             .str());
          });
          continue;
        }
        // A scratchpad parameter sync hands the core its parameters from the
        // host on each dispatch and then releases the core's lock. Those host
        // writes are not ordered after the configuration's control packets,
        // so the device's cores keep their enable phase.
        if (isa<AIEX::NpuCreateScratchpadOp, AIEX::NpuUpdateFromScratchpadOp>(
                op)) {
          unresolved("a host parameter sync (scratchpad), not ordered after "
                     "the configuration");
          continue;
        }
        if (!isa<AIEX::NpuWrite32Op, AIEX::NpuMaskWrite32Op,
                 AIEX::NpuBlockWriteOp, AIEX::SetLockOp,
                 AIEX::DMAConfigureTaskForOp, AIEX::DMAStartTaskOp,
                 AIEX::DMAAwaitTaskOp, AIEX::DMAFreeTaskOp,
                 AIEX::NpuDmaMemcpyNdOp, AIEX::NpuDmaWaitOp, AIEX::NpuSyncOp,
                 AIEX::NpuLoadPdiOp>(op) &&
            !isMemoryEffectFree(&op))
          unresolved(llvm::formatv("an unmodelled runtime-sequence op: {0}",
                                   op.getName().getStringRef())
                         .str());
      }
    }
  }

  void collect() {
    device.walk([&](Operation *op) {
      Value l;
      if (auto u = dyn_cast<UseLockOp>(op))
        l = u.getLock();
      else if (auto s = dyn_cast<AIEX::SetLockOp>(op))
        l = s.getLock();
      else
        return;
      if (!lockOf(l) && lockUnresolved.empty())
        lockUnresolved = llvm::formatv("a lock not resolved to aie.lock: {0}",
                                       op->getName().getStringRef())
                             .str();
    });
    device.walk([&](LockOp l) {
      for (Operation *user : l->getUsers())
        if (!isa<UseLockOp, AIEX::SetLockOp>(user) && lockUnresolved.empty())
          lockUnresolved = llvm::formatv("a lock passed to a non-lock op: {0}",
                                         user->getName().getStringRef())
                               .str();
    });
    device.walk([&](UseLockOp u) {
      if (u.release())
        releases[u.getLock()].push_back(u);
    });
    collectHostOps();
    device.walk(
        [&](ShimDMAOp s) { staticShims.insert(s.getTile().getDefiningOp()); });
    auto chains = [&](Operation *dma, Operation *tile) {
      dma->walk([&](DMAStartOp s) {
        bool mm2s = s.isSend();
        int ch = s.getChannelIndex();
        SmallVector<Block *> work{s.getDest()};
        DenseSet<Block *> seen;
        while (!work.empty()) {
          Block *b = work.pop_back_val();
          if (!seen.insert(b).second)
            continue;
          chanBlocks[{tile, mm2s, ch}].push_back(b);
          blockChan[b] = {mm2s, ch};
          if (auto nb = dyn_cast<NextBDOp>(b->getTerminator()))
            work.push_back(nb.getDest());
        }
      });
    };
    device.walk([&](MemOp m) { chains(m, m.getTile().getDefiningOp()); });
    device.walk(
        [&](MemTileDMAOp m) { chains(m, m.getTile().getDefiningOp()); });
    device.walk([&](FlowOp f) {
      if (f.getDestBundle() != WireBundle::DMA)
        return;
      Operation *src = f.getSourceBundle() == WireBundle::DMA
                           ? f.getSource().getDefiningOp()
                           : nullptr;
      dmaSources[{f.getDest().getDefiningOp(), (int)f.getDestChannel()}]
          .push_back({src, (int)f.getSourceChannel()});
    });
    device.walk([&](PacketFlowOp p) {
      SmallVector<std::pair<Operation *, int>> srcs;
      for (auto s : p.getOps<PacketSourceOp>())
        srcs.push_back({s.getBundle() == WireBundle::DMA
                            ? s.getTile().getDefiningOp()
                            : nullptr,
                        (int)s.getChannel()});
      for (auto d : p.getOps<PacketDestOp>())
        if (d.getBundle() == WireBundle::DMA)
          for (auto s : srcs)
            dmaSources[{d.getTile().getDefiningOp(), (int)d.getChannel()}]
                .push_back(s);
    });
    device.walk([&](ShimDMAAllocationOp a) {
      if (a.getChannelDir() == DMAChannelDir::MM2S)
        hostMM2S.insert(
            {a.getTile().getDefiningOp(), (int)a.getChannelIndex()});
    });
    device.walk([&](FlowOp f) {
      if (f.getSourceBundle() == WireBundle::Core)
        coreSends.insert(f.getSource().getDefiningOp());
    });
    device.walk([&](PacketSourceOp s) {
      if (s.getBundle() == WireBundle::Core)
        coreSends.insert(s.getTile().getDefiningOp());
    });
    device.walk([&](CascadeFlowOp c) {
      coreSends.insert(c.getSourceTile().getDefiningOp());
    });
    if (auto module = device->getParentOfType<ModuleOp>())
      module.walk([&](CoreOp c) {
        if (c->getParentOfType<DeviceOp>() == device)
          return;
        TileOp ct = c.getTileOp();
        c.walk([&](Operation *op) {
          for (Value v : op->getOperands()) {
            TileOp t;
            if (auto b = v.getDefiningOp<BufferOp>())
              t = b.getTileOp();
            else if (auto l = v.getDefiningOp<LockOp>())
              t = l.getTileOp();
            if (t && (t.getCol() != ct.getCol() || t.getRow() != ct.getRow()))
              foreignReach.insert({t.getCol(), t.getRow()});
          }
        });
      });
  }

  static std::optional<int> constant(UseLockOp u) {
    if (auto c = u.getValue().getDefiningOp<arith::ConstantOp>())
      if (auto i = dyn_cast<IntegerAttr>(c.getValue()))
        return (int)i.getInt();
    return std::nullopt;
  }

  // Whether an acquire cannot succeed on the lock's initial value (init < v:
  // with init >= v a decrementing acquire elsewhere can reach v with no
  // release); nullopt if the value or the initial value is unknown.
  std::optional<bool> gates(UseLockOp u) {
    std::optional<int> v = constant(u);
    LockOp l = lockOf(u.getLock());
    if (!l)
      return std::nullopt;
    TileOp t = l.getTileOp();
    std::optional<int> init;
    if (auto i = l.getInit())
      init = *i;
    else if (!t.isShimTile() && t.getCoreOp())
      // initLocks zeroes the locks of tiles with a core (AIERT.cpp:684).
      init = 0;
    if (!v || !init)
      return std::nullopt;
    return *init < *v;
  }

  static bool nonBlocking(UseLockOp u) {
    return u.getBlocking() && *u.getBlocking() == LockBlocking::NonBlocking;
  }

  // Whether an access to buffer `b` before `core`'s gating acquire gives the
  // result it gives after a late enable: `b` is on the core's tile, which has
  // landed before the enable, and nothing else touches it until the core
  // passes its gate. Every DMA BD on `b` acquires an own-tile lock that cannot
  // succeed on its initial value and that only `core` releases (after its
  // gate, since no release may precede it), no other op names `b`, and no core
  // of another configuration in the module, which nothing orders against this
  // core's start, reaches the tile's memory.
  Verdict guardedBuffer(BufferOp b, CoreOp core) {
    std::pair<Operation *, Operation *> key{b.getOperation(),
                                            core.getOperation()};
    if (auto it = bufferMemo.find(key); it != bufferMemo.end())
      return it->second;
    return bufferMemo[key] = guardedBufferImpl(b, core);
  }

  Verdict guardedBufferImpl(BufferOp b, CoreOp core) {
    TileOp t = core.getTileOp();
    if (b.getTileOp() != t)
      return std::string("an access to another tile's buffer before the "
                         "gating acquire");
    if (foreignReach.count({t.getCol(), t.getRow()}))
      return std::string("a core of another configuration reaches the tile's "
                         "memory");
    for (Operation *user : b->getUsers()) {
      if (core->isAncestor(user))
        continue;
      if (!isa<DMABDOp>(user))
        return llvm::formatv("a pre-gate buffer also used by {0}",
                             user->getName().getStringRef())
            .str();
      UseLockOp acq;
      for (UseLockOp u : user->getBlock()->getOps<UseLockOp>())
        if (u.acquire() || u.acquireGE()) {
          acq = u;
          break;
        }
      if (!acq || !acq.getAcqEn() || nonBlocking(acq))
        return std::string("a BD on a pre-gate buffer that does not wait");
      LockOp l = lockOf(acq.getLock());
      if (!l || l.getTileOp() != t)
        return std::string("a BD on a pre-gate buffer that does not wait on "
                           "an own-tile lock");
      std::optional<bool> g = gates(acq);
      if (!g || !*g || hostSet.contains(acq.getLock()))
        return std::string("a BD on a pre-gate buffer that does not wait");
      for (UseLockOp r : releases.lookup(acq.getLock()))
        if (!core->isAncestor(r))
          return std::string("a BD on a pre-gate buffer whose lock another "
                             "agent releases");
    }
    return std::nullopt;
  }

  // Whether a memref value is a view or a select of guarded buffers.
  Verdict guardedMemref(Value v, CoreOp core) {
    if (auto b = v.getDefiningOp<BufferOp>())
      return guardedBuffer(b, core);
    Operation *def = v.getDefiningOp();
    if (auto view = dyn_cast_or_null<ViewLikeOpInterface>(def))
      return guardedMemref(view.getViewSource(), core);
    if (auto sel = dyn_cast_or_null<arith::SelectOp>(def)) {
      if (Verdict r = guardedMemref(sel.getTrueValue(), core))
        return r;
      return guardedMemref(sel.getFalseValue(), core);
    }
    if (def && isa<scf::IndexSwitchOp, scf::IfOp>(def)) {
      unsigned i = cast<OpResult>(v).getResultNumber();
      for (Region &r : def->getRegions())
        for (Block &blk : r)
          if (Verdict rv =
                  guardedMemref(blk.getTerminator()->getOperand(i), core))
            return rv;
      return std::nullopt;
    }
    return std::string("a memref not resolved to an aie.buffer before the "
                       "gating acquire");
  }

  // One op before the gating acquire. Effect-free ops pass; an op that
  // touches memory passes when every memref it touches is guarded; a call to
  // an external function passes when every memref it is given is guarded and
  // the core sends on no stream or cascade, since a kernel reaches the array
  // only through its arguments, the core's routed ports and lock intrinsics,
  // and lock intrinsics are outside the check for every core.
  Verdict preGate(Operation &op, CoreOp core) {
    if (isa<UseLockOp>(op))
      return std::string("a lock op inside a region before the gating acquire");
    if (auto call = dyn_cast<func::CallOp>(op)) {
      auto callee = SymbolTable::lookupNearestSymbolFrom<func::FuncOp>(
          call, call.getCalleeAttr());
      if (!callee || !callee.isExternal())
        return std::string(
            "a call to a function with a body before the gating acquire");
      if (coreSends.contains(core.getTileOp().getOperation()))
        return std::string("a call before the gating acquire on a core that "
                           "sends on a stream or cascade");
      for (Value v : call.getOperands())
        if (isa<BaseMemRefType>(v.getType()))
          if (Verdict r = guardedMemref(v, core))
            return r;
      return std::nullopt;
    }
    if (op.getNumRegions()) {
      if (!op.hasTrait<OpTrait::HasRecursiveMemoryEffects>())
        return llvm::formatv("a region op before the gating acquire: {0}",
                             op.getName().getStringRef())
            .str();
      for (Region &r : op.getRegions())
        for (Block &blk : r)
          for (Operation &in : blk)
            if (!in.hasTrait<OpTrait::IsTerminator>() || in.getNumRegions())
              if (Verdict v = preGate(in, core))
                return v;
      return std::nullopt;
    }
    if (isMemoryEffectFree(&op)) {
      // An op declared Pure can still read memory through a memref operand
      // (aievec.upd); a view (collapse_shape, subview, reinterpret_cast,
      // cast) only computes an address, and any access through it is checked
      // on its own.
      if (isa<ViewLikeOpInterface>(op))
        return std::nullopt;
      for (Value v : op.getOperands())
        if (isa<BaseMemRefType>(v.getType()))
          if (Verdict r = guardedMemref(v, core))
            return llvm::formatv("a memref operand before the gating acquire: "
                                 "{0}: {1}",
                                 op.getName().getStringRef(), *r)
                .str();
      return std::nullopt;
    }
    auto effecting = dyn_cast<MemoryEffectOpInterface>(op);
    SmallVector<MemoryEffects::EffectInstance> effects;
    if (effecting)
      effecting.getEffects(effects);
    if (!effecting || effects.empty())
      return llvm::formatv("a side effect before the gating acquire: {0}",
                           op.getName().getStringRef())
          .str();
    for (const MemoryEffects::EffectInstance &e : effects) {
      Value v = e.getValue();
      if (!v || !isa<BaseMemRefType>(v.getType()))
        return llvm::formatv("a side effect before the gating acquire: {0}",
                             op.getName().getStringRef())
            .str();
      if (Verdict r = guardedMemref(v, core))
        return r;
    }
    return std::nullopt;
  }

  // Walk one block in program order until the gating acquire (sets `gate`).
  Verdict walk(Block &b, CoreOp core, UseLockOp &gate) {
    Operation *tile = core.getTileOp().getOperation();
    for (Operation &op : b) {
      if (auto u = dyn_cast<UseLockOp>(op)) {
        if (u.release())
          return std::string("a release before the gating acquire");
        LockOp l = lockOf(u.getLock());
        if (!l)
          return std::string("a lock not resolved to aie.lock");
        if (l.getTileOp().getOperation() != tile)
          return std::string("a lock on another tile");
        if (nonBlocking(u))
          return std::string("a non-blocking acquire");
        std::optional<bool> g = gates(u);
        if (!g)
          return std::string(
              "a lock value or initial value that is not a constant");
        if (*g) {
          gate = u;
          return std::nullopt;
        }
        continue; // a non-gating acquire of an own-tile lock
      }
      if (auto f = dyn_cast<scf::ForOp>(op)) {
        std::optional<int64_t> lb = getConstantIntValue(f.getLowerBound());
        std::optional<int64_t> ub = getConstantIntValue(f.getUpperBound());
        bool runs =
            lb && ub &&
            (f.getUnsignedCmp() ? (uint64_t)*lb < (uint64_t)*ub : *lb < *ub);
        if (!runs)
          return std::string(
              "a loop that may not run before the gating acquire");
        return walk(*f.getBody(), core, gate);
      }
      if (op.hasTrait<OpTrait::IsTerminator>())
        break;
      if (Verdict v = preGate(op, core))
        return v;
    }
    return std::string("no gating acquire");
  }

  Verdict coreProved(CoreOp core) {
    Operation *key = core.getOperation();
    if (auto it = coreMemo.find(key); it != coreMemo.end())
      return it->second;
    if (!coreBusy.insert(key).second)
      return std::string("a cycle through a core");
    Verdict v;
    UseLockOp gate;
    TileOp t = core.getTileOp();
    if (core.getElfFile())
      v = std::string("a core given as elf_file");
    else if (!lockUnresolved.empty())
      v = lockUnresolved;
    else if (!hostUnresolved.empty())
      v = hostUnresolved;
    else if (hostTiles.count({t.getCol(), t.getRow()}))
      v = std::string("a host MMIO write to the core's tile");
    else if ((v = walk(core.getBody().front(), core, gate)))
      ;
    else
      v = lockFed(gate.getLock());
    coreBusy.erase(key);
    return coreMemo[key] = v;
  }

  // An MM2S BD runs only after its acquire, which must be enabled, on the BD's
  // own tile (its init and the channel start land in that tile's stream order),
  // and gate on a host-fed lock.
  Verdict bdFed(Block *b) {
    Operation *tile = b->getParentOp()->getOperand(0).getDefiningOp();
    for (UseLockOp u : b->getOps<UseLockOp>())
      if (u.acquire() || u.acquireGE()) {
        if (!u.getAcqEn() || nonBlocking(u))
          return std::string("a BD acquire that does not wait");
        LockOp l = lockOf(u.getLock());
        if (!l)
          return std::string("a lock not resolved to aie.lock");
        if (l.getTileOp().getOperation() != tile)
          return std::string("a BD acquire of another tile's lock");
        TileOp bt = cast<TileOp>(tile);
        if (hostTiles.count({bt.getCol(), bt.getRow()}))
          return std::string("a host MMIO write to a relay DMA's tile");
        std::optional<bool> g = gates(u);
        if (!g || !*g)
          return std::string("a BD whose acquire does not wait");
        return lockFed(u.getLock());
      }
    return std::string("a BD with no acquire");
  }

  // An S2MM releaser BD must move a known, nonzero length: whether a
  // zero-length BD completes with no data is not modelled.
  Verdict s2mmLength(Block *b) {
    auto bds = b->getOps<DMABDOp>();
    if (bds.empty())
      return std::string("an S2MM BD block with no aie.dma_bd");
    for (DMABDOp bd : bds) {
      std::optional<int64_t> len = bd.getConstantLen();
      if (!len && !bd.getLen())
        if (auto t = dyn_cast<MemRefType>(bd.getBuffer().getType());
            t && t.hasStaticShape())
          len = t.getNumElements();
      if (!len)
        return std::string("an S2MM BD whose length is not a constant");
      if (*len <= 0)
        return std::string("a zero-length S2MM BD");
    }
    return std::nullopt;
  }

  // An S2MM BD completes only when data arrives on its channel.
  Verdict s2mmFed(Operation *tile, int ch) {
    auto it = dmaSources.find({tile, ch});
    if (it == dmaSources.end() || it->second.empty())
      return std::string("an S2MM channel no flow feeds");
    for (auto [src, sch] : it->second) {
      if (!src)
        return std::string("an S2MM channel fed from a non-DMA port");
      if (cast<TileOp>(src).isShimTile()) {
        if (!hostMM2S.count({src, sch}) || staticShims.contains(src))
          return std::string(
              "a shim MM2S channel the runtime sequence does not drive");
        continue;
      }
      auto cb = chanBlocks.find({src, true, sch});
      if (cb == chanBlocks.end())
        return std::string("an MM2S source channel with no BD chain");
      for (Block *b : cb->second)
        if (Verdict v = bdFed(b))
          return v;
    }
    return std::nullopt;
  }

  Verdict lockFed(Value lock) {
    if (auto it = lockMemo.find(lock); it != lockMemo.end())
      return it->second;
    if (!lockBusy.insert(lock).second)
      return std::string("a cycle through a lock");
    Verdict v = lockFedImpl(lock);
    lockBusy.erase(lock);
    return lockMemo[lock] = v;
  }

  Verdict lockFedImpl(Value lock) {
    if (hostSet.contains(lock))
      return std::string("released by a host set_lock (runtime parameter)");
    auto it = releases.find(lock);
    if (it == releases.end())
      return std::string("no releaser");
    for (UseLockOp r : it->second) {
      if (auto c = r->getParentOfType<CoreOp>()) {
        if (Verdict v = coreProved(c)) {
          TileOp t = c.getTileOp();
          return llvm::formatv("released by core ({0}, {1}), not proved",
                               t.getCol(), t.getRow())
              .str();
        }
        continue;
      }
      auto bc = blockChan.find(r->getBlock());
      if (bc == blockChan.end())
        return std::string("a releaser outside a core or a DMA BD chain");
      Operation *dma = r->getParentOp();
      Operation *tile = dma->getOperand(0).getDefiningOp();
      if (!bc->second.first)
        if (Verdict v = s2mmLength(r->getBlock()))
          return v;
      Verdict v = bc->second.first ? bdFed(r->getBlock())
                                   : s2mmFed(tile, bc->second.second);
      if (v)
        return v;
    }
    return std::nullopt;
  }
};

struct AIECtrlPktCoreStartCheckPass
    : xilinx::AIEX::impl::AIECtrlPktCoreStartCheckBase<
          AIECtrlPktCoreStartCheckPass> {
  void runOnOperation() override {
    // A module pass: each device's checker reads the runtime sequences of the
    // other devices that configure it, so no device may be mutated
    // concurrently by a device-nested pass while it runs.
    getOperation().walk([&](DeviceOp device) { check(device); });
  }

  void check(DeviceOp device) {
    Checker c(device);
    c.collect();
    device.walk([&](CoreOp core) {
      TileOp t = core.getTileOp();
      if (Verdict v = c.coreProved(core)) {
        core->removeAttr(kCtrlPktCoreGatedAttr);
        core.emitRemark() << "ctrl-pkt merge-enable: core (" << t.getCol()
                          << ", " << t.getRow() << ") not proved gated: " << *v;
      } else {
        core->setAttr(kCtrlPktCoreGatedAttr, UnitAttr::get(&getContext()));
      }
    });
  }
};

} // namespace

std::unique_ptr<OperationPass<ModuleOp>>
xilinx::AIEX::createAIECtrlPktCoreStartCheckPass() {
  return std::make_unique<AIECtrlPktCoreStartCheckPass>();
}
