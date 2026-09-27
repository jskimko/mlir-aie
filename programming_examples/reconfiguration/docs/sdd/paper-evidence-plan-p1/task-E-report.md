# Task E report -- split-await probe (code part, Steps 1-6)

Status: DONE (Steps 1-6 plus the commit; Steps 7-12 left to the controller).

Commit: `b63076184 reconfig: T4 probe -- --ctrlpkt-probe-split-await=k (every phase's column chains in k awaited sub-chains, payload unchanged)`
(subject only, no trailer; parent 09d003098).

## Implementation (brief code used verbatim)
- `AIEXPasses.td`: `clSplitAwait` / `split-await` option after `clEnableWaves`, text as in the brief.
- `AIECtrlPacketToDma.cpp`:
  - `TileGroup::enable` (default false); `buildGroups` sets it to `splitAtEnable && sawEnable`.
  - `emitSplit(groups, tailEnables)` inserted after `emitOne`, verbatim (k <= 1 -> `emitOne`).
  - `emitPhase` takes `tailEnables`; its no-prefix branch calls `emitSplit`; the prefix branch is unchanged
    (its `emitOne` calls keep a prefix phase unsplit). The guard is `llvm::none_of(...)`, as in the brief.
  - Calls: config `emitPhase(configGroups, true)`, enable-waves wave `emitSplit(wave, false)`,
    enable `emitPhase(enableGroups, false)`, teardown `emitPhase(teardownGroups, false)`.
  - Two comments updated so they describe the current code: the emitPhase header (a no-prefix phase goes
    through emitSplit; a prefix phase is never split) and the enable-waves header (each wave goes through
    emitSplit).
- `tools/aiecc/CommandLineOptions.h`: hidden `--ctrlpkt-probe-split-await` after `ctrlpktProbeCtrlIdRepeats`.
- `tools/aiecc/IRTransforms.h`: `getCtrlPktToDmaPipeline(..., unsigned splitAwait = 0)`, which appends
  ` split-await=k` only when k > 1; its comment says so.
- `tools/aiecc/aiecc.cpp`: `splitAwaitFlag` is set only under ctrlpkt and threaded into the call.
  clang-format reflowed the `npuDmaLowered` ternary (a whitespace-only change caused by the longer argument list).
- `common/common.mk`: `PROBE_SPLIT` block after `SORT`. Checked with a stub makefile: unset, 0 and 1 add no
  flag; 2 and 8 add `--ctrlpkt-probe-split-await=k`.
- Tests: `test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir` (new, verbatim from the brief); in `test_tools.py`,
  `Artifacts.test_split_waves_are_epochs` (verbatim, reformatted by black).

Every text labels the probe "T4 measurement probe, not a supported option".

## Semantic resolution against the current code
No conflict. The anchors had shifted (TileGroup at 433-449, emitOne at 660, and the calls now at 864/885/888/915),
but the structure matched the brief:
- merge-enable still appends `enableGroups` to the end of `configGroups` and clears it, so the `enable`-flagged BDs
  go into `tailOf` and ride the last config sub-chain.
- The enable-waves loop still calls `emitOne(wave)` per wave, which is now `emitSplit`.

The semantics are unchanged.

## RED / GREEN
- RED (before the code): the lit test FAILED with `no such option split-await`. `test_split_waves_are_epochs`
  already passed (it confirms `sbx_model` needs no change, as the brief expects).
- GREEN: `ctrl_pkt_to_dma_split_await.mlir` PASS, all 16 RUNs, including the k0/k1, r0/r4, p0/p4 and s0/s4 diffs.
- `aiecc --help-hidden` lists `--ctrlpkt-probe-split-await`.

## Suites (after the final formatted build, `ninja -C build install` rc=0)
- Lit, 8 dirs: 661 discovered (660 baseline + the new test): 650 passed, 10 unsupported, 1 expectedly failed,
  0 FAIL.
- Tools suite: 175 tests OK (174 baseline + 1).
- pre-commit (pre-push stage) on the 8 changed files: clean after the auto-format pass.

Logs are in `$TMPDIR`: `p1e_lit_red.log`, `p1e_lit_split.log`, `p1_lit_e2.log`, `p1_tools_e2.log`,
`p1_ninja_e2.log`, `p1e_precommit2.log`.

## Files
- include/aie/Dialect/AIEX/Transforms/AIEXPasses.td
- lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp
- tools/aiecc/CommandLineOptions.h, tools/aiecc/IRTransforms.h, tools/aiecc/aiecc.cpp
- programming_examples/reconfiguration/common/common.mk
- programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py
- test/dialect/AIEX/ctrl_pkt_to_dma_split_await.mlir (new)

## Concerns / notes for the controller
- The install ran before the commit. The installed aiecc therefore carries the pre-commit `AIECCVersion.h` stamp
  (the source it was built from equals commit b63076184). If rung builds should carry the b63076184 stamp,
  re-run `ninja -C build install` before Step 8, which relinks aiecc only.
- The brief expected lit "L0 + 2" and tools "T0 + 9 + 2 + 1 + 1", counted from the plan's original baselines.
  Measured against this session's baselines (660 / 174), the task adds exactly +1 / +1.
- The prefix-guard falsifier mutation (Step 7) was not run here, as scoped.
- Risk from the brief, for the user: E touches the same emitter as span. The probe skips every prefix phase, and
  at k <= 1 it changes no default build (the lit k0/k1 diff passes). Step 8's 76-arm identity is still to run.
