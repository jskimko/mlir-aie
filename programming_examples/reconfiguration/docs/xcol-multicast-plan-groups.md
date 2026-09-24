# Multicast groups on shim-row nets: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a build can split the array's real cores into contiguous column-range multicast groups, each sourced from
its lowest column's shim, with nets confined to the shim row and then up each column. Two groups on the 8-column
matmul pass on device.

**Architecture:**
- **Overlay pass.** `-aie-generate-column-control-overlay` gains `span-groups=<a-b/...>` under `multicast=span`. The
  pass's single `spanSrcCol` and `spanMembers` generalize to a list of groups (source column plus member columns).
  Unset, the list holds one group built exactly as today. The pass stamps each group's own source and records the
  canonical string as the device attribute `ctrl_pkt_span_groups`.
- **Pinning.** When the overlay device carries that attribute, the adaptive pinning capture raises the East/West
  penalty above row 0.
- **Downstream unchanged.** Dedup and lowering are already multi-group.
- **Tool and harness.** A new offline `net_check.py` gates group arms. The rung Makefiles get a per-ELF compile-flags
  stamp and the `SPAN_GROUPS` knob.

**Tech Stack:** C++ (MLIR passes, aiecc), TableGen pass options, lit/FileCheck, Python 3 (rung 19 tools, unittest),
GNU make, XRT, `xrt-smi`.

**Spec:** `programming_examples/reconfiguration/docs/xcol-multicast-groups-spec.md`. The parent spec
`xcol-multicast-spec.md` holds the budgets (§1), the constraints (§5) and the falsifier discipline (§6).

## Global Constraints

- **Done means a device PASS** (parent §5): every arm whose build changes must pass on device. Offline gates only admit
  an arm to the device.
- **No regressions** (parent §5, groups spec G0): with the option unset, every existing `span` and `column` arm is
  binary-identical. `artifact_diff.py` defines this: every `.bin` equal, and the ELF equal within the build-noise mask.
- **Allowed differences** (groups spec §8): the provenance attribute and the source stamp differ in MLIR only. Any
  binary diff is traced first through the captured `ctrl_pkt_pinned_route` attributes, and tie drift is reported as
  tie drift.
- **Device safety** (parent §5, FD):
  - `xrt-smi validate` to a file before and after each batch.
  - Serial arms first, one at a time.
  - Shim-parallel arms only where `wormhole.py` is SAFE.
  - Stop at the first failure. With the user's standing approval from Phase B1, a failed arm gets one re-run: a pass
    then is recorded INTERMITTENT, and a second failure stops the batch.
  - Never pipe `xrt-smi`, a `test.exe` or `make run`.
  - A device run is a `make ... all` whose log has no `==>` line, then the `test.exe` command that `make -n ... run`
    prints, run directly in the build dir.
- **Pre-device gate** for every arm that sets `span-groups`: `net_check.py` (under `PIN=adapt`), `deliver.py`,
  `wormhole.py` and `reach.py`.
- **Toolchain:** install with `ninja -C build install > $TMPDIR/g_ninja_<task>.log 2>&1`. A build must postdate
  `install/bin/aie-opt` and `aiecc`. Keep the pre-change binaries as `$TMPDIR/aie-opt.gbase` and `aiecc.gbase`.
- **Lit:**
  - one test: `lit -v build/test/<dir>/<file>.mlir`;
  - the suite: `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
    build/test/dialect/AIEX build/test/aiecc`, whose baseline is recorded in Task 0.
- **Tools suite:** `cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=..
  XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`. Rebuild its fixtures first with the recipe in
  the rung 19 README, "Correctness instruments in `tools/`".
- **Before every commit:** `pre-commit run --hook-stage pre-push --files <changed files>` must pass (clang-format,
  black and the rest). Commits do not run these hooks by themselves.
- **Housekeeping:**
  - commits: subject line only, no trailers;
  - scratch under the workspace `tmp/` (`$TMPDIR`);
  - source `<workspace>/tmp/env.sh` in every shell.

## Review Focus

- **A group string whose columns have cores the build does not control.** A column with no real core contributes no
  member (spec §3). Pinned by Task 3's lit test, where a group includes an empty column.
- **The unset path drifting through the refactor** (emission order, the stamp loop, the pick scope). Pinned by Task 3
  Step 5's corpus run and Task 6's G0 binary diff over every existing `span`/`column` arm.
- **The raised penalty leaking into builds without groups, or into non-control routing.** Pinned by Task 4's lit test,
  which runs unset `span` and expects the unchanged row-2 route, and by Task 6's G0.
- **The net check false-reding on a folded spare** (a spare matched by a masked rule wider than exact). Pinned by Task
  2's unit test on a synthetic masked rule.
- **The stale-ELF defect reappearing for a knob the stamp misses.** Pinned by Task 1's per-knob rebuild test and the
  G5 table.

---

### Task 0: baselines

**Files:** none.

