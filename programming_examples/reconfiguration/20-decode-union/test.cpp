// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
// Rung 20 -- decode union host. One decode design class (--entry <cls>)
// dispatched from either ELF of its differential pair (or, with --entries,
// several classes of the union in order; see below):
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
//   ./test [N] --entries A,B,A --gendir G --refdir R [--tag T] [--dry-order 1]
//          [--warmup W] [--iters I] [--timeout MS] [--samples F]
//     Several classes in order inside ONE hardware context on the union ELF:
//     main:init once, then every pass dispatches main:A, main:B, main:A, each
//     poisoned, timed and checked against its own ref_<cls>.bin. Prints
//     `order: main:A main:B main:A` (the dispatch order) before the device
//     opens; --dry-order 1 exits 0 there. A dispatch that does not complete
//     stops the run (rc 2) with no further dispatch.
//
// Pre-device errors (rc 2): an unreadable manifest, a missing reference
// (`error: no reference for <C>`), or an inputs file of the wrong size (for
// --entries, of any listed class); --entry with --entries; --entries with
// --bw or --ref; an empty --entries. None of them opens the device.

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
  std::string entry, entries, gendir, refdir;
  int bw = 0, ref = 0, dry_order = 0;
};

RungArgs take_rung_args(int &argc, char **argv) {
  RungArgs r;
  int out = 1;
  for (int a = 1; a < argc; a++) {
    std::string arg = argv[a];
    const bool ours = arg == "--entry" || arg == "--gendir" ||
                      arg == "--refdir" || arg == "--bw" || arg == "--ref" ||
                      arg == "--entries" || arg == "--dry-order";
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
    else if (arg == "--entries")
      r.entries = v;
    else if (arg == "--dry-order")
      r.dry_order = std::atoi(v);
    else
      r.ref = std::atoi(v);
  }
  argc = out;
  return r;
}

// One design class: its manifest args, reference, inputs file, and (once the
// device is open) one XRT buffer per arg plus its main:<cls> kernel. Both
// --entry (a one-class list) and --entries use it; a class listed twice in
// --entries shares one ClassRun.
struct ClassRun {
  std::string cls, ref_path, in_path;
  std::vector<Arg> args;
  std::vector<unsigned char> ref;
  size_t in_bytes = 0, out_bytes = 0;
  std::vector<xrt::bo> bos;
  std::vector<unsigned char *> maps;
  std::optional<xrt::ext::kernel> k;
};

// Every file check of one class before the device opens: the manifest, the
// reference (unless need_ref is false: --ref writes it) and the inputs file,
// written on first use. False (message printed) on any error.
bool load_class(ClassRun &c, const RungArgs &ra, bool need_ref) {
  c.args = read_manifest(ra.gendir + "/manifest_" + c.cls + ".txt");
  if (c.args.empty())
    return false;
  for (const auto &a : c.args)
    (a.out ? c.out_bytes : c.in_bytes) += a.bytes;
  if (!c.out_bytes) {
    fprintf(stderr, "error: %s has no output arg to check\n", c.cls.c_str());
    return false;
  }
  c.ref_path = ra.refdir + "/ref_" + c.cls + ".bin";
  c.in_path = ra.refdir + "/inputs_" + c.cls + ".bin";
  if (need_ref) {
    const long long rs = file_size(c.ref_path);
    if (rs < 0) {
      fprintf(stderr, "error: no reference for %s (%s)\n", c.cls.c_str(),
              c.ref_path.c_str());
      return false;
    }
    if ((size_t)rs != c.out_bytes) {
      fprintf(stderr, "error: %s is %lld bytes, the outputs are %zu\n",
              c.ref_path.c_str(), rs, c.out_bytes);
      return false;
    }
    c.ref.resize(c.out_bytes);
    std::ifstream rf(c.ref_path, std::ios::binary);
    if (!read_into(rf, c.ref.data(), c.out_bytes)) {
      fprintf(stderr, "error: short read of %s\n", c.ref_path.c_str());
      return false;
    }
  }
  long long is = file_size(c.in_path);
  if (is < 0) {
    mkdir(ra.refdir.c_str(), 0775);
    if (!write_inputs(c.args, c.in_path))
      return false;
    fprintf(stderr, "wrote %s (%zu bytes, seed %u)\n", c.in_path.c_str(),
            c.in_bytes, kSeed);
    is = file_size(c.in_path);
  }
  if ((size_t)is != c.in_bytes) {
    fprintf(stderr, "error: %s is %lld bytes, the inputs are %zu\n",
            c.in_path.c_str(), is, c.in_bytes);
    return false;
  }
  return true;
}

