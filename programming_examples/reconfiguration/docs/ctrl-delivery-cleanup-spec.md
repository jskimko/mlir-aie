<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Removing avoidable overhead from in-band control delivery (design spec)

**Status.** 2026-09-26, revision 5: high-level refinements a reader would expect (section "Revision 5"). Revision 4 (2026-09-25) follows. Decisions (user, 2026-09-25): G1 is in, as an opt-in with a
compiler-proved precondition; N4 (kernel re-sends) gets its own spec after this one; the plans are ordered by safety
and dependency. An independent coverage audit (`.superpowers/sdd/ctrl-mcast-plan-a0/overhead-coverage-report.md`)
extended the inventory (rows N1-N8). An independent review of the first draft
(`.superpowers/sdd/ctrl-mcast-plan-a0/cleanup-spec-review.md`) found that G3 as drafted would stop control delivery
on device; its findings are folded in and listed in "Review round 1". A second review
(`.superpowers/sdd/ctrl-mcast-plan-a0/cleanup-spec-review-r2.md`, no Critical) is folded in and listed in "Review
round 2"; a third (1 Critical, `cleanup-spec-review-r3.md`) in "Review round 3"; a fourth (no Critical,
`cleanup-spec-review-r4.md`) in "Review round 4".

**Why.** The paper's ablations must measure every feature at its best, and an offline audit
(`.superpowers/sdd/ctrl-mcast-plan-a0/audit-mcast-overhead-report.md`, recorded in rung 20's README) found
emitted operations that no hardware constraint forces. Some are span-only (they make span slower than it needs to
be); others are paid by every delivery mode, shim-parallel `off` included, so removing them speeds up the baseline too.

**Terms.** An *epoch* is a group of control transfers (BD chains) in flight together between two waits; a *drain* is
the wait that ends it (one `npu.sync` per chain). A shim-parallel configuration has a config epoch, an enable epoch,
and a teardown epoch; span adds a post-prefix epoch; serial delivery makes every transfer its own epoch, so the
chain- and epoch-level items (S1, S2, G1) do not apply to it (each says so). A *hang* is a sync that never returns or
a DMA that never completes: ERT timeout, and with no device reset, a likely TDR or wedge.

## Revision 5 (2026-09-26, user): high-level refinements a reader would expect, KISS
This section supersedes the "this spec" column of the inventory, "Order and decomposition", and every design below
that it marks dropped. The rest of the document stays as the record of what was considered.

**Goal.** Refine the delivery mechanism at a high level, not micro-optimize it. The paper's headline is demonstrated
on the final, refined feature set, so that set must already contain every optimization a reader would expect of an
in-band delivery mechanism, so no reader is left asking "why didn't you do X?". The expected ones are about waits:
removing syncs and drains that nothing requires, and not repeating work across a dispatch, in the same spirit as
shim-parallel delivery and multicast.

**Criterion.** An item is in when a reader would expect it at the level of the mechanism, and out when it trims
emitted operations, writes or bytes that no reader would ask about. Measured payoff does not decide it. Each kept item
is measured and the result is reported, helpful or not; the measurements are part of the paper's contribution.

**Kept:**
1. **V2: the teardown epoch's drain** (1 per configuration, 322 per llama token), with the token correction.
2. **G1: the enable-epoch drain** (up to 290 per llama token), as the opt-in with the compiler-proved precondition
   (user decision of 2026-09-25 stands).
3. **S2: span's post-prefix epoch** (193 epochs per llama token), after its resource-dependency check.
4. **V4: the per-token `main:init` dispatch** (one extra runlist command per token). Backlog entry of 2026-09-26 in
   the vault topic `topic-delivery-overheads`.
5. **V1: one wait per epoch instead of one per chain** (a merged multi-column sync), an investigation first: whether
   the command processor supports it (MERGE_SYNC, ncol on every sync).
6. **K1: the serial tile-sort knob**, as baseline hygiene rather than an optimization: serial `off` is the one
   unsorted arm, so a serial off-vs-multicast contrast measures the sort. Default unchanged.
7. **Measurement M0**, alongside the items: the cost of a drain and of an operation on rung 18 (and rung 17 C=8),
   paired and interleaved in the default power mode under the frozen protocol, as the latency slope against the
   number of epochs at a fixed operation count and against the operation count at a fixed number of epochs. It
   explains each kept item's measured effect; it gates nothing.
8. Beyond this spec: on-device, lock-sequenced delivery (inventory item 16, "issue + drains between computes"), the
   high-level alternative to host-issued drains.

**Dropped (operation-, write- or byte-level):** G2 (controller-id maskwrite repeats), G3 (the overlay shim-mux
re-send), G4 (superseded writes), S1 (span's residual chain inside the post-prefix epoch; S2 subsumes it), S3 and S4
(span rerouting and two-level prefix: BD and word counts), V3 (resident BDs, patch ops), V5 (second channel, per-BD
start-up), V6 (cross-entry maskwrite elision), H1 (host-side scratchpad syncs outside the timed dispatch; amd-iron may
take it separately). N4 (kernel re-sends) stays out: bytes.

**The safety gate stays.** `sync_sat.py`'s token layer, register layer (value sets over both landing orders, which
covers a route rewritten under an in-flight packet once epochs merge), hop check and host/payload overlap report are
the offline gate for V2, G1, S2, V4 and V1; its G3-only parts (the seed cross-check, image diff and `stream_diff.py`)
are removed.

**Preconditions of later plans (not built yet).**
- **V2.** Before the tool can admit a token-corrected teardown, extend it across the entry boundary: carry the
  teardown chain's pending writes into the next entry in the register layer, pass `carried` to the register layer's
  and `ordered_tokenless`'s `match_syncs`, and extend the overlap report across the boundary. Falsifier: a teardown
  write still in flight under the next entry's control packet must be RED. Until then a token-corrected teardown is
  RED (the tool fails closed). The rung 20 12-class timeout (a driver TDR at position 10, `main:gemv_ffn_rms`, on a
  list the tool calls GREEN; rung 19 README, "`sync_sat.py` checkpoint") must also be attributed first.
- **S2.** The hop check does not consider circuit-mode masters that select a slave port the prefix walks. Extend the
  check to them, or make them part of S2's pre-device argument.

**G1 and M0 as built (2026-09-26).** Plan `ctrl-delivery-plan-g1-m0.md`; code `718e2603e..e031c3712`, then a comment
fix (`9a84bf590`) and the records commit. The numbers live in the rung READMEs, not here.
- **G1 mechanism.** A new module pass, `aie-ctrlpkt-core-start-check`, runs in aiecc's input-with-addresses pipeline
  under `--ctrlpkt-merge-enable` (after objectFifo lowering, before SCF-to-CF). It finds each core's gating acquire
  (the first blocking acquire in program order with `init < v`), refuses any memory effect, release, call or region
  op before it (a constant-trip `scf.for` is entered), any lock on another tile, any core whose tile a same-entry
  runtime-sequence host op targets, and any runtime-sequence op outside its allow-list, and walks every releaser of
  the gating lock back to a runtime-driven shim MM2S channel. A proved core gets `ctrl_pkt_core_gated`, an unproved
  one a remark. `AIEExpandLoadPdi` copies the proof to the core's enable packet; `AIECtrlPacketDedupMulticast` ANDs it
  over a merged enable's members. `aie-ctrl-packet-to-dma{merge-enable=true}` then appends a configuration's enable
  groups to its config groups, all or nothing, only if every packet from the first enable on is a proved core
  enable, every BD is issued from its own column's shim, and no BD carries a cross-column prefix; otherwise the
  configuration keeps its enable epoch with a remark. Default off: 76/76 rung arms and llama
  (`ctrlpkt_parallel_column`, 0 of 683 `.bin`) byte-identical.
- **Deviations from the G1 section above.**
  - Host-rooted gates (a host `set_lock` of the gating lock, a host write to the core's tile) are unprovable in this
    build; the valid-root-plus-argument path is not built, so llama's `op9_Softmax` keeps its epoch and the RTP
    race's slack is unchanged.
  - The merge is all or nothing per configuration.
  - No strict mode: nothing consumes one; every unproved core and every kept configuration gets a remark.
  - Condition (1) is enforced on the emitted BDs (own column, no cross-column prefix), so xroute and array keep the
    epoch through the own-column condition, an array group with no residual outside its source column merges (one
    shim's stream carries both), and a span configuration whose groups are all single-column merges.
  - The checker admits no side effect before the gate, own-column ones included; rung 17's cores are refused on
    that (`scf.index_switch` and a `zero_i32` call on its output buffer).
  - Outside the model: hand-written `aie.switchbox` / `aie.connect` routes, kernel lock intrinsics by hardware id,
    and nested entries.
- **M0 mechanism.** Two hidden aiecc measurement probes (not supported options): `--ctrlpkt-probe-enable-waves=W`
  (the enable phase in W drained waves: drains added at an unchanged op count) and `--ctrlpkt-probe-ctrl-id-repeats=K`
  (each token push's controller-id `maskwrite32` K extra times: ops added at an unchanged epoch count), via
  `PROBE_WAVES` / `PROBE_IDREP` in `common/common.mk`. The measured drain is an enable-epoch drain with its
  un-overlapped chain time (RT + Te), an upper bound on G1's saving per configuration; the measured op is a pre-push
  `maskwrite32`.
- **Where the results are.** Rung 19 README, "G1: merge-enable (the enable-epoch drain, opt-in)" (the rule, census,
  identity, epochs, gates, device table, Softmax argument, falsifiers, deviations, limits); rung 18 README, "M0: the
  cost of a drain and of an operation" and "G1 on rung 18"; rung 17 README, "M0 at C=8" and "G1 (merge-enable) on
  this design: no change"; rung 20 README, "G1 (merge-enable) per class and on llama".

**V2, V1, S2 and V4 as built (2026-09-26/27).** The numbers live in the rung READMEs.
- **V2 (the teardown drain): stopped at plan review, not built** (`docs/ctrl-delivery-plan-v2.md`, status note).
  The teardown reads the run's control-packet BO. XRT refills it for the next run of the kernel, or frees it,
  once the run is done. Dropping the drain would need a host-runtime contract (a fence, or a buffer that outlives
  its command), plus cross-shim write-after-write and task-queue-depth rules. The drain is load-bearing.
- **V1 (one wait per epoch): probe `merge-sync`, device-proven, no latency effect.** One `aiex.npu.sync` with
  `column_num = n` per run of consecutive columns consumes one token per covered column. That was shown on device
  with a discriminator that hangs if so, for the emitted case: one outstanding token per covered column. It passes
  on every shim-parallel arm of rungs 17-20 (71/71). Rung 18: -0.4/-0.75 us, CI at or near 0. A drain costs one
  round trip, not a per-column wait. `sbx_model.schedule` now closes a chain by a sync on its queue.
- **S2 (span's post-prefix epoch): option `merge-post-prefix`, guarded, device-proven, about -3.6 us per
  configuration.**
  - A phase merges only if no rest chain writes an address that a prefix reaching the same tile writes. Rung 20's
    llama-derived classes refute this section's "0 residual addresses appear in the prefix": the guard keeps the
    epoch there (2 of 13 entries).
  - Step 1 is `deps.py`, the order-aware resource-dependency check. It is acyclic on every merged epoch, and its FS2
    plants hold. `deliver.py` ORDER became address-aware.
  - Step 3: all 11 shim-parallel span arms pass on device.
- **V4 (per-token `main:init`): feasible, no measurable saving.** `sync_sat.py --init-once` is GREEN on llama.
  amd-iron `IRON_CTRLPKT_INIT_ONCE=1` (opt-in) dispatches init once. 22 llama runs gave output identical to the
  default, with no hang: the earlier "second token times out" did not reproduce. The paired difference is +72 us per
  token [-66, +241] at 105.7 ms per token.

**K1 as built (2026-09-26).** `--ctrlpkt-sort-tiles=auto|on` widens `AIESortControlPacketsByTile`'s gate
(`tools/aiecc/IRTransforms.h:1210`) from "shim-parallel delivery or multicast" to "... or `sortTiles`"; `auto`
(default) leaves the gate as it was, `on` adds serial delivery. A no-op without `--reconfig-method=ctrlpkt`.
`make SORT=on` reaches it through `common/common.mk`; rung 18 tags only its ctrlpkt serial `off` arm `_sort`
(every other ctrlpkt arm already sorts).
- **Relation to #2604.** Batching contiguous same-tile control packets into one DMA is upstream #2604
  (`becbe4033`, an ancestor of HEAD) and is unchanged by K1. The tile sort (this branch's
  `aie-sort-control-packets-by-tile`, also unchanged by K1) is what makes a tile's packets contiguous in the first
  place; K1 only widens *when* that sort runs, to serial delivery. So `on` lets #2604's batching collapse a
  serial build's control transfers the way it already collapses a shim-parallel or multicast build's: measured on
  rung 18, 287 -> 128 transfers on `config_1`/`config_2` (matching the sorted shim-parallel build's BD count), a
  same-arm pair rather than the inferred split in the rung 18 README's "Correction (2026-09-25)".
- **Identity and device.** FK1 76/76 (`auto` byte-identical to no flag); FK1b 5/5 (`on` byte-identical to `d1_`
  on the five arms that already sort). The sorted serial build's payload is byte-identical, per configuration, to
  the shim-parallel build's (8/8): the sort reorders, not rewrites. All offline gates clean; device PASS (single
  `WARMUP=1 ITERS=6` invocations, not a campaign). Numbers: rung 18 README, "Tile sort under serial delivery (K1,
  2026-09-26)"; rung 19 README carries the one-entry cross-check build.

## Inventory and scope
Per 8-core llama GEMV configuration under shim-parallel `off` unless stated (audit counts, read from the built
artifacts). Values are not estimated here: the per-drain and per-op unit costs are not measured.

| # | overhead | who pays | size | this spec |
|---|---|---|---|---|
| 1 | span splits the source column's residual into its own post-prefix chain | span | 193 chains + pushes + syncs / token (not drains: the post-prefix epoch keeps col 1) | **in, measured: S1** (a knob until a paired device measurement shows it faster; it can serialize col 1 behind col 0's residual) |
| 2 | span's post-prefix epoch (the member column's residual waits for the prefix drain) | span | 193 epochs (drains) / token | **in, gated: S2** (resource-graph deadlock check first) |
| 3 | enable-epoch drain | every shim-parallel mode | 1 / config (290 / token) | **in: G1** (opt-in, compiler-proved precondition; user) |
| 4 | one sync per chain vs one multi-column sync per epoch | every mode | 26 syncs / config = 18 control + 8 data awaits | **investigate: V1** (hardware support unverified) |
| 5 | teardown epoch's drain at the end of each entry | every mode | 1 / config | **investigate: V2** (whether the next dispatch already orders it; carries the token correction) |
| 6 | repeated `maskwrite32` (same controller id per channel) | every mode | 26 / config, 10 repeat within their sequence (1-2-core configs: 11, 2 repeat); ~3.4k / token within-sequence before G3; the ~7.6k cross-entry figure needs V6 | **in: G2** (within-sequence; recounted after G3) |
| 7 | `blockwrite` + `address_patch` per BD | every mode | 104 + 104 / config = 80 control + 24 data BDs | **investigate: V3** (control BDs only; resident BDs bounded by shim BD slots) |
| 8 | span's rerouting of existing flows | span | +1480 BDs / token; 43 of 48 switchboxes differ on llama op1 at an equal connect count | **investigate: S3** (feasibility, then design) |
| 9 | serial `off` skips the tile sort | serial | 287 vs 128 transfers (rung 18) | **in: K1** (a sort knob, for the ablation; default unchanged) |
| 10 | duplicated content across tiles | multi-core | 42-65% of words | done (multicast) |
| 11 | span's flat grouping loses within-column dedup | span | gemv_kv 11905 vs 5017 words | **in, gated: S4** (spare-id, stamp and rule/msel budgets first) |
| 12 | packet headers | every mode | 45-57% of words | out: hardware limit (<= 4 data words / packet) |
| 13 | merging consecutive-address writes | every mode | 0.1-0.3% of words | out: negligible |
| 14 | teardown clears the next configuration rewrites | every mode | 63% of teardown words | out: runlist-order-dependent |
| 15 | per-configuration dispatch floor | every method | unmeasured | out: measured by the evaluation spec first |
| 16 | issue + drains between computes | every mode | — | out: a separate effort (lock-sequenced on-device delivery), gated on measurement |
| 17 | the self-clear teardown itself | every mode | — | out: entry independence is a design choice |
| N1 | the overlay's shim-mux enable (Mux_Config 0x1F000 bit 10, DMA0 -> North3) re-emitted in every configuration, every column: `AIERT.cpp` :877-895 has no overlay check, and no shim-mux connect is tagged `is_ctrl_pkt_overlay` | every ctrl-pkt build | 2576 writes / token; 967 chains whose only content is that write (4835 TXN ops / token, 6.3%); in the other 1609 the write is load-bearing for the fold (0x400 -> 0x4400) | **in: G3** (overlay-seeded fold + tagger; an overhead removal that also changes device state) |
| N2 | writes overwritten later in the same configuration (lock zero-then-init; shim demux 0x10 -> 0x50) | every mode | ~2.2% of payload, less the mux pattern (G3's) | **in, gated: G4** (each superseded write shown to be state and not a fence) |
| N3 | config words equal to what the tile already holds from the previous configuration (PM, core BDs 81%, memtile BDs 87% repeat) | every mode | 25% of config data words (~20% plain state) | out: runlist-order-dependent (the converse of item 14); a whole-runlist delta option is a later spec |
| N4 | program memory re-sent for kernels already streamed earlier in the token (PM = 70% of config data words; 94% of PM words are re-sends; each core's distinct kernels total 15.7 KB on 6 of 8 cores vs 16 KB PM) | every mode | the largest byte lever | out: its own spec after this one (user); design-dependent (kernel residency / PM allocation); a finding for the paper |
| N5 | `main:init` (overlay PDI reload) dispatched every token; the teardown is said to "consume" the overlay but no code path found does | every token | 1 / token (cheap) | **investigate: V4** (an unexplained state dependency) |
| N6 | the host syncs all 322 parameter scratchpads per token; 32 entries carry CREATE_SCRATCHPAD and 48 UPDATE_REG ops exist (the reader set is not yet derived) | every token, host side, outside the timed dispatch | 322 syncs / token | **in: H1** (amd-iron; generic) |
| N7 | each column delivers control on one of its shim's two MM2S channels | every mode | — | **investigate: V5** (channel occupancy by data; gains unverified) |
| N8 | every control BD pays its own DMA start-up | every mode | 80 control BDs / config | **investigate: V5** |

## Hardware-safety gate (every item that can leave a sync unsatisfied)
The deadlock check (`wormhole.py`) covers only arbiter cycles. G3, G2, G4, G1, S1, S2 and V1-V4 can instead fail by
a sync that never returns: a cleared control-trunk mux bit (G3 without seeding), a clobbered Controller_ID (G2), a
token that is awaited but never issued or issued and never awaited (S1/S2/G1/V2), a merged sync with the wrong
semantics (V1), a stale IOVA after a dropped DDR_PATCH (V3, an IOMMU fault), a missing overlay reload (V4), a lock
that no longer fences a live DMA (G4), a core started early (G1). Every such item passes the offline checks that
cover its hang class (table below) before any device run of it, and then step 2. K1 has no hang class beyond the
existing gates (it only reorders serial transfers, each drained before the next; deliver.py checks order); S4 adds
a spare tree and an ordering constraint, so its classes are arbiter deadlock (`wormhole.py`) and sync pairing
(`sync_sat.py`); S3, once a design, reroutes flows, so its class is arbiter deadlock (`wormhole.py`).

**Step 1: offline sync-satisfiability (a new tool, `19-ctrl-multicast-bench/tools/sync_sat.py`).**
- *Inputs: what the device executes, plus two compiler-written artifacts.*
  - the TXN of every entry (the ELF's `.ctrltext`, equivalently `npu_insts_full_elf_*.bin`), decoded by a TXN
    decoder moved from the coverage audit's scratch `txn.py` into `19-ctrl-multicast-bench/tools/`;
  - each entry's control payload binary (`*.ctrlpkt.bin`) for packet contents;
  - the runlist order per arm (llama: `ctrl_pkt_overlay_config.json`, whose `instance` order is the dispatch order;
    rungs 17-20: a tool argument = the build's `ctrl_pkt_overlay_config.json` instance list where one exists (rung
    17, rung 18: `init, config_1..8`) plus the host's cycling rule (rung 18: `N` entries per iteration; rung 20:
    the one `--entry` class, or the `--entries` list of I3's host mode));
  - the PDIs the TXN actually loads: every LOAD_PDI id in the decoded TXN, resolved through the config JSON's
    `PDIs` list, failing loudly on an unresolved id. The pass can alternate `ctrl_pkt_overlay` and its copy on
    per-config loads (`AIEExpandLoadPdi.cpp:155-158`), but in the shipped llama (id 21), rung 18 (id 10) and rung
    17 (id 3) TXN the only LOAD_PDI is `main:init`'s; which builds carry per-config loads is read from the TXN, not
    assumed. Each is decoded from its CDO by a new CDO decoder (CDO v2 records: 0x30108 write, 0x40107 masked write;
    none exists in the repo and `bootgen`/`cdoutil` are not available), which keeps each record's (address, mask,
    value);
  - `ctrl_pkt_overlay_seed.json`, (col, row, offset, value), written by `aie-expand-load-pdi` under a pass option
    (set by aiecc) into the build's `.prj` directory, with G3's seed; used only for the FT5 cross-check. Builds
    before G3 have no seed file: the tool treats it as absent (the Plan 1a checkpoint runs so) and FT5 applies to
    post-G3 builds only.
  Intermediate MLIR is not an input, so BD-ID assignment, TXN encoding and ELF assembly are inside what it checks.
  It walks `main:init` then every entry, twice (the second pass starts from steady state).
- *Control vs data transfers.* A control transfer is a push on the argument whose BDs cover the shipped payload
  (identified as `sbx_model` does); every other push is data.
- *Token layer*, per (column, row, direction, channel), over pushes from both sources: host TXN pushes, and
  control-payload writes to a shim task-queue register (0x1D204/0C/14/1C; bit 31 = token issue,
  `xaie2pgbl_params.h:18696-18803`), which a config `ShimDMAOp` would emit (`AIERT.cpp:641`) and which the G2
  refusal forbids. Rules:
  - every sync consumes a token produced by an earlier token-issuing push on that key and not yet consumed;
  - every token-issuing push is awaited within its own entry (a payload task-queue write with bit 31 set is RED:
    no host sync accounts for it);
  - a token-less **control** push, and any push whose token or ordering an item changes, must be shown ordered and
    complete before its entry ends (by a later awaited push on the same channel queue);
  - a token-less **data** push is assumed complete by the entry's awaited output (the design's data-plane contract,
    which no item here changes). This is an assumption, listed in the scope table, and the per-arm count is
    reported (llama today: 4706 token-less pushes per token, 2393 of them MM2S1 pushes with no later awaited push
    on their queue). Control and data share the MM2S0 queue: in llama `op0_RMSNorm_0` (and rung 17 C=2 span) a
    token-less data push precedes the teardown's control push on that queue, so that control sync depends on the
    data BD completing; this holds today only because the teardown sync follows the entry's awaited output. Rule: a
    control push queued behind a token-less data push on the same queue is RED unless its sync follows the entry's
    awaited output (it matters for V2).
  The TCT sync matches only (col, row, dir, chan) (`include/aie/Runtime/TxnEncoding.h:151-161`), so a token left
  over would satisfy the next entry's first sync early; treating tokens as surviving the command boundary is a
  conservative assumption (firmware TCT state across runlist commands is unverified).
- *Register layer.* An image keyed by (col, row, tile type, offset): tile-local offsets collide across tile types
  (shim Mux_Config 0x1F000 is also the first core lock register's offset, coverage N2). Field maps (Mux
  South2/3/6/7, Demux, Controller_ID bits 15:8, compared in full though the lowering writes only 12:8) come from
  `third_party/aie-rt/driver/src/global/xaie2pgbl_params.h` (Mux_Config :19156, Demux_Config :19176, shim DMA
  channel ctrl and task queue :18672-18803). It covers every shim's Mux_Config, Demux_Config, DMA channel ctrl and
  task-queue registers and the overlay's switch master/slot/rule registers on control routes. Initial image: every
  register starts at its aie-rt DEFVAL from `xaie2pgbl_params.h` (an assumption, labelled; it also fixes Controller_ID
  bits 15:13, which nothing writes), then `main:init`'s CDO applies. FT5 compares the decoded CDO with
  `ctrl_pkt_overlay_seed.json` under the CDO record's mask (the seed is a full word folded from 0; the CDO record
  is (mask 0xC00, value 0x400)); a mismatch is RED.
- *Host/payload overlap report.* Beyond the register layer, the tool lists, per arm, every address (any tile type:
  locks, data memory, BDs included) written both by a host write32/maskwrite32/blockwrite and by a payload write in
  an earlier epoch of the same entry. The per-arm list for llama and rungs 17-20 is recorded at the Plan 1a
  checkpoint. Known instance in shipped code: llama `op9_Softmax_*` host-writes core locks 4 and 5 (0x21F040,
  0x21F050) and data memory 0x1400 of row 2 (the RTP handshake, 16 + 32 writes per token), after the enable epoch's
  sync and before the output sync, while the config payload zeroes then inits lock 4 (initLocks, `AIERT.cpp:681-711`).
  Under the host-MMIO rule that is the FT4b-x race class, live today: if the payload's init lands after the host's
  set, the core waits on its RTP lock and the output sync hangs. It is recorded as a finding and scoped in writing
  (the stream-landing assumption, plus the enable epoch's extra drain and host round trip between the config drain
  and the RTP writes); it is not silently green. Items that shrink that slack (G1 removes the enable epoch; V2
  changes entry boundaries) must address it in their pre-device argument.
- *Landing rule, two orderings stated separately.*
  - Stream vs stream: payload writes on one chain land in chain order where their trail is shared; a payload write
    has landed by its chain's drain. That is an assumption, labelled as one: a drain proves the DMA finished
    reading (`AIECtrlPacketToDma.cpp:735-741`: "arrival at the tile is not awaited"), and it is the enable
    barrier's cross-shim assumption (within a column the enables already follow the config on the same stream).
    Writes from different columns in one epoch land in no defined order.
  - Host MMIO vs payload: on hardware the command processor's MMIO writes and stream packets are unordered. So a
    host write32/maskwrite32/blockwrite is not ordered after a payload write to the same address issued in any
    earlier epoch of the entry; no rule shows otherwise. Across commands, entry k's payload writes are treated as
    landed before entry k+1's host MMIO (an assumption, labelled: the entry ends with awaited drains and the next
    command starts after it). Shipped code does have such an overlap (the llama Softmax RTP locks, below), so the
    rule is not vacuous; the overlap report lists every instance.
  - Evaluation: per register, a value set, not subsets of pending writes: the value before the epoch plus each
    pending write's value, collapsed along chain order where the trail is shared. An invariant must hold for every
    value in the set.
  - A write that cuts its own chain's route is flagged at the next packet of the same chain.
- *LOAD_PDI.* A load applies the PDI's CDO records over the current image: a masked record (e.g. the overlay's
  Mux_Config South3, mask 0xC00, value 0x400, which leaves South7 as it was) applies under its mask, a full record
  writes the whole word. Whether firmware resets the partition on a non-repeated load is unverified, so both models
  are evaluated: "CDO over current" and "DEFVAL, then CDO". Firmware treats a repeated load of the same PDI as a
  no-op (`AIEExpandLoadPdi.cpp:155-158`), and `main:init` reloads the same overlay PDI every token, so each model is
  evaluated with repeated loads applied and skipped. G3's image diff is read under "CDO over current" (the model in
  which stale bits persist across tokens).
