#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Device: one invocation of decode's folded runlist (build 2048, AFOLDS=scale,softmax,rope,strided,kv),
delivered as the demo ships it (blockwrites). Builds the folded arm exactly as demo_fullforward_folded2.main does
(same dummy config, realistic init, shared x/rope inputs), then W untimed + I timed dispatches; writes every
per-dispatch elapsed (us) to argv[3]. No baseline arm, no correctness gate (the demo's gate is run once separately).
usage: a0_token_driver.py W I out.txt"""

import os, sys, time
from pathlib import Path

D = os.environ.get(
    "DECODE_FOLD_DIR",
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-npu/llama-fold/decode-ffn-fold",
)
os.chdir(D)
sys.path.insert(0, D)
import torch
import demo_fullforward_folded2 as m

W, I, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
torch.manual_seed(0)
cfg = m.build_dummy_config()
for k in list(cfg.weights.keys()):
    wt = cfg.weights[k]
    if wt.dim() == 2:
        cfg.weights[k] = (wt.float() / (wt.shape[1] ** 0.5)).to(torch.bfloat16)
# inputs in main's RNG order: x_vec then rope_vec, after the weight scaling
x_vec = m.rbf16(cfg.emb_dim)
rope_vec = m.rbf16(cfg.n_heads * cfg.head_dim)
t0 = time.perf_counter()
fold, fold_op = m.build_folded2(
    cfg,
    2048,
    fold=True,
    fold_k=None,
    fold_mode="full",
    afolds={"scale", "softmax", "rope", "strided", "kv"},
    angle_row=rope_vec[: cfg.head_dim],
)
nf, _ = m.count_configs(fold_op.runlist)
print(f"[drv] built {time.perf_counter()-t0:.1f}s configs={nf}", flush=True)
assert nf == 178, nf
xb = fold.get_buffer("x").torch_view()
x_full = torch.zeros(xb.numel(), dtype=torch.bfloat16)
x_full[: x_vec.numel()] = x_vec.flatten()
try:
    rn = fold.get_buffer("rope_angles").torch_view().numel()
except (KeyError, ValueError):
    rn = rope_vec.numel()
r_full = torch.zeros(rn, dtype=torch.bfloat16)
r_full[: min(rn, rope_vec.numel())] = rope_vec.flatten()[:rn]
m.set_inputs(fold, 2048, x_full, r_full)
for _ in range(W):
    fold()
# completion gate: a dispatch that did not run leaves logits zero or non-finite

disp = []
for _ in range(I):
    fold()
    disp.append(fold.last_elapsed * 1e6)
lg = fold.get_buffer("logits").to_torch().float()
assert bool((lg != 0).any()) and bool(
    torch.isfinite(lg).all()
), "logits zero/non-finite after the timed dispatches"
with open(out, "w") as f:
    f.write("\n".join(f"{x:.3f}" for x in disp) + "\n")
print(
    f"[drv] W={W} I={I} min={min(disp):.1f} med={sorted(disp)[len(disp)//2]:.1f} us",
    flush=True,
)
