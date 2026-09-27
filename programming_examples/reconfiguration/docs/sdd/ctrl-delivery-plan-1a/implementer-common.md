# Rules every Plan 1a implementer follows (controller-issued)

## Environment and repo
- Every shell starts with `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh` (sets TMPDIR to the
  workspace tmp; scratch goes under $TMPDIR, never bare /tmp).
- Repo: /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie, branch ctrl-pkt-reconf-bcast-0.
  `T` = programming_examples/reconfiguration/19-ctrl-multicast-bench/tools.
- Tools suite: `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`.
  T0 = 75 (Task 0); after Task 1 it is 78. New tests go in `$T/test_sync_sat.py`.
- Lit suite (compiler tasks): `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
  build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion`.
  L0 = 653 discovered, 642 PASS, 10 UNSUPPORTED, 1 XFAIL, 0 FAIL.
- Toolchain rebuild: `ninja -C build install > $TMPDIR/c_ninja_<task>.log 2>&1`.
- Before committing: `pre-commit run --hook-stage pre-push --files <changed files>`; fix what it reports.
- Commit message: the brief's subject line only; no body; NO AI / Co-Authored-By trailer (a commit-msg hook
  rejects them). Stage only your task's files; leave untracked build dirs alone; never `git clean`.
- Baseline dirs `c0_*` (rungs 17-20) and the llama `build_elf/<m>` dirs are READ-ONLY baselines: never build into
  them, never chmod them writable.

## Long commands
Your Bash tool kills a foreground command after 10 minutes. Run anything longer (ninja, multi-arm builds) with
`run_in_background: true`, redirected to a log, then poll with bounded foreground loops.

## Device commands (xrt-smi, test.exe, llama_npu.py)
Only when your brief has a device step. Never pipe them, never wrap them in `timeout`, never interrupt or kill
them (the known wedge trigger; there is no device reset). Run in background, redirected to a file; poll for exit;
filter the file afterwards. If one hangs or the device stops responding, stop and report BLOCKED; never retry.

## Comments (controller ruling)
Committed comments and docstrings describe the code's current state only: no plan-task IDs ("Task 8"), no review
IDs ("review m1", "Review Focus 1", "R2-C2"), no history ("moved from ...", "used from Task 13 on"). Keep the
rationale text.

## Findings are findings
A tool RED on a shipped build, a gate that fails, a count that differs from the brief's Expected: record it and
report it (DONE_WITH_CONCERNS or BLOCKED). Never tune a check or a test to make it pass.

## No subagents
Do all the work yourself; never spawn a subagent or a reviewer.

## Report
Write the full report to the report path in your dispatch (what you implemented, RED and GREEN evidence with
commands and output, pre-commit result, files changed, self-review, concerns). Reply with ONLY (under 15 lines):
Status (DONE | DONE_WITH_CONCERNS | BLOCKED | NEEDS_CONTEXT), commits (short SHA + subject), one-line test summary,
concerns, report path.
