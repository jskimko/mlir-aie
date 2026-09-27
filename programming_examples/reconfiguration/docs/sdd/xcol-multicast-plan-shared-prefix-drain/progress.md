# SDD ledger — plan: programming_examples/reconfiguration/docs/xcol-multicast-plan-shared-prefix-drain.md
Executor: executing-plans (inline), session 2026-09-24. Spec: xcol-multicast-groups-spec.md §5 (+ parent xcol-multicast-spec.md §5/§6).
Pre-flight:
- T1 -> T2: T1 produces the installed toolchain (no new interface); T2 consumes it via make rebuilds into d_*. Consistent: Global Constraints demand build freshness after T1 install.
- T2 -> T3: T2 produces d_t2_gates.txt (g_batch.sh grep format) and d_devrun.txt (<rung> <name> <flags>); T3's d_batch.sh reads both. Consistent with g_batch.sh input format (to verify in T3 Step 1 diff).
- T2 Step 5 -> T4: test reads untracked d_g3_ps1; T4 records it as a fixture. Consistent.
Task 0: lit baseline 381 (370 PASS, 1 XFAIL, 10 UNSUPPORTED); g3_ps1 [4884, 4884, 21060, 12, 12, 11100]; g1w8_ps1 [4884, 21156, 12, 11196]; toolchain saved as $TMPDIR/{aie-opt,aiecc}.dbase
Task 0: complete (commits 260eea1..260eea1, tests: baseline measurement → matches Expected)
Task 1 Step 1: routes by round trip ($TMPDIR/d_t1_routes.mlir, device @cfg). Spare 23 @shim_noc_tile_0_0 (group 0-1), spare 22 @shim_noc_tile_2_0 (group 2-3); arrays saved verbatim in $TMPDIR/d_t1_arrays.txt. Tiles 23: (0,0..5),(1,0),(1,1),(1,2) [9]; 22: (2,0..5),(3,0),(3,1),(3,2) [9]; disjoint.
Task 1: Ruling: the group 2-3 array was first typed into the test generator from context, not copied — replaced by the exact string extracted from d_t1_routes.mlir (R85); both arrays in the tests are byte-equal to the generated ones — cost if wrong: none, checked by string equality.
Task 1 Step 3: RED disjoint FAIL at first CHECK-NEXT, overlap/noroute PASS. Defeat (all sources into first batch, missing tree = empty): overlap FAIL, noroute FAIL at first CHECK-NEXT, disjoint PASS. Restored + rebuilt: 4/4 PASS.
Task 1: Ruling: added test ctrl_pkt_to_dma_prefix_two_spares.mlir for the plan's required fail-loud (source column with two spares); RED on $TMPDIR/aie-opt.dbase (rc 0, no error), GREEN now — so the suite is 385 (baseline+4), not the plan's 384 — cost if wrong: one extra lit file.
Task 1 Step 5: lit suite 385 = 374 PASS + 1 XFAIL + 10 UNSUPPORTED.
Task 1 Step 6: g3_ps1 ctrlpkt_to_dma.mlir main (unnamed) device: flow 23 @shim_noc_tile_0_0 route 24 tiles (cols 0-3), flow 22 @shim_noc_tile_4_0 route 24 tiles (cols 4-7); disjoint.
Task 1: complete (commits 260eea1..54607c4, tests: lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc →   Expectedly Failed:   1 (0.26%))
Task 2 Step 1: 62 rc=0, every log has an aiecc step, 61 identical, changed = g3_ps1 only (matches Expected).
Task 2 Step 2: d_g3_ps1 [9768, 21060, 24, 11100] (matches). Column 4 prefix alloc = A_L3L2_2_shim_alloc.
Task 2 Step 3: d_w2_ps{0,1} build, no overflow. d_w2_ps1 [19536, 21132, 48, 11172]: 4 epochs, four prefixes in one per phase.
Task 2 Step 4: gates all rc 0 on d_g3_ps1, d_w2_ps0, d_w2_ps1 (wormhole SAFE 0 findings). Max rules 4 (seq_config source shims S:3), overlay 3. $TMPDIR/d_t2_gates.txt, d_t2_table.txt.
Task 2: Ruling: serial arms' prj is overlay_1_ctrlpkt_ser.prj; gate loop first used overlay_1_ctrlpkt.prj for d_w2_ps0 (rc 1 = missing file, not a gate fail), re-run on the _ser prj, all 0 — cost if wrong: none, rerun recorded.
Task 2 Step 5: test RED on g3_ps1 (alloc pair not in any epoch), GREEN on d_g3_ps1. Fixtures rebuilt (6 aiecc steps, all fresh); rung 16 build/ predates aie-opt (make untracked toolchain) — fresh rebuild d_r16 artifact_diff identical, so the fixture stands. Suite 44 OK.
Task 2: Ruling: rung 16 fixture kept (not rebuilt in place) on proof of identity with a fresh build — cost if wrong: none (identical artifact).
Task 2 Step 6: d_devrun.txt = d_w2_ps0, d_g3_ps1, d_w2_ps1.
Task 2: complete (commits 54607c4..843ab83, tests: python3 -m unittest test_tools → OK)
Task 3 Step 1: d_batch.sh = g_batch.sh + reads d_devrun.txt, greps d_t2_gates.txt, writes d_t3_batch_ps$S / d_t3_line_*; g_t8_run_ log line kept. make all: 0 steps on all 3 arms; test.exe command extracted for d_w2_ps0.
Task 3: validate pre/mid/post 3/3 PASSED. d_w2_ps0 PASS try 1; d_g3_ps1 PASS try 1; d_w2_ps1 PASS try 1; 0 timeouts; no re-runs. Table $TMPDIR/d_t3_table.txt.
Task 3: Ruling: added a mid-batch validate between the serial and parallel batches (plan Step 4 "Validate, then"), as the groups plan did — cost if wrong: none.
Task 3: complete (commits 843ab83..843ab83, tests: sh -c 'grep -c 'result=PASS' /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/d_t3_batch_ps0.txt /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/d_t3_batch_ps1.txt && ! grep -q STOP /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/d_t3_batch_ps0.txt /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/d_t3_batch_ps1.txt' → /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/d_t3_batch_ps1.txt:2)
Final review: fresh reviewer (opus), 0 Critical, 0 Important, 5 Minor.
Final: Ruling: re-graded Minor 2 (the !b.alone guard untested) to Important — dropping it merges a routed source into a no-route batch (Review Focus 1, device-deadlock class) and no test went red — cost if wrong: one lit test.
Final: fixed untested no-route batch guard — ctrl_pkt_to_dma_prefix_noroute_first.mlir RED (guard dropped: FAIL at CHECK-NEXT, noroute still PASS) → GREEN, suite 386/386 discovered (375 PASS, 1 XFAIL, 10 UNSUPPORTED).
Final: Ruling: re-graded Minor 1 (spec §5 "Unchanged ... one source shim at a time" contradicting the new Status line) to a record fix — my Task 4 edit made §5 self-contradictory (D18 current-state rule) — reworded the bullet; prose, no test — cost if wrong: none.
Final: minor (deferred): treeOf matches source by tile, not port; two control sources on one shim with one id == spare could pick the wrong port's tree (none exist today; add src.port()/ep.port checks).
Final: minor (deferred): the two-spares error can print once per phase (lambda return only); pass already failed, same pattern as pushColumnChains.
Final: minor (deferred): comment wording "share no tile, so no switch arbiter:" -> "share no tile, and so no switch arbiter".
