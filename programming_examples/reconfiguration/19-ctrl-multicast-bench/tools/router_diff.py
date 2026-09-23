#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Byte-identity of a router change over the lit corpus: runs every test file
# that mentions --aie-create-pathfinder-flows through two aie-opt binaries
# with the same flags (the pass alone, --split-input-file) and reports each
# file whose stdout, stderr or exit code differs. It does not replay a file's
# own RUN-line flags, so it is a coarse net; the lit suite is the fine one.
#   python3 router_diff.py <old aie-opt> <new aie-opt> [test root]
import glob
import subprocess
import sys

old, new = sys.argv[1], sys.argv[2]
root = sys.argv[3] if len(sys.argv) > 3 else "test"
diffs = files = 0
for f in sorted(glob.glob(f"{root}/**/*.mlir", recursive=True)):
    if "aie-create-pathfinder-flows" not in open(f, errors="replace").read():
        continue
    files += 1
    args = ["--aie-create-pathfinder-flows", "--split-input-file", f]
    a = subprocess.run([old, *args], capture_output=True, text=True)
    b = subprocess.run([new, *args], capture_output=True, text=True)
    if (a.returncode, a.stdout, a.stderr) != (b.returncode, b.stdout, b.stderr):
        diffs += 1
        print(f"DIFF {f}: rc {a.returncode}->{b.returncode}")
print(f"{files} files, {diffs} differ")
sys.exit(1 if diffs else 0)