- *Invariants.* At every control packet: the control trunk's mux bit and every mux/demux bit a control or TCT route
  uses is set, and the overlay route the packet rides is intact. Over the whole interval from each token-issuing
  push to its matching sync (the field is consumed when the task completes and whether hardware samples it at issue
  or at completion is unverified, hence the interval), with every payload write pending in that interval in its
  value set: the channel's Controller_ID equals the expected id. The expected id is re-derived in Python from the
  deterministic tile-to-controller-id map with `columnWiseUniqueIDs = true` and the device's row count (the rule of
  `getTileToControllerIdMap`, `lib/Dialect/AIE/IR/AIETargetModel.cpp:116-150`, which differs above 6 rows; the
  lowering prefers the tile's `controller_id` attribute from `AIEAssignTileCtrlIDs`, whose `column-wise-unique-ids`
  option defaults to true, `include/aie/Dialect/AIE/Transforms/AIEPasses.td:567`, and falls back to the map,
  `lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp:175-199`), and cross-checked against the value each host maskwrite
  writes (today 0xF00, id 15, in every column); a disagreement is RED and reports both values and the flag used.
- *Image diff mode* (for G3): the register image of a baseline build and a changed build, compared at every push and
  packet across the runlist; every differing field is listed.
- Falsifiers (each planted):
  - FT1 a token-issuing push never awaited in its entry, RED;
  - FT1b a token-less control push with no later awaited push on its queue, RED;
  - FT1c a control-payload task-queue write with bit 31 set, RED (orphan token);
  - FT2 a sync with no token-issuing push, RED;
  - FT3 the naive G3 skip (no seeding), RED in-chain within one entry;
  - FT4a a control payload write to a token-issuing shim channel's ctrl register combined with G2's elision, RED;
  - FT4b-x the same payload write in an earlier epoch than a later push with today's repair maskwrite: RED under
    the host-MMIO rule (the repair may execute before the payload lands), recorded as a latent race in today's
    code; green under the stream rule alone, which is why the MMIO rule is needed;
  - FT4b-s the payload write in the pushing chain itself (its sh group writes its own channel's ctrl register): RED
    under either rule, by the push-to-sync interval check; no repair exists at all in that placement.
- Checkpoint: in Plan 1a the tool runs on every shipped arm and the results are recorded before G3 is implemented;
  it must be green there (a red is a finding, resolved or scoped in writing, never tuned away) before G3 starts.
- It supersedes the per-entry view of `sbx_model.schedule` (`19-ctrl-multicast-bench/tools/sbx_model.py:317-419`),
  which flags NO-TOKEN, STRAY-SYNC and UNCLOSED within one entry but not a push that is never awaited; NO-TOKEN is
  taught to accept a token-less push that the token layer proves ordered.

**Scope: what `sync_sat.py` does not cover, and what does.** Its green is necessary, not sufficient.

| hang class | covered by |
|---|---|
| data-path completion (a kernel that never produces; an S2MM data await that never returns): G1, G4 | G1: its precondition checker (FG1); FG1b is an order check only. G4: the per-pattern agent classification (FG4) |
| token-less data pushes complete (the data-plane assumption) | the design's awaited output; per-arm count reported; no item changes it; control pushes queued behind data on MM2S0 are checked (token layer) |
| host MMIO vs payload on registers outside the register layer (locks, data memory, e.g. the llama Softmax RTP locks) | the overlap report (listed per arm, recorded, scoped in writing); G1 changes its slack and argues it pre-device; G4's agent analysis counts host lock writes as writers |
| arbiter deadlock | `wormhole.py`; S2's resource-dependency check |
| shim BD-slot reuse across entries while a token-less chain still runs (V2's dropped teardown drain) | V2's written pre-device argument, which counts BD liveness per shim across the entry boundary by hand from the decoded TXN (no tool) |
| shim task-queue and TCT FIFO depth | `AIEAssignRuntimeSequenceBDIDs` fail-loud for BDs; queue/FIFO depth: each item's pre-device argument (not checked by any tool today) |
| IOVA / DDR_PATCH correctness | V3: a patch/relocation equivalence check |
| the driver's ERT chain packing (at most 4 in flight, coverage §a) | not modelled; items that change entry boundaries (V2, V4) argue it in writing |

**Step 2: minimal first device run.** Step 2 limits blast radius and makes a failure attributable; it does not
reduce wedge risk. A hung `npu.sync` stays stuck in firmware even after the host stops waiting, and process exit or
context teardown then takes the driver-abort path that preceded the 2026-09-22 TDR; no reset exists. The protection
is step 1: a predicted hang means no device run. Procedure: `xrt-smi validate` and `dmesg` captured before; one entry
of the smallest design that exercises the change (named per item; for G3 the first entry itself contains a 0x4400
case, since the seed matters within one entry); the dispatch timeout of the rung 18/19 host (`--timeout MS`,
`18-reconfig-scaling/test.cpp:36`, `19-ctrl-multicast-bench/test.cpp:55`) set so a hang is reported rather than
blocking, with the process never killed or piped; `xrt-smi validate` and `dmesg` after. First runs are scheduled when
a reboot is acceptable. Within each batch the design's serial (ps0) arm runs before its shim-parallel arm (parent
§5); this applies to G2, G3 and G4's first runs (S2 records its deviation). Only then the item's second minimal case, then the rung regressions, then llama. V1-V4 device
controls also need a written pre-device argument. Never llama first, for every item: the rung hosts that take
`--timeout MS` (rung 17 `17-whole-array-matmul/test.cpp:30,38`, rung 18 `18-reconfig-scaling/test.cpp:36`, rung 19
`19-ctrl-multicast-bench/test.cpp:55`, rung 20 `20-decode-union/test.cpp:29`) come first.

## Designs

### G3 — every ctrl-pkt build: skip the overlay's shim-mux enable, with an overlay-seeded fold
An overhead removal, not a bug fix: today's re-emission is correct (it keeps bit 10 through the fold), and removing
it changes device register state (below).
- Today: `AIERT.cpp`'s `ShimMux` loop (:877-895) emits `XAie_EnableShimDmaToAieStrmPort` for every shim-mux
  connect of every configuration, the overlay's control trunk included (2576 writes / token on llama; 967 chains
  carry nothing else). The overlay skips at :781 (connects) and :1008 (teardown circuit disable) test
  `is_ctrl_pkt_overlay` on `ConnectOp`s, but nothing tags a connect: the attribute is set only on master sets and
  packet rules (`AIECreatePathFindFlows.cpp:1155`, :1271), and the shim-mux connect is created untagged
  (:1334-1344). Those connect skips are dead code; only the master-set and rule skips (:793, :842-855) fire.
