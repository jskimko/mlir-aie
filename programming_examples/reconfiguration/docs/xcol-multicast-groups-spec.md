<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Multicast groups: column-range groups on shim-row nets (design spec)

**Status.** Decided design, 2026-09-23 (user). It extends `xcol-multicast-spec.md`, which stays the authority for the
budgets (§1), the constraints every step honours (§5) and the falsifier discipline (§6). Before the design was fixed,
three independent reviews compared the interface options: compiler architecture, a search driver's needs, and
regression risk. The spec was then revised through three rounds of converging independent review (the last found no Critical or Important issue). The vault record is
`3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md`.

**Goal.** Let a build split the array's real cores into several multicast groups. Each group is a contiguous range of
columns with its own source shim, and its net runs along the shim row and then up each member column. That makes
"how many columns does each shim span" a single measured knob. `column` (width 1) and `span` (width = every column)
are its two ends.

## 1. Terms

- **Group.** A contiguous range of columns `a-b`. Every real reconfiguration core in those columns is a member; cores
  in other columns are not.
- **Source.** The shim that issues a group's common prefix. It is fixed for now at the group's lowest column `a`.
  Later it becomes a parameter, and the intended rule is the column that minimizes the hop count to the group's
  farthest member.
- **Net.** The route of the group's multicast flow (its spare id): East along the shim row from the source, forking
  North at each member column's shim, then up that column to its members.
- **Residual.** Unchanged: in every mode, each core's point-to-point remainder rides its own column's shim and trunk on
  its native id.

## 2. Interface

- **aiecc option.** `--ctrlpkt-span-groups=<groups>`. It is valid only with `--ctrlpkt-multicast=span` and
  `--reconfig-method=ctrlpkt`, and not together with `--ctrlpkt-span-src-col`.
- **Pass option.** `span-groups=<groups>` on `-aie-generate-column-control-overlay`. aiecc appends it to the pipeline
  string only when it is set, so an unset option leaves the string byte-identical. (Today the string always carries
  `span-src-col`, so this conditional append is new.) Measured with aie-opt, to be recorded in the rung 19 README: `/`
  and `-` pass through the MLIR pass-option parser intact.
- **Syntax.** Groups are separated by `/`. Each is `a-b`, or a single column `a` (examples: `0-3/4-7`, `0-1/2-5/6/7`).
  There is no `;`, a shell command separator in an unquoted make recipe, and no `,`, which splits make's
  `$(if ...)` arguments.
- **Canonical form.** Groups are sorted by `a`. A single column is written `a`, never `a-a`.
- **Unset** means today's `span`: one group of every core column, sourced at the lowest core column or at
  `--ctrlpkt-span-src-col`. That path stays byte-identical.
- **Rung knobs.** `SPAN_GROUPS` in rungs 17 and 19, passed through like `SPAN_SRC_COL`. Rung 17 also gains
  `SPAN_SRC_COL`, which it lacks today.

## 3. Semantics and validation

- **Membership is explicit.** A group folds the real cores of its own columns only. The overlay partitions the real
  cores on a source leg by group. It does not fold "every core on the leg", so a later source parameter cannot
  silently merge groups. With the source fixed at each group's lowest column and groups disjoint, a leg sources at most
  one group.
- **Columns in no group** get per-tile delivery for their cores (identity groups, as `off` does). This is the last rung
  of the fallback ladder (spec §3 step 4), a legitimate state and not an error.
- **Rejected, each with a message naming the canonical group string:**
  - a malformed string;
  - a column outside the device;
  - overlapping groups (a tile carries one `ctrl_pkt_mcast_group` stamp);
  - a range with `a > b`;
  - a group with fewer than two real cores. Such a group is redundant, since omitting its column already gives
    per-tile delivery, and it would otherwise degrade to per-tile silently; the message says so ("omit column N for
    per-tile"). It is intended that this rejects width-1 groups where a column holds one core, such as rung 19
    `FANOUT=1`. A group may include a column with no real core; that column contributes no member;
  - the option without `multicast=span`, or together with `span-src-col`.
- **Spares.** One per group, from the Phase B1 picker, unchanged. Groups are processed in ascending order of `a`, and
  each group's pick scores the group's leg as built: the source column's control tiles plus the other member
  columns' cores (as unset `span` builds its leg today), the way `column` mode picks one spare per column. Each
  pick comes after the previous group's flow exists, so spares are distinct. Width 1 thus reproduces `column`'s picks
  (G1). Today's unset `span` scores all its columns in one pick, and stays as it is.
  - On the 8-column rung 17 matmul, 19 ids >= 7 are free before any pick (7-14, 16-25, 28; Phase B1 sweep), which is
    enough for 8 groups.
  - Observation, not a rule: the B1 score's memtile gap applies, so 16 and 18 leave memtile ports at 4 rules where a
    group gets them (rung 19 README, B1 step 2 census). Fixing the score is out of scope here.
- **Source stamp.** As today: every member of a folded span group gets `ctrl_pkt_mcast_src_col` = the group's source,
  including the source column's own cores (`AIEGenerateColumnControlOverlay.cpp`, the stamp loop; measured on
  `b1_r17_c8_span_ps1`, 96 of 96 members stamped, to be recorded in the rung 19 README).
  - A width-1 group therefore carries the stamp and `column` does not.
  - Downstream this changes nothing: the dedup files a self-sourced group under its own column with one issuing shim,
    so no prefix tag, and the lowering's issue column is the tile's own.
  - The equivalence claimed is on the binaries (G1), not the MLIR.
