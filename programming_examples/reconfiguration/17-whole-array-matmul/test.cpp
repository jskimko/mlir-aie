// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
// Rung 17 -- whole-array-matmul. The real
// basic/matrix_multiplication/whole_array design (a single AIE core computing C
// = A @ B via the external kernels.mm matmul + zero kernels) folded verbatim
// into ONE self-contained overlay ELF (build/overlay_1<tag>.elf): a shared
// "main:init" entry (the overlay's one aiex.npu.load_pdi) plus a load_pdi-free
// "main:sequence" entry, this config's control packets baked into its
// own .ctrldata ELF section. "overlay_host" is the persistent-host device name
// aiecc's --reconfig-method=ctrlpkt (default; METHOD=ctrlpkt) auto-conform
// synthesizes for an idiomatic single-device input (see rung 12).
//
// Shim MM2S coexistence arithmetic (see rung 10): TWO circuit input legs (A,
// B, both shim MM2S data) plus the IB overlay's control ingress (shim MM2S
// control) demand 3 of the shim's 2 MM2S channels -- the wall (`make wall`).
// `--ctrlpkt-auto-packetize` (AUTOPKT=1, `make wall-auto` / `make run
// AUTOPKT=1`) packetizes one input leg so control time-shares it instead of
// double-booking a channel, and the design routes.
//
// Dims (see gen.py): M = K = 64 (or the build's MM_M / MM_K), N = max(64,
// 16 * cols) (64 up to 4 columns, 16 * cols above), per-core micro-tile m=8,
// k=4, n=16, dtype_in=i16,
// dtype_out=i32. The design's own runtime_sequence binds A, B, C in that
// order; the host binds the three XRT buffers the same way. --cols is required
// (1, 2, 4, 5, 6, 7 or 8) and must match the build dir's COLS, read from
// ./.genflags, so test.exe runs from its build dir.
//
// Oracle: C[i*N + j] == sum_k A[i*K + k] * B[k*N + j].
//
//   ./test [N] --cols C [--tag T] [--warmup W] [--iters R] [--timeout MS]
//          [--data-entry D]
//     N       distinct baked configs cycled (always 1 here; the Makefile
//             passes NUM=1)
//     C       whole_array n_aie_cols: 1, 2, 4, 5, 6, 7 or 8, the build's COLS
//     T       artifact-name tag (finds overlay_<N><T>.elf)
//     W       untimed warmup passes                     (default 1)
//     R       timed passes (median + CI + min)           (default 6)
//     MS      per-dispatch timeout in ms, 0 = block      (default 60000)
//     D       1 = per pass, dispatch main:sequence_cfg (untimed), time
//             main:sequence_data, dispatch main:sequence_clr (untimed): the
//             three parts aiecc --data-only-entries splits main:sequence
//             into, so only the data path is timed; 0 = time
//             main:sequence                              (default 0)

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <optional>
#include <sched.h>
#include <stdexcept>
#include <string>
#include <sys/stat.h>
#include <utility>
#include <vector>

#include <xrt/experimental/xrt_elf.h>
#include <xrt/experimental/xrt_ext.h>
#include <xrt/xrt_bo.h>
#include <xrt/xrt_device.h>
#include <xrt/xrt_kernel.h>

#include "../common/harness.h"

namespace {
// gen.py's micro-tile n = 16 at every width; N = max(64, n * cols) so that
// N % (n * cols) == 0. M and K are the build's (genflag(), 64 by default).
constexpr int kMicroN = 16;
using A_T = int16_t;
using C_T = int32_t;

// A gen.py flag this build dir was generated with: the Makefile's .genflags
// holds gen.py's extra flags (" --cols C --M M --K K", each left out at its
// default). dflt when absent; -1 if the file is missing or unreadable.
int genflag(const char *name, int dflt) {
  std::ifstream f(".genflags");
  if (!f)
    return -1;
  std::string tok;
  int v = dflt;
  while (f >> tok)
    if (tok == name && f >> tok)
      v = std::atoi(tok.c_str());
  return v;
}
int build_cols() { return genflag("--cols", 2); }
} // namespace

