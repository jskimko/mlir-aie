# Task 1 report: the TXN decoder, moved into the repo

## What was implemented

Three files in `$T` (`programming_examples/reconfiguration/19-ctrl-multicast-bench/tools`):

- **`txn_decode.py`** (new): TXN control-code decoder, following the layouts in
  `include/aie/Runtime/TxnEncoding.h`. Frozen dataclass `Op` with fields
  `kind, addr, value, mask, data, arg, plus, sync, pdi, raw`. Functions
  `decode(bytes) -> (header, ops)`, `decode_file(path) -> ops`,
  `encode(header, ops) -> bytes` (decode's inverse, recomputing op count and byte
  size from `Op.raw`), and `tile_of(addr) -> (col, row, offset)`. Opcodes modelled:
  W (0x00), BW (0x01), MW (0x03), SYNC (0x80), PATCH (0x81), LOADPDI (0x08),
  SCRATCH (0x0A), UPDREG (0x0C), PREEMPT (0x06). Any other opcode raises
  `ValueError("unknown TXN opcode 0x...")`.
  This completes `$TMPDIR/audit/cov/txn.py` (the coverage audit's scratch
  parser, which returned bare tuples) into fielded `Op`s with an `encode()`
  inverse; docstring/header only points at the spec source and the
  never-skip rule, no plan/task/review references.

- **`test_sync_sat.py`** (new): three tests exactly as specified in the brief —
  `test_txn_roundtrip_fixture` (decode/encode round-trips every `npu_insts_*.bin`
  fixture in the rung-17 `column` build byte-for-byte), `test_txn_fixture_content`
  (checks opcode kinds seen, a known descriptor-queue write address, and one
  known SYNC tuple), `test_txn_unmodelled_opcode_fails` (a planted `MERGE_SYNC`
  0x84 word must raise `ValueError` matching `"unknown TXN opcode 0x84"`). Per the
  controller ruling, the third test's comment was written as `# an opcode the
  decoder does not model must fail loudly (MERGE_SYNC, 0x84)` (no "Review Focus 1"
  tag). Black's pre-push formatting wrapped a couple of long lines/comprehensions;
  no semantic change.

- **`test_tools.py`** (modified): appended the two-line star import of
  `test_sync_sat` at end of file, so `python3 -m unittest test_tools` picks up
  the new tests unchanged.

## RED evidence (Step 2)

`txn_decode.py` was temporarily moved aside before running the suite with the
star-import already in place:

```
$ cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
E
======================================================================
ERROR: test_tools (unittest.loader._FailedTest.test_tools)
----------------------------------------------------------------------
ImportError: Failed to import test module: test_tools
...
  File ".../test_sync_sat.py", line 16, in <module>
    import txn_decode
ModuleNotFoundError: No module named 'txn_decode'

Ran 1 test in 0.000s
FAILED (errors=1)
```

Matches the brief's expected RED exactly (`No module named 'txn_decode'`).

## GREEN evidence (Step 4)

`txn_decode.py` restored, suite re-run (twice: once before black's pre-push
reformat of `test_sync_sat.py`, once after, to confirm formatting didn't change
behavior):

```
$ cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -W ignore::ResourceWarning -m unittest test_tools
..............................................................................
----------------------------------------------------------------------
Ran 78 tests in 5.319s

OK
```

78 OK = baseline T0 (75) + 3 new tests, as expected. (Without `-W
ignore::ResourceWarning` the same 78 tests pass; unittest just also prints
pre-existing `ResourceWarning: unclosed file` noise from `test_tools.py` /
`sbx_model.py` on unrelated tests — not something this task introduced or is
in scope to fix.)

## pre-commit result

```
$ pre-commit run --hook-stage pre-push --files \
    .../tools/txn_decode.py .../tools/test_sync_sat.py .../tools/test_tools.py