- Why a plain skip is wrong: control packets have no masked write. `emitControlPacketOps` folds every MASKWRITE into
  a full-word write against a running value (`AIEToConfiguration.cpp:561-576`, :623-627), and that value is seeded
  only from control packets earlier in the same runtime-sequence block (:714-740), never from the resident overlay.
  The mux enable is a masked write on Mux_Config, so today the overlay connect folds to 0x400 and the data connect
  that follows to 0x4400. Skip the overlay connect and the data connect folds against 0 to a full write of 0x4000,
  clearing bit 10 (DMA0 -> North3, the control trunk). That write sits in the shim group, first in its chain, so the
  rest of the current chain cannot enter the array and its sync hangs within one entry. The teardown does not clear
  the mux (`AIERT.cpp:919-923`), so the re-enable is load-bearing only through the fold; the same holds in any build
  that carries per-config overlay LOAD_PDIs (the pass can emit them, `AIEExpandLoadPdi.cpp:155-158`), which the fold
  also never sees.
- Change, three parts:
  1. *Tagger.* Where the pathfinder moves a DMA-sourced packet-rules block into the shim mux
     (`AIECreatePathFindFlows.cpp:1318-1344`, one connect per block), tag the created connect `is_ctrl_pkt_overlay`
     when the rules it replaces carry overlay-tagged rules (tagged at :1271, earlier in the same function). A
     connect shared with a data flow on the same channel (llama op1 shim 0: the South:3 rules hold the data rule
     beside the two overlay rules) is tagged too: the bit is in the overlay image, so skipping it is correct with
     part 2. The tagger asserts the tagged connect's channel is the column's `ctrl_pkt_shim_chan`
     (`AIEGenerateColumnControlOverlay.cpp:1143-1147`) and fails loudly otherwise (under pin=off per-config control
     routes may differ from the overlay's, `AIEPinControlOverlay.cpp:124-128`, but the trunk channel is fixed per
     column). The circuit-flow mux path (`AIECreatePathFindFlows.cpp:127-129`) cannot carry control and is not
     tagged. The only readers of the tag on connects are AIERT's skips (:781, :1008).
  2. *Overlay-seeded fold.* Seed: AIERT run on the `@ctrl_pkt_overlay` device with skip=false, folded from 0,
     restricted to the registers the three block-sharing conversions (config, switch-disable, DMA reset; all through
     `finalizeRecordedTransaction`, `AIEToConfiguration.cpp:804`, called by each at :866, :896, :928) can
     maskwrite. Today that intersection is shim Mux_Config only: switch master/slave/slot writes are
     full words, and the overlay holds no core, lock, DMA or demux state. A seeded register outside the allowed set
     (Mux_Config, Demux_Config) fails loudly, so a future overlay change cannot silently alter other folded values.
     The seed reaches all three conversions of a block, under `skipCtrlPktOverlay` only, and is the overlay image,
     not the previous entry's state. It is the base: the existing in-block map (:726-740) is laid on top, so
     in-block control packets override it and the switch-disable and DMA-reset conversions still fold against the
     config's own writes. The compiler writes the seed to `ctrl_pkt_overlay_seed.json` for FT5.
  3. *Skip.* In the `ShimMux` loop, skip tagged connects under `skipCtrlPktOverlay`; a chain left empty is not
     emitted.