- [ ] **Step 1:** Record the toolchain and the lit baseline.

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
cp install/bin/aie-opt $TMPDIR/aie-opt.gbase && cp install/bin/aiecc $TMPDIR/aiecc.gbase
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc \
  > $TMPDIR/g_lit_base.log 2>&1; tail -n 6 $TMPDIR/g_lit_base.log
```

Expected: record the counts in the ledger as the suite baseline. Phase B1's four dirs were 288 = 287 PASS + 1 XFAIL,
and `build/test/aiecc` adds its own.

- [ ] **Step 2:** The G0 baseline builds already exist from Phase B1 (`b1_*` in rungs 17 and 19, built by
  `750e1fb9d`'s toolchain). Confirm `install/bin/aie-opt` still equals the binary that built them. The B1 review
  fixes (`8e6b8c4f7`) were comment-only and shown identical by a rebuilt arm. The G0 reference is `b1_*`.

```bash
ls -l --time-style=+%F_%T install/bin/aie-opt programming_examples/reconfiguration/17-whole-array-matmul/b1_r17_c8_span_ps1/*.elf
```

### Task 1: per-ELF compile-flags stamp (spec §6, G5)

**Files:**
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/Makefile` (the ELF rule; add `SPAN_SRC_COL`)
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/Makefile` (the ELF rule; `r19_args` gains
  `SPAN_SRC_COL`)
- Create: `programming_examples/reconfiguration/common/test_flagstamp.sh`

**Interfaces:**
- Produces: each ELF depends on `$(BUILDDIR)/.aiecc_<elf basename>`, a stamp holding exactly the aiecc flag string for
  that ELF, rewritten only when the string changes. Rung 17 gains `SPAN_SRC_COL ?= -1`
  (`--ctrlpkt-span-src-col=` when not -1). Task 5 adds `SPAN_GROUPS` to the same flag strings.

- [ ] **Step 1: Write the failing test.** `common/test_flagstamp.sh <rung dir> <builddir> "<base flags>" <KNOB=value>`
  runs `make -n` twice against a copy of an existing build dir. It asserts that the same flags produce no `==> aiecc`
  line, and that the changed knob produces one.

```bash
#!/bin/bash
# Stale-ELF check: a copy of an existing build dir must plan no aiecc step for its own flags, and must plan one
# when only <knob> changes. Usage: test_flagstamp.sh <rung dir> <builddir> "<base flags>" <KNOB=value>
set -u
cd "$1" || exit 2
src=$2 base=$3 knob=$4 tmp=zz_flagstamp_$$
rm -rf $tmp && cp -a "$src" $tmp
same=$(make -n BUILDDIR=$tmp $base all 2>/dev/null | grep -c '==>  aiecc')
changed=$(make -n BUILDDIR=$tmp $base $knob all 2>/dev/null | grep -c '==>  aiecc')
rm -rf $tmp
echo "same=$same changed=$changed"
[ "$same" = 0 ] && [ "$changed" -ge 1 ]
```

- [ ] **Step 2: Run it and watch it fail** on rung 17 `CTRL_MCAST`:

```bash
R=programming_examples/reconfiguration; bash $R/common/test_flagstamp.sh $R/17-whole-array-matmul b1_r17_c2_span_ps1 \
  "COLS=2 CTRL_MCAST=span PARALLEL_SHIMS=1" CTRL_MCAST=column > $TMPDIR/g_t1_red.log 2>&1; echo rc=$?; cat $TMPDIR/g_t1_red.log
```

Expected: `rc=1`, `same=0 changed=0`. This is the measured defect. If `same` is not 0, the copied dir is itself stale
(a `.genflags` or kernel-stamp rebuild): run `make ... all` in the source dir first and retry, and ledger it.

- [ ] **Step 3: Implement.** In each rung Makefile, next to the `.genflags` rule, add a per-ELF stamp keyed on the
  exact aiecc flags that ELF is built with. Rung 17's flags are `$(aiecc_flags) $(overlay_sel)`; rung 19's are
  `$(aiecc_flags) $(overlay_sel)` too. Make the ELF depend on it:

```make
# The ELF's aiecc flags, rewritten only when they change (cmp guard), so a
# compile-only knob (CTRL_MCAST, PIN, AUTOPKT, SPAN_SRC_COL, SPAN_GROUPS) that is
# not in the ELF name still rebuilds it. One stamp per ELF name, so toggling
# between names in one BUILDDIR rebuilds neither.
elf_flags := $(strip $(aiecc_flags) $(overlay_sel))
.PHONY: force-aiecc-flags
force-aiecc-flags:
$(BUILDDIR)/.aiecc_$(basename $(overlay_elf)): force-aiecc-flags
	@mkdir -p $(BUILDDIR)
	@printf '%s\n' '$(elf_flags)' | cmp -s - $@ 2>/dev/null || \
	  printf '%s\n' '$(elf_flags)' > $@

$(BUILDDIR)/$(overlay_elf): $(CONFIG_DESIGNS) $(BUILDDIR)/.aiecc_$(basename $(overlay_elf)) ...
```

Keep each rule's existing prerequisites (rung 17: `$(BUILDDIR)/$(KSTAMP)`). Rung 17: add

```make
SPAN_SRC_COL ?= -1
ifneq ($(SPAN_SRC_COL),-1)
aiecc_flags += --ctrlpkt-span-src-col=$(SPAN_SRC_COL)
endif
```

after the `CTRL_MCAST`/`PIN` block. Rung 19: append `SPAN_SRC_COL=$(SPAN_SRC_COL)` to `r19_args`.

- [ ] **Step 4: The stamp now exists in no existing build dir, so the first `make all` on any old dir rebuilds once.**
  That is expected, and it makes a new dir the fair test. Build one fresh rung 17 dir and one fresh rung 19 dir, then
  run the test per knob:

```bash
R=programming_examples/reconfiguration
(cd $R/17-whole-array-matmul && make BUILDDIR=g1_r17 COLS=2 CTRL_MCAST=span all > $TMPDIR/g_t1_b17.log 2>&1)
(cd $R/19-ctrl-multicast-bench && make BUILDDIR=g1_r19 COLS=2 FANOUT=2 NUM=2 CTRL_MCAST=span all > $TMPDIR/g_t1_b19.log 2>&1)
for k in CTRL_MCAST=column PIN=blind AUTOPKT=0 SPAN_SRC_COL=1; do
  bash $R/common/test_flagstamp.sh $R/17-whole-array-matmul g1_r17 "COLS=2 CTRL_MCAST=span" $k; echo "r17 $k rc=$?"; done \
  > $TMPDIR/g_t1_green.log 2>&1
bash $R/common/test_flagstamp.sh $R/19-ctrl-multicast-bench g1_r19 "COLS=2 FANOUT=2 NUM=2 CTRL_MCAST=span" SPAN_SRC_COL=1 \
  >> $TMPDIR/g_t1_green.log 2>&1; echo "r19 SPAN_SRC_COL rc=$?" >> $TMPDIR/g_t1_green.log; cat $TMPDIR/g_t1_green.log
```

Expected: every line `same=0 changed=1` with rc 0.

- [ ] **Step 5: The artifact changes, and toggling ELF names rebuilds neither** (G5). Real builds, not `-n`:
  - In a copy of `g1_r17`, run `make ... CTRL_MCAST=column all` and check that the stamps changed (`grep -c
    ctrl_pkt_mcast_group` on its `input_physical.mlir` goes from >0 to 0).
  - In `g1_r19`, run `make ... CTRL_MCAST=off all` (a different ELF name) and then the original flags again. The second
    run must print no `==>` line.
  - Record both outcomes in the ledger. `SPAN_GROUPS` joins the G5 table in Task 5.

- [ ] **Step 6: Commit.**

```bash
git add programming_examples/reconfiguration/{17-whole-array-matmul,19-ctrl-multicast-bench}/Makefile programming_examples/reconfiguration/common/test_flagstamp.sh
git commit -m "reconfig: rungs 17 and 19 -- a per-ELF aiecc-flags stamp rebuilds on compile-only knobs; rung 17 takes SPAN_SRC_COL"
```

### Task 2: the net check (spec §4)

**Files:**
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/net_check.py`
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (class `NetCheck`)

**Interfaces:**
- Consumes: `sbx_model.Device(text, device_name)`, `.walk_all(col, dma_ch, pid) -> (tiles, hops, problems)`, where
  `hops` are `(col, row, slave bundle, channel, amsel)` tuples; and `sbx_model.allocs(prj)`.
- Produces: `python3 net_check.py <prj>`, which prints one line per (device, group) and ends with `PASS` or `FAIL (<n>
  problems)`, exit 0/1. Also `groups(prj) -> [(spare, lo, hi)]`, used by Task 7.

- [ ] **Step 1: Write the failing tests** (class `NetCheck` in `test_tools.py`):

```python
class NetCheck(unittest.TestCase):
    def test_four_column_span_leaves_the_shim_row(self):
        # measured: rung 17 COLS=4 span turns East at rows 3 and 4
        prj = r17c("b1_r17_c4_span_ps1")
        rc, out = run("net_check.py", prj)
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"EW-ABOVE-SHIM .*row [34]")

    def test_eight_column_span_is_on_the_shim_row(self):
        prj = r17c("b1_r17_c8_span_ps1")
        rc, out = run("net_check.py", prj)
        self.assertEqual(rc, 0, out)

    def test_hop_outside_range_is_red(self):
        # the 8-column net checked against a narrowed range: a hop past column 3
        prj = r17c("b1_r17_c8_span_ps1")
        r = subprocess.run(["python3", f"{HERE}/net_check.py", prj, "--range", "0-3"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("OUT-OF-RANGE", r.stdout)
```

`r17c(name)` returns the single `.prj` under `$XCOL_R17/<name>`, with the same shape as `fixture()`. Add it beside
`r17()`.

- [ ] **Step 2: Run them and watch them fail** (`No such file` for `net_check.py`).

```bash
cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools
XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools.NetCheck -v > $TMPDIR/g_t2_red.log 2>&1; tail -n 8 $TMPDIR/g_t2_red.log
```

- [ ] **Step 3: Implement `net_check.py`:**
  - Groups come from the member tiles' `ctrl_pkt_mcast_group` stamps in `input_physical.mlir`. The member columns give
    `lo`/`hi`. If the device carries `ctrl_pkt_span_groups`, parse it and take each group's range from it. Without the
    attribute (unset `span`), infer one group per spare, spanning its members' lowest to highest column.
  - `--range a-b` overrides the range (test hook; one group only).
  - For each spare, the source is the shim alloc whose `pkt_id` equals the spare. Find it in `sbx_model.allocs(prj)` by
    scanning the `aie.shim_dma_allocation ... pkt_id = <spare>` lines.
  - For every `aie.device` in the file, `Device(text, name).walk_all(col, ch, spare)`. For each hop `(c, r, bundle, ch,
    am)`:
    - `bundle in ("East", "West") and r > 0` gives `EW-ABOVE-SHIM device @<name> spare <s> at (c,r) row <r>`;
    - `not lo <= c <= hi` gives `OUT-OF-RANGE device @<name> spare <s> at (c,r)`.

    The walk follows masked rules because `sbx_model` matches `pid & mask == value`.
  - Walk problems (`UNMATCHED` and the like) are reported as problems too.
  - End with `<prj>: PASS` or `<prj>: FAIL (<n> problems)`, exit 0/1, like `deliver.py`.

- [ ] **Step 4: Unit test for a folded spare.** Add to `NetCheck` a test that plants, via `Planted(prj, device_edit(...),
  target="input_physical.mlir")` on `b1_r17_c8_span_ps1`, a rewrite of one core-row rule for the spare from exact
  (`aie.rule(31, 23, ...)`) to a wider cube that still matches it (`aie.rule(28, 20, ...)`). Expect rc 0 (the walk
  still follows it and stays in range and on the shim row). A second plant retargets one row-2 switchbox's multicast
  amsel to an East master. Expect `EW-ABOVE-SHIM`. Take the exact rule and amsel lines from the file. The plant edits
  text, so read the switchbox first and ledger the lines used.

- [ ] **Step 5: Run the class and the whole suite.** Expected: all `NetCheck` tests pass and the suite is OK.

- [ ] **Step 6: Commit.**

```bash
git add programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/{net_check.py,test_tools.py}
git commit -m "reconfig: rung 19 tools -- net_check flags multicast hops above the shim row or outside the group"
```

### Task 3: `span-groups` in the overlay pass: parse, validate, group, stamp, record

**Files:**
- Modify: `include/aie/Dialect/AIE/Transforms/AIEPasses.td` (`AIEGenerateColumnControlOverlay` options, beside
  `clSpanSrcCol`, about line 625)
- Modify: `include/aie/Dialect/AIE/IR/AIEDialect.h` (`kCtrlPktSpanGroupsAttr = "ctrl_pkt_span_groups"`, beside
  `kCtrlPktMcastSrcColAttr`)
- Modify: `lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp`:
  - the option checks (about 232-250);
  - `spanSrcCol`/`spanMembers` (196-197, 336-352);
  - the source-leg append (600-607);
  - `groupControlTiles` (818-877);
  - the stamp loop (1110-1126);
  - the overlay-device attributes (about 446-476).
- Create: `test/dialect/AIE/column_control_overlay_span_groups.mlir`,
  `test/dialect/AIE/column_control_overlay_span_groups_errors.mlir`

**Interfaces:**
- Consumes: none from earlier tasks.
- Produces:
  - pass option `span-groups` (`std::string`, default `""`);
  - device attribute `ctrl_pkt_span_groups` (StringAttr, canonical form) on every participating device and on
    `@ctrl_pkt_overlay`, only when the option is set.

  Task 4 reads the attribute on `@ctrl_pkt_overlay`.

Internal model: `struct SpanGroup { int src; std::set<int> cols; }` and `SmallVector<SpanGroup> spanGroups`, plus
`DenseMap<int, int> spanGroupOfCol` from member column to group index.
- Unset option under `span`: exactly one group, `{src = spanSrcCol as today, cols = every core column}`.
- Set: `{src = a, cols = [a..b]}` per group.
- `spanMembers` stays as today's set: every member core whose column differs from its group's `src`.

- [ ] **Step 1: Write the error tests.** In `column_control_overlay_span_groups_errors.mlir`, one `// RUN: not aie-opt
  %s -split-input-file -verify-diagnostics` style block per rejection (spec §3). Use one 4-column input with cores at
  rows 2-3 of columns 0-3, and one where column 3 has one core. Each case uses `-aie-generate-column-control-overlay=
  "route-shim-to-tile-ctrl=true multicast=span span-groups=<s>"` and a CHECK on the message:
  - `0-3/2-3`: `span-groups: groups overlap at column 2`;
  - `3-1`: `span-groups: range 3-1 is reversed`;
  - `0-9`: `span-groups: column 9 is not a column of the device`;
  - `0-x`: `span-groups: malformed group '0-x'`;
  - `3` on the one-core column: `span-groups: group 3 has 1 real core; omit column 3 for per-tile delivery`;
  - `multicast=column span-groups=0-1`: `span-groups requires multicast=span`;
  - `span-src-col=1 span-groups=0-1`: `span-groups and span-src-col are exclusive`.

  Each message includes the canonical group string: prefix `aie-generate-column-control-overlay: span-groups
  '<canonical>': `.

- [ ] **Step 2: Write the behaviour test** `column_control_overlay_span_groups.mlir`. The input has cores at rows 2
  and 3 of columns 0-3, plus column 4 with no core. Four RUN lines, each piped to FileCheck:
  - `span-groups=0-1/2-3` (prefix `TWO`). The two groups get distinct spares: 23 for group 0-1 (first, lowest `a`),
    then 22.
    - Tiles in columns 0-1 carry `ctrl_pkt_mcast_group = 23` and `ctrl_pkt_mcast_src_col = 0`.
    - Tiles in columns 2-3 carry `= 22` and `src_col = 2`.
    - The device carries `ctrl_pkt_span_groups = "0-1/2-3"`.
    - `aie.packet_flow(23)` has a DMA source at `shim_noc_tile_0_0` and TileControl dests exactly the four cores of
      columns 0-1; `aie.packet_flow(22)` the same at `shim_noc_tile_2_0` for columns 2-3.
    - Confirm 23 and 22 by hand with the Phase B1 rule: each group's leg cluster has bit 3 set throughout, so the
      highest free id with bit 3 clear wins, and 23 is taken first.
  - `span-groups=2-3` (prefix `ONE`). Columns 0-1 have no stamps (per-tile), and columns 2-3 are one group.
  - `span-groups=0-4` (prefix `EMPTY`). Column 4 contributes no member. The group is columns 0-3's cores, and the
    attribute reads `0-4`.
  - `span-groups=3/2/0-1`, unsorted (prefix `CANON`). It is legal: columns 2 and 3 each hold two cores, so each
    single-column group has two members. The attribute canonicalizes to `"0-1/2/3"`.

- [ ] **Step 3: Run both and watch them fail** (`Cannot find option named 'span-groups'`).

```bash
ninja -C build install > $TMPDIR/g_ninja_t3a.log 2>&1
lit -v build/test/dialect/AIE/column_control_overlay_span_groups.mlir build/test/dialect/AIE/column_control_overlay_span_groups_errors.mlir > $TMPDIR/g_t3_red.log 2>&1; grep -E "^(PASS|FAIL)" $TMPDIR/g_t3_red.log
```

- [ ] **Step 4: Implement:**
  - **Option.** Add `Option<"clSpanGroups", "span-groups", "std::string", /*default=*/"\"\"", "multicast=span: '/'-
    separated contiguous column ranges a-b (or a single column a), each one multicast group sourced from its lowest
    column's shim. Unset: one group of every core column.">`.
  - **Parse and validate** after the existing option checks, in the order of Step 1's messages. Count real cores per
    group from `moduleCoreTiles`. Canonicalize: sort by `a`; write a single column as `a`.
  - **Groups.** Replace the scalar setup at 336-352. Build `spanGroups` as described under "Internal model", set
    `spanMembers`, and build `spanGroupOfCol`. Keep `spanSrcCol` meaning "some group is sourced here" only where it is
    read as a test. Replace each use:
    - 604 (append members to the source leg): `for (auto &g : spanGroups) if (col == g.src) append every
      moduleCoreTiles entry whose column is in g.cols and differs from g.src`, in `moduleCoreTiles` order (as today).
    - 827 (`spanSource`): true when the leg's column is some group's `src`.
    - The fold (846-852): a real core joins `computeGroup` only if its column is in the leg's group's `cols`. Real cores
      on the source leg that belong to no group, or to another group, go to identity groups. With the source fixed at
      `a` this cannot happen, but it must not merge silently (spec §3).
    - 1123-1125 (stamp): `ctrl_pkt_mcast_src_col` = the group's `src`, looked up through `spanGroupOfCol` from the
      member's column. Every member is stamped, as today.
  - **Attribute.** When the option is set, set `ctrl_pkt_span_groups` (canonical StringAttr) on every participating
    device and on the standalone overlay device where the pass sets its other attributes.
  - **Unset path.** One group, same append order, same fold, same stamp value (today's `spanSrcCol`), no attribute. This
    is what makes it byte-identical.

- [ ] **Step 5: Run the two tests, then the lit suite and the multicast corpus.**

```bash
ninja -C build install > $TMPDIR/g_ninja_t3.log 2>&1; echo rc=$?
lit -v build/test/dialect/AIE/column_control_overlay_span_groups*.mlir > $TMPDIR/g_t3_green.log 2>&1; grep -E "^(PASS|FAIL)" $TMPDIR/g_t3_green.log
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc > $TMPDIR/g_t3_suite.log 2>&1; tail -n 6 $TMPDIR/g_t3_suite.log
python3 programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/router_diff.py $TMPDIR/aie-opt.gbase install/bin/aie-opt > $TMPDIR/g_t3_rdiff.log 2>&1; tail -n 3 $TMPDIR/g_t3_rdiff.log
```

Expected: both new tests PASS. The suite is Task 0's baseline plus 2, with the same XFAIL. `router_diff.py` reports 0
files differ (the corpus runs with the option unset).

- [ ] **Step 6: Commit.**

```bash
git add include/aie/Dialect/AIE/Transforms/AIEPasses.td include/aie/Dialect/AIE/IR/AIEDialect.h lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp test/dialect/AIE/column_control_overlay_span_groups*.mlir
git commit -m "overlay: span-groups -- contiguous column-range multicast groups, each sourced at its lowest column"
```

### Task 4: the shim-row constraint in the adaptive capture (spec §4)

**Files:**
- Modify: `include/aie/Dialect/AIE/Transforms/AIEPathFinder.h` (`seedColumnLocalControl` gains an above-shim penalty
  argument, about lines 242 and 271)
- Modify: `lib/Dialect/AIE/Transforms/AIEPathFinder.cpp` (the seeding at about 70-78, the definition at about 553-560)
- Create: `test/dialect/AIE/pin_control_overlay_span_groups_shim_row.mlir`

**Interfaces:**
- Consumes: the `ctrl_pkt_span_groups` attribute on `@ctrl_pkt_overlay` (Task 3).
- Produces: `void seedColumnLocalControl(double penalty, double abovePenalty)`. East/West destinations of a switchbox
  whose `srcCoords.row > 0` get `abovePenalty`, and those at row 0 get `penalty`. Called with `abovePenalty ==
  penalty` when the attribute is absent, which is today's behaviour.

- [ ] **Step 1: Write the test.** Input: one device with cores at (0,2), (1,2), (2,2), (3,2), and nothing else. This
  is the planning probe `tmp/planprobe/r4.mlir`: unconstrained it routes the spare along row 2, East at (0,2), (1,2)
  and (2,2). Two RUN lines, both `-aie-generate-column-control-overlay="route-shim-to-tile-ctrl=true
  emit-standalone-overlay=true multicast=span <opt>" | aie-opt -aie-pin-control-overlay="mode=adapt" |
  aie-opt --aie-create-pathfinder-flows`:
  - Prefix `FREE`, `<opt>` empty. Today's route stays; this is the positive control that the constraint is not applied
    unset. CHECK in `@ctrl_pkt_overlay`: `aie.switchbox(%tile_1_2)` has a `West` slave `aie.packet_rules` block.
  - Prefix `SHIM`, `<opt>` = `span-groups=0-3`. CHECK in `@ctrl_pkt_overlay`: none of `tile_{0,1,2}_2` has an East
    `aie.masterset` carrying `is_ctrl_pkt_overlay`, and `tile_{1,2,3}_2` have no West slave rules. The shim row carries
    them instead: `shim_noc_tile_1_0` has a West slave rules block.

  Write the SHIM checks as `// SHIM-LABEL: aie.switchbox(%tile_1_2)` followed by `// SHIM-NOT: aie.packet_rules(West`
  up to the next label. Take the switchbox order from the RED run's output (Step 2) and ledger it.

- [ ] **Step 2: Run it and watch SHIM fail** (the route is still on row 2) while FREE passes.

- [ ] **Step 3: Implement:**
  - In `runAnalysis`, inside `if (baseline)`: `double above = device->hasAttr(kCtrlPktSpanGroupsAttr) ?
    kShimRowOnlyPenalty : kControlCrossColumnPenalty;` then `pathfinder->seedColumnLocalControl(
    kControlCrossColumnPenalty, above);`.
  - Add `static constexpr double kShimRowOnlyPenalty = 1.0e9;`, with a comment. It is finite (INF is reserved for
    priority edges), and far above the row-0 East/West penalty (1e6) plus any data-avoid detour, so a cross-column leg
    costs least on the shim row. It is soft, which is why `net_check.py` gates.
  - Update the base-class virtual and the override signatures and the comment at 36-41.
  - This `runAnalysis` also runs for the config devices in the pin pass's data pass (`skipControlFlows=true`,
    `baseline` null), so it is untouched there.

