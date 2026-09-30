#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of c5a_run.py's pure helpers (no device)."""

import os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c5a_run as C

assert (
    C.oldmk("make BUILDDIR=x all")
    == "make -o force-genflags -o force-aiecc-flags -o ../common/common.mk -o Makefile BUILDDIR=x all"
)
assert C.oldmk("./test.exe 1") == "./test.exe 1"
with tempfile.TemporaryDirectory() as d:

    def log(s):
        p = os.path.join(d, "l")
        open(p, "w").write(s)
        return p

    assert C.classify(0, 0, "PASS", log("PASS!")) == "PASS"
    assert C.classify(1, 0, "FAIL", log("FAIL! 3 mismatch(es); x")) == "mismatch 3"
    assert C.classify(1, 1, "FAIL", log("FAIL! 3 mismatch(es); 1 timeouts")) == "hang"
    assert C.classify(1, 0, "NONE", log("")) == "hang"
    assert C.classify(3, -1, "NOTRUN", log("")) == "NOTRUN"
print("test_c5a_run: OK")