- Device state changes. Today each of the 967 overlay-only chains writes a full 0x400 and so clears bits a previous
  configuration set (op1_GEMV sets DMA1 -> North7, 0x4400, on every shim; op0_RMSNorm's cols 1-7 then reset it to
  0x400). After G3 those writes are gone and a stale data mux bit persists into configurations that do not use it:
  Mux_Config after entry k depends on earlier entries, giving up row 17's entry independence for that register.
  Argument that it is inert: an NPU shim has no PL, so a mux bit selects which shim DMA MM2S channel feeds the
  array's South port; an idle MM2S channel drives nothing, and any configuration that uses the channel rewrites the
  whole word through the fold. The argument is gated, not assumed (obligations below).
- Proof obligations:
  - a lit test showing the tag on the overlay mux connect and not on a pure-data one; a lit test red on today's
    emission; a lit test that a seed outside the allowed set fails loudly;
  - identity over the whole control-packet stream: every surviving packet byte-identical to today's, only the 2576
    overlay mux packets removed (not limited to Mux/Demux writes);
  - `sync_sat.py` green across the llama runlist and every rung arm (after Plan 1a's checkpoint established the
    shipped baseline), and RED on the naive skip (FG3b/FT3);
  - device-image diff: `sync_sat.py`'s image diff mode, today vs G3, across the runlist twice; the expected result is
    stale Mux_Config data bits only, each listed with the inertness argument; any other field is a defect;
  - the tag changes the printed IR of every build (write32, reset-free and the overlay device included), so
    `artifact_diff.py`'s IR diffs are expected; TXN and payload change only in builds that pass
    `skipCtrlPktOverlay=true` (write32 and reset-free builds pass false, `AIEExpandLoadPdi.cpp:205-211`), and every
    ctrl-pkt build is device-run;
  - device, rung designs first (never llama first), and in each batch the design's serial (ps0) arm before its
    shim-parallel arm (parent §5): step 2 on a single rung 17 entry whose shim group folds to 0x4400 (every rung 17
    and rung 18 physical file has DMA:1 -> North:7); then the three-entry case on one shim: (1) an entry that sets
    0x4400, (2) an entry that uses neither MM2S1 nor data on MM2S0 there, (3) entry 1 again. No existing host can
    issue it (every rung 18 config has the same shim-0 mux; the rung 20 host runs one `--entry` class per process,
    `20-decode-union/test.cpp:4, 28`), so Plan 1a adds a rung 20 host mode `--entries A,B,A` over the union ELF,
    keeping the per-dispatch `--timeout`; the pair is named from the built `input_physical.mlir` and must show
    South7 set in (1), untouched in (2) and re-used in (3). Then the shared-channel case on rung 20's GEMV class,
    after checking that its `switchbox_0_0 packet_rules(South : 3)` carries data and overlay rules together; llama
    (op1 shim 0 is the shared case) only after these.

