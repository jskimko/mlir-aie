# Final whole-branch review: ctrl-mcast plan A0 (+ rung 18 CTRL_MCAST, llama follow-ups)

Scope: mlir-aie f04cd0d02..1a01d5491 (14 commits), amd-npu 42ef6b2..27d7609 (2), amd-iron bare/ctrl-pkt-reconf..e48f885 (2).
Method: I read the three diffs and the ledger, then looked at the code for the named risks only. I re-ran `gate.py` on
`tmp/a0_gate_in.json`, and I recomputed per-invocation medians from the interval block's raw `.samples` (offline,
read-only). No device runs, no builds, no checkout mutated.

## Declined to judge
- Device figures as measured (latencies, PASS counts, validate results). I checked them against the code and
  statistics that produced them, and not against the device.
- The audit's exact counts (epochs, BDs, host ops, words). I did not re-derive them. I used only the ones that
  agree with the rung 18 README and the ledger (serial = parallel BD counts under sort).
- rung 20 `test.cpp` oracle internals, `AIESplitDataEntries` lit coverage and amd-npu `gen_designs.py`. Per-task
  reviews covered these, and none is a cross-task axis.
- Black and clang-format cleanliness (not reproducible here), and the vault landing.
- Whether Ruling 12 (gate n = 221) needed user approval. It is a process question. I judged only whether it can
  change the outcome, and it cannot (see M1).

