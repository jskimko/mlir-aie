// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
// Rung 20 -- decode union host. One decode design class (--entry <cls>)
// dispatched from either ELF of its differential pair:
//   union       union.elf: every folded class in ONE ctrlpkt overlay; a shared
//               "main:init" entry (the overlay's load_pdi) plus a load_pdi-free
//               "main:<cls>" entry per class, its control packets baked into
//               the ELF.
//   blockwrites <cls>.elf (--bw 1): the class alone, compiled the way amd-iron
//               compiles a full ELF (aiecc --expand-load-pdis): "main:<cls>"
//               loads its own configuration as block writes every dispatch.
// The blockwrites ELF is the oracle: --ref 1 dispatches it once and writes
// every output byte to ref_<cls>.bin; every timed dispatch of either ELF is
// then checked byte for byte against that file.
//
// The class's runtime-sequence args, in order, come from
// <gendir>/manifest_<cls>.txt (`name dtype count in|out` per arg); one XRT
// buffer per arg, bound at that arg index. The inputs are random (seed 1234),
// written to <refdir>/inputs_<cls>.bin the first time and read from it after,
// so every ELF of the class sees the same bytes. Every output buffer is
// poisoned with 0xA5 before each dispatch, so an output the dispatch leaves
// unwritten cannot pass for the reference unless the reference left it
// unwritten too. --ref records each output's poison-byte count in
// ref_<cls>.poison.txt and refuses (rc 3) a reference whose output is all
// poison.
//
//   ./test [N] --entry C --gendir G --refdir R [--tag T] [--bw 1] [--ref 1]
//          [--warmup W] [--iters I] [--timeout MS] [--samples F]
//     N       always 1 (one class per invocation)
//     C       the design class: main:<C> is the timed entry
//     G       dir of manifest_<C>.txt
//     R       dir of inputs_<C>.bin and ref_<C>.bin (shared by every arm)
//     T       the ELF's basename: loads <T>.elf        (default union, or C
//             with --bw 1)
//     --bw 1  <T>.elf is the blockwrites ELF: no main:init entry
//     --ref 1 (needs --bw 1) dispatch main:<C> once, write ref_<C>.bin and
//             ref_<C>.poison.txt, no timing and no check; rc 3 if an output
//             is all poison
//     W, I, MS, F: the harness knobs (untimed warmups, timed passes,
//             per-dispatch timeout, per-dispatch sample file)
//
// Pre-device errors (rc 2): an unreadable manifest, a missing reference
// (`error: no reference for <C>`), or an inputs file of the wrong size. None
// of them opens the device.

#include <cerrno>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <optional>
#include <random>
#include <sched.h>
#include <sstream>
#include <string>
#include <sys/stat.h>
#include <vector>

#include <xrt/experimental/xrt_elf.h>
#include <xrt/experimental/xrt_ext.h>
#include <xrt/xrt_bo.h>
#include <xrt/xrt_device.h>
#include <xrt/xrt_kernel.h>

#include "../common/harness.h"

