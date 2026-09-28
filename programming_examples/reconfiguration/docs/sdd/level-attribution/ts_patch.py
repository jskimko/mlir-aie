#!/usr/bin/env python3
# Apply the env-gated per-dispatch timestamp/CPU record to common/harness.h (run only when no campaign is running).
p = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/common/harness.h"
s = open(p).read()


def rep(old, new):
    global s
    assert s.count(old) == 1, old
    s = s.replace(old, new)


rep(
    """struct DispatchResult {
  double us;
  bool completed;
};""",
    """struct DispatchResult {
  double us;
  bool completed;
  double t0_us = -1; // start, us since the first timed dispatch (for HARNESS_TSTAMP)
  int cpu = -1;      // CPU the host thread is on after wait() returns
};""",
)
rep(
    """inline DispatchResult timed_dispatch(xrt::run &run_h, int timeout_ms) {
  auto t = std::chrono::high_resolution_clock::now();
  run_h.start();
  ert_cmd_state st = run_h.wait(std::chrono::milliseconds(timeout_ms));
  return {us_since(t), st == ERT_CMD_STATE_COMPLETED};
}""",
    """inline DispatchResult timed_dispatch(xrt::run &run_h, int timeout_ms) {
  static const auto epoch = std::chrono::high_resolution_clock::now();
  auto t = std::chrono::high_resolution_clock::now();
  run_h.start();
  ert_cmd_state st = run_h.wait(std::chrono::milliseconds(timeout_ms));
  double us = us_since(t);
  return {us, st == ERT_CMD_STATE_COMPLETED,
          std::chrono::duration<double, std::micro>(t - epoch).count(),
          sched_getcpu()};
}""",
)
rep(
    """  double us = 0;
  bool completed = true; // false = timed out
};""",
    """  double us = 0;
  bool completed = true; // false = timed out
  double t0_us = -1;     // DispatchResult::t0_us
  int cpu = -1;          // DispatchResult::cpu
};""",
)
rep(
    """      s.us = d.us;
      s.completed = d.completed;
      res_.samples.push_back(std::move(s));""",
    """      s.us = d.us;
      s.completed = d.completed;
      s.t0_us = d.t0_us;
      s.cpu = d.cpu;
      res_.samples.push_back(std::move(s));""",
)
rep(
    """    f << s.pass << " " << s.instance << " " << s.stream << " " << s.us << " "
      << (s.completed ? 1 : 0) << "\\n";
}""",
    """    f << s.pass << " " << s.instance << " " << s.stream << " " << s.us << " "
      << (s.completed ? 1 : 0) << "\\n";
  // HARNESS_TSTAMP=1: a side file with each sample's start time and the host
  // thread's CPU after wait() (latency-level attribution); the main file is
  // unchanged.
  if (getenv("HARNESS_TSTAMP")) {
    std::ofstream t(path + ".ts");
    t << "pass instance stream t0_us us cpu\\n" << std::fixed << std::setprecision(3);
    for (const auto &s : r.samples)
      t << s.pass << " " << s.instance << " " << s.stream << " " << s.t0_us << " " << s.us
        << " " << s.cpu << "\\n";
  }
}""",
)
if "#include <sched.h>" not in s:
    rep("#include <chrono>\n", "#include <chrono>\n#include <sched.h>\n")
open(p, "w").write(s)
print("patched")