## Strengths
- The pre-registration is intact. `gate.py` and `test_tools.py` are unchanged from 9978bdd71 to HEAD (the only
  later tools change is `campaign.py`'s `RUNG["18"]`). `gate.py tmp/a0_gate_in.json` reproduces
  `does_not_pay lo=0.0012 hi=0.0040`. The input's `threshold` equals the frozen value, and no `unfolded` field or
  proxied class is present.
- The outcome is robust to the statistic. The count-weighted mean of paired differences gives 0.35%, and the
  difference of medians gives 0.74%. Both are well under 2% (see I2).
- The L1 serial-flag correction is recorded honestly. The rung 20 README calls L1's `ctrlpkt*` arms shim-parallel
  duplicates and relabels the +37.5 us contrast as an A/A. The L2 serial builds are checked structurally
  (0 `bd_chain`, `memcpy_nd` counts). Every rung Makefile that builds a serial arm (15, 16, 17, 18, 19, 20) passes
  `--ctrlpkt-parallel-shims=false` explicitly. The amd-iron mapping and its tests now pass `=false`.
- The option-off paths hold identity by construction. The `--data-only-entries` edge aliases `npuExpanded` when
  unset, and every consumer of the old edge moved to it (aiecc.cpp:1427-1445, 1908). Rung 18 `CTRL_MCAST=off`
  passes no flag, and `$(strip ...)` avoids a stray space. `SAMPLES` unset adds nothing to `run_args`.
- Commits are subject-only in all three repos, with no AI trailer.
- `campaign.py` is fail-closed on the named edges: `==>` gives rc 3, a missing `test.exe` line gives rc 4, and
  `label@builddir` keys the logs.

## Issues

### Critical
C1. **The serial multicast contrasts are credited to multicast, but aiecc runs the tile sort only when multicast or
shim-parallel is on, and the sort accounts for most of each serial gap.**
- Where:
  - mlir-aie:programming_examples/reconfiguration/18-reconfig-scaling/README.md (new section, the last
    paragraph: "Under serial delivery multicast removes more than half of the reconfiguration")
  - mlir-aie:programming_examples/reconfiguration/20-decode-union/README.md, L2 ("Serial multicast recovers ~38%
    of it")
  - the root cause: mlir-aie:tools/aiecc/IRTransforms.h:1203 (`if (ctrlPkt && (parallelShims || multicast))`
    adds `AIESortControlPacketsByTile`)
- What:
  - Serial `off` is the only arm without the sort. In the records' own numbers, serial column and serial span
    transfer counts equal their sorted shim-parallel BD counts:
    - rung 18: 112 = 112 and 98 = 98;
    - llama: 16109 = 16109 and 17203 = 17203.
  - Serial `off` is unsorted: 287 transfers against 128 sorted on rung 18, and 29595 against 16881 on llama.
  - At rung 18's own 2.90 us per serial transfer, sorting alone accounts for ~(287 - 128) x 2.9 ≈ 460 us. The
    recorded off - column gap is 443.4 us. The multicast-proper part (128 -> 112 transfers) is ~50 us.
  - On llama, the sort takes 29595 -> 16881 transfers, and multicast only 16881 -> 16109 (-4.6%).
  - The rung 20 audit bullet names the confound. The L2 headline and the rung 18 section do not, and rung 18 has
    no caveat at all.
- Why it blocks building on:
  - The spec's upper-bound branch lists "serial-only delivery" as a candidate B workload for the re-scoping
    discussion with the user.
  - As recorded, these figures say serial multicast is worth 38% and "more than half". The measured-plus-arithmetic
    evidence says most of that is the sort, and the sort is independent of multicast.
- Fix:
  - Now (records only): rewrite both passages as "serial off (unsorted) - serial multicast (sorted)". Give the
    transfer-count decomposition and mark the multicast-proper share as an inference until it is measured.
  - Before B: add a discriminator, a serial off arm with the sort forced, via an aiecc knob (for example
    `--ctrlpkt-sort-tiles`, default unchanged).

### Important
I1. **amd-iron: the "ctrlpkt" method changed what it builds, and the mtime cache can serve either ELF.**
- Where: amd-iron:iron/common/compilation/base.py:687-694, and amd-iron:iron/applications/llama_3.2_1b/llama_npu.py:289-299
  (build dir `build_elf/<method>`, mtime cache).
- What:
  - Before e48f885, `ctrlpkt`, `ctrlpkt_column` and `ctrlpkt_span` built shim-parallel ELFs (aiecc's default is on;
    it was already on for the old `--ctrlpkt-parallel-columns` at 2a1ae3105). They now build serial ELFs, about 3x
    slower per token (334.8 ms against 106.5 ms).
  - The flags are not part of the cache key. A `build_elf/ctrlpkt/` built by 924a032 or earlier is reused silently
    as "ctrlpkt" after the fix.
  - `AIECC_EXTRA_FLAGS` is also outside the key, so a build made with extra flags is reused without them, and the
    reverse.
- Why: for an existing user the same command line now yields a different delivery depending on cache state. This
  is exactly the silent behaviour change Focus 5 asks about.
- Fix:
  - Key the full-ELF build dir, or a stamp in it, on `_full_elf_reconfig_options(...) + AIECC_EXTRA_FLAGS`.
  - At minimum, the README says that ELFs built before e48f885 under the serial names are shim-parallel and must
    be deleted.

I2. **The interval-block levels are bimodal, and the README's level columns invite a wrong reading.**
- Where: mlir-aie:programming_examples/reconfiguration/20-decode-union/README.md, the interval table.
- What:
  - Per-invocation medians fall into two modes about 12 us apart (default pmode). For example, gemv_rope `off` has
    94/221 in the low mode against 111/221 for `column`.
  - So the "off"/"column" level columns differ by 7-8 us on gemv_rope, gemv_softmax and gemv_attn_out, while the
    paired median saving is 0.3-0.9 us.
  - The paired median sits in the central (same-mode) peak. It measures the within-mode saving, and it is blind to
    any shift in mode occupancy.
  - The outcome is unaffected: the mean of paired differences gives 0.35% and the difference of medians gives
    0.74%, both below 2%.
- Why: A1 sizes n with a unimodal sd model (`power_n`) and wants to resolve 1 us terms. A 12 us mode structure
  dominates that, and nothing in the records says so.
- Fix:
  - Add one paragraph to the rung 20 README: the modes, why the levels are not contrasts, and the two robustness
    figures.
  - Carry the mode structure into A1's protocol (a mode-aware statistic, or a pinned-clock check under the
    no-pmode rule, i.e. interleaving only).

I3. **The gate's input and the llama, token and rung 18 figures come from uncommitted scratch.**
- Where:
  - `tmp/a0_t10_gate_in.py` (builds `a0_gate_in.json`)
  - `tmp/a0_token_driver.py` (the token denominator, Ruling 11)
  - `tmp/llama_timing.py` and `tmp/llama_build_only.py`
  - `tmp/net_stats_max.py` (a Task 7 deferred minor)
  - the r18 analysis
- What: the README tells readers to run `python3 gate.py a0_gate_in.json`, but no committed code produces that
  file. `a0_t10_gate_in.py` also hard-codes the pairing (`paired(off, col)`, `paired(bw, off)`) and the PASS-only
  try filter, which are part of the gate's meaning.
- Why: A1 re-evaluates the gate on "the same arms". The workspace `tmp/` is torn down with the workspace, so the
  recorded results would not be regenerable.
- Fix: commit the gate-input producer and the token driver under `19-ctrl-multicast-bench/tools/` (or
  `20-decode-union/`), and the llama timing driver in amd-iron. The README should name them.

### Minor
- M1. mlir-aie:docs/ctrl-mcast-cost-model-spec.md, Status line.
  - The gate's n rule was replaced: 221 instead of "n from each arm's own median sd" (Ruling 12). The rung 20
    README discloses this; the spec's Status paragraph does not.
  - Add one clause. The outcome cannot move: at hi = 0.40% a larger n only narrows the interval.
- M2. mlir-aie:programming_examples/reconfiguration/README.md.
  - "upper bound 0.40% of a token" should say "of the comparator's token (shim-parallel off, 91.4 ms)".
  - The rung 20 README's "at 322 configurations 0.1877%" uses a nominal 120 ms denominator (`num / 120000`). Say so.
- M3. mlir-aie:programming_examples/reconfiguration/18-reconfig-scaling/Makefile (the `mcast_tag` line).
  - `CTRL_MCAST=array` and `xroute` (both valid aiecc modes) get the same `_mcast` tag as `column`, and rung 18
    has no aiecc flags stamp. Switching among them in one BUILDDIR silently reuses the ELF. The comment's "never
    share an ELF name" holds only for column and span.
  - Fix: `$(error)` unless the value is off, column or span, or tag the mode verbatim.
- M4. amd-iron:iron/tests/compilation/full_elf_reconfig_options.py:64-65.
  - The comment still says "(default-off) per-column shim-DMA collapse", which contradicts the fix directly above
    it.
- M5. amd-iron, the README and the base.py docstring.
  - Both methods now pass `--ctrlpkt-parallel-shims[=false]`, which a toolchain before 7419cee61 rejects. The
    failure is loud, but the README should name the minimum toolchain.
  - `reconfig_prefix_correctness.py:47` still offers only the old five methods. That is harmless, but
    inconsistent.
- M6. mlir-aie:programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/campaign.py:18.
  - `ROOT` is an absolute workspace path in a committed tool. Derive it from `__file__`.
- M7. The two L1 estimates of the same shim-parallel off - column contrast, +137.0 [28.8, 231.0] and +231.5
  [181.1, 308.0], both come from byte-identical build pairs.
  - The README could say they replicate one contrast; that is a free read of the instrument's reproducibility.

## Triage of the ledger's deferred minors
| ledger item | verdict |
|---|---|
| T1: paraphrases quoted as verbatim (17 README:368-369, 19 README:1449) | leave (cosmetic); fix if those paragraphs are touched for C1 |
| T2: `SAMPLES` silently ignored by 16 rungs, no comment | leave; add a one-line comment at `SAMPLES ?=` naming rungs 17-20 (the same applies to `--data-entry`, honoured only by rung 17) |
| T2: `us_since` rounds, not truncates | leave |
| T3: black not reproducible | leave |
| T3: `run_arm` parsing covered by one injected test | leave |
| T5: warmup `require()` failures unrecorded | leave |
| T5: `--data-entry` accepts any int | leave |
| T5: `make DATA=` (empty) adds `--data-only-entries` (`ifneq ($(DATA),0)`) while `DATA_ENTRY` is off | **fix before building on**: an identity hazard for any templated arm line (`ifeq ($(DATA),1)`, one line) |
| T5: `rpt.header` names `main:sequence` under `--data-entry` | **fix before building on**: `full@` and `data@` logs are indistinguishable by header; cheap |
| T5: `deliver.entry_problems` suffix skip untested; `emitPart` SSA assumption | leave (fail-loud / documented) |
| T6: rung 20 missing from the ladder index | resolved in 1a01d5491 |
| T7: max-rules aggregation in `tmp/net_stats_max.py`; mapunion ps0 not built | **fix before building on** (with I3: commit the aggregator); ps0 mapunion leave |
| T8: refs not keyed to the bw ELF; `.tmp` collision; two renames; rc-3 leaves an old ref | leave |
| T8: `union.elf`/bw rules do not depend on the aiecc binary | **fix before building on if the next step changes aiecc** (C1's sort knob would): a toolchain change is otherwise invisible to `campaign.py`'s `==>` NOTRUN check |
| T9: `proxies_misrepresent` reports no interval; KeyError before short-circuit; `saving` lo > hi and count 0 unvalidated | leave in the frozen A0 gate (changing it needs user approval); add them at A1's re-registration, the lo > hi check especially |

## Verdict
**Needs fixes first.** The code and the pre-registered gate are sound, and A0's outcome (`does_not_pay`) stands.
Before this branch is built on:
- C1: correct the serial-multicast attribution in the rung 18 and rung 20 READMEs. It feeds B's re-scoping.
- I1: amd-iron's cache or a README warning.
- I2: the bimodality paragraph.
- I3: commit the gate-input, token and llama producers.
- The four "fix before building on" deferred minors.

None of these needs a device run except C1's optional discriminator.