namespace {
constexpr unsigned kSeed = 1234;
constexpr unsigned char kPoison = 0xA5;

// One runtime-sequence arg of the class, from manifest_<cls>.txt.
struct Arg {
  std::string name, dtype;
  size_t count = 0, bytes = 0;
  bool out = false;
};

size_t dtype_bytes(const std::string &t) {
  if (t == "bf16" || t == "f16" || t == "i16" || t == "ui16")
    return 2;
  if (t == "f32" || t == "i32" || t == "ui32")
    return 4;
  if (t == "i8" || t == "ui8")
    return 1;
  return 0;
}

// The manifest's args in sequence order; empty (with a message) on any
// malformed line.
std::vector<Arg> read_manifest(const std::string &path) {
  std::ifstream f(path);
  if (!f) {
    fprintf(stderr, "error: cannot read %s\n", path.c_str());
    return {};
  }
  std::vector<Arg> args;
  std::string line;
  while (std::getline(f, line)) {
    if (line.empty())
      continue;
    std::istringstream l(line);
    Arg a;
    std::string dir;
    if (!(l >> a.name >> a.dtype >> a.count >> dir) ||
        (dir != "in" && dir != "out") || !dtype_bytes(a.dtype) || !a.count) {
      fprintf(stderr, "error: %s: bad line '%s'\n", path.c_str(), line.c_str());
      return {};
    }
    a.out = dir == "out";
    a.bytes = a.count * dtype_bytes(a.dtype);
    args.push_back(a);
  }
  if (args.empty())
    fprintf(stderr, "error: %s: no args\n", path.c_str());
  return args;
}

long long file_size(const std::string &path) {
  struct stat st;
  return stat(path.c_str(), &st) == 0 ? (long long)st.st_size : -1;
}

// Round-to-nearest-even float -> bf16 (finite inputs only).
uint16_t to_bf16(float x) {
  uint32_t u;
  std::memcpy(&u, &x, sizeof u);
  return (uint16_t)((u + 0x7FFFu + ((u >> 16) & 1u)) >> 16);
}

// Write every input arg's random bytes, in arg order, to path (via a
// temporary + rename, so an interrupted run leaves no partial file). Floats
// are uniform in [-1, 1); integers uniform in [-8, 7]. One generator (seed
// 1234) runs across the args in order.
bool write_inputs(const std::vector<Arg> &args, const std::string &path) {
  const std::string tmp = path + ".tmp";
  std::ofstream f(tmp, std::ios::binary);
  if (!f) {
    fprintf(stderr, "error: cannot write %s\n", tmp.c_str());
    return false;
  }
  std::mt19937 gen(kSeed);
  std::uniform_real_distribution<float> real(-1.0f, 1.0f);
  std::uniform_int_distribution<int> small(-8, 7);
  std::vector<unsigned char> chunk;
  for (const auto &a : args) {
    if (a.out)
      continue;
    const size_t w = dtype_bytes(a.dtype);
    const bool fp = a.dtype == "bf16" || a.dtype == "f16" || a.dtype == "f32";
    if (a.dtype == "f16") {
      fprintf(stderr, "error: %s: no f16 input generator\n", a.name.c_str());
      return false;
    }
    for (size_t done = 0; done < a.count;) {
      const size_t n = std::min<size_t>(a.count - done, 1 << 20);
      chunk.resize(n * w);
      for (size_t e = 0; e < n; e++) {
        unsigned char *p = chunk.data() + e * w;
        if (fp && w == 2) {
          uint16_t v = to_bf16(real(gen));
          std::memcpy(p, &v, 2);
        } else if (fp) {
          float v = real(gen);
          std::memcpy(p, &v, 4);
        } else {
          int32_t v = small(gen);
          std::memcpy(p, &v, w); // little-endian low bytes
        }
      }
      f.write((const char *)chunk.data(), (std::streamsize)chunk.size());
      done += n;
    }
  }
  f.close();
  if (!f || std::rename(tmp.c_str(), path.c_str()) != 0) {
    fprintf(stderr, "error: cannot write %s (%s)\n", path.c_str(),
            std::strerror(errno));
    return false;
  }
  return true;
}

// Read `bytes` bytes of f into dst; false on a short read.
bool read_into(std::ifstream &f, void *dst, size_t bytes) {
  f.read((char *)dst, (std::streamsize)bytes);
  return (size_t)f.gcount() == bytes;
}

// This rung's own options; every other token goes to the harness's
// parse_args. A missing value prints to stderr and exits(2), as there.
struct RungArgs {
  std::string entry, gendir, refdir;
  int bw = 0, ref = 0;
};

RungArgs take_rung_args(int &argc, char **argv) {
  RungArgs r;
  int out = 1;
  for (int a = 1; a < argc; a++) {
    std::string arg = argv[a];
    const bool ours = arg == "--entry" || arg == "--gendir" ||
                      arg == "--refdir" || arg == "--bw" || arg == "--ref";
    if (!ours) {
      argv[out++] = argv[a];
      continue;
    }
    if (a + 1 >= argc) {
      std::cerr << "error: missing value for " << arg << "\n";
      std::exit(2);
    }
    const char *v = argv[++a];
    if (arg == "--entry")
      r.entry = v;
    else if (arg == "--gendir")
      r.gendir = v;
    else if (arg == "--refdir")
      r.refdir = v;
    else if (arg == "--bw")
      r.bw = std::atoi(v);
    else
      r.ref = std::atoi(v);
  }
  argc = out;
  return r;
}
} // namespace

