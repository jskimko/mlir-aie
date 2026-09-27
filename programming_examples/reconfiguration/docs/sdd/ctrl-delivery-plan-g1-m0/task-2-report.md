# Task 2 report: the merge-enable proof reaches the enable packet (dedup AND)

Status: DONE
Commit: (pending -- see below) reconfig: merge-enable proof -- carried to each core's enable packet, ANDed over a
multicast enable

## What was implemented
Both changes are the brief's code verbatim (Steps 3 and 4), byte-for-byte except clang-format's own re-wrap of the
`gated.contains(...)` line onto two lines.

- `lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp` (expand hand-off): added
  `#include "aie/Dialect/AIEX/Utils/CtrlPktUtils.h"`; in `transformLoadPdi`, captured
  `Operation *beforeGen = loadPdiOp->getPrevNode();` just before the `generateAndInsertConfigOps` call, then after its
  success check: when `ctrlPkt`, walk the config device's `AIE::CoreOp`s for `AIE::kCtrlPktCoreGatedAttr`, collect
  their `(col, row)` into a `DenseSet`, and (only if non-empty) scan the newly generated ops in `(beforeGen,
  loadPdiOp)` for an `NpuControlPacketOp` that `isCoreEnableControlPacket` accepts and whose `(col, row)` (from
  `getColumnFromAddr`/`getRowFromAddr`) is in the set, setting `AIE::kCtrlPktCoreGatedAttr` (unit attr) on it.
- `lib/Dialect/AIEX/Transforms/AIECtrlPacketDedupMulticast.cpp` (dedup AND): in the prefix loop's per-member
  duplicate-erase step, before erasing each `dup`, if `dup` lacks `AIE::kCtrlPktCoreGatedAttr` then
  `rep->removeAttr(AIE::kCtrlPktCoreGatedAttr)` -- the survivor keeps the mark only if every member's copy had it.
  No new include needed (the file already includes `AIEDialect.h`).

Both changes are gated so a build with no `ctrl_pkt_core_gated` attribute anywhere behaves identically to before:
the expand hand-off is a no-op whenever `gated` is empty (skips the scan entirely), and the dedup AND only ever
calls `hasAttr`/`removeAttr` for an attribute that, absent Task 1/this task's producers, is never present -- both
`hasAttr` (false) and `removeAttr` (no-op when absent) are side-effect-free on an op that never carries it.

