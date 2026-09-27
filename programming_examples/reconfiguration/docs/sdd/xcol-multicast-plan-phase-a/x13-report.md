# x13: root-cause experiments on the packet router (defects (a) and (b))

Status: DONE. These were experiments only. Nothing is committed, and the tree is restored (see the end).
Scratch: `$TMPDIR/x13/` (`$TMPDIR` = `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp`).

## Verdicts

- **Defect (b), own-fan-out counting: CONFIRMED.** Patch (b) alone makes these route: ss4_pin (x4 `Unable` -> rc 0),
  a South:4 copy of the minimal ss3 repro (`Unable` -> rc 0), and t5v_v1_joinemu (x3 -> rc 0). It also moves ss3,
  vn and the ss3 repros past findPaths. The same inputs on the join alone (t5join, C) still say `Unable`.
- **Defect (a), group partition: CONFIRMED, but only partly sufficient.** The join (unscoped, or scoped to
  TileControl) routes e01_pin and repro_e01_shared_dest. With (b) it also routes v1_pin. The minimal no-shared-dest
  repros (repro_e01_min_nodest, repro_v1_min_nodest) fail on **every** variant. Two trees in different groups that
  share a cell but no destination are still refused; no patch here reaches that case (see Conclusions).
- **Legality:** every newly routed output passes all the checks below: at most one arbiter per master port, at most 4
  rules per slave port, no port both circuit and packet, and the delivery simulation (no MISS/EXTRA/LOOP/SAMEID). Every
  changed artifact is deliver PASS and wormhole SAFE. No variant "routes" by over-subscribing.
