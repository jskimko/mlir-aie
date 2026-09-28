// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
// Rung 19 -- WITHIN-COLUMN control-multicast device make-or-break (P28 gating).
//
// The design (gen.py, --fanout N): shim(0,0) -> memtile(0,1) -split-> N cores
// (0,2)..(0,1+N) -join-> memtile -> shim, each core out = in + 11*i (config i),
// folded into ONE overlay ELF via aiecc --get-full-elf
// --reconfig-method=ctrlpkt
// --ctrlpkt-multicast=column. With column the column's control DELIVERY
// leg is ONE multi-dest packet_flow (shim -> N TileControl), so ONE control-
// packet multicast delivers the (identical) reconfigure to all N core tiles.
//
// The test is a per-DEST sentinel (R22): the host prefills the whole output
// buffer with a POISON value, fills a DISTINCT input per core row (so every
// row's correct result is unique -- a mis-delivered/other-row config reads as a
// wrong value, not a coincidental pass), stands up the resident overlay
// (main:init), then runs the shared measurement engine (harness.h
// reconf_bench): WARMUP untimed + ITERS timed passes, each dispatching configs
// 1..N in turn, re-arming input and sentinel before every dispatch. Every
// dispatch -- warmup included -- is gated on every core row's output slice:
//   * all elems == in + 11*i      -> that row's multicast config DELIVERED
//   * all elems == POISON         -> transport-INCOMPLETE (row never ran; the
//                                    multicast did not reach / apply on it)
//   * anything else               -> MIS-DELIVERY / partial write
// The oracle follows --class (gen.py's reconfiguration class for config i):
//   core    out[r][e] = in[r][e] + 11*i
//   dma     out[r][m] = in[r][order_i[m]] + CLASS_ADD, order_i = the visit
//   order
//           of rung 03's PATTERNS[(i-1) % 4] on the 16-element slice
//   switch  out[r][e] = in[(r + (i-1)) % fanout][e] + CLASS_ADD (core r reads
//           slice r+(i-1); the distinct per-row input makes a stale route read
//           another row's values)
//   full    all three at once: out[r][m] = in[(r+i-1) % fanout][order_i[m]]
//           + 11*i
// A timed dispatch counts only when every row delivered, so the reported
// latency (the engine's median per-reconfiguration dispatch time, its CI and
// the METRICS line common/sweep.py reads) is correctness-gated. The first
// dispatch that fails prints the per-row classification and STOPS the run with
// no METRICS line -- no retry, no further dispatch (device-safety: no reset on
// this box). On a dispatch TIMEOUT the output BO is still read back PAST the
// deadline (a host-mapped cache-op read is safe after a wedge; R87/R117) to
// localize WHICH row cleared its sentinel.
//
//   ./test.exe [N] --cols FANOUT --n CHUNK --class C --tag T [--pad P]
//              [--warmup W] [--iters I] [--timeout MS]
//     N       configs cycled (main:config_1..N)
//     FANOUT  controlled core rows (the design's --fanout)
//     CHUNK   int32 per core row (4; 16 for --class dma/full); output =
//             FANOUT*CHUNK
//     C       core | dma | switch | full
//     T       artifact-name tag (finds overlay_<N><T>.elf)
//     P       pad size in int32 (reported in METRICS; set by the design)
//     W, I    untimed warmup / timed passes, each dispatching configs 1..N
//     MS      per-dispatch timeout in ms (0 = block)

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <optional>
#include <sched.h>
#include <stdexcept>
#include <string>
#include <vector>

#include <xrt/experimental/xrt_elf.h>
#include <xrt/experimental/xrt_ext.h>
#include <xrt/xrt_bo.h>
#include <xrt/xrt_device.h>
#include <xrt/xrt_kernel.h>

#include "../common/harness.h"