- **Provenance.** The overlay records the canonical group string as a device attribute (`ctrl_pkt_span_groups`), so an
  artifact says which groups built it. The pinning pass reads that attribute to decide whether to apply §4. The rung 19
  tools read the spares from the stamps, not from the command line.

## 4. The net: shim row, then up

- **Mechanism.**
  - Adaptive pinning already seeds a uniform penalty on every East/West port of every switchbox into the control
    capture (`seedColumnLocalControl`, `kControlCrossColumnPenalty`).
  - When the overlay device carries `ctrl_pkt_span_groups`, the penalty on East/West ports above row 0 is raised well
    above the row-0 penalty. A cross-column leg then costs least on the shim row.
  - The router still chooses channels and merges each vertical leg into its column's trunk.
- **Scope.**
  - The penalty is global to the control capture, which is keyed per source. The source column's point-to-point
    residuals share the multicast's source port and so its pinned tree. Point-to-point control will still avoid
    East/West. In a constrained arm, though, the first traced path now leaves the source shim East on row 0, and the
    source column's vertical trunk is laid by a later trace, so its channels may change. That is a change of the
    constrained arms only (G3, G3a, G4), which are all device-run.
  - Data is not affected: the capture is data-free, and configs route data without the field.
  - The pinned capture is replayed into every config device and into the resident overlay, as adaptive pinning does
    today.
  - Unset `span-groups`: nothing changes, so existing arms stay byte-identical (G0).
- **Pinning modes.** The constraint exists under `PIN=adapt` (the default) only.
  - Under `PIN=blind` or `off`, groups still form and deliver, and the net is the router's free choice.
  - That combination is legal and meaningful: it is the unconstrained ablation.
- **Soft, so gated offline.** The penalty is finite, and INF is reserved for priority edges. A route the router
  cannot keep on the shim row falls back silently. The net check (below) is therefore a gate for every arm that sets
  `span-groups` under `PIN=adapt`: an arm that fails it does not go to the device. Under `PIN=blind` or `off`, and for
  unset `span` (whose existing nets leave the shim row and already passed on device), the check reports but does not
  gate.
- **The net check** (`19-ctrl-multicast-bench/tools/net_check.py <prj>`, a deliverable of this work):
  - It reads each group's spare and column range from the member stamps and the `ctrl_pkt_span_groups` attribute.
    Without the attribute (unset `span`), it infers one group spanning the lowest to the highest stamped member column.
  - It walks every device in `input_physical.mlir`, not only the overlay (B1 showed `sequence_config` differs).
  - It follows a spare with the per-port walk `sbx_model.py` already implements (shared by `deliver.py`, `wormhole.py`
    and `reach.py`), which matches masked rules, so a spare folded into a wider cube is still followed;
    `net_stats.py`'s exact-rule view would miss it.
  - It fails on: any East or West master for a spare above row 0; any hop of a spare at a tile outside its group's
    column range. A westward hop counts as East/West.
  - Its red proof is G3a's unconstrained arm.
