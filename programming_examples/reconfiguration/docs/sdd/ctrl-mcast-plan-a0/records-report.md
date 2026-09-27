# Records report (records-brief.md)

## Commits
- mlir-aie `1a01d5491` reconfig: cost model A0 -- protocol, floor, decode union, gate outcome, llama and pure-reconfig follow-ups
  (pre-push hooks clean; staged by path)
  - `programming_examples/reconfiguration/17-whole-array-matmul/README.md`: "Frozen latency protocol (A0)" (A/A grid, W=20, q10, sds, n_A1=221, positive control 3 blocks, build noise, floor `fl_col8`)
  - `.../18-reconfig-scaling/README.md`: "Control multicast on pure reconfiguration" (knob, identity, gates, structure, 6-arm table, paired contrasts, per drained transfer)
  - `.../19-ctrl-multicast-bench/README.md`: "Latency campaign tools (cost model A0)" (campaign.py incl. label@builddir + NOTRUN rc 3/4, lat_stats.py, gate.py pre-registration 9978bdd71)
  - `.../20-decode-union/README.md`: device refs/correctness/planted defect; "The A0 gate on decode" (selection, gate n, token, interval, per-class table, outcome); llama L1/L2 with the serial correction; audit findings + hypotheses
  - `.../reconfiguration/README.md`: rung 20 paragraph in the index
  - `.../docs/ctrl-mcast-cost-model-spec.md`: one Status (2026-09-25) paragraph at the top
- amd-iron `e48f885` iron: serial ctrlpkt methods pass --ctrlpkt-parallel-shims=false (aiecc defaults it on); README: multicast methods, dispatch log
  (base.py + test as found in the working tree; README method table, default-parallel, AIECC_EXTRA_FLAGS, LLAMA_DISPATCH_LOG)
- amd-npu `27d7609` llama-fold: decode-ctrlpkt README -- fold result, rung 20 pointer
- vault: NOT COMMITTED. The commit was denied by the auto-mode permission classifier ("Modify Shared Resources").
  Edited but uncommitted in /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian:
  - `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md` (Progress entry 2026-09-25; `updated:` 2026-09-25; verdict appended)
  - `1-maps/ctrl-pkt/ctrl-pkt.md` (new Latest 2026-09-25; the 2026-09-24 Latest demoted to Prior)
  - `3-lab/ctrl-pkt/lab-ctrl-mcast-latency.md`: NOT written (it was in the denied command). Intended text, to insert
    before `## Background`:

    ```
    ### 2026-09-25 — superseded by the cost-model measurements
    The open questions here (what a byte buys, what a drain costs, whether the floor dominates) are answered on better
    instruments in [[lab-ctrl-mcast-cost-model]] (Progress, 2026-09-25): a frozen protocol with a recovered positive
    control, a floor entry timed on the same ELF, serial against shim-parallel delivery measured end to end on llama at
    322 configurations per token, and pure reconfiguration on the full array. There, multicast saves 443 us of an 832 us
    serial reconfiguration but 3.7 us of a 115 us shim-parallel one, and 0.12%-0.40% of a decode token under shim-parallel
    delivery: control delivery costs waits, not bytes. The drain and byte figures recorded above remain confounded
    (correction of 2026-09-24).
    ```
  Commit subject for all three: `ctrl-pkt: A0 executed -- multicast does not pay on decode; delivery cost is waits, not bytes`.

## Inconsistencies found in the sources (not resolved)
1. The audit's latency fit (h ~70 ns, range -40..150 ns; d ~3.2 us) uses the interim 13-rep L1 figures from its brief
   (column +0.11 ms [-0.06, +0.23], span -0.66 [-0.85, -0.58], blockwrites 124.7 ms), not the final 20-rep L1
   (+137.0 [+28.8, +231.0], -640.2 [-780.6, -585.7], 124556.7). Recorded as "fits to the interim figures".
2. Spec "Facts"/A0.1 and the cost-model lab's 2026-09-24 entry say builds are deterministic (identical md5; the A/A
   is "one arm under two names"). Measured: aa_x/aa_y md5 differ (21 bytes), identical only under artifact_diff's mask.
3. `a0_protocol.json` W_ruling says "first-5 within 1.5 bootstrap SE of last-10"; the ledger ruling says the 1 us rule
   misses by 0.42 us against SE 3.09 (~0.46 SE). `a0_aa_grid.json` marks W=20 `"flat": false`.
4. Ledger Task 4: "|diff| 0.03 < 2 x combined SE 0.33" -- the combined SE is 0.33 (2x = 0.65); the wording reads as if 2x = 0.33.
5. Rung 18: `PARALLEL=0` (serial) artifacts are tagged `_par` (e.g. `overlay_8_ctrlpkt_n16_par.elf`), the opposite of what
   the tag suggests (pre-existing `par_tag`). Recorded as-is.
6. Rung 18 "per drained transfer" (2.90/3.53/3.31 us) = whole serial per-reconfig median / config_1 epochs (includes the
   dispatch floor and data path). The ps0-ps1 figures (716.8/278.8/217.2) are paired medians, not differences of the
   table medians (716.6/281.8/219.5). Both recorded with their definitions.
7. Spec A0.5 names context arms (write32 resident; rung 18 incumbents under the frozen protocol) that were not run, and
   the ledger has no ruling dropping them. Ruling 13's serial union block was also not run (ledger STOP line); recorded.
8. Plan Task 11 says the hub gets "Latest and ranking"; the brief says Latest only. The hub's "Current state / Next,
   ranked (2026-09-24)" still leads with "execute the A0 plan" (stale).
9. `lab-ctrl-mcast-latency.md` frontmatter `updated: 2026-09-22` despite 2026-09-24 entries (not touched).
