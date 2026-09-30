#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""D2 vehicle: the ml/bottleneck design (the record's packetization-overflow case, test/dialect/AIE/auto-packetize-
conform.mlir) as an idiomatic MLIR module plus its kernel objects, for aiecc --reconfig-method=ctrlpkt.

  d2_bottleneck_gen.py <dir>      write <dir>/bottleneck.mlir and <dir>/k/*.o (the three conv kernels)

Then, per compile (fresh <dir>/<name>, the kernel objects copied in; run from there):
  aiecc --get-full-elf --reconfig-method=ctrlpkt [--ctrlpkt-probe-autopacketize-most] [--ctrlpkt-multicast=column]
        --dump-intermediates --tmpdir=$PWD/prj --output-dir=. --full-elf-name=bn.elf ../bottleneck.mlir
d2_autopkt_leg.py reads <dir>/<name>/prj/input_physical.mlir. Needs the workspace toolchain (env.sh) on PATH.
"""

import importlib.util
import os
import sys

DESIGN = os.path.normpath(
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..",
        "..",
        "..",
        "..",
        "ml",
        "bottleneck",
        "bottleneck.py",
    )
)


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    spec = importlib.util.spec_from_file_location("bn", DESIGN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    mlir = m.bottleneck.as_mlir(None, None, None, reconfig=True)
    with open(os.path.join(out, "bottleneck.mlir"), "w") as f:
        f.write(mlir)
    from aie.iron.kernel import ExternalFunction
    from aie.utils.compile.utils import compile_external_kernel

    k = os.path.join(out, "k")
    os.makedirs(k, exist_ok=True)
    for fn in ExternalFunction._instances:
        compile_external_kernel(fn, k, "aie2p")
        print("compiled", fn.object_file_name)


if __name__ == "__main__":
    main()