nbstripout...........................................(no files to check)Skipped
clang-format.........................................(no files to check)Skipped
black....................................................................Passed
ruff check...........................................(no files to check)Skipped
check yaml...........................................(no files to check)Skipped
check toml...........................................(no files to check)Skipped
check json...........................................(no files to check)Skipped
check for merge conflicts................................................Passed
check for case conflicts.................................................Passed
check for added large files..............................................Passed
fix end of files.........................................................Passed
trim trailing whitespace.................................................Passed
mixed line ending........................................................Passed
Regenerate hash-pinned lockfiles.....................(no files to check)Skipped
Check REUSE compliance...................................................Passed
Check copyright notice format............................................Passed
clang-tidy...........................................(no files to check)Skipped
```

Black reformatted `test_sync_sat.py` (wrapped two long expressions across
lines); `txn_decode.py` was already black-compliant, no change. `ruff-check`
skipped both — `programming_examples/reconfiguration/**` is not in
`ruff.toml`'s `include` list, so the unused `os`, `HERE`, `run` imports the
brief specifies verbatim in `test_sync_sat.py` (kept for parity with future
`sync_sat.py` tests that will use them) are not linted here. Re-ran the full
suite after black's rewrite (see GREEN evidence above) — still 78 OK.
`git commit` itself ran the full pre-commit stack again (commit-msg + the
pre-commit-stage hooks configured to run on every commit) with no further
changes.

## Files changed

- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/txn_decode.py` (new)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py` (new)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (modified, +3 lines)

Commit: `4f9070e5e` — "reconfig: txn_decode -- the TXN decoder moved into rung
19 tools" (subject only, no body, no AI trailer — commit-msg hook accepted it
cleanly). `git log -1 --name-only` confirms exactly these three files were
touched; no untracked build/rung dirs (`c0_*`, `$TMPDIR/llama_run`, the
`b0_*`/`b1_*`/`aa_*` dirs from the concurrent agent's git status) were staged
or touched.

## Self-review

- Verified `Op` field order and defaults match the brief verbatim (`kind`
  required, all others default so partially-specified ops like `SCRATCH`/
  `PREEMPT` construct cleanly).
- Verified `encode()` is a true structural inverse: it rebuilds header word[2]
  (op count) and word[3] (byte size) from `len(ops)` and the concatenated
  `raw` tuples, rather than trusting the input header — this is what makes
  `test_txn_roundtrip_fixture` a real round-trip check and not just an echo.
- Confirmed the unmodelled-opcode test's raw word layout (`0x06040100,
  0x108, 1, 20, 0x84`) decodes as: header words 0,1 (op-count=1, size=20 — 5
  words × 4 bytes), then op word `0x84` at word index 4 → `w[4] & 0xFF ==
  0x84`, which is not in the `_one()` dispatch, hits the trailing `raise
  ValueError(f"unknown TXN opcode 0x{op:x} ...")` → message is `"unknown TXN
  opcode 0x84 at word 4"`, which matches `assertRaisesRegex(ValueError,
  "unknown TXN opcode 0x84")` (regex is a substring/prefix match, so the
  trailing " at word 4" doesn't break it).
- Checked the comment-rewrite ruling was applied only where required: the
  test's inline comment (no "Review Focus 1"), the module docstring (no
  "moved from the coverage audit's scratch txn.py" clause, but the
  `TxnEncoding.h` pointer and "never skipped" rule both kept). Left
  `test_sync_sat.py`'s header spec-file reference alone (ruling says that one
  is fine as written).
- Confirmed only the three intended files are staged/committed (`git status
  --short` on the tools dir before commit showed nothing else picked up);
  left all untracked rung/build dirs and `$TMPDIR/llama_run` untouched, no
  `git clean` run.

## Concerns

- None blocking. Two minor, non-blocking notes:
  1. `test_sync_sat.py` imports `os`, `HERE`, `run` per the brief's verbatim
     text but doesn't use them yet in this task — presumably future tasks
     (CDO decoder, register map, checker) will use them once `sync_sat.py`
     itself exists. `ruff` doesn't currently cover this directory so nothing
     flags it; flagging in case a later task's linter scope change surfaces
     it as F401.
  2. The wider test run prints pre-existing `ResourceWarning: unclosed file`
     noise (from `test_tools.py`/`sbx_model.py`, not from this task's new
     code) on unrelated tests; cosmetic only, doesn't affect pass/fail, out
     of this task's scope.
