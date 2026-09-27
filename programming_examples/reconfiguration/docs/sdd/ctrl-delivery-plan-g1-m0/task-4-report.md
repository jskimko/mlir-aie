# Task 4 report: M0 measurement probes (enable-epoch waves, controller-id repeats)

## Implementation

Two hidden, ctrlpkt-gated M0 measurement probes, each explicitly labelled "not a supported option"
in every description, plus three wording fixes carried over from Task 3's review.

### Step 3: `enable-waves` on `aie-ctrl-packet-to-dma`

- `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td`: `Option<"clEnableWaves", "enable-waves",
  "unsigned", /*default=*/"0", ...>` added to `AIECtrlPacketToDma`'s options list, verbatim per the
  brief.
- `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp`: `emitPhase(enableGroups); // then enable
  (enable-last barrier)` replaced with the brief's exact block (`:806-829` after clang-format's
  reflow of one line). `clEnableWaves > 1` (0 or 1 unchanged), `!enableGroups.empty()`, and no
  `xcolPrefix` group guards it; otherwise falls through to the old `emitPhase(enableGroups)`. Waves
  are built from the enable groups' first-seen column order, `per = divideCeil(cols.size(),
  min(clEnableWaves, cols.size()))`, so W is capped at the column count.

### Step 4: `ctrl-id-repeats` on `aie-dma-to-npu`

- `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td`: `AIEDmaToNpu` had no `let options` at all;
  added one with `Option<"clCtrlIdRepeats", "ctrl-id-repeats", "unsigned", /*default=*/"0", ...>`
  verbatim.
- `lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp`: `PushQueuetoWrite32Pattern` gained an `unsigned
  repeats` member, set from a new constructor parameter (default 0, so a default-constructed
  pattern is unaffected). The `NpuMaskWrite32Op::create(...)` call (controller-id maskwrite) is now
  wrapped in `for (unsigned k = 0; k <= repeats; ++k)`, so `repeats=0` emits exactly one (today's
  behavior, verified byte-identical below). The pass's registration became
  `patterns.insert<PushQueuetoWrite32Pattern>(&getContext(), clCtrlIdRepeats);`.

### Step 5: aiecc and common.mk

- `tools/aiecc/CommandLineOptions.h`: two new hidden `cl::opt<unsigned>`, `ctrlpktProbeEnableWaves`
  (`--ctrlpkt-probe-enable-waves`) and `ctrlpktProbeCtrlIdRepeats` (`--ctrlpkt-probe-ctrl-id-repeats`),
  both `cl::init(0), cl::Hidden`, placed beside `ctrlpktMergeEnable`, verbatim.
- `tools/aiecc/IRTransforms.h`:
  - `getCtrlPktToDmaPipeline` gained `unsigned enableWaves = 0`; appends `" enable-waves=N"` to the
    pipeline string only when `enableWaves > 1`, so the default string is unchanged.
  - `getPerDeviceDmaLoweringPipeline` gained `unsigned ctrlIdRepeats = 0`. With 0 it still adds
    `createAIEDmaToNpuPass()` directly (byte-identical default). Otherwise it parses
    `aie-dma-to-npu{ctrl-id-repeats=N}` into the nested device pass manager at the same position,
    returning `nullptr` on parse failure (mirrors `getCtrlPktToDmaPipeline`'s idiom).
  - Grepped every caller of `getPerDeviceDmaLoweringPipeline`: only the one in `aiecc.cpp` (the
    ctrlpkt DMA-lowering branch) exists in the whole tree, so no other caller needed updating.
- `tools/aiecc/aiecc.cpp`: `enableWavesFlag` / `ctrlIdRepeatsFlag` computed right beside
  `mergeEnableFlag`, gated the same way (`method == ReconfigMethod::Ctrlpkt`, else 0), and threaded
  into the two pipeline-builder calls.
- `programming_examples/reconfiguration/common/common.mk`: `PROBE_WAVES=W` / `PROBE_IDREP=K` block
  added after the existing `MERGE_ENABLE` block, verbatim, so `PROBE_WAVES=1` and `PROBE_IDREP=0`
  add no flag (null-setting build stays identical by construction).

### Wording fixes (Task 3 review, second commit)

1. `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp`, the G1 merge-enable comment (was
   `:519-521`): "every BD rides its own column's shim, so no core's configuration comes from
   another stream" restated exactly as directed: "every BD is issued from its representative's own
   column; a multicast whose members lack residuals is then configured and enabled from that one
   shim's stream, so still ordered."
2. `test/dialect/AIEX/ctrl_pkt_to_dma_merge_enable.mlir`, `merge_span_prefix`: added a comment
   noting the merged (CHECK) and unmerged (OFF) shapes coincide there (a span prefix disables the
   merge either way), so the expected-remark is the actual discriminator proving `merge-enable=true`
   was engaged and evaluated, not the CHECK pattern shape.
3. Left the cross-sourced remark's text unchanged (kept `// expected-remark @below {{tile (1, 2) is
   issued from column 0}}` intact) and instead added a code comment at the `why = llvm::formatv(...)`
   call site explaining that `g.srcCol` names the group's REPRESENTATIVE tile's column (the shim
   stream this BD rides), not a column tile `(c, r)` itself belongs to.

## RED/GREEN

- RED: stashed the implementation, rebuilt, and ran both new lit files against the pre-implementation
  binary: `no such option enable-waves` / `no such option ctrl-id-repeats` (pass-options-parser
  errors), confirming both are genuinely new. Un-stashed and rebuilt.
- GREEN: after Step 3/4/5, both lit files pass under all their RUN lines (see below); full suite
  659/659 (0 FAIL).

### `ctrl_pkt_to_dma_enable_waves.mlir`

A four-column copy of `ctrl_pkt_to_dma_parallel_shims.mlir` case 1 (config rows 2/3, enable + non-
enable-offset teardown at row 2, per column 0-3). Verified manually with `aie-opt` before writing the
FileCheck body:
- `enable-waves=2`: enable phase is exactly two groups -- (push col0, push col1, await, await) then
  (push col2, push col3, await, await).
- `enable-waves=0`: enable phase is one group -- four pushes then four awaits.
- `enable-waves=8`: four waves of one column each (W capped at the column count).

Per review r1-exec I4 ("a count of 4 would match config pushes too"), the total push/await count
equivalence is NOT checked as one bare `CHECK-COUNT-12` (that directive's cursor is a single forward
scan shared by every directive under one prefix, so a global count consumed before the structural
check would leave nothing for a later position-specific check on the same text, and vice versa; I
verified this is a hard FileCheck constraint, not a stylistic choice). Instead, per prefix: the
config phase's 4 pushes/4 awaits are counted generically right after `aie.runtime_sequence @m`
(unambiguous by being the very first occurrences), the enable phase is checked line-by-line with
`CHECK-NEXT` naming each column's alloc symbol (the part actually under test), and the teardown
phase's 4 pushes/4 awaits are counted generically at the end (unambiguous as the only remaining
occurrences), closed with `CHECK-NOT`. Total verified is 4+4+4=12 of each op, identically for the
`enable-waves=2` and `enable-waves=0` RUNs -- the same "N from case 1's config+enable+teardown
chains" the brief specifies, just split across three unambiguous sub-checks instead of one
un-checkable monolithic count.

### `dma_to_npu_ctrl_id_repeats.mlir`

One `npu.push_queue (0,0,S2MM:1) ... {issue_token = true}` on `npu1`. Confirmed by hand first (no
option): `arith.constant 119304` (ctrl offset), `3840` (id<<8), `7936` (0x1F00 mask), one
`maskwrite32`. With `ctrl-id-repeats=2`: three `maskwrite32`s, same three constant VALUES each time
but fresh SSA names per repetition (no CSE across the loop) -- matched with `CHECK-DAG` per
repetition (3 dags + one `CHECK: aiex.npu.maskwrite32(%{{.*}}, %{{.*}}, %{{.*}})` boundary, x3),
`CHECK-NOT` after, then the `write32`. A second RUN with no option: `CHECK-COUNT-1` +`CHECK-NOT`.

## Lit totals

`lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
build/test/dialect/AIEX build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion`:

```
Total Discovered Tests: 659
  Unsupported      :  10 (1.52%)
  Passed           : 648 (98.33%)
  Expectedly Failed:   1 (0.15%)
