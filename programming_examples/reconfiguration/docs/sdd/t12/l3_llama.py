#!/usr/bin/env python3
"""T12 llama block (E4): shipped (A-expand, rebuilt at mlir-aie 3a6616cd6) vs column-parallel + merged enable vs
+ within-column multicast (build_elf_g1, 2026-09-27 toolchain; the default and merged-enable emission is unchanged
since). Per-token main:init at the default (every token; IRON_CTRLPKT_INIT_ONCE unset). Interleaved, seeded shuffle.
Before each invocation the arm's option stamp is checked so iron never recompiles. After it: rc 0, >= 31 tokens,
and no compile (sampling is stochastic, so the text is not a gate; logits are checked by the correctness
mode afterwards). Any failure stops with no re-run. usage: l3_llama.py <reps>"""

import hashlib, os, random, statistics as st, subprocess, sys

sys.path.insert(
    0,
    "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools",
)
import lat_stats as L

T = os.environ["TMPDIR"]
RUN = f"{T}/llama_run"
R = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt/iron/applications/llama_3.2_1b"
ARMS = {
    "expand": (
        "--dump-intermediates",
        f"{T}/llama_stamp_l3_expand.txt",
        f"{RUN}/build_elf",
    ),
    "ctrlpkt_parallel": (
        "--dump-intermediates --ctrlpkt-merge-enable",
        f"{T}/llama_stamp_g1_ctrlpkt_parallel.txt",
        f"{RUN}/build_elf/ctrlpkt_parallel",
    ),
    "ctrlpkt_parallel_column": (
        "--dump-intermediates --ctrlpkt-merge-enable",
        f"{T}/llama_stamp_g1_ctrlpkt_parallel_column.txt",
        f"{RUN}/build_elf/ctrlpkt_parallel_column",
    ),
}
out, med, ref = open(f"{T}/l3_llama.txt", "w"), {}, None
for k in range(1, int(sys.argv[1]) + 1):
    order = list(ARMS)
    random.Random(2014 * 1000 + k).shuffle(order)
    for m in order:
        flags, stamp, bdir = ARMS[m]
        env = dict(os.environ, AIECC_EXTRA_FLAGS=flags)
        env.pop("IRON_CTRLPKT_INIT_ONCE", None)
        if subprocess.run(
            [sys.executable, f"{T}/c_llama_stamp.py", m, bdir, stamp],
            capture_output=True,
            env=env,
        ).returncode:
            out.write(f"STOP rep={k} {m}: stamp mismatch, NOT RUN\n")
            out.close()
            sys.exit(1)
        base = f"{T}/l3_{m}_rep{k}"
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
                cwd=RUN,
                env=dict(env, LLAMA_DISPATCH_LOG=base + ".disp"),
                stdout=f,
                stderr=subprocess.STDOUT,
            ).returncode
        log = open(base + ".log", errors="replace").read()
        dd = (
            open(base + ".disp").read().split()
            if os.path.exists(base + ".disp")
            else []
        )
        comp = log.count("aiecc") + log.count("Compiling")
        out.write(f"rep={k} {m} rc={rc} tokens={len(dd)} compiled={comp}\n")
        out.flush()
        if rc or comp or len(dd) < 31:
            out.write(f"STOP rep={k} {m} (no re-run)\n")
            out.close()
            sys.exit(1)
        med.setdefault(m, {})[k] = st.median(float(x) for x in dd[4:32])
for m in ARMS:
    b = st.median(med[m].values())
    out.write(f"{m}: median of per-invocation token medians {b:.1f} us/token\n")
for a in ("ctrlpkt_parallel", "ctrlpkt_parallel_column"):
    p = L.paired(med[a], med["expand"])
    b = st.median(med["expand"].values())
    out.write(
        f"{a} - expand: {p['median_diff']:+.1f} us/token [{p['lo']:+.1f}, {p['hi']:+.1f}] ({100*p['median_diff']/b:+.2f}%) +{p['pos']}/-{p['neg']}\n"
    )
p = L.paired(med["ctrlpkt_parallel_column"], med["ctrlpkt_parallel"])
out.write(
    f"column - parallel (both merged enable): {p['median_diff']:+.1f} us/token [{p['lo']:+.1f}, {p['hi']:+.1f}] +{p['pos']}/-{p['neg']}\n"
)
out.write("L3 DONE\n")
out.close()