- [ ] **Step 4: Run the test, then the lit suite and `router_diff.py`.** Expected: FREE and SHIM PASS; the suite is at
  Task 3's count plus 1; `router_diff.py` reports 0 differ (no corpus input sets `span-groups`).

- [ ] **Step 5: Commit.**

```bash
git add include/aie/Dialect/AIE/Transforms/AIEPathFinder.h lib/Dialect/AIE/Transforms/AIEPathFinder.cpp test/dialect/AIE/pin_control_overlay_span_groups_shim_row.mlir
git commit -m "pathfinder: with span-groups, the adaptive capture keeps cross-column control legs on the shim row"
```

### Task 5: aiecc option and rung knobs

**Files:**
- Modify: `tools/aiecc/CommandLineOptions.h` (beside `ctrlpktSpanSrcCol`, about line 209)
- Modify: `tools/aiecc/aiecc.cpp` (the capture at about 1072, the checks at about 2368)
- Modify: `tools/aiecc/IRTransforms.h` (`getInputWithAddressesPipeline`, about 776-862)
- Modify: both rung Makefiles (`SPAN_GROUPS`)
- Create: `test/aiecc/reconfig_span_groups_guard.mlir`

**Interfaces:**
- Consumes: pass option `span-groups` (Task 3).
- Produces: `--ctrlpkt-span-groups=<s>` (a `cl::opt<std::string>`, default empty) and the rung knob `SPAN_GROUPS`
  (empty by default). Both reach the Task 1 stamp.

