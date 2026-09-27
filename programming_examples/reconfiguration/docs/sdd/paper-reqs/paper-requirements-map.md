# Paper requirements → implementation map (ctrl-pkt-reconf-bcast-0)

Read-only research, 2026-09-26. Sources:
- Paper feed: `/home/kimko/aie2p-gmk/ctrl-pkt-paper-0/obsidian/1-maps/ctrl-pkt/`, cited below as
  - **TK** = `paper-inband-reconfig-tasks.md`
  - **D** = `paper-inband-reconfig-draft.md` (draft r5)
  - **O** = `paper-inband-reconfig-outline.md`
  - obsidian HEAD `11f1ec2` ("iteration rounds 3-5 … final writing pass")
- The vault notes are still changing: five commits on 2026-09-26, the latest being the r5 writing pass. The draft calls
  itself "r5 … not re-reviewed" (D:13).
- The LaTeX repo `ctrl-pkt-paper-0/aie-ctrlpkt-reconfig` holds only its initial commit (`18e5b68`), so it contains no
  paper text yet.
- Code: mlir-aie `ctrl-pkt-reconf-bcast-0` @ `e031c3712`. The feed's seams cite `0533d6117`, so its line numbers have
  drifted; the file:line references below are re-verified against HEAD.
  - `R` = `programming_examples/reconfiguration`
  - `T` = `$R/19-ctrl-multicast-bench/tools`
- G1/M0 status: code landed.
  - G1: 9618ea4a9, 14564d7e7, bdf3844ae, 0474492d9, 4be7d53b2, e031c3712.
  - M0: b70b86293.
  - Plan Task 6 has started: `$TMPDIR/g1_ledger.md` records d1_ vs c0_ at 76/76 identical.
  - No G1 or M0 device run has happened yet (plan Tasks 9-12 are open).
- amd-iron checkout `amd-iron-ctrlpkt`: branch `ctrl-pkt-reconf-bcast-0-llama` @ `cd256e3`.
  - It is **committed locally, 3 ahead of `bare/ctrl-pkt-reconf`, working tree clean**.
  - The feed's T1 note ("uncommitted") is out of date: the arms are committed but not pushed.

---

## 1. Requirements that need code or tooling here

Legend:
- **MC** = touches multicast passes/code (overlay, dedup, span prefix emission), so coordinate with the user first.
- **IRON** = needs an amd-iron commit or push (user go-ahead).
- **Dev** = device time needed for acceptance.

