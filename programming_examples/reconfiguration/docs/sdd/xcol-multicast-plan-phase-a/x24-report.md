# x24 report: v2/v2c attribution (Exp 2) and the canonical upstream router (Exp 4)

Date 2026-09-23. Read-only. No repo edit, build, checkout, stash or device command.
Binaries: `$TMPDIR/aie-opt.t4` (HEAD router) and `$TMPDIR/aie-opt.t5join` (HEAD plus join-on-destination
and the flowStamp own-fan-out change that is in the working tree, see `$TMPDIR/t5v2/join.diff`). Scratch:
`$TMPDIR/t5v2/` (`$TMPDIR` = `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp`).

Note on t5join: the working-tree diff it was built from (`git diff HEAD -- lib/.../AIEPathFinder.cpp`,
saved as `t5v2/join.diff`) holds **both** the addFlow join **and** an `accountEdge(..., flowStamp)` change
that lets a flow's own id stamp through ("An id stamped by this same flow (flowStamp) is not a
collision"). I did not check whether `aie-opt.t5join` was built before or after that second hunk went in.
The results below (a group-(b) cell still overflows on t5join) suggest the binary does not fix (b) for
the case here, or does not have the hunk. Treat "t5join" as "join plus whatever that binary holds".

## Experiment 2: v2_pin and v2c_pin

### How v1 / v2 / v2c / vn were made (audit r5, `tmp/audit/r5_split/`)