- [ ] **Step 1: Write the driver test** (spec G2, driver half):

```mlir
// RUN: not aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=column --ctrlpkt-span-groups=0-1 %s 2>&1 | FileCheck %s --check-prefix=MODE
// MODE: --ctrlpkt-span-groups requires --ctrlpkt-multicast=span
// RUN: not aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=span --ctrlpkt-span-src-col=1 --ctrlpkt-span-groups=0-1 %s 2>&1 | FileCheck %s --check-prefix=EXCL
// EXCL: --ctrlpkt-span-groups and --ctrlpkt-span-src-col are exclusive
// RUN: not aiecc --get-full-elf --reconfig-method=write32 --ctrlpkt-multicast=span --ctrlpkt-span-groups=0-1 %s 2>&1 | FileCheck %s --check-prefix=METHOD
// METHOD: requires --reconfig-method=ctrlpkt
```

Use the same minimal module as `reconfig_pinned_overlay_guard.mlir`.

- [ ] **Step 2: Run it and watch it fail** (unknown option).

- [ ] **Step 3: Implement.**
  - The option.
  - The two checks, next to the `span-src-col` check.
  - A new trailing parameter `llvm::StringRef ctrlpktSpanGroups = ""` on `getInputWithAddressesPipeline`. The pipeline
    string is built as today, and ` span-groups=<s>` is appended inside the braces only when the value is non-empty.
    The unset string must stay byte-identical.
  - The rung knobs:
    - rung 17: `SPAN_GROUPS ?=`, then `ifneq ($(SPAN_GROUPS),)` gives `aiecc_flags += --ctrlpkt-span-groups=$(SPAN_GROUPS)`;
    - rung 19: the same, appended to `overlay_sel` like `SPAN_SRC_COL`, and `SPAN_GROUPS=$(SPAN_GROUPS)` joins
      `r19_args`.