| id | pri | what the draft needs (quote, file:line) | current state (verified) | change needed (files, option, acceptance) | deps | MC | IRON | Dev |
|---|---|---|---|---|---|---|---|---|
| **T1** flag hygiene | P0 | "arms must be what the paper says they are" (TK:45). Serial = "one `NpuDmaMemcpyNd` + one `NpuSyncOp` per batch" (TK:48) | **llama part done in the checkout.** `base.py:699-706` maps `ctrlpkt[_…]` to `--ctrlpkt-parallel-shims[=false]` (commit `e48f885`). `ctrlpkt` is already the serial arm and `ctrlpkt_parallel` passes the bcast-0 flag. A separate `ctrlpkt_serial` name is unneeded. **Rung 18 is still wrong.** `PARALLEL ?= 0` (`$R/18-reconfig-scaling/Makefile:43`), so the default is serial. `par_tag` = `_par` on the **serial** ctrlpkt artifact (`:140`); the aiecc flag itself is right (`:110`). `run_campaign.sh:39` sets `OUT` to the foreign `/scratch/jkimko/...`. | 1. Rung 18: rename the tag to `_ser` on PARALLEL=0 (as rung 17 does, `17-*/Makefile:99`), or document the quirk in the arm map. The ELF name changes but no `.bin` does. Prove it with `$T/artifact_diff.py` over the six `pr_*` / `c0_r18_*` builds: only the file names change, and the host `--tag` follows. 2. Default `OUT` to `$TMPDIR/r18_campaign`. 3. Push the 3 amd-iron commits to the bare. | none | no | **push: yes** | no |
| **T2** dispatch-fair blockwrites fold | P0 | "Against blockwrites in single-dispatch packaging the ratio is ⟨E1⟩×. … The packaging pairs agree" (D:217). Table 2 "blockwrites (shipped; and single-dispatch)" (D:197) | **Not built.** aiecc refuses loadpdi together with `--expand-load-pdis` (`tools/aiecc/aiecc.cpp:2381-2389`), and write32 together with expand (`:2367-2374`). `AIEExpandLoadPdi` already has a `with-reset` preload of `@empty` (`lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp:147-178`). It also appends the parity reset per sequence (`:430-450`). `AIEApplyReconfigMethod` expects exactly one load_pdi per entry for the write32/ctrlpkt `expectInit` path (`AIEApplyReconfigMethod.cpp:97-121`). Rung 18's blockwrites arm is whole-context only (`EXPAND=1`, `18-*/Makefile:129-132`). | Add the new method `--reconfig-method=blockwrites` (additive enum value in `CommandLineOptions.h:45,419-429`; the names are a serialized contract, so add and never rename). It does per-entry `@empty` reset + full config as write32/blockwrite, with no self-clear and no shared init. `AIEApplyReconfigMethod` keeps each entry's reset (like `loadPdiNoInit`). Resolve the parity rule so consecutive runlist entries alternate the empty PDI without doubling resets per entry. Add a lit test under `test/dialect/AIEX` and the rung 18 arm `METHOD=blockwrites` (union model, own tag). **Accept:** per entry, 1 reset + full config, no teardown, checked by the T11 decode. Existing arms byte-identical (artifact_diff). Device PASS at 8x4. | T11 decode helps | no | no | ~0.2 h |
| **T3** sort-forced serial (= spec K1) | P0 | "*Tile sort* acts on serial. It cuts Micro-8x4 at PAD 0 from 287 to 128 transfers" (D:229). "{serial, column-parallel} × {multicast off, on} at matched sort" (D:175) | **Not built** (no `sort-tiles` anywhere in `tools/`, `lib/` or `include/`). The sort runs only under `ctrlPkt && (parallelShims \|\| multicast)` (`tools/aiecc/IRTransforms.h:1208-1212`), so serial `off` (and serial `xroute`) are the only unsorted arms. Spec K1 (`docs/ctrl-delivery-cleanup-spec.md:406-415`, FK1 :644) is kept in revision 5 as item 6 (:52). Rung 18 records the confound: 287 vs 128 (`18-*/README.md:442,473-481`). | Add `--ctrlpkt-sort-tiles=auto\|on` (`CommandLineOptions.h`), OR it into `IRTransforms.h:1208`, thread it through `getExpandLoadPdiPipeline`, add the rung knob `SORT=on` in `common/common.mk`, and add the rung 18 arm `off` serial sorted. Add the lit/cl::opt test (FK1). **Accept:** `auto` gives 76/76 byte-identical (artifact_diff c0_/d1_). `on` + serial at 8x4 PAD 0 gives 128 transfers (sbx_model / T5). `deliver.py` passes. Device PASS. | none | no (the sort pass is shared with multicast, but the knob only widens its gate) | no | ~0.2 h |
| **T4** split-await lever | P1 | "each column-parallel chain is cut into *k* ∈ {1, 2, 4, 8} awaited sub-chains over a byte-identical payload" (D:228). Matched-await pair "column-parallel with *k* equal to the tiles per column" (D:171,246). 2×2 PAD × k (D:254) | **Not built.** M0's `--ctrlpkt-probe-enable-waves=W` (`CommandLineOptions.h:467-472`, `AIECtrlPacketToDma.cpp:813-835`) is **similar but different**: see the comparison below the table. | Add the hidden probe `--ctrlpkt-probe-split-await=k` (default 0/1 = today). In `pushColumnChains`/`emitOne` (`AIECtrlPacketToDma.cpp:615-665`), cut each column's config chain into k sub-chains at BD (tile) boundaries. Each sub-chain gets its own `issue_token` push. Issue order: the first sub-chain of every column, await all, then the next (the waves shape, so lanes stay parallel). Keep `startOffset`/`totalSize` and "one BD = one tile" (the TLAST invariant, :416-429). Skip phases that carry a span prefix, as the waves probe does (:815-817). Update `sbx_model.schedule` (`$T/sbx_model.py:317`) and `sync_sat.py` as needed. Add a rung knob `PROBE_SPLIT=k` in `common.mk` next to `PROBE_WAVES` (:98-105). **Accept:** k=1 byte-identical. For k ∈ {2,4,8}, the `.ctrldata` payload is identical to k=1 and there are k× awaits per config epoch (T5). `sync_sat` GREEN. Device PASS at 8x4 PAD 0 and one larger PAD. k is capped by tiles per column (≤6 at rung 18). | T5 counts | adjacent (same emitter as span; skip prefix phases, as the waves probe does) | no | ~0.5 h |
| **T5** per-arm counts CLI | P0 | Table 3 "transfers, awaits, epochs; busiest-lane and total bytes" (D:219). "*N* = 128 (sorted) against *E* = ⟨T5⟩" (D:161). "290 of the 322" (D:248) | **Pieces only, no CLI.** `$T/txn_decode.py:34-64` decodes W/BW/MW/SYNC/PATCH/LOADPDI and fails loud on unknown opcodes. `$T/sbx_model.py:309-330` (`epochs`, `schedule`). `common/sizes.py` (SIZES). `net_stats.py`, `sync_model.py`, `sync_sat.py`. There is no `arm_counts.py`. | Add `$T/arm_counts.py <elf\|build-dir> [--csv --json]` giving per entry: write32/blockwrite/maskwrite/load_pdi counts, SYNC (awaits), pushes, transfers, epochs, BDs, busiest-shim bytes per epoch, total control bytes, resets per switch, init ops. It must also report enable-epoch presence (G1), and llama cross-column byte share (TK:179). Add unit tests to `test_tools.py`. **Accept:** it reproduces rung 18 README epochs/BDs/busiest words (`18-*/README.md:440-444`), 287/128, and the llama enable-drain count. It resolves "290 vs 322" (TK:174) and **must count G1 builds**, where the enable epoch is gone. | none | no | no | none |
| **T11** ELF resets per arm | P0 | Table 3 "resets per reconfiguration; one-time setup" (D:219) | `txn_decode.py` sees `LOADPDI` (`:57-58`). There is no per-arm reset table. | This is a mode of T5 (`arm_counts.py --resets`), run on one ELF per arm. The lab table records the hashes. | T5 | no | no | none |
| **T6** critical-path fit/predict | P1 | "A probe block runs first and fixes all seven constants: the split-await pair, the PAD step, CP writes at two sizes, and the reset pair … committed with a hash" (D:213) | **Not built** (no `critical_path.py`). M0 (`b70b86293`) supplies two probe series (drain slope, op slope), which the paper's model does not have as terms. | Add `$T/critical_path.py fit\|predict` covering the model, the 3 ablations and the leave-one-out mode, with `predictions.json` + sha256. Validate against recorded M° points (e.g. 395.2 / 113.4 us, `18-*/README.md:452-453`). If T4 slips, fit c_aw from M0 waves (see the comparison below the table). | T5, (T4 or M0) | no | no | probes in campaign |
| **T7** delivery selector | P1 | "its choice of delivery … within ⟨E⟩% of the measured best" (D:268). Currently in the fallback / fork, D:322,388 | **Not built.** Flags are program-wide (`CommandLineOptions.h:192-217,441-459`). | Add `$T/select_delivery.py`: build the candidates offline, run T5, then T6, and rank. It must include `--ctrlpkt-merge-enable` as a candidate dimension. | T5, T6 | no | no | none |
| **T8** selection regret | P1 | "the fixed rule 'column-parallel, multicast off' ties the best everywhere except…" (D:268) | not built | A script over T12 CSVs that computes regret and the fixed-rule baseline. | T12 | no | no | uses T12 |
| **T9** Decode-12 arms | P1 | "Decode-12 … the model's choice on real operators (§5.8)" (D:189) | Rung 20 has only ctrlpkt `MODE=off\|column\|span × PARALLEL_SHIMS` (`20-*/Makefile:45-58`). `union_flags` hardcode `--reconfig-method=ctrlpkt` (:52-54). `BW=1` oracle (:151). There is no write32 arm and no MERGE_ENABLE in its arm list (common.mk does forward `MERGE_ENABLE`). | Add a rung 20 `METHOD=ctrlpkt\|write32` knob (T9b), with the method tag in the artifact name. Artifact-diff the default. Add per-operator timing via existing `interval_modes.py` / campaign tooling. | T5 | no | no | in T12 |
| **T10** llama arms | P0 | "blockwrites → reset-free CP writes → serial in band → column-parallel" (D:275-277) | All arms exist in the checkout (`base.py:645-656`: None = shipped fused expand, `write32`, `ctrlpkt` serial, `ctrlpkt_parallel[_column\|_span]`). `LLAMA_DISPATCH_LOG` is at `llama_npu.py:45,1299`. G1 on llama runs via `AIECC_EXTRA_FLAGS=--ctrlpkt-merge-enable` (plan Task 7), with no amd-iron change. | Push the checkout. Record per-token `main:init` state in run metadata (a `20-*/tools/llama_timing.py` field). If G1 is a paper arm, add a named method (`ctrlpkt_parallel_merge`) rather than an env var, so the arm map is self-describing (optional, IRON). | T1 push | no | push (+ optional commit) | in T12 |
| **T13** multicast net arms | P1 | "Nets {off, within-column, cross-column, grouped}" (D:264) | `column`, `span`, `span-groups`, `xroute` and `array` exist (`CommandLineOptions.h:192-217`). Rung 18 accepts only `off\|column\|span` (`18-*/Makefile:45-47`). Span keeps its post-prefix epoch (S2 not built). Under G1, span with a cross-column prefix keeps its enable epoch (`AIECtrlPacketToDma.cpp:549-553`). | Freezing the net list is a user decision. Code: add `SPAN_GROUPS` to rung 18 (rung 17 has it, `17-*/Makefile:89-92`). T5 must count rule slots and drains. | T5, user | **yes** | no | in T12 |
| **T14** one-shim chained arm | P0 | "one-shim chained (every stream through one shim, awaited per epoch: one lane)" (D:49). "It builds at 2 and 4 columns, for cores only … all three arms use that same design" (D:239) | **Mostly exists as `xroute` + shim-parallel.** `planXroute` (`lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp:241-268`) sources every non-lowest-column core from the lowest column's shim, on globally-unique ids. Its BDs join that column's chain (`AIECtrlPacketToDma.cpp:129-149,615-623`). The rung 19 `COLS=2 xroute` ps1 delivered on device: "column 1's carries only its shim" (`19-*/README.md:586-617`). Builds `b0_r19_xroute_ps{0,1}` exist. Rung 18 rejects `xroute` (`18-*/Makefile:45`). **Caveat:** G1 never merges an xroute config (`srcCol != col`, :554-561), so under MERGE_ENABLE column-parallel loses an epoch that one-shim keeps, which confounds the arm. | Run the three arms on **one design**: rung 19 COLS=2 and COLS=4 (cores only, fed via column 0's memtile) with `off` ps0, `xroute` ps1 and `off` ps1. Confirm the COLS=4 id budget builds (`getGloballyUniqueControllerId` fails loud). Optionally allow `xroute` on rung 18 (Makefile filter + tag), but rung 18 memtiles/shims still ride their own shims, so it is not pure one-shim. The matched-await pair needs T4. **Accept:** decode shows a single core chain on the source shim. Build at COLS=4 or record the failure. Run with MERGE_ENABLE **off** on all three arms, or extend G1's "one shim's stream carries config+enable" case to xroute. | T4 (for the matched pair) | **yes** (xroute is an overlay multicast mode; mostly run, not edit) | no | ~1 h |
| **E3p′** arrival probe | P0 | "a core in the farthest tile polls a sentinel written by the transfer's last word and timestamps it against the token's return" (D:77) | **Nothing exists.** | A new probe design (rung 19 variant or new rung dir). The last control word writes a sentinel into the farthest core's data memory, and the core spins on it. Right after the await returns, the host issues a CP `write32` of a second sentinel to the same memory. The core records which it sees first (plus its cycle counter). Seeing the CP sentinel before the ctrl sentinel proves the token preceded arrival; the reverse proves nothing (draft fallback D:330). No multicast. **Accept:** builds, `sync_sat` GREEN, device PASS on the control arm. | none | no | no | ~0.5 d |
| **T15 / E3s** await split | P1 | "Timestamping both edges of each await … attributes ⟨E3s⟩ of *c_aw* to the token's return and the rest to firmware" (D:233) | Nothing exists. M0's `ctrl-id-repeats` (`CommandLineOptions.h:473-478`, `AIEDmaToNpu.cpp:970`) measures firmware cost per host op, which is a **partial** stand-in: c_aw − ops-per-await × c_op bounds the non-firmware share. | Investigation first: a shim-tile event trace (DMA task-complete vs next BD start) would consume a shim channel and packet ids that the control overlay pins, which is a conflict. Recommend the M0-based bound plus the draft fallback (D:333). | M0 | no | no | 1-2 d if traced |
| **T16** 8-column end-to-end | P1 | "a real operator whose cores span all 8 columns (candidate: rung 17 MatMul-8 …; needs incumbent arms)" (TK:173) | Rung 17 is a NUM=1 union fixture (`17-*/Makefile:18`, NUM guard). `METHOD` comes from common.mk (`common.mk:55`), and `DATA=1` gives the floor (`17-*/Makefile:103-115`). The write32/loadpdi builds on rung 17 are **unverified**. There is no whole-context warm/blockwrites path (no `--standalone`). | Build-check `METHOD=write32\|loadpdi` at C=8. Add a standalone/whole-context path for warm/blockwrites (port rung 18's `design_c%_sa` + `EXPAND`) or use T2's fold. NUM=1 means repeated config_1, so it gives no distinct-config switching; say so. | T2 | no | no | ~0.5 d |
| **T17** pinning cost | P1 | "Pinning the control routes … is a result in its own right" (D:54) | `--ctrlpkt-pinned-overlay=adapt\|blind\|off` exists (`CommandLineOptions.h:524-535`). Rung 17 has `PIN` (:73-78). `common/corpus_sweep.py` classifies designs as routes-bare / routes-autopkt / no-route. | Add a `--pin` axis to `corpus_sweep.py` (routability with vs without reserved masters). Report rule-slot occupancy from `net_stats.py`. Kernel time comes from rung 17 `DATA=1` ctrlpkt vs a plain (non-fold) build of the same design (needs a no-overlay arm). | none | no | no | ~0.5 d |
| **T18** diff-only CP arm | P1 | "No arm writes only differences" (D:115). Fallback D:337 | Not built. There is no delta pass. | A write32 delta pass against the predecessor configuration needs a fixed runlist order at compile time and cross-entry state. The effort is unknown. **Recommend skipping** and using the byte-headroom bound (D:179), per the draft's own fallback. | T5 | no | no | — |
| **#18** floor / null switch | P0 (fairness, D:209) | "Per method, the same dispatch with a null reconfiguration; we report dispatch minus floor" (D:209) | Rung 17 has `DATA=1` data-only entries. **Rung 18 has none** (no DATA knob in `18-*/Makefile`). There is no null-switch config for the CP arms. | Add rung 18 `DATA=1` plumbing (`--data-only-entries` + host `--data-entry`, as in rung 17). For CP arms, add a null-config arm (gen.py `--null`: config identical to the previous one, or zero writes). **Accept:** default byte-identical. | none | no | no | cheap |
| **#11** folded-enable falsifier | optional (TK:147) | "folding the enable into the configuration epoch corrupts ⟨E3⟩ of ⟨E3⟩ configurations" (D:248) | **G1 changes this row** (see §4). G1 folds the enable only where proved, so an unproved fold is a new probe. | If wanted: a hidden probe `--ctrlpkt-probe-merge-enable-unproved` that skips the proof check in the merge (`AIECtrlPacketToDma.cpp:531-547`), run on a core that does **not** wait on host data. Wedge risk: an early core start on partial config. Only if cheap and wedge-safe (TK:147). Needs a user decision. | G1 | no | no | risky |
| **E3** enabler ablations | P0 (supporting) | "the §3.4 failures are reproduced (E3)" (D:211) | Only pinning-off has a knob (`--ctrlpkt-pinned-overlay=off`). Memtile DMA reset, packet-only teardown, two-run descriptors, offset-keyed dedup and the unfolded masked write have **no disable knob**. They were fixed in code, and the record holds their failures (TK:140 "M° for most"). | Either cite the recorded M° failures (cheapest; TK:140), or add hidden per-enabler probe flags (several passes, some in dedup = MC). Recommend citing, and re-running only pinning-off plus the 2-3 poison arms (claim #5, which needs poison-state host code in rung 18 `test.cpp`). | — | dedup-related ones: yes | no | ~0.5 d |

**T4 vs M0 enable-waves: what differs, and whether one can serve the other**
- **Phase.** The waves probe acts only on the **enable** phase: 1 BD per core, a tiny payload, fixed across PAD. T4 acts on the **config** phase, which carries the bytes.
- **Variable moved.** Waves group whole columns into W drained waves. The total awaits stay the same (one per column chain); what grows is the number of serialized drains on the critical path, capped at the columns with enables (8 at 8x4, 2 for llama). T4 multiplies awaits per lane by k, in both the total and the critical-path count.
- **G1 conflict.** Waves are meaningless under `--ctrlpkt-merge-enable` on proved configurations, because there is no enable phase left.
- **Where waves can serve T4:**
  - They give a clean unit probe of *exposed* per-await latency at fixed bytes and fixed total awaits. That is a valid c_aw input for T6/C2's slope, provided the paper defines A_i as critical-path awaits.
- **Where waves cannot serve T4:**
  - Claim #10 / C3(iii), the matched-await pair. It needs tiles-per-column awaits on each config lane.
  - Claim #12 / C4, the PAD × k interaction. Waves predict *no* interaction by construction.
- **T4 does not replace M0's op probe.** The op probe (`ctrl-id-repeats`) isolates host-op cost, which T4 does not.

---

## 2. Device campaigns only (no code once the rows above exist)

- **T12**, the campaign (TK:111-116).
  - Blocks: E1 headline, E2 size/width sweeps, E2m, E6 (after T4), E7 (after T9), E4 llama.
  - The serial A/A drift test.
  - The "must explain or erase" rung 15 vs 18 gap (253 vs 115-119 us). That is analysis plus possibly a TWO_INPUTS arm, which already exists (`18-*/Makefile:56`).
- **C1 / claim #6**: blockwrites fold vs write32. Device only once T2 exists.
- **Claim #3**: write32 correctness gates at E1. The gates exist ("free", TK:139).
- **Claim #13 / #14**: PAD and width sweeps. The rung 18 `PAD` / `COLS` knobs exist (`18-*/Makefile:40-42,73`).
- **Claim #20**: zero device timeouts across the campaign. There is also an offline planted-deadlock case: `wormhole.py` has tests, so check whether a planted red case already exists in `test_tools.py`.
- **Matched-sort multicast 2×2** (TK:175): device only once T3 exists.
- **G1 and M0 themselves**: plan Tasks 9-12 (rungs, then llama, M0 campaign, G1 paired effect). Their numbers feed the paper directly (see §4).

## 3. Out of scope (TK:22)

- Authors, tags, freezes.
- The overlay-erosion root cause: the per-token `main:init`, which the user is investigating. It is also spec item V4.
- FPGA-PR framing.
- By the feed's own ordering: T6b (P2, per-configuration selection). It touches sort/dedup gating per sequence (`IRTransforms.h:1204-1223`), so it would be MC anyway.

## 4. Draft sentences the mechanism contradicts today, or that G1/M0 (and the kept spec items) make stale

Two kinds of problem:
- **Contradicts today:** already inconsistent with the emitted artifacts, independent of G1.
  - Every shim-parallel config has **three** epochs today: config, enable and teardown. The teardown is an in-place parallel phase in the trailing region (`AIECtrlPacketToDma.cpp:838-846`). Span has 4 epochs. Rung 18 records this: "epochs / BDs … 3 / 128 … busiest-shim words per epoch 1873, 12, 252" (`18-*/README.md:442`). TK:147 also says "3-4 epochs/switch".
  - "Each pays one enable await" is imprecise. The enable epoch is one drain whose awaits equal the number of columns carrying enables; for llama that is up to 2.
- **G1 (opt-in, shipped in code, device pending):**
  - For a configuration whose every enabled core is proved to wait on host-fed data, the enables ride the tail of their own column's config chain, and the enable epoch disappears (`AIECtrlPacketToDma.cpp:516-573`, `CommandLineOptions.h:448-459`).
  - The barrier's job moves onto the data path: the core blocks until host data that is issued after the config-epoch awaits.
  - Configurations that are unproved, cross-column (span prefix) or cross-sourced (xroute/array with a residual) keep the epoch, with a remark.

| file:line | sentence (abridged) | status |
|---|---|---|
| D:45 | "before it starts anything that must follow, such as the cores' enable, it must *await* a per-channel completion token" | **Stale under G1.** For proved configurations the enable follows no await; it rides the chain. Change the example to "such as the host data that starts the cores", or qualify it. |
| D:49 (Fig. 2) | "with the enable barrier as a vertical line … column-parallel (four lanes, a configuration epoch, then an enable epoch)" | **Contradicts today** (the teardown epoch is missing). **Stale under G1** (the enable epoch is gone where proved). |
| D:66 (Terms) | "*Enable barrier:* cores are enabled only after every configuration transfer has been awaited." | **Stale under G1.** It becomes "…unless the compiler proves the core waits on host data issued after that await". |
| D:95 | "Issue-only completion forces two barriers. The *enable barrier* keeps a core from starting on a partly written configuration" | **Stale under G1.** Proved configurations need no enable barrier: data gating plus in-stream order discharge it. |
| D:101 | "All chains are started, then each is awaited: first the configuration epoch, then the enable epoch." | **Contradicts today** (the teardown epoch follows). **Stale under G1.** |
| D:151 | "B needs one configuration epoch and one enable epoch (*E* = 2)." | **Contradicts today** (E = 3 with teardown, or teardown must be defined out of E). **Stale under G1** (E = 2 with teardown, or 1 without). |
| D:158-159 (Table §4.2) | one-shim chained "2", column-parallel "2" awaits on the busiest lane | Same as D:151. Under G1, column-parallel is 1 (+ teardown), while one-shim (xroute) stays 2, since G1 refuses srcCol≠col. That asymmetry also affects the T14 comparison. |
| D:248 | "The awaits that remain are owed. … 290 of the 322 configurations enable cores, and each pays one enable await [verify]. Without the enable barrier a core could start on a partly written configuration: folding the enable into the configuration epoch corrupts ⟨E3⟩ of ⟨E3⟩ configurations." | **Directly changed by G1.** For proved configurations the enable **is** folded into the config epoch, and G1's acceptance is device PASS. The owed awaits become "the enable epoch is owed only for cores that do not wait on host data; the compiler proves which". "Each pays one enable await" should be "one enable drain (one await per enabling column)". 290 is an upper bound; the G1 count per token comes from T5 on the G1 build. The falsifier becomes an *unproved* fold (§1 row #11). |
| D:374-376 (fallback) | "If it passes a long soak: 'The barrier is conservative here…'" | G1 is the principled version of this branch: the barrier is conservative exactly where the checker proves data gating. The fallback should cite G1. |
| D:127 (gaps) | gap (iv) "…that its writes arrive before the tile's enable is assumed from in-order delivery" | **Add a G1 gap.** Under G1 a column-multicast enable (spare id) follows members' residuals (native ids) with no drain. That relies on the two routes sharing one trail (pinned overlay), checked per build by `deliver.py` ORDER (`AIECtrlPacketToDma.cpp:516-529`). |
| D:104, D:131 | "every build runs a conservative wormhole-deadlock check under the epoch discipline" / "Each build checks per-tile order, control-port reachability, rule budgets and deadlock" | Incomplete. Builds now also pass `sync_sat.py` (token/register/hop gate), and under G1 `aie-ctrlpkt-core-start-check` runs as well (`IRTransforms.h:903-904`). Worth a clause. |
| D:213 | "the split-await pair, the PAD step, CP writes at two sizes, and the reset pair" | Conditional. If T4 slips, M0's waves probe can be the c_aw probe (§1). The model then needs M0's op term, or a statement that it is absorbed in S. |
| D:229 / D:363 | "*Tile sort* acts on serial. It cuts … 287 to 128" | Needs T3/K1 to be a same-arm pair. Today it is a cross-arm (sort-confounded) count, as the fallback D:363 already says. |
| D:45, D:52 | "awaits once per chain per batch" | Correct today. It **becomes stale if V1 ships** (kept item 5, one wait per epoch via MERGE_SYNC; investigation only). |
| D:102 | multicast costs "for some nets, one more await" | Correct today (span post-prefix epoch). It **becomes stale if S2 ships** (kept item 3). |
| D:248 / TK:147 | "3-4 epochs/switch" (TK) | **Becomes stale if V2 ships** (teardown drain, kept item 1): one fewer epoch per config, 322 per token. |
| O:65 | column-parallel "config epoch(s), then the enable barrier" | Stale under G1, as D:101. |
| D:31, D:45, D:308 | "awaits, not bytes" thesis | **Not contradicted.** G1 and M0 strengthen it: G1 removes up to 290 drains per token at unchanged bytes, and M0 measures drain vs op cost at fixed bytes. The paper could report G1 as the in-band analogue of "remove awaits the fabric does not require", with the compiler proof as the enabler. |

Minor code note: the M0 comment at `CommandLineOptions.h:461-466` says "Both add host operations at an unchanged epoch count", but enable-waves adds drains (epochs). The plan's wording (plan:62-65) is right. Fix the comment in the next commit that touches the file.

---

## 5. Recommended implementation order for the next plan (code only)

Ordered by highest paper impact first, in small reviewable increments. "Unattended" means no user decision is needed; every item keeps default-byte-identity proven with `artifact_diff.py`.

1. **T5 `arm_counts.py` + T11 resets mode.** Unattended, offline, and P0. It feeds Table 3, §4.2, the 290/322 audit, the llama cross-column share, and the G1 epoch count. It is the prerequisite for T6/T7 and for every acceptance below.
2. **T3 `--ctrlpkt-sort-tiles=auto|on` (K1).** Unattended. It is P0, already specified (spec K1 / FK1), and one condition plus one option. It unlocks C2's sort lever and the matched-sort 2×2 for C5.
3. **T1 rung 18 tag + `run_campaign.sh` OUT.** Unattended, a Makefile-only change. The amd-iron **push needs the user's go-ahead**.
4. **#18 rung 18 `DATA=1` floor.** Unattended, host + Makefile, P0 fairness.
5. **T2 `--reconfig-method=blockwrites` fold.** Mostly unattended. It is P0 and the reviewers' top risk. It adds an enum value to the serialized method contract, so confirm the name with the user (IRON may later pass it).
6. **T4 `--ctrlpkt-probe-split-await=k`.** Mostly unattended. It edits the shared phase emitter, so skip span-prefix phases as the waves probe does, and tell the user because it sits beside span. It is the cleanest C2/C3(iii)/C4 lever. If it slips, use M0 waves for c_aw.
7. **T14 run plan on rung 19 COLS=2/4 (`xroute`).** Mostly existing code, but **needs the user**: xroute is a multicast/overlay mode, and whether G1 should cover xroute (to un-confound the arm) is a design decision. At minimum, run it with MERGE_ENABLE off.
8. **E3p′ arrival probe design.** A new small rung variant. Unattended as a build; device later.
9. **T6 `critical_path.py`, then T7 `select_delivery.py`.** Unattended, offline Python. Due before the campaign (10-01) for the committed-prediction protocol.
10. **T9b rung 20 `METHOD=write32`.** Unattended.
11. **T17 corpus_sweep `--pin` axis.** Unattended.

Deferred, or needing user decisions:
- T13 net freeze (user; MC).
- The #11 unproved-fold falsifier (user; wedge risk).
- The E3 enabler knobs (cite M° instead).
- T15 trace-based split (feasibility first).
- T16 rung 17 incumbent arms (after T2).
- T18 diff-only arm (skip, use the byte-headroom bound).
- T6b (P2, MC).

The draft edits from §4 belong to the paper workspace: send it the table once G1's device result is in (plan Tasks 9-12).
