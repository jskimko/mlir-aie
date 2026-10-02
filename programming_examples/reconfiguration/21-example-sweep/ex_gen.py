#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Rung 21: fold one unmodified programming example into a reconfigurable full ELF.

  ex_gen.py <example dir> --method {loadpdi,write32,ctrlpkt} --out <dir> [--aiecc "<extra aiecc flags>"]

Resolves the example's @iron.jit design and its CompileTime kwargs WITHOUT touching the device, then folds it through
iron.Reconfiguration (one design = one configuration entry, main:<name>; ctrlpkt adds main:init), exactly as rungs
12/13/17 do by hand:
  - run_design_cli examples: the example's own CLI with the arguments its Makefile passes (`make -n NPU2=1 all`; the
    --xclbin-path/--insts-path/--elf-path pair dropped), with aie.utils.hostruntime.cli.run_design_cli replaced by a
    capture that resolves the device to npu2 (no probe) and the compile kwargs, and returns.
  - jit-only examples (no run_design_cli): a row in JIT_TABLE (module file, design function, kwargs).
Writes <out>/<name>.elf, <out>/<name>.prj (aiecc --dump-intermediates, for the offline gates), and <out>/ex.json
(example, design name, kwargs, method, and the runtime sequence's argument types for the generic host).
Exit 2 = the example could not be resolved (reason on stderr), 3 = the fold failed.
"""

import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
EX = os.path.join(REPO, "programming_examples")

# jit-only examples: (design file relative to the example dir, function, CompileTime kwargs). Filled from each
# example's own __main__ defaults.
JIT_TABLE = {}


class Captured(Exception):
    pass


def make_args(exdir):
    """The python3 command line the example's Makefile runs for `all`, minus the output paths."""
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run(
            [
                "make",
                "-n",
                "-f",
                os.path.join(exdir, "Makefile"),
                "NPU2=1",
                "devicename=npu2",
                "all",
            ],
            cwd=td,
            capture_output=True,
            text=True,
        )
    for line in r.stdout.splitlines():
        line = line.strip()
        m = re.match(r"^(?:\S*python3)\s+(\S+\.py)\s*(.*)$", line)
        if m and (
            "--xclbin-path" in line or "--elf-path" in line or "--full-elf-path" in line
        ):
            argv = [
                a
                for a in shlex.split(m.group(2))
                if not re.match(r"--(xclbin|insts|elf|full-elf)-path(=|$)", a)
            ]
            return m.group(1), argv
    raise SystemExit(
        f"ex_gen: no jit compile line in `make -n all` for {exdir} (rc {r.returncode})"
    )


def load(path, modname):
    spec = importlib.util.spec_from_file_location(modname, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[modname] = m
    spec.loader.exec_module(m)
    return m


def resolve_cli(exdir):
    """(design, kwargs) of a run_design_cli example, via its own CLI and Makefile arguments."""
    import aie.utils.hostruntime.cli as cli
    from aie.iron.device import from_name
    from aie.utils.hostruntime import set_current_device

    src, argv = make_args(exdir)
    got = {}

    def capture(
        design,
        opts,
        compile_kwargs=None,
        run_and_verify=None,
        device=None,
        emit_mlir=None,
        validate=None,
        **_,
    ):
        opts.dev = "npu2"
        if device is None:
            dev = from_name("npu2")
        elif callable(device):
            dev = device(opts)
        else:
            dev = device
        set_current_device(dev)
        if validate is not None:
            validate(opts)
        kw = (
            compile_kwargs(opts)
            if callable(compile_kwargs)
            else dict(compile_kwargs or {})
        )
        got.update(design=design, kwargs=kw, argv=argv, src=os.path.basename(src))
        raise Captured()

    cli.run_design_cli = capture
    m = load(src, "ex_design")
    if hasattr(m, "run_design_cli"):
        m.run_design_cli = capture
    sys.argv = [src] + argv
    try:
        m.main()
    except Captured:
        return got
    raise SystemExit(f"ex_gen: {src} main() returned without calling run_design_cli")


def seq_args(mlir_text):
    """Argument memref types of every aie.runtime_sequence, e.g. {'sequence': ['memref<4096xi16>', ...]}."""
    out = {}
    for m in re.finditer(r"aie\.runtime_sequence\s*@?(\w*)\s*\(([^)]*)\)", mlir_text):
        out[m.group(1) or "sequence"] = re.findall(r"memref<[^>]*>", m.group(2))
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("example")
    p.add_argument("--method", required=True, choices=["loadpdi", "write32", "ctrlpkt"])
    p.add_argument("--out", required=True)
    p.add_argument("--aiecc", default="", help="extra aiecc flags (one string)")
    a = p.parse_args()
    exdir = os.path.abspath(a.example)
    rel = os.path.relpath(exdir, EX)

    try:
        if rel in JIT_TABLE:
            f, fn, kw = JIT_TABLE[rel]
            from aie.iron.device import from_name
            from aie.utils.hostruntime import set_current_device

            set_current_device(from_name("npu2"))
            design, kwargs, argv, src = (
                getattr(load(os.path.join(exdir, f), "ex_design"), fn),
                kw,
                [],
                f,
            )
        else:
            got = resolve_cli(exdir)
            design, kwargs, argv, src = (
                got["design"],
                got["kwargs"],
                got["argv"],
                got["src"],
            )
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 -- the reason is the feasibility record
        sys.stderr.write(f"ex_gen: RESOLVE {rel}: {type(e).__name__}: {e}\n")
        sys.exit(2)

    import aie.iron as iron

    name = "ex"
    os.makedirs(a.out, exist_ok=True)
    rc = iron.Reconfiguration(
        name,
        method=a.method,
        output_dir=a.out,
        extra_aiecc_args=["--dump-intermediates"] + shlex.split(a.aiecc),
    )
    try:
        rc.add(design, **kwargs)
        mlir = rc._designs[0][1]
        felf = rc.compile()
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"ex_gen: FOLD {rel}: {type(e).__name__}: {str(e)[-2000:]}\n")
        sys.exit(3)
    rec = {
        "example": rel,
        "src": src,
        "argv": argv,
        "kwargs": {k: repr(v) for k, v in kwargs.items()},
        "method": a.method,
        "aiecc": a.aiecc,
        "entrypoints": felf.entrypoints,
        "seq_args": seq_args(mlir),
    }
    with open(os.path.join(a.out, "ex.json"), "w") as fh:
        json.dump(rec, fh, indent=1)
        fh.write("\n")
    print(f"ex_gen: OK {rel} -> {felf.path} entrypoints {felf.entrypoints}")


if __name__ == "__main__":
    main()