- [ ] **Step 4: Run the driver test, the lit suite, and the G5 row for `SPAN_GROUPS`.** For G5:
  `test_flagstamp.sh` on `g1_r17` with `SPAN_GROUPS=0-1`, and on `g1_r19` with `SPAN_GROUPS=0-1`. Expected `same=0
  changed=1` for both.

- [ ] **Step 5: Commit.**

```bash
git add tools/aiecc/{CommandLineOptions.h,aiecc.cpp,IRTransforms.h} test/aiecc/reconfig_span_groups_guard.mlir programming_examples/reconfiguration/{17-whole-array-matmul,19-ctrl-multicast-bench}/Makefile
git commit -m "aiecc: --ctrlpkt-span-groups; rungs 17 and 19 take SPAN_GROUPS"
```

### Task 6: G0 and G1, binary identity

**Files:** none modified; results go in Task 9.

**Interfaces:**
- Consumes: Phase B1's `b1_*` builds and regression list `$TMPDIR/b1_regress.txt`, and Tasks 1-5's toolchain.
- Produces: `$TMPDIR/g_t6_table.txt`, one line per arm: `<name> identical|changed <cause>`.

- [ ] **Step 1: G0.** Rebuild every `span` and `column` arm of `$TMPDIR/b1_regress.txt` (52 arms; leave out the two
  `xroute` lines) into `g0_<name>` with the new toolchain. Use the Phase B1 Task 2 Step 2 command with `g0_` for `b0_`.
  Run `artifact_diff.py b1_<name> g0_<name>` on each. Expected: 52 `identical`. Any `changed` is a finding: trace it
  through the pinned routes (Global Constraints) before continuing.
