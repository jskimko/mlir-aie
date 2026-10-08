//===- RuleAwareAutoPacketize.h --------------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// Router-driven retry of the auto-packetize choices (the ctrlpkt flow).
//
// `aie-auto-packetize-control-ingress` makes two static choices per shim
// column before any routing: the control trunk channel K and, when the column
// is saturated, which circuit leg is packetized onto K. Neither sees the
// switchbox rule budget. A packet-rule overflow (more than 4 rules at a slave
// port) therefore surfaced only later, as a router failure, even when another
// choice would have fit.
//
// This action is the `input_with_addresses.mlir` edge for that flow. It runs
// the edge's own pipeline with every column on its first candidate (the pass's
// own choice), then routes a clone of the result, which is what the
// `input_physical.mlir` edge will do next. When the router stops on a
// packet-rule overflow (the `aie.rule_overflow` attribute the router puts on
// the op that reports it) in a column that has another candidate, that column
// moves to its next candidate and the edge's pipeline runs again from the
// unmodified input. The first result that routes is the edge's output; a
// result that routes the first time is byte-identical to the plain pipeline's.
// A failure that is not a rule overflow, or an overflow in a column with a
// single candidate, leaves the first result as the output so the next edge
// fails with the router's own diagnostic.
//
// The router tags every overflowing packet_rules op of a failing route (it
// keeps routing after the first overflow and fails at the end), and each retry
// moves EVERY column that overflowed to its next candidate at once. The
// retries are therefore bounded by the largest candidate count of any one
// column (legs x trunk channels; at most 2 x 2 on npu2, so at most 3 retries),
// not by the number of columns times the candidates. That bound assumes the
// columns fail independently: the ports a column's choice moves are its own
// shim slave port and memory-tile South input. If two columns interact,
// nothing breaks: every retry still advances at least one column, so the
// search ends within the sum of the columns' candidate counts, and a column
// out of candidates ends it with the error below.
//
// The route of the result that routes is kept (RoutedCache) and handed to the
// next edge, so a build that routes the first time routes once, as it did
// before: no extra route. Only a rejected candidate costs a route.
//
// Tight control coverage (--ctrlpkt-overlay-coverage=tight, the default) closes
// a second loop at the same edge. The control overlay then covers only the
// columns the designs occupy, but it is routed before the designs, and the
// router may configure a switchbox in another column as a detour; a
// configuration that writes there would need control ingress the overlay does
// not give. After a route that succeeds, every column in which any device
// configures a tile (cores, DMAs, locks, buffers, shim muxes, and switchboxes
// with a connection that is not the overlay's own, so relay-only tiles count)
// must be a column the device's control routes reach (a TileControl
// destination). Each column that is not is added to the overlay pass's
// cover-columns and the edge runs again from the unmodified input. Each retry
// adds a column, so the loop ends within the device's column count; a result
// whose configured columns are all covered is the output, with a remark per
// added column.
//
//===----------------------------------------------------------------------===//

#ifndef AIECC_RULE_AWARE_AUTO_PACKETIZE_H
#define AIECC_RULE_AWARE_AUTO_PACKETIZE_H

#include "Actions.h"
#include "IRTransforms.h"

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIE/Transforms/AIEPasses.h"

#include "mlir/IR/Diagnostics.h"

#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/MapVector.h"

#include "llvm/Support/xxhash.h"

#include <atomic>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <string>
#include <vector>

