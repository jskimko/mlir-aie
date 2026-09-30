// X.ctx: where does hw_context creation fail?
//   xctx <N> <elf-dir> <prefix> <suffix>
// Creates hw_contexts for full ELFs <elf-dir>/<prefix><i><suffix>, i = 1..N,
// one after another, and a kernel (main:config_i) on each. Logs one line per
// creation with its time, and catches the first exception:
//   CREATE_OK i us=...        context and kernel i exist
//   CREATE_FAIL i what=...    the exception text (expected behavior, not a
//   device fault); stops there RESULT N=<N> created=<k> failed=<0|1>
// It never dispatches, so no device command runs beyond context and kernel
// creation. Never interrupt it.
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <optional>
#include <string>
#include <vector>

#include <xrt/experimental/xrt_elf.h>
#include <xrt/experimental/xrt_ext.h>
#include <xrt/xrt_device.h>
#include <xrt/xrt_kernel.h>

int main(int argc, char **argv) {
  if (argc != 5) {
    std::fprintf(stderr, "usage: xctx N elf-dir prefix suffix\n");
    return 2;
  }
  const int N = std::atoi(argv[1]);
  const std::string dir = argv[2], pre = argv[3], suf = argv[4];
  std::vector<xrt::elf> elfs;
  xrt::device dev(0);
  std::vector<std::optional<xrt::hw_context>> ctx(N);
  std::vector<std::optional<xrt::ext::kernel>> ker(N);
  int created = 0;
  bool failed = false;
  for (int i = 1; i <= N; i++) {
    const std::string path = dir + "/" + pre + std::to_string(i) + suf;
    auto t = std::chrono::high_resolution_clock::now();
    try {
      elfs.emplace_back(path);
      ctx[i - 1].emplace(dev, elfs.back());
      ker[i - 1].emplace(*ctx[i - 1], "main:config_" + std::to_string(i));
    } catch (const std::exception &e) {
      std::string w = e.what();
      for (auto &c : w)
        if (c == '\n')
          c = ' ';
      std::printf("CREATE_FAIL %d what=%s\n", i, w.c_str());
      failed = true;
      break;
    }
    double us = std::chrono::duration<double, std::micro>(
                    std::chrono::high_resolution_clock::now() - t)
                    .count();
    std::printf("CREATE_OK %d us=%.1f\n", i, us);
    created++;
  }
  std::printf("RESULT N=%d created=%d failed=%d\n", N, created, failed ? 1 : 0);
  // destroy in reverse order
  for (int i = N - 1; i >= 0; i--) {
    ker[i].reset();
    ctx[i].reset();
  }
  return 0;
}
