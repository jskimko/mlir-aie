# Task 4 report: router allocator correctness (0a + 0b)

Status: DONE_WITH_CONCERNS (committed; the concerns are about evidence, not the change)
Commit: 9eb7dcb18 `pathfinder: reuse an exact-match amsel first; fail loud on an unreachable master port and an exhausted arbiter`
BASE: 1f3297c78

## Implementation

`lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp`, as the brief gives it:
- (a) `assignPortsToAmsel` takes a `TileOp`, returns `LogicalResult`, and emits
  `packet flow cannot reach master port <bundle>:<ch>: the port listens to arbiter A but the flow's amsel is on arbiter B`
  in place of the silent `continue` (and the LLVM_DEBUG "Skipping port"). Both call sites are `if (failed(...)) return failure();`.
- (b) An exact-match pre-scan runs before the existing overlap scan. It reuses an amsel on this tile whose port set equals
  the flow's, restricted to `existingArbiter` when one is set. The overlap scan runs only `if (!hasMatchingAmselEntry)`,
  and its body is unchanged. clang-format reindented that body under the `if` (a formatter change, folded in).
- (c) In the partial-match branch, an `INVALID_AMSEL_VALUE` from `getNewUniqueAmselPerArbiterID` returns failure. That
  function has already emitted `arbiter N has used up all its msels`.
- Beyond the brief, I rewrote three comments that described the removed skip behaviour. They now describe the code as it
  is (project rule: comments describe current state):
  - the two "Update masterAMSels with new amsel, skipping ports ..." comments now read "a port already on a different
    arbiter fails the pass";
  - the `getSortedPacketFlows` stable_sort rationale now says "rejects a port ... would fail to route" in place of
    "skips ... silently lose a fork branch".

New files: `test/create-packet-flows/amsel_{exact_match_first,exhausted_arbiter,port_other_arbiter}.mlir` and
`programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/router_diff.py`. The tools file is the brief's code
verbatim, with mode 755 because it has a shebang.

## Deviations (with reasons)

1. **`amsel_exhausted_arbiter.mlir` gained `// CHECK-NOT: Stack dump`**, and its comment now ends "fails cleanly, without
   a crash". With only the brief's CHECK line the test was **green on the base binary**: base emits
   `arbiter 5 has used up all its msels`, then segfaults on the unchecked -1 amsel (rc 139, deterministic over 5 runs).
   lit's `not` counts a crash as a failure, so the test passed. The crash is exactly the bug that fix (c) removes. The
   added CHECK-NOT makes the test red on base and green after the fix. The first RED run (brief text verbatim) counted
   2 FAIL; with the CHECK-NOT it counts 3.
2. **kk0/kk4 bodies** were copied verbatim, including their `module { aie.device(npu2) { ... } }` wrapper. The source
   files lack a trailing newline, and one was added (end-of-file hook). No RUN-line adjustment was needed: the same
   npu2 device header.
3. **Rungs 15 and 16 were built with the default `BUILDDIR` (`build`), not `BUILDDIR=build_t4`.** Their Makefiles
   hard-code `build/` in their own rules, so `make BUILDDIR=build_t4 all` stops with
   `No rule to make target 'build/design_c1.mlir'` (dry run, rc 2). Neither rung had a `build/` dir before, so
   `build` -> `build.base` was clean. Rung 18 honours `BUILDDIR=build_t4`.
4. **The byte-identity comparison masks PDI header noise.** See the byte-identity section and concern 1.
5. **The rung 19 array/xroute arms were built into new dirs**, `build_t4_array` and `build_t4_xroute`
   (`NUM=2 COLS=2 FANOUT=2 CTRL_MCAST=array|xroute all`, other knobs at their defaults). The ruling calls for their own
   BUILDDIRs, and the existing `build_c2_array` / `build_c2_xroute` have unknown provenance.
6. **Rung 17's existing matrix dirs were re-`make`d with the pre-change install before the move to `.base`.** Make found
   them stale and rebuilt them, since they were built before the Task 1 commit touched the Makefile. The rung 19 and
   rung 17 t0d fixtures were no-ops (up to date). Each `.base` is therefore the current source plus the pre-change
   install.

## TDD evidence