// Allocate one buffer per arg, fill the inputs from the inputs file (straight
// into the mapped buffers) and sync them once: no dispatch writes an input
// arg, so the inputs stay put across passes.
void stand_up_class(ClassRun &c, xrt::device &device) {
  std::ifstream inf(c.in_path, std::ios::binary);
  for (const auto &a : c.args) {
    c.bos.push_back(xrt::ext::bo{device, a.bytes});
    c.maps.push_back(c.bos.back().map<unsigned char *>());
    if (a.out)
      continue;
    if (!read_into(inf, c.maps.back(), a.bytes))
      throw std::runtime_error("short read of " + c.in_path);
    c.bos.back().sync(XCL_BO_SYNC_BO_TO_DEVICE);
  }
}

void bind_class(const ClassRun &c, xrt::run &r) {
  for (size_t i = 0; i < c.bos.size(); i++)
    r.set_arg((int)i, c.bos[i]);
}

// Fill every output buffer with 0xA5 and sync it before a dispatch.
void poison_class(ClassRun &c) {
  for (size_t i = 0; i < c.args.size(); i++)
    if (c.args[i].out) {
      std::memset(c.maps[i], kPoison, c.args[i].bytes);
      c.bos[i].sync(XCL_BO_SYNC_BO_TO_DEVICE);
    }
}

// Poison the outputs (untimed), then time one main:<cls> dispatch. Returns
// whether it completed.
bool dispatch_class(Bench &b, ClassRun &c, int timeout_ms) {
  poison_class(c);
  return b.measure("run", [&]() -> DispatchResult {
    xrt::run r(*c.k);
    bind_class(c, r);
    return timed_dispatch(r, timeout_ms);
  });
}

// Read back and byte-compare every output against the reference (untimed, in
// require). On a mismatch, detail names the first differing output.
bool check_class(Bench &b, ClassRun &c, std::string &detail) {
  return b.require(
      [&] {
        size_t off = 0;
        detail.clear();
        for (size_t i = 0; i < c.args.size(); i++) {
          if (!c.args[i].out)
            continue;
          c.bos[i].sync(XCL_BO_SYNC_BO_FROM_DEVICE);
          const unsigned char *want = c.ref.data() + off;
          off += c.args[i].bytes;
          if (std::memcmp(c.maps[i], want, c.args[i].bytes) == 0)
            continue;
          size_t first = 0, n = 0;
          for (size_t e = c.args[i].bytes; e-- > 0;)
            if (c.maps[i][e] != want[e]) {
              first = e;
              n++;
            }
          char msg[200];
          snprintf(msg, sizeof msg,
                   "%s: %zu byte(s) differ, first at byte %zu (got "
                   "0x%02x, want 0x%02x)",
                   c.args[i].name.c_str(), n, first, c.maps[i][first],
                   want[first]);
          detail = msg;
          return false;
        }
        return true;
      },
      "output mismatch vs ref_" + c.cls + ".bin", [] { sched_yield(); });
}

