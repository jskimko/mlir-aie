#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Device: interleaved llama decode timing. Each rep runs every arm once in a seeded shuffled order; one invocation =
llama_npu.py --num-tokens 32 --prompt-len 8 with per-token dispatch times in LLAMA_DISPATCH_LOG. Raw logs persisted,
parsed offline. One re-run per failed arm; a second failure stops. usage: llama_timing.py REPS SEED TAG
"""

import os, random, subprocess, sys

T = os.environ["TMPDIR"]
reps, seed, tag = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
R = os.environ.get(
    "LLAMA_DIR",
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt/iron/applications/llama_3.2_1b",
)
ARMS = (
    os.environ["LT_ARMS"].split()
    if os.environ.get("LT_ARMS")
    else [
        "expand",
        "ctrlpkt",
        "ctrlpkt_column",
        "ctrlpkt_span",
        "ctrlpkt_parallel",
        "ctrlpkt_parallel_column",
        "ctrlpkt_parallel_span",
    ]
)
out = open(f"{T}/lt_{tag}.txt", "w")
for k in range(1, reps + 1):
    order = list(ARMS)
    random.Random(seed * 1000 + k).shuffle(order)
    for m in order:
        for t in (1, 2):
            base = f"{T}/lt_{tag}_{m}_rep{k}_r{t}"
            env = dict(os.environ, LLAMA_DISPATCH_LOG=base + ".disp")
            cmd = [
                sys.executable,
                f"{R}/llama_npu.py",
                "llama-dummy/model.safetensors",
                "llama-dummy/tokenizer.model",
                "--num-tokens",
                "32",
                "--prompt-len",
                "8",
            ] + ([] if m == "expand" else ["--reconfig-method", m])
            with open(base + ".log", "w") as f:
                rc = subprocess.run(
                    cmd,
                    cwd=f"{T}/llama_run",
                    env=env,
                    stdout=f,
                    stderr=subprocess.STDOUT,
                ).returncode
            n = (
                len(open(base + ".disp").read().split())
                if os.path.exists(base + ".disp")
                else 0
            )
            out.write(f"rep={k} {m} try={t} rc={rc} tokens={n}\n")
            out.flush()
            if rc == 0 and n >= 31:
                break
            if t == 2:
                out.write(f"STOP at rep={k} {m}\n")
                out.close()
                sys.exit(1)
out.write("TIMING DONE\n")
out.close()