### G2 — every mode: write a channel's controller id once per sequence
- Today every token-issuing push is preceded by a masked write of the controller id into bits 12:8 (mask 0x1F00,
  `AIEDmaToNpu.cpp:200-201`) of that shim channel's ctrl register (`lib/Dialect/AIEX/Transforms/AIEDmaToNpu.cpp:163-207`),
  with the same value each time; the field itself is bits 15:8 (`xaie2pgbl_params.h:18679-18680`). It is plain
  configuration (next to PAUSE_STREAM, PAUSE_MEM, FOT_MODE; `third_party/aie-rt/driver/src/global/xaie2pgbl_params.h:18672-18800`):
  writing it triggers nothing.
- The hazard is another writer between two pushes. A `ShimDMAOp` in a config device makes `AIERT` write the channel
  ctrl register (`pushToBdQueueAndEnable`, `AIERT.cpp:608-647`); under ctrl-pkt delivery that is a full-word control
  packet whose fold does not know the host-side field, so it writes Controller_ID = 0. Today the next maskwrite
  repairs it, but only if the payload lands before that maskwrite, which nothing orders (FT4b-x: a latent race in
  today's code); with G2 even that repair is gone. It also writes the channel's task queue, a push from the array
  side, with token issue on every shim S2MM (`AIERT.cpp:641`): an orphan token no host sync accounts for, on any
  shim S2MM channel whether or not the runtime sequence pushes it with a token. No shipped design is exposed: no reconfiguration example or
  ctrl-pkt lit test has an `aie.shim_dma(`, and llama writes no control packet into 0x1D200-0x1D21C.
- Refusal (structural, unconditional, lands before or with G2), at the site both config-to-control-packet paths
  share: `AIELegalizeControlPacket` (`lib/Dialect/AIEX/Transforms/AIETxnToControlPacket.cpp:147-175`), added by the
  ctrl-pkt expand pipeline (`tools/aiecc/IRTransforms.h:1196-1199`) and by `--get-ctrlpkt`'s
  `getControlPacketPipeline` (convert-aie-to-transaction, then `AIETxnToControlPacket`, then the legalize pass;
  `IRTransforms.h:1326-1339`, `aiecc.cpp:1573`). It errors on any control packet addressed to a shim tile's DMA BD,
  channel ctrl or task-queue registers (0x1D000-0x1D21C), which is what a config `ShimDMAOp` becomes on either path.
  Those are also the registers the host writes, so the MMIO-vs-payload conflict on them is closed structurally. It
  refuses nothing shipped as far as known (no `aie.shim_dma(` in any reconfiguration `input_physical.mlir`, in the
  `--get-ctrlpkt` tests `test/npu-xrt/ctrl_packet_reconfig*` and `add_one_ctrl_packet_col_overlay`, or in any
  ctrl-pkt lit test); the plan confirms by building every arm, and a refusal there is a finding. FG2r's lit test
  covers both entry points and is red on today's code; FT1c covers the task-queue write offline. This makes the
  field's only other writer unreachable on every path, so no tool proof is needed.
  Carrying the field in the fold is a recorded follow-up; it would fix the payload's value but not its arrival
  order, so it would not by itself lift the refusal.
- Scope and counts: within one runtime sequence only. Per 8-core configuration 10 of 26 maskwrites repeat the last
  value on their register (1-2-core: 2 of 11); ~3.4k / token before G3 (of 7741 in `ctrlpkt_npu_lowered.mlir`; the
  TXN decode counts 7637). G3 removes 967 pushes and their maskwrites, so the predicted count is recomputed from the
  post-G3 artifacts before G2 is implemented. Cross-entry elision (the 16 distinct pairs, ~7.6k) is V6.
- Change, as a walk over each lowered straight-line block after AIEDmaToNpu's rewrite (its DialectConversion
  patterns guarantee no visit order, so the elision is not done inside them): elide a maskwrite whose (tile, register, mask, value)
  equals the last one written there. The last-written map is cleared at any `npu.load_pdi`, any `npu.preempt`, any
  write32/blockwrite/maskwrite32 with a non-constant or buffer-relative address, any region or loop boundary
  (straight-line blocks only), and any `npu.update_from_scratchpad` (UPDATE_REG; today on BD words such as 0x1D024)
  whose address matches (an unknown-value write). A constant-address write32/maskwrite32/blockwrite covering the
  register updates its entry to the resulting value (or clears it if the value is not constant). Control-packet payload writes to channel ctrl registers are not visible there; the
  refusal makes them impossible.
- Gate: the refusal's lit test; `sync_sat.py`'s register layer (Controller_ID correct over every push-to-sync
  interval), RED on FT4a;
  then the device positive control (FG2) under step 2. Proof obligations: op counts drop by the predicted amount;
  payload otherwise identical; device PASS on every changed arm (every mode changes).

### G4 — every mode: drop writes superseded later in the same configuration (gated)
- Today ~2.2% of payload is written and later overwritten within one configuration's stream. The shim mux
  0x400 -> 0x4400 pattern (1609) is not a dead write but the fold carrying the overlay bit; it is G3's and is not
  counted here. The candidates are the lock zero-then-init and the shim demux 0x10 -> 0x50 (788).