All four come from `base_pin.mlir` (every control flow pinned to its captured tree) via `mkv1.py`
("move [packet_flow(28)'s] source to <newsrc> and drop its pin ... Optional pin override: a replacement
array for the class (V2)"). Each rewrites `packet_flow(28)` (the class) in all 3 devices ("rewrote 3").
`diff` against `base_pin.mlir` and against `v1_pin.mlir` (`t5v2/diff_*.txt`) gives:

| input | class 28 source | class 28 pin | class dests |
|---|---|---|---|
| base | (0,0) DMA:0 | captured trunk tree | 8: (0,2)-(0,5), (1,2)-(1,5) TileControl |
| v1 | **(0,1) memtile South:2** | dropped: the router routes it | 8 |
| v2 | (0,1) South:2 | hand pin, 9 tiles, forks at (0,1) | 8 |
| v2c | (0,1) South:2 | hand pin, 5 tiles, column 0 only | 4: (1,x) dests removed |
| vn | (0,0) South:3 (shim fork) | hand pin, 10 tiles | 8 |

So v2 is "v1 with a hand-written fork tree", and v2c is "v2 cut down to column 0". The v2 pin, decoded
(`t5v2/dec_v2.txt`, decpin.py -a):

```
SRC (0,1) South2  tiles=9
    (0,1): South2->North1            <-- memtile, channel 2 -> 1
    (0,2): South1->North0, South1->TileControl0, South1->East1
    (0,3): South0->North2, South0->TileControl0, South0->East0
    (0,4): South2->North1, South2->TileControl0, South2->East0
    (0,5): South1->TileControl0, South1->East0
    (1,2)..(1,5): West*->TileControl0
```
v2c is the same tree without the East branches and (1,x) (`dec_v2c.txt`): `(0,1): South2->North1` as well.

### Result: v2/v2c have no over-capacity cell at all. They are class (c), a connectivity rule, not accounting

```
$ aie-opt.{t4,t5join} --mlir-disable-threading --debug-only=aie-pathfinder --aie-create-pathfinder-flows v2{,c}_pin.mlir
t4     v2  rc=1 unable=3 toomuch=0     t5join v2  rc=1 unable=3 toomuch=0
t4     v2c rc=1 unable=3 toomuch=0     t5join v2c rc=1 unable=3 toomuch=0
```
`cells2.py` (per findPaths run: iteration count and the final iteration's over-capacity cells), from `t5v2/cells_final_all.txt`:
`v2 t4 run0/1/2: iters=0`, and the same for t5join and for v2c. The log goes straight from
`---Begin Pathfinder::findPaths---` to `error: Unable to find a legal routing` (`v2.t4.err:66-67`).

Cause, from source reading plus two probes:
- `AIE2TargetModel::isLegalTileConnection`, memtile case (`lib/Dialect/AIE/IR/AIETargetModel.cpp:1114-1118` at HEAD):
  `South/North -> South/North` is legal only when `srcChan == dstChan`. `(0,1) South2->North1` is illegal,
  so `initialize()` marks it `Connectivity::INVALID` (`AIEPathFinder.cpp:310-314`).
- `reservePinnedControlMasters()` runs first in findPaths (`AIEPathFinder.cpp:946-947`). For control's own row
  on each pinned master it checks `if (sb.connectivity[i][col] == Connectivity::INVALID) return false;`
  (`:585`), so findPaths returns `std::nullopt` before iteration 0, and the caller emits "Unable" (`:182`).
- Probe s1 (`t5v2/v2{,c}_s1.mlir`): the class source becomes memtile South:1 and the (0,1) cell becomes
  South1->North1 (channel kept). Everything else is identical. **rc 0 on both binaries, every device
  `iters=1 final_illegal=0`.** The rest of the hand tree is feasible.
- Probe s3 (`t5v2/v2_s3.mlir`): only `(0,1) South2->North1` becomes `South2->North2`, and the tree is left
  discontinuous on purpose. It now enters iterations (t4: 1002 iteration banners). t5join finishes findPaths
  and then fails with "could not be routed ... incomplete routing", as expected for a broken tree. So that one
  cell is the only thing that stops v2 before findPaths.

Verdict: v2 and v2c fail on the **memtile channel lock**. It is a real constraint of the toolchain connectivity
model (the r5 audit already recorded it: "A fork at the MEMTILE (0,1) is ILLEGAL ... AIETargetModel.cpp:1114-1118;
toolchain connectivity table, hardware unverified"). It is not (a) and not (b). Per class: (a) 0 cells, (b) 0,
(c) 1 (an illegal crossbar cell, not over-subscription). No fix to group assignment or accountEdge can make
v2/v2c route. The hand pin itself is illegal.

### Follow-up: the legal re-pin of the same fork (probe s2) shows only (a) and (b)

`v2{,c}_s2.mlir`: the class keeps (0,1) South:2 but rides `South2->North2` (the only legal memtile exit), so it
enters (0,2) on South2, the trunk's physical stream. The rest of the tree is unchanged. Final-iteration cells:

| input | binary | main | @sequence_config | @ctrl_pkt_overlay |
|---|---|---|---|---|
| v2_s2 | t4 | (0,2) S2->TC0 u=2 | (0,1) S2->N2, (0,1)N2->(0,2)S2 link, (0,2) S2->TC0 | (0,2) S2->TC0 |
| v2_s2 | t5join | (0,2) S2->TC0 | (0,2) S2->TC0 | (0,2) S2->TC0 |
| v2c_s2 | t4 | same as v2_s2 t4 | same | same |
| v2c_s2 | t5join | (0,2) S2->TC0 | (0,2) S2->TC0 | (0,2) S2->TC0 |

The cells are attributed as follows. Groups come from `t5v/sim.py` on `v2_s2.mlir` (`t5v2/sim_v2s2.txt`); the
router's per-iteration SwitchSettings are in `t5v2/v2s2_seq_lastiter.txt`.
- `(0,1) South2->North2` and the link `(0,1) North2 -> (0,2) South2`, @sequence_config on t4 only: **(a)**.
  sim "old": data flow 0 at (0,0) DMA:0 opens group 0, the trunk ids take the same-source early return into
  group 0, and class 28 gets group 3. The two trees share these cells across groups. Both cells are gone on t5join.
- `(0,2) South2->TileControl0` u=2, in every device and on both binaries: **(b)**. In the main and overlay
  devices, sim puts 27 and 28 in the same group (1) even under "old". Both trees fan out of the single slave
  (0,2) South2: trunk `South2->{North4, TileControl0}` and class `South2->{North0, TileControl0, East1}`. The first
  branch stamps the row with the flow's id, the TileControl0 branch then sees its own id as present (circuit +1),
  and the group-mate plus the end-of-group fixup (`AIEPathFinder.cpp:1160-1168`) makes 2. Physically this is one
  packet stream: one slave, one master, two ids. It is not a hardware conflict.
- (c) genuine over-subscription: **none**. Transient (1,3)->(1,2) South-link cells in early @sequence_config
  iterations are gone by the final iteration.

For comparison, final-iteration illegal-edge counts per run (main / seq / overlay): v1 t4 13/26/13, t5join
13/13/13; vn t4 7/27/7, t5join 7/7/7. The join removes only the extra @sequence_config cells, the same pattern as
s2. The per-cell lists are in `t5v2/cells_final_all.txt`.

## Experiment 4: the canonical upstream router (gh-upstream/main 661e5b6b1)

Key fact: since the merge-base af819a802 (2026-08-28), upstream touched `AIEPathFinder.cpp` in **one** commit,
776c60873 (#3711), and only in `addFixedConnection` (`git diff af819a802f gh-upstream/main -- AIEPathFinder.cpp`
is 104 lines, `t5v2/up_pf_since_mb.diff`). The "~643 lines" HEAD-vs-upstream difference is almost all **our**
fork's additions (accountEdge factoring, pinning, replay, consolidation) seen in reverse.
`git log af819a802f..gh-upstream/main -- AIEPathFinder.cpp AIECreatePathFindFlows.cpp AIEPathFinder.h` lists
776c60873 (#3711), 103244753 (#3702) and 18b589d3f (#3701, maybe_unused only).

1. **Group assignment: unchanged.** Upstream `AIEPathFinder.cpp:306-351` (`gh-upstream/main`). The same-source
   loop `:310-318` appends the destination and `return`s with no destination comparison and no group merge.
   New flows (`:325-345`) take `existingId` on the first src/dst match and otherwise
   `packetGroupId = std::max(packetGroupId, existingId)` then `++`. That is max-id, and there is no merge of
   groups that both touch the new destination. e01's partition (trunk ids kept in data flow 0's group through the
   same-source return, class in a new group) **would still happen**. Caveat: upstream has no pinned routes, so
   whether the unpinned trees would then collide on a cell is untested.
2. **Capacity accounting: unchanged, #3472 stamp present.** No `accountEdge` exists upstream; the logic is inline
   in findPaths `AIEPathFinder.cpp:750-777`. `sameGroupUnseen` requires `packetIds[i][j].count(*packetId) == 0`,
   and `:757-764` stamps the whole row k==i and column l==j with the group and id. This is the fbd862450 (#3472,
   2026-08-04) code, an ancestor of both our merge-base and upstream. The end-of-group fixup is `:789-799`
   (`packetFlowCount > 0` -> `usedCapacity++`). So upstream also counts (i) a flow's own second fan-out branch from
   one slave (its id is already stamped on the row) and (ii) any cross-group share as circuit use (`else
   usedCapacity++`, `:772-774`). There is no flowStamp or other own-flow exemption. On the Dijkstra path the
   own-fan-out case is partly masked, because the back-trace stops at an already-processed node (`:728`), so a
   shared trunk edge is not re-counted. The intra-switch cell into a second master is still a new (i, j'), whose
   row i carries the flow's own id. So (b) is reachable upstream in principle, but I only showed it with pinned
   replay (a fork-only mechanism).
3. **amsel allocator: all three Task 4 defects are still present upstream** (`AIECreatePathFindFlows.cpp` @gh-upstream/main):
   - first overlap wins: the scan `:1164-1198` `break`s on the first amsel with `hasOverlap`, and there is no
     separate exact-match pass. A partial entry met before the exact one makes a new msel. Ours (9eb7dcb18) runs an
     exact-set pass first.
   - silent skip: `assignPortsToAmsel` `:1072-1093` still does `LLVM_DEBUG("Skipping port ...") continue;` for a
     port on another arbiter. Ours returns `emitOpError("packet flow cannot reach master port ...")`. Upstream's
     later check `:1306-1325` ("assigned to multiple arbiters") cannot see a port that was skipped. #3708
     (d11716469) adds `MasterSetOp::verify` "a master port can only be tied to one arbiter", which catches a
     mixed-arbiter masterset but not a dropped branch.
   - unchecked -1: the partial-match branch `:1257-1262` calls `getNewUniqueAmselPerArbiterID` and passes the result
     straight to `assignPortsToAmsel` with no `INVALID_AMSEL_VALUE` check. The lambda (`:1030-1043`) does emit
     "has used up all its msels", but the pass continues with amsel -1. The no-match branch *is* checked
     (`:1218-1219`, `:1225-1233`). Ours checks both.
   - One new thing is upstream-only: #3702's hazard-aware `getNewUniqueAmsel` (`:980-1027`, `arbiterHazard`
     `:923`, `warnSharedArbiter` `:970`) and a `reservedAmsels` seed (#3711, `:1109-1122`, also checked in
     `:1037`). Our fork does not have them.
4. **Other upstream commits bearing on (a), (b), pinned/replayed routes or control overlays:**
   - 103244753 #3702: arbiter deadlock avoidance in amsel allocation (StallShape/RelayedCycle/DirectCycle), reads
     BD lengths, warns when forced to share. Relevant to wormhole/arbiter safety for control multicast. It does not
     touch (a) or (b).
   - 776c60873 #3711: routing passes idempotent. It covers addFixedConnection validating broadcasts and reserving
     masterset outputs, pinned `mask` on packet_flow with cube-aware `avoidCubes` in the rule cover (other groups'
     claims on the same slave, which bears on the audit's "trunk cube swallows the split id" / step 3a), the
     `is_ctrl_pkt_overlay` guard against a second overlay, and aie-find-flows lifting. No group or accounting change.
   - 95b3d1ccc #3710: `DeviceOp::verify` rejects a duplicate flow/packet_flow (same id, src set, dst set), and the
     overlay pass adopts attributes onto an existing identical control flow instead of re-emitting it. Relevant to
     re-keyed/duplicated control classes.
   - d11716469 #3708: `MasterSetOp::verify` single-arbiter check (backend diagnostics).
   - 18b589d3f #3701: maybe_unused only.
   - Upstream has no `ctrl_pkt_pinned_route`, pinRoute or replay (`git grep` on gh-upstream/main lib/include finds
     nothing). Pinned/replayed control routes and cross-column control multicast are fork-only, and there is no
     upstream counterpart to compare.
5. **Bottom line** (all from source reading. I could not build or run upstream):
   - (a) group partition (max id, same-source return, no merge): **still present upstream**, unchanged since #3472's era.
   - (b) own fan-out / row-column stamp counted as circuit (plus cross-group share = circuit): **still present
     upstream**, same #3472 code, inline in findPaths. How often it fires without pinning is unmeasured.
   - Task 4 (exact-match first, fail on another arbiter's port, check the -1): **none fixed upstream**, all three
     still present. Upstream's #3708 verifier and #3702 hazard logic are adjacent, not equivalent.

## Caveats
- v2/v2c's (c) verdict rests on the toolchain connectivity model (memtile same-channel lock), not on hardware.
- The s1/s2/s3 probes are my constructions (`t5v2/*_s{1,2,3}.mlir`), not audit inputs. Group ids come from the
  sim.py emulator, not from router prints (these binaries have no group debug print).
- What `aie-opt.t5join` contains beyond the join (the flowStamp hunk) is not verified. See the note at the top.
- Experiment 4 is source reading only.

## Files (`$TMPDIR/t5v2/`)
`v2{,c}.{t4,t5join}.{out,err}`, `v2{,c}_s{1,2}.mlir` and `v2_s3.mlir` with logs, `cells.py`/`cells2.py`,
`cells_final_all.txt`, `dec_v2{,c}.txt`, `sim_v2s2.txt`, `v2s2_seq_lastiter.txt`, `diff_*.txt`, `join.diff`,
upstream copies `PF_up.cpp`, `CPF_up.cpp`, `PFh_up.h`, `up_pf_since_mb.diff`, `c37{02,08,10,11}.diff`, `up_log_*.txt`.
