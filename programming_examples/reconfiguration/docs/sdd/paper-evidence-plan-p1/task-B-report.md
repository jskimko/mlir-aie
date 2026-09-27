# Task B report: `--ctrlpkt-sort-tiles=auto|on` (T3 = spec K1)

Scope executed: Steps 1-6 only (code + failing/passing lit test + install + suite),
then the code commit. Steps 7-13 (review round, 76-arm builds, FK1/FK1b, arm_counts,
device, README/spec records, ledger) were explicitly out of scope and NOT done.

## Implementation

- `tools/aiecc/CommandLineOptions.h`: added `--ctrlpkt-sort-tiles=auto|on`
  (`enum class CtrlpktSortTiles { Auto, On }`, `cl::opt<CtrlpktSortTiles>
  ctrlpktSortTiles`, default `Auto`) immediately after `parallelShims`, verbatim
  per the brief.
  - The M0 probe comment (brief's proposed replacement for `:463-466`) was
    checked against the current text. It was already fixed by commit
    `9a84bf590` ("aiecc -- M0 probe option comment states what each probe
    moves"): the current comment already states, correctly and consistently,
    that enable-waves reorders the same pushes/awaits into N drained waves
    (one drain per extra wave, unchanged operation count) and ctrl-id-repeats
    adds host operations at an unchanged epoch count, matching the pass
    implementations (`AIECtrlPacketToDma.cpp:814`). Left unchanged, as
    instructed ("change it only if it is still wrong").
- `tools/aiecc/IRTransforms.h`: `getExpandLoadPdiPipeline` gained a trailing
  `bool sortTiles = false` parameter, the gate at the old `:1210` became
  `if (ctrlPkt && (parallelShims || multicast || sortTiles))`, and the
  `sortTiles` doc paragraph was appended to the function comment. Verified
  `grep -rn getExpandLoadPdiPipeline tools lib python` still shows exactly one
  call site (`aiecc.cpp`).
- `tools/aiecc/aiecc.cpp`: added `sortTilesFlag` (gated on
  `ctrlpktSortTiles == CtrlpktSortTiles::On && method == ReconfigMethod::Ctrlpkt`)
  right after `mergeEnableFlag`, and threaded it through the expand-pipeline
  lambda's capture list and call to `getExpandLoadPdiPipeline`.
- `programming_examples/reconfiguration/common/common.mk`: added the `SORT`
  knob after the M0 probe block -- `SORT ?= auto`, an `auto|on` guard
  ($(error ...) on anything else, mirroring the `CTRL_MCAST` guard), and
  `aiecc_flags += --ctrlpkt-sort-tiles=on` when `SORT=on`.
- `programming_examples/reconfiguration/18-reconfig-scaling/Makefile`: added
  `sort_tag` before `elf_tag`, tagging `_sort` only when
  `METHOD=ctrlpkt PARALLEL=0 CTRL_MCAST=off SORT=on` (the one previously-
  unsorted ctrlpkt arm), and appended `$(sort_tag)` to `elf_tag`. Verified with
  `make -n ... SORT=on` (dry run only, per "do not build rung designs") that
  the artifact name becomes `overlay_8_ctrlpkt_n16_par_sort.elf` and
  `--ctrlpkt-sort-tiles=on` is passed to aiecc; `make -n ... SORT=bogus` fails
  with `SORT must be auto or on (got 'bogus').  Stop.`, matching the
  `CTRL_MCAST` guard's behavior.
- `test/aiecc/ctrlpkt_sort_tiles_flag.mlir`: new lit test, brief's Step 1
  content, with one deviation (below).

## Deviation from the brief's literal test text

The brief's exact test text embeds the literal string `REQUIRES: peano` a
second time inside a parenthetical explanatory comment on what would be line
15 ("... (no BD-chain push). (REQUIRES: peano -- the fixture compiles its
cores, ...)"). Used verbatim, lit's directive scanner treats *any* line
containing `REQUIRES:` as a REQUIRES boolean-expression directive, not only
the line that starts with the comment prefix + keyword. This produced
`UNRESOLVED` (a parse error: "expected: <end of expression>, have: '--'")
instead of the brief's expected RED (`FAIL` at the third RUN on the unknown
`--ctrlpkt-sort-tiles` argument). I reworded that parenthetical to avoid the
literal substring `REQUIRES:` while preserving its meaning:

> "... serial (no BD-chain push). (The peano requirement above is because the
> fixture compiles its cores, as every aiecc test of this suite that builds a
> full ELF does.)"