- Rule: a superseded write is elided only if it is plain state and not a fence. `initLocks` resets the core, zeroes
  all 16 locks, then writes the explicit inits (`AIERT.cpp:681-711`); core DMA channels are not reset by the teardown,
  so a live DMA from the previous configuration between the zero and the init is blocked by the zero and could
  acquire a stale value without it. A superseded lock write is elided only if every agent that can acquire that lock
  (the core, the tile's DMA channels, neighbour tiles, and the host, whose lock write32s the overlap report lists)
  is proven held in reset or idle between the two writes, which
  requires the emitted DMA channel reset to precede it. The demux candidate is elided only after `sync_sat.py`
  shows no control or TCT route depends on the intermediate value.
- Proof obligations: the classification table per pattern (register reference + agent analysis); `sync_sat.py`
  green; FG4 red; device PASS on every changed arm.

### K1 — a tile-sort knob for serial delivery (ablation support)
- Today the sort runs only with shim-parallel delivery or multicast (`tools/aiecc/IRTransforms.h:1203`), so serial
  `off` is the only unsorted arm, which confounds every serial contrast.
- Change: `--ctrlpkt-sort-tiles=auto|on` (auto = today's rule; on = sort always). Default unchanged; a measurement
  knob for the evaluation's ladder, not a behaviour change. Credit the batching idea to upstream #2604; state how this
  branch's sort pass relates to it after reading both.
- A `cl::opt` lit test shows `auto` byte-identical (FK1). With `on` in serial mode the payload order changes, and
  deliver.py's reference pipeline always sorts (`deliver.py:35-38`), so it matches by construction: a sort bug would
  be shared by reference and payload, which the oracle cannot see.

### S1 — span: the source column's residual joins the prefix chain (shim-parallel only; measured, else a knob)
- Today (`AIECtrlPacketToDma.cpp:704-733`, `emitPhase`): a rest chain waits for all prefix batches if its source
  column holds a tile of a prefix tree, or if it configures a cross-sourced tile (`g.srcCol != g.col`, :722-725); a
  column's chain is never split (:713-714). Several batches are built when prefix trees from different source shims
  overlap (:667-702), and rest chains follow all of them (`emitOne(after)`, :732). Under span, of cols 0-1, epoch 0 holds col 0's
  prefix alone (1 BD) and col 1 is absent; the post-prefix epoch holds col 0's and col 1's residual chains (6 BDs
  each).
- Condition (all must hold, else today's rule): append column c's rest chain to the prefix chain on c's shim only if
  (i) c is a prefix source in this phase; (ii) no other batch's tree contains a tile that c's chain configures (else
  the residual could land before that later prefix, breaking prefix-before-residual); (iii) c's chain has no
  cross-sourced tile (`srcCol == col` for every group; else a tile's residual would ride a different route than its
  prefix before the drain, parent F0d); (iv) every tile in c's chain is reached by c's prefix tree and by its own
  control route over the same trail, decided from the pinned routes at lowering time (`decodePinnedRoutes` is
  already used in `emitPhase`, `AIECtrlPacketToDma.cpp:642-663`), else no merge. Stream order holds per trail only:
  if the multicast tree and the unicast route diverge and re-converge at a tile, the residual can win arbitration
  while the prefix's tail is still buffered, and `deliver.py` treats two trails reaching one tile in one epoch as
  unordered (`deliver.py:96-106`); column mode's device PASS does not cover it, since its trees follow the column
  spine while span's spare tree crosses two columns. (iv) is stricter than needed (only prefix members owe
  prefix-before-residual), so before implementing, the plan reports the predicted merge count per arm (rung 17 C=2
  span, llama span); relaxing (iv) to members is a later option. The appended order is prefix, then sh, mt, residuals. Other columns keep
  today's rule until S2.
- Effect, a trade-off: minus one chain, one push (with its maskwrite and token) and one sync per affected
  configuration; plus col 0's residual words added before col 1 can start, since col 1 now waits on the drain of
  prefix + res0 (critical path ~ prefix + res0 + res1, vs prefix + max(res0, res1) today). Epochs, per
  configuration: unchanged if another column still depends on the prefix, minus one if c was the only dependent
  column (`emitOne` with an empty set emits nothing, `AIECtrlPacketToDma.cpp:601-605, 732`); no shipped arm has the
  second case today (llama span's post-prefix epochs all hold {0,1}; rung 18 span's hold all 8 columns). The 193
  drains go only with S2. Which side wins depends on whether issue or streaming is exposed (streaming was mostly
  hidden on llama, not on rung 17).
- Adoption: behind a knob (default off) until a paired, interleaved device measurement on rung 17 span and llama
  span shows it faster; otherwise it stays a knob until S2 decides, so S1 cannot itself break "every feature at its
  best".
- Argument for order: one shim MM2S channel delivers its chain in order, and column mode already chains prefix and
  residuals on one shim and passes on device. Column puts sh and mt before the prefix; S1 keeps them after it, as in
  today's span (post-prefix epoch), changing only the chaining; sh's shim-switch writes (the 0x4400 mux write, data
  slots above the overlay's) cannot disturb the prefix's overlay ports. The chain order is the group push order
  (`AIECtrlPacketToDma.cpp:524-553, 565-596`).
- Col 0's chain reaches 7 BDs (column already does); the plan updates the "<= 6" comment (:742-746) and relies on
  `AIEAssignRuntimeSequenceBDIDs` to fail loudly.
- Serial span: not applicable (no chains). Proof obligations: with the knob on, chains and syncs per affected
  configuration drop by 1, epochs as predicted per configuration above, and nothing changes where the condition
  fails; FS1 and FS1b red;
  deliver.py PASS; wormhole.py SAFE; `sync_sat.py` green; device PASS on every changed arm; the paired measurement.

### S2 — span: the member columns' residuals ride the prefix epoch (gated; shim-parallel only)
- Content allows it (0 residual addresses appear in the prefix, on every member). Safety is unproven: the existing
  wormhole check (sound, conservative: any worm-resource cycle, `wormhole.py:5-18`) reports cycles at (1,3)-(1,5)
  arbiter 5 when the epochs are merged.
- Step 1 (instrument): a resource-dependency check. Each worm contributes edges (held resource -> next resource on
  the same branch); a multicast tree holds every branch at once, so its order is root-to-leaf along each branch.
  The union over all worms of one epoch (control worms, multicast trees, data worms, TCT legs, as today) must be
  acyclic. Pairwise order consistency is not enough (three worms rotating over three resources deadlock). FS2
  plants must be RED on an opposite-order pair and on a 3-worm rotation where each pair shares one resource, GREEN
  on two worms climbing the col-1 spine in the same direction; the check must agree with today's on every shipped
  arm with no ordering question.
- Step 2 (evidence): decode which switch ports each member residual writes; a residual write to a switch the prefix
  worm is still traversing keeps the drain.
- Step 3: merged-epoch arms cross-checked by `sbx_model` and `sync_sat.py`, then shim-parallel under step 2 of the
  safety gate on a minimal rung 17 C=2 span design. Deviation from parent §5 ("serial path first"), recorded: a
  merged epoch has no serial form, so S2's first device run is necessarily shim-parallel; the serial run of the
  same design (unchanged by S2) runs first in that batch as the known-good control.
- Change only if all are clean; otherwise S2 is recorded as forced (a result, with the cycle or port named).
  Serial span: not applicable.

### S3 — span: rerouting of existing flows (investigate, then design)
- Today adding span's cross-column prefix flow changes 43 of 48 switchboxes on llama's op1 (column: 13 of 48) at an
  equal connect count (180), adding switch-config writes to every configuration. Control routes are pinned once
  across all configs, routed around the union of their data demand (`AIEPinControlOverlay.cpp:162-199`), and data
  flows are routed per config with the pinned control replayed. Routing the prefix "after the data routes are
  fixed" reverses that order, has no mechanism today (data routes cannot be pinned), and must fit every
  configuration's data at once (18 classes on llama) within the per-port 4-rule and per-arbiter msel budgets,
  already tight (parent §6 F0). The equal connect count suggests negotiation sensitivity, not displacement.
- Step 1: decompose the 43 differing switchboxes into route changes vs msel/arbiter renumbering, and name the
  switchboxes the spare actually needs. Step 2: a feasibility table for the cheaper fixes first (seed data routing
  with off's solution; stabilise tie-breaking), then for fixing data routes against the budgets.
- A feasible verdict becomes a design here with the old obligations: switchbox diff vs off limited to the prefix
  tree's switches (FS3); BDs / token no higher than column's where the prefix is common; rules <= 4 per port; all
  gates; device PASS. The fallback is today's joint routing, with a remark.

### S4 — span: a two-level prefix (cross-column, then per-column; gated on budgets)
- Today span dedups one flat positional prefix across all members; where columns diverge early it sends almost
  nothing once (union gemv_kv: 11905 words vs column 5017).
- Change: dedup in two levels — the prefix common to all members across columns (span's multicast), then each
  column's further common prefix (column's multicast), then per-tile residuals. Column mode is the special case with
  an empty cross-column level.
- Costs, each checked before design: (a) spare ids: a per-column spare tree beside span's in the one pinned overlay
  (column mode uses spares 23 and 22), whose rules share the col-0/col-1 spine ports; (b) the overlay change: each
  tile carries one group stamp (source column, spareId) and dedup runs once per group
  (`AIECtrlPacketDedupMulticast.cpp:181-229, 256-257`), so two levels need two stamps per tile; (c) a rules/msel check
  of the combined overlay on rung 17 C=2/4/8 and llama. S4 keeps the prefix epoch: col 1's per-column prefix must
  land after the cross-column prefix from col 0's shim, a cross-shim order that only S2 could remove.
- Order constraint kept: every member's prefixes land before its residual; BD boundary == packet-id boundary.
  Serial span: applies (serial order already sequences the levels).
- Proof obligations: words span <= column on every build in the regression set (a new offline check, shown red on
  today's gemv_kv), reporting BDs and epochs too; oracle order check; all gates; device PASS.

### G1 — the enable-epoch drain (opt-in, precondition proved by the compiler; shim-parallel only)
- Today (`AIECtrlPacketToDma.cpp:735-748`) enables are issued only after every config chain has drained: "the one
  load-bearing barrier". Appending each column's enable to its own config chain removes up to 290 drains per llama
  token.
- Goal: no core runs before every column's configuration has landed. Mechanism: each core is gated on something
  that only happens after the delivery epochs, and touches nothing outside its own column before that.
- Change: opt-in `--ctrlpkt-merge-enable`. With it, an enable is appended to its column's config chain (no enable
  epoch) only if (1) the enable packet's destination set stays inside that shim's stream (per-column p2p or a
  column-mode multicast); any enable spanning shims (span's single multicast from col 0, array multicast) keeps the
  enable epoch, since col 1's config rides another shim and a core could start on half-written program memory; and
  (2) the precondition below holds for every core it enables. The merge removes a push together with its await, so
  no orphan token arises (the token correction is V2's).
- Precondition, per configuration: for each enabled core, the *gating acquire* is the first lock acquire in program
  order whose success requires a release (a Produce acquire on a lock initialised to its depth does not gate). That
  release must be transitively host-fed: walking the BD and lock graph, every releaser (a core, a memtile or tile
  DMA) is itself gated back to a shim MM2S leg issued after the delivery epochs. Every side-effecting action before
  the gating acquire (a buffer store, a stream put, a cascade write) is inside the analysis, and every lock, buffer,
  cascade and stream the core touches before it lies in its own column (no neighbour-column lock or buffer, no
  cross-column cascade or circuit stream, since the peer column's lock zero-then-init, `AIERT.cpp:681-711`, may not
  have landed). A gating acquire released by a host write32 to a lock (the llama Softmax RTP locks 4/5, 16
  configs per token) has a valid root only if that write follows the delivery epochs in the TXN, and G1's
  pre-device argument then addresses the host-MMIO-vs-payload slack on that lock (the overlap report); otherwise the
  core is unprovable and keeps its epoch. If it cannot be proved, the configuration keeps its enable epoch with a
  remark (an error only in strict mode).
- Decidability: the analysis runs on each `aie.core` region after objectFifo lowering and before core-to-standard
  lowering, and passes its verdict to AIECtrlPacketToDma as a per-tile attribute. "First in program order" means the
  acquire that dominates every side-effecting op on every path. A call to an external kernel before the gating
  acquire, and a core given only as `elf_file`, are unprovable (the configuration keeps its epoch). crt0 and static
  initialisation touch the core's own data memory before `main`; they are own-column and outside the analysis, which
  is stated rather than proved.
- Default off: every existing build byte-identical. The safety rests on the checker; a device PASS only admits it,
  it cannot show a race absent. Serial delivery: not applicable (no chains).
- Proof obligations: FG1 and FG1b red; the checker green on rung 18/19/20 cores that are gated (llama's GEMV
  Consume-acquires first); with the option on, one epoch fewer per proved configuration; `sync_sat.py` green; all
  gates; device PASS on every arm the option is measured on.

### H1 — amd-iron: sync only the parameter scratchpads a dispatch reads
- Today the runlist callable syncs every entry's parameter scratchpad each token (322). "Reads" is any TXN op that
  references the scratchpad argument (CREATE_SCRATCHPAD, UPDATE_REG, DDR_PATCH on that argument): 32 entries carry
  CREATE_SCRATCHPAD and there are 48 UPDATE_REG ops, so the reader set is derived from the ELF, not by name.
- Change: sync only those entries' scratchpads. A skipped needed sync is a silent wrong answer, not a hang.
- Test (amd-iron; the lit-test rule does not apply): FH1 plus llama output PASS. Host-side, outside the timed
  dispatch; reported with the token wall time.

### V1-V6 — investigations before any design
Each ends in a verdict (feasible, infeasible, unknown) with evidence; a feasible one becomes its own spec and passes
the safety gate. Each names its hang class.
- V1 (hang: a merged sync with wrong semantics): does the command processor support one sync covering several
  columns' chains? The encoding has MERGE_SYNC (0x84) and ncol/nrow on every sync (all 1 today); the per-config
  syncs include 8 data awaits. Read the op's semantics; a minimal positive control before any use.
- V2 (hang or silent early sync): is the teardown drain already ordered by the next dispatch (runlist semantics)?
  Dropping it needs the token correction: the push must also drop its token (`issue_token=false`, which also drops
  its maskwrite), or the orphan satisfies the next entry's first sync on that channel early. `sync_sat.py`'s token
  layer checks it across entries (FT1). A token-less teardown chain may still be running when the next entry writes
  its shim BDs, so V2 must also show, per shim, that the next entry's BD writes cannot overwrite a live BD (not
  covered by `sync_sat.py`).
- V3 (hang: IOMMU fault on a stale IOVA): can control BDs be resident in the overlay (written once, then only patched
  and pushed)? Count shim BD slots against live control + data BDs per configuration; a feasibility table. The
  address_patch is forced by buffer addresses, not by one-BD-per-packet-id; whether the per-token patch ops are
  redundant with the ELF's 24583 load-time relocations is part of V3, settled by a patch/relocation equivalence
  check before any device control.
- V4 (hang: overlay state missing): why `main:init` runs every token: find what state the teardown leaves that needs
  it, or show it is not needed (a minimal device control).
- V5: control on the second shim MM2S channel, and per-BD DMA start-up cost: occupancy by data per shim channel;
  whether fewer, larger control BDs are possible within one-BD-per-packet-id.
- V6 (hang: Controller_ID lost across commands): cross-entry maskwrite elision needs a firmware/runtime contract on
  register persistence across runlist commands, `aiex.npu.preempt` (`include/aie/Dialect/AIEX/IR/AIEX.td:1066`) and
  LOAD_PDI.

## Coverage audit additions
Folded in above: rows N1-N8; designs G3, G4, H1; investigations V4, V5; the token correction (now under V2);
corrected counts for items 4, 6 and 7. Items 9 and 14 were confirmed. Magnitudes quoted in time elsewhere (e.g.
~0.34 ms / token for N1) use an unmeasured ~70 ns per op and are not claims.

## Order and decomposition
Ordered by safety and dependency; each plan ends with its own device verification and records.
1. **Plan 1a: the safety tool and G3** — the TXN decoder moved into the repo, the CDO decoder (masked records),
   `sync_sat.py` with its falsifiers (every later item's gate) and its host/payload overlap report; the rung 20
   host mode `--entries A,B,A` (G3's three-entry case); a checkpoint running the tool on every shipped arm (no seed
   file yet), results and the per-arm overlap lists recorded, green or scoped in writing before G3 starts; then G3 (tagger, overlay-seeded fold with its seed artifact, skip, image diff). Every later
   count depends on G3.
2. **Plan 1b: G2, G4, K1** — G2's refusal first, then G2 recounted on post-G3 artifacts; G4 after its
   classification; K1.
3. **Plan 2: span** — S1 as a knob, adopted only after its paired measurement; the S3 investigation (its verdict changes what S2 sees); S4 after its budget checks; S2's
   resource-dependency check and, if clean, the merge.
4. **Plan 3: G1** — the precondition checker, then the opt-in merge, measured where it is proved.
Independent tracks that do not block these: H1 (amd-iron) and V1-V6. N4 is its own spec after these (user). An
ablation campaign started before Plan 2 measures span before its fixes; its span arms are labelled as such, since
"every feature at its best" does not yet hold for span.

## Constraints (every item)
- Parent constraints (`xcol-multicast-spec.md` §5): order (prefix before residual; BD boundary == packet-id boundary),
  co-resident routes, the congested regime as the design point, loud failures, device safety (serial path first;
  shim-parallel only where the deadlock check is green; `xrt-smi validate` before and after every batch; never pipe a
  device command).
- The hardware-safety gate above: every item names its hang class and the offline check that covers it
  (`sync_sat.py` is necessary, not sufficient); a predicted hang means no device run; first runs are one entry, to
  limit blast radius.
- Identity is a measurement: every build a change touches is listed (`artifact_diff.py`), explained, gated and
  device-run; an unexplained change is a defect.
- Done means a device PASS on every changed arm (rungs 17, 18, 19, 20 and the llama arms, as each change touches them).
- Default power mode only; latency effects measured interleaved and paired under the frozen protocol (rung 17 README).

## Verification and measurement
- Per compiler item: a lit test that goes red on today's lowering and green after; the predicted op / epoch / BD /
  word counts in the emitted artifacts; deliver.py, wormhole.py (and S2's resource-dependency check), reach.py,
  `sync_sat.py`; device PASS. H1 is tested in amd-iron (FH1, output PASS).
- Latency, reported not gated: rung 18 8x4 (pure reconfiguration) and llama (322 configs/token), before vs after,
  paired, per item where it changes timing.

## Falsifiers
| id | falsifier |
|---|---|
| FT1 | `sync_sat.py` is green on a planted token-issuing push never awaited in its entry |
| FT1b | `sync_sat.py` is green on a planted token-less control push with no later awaited push on its queue |
| FT1c | `sync_sat.py` is green on a planted control-payload task-queue write with bit 31 set (orphan token) |
| FT2 | `sync_sat.py` is green on a planted sync with no token-issuing push |
| FT3 | `sync_sat.py` is green on the naive G3 skip (bit 10 cleared), checked in-chain within one entry |
| FT4a | `sync_sat.py` is green on a control payload write to a token-issuing shim channel ctrl register combined with G2's elision |
| FT4b-x | the payload write in an earlier epoch, repaired by today's maskwrite before a later push: `sync_sat.py` green (expected RED under the host-MMIO rule; recorded as a latent race in today's code) |
| FT4b-s | the payload write in the pushing chain itself: `sync_sat.py` green (expected RED under either rule, by the push-to-sync interval check) |
| FT5 | on a post-G3 build, `sync_sat.py` is green when the CDO-decoded overlay record disagrees with `ctrl_pkt_overlay_seed.json` under the record's mask |
| FT6 | the CDO decoder's unit test does not recover (mask 0xC00, value 0x400) for Mux_Config on every shim of the overlay CDO |
| FT7 | the overlap report omits the llama `op9_Softmax_*` lock 4 address (0x21F040) written by both host and payload |
| FT8 | `sync_sat.py` is green on a planted control push queued behind a token-less data push on MM2S0 whose sync precedes the entry's awaited output |
| FG3 | a per-configuration chain still carries an overlay shim-mux write |
| FG3b | the naive skip (no seeding) passes the whole-stream identity check or `sync_sat.py` |
| FG3c | a seed register outside Mux_Config/Demux_Config is accepted silently |
| FG3d | the G3 image diff lists a differing field other than stale Mux_Config data bits |
| FG2r | a ctrl-pkt config with any `ShimDMAOp` compiles, through either the ctrl-pkt expand pipeline or `--get-ctrlpkt` (red on today's code) |
| FG2 | a sequence with maskwrite repeats elided loses a token or a delivery on device (after FT4a is red) |
| FG4 | G4 elides a lock zero on a planted tile whose DMA is live between the zero and the init |
| FK1 | `--ctrlpkt-sort-tiles=auto` changes any existing build |
| FS1 | with the knob on, S1's lowering still emits col 0's residual as a separate chain after the drain (chain count unchanged) — red today only because the knob is absent |
| FS1b | S1 merges on a planted two-batch phase whose trees overlap c's tiles, on a chain with a cross-sourced col-0 tile, or on a tile whose prefix and residual trails diverge (the lowering must not merge; the order oracle, `deliver.py`, must be red on a forced merge) |
| FS2 | the resource-dependency check is green on an opposite-order pair or on a 3-worm rotation, or red on two same-direction spine climbers |
| FS3 | S3's switchbox diff vs off extends beyond the prefix tree |
| FS4 | span ships more words than column on any regression build (BDs and epochs reported alongside) |
| FG1 | the precondition checker proves any of: a core that starts without waiting on host data; a Produce-acquire first followed by a store; a gating lock in a neighbour column; a lock released by another core that is itself ungated |
| FG1b | under span with G1 on, a cross-column enable is merged into one column's chain (the order oracle, `deliver.py`, must be red) |
| FH1 | an entry that reads its parameters only through UPDATE_REG, with a per-token change, passes the output check with its sync skipped |

## Review round 1
Independent review of 75a50edf4 (`.superpowers/sdd/ctrl-mcast-plan-a0/cleanup-spec-review.md`). Every finding adopted.

| finding | disposition |
|---|---|
| C1 G3 clears the control mux bit through the fold | adopted: overlay-seeded fold; value-identity and `sync_sat.py` obligations; FG3b/FT3; two-entry device case |
| C2 no connect is tagged; the connect skips are dead | adopted: tagger at the shim-mux creation site; mixed case defined; "Today" corrected; tag lit test |
| C3 S1 saves a chain, not an epoch | adopted: rows 1/2, S1's obligation and FS1 rewritten; serial N/A |
| C4 G1 cross-column enable | adopted: enables spanning shims keep the epoch; FG1b; serial N/A |
| I1 G2 scope and count | adopted: within-sequence, ~3.4k pre-G3, recount after G3, invalidation list; cross-entry is V6 |
| I2 G2 gates the wrong property | adopted: register citation; offline Controller_ID gate (FT4) before the device control; loud refusal; path fixed |
| I3 S2 criterion unsound | adopted: acyclic resource-dependency graph over all worms incl. multicast trees; three FS2 plants; sbx and serial first |
| I4 S3 is a feasibility question | adopted: S3 -> investigate, two steps, defined fallback |
| I5 S4 hidden budgets; keeps the drain | adopted: spare ids, two stamps, rules/msel check, keeps the prefix epoch; FS4 reports BDs and epochs |
| I6 G1 precondition | adopted: gating acquire defined; transitive release; own-column resources only; goal vs mechanism; FG1 plants; checker carries safety |
| I7 token correction on the wrong items; FT1 has no tool | adopted: moved to V2; `sync_sat.py` cross-entry token layer; NO-TOKEN taught; cross-command hazard labelled conservative |
| I8 hang classes ungated | adopted: the hardware-safety gate section (offline tool + minimal first run) |
| I9 H1 may undercount readers | adopted: reader definition, ELF-derived set, FH1, amd-iron test |
| I10 G4 lock fence | adopted: agent-idle rule; mux pattern moved to G3; FG4 |
| M1 row 7 counts data BDs | adopted: 80 control + 24 data |
| M2 row 4 syncs | adopted: 18 control + 8 data |
| M3 citations confirmed | noted |
| M4 S1's argument; sh/mt order | adopted: column precedent cited; S1's order (prefix first) justified |
| M5 7-BD chain comment | adopted in S1 |
| M6 K1 lit test; oracle sorts by construction | adopted in K1 |
| M7 decomposition | adopted: Plan 1a (tool + G3), 1b, span, G1; H1 and V* independent; span-before-fixes label |
| M8 serial behaviour per item | adopted in S1, S2, S4, G1 and Terms |
| M9 "every build changes" | adopted: every ctrl-pkt build (skipCtrlPktOverlay=true) |

## Review round 2
Independent review of 4afbb6058 (`.superpowers/sdd/ctrl-mcast-plan-a0/cleanup-spec-review-r2.md`, no Critical).
Every finding adopted. Two of its line numbers for `AIECtrlPacketToDma.cpp` were off by a few lines; the spec cites
the verified ones (:713-714, :722-725, :732).

| finding | disposition |
|---|---|
| I1 FT4 cannot go red | adopted: FT4a (payload write + G2's elision, RED) and FT4b (with today's repair; RED under the landing rule, recorded as a latent race) |
| I2 G2's refusal not implementable | adopted: unconditional refusal in `generateAndInsertConfigOps` on a token-issuing `ShimDMAOp`, lit test red today (FG2r); tool exception dropped; carrying the field noted as not closing the arrival race |
| I3 S1 merge rule unsound | adopted: conditions (i)-(iii); FS1b |
| I4 S1 can be slower | adopted: stated as a trade-off; a knob until a paired device measurement on rung 17 and llama span |
| I5 G3 changes device state | adopted: stale-bit persistence argued (inert: no PL, idle MM2S drives nothing) and gated by the image diff (FG3d) and a three-entry device case with a shared-channel column |
| I6 G3 seed domain and source | adopted: seed = AIERT on the overlay, restricted to Mux/Demux, loud outside (FG3c), reaching all three conversions; identity over the whole packet stream; tool seeded from the loaded overlay CDO, cross-checked (FT5) |
| I7 tool semantics | adopted: landing rule (pending until at least the drain, both outcomes checked; landing by the drain labelled an assumption; in-chain check); LOAD_PDI applied and skipped; inputs named (TXN, `*.ctrlpkt.bin`, runlist order, overlay CDO); keys (col, row, tile type, offset); expected id source; shipped reds recorded, never tuned |
| I8 gate overclaims G1/G4 coverage | adopted: scope table naming what the tool does not cover and what does; "necessary, not sufficient" |
| I9 short timeout | adopted: step 2 limits blast radius only; dmesg + validate; reboot-acceptable scheduling; host knob named (`--timeout MS` on the rung 18/19 hosts); G3's first entry contains a 0x4400 case |
| M1 "bug fix" label | adopted: an overhead removal that changes device state |
| M2 tagger readers; IR changes everywhere | adopted: readers named; the IR diff of every build is expected, TXN/payload change only with skip=true |
| M3 G2 invalidation placement | adopted: elision in AIEDmaToNpu; payload-write invalidation made unreachable by the refusal |
| M4 G1 decidability | adopted: stage, attribute hand-off, dominance, external calls and `elf_file` unprovable, crt0 stated |
| M5 token-layer wording | adopted: awaited within its entry; token-less pushes shown ordered and complete before the entry ends |
| M6 pin=off seed edge | adopted: the tagger asserts the column's `ctrl_pkt_shim_chan` |
| M7 S1 sh/mt order | adopted: justification updated (today's span already puts them after the prefix) |
| M8 G3 hang text | adopted: the naive skip stalls the rest of the current chain |

## Review round 3
Independent review of 363157c4c (`.superpowers/sdd/ctrl-mcast-plan-a0/cleanup-spec-review-r3.md`; 1 Critical,
6 Important, 11 Minor). Every finding adopted.

| finding | disposition |
|---|---|
| C1 token-less rule red on every shipped entry | adopted: the rule is scoped to control transfers and item-changed pushes; token-less data pushes are an explicit data-plane assumption (scope table, per-arm count); FT1b; Plan 1a checkpoint runs the tool on all shipped arms, green before G3 |
| I1 FT4b contradicts the landing rule | adopted: landing rule split into stream-vs-stream and host-MMIO-vs-payload (on hardware MMIO and stream packets are unordered); FT4b-x (RED only under the MMIO rule, the latent race) and FT4b-s (RED under either rule, no repair exists); the "green means not implemented" line dropped |
| I2 refusal misses array-side tokens | adopted: refuse every config `ShimDMAOp`; the token layer counts payload task-queue writes (bit 31 = token, `AIERT.cpp:641`); FT1c |
| I3 Controller_ID checked at the push | adopted: checked over the push-to-sync interval; sampling point stated as unverified |
| I4 S1 same trail | adopted: condition (iv) from the pinned routes; FS1b extended; `deliver.py` named as the order oracle in FS1b and FG1b |
| I5 tool inputs | adopted: CDO decoder (unit test, FT6) over every PDI in the `PDIs` list; compiler writes `ctrl_pkt_overlay_seed.json` for FT5; expected id re-derived in Python and cross-checked against host maskwrite values; TXN decoder moved into the repo |
| I6 G3 first-run designs | adopted: rung 17/18 single entry, rung 18 or rung 20 three-entry case, rung 20 GEMV shared-channel case, llama last; every rung host's `--timeout` named; never llama first for every item |
| m1 Controller_ID bits; citation range | adopted: bits 15:8 compared in full (lowering writes 12:8); ranges :18672-18800 and :18696-18803 |
| m2 "<= 6" comment lines | adopted: :742-746 |
| m3 `finalizeRecordedTransaction` callers | adopted: :804, called at :866, :896, :928 |
| m4 S1 "epochs unchanged" | adopted: per-configuration prediction; FS1's red noted as knob absence |
| m5 G2 invalidation | adopted: constant-address covering writes update the entry; matching UPDATE_REG invalidates |
| m6 seed precedence | adopted: overlay seed is the base, in-block packets override |
| m7 S2 serial contradiction | adopted: recorded deviation from parent §5, with the serial run as known-good control |
| m8 K1 and S4 hang classes | adopted: stated in the gate's preamble |
| m9 FG1b is not data-path coverage | adopted: scope table corrected |
| m10 landing rule exponential | adopted: per-register value sets |
| m11 BD liveness owner | adopted: V2's written argument, by hand from the decoded TXN |

## Review round 4
Independent review of e78679945 (`.superpowers/sdd/ctrl-mcast-plan-a0/cleanup-spec-review-r4.md`; no Critical,
4 Important, 13 Minor). Every finding adopted.

| finding | disposition |
|---|---|
| I1 shipped host writes overlap payload (llama Softmax RTP locks) | adopted: false claim removed; overlap report over all addresses (locks, data memory), per arm, recorded at the Plan 1a checkpoint (FT7); Softmax locks recorded as a live FT4b-x instance, scoped in writing; scope-table row; G1 (and V2) must argue the slack; G4 counts host lock writes |
| I2 refusal on one path only | adopted: refusal moved to `AIELegalizeControlPacket`, shared by the ctrl-pkt expand pipeline and `--get-ctrlpkt`, on any control packet to shim 0x1D000-0x1D21C; FG2r covers both entry points |
| I3 no host for the three-entry case | adopted: rung 20 host mode `--entries A,B,A` over the union ELF, budgeted in Plan 1a; the pair named from `input_physical.mlir` with South7 set / untouched / re-used |
| I4 CDO masks and reset model | adopted: CDO records applied over the current image under their masks; unwritten registers start at aie-rt DEFVAL (assumption); both firmware models ("CDO over current", "DEFVAL, then CDO"); FT5 under the mask; FT6 expects (0xC00, 0x400) |
| m1 PDI set | adopted: PDIs from the TXN's LOAD_PDI ids via `PDIs`, loud on unresolved; shipped llama/rung 17/18 load only `main:init`'s |
| m2 rung order input | adopted: JSON instance list plus the host's cycling rule, as a tool argument |
| m3 control behind data on MM2S0 | adopted: stated in the assumption; token-layer rule; FT8 |
| m4 FG2r wording | adopted: any `ShimDMAOp`, both entry points |
| m5 serial first | adopted: ps0 arm first in each batch, for G2, G3 and G4's first runs |
| m6 MMIO escape clause | adopted: clause deleted; cross-command ordering stated as an assumption |
| m7 seed file writer and timing | adopted: written by `aie-expand-load-pdi` under an aiecc-set option into `.prj`; absent at the Plan 1a checkpoint; FT5 post-G3 only |
| m8 controller-id flag | adopted: `columnWiseUniqueIDs = true` and row count stated; red reports both values and the flag |
| m9 G1 host-written lock roots | adopted: valid only if the host write follows the delivery epochs and the slack is argued; else unprovable |
| m10 G2 elision placement | adopted: a walk over lowered straight-line blocks after the rewrite |
| m11 S1 (iv) too strict | adopted: kept as written, with a predicted merge count per arm before implementing; relaxing to members is a later option |
| m12 S1 "epoch 0" wording | adopted: "of cols 0-1" |
| m13 S3 hang class | adopted: arbiter class, in the gate preamble |