namespace xilinx::aiecc {

// Every diagnostic a scope emitted, in order, for replay or for dropping.
struct Captured {
  struct Note {
    mlir::Location loc;
    std::string text;
  };
  struct Diag {
    mlir::Location loc;
    mlir::DiagnosticSeverity severity;
    std::string text;
    std::vector<Note> notes;
  };
  mlir::MLIRContext *ctx;
  std::vector<Diag> diags;
  mlir::DiagnosticEngine::HandlerID id;
  explicit Captured(mlir::MLIRContext *c) : ctx(c) {
    id = ctx->getDiagEngine().registerHandler([this](mlir::Diagnostic &d) {
      Diag out{d.getLocation(), d.getSeverity(), d.str(), {}};
      for (mlir::Diagnostic &n : d.getNotes())
        out.notes.push_back({n.getLocation(), n.str()});
      diags.push_back(std::move(out));
      return mlir::success();
    });
  }
  ~Captured() { release(); }
  void release() {
    if (id) {
      ctx->getDiagEngine().eraseHandler(id);
      id = 0;
    }
  }
  void replay() {
    release();
    replayDiags(ctx, diags);
    diags.clear();
  }
  static void replayDiags(mlir::MLIRContext *ctx, std::vector<Diag> &diags) {
    for (Diag &d : diags) {
      mlir::InFlightDiagnostic ifd =
          ctx->getDiagEngine().emit(d.loc, d.severity);
      ifd << d.text;
      for (Note &n : d.notes)
        ifd.attachNote(n.loc) << n.text;
    }
  }
};

// The routed module of the result RuleAwareAutoPacketize accepted, with the
// diagnostics its routing emitted, keyed by a fingerprint of the printed text
// of that result, for CachedRouting to hand on instead of routing the same
// module again.
struct RoutedCache {
  struct Entry {
    mlir::OwningOpRef<mlir::ModuleOp> routed;
    std::vector<Captured::Diag> diags;
  };
  std::mutex mu;
  llvm::DenseMap<uint64_t, Entry> byFingerprint;
  // Every route of a whole module the two edges ran: the retry's routes of a
  // candidate set plus the routes CachedRouting ran for lack of a cached one.
  // A build that routes once has 1.
  std::atomic<int> routeInvocations{0};

  static uint64_t fingerprint(mlir::ModuleOp mod) {
    std::string text;
    llvm::raw_string_ostream os(text);
    mod.print(os);
    return llvm::xxh3_64bits(text);
  }
};

struct RuleAwareAutoPacketize {
  // Builds the edge's pipeline with the given per-column candidate ranks and
  // the candidate table out-parameter (nullptr: fail).
  using Build = std::function<std::unique_ptr<mlir::PassManager>(
      mlir::MLIRContext *, mlir::ModuleOp, const llvm::DenseMap<int, int> &,
      xilinx::AIE::AutoPacketizeCandidateTable *, llvm::ArrayRef<int>)>;
  mlir::MLIRContext *ctx;
  Build build;
  xilinx::AIE::ControlOverlayPinMode pinMode;
  // False outside the ctrlpkt flow's auto-packetization (the pass is not in
  // the pipeline then): the pipeline runs once, exactly as PassPipeline does.
  bool enabled;
  // Receives the routed module of the accepted result (nullptr: not kept).
  std::shared_ptr<RoutedCache> cache;
  // --verbose: report how many candidate routes were rejected.
  bool verbose = false;
  // --ctrlpkt-overlay-coverage=tight (default): grow the overlay's covered
  // columns until every column a device configures is covered (see above).
  bool tightCoverage = false;

