#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 C4 split pass (llama_split.md R3): the fold arms' --data-only-entries builds (RUN=$TMPDIR/e1/c4_do), one
fresh-process launch per (arm, k), arms interleaved in a seeded shuffle per k (seed 2105*1000 + k). Each launch runs 32
normal tokens (dispatch log), then one token part by part (IRON_RECONFIG_PARTS=1) and the same position again normally;
the two tokens' logits must be bit-identical. Raw per-launch output: $TMPDIR/<tag>_<arm>_rep<k>.{txt,disp,log}.
A launch that fails (rc, compile, logits differ, short dispatch log) stops the session with no re-run.
H4 (final handoff, Llama per transition): --h4 runs every split arm -- write32 (CTE-T), fused_bw (CTE),
ctrlpkt_parallel (CPR-G), ctrlpkt_parallel_column (CPR-M1), ctrlpkt_parallel_span (CPR-M8) -- from one run dir
(default $TMPDIR/e1/h4_do, built by h4_build_all.sh; --get keeps the two MLIR modules the model's multicast walk reads
beside the measured build's per-part command streams), seed 2111*1000 + k.
usage: c4_parts.py [--reps 20] [--first 1] [--tag e1c4p] [--run DIR] [--span | --h4] [--only ARM,...]
"""

import argparse, os, random, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.environ["TMPDIR"]
IRON = os.environ.get(
    "IRON_LLAMA",
    os.path.join(T, "..", "amd-iron-ctrlpkt", "iron", "applications", "llama_3.2_1b"),
)  # amd-iron-ctrlpkt 12fcfbd
ARMS = {
    "write32": "--data-only-entries",
    "ctrlpkt_parallel": "--ctrlpkt-merge-enable --data-only-entries",
    "ctrlpkt_parallel_column": "--ctrlpkt-merge-enable --data-only-entries",
}
SPAN = {
    "ctrlpkt_parallel_span": "--ctrlpkt-merge-enable --data-only-entries"
}  # S2: CPR-M8 (--span)
# H4: every split arm (--get adds npu_materialized.mlir / input_physical.mlir to the outputs); CTE = amd-iron fused_bw (the split union module built
# plainly with --expand-load-pdis)
H4 = {
    "write32": "--data-only-entries --get=npu_materialized.mlir,input_physical.mlir",
    "fused_bw": "--data-only-entries --get=npu_materialized.mlir,input_physical.mlir",
    "ctrlpkt_parallel": "--ctrlpkt-merge-enable --data-only-entries --get=npu_materialized.mlir,input_physical.mlir",
    "ctrlpkt_parallel_column": "--ctrlpkt-merge-enable --data-only-entries --get=npu_materialized.mlir,input_physical.mlir",
    "ctrlpkt_parallel_span": "--ctrlpkt-merge-enable --data-only-entries --get=npu_materialized.mlir,input_physical.mlir",
}
TOKENS = 32


def launch(run, m, flags, base, runner=subprocess.run):
    env = dict(os.environ, AIECC_EXTRA_FLAGS=flags)
    env.pop("IRON_CTRLPKT_INIT_ONCE", None)
    if runner(
        [sys.executable, f"{T}/c_llama_stamp.py", m, f"{run}/build_elf/{m}"],
        capture_output=True,
        env=env,
    ).returncode:
        return "stamp mismatch, NOT RUN"
    cmd = [
        sys.executable,
        f"{IRON}/llama_npu.py",
        "llama-dummy/model.safetensors",
        "llama-dummy/tokenizer.model",
        "--num-tokens",
        str(TOKENS),
        "--prompt-len",
        "8",
        "--reconfig-method",
        m,
    ]
    with open(base + ".log", "w") as f:
        rc = runner(
            cmd,
            cwd=run,
            env=dict(
                env,
                IRON_RECONFIG_PARTS="1",
                IRON_RECONFIG_PARTS_LOG=base + ".txt",
                LLAMA_DISPATCH_LOG=base + ".disp",
            ),
            stdout=f,
            stderr=subprocess.STDOUT,
        ).returncode
    log = open(base + ".log", errors="replace").read()
    txt = open(base + ".txt").read() if os.path.exists(base + ".txt") else ""
    dd = open(base + ".disp").read().split() if os.path.exists(base + ".disp") else []
    comp = log.count("aiecc") + log.count("Compiling")
    eq = "parts_logits_equal_normal True" in txt
    status = f"rc={rc} tokens={len(dd)} compiled={comp} logits_equal={eq}"
    return (
        status
        if not (rc or comp or not eq or len(dd) < TOKENS - 1)
        else "FAIL " + status
    )


def main(argv=None, runner=subprocess.run, batch=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--first", type=int, default=1)
    ap.add_argument("--tag", default="e1c4p")
    ap.add_argument("--run", default=f"{T}/e1/c4_do")
    ap.add_argument(
        "--span", action="store_true", help="add ctrlpkt_parallel_span (CPR-M8, S2)"
    )
    ap.add_argument(
        "--h4",
        action="store_true",
        help="H4: every split arm incl. CPR-M8 and CTE (fused_bw); run dir h4_do unless --run",
    )
    ap.add_argument(
        "--only", help="comma-separated arms to keep (e.g. fused_bw for T2)"
    )
    a = ap.parse_args(argv)
    arms = H4 if a.h4 else dict(ARMS, **(SPAN if a.span else {}))
    if a.only:
        arms = {m: arms[m] for m in a.only.split(",")}
    seed = 2111 if a.h4 else 2105
    if a.h4 and a.run == f"{T}/e1/c4_do":
        a.run = f"{T}/e1/h4_do"
    batch = batch or (
        lambda ph: runner(
            ["bash", os.path.join(HERE, "c_batch.sh"), ph, a.tag]
        ).returncode
        == 0
    )
    out = open(f"{T}/{a.tag}.txt", "w")
    if not batch("pre"):
        out.write("STOP validate pre\n")
        return 1
    for k in range(a.first, a.first + a.reps):
        order = list(arms)
        random.Random(seed * 1000 + k).shuffle(order)
        for m in order:
            status = launch(a.run, m, arms[m], f"{T}/{a.tag}_{m}_rep{k}", runner)
            out.write(f"rep={k} {m} {status}\n")
            out.flush()
            if status.startswith(("FAIL", "stamp")):
                out.write(f"STOP rep={k} {m} (no re-run)\n")
                out.close()
                batch("post")
                return 1
    ok = batch("post")
    out.write(f"validate post {'ok' if ok else 'FAILED'}\nC4P DONE\n")
    out.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