- [ ] **Step 2: G1, width 1.** Rung 17 `COLS=8 CTRL_MCAST=span SPAN_GROUPS=0/1/2/3/4/5/6/7`, both schedules, into
  `g1w1_ps<S>`. Diff against `b1_r17_c8_column_ps<S>`. Expected: identical. A diff in the stamps only cannot show in
  the `.bin` files. Anything else is traced.
- [ ] **Step 3: G1, width 8.** Rung 17 `COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-7`, both schedules, into `g1w8_ps<S>`.
  Diff against `b1_r17_c8_span_ps<S>`. Expected: identical.
- [ ] **Step 4: Write the table.**

### Task 7: offline gates for the new arms (G3a, G3, G4)

**Files:** none modified.

**Interfaces:**
- Consumes: `net_check.py` (Task 2), the toolchain.
- Produces: `$TMPDIR/g_t7_table.txt` and the device run list `$TMPDIR/g_devrun.txt`, as `<rung> <name> <make flags>`,
  serial arms first.

The arms (rung 17, `PIN=adapt`, both schedules each):
- `g3a_ps<S>`: `COLS=4 CTRL_MCAST=span SPAN_GROUPS=0-3`;
- `g3_ps<S>`: `COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-3/4-7`;
- `g4_ps<S>`: `COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-3`.

