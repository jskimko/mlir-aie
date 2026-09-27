# P1 plan review, round 1: does it meet the paper's requirements?

Read-only review, 2026-09-26.
- Plan: `programming_examples/reconfiguration/docs/paper-evidence-plan-p1.md` @ `91a4f4147`, cited as **P:line**.
- Paper sources: obsidian `/home/kimko/aie2p-gmk/ctrl-pkt-paper-0/obsidian` HEAD **`11f1ec2`** ("iteration rounds 3-5 …"), working tree clean when read.
  - **D** = `1-maps/ctrl-pkt/paper-inband-reconfig-draft.md` (r5)
  - **TK** = `…-tasks.md`
  - **O** = `…-outline.md` (v15)
- Requirements map: `.superpowers/sdd/paper-reqs/paper-requirements-map.md`, cited as **M:line**.
- Artifact checks done for this review (read-only `ls`/`find`): the llama shipped build `tmp/llama_run/build_elf_c0/expand/fused_op_fused.mlir.d` has **no** `ctrl_pkt_overlay_config.json`. The same holds for rung 17 `rv2_bw_c8` and `rv2_exp_c8`, which also have no `.prj`. Rung 18's whole-context arms (warm, and blockwrites via `EXPAND=1`) build N separate `full_c<i>.elf` with a plain `--get-full-elf` (`18-*/Makefile:127-134,159-165`), with no fold and no overlay config.

## Verdict

Tasks B (T3), C (T1, the rung part) and the core of A (T5 for ctrlpkt, and the 290/322 audit) deliver what the draft needs.

**One Critical gap:** Task E's "matched-await" arm does not hold the await count equal to sorted serial's. Several **Important** gaps concern definitions and coverage:
- the incumbents' Table 3 rows;
- CP write bytes;
- which await count, and which epoch count, the paper means;
- enable awaits;
- the CP floors;
- an out-of-scope list that leaves out several P0/P1 items without saying so.

No YAGNI of consequence.

---

## Critical

