#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 C4 (P0-4, X8 P1 arms): the Llama 3.2 1B decode session. One paired session, arms interleaved in a seeded
shuffle per launch (seed 2104*1000 + k), each launch `llama_npu.py --num-tokens 128 --prompt-len 8` (the fixed
dummy-model prompt) with the default per-token main:init (IRON_CTRLPKT_INIT_ONCE unset). Token latency = the
dispatch log's per-token times, the first 8 tokens discarded; statistic = median of per-launch token medians,
paired bootstrap 95% CIs and paired ratios against the named baselines.

Arms (build dirs under RUN; `expand` is build_elf, the others build_elf/<method>), with the AIECC_EXTRA_FLAGS the
build used (checked against its fused_op.elf.aiecc_options stamp before every launch, so iron never recompiles):
  expand                   ""                           shipped blockwrites (--expand-load-pdis)
  write32                  ""                           reset-free write32 (new)
  ctrlpkt_parallel         "--ctrlpkt-merge-enable"     CPR
  inband3332               ""                           #3332 (P1-6, --p1)
  ctrlpkt_parallel_column  "--ctrlpkt-merge-enable"     CPR + within-column multicast (P1-6, --p1)
Build them first at the campaign commit (no build during the session), e.g.
  AIECC_EXTRA_FLAGS="<flags>" bash programming_examples/reconfiguration/docs/sdd/e1/x8_build.sh $RUN <method|expand> c4_<arm>
and check each against Task 10's build (arm_counts.py --unique; x8_ident.py) before the session.

After each launch: rc 0, >= 128 tokens in the dispatch log and no compile, else STOP with no re-run. Validate and
the kernel journal bracket the session (c_batch.sh pre/post, tracked beside this file). The per-part split (x8_parts.sh) and the logits check
against expand (x8_correct.sh) run after it, per plan Task 12 Step 5.