namespace {
constexpr int CHUNK = 4;       // core/switch elements per row (gen.py CHUNK)
constexpr int DMA_CHUNK = 16;  // dma elements per row (gen.py DMA_CHUNK)
constexpr int ADD_K = 11;      // core class: out = in + 11*i (matches gen.py)
constexpr int CLASS_ADD = 100; // dma/switch held add (gen.py CLASS_ADD)
constexpr int32_t POISON = 0x77777777; // sentinel prefill; never a result
using T = int32_t;

// Rung 03's DMA access patterns, (size, stride) OUTERMOST first. MUST match
// gen.py's PATTERNS in order and values.
struct Dim {
  int size, stride;
};
using Spec = std::vector<Dim>;
const std::vector<Spec> PATTERNS = {
    {{4, 4}, {4, 1}},
    {{4, 1}, {4, 4}},
    {{8, 1}, {2, 8}},
    {{2, 1}, {8, 2}},
};

// order[m] = the flat slice index the output DMA gathers at stream position m
// (spec[0] outermost, last dim fastest), as in rung 03's test.cpp.
std::vector<int> visit_order(const Spec &spec) {
  int total = 1;
  for (const auto &d : spec)
    total *= d.size;
  std::vector<int> order(total);
  for (int m = 0; m < total; m++) {
    int rem = m, off = 0;
    for (int k = (int)spec.size() - 1; k >= 0; k--) {
      off += (rem % spec[k].size) * spec[k].stride;
      rem /= spec[k].size;
    }
    order[m] = off;
  }
  return order;
}

const char *classify(const T *out, const T *exp, int off, int n) {
  bool all_ok = true, all_poison = true;
  for (int e = 0; e < n; e++) {
    if (out[off + e] != exp[off + e])
      all_ok = false;
    if (out[off + e] != POISON)
      all_poison = false;
  }
  if (all_ok)
    return "DELIVERED";
  if (all_poison)
    return "poison (transport-incomplete)";
  return "MIS-DELIVERY/partial";
}
} // namespace