  // Per device with control routes: the columns it configures that its
  // TileControl destinations do not reach, with the device and the op that
  // configures the column (for the remark).
  struct Uncovered {
    int col;
    std::string device, op;
  };
  static std::vector<Uncovered> uncoveredColumns(mlir::ModuleOp mod) {
    std::vector<Uncovered> out;
    mod.walk([&](xilinx::AIE::DeviceOp dev) {
      std::set<int> covered;
      dev.walk([&](xilinx::AIE::PacketDestOp d) {
        if (d.getBundle() == xilinx::AIE::WireBundle::TileControl)
          if (auto t = d.getTile().getDefiningOp<xilinx::AIE::TileOp>())
            covered.insert(t.colIndex());
      });
      if (covered.empty())
        return;
      std::map<int, std::string> configured;
      auto note = [&](mlir::Operation *op, mlir::Value tile) {
        auto t = tile.getDefiningOp<xilinx::AIE::TileOp>();
        if (t)
          configured.try_emplace(t.colIndex(),
                                 op->getName().getStringRef().str());
      };
      auto isOverlay = [](mlir::Operation *op) {
        return op->hasAttr("is_ctrl_pkt_overlay");
      };
      dev.walk([&](mlir::Operation *op) {
        if (auto sb = llvm::dyn_cast<xilinx::AIE::SwitchboxOp>(op)) {
          bool data = false;
          sb.walk([&](mlir::Operation *in) {
            if (llvm::isa<xilinx::AIE::ConnectOp, xilinx::AIE::MasterSetOp,
                          xilinx::AIE::PacketRuleOp>(in) &&
                !isOverlay(in))
              data = true;
          });
          if (data)
            note(op, sb.getTile());
        } else if (auto m = llvm::dyn_cast<xilinx::AIE::ShimMuxOp>(op)) {
          note(op, m.getTile());
        } else if (auto c = llvm::dyn_cast<xilinx::AIE::CoreOp>(op)) {
          note(op, c.getTile());
        } else if (auto m = llvm::dyn_cast<xilinx::AIE::MemOp>(op)) {
          note(op, m.getTile());
        } else if (auto m = llvm::dyn_cast<xilinx::AIE::MemTileDMAOp>(op)) {
          note(op, m.getTile());
        } else if (auto m = llvm::dyn_cast<xilinx::AIE::ShimDMAOp>(op)) {
          note(op, m.getTile());
        } else if (auto b = llvm::dyn_cast<xilinx::AIE::BufferOp>(op)) {
          note(op, b.getTile());
        } else if (auto l = llvm::dyn_cast<xilinx::AIE::LockOp>(op)) {
          note(op, l.getTile());
        }
      });
      for (auto &[col, what] : configured)
        if (!covered.count(col))
          out.push_back({col, dev.getSymName().str(), what});
    });
    return out;
  }

  // One router-reported overflow: the slave port and its rule counts.
  struct Overflow {
    int col, row;
    std::string device, port;
    int existing, needed, limit;
    std::string str() const {
      return llvm::formatv("{0}: tile ({1}, {2}) {3} ({4} + {5} > {6})", device,
                           col, row, port, existing, needed, limit)
          .str();
    }
  };

  static std::vector<Overflow> collectOverflows(mlir::ModuleOp mod) {
    std::vector<Overflow> out;
    mod.walk([&](xilinx::AIE::PacketRulesOp rules) {
      auto dict = rules->getAttrOfType<mlir::DictionaryAttr>(
          xilinx::AIE::kRuleOverflowAttrName);
      auto sb = rules->getParentOfType<xilinx::AIE::SwitchboxOp>();
      if (!dict || !sb)
        return;
      auto num = [&](llvm::StringRef k) {
        return (int)mlir::cast<mlir::IntegerAttr>(dict.get(k)).getInt();
      };
      auto tile = sb.getTileOp();
      auto dev = sb->getParentOfType<xilinx::AIE::DeviceOp>();
      out.push_back(
          {tile.colIndex(), tile.rowIndex(),
           dev ? dev.getSymName().str() : std::string(),
           (xilinx::AIE::stringifyWireBundle(rules.getSourceBundle()) + ":" +
            std::to_string(rules.getSourceChannel()))
               .str(),
           num("existing"), num("needed"), num("limit")});
    });
    return out;
  }

