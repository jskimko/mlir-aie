#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""RESET_ONLY=1 (E1 F1a-r): empty every configuration of a fused_union.mlir.

fused_union.mlir is the fold's union module: one host device whose runtime
sequences @config_i each run `aiex.configure @config_i_config { aiex.run
@sequence(...) }`, followed by the top-level config devices @config_i_config.
Here the `aiex.run` lines are dropped (the sequences run no data path) and each
config device is replaced by an empty one (no tiles, so the expansion emits no
configuration writes). Under the plain `aiecc --get-full-elf --expand-load-pdis`
each entry then keeps only what AIEExpandLoadPdi puts around a configuration:
the leading empty-image load_pdi and the trailing opposite-parity one, i.e. CTE's
own empty loads and nothing else.

--repeat R (v6 RL probe): each entry's configure block is followed by R copies
of itself, so the entry holds R + 1 configurations and, under the expansion,
R + 1 per-config empty-image loads (parity alternating by load index unless
--expand-probe-fixed-reset-parity) plus the trailing append. --keep-run keeps
the configurations and their `aiex.run` (no emptying): each copy re-configures
and re-runs the entry's data path, a load between every two data ops.

usage: reset_only_union.py [--repeat R] [--keep-run] <fused_union.mlir>
       (writes the module to stdout)
"""

import re
import sys

RUN = re.compile(r"^\s*aiex\.run @sequence\(.*\)\s*$")
CONFIGURE = re.compile(r"^      aiex\.configure @config_\d+_config \{\s*$")
DEV = re.compile(r"^  aie\.device\(\w+\) @config_\d+_config \{\s*$")


def empty_configs(text):
    out, skip = [], False
    nrun = ndev = 0
    for line in text.splitlines():
        if skip:
            if line == "  }":
                out.append(line)
                skip = False
            continue
        if RUN.match(line):
            nrun += 1
            continue
        out.append(line)
        if DEV.match(line):
            ndev += 1
            skip = True
    if skip:
        raise SystemExit("reset_only_union: unterminated config device")
    if not nrun or nrun != ndev:
        raise SystemExit(
            f"reset_only_union: {nrun} aiex.run lines vs {ndev} config devices"
        )
    return "\n".join(out) + "\n"


def repeat_configures(text, repeat):
    out, block = [], None
    nblock = 0
    for line in text.splitlines():
        if block is not None:
            block.append(line)
            if line == "      }":
                out += block * (repeat + 1)
                block = None
            continue
        if CONFIGURE.match(line):
            block = [line]
            nblock += 1
            continue
        out.append(line)
    if block is not None or not nblock:
        raise SystemExit(
            f"reset_only_union: {nblock} configure blocks, last unterminated"
        )
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    args = sys.argv[1:]
    repeat, keep_run = 0, False
    if args[:1] == ["--repeat"]:
        repeat = int(args[1])
        args = args[2:]
    if args[:1] == ["--keep-run"]:
        keep_run = True
        args = args[1:]
    if len(args) != 1 or repeat < 0 or (keep_run and not repeat):
        raise SystemExit(__doc__)
    text = open(args[0]).read()
    if not keep_run:
        text = empty_configs(text)
    if repeat:
        text = repeat_configures(text, repeat)
    sys.stdout.write(text)
