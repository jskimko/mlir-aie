<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Multicast groups: column-range groups on shim-row nets (design spec)

**Status.** Decided design, 2026-09-23 (user). It extends `xcol-multicast-spec.md`, which stays the authority for the
budgets (§1), the constraints every step honours (§5) and the falsifier discipline (§6). Before the design was fixed,
three independent reviews compared the interface options: compiler architecture, a search driver's needs, and
regression risk. The vault record is `3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md`.

**Goal.** Let a build split the array's real cores into several multicast groups. Each group is a contiguous range of
columns with its own source shim, and its net runs along the shim row and then up each member column. That makes
"how many columns does each shim span" a single measured knob. `column` (width 1) and `span` (width = every column)
are its two ends.

## 1. Terms

- **Group.** A contiguous range of columns `a-b`. Every real reconfiguration core in those columns is a member, and
  cores in other columns are not.
- **Source.** The shim that issues a group's common prefix. Fixed for now at the group's lowest column `a`. (Later:
  the column that minimizes the hop count to the group's farthest member; a parameter then, not now.)
- **Net.** The route of the group's multicast flow (its spare id): East along the shim row from the source, forking
  North at each member column's shim, then up that column to its members.
- **Residual.** Unchanged: each core's point-to-point remainder rides its own column's shim and trunk on its native
  id, in every mode.

## 2. Interface

- aiecc: `--ctrlpkt-span-groups=<groups>`. It is valid only with `--ctrlpkt-multicast=span` and
  `--reconfig-method=ctrlpkt`, and not together with `--ctrlpkt-span-src-col`.
- Pass option: `span-groups=<groups>` on `-aie-generate-column-control-overlay`. aiecc appends it to the pipeline
  only when it is set, so an unset option leaves the pipeline string byte-identical.
- Syntax: groups separated by `/`, each `a-b` or a single column `a` (`0-3/4-7`, `0-1/2-5/6/7`). There is no `;` (a
  shell command separator in an unquoted make recipe) and no `,` (it splits make's `$(if ...)` arguments).
- Unset means today's `span`: one group of every core column, sourced at the lowest core column or at
  `--ctrlpkt-span-src-col`. That path stays byte-identical.
- Rung knobs: `SPAN_GROUPS` in rungs 17 and 19, passed through like `SPAN_SRC_COL`. Rung 17 also gains `SPAN_SRC_COL`,
  which it lacks today.

## 3. Semantics and validation

- **Membership is explicit.** A group folds the real cores of its own columns only. A source column's cores join the
  source's own group, never another group they are merely adjacent to.
- **Columns in no group.** Their cores get per-tile delivery (identity groups, as `off` does). That is the last rung of
  the spec's fallback ladder (§3 step 4), so it is a legitimate state, not an error.
- **Several groups per source shim.** With the source fixed at each group's lowest column and groups disjoint, this
  cannot arise yet. The overlay still folds one group per group sourced on a leg, never "every core on the leg", so a
  later source parameter does not silently merge groups.
- **Rejected, each with a message naming the group string:**
  - a malformed string;
  - a column outside the device;
  - overlapping groups, since a tile carries one `ctrl_pkt_mcast_group` stamp;
  - a range with `a > b`;
  - a group with fewer than two real cores (it would otherwise degrade silently to per-tile);
  - the option without `multicast=span`, or together with `span-src-col`.
- **Spares.** One per group, from the Phase B1 picker; each group's flow exists before the next pick, so the spares are
  distinct. At 8 columns the rung 17 matmul leaves 11 free ids (7-14, 24, 25, 28), enough for 8 groups.
- **Source stamp.** `ctrl_pkt_mcast_src_col` is set per group, and only on members outside the source column, as
  today. A group whose members all sit in its source column carries no stamp. So width 1 (`0/1/.../7`) must reproduce
  `column` mode's artifacts byte for byte. That is a regression oracle, not a promise: the reviews found the only
  difference is this stamp.
- **Provenance.** The overlay records the resolved, canonical group string as a device attribute
  (`ctrl_pkt_span_groups`), so an artifact says which groups built it. The rung 19 tools read the spares from the
  stamps, not from the command line.

## 4. The net: shim row, then up

- **Mechanism.** It uses the pinning seam (`AIEPinControlOverlay`). For multicast flows, the demand field that
  adaptive pinning already builds also forbids East/West links at every row above the shim. The router keeps choosing
  channels and merging the vertical legs into each column's trunk. Only the horizontal legs are confined to the shim
  row. Point-to-point flows and data are not affected.
- **Scope.** The constraint applies only when `span-groups` is set. Unset `span` keeps the router's free choice, so its
  arms stay byte-identical (G0), including those whose net today runs along a core row.
- **Why the shim row.**
  - On every design decoded so far, data never uses the shim-row East/West links (decision session), and memtile
    channels are locked North/South.
  - The multicast competes with nothing there, and the vertical legs reuse the trunks.
  - The measured eight-column `span` already takes this shape. The builds that went along a core row or over the top
    did so only because the router was free to.
- **Other shapes** (a core-row bus, routing around data) are later ablations against this baseline, not options now.
- **Check.** An offline check fails any multicast route with an East/West hop above row 0. It is shown red on an
  unconstrained build that has one (rung 19 `span` 4x1 routes along core row 2).

## 5. Delivery order

- Unchanged: dedup keys groups by (source, spare), and the lowering drains prefixes one source shim at a time
  (`AIECtrlPacketToDma.cpp`, `prefixBySrc`).
- With contiguous groups on shim-row nets, different groups' trees share no switch arbiter. Draining their prefixes
  concurrently would then be safe, and serializing them penalizes the middle widths.
- Relaxing the drain is a separate, later increment, gated on the wormhole check showing the trees disjoint with data
  included (spec §5). This spec does not change the drain.

## 6. Harness defect fixed alongside

The rung Makefiles never rebuild the ELF when only a compile knob changes. `CTRL_MCAST`, `SPAN_SRC_COL`, `PIN` and
`PARALLEL_SHIMS` reach aiecc, but the ELF rule depends only on the design files and `.genflags`, which covers gen.py
flags only. Measured 2026-09-23: a copy of a `span` build dir, run with `CTRL_MCAST=column`, did zero build steps and
kept the `span` artifact. A compile-flags stamp beside `.genflags` must rebuild on any aiecc flag change and on
nothing else. Otherwise a search that reuses a build dir gets stale artifacts silently.

## 7. The research question this enables

Width sweep on the 8-column matmul (rung 17), with contiguous equal groups: w = 1 (`column`), 2, 4 and 8 (`span`).
Unequal splits come later. Per width, three quantities:
- DRAM prefix copies (8/w);
- control payload bytes;
- per-reconfiguration latency, correctness-gated with the clock pinned (the parked `lab-ctrl-mcast-latency`
  instrument).

Bytes alone only restate that wider is smaller. The question is whether latency follows bytes, or shim parallelism and
phases dominate. Serialized prefix phases (§5) are a known bias against the middle widths, so the sweep is read with
that bias stated, or run after the drain relaxation.

## 8. Falsifiers (each shown able to go red)

| id | falsifier |
|---|---|
| G0 | unset option: every existing `span` and `column` arm of rungs 17 and 19 byte-identical (`artifact_diff.py`), and the lit corpus unchanged |
| G1 | on rung 17 at 8 columns: width 1 (`0/1/2/3/4/5/6/7`) reproduces `column`'s binaries byte for byte; width 8 (`0-7`) reproduces unset `span`'s binaries, whose net already runs along the shim row there (measured, `b1_r17_c8_span_ps1`) |
| G2 | each rejection in §3 fails loudly in a lit test (`not aie-opt`), including overlap and the fewer-than-two-cores case |
| G3 | two groups (`0-3/4-7`) on rung 17 at 8 columns: two spares, two source shims, the oracle, wormhole and reach green, every multicast route on the shim row (§4 check red on an unconstrained route), then device PASS on both schedules |
| G4 | the compile-flags stamp: changing only `CTRL_MCAST` in a build dir rebuilds; repeating the same flags does not |

## 9. Not in this spec

- Choosing the source per group (minimum hops; the user's intended later rule).
- Non-contiguous groups, or several groups per source.
- The class split (spec step 2). Its gate designs come from whatever the group builds overflow.
- The drain relaxation (§5), and the width sweep's latency campaign (§7). Both are later plans that build on this one.
