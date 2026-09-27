# Audit: does control-packet multicast delivery carry avoidable overhead?

Independent audit, 2026-09-25. Offline only: I read the IR and payloads and ran no device, no toolchain build and
no aie-opt. Every count below was read from the emitted IR or the `.ctrlpkt.bin` / `npu_insts` payloads with small
parsers, which are kept in `$TMPDIR/audit/mcast/`: `parse.py`, `enumerate_seq.py`, `hostops.py`, `token.py`,
`phases.py`, `content.py`, `merge.py` and `issue.py`. The loc-stripped copies of each arm's main device are
`*.ctd.main.mlir` in the same directory.

## 0. Artifact validity (read this first)

- **The llama "serial" arms are shim-parallel builds, byte-identical to their `_parallel` twins.** I compared 645
  files per pair (every `npu_insts_full_elf_main_*.bin` and `full_elf_main_*.ctrlpkt.bin`): 0 differ for
  ctrlpkt/ctrlpkt_parallel, ctrlpkt_column/ctrlpkt_parallel_column and ctrlpkt_span/ctrlpkt_parallel_span. The
  loc-stripped main device of `ctrlpkt_to_dma.mlir` is also identical (142818 lines each, `diff` empty), and the
  span pair's `fused_op.elf` md5s match.
  - Cause: aiecc defaults `--ctrlpkt-parallel-shims` to true (`tools/aiecc/CommandLineOptions.h:441-446`, `cl::init(true)`).
    iron's `_full_elf_reconfig_options` adds the flag only for `*_parallel*` and never passes `=false`, because its
    docstring assumes the flag is off by default (`amd-iron-ctrlpkt/iron/common/compilation/base.py:665-692`).
  - The coordinator's mid-task correction says the same. So "serial vs parallel off are indistinguishable" was an
    A/A test between identical binaries. It needs no mechanism, and I drop it from question 3.
  - The serial `.d` directories were deleted during the audit (11:32). All later numbers come from the `_parallel` arms.
- The decode union's `u_*_ps0` builds really are serial: 1427/801/819 `npu.dma_memcpy_nd` + `npu.sync` and 0
  `dma_start_bd_chain_for` (off/column/span). The `ps1` builds have 191 chain pushes and 0 memcpy.

## 1. What each arm emits

Terms: a chain is one `aiex.dma_start_bd_chain_for` on one shim; an epoch is push-all then await-all; words are
32-bit payload words.

Verification:
- Each BD's `(offset, len)` was walked packet by packet in the payload. Every BD holds exactly one packet id (asserted).
- The BDs tile the payload exactly: off/column/span op1 is 9616/4420/3554 words, equal to the `.ctrlpkt.bin` sizes
  38464/17680/14216 B.
- Host op counts are the TXN header op counts of `npu_insts_*.bin` (op1: 302/294/306). They match the lowered
  `npu_seq` counts op for op.

Placement: every llama configuration uses at most 8 cores, in columns 0-1 only (`input_physical.mlir`,
`aie.core` per device). Its data shims are all 8 columns. So only columns 0 and 1 have a multicast group:
- column: spare ids 23 (col 0) and 22 (col 1);
- span: one group, spare 23, sourced at col 0.

Columns 2-7 are shims, memtiles and pass-through switches only.

### 1a. GEMV (op1_GEMV_1, 8 cores) — per configuration

Each column cell reads off / column / span. Every epoch is drained by one `npu.sync` per chain.

| | off | column | span |
|---|---|---|---|
| epochs (drains) | 3 | 3 | **4** |
| epoch 0: chains / BDs | 8 / 44 | 8 / 46 | 7 / 29 (col0 = prefix only, 1 BD; **col1 absent**) |
| epoch 1 | enable: 2 / 8 | enable: 2 / 2 (multicast) | **col0 + col1 residual: 2 / 12** |
| epoch 2 | — | — | enable: 1 / 1 (one multicast from col0) |
| last epoch (teardown, after the data) | 8 / 36 | 8 / 36 (identical to off) | 8 / 40 |
| BDs total / chains / syncs | 80 / 18 / 26 | 76 / 18 / 26 | 82 / 18 / 26 |
| host ops (TXN) | 302 | 294 | 306 |
| payload words (packets) | 9616 (2176) | 4420 (1180) | 3554 (1014) |
| header words (2 per packet) | 4352 = 45% | 2360 = 53% | 2028 = 57% |
| busiest shim, all epochs | col1 4145 | col1 1547 | col0 1379 |
| sum over epochs of the busiest-shim words | 4145 | 1547 | 1379 |