- **Why the shim row.**
  - Measured on the `off` and `column` builds decoded in the decision session (rung 19 README, "Cross-column decision
    evidence"): data does not use the shim-row East/West links. The rung 17 README line claiming data holds those
    channels is stale, and is corrected by this work.
  - Memtiles have no East/West ports, so a cross-column leg turns only at a shim or compute switch.
  - Measured (`b1_r17_c8_span_ps1`, to be recorded in the rung 17 README): the eight-column `span` net already runs
    East along the shim row with no core-row hop.
  - Nets on core rows or over the top also occur. Rung 19 `span` 4x1 runs along core row 2; rung 17 `COLS=4 span`
    takes one shim-row hop to column 1, then turns East at rows 3 and 4; rung 17 `COLS=2 span` goes over the top at row
    5 with the shim row free. (Measured with `net_stats.py`, to be recorded in the rung 17 README.) What decides
    between them is inferred, not measured.
- **Other shapes** (a core-row bus, routing around data) are later ablations against this baseline.

## 5. Delivery order

- Unchanged by this spec: the dedup keys groups by (source, spare). As specified here, the lowering drained prefixes
  one source shim at a time (`AIECtrlPacketToDma.cpp`, `prefixBySrc`); see the Status line below for what it does now.
- **What disjointness does and does not give.**
  - Different groups' prefix trees are disjoint only if every multicast hop stays inside its group's column range.
    The net check enforces this (§4).
  - Even then, each tree shares arbiters with its own columns' trunks and residuals, and its source shim port with
    that column's trunk, shim id and data leg.
  - So the claim is limited to prefix against prefix, while residuals wait for their phase: concurrent prefix phases of
    disjoint groups would not wait on each other.
- **Not changed here.** Relaxing the drain is a separate, later increment. It is gated on the wormhole check with data
  included (spec §5).
- **Status (2026-09-24).** Done for disjoint groups: prefix sources whose pinned trees share no tile share one drain
  (plan `xcol-multicast-plan-shared-prefix-drain.md`; rung 19 README, "Shared prefix drain").

## 6. Harness defect fixed alongside

A knob that reaches aiecc but not the ELF's file name or dependencies leaves a stale ELF when only that knob changes.
- **Measured (2026-09-23), to be recorded in the rung 17 README:** a copy of a rung 17 `span` build dir, run with
  `CTRL_MCAST=column`, did zero build steps and kept the `span` artifact.
- **Knobs affected, from the rules:**
  - rung 17: `CTRL_MCAST`, `PIN`, `AUTOPKT`, and the new `SPAN_SRC_COL` and `SPAN_GROUPS`;
  - rung 19: `SPAN_SRC_COL` and the new `SPAN_GROUPS`.
  - Not affected: `PARALLEL_SHIMS`, and rung 19's `CTRL_MCAST`, which are part of the ELF name.
- **Fix:** a per-ELF compile-flags stamp holding exactly the aiecc flags that ELF was built with. It rebuilds that ELF
  on any change and nothing else. Rung 19 builds several ELF names in one directory, so one shared stamp would rebuild
  correct artifacts.
- The measurement and the fix are recorded in the rung READMEs.

**README corrections in scope.** This work also records, in the rung READMEs, the measurements this spec cites as "to
be recorded", and corrects the stale rung 17 README line about data on the shim-row links (§4).

## 7. The research question this enables (a later plan)

Width sweep on the 8-column matmul (rung 17), contiguous equal groups: w = 1 (`column`), 2, 4 and 8 (`span`). Per
width:
- DRAM prefix copies (8/w);
- control payload bytes;
- per-reconfiguration latency, correctness-gated.

Bytes alone only restate that wider is smaller. The question is whether latency follows bytes, or shim parallelism
and phases dominate. Known biases, each to be controlled or reported:
- **Serialized prefix phases (§5)** penalize the middle widths. Read the sweep with this stated, or run it after the
  drain relaxation.
- **The fixed lowest-column source** makes the worst-case hop count grow with w. Control: a mid-column source arm at
  w=4, which needs the source parameter.
- **Spares and channels are re-picked per build,** so the routes change with width. Report the routes and rule counts
  per arm.
- **The common prefix's length depends on the column set,** so bytes are not a pure function of 8/w. Report the
  measured bytes.
- **The latency instrument** (`lab-ctrl-mcast-latency`) is wired to rung 19, not rung 17. Rung 17's figures are smoke
  numbers today (warmup 1, iters 6, clock unpinned).

Guidance for that later plan (not requirements of this spec). Minimum controls for a publishable sweep:
- clock pinned (`xrt-smi configure --pmode`), with intervals;
- a payload-to-latency slope calibration on rung 17;
- serial and shim-parallel schedules both reported;
- the mid-column source arm;
- routes reported per arm.

## 8. Falsifiers (each shown able to go red)

Allowed differences are declared up front. G0 and G1 compare binaries (`artifact_diff.py`: every `.bin` equal, ELF
within the build-noise mask). The provenance attribute and the source stamp differ in the MLIR only. Any binary
difference in G0 or G1 is a finding, traced to its cause before it is accepted. The trace compares the captured
`ctrl_pkt_pinned_route` attributes first: raising the cost of unused edges can reorder the router's heap and flip a
tie between equal-cost channels, which is tie drift, not a defect, and is reported as such.

Every device arm follows the parent spec's §5 and its FD row: `xrt-smi validate` to a file before and after each
batch, serial arms first and one at a time, shim-parallel arms only where `wormhole.py` is SAFE, stop at the first
failure. Every arm that sets `span-groups` passes the net check (when under `PIN=adapt`), `deliver.py`, `wormhole.py`
and `reach.py` before it runs.

| id | falsifier |
|---|---|
| G0 | unset option: every existing `span` and `column` arm of rungs 17 and 19 binary-identical, and every existing lit test unchanged |
| G1 | rung 17 at 8 columns, both sides `PIN=adapt`: width 1 (`0/1/2/3/4/5/6/7`) reproduces `column`'s binaries, which also shows the raised penalty leaves column nets alone; width 8 (`0-7`) reproduces unset `span`'s binaries (its net already has no East/West hop above row 0, measured) |
| G2 | each §3 rejection fails loudly: pass-level rejections in lit tests (`not aie-opt`), including overlap and fewer than two real cores; driver-level ones (without `span`, with `span-src-col`, without `ctrlpkt`) in an aiecc test |
| G3a | positive control for §4: rung 17 at 4 columns, `PIN=adapt`, the same single group two ways. Unconstrained (`SPAN_GROUPS` unset, today's `span`; measured `b1_r17_c4_span_ps1`: East hops at rows 3 and 4) the net check is red; with `SPAN_GROUPS=0-3` (constrained) it is green, and the constrained arm then passes on device on both schedules. Prediction: the source port shim (0,0) South:3 stays at 4 rules in `sequence_config` (the spare still forks North and East there); a rule overflow is recorded as a step 2 gate design, not worked around |
| G3 | two groups (`0-3/4-7`) on rung 17 at 8 columns, `PIN=adapt`: two spares, two source shims, the net check, oracle, wormhole and reach green; then device PASS on both schedules. Prediction: shim (4,0)'s source port goes from 3 to 4 rules (its trunk plus the spare). An overflow is recorded as a step 2 gate design, not worked around |
| G4 | columns in no group: rung 17 at 8 columns, `PIN=adapt`, `0-3` only: columns 4-7 per-tile; the net check, oracle, wormhole and reach green; device PASS on both schedules |
| G5 | compile-flags stamp: changing only one §6 knob rebuilds and the artifact changes, for every knob §6 lists in each rung (rung 17: `CTRL_MCAST`, `PIN`, `AUTOPKT`, `SPAN_SRC_COL`, `SPAN_GROUPS`; rung 19: `SPAN_SRC_COL`, `SPAN_GROUPS`); repeating the same flags does no build step; toggling rung 19 between two ELF names rebuilds neither |

**Status (2026-09-23, plan `xcol-multicast-plan-groups.md` executed; evidence in the rung 19 README, "Multicast
groups").**
- G0: met. 52 of 52 existing `span`/`column` arms binary-identical; lit suite unchanged apart from the four new tests.
- G1: width 1 met (identical to `column`, both schedules). Width 8 missed: the raised penalty moves the pinned tree
  shared by the source port (spare and column 0's residuals), though both nets stay on the shim row. The arm is
  gated and passes on device on both schedules.
- G2: met (lit and aiecc tests, every rejection red for its message).
- G3a: met. Red unconstrained, green constrained, device PASS on both schedules; the source-port prediction held (4
  rules, no overflow).
- G3: met. Two spares, two source shims, all gates green, device PASS on both schedules; shim (4,0) went 3 -> 4 as
  predicted, no overflow.
- G4: met. Columns 4-7 per-tile, gates green, device PASS on both schedules.
- G5: met, every listed knob in each rung. The test runs real make with a no-op `aiecc`, because `make -n` counts the
  stamps' phony prerequisite as remade.

## 9. Not in this spec

- Choosing the source per group (minimum hops; the user's intended later rule). A `SPAN_SRC_COL`-style parameter per
  group is its first step.
- Non-contiguous groups, or several groups per source.
- The class split (spec step 2). Its gate designs come from whatever the group builds overflow.
- The drain relaxation (§5), and the width sweep with its latency campaign (§7). Both are later plans that build on
  this one.