- [ ] **Step 1: G3a red side.** `net_check.py` on `b1_r17_c4_span_ps{0,1}` (unconstrained). Expected: FAIL,
  `EW-ABOVE-SHIM` at rows 3 and 4. This is the check's red proof.
- [ ] **Step 2: Build the six arms.** Expected: all build. A rule overflow (`exceed the 4-slot limit`) is a result:
  record the port and move the arm to Task 8's "not run", listed as a step 2 gate design (spec G3, G3a). Do not work
  around it.
- [ ] **Step 3: Gate each built arm:**
  - `net_check.py` (expected PASS);
  - `deliver.py`, `wormhole.py` (SAFE) and `reach.py`;
  - the spares and source shims per group (G3: two spares, two sources);
  - `net_stats.py --all` for the maximum rules per device, checked against the predictions: G3a source port (0,0)
    South:3 stays 4 in `sequence_config`; G3 shim (4,0) source port goes 3 to 4.

  Record each prediction as met or missed.
- [ ] **Step 4: Write the table and the run list** (serial first, then G3a, G4, G3).

### Task 8: device runs

**Files:** none modified.

**Interfaces:**
- Consumes: `$TMPDIR/g_devrun.txt`; Phase B1's runner `$TMPDIR/b1_run1.sh`, called with `PFX=<dir prefix>`, and its
  batch driver `$TMPDIR/b1_batch.sh` with the one-re-run rule.
