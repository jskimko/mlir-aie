#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Build llama's fused decode ELF for one reconfig method WITHOUT touching the device: every operator's
get_callable is stubbed (no NPUKernel/XRT load), and construction stops right after the fused decode op has
compiled. Run from tmp/llama_run so build_elf/<method>/ lands there. usage: llama_build_only.py <method|expand>
"""

import os, sys, time

sys.path.insert(
    0,
    os.environ.get(
        "LLAMA_DIR",
        "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt/iron/applications/llama_3.2_1b",
    ),
)
import iron.common.base as B
import iron.common.sequence as Q
import llama_inference_harness as harness
import llama_npu


class Built(Exception):
    pass


def _all(c):
    for s in c.__subclasses__():
        yield s
        yield from _all(s)


for cls in _all(B.AIEOperatorBase):
    if "get_callable" in cls.__dict__:
        cls.get_callable = lambda self: (lambda *a, **k: None)


def _seq_callable(self):
    raise Built


Q.OperatorSequence.get_callable = _seq_callable
m = None if sys.argv[1] == "expand" else sys.argv[1]
config, state = harness.init(
    "llama-dummy/model.safetensors",
    "llama-dummy/tokenizer.model",
    prompt=harness.get_prompt(8),
)
t0 = time.perf_counter()
try:
    llama_npu.AIELlamaOperators(config, llama_npu.max_seq_len, reconfig_method=m)
except Built:
    print(
        f"[build-only] {sys.argv[1]} fused decode compiled in {time.perf_counter() - t0:.0f}s",
        flush=True,
    )
    sys.exit(0)
print(
    "[build-only] construction ended without reaching the fused decode get_callable",
    flush=True,
)
sys.exit(1)