Host ops for off, from the lowered `npu_seq`:
- 104 blockwrite + 104 address_patch, one pair per BD;
- 26 maskwrite32 and 42 write32 (queue pushes);
- 26 sync.

Issue order in every epoch is chain-by-chain: `B*n M Q` per chain, then all syncs. Col 0 and col 1 are pushed first
in off and column, and the col 0 prefix is pushed first in span.

Data path, unchanged in every arm:
- 8 MM2S tasks on channel 1 and 8 on channel 0;
- 8 S2MM tasks, each issuing a token;
- 8 awaits.

The `load_pdi @ctrl_pkt_overlay_copy` at the head of each entry emits no host op: the op counts above add up
without it.

Column 0 chain contents (column 1 is analogous):

| | chain contents |
|---|---|
| off | sh 45, mt 105, then r2..r5 at 911/905/887/881 words, one BD per tile |
| column | sh 45, mt 105, **m23 863**, then per-core residuals r2..r5 at 48/42/24/18 words |
| span | the prefix goes first on its own: m23 863 words in epoch 0. Col 0 and col 1 each get a separate 6-BD chain in epoch 1 (sh, mt, r2-r5 residuals; 294 and 288 words). |

### 1b. Elementwise (op13_ElementwiseAdd_13, 8 cores)

It has the same structure as the GEMV:

| | off | column | span |
|---|---|---|---|
| epochs | 3 | 3 | 4 |
| BDs | 80 | 76 | 82 |
| host ops | 302 | 294 | 306 |
| words | 6816 | 3792 | 3288 |
| busiest shim | 2697 | 1185 | 1017 |

The prefix is 501 words, and the residuals are the same 48/42/24/18 words as the GEMV.

### 1c. Whole token (322 configurations, runlist order as emitted)

| | off | column | span |
|---|---|---|---|
| drained epochs | 934 | 934 | **1127 (+193)** |
| chains | 4668 | 4668 | 4668 |
| BDs | 16881 | 16109 (−772) | 17203 (+322 vs off, **+1094 vs column**) |
| host ops (TXN) | 76857 | 75313 (−1544) | 77501 (+644 vs off, **+2188 vs column**) |
| payload | 6503.7 KB | 3585.6 KB | 3099.2 KB (matches the brief) |
| sum over epochs of the busiest-shim words | 786271 | 412747 | 384355 |
| config / enable / teardown BDs | 8079 / 1690 / 7112 | 8465 / 532 / 7112 | 9012 / 339 / 7852 |
| BDs in cols 0-1 / cols 2-7 | 7259 / 9622 | 6487 / 9622 | 6101 / **11102** |

Where the counts come from:
- The +193 epochs are exactly the 193 eight-core configurations per token, one extra drain each. The classes are
  op1, 2, 7, 8, 11, 12, 14, 15, 16 and 17 at 16 each, op13 at 32 and op18 at 1.
- The 8-core classes emit 80/76/82 BDs (SiLU: 54/50/52). All 1-2-core classes are byte-identical across modes:
  RMSNorm's two cores run different kernels, so they share no prefix.
- The cross-column prefix equals the per-column prefix for **every** llama 8-core class. For example, op1 has
  866+866 words under column and 866 under span.

Serial schedule: the decode union, gemv_ffn_rms, one configuration.
- Transfers, each one memcpy and one sync: off 151, column 84, span 86.
- The shim-parallel builds of the same class have 88, 84 and 86 BDs.

## 2. Operations multicast adds or keeps, and what forces each

Forced (I found nothing avoidable in these):
1. **One BD per destination tile *and* per routing id.** A control BD is one TLAST-delimited packet, routed by
   its first header (`AIECtrlPacketToDma.cpp:412-431`, and the merge key including `mcastId` at `:480-507`).
   Multicast adds exactly one prefix BD per group: +1 per column under column, +1 per group under span.
2. **The residual is per-tile content.** The prefix is exactly the maximal common positional prefix: 165 packets
   and 863 words on every col-0 and col-1 core for op1.
   - The prefix is program memory, DMA BDs, core control and locks (`content.py`).
   - The residuals are stream-switch writes only (0x3F0xx).
   - Only 1-2 residual packets (3-6 words) per tile are common to all members out of order. Hoisting them would
     save at most 6 words per tile. No real "residual content that could be in the prefix."
3. **Split or short packets.** A packet carries at most 4 data words: beats is a 2-bit field, and each packet has a
   stream header plus a control header (`AIETargetNPU.cpp:529-602`).
   - Single-word packets are 57% of all packets. They are scattered register writes: greedily merging
     consecutive-address writes saves 0.1-0.3% of words (`merge.py`).
   - Header overhead is therefore a hardware limit, not an emission artifact.