## Tests added
- `test/dialect/AIEX/ctrlpkt_expand_core_gated.mlir`: `aie-opt --aie-expand-load-pdi="ctrl-pkt=true" %s | FileCheck
  %s` on a module built from `error_require_lowered_core.mlir`'s "two cores, no `elf_file`" config-device shape (here
  two cores at (0,2)/(0,3), one carrying `{ctrl_pkt_core_gated}` directly in the source -- standing in for Task 1's
  pass output -- one not) plus `self_clear_full_protocol.mlir`'s `@ctrl_pkt_overlay` device and host
  `aie.runtime_sequence` shape. Confirmed by direct `aie-opt` run before writing the CHECK lines that without
  `elf_file` the enables are still emitted, at address 2301952 ((0,2)) and 3350528 ((0,3)), col<<25 | row<<20 |
  0x32000, each preceded by the Core_Control reset pulse (data 2, then 0). CHECK lines: the overlay preload; (0,2)'s
  enable matched loosely (`{{.*}}ctrl_pkt_core_gated{{.*}}`) since the attribute can print on either side of `data`
  (MLIR keeps an op's attribute dictionary sorted by name -- observed order here is `address, ctrl_pkt_core_gated,
  data, ...`, alphabetical); (0,3)'s enable matched as an exact contiguous `address = ..., data = array<i32: 1>`
  (no attribute in between); a trailing `CHECK-NOT: ctrl_pkt_core_gated` covers everything emitted after.
- `test/dialect/AIEX/ctrlpkt_dedup_core_gated.mlir`: `aie-opt %s -aie-ctrlpkt-dedup-multicast --split-input-file
  --verify-diagnostics | FileCheck %s`, two split cases copying `ctrlpkt_dedup_multicast.mlir`'s case 1 (`:19-43`)
  and adding a Core_Control enable (`data = array<i32: 1>`) for each member at addresses 2301952/3350528:
  - `dedup_all_proved`: both enables carry `ctrl_pkt_core_gated` in the source; CHECK confirms the surviving merged
    enable keeps it alongside `mcast_pkt_id = 5` (loose match, same before/after-`data` reasoning as above).
  - `dedup_one_member_unproved` (Review Focus 2): only (0,2)'s enable carries it; CHECK confirms the survivor does
    not -- exact contiguous match, `address = 2301952 : ui32, data = array<i32: 1>, mcast_pkt_id = 5 : ui32`.
  Both cases also keep the original case's config-phase CHECK-NEXT/CHECK-NOT lines (the two merged config packets,
  the two per-tile routing residuals, and the absence of the erased duplicates), confirming the enable-phase change
  did not disturb the existing config-phase dedup.

## TDD evidence

RED (`git stash` of both `.cpp` changes, rebuilt against the two new test files, which already existed):
`lit -v "build/test/dialect/AIEX" --filter "ctrlpkt_dedup_core_gated|ctrlpkt_expand_core_gated"` -> both FAIL.
- `ctrlpkt_expand_core_gated.mlir`: fails (no packet in the output carries `ctrl_pkt_core_gated` at all -- the expand
  hand-off doesn't exist yet).
- `ctrlpkt_dedup_core_gated.mlir`: fails specifically on `dedup_one_member_unproved`'s CHECK (the exact-match line at
  the file's line 64) -- FileCheck's diagnostic shows the actual survivor as `address = 2301952 : ui32,
  ctrl_pkt_core_gated, data = array<i32: 1>, mcast_pkt_id = 5 : ui32, ...`, i.e. still carrying the attribute because
  nothing removes it yet. This matches the brief's Step 2 prediction exactly: `dedup_all_proved` passes already (no
  visible failure attributed to it), `dedup_one_member_unproved` fails.
Restored the stash (`git stash pop`) and rebuilt before proceeding.

GREEN:
`ninja -C build install > $TMPDIR/g1_ninja_t2.log 2>&1` -> rc=0.
`lit -v "build/test/dialect/AIEX" --filter "ctrlpkt_dedup_core_gated|ctrlpkt_expand_core_gated|ctrlpkt_dedup_multicast|ctrlpkt_core_start_check"`
-> 5 of 5 PASS (both new tests, plus the two pre-existing dedup tests and Task 1's test, confirming no regression).

## Lit suite
`lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX
build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion`
-> Total Discovered Tests: 656 (654 + 2 new); Passed 645, Unsupported 10, Expectedly Failed 1; 0 FAIL.

## pre-commit
`pre-commit run --hook-stage pre-push --files <4 files>`: first run, clang-format reformatted
`AIEExpandLoadPdi.cpp` (wrapped the `gated.contains(...)` call onto two lines); REUSE/copyright hooks passed on the
new test files (2026 header, matching the other recent files in this directory) on the first run. Rebuilt after the
reformat (`ninja -C build install`, rc=0) and re-ran pre-commit: rc=0, all hooks pass (clang-format, clang-tidy,
REUSE, copyright format, end-of-file, trailing whitespace, etc.). Re-ran the lit suite after the rebuild: same 656 /
0 FAIL result.

## Files changed
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/lib/Dialect/AIEX/Transforms/AIECtrlPacketDedupMulticast.cpp
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/test/dialect/AIEX/ctrlpkt_expand_core_gated.mlir
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/test/dialect/AIEX/ctrlpkt_dedup_core_gated.mlir

## Self-review
- Both hunks match the brief's given code exactly (diffed side by side); the only difference from the brief's literal
  text is clang-format's line-wrap, which is a formatting-only change (no token reordering, no behavior change).
- Confirmed by direct `aie-opt` runs (not just the lit test) that: (a) the expand hand-off only fires under
  `ctrl-pkt=true` (`if (ctrlPkt)`), never touches write32-mode output, and does nothing when no core in the
  referenced device carries the attribute (`gated.empty()` check) -- so an ordinary build with no Task 1 output
  anywhere never calls `setAttr`/`hasAttr`/`removeAttr` for this attribute at all; (b) the scan range
  `(beforeGen, loadPdiOp)` correctly covers exactly the ops `generateAndInsertConfigOps` inserted for this
  `load_pdi` (verified against the printed IR: the range spans from the first reset-pulse write to the last
  core-enable write, ending right before the (still-live) original `load_pdi` op) and does not reach into a
  different `load_pdi`'s config region or into the self-clear epilogue (which is appended later, after the range
  end, and outside this scan entirely).
- Verified the dedup AND only inspects `dup` (the member being erased), never mutates it, and mutates `rep` only by
  possibly removing an attribute it already had -- consistent with the file's existing "deletion-only" invariant
  comment a few lines above.
- The two new test files' CHECK patterns were validated against the real pass output at each step (dumped via direct
  `aie-opt` invocations into scratch files before committing to the CHECK text), not written blind from the address
  arithmetic alone.
- Manually confirmed (both by the `git stash` RED run above and by re-reading the diff) that `git status` was clean
  of stray edits before rebuilding for the final GREEN/suite runs.

## Concerns
1. The `isCoreEnableControlPacket` filter (Task 1's/earlier code, unchanged here) is the sole boundary between
   "config write" and "core enable" for this hand-off; if a future target model's Core_Control register ever aliased
   another register's offset, the hand-off would silently mis-tag a non-enable packet. Out of scope for this task
   (the predicate is reused, not touched) but worth flagging for whoever eventually broadens target-model coverage.
2. `ctrlpkt_expand_core_gated.mlir` writes `ctrl_pkt_core_gated` directly in source MLIR to stand in for
   `aie-ctrlpkt-core-start-check`'s output, per the brief; it does not exercise the two passes back-to-back in one
   RUN line. Task 1's own test already covers the checker in isolation, so this is consistent with the two tasks'
   division of labor, not a gap, but noting it for completeness.
