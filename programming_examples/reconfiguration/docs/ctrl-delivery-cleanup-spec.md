<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Removing avoidable overhead from in-band control delivery (design spec)

**Status.** 2026-09-25, for user review. Decisions (user, 2026-09-25): G1 is in, as an opt-in with a compiler-proved
precondition; N4 (kernel re-sends) gets its own spec after this one. An independent coverage audit
(`.superpowers/sdd/ctrl-mcast-plan-a0/overhead-coverage-report.md`) extended and corrected the inventory; its items are
rows N1-N8 and the corrections are folded into the designs.

**Why.** The paper's ablations must measure every feature at its best, and an offline audit
(`.superpowers/sdd/ctrl-mcast-plan-a0/audit-mcast-overhead-report.md`, recorded in rung 20's README) found
emitted operations that no hardware constraint forces. Some are span-only (they make span slower than it needs to
be); others are paid by every delivery mode, shim-parallel `off` included, so removing them speeds up the baseline too.

**Terms.** An *epoch* is a group of control transfers (BD chains) in flight together between two waits; a *drain* is
the wait that ends it (one `npu.sync` per chain). A shim-parallel configuration has a config epoch, an enable epoch,
and a teardown epoch; span adds a prefix epoch; serial delivery makes every transfer its own epoch.

## Inventory and scope
Per 8-core llama GEMV configuration under shim-parallel `off` unless stated (audit counts, read from the built
artifacts). Values are not estimated here: the per-drain and per-op unit costs are not measured.

| # | overhead | who pays | size | this spec |
|---|---|---|---|---|
| 1 | span's source-column drain | span | 193 drains / token | **in: S1** |
| 2 | span's member-column drain | span | same epoch | **in, gated: S2** (order-aware deadlock check first) |
| 3 | enable-epoch drain | every mode | 1 / config (290 / token) | **in: G1** (opt-in, compiler-proved precondition; user) |
| 4 | one sync per chain vs one multi-column sync per epoch | every mode | 26 syncs / config | **investigate: V1** (hardware support unverified) |
| 5 | teardown epoch's drain at the end of each entry | every mode | 1 / config | **investigate: V2** (whether the next dispatch already orders it) |
| 6 | repeated `maskwrite32` (same controller id per channel) | every mode | 26 / config | **in: G2** |
| 7 | `blockwrite` + `address_patch` per BD | every mode | 104 + 104 / config | **investigate: V3** (resident control BDs, bounded by shim BD slots) |
| 8 | span's rerouting of existing flows | span | +1480 BDs / token | **in: S3** |
| 9 | serial `off` skips the tile sort | serial | 287 vs 128 transfers (rung 18) | **in: K1** (a sort knob, for the ablation; default unchanged) |
| 10 | duplicated content across tiles | multi-core | 42-65% of words | done (multicast) |
| 11 | span's flat grouping loses within-column dedup | span | gemv_kv 11905 vs 5017 words | **in: S4** |
| 12 | packet headers | every mode | 45-57% of words | out: hardware limit (<= 4 data words / packet) |
| 13 | merging consecutive-address writes | every mode | 0.1-0.3% of words | out: negligible |
| 14 | teardown clears the next configuration rewrites | every mode | 63% of teardown words | out: runlist-order-dependent |
| 15 | per-configuration dispatch floor | every method | unmeasured | out: measured by the evaluation spec first |
| 16 | issue + drains between computes | every mode | — | out: a separate effort (lock-sequenced on-device delivery), gated on measurement |
| 17 | the self-clear teardown itself | every mode | — | out: entry independence is a design choice |
| N1 | the overlay's shim-mux enables re-emitted in every configuration, every column (`AIERT.cpp` :877-895 has no `skipCtrlPktOverlay` check; the switchbox paths do) | every mode | 2576 writes / token; 967 chains whose only content is the mux write; 4835 TXN ops / token (6.3%) | **in: G3** (a bug fix) |
| N2 | writes overwritten later in the same configuration (lock zero-then-init, mux/demux read-modify-write) | every mode | ~2.2% of payload | **in, gated: G4** (each overwritten write shown to be state, not an action) |
| N3 | config words equal to what the tile already holds from the previous configuration (PM, core BDs 81%, memtile BDs 87% repeat) | every mode | 25% of config data words (~20% plain state) | out: runlist-order-dependent (the converse of item 14); a whole-runlist delta option is a later spec |
| N4 | program memory re-sent for kernels already streamed earlier in the token (PM = 70% of config data words; 94% of PM words are re-sends; each core's distinct kernels total 15.7 KB on 6 of 8 cores vs 16 KB PM) | every mode | the largest byte lever | out: its own spec after this one (user); design-dependent (kernel residency / PM allocation); a finding for the paper |
| N5 | `main:init` (overlay PDI reload) dispatched every token; the teardown is said to "consume" the overlay but no code path found does | every token | 1 / token (cheap) | **investigate: V4** (an unexplained state dependency) |
| N6 | the host syncs all 322 parameter scratchpads per token; 32 entries read one (amd-iron runlist callable) | every token, host side, outside the timed dispatch | 322 syncs / token | **in: H1** (amd-iron; generic) |
| N7 | each column delivers control on one of its shim's two MM2S channels | every mode | — | **investigate: V5** (channel occupancy by data; gains unverified) |
| N8 | every control BD pays its own DMA start-up | every mode | 80 control BDs / config | **investigate: V5** |

## Designs

### Correction that applies to every drain removal (S1, S2, G1)
Removing an await is not enough: the push must also stop issuing its completion token, or the orphaned token
satisfies the next entry's first sync on that channel early (a silent ordering hole). Every drain removal drops the
await and the token together, and the order oracle checks for tokens with no matching sync and syncs with no token.

### S1 — span: the source column's residual follows the prefix without a drain
- Today (`AIECtrlPacketToDma.cpp:704-733`, `emitPhase`): a rest chain waits for the prefix batches if its source
  column holds a tile of a prefix tree. Under span the source column (col 0) and the member column (col 1) both wait.
- Change: a rest chain whose shim channel is the prefix's own shim channel is appended to the prefix chain (stream
  order sequences it, as in column mode), not deferred behind the drain. Other columns keep the current rule until S2.
- Argument: one shim MM2S channel delivers its chain's packets in order; the residual's switch writes land on switches
  the prefix worm has already left (the source column's own switches).
- Proof obligations: the lowered stream has one fewer epoch per affected configuration; deliver.py (order oracle)
  PASS; wormhole.py SAFE; device PASS on every changed arm.

### S2 — span: the member columns' residuals ride the prefix epoch (gated)
- Content allows it (0 residual addresses appear in the prefix, on every member). Safety is unproven: the existing
  wormhole check ignores acquisition order and reports cycles at (1,3)-(1,5) arbiter 5 when the epochs are merged.
- Step 1 (instrument): an order-aware deadlock check: worms that acquire shared arbiters in the same order do not
  form a cycle; it must go RED on a planted opposite-order pair and GREEN on a same-order pair, and agree with the
  current check on every shipped arm that has no ordering question.
- Step 2 (evidence): decode which switch ports each member residual writes; a residual write to a switch the prefix
  worm is still traversing (a route it depends on) keeps the drain.
- Change only if both are clean; otherwise S2 is recorded as forced (a result, with the cycle or port named).

### S3 — span: route the prefix on top of the `off` routing
- Today adding span's cross-column prefix flow reroutes 43 of 48 switchboxes on llama's op1 (column: 13 of 48), a
  pathfinder side effect that adds control BDs (switch-config writes) to every configuration.
- Change: route the multicast prefix flow after the existing flows are fixed at their `off` routes (incremental
  routing of the added flow), falling back loudly — never silently — if it cannot fit.
- Proof obligations: switchbox diff vs `off` limited to the prefix tree's switches; BDs / token no higher than
  column's where the prefix is common; rules <= 4 per port; all gates; device PASS.

### S4 — span: a two-level prefix (cross-column, then per-column)
- Today span dedups one flat positional prefix across all members; where columns diverge early it sends almost
  nothing once (union gemv_kv: 11905 words vs column 5017).
- Change: dedup in two levels — the prefix common to all members across columns (span's multicast), then each
  column's further common prefix (column's multicast), then per-tile residuals — so span never ships more than
  column. Column mode is the special case with an empty cross-column level.
- Order constraint kept: every member's prefixes land before its residual; BD boundary == packet-id boundary.
- Proof obligations: words span <= column on every build in the regression set (a new offline check, shown red on
  today's gemv_kv); oracle order check; all gates; device PASS.

### G2 — every mode: write a channel's controller id once
- Today every token-issuing push is preceded by a masked write of the controller id into bits 12:8 of that shim
  channel's control register (`AIEDmaToNpu.cpp` ~:185-207), with the same value each time.
- First verify it is state, not an action: read the register reference for that register and field; show on device
  (a positive control) that a sequence with the repeats elided still returns every token and delivers. Only then:
- Counts (coverage audit): 7637 maskwrites per llama token (control and data pushes), only 16 distinct
  (register, value) pairs; each is a read-modify-write on the command processor.
- Change: within one runtime sequence, elide a masked write whose (tile, register, mask, value) equals the last one
  written there, provided nothing else writes that register in between.
- Proof obligations: op counts drop by the predicted amount; every build otherwise identical in its payload; device
  PASS on every changed arm (all of them: every mode changes).

### G3 — every mode: skip the overlay's shim-mux enables when delivering over the resident overlay (bug fix)
- Today `AIERT.cpp` skips overlay-tagged switchbox connections, master sets and packet rules under
  `skipCtrlPktOverlay` (:781, :793, :851), but its `ShimMux` loop (:877-895) re-emits the overlay's shim-mux port
  enables for every configuration in every column (2576 writes / token on llama; 967 chains carry nothing else).
- Change: apply the same `is_ctrl_pkt_overlay` skip to shim-mux connections; a chain left empty is not emitted.
- Proof obligations: a lit test red on today's emission; per-configuration payload drops by exactly the overlay mux
  writes; the overlay itself still carries them (`main:init`); every build changes -> device PASS on every arm.

### G4 — every mode: drop writes overwritten later in the same configuration (gated)
- Today ~2.2% of payload is written and later overwritten within one configuration's stream (lock zero-then-init,
  mux/demux read-modify-writes).
- First classify each pattern from the register reference: a later write supersedes an earlier one only for plain
  state; lock writes and anything with side effects (actions) are kept unless shown equivalent. Only proven-state
  patterns are elided.

### H1 — amd-iron: sync only the parameter scratchpads a dispatch reads
- Today the runlist callable syncs every entry's parameter scratchpad each token (322), though 32 entries read one.
- Change: sync only scratchpads of entries that read runtime parameters. Host-side; reported with the token wall time.

### K1 — a tile-sort knob for serial delivery (ablation support)
- Today the sort runs only with shim-parallel delivery or multicast (`IRTransforms.h:1203`), so serial `off` is the
  only unsorted arm, which confounds every serial contrast.
- Change: `--ctrlpkt-sort-tiles=auto|on` (auto = today's rule; on = sort always). Default unchanged; a measurement
  knob for the evaluation's ladder, not a behaviour change. Credit the batching idea to upstream #2604; state how this
  branch's sort pass relates to it after reading both.

### G1 — the enable-epoch drain (opt-in, precondition proved by the compiler)
- Today (`AIECtrlPacketToDma.cpp:735-748`) enables are issued only after every config chain has drained: "the one
  load-bearing barrier". Appending each column's enable to its own config chain removes 290 drains per llama token,
  but is safe only if every core's first action waits on host-fed data (so no core runs before its column is fully
  configured) — a property of the design, not of the hardware.
- Change: opt-in `--ctrlpkt-merge-enable`. With it, each column's enable is appended to that column's own config
  chain (no enable epoch), and the drain's await and its completion token are both dropped (the token correction).
- Precondition, proved per configuration by the compiler before it merges: every enabled core's first blocking action
  acquires a lock that only host-fed data (a shim S2MM/MM2S leg of the data path that starts after the delivery
  epochs) releases, so no core can run before every column's configuration has landed. The proof reads the core
  program's first lock acquisition and the data path's lock releases. If it cannot be proved for a configuration,
  the compiler keeps the enable epoch for that configuration and says why (a remark per configuration, an error only
  if the user asked for strict mode).
- Default off: every existing build byte-identical. Proof obligations: the precondition checker goes red on a planted
  core that starts without waiting on host data, and green on rung 18/19/20 cores that do; with the option on, one
  epoch fewer per proved configuration; all gates; device PASS on every arm the option is measured on.

### V1-V3 — investigations before any design
- V1: does the command processor support one sync covering several columns' chains? The instruction format has a
  MERGE_SYNC opcode and column/row counts on every sync (coverage audit); note the per-config syncs include the 8 data
  awaits. Read the op's semantics; a positive control on device before any use.
- V2: is the teardown epoch's drain already ordered by the next dispatch (runlist semantics)? Read the runtime and
  firmware contract; a device control.
- V3: can control BDs be resident in the overlay (written once, then only patched and pushed)? Count shim BD slots
  against live control + data BDs per configuration; a feasibility table. Also: the address_patch is forced by buffer
  addresses, not by one-BD-per-packet-id; the ELF already carries 24583 load-time relocations — whether the per-token
  patch ops are redundant with them is part of V3.
- V4: why `main:init` (overlay PDI reload) runs every token: find what state the teardown leaves that needs it, or
  show it is not needed (a device control).
- V5: control on the second shim MM2S channel, and per-BD DMA start-up cost: occupancy by data per shim channel;
  whether fewer, larger control BDs are possible within one-BD-per-packet-id.
- Each ends in a verdict (feasible, infeasible, unknown) with evidence; a feasible one becomes its own spec.

## Coverage audit additions
Folded in above: rows N1-N8; designs G3, G4, H1; investigations V4, V5; the token correction for every drain removal;
corrected counts for items 4, 6 and 7. Items 9 and 14 were confirmed. Magnitudes quoted in time elsewhere (e.g.
~0.34 ms / token for N1) use an unmeasured ~70 ns per op and are not claims.

## Order and decomposition
One spec, three plans, each ending with its own device verification and records:
1. **Plan 1: generic fixes and measurement knobs** — G3 (the shim-mux bug; largest by op count), G2 (maskwrite, after
   its state-not-action check), G4 (gated dead writes), K1 (sort knob), H1 (amd-iron scratchpads), and the
   investigations V1-V5 (each a verdict; any feasible one becomes its own spec). Every mode's builds change, so the
   device verification covers every arm; the evaluation campaign can start from here.
2. **Plan 2: span** — S3 (routing on top of off) and S4 (two-level prefix) first, since they change what S1/S2 see;
   then S1; then S2's order-aware deadlock check and, if clean, the merge.
3. **Plan 3: G1** — the precondition checker, then the opt-in merge, measured on the arms where it is proved.
N4 (kernel re-sends) is its own spec after these (user).

## Constraints (every item)
- Parent constraints (`xcol-multicast-spec.md` §5): order (prefix before residual; BD boundary == packet-id boundary),
  co-resident routes, the congested regime as the design point, loud failures, device safety (serial path first;
  shim-parallel only where the deadlock check is green; `xrt-smi validate` before and after every batch; never pipe a
  device command).
- Identity is a measurement: every build a change touches is listed (`artifact_diff.py`), explained, gated and
  device-run; an unexplained change is a defect.
- Done means a device PASS on every changed arm (rungs 17, 18, 19, 20 and the llama arms, as each change touches them).
- Default power mode only; latency effects measured interleaved and paired under the frozen protocol (rung 17 README).

## Verification and measurement
- Per item: a lit test that goes red on today's lowering and green after; the predicted op / epoch / BD / word counts
  in the emitted artifacts; deliver.py, wormhole.py (and S2's order-aware check), reach.py; device PASS.
- Latency, reported not gated: rung 18 8x4 (pure reconfiguration) and llama (322 configs/token), before vs after,
  paired, per item where it changes timing.

## Falsifiers
| id | falsifier |
|---|---|
| FS1 | S1's lowering keeps the drain for the source column (count unchanged) — red on today's code |
| FS2 | the order-aware check is green on a planted opposite-order pair |
| FS3 | S3's switchbox diff vs off extends beyond the prefix tree |
| FS4 | span ships more words than column on any regression build |
| FG2 | a sequence with maskwrite repeats elided loses a token or a delivery on device |
| FK1 | `--ctrlpkt-sort-tiles=auto` changes any existing build |
| FG3 | a per-configuration chain still carries an overlay shim-mux write |
| FT1 | a drain removal leaves a token without a sync, or a sync without a token |
| FG1 | the precondition checker proves a planted core that starts without waiting on host data |
