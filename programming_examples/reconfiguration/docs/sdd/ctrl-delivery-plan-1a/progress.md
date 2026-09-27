# SDD ledger — plan: programming_examples/reconfiguration/docs/ctrl-delivery-plan-1a.md

Spec: programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md (e8e0fe47a); parent xcol-multicast-spec.md §5-6.
Start HEAD: 421299b7e (2026-09-25)

Task 0: dispatched (sonnet, operational; BASE 421299b7e, no commits expected)
Task 0: Ruling: defer deleting build_elf_pre_stamp/ (~250 GB) — irreversible, 1.4 TB free, keeping costs nothing now — if wrong: disk pressure later, delete then.
Task 0: Ruling: long builds and the validate run in background with poll loops — the Bash tool's 10-min kill would interrupt builds and, for xrt-smi, is the known wedge trigger — if wrong: slower turn count only.
Preflight: scan dispatched (opus) -> preflight-scan.md; rulings recorded before Task 1.

## Preflight scan (table: preflight-scan.md — 50 pair rows, 22 self-consistency rows; 10 findings + 7 minors)
Preflight F1: Ruling: Task 7's check() includes `red += walk_problems(model)` after the token layer, pinned by a Task 7 test (check() on a model whose entry has problems returns WALK) — 6a's forward instruction otherwise drops WALK from the CLI — if wrong: none (extra coverage).
Preflight F2: Ruling: Task 0 S3's read-only no-op check covers all three c0_r18_*_ps1 (Task 17 dispatches all three) — sent to the Task 0 implementer — if wrong: two extra no-op makes.
Preflight F3: Ruling: Task 10 also runs wormhole.py on c0_r18_{off,column,span}_ps1 and the llama gates on the c0 llama parallel arms (at build_elf/<m>, before Task 15 moves them), SAFE recorded — Global "shim-parallel only where wormhole SAFE" binds baselines too — if wrong: a few offline runs.
Preflight F4: Ruling: ps0-before-ps1 applies to first runs of a changed build (spec step 2 scope); the ps1-only latency campaigns (g3r18, g3ab) are admitted only after the same build's ps0 arm passed in Task 17/18 correctness runs; dispatches for Tasks 17/18 check that — plan's Global wording is broader than the spec — if wrong: a campaign runs without a same-design ps0 precedent; the precondition check prevents it.
Preflight F5: Ruling: Task 8 adds a red test for image_diff (plant one in-domain payload write value change, assert a Diff naming that register/field) — a self-diff-only test passes a stub — if wrong: one extra test.
Preflight F6: Ruling: in rung 20 test.cpp, --entry is served as a one-class list through the same load/poison/compare helpers as --entries, with its printed output unchanged — removes verbatim duplication; Task 9's ENTRY=$A device control exercises the refactored path — if wrong: the proven --entry host path changes; the ENTRY control run and existing rung 20 regressions catch it.
Preflight F7: Ruling: Task 6a replaces Walk.chain's two inline value-set expressions with self.vals(...) — if wrong: none.
Preflight F8: Ruling: committed comments carry no plan-task or review IDs and no history ("moved from", "used from Task 13 on"); rationale text is kept (D18) — if wrong: none.
Preflight F9: Ruling: Tasks 7/19 add the five tools as bullets in rung 19 README's "Correctness instruments in `tools/`" list (no table exists) — if wrong: none.
Preflight F10: Ruling: Task 13 hoists `const llvm::DenseMap<uint32_t,uint32_t> *seedPtr = overlaySeed ? &*overlaySeed : nullptr;` once and passes it to the three calls; Task 14's probe nulls it — plan's probe references an undefined variable — if wrong: none.
Preflight minors (fix in passing, carried to the owning task): Budget 3x4 -> 2x4 (L160); L2015 "runs before" wrong under alphabetical order (6); _hop_verdict interface omits `extra` (6a, L2062); --diff input errors exit 1 vs 2 (8, L2656 vs L2243 — use 2); STALE check claimed but not written after t11/t12/t13/llama rebuilds (15, L4077 — write it); L3292 "the same" ambiguous (9); rdir undefined at L3932/L4073 (13/15 — define it).
Task 1: dispatched (sonnet; BASE 421299b7e); overlaps Task 0's llama rebuild — Ruling: allowed, Task 1 reads no llama artifact and Task 0 writes no repo file — if wrong: none.
Task 0: interim handback — Steps 1-3 done (L0=653/0 fail, T0=75, 76/76 c0 built, 5/5 read-only no-op rc=0 steps=0; ninja relinked aiecc, fresh install = baseline); llama ctrlpkt 1256s; 5 arms building; resume on DONE_REST for STAMP + validate.
Task 1: minor (deferred): txn_decode docstring attributes SCRATCH/UPDREG layouts to TxnEncoding.h; they are only in lib/Targets/AIETargetNPU.cpp.
Task 1: minor (deferred): no planted test for decode's header op-count/size mismatch branch.
Task 1: minor (deferred): BW branch does not name a truncated size field (fails late with IndexError/ValueError).
Task 1: complete (commits 421299b..4f9070e, review clean)
Task 2: dispatched (sonnet; BASE 4f9070e5e)
Task 2: ⚠️ basename resolution for moved builds not exercised by a Task 2 test — resolved: pinned by Task 4's test_model_resolves_by_basename (Review Focus 4).
Task 2: complete (commits 4f9070e..5b97e80, review clean)
Task 3: dispatched (sonnet; BASE 5b97e80f5)
Task 3: review ❌ — Critical: regmap parser silently drops shim 0x15000 (INTERRUPT_CONTROLLER_2ND_LEVEL_MASK, name ends in _MASK); fix round 1 sent to implementer (FIX_BASE 4427b2540)
Task 3: fix round 1/5 (1 addressed, 1 new open — _is_suffix_macro _WIDTH branch tautological; commits 4427b25..88c9b8b); round 2 sent (FIX_BASE 88c9b8b5d)
Task 3: fix round 2/5 (1 addressed, 0 open; commits 88c9b8b..36bbaa0)
Task 3: complete (commits 5b97e80..36bbaa0, review clean after 2 fix rounds)
Task 4: dispatched (sonnet; BASE 36bbaa03e)
Task 4: review ❌ — 1 Critical (runtime UPDREG on queue reg silently dropped), 4 Important (repeat_count ignored; unmodelled BD/queue writes; design device from MLIR not LOAD_PDI [plan-mandated]; coverage by total only). Fix round 1 sent (FIX_BASE 08e98cd9f).
Task 4: Ruling: UPDREG raises only on shim queue/BD/channel-ctrl targets; elsewhere a host write with unknown value — llama ships 48 RTP UPDATE_REGs, a blanket raise would make the tool unusable on llama — if wrong: an unknown-value write on some other register class escapes the register layer unless it treats None as any value (Task 6 dispatch must carry this).
Task 4: Ruling (plan-mandated design_device): cross-check LOAD_PDI vs walk device where they correspond; if they legitimately differ, document the intermediate reads precisely instead of a wrong check — spec: intermediate MLIR is not an input for what is checked — if wrong: an ELF-assembly PDI mixup is not caught by the model.
Task 4: minor (deferred): packet_list truncates a short tail / IndexError on odd tail.
Task 4: minor (deferred): plus//4 floors a non-word-aligned DDR offset.
Task 4: minor (deferred): payload-written pushes carry bds=[]; payload writes to shim BD registers untracked.
Task 4: minor (deferred): test_model_resolves_by_basename should also remove/corrupt a *.ctrlpkt.bin in the copy.
Task 4: minor (deferred): walk cache shares the devices dict; a separate cache dict is clearer.
Task 0: complete (no commits; operational — controller spot-check: validate 3 PASSED, 6 llama stamps saved, build_elf/<m> read-only, expand copy present, 76 arms, 76 c0_ dirs read-only; llama 6/6 rc=0 1046-1256 s; build_elf_pre_stamp kept per ruling)
Task 4: Ruling: check_pdi_device kept although no shipped entry carries its own LOAD_PDI (resident-PDI dedup), so the walk's device name from npu_materialized.mlir is a labelled assumption for the checkpoint — spec reads per-config loads from the TXN; the check covers builds that have them — if wrong: an ELF-assembly PDI mixup on shipped builds is outside what the model checks (record at Task 10).
Task 4: fix round 1/5 (4 addressed, 1 open — UPDREG on a BD word refused only for control pushes; commits 08e98cd..c9ebc5e)
Task 4: Ruling: any push (control or data) whose chain reaches a run-time-set BD raises — overrides the brief's deferred refusal (brief :78/:305); spec's fail-loud rule binds; a data chain resolved from stale word 7 can hide control payload — if wrong: a shipped build with runtime-patched data BDs is refused; round 2 checks llama for that.
Task 4: round 2 also: load_entry-level wiring tests for require_single_shot/check_pdi_device/check_coverage (helper-only tests can't go red if unwired); BW-at-queue-only test; HostWrite.value int|None.
Task 4: minor (deferred): _pdi_device duplicates cdo_decode.pdi_records' id->name lookup (unchecked [:-len(".pdi")] slice).
Task 4: minor (deferred): memtile (row 1) task-queue UPDREG recorded unknown, not refused; memtile queue pushes not modelled.
Task 4: fix round 2/5 (1 addressed, wiring tests added; commits c9ebc5e..4cf3dee) — but the round-2 ruling false-refused llama: 16/322 entries (op5_StridedCopy_*, shim col 0 BD 1 word 1 = data buffer address set at run time).
Task 4: Ruling (supersedes round-2 ruling): word-granular — any push refuses a run-time BD word the model reads (word 7 chain/valid, length, packet header fields); a data push with only unread run-time words (address, dims) is accepted and records its unknown words — the model derives nothing from a data BD's address; refusing it makes the tool unusable on llama — if wrong: a run-time data address that aliases a control buffer is outside the model (data-plane contract, scope table).
Task 4: fix round 3 sent (FIX_BASE 4cf3deead)
Task 4: fix round 3/5 (all addressed; llama 322/322 on both arms; commits 4cf3dee..014e836)
Task 4: minor (deferred): comment above CRITICAL_BD_WORDS says word 2 read / word 1 never read — reverse is true (w[1] read on the control path only, covered by require_known; w[2] refused conservatively).
Task 4: minor (deferred): module docstring "any push -- control or data" does not name the payload-issued-push exception.
Task 4: minor (deferred): Push.unknown_words has no consumer yet; the report layer should print it (Task 7 CLI).
Task 4: Ruling (load-bearing, carried to Task 5): a push issued by the control payload itself (bds=[], never chain-resolved) is RED in the token layer whether or not bit 31 is set — the model cannot resolve its chain, so it is unmodelled; spec forbids config ShimDMAOp under ctrl-pkt (G2 refusal) and expects none in shipped builds — if wrong: a shipped build carrying such pushes goes RED at the Task 10 checkpoint (a finding for the user, not a silent green).
Task 4: complete (commits 36bbaa0..014e836, review clean after 3 fix rounds)
Task 5: dispatched (sonnet; BASE 014e836ac)
Task 5: review ❌ — 4 Important: (1, plan-mandated) ordered token-less push admitted with a sync before its ordering push -> delivery gate green on a hang; (2) FT2 misses sync-before-push in one entry; (3) wiring untested end-to-end (tuple units); (4) cross-entry/second-pass carry untested. Fix round 1 sent (FIX_BASE 1d1465a55).
Task 5: Ruling: the plan's ordered_tokenless/schedule condition is replaced by a proof: no sync on the key before the ordering push, in-flight not token-issuing, ordered only when token_layer is clean for the entry — spec: NO-TOKEN accepts only pushes the token layer proves ordered — if wrong: some legitimately ordered pushes stay NO-TOKEN (conservative).
Task 5: minor (deferred): two PAYLOAD-TOKEN branches duplicate Finding construction; token-less payload push misnamed PAYLOAD-TOKEN; payload findings omit p.at.
Task 5: minor (deferred): sbx_model.epochs() still calls bare schedule (SystemExit on builds schedule_ordered accepts).
Task 5: fix round 1/5 (4 addressed, 1 new open — schedule debt released by any completion on the queue, not the partner's; commits 1d1465a..89e3df0). Round 2 sent (FIX_BASE 89e3df01e), incl. one shared "proven ordered" predicate for ordered_tokenless and TOKENLESS-CTRL.
Task 5: fix round 2/5 (all addressed; commits 89e3df0..93d297d)
Task 5: minor (deferred): schedule models bd_chain pushes only via dma_await_task; an ordered push whose partner is a chain push gives a false UNCLOSED (fails closed; unexercised).
Task 5: minor (deferred): ordered_tokenless calls match_syncs without carried (harmless: schedule_ordered teaches only when token_layer is clean for the entry).
Task 5: complete (commits 014e836..93d297d, review clean after 2 fix rounds; shipped builds RED=0, llama tokenless 4706/2393)
Task 6: dispatched (sonnet; BASE 93d297dcd)
Task 6: brief split — task-brief script folded 6a into task-6-brief.md; 6a text moved to task-6a-brief.md.
Task 6: Ruling: a HostWrite with unknown=True (run-time UPDATE_REG) to an in-domain register is RED (rule UNKNOWN-HOST-WRITE); out of domain it is ignored like any host write — the register layer cannot prove an invariant over an unknown value; the brief's code would TypeError on value=None — if wrong: a shipped build with a run-time write to a mux/demux/ctrl/queue/switch register goes RED at the checkpoint (a finding, not a silent green).
Task 6: coverage note (for Task 10 record): shipped builds have one LoadPdi (init), so the 4 LOAD_PDI models cannot diverge there; no register ends with >1 possible value on shipped builds; green is not broad-coverage evidence.
Task 6: review ❌ — 2 Important: (1, plan-mandated) Walk.land drops host-write/LoadPdi values issued in a chain window -> CTRL-ID and MUX-CLEARED green on real hazards (probes A, B); (2) LOAD_PDI reset/skip arms untested. Fix round 1 sent (FIX_BASE ecc63122c).
Task 6: Ruling: land keeps values a host write or LoadPdi introduced during the chain's window (overrides the brief's land) — spec: every value in the set must satisfy the invariant; host MMIO unordered vs earlier payload — if wrong: more RED than needed on host writes racing payload (conservative).
Task 6: minor (fixed in round 1): CTRL-ID-HOST detail masks with CONTROLLER_ID_MASK; UNKNOWN-HOST-WRITE marks dirty; comment on own[k] at packet check.
Task 6: fix round 1/5 (all addressed; commits ecc6312..659bd6e)
Task 6: complete (commits 93d297d..659bd6e, review clean after 1 fix round; shipped builds RED=0 all 4 models; llama 3.4 s/model)
Task 6a: dispatched (opus; BASE 659bd6ea0)
Task 6a: Ruling: hop check's llama cost (~27 s/model, ~110 s for 4 models) accepted without optimisation — offline gate, 12 llama arms ~22 min total — if wrong: slower checkpoint only.
Task 6a: minor (deferred): third inline value-set copy in suspect (sync_sat.py:467) = self.vals(k, {}, others).
Task 6a: minor (deferred): per-hop state/xstate rebuild (llama 3.4 -> 27 s/model).
Task 6a: minor (deferred): slot presence requires one fixed slot index across values (conservative; false RED possible on slot rewrites) — comment it.
Task 6a: minor (deferred): no unit case for right-msel/wrong-arbiter master or mixed good/bad master value set.
Task 6a: minor (deferred): circuit-mode masters selecting the slave port not considered (brief scope).
Task 6a: minor (deferred): ~150-char module docstring line near sync_sat.py:30.
Task 6a: complete (commits 659bd6e..5c8a5bc, review clean)
Task 7: dispatched (sonnet; BASE 5c8a5bc24)
Task 7: Ruling: FT5 stub returns [] only with no seed file; a present seed file raises (not implemented); --diff raises exit 2 — a stub returning [] would pass a post-G3 build silently — if wrong: none (Task 8 replaces both).
Task 7: review ❌ — 1 Important (plan-mandated): overlap_report is event-order, spec says earlier epoch.
Task 7: Ruling: keep event-order (a same-epoch host write racing a pending payload write is at least as unordered; superset list; report not gate) and correct the stated contract + pin it by test; --seed-required refuses when the seed is absent; seed-present refusal exits 2 — if wrong: the recorded overlap lists may include same-epoch pairs the spec would not list (conservative).
Task 7: fix round 1 sent (FIX_BASE 9d5d708c3)
Task 7: fix round 1/5 (all addressed; commits 9d5d708..392e79c)
Task 7: complete (commits 5c8a5bc..392e79c, review clean after 1 fix round; llama ctrlpkt_parallel CLI GREEN, 3m01s, overlap=2 addresses incl. 0x21F040)
Task 8: dispatched (opus; BASE 392e79c3b)
Task 8: Ruling: SEED-ABSENT Finding (RED, exit 1) supersedes Task 7's interim SystemExit(2) for required+absent — the brief's designed semantics; Task 7's was a placeholder — if wrong: none.
Task 8: review ❌ — 1 Important: seed check one-way (a seed missing a column passes FT5 and the FG3 residue count). Fix round 1 sent (FIX_BASE dfa599fbb), incl. minors 1-4 (zero-value removable, union-of-seeds predicate -> per column, non-identity image_diff test, black-misplaced comments) — Ruling: minors taken into the loop because they sit on the fail-open side of the G3 gate Task 15 relies on — if wrong: one extra small round.
Task 8: minor (deferred): per-record masked compare in seed_check can false-red if several CDO records share an address (compare against the fold).
Task 8: fix round 1/5 (all addressed; commits dfa599f..c2b5658)
Task 8: minor (deferred): no named test for one packet index fanned out to two columns in removable_for (verified ad hoc by re-reviewer); no direct test of removable_for on a written-but-unseeded column.
Task 8: complete (commits 392e79c..c2b5658, review clean after 1 fix round)
Task 9: dispatched (opus; BASE c2b565864) — first device task
Task 9: BLOCKED (device) — runs 1-8 PASS (ENTRIES=A, ENTRY=A, A,B,A on all six arms; A=gemv_rope B=rmsnorm X=shim col 1); run 9 (12-class list on h9_r20_off_ps0) timed out at position 10 main:gemv_ffn_rms with a TDR (aie2_tdr_detect, ctx 15); validate 3/3 before and after; runs 10-14 not run; no retry. sync_sat GREEN on that list. Commits 7444eda (campaign.py) and 0533d61 (rung 20 host). Plan STOPPED per Global "a hang stops the plan and goes to the user".
REVISION (user, 2026-09-26): cleanup re-scoped to drains/epochs (spec Revision 5). G3 dropped; Plan 1a ends with the tool: Task 9 and Tasks 11-18 withdrawn; Task 10 (checkpoint) + Task 19 (records) remain. Task 9's review not run (task withdrawn). Pending user decision: revert Task 8's G3-only code (stream_diff, image_diff, seed_check) and Task 9's host (0533d61)?
Removal: dispatched (sonnet; BASE f1f0ade15) — revert 0533d61, c2b5658, dfa599f; remove Task 7 seed stub + --seed-required; README bullets
Deleted build_elf_pre_stamp (189 GB, user-approved 2026-09-26).
Removal: done (commits e1323e0 c74641c 3f9efaf 353a1bf); controller re-ran suite with env: 157 OK (agent's 17F/17E were its missing env). Review dispatched.
Removal: complete (commits f1f0ade..353a1bf, review clean). Task 10: dispatched (sonnet; BASE 353a1bf8a); preflight F3 (wormhole on c0 ps1 for Tasks 17/18) moot — those tasks withdrawn.
Task 10: complete (commit db151e8, review clean; 148/148 rung + 6/6 llama GREEN)
FINAL REVIEW (opus, 421299b..db151e8): With fixes. 0 Critical; 4 Important: (1) in-flight value set depends on push order (S2 risk); (2) V2 needs cross-entry extension (fails closed today; relaxation trap); (3) Task 9 GREEN-on-TDR missing from the record; (4) V1 merged-sync semantics unlabelled. Minors 5-9.
Final: Ruling: one fix wave takes I1, I3, I4, minors 5-8, plus triage items: refuse payload writes into the shim BD range (fail closed; G2's backstop gone), 6a unit cases (right-msel/wrong-arbiter; mixed master value set), CRITICAL_BD_WORDS comment; I2 and circuit-mode masters are recorded as preconditions of the V2 / S2 plans (not built now: KISS, V2 fails closed today) — if wrong: V2/S2 plans carry those tasks.
Final: fix wave dispatched (opus; FIX_BASE db151e8f6); full checkpoint re-run required (register-layer change).
Final: fix wave done (commits db151e8..2e4b83b; 160 OK; checkpoint re-run byte-identical 148/148 + 6/6). Scoped re-review dispatched.
Final: re-review — all 9 findings ADDRESSED, no new Critical/Important. minor (deferred): main's catch of ValueError/struct.error also hides a genuine model-code bug's traceback (fails closed).
Task 19: records — rung 19 README checkpoint (2e4b83b), vault lab Progress + hub Latest (obsidian c2a879f), landed.
PLAN 1a CLOSED (as revised). Ledger kept (user convention).