4. **Enable (column).** The enable packets are common, so they become one multicast BD per column. This is
   forced by the dedup and is cheaper than off's 4 BDs.

Not forced, or only forced by a conservative rule. These are the findings:

5. **The extra span epoch (+193 drains per token).** `emitPhase` delivers every prefix batch, drains it, and only
   then pushes the rest chains whose source column holds a tile of the prefix tree (`AIECtrlPacketToDma.cpp:704-733`).
   Both col 0 (the source) and col 1 (the members) fall under that rule. The effect:
   - the col 1 shim is idle in epoch 0;
   - the col 0 and col 1 shim, memtile and residual BDs are issued only after a drain.

   What the artifacts show about whether each column must wait:
   - **Col 0: not forced.** Its residual rides the same shim channel as the prefix. Chaining it after the prefix
     BD, as column mode does, orders it by stream order with no drain. The residual also writes only col-0 switches
     that the prefix worm has already passed.
   - **Col 1: not forced by content.** The residual addresses are disjoint from the prefix's: 0 of the residual
     addresses appear in the prefix, on every member.
   - **Col 1: deadlock-safety is unproven either way.** I merged span's epochs 0 and 1 offline and ran
     `wormhole.cycles`. It reports cycles closed by the prefix worm at (1,3), (1,4) and (1,5) arbiter 5, for op1,
     op13 and op15. That check ignores acquisition order: its own header says worms sharing two arbiters in the same
     order are reported too. Both worms climb the col-1 spine in the same direction, so this is probably
     order-consistent. The rule's other concern is untested: col-1 residual switch writes landing on switches that
     the prefix is still traversing. The artifacts cannot answer it without decoding which ports the residual writes.
6. **Span perturbs the routing of the whole array.**
   - op1_GEMV switchboxes that differ from off: span 43 of 48, column 13 of 48. The connect count stays at 180 in
     all three.
   - Result: +1480 BDs per token in cols 2-7 (9622 → 11102) and +26.8 k words, with teardown BDs up 7112 → 7852.
   - The data routes are circuit `aie.connect`s, so data bandwidth is unaffected. The cost is control BDs and host ops.
   - Nothing in the hardware requires this: it is a pathfinder side effect of adding the cross-column spare flow.
7. **Span can lose the within-column dedup.** The span group is flat: one positional prefix across all members.
   - It is not stacked with a per-column prefix. Where the columns diverge early, span sends almost nothing once.
   - Example, union gemv_kv: the prefix is 15 words, and span sends 11905 words against column's 5017 and off's 12031.
   - This does not occur on llama, where the prefix is always common across both columns. It is a latent defect:
     span is not guaranteed to be at most column.
8. **Kept from off and not forced by multicast, but worth naming:**
   - **(a) The enable epoch.** One full drain per configuration that has cores: 290 per token, in every mode.
     `AIECtrlPacketToDma.cpp:735-748` calls it the one load-bearing barrier. Cross-column tiles are configured before
     any host data is pushed, because data follows the drain. So appending each column's enable to its own config
     chain removes 290 drains per token, if every core's first action waits on host-fed data. That is a per-design
     proof, not a hardware rule.
   - **(b) Serial off skips the tile sort.** `aie-sort-control-packets-by-tile` runs only when
     `parallelShims || multicast` (`IRTransforms.h:1163-1170, 1203`). So serial off emits 151 transfers per union
     GEMV configuration against 88 per-tile groups.
     - Of the 67 syncs column removes in serial mode, about 63 come from the sort alone.
     - Any serial off-vs-multicast contrast (rung 17 serial, union ps0) is confounded by that sort.
   - **(c) A maskwrite on every token-issuing push.** Each one rewrites the same controller-id field
     (`AIEDmaToNpu.cpp:163-207`), with the value `15<<8` every time. That is 26 host ops per 8-core configuration and
     about 5.9 k per token, identical in every mode.
   - **(d) One sync per chain.** Each chain gets its own `npu.sync` with `col_num=1`. A single multi-column sync per
     epoch may be possible; not checked.
   - **(e) Self-clear teardown.** 63% of teardown words (134625 of 212193 per token) clear registers that the next
     configuration rewrites at the same tile and address.
     - It is mandatory for entry independence (`aiecc.cpp:1391-1394`).
     - Removing it is workload-dependent, because it depends on runlist order, so it is outside a generic multicast
       fix.
9. **Not duplicated anywhere.**
   - Chains per token are identical across modes (4668).
   - Data awaits are identical.
   - Teardown is emitted once, and under column it is byte-identical to off.
   - No prefix is sent twice under span. Column sends one copy per column, in parallel on separate shims.