- The **residual ss3 / vn / t5v_vn_joinemu failure is not routing**. It is `packet switched source South3 cannot match
  another connect or masterset operation`: two packet_rules blocks land on the shim (0,0) slave South:3. That is the
  same failure vs_pin has today on t4 (the audit's "null" case). These inputs source the class at shim (0,0) South:3,
  which is the physical slave that shim DMA:0 enters through the shim_mux (`connect<DMA : 0, North : 3>`). ss4 is the
  same split sourced at South:4, and it routes. The alias is in the inputs, not in the router.

## Patch (b): semantics, and what #3472 protects

**What #3472 (fbd862450, "Fix packet flow channel sharing") guards.** Before it, two distinct packet flows with the
same id could merge onto one channel (one amsel) and then fan back out to both flows' destinations. The two id-0
streams were then delivered duplicated or indistinguishable, and deadlocked on hardware. The fix records the ids on
each shared cell. When a cell is shared, it stamps the id on the whole crossbar row (same slave) and column (same
master) of that cell. A second flow with the same id then finds the id present and is counted as circuit use: +1, and
+1 again from the end-of-group fixup, so over capacity. Regression test: `test/create-flows/same_id_shared_link.mlir`.
Two id-0 flows from different sources go to one mem-tile DMA:3, and each stream must keep its own amsel at the merge
tile.

**The defect.** The stamp has no notion of *which flow* put the id there. So a tree's own second branch out of a slave
port it already drives (same row, another master) finds its own id and is counted as circuit use. The replay of a
pinned route accounts every edge under one id, so every fan-out branch of a pinned tree does this.

**Patch (b) semantics.** `packetIds[i][j]` becomes a map from each id to the flow that stamped it. The key is the
per-flow `curStamp` of `findPaths`, which is unique per flow and iteration and is also the replay's stamp. When two
different flows stamp the same id on a cell, the entry is set to 0. In `accountEdge`, an id already on the cell is a
collision only if some **other** flow put it there (or several did). If this same flow put it there, the edge is
accounted as ordinary packet sharing: `packetFlowCount++`, and the group fixup turns that into one circuit slot per
cell. This covers the brief's two cases:
- **(i)** a flow's own re-use of a slave row for another fan-out branch;
- **(ii)** same-group sharing of that branch cell. It follows from (i): a group-mate's different-id share now only adds
  to `packetFlowCount`, so the cell costs 1, not 2. No separate change was needed.

**How #3472 is preserved.** A different flow carrying the same id meets a stamp that is not its own, so it is still
counted as circuit use. That keeps the #3472 over-capacity result in every case it covered.
`same_id_shared_link.mlir` passes on every variant. The delivery simulation found no SAMEID merge in any output.
router_diff shows patch (b) alone is **byte-identical to t4 over all 69 pathfinder lit files**.

### Full diff: `$TMPDIR/x13/b.patch`

```diff
diff --git a/include/aie/Dialect/AIE/Transforms/AIEPathFinder.h b/include/aie/Dialect/AIE/Transforms/AIEPathFinder.h
index 1a7caa0fd..1026dc1f3 100644
--- a/include/aie/Dialect/AIE/Transforms/AIEPathFinder.h
+++ b/include/aie/Dialect/AIE/Transforms/AIEPathFinder.h
@@ -16,6 +16,7 @@
 #include <array>
 #include <iostream>
 #include <list>
+#include <map>
 #include <optional>
 #include <set>
 #include <tuple>
@@ -59,8 +60,11 @@ using SwitchboxConnect = struct SwitchboxConnect {
   // only sharing the channel with the same packet group id
   std::vector<std::vector<int>> packetGroupId;
   // packet ids currently routed through each channel (and its crossbar
-  // row/column); a channel may be shared only among distinct ids.
-  std::vector<std::vector<std::set<int>>> packetIds;
+  // row/column); a channel may be shared only among distinct ids. Each id maps
+  // to the flow that stamped it (its per-iteration stamp), or 0 once two
+  // different flows have, so a flow's own fan-out is not taken for a
+  // same-id collision.
+  std::vector<std::vector<std::map<int, uint32_t>>> packetIds;
   // flags indicating priority routings
   std::vector<std::vector<bool>> isPriority;
 
@@ -78,7 +82,7 @@ using SwitchboxConnect = struct SwitchboxConnect {
                            std::vector<int>(dstPorts.size(), 0));
     packetGroupId.resize(srcPorts.size(), std::vector<int>(dstPorts.size(), 0));
     packetIds.resize(srcPorts.size(),
-                     std::vector<std::set<int>>(dstPorts.size()));
+                     std::vector<std::map<int, uint32_t>>(dstPorts.size()));
     isPriority.resize(srcPorts.size(),
                       std::vector<bool>(dstPorts.size(), false));
   }
@@ -314,7 +318,8 @@ private:
   // matrix cell (i, j). Shared by the Dijkstra trace and the pinned-route
   // replay so both consume a channel's capacity identically.
   void accountEdge(SwitchboxConnect &sb, int i, int j, bool isPriority,
-                   int packetGroupId, std::optional<int> packetId);
+                   int packetGroupId, std::optional<int> packetId,
+                   uint32_t flowStamp);
 
   // Replay a pinned flow's captured route: walk its intra-tile connections and
   // the implicit inter-tile hops (reconstructed with buildRoutingGraph's
diff --git a/lib/Dialect/AIE/Transforms/AIEPathFinder.cpp b/lib/Dialect/AIE/Transforms/AIEPathFinder.cpp
index 9145c2061..9173cd525 100644
--- a/lib/Dialect/AIE/Transforms/AIEPathFinder.cpp
+++ b/lib/Dialect/AIE/Transforms/AIEPathFinder.cpp
@@ -833,20 +833,29 @@ void Pathfinder::dijkstraShortestPaths(int srcId) {
 // hence a single shared implementation).
 void Pathfinder::accountEdge(SwitchboxConnect &sb, int i, int j,
                              bool isPriority, int packetGroupId,
-                             std::optional<int> packetId) {
+                             std::optional<int> packetId, uint32_t flowStamp) {
   sb.isPriority[i][j] = isPriority;
   // Packet flows in the same group may share a channel, but only if their ids
   // differ, so two same-id flows never merge onto a channel and then fan back
-  // out to separate destinations.
+  // out to separate destinations. An id stamped by this same flow (flowStamp)
+  // is not a collision: it is the flow's own tree fanning out from a slave
+  // port it already drives.
+  auto idIt = packetId.has_value() ? sb.packetIds[i][j].find(*packetId)
+                                   : sb.packetIds[i][j].end();
+  bool idFree =
+      idIt == sb.packetIds[i][j].end() || idIt->second == flowStamp;
   if (packetGroupId >= 0 && packetId.has_value() &&
       (sb.packetGroupId[i][j] == -1 ||
        sb.packetGroupId[i][j] == packetGroupId) &&
-      sb.packetIds[i][j].count(*packetId) == 0) {
+      idFree) {
     for (size_t k = 0; k < sb.srcPorts.size(); k++) {
       for (size_t l = 0; l < sb.dstPorts.size(); l++) {
         if (k == static_cast<size_t>(i) || l == static_cast<size_t>(j)) {
           sb.packetGroupId[k][l] = packetGroupId;
-          sb.packetIds[k][l].insert(*packetId);
+          auto [it, inserted] =
+              sb.packetIds[k][l].try_emplace(*packetId, flowStamp);
+          if (!inserted && it->second != flowStamp)
+            it->second = 0;
         }
       }
     }
@@ -904,7 +913,7 @@ void Pathfinder::replayPinnedRoute(bool isPriority, int packetGroupId,
       int i = portIndex(intra.srcPorts, sp);
       int j = portIndex(intra.dstPorts, dp);
       if (i >= 0 && j >= 0)
-        accountEdge(intra, i, j, isPriority, packetGroupId, packetId);
+        accountEdge(intra, i, j, isPriority, packetGroupId, packetId, curStamp);
       // inter-tile hop leaving this tile's output port `dp`. Only a directional
       // (North/South/East/West) output has a neighbor; terminal ports (DMA,
       // TileControl, ...) match none and are a natural no-op.
@@ -920,7 +929,8 @@ void Pathfinder::replayPinnedRoute(bool isPriority, int packetGroupId,
         int ii = portIndex(sb.srcPorts, dp);
         int jj = portIndex(sb.dstPorts, neighborPort);
         if (ii >= 0 && jj >= 0)
-          accountEdge(sb, ii, jj, isPriority, packetGroupId, packetId);
+          accountEdge(sb, ii, jj, isPriority, packetGroupId, packetId,
+                      curStamp);
         break;
       }
     }
@@ -1129,7 +1139,8 @@ Pathfinder::findPaths(const int maxIterations) {
             const Edge &e = predEdge[currId];
             int predId = preds[currId];
             const PathEndPoint &pred = nodes[stateNode(predId)];
-            accountEdge(*e.sb, e.i, e.j, isPriority, packetGroupId, accountId);
+            accountEdge(*e.sb, e.i, e.j, isPriority, packetGroupId, accountId,
+                        curStamp);
             if (consolidate) {
               // Discount this edge so the next same-flow destination reuses it.
               // Only this flow's unique tails are touched (shared-trunk edges
```

(Not clang-formatted: there is no clang-format in this workspace. One line, the replay's intra `accountEdge` call, is
exactly 80 columns.)

## Patch C: join scoped to TileControl destinations

**Discriminator: `dstPort.bundle == WireBundle::TileControl`.** addFlow sees the source and destination ports, the
packet id, and `isPriorityFlow`. A TileControl master is by definition control delivery, and it is exactly the shared
cell (a TileControl port's final crossbar cell) that forced the cross-group collision. `isPriorityFlow` is not a
control marker: any packet_flow can carry `priority_route`. `controlOverlayRouting` is compile-wide, so it would also
merge a design's own data flows under the overlay. Its time of setting relative to addFlow was not checked; the
compile-wide scope rules it out anyway. For a TileControl destination C runs the join (merge every group that already
ends at that port, on both the same-source path and the new-flow path). Every other packet flow gets the upstream
first-match/max assignment **verbatim**, and circuit flows keep -1. Diff vs HEAD: `$TMPDIR/x13/c.patch`, which is
`t5_join.patch` with these edits:

```diff
+  // Control delivery: every packet flow ending at one TileControl port shares
+  // that port's final crossbar cell, so such flows must be in one packet group
+  // (cells are shared only within a group). Only a TileControl destination
+  // merges groups; any other packet flow keeps the upstream grouping.
+  const bool joinOnDest =
+      packetId.has_value() && dstPort.bundle == WireBundle::TileControl;
   ...same-source path...
-      if (packetId.has_value() && groupId >= 0) {
+      if (joinOnDest && groupId >= 0) {
   ...new-flow path...
-  if (packetId.has_value()) {
+  if (joinOnDest) {
     <the t5 join: std::set<int> joined; merge; else maxGroupId + 1>
+  } else if (packetId.has_value()) {
+    <the HEAD block verbatim: first same-src/same-dst match, max bug included, ++ if not found>
+  }
```

CB = C + b (`$TMPDIR/x13/cb.patch`). AB = t5_join + b (`$TMPDIR/x13/ab.patch`).

## Binaries

In `$TMPDIR/x13/`:
- `aie-opt.head`: file at HEAD. Rebuilt twice, byte-identical.
- `aie-opt.B`, `aie-opt.AB`, `aie-opt.C`, `aie-opt.CB`: each rebuilt a second time for its artifacts, and `cmp` equal
  both times.

`aie-opt.head` differs from `$TMPDIR/aie-opt.t4`, which was built at 9eb7dcb18. The t4 binary predates the HEAD
reconfig commit, and that commit changes aie-opt outside the router. The head-built artifacts reproduce every `.base`,
as shown below.

## Input x variant table

Flags as in Task 5: `aie-opt --aie-create-pathfinder-flows <input>`. Raw outputs are in `$TMPDIR/x13/tab/`.
- `Unable` = `Unable to find a legal routing`.
- `dupS3` = `'aie.packet_rules' op packet switched source South3 cannot match another connect or masterset operation`.
- `xN` = the number of devices with that error.

| input | t4 | t5join | B | AB | C | CB |
|---|---|---|---|---|---|---|
| base_pin | rc0 | rc0 | rc0 | rc0 | rc0 | rc0 |
| e01_pin | Unable x1 | **rc0** | Unable x1 | **rc0** | **rc0** | **rc0** |
| ss3_pin | Unable x4 | Unable x4 | dupS3 x4 | dupS3 x4 | Unable x4 | dupS3 x4 |
| ss4_pin | Unable x4 | Unable x4 | **rc0** | **rc0** | Unable x4 | **rc0** |
| v1_pin | Unable x3 | Unable x3 | Unable x1 | **rc0** | Unable x3 | **rc0** |
| vn_pin | Unable x3 | Unable x3 | dupS3 x2 + Unable x1 | dupS3 x3 | Unable x3 | dupS3 x3 |
| v2_pin | Unable x3 | Unable x3 | Unable x3 | Unable x3 | Unable x3 | Unable x3 |
| v2c_pin | Unable x3 | Unable x3 | Unable x3 | Unable x3 | Unable x3 | Unable x3 |
| vs_pin | dupS3 x3 | dupS3 x3 | dupS3 x3 | dupS3 x3 | dupS3 x3 | dupS3 x3 |
| repro_e01_min_nodest | Unable | Unable | Unable | Unable | Unable | Unable |
| repro_e01_shared_dest | Unable | rc0 | Unable | rc0 | rc0 | rc0 |
| repro_ss3_samegroup | Unable | Unable | dupS3 | dupS3 | Unable | dupS3 |
| repro_ss3_samegroup_1dest | Unable | Unable | dupS3 | dupS3 | Unable | dupS3 |
| x13 repro_ss4_samegroup_1dest (the same, class at South:4) | Unable | Unable | **rc0** | **rc0** | Unable | **rc0** |
| repro_v1_min_nodest | Unable | Unable | Unable | Unable | Unable | Unable |
| t5v e01_ctrl | Unable | rc0 | Unable | rc0 | rc0 | rc0 |
| t5v v1_joinemu | Unable x3 | Unable x3 | **rc0** | **rc0** | Unable x3 | **rc0** |
| t5v vn_joinemu | Unable x3 | Unable x3 | dupS3 x3 | dupS3 x3 | Unable x3 | dupS3 x3 |
| t5v e01_c0 / e01_joinemu / e01sh_reord | rc0 | rc0 | rc0 | rc0 | rc0 | rc0 |

C's outputs are byte-identical to t5join's on every input, and CB's to AB's on every input. On these inputs the scope
changes nothing: every group merge they need comes from TileControl destinations.

### Predictions

- "B routes ss3/ss4 (pure b)".
  - **ss4: holds.**
  - **ss3: holds for routing, falsified end to end.** findPaths succeeds (no over-capacity, rc 0 with the verifier
    off), but the result fails the verifier with dupS3. The cause is the South:3 = shim DMA:0 alias in the input.
- "AB routes e01, ss3, ss4, v1, vn".
  - **e01, ss4, v1: hold.**
  - **ss3, vn: routing holds, falsified end to end.** Both reach dupS3, the same input alias.
- Over-capacity left where a variant still says `Unable` (`$TMPDIR/x13/dbg/*.cells`, unique `Too much capacity` lines):
  - **e01_pin on B**: exactly Task 5's three cross-group cells: (0,2) North3->(0,3) South3, (0,3) South3->North3,
    and (0,3) North3->(0,4) South3. (b) does not touch them; the join does.
  - **v1_pin / vn_pin on B**: one device still fails, with 26 cells at used_capacity 2 along the class tree:
    (0,0)N2 -> (0,1) -> (0,2) -> ... -> (0,5) E2 -> (1,5) W2 -> (1,5..2), the class branches and TileControl cells.
    That is the class (South:x source) against the trunk groups, the (a) case. AB clears it.
  - **v2 / v2c** fail before findPaths' first iteration. No iteration line and no over-capacity is printed, so the
    early return is `reservePinnedControlMasters()`: a pinned control master is already taken by a pre-placed circuit
    connection, and the router fails closed. This is outside (a) and (b).
  - **repro_*_min_nodest** are genuinely cross-group with disjoint destinations. They are not reached.

### Legality of the newly routed outputs

Two checkers were written for this:
- `$TMPDIR/x13/legal.py` (custom form) / `legal_g.py` (generic form) check: one masterset per master port, one arbiter
  per masterset, no port both circuit and packet, one packet_rules block per slave port with at most 4 rules, and
  msel/arbiter ranges.
- `$TMPDIR/x13/psim.py` walks every `aie.packet_flow` id from its source through the first matching rule, the amsel
  and all the masterset masters. It compares the terminals reached with the declared dests, and flags MISS / EXTRA /
  NOMATCH / LOOP and SAMEID (two different sources with the same id on one amsel). A planted edit (one rule's value
  30 -> 3 in base_pin's output) was caught: NOMATCH + MISS.

| output | legal | max rules/slave | psim |
|---|---|---|---|
| e01_pin AB, CB (and t5join, C) | 0 violations | 4 | 173 flows, 0 problems |
| ss4_pin B, AB, CB | 0 violations | 3 | 228 flows, 0 problems |
| v1_pin AB, CB | 0 violations | 4 | 173 flows, 0 problems |
| t5v v1_joinemu B, AB, CB | 0 violations | 4 | 173 flows, 0 problems |
| repro_e01_shared_dest AB, CB | 0 violations | 2 | 3 flows, 0 problems |
| repro_ss4_samegroup_1dest B | 0 violations | 1 | 2 flows, 0 problems |
| amsel_exact_match_first.mlir AB, CB (newly routes) | 0 violations, 4 msels max | 4 | 26 flows, 0 problems |
| amsel_exhausted_arbiter.mlir C (routes) | 0 violations, 4 msels max | 4 | 28 flows, 0 problems |

For the dupS3 cases (ss3 B/AB/CB, vn AB, t5v_vn_joinemu AB, vs t4/AB), the generic-form output with the verifier off
(`$TMPDIR/x13/gen/`) has 0 violations. The only defect is the duplicate South3 packet_rules block per device, and the
union of the two blocks is at most 4 rules.

## Lit and router_diff

Suites: `lit -v build/test/{create-packet-flows,create-flows,dialect/AIE,dialect/AIEX}`, 286 tests. The count includes
the untracked `pathfinder_packet_group_shared_cell.mlir`. Logs: `$TMPDIR/x13/lit_<v>.log`.
router_diff: `$TMPDIR/x13/rdiff_<v>.log`, t4 vs the variant, 69 files.

| variant | FAIL list | router_diff (69 files) |
|---|---|---|
| head | pathfinder_packet_group_shared_cell (the untracked test, RED at HEAD by design) | - |
| B | same as head, **no new FAIL** | **0 differ** |
| AB | test_congestion_flow_pktflow_cascade_all_in_one (join), **amsel_exact_match_first** (new) | 4: shared_cell rc 1->0, amsel_exact_match_first rc 1->0, amsel_exhausted_arbiter rc 1->1 (error now at `(0,2)`, was `(1,3)`), cascade rc 0->0 (routing moves) |
| C | **amsel_exhausted_arbiter** only | 2: shared_cell rc 1->0, amsel_exhausted_arbiter rc 1->0 |
| CB | **amsel_exact_match_first** only | 3: shared_cell rc 1->0, amsel_exact_match_first rc 1->0, amsel_exhausted_arbiter rc 1->1 (error tile `(0,2)`) |

`same_id_shared_link.mlir` (the #3472 test) passes on every variant.

Answers to the Experiment 3 questions:
- **cascade_all_in_one is back to PASS under C (and CB).** Its flows end at DMA:0, so C leaves them on the upstream
  grouping. router_diff confirms the output is byte-identical to t4.
- **amsel_exhausted_arbiter still routes under C (rc 0, lit FAIL).** All 52 of its destinations are
  `TileControl : 0`, so its group merge comes entirely from TileControl destinations, and the scope cannot separate it.
  Its routed output is legal (table above).
  - Under **CB** it fails again with the expected `arbiter 5 has used up all its msels`, so it is lit PASS. The error
    moves from tile (1,3) to (0,2). The test's premise (one overlap component needing more than 4 msels) survives, at
    a different tile.
- **The new CB/AB lit change is amsel_exact_match_first.** The test expects the design to fail on the (0,0) DMA:0
  rule budget (`4 + 1`). With join + b it routes, and the result is legal: max 4 rules, 4 msels, psim clean. The
  test's premise ("the design still needs five rule slots") no longer holds once the merged group shares channels.
  Its CHECK would need a new input.

## Artifacts

Procedure:
- For each variant, build rung 17 `c{2,4,8}_{off,column,span}` + `c4_spanblind` and rung 19
  `t0d_{span,span_ser,col4,off4}` + `t4_{array,xroute}`, with the Task 4/5 knobs, into new dirs
  `build_x_<variant>_<arm>`. The existing dirs and `.base` dirs are untouched.
- Compare against `build_<arm>.base` with `$TMPDIR/x13/mask.py`. This is `t4_mask.py`'s masking plus a two-way
  file-list check, plus one change: in text files, the dir name `build_x_<v>_<arm>` is normalised to `build_<arm>`,
  because the build dir name leaks into `loc()` paths. Binaries carry no paths.
- **Control:** the **head** variant built this way gives **all 16 arms OK** against `.base`, so the method is exact.

Scripts: `arms.sh`, `run_arms.sh`, `analyze.sh`. Per-arm logs and mask output: `$TMPDIR/x13/arms/<v>/`. Summaries:
`<v>.txt` and `<v>.an2.txt`.

| arm | head | B | AB | C | CB |
|---|---|---|---|---|---|
| r17 c2_off / c2_column | OK | differ (sequence_config 11 sb) | differ (seq 11) | **OK** | differ (seq 11) |
| r17 c2_span | OK | differ (overlay 3, seq 11, main 3) | same as B | **OK** | same as B |
| r17 c4_off / c4_column | OK | differ (seq 21) | differ (seq 21) | **OK** | differ (seq 21) |
| r17 c4_span | fails `(4 + 1)` | identical fail | identical fail | identical fail | identical fail |
| r17 c8_off / c8_column | OK | differ (seq 48) | differ (seq 48) | **OK** | differ (seq 48) |
| r17 c8_span | OK | differ (overlay 21, seq 46, main 21) | differ (overlay 37, seq 47, main 37) | differ (overlay 28, seq 48, main 28) | = AB |
| r17 c4_spanblind | OK | differ (overlay 15, seq 18, main 15) | = B | differ (overlay 12, seq 20, main 12) | = B |
| r19 t0d_span, t0d_span_ser, t0d_col4, t0d_off4, t4_array, t4_xroute | OK | OK | OK | OK | OK |

Checks on every differing arm (deliver.py, wormhole.py base -> new, net_stats max rules, legal.py over all devices,
psim over all devices):
- **All pass.** deliver PASS (0 problems); wormhole SAFE -> SAFE; legal 0 violations; psim 0 problems (170-197 packet
  flows per arm).
- **Overlay max rules/slave port (net_stats), before -> after:**
  - c8_span: 4 at 2 ports -> **4 at 2 (B)**, **4 at 5 (AB, C, CB)**.
  - c4_spanblind: 4 at 1 -> 4 at 1 (all).
  - c2_span: 4 at 1 -> 4 at 1.
  - all others unchanged (3 at 8 for `off`; 4 at 1-2 for `column`).
- **c8_span under C is byte-identical to the existing `build_c8_span`** (t5join, after normalisation), and so is
  c4_spanblind. C therefore reproduces the unscoped join's artifact effect exactly: the r17 overlay has only
  TileControl-destination packet flows.
- **Totals (rules / mastersets / amsels):**
  - c8_span overlay: 164/150/141 base -> 152/138/135 (B), 150/126/131 (AB), 167/144/142 (C).
  - c4_spanblind overlay: 125/112/108 -> 121/108/106 (B, AB), 124/111/108 (C).
  - (b) reduces rules and mastersets because the tree's own branches now share channels.
- **Why B changes the `off`/`column` arms:** only `@sequence_config` changes. It holds the design's data packet flows
  (the auto-packetized objectfifos, multi-destination) plus the circuits. The rule, masterset and amsel counts are
  unchanged: 108/99/99 in c2_off; the connect count moves 92 -> 93 (c2_off) and 417 -> 416 (c8_off). This is a demand
  re-ordering. A fan-out branch cell used to count circuit use 1, which bumped its demand at once. Under (b) it is a
  packet share, bumped only at the group fixup, so later circuit flows take different channels. The routing is legal,
  but it is a design-visible change in every reconfiguration build, not only in the control overlay.
- **c4_span:** unchanged on every variant. It fails with the identical line
  `config_union.mlir:9:3: error: 'aie.packet_rules' op slave port packet rules exceed the 4-slot limit (4 + 1).`, and
  the mask shows the partial build byte-identical to `.base`. This is the rule budget, not capacity, as expected; (b)
  does not touch it. The (b)-induced rule reduction elsewhere does not reach this port.

## Conclusions

**Defect (b): confirmed.** The discriminating evidence:
- The minimal ss3 repro with its class moved from South:3 to South:4 (`$TMPDIR/x13/repro_ss4_samegroup_1dest.mlir`)
  fails `Unable` on t4, t5join and C, and routes legally on every variant carrying (b).
- ss4_pin (x4 `Unable`) and t5v_v1_joinemu (x3) route **only** with (b).
- The routed results are legal, psim-clean, and keep #3472's same-id guarantee: same_id_shared_link PASS, no SAMEID,
  router_diff 0.
- The brief's claim that (b) explains ss3/ss4/v1/vn is right for the capacity failure. ss3/vn then expose a separate
  input defect (the South:3 source aliases the shim DMA:0 slave, the audit's vs "null" case). v1/vn also need (a).
- Cost: (b) moves routing in the sequence_config device of every r17 arm and in the r17 span overlays. Every changed
  arm is legal, delivers, and is wormhole-safe.

**Defect (a): confirmed as a real partition defect, and only partly the measured cause.**
- The join, scoped or not, routes e01_pin, repro_e01_shared_dest and t5v e01_ctrl. With (b) it also routes v1_pin,
  none of which (b) alone does.
- repro_e01_min_nodest and repro_v1_min_nodest fail on every variant. Their trees share a cell but no destination, so
  no destination-keyed grouping reaches them. Task 5's first finding stands: accountEdge refuses **any** cross-group
  cell share. The join only helps where the colliding trees also happen to share a TileControl destination, which is
  the case in all the full audit inputs.

**Scope (C):**
- Restricting the join to TileControl destinations removes the upstream-visible regression: cascade back to PASS,
  router_diff 2 files, both control-only.
- It changes nothing on the control inputs or artifacts: C = t5join byte-for-byte on every audit input, c8_span and
  c4_spanblind.
- amsel_exhausted_arbiter stays changed under C, because its merges are TileControl merges.
- **CB is the best-behaved combination:**
  - it has one lit change (amsel_exact_match_first now routes, legally);
  - it keeps the exhausted-arbiter premise;
  - it routes e01, ss4 and v1;
  - its artifact cost is the (b) data re-ordering, plus the join's c8_span 4-rule ports 2 -> 5.

## Restore

- `git checkout` of both files, then `git apply $TMPDIR/t5_join.patch`.
- `git diff` equals the patch byte-for-byte.
- The untracked test is present and `cmp`-equal to `$TMPDIR/t5_shared_cell_test.mlir`.
- `ninja -C build install` rc 0, then `cmp install/bin/aie-opt $TMPDIR/aie-opt.t5join`: identical.
- `git status --short`:
  ```
   M lib/Dialect/AIE/Transforms/AIEPathFinder.cpp
  ?? test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir
  ```
- New artifact dirs `programming_examples/reconfiguration/{17-whole-array-matmul,19-ctrl-multicast-bench}/build_x_{head,B,AB,C,CB}_*`
  are git-ignored and left for inspection.