- Produces: `$TMPDIR/g_t8_table.txt`.

- [ ] **Step 1:** Adapt `b1_batch.sh` to read `$TMPDIR/g_devrun.txt` and the `g_` build dirs, keeping its logic
  otherwise unchanged. Check the extracted `test.exe` command for one arm with `make -n` first.
- [ ] **Step 2:** `xrt-smi validate > $TMPDIR/g_t8_validate_pre.log 2>&1`; confirm 3 PASS.
- [ ] **Step 3:** Run the serial arms. Expected each: rc 0, `0 timeouts`, `result=PASS`.
- [ ] **Step 4:** Validate; then run the shim-parallel arms (SAFE only).
- [ ] **Step 5:** `xrt-smi validate > $TMPDIR/g_t8_validate_post.log 2>&1`; write the table.

### Task 9: records

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`: a section "Multicast groups"
  covering:
  - the interface and its rejections;
  - `net_check.py` in the tools list;
  - the G0/G1 table;
  - the G3a/G3/G4 offline and device tables with the predictions met or missed;
  - the measurements the spec marks "to be recorded" here: the `/`/`-` option parse, and the 96/96 source stamps.
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/README.md`:
  - the group arms;
  - the measured nets (`COLS=2` over the top at row 5, `COLS=4` rows 3 and 4 after one shim-row hop, `COLS=8` on the
    shim row);
  - the stale-ELF measurement and the stamp fix;
  - `SPAN_SRC_COL`/`SPAN_GROUPS` in the knob list;
  - the stale line saying data holds the shim-row channels (about line 251), corrected to the measured state.
- Modify: `programming_examples/reconfiguration/docs/xcol-multicast-groups-spec.md`: a status line per falsifier (met,
  missed or not run).
- Vault (workspace worktree):
  - `3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md`: a dated Progress entry;
  - `1-maps/ctrl-pkt/ctrl-pkt.md`: the Latest line and the Current-state ranking.

- [ ] **Step 1:** Write the sections from the Task 6, 7 and 8 tables. Label latency as a smoke figure.
- [ ] **Step 2:** Commit mlir-aie:

```bash
git add programming_examples/reconfiguration/{19-ctrl-multicast-bench,17-whole-array-matmul}/README.md programming_examples/reconfiguration/docs/xcol-multicast-groups-spec.md
git commit -m "reconfig: multicast groups -- results, device runs and the falsifier status"
```

- [ ] **Step 3: Vault.** Commit, merge `main` into the branch, run `catalog-check`, then `vault-land obsidian
  ctrl-pkt-reconf-bcast-0`.