// --entries A,B,...: several classes dispatched in order inside one hardware
// context (one --entry per process cannot give it; G3's three-entry device
// case needs it). One process on the union ELF: main:init once, then each
// timed pass dispatches main:A, main:B, ... in list order, each against its
// own reference. A class listed twice shares one set of buffers and is
// re-poisoned before every dispatch, so a stale output cannot pass for a
// later one. A dispatch that does not complete stops the run: nothing is
// queued behind a hung sync.
int run_entries(Config &cfg, const RungArgs &ra) {
  std::vector<std::string> order;
  {
    std::stringstream s(ra.entries);
    std::string t;
    while (std::getline(s, t, ','))
      if (!t.empty())
        order.push_back(t);
  }
  if (order.empty()) {
    fprintf(stderr, "error: --entries is empty\n");
    return 2;
  }
  std::vector<ClassRun> classes;
  std::vector<size_t> slot;
  for (const auto &n : order) {
    size_t i = 0;
    while (i < classes.size() && classes[i].cls != n)
      i++;
    if (i == classes.size()) {
      classes.emplace_back();
      classes.back().cls = n;
      if (!load_class(classes.back(), ra, /*need_ref=*/true))
        return 2;
    }
    slot.push_back(i);
  }
  // step_pass calls step(b, s) for s = 1..steps: list position s is
  // slot[s - 1]. One accessor serves the dispatch and the printed order, so
  // the order check tests the dispatch's indexing.
  auto at = [&](int s) -> ClassRun & { return classes[slot[s - 1]]; };
  std::string order_line = "order:";
  for (int s = 1; s <= (int)order.size(); s++)
    order_line += " main:" + at(s).cls;
  printf("%s\n", order_line.c_str());
  fflush(stdout);
  if (ra.dry_order)
    return 0;
  const std::string elf =
      (cfg.tag.empty() ? std::string("union") : cfg.tag) + ".elf";
  const int timeout_ms = cfg.timeout_ms;
  std::optional<xrt::device> device;
  std::optional<xrt::elf> overlay;
  std::optional<xrt::hw_context> context;
  std::optional<xrt::ext::kernel> k_init;
  ReconfReport rpt;
  rpt.unit = "decode entry";
  rpt.header = "decode-union (rung 20) -- --entries " + ra.entries + " from " +
               elf + " (union overlay), warmup " + std::to_string(cfg.warmup) +
               ", iters " + std::to_string(cfg.iters) + ", timeout " +
               std::to_string(timeout_ms) + " ms";
  rpt.init_note = "init overlay";
  rpt.init_detail = [] {
    return std::string("create + kernel lookups + 1 load_pdi dispatch, ");
  };
  rpt.lat_detail = [] {
    return std::string("one main:<cls> dispatch of the list");
  };
  return reconf_bench(
      cfg, rpt, /*steps=*/(int)order.size(),
      [&](Bench &b) {
        device.emplace(0);
        overlay.emplace(elf);
        for (auto &c : classes)
          stand_up_class(c, *device);
        bool init_ok = b.measure("init", [&]() -> DispatchResult {
          auto t = std::chrono::high_resolution_clock::now();
          context.emplace(*device, *overlay);
          k_init.emplace(*context, "main:init");
          for (auto &c : classes)
            c.k.emplace(*context, "main:" + c.cls);
          double setup_us = us_since(t);
          xrt::run r_init(*k_init);
          // main:init is the overlay's load_pdi entry: it moves no data, so
          // the buffers bound here are never read. The single-entry path
          // binds its own class the same way.
          bind_class(classes[0], r_init);
          auto d = timed_dispatch(r_init, timeout_ms);
          return {setup_us + d.us, d.completed};
        });
        if (!init_ok)
          throw std::runtime_error("main:init timed out; no further dispatch");
      },
      [&](Bench &b, int s) {
        ClassRun &c = at(s);
        // A dispatch that did not complete leaves a hung sync in firmware:
        // queue nothing behind it.
        if (!dispatch_class(b, c, timeout_ms))
          throw std::runtime_error("main:" + c.cls + " (list position " +
                                   std::to_string(s) +
                                   ") timed out; no further dispatch");
        std::string detail;
        if (!check_class(b, c, detail)) // every failing dispatch prints
          fprintf(stderr,
                  "\nmismatch: main:%s (list position %d of %zu) vs %s: %s\n",
                  c.cls.c_str(), s, order.size(), c.ref_path.c_str(),
                  detail.c_str());
      });
}
} // namespace