**Step 3 RED** (`$TMPDIR/t4_red.log`): `grep -cE "^FAIL"` = **3**, after deviation 1. The first run was 2, with
amsel_exhausted_arbiter PASS on the crash.
Dropped-branch check (`$TMPDIR/t4_drop.mlir`, base, rc 0):
```
11:      %3 = aie.masterset(North : 3, %0, %2)
12:      %4 = aie.masterset(East : 3, %1)
14:        aie.rule(31, 3, %2)
```
Id 3's rule selects `%2 = amsel<0>(1)`, and only the North masterset lists it. The East branch to (1,0) is silently
dropped, so the test is not vacuous.

Base diagnostics:
- exact_match_first: the msels error twice, then the 4-slot error.
- exhausted_arbiter: the msels error, then a segfault.
- port_other_arbiter: rc 0, no error.

**Step 5 GREEN** (`$TMPDIR/t4_green.log`): `grep -cE "^PASS"` = **3**. The final install gives:
- exact_match_first: only `slave port packet rules exceed the 4-slot limit (4 + 1).`, with no msels error.
- exhausted_arbiter: `tile op arbiter 5 has used up all its msels`, then a clean rc 1.
- port_other_arbiter: `packet flow cannot reach master port East:3: the port listens to arbiter 1 but the flow's amsel is on arbiter 0`.

**The new tests against `$TMPDIR/aie-opt.base` after the build** (`$TMPDIR/t4_base_after.log`) are all still red:
```
amsel_exact_match_first: aie-opt.base rc=1 FileCheck(CHECK)=0 FileCheck(NOMSEL)=1
amsel_exhausted_arbiter: aie-opt.base rc=139 FileCheck(CHECK)=1 FileCheck(NOMSEL)=na
amsel_port_other_arbiter: aie-opt.base rc=0 FileCheck(CHECK)=1 FileCheck(NOMSEL)=na
```

## router_diff output (`$TMPDIR/t4_diff.log`, base -> final install)
```
DIFF test/create-packet-flows/amsel_exact_match_first.mlir: rc 1->1
DIFF test/create-packet-flows/amsel_exhausted_arbiter.mlir: rc -11->1
DIFF test/create-packet-flows/amsel_port_other_arbiter.mlir: rc 0->1
68 files, 3 differ
```
Only the three new files differ. The pre-format build and the post-clang-format build agree: `68 files, 0 differ`.

## Lit before/after

- Base (`$TMPDIR/lit_base.log`): 278 tests, 277 passed, 1 expectedly failed, 0 FAIL/XPASS/UNRESOLVED.
- After (`$TMPDIR/lit_t4.log`): 281 tests, 280 passed, 1 expectedly failed.
- `diff lit_base.fail -` gives no output.

## Byte-identity table

Procedure:
1. Build every arm with the pre-change install.
2. `mv <dir> <dir>.base`.
3. Rebuild the same knobs into `<dir>` after the change.
4. Run `diff -r` on each `.prj`, and extend the check to the whole dir with `$TMPDIR/t4_mask.py`.

The full rebuild ran twice, the second time after the clang-format rebuild; the table is from the final run
(`$TMPDIR/t4_ident.log`).

Finding: across both runs, **every non-PDI file is byte-identical in every arm**, and no file exists on one side only.
The only differing bytes are these:
- In `.pdi` files: bytes 152-155 and 204-207 (0-based) of the PDI header. The values are garbage, such as the ASCII
  fragment `t-re`, and 204-207 is the header checksum.
- In `.elf` files: the same PDI header bytes inside each embedded `.pdi.N` section, plus the 16-byte `.note.xrt.UID`
  descriptor, which is a content hash.

A **control build** shows this is build noise: two builds of `t0d_col4` with the *same* final binary also differed in
exactly bytes 152-155/204-207 of 2 PDIs. Which PDIs differ also changes between runs. For example, c2_off had 0 in run 1
and 2 in run 2. With those bytes masked, every arm is identical:

| arm | knobs | result |
|---|---|---|
| r19 build_t0d_span | NUM=2 span COLS=2 FANOUT=2 PS=1 | identical (mod PDI header noise) |
| r19 build_t0d_span_ser | ... PS=0 | identical (mod PDI header noise) |
| r19 build_t0d_col4 | column COLS=1 FANOUT=4 PS=1 | identical (mod PDI header noise) |
| r19 build_t0d_off4 | off COLS=1 FANOUT=4 PS=1 | identical (mod PDI header noise) |
| r17 build_t0d_r17span | CTRL_MCAST=span | identical (mod PDI header noise) |
| r17 build_t0d_r17column | CTRL_MCAST=column | identical (mod PDI header noise) |
| r17 build_c2_off / c2_column / c2_span | | identical (mod PDI header noise) |
| r17 build_c4_off / c4_column | | identical (mod PDI header noise) |
| r17 build_c4_span | fails by design | identical; the build log's error line is identical (`...config_union.mlir:9:3: error: 'aie.packet_rules' op slave port packet rules exceed the 4-slot limit (4 + 1).`) |
| r17 build_c8_off / c8_column / c8_span | | identical (mod PDI header noise) |
| r17 build_c4_spanblind | COLS=4 span PIN=blind | identical (mod PDI header noise) |
| r19 build_t4_array | NUM=2 array COLS=2 FANOUT=2 | identical (mod PDI header noise) |
| r19 build_t4_xroute | NUM=2 xroute COLS=2 FANOUT=2 | identical (mod PDI header noise) |
| r15 build | default (see deviation 3) | identical (mod PDI header noise) |
| r16 build | default (see deviation 3) | identical (mod PDI header noise) |
| r18 build_t4 | default | identical (mod PDI header noise) |

No design-level difference appears anywhere: all MLIR, the txn/ctrlpkt binaries and the other text artifacts are
identical. In particular, no arm shows the admissible "partial preceded exact" case.

All `.base` dirs are kept for later tasks:
- rung 19: `build_t0d_{span,span_ser,col4,off4}.base`, `build_t4_{array,xroute}.base`
- rung 17: `build_c{2,4,8}_{off,column,span}.base`, `build_c4_spanblind.base`, `build_t0d_r17{span,column}.base`
- rungs 15 and 16: `build.base`
- rung 18: `build_t4.base`

The arm driver is `$TMPDIR/t4_arms.sh` (usage: `list`, or `SUF=<x>. t4_arms.sh build [names]`); logs are in
`$TMPDIR/t4_arms/`.

## deliver.py on the rebuilt Task 2 fixtures (`$TMPDIR/t4_deliver_all.log`)
All PASS (0 problems), rc 0:
- build_t0d_span
- build_t0d_span_ser
- build_t0d_col4
- build_t0d_off4
- build_t0d_r17span
- build_t0d_r17column

## Files changed
- `lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp` (M)
- `test/create-packet-flows/amsel_exact_match_first.mlir` (A)
- `test/create-packet-flows/amsel_exhausted_arbiter.mlir` (A)
- `test/create-packet-flows/amsel_port_other_arbiter.mlir` (A)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/router_diff.py` (A, 755)

`pre-commit run --hook-stage pre-push --files <all 5>`: the first run reformatted the .cpp with clang-format (folded
in, rebuilt, re-verified); the second run was clean.

## Self-review
- The exact-match scan honours `existingArbiter` in the same way as the overlap scan. A hit leaves
  `partialMatchArbiterID` invalid and falls to the unchanged complete-match branch, so no new amsel is opened and no
  ports are pushed.
- The new error in `assignPortsToAmsel` can fire at most where base silently dropped a branch. No existing lit test,
  corpus file or artifact hits it (router_diff and artifact identity above).
- The -1 guard sits only in the partial-match branch, as the brief specifies. The no-match branch already guarded both
  of its allocators.
- The comments now describe the code as it is. No history wording was added.

## Concerns
1. **PDI header nondeterminism.** Rebuilds of an unchanged design differ in 8 PDI header bytes (152-155 look like
   uninitialized memory; 204-207 are the checksum) and in the ELF `.note.xrt.UID`. The plan's literal
   `diff -r <dir>.base <dir>` therefore never reports clean on arms with PDIs. I judged this noise, not an "other diff",
   because a same-binary control build reproduces it, and I committed. Tasks 5 and 6 should reuse `$TMPDIR/t4_mask.py`
   or an equivalent mask. It would be worth tracking down the uninitialized field, probably in the PDI writer or
   bootgen path.
2. **The base install predates 4 source files.** `IRTransforms.h`, `AIECtrlPacketToDma.cpp`,
   `AIECtrlPacketDedupMulticast.cpp` and `AIEDialect.h` have mtimes of 15:41:57, against the install at 15:39:43.
   They all changed in the same second, which suggests a formatter pass at commit dde603779. `ninja -n` had re-run
   CMake and stopped, so it did not reveal this, and the Task 4 rebuild recompiled about 100 objects. `.base` is thus
   the "pre-change install", not a strict HEAD build. Because every artifact and every corpus file except the 3 new
   tests came out identical, any gap would need to be exactly cancelled by this change, which is implausible.
3. The brief's `amsel_exhausted_arbiter` test needed deviation 1 to be red-before. The plan text for that test should
   include the CHECK-NOT if it is reused.