usage: c4_llama.py [--reps 10] [--first 1] [--p1] [--span] [--pk] [--run DIR] [--tag e1c4]   (default RUN=$TMPDIR/e1/c4)
"""

import argparse, os, random, statistics as st, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(
    0, os.path.join(HERE, "..", "..", "..", "19-ctrl-multicast-bench", "tools")
)
import lat_stats as L

T = os.environ["TMPDIR"]
IRON = os.environ.get(
    "IRON_LLAMA",
    os.path.join(T, "..", "amd-iron-ctrlpkt", "iron", "applications", "llama_3.2_1b"),
)  # amd-iron-ctrlpkt 12fcfbd
CORE = {"expand": "", "write32": "", "ctrlpkt_parallel": "--ctrlpkt-merge-enable"}
P1 = {"inband3332": "", "ctrlpkt_parallel_column": "--ctrlpkt-merge-enable"}
# S2 (CPR-M8): span multicast over all 8 columns; the drain merge is aiecc's default under --reconfig-method=ctrlpkt
SPAN = {"ctrlpkt_parallel_span": "--ctrlpkt-merge-enable"}
RTE = {
    "loadpdi_union": ""
}  # F1b: runtime expansion in one context (native load_pdi folded into the union ELF), --rte
# packaging A/B (paper session 2026-10-01): identical native load_pdi content, static main:sequence
# (SequenceFullELFCallable) vs the union runlist (SequenceUnionRunlistCallable); --pk runs only these two
PK = {"loadpdi": "", "loadpdi_union": ""}
TOKENS, DISCARD = 128, 8
# (name, a, b): paired a - b and a / b
CONTRASTS = [
    ("write32 - expand", "write32", "expand"),
    ("CPR - expand", "ctrlpkt_parallel", "expand"),
    ("CPR - write32", "ctrlpkt_parallel", "write32"),
    ("inband3332 - expand", "inband3332", "expand"),
    ("CPR - inband3332", "ctrlpkt_parallel", "inband3332"),
    ("column - CPR", "ctrlpkt_parallel_column", "ctrlpkt_parallel"),
    ("span - CPR", "ctrlpkt_parallel_span", "ctrlpkt_parallel"),
    ("span - column", "ctrlpkt_parallel_span", "ctrlpkt_parallel_column"),
    ("loadpdi_union - expand", "loadpdi_union", "expand"),
    ("loadpdi_union - loadpdi (packaging)", "loadpdi_union", "loadpdi"),
]


def bdir(run, m):
    return f"{run}/build_elf" if m == "expand" else f"{run}/build_elf/{m}"


def launch(run, m, flags, base, runner=subprocess.run):
    env = dict(os.environ, AIECC_EXTRA_FLAGS=flags)
    env.pop("IRON_CTRLPKT_INIT_ONCE", None)
    if runner(
        [sys.executable, f"{T}/c_llama_stamp.py", m, bdir(run, m)],
        capture_output=True,
        env=env,
    ).returncode:
        return None, "stamp mismatch, NOT RUN"
    cmd = [
        sys.executable,
        f"{IRON}/llama_npu.py",
        "llama-dummy/model.safetensors",
        "llama-dummy/tokenizer.model",
        "--num-tokens",
        str(TOKENS),
        "--prompt-len",
        "8",
    ] + ([] if m == "expand" else ["--reconfig-method", m])
    with open(base + ".log", "w") as f:
        rc = runner(
            cmd,
            cwd=run,
            env=dict(env, LLAMA_DISPATCH_LOG=base + ".disp"),
            stdout=f,
            stderr=subprocess.STDOUT,
        ).returncode
    log = open(base + ".log", errors="replace").read()
    dd = open(base + ".disp").read().split() if os.path.exists(base + ".disp") else []
    comp = log.count("aiecc") + log.count("Compiling")
    status = f"rc={rc} tokens={len(dd)} compiled={comp}"
    if (
        rc or comp or len(dd) < TOKENS - 1
    ):  # generate() decodes num_tokens - 1 (the first token is the prefill's)
        return None, status
    return st.median(float(x) for x in dd[DISCARD:]), status


def summary(med):
    lines = []
    for m, v in med.items():
        vals = list(v.values())
        lo, hi = L.boot_ci(vals) if len(vals) > 1 else (float("nan"),) * 2
        lines.append(
            f"{m}: n={len(vals)} median of per-launch token medians {st.median(vals):.1f} us/token "
            f"[{lo:.1f}, {hi:.1f}]"
        )
    for name, a, b in CONTRASTS:
        if a in med and b in med:
            d, r = L.paired(med[a], med[b]), L.paired_ratio(med[a], med[b])
            lines.append(
                f"{name}: {d['median_diff']:+.1f} us/token [{d['lo']:+.1f}, {d['hi']:+.1f}] "
                f"+{d['pos']}/-{d['neg']}; ratio {r['median_ratio']:.4f} [{r['lo']:.4f}, {r['hi']:.4f}]"
            )
    return lines


def main(argv=None, runner=subprocess.run, batch=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument(
        "--first",
        type=int,
        default=1,
        help="first launch index; sub-campaigns take disjoint ranges",
    )
    ap.add_argument("--p1", action="store_true")
    ap.add_argument("--rte", action="store_true", help="add loadpdi_union (RTE, F1b)")
    ap.add_argument(
        "--span", action="store_true", help="add ctrlpkt_parallel_span (CPR-M8, S2)"
    )
    ap.add_argument(
        "--pk",
        action="store_true",
        help="only loadpdi vs loadpdi_union (packaging A/B)",
    )
    ap.add_argument("--run", default=f"{T}/e1/c4")
    ap.add_argument("--tag", default="e1c4")
    a = ap.parse_args(argv)
    arms = (
        PK
        if a.pk
        else dict(
            CORE,
            **(P1 if a.p1 else {}),
            **(SPAN if a.span else {}),
            **(RTE if a.rte else {}),
        )
    )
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
    med = {}
    for k in range(a.first, a.first + a.reps):
        order = list(arms)
        random.Random(2104 * 1000 + k).shuffle(order)
        for m in order:
            v, status = launch(a.run, m, arms[m], f"{T}/{a.tag}_{m}_rep{k}", runner)
            out.write(f"rep={k} {m} {status}\n")
            out.flush()
            if v is None:
                out.write(f"STOP rep={k} {m} (no re-run)\n")
                out.close()
                batch("post")
                return 1
            med.setdefault(m, {})[k] = v
    ok = batch("post")
    out.write(
        "\n".join(summary(med))
        + f"\nvalidate post {'ok' if ok else 'FAILED'}\nC4 DONE\n"
    )
    out.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