int main(int argc, char **argv) {
  Config cfg = parse_args(argc, argv);
  // Controlled cores across all controlled columns (gen.py --fanout x --cols);
  // core rr sits in column rr / per_col, column-major as gen.py places them.
  const int fanout = cfg.cols;
  const int per_col = fanout / cfg.ccols;
  if (cfg.ccols < 1 || per_col * cfg.ccols != fanout) {
    fprintf(stderr, "error: --cols %d is not a multiple of --ccols %d\n",
            fanout, cfg.ccols);
    return 2;
  }
  auto core_col = [&](int rr) { return rr / per_col; };
  // Physical row of controlled core rr -- mirrors gen.py's dest_rows(): with
  // --depth > the per-column fanout the LAST core of each column sits at row
  // 1+depth, so the label stays truthful when the multicast spans
  // non-contiguous rows. A wrong label would misdirect exactly the per-row
  // localization this rung produces.
  auto core_row = [&](int rr) {
    int j = rr % per_col;
    return (cfg.depth > per_col && j == per_col - 1) ? 1 + cfg.depth : 2 + j;
  };
  const std::string &klass = cfg.klass;
  if (klass != "core" && klass != "dma" && klass != "switch" &&
      klass != "full") {
    fprintf(stderr, "error: --class must be core, dma, switch or full\n");
    return 2;
  }
  // Which class knobs config i varies (full = all three, as gen.py).
  const bool var_core = klass == "core" || klass == "full";
  const bool var_dma = klass == "dma" || klass == "full";
  const bool var_switch = klass == "switch" || klass == "full";
  const int chunk = cfg.nelem; // int32 per core row (gen.py --n)
  const int want_chunk = var_dma ? DMA_CHUNK : CHUNK;
  if (chunk != want_chunk) {
    fprintf(stderr, "error: --class %s needs --n %d, got %d\n", klass.c_str(),
            want_chunk, chunk);
    return 2;
  }
  const int coltot = fanout * chunk; // int32 in the one input/output buffer
  const size_t bytes = (size_t)coltot * sizeof(T);
  const int timeout_ms = cfg.timeout_ms;

  // Distinct input per core row AND per element, so each row's correct output
  // is unique and a layout or route error changes the values: row r, elem e ->
  // 1 + r*100 + e.
  std::vector<T> in(coltot);
  for (int row = 0; row < fanout; row++)
    for (int e = 0; e < chunk; e++)
      in[row * chunk + e] = (T)(1 + row * 100 + e);

  try {
    // Every dispatch of config i runs the same oracle, so it is computed once
    // per config up front.
    std::vector<std::vector<T>> expected_of(cfg.num + 1);
    std::vector<std::string> oracle_of(cfg.num + 1);
    for (int i = 1; i <= cfg.num; i++) {
      // out[r][m] = in[(r + rot) % fanout][order[m]] + k: each varied knob
      // switches on its own term (rot, order, k), the held ones are identity.
      const T k = var_core ? (T)ADD_K * (T)i : (T)CLASS_ADD;
      const int p = (i - 1) % (int)PATTERNS.size();
      std::vector<int> order(chunk);
      for (int m = 0; m < chunk; m++)
        order[m] = m;
      if (var_dma)
        order = visit_order(PATTERNS[p]);
      const int rot = var_switch ? (i - 1) % fanout : 0;
      expected_of[i].resize(coltot);
      for (int row = 0; row < fanout; row++)
        for (int m = 0; m < chunk; m++)
          expected_of[i][row * chunk + m] =
              in[((row + rot) % fanout) * chunk + order[m]] + k;
      oracle_of[i] =
          "+" + std::to_string(k) +
          (var_dma ? ", pattern " + std::to_string(p) : std::string()) +
          (var_switch ? ", rotation " + std::to_string(rot) : std::string());
    }

    std::optional<xrt::device> device;
    std::optional<xrt::elf> overlay;
    std::optional<xrt::hw_context> context;
    std::optional<xrt::ext::kernel> k_init;
    std::vector<xrt::ext::kernel> k_cfg;
    RunPool r_cfg; // one live run per config (RunPool)
    std::optional<xrt::bo> in_bo, out_bo;
    T *in_map = nullptr, *out_map = nullptr;

    auto bind = [&](xrt::run &r) {
      r.set_arg(0, *in_bo);
      r.set_arg(1, *out_bo);
    };
    // Re-arm before every dispatch: the input is consumed by each dispatch, and
    // a stale output BO would let an UNAPPLIED config pass on its predecessor's
    // values instead of reading as poison (R22 sentinel).
    auto rearm = [&] {
      std::memcpy(in_map, in.data(), bytes);
      for (int j = 0; j < coltot; j++)
        out_map[j] = POISON;
      in_bo->sync(XCL_BO_SYNC_BO_TO_DEVICE);
      out_bo->sync(XCL_BO_SYNC_BO_TO_DEVICE);
    };
    // Per-row localization of a failed config, printed before the run stops.
    auto report_rows = [&](int i, const DispatchResult &d, const char *how) {
      const T *exp = expected_of[i].data();
      int delivered = 0, poison = 0, other = 0;
      printf("\nmain:config_%d: %s (%.0f us)  oracle %s\n", i,
             d.completed ? "completed" : how, d.us, oracle_of[i].c_str());
      printf(
          "  row  tile   status                         out[0..%d]  exp[0]\n",
          chunk - 1);
      for (int rr = 0; rr < fanout; rr++) {
        const char *cls = classify(out_map, exp, rr * chunk, chunk);
        if (std::string(cls) == "DELIVERED")
          delivered++;
        else if (std::string(cls).rfind("poison", 0) == 0)
          poison++;
        else
          other++;
        printf("  %3d  (%d,%d)  %-30s [", rr, core_col(rr), core_row(rr), cls);
        for (int e = 0; e < chunk; e++)
          printf("%d%s", (int)out_map[rr * chunk + e],
                 e + 1 < chunk ? "," : "");
        printf("]  %d\n", (int)exp[rr * chunk]);
      }
      printf("  config %d: delivered=%d/%d  poison=%d  mis/other=%d  "
             "dispatch=%s\n",
             i, delivered, fanout, poison, other,
             d.completed ? "completed" : "TIMEOUT");
    };

    ReconfReport rpt;
    rpt.header =
        "rung 19 -- column control multicast, class=" + klass +
        ", fanout=" + std::to_string(fanout) + " (core rows 2.." +
        std::to_string(core_row(fanout - 1)) +
        (cfg.depth > per_col ? ", NON-CONTIGUOUS" : "") +
        (cfg.ccols > 1 ? ", columns 0.." + std::to_string(cfg.ccols - 1)
                       : std::string()) +
        "), " + std::to_string(cfg.num) + " config(s), chunk " +
        std::to_string(chunk) + ", pad " + std::to_string(cfg.pad) +
        ", warmup " + std::to_string(cfg.warmup) + ", iters " +
        std::to_string(cfg.iters) + ", timeout " + std::to_string(timeout_ms) +
        " ms";
    rpt.init_note = "init overlay";
    rpt.init_detail = [] {
      return std::string("main:init: create + kernel lookups + 1 dispatch");
    };
    rpt.lat_detail = [&] {
      return "main:config_i dispatch, every row gated per dispatch, mean of " +
             std::to_string(cfg.num);
    };

    // stand_up: the resident overlay (main:init) once. step i: dispatch config
    // i and gate EVERY dispatch -- warmup included -- on every row's oracle.
    // The first failing dispatch prints the per-row localization and STOPS the
    // run by throwing (no retry, no further dispatch: no reset on this box);
    // the engine then reports the error and emits no METRICS line.
    return reconf_bench(
        cfg, rpt, /*steps=*/cfg.num,
        [&](Bench &b) {
          device.emplace(0);
          overlay.emplace("overlay_" + std::to_string(cfg.num) + cfg.tag +
                          ".elf");
          in_bo.emplace(xrt::ext::bo{*device, bytes});
          out_bo.emplace(xrt::ext::bo{*device, bytes});
          in_map = in_bo->map<T *>();
          out_map = out_bo->map<T *>();
          rearm();
          bool ok = b.measure("init", [&]() -> DispatchResult {
            auto t = std::chrono::high_resolution_clock::now();
            InitLaps laps(b, t);
            context.emplace(*device, *overlay);
            laps.lap("init_ctx");
            try {
              k_init.emplace(*context, "main:init");
            } catch (...) {
              k_init.reset(); // loadpdi/write32 self-init; no init is a no-op
            }
            for (int i = 1; i <= cfg.num; i++)
              k_cfg.emplace_back(*context, "main:config_" + std::to_string(i));
            laps.lap("init_kernel");
            r_cfg.create(k_cfg);
            laps.lap("init_run");
            double setup_us = us_since(t);
            if (!k_init)
              return {setup_us, true};
            xrt::run r_init(*k_init);
            bind(r_init);
            DispatchResult d = timed_dispatch(r_init, timeout_ms);
            b.note("init_dispatch", d.us);
            return {setup_us + d.us, d.completed};
          });
          if (!ok)
            throw std::runtime_error(
                "overlay stand-up (main:init) timed out; STOP (no retry)");
        },
        [&](Bench &b, int i) {
          rearm();
          DispatchResult d{0.0, false};
          const char *how = "TIMEOUT (WEDGE)";
          xrt::run &r = r_cfg.get(i - 1, k_cfg[i - 1], bind);
          b.measure("run", [&]() -> DispatchResult {
            // A wedged reconfigure can also leave the command in a state XRT's
            // wait() reports by THROWING rather than returning a non-completed
            // state; both are dispatch failures, so catch instead of unwinding.
            try {
              d = timed_dispatch(r, timeout_ms);
            } catch (const std::exception &ex) {
              how = "ERROR (WEDGE)";
              printf("\nmain:config_%d: dispatch threw: %s\n", i, ex.what());
            }
            return d;
          });
          // A wedged command is still in flight, and destroying the last handle
          // to an in-flight xrt::run aborts the process -- taking the sentinel
          // read-back below with it. The wedge path DELIBERATELY leaks a copy
          // of the handle so the pool's run is never the last one.
          if (!d.completed)
            new xrt::run(r);
          // Read the output back regardless of completion -- a host-mapped
          // cache-op read is safe past a wedge and localizes which row cleared
          // its sentinel.
          const T *exp = expected_of[i].data();
          const bool ok = b.require(
              [&] {
                out_bo->sync(XCL_BO_SYNC_BO_FROM_DEVICE);
                for (int j = 0; j < coltot; j++)
                  if (out_map[j] != exp[j])
                    return false;
                return true;
              },
              "row mismatch", [] { sched_yield(); });
          if (!d.completed || !ok) {
            report_rows(i, d, how);
            throw std::runtime_error(
                "config " + std::to_string(i) +
                " did NOT deliver to all rows (" +
                (d.completed ? "wrong/incomplete values" : "dispatch wedged") +
                ") -- first-class refutation, recorded; STOP (no retry)");
          }
        });
  } catch (const std::exception &e) {
    return catch_device_error(e);
  }
}
