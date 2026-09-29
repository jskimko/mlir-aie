//===- test_harness_order.cpp ---------------------------------*- C++ -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
// harness_order: the seeded config order of one pass (E1 orderings falsifier).
#include "harness.h"
#include <cassert>
#include <set>
int main() {
  auto p = harness_order(8, /*seed=*/7, /*pass=*/3);
  assert(p.size() == 8);
  assert(std::set<int>(p.begin(), p.end()) ==
         std::set<int>({1, 2, 3, 4, 5, 6, 7, 8}));
  assert(p == harness_order(8, 7, 3));
  assert(p != harness_order(8, 7, 4));
  auto id = harness_order(8, /*seed=*/0, 3); // seed 0 = identity
  for (int i = 0; i < 8; i++)
    assert(id[i] == i + 1);
  std::puts("test_harness_order: OK");
  return 0;
}
