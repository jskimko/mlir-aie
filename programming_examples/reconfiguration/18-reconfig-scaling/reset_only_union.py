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

usage: reset_only_union.py <fused_union.mlir>   (writes the module to stdout)
"""

import re
import sys

RUN = re.compile(r"^\s*aiex\.run @sequence\(.*\)\s*$")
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


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.stdout.write(empty_configs(open(sys.argv[1]).read()))
