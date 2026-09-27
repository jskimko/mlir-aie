# Task 3 report: the merge, `--ctrlpkt-merge-enable`, FG1b

Status: DONE. Commit `9618ea4a9` on `ctrl-pkt-reconf-bcast-0`, subject
`reconfig: --ctrlpkt-merge-enable -- a proved configuration's enables ride its config chains (G1, FG1b)`,
with no trailer.

## Implementation

- `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td`: added the `clMergeEnable` / `merge-enable` option to
  `AIECtrlPacketToDma`, with the brief's text verbatim.
- `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp`:
  - added `#include "llvm/Support/FormatVariadic.h"`;
  - added the brief's merge block verbatim, after
    `buildGroups(runStart, runEnd, true, configGroups, enableGroups)`;
  - rewrote the "Two-phase per-column chained emission" comment. It now says that under merge-enable a proved
    configuration has one phase: enableGroups is empty, so the second `emitPhase` pushes nothing, and the core-start
    proof stands in for the barrier. The "<= 6" sentence now reads "<= 6 by default; under merge-enable config +
    enable BDs, measured worst case 10 (rung 18 `off`, rung 19 `dma_f4_off`, rung 20 `off` `gemv_rope`, 6 + 4)".
  - I dropped the old "well under the clean per-column device depth" clause for the merged case. Nothing I checked
    shows that 10 is under that depth, and the allocator is still stated as the fail-loud.
- `tools/aiecc/CommandLineOptions.h`: added `inline cl::opt<bool> ctrlpktMergeEnable("ctrlpkt-merge-enable", ...)`
  after `parallelShims`, with the brief's description and `cl::init(false)`.
- `tools/aiecc/IRTransforms.h`:
  - `getInputWithAddressesPipeline` has a trailing `bool ctrlpktMergeEnable = false`. When it is set, the pipeline
    adds `X::createAIECtrlPktCoreStartCheckPass()`, nested on DeviceOp, just before `AIESCFToControlFlow`.
  - `getCtrlPktToDmaPipeline(ctx, parallelShims = false, mergeEnable = false)` appends ` merge-enable=true` inside
    the braces only when `mergeEnable` is set, so the default string is unchanged:
    `aie-ctrl-packet-to-dma{parallel-shims=X}`.
- `tools/aiecc/aiecc.cpp`:
  - `ctrlpktMergeEnableFlag = ctrlpktMergeEnable && reconfigMethod == ReconfigMethod::Ctrlpkt` is computed before
    `withAddresses` and captured as `mergeEnable` into `getInputWithAddressesPipeline`;
  - `mergeEnableFlag = ctrlpktMergeEnable && method == Ctrlpkt` is computed beside `parallelShimsFlag` and passed
    to `getCtrlPktToDmaPipeline`.
- `programming_examples/reconfiguration/common/common.mk`: the `MERGE_ENABLE=1` block, verbatim, after
  `aiecc_flags := --no-progress`. Rungs 17, 18, 19 and 20 all include common.mk.
- Tests:
  - new `test/dialect/AIEX/ctrl_pkt_to_dma_merge_enable.mlir`;
  - two FG1b tests in `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py`
    (class `Artifacts`, just after `test_planted_undrained_prefix_is_red`). They are the brief's code, reformatted
    by black.

## RED / GREEN

- RED: the new lit test failed with `<Pass-Options-Parser>: no such option merge-enable`.
- GREEN: after `ninja -C build install` (rc=0), the new test passes.

The lit test has 6 cases, split with `--split-input-file`. Each device has its own `@name`, which serves as the
CHECK-LABEL anchor because the bd_chain definitions come before the runtime_sequence. There are two RUN lines: ON
with `--verify-diagnostics`, and OFF with no diagnostics check.

| case | what the test checks |
|---|---|
| `merge_all_proved` | ON: the column-0 chain is offsets 0, 3, 12 then `aie.end`; the column-1 chain is 6, 9, 15 then `aie.end`; two pushes (issue_token), two awaits, then `arith.constant 42` via CHECK-NEXT. OFF: two push/await groups before the 42. |
| `merge_partial` | ON and OFF: two phases; remark `core (1, 2) not proved gated`. |
| `merge_column_mcast` | Column 0's enable has `mcast_pkt_id = 20` and the attribute, and is merged: the column-0 chain ends at 12, the column-1 chain ends at 15, and there is one epoch before 42. |
| `merge_span_prefix` (FG1b-lit) | The prefix_disjoint case plus proved enables at (0,2) `2301952` and (2,2) `69410816`. Two phases; remark `a cross-column multicast prefix (span)`. |
| `merge_cross_sourced` | `ctrl_pkt_src_col = 0` on (1,2) and (1,3). ON and OFF: push, await, push, await, 42; remark `tile (1, 2) is issued from column 0`. |
| `merge_no_enables` | ON and OFF have the same shape: one epoch, then 42. No remark (an unexpected one would fail `--verify-diagnostics`). |