int main(int argc, char **argv) {
  const RungArgs ra = take_rung_args(argc, argv);
  Config cfg = parse_args(argc, argv);
  if (!ra.entries.empty()) {
    if (!ra.entry.empty()) {
      fprintf(stderr, "error: --entry and --entries are exclusive\n");
      return 2;
    }
    if (ra.bw || ra.ref) {
      fprintf(stderr,
              "error: --entries runs the union ELF only (no --bw, no --ref)\n");
      return 2;
    }
    if (ra.gendir.empty() || ra.refdir.empty()) {
      fprintf(stderr, "error: --gendir and --refdir are required\n");
      return 2;
    }
    return run_entries(cfg, ra);
  }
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
  // Everything up to the device open reads or writes files only.
  ClassRun c;
  c.cls = cls;
  if (!load_class(c, ra, /*need_ref=*/!ra.ref))
    return 2;
  const std::vector<Arg> &args = c.args;

  const std::string elf =
      (cfg.tag.empty() ? (ra.bw ? cls : std::string("union")) : cfg.tag) +
      ".elf";
  const std::string entry = "main:" + cls;
  const int timeout_ms = cfg.timeout_ms;

  std::optional<xrt::device> device;
  std::optional<xrt::elf> overlay;

  auto stand_up_buffers = [&] {
    device.emplace(0);
    overlay.emplace(elf);
    stand_up_class(c, *device);
  };

  if (ra.ref) {
    // The reference: one blockwrites dispatch, every output byte to
    // ref_<cls>.bin.
    try {
      stand_up_buffers();
      xrt::hw_context context(*device, *overlay);
      xrt::ext::kernel k(context, entry);
      poison_class(c);
      xrt::run r(k);
      bind_class(c, r);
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
        c.bos[i].sync(XCL_BO_SYNC_BO_FROM_DEVICE);
        for (size_t e = 0; e < args[i].bytes; e++)
          poisoned[i] += c.maps[i][e] == kPoison;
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
          write_atomic(c.ref_path,
                       [&](std::ofstream &f) {
                         for (size_t i = 0; i < args.size(); i++)
                           if (args[i].out)
                             f.write((const char *)c.maps[i],
                                     (std::streamsize)args[i].bytes);
                       }) &&
          write_atomic(poison_path, [&](std::ofstream &f) {
            for (size_t i = 0; i < args.size(); i++)
              if (args[i].out)
                f << args[i].name << " " << args[i].bytes << " " << poisoned[i]
                  << "\n";
          });
      if (!wrote) {
        fprintf(stderr, "error: cannot write %s / %s\n", c.ref_path.c_str(),
                poison_path.c_str());
        return 2;
      }
      printf("ref: wrote %s (%zu bytes) from %s %s in %.0f us\n",
             c.ref_path.c_str(), c.out_bytes, elf.c_str(), entry.c_str(), d.us);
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
      std::to_string(args.size()) + " args, in " + std::to_string(c.in_bytes) +
      " B, out " + std::to_string(c.out_bytes) + " B, warmup " +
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
  std::optional<xrt::ext::kernel> k_init;

  // Timed "init" = the resident create + the kernel lookups (+ the one
  // main:init dispatch on the union), then one untimed main:<cls> dispatch.
  auto measure_init = [&](Bench &b) {
    b.warm([&] {
      xrt::hw_context warm(*device, *overlay);
      if (bw)
        return;
      auto kw = xrt::ext::kernel(warm, "main:init");
      xrt::run rw(kw);
      bind_class(c, rw);
      timed_dispatch(rw, timeout_ms); // discarded
    });
    b.measure("init", [&]() -> DispatchResult {
      auto t = std::chrono::high_resolution_clock::now();
      context.emplace(*device, *overlay);
      if (!bw)
        k_init.emplace(*context, "main:init");
      c.k.emplace(*context, entry);
      double setup_us = us_since(t);
      if (bw)
        return {setup_us, true};
      xrt::run r_init(*k_init);
      bind_class(c, r_init);
      auto d = timed_dispatch(r_init, timeout_ms);
      return {setup_us + d.us, d.completed};
    });
    xrt::run r(*c.k);
    bind_class(c, r);
    b.require(timed_dispatch(r, timeout_ms).completed,
              "untimed " + entry + " after init did not complete");
  };

  bool reported = false; // the first mismatch's detail, once
  return reconf_bench(
      cfg, rpt, /*steps=*/1,
      [&](Bench &b) {
        stand_up_buffers();
        measure_init(b);
      },
      [&](Bench &b, int) {
        dispatch_class(b, c, timeout_ms);
        std::string detail;
        if (!check_class(b, c, detail) && !reported) {
          reported = true;
          fprintf(stderr, "\nmismatch: %s vs %s: %s\n", entry.c_str(),
                  c.ref_path.c_str(), detail.c_str());
        }
      });
}