  template <typename T>
  mlir::LogicalResult
  operator()(const Item<T> &in,
             Item<mlir::OwningOpRef<mlir::ModuleOp>> &out) const {
    using Table = xilinx::AIE::AutoPacketizeCandidateTable;
    mlir::OwningOpRef<mlir::ModuleOp> base = asModule(in, ctx);
    if (!base) {
      llvm::errs() << "aiecc: RuleAwareAutoPacketize could not obtain input "
                      "module\n";
      return mlir::failure();
    }
    llvm::DenseMap<int, int> ranks;
    Table table;
    std::vector<int> cover;
    // Per added column, why (device and op), for the remark.
    std::vector<Uncovered> added;
    if (!enabled && !tightCoverage) {
      auto pm = build(ctx, *base, ranks, &table, cover);
      if (!pm) {
        llvm::errs() << "aiecc: PassPipeline builder returned null\n";
        return mlir::failure();
      }
      if (mlir::failed(pm->run(*base)))
        return mlir::failure();
      out.value = std::move(base);
      return mlir::success();
    }
    // Per column, the overflow each rejected candidate ended on, in order.
    llvm::MapVector<int, std::vector<std::pair<size_t, std::string>>> rejected;

    // A candidate rank advanced per column at most once per iteration, so the
    // search ends within 1 + (sum of candidates) iterations.
    int rejectedRoutes = 0;
    for (;;) {
      mlir::OwningOpRef<mlir::ModuleOp> trial(base.get().clone());
      Captured front(ctx);
      {
        auto pm = build(ctx, *trial, ranks, &table, cover);
        if (!pm) {
          llvm::errs() << "aiecc: PassPipeline builder returned null\n";
          return mlir::failure();
        }
        if (mlir::failed(pm->run(*trial))) {
          front.replay();
          return mlir::failure();
        }
      }

      // The router's verdict on this candidate set.
      mlir::OwningOpRef<mlir::ModuleOp> routed(trial.get().clone());
      std::vector<Overflow> overflows;
      std::vector<Captured::Diag> routingDiags;
      bool routes;
      {
        Captured routing(ctx);
        if (cache)
          cache->routeInvocations++;
        routes =
            mlir::succeeded(getRoutingPipeline(ctx, pinMode)->run(*routed));
        if (!routes)
          overflows = collectOverflows(*routed);
        routingDiags = std::move(routing.diags);
      }

      // Columns the overflow lands in that have another candidate to try.
      std::vector<int> advance;
      std::vector<int> exhausted;
      if (!routes)
        for (const Overflow &o : overflows) {
          auto t = table.find(o.col);
          if (t == table.end() || t->second.size() < 2)
            continue;
          size_t rank = ranks.lookup(o.col);
          auto &hist = rejected[o.col];
          if (hist.empty() || hist.back().first != rank)
            hist.push_back({rank, o.str()});
          if (rank + 1 < t->second.size()) {
            if (llvm::find(advance, o.col) == advance.end())
              advance.push_back(o.col);
          } else if (llvm::find(exhausted, o.col) == exhausted.end())
            exhausted.push_back(o.col);
        }

      // Tight coverage: a route that succeeds must leave no configured column
      // uncovered; otherwise cover the missing columns and run the edge again.
      if (routes && tightCoverage) {
        std::vector<Uncovered> miss = uncoveredColumns(*routed);
        bool grew = false;
        for (const Uncovered &u : miss)
          if (!llvm::is_contained(cover, u.col)) {
            cover.push_back(u.col);
            added.push_back(u);
            grew = true;
          }
        if (grew) {
          llvm::sort(cover);
          rejectedRoutes++;
          if (verbose)
            llvm::errs() << "aiecc: tight control coverage: covering "
                            "configured column(s) the overlay missed; "
                            "rejected routes so far "
                         << rejectedRoutes << "\n";
          continue;
        }
        if (!miss.empty()) {
          // A column already in cover-columns is still uncovered: the pass
          // could not cover it. Fail rather than emit unreachable packets.
          front.release();
          for (const Uncovered &u : miss)
            ctx->getDiagEngine().emit(columnLocation(*trial, u.col),
                                      mlir::DiagnosticSeverity::Error)
                << "tight control coverage: column " << u.col
                << " is configured (" << u.op << " in @" << u.device
                << ") but the control overlay does not reach it";
          return mlir::failure();
        }
      }

      if (!routes)
        rejectedRoutes++;
      if (verbose)
        llvm::errs() << "aiecc: auto-packetize: candidate set "
                     << (routes ? "routes" : "does not route")
                     << "; rejected routes so far " << rejectedRoutes
                     << " (extra routes " << rejectedRoutes << ")\n";
      if (!exhausted.empty()) {
        front.release();
        for (int col : exhausted) {
          mlir::Location loc = columnLocation(*trial, col);
          mlir::InFlightDiagnostic err =
              ctx->getDiagEngine().emit(loc, mlir::DiagnosticSeverity::Error);
          err << "no auto-packetization choice for column " << col
              << " fits the switchbox rule budget; candidates tried:";
          for (auto &[rank, why] : rejected[col]) {
            const auto &cand = table[col][rank];
            err.attachNote(loc) << describe(cand) << " overflows at " << why;
          }
        }
        return mlir::failure();
      }

      if (routes || advance.empty()) {
        // Accept: routes, or failed for a reason no other candidate answers.
        front.replay();
        if (routes)
          for (auto &kv : rejected)
            remark(*trial, kv.first, table[kv.first][ranks.lookup(kv.first)],
                   kv.second);
        if (routes)
          for (const Uncovered &u : added)
            ctx->getDiagEngine().emit(columnLocation(*trial, u.col),
                                      mlir::DiagnosticSeverity::Remark)
                << "tight control coverage: column " << u.col
                << " covered: the router configures it (" << u.op << " in @"
                << u.device << ") outside the columns the designs occupy";
        if (routes && cache) {
          RoutedCache::Entry entry{std::move(routed), std::move(routingDiags)};
          uint64_t key = RoutedCache::fingerprint(*trial);
          std::lock_guard<std::mutex> lock(cache->mu);
          cache->byFingerprint.try_emplace(key, std::move(entry));
        }
        out.value = std::move(trial);
        return mlir::success();
      }
      for (int col : advance)
        ranks[col] = ranks.lookup(col) + 1;
    }
  }

