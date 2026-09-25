//===- test_harness_samples.cpp -------------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
// write_samples: one line per recorded sample, ns resolution, stand-up first.
#include "harness.h"
#include <cassert>
#include <fstream>

int main() {
  Results r;
  r.iters = 2;
  r.samples.push_back({"init", 0, -1, 43409.25, true});
  r.samples.push_back({"run", 1, 0, 90.125, true});
  r.samples.push_back({"run", 1, 1, 88.5, false});
  write_samples(r, "samples_test.txt");
  std::ifstream f("samples_test.txt");
  std::string l;
  std::getline(f, l);
  assert(l == "pass instance stream us completed");
  std::getline(f, l);
  assert(l == "-1 0 init 43409.250 1");
  std::getline(f, l);
  assert(l == "0 1 run 90.125 1");
  std::getline(f, l);
  assert(l == "1 1 run 88.500 0");
  assert(!std::getline(f, l));
  // parse_args carries the path
  const char *argv[] = {"t", "--samples", "x.txt"};
  Config c = parse_args(3, const_cast<char **>(argv));
  assert(c.samples_path == "x.txt");
  // us_since keeps sub-microsecond resolution: 1500 ns ago reads >= 1.5 us
  // (the truncating version read 1)
  auto t = std::chrono::high_resolution_clock::now() -
           std::chrono::nanoseconds(1500);
  double us = us_since(t);
  assert(us >= 1.5 && us < 1000.0);
  std::puts("test_harness_samples: OK");
  return 0;
}