Each remark is annotated `// expected-remark @below` on the configuration's first enable packet. None of the cases
needed any change to the merge rule.

## Totals

- Lit (8 dirs): 657 discovered; 646 passed, 10 unsupported, 1 expectedly failed, 0 FAIL. The previous 656 plus
  the new file.
- Tools: `Ran 162 tests ... OK` (the previous 160 plus 2).
- I re-ran after the clang-format and black reformat (rebuild rc=0): the AIEX and aiecc lit dirs passed (144 passed,
  10 unsupported) and tools still gave 162 OK.

## FG1b non-vacuity evidence

Fixture: `build_t0d_span/overlay_2_ctrlpkt_c2_span.prj/ctrlpkt_to_dma.mlir`.

The plant removes exactly the post-prefix awaits and finds `%9` as the enable push:

```
       %7 = aiex.dma_start_bd_chain_for @ctrlpkt_bd_chain_7(...) for  @ctrlpkt_col0_mm2s_chan0 {issue_token = true}
       %8 = aiex.dma_start_bd_chain_for @ctrlpkt_bd_chain_8(...) for  @ctrlpkt_col1_mm2s_chan0 {issue_token = true}
-      aiex.dma_await_task(%7)
-      aiex.dma_await_task(%8)
       %9 = aiex.dma_start_bd_chain_for @ctrlpkt_bd_chain_9(...) for  @ctrlpkt_col0_mm2s_chan0 {issue_token = true}
```

`deliver.py` on the plant returns rc=1:

```
config_1 [ctrl_pkt_overlay]: ORDER epoch 1 tile (1, 2): 2 unordered routes
config_1 [ctrl_pkt_overlay]: ORDER epoch 1 tile (1, 3): 2 unordered routes
config_1 [config_1_config]: ORDER epoch 1 tile (1, 2): 2 unordered routes
config_1 [config_1_config]: ORDER epoch 1 tile (1, 3): 2 unordered routes
FAIL (4 problems)
```

The control plant (a comment line inserted through the same harness) returns rc=0, `PASS (0 problems)`. This
matches the plan review's offline result: ORDER at (1,2) and (1,3), and the plant hits `%9`, not the prefix await
group.

## Default byte-identity

- Every new path is gated:
  - the pass acts only when `clMergeEnable` is set and enableGroups is non-empty;
  - the checker pass is added only when the flag is set;
  - the ToDma option string is appended only when the flag is set.
- The default aiecc pipeline strings are unchanged.
- The OFF RUN in the lit test pins today's two-phase shape.

## Files

- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/include/aie/Dialect/AIEX/Transforms/AIEXPasses.td
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/tools/aiecc/CommandLineOptions.h
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/tools/aiecc/IRTransforms.h
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/tools/aiecc/aiecc.cpp
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/common/common.mk
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/test/dialect/AIEX/ctrl_pkt_to_dma_merge_enable.mlir
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py

## Self-review

- The merge code matches the brief verbatim.
- The remark location is the first enable packet (`where`).
- The all-or-nothing rule is intact; no loosening.
- The pre-commit and pre-push hooks passed on the changed files. clang-format rewrapped two aiecc.cpp expressions
  and black reformatted the test functions; neither changed behaviour.
- No device commands were run and no rung designs were built.

## Concerns

1. aiecc's end-to-end path with `--ctrlpkt-merge-enable` (checker placement, then the ToDma option) has no aiecc
   lit test. The pass option is exercised through aie-opt with the same option parser, and the aiecc wiring is
   covered only by the build and by reading the code. The Task 6 rung builds will be its first end-to-end run.
2. I removed the "well under the clean per-column device depth" claim from the Two-phase comment. I could not verify
   that 10 BDs is under that depth, so the comment now relies on `AIEAssignRuntimeSequenceBDIDs` as the fail-loud,
   as the brief states.
3. `merge_span_prefix`'s enables carry no `mcast_pkt_id`, so they issue from their own columns. The span reason
   fires from the config-phase prefix groups, as the plan intends.
