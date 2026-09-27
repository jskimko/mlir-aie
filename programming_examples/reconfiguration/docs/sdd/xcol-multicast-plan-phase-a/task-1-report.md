# Task 1 report: Wider congested vehicle, rung 17 at 4 and 8 columns

Status: DONE
Commit: 27ec701e6 "reconfig: rung 17 COLS=4|8 offline congested vehicles and CTRL_MCAST/PIN knobs"

## What was implemented

1. `programming_examples/reconfiguration/17-whole-array-matmul/gen.py`
   - Removed the pinned `COLS`/`N` constants; kept `M, K = 64, 64` and the
     micro-tile `mm, kk, nn = 8, 4, 16` pinned.
   - Added `--cols {2,4,8}` (default 2) to the argparser.
   - Compute `cols = a.cols` and `N = max(64, nn * cols)` before building the
     design, satisfying `N % (nn * cols) == 0` at 2 (64), 4 (64) and 8 (128).
   - Passed `cols` (not the old `COLS` constant) into `wa._build_design(...)`
     in the `n_aie_cols` position.
   - Updated the module header comment (geometry description) and the
     "Pinned shape" comment to match — `n_aie_cols` is no longer described as
     pinned; `N`'s COLS-dependence is stated.

2. `programming_examples/reconfiguration/17-whole-array-matmul/Makefile`
   - Added `BUILDDIR ?= build`, `COLS ?= 2`, `GEN_FLAGS = $(if $(filter-out
     2,$(COLS)), --cols $(COLS))`, `DESIGN_STAMP := $(BUILDDIR)/.genflags`
     before `include ../common/common.mk` (in that order, per the brief, so
     `BUILDDIR` is defined before the `:=` that uses it).
   - Copied rung 19's `force-genflags` / `$(BUILDDIR)/.genflags` stamp rule
     pair verbatim, placed right after the include.
   - Added the parse-time device-target refusal right after the include:
     `COLS != 2` + `MAKECMDGOALS` contains `run`/`wall`/`wall-auto` ->
     `$(error ...)`.
   - Added `CTRL_MCAST ?= off`, `PIN ?= adapt` and the two `aiecc_flags +=`
     conditionals (`--ctrlpkt-multicast=$(CTRL_MCAST)`,
     `--ctrlpkt-pinned-overlay=$(PIN)`) next to `AUTOPKT`.
   - Replaced every `build/`-literal in the rung's own rules with
     `$(BUILDDIR)`: `CONFIG_DESIGNS`, `all:`, the `$(KOBJ)` rule (including
     `--kernel-dir $(srcdir)/$(BUILDDIR)`), the overlay-ELF rule (`cd
     $(BUILDDIR)`), and the `wall` / `wall-auto` targets.
   - Updated the top-of-file design comment (was "n_aie_cols=2, M=K=N=64";
     now describes `COLS` as the `n_aie_cols` knob and N as COLS-dependent).

3. `programming_examples/reconfiguration/17-whole-array-matmul/README.md`
   - "What runs": describes `--cols`/`COLS`, the N-scaling rule, and states
     the pre-existing `KOBJ` name mismatch (see below) inline.
   - "Gates": states that `run`/`wall`/`wall-auto` refuse at `COLS != 2` and
     that the micro-tile/`M`/`K` (not `n_aie_cols` anymore) are pinned.
   - New "## Knobs" table: `COLS`, `CTRL_MCAST`, `PIN` (values/default/effect)
     plus a `BUILDDIR` usage line.
   - "Control multicast on this design" section: updated to say the Makefile
     now passes `CTRL_MCAST` (`make CTRL_MCAST=<mode>`) instead of "fold by
     hand"; retitled with `COLS=2` to disambiguate from the new section.
   - New "## COLS=4|8 offline congested vehicles" section with the step-5
     build-matrix results table.

## KOBJ_EMITTED

`matmul_i16_i32_5013e89c.o` — confirmed identical at `--cols 2`, `4` and `8`
(step 3). This differs from the Makefile's own `KOBJ := matmul_i16_i32_37063c06.o`
(a pre-existing mismatch, not touched by this task, and noted in the README).
Since `KOBJ` names a file no rule ever produces, the kernel-compile recipe
reruns on every build but the real object file
(`$(BUILDDIR)/matmul_i16_i32_5013e89c.o`) still lands in `$(BUILDDIR)` and the
overlay build succeeds.

## Commands and results

### Step 1: COLS=2 baseline (run against the pre-edit gen.py via `git stash`)

```
$ python3 gen.py --i 1 > r17_c2.base.mlir && grep -o 'link_with = "[^"]*"' r17_c2.base.mlir | sort -u
link_with = "matmul_i16_i32_5013e89c.o"
rc=0
```

### Step 3: byte-identity + kernel name at COLS=4/8

```
$ python3 gen.py --i 1 > r17_c2.new.mlir && cmp r17_c2.new.mlir r17_c2.base.mlir && echo IDENTICAL
IDENTICAL
$ python3 gen.py --i 1 --cols 4 | grep -o 'link_with = "[^"]*"' | sort -u
link_with = "matmul_i16_i32_5013e89c.o"
$ python3 gen.py --i 1 --cols 8 | grep -o 'link_with = "[^"]*"' | sort -u
link_with = "matmul_i16_i32_5013e89c.o"
```

Same kernel object name at every COLS value — no BLOCKED condition.
Re-verified once more after the final Makefile comment edit (still IDENTICAL).

### Step 4: Makefile verification greps