Confirmed no other test file in `test/aiecc/` contains a non-directive
`REQUIRES:` occurrence (`grep -rn REQUIRES test/aiecc/*.mlir` shows only the
directive form elsewhere), so this is a one-off editorial bug in the brief's
prose, not a repo-wide convention. Everything else in the test file is
verbatim from the brief.

## RED / GREEN

- RED (before Step 3-5 changes, after `ninja -C build`):
  `lit -v build/test/aiecc/ctrlpkt_sort_tiles_flag.mlir` -> `FAIL`, aborting at
  `# RUN: at line 21` (the `--ctrlpkt-sort-tiles=auto` invocation) with:
  `aiecc: Unknown command line argument '--ctrlpkt-sort-tiles=auto'.` This
  matches the brief's "FAIL at the third RUN" (the third `aiecc` RUN line in
  the test, i.e. the first one naming the new flag).
- GREEN (after `ninja -C build install`, `$TMPDIR/p1_ninja_b.log`, rc=0, one
  aiecc.cpp recompile + relink as expected for a `CommandLineOptions.h`/
  `IRTransforms.h`/`aiecc.cpp` change):
  `lit -v build/test/aiecc/ctrlpkt_sort_tiles_flag.mlir` -> `PASS` (1/1).
  Re-verified after clang-format reformatted the three C++ files during
  pre-commit (rebuilt, reinstalled, re-ran both lit invocations -- still
  GREEN).

## Lit totals

`lit -s build/test/create-packet-flows build/test/create-flows
build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc
build/test/Passes build/test/Targets build/test/Conversion`:

- Before (baseline, per brief): 659 discovered, 0 FAIL.
- After: **660 discovered, 0 FAIL** (649 Passed, 10 Unsupported, 1 Expectedly
  Failed) -- L0 + 1 as expected.

Log files: `$TMPDIR/p1_ninja_b.log` (install), `$TMPDIR/p1b_lit_k1.log` /
`$TMPDIR/p1b_lit_k1_final.log` (new test), `$TMPDIR/p1_lit_b.log` /
`$TMPDIR/p1_lit_b_final.log` (suite).

## Files changed (committed)

- `tools/aiecc/CommandLineOptions.h`
- `tools/aiecc/IRTransforms.h`
- `tools/aiecc/aiecc.cpp`
- `programming_examples/reconfiguration/common/common.mk`
- `programming_examples/reconfiguration/18-reconfig-scaling/Makefile`
- `test/aiecc/ctrlpkt_sort_tiles_flag.mlir` (new)

Not touched (out of scope, left for Step 12/the controller): rung 18 README,
`docs/ctrl-delivery-cleanup-spec.md`, the ledger.

## Pre-commit

`pre-commit run --hook-stage pre-push --files <the 6 changed files>`: first
run failed only on `clang-format` (auto-reformatted the three C++ files,
whitespace/wrapping only -- confirmed via `git diff` that no logic changed);
second run passed all hooks (clang-tidy, REUSE, copyright format, etc.).
Rebuilt/reinstalled/re-ran both lit checks after the reformat; still GREEN.

## Commit

`0c7b6f0ac reconfig: --ctrlpkt-sort-tiles=auto|on -- the tile sort for serial
delivery (K1)` -- subject-only, no body, no AI trailer. 6 files changed, 91
insertions(+), 9 deletions(-).

## Concerns / notes for the controller before Steps 7-13

1. **Test text deviation** (above): confirm the reworded parenthetical is
   acceptable, or that the controller wants to raise it with whoever owns the
   brief/plan for a correction upstream.
2. Did not run the Tools suite (`test_tools`) -- not requested for Task B's
   scope (Steps 1-6 only reference the two lit commands); no aiecc/common.mk
   consumer changes should affect it, but it was not verified here.
3. Pre-existing untracked build directories (`17-whole-array-matmul/...`,
   `18-reconfig-scaling/c0_r18_*`, `d1_r18_*`, `g1_r18_*`, `m0_r18_*`, `pr_*`,
   `wc_r18_*`, `verify_identity/`) were present at session start and are
   unrelated to this task; none were read, built into, or modified.
4. No rung designs were built (only `make -n` dry runs to verify the `_sort`
   tag and the `SORT` guard); no device commands were run.
