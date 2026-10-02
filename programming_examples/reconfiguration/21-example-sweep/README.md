<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Rung 21 -- example sweep (PARKED, 2026-10-01)

Goal: run every npu2-runnable programming example, unmodified, under the in-band paths (CTE-T, CPR-G, CPR-M1, with RTE as
the correctness reference) and time its reconfiguration as rung 17 does the MatMul (NUM=1: level minus the DATA=1
run-only floor). Moved to the backlog by the author (paper session, 2026-10-01); out of the current draft.

## State

- `ex_gen.py` -- WORKS on `basic/vector_scalar_mul`: resolves an example's `@iron.jit` design and CompileTime kwargs
  without the device (its own CLI, the args from `make -n NPU2=1 all`, `run_design_cli` captured), folds it through
  `iron.Reconfiguration` with `--dump-intermediates`, writes `ex.json` (kwargs, entrypoints, runtime-sequence arg types).
  CPR-G build of vector_scalar_mul: deliver PASS, wormhole SAFE, reach PASS.
- `feasibility.sh` -- written, NOT run: CPR-G + RTE fold and the three offline gates per example, one TSV row each.
- `examples_npu2.txt` -- the 70 example dirs with an npu2 lit. 53 use `run_design_cli`; the 17 jit-only ones need a
  `JIT_TABLE` row in `ex_gen.py` (empty so far).

## To resume

1. Fill `JIT_TABLE` (17 rows), then `feasibility.sh examples_npu2.txt 6` and send the runnable list with reasons.
2. Generic host (not written): buffers from `ex.json` seq_args, seeded random inputs, differential correctness =
   every buffer bit-identical to the RTE build on the same inputs (reference run twice; nondeterministic designs
   dropped), timing via common/harness.h; plus a Makefile on common.mk (METHOD / PARALLEL / MERGE_ENABLE / CTRL_MCAST /
   DATA). Scope as sent to the paper session: ~7 builds and arms per example, CTE out.