int main(int argc, char **argv) {
  const RungArgs ra = take_rung_args(argc, argv);
  Config cfg = parse_args(argc, argv);
  const std::string cls = ra.entry;
  if (cls.empty() || ra.gendir.empty() || ra.refdir.empty()) {
    fprintf(stderr, "error: --entry, --gendir and --refdir are required\n");
    return 2;
  }
  if (ra.ref && !ra.bw) {
    fprintf(stderr, "error: --ref 1 needs --bw 1 (the reference is the "
                    "blockwrites ELF's output)\n");
    return 2;
  }
  const std::vector<Arg> args =
      read_manifest(ra.gendir + "/manifest_" + cls + ".txt");
  if (args.empty())
    return 2;
  size_t in_bytes = 0, out_bytes = 0;
  for (const auto &a : args)
    (a.out ? out_bytes : in_bytes) += a.bytes;
  if (!out_bytes) {
    fprintf(stderr, "error: %s has no output arg to check\n", cls.c_str());
    return 2;
  }
  const std::string ref_path = ra.refdir + "/ref_" + cls + ".bin";
  const std::string in_path = ra.refdir + "/inputs_" + cls + ".bin";

  // Everything below up to the device open reads or writes files only.
  std::vector<unsigned char> ref;
  if (!ra.ref) {
    const long long rs = file_size(ref_path);
    if (rs < 0) {
      fprintf(stderr, "error: no reference for %s (%s)\n", cls.c_str(),
              ref_path.c_str());
      return 2;
    }
    if ((size_t)rs != out_bytes) {
      fprintf(stderr, "error: %s is %lld bytes, the outputs are %zu\n",
              ref_path.c_str(), rs, out_bytes);
      return 2;
    }
    ref.resize(out_bytes);
    std::ifstream rf(ref_path, std::ios::binary);
    if (!read_into(rf, ref.data(), out_bytes)) {
      fprintf(stderr, "error: short read of %s\n", ref_path.c_str());
      return 2;
    }
  }
  long long is = file_size(in_path);
  if (is < 0) {
    mkdir(ra.refdir.c_str(), 0775);
    if (!write_inputs(args, in_path))
      return 2;
    fprintf(stderr, "wrote %s (%zu bytes, seed %u)\n", in_path.c_str(),
            in_bytes, kSeed);
    is = file_size(in_path);
  }
  if ((size_t)is != in_bytes) {
    fprintf(stderr, "error: %s is %lld bytes, the inputs are %zu\n",
            in_path.c_str(), is, in_bytes);
    return 2;
  }

  const std::string elf =
      (cfg.tag.empty() ? (ra.bw ? cls : std::string("union")) : cfg.tag) +
      ".elf";
  const std::string entry = "main:" + cls;
  const int timeout_ms = cfg.timeout_ms;

  std::optional<xrt::device> device;
  std::optional<xrt::elf> overlay;
  std::vector<xrt::bo> bos;
  std::vector<unsigned char *> maps;

  // Open the device, allocate one buffer per arg, fill the inputs from the
  // inputs file (straight into the mapped buffers) and sync them once: no
  // dispatch writes an input arg, so the inputs stay put across passes.
  auto stand_up_buffers = [&] {
    device.emplace(0);
    overlay.emplace(elf);
    std::ifstream inf(in_path, std::ios::binary);
    for (const auto &a : args) {
      bos.push_back(xrt::ext::bo{*device, a.bytes});
      maps.push_back(bos.back().map<unsigned char *>());
      if (a.out)
        continue;
      if (!read_into(inf, maps.back(), a.bytes))
        throw std::runtime_error("short read of " + in_path);
      bos.back().sync(XCL_BO_SYNC_BO_TO_DEVICE);
    }
  };
  auto bind = [&](xrt::run &r) {
    for (size_t i = 0; i < bos.size(); i++)
      r.set_arg((int)i, bos[i]);
  };
  auto poison = [&] {
    for (size_t i = 0; i < args.size(); i++)
      if (args[i].out) {
        std::memset(maps[i], kPoison, args[i].bytes);
        bos[i].sync(XCL_BO_SYNC_BO_TO_DEVICE);
      }
  };

  if (ra.ref) {
    // The reference: one blockwrites dispatch, every output byte to
    // ref_<cls>.bin.
    try {
      stand_up_buffers();
      xrt::hw_context context(*device, *overlay);
      xrt::ext::kernel k(context, entry);
      poison();
      xrt::run r(k);
      bind(r);
      auto d = timed_dispatch(r, timeout_ms);
      if (!d.completed) {
        fprintf(stderr, "error: %s %s did not complete within %d ms\n",
                elf.c_str(), entry.c_str(), timeout_ms);
        return 2;
      }
      // Count each output's poison bytes first: an output left ENTIRELY
      // poison means the dispatch wrote nothing there, and a reference
      // holding it would pass a union dispatch that does nothing. Partial
      // poison is allowed (an output the design writes only in part).
      std::vector<size_t> poisoned(args.size(), 0);
      int rc = 0;
      for (size_t i = 0; i < args.size(); i++) {
        if (!args[i].out)
          continue;
        bos[i].sync(XCL_BO_SYNC_BO_FROM_DEVICE);
        for (size_t e = 0; e < args[i].bytes; e++)
          poisoned[i] += maps[i][e] == kPoison;
        printf("ref: %s %s: %zu bytes, %zu poison (0xA5) byte(s)\n",
               cls.c_str(), args[i].name.c_str(), args[i].bytes, poisoned[i]);
        if (poisoned[i] == args[i].bytes) {
          fprintf(stderr,
                  "error: reference for %s %s is all poison (the blockwrites "
                  "dispatch wrote nothing)\n",
                  cls.c_str(), args[i].name.c_str());
          rc = 3;
        }
      }
      if (rc)
        return rc;
      // ref_<cls>.bin, and beside it ref_<cls>.poison.txt: one
      // `name bytes poison_bytes` line per output, the oracle's coverage.
      auto write_atomic = [](const std::string &path, auto &&fill) {
        const std::string tmp = path + ".tmp";
        std::ofstream f(tmp, std::ios::binary);
        fill(f);
        f.close();
        return f && std::rename(tmp.c_str(), path.c_str()) == 0;
      };
      const std::string poison_path = ra.refdir + "/ref_" + cls + ".poison.txt";
      const bool wrote =
          write_atomic(ref_path,
                       [&](std::ofstream &f) {
                         for (size_t i = 0; i < args.size(); i++)
                           if (args[i].out)
                             f.write((const char *)maps[i],
                                     (std::streamsize)args[i].bytes);
                       }) &&
          write_atomic(poison_path, [&](std::ofstream &f) {
            for (size_t i = 0; i < args.size(); i++)
              if (args[i].out)
                f << args[i].name << " " << args[i].bytes << " " << poisoned[i]
                  << "\n";
          });
      if (!wrote) {
        fprintf(stderr, "error: cannot write %s / %s\n", ref_path.c_str(),
                poison_path.c_str());
        return 2;
      }
      printf("ref: wrote %s (%zu bytes) from %s %s in %.0f us\n",
             ref_path.c_str(), out_bytes, elf.c_str(), entry.c_str(), d.us);
      return 0;
    } catch (const std::exception &e) {
      return catch_device_error(e);
    }
  }

  ReconfReport rpt;
  rpt.unit = "decode class";
  rpt.header =
      "decode-union (rung 20) -- " + entry + " from " + elf +
      (ra.bw ? " (blockwrites)" : " (union overlay)") + ", " +
      std::to_string(args.size()) + " args, in " + std::to_string(in_bytes) +
      " B, out " + std::to_string(out_bytes) + " B, warmup " +
      std::to_string(cfg.warmup) + ", iters " + std::to_string(cfg.iters) +
      ", timeout " + std::to_string(timeout_ms) + " ms";
  rpt.init_note = ra.bw ? "blockwrites context" : "init overlay";
  const bool bw = ra.bw;
  rpt.init_detail = [bw] {
    return std::string(
        bw ? "create + 1 kernel lookup, "
           : "create + 2 kernel lookups + 1 load_pdi dispatch, ");
  };
  rpt.lat_detail = [entry] { return entry + " dispatch"; };

  std::optional<xrt::hw_context> context;
  std::optional<xrt::ext::kernel> k_init, k_run;
  RunPool r_run; // one live run for k_run (RunPool)

  // Timed "init" = the resident create + the kernel lookups (+ the one
  // main:init dispatch on the union), then one untimed main:<cls> dispatch.
  auto measure_init = [&](Bench &b) {
    b.warm([&] {
      xrt::hw_context warm(*device, *overlay);
      if (bw)
        return;
      auto kw = xrt::ext::kernel(warm, "main:init");
      xrt::run rw(kw);
      bind(rw);
      timed_dispatch(rw, timeout_ms); // discarded
    });
    b.measure("init", [&]() -> DispatchResult {
      auto t = std::chrono::high_resolution_clock::now();
      InitLaps laps(b, t);
      context.emplace(*device, *overlay);
      laps.lap("init_ctx");
      if (!bw)
        k_init.emplace(*context, "main:init");
      k_run.emplace(*context, entry);
      laps.lap("init_kernel");
      r_run.reset(1);
      r_run.create(0, *k_run);
      laps.lap("init_run");
      double setup_us = us_since(t);
      if (bw)
        return {setup_us, true};
      xrt::run r_init(*k_init);
      bind(r_init);
      auto d = timed_dispatch(r_init, timeout_ms);
      b.note("init_dispatch", d.us);
      return {setup_us + d.us, d.completed};
    });
    b.require(timed_dispatch(r_run.get(0, *k_run, bind), timeout_ms).completed,
              "untimed " + entry + " after init did not complete");
  };

  bool reported = false; // the first mismatch's detail, once
  return reconf_bench(
      cfg, rpt, /*steps=*/1,
      [&](Bench &b) {
        stand_up_buffers();
        measure_init(b);
      },
      // step: poison + sync the outputs (untimed), time main:<cls>, then
      // read back and byte-compare every output against the reference
      // (untimed, in require).
      [&](Bench &b, int) {
        poison();
        b.measure("run", [&]() -> DispatchResult {
          return timed_dispatch(r_run.get(0, *k_run, bind), timeout_ms);
        });
        std::string detail;
        bool ok = b.require(
            [&] {
              size_t off = 0;
              detail.clear();
              for (size_t i = 0; i < args.size(); i++) {
                if (!args[i].out)
                  continue;
                bos[i].sync(XCL_BO_SYNC_BO_FROM_DEVICE);
                const unsigned char *want = ref.data() + off;
                off += args[i].bytes;
                if (std::memcmp(maps[i], want, args[i].bytes) == 0)
                  continue;
                size_t first = 0, n = 0;
                for (size_t e = args[i].bytes; e-- > 0;)
                  if (maps[i][e] != want[e]) {
                    first = e;
                    n++;
                  }
                char msg[160];
                snprintf(msg, sizeof msg,
                         "%s: %zu byte(s) differ, first at byte %zu (got "
                         "0x%02x, want 0x%02x)",
                         args[i].name.c_str(), n, first, maps[i][first],
                         want[first]);
                detail = msg;
                return false;
              }
              return true;
            },
            "output mismatch vs ref_" + cls + ".bin", [] { sched_yield(); });
        if (!ok && !reported) {
          reported = true;
          fprintf(stderr, "\nmismatch: %s vs %s: %s\n", entry.c_str(),
                  ref_path.c_str(), detail.c_str());
        }
      });
}