## 3. Why span is slower than column and off on llama

Mechanism, per 8-core configuration (193 per token):
- **Span's byte saving is almost entirely off the critical path.**
  - What span removes is column's second copy of the prefix: 863 words on col 1. That copy streamed at the same
    time as col 0's copy, on a separate shim.
  - The busiest-shim words fall only from 1547 to 1172 per 8-core configuration, summed over epochs: 386 k to
    384 k per token, against column.
- **Span adds one drained epoch.** The col-0 and col-1 residual chains are held until the prefix drains (§2.5).
- **Span adds about 6 BDs per configuration through routing churn (§2.6).** That is +2188 host ops per token
  against column.

Quantitative consistency, a two-parameter linear fit to the brief's llama contrasts:
- Features, from §1c:
  - column − off: 0 drains, −1544 ops, and −373 k critical words;
  - span − off: +193 drains, +644 ops, and −402 k critical words.
- If the critical-path words cost about 0 here (see below), then column's measured 0.11 ms gives h ≈ 70 ns per host
  op. The brief's 95% interval is [−0.06, +0.23] ms, so h lies within −40..150 ns.
- span − off at +0.66 ms then gives d ≈ (0.66 − 0.045) / 193 ≈ **3.2 µs per extra drain**.
- span − column gives (0.77 − 0.15) / 193 ≈ 3.2 µs, the same value.
- Rung 17's "a drain ≈ 4 µs" is the same order, though that contrast is confounded, as its README notes.

Why the words cost about 0 on llama: the busiest chain is pushed early in its epoch.
- off/column op1 epoch 0: col 1 is pushed at op 28/32 of 88/92, with 60 ops still to issue.
- If an op is about 70 ns, the remaining issue takes about 4 µs, which covers the 3830 (off) or 1241 (column)
  words of streaming at roughly 1 word/ns or faster.
- That explains why column's 3.4 KB per configuration of busiest-shim saving buys only about 0.3 µs per configuration.

Ranked hypotheses, each with the cheapest discriminating experiment:

| # | hypothesis | evidence | cheapest discriminator |
|---|---|---|---|
| H1 | Span's llama penalty is the extra drain: +193 per token at about 3 µs | Exact count (§1c). Both contrasts give the same d. | Offline, then device: in the column build, split one epoch at a zero-traffic point (inside the enable epoch), holding bytes, BDs and chains. A paired A/B measures d directly. Then a span variant with col 0's residual chained behind its prefix and col 1 pushed in epoch 0, once an order-aware wormhole check clears it. |
| H2 | Words on early-pushed chains are hidden under host issue, so byte savings barely register | The early issue order is read from the IR. The small column-off gain fits it. | Permute chain issue order (heaviest chain last) in column, holding everything else. If the words are hidden, the pair's difference grows by roughly the chain's streaming time. This also gives the word rate. |
| H3 | Span's routing churn adds about 0.15 ms per token (2188 ops) | +1480 BDs in cols 2-7; 43 of 48 switchboxes rerouted | Offline `router_diff.py`/BD count on a span build with data routes pinned to off's. On device, A/B against span. |
| H4 | The span data path is slower | Lowest rank: data rides circuit connects, and the connect count is equal (180) | Time the data-only entries (`--data-only-entries` `_data`) paired across modes. |
| H5 | Host-op cost h is really about 70 ns | Only inferred: the column-off interval is wide | Insert k redundant host ops, e.g. duplicate maskwrites, at fixed traffic; paired A/B. |

Serial versus shim-parallel off: no mechanism is needed. The llama arms are the same binary (§0). For a genuine
serial contrast, use union ps0 against ps1, and note the tile-sort confound (§2.8b).

## 4. Bottom line

For llama, column's total overhead relative to off is fully forced, and close to minimal:
- one prefix BD per column;
- one enable multicast per column;
- residuals that are genuinely per-tile.

Its gain is small because the removed words were largely hidden under host command issue.

Span carries three avoidable costs:
- **1 unforced drain per 8-core configuration.** Col 0's split is certainly avoidable. Col 1's wait is avoidable
  if an order-aware wormhole check clears it.
- **Routing churn** of about +1.1 k BDs per token against column.
- **A flat grouping** that can erase column's within-column dedup (union gemv_kv).

Even with all three removed, span's ceiling over column on llama is about 375 words per 8-core configuration,
under 0.1 ms per token by the fit above. The largest avoidable drains are not multicast's:
- the enable epoch, kept in every mode: 290 per token, about 0.9 ms at d ≈ 3.2 µs;
- in serial mode, the missing tile sort for off.
