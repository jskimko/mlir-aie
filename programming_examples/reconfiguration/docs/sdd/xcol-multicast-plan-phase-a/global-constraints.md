## Global Constraints

- **Working directory and environment.** Every command block runs from the repo root
  `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie`. It starts with `source ../tmp/env.sh &&`, which also sets
  `$TMPDIR`. Scratch goes under `$TMPDIR`, never bare `/tmp`.
- **Commits.** Subject line only. The `commit-msg` hook rejects a body. No AI-attribution trailers. Commit at task
  checkpoints, not per step. mlir-aie subjects end with `(obsidian <hash>)` when a vault commit goes with them.
- **New files** carry the header `Copyright (C) 2026 Advanced Micro Devices, Inc.` +
  `SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception`, in the neighbours' comment style. The pre-push hooks run
  clang-format, black and ruff: run `pre-commit run --hook-stage pre-push --files <new files>` before each commit.
- **Rebuild:** `ninja -C build install > $TMPDIR/build.log 2>&1`. PATH uses `install/bin`.
- **No device commands in Phase A.** No `make run`, no `test.exe`, no `xrt-smi`. Rung `all` targets only compile.
- **Byte-identity.** Every existing mode must produce byte-identical artifacts unless a task says otherwise. Every
  diff is reported with its cause.
- **Byte-identity procedure.** Build the arm into a dir, move it to `<dir>.base`, rebuild the same knobs into `<dir>`,
  then run `diff -r <dir>.base <dir>` on every `.prj` file. Absolute build paths inside `loc(...)` are identical
  because the dir name is reused.
- **Fail loud.** No new silent fallback. A condition that would drop a fork branch or misdeliver is an error.
- **Comments and prose** describe the code's current state, never the history that produced it.

## Review Focus

- **Unnamed runtime sequence.** Rung 17's `ctrlpkt_to_dma.mlir` has an unnamed `aie.runtime_sequence(`. Its payload
  is `full_elf_main_sequence.ctrlpkt.bin`. Pinned in Task 2 step 6 (rung 17 arm).
- **Control on a data-named alloc.** Rung 17's control rides a data channel under a data-named alloc
  (`for  @B_L3L2_0_shim_alloc`). The tools must find control transfers by payload argument, not by alloc name, and
  must assert that they cover every payload word. Pinned in Task 2 step 6.
- **Serial schedule.** `PARALLEL_SHIMS=0` issues `dma_memcpy_nd` transfers closed by `npu.sync`, not chain pushes.
  Pinned in Task 2 step 6.
- **Bad `--ctrlpkt-span-src-col`.** An out-of-range value, or the flag without `multicast=span`, must be a clean
  error. Pinned in Task 6 step 1.
- **`xroute` / `array`.** These stamp `ctrl_pkt_src_col` and must be unaffected by the new issue-column logic. Pinned
  in Task 6 step 7.

---
