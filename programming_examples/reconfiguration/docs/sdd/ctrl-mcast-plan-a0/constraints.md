# Binding constraints for every task of ctrl-mcast-plan-a0 (read in full)

Workspace root: /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0 (repos: mlir-aie, amd-npu, amd-iron, obsidian vault worktree).
- Every shell: `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh` (decode designs: `tmp/decode_env.sh`).
  Scratch goes in `$TMPDIR` (= workspace tmp/), never bare /tmp. Builds stay inside the workspace.
- Toolchain rebuild: `ninja -C build install > $TMPDIR/a0_ninja_<task>.log 2>&1` (from mlir-aie).
- Lit suite: `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc`.
  Baseline 390 = 379 PASS + 1 XFAIL + 10 UNSUPPORTED.
- Tools suite: `cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`. Baseline 45 OK.
- **NO DEVICE RUNS.** Do not run `xrt-smi`, any `test.exe`, `make run`, `campaign.py` against real arms, or any
  script that dispatches to the NPU. Stop at the offline checks and report which builds are ready for device; the
  controller runs every device step. `make -n ... run` (dry run) is fine.
- Never pipe a device or stateful command into head/grep -m/sed/awk/timeout (a PreToolUse hook enforces this).
- **Commits:** before every commit run `pre-commit run --hook-stage pre-push --files <changed files>` and fix what it
  reports. Commit message = the exact subject line the brief gives, SUBJECT ONLY: no body, no Co-Authored-By or any
  AI trailer (a commit-msg hook rejects them). Git user is already configured.
- **Identity is a measurement.** An option that is off must leave every existing build byte-identical
  (`programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/artifact_diff.py`). Report every diff with its cause.
- **Comments and prose** describe the code's exact current state — never the discussion, the plan, or history
  ("now", "new", "we changed", "per the plan"). Match the surrounding comment density and style.
- New source files carry the license header used by their neighbours (Apache-2.0 WITH LLVM-exception, AMD 2026).
- Builds must postdate `install/bin/aie-opt` and `install/bin/aiecc` (make does not track them).
- Default power mode only: never `xrt-smi configure --pmode`.
