<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Delivery cleanup: V2 (the teardown drain) (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Status: stopped after plan review r1 (2026-09-26); not executed.** The adversarial safety review
> (`.superpowers/sdd/ctrl-delivery-plan-v2/plan-review-r1-safety.md`, archived under `docs/sdd/`) found that the
> teardown drain is load-bearing, not idle:
> - **Buffer lifetime.** The teardown reads its packets from the run's control-packet BO. XRT hands that BO out from
>   a per-kernel cache (`buffer_cache::get_buffer` memcpy-refills a cached BO), and `~run_impl` returns it to the
>   cache, or frees it when the cache is full (`xdna-driver/xrt/src/runtime_src/core/common/api/xrt_kernel.cpp`,
>   `buffer_cache`, `~run_impl`). An undrained teardown can therefore read a buffer being refilled or already freed.
>   Removing the drain needs a host contract (a fence before any run or context is destroyed, or a payload buffer
>   that outlives its command), and the compiler cannot provide either.
> - **Cross-shim write-after-write.** A carried teardown write can land after the next entry's write to the same
>   data port or DMA channel from another shim (cross-sourced, xcol and span groups). The register layer does not
>   track those addresses.
> - **Queue depth.** Carried chains can fill the 4-deep shim task queue, and an overflowing push is lost.
>
> Verdict for the paper: a reader's "why wait for the teardown?" has an answer. The drain ends the command's use of
> its payload buffer, so dropping it is a runtime-contract change, not a delivery refinement. The measurements and
> the BD-budget table below remain valid.

**Goal:** An opt-in `--ctrlpkt-async-teardown` stops each entry from waiting for its own teardown. The teardown chain
is pushed without a completion token and without a drain, and the next entry's configuration, queued behind it on the
same shim channel, orders it. The offline gate (`sync_sat.py`, extended across the entry boundary) must admit it, it
must pass on device, rungs first, and its latency effect is measured and reported.

**Spec:** `programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md`: revision 5 (kept item 1 and
"Preconditions of later plans", V2), V1-V6 (V2: the token correction and live-BD overwrite), the "Hardware-safety
gate" scope table (the shim BD-slot and ERT chain-packing rows).

**Why a reader expects it:** the entry's result is already complete when the teardown starts, since the output
sync comes first, and the next reconfiguration queues behind the teardown on the same channel anyway. Waiting for the
cleanup to finish before returning is a wait nothing requires. It is the same kind of refinement as G1, removing a
drain, and it is workload-independent: every shim-parallel configuration has exactly one teardown epoch.

**Scope:**
- Shim-parallel ctrlpkt only (the engaged path of `aie-ctrl-packet-to-dma`). Serial delivery syncs every transfer and
  is out.
- In scope: the `sync_sat.py` cross-entry extension (the spec's precondition), the compiler option, device runs on
  rungs 18-20, and M-measurement on rung 18.
- Out of scope: V4 (the per-token `main:init`) is the next plan. **Llama is gated by this plan's own tool, not
  forced.** Its runlist dispatches `main:init` (a `LOAD_PDI`) every token, right behind the previous token's last
  teardown, so the extended tool is expected to call llama RED (rule `PENDING-AT-LOADPDI`, Task 1). If it does, llama
  ships V2 together with V4, and this plan records the RED result as the reason. No llama device run happens in this
  plan unless the gate is GREEN.
- The rung 20 multi-entry timeout is attributed to host setup, not delivery (rung 20 README, `e06540e2d`), so it no
  longer blocks this plan.

**Architecture:**
- **Mechanism (compiler).**
  1. `aie-ctrl-packet-to-dma{async-teardown=true}`, engaged path only. The trailing control-packet run is emitted
     by the trailing-region loop (`AIECtrlPacketToDma.cpp:905-922`), and the pass knows it only by position. It
     is made asynchronous only if it is the entry's last run and no op other than `aiex.dma_free_task` follows it.
     Every column's chain is then pushed with `issue_token = false`, and no `dma_await_task` is emitted.
     `AIEDmaToNpu` then emits no controller-id maskwrite for it, which is the spec's token correction. Each BD of
     that chain gets an explicit `bd_id` from the top of the shim pool: a chain of n BDs takes 16-n..15 in chain
     order, and every BD carries the unit attribute `ctrl_pkt_async_teardown`. Any other trailing run, and every
     serial path, is unchanged.
  2. `AIEAssignRuntimeSequenceBDIDs` computes the reserved range once per device: R = the largest n over every
     `ctrl_pkt_async_teardown` chain on any shim tile of the device, across all runtime sequences. Ordinary
     allocation on shim tiles is then capped at ids < 16-R. An entry whose ordinary live set does not fit fails
     loudly: "async teardown reserves shim BDs 16-R..15; entry X needs more; drop --ctrlpkt-async-teardown". Pinned
     ids already go through the pass's "already in use" check. With the option off, nothing carries the attribute,
     R = 0, and allocation is byte-identical.
  3. The pinned BDs are never recycled in their entry, since no await or free follows them. The next entry starts a
     fresh generator whose ordinary ids stay below 16-R, so they cannot overwrite a teardown chain still running
     from the previous entry. The next entry's own teardown rewrites the reserved slots only after that entry's
     config sync on the same column, which proves the previous teardown has finished by the channel's FIFO order.
     Task 1's `BD-LIVE` rule checks that argument rather than trusting it.
- **Budget (measured 2026-09-26, `tmp/bd_usage.py`).** On every arm, the largest teardown chain is 6 shim BDs, and
  no entry's other chains plus data use more than 7 slots on a column (rungs 18 and 20, llama parallel, column and
  span). 13 of 16, so R = 6 fits everywhere.
- **Gate (`sync_sat.py`, extended; Task 1).** Following the spec's precondition:
  1. **Token layer.** A token-less control push with no later awaited push in its own entry is RED today
     (`TOKENLESS-CTRL`). It is admitted only if it belongs to the entry's trailing epoch and the next entry in
     `sequence(model)` issues an awaited push on the same queue (col, MM2S, chan). It is then carried across the
     boundary and ordered by that push, like `_proven_ordered` within an entry.
     - If the next entry has no push on that queue, the next queue with an awaited push is searched in later
       entries.
     - If a `LOAD_PDI` intervenes first, the push is RED `PENDING-AT-LOADPDI`: a PDI load rewrites the overlay
       under an in-flight chain.
     - If none exists by the end of pass 1, the push is RED `TOKENLESS-CTRL`.
     - The final pass's last entry has no successor. Its tail is admitted only as `DISPATCH-END`, reported and not
       RED, because the host's context teardown waits for the device. That is a written assumption in the README,
       not a proof.
  2. **Register layer.** `Walk.entry` stops force-landing a carried push at entry end (`sync_sat.py:417-418`). Its
     pending writes stay in `active` across the boundary and land at the carried partner's sync in the next entry.
     `match_syncs` in the register layer and in `ordered_tokenless` get the `carried` seed the token layer already
     uses. The next entry's control packets and host writes then see those pending values, under both landing orders
     and `rules="both"`, through the existing overlay-invariant, hop and value-set checks. The spec's falsifier: a
     teardown write still in flight under the next entry's control packet must be RED.
  3. **BD-LIVE (new rule).** A host blockwrite to a shim BD slot owned by a chain that is still pending (pushed, not
     landed) is RED. It is checked within an entry and across the boundary. This is the spec's "next entry's BD
     writes cannot overwrite a live BD", which today is only a written argument.
  4. **Overlap report.** Extended across the boundary: a host write in entry N+1 to an address a carried teardown
     still has pending counts as overlapping.
- **What the gate does not cover** (written, per the spec's scope table): the driver's ERT chain packing (at most 4
  commands in flight); firmware TCT state across runlist commands, which is irrelevant here because the async
  teardown issues no token; and the `DISPATCH-END` assumption above.

**Tech stack:** C++17 MLIR passes in `lib/Dialect/AIEX/Transforms`, aiecc options in `tools/aiecc`, lit tests in
`test/dialect/AIEX` and `test/aiecc`, Python 3 tools and unittests in `19-ctrl-multicast-bench/tools`.

## Global Constraints

- Default off. With the option off, every build is byte-identical: the 76 rung arms of `g1_arms.txt` and llama
  (`ctrlpkt_parallel_column`, all `.bin`), each measured after the compiler change.
- Commits are subject-only, with no AI trailer. Run `pre-commit run --files ...` before each commit.
- Device discipline (memory notes):
  - `xrt-smi validate` to a file before and after every batch, with a journal-cursor bracket.
  - Never pipe, truncate or interrupt a device command.
  - The first run of each changed arm is one entry with `--timeout`.
  - A timeout is never re-run; a completed mismatch gets one re-run.
  - Stop and report on a hang; no reboot asks; never set `--pmode`.
- No device run of an arm whose gates are not all GREEN: `sync_sat.py` (extended), `deliver.py`, `wormhole.py`,
  `reach.py`.
- Baselines (`c0_`, `d1_`) are read-only. Builds stay inside the workspace. No `ninja install` while build dirs of a
  running campaign are in use.
- Latency protocol (frozen): WARMUP=20, ITERS=30, q10 per invocation with the median beside it, paired per
  repetition, bootstrap 95%, default power mode.
- Done means device PASS on every changed arm. Measurement reports; it never gates.

## Review Focus

1. **A teardown chain longer than any seen (R > 6) together with a busy entry.** Expected: a loud allocation error
   naming the option, never a silent overlap. Task 2 pins it with a lit case at R = 10 and an entry needing 7
   ordinary BDs.
2. **An entry with two trailing control runs** (a teardown followed by more design ops, then another run). Expected:
   only a run with nothing but frees after it becomes async; the other stays drained. Task 2 lit case.
3. **A runlist where entry N tears down column c and entry N+1 configures no column c.** Expected: the tool carries
   the push forward to the next awaited push on that queue and runs every check under the pending values; RED if a
   `LOAD_PDI` or the end of pass 1 comes first. Task 1 unit cases.
4. **The next entry's host MMIO to a tile the carried teardown writes, before the ordering sync.** Expected: RED
   under `rules="both"` when the values can collide, the llama Softmax RTP shape. Task 1 unit case.
5. **Span.** Its post-prefix epoch and cross-column prefix routes run through columns whose teardown may still be
   in flight. Expected: the hop check sees the pending teardown writes on shared switches, and RED where they
   collide. Task 1 falsifier on a span fixture, and the Task 4 gate on the span arms.

---

### Task 0: Baselines and ledger

**Files:** none in the repo; workspace `tmp/v2_ledger.md`.

- [ ] **Step 1:** Record HEAD, `git status` (0 tracked modified), and the tool suite (`python3 -m pytest -q
  test_tools.py test_sync_sat.py` with `XCOL_FIXTURES`/`XCOL_R17` set) pass count.
- [ ] **Step 2:** Build the default reference set from HEAD into `v0_<arm>`, the 76 arms of `tmp/g1_arms.txt`
  (`g1_build_set.sh v0`), and hash every `npu_insts_*.bin` and `*.ctrlpkt.bin` into `tmp/v0_hashes.txt`. This is
  the identity reference for Task 2; the stale-timestamp `d1_` dirs are not rebuilt.
- [ ] **Step 3:** Run `tmp/bd_usage.py` on the rung 18/20 ps1 arms and the three llama arms, and record the table
  (the R and ordinary maxima in Architecture).

### Task 1: `sync_sat.py` across the entry boundary (TDD)

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sync_sat.py` (`token_layer`,
  `_proven_ordered`/`_later_awaited` callers, `ordered_tokenless`, `landing`, `Walk.entry`, `Walk.host`,
  `overlap_report`; new `BD-LIVE` check).
- Modify: `sync_model.py` only if a BD write must carry its slot (col, bd id) into the events; the BW event already
  holds its address.
- Test: `tools/test_sync_sat.py`.

**Interfaces:**
- Produces:
  - rules `PENDING-AT-LOADPDI`, `BD-LIVE` and `DISPATCH-END` (a report line, not RED);
  - `ordered_tokenless(model, name, carried=None)`;
  - `Walk` keeps carried pushes in `active` across `entry()` calls.
- Consumes: nothing new.

- [ ] **Step 1: Failing unit tests** (synthetic, with the existing `ent`/`model`/`push`/`sync`/`rules` helpers):
  - `test_trailing_tokenless_ordered_by_next_entry_green`: e1 = [data push+sync, control push(0,0, token=False,
    control=True, writes=W)], e2 = [control push(0,0) + sync(0,0)]. The token layer has no finding.
  - `test_trailing_tokenless_without_successor_push_red`: e2 has no push on (0,0) and the runlist ends in pass 1.
    Expect `TOKENLESS-CTRL`.
  - `test_trailing_tokenless_skips_to_later_entry`: e2 touches only column 1, e3 pushes and syncs (0,0). Green, and
    the pending writes stay pending through e2.
  - `test_pending_at_loadpdi_red`: e2 = LOAD_PDI, then a push+sync on (0,0). Expect `PENDING-AT-LOADPDI`.
  - `test_carried_write_under_next_control_packet_red` (the spec's falsifier): the carried teardown writes a switch
    master that e2's column-1 control packet's hop needs, before e2's ordering sync on (0,0). Expect the hop/overlay
    RED rule (`HOP-*`/`OVERLAY-*`, as named in the file).
  - `test_carried_write_host_mmio_red`: e2 host-writes a register the carried teardown writes, before the ordering
    sync, with colliding values under `rules="both"`. Expect RED.
  - `test_bd_live_within_entry_red` and `test_bd_live_across_entry_red`: a BW to the slot of a pending chain.
    Expect `BD-LIVE`.
  - `test_bd_reserved_slots_green`: a carried chain in slots 10..15 and e2's BWs in 0..6. No `BD-LIVE`.
  - `test_dispatch_end_reported_not_red`: the last entry of pass 1 ends with a carried push. A `DISPATCH-END` line,
    and the rc is 0.
- [ ] **Step 2:** Run them; all fail (unknown rule, or today's `TOKENLESS-CTRL` where green is expected).
- [ ] **Step 3: Implement.**
  - **Token layer:** at the end of each entry, a token-less control push that `_proven_ordered` does not vouch
    for, and that lies in the entry's last control epoch (no later control push in the entry), moves to
    `carried_tokenless[(col, chan)]`. At each later entry, before its events, a `LOAD_PDI` finds any carried push
    RED `PENDING-AT-LOADPDI`. The first awaited push on the queue closes it. It stays carried through entries with
    no push on that queue. At the end of pass 1, still carried is `TOKENLESS-CTRL`; in pass 0 it is carried into
    pass 1.
  - **Register layer:** `landing` returns a carried marker for such a push. `Walk.entry` leaves marked pushes in
    `active` (a `self.carried` list) instead of force-landing them. Carried pushes land at the ordering sync found
    by `match_syncs(ev, carried)`, the same seed the token layer uses.
  - **BD-LIVE:** track each pending push's shim BD slots from its chain (the pushed bd id and its `next_bd` walk,
    as `sync_model._chain` reads them). A BW event into such a slot before the chain lands is RED.
  - **Overlap:** carry the pending addresses of the previous entry's carried pushes into the next entry's `written`.
- [ ] **Step 4:** Run the full `test_sync_sat.py` and `test_tools.py`. All pass, including every existing case: a
  build with no token-less trailing push behaves exactly as before.
- [ ] **Step 5: Regression on shipped arms.** Run `sync_sat.py` on the 76 `v0_` arms and the three llama `c0_`
  arms. Every verdict and finding list is unchanged against the pre-change tool (diff the logs).
- [ ] **Step 6:** Commit: `reconfig: sync_sat across the entry boundary -- carried token-less teardown, BD-LIVE,
  PENDING-AT-LOADPDI`.

### Task 2: The compiler option (TDD)

**Files:**
- Modify: `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` (option `async-teardown` on
  `aie-ctrl-packet-to-dma`).
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp`: the trailing-region loop (L905-922) and
  `pushColumnChains` gain a token flag. `issue_token=true` is hardcoded at L657 today; it becomes a parameter,
  default true.
- Modify: `include/aie/Dialect/AIE/IR/AIEDialect.h` (`kCtrlPktAsyncTeardownAttr = "ctrl_pkt_async_teardown"`).
- Modify: `lib/Dialect/AIEX/Transforms/AIEAssignRuntimeSequenceBDIDs.cpp`: compute R per device, and cap ordinary
  shim allocation.
- Modify: `tools/aiecc/CommandLineOptions.h`, `IRTransforms.h`, `aiecc.cpp` (`--ctrlpkt-async-teardown`, threaded
  like `--ctrlpkt-merge-enable`).
- Modify: `programming_examples/reconfiguration/common/common.mk` (`ASYNC_TEARDOWN=1` adds the flag).
- Test:
  - `test/dialect/AIEX/ctrl_pkt_to_dma_async_teardown.mlir` (new);
  - `test/dialect/AIEX/assign_bd_ids_async_teardown.mlir` (new);
  - `test/aiecc/ctrlpkt_async_teardown_flag.mlir` (new).

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces:
  - the IR contract that Task 1's tool reads through the TXN: the teardown push has bit 31 = 0 and no sync, its
    BDs are in slots 16-n..15, and there is no controller-id maskwrite before its push;
  - the flag `--ctrlpkt-async-teardown`;
  - the make knob `ASYNC_TEARDOWN`.

- [ ] **Step 1: Failing lit tests.**
  - `ctrl_pkt_to_dma_async_teardown.mlir`:
    - a two-column shim-parallel entry (config run, a data op, a trailing run of three packets per column). With
      the option: each trailing chain is pushed with `issue_token = false`, has no `dma_await_task`, and its BDs
      carry `bd_id` 13, 14, 15 and `ctrl_pkt_async_teardown`. The config chain is unchanged. Without the option:
      output identical to today (CHECK-NOT the attribute).
    - Review Focus 2: an entry with two trailing runs separated by a data op. Only the last run is async.
  - `assign_bd_ids_async_teardown.mlir`:
    - two runtime sequences on one device; seq A has an async teardown of 3 BDs (pinned 13..15), seq B has 9
      ordinary BDs live at once. B's ids are 0..8, and none is at or above 13.
    - Review Focus 1: R = 10 with an entry needing 7 ordinary BDs gives the loud error (`expected-error`).
  - `ctrlpkt_async_teardown_flag.mlir`: aiecc `--ctrlpkt-async-teardown` reaches the pass (the pipeline string in
    `--verbose` or a FileCheck on the emitted TXN MLIR).
- [ ] **Step 2:** Run the three tests; they fail.
- [ ] **Step 3: Implement** as in Architecture (mechanism 1-2).
  - In `AIECtrlPacketToDma`, the async decision is made after the trailing-region walk: remember the last run's
    emitted pushes, and make them async only if no non-free op follows it.
  - In `AIEAssignRuntimeSequenceBDIDs`, compute R by walking every `aie.dma_bd` with the attribute in the device
    before allocating. Cap the shim generator so ordinary allocation never returns an id >= 16-R (a generator
    parameter, or reserving the ids up front and then releasing only the pinned ones).
- [ ] **Step 4:** Run the lit tests: the three new ones, plus the existing `test/dialect/AIEX` and `test/aiecc`
  directories.
- [ ] **Step 5: Identity.** Rebuild (`ninja install`; no campaign is running) and build the 76 arms with the option
  off into `v1_`. Compare against `tmp/v0_hashes.txt`; expect 76/76 identical. Also check llama
  `ctrlpkt_parallel_column` with the option off: 0 of 683 `.bin` differ.
- [ ] **Step 6:** Commit: `reconfig: --ctrlpkt-async-teardown -- the last teardown run pushed token-less into
  reserved shim BDs, no drain`.

### Task 3: Changed builds and offline gates

**Files:** none in the repo (workspace builds `v2_<arm>`; ledger).

- [ ] **Step 1:** Build the shim-parallel ctrlpkt arms of rungs 18, 19 and 20 with `ASYNC_TEARDOWN=1` into `v2_`:
  the `_ps1` arms of `g1_arms.txt`, plus `v2g1_` = `ASYNC_TEARDOWN=1 MERGE_ENABLE=1` on rung 18 `off`/`column`
  (the combined refined set). Serial `_ps0` arms are unchanged by construction; check 1 serial arm is
  byte-identical.
- [ ] **Step 2:** Confirm the change with `arm_counts.py` per arm: syncs -C per configuration (C = columns with a
  teardown), maskwrites -C, epochs unchanged in count (the push remains), 0 teardown awaits. Decode one TXN: the
  teardown pushes carry bit 31 = 0, and their BDs are in 16-n..15.
- [ ] **Step 3: Gates on every `v2_`/`v2g1_` arm:** `sync_sat.py` (extended; the runlist is each rung's JSON order,
  both passes), `deliver.py`, `wormhole.py`, `reach.py`. Record each verdict.
  - A RED arm does not go to device; record the rule and the entry.
  - Expected: GREEN on rungs 18-20. Rung 18/20 dispatch `main:init` once at standup, and the harness's pass 1
    repeats the runlist without a second init. Span arms are gated by the hop check under the pending teardown
    writes.
- [ ] **Step 4: Llama gate (offline only):** build `ctrlpkt_parallel_column` with the option (amd-iron
  `AIECC_EXTRA_FLAGS=--ctrlpkt-async-teardown`, the `g1_llama_*` scripts adapted) and run the extended
  `sync_sat.py` with llama's runlist (`main:init` every token). Record the verdict; `PENDING-AT-LOADPDI` is
  expected. No device run.
- [ ] **Step 5: Falsifiers on real artifacts:**
  - (a) plant the teardown's BD ids into 0..5 in one `v2_` TXN (the pre-reservation layout). `sync_sat.py` must
    report `BD-LIVE`.
  - (b) plant the removal of the next entry's ordering push on one column. `TOKENLESS-CTRL`.
  - (c) plant a `LOAD_PDI` entry between two entries. `PENDING-AT-LOADPDI`.

  Record them in the ledger (not committed as tests unless cheap: `_TokenlessPush`-style fixtures in
  `test_sync_sat.py` are preferred).

### Task 4: Device correctness

**Files:** none in the repo.

- [ ] **Step 1:** A single-entry first run of one `v2_` rung 18 `off` arm, with `--timeout`, validate-bracketed
  (`g1_devbatch.sh`).
- [ ] **Step 2:** The batch: every GREEN `v2_`/`v2g1_` arm, rungs 18 -> 19 -> 20, with its default correctness
  runs (rung 18/19: all configs; rung 20: every class, and one multi-class list per arm with the current
  single-context host if it supports one, else classes individually). The one rule: 0 continue; completed
  mismatch, one re-run; timeout, stop and report.
- [ ] **Step 3:** Record PASS counts in the ledger.

### Task 5: Measurement

**Files:** none in the repo (campaign files in the workspace).

- [ ] **Step 1:** Rung 18 paired campaign, 60 reps, frozen protocol, interleaved: `d1` (rebuilt `v1_`) vs `v2_`
  on `off` and `column`, plus `g1` vs `v2g1_`. Parse with `g1_parse.py`-style pairing, and report the median beside
  q10.
- [ ] **Step 2:** The M0 reading: one teardown drain plus C syncs and C maskwrites removed per configuration,
  predicted from M0's per-drain and per-op costs. Compare it with the measured paired difference, and report both.
  Measurement never gates.
- [ ] **Step 3:** Rung 20: 3 classes (`rmsnorm`, `gemv_rope`, `gemv_ffn_rms`), paired, 30 reps.

### Task 6: Records

**Files:**
- Modify: `programming_examples/reconfiguration/18-reconfig-scaling/README.md` ("V2 on rung 18").
- Modify: `19-ctrl-multicast-bench/README.md` ("V2: async teardown", the mechanism and gate).
- Modify: `20-decode-union/README.md` ("V2 per class").
- Modify: the cleanup spec ("V2 as built", below the "G1 and M0 as built" paragraph).
- Vault: `lab-ctrl-mcast-cost-model` Progress entry; mark the task list item V2 done in `topic-delivery-overheads`;
  `ctrl-pkt` hub; then land.

- [ ] **Step 1:** Write the records: mechanism, gate extension, identity, gates, device, measurement, the llama
  verdict, and the written assumptions (ERT packing, `DISPATCH-END`).
- [ ] **Step 2:** Commit (`reconfig: V2 records -- ...`); vault commit, merge main, catalog-check, vault-land.

### Task 7: Whole-branch review

- [ ] **Step 1:** One reviewer on the most capable model reviews `<Task 1 base>..HEAD` against this plan and the
  spec's V2 text: soundness of the carried-push rules, the BD reservation, identity, and records. Fix, re-review
  scoped, and adjudicate residuals in the SDD ledger.
