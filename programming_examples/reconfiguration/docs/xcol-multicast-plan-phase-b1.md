# Cross-column multicast Phase B1: cube-aware spare, and the step 2 gate: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the multicast spare id stops splitting column id clusters (spec step 3a), which is measured first to be
the cause of the recurring fourth rule. Every build it changes then passes on device. Last, the plan measures
whether spec step 2 (the class split) is still needed and records which Phase B plan comes next.

**Why this order.** The spec (§3) evaluates 2b after 3a, and F2b expects "rung 17 split fits after 3a". The
measured failures point at the spare:
- Rung 17 `COLS=4 span` adapt overflows at shim (0,0) DMA:0 with `(4 + 1)`. The rules there are the column-0 trunk
  in two cubes (m31/v29, m26/v26), the shim's own id, the spare 28, and the auto-packetized data leg.
- Spare 28 sits inside column 0's controller-id cluster {26, 27, 29, 30, 31} (`AIETargetModel.cpp:102`). The trunk
  class therefore cannot use the one cube 24-31, so it needs two.
- The same spare-inside-cluster pattern is the fourth rule on the hottest ports of the 4-column blind `span` and
  the 2-column `span`.

A spare outside the cluster may bring the failing port to 4. That is a hypothesis, so Task 2 tests it before any
product code changes. If no spare fits, 3a cannot remedy the failure: Tasks 3-5 are skipped, and Task 6 records
that step 2 (or step 6, under the spec's branch rule) comes next.

**Scope.** This plan covers only what the step 2 gate depends on. Out of scope, and planned after Task 6's
measurement:
- steps 2a/2b (class split);
- 3b (spare reuse per column);
- step 4 (group search, which needs the multi-group interface);
- step 6 (the second shim DMA channel), with the pinned-route replay per-leg accounting fix it needs.

**Decision (the user's, before execution).** The picker as specified moves the spare in almost every multicast
build, which F3 ("byte-identity where global spares fit") does not allow. The options:
- **A. Re-pick everywhere** (this plan as written). About 50 arms change and are all re-run on device. F3's
  byte-identity clause is amended to the measured state. Every modelled port gains or keeps headroom (for example,
  `tile_0_2` South goes from 4 to 3 rules).
- **B. Fit first.** Keep today's pick unless the build overflows, then re-pick. F3 holds as written, but it needs a
  compile-feedback retry (the overlay pass cannot see overflow), which this plan does not build.
- **C. Re-pick only for cross-column groups** (`span`, `array`). Column-mode arms stay identical, and the pick rule
  depends on the mode.

**Decided (user, 2026-09-23): A, re-pick everywhere.** Every changed arm is re-run on device (Task 5), and Task 7
amends F3's byte-identity clause to the measured state.

**Architecture:**
- **Picker:** `pickSpareCtrlPktId` (`lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp:898-925`)
  scores every free candidate id. The score is the total cover size, over the controlled columns, of each column's
  controlled ids with the candidate to avoid. It uses the router's own `computeSubcubeCover`, exposed from
  `AIECreatePathFindFlows.cpp` through `AIEPathFinder.h`. The lowest score wins, and ties go to the highest id.
  **This changes almost every multicast build.** Today's picks (28, and 25 or 24 for later columns in `column`
  mode) are never the cheapest: 28, 25 and 24 score 2, while 23-16 score 1. So about 50 of the 54 regression arms
  are expected to change: every `column`, `span` and `array` arm, but not `xroute`, which has no multicast group.
  Every changed arm is device-run in Task 5 (spec §5: "unless a step states otherwise and reports every diff with
  its cause"). F3's "byte-identity where global spares fit" is not met by this picker. See "Decision" below.
- **Oracle:** first, the delivery oracle's serial schedule (`tools/sbx_model.py`) gains the two checks that Phase A
  left open, so the serial builds this plan changes are judged by a complete oracle.

**Tech Stack:** C++ (MLIR passes), lit/FileCheck, Python 3 (rung 19 tools, unittest), GNU make, aiecc, XRT,
`xrt-smi`.

**Spec:** `programming_examples/reconfiguration/docs/xcol-multicast-spec.md`: §3 steps 2-3 and "Branch"; §5
constraints; §6 F2b, F3.

## Global Constraints

- **Done means a device PASS** (spec §5): every arm whose build changes must pass on device. Offline gates decide
  only whether an arm may run.
- **No regressions** (spec §5): existing modes stay byte-identical unless the step says otherwise, and every
  change is reported with its cause. `artifact_diff.py` defines byte-identical: every `.bin` matches, and the ELF
  matches within the build-noise mask.
- **Device safety** (spec §5):
  - Serial arms run first.
  - A shim-parallel arm runs only if `wormhole.py` is SAFE.
  - `xrt-smi validate` goes to a file before and after every device batch.
  - Never pipe `xrt-smi`, a `test.exe` or `make run`.
  - One arm at a time. Stop at the first failure or hang: there is no reset, and a wedge means a reboot.
- **No build step on the way to the device.** A device run is:
  1. a real `make ... all` whose log has no `==>` line;
  2. the `test.exe` command that `make -n ... run` prints, run directly in the build dir.

  Never `make run`.
- **Toolchain:**
  - `aie-opt`/`aiecc` changes are installed with `ninja -C build install > $TMPDIR/b1_ninja.log 2>&1`.
  - A build must postdate `install/bin/aie-opt` and `aiecc`.
  - Keep the pre-change binary as `$TMPDIR/aie-opt.b1base`.
- **Lit:**
  - one test: `lit -v build/test/<dir>/<file>.mlir`;
  - the suite: `lit -sv build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
    build/test/dialect/AIEX`, whose Phase A baseline was 287 tests, 286 PASS, 1 XFAIL
    (`badswitchbox_dmanoc-vc1902`).
- **Tools suite:**

  ```
  cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && \
    XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools -v
  ```

  Rebuild its fixtures first with the recipe in the rung 19 README, "Correctness instruments in `tools/`".
- **Housekeeping:**
  - Commits: subject line only, no trailers.
  - Scratch goes under the workspace `tmp/` (`$TMPDIR`).
  - Source `<workspace>/tmp/env.sh` in every shell.
  - The probe in Task 2 is throwaway: it is never committed, and it is reverted and proven gone before Task 3.

## Review Focus

- **A new spare aliasing a data or control id on some port.** The picker keeps today's avoid set: every controlled
  tile's id and every `aie.packet_flow` id in the device. The router's false-packet-id-match guard stays the
  backstop. Pinned by Task 3 Step 1 (the avoid set is unchanged, so no candidate is ever an existing id) and by
  Task 4's full regression build.
- **A cheaper-looking spare that is worse on a port the proxy does not model.** The score sees only per-column
  clusters, not every port's real classes. Pinned by Task 4, where every changed arm must build and gate green,
  with its maximum rules per port recorded against its baseline.
- **Byte-identity claimed where the pick changed.** Pinned by Task 4 Step 3: `artifact_diff.py` runs on every arm.
  No arm is assumed identical because its pick "should not" change.
- **A serial build passing the oracle while it waits on a sync that never fires.** Pinned by Task 1's two new
  planted-defect tests.
- **The probe leaking into product behaviour.** Pinned by Task 2 Step 6: the probe is reverted, the tree is clean,
  and a baseline arm rebuilds identical.

---

### Task 1: the serial oracle flags stray syncs and control transfers without a token

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sbx_model.py` (`schedule`, about
  lines 303-400)
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py` (class `SerialSync`)
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/net_stats.py` (a device option, every
  port listed)
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md` ("Correctness instruments in
  `tools/`", the `deliver.py` coverage paragraph)

**Interfaces:**
- Consumes: `sbx_model.schedule(prj, entry) -> (epochs, problems)`.
- Produces: the same signature. `problems` may now also contain `STRAY-SYNC ...` and `NO-TOKEN control transfer
  ...` strings, and `deliver.py` and `wormhole.py` already report every problem string and exit 1.

Two limits remain after Phase A:
- An `npu.sync` whose (column, MM2S channel) has no token-issuing transfer in flight is skipped silently. On
  hardware that sync waits forever.
- A serial control `dma_memcpy_nd` without `issue_token = true` is queued as if it issued a token. On hardware no
  sync could close it.

- [ ] **Step 1: Write the two planted-defect tests** in class `SerialSync`, after
`test_planted_wrong_channel_sync_is_red`:

```python
    def test_planted_stray_sync_is_red(self):
        # A copy of the first config_1 MM2S sync inserted just before it: the
        # copy consumes the transfer, so the original then waits on a channel
        # with nothing in flight -- a sync that would never fire on hardware.
        prj = fixture("span_ser")

        def edit(text):
            i = text.index("aie.runtime_sequence @config_1(")
            m = re.compile(r"\n(\s*aiex\.npu\.sync\([^\n]*)").search(text, i)
            return text[: m.start()] + "\n" + m.group(1) + text[m.start() :]

        with Planted(prj, edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("config_1: STRAY-SYNC", out)

    def test_planted_control_without_token_is_red(self):
        # The first config_1 control memcpy loses issue_token = true: no sync
        # can close it on hardware.
        prj = fixture("span_ser")

        def edit(text):
            i = text.index("aie.runtime_sequence @config_1(")
            j = text.index("issue_token = true", i)
            return text[:j] + "issue_token = false" + text[j + len("issue_token = true") :]

        with Planted(prj, edit) as p:
            rc, out = run("deliver.py", p)
        self.assertEqual(rc, 1, out)
        self.assertIn("config_1: NO-TOKEN control transfer", out)
```

- [ ] **Step 2: Run them and watch them fail.** Rebuild the tools fixtures (see the Global Constraints), then:

```bash
cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools
XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest \
  test_tools.SerialSync.test_planted_stray_sync_is_red test_tools.SerialSync.test_planted_control_without_token_is_red -v \
  > $TMPDIR/b1_t1_red.log 2>&1; tail -20 $TMPDIR/b1_t1_red.log
```

Expected: both FAIL on the `assertEqual(rc, 1, ...)` (rc 0: today's oracle passes both defects). The stray-sync edit
must copy an MM2S sync (its direction operand resolves to 1; the model skips S2MM syncs): if the first sync after
`@config_1(` is S2MM, copy the first MM2S one instead, and ledger the change. If the token edit fails differently, check that the first `issue_token = true` after `@config_1(` belongs to a control memcpy
(the edit targets the first one). If it belongs to a data transfer, edit the next one instead, and ledger the
change.

- [ ] **Step 3: Implement.** In `schedule`, the serial control branch (`elif m.group("meta") and m.group("marg") ==
arg:`), after `tr = (...)`:

```python
            line = seq[m.start() : seq.find("\n", m.start())]
            if "issue_token = true" not in line:
                problems.append(
                    f"NO-TOKEN control transfer @{tr[1]}+{tr[2]} on {tr[0]}: "
                    "no sync can close it"
                )
```

In the sync branch, replace

```python
            for c in range(col, col + ncol):
                q = queues.get((c, chan))
                if q:
                    if q.pop(0) is not None:
                        nctl -= 1
```

with

```python
            for c in range(col, col + ncol):
                q = queues.get((c, chan))
                if q:
                    if q.pop(0) is not None:
                        nctl -= 1
                else:
                    problems.append(
                        f"STRAY-SYNC on (column {c}, MM2S {chan}): no token-issuing "
                        "transfer in flight, so it would wait forever"
                    )
```

Update the docstring's "a sync that matches no in-flight transfer is ignored" to say it is a `STRAY-SYNC`, and add
the `NO-TOKEN` case.

- [ ] **Step 4: Run the two tests, then the whole tools suite.**

```bash
XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools -v > $TMPDIR/b1_t1_suite.log 2>&1; tail -5 $TMPDIR/b1_t1_suite.log
```

Expected: every test OK, including the two new ones and `test_real_serial_syncs_pair`. A real build that now
reports `STRAY-SYNC` means one of two things. Either the model misses a token source, such as a data alloc
missing from `allocs(prj)` or a sync on S2MM (skipped, since only `direction == 1` counts), or a real schedule
defect exists. Find which before changing either the model or the test, and ledger the finding.

- [ ] **Step 5: Re-gate the serial arms already device-verified today**, which proves the new checks do not reject
real builds:
- rung 17 `build_ser_{off,column,span}`, `build_blind_{off,column,span}_ps0`, `build_w_c4_{off,column,spanblind}_ps0`
  and `build_w_c8_{off,column,span}_ps0`;
- rung 19 `build_t6h_src1_ps0` and `build_v_span_c{4,5}f1_ps0`.

For each, run `python3 tools/deliver.py <prj> > $TMPDIR/b1_t1_<dir>.dl 2>&1` from the rung 19 dir. Expected:
`PASS (0 problems)` for all 15.

- [ ] **Step 6: `net_stats.py` reads any device and lists every hot port.** Today it slices from `@ctrl_pkt_overlay`
to the end of the file. That device comes last in `input_physical.mlir`, so it never sees `@sequence_config`, where
the data legs merge and where rung 17's `COLS=4` failure is. It also truncates the port list to six. Change the
top to:

```python
# python3 net_stats.py <input_physical.mlir> <spare id> [--device NAME | --all]
#   default @ctrl_pkt_overlay; --all reports every aie.device in the file
import re
import sys
from collections import Counter

s = open(sys.argv[1]).read()
spare = int(sys.argv[2])
opt = sys.argv[3:]
devs = [(m.group(1), m.start()) for m in re.finditer(r"aie\.device\(\w+\) @(\w+)", s)]
bounds = {n: (st, devs[i + 1][1] if i + 1 < len(devs) else len(s)) for i, (n, st) in enumerate(devs)}
if opt[:1] == ["--all"]:
    names = [n for n, _ in devs]
elif opt[:1] == ["--device"]:
    names = [opt[1]]
else:
    names = ["ctrl_pkt_overlay"]
```

Wrap the existing per-switchbox loop in `for name in names:`, with `seg = s[slice(*bounds[name])]`. Per device,
print `device @<name>: max rules on a slave port: <n> at <k> port(s): <every port>` (no `[:6]`), then the channel
and route lines as now. Update the header comment to match.

Add a test to `test_tools.py`, class `Reach` or a new `NetStats`:

```python
class NetStats(unittest.TestCase):
    def test_sequence_config_is_seen(self):
        # rung 17 span: the design device holds a 4-rule memtile port the
        # overlay device does not (the data leg merges there).
        path = r17("span") + "/input_physical.mlir"
        out = subprocess.run(["python3", f"{HERE}/net_stats.py", path, "28", "--all"],
                             capture_output=True, text=True).stdout
        self.assertIn("device @ctrl_pkt_overlay:", out)
        self.assertIn("device @sequence_config:", out)
        self.assertRegex(out, r"device @sequence_config: max rules on a slave port: 4 at \d+ port\(s\):.*mem_tile_1_1 South:2")
```

Run it on the old script first: expected FAIL,
since no `device @` line is printed. Then run it on the new one: expected PASS.

- [ ] **Step 7: Commit.** Add to the README's `deliver.py` coverage paragraph: "A serial `npu.sync` with no
token-issuing transfer in flight on its (column, MM2S channel) is `STRAY-SYNC`; a serial control transfer without
`issue_token = true` is `NO-TOKEN`."

```bash
git add programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/{sbx_model.py,test_tools.py,net_stats.py} programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md
git commit -m "reconfig: rung 19 tools -- serial oracle flags stray syncs and untokened control; net_stats reads every device"
```

### Task 2: the gate: does any spare make the 4-column adapt span fit?

A throwaway probe forces the spare id by environment variable. The four probe designs are built with every free
candidate, which measures which spares fit, before any product code changes.

**Files:**
- Temporarily modify, and revert in Step 6: `lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp`
  (`pickSpareCtrlPktId`)

**Interfaces:**
- Consumes: Task 1's oracle.
- Produces:
  - `$TMPDIR/b1_regress.txt`, the regression-set list: `<rung> <dir> <make flags>` per line.
  - the baseline builds `b0_<name>` for every arm in it, made with the pre-change toolchain.
  - `$TMPDIR/b1_sweep.txt`: `<design> <id> build=<rc> maxrules=<n> deliver=<v> wormhole=<v> reach=<v>`.
  - The gate verdict, `GATE: GREEN <fitting ids>` or `GATE: RED`, as the file's last line.

- [ ] **Step 1: Write the regression set.** It holds every arm that uses a spare (every multicast mode; `off` never
picks one), both schedules, in `$TMPDIR/b1_regress.txt`, with rung `17` or `19` and the make flags. The build dir
name is `b0_<name>` for baselines and `b1_<name>` after the change:

```
# rung 19: column, CLASS in core dma switch, F in 2 3 4 (NUM=4); CLASS=full NUM=8
19 r19_<class>_f<F>_ps<S>  CLASS=<class> FANOUT=<F> NUM=4 CTRL_MCAST=column PARALLEL_SHIMS=<S>
19 r19_full_f<F>_ps<S>     CLASS=full FANOUT=<F> NUM=8 CTRL_MCAST=column PARALLEL_SHIMS=<S>
# rung 19: cross-column (xroute has no multicast group: a control arm, expected identical)
19 r19_xroute_ps<S>        COLS=2 NUM=2 CTRL_MCAST=xroute PARALLEL_SHIMS=<S>
19 r19_array_ps<S>         COLS=2 NUM=2 CTRL_MCAST=array PARALLEL_SHIMS=<S>
19 r19_span22_ps<S>        COLS=2 FANOUT=2 NUM=2 CTRL_MCAST=span PARALLEL_SHIMS=<S>
19 r19_span41_ps<S>        COLS=4 FANOUT=1 NUM=2 CTRL_MCAST=span PARALLEL_SHIMS=<S>
19 r19_span51_ps<S>        COLS=5 FANOUT=1 NUM=2 CTRL_MCAST=span PARALLEL_SHIMS=<S>
19 r19_src1_ps<S>          COLS=2 FANOUT=2 NUM=2 CTRL_MCAST=span SPAN_SRC_COL=1 PARALLEL_SHIMS=<S>
# rung 17: (C,m) in (2,column) (2,span) (4,column) (8,column) (8,span); blind (2,column) (2,span) (4,span);
# r17_c4_span fails today with (4 + 1)
17 r17_c<C>_<m>_ps<S>      COLS=<C> CTRL_MCAST=<m> PARALLEL_SHIMS=<S>
17 r17_c<C>_<m>blind_ps<S> COLS=<C> CTRL_MCAST=<m> PIN=blind PARALLEL_SHIMS=<S>
17 r17_c4_span_ps<S>       COLS=4 CTRL_MCAST=span PARALLEL_SHIMS=<S>
```

`S` is 0 and 1 for every line. The file holds whole-line `#` comments only: an inline comment would reach make
through `xargs` as a target. Expected: 36 rung 19 lines and 18 rung 17 lines, 54 in all, one per line, with
flags spelled out.

- [ ] **Step 2: Build the baselines** with the current toolchain, four at a time:

```bash
cp install/bin/aie-opt $TMPDIR/aie-opt.b1base && cp install/bin/aiecc $TMPDIR/aiecc.b1base
cd programming_examples/reconfiguration
grep -v '^#' $TMPDIR/b1_regress.txt | xargs -P4 -L1 sh -c \
  'cd $([ "$0" = 17 ] && echo 17-whole-array-matmul || echo 19-ctrl-multicast-bench) && make BUILDDIR=b0_$1 $(echo "$@" | cut -d" " -f2-) all > $TMPDIR/b1_b0_$1.log 2>&1; echo "$1 rc=$?"' \
  > $TMPDIR/b1_b0_rc.txt
grep -c 'rc=0' $TMPDIR/b1_b0_rc.txt; grep -v 'rc=0' $TMPDIR/b1_b0_rc.txt
```

Expected: 52 `rc=0`. The two `r17_c4_span_ps*` lines fail with `packet rules exceed the 4-slot limit (4 + 1)` in
their logs.

- [ ] **Step 3: Add the probe.** In `pickSpareCtrlPktId`, after the `device.walk(...)` that fills `used`, and before
the `for (int id = 31; ...)` scan (include `<cstdlib>`):

```cpp
    // THROWAWAY PROBE (Phase B1 Task 2): never committed.
    if (const char *f = std::getenv("AIE_PROBE_SPARE")) {
      llvm::errs() << "spare-probe: used=";
      for (int u = 0; u < 32; ++u)
        if (used.count(u))
          llvm::errs() << u << ",";
      llvm::errs() << "\n";
      if (std::string(f) != "list") {
        int id = std::atoi(f);
        return used.count(id) ? -1 : id;
      }
    }
```

Install it (`ninja -C build install`). Confirm that `git diff --stat` shows only this file.

- [ ] **Step 4: Sweep.** The four probe designs are:
- rung 17 `COLS=4 CTRL_MCAST=span PARALLEL_SHIMS=1` (the target);
- rung 17 `COLS=2 CTRL_MCAST=span PARALLEL_SHIMS=1`;
- rung 17 `COLS=8 CTRL_MCAST=span PARALLEL_SHIMS=1`;
- rung 19 `COLS=5 FANOUT=1 NUM=2 CTRL_MCAST=span PARALLEL_SHIMS=1`.

For each design:
1. Build once with `AIE_PROBE_SPARE=list` into `b1p_<design>_list`, and read every `spare-probe: used=` line from
   its log (one per device the pass runs on; the design device also holds its data ids). The candidates are every
   id from 7 to 31 in none of them.
2. For each candidate, build into `b1p_<design>_<id>` with `AIE_PROBE_SPARE=<id>`.
3. For every build that succeeds, record:
   - every device's maximum rules on a slave port and the ports at it, from `python3
     ../19-ctrl-multicast-bench/tools/net_stats.py <prj>/input_physical.mlir <id> --all` (Task 1's version);
   - `deliver.py`, `wormhole.py` and `reach.py` on the `.prj`.
4. For a build that fails, record its `exceed` or `false packet id match` line.

Write it all into `$TMPDIR/b1_sweep.txt`.

- [ ] **Step 5: The gate.**
- **GREEN:** at least one candidate builds the target (rung 17 `COLS=4 span` adapt) and passes all three tools.
  Append `GATE: GREEN <ids>`. The build itself is the rule check: the compiler rejects any port over 4.
- **RED:** otherwise. Append `GATE: RED`.

Also record, for each design, which ids fit and which spare today's picker takes (the highest free id). Task 3's
score is judged against this: its pick must fit in all four designs.

- [ ] **Step 6: Revert the probe and prove it gone.**

```bash
git checkout lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp && git status --short   # expect clean
ninja -C build install > $TMPDIR/b1_ninja_revert.log 2>&1
cmp install/bin/aie-opt $TMPDIR/aie-opt.b1base && cmp install/bin/aiecc $TMPDIR/aiecc.b1base && echo same-binaries
```

`aiecc` links the transforms in-process, so both binaries must match. If either differs (link noise), rebuild one baseline arm, `r19_core_f2_ps1`, into `b1r_core_f2_ps1`.
`artifact_diff.py b0_r19_core_f2_ps1 b1r_core_f2_ps1` must print `identical`.

**If the gate is RED:** skip Tasks 3-5. Go to Task 6, which records that 3a cannot clear the target. The next plan
starts with step 2, or with step 6 under the spec's branch rule.

### Task 3: the spare picker minimizes cluster splitting (spec 3a)

**Files:**
- Modify: `include/aie/Dialect/AIE/Transforms/AIEPathFinder.h` (declare `computeSubcubeCover` in `xilinx::AIE`;
  include `llvm/ADT/SmallSet.h`)
- Modify: `lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp:353` (drop `static`; the definition stays)
- Modify: `lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp` (`pickSpareCtrlPktId`, and its comment)
- Create: `test/dialect/AIE/column_control_overlay_spare_cube_aligned.mlir`
- Modify: every existing lit test whose CHECK lines pin the old spare (found in Step 2)

**Interfaces:**
- Consumes: Task 2's sweep table, with the fitting ids per design.
- Produces: `xilinx::AIE::computeSubcubeCover(const SmallVector<int, 4> &matchIds, const llvm::SmallSet<int, 8>
  &avoidIds, int idBits) -> SmallVector<std::pair<int, int>>`, the (mask, value) cubes, unchanged behaviour. Also
  `pickSpareCtrlPktId`, with the same signature and new selection.

- [ ] **Step 1: Write the failing lit test.** A one-column design whose controlled cores are column 0 rows 2-5,
controller ids {27, 29, 30, 31} from the id table, with column multicast. Today's picker takes 28, the highest free
id, which forbids the one cube 24-31, so the cluster needs 2 cubes. Any free id below 24 leaves 1 cube, and the
highest of those is 23. The pass's column-wise id map gives each controlled column's cluster as rows 0-5, here {15, 26, 27, 29, 30, 31}.
Base the input on `test/dialect/AIE/control_multicast_column.mlir`: copy its RUN line and device. Then CHECK, under
two prefixes so the negative check scans the whole output, that the multicast flow uses id 23:

```mlir
// RUN: <the copied pipeline> | FileCheck %s
// RUN: <the copied pipeline> | FileCheck %s --check-prefix=NO28
// The multicast spare avoids the controlled column's id cluster: the cluster
// {15,26,27,29,30,31} costs 2 cubes whether or not a spare is added, except
// that a spare inside 24-31 also splits the 24-31 cube; 28, 25 and 24 score
// worse than 23..16, and 23 is the highest of the cheapest.
// CHECK: aie.packet_flow(23)
// NO28-NOT: aie.packet_flow(28)
```

Before writing the CHECK, confirm 23 by hand. Cost is the cover size of the cluster with the candidate to avoid,
summed over columns. The reviewer's port of the cover gives 2 for 28, 25 and 24; 1 for 23-16 and 7; 2 for 8-14,
where 15 blocks the cube. The lowest cost wins, ties go to the highest id, and the pick is 23.

- [ ] **Step 2: Run it and the suite on the old binary.**

```bash
lit -v build/test/dialect/AIE/column_control_overlay_spare_cube_aligned.mlir > $TMPDIR/b1_t3_red.log 2>&1; tail -5 $TMPDIR/b1_t3_red.log
lit -sv build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX > $TMPDIR/b1_t3_suite0.log 2>&1; tail -5 $TMPDIR/b1_t3_suite0.log
grep -rln 'packet_flow(28)\|mcast_pkt_id = 28' test/ > $TMPDIR/b1_t3_pins.txt; cat $TMPDIR/b1_t3_pins.txt
```

Expected: the new test FAILS (it finds `packet_flow(28)`), and the suite is at its baseline. The only tests that
run the overlay pass with multicast are `control_multicast_spare_avoids_data_id.mlir`,
`control_multicast_column.mlir` and `column_control_overlay_span_src_col.mlir`; the last two match flow ids by
regex.

`control_multicast_spare_avoids_data_id.mlir` plants a data flow on 28 and expects 25. Under the new picker it
would pick 23 whether or not the data flow is there, so a CHECK updated to 23 could no longer fail. Re-plant it
instead: move its data flow to id 23 and expect 22, the highest of the remaining cost-1 ids. Show it FAILS on the
old binary (which picks 28) before the picker change, and PASSES after. This is F3's evidence that a planted alias
is avoided.

- [ ] **Step 3: Expose the cover.** In `AIEPathFinder.h`, inside `namespace xilinx::AIE`:

```cpp
/// The fewest (mask, value) packet rules that match every id in `matchIds`
/// and no id in `avoidIds`; ids in neither set are don't-cares. `idBits` is
/// the target's packet-id width (Log2_32_Ceil(getMaxPacketId() + 1)).
llvm::SmallVector<std::pair<int, int>>
computeSubcubeCover(const llvm::SmallVector<int, 4> &matchIds,
                    const llvm::SmallSet<int, 8> &avoidIds, int idBits);
```

(Qualify with `llvm::`: the header has no `using` for them, and unqualified `SmallVector` does not compile there.)

In `AIECreatePathFindFlows.cpp:353`, remove `static`. Rebuild. The lit suite must be unchanged, since this step
changes no behaviour.

- [ ] **Step 4: Change the picker.** Replace the body after `device.walk(...)` (the scan-down loop and its
comment) with:

```cpp
    // Among the free ids >= 7 (the controller-id table's vetted space: every
    // id it hands out is >= 7, chosen against LUT bit-masking on the packet
    // header), take the one that splits the controlled columns' id clusters
    // least. The router covers each class of ids on a slave port with
    // (mask, value) cubes whose don't-cares are the ids absent from that port;
    // a spare inside a column's cluster rides that column's trunk ports and
    // forbids the cube that would cover the cluster whole. The score is the
    // cover size, summed over columns, of each column's controlled ids with the
    // candidate to avoid. Ties go to the highest id.
    DenseMap<int, SmallVector<int, 4>> clusters;
    for (auto ct : ctrlTiles) {
      int id = -1;
      if (auto attr = ct->getAttrOfType<AIE::PacketInfoAttr>("controller_id"))
        id = (int)attr.getPktId();
      else if (auto it = tileIDMap.find({ct.colIndex(), ct.rowIndex()});
               it != tileIDMap.end())
        id = it->second;
      if (id >= 0)
        clusters[ct.colIndex()].push_back(id);
    }
    int idBits =
        llvm::Log2_32_Ceil(device.getTargetModel().getMaxPacketId() + 1);
    int best = -1, bestCost = 0;
    for (int id = 31; id >= 7; --id) {
      if (used.count(id))
        continue;
      llvm::SmallSet<int, 8> avoid;
      avoid.insert(id);
      int cost = 0;
      for (auto &c : clusters)
        cost += computeSubcubeCover(c.second, avoid, idBits).size();
      if (best < 0 || cost < bestCost) {
        best = id;
        bestCost = cost;
      }
    }
    return best;
```

Include `aie/Dialect/AIE/Transforms/AIEPathFinder.h` and `llvm/Support/MathExtras.h`. Keep the function's header
comment on the avoid set, and replace its "Scan DOWN from 31" paragraph with the comment above.

- [ ] **Step 5: Rebuild and run.**

```bash
ninja -C build install > $TMPDIR/b1_ninja_t3.log 2>&1; echo rc=$?
lit -v build/test/dialect/AIE/column_control_overlay_spare_cube_aligned.mlir > $TMPDIR/b1_t3_green.log 2>&1; tail -3 $TMPDIR/b1_t3_green.log
lit -sv build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX > $TMPDIR/b1_t3_suite1.log 2>&1; tail -8 $TMPDIR/b1_t3_suite1.log
```

Expected: the new test and the re-planted `control_multicast_spare_avoids_data_id.mlir` PASS. The only other
suite failures are pin-list tests. For each one:
1. Confirm the new spare is the one the rule predicts. By hand from the test's controlled ids, the lowest total
   cover wins, and ties go to the highest id.
2. Update its CHECK lines to that spare.
3. Record `old -> new spare, cause: cluster {ids} split by old spare` in the ledger.

Any other failure is a regression: find its cause before continuing. Re-run the suite. Expected: the baseline
count plus the new test, with the same XFAIL.

- [ ] **Step 6: Check the pick against Task 2's sweep.** For each of the four probe designs, build with the new
toolchain, read the spare from the overlay (the multicast `aie.packet_flow` id in the `.prj`'s
`input_physical.mlir`), and confirm that it is in that design's fitting set in `$TMPDIR/b1_sweep.txt`. A pick
outside the fitting set means the score's proxy is wrong for that design. Stop and ledger it: the next step is a
routing-aware pick (compile, measure, repick), which this plan does not build.

- [ ] **Step 7: Commit.**

```bash
git add include/aie/Dialect/AIE/Transforms/AIEPathFinder.h lib/Dialect/AIE/Transforms/{AIECreatePathFindFlows.cpp,AIEGenerateColumnControlOverlay.cpp} test/
git commit -m "overlay: the multicast spare is the free id that splits the controlled columns' id clusters least"
```

### Task 4: rebuild the regression set, compare, and gate every changed arm

**Files:** none modified; results recorded in Task 7.

**Interfaces:**
- Consumes: `$TMPDIR/b1_regress.txt`, the `b0_*` baselines, Task 3's toolchain.
- Produces: `$TMPDIR/b1_t4_table.txt`, one line per arm:
  `<name> spare=<old>-><new> identical|changed maxrules=<b0>-><b1> deliver=<v> wormhole=<v> reach=<v>`.
  Also the device run list `$TMPDIR/b1_devrun.txt`: every changed arm, plus both `r17_c4_span_ps*`.

- [ ] **Step 1: Build every arm into `b1_<name>`** with the command from Task 2 Step 2, using `b1_` in place of
`b0_`. Expected: 54 `rc=0`. Both `r17_c4_span_ps*` now build if Task 2's gate was GREEN and Task 3's pick fits it.

- [ ] **Step 2: Read each arm's spare**, before and after, from the multicast `aie.packet_flow` id in each `.prj`'s
`input_physical.mlir`.

- [ ] **Step 3: Compare** each arm with its baseline:
`python3 ../19-ctrl-multicast-bench/tools/artifact_diff.py <rung dir>/b0_<name> <rung dir>/b1_<name>`.
- An arm whose spare is unchanged (expected: the four `xroute` arms) must be `identical`. If it is not, stop: the
  change reaches further than the picker.
- An arm whose spare changed is `changed`. Its cause is the spare, and the table records old -> new.

- [ ] **Step 4: Gate every changed arm and both `r17_c4_span_ps*`.** Run `deliver.py`, `wormhole.py` and `reach.py`
on the `.prj`, plus `make BUILDDIR=b1_<name> <flags> bdcheck` for rung 19 arms. Record the maximum rules per port,
`b0` against `b1`, from `net_stats.py`. Expected: all green, and every shim-parallel arm SAFE. An arm whose
maximum rules rose is a finding even if it still fits: record it.

- [ ] **Step 5: Write the table and the run list.** Order the run list serial arms first. Within each schedule, put
rung 19 before rung 17, and narrow builds before wide ones.

### Task 5: every changed arm on device

**Files:** none modified.

**Interfaces:**
- Consumes: `$TMPDIR/b1_devrun.txt`, Task 4's gate.
- Produces: `$TMPDIR/b1_t5_run_<name>.log` per arm, and `$TMPDIR/b1_t5_table.txt` with each arm's result,
  timeouts and med/min latency.

- [ ] **Step 1: Write the runner** `$TMPDIR/b1_run1.sh <rung> <name> "<flags>"`:

```bash
#!/bin/bash
# One arm on device: a real make all that must rebuild nothing, then the test.exe
# command make -n run prints, started directly in the build dir.
root=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0; source $root/tmp/env.sh >/dev/null 2>&1
rung=$1 n=$2 flags=$3
dir=$root/mlir-aie/programming_examples/reconfiguration/$([ $rung = 17 ] && echo 17-whole-array-matmul || echo 19-ctrl-multicast-bench)
cd $dir || exit 1
make BUILDDIR=b1_$n $flags all > $TMPDIR/b1_t5_pre_$n.log 2>&1; mrc=$?; k=$(grep -c '==>' $TMPDIR/b1_t5_pre_$n.log)
if [ $mrc != 0 ] || [ $k != 0 ]; then echo "$n NOT RUN: make rc=$mrc, $k build step(s)"; exit 3; fi
cmd=$(make -n BUILDDIR=b1_$n $flags run 2>/dev/null | grep './test.exe' | grep -v '^echo' | sed 's/^cd [^ ]* && //')
[ -n "$cmd" ] || { echo "$n NOT RUN: no test.exe command"; exit 3; }
(cd b1_$n && eval "$cmd" > $TMPDIR/b1_t5_run_$n.log 2>&1); rc=$?
echo "$n rc=$rc"; grep -a -E 'summary|latency per|result=|PASS!|FAIL' $TMPDIR/b1_t5_run_$n.log | grep -v 'warm 1/'
exit $rc
```

- [ ] **Step 2: `xrt-smi validate` to `$TMPDIR/b1_t5_validate_pre.log`; confirm all three PASS.**
- [ ] **Step 3: Run the serial arms from the run list, one at a time.** Expected each: rc 0, `0 timeouts`,
`result=PASS`. Stop at the first other outcome: run the post-validate and record.
- [ ] **Step 4: Run the shim-parallel arms from the run list, one at a time**, SAFE only. Expected the same.
- [ ] **Step 5: `xrt-smi validate` to `$TMPDIR/b1_t5_validate_post.log`; confirm all three PASS.** Write the table.

### Task 6: the step 2 decision

**Files:** none modified; the verdict is recorded in Task 7.

**Interfaces:**
- Consumes: Task 2's gate, and Task 4's table and `net_stats.py` output, or only Task 2 if the gate was RED.
- Produces: `$TMPDIR/b1_t6_decision.txt`: the hot-port census and one of the verdicts below.

- [ ] **Step 1: Census the hot ports.** For the target designs:
- rung 17 `COLS=2|4|8` `span` (adapt; `COLS=4` from Task 4 if it built);
- rung 19 `span` 2x2 / 4x1 / 5x1 and `array` `COLS=2`.

List every slave port at 4 rules on any device (`net_stats.py <input_physical.mlir> <spare> --all`, the `max
rules` line of each device). Take the ids and next-hop sets on each port from that device's `aie.packet_rules`
block in `input_physical.mlir`: `route_ids.py` reads only `@ctrl_pkt_overlay`, like `net_stats.py` before Task 1. Classify each fourth rule by its cause:
- the spare splitting a cluster;
- two classes sharing a source port (a split candidate);
- a data leg sharing the port;
- the shim's own id.

- [ ] **Step 2: Decide**, from the measured census only:
- **"3a clears the target; step 2 is not needed for it":** Task 2 GREEN, Task 5 all PASS, and no remaining 4-rule
  port has two classes on one source port. The next plan is the multi-group interface (F1 at `COLS=8`) and step 4.
- **"3a clears the target but step 2 is still needed":** a remaining hot port holds two classes on one source port.
  The next plan is step 2 (F2a' first), and its gate designs are those ports.
- **"3a does not clear the target":** Task 2 RED, or Task 3's pick does not fit. The next plan is step 2, or step 6
  if step 2's own gate is red (spec §3, "Branch").

### Task 7: record

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`: a "Phase B1" section with
  - the spare sweep table, per design: the fitting ids, today's pick and the new pick;
  - the picker's rule;
  - the regression summary (identical / changed counts, each changed arm's old -> new spare);
  - the device table;
  - the step 2 verdict.
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/README.md`: the `COLS=4 span` adapt row, both
  in the four- and eight-column device table and in the offline-vehicles table, gets its new result.
- Modify: `programming_examples/reconfiguration/docs/xcol-multicast-spec.md`: §3 step 3, a line saying 3a is
  implemented (score, tie rule), with its F3 status; §6 F3 amended per the Decision (re-pick everywhere: every
  multicast build's spare may change, each change reported with its cause and device-run; the planted-alias half
  stands, evidenced by the re-planted `control_multicast_spare_avoids_data_id.mlir`); §6 F2b's "rung 17 split fits after 3a" gets the measured
  answer.
- Modify (vault, workspace worktree): `3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md`:
  - a dated Progress entry;
  - correct the Phase A "Open" item on the serial oracle (Task 1 closes it; the pairing fix landed in `a8e3b7c18`).

  Also update the Latest line in `1-maps/ctrl-pkt/ctrl-pkt.md`.

- [ ] **Step 1: Write the sections** from the Task 2, 4, 5 and 6 tables. Label latency as a smoke figure.
- [ ] **Step 2: Commit mlir-aie.**

```bash
git add programming_examples/reconfiguration/{19-ctrl-multicast-bench,17-whole-array-matmul}/README.md programming_examples/reconfiguration/docs/xcol-multicast-spec.md
git commit -m "reconfig: Phase B1 -- cube-aware spare results, device runs and the step 2 decision"
```

- [ ] **Step 3: Vault.** Commit, merge `main` into the branch, run `catalog-check`, then
`vault-land obsidian ctrl-pkt-reconf-bcast-0`.