int main(int argc, char **argv) {
  Config cfg = parse_args(argc, argv);
  if (cfg.cols < 1 || cfg.cols > 8 || cfg.cols == 3) {
    fprintf(stderr, "error: --cols must be 1, 2, 4, 5, 6, 7 or 8 (got %d)\n",
            cfg.cols);
    return 2;
  }
  // A host N smaller than the build's would let the design DMA past B and C.
  const int built = build_cols();
  if (built != cfg.cols) {
    fprintf(stderr,
            "error: --cols %d does not match this build dir's COLS (%d from "
            "./.genflags; -1 = missing); run test.exe from its build dir\n",
            cfg.cols, built);
    return 2;
  }
  // .genflags is rewritten at the start of a make, before gen.py and aiecc:
  // an interrupted rebuild can leave an older, wider ELF behind it.
  const std::string elf =
      "overlay_" + std::to_string(cfg.num) + cfg.tag + ".elf";
  struct stat gs, es;
  if (stat(".genflags", &gs) != 0 || stat(elf.c_str(), &es) != 0 ||
      std::make_pair(gs.st_mtim.tv_sec, gs.st_mtim.tv_nsec) >
          std::make_pair(es.st_mtim.tv_sec, es.st_mtim.tv_nsec)) {
    fprintf(stderr,
            "error: %s is missing or older than ./.genflags; rebuild this "
            "arm (make all) before running it\n",
            elf.c_str());
    return 2;
  }
  const int M = genflag("--M", 64), K = genflag("--K", 64);
  const int N = std::max(64, kMicroN * cfg.cols);
  const int Ncfg = cfg.num, timeout_ms = cfg.timeout_ms;
  const size_t a_bytes = (size_t)M * K * sizeof(A_T);
  const size_t b_bytes = (size_t)K * N * sizeof(A_T);
  const size_t c_bytes = (size_t)M * N * sizeof(C_T);

  // Deterministic, non-zero, small-magnitude patterns (i16 inputs; the i32
  // accumulator has no overflow risk at these dims) so a stuck dispatch
  // (leaving C at 0 or a stale value) can't read as a valid result.
  std::vector<A_T> A(M * K), B(K * N);
  for (int e = 0; e < M * K; e++)
    A[e] = (A_T)((e % 7) - 3);
  for (int e = 0; e < K * N; e++)
    B[e] = (A_T)((e % 5) - 2);
  std::vector<long long> expected(M * N, 0);
  for (int i = 0; i < M; i++)
    for (int j = 0; j < N; j++) {
      long long acc = 0;
      for (int k = 0; k < K; k++)
        acc += (long long)A[i * K + k] * (long long)B[k * N + j];
      expected[i * N + j] = acc;
    }

  // The timed entry: main:sequence, or main:sequence_data under --data-entry.
  const std::string entry =
      cfg.data_entry ? "main:sequence_data" : "main:sequence";
  ReconfReport rpt;
  rpt.unit = "whole-array-matmul";
  rpt.header = "whole-array-matmul (rung 17) -- " + std::to_string(Ncfg) +
               " config(s) baked in ONE overlay ELF (" + entry + ".." +
               std::to_string(Ncfg) + "), " + std::to_string(M) + "x" +
               std::to_string(K) + " @ " + std::to_string(K) + "x" +
               std::to_string(N) + ", " + std::to_string(cfg.cols) +
               " columns, warmup " + std::to_string(cfg.warmup) + ", iters " +
               std::to_string(cfg.iters) + ", timeout " +
               std::to_string(timeout_ms) + " ms";
  rpt.init_note = "init overlay";
  rpt.init_detail = [] {
    return std::string(
        "main:init: create + kernel lookups + 1 load_pdi dispatch, ");
  };
  rpt.lat_detail = [Ncfg, entry] {
    return entry + " run total / " + std::to_string(Ncfg);
  };

  std::optional<xrt::device> device;
  std::optional<xrt::elf> overlay;
  std::optional<xrt::hw_context> context;
  std::optional<xrt::ext::kernel>
      k_init; // main:init, dispatched exactly once (engine-owned)
  std::vector<xrt::ext::kernel> k_cfg; // main:sequence..N, one dispatch each
                                       // (main:sequence_data with --data-entry)
  // --data-entry: main:sequence_cfg / main:sequence_clr, dispatched untimed
  // around each main:sequence_data
  std::optional<xrt::ext::kernel> k_part_cfg, k_part_clr;
  // One live run per entry (RunPool); the part entries use slot 0.
  RunPool r_cfg, r_part_cfg, r_part_clr;

  std::optional<xrt::bo> a_bo, b_bo, c_bo;
  A_T *a_map = nullptr, *b_map = nullptr;
  C_T *c_map = nullptr;

  // Timed "init" = the resident create + (N+1) kernel lookups + the one
  // main:init (load_pdi) dispatch. A, B, C are the design's three
  // runtime-sequence args (in that order), bound the same way here. The
  // --data-entry lookups of main:sequence_cfg / main:sequence_clr follow the
  // timed setup.
  auto measure_init = [&](Bench &b) {
    b.warm([&] {
      xrt::hw_context warm(*device, *overlay);
      auto kw = xrt::ext::kernel(warm, "main:init");
      xrt::run rw(kw);
      rw.set_arg(0, *a_bo);
      rw.set_arg(1, *b_bo);
      rw.set_arg(2, *c_bo);
      timed_dispatch(rw, timeout_ms); // discarded
    });
    b.measure("init", [&]() -> DispatchResult {
      std::vector<std::string> names;
      names.reserve(Ncfg);
      for (int i = 1; i <= Ncfg; i++)
        names.push_back(entry);
      k_cfg.reserve(Ncfg);
      auto t = std::chrono::high_resolution_clock::now();
      InitLaps laps(b, t);
      context.emplace(*device, *overlay);
      laps.lap("init_ctx");
      k_init.emplace(*context, "main:init");
      for (int i = 1; i <= Ncfg; i++)
        k_cfg.emplace_back(*context, names[i - 1]);
      laps.lap("init_kernel");
      r_cfg.create(k_cfg);
      laps.lap("init_run");
      double setup_us = us_since(t);
      r_part_cfg.reset(1);
      r_part_clr.reset(1);
      xrt::run r_init(*k_init);
      r_init.set_arg(0, *a_bo);
      r_init.set_arg(1, *b_bo);
      r_init.set_arg(2, *c_bo);
      auto d = timed_dispatch(r_init, timeout_ms);
      b.note("init_dispatch", d.us);
      if (cfg.data_entry) {
        k_part_cfg.emplace(*context, "main:sequence_cfg");
        k_part_clr.emplace(*context, "main:sequence_clr");
      }
      return {setup_us + d.us, d.completed};
    });
  };

  return reconf_bench(
      cfg, rpt, /*steps=*/Ncfg,
      [&](Bench &b) {
        device.emplace(0);
        overlay.emplace("overlay_" + std::to_string(Ncfg) + cfg.tag + ".elf");
        a_bo.emplace(xrt::ext::bo{*device, a_bytes});
        b_bo.emplace(xrt::ext::bo{*device, b_bytes});
        c_bo.emplace(xrt::ext::bo{*device, c_bytes});
        a_map = a_bo->map<A_T *>();
        b_map = b_bo->map<A_T *>();
        c_map = c_bo->map<C_T *>();
        measure_init(b);
      },
      // step: re-init A/B (untimed), dispatch config i, check
      // C[i*N+j] == sum_k A[i*K+k]*B[k*N+j]. Read-back sync + oracle live in
      // require (untimed). With --data-entry the timed dispatch is
      // main:sequence_data, between untimed main:sequence_cfg and
      // main:sequence_clr dispatches; either untimed one not completing fails
      // the pass.
      [&](Bench &b, int i) {
        std::memcpy(a_map, A.data(), a_bytes);
        std::memcpy(b_map, B.data(), b_bytes);
        std::memset(c_map, 0, c_bytes);
        a_bo->sync(XCL_BO_SYNC_BO_TO_DEVICE);
        b_bo->sync(XCL_BO_SYNC_BO_TO_DEVICE);
        c_bo->sync(XCL_BO_SYNC_BO_TO_DEVICE);
        auto bind = [&](xrt::run &r) {
          r.set_arg(0, *a_bo);
          r.set_arg(1, *b_bo);
          r.set_arg(2, *c_bo);
        };
        auto part = [&](RunPool &rp, xrt::ext::kernel &k, const char *what) {
          b.require(timed_dispatch(rp.get(0, k, bind), timeout_ms).completed,
                    what);
        };
        if (cfg.data_entry)
          part(r_part_cfg, *k_part_cfg, "main:sequence_cfg did not complete");
        b.measure("run", [&]() -> DispatchResult {
          xrt::run &r = r_cfg.get(i - 1, k_cfg[i - 1], bind);
          return timed_dispatch(r, timeout_ms);
        });
        if (cfg.data_entry)
          part(r_part_clr, *k_part_clr, "main:sequence_clr did not complete");
        b.require(
            [&] {
              c_bo->sync(XCL_BO_SYNC_BO_FROM_DEVICE);
              for (int e = 0; e < M * N; e++)
                if ((long long)c_map[e] != expected[e])
                  return false;
              return true;
            },
            "whole-array-matmul mismatch", [] { sched_yield(); });
      });
}