```
$ grep -n 'build\b' Makefile | grep -v BUILDDIR
110:	    echo "FAIL: whole_array build unexpectedly succeeded -- the shim-MM2S wall is gone"; exit 1; fi; \
```
Only the English word "build" inside an echo message (a `wall` target
diagnostic string) remains — no `build/`-literal path is left in any rule.

```
$ make -n COLS=4 run 2>&1 | tail -1
Makefile:44: *** 17-whole-array-matmul: COLS=4 is an offline vehicle; the host is sized for COLS=2.  Stop.
```
rc=2, nothing built — matches the brief's expectation.

```
$ make -n all 2>&1 | grep -n 'genflags'
6:printf '%s\n' '' | cmp -s - build/.genflags 2>/dev/null || \
7:  printf '%s\n' '' > build/.genflags
```
`build/.genflags` (never a bare `/.genflags`) — confirmed by also checking
`grep -oE '[^ ]*/\.genflags'`, which returned only `build/.genflags` twice.
**Discrepancy from the brief's literal check**: the brief's exact command
`make -n all 2>&1 | grep -c '/.genflags'` returns `2`, not `0`, because the
substring `/.genflags` also matches inside `build/.genflags` (the grep doesn't
exclude the `build` prefix). The *substantive* thing that check exists to
catch — a bare `/.genflags` from `BUILDDIR` being unset when `DESIGN_STAMP`
is evaluated — does not occur: every occurrence is `build/.genflags`.

### Step 5: build matrix (rc table, verbatim)

```
c2 off      rc=0
c2 column   rc=0
c2 span     rc=0
c4 off      rc=0
c4 column   rc=0
c4 span     rc=2
c8 off      rc=0
c8 column   rc=0
c8 span     rc=0
c4 spanblind rc=0
```

4-slot-limit grep (`grep -h "4-slot limit" $TMPDIR/r17_c4_span.log`):

```
/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/17-whole-array-matmul/build_c4_span/overlay_1_ctrlpkt.prj/config_union.mlir:9:3: error: 'aie.packet_rules' op slave port packet rules exceed the 4-slot limit (4 + 1).
```

All results match the brief's Expected list exactly: every arm rc=0 except
`c4 span` (rc=2, hits the 4-slot limit as predicted), and `c4 span blind`
(`PIN=blind`) rc=0.

`build_c2_*` isolation check: `find build -maxdepth 2` before vs. after the
full step-5 matrix run is byte-identical (`diff` empty, `NO_DIFF_build/`) —
the pre-existing device-verified `build/` directory (from an earlier COLS=2
device run, predating this task) gained no new files. All `COLS=2` arms in
this task built exclusively under `build_c2_off/`, `build_c2_column/`,
`build_c2_span/`.

## Files changed

- `programming_examples/reconfiguration/17-whole-array-matmul/gen.py`
- `programming_examples/reconfiguration/17-whole-array-matmul/Makefile`
- `programming_examples/reconfiguration/17-whole-array-matmul/README.md`

`pre-commit run --hook-stage pre-push --files <the three files above>` was
run twice (once before, once after a follow-up comment edit to the Makefile)
— all applicable hooks passed, no formatter changes.

## Self-review findings

- Diff is scoped to exactly the three files named in the brief's "Files"
  section; `git status --short` after the commit shows a clean tree.
- `grep -n 'build\b' Makefile | grep -v BUILDDIR` leaves only the unrelated
  echo string noted above.
- `make -n COLS=4 run` errors at parse time with the exact message from the
  brief, and nothing is built (dry-run shows no other recipe lines before the
  `$(error ...)`).
- `make -n all` writes `build/.genflags` (via `$(BUILDDIR)`, defaulting to
  `build`), never a bare `/.genflags` — the ordering requirement (`BUILDDIR
  ?= build` before the `DESIGN_STAMP := $(BUILDDIR)/.genflags` line) holds.
- No leftover files under the rung's pre-existing `build/` from any of the
  `build_c2_*` step-5 arms (directory listing diff is empty).
- Kernel-object digest (`matmul_i16_i32_5013e89c.o`) is identical across
  COLS=2/4/8, matching the design constraint that only the micro-tile/dtype
  drive the kernel digest, not `N`/`n_aie_cols`.
- Updated stale comments that referenced the old pinned `n_aie_cols=2` /
  `M=K=N=64` geometry in both `gen.py`'s module header and the Makefile's
  top-of-file design comment, so they describe the current (COLS-is-a-flag)
  state rather than the prior fixed-geometry state.
- README's "Control multicast on this design" section previously said "the
  Makefile does not pass it; fold `build/design_c1.mlir` by hand" — this
  became false once `CTRL_MCAST` became a Makefile knob in this task, so it
  was corrected.

## Concerns

- The brief's literal Step 4 verification command (`grep -c '/.genflags'`
  should give `0`) does not hold as written — it gives `2` — purely because
  the grep pattern doesn't exclude the `build/` prefix that legitimately
  precedes `.genflags`. The underlying property the check exists for (no bare
  `/.genflags`, i.e. `BUILDDIR` correctly defaults before `DESIGN_STAMP` is
  evaluated) is verified true by inspection (`grep -oE '[^ ]*/\.genflags'`
  shows only `build/.genflags`). Flagging this as a documentation
  discrepancy in the brief, not a code defect.
- No other concerns. Step 5's results matched the Expected list exactly
  (including the `c4 span` failure and `c4 span blind` recovery), so no
  DONE_WITH_CONCERNS conditions were triggered.