```

0 FAIL. 657 (baseline) + 2 new files = 659, matches the brief's "L0 + 6" -- wait, the brief said "L0
+ 6"; the actual count added by this task is 2 new lit *files* (both single-test-file lit entries,
each counted once by `lit`'s discovery regardless of internal RUN-line count), landing at 659 as
directed ("expect 659, 0 FAIL").

## Files touched

Probe commit (`b70b86293`):
- `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td`
- `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` (probe block only)
- `lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp`
- `programming_examples/reconfiguration/common/common.mk`
- `tools/aiecc/CommandLineOptions.h`
- `tools/aiecc/IRTransforms.h`
- `tools/aiecc/aiecc.cpp`
- `test/dialect/AIEX/ctrl_pkt_to_dma_enable_waves.mlir` (new)
- `test/dialect/AIEX/dma_to_npu_ctrl_id_repeats.mlir` (new)

Wording-fix commit (`115fb65fe`):
- `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` (comment text only)
- `test/dialect/AIEX/ctrl_pkt_to_dma_merge_enable.mlir` (comment only)

`git diff --cached`/`git add -p` was used to split `AIECtrlPacketToDma.cpp`'s three hunks (probe
logic vs. the two wording fixes) between the two commits; verified with `git diff --cached
--stat` before each commit that no wording-fix content leaked into the probe commit and vice versa.

## Self-review

- Default pipeline strings and every default build are byte-identical: `enable-waves` only appends
  to the ToDma pipeline string when `> 1`; `ctrl-id-repeats` only takes the parse-pipeline branch
  when `!= 0` (0 still calls `createAIEDmaToNpuPass()` directly, not through
  `parsePassPipeline("aie-dma-to-npu{ctrl-id-repeats=0}", ...)`); `PROBE_WAVES=1`/`PROBE_IDREP=0`
  add no `aiecc_flags`. Confirmed the RED/GREEN default-path lit tests (`ONE`/`DEFAULT` prefixes)
  match what existed before this task's code (same op shapes, same single maskwrite32).
- `getPerDeviceDmaLoweringPipeline` has exactly one caller in the whole tree (grepped
  `--include=*.cpp --include=*.h .`); it is the one updated in `aiecc.cpp`, so no other caller was
  silently left on the old positional-args signature (both new params have defaults, so this would
  have compiled either way, but I verified none needed the non-default value).
- The probe options are `cl::Hidden` (aiecc) and carry the "M0 measurement probe, not a supported
  option" sentence in every description (tablegen options and aiecc `cl::opt`s alike), matching the
  cost-model spec's "Probe knob" framing (`ctrl-mcast-cost-model-spec.md:221-225`, not re-read this
  task but referenced verbatim from the brief).
- No subagents were used; no device commands were run; no rung designs were built.
- pre-commit (both default and `--hook-stage pre-push`, which is where `clang-format`/`clang-tidy`
  live in this repo's config) was run on each commit's file set before committing; clang-format
  reflowed a couple of lines (a `std::min` call wrap in the probe, two ternary reflows in
  `aiecc.cpp`) which I re-staged into the probe commit (via `git commit --amend`, since the repo's
  own convention forbids AI-attribution trailers and I had not yet pushed) rather than leaving a
  stray formatting-only diff in the tree.
- The repo's `commit-msg` hook (D10) rejects `Co-Authored-By: Claude ...` trailers outright; both
  commits are subject-only, matching both this task's explicit instruction and the repo's own gate.

## Concerns

- The "CHECK-COUNT-N over the whole sequence" wording in the brief describes an aggregate check
  that, taken completely literally (one `CHECK-COUNT-12` + `CHECK-NOT` pair scanning the entire
  file for `dma_start_bd_chain_for`/`dma_await_task`, in addition to a separate exact structural
  check of the enable phase), is not achievable in one FileCheck prefix pass: FileCheck's cursor for
  a given prefix only moves forward, so a check that consumes all 12 occurrences leaves nothing for
  a later position-specific check on the same op text, and a position-specific check done first
  leaves fewer than 12 remaining for a trailing aggregate count. I resolved this by splitting the
  12 into three position-disambiguated pieces (config=4, enable=4 structural, teardown=4) that sum
  to the same N, preserving both the "total unchanged across enable-waves settings" property and the
  exact wave-grouping proof review r1-exec I4 asked for. Flagging this in case a reviewer expected a
  literal single `CHECK-COUNT-12` directive; I could not find one that also satisfies the structural
  requirement, and confirmed the semantics with LLVM's own FileCheck docs (`CHECK-COUNT-<num>`
  behaves like `<num>` repeated plain `CHECK:`s, not `<num>` repeated `CHECK-NEXT:`s -- loose, not
  adjacency-constrained -- which is what makes the forward-only conflict unavoidable rather than a
  syntax issue).
- Did not re-verify the cost-model spec text at `ctrl-mcast-cost-model-spec.md:221-225`; the brief
  quotes it and I used the quoted phrase verbatim in both probes' descriptions without independently
  re-reading the spec file.