  static std::string describe(const xilinx::AIE::AutoPacketizeCandidate &c) {
    std::string s = "trunk channel " + std::to_string(c.channel);
    if (!c.leg.empty())
      s += " with leg '" + c.leg + "' packetized";
    return s;
  }

  static mlir::Location columnLocation(mlir::ModuleOp mod, int col) {
    mlir::Location loc = mod.getLoc();
    mod.walk([&](xilinx::AIE::TileOp tile) {
      if (tile.colIndex() == col && tile.rowIndex() == 0) {
        loc = tile.getLoc();
        return mlir::WalkResult::interrupt();
      }
      return mlir::WalkResult::advance();
    });
    return loc;
  }

  // A retried column's choice and what rejected the candidates before it.
  static void
  remark(mlir::ModuleOp mod, int col,
         const xilinx::AIE::AutoPacketizeCandidate &chosen,
         const std::vector<std::pair<size_t, std::string>> &rejected) {
    mlir::Location loc = columnLocation(mod, col);
    mlir::InFlightDiagnostic r = mod.getContext()->getDiagEngine().emit(
        loc, mlir::DiagnosticSeverity::Remark);
    r << "auto-packetize column " << col << ": chose " << describe(chosen)
      << "; the default choice was rejected by the router: "
      << "slave port packet rules exceed the switchbox slot limit at "
      << rejected.front().second;
    if (rejected.size() > 1) {
      r << " (next candidates rejected the same way:";
      for (size_t i = 1; i < rejected.size(); i++)
        r << " " << rejected[i].second << ";";
      r << ")";
    }
  }
};

// The `input_physical.mlir` edge: the routing pipeline, except that a module
// RuleAwareAutoPacketize already routed comes back as that routing, with the
// diagnostics the routing emitted, instead of being routed again.
struct CachedRouting {
  mlir::MLIRContext *ctx;
  xilinx::AIE::ControlOverlayPinMode pinMode;
  std::shared_ptr<RoutedCache> cache;
  bool verbose = false;

  template <typename T>
  mlir::LogicalResult
  operator()(const Item<T> &in,
             Item<mlir::OwningOpRef<mlir::ModuleOp>> &out) const {
    if (cache) {
      uint64_t key = RoutedCache::fingerprint(in.get().get());
      std::lock_guard<std::mutex> lock(cache->mu);
      auto it = cache->byFingerprint.find(key);
      if (it != cache->byFingerprint.end()) {
        out.value = std::move(it->second.routed);
        Captured::replayDiags(ctx, it->second.diags);
        cache->byFingerprint.erase(it);
        if (verbose)
          llvm::errs() << "aiecc: routing: " << cache->routeInvocations.load()
                       << " route invocation(s) of the module (1 is the "
                          "minimum); the last one reused\n";
        return mlir::success();
      }
      cache->routeInvocations++;
    }
    if (verbose && cache)
      llvm::errs() << "aiecc: routing: " << cache->routeInvocations.load()
                   << " route invocation(s) of the module (1 is the "
                      "minimum)\n";
    return PassPipeline{getRoutingPipeline(ctx, pinMode)}(in, out);
  }
};

} // namespace xilinx::aiecc

#endif // AIECC_RULE_AWARE_AUTO_PACKETIZE_H
