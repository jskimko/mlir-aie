// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
// Rung 19 -- WITHIN-COLUMN control-multicast device make-or-break (P28 gating).
//
// The design (gen.py, --fanout N): shim(0,0) -> memtile(0,1) -split-> N cores
// (0,2)..(0,1+N) -join-> memtile -> shim, each core out = in + 11*i (config i),
// folded into ONE overlay ELF via aiecc --get-full-elf
// --reconfig-method=ctrlpkt
// --control-broadcast=within-col. With within-col the column's control DELIVERY
// leg is ONE multi-dest packet_flow (shim -> N TileControl), so ONE control-
// packet multicast delivers the (identical) reconfigure to all N core tiles.
//
// The test is a per-DEST sentinel (R22): the host prefills the whole output
// buffer with a POISON value, fills a DISTINCT input per core row (so every
// row's correct result is unique -- a mis-delivered/other-row config reads as a
// wrong value, not a coincidental pass), stands up the resident overlay
// (main:init), then dispatches each config 1..N ONCE in turn, re-arming input
// and sentinel before each, and classifies every core row's output slice:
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
// PASS iff every row delivered on every config. On a dispatch TIMEOUT the
// output BO is still read back PAST the deadline (a host-mapped cache-op read
// is safe after a wedge; R87/R117) to localize WHICH row cleared its sentinel,
// then the test STOPS -- no retry, no further dispatch (device-safety: no reset
// on this box).
//
//   ./test.exe [N] --cols FANOUT --n CHUNK --class C --tag T [--timeout MS]
//     N       configs cycled (main:config_1..N)
//     FANOUT  controlled core rows (the design's --fanout)
//     CHUNK   int32 per core row (4; 16 for --class dma/full); output =
//     FANOUT*CHUNK C       core | dma | switch | full T       artifact-name tag
//     (finds overlay_<N><T>.elf) MS      per-dispatch timeout in ms (0 = block)

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <optional>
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
  const int fanout = cfg.cols; // controlled core rows (gen.py --fanout)
  // Physical row of controlled core rr -- mirrors gen.py's dest_rows(): with
  // --depth > fanout the LAST core sits at row 1+depth, so the label stays
  // truthful when the multicast spans non-contiguous rows. A wrong row label
  // would misdirect exactly the per-row localization this rung produces.
  auto core_row = [&](int rr) {
    return (cfg.depth > fanout && rr == fanout - 1) ? 1 + cfg.depth : 2 + rr;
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
  std::vector<T> in(coltot), expected(coltot);
  for (int row = 0; row < fanout; row++)
    for (int e = 0; e < chunk; e++)
      in[row * chunk + e] = (T)(1 + row * 100 + e);

  printf("rung 19 -- within-column control multicast, class=%s, fanout=%d "
         "(cores rows 2..%d%s), %d config(s), chunk %d, timeout %d ms\n",
         klass.c_str(), fanout, core_row(fanout - 1),
         cfg.depth > fanout ? ", NON-CONTIGUOUS" : "", cfg.num, chunk,
         timeout_ms);

  try {
    xrt::device device(0);
    const std::string elf =
        "overlay_" + std::to_string(cfg.num) + cfg.tag + ".elf";
    xrt::elf overlay(elf);
    xrt::hw_context context(device, overlay);

    xrt::bo in_bo = xrt::ext::bo{device, bytes};
    xrt::bo out_bo = xrt::ext::bo{device, bytes};
    T *in_map = in_bo.map<T *>();
    T *out_map = out_bo.map<T *>();

    auto bind = [&](xrt::run &r) {
      r.set_arg(0, in_bo);
      r.set_arg(1, out_bo);
    };

    // Fill input; POISON-prefill the whole output buffer (R22 sentinel).
    std::memcpy(in_map, in.data(), bytes);
    for (int i = 0; i < coltot; i++)
      out_map[i] = POISON;
    in_bo.sync(XCL_BO_SYNC_BO_TO_DEVICE);
    out_bo.sync(XCL_BO_SYNC_BO_TO_DEVICE);

    // Stand up the resident control overlay (main:init exists for the ctrlpkt
    // method). One dispatch, no retry.
    std::optional<xrt::ext::kernel> k_init;
    try {
      k_init.emplace(context, "main:init");
    } catch (...) {
      k_init.reset(); // loadpdi/write32 self-init; a missing init is a no-op
    }
    if (k_init) {
      xrt::run r_init(*k_init);
      bind(r_init);
      DispatchResult di = timed_dispatch(r_init, timeout_ms);
      printf("main:init  : %s (%.0f us)\n",
             di.completed ? "completed" : "TIMEOUT", di.us);
      if (!di.completed) {
        printf(
            "FAIL! overlay stand-up (main:init) timed out; STOP (no retry)\n");
        return 1;
      }
    }

    // Dispatch config i = 1..N in turn, each ONCE. Every config is a genuine
    // reconfiguration of the --class knob delivered over the same resident
    // control multicast, and adjacent configs produce different outputs, so the
    // per-config gate below -- every config must land on every row -- catches a
    // config that silently leaves its predecessor's configuration in place. The
    // first failing config STOPS the run: no retry, no further dispatch (no
    // reset on this box).
    bool all_pass = true;
    for (int i = 1; i <= cfg.num && all_pass; i++) {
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
      for (int row = 0; row < fanout; row++)
        for (int m = 0; m < chunk; m++)
          expected[row * chunk + m] =
              in[((row + rot) % fanout) * chunk + order[m]] + k;
      const std::string oracle =
          "+" + std::to_string(k) +
          (var_dma ? ", pattern " + std::to_string(p) : std::string()) +
          (var_switch ? ", rotation " + std::to_string(rot) : std::string());

      // Re-arm before every config: the input is consumed by each dispatch,
      // and a stale output BO would let an UNAPPLIED config pass on its
      // predecessor's values instead of reading as poison.
      std::memcpy(in_map, in.data(), bytes);
      for (int j = 0; j < coltot; j++)
        out_map[j] = POISON;
      in_bo.sync(XCL_BO_SYNC_BO_TO_DEVICE);
      out_bo.sync(XCL_BO_SYNC_BO_TO_DEVICE);

      const std::string cname = "main:config_" + std::to_string(i);
      xrt::ext::kernel k_cfg(context, cname);
      DispatchResult d{0.0, false};
      const char *how = "TIMEOUT (WEDGE)";
      // Heap-allocated so the wedge path can DELIBERATELY leak it: a wedged
      // command is still in flight, and ~xrt::run on an in-flight command
      // aborts the process -- taking the sentinel read-back below with it. The
      // per-row localization is the one thing this test exists to produce, so
      // on a wedge we keep the run object alive, report, and exit. The clean
      // path frees normally.
      xrt::run *r = new xrt::run(k_cfg);
      bind(*r);
      // A wedged reconfigure can also leave the command in a state XRT's
      // wait() reports by THROWING rather than returning a non-completed
      // state; both are dispatch failures, so catch instead of unwinding.
      try {
        d = timed_dispatch(*r, timeout_ms);
      } catch (const std::exception &ex) {
        how = "ERROR (WEDGE)";
        printf("\n%s: dispatch threw: %s\n", cname.c_str(), ex.what());
      }
      if (d.completed)
        delete r;
      printf("\n%s: %s (%.0f us)  oracle %s\n", cname.c_str(),
             d.completed ? "completed" : how, d.us, oracle.c_str());

      // Read the output back regardless of completion -- a host-mapped cache-op
      // read is safe past a wedge and localizes which row cleared its sentinel.
      out_bo.sync(XCL_BO_SYNC_BO_FROM_DEVICE);

      int delivered = 0, poison = 0, other = 0;
      printf(
          "  row  tile   status                         out[0..%d]  exp[0]\n",
          chunk - 1);
      for (int rr = 0; rr < fanout; rr++) {
        const char *cls = classify(out_map, expected.data(), rr * chunk, chunk);
        if (std::string(cls) == "DELIVERED")
          delivered++;
        else if (std::string(cls).rfind("poison", 0) == 0)
          poison++;
        else
          other++;
        printf("  %3d  (0,%d)  %-30s [", rr, core_row(rr), cls);
        for (int e = 0; e < chunk; e++)
          printf("%d%s", (int)out_map[rr * chunk + e],
                 e + 1 < chunk ? "," : "");
        printf("]  %d\n", (int)expected[rr * chunk]);
      }

      const bool pass = d.completed && delivered == fanout;
      printf("  config %d: delivered=%d/%d  poison=%d  mis/other=%d  "
             "dispatch=%s\n",
             i, delivered, fanout, poison, other,
             d.completed ? "completed" : "TIMEOUT");
      if (!pass) {
        printf("FAIL! config %d did NOT deliver to all rows (%s) -- "
               "first-class refutation, recorded; STOP (no retry)\n",
               i, d.completed ? "wrong/incomplete values" : "dispatch wedged");
        all_pass = false;
      }
    }

    if (all_pass) {
      printf("\nPASS! within-column control multicast DELIVERS to all %d rows "
             "on all %d config(s)\n",
             fanout, cfg.num);
      return 0;
    }
    return 1;
  } catch (const std::exception &e) {
    return catch_device_error(e);
  }
}