### C-1. Task E's k = tiles-per-column arm is not the draft's matched-await pair: its total awaits are 64, against sorted serial's 128
- **Draft needs:**
  - D:171, C3(iii): "Overlap, tested only by the matched-await pair, which **holds (i) equal**: with *k* = tiles per column, column-parallel **awaits once per tile like sorted serial**, but its *n* lanes carry about ***N/n* awaits each**, concurrently."
  - D:246: "column-parallel with *k* equal to the tiles per column awaits once per tile, as sorted serial does, yet takes ⟨E6⟩ µs".
  - TK:146 (#10): "ingress count **at fixed await count** … (≈ serial's per-transfer await count, 8 ingresses)".
- **Plan builds:** only the config phase is split.
  - P:1605-1606: "Not applied: … to the unmerged enable phase, or to the teardown".
  - P:2051: `s8 | 24 → 64 (capped at 6 per column) | 3 → 8`.
  - P:2170 claims the match only in the config phase: "48 config awaits = 128 − 32 − 48 (the sorted serial config transfers)".
- **Consequence:**
  - Sorted serial pays 128 awaits per reconfiguration: 48 config + 32 enable + 48 teardown, all on one lane (P:1038).
  - The s8 arm pays 64 in total (48 + 8 + 8), which is 8 per lane rather than N/n = 16, and 8 critical-path waves.
  - The pair therefore differs in total awaits by 2× as well as in lanes. That is exactly the confound C3(iii) exists to remove. The claim "refuted if the matched pair's many-lane schedule ≈ serial" cannot be judged when the many-lane arm also has half the awaits.
  - P:84-85 ("k=8 is therefore capped at 6, which is D:246's 'k equal to the tiles per column'") satisfies the words of D:246 but not the property the draft builds on them.
- **Fix, either of:**
  - (a) Give the probe a mode that also splits the enable and teardown phases per BD. At rung 18 that is 6 + 4 + 6 = 16 awaits per lane, 128 in total, which matches. The enable phase then interacts with G1 and the waves probe, so define it for non-merged builds only.
  - (b) Keep E as planned, and send the paper workspace a rewrite of D:171/D:246 to "config-phase awaits matched (48 = 48); whole-entry 64 vs 128", with the pair reported through the model rather than as a matched pair.
  - Option (a) is what the claim needs; (b) weakens C3(iii).

## Important

### I-1. `arm_counts` cannot read the two shipped incumbents, so Table 3's headline rows and T11's blockwrites check are not produced
- **Draft needs:**
  - D:219, Table 3: "One row per arm at 8x4 … dispatches per program; resets per reconfiguration; one-time setup; CP write bytes; …".
  - Table 3's arms include the warm context switch and blockwrites as shipped (D:196-197).
  - TK:75, T5 acceptance: "covers write32, **blockwrites (whole-context and fold)**, loadpdi and every ctrlpkt mode".
  - TK:108, T11: "blockwrites — the resets per switch, and whether a standalone rung ELF carries a second at the end".
- **Plan builds:**
  - `resolve` refuses every input without `ctrl_pkt_overlay_config.json`, and every build dir with more than one `.elf` (P:517-533). `collect` needs `sync_model.instances`, which reads that JSON (`sync_model.py:162-163`).
  - That excludes rung 18 warm/`EXPAND=1` (N ELFs, no fold) and the llama shipped `expand` build, which has no JSON as checked above.
  - Step 5's acceptance lists only write32, loadpdi and ctrlpkt (P:765-768).
  - P:2162 nevertheless maps D:219 to Task A in full.
- **Consequence:** the two incumbents' rows (resets, setup, CP ops) and T11's blockwrites line would still be done by hand. The plan's out-of-scope list (P:2184-2200) does not say so.
- **Fix, either of:**
  - Accept a `.elf`/TXN without the overlay JSON for the op-kind and `--resets` fields (the TXN path, `txn_counts`, does not need the control readers), and handle whole-context dirs as N ELFs.
  - Or add "incumbent rows (wholectx, llama shipped)" to the out-of-scope list with a reason.

### I-2. No CP write bytes field: Table 3 and the model's CP lane need bytes, not op counts
- **Draft needs:**
  - D:219 "CP write bytes".
  - §4.2: blockwrites / reset-free rows "*W*", "*W + W_td*" with time `(W + W_td)/r_CP` (D:155-156).
  - D:213 "CP writes at two sizes" as the r_CP probe.
- **Plan builds:** op counts `W BW MW …` only (P:469, `KINDS` P:504). `txn_counts` already has `o.data` for BW (P:559-560), so bytes are one sum away.
- **Fix:** add `cp_bytes`, the sum over W/BW/MW of the words written × 4, split into init and per entry.

### I-3. What counts as "an await" is not settled, and the two C2 levers move different host-op counts per await
- **Draft:**
  - D:63: "Await: the CP blocking on a transfer's completion token; each costs *c_aw*".
  - D:231: "Time is linear in awaits under both [levers], at ⟨E6⟩ and ⟨E6⟩ µs per await, slopes that agree".
  - D:157-159: "Awaits, busiest lane"; for column-parallel, "2".
- **Plan's counts:**
  - `ctrl_awaits` is the total over lanes (P:475, P:607).
  - The per-lane awaits are only in `--json` (P:616-620).
  - Waves (critical-path awaits) are only visible as `epochs`.
  - Under the split, the total rises 24 → 32/48/64, but the critical-path awaits rise only 3 → 4/6/8 (P:2049-2051). Under the sort, both are 287 → 128.
  - Fitted per total await, the split slope is about 1/8 of the sort slope. Fitted per wave, they are comparable. The C2 falsifier ("the two slopes disagree") depends on this choice. Req map M:64 made the same point ("provided the paper defines A_i as critical-path awaits").
- **Second confound:**
  - A serial transfer carries a BD write, a push and a sync. The sort lever changes BD writes by 159 (287 → 128).
  - The split changes pushes and syncs only; BD writes are constant (P:1599 "Transfers and payload are unchanged").
  - So the two levers carry different host ops per await. M0's op probe (c_op) can correct for this only if the per-lever Δ`bd_writes` and Δ`pushes` are reported.
- **Fix:**
  - Record per arm: total awaits, critical-path awaits (waves, i.e. the max over lanes of awaits per epoch summed over epochs), Δ`pushes` and Δ`bd_writes`.
  - Send the paper one line asking it to define "await" in D:63 / Figure 3 as critical-path awaits.

### I-4. The epoch count the plan will print contradicts the draft's E = 2, and the plan does not flag it
- **Draft:**
  - D:151 "B needs one configuration epoch and one enable epoch (*E* = 2)".
  - D:158-159: "2" awaits for one-shim chained and column-parallel.
  - D:101 "first the configuration epoch, then the enable epoch".
  - D:49 (Fig. 2): "a configuration epoch, then an enable epoch".
  - D:45/D:52 "awaits once per chain per batch".
- **Plan result:** `epochs` 3 (config, enable, teardown), 4 on span, 2 under G1 (P:752-759). P:2163 writes "E = 3 (2 under G1)" as the fill for D:161, with no note that D:151/D:101/Fig. 2 then disagree.
- The outline already knows about the teardown epoch (O:101 "config epoch(s), enable epoch, compute, teardown"); the draft dropped it.
- **Fix:** add these sentences to what Task F sends the paper workspace (M:106-111 already lists them). Choose either "E = 3, teardown included" or "E counts configuration and enable; teardown is a third epoch".

### I-5. D:248's "each pays one enable await" can't be checked: no enable-await count
- **Draft:** D:248 "290 of the 322 configurations enable cores, and each pays one enable await [verify]". TK:75 asks for "290 enable awaits per llama token".
- **Plan:**
  - It counts `enable_epochs` (entries with an enable epoch = 290; P:762-764). That resolves the 290 vs 322 question well.
  - It does not count the awaits inside enable epochs, which equal the enabling columns: up to 2 on llama, and 8 at rung 18.
  - The per-lane JSON does not break awaits down by epoch, so the number cannot be derived afterwards.
  - P:2164 proposes "one enable drain" but gives no await total.
- **Fix:** add `enable_awaits` (control awaits matched to pushes in enable epochs). Report the llama token total beside 290.

### I-6. "Busiest-lane bytes" has two readings, and the plan prints only one of them as a column
- **Draft:** B_\* is the busiest lane's bytes. In the model, `max_i (A_i·c_aw + B_i/r_i)` (D:141) takes each lane's total. C5 and Figure 5b depend on "busiest-lane" cuts vs total cuts (D:175, D:262).
- **Plan:** `busiest_words_sum` is the sum over epochs of each epoch's busiest shim (P:479, P:613). The max over lanes of each lane's total is only derivable from the JSON `lanes`.
- **Where it matters:** the two agree when one column is busiest in every epoch. They diverge on span, where the prefix column leads in one epoch and residual columns in another (busiest [295, 693, 3, 252], P:756). Span is the net whose total and busiest cuts the draft wants to compare.
- **Fix:** print both as columns (`busiest_words_sum` and `max_lane_words`), and have the paper say which one B_\* is. The per-epoch sum is the one the epoch barriers make correct.

### I-7. Only ctrlpkt floors are built, but the draft's floor is per method, and P:2168 maps D:217 as covered
- **Draft:**
  - D:209 "Per method, the same dispatch with a null reconfiguration".
  - D:217 "floor-subtracted, the ratios are ⟨E1⟩× and ⟨E1⟩×", which are against warm and against blockwrites.
  - TK:154 (#18): "refuted if floors differ enough across arms to reorder them".
- **Plan:**
  - Task D builds the ctrlpkt `_data` floor only. It correctly tells the README that "The draft's 'null reconfiguration' floor for CP arms is a different arm, not built here" (P:1556-1557).
  - It defers the CP null switch (P:2198, "needs the user: no").
  - But its requirement table (P:2168) lists D:217 under D. With no floor for warm or blockwrites, neither floor-subtracted ratio can be computed, and #18's cross-arm check cannot run.
- **Mitigation:** the outline (O:71) defines the floor as "the data path alone (ctrlpkt column arm only)". The plan matches the outline, and the draft outgrew it.
- **Fix:** correct P:2168 to "ctrlpkt floor only; D:217's ratios need the CP null switch", and put that deferral in Task F's message to the paper (D:209 has no fallback text).

### I-8. The out-of-scope list is incomplete, and some deferrals need a date
- **Items left out without mention**, each a draft or TK requirement that neither the plan nor its out-of-scope list covers:
  - T10 (P0, 09-30): the per-token `main:init` state in llama run metadata (TK:103; M:47, a `llama_timing.py` field).
  - T9/T9b (P1): rung 20 `METHOD=write32` (M:46).
  - The E3 poison arms for claim #5 (TK:141) and the claim #11 falsifier (TK:147).
  - T13's T5 counts of rule slots and drains (TK:120).
  - T11's blockwrites resets (see I-1).
- **Deferred P0s with deadlines:**
  - T2 (P0, due 09-30, "the reviewer's top risk", TK:52) is deferred on a naming question.
  - T14 (P0, TK:170) is deferred on the G1-covers-xroute design question. But its offline part needs no user decision: the rung 19 `COLS=4` xroute build, the single chain on the source shim, and the id ceiling "confirm … before 10-01" (TK:170; the fallback D:370 is keyed to that date). The req map already scoped the minimal run as "MERGE_ENABLE off" (M:49, M:138).
  - E3p′ (P0) is deferred to "next plan" with no date against the 10-01 abstract.
- **Fix:**
  - Add the missing rows.
  - For T2 and T14, list the exact question for the user now, with its date.
  - Take T14's offline build and id-budget check out of the "needs the user" row.

## Minor

- **m-1. k = 8 is k = 6 on rung 18.**
  - D:228 and O:146 say "*k* ∈ {1, 2, 4, 8}", and D:254 says "*k* ∈ {1, 8}".
  - The cap makes s8 the 6-sub-chain arm (P:84, P:2051), and k = 4 on 6 BDs gives sub-chains of 1, 2, 1, 2 BDs (P:1594-1595).
  - Tell the paper to label the series by count ({1, 2, 4, 6}), or to plot it against awaits.
- **m-2. Waves are global barriers.**
  - Wave j waits for the slowest column before j+1 starts (P:1597). That gives Σ_j max_c rather than D:141's max_c Σ_j, and TK:67 says "awaited in turn within the epoch".
  - On rung 18 (uniform columns) the difference is small. P:2118-2119 already asks T6 to read A_i per lane. Also state that waves are the model's unit.
- **m-3. D:229 "at nearly identical bytes".** The plan shows identical bytes (68384 both, P:751 and P:1038) and a payload identical to shim-parallel's. That is a favourable correction to send ("identical bytes, reordered").
- **m-4. D:175's 2×2 is fully available once B lands.**
  - Serial multicast arms already sort under the existing gate, so `k1_r18_off_ps0_sort`, `column_ps0`, `off_ps1` and `column_ps1` are matched in sort.
  - P:2166 says so in one clause. Write the four-arm map into the rung 18 README section (Step 12) so the campaign doesn't rediscover it.
- **m-5. P:2200 says `SORT=on` beyond the first-run arm is "not needed by the draft".**
  - T14's serial arm on rung 19 `COLS=2/4` is one of "all three arms [on] that same design" (D:239).
  - C3(i)'s *N* is the sorted count, so that arm wants `SORT=on`.
  - It is a campaign build, not code, but the sentence is wrong.
- **m-6. "Dispatches per program" (D:219) is not a field.** It is an arm property; one column in the ledger table is enough.
- **m-7. The amd-iron push is marked "needs the user".**
  - TK:21 says "pushes to the local bares are automatic; any off-machine push is the user's", and the target `bare/ctrl-pkt-reconf` is local.
  - TK:49 asks for the user's go-ahead to commit, which has happened (M:22-24).
  - It is arguably not a user decision. Keep it if the user's standing rule for amd-iron says otherwise.
- **m-8. Arguably extra.** `s4me` (split under G1, a device run) and the `W2` lit case (split + waves) are interaction guards the paper does not cite. They are cheap and safety-motivated, so keep them.

## Per-task summary

| task | paper item | meets it? | gaps |
|---|---|---|---|
| A | T5, T11, Table 3, D:161, D:248 | ctrlpkt counts, 287/128, the 3/128 table and 290/322: yes | I-1 incumbents unreadable; I-2 no CP bytes; I-3 await definition; I-5 no enable awaits; I-6 busiest bytes reading; m-6 |
| B | T3 = K1, D:229, D:175 2×2 | yes: same-arm 287 → 128, identical bytes, device PASS | m-3, m-4, m-5 |
| C | T1 (rung part) | yes: rename-only identity, host tag follows, device PASS | none |
| D | #18 floor, D:209/D:217 | the ctrlpkt floor (matches O:71) | I-7: no CP floors, so D:217's floor-subtracted ratios can't be computed; P:2168 overclaims |
| E | T4, D:228, C3(iii), C4 2×2 | k-series at fixed payload, PAD 0 and 4000: yes | **C-1 matched-await pair not matched**; I-3 slope definition and op confound; m-1, m-2 |

## Draft sentences the plan's results would contradict (send via Task F)
- D:151, D:158-159, D:101, D:49, D:45/D:52: E = 2 and "once per chain per batch", against 3 epochs (4 on span). See I-4.
- D:171, D:246: "awaits once per tile, as sorted serial does", against 64 vs 128 unless C-1(a) is built.
- D:248: "each pays one enable await", against one await per enabling column per enable epoch. See I-5.
- D:229: "nearly identical bytes" becomes identical bytes (m-3).
- D:228/D:254: k = 8 is 6 on rung 18 (m-1).
- D:209/D:217: per-method floors, against a ctrlpkt-only floor (I-7).
