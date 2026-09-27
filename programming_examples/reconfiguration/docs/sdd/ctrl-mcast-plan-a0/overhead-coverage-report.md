# Overhead coverage audit: in-band reconfiguration delivery

Independent audit, 2026-09-25. Offline only: no device, no build, no edits, no subagents. The parsers are in
`$TMPDIR/audit/cov/` (`txn.py` decodes the TXN control code; `state.py`, `same.py`, `dead.py`, `pm.py`,
`lockcol.py` and `pmz.py` simulate per-tile register state over the payload). They reuse the prior audit's
`$TMPDIR/audit/mcast/parse.py`. Unless stated otherwise, counts are per llama token (322 config entries plus
`main:init`) on the shim-parallel off build `tmp/llama_run/build_elf/ctrlpkt_parallel/`, taken in runlist order
from `ctrl_pkt_overlay_config.json`. For state checks the token is run twice and the second pass is measured
(steady state).

Verdict up front: **the list is not complete.** I found one generic, concrete miss that costs more host ops than
multicast saves (N1), two large payload redundancies across time (N3, N4), one per-token host-side waste (N6),
and one unexplained per-token re-init (N5). There are also four corrections to listed items.

## (a) The walk

| stage | what I checked (evidence) | finding |
|---|---|---|
| Host API and runtime | `amd-iron-ctrlpkt/iron/common/sequence.py:856-962`: the runlist and runs are built once, and the 4 args are bound once (`:912-933`). The timed region is only `_run` = `execute()+wait()` (`:610-615`, `:960-962`). Per token: `input_buffer.to("npu")` and output sync, forced. `params.write/sync` in `llama_npu.py:1218-1221` runs before the timed call. | **N6**: `_BroadcastParameterScratchpad` syncs 322 scratchpad BOs per token, but only 32 entries carry CREATE_SCRATCHPAD (48 UPDATE_REG). **N5**: `main:init` runs every token (`sequence.py:924-929`). No per-token rebinding and no host waits between entries (one runlist). |
| Driver / firmware dispatch | amdxdna `aie2_message.c:980-1035`: runlist → ERT_CMD_CHAIN. The cmd buffer is 4 KB (`aie2_msg_priv.h:364`) and an ELF slot is ~56 B, so there are ≥5 chains per token. At most 4 are in flight (`aie2_pci.h:134` HWCTX_MAX_CMDS=4). | That is 323 commands per token, not 322 (item 15). Queue depth 4 should keep firmware fed across chain boundaries. A gap there is unverified. |
| Command-processor stream | Every entry TXN decoded (`txn.py`). Per token: BW 24556, DDR_PATCH 24556, MASKWRITE 7637, WRITE32 12391, TCT sync 7637, LOADPDI 1 (init only), CREATE_SCRATCHPAD 32, UPDATE_REG 48; 76858 ops. `.ctrltext.1` in `fused_op.elf` is byte-identical to `npu_insts_full_elf_main_op0_RMSNorm_0.bin`, including its 0x81 DDR_PATCH ops. `.rela.dyn` holds 0x4809c/12 = 24583 ELF relocations. The encoding has MERGE_SYNC (0x84) and CONFIG_SHIMDMA_BD / _DMABUF_BD (14/15) opcodes (`include/aie/Runtime/TxnEncoding.h:37-60`). All 7637 syncs have ncol=1. | Corrections to items 4, 6 and 7 (below). **N1** shows up here as 967 whole single-word chains. |
| Shim DMA | One control trunk channel per column (`AIECtrlPacketToDma.cpp:112-128, 569-584`). The overlay maps rows to both MM2S channels (`AIEGenerateColumnControlOverlay.cpp:44-86`), but delivery uses one per column. Burst length 0 means the max encoding (`AIECtrlPacketToDma.cpp:344` → `AIEDialect.cpp:120-123`), so no burst waste. One push and one token per chain; queue depth is not binding (one push per channel per epoch). | **N7**: the second MM2S channel of each shim is idle for control during config epochs (unverified gain). **N8**: DMA-side per-BD startup cost (unmeasured; extends item 7). |
| Stream network | Control packets are opcode 0 (write, no response) and stream_id 0: 391644 of 391644 in `ctrlpkt_expanded_seq_main_op1_GEMV_1.mlir`. The header layout is `AIETargetNPU.cpp:529-602`; the 4-data-word limit is the 2-bit beats field. | No response traffic, no read-backs. Items 12 and 13 are confirmed as HW limits. Arbitration and multicast forks are covered by items 2, 8 and 10. |
| Tile-side application | Per-core config for op1 col 1 r3: core_control 0 → DMA channel reset assert/deassert on 4 channels → core reset toggle → BDs → queue → enable (`ctl.py`). All 16 locks are zeroed, then the used locks are set. Llama configs write no DM words and no event/trace registers. PM is 563892 of 810568 config+enable data words (70%). | **N2** (superseded writes inside a config), **N3** (state already resident), **N4** (PM re-streaming). |
| Teardown | Teardown = switch-port disables plus memtile DMA channel reset (0x3 then 0x1); core DMAs are not reset there. Its shim, memtile and core tiles are all switch writes (`ctl.py`). 44902 of 71099 teardown data words hit an address the next config rewrites. | Item 14 confirmed (63%, data-word basis). Correction to item 5 (tokens). |
| Between configurations | Only `init` holds a LOAD_PDI; the per-entry `load_pdi @ctrl_pkt_overlay_copy` emits nothing (the whole-module `npu_seq_*` files hold 1 load_pdi each, the init's). Order per entry: config drain → enable drain → data awaits → teardown drain → next entry. State simulated across entries (`state.py`). | **N3/N4** (repeated identical state across consecutive and non-adjacent configs); **N5** (per-token overlay re-init). |

## (b) New overheads not in the list

**N1. The overlay's shim-mux bit is re-emitted by every configuration, in every column. Generic.**
- Every config device carries the overlay's `aie.shim_mux { aie.connect<DMA : 0, North : 3> }`
  (`input_physical.mlir:989-991`). It has no `is_ctrl_pkt_overlay` attribute.
- `AIERT.cpp:877-895` emits shim-mux connects with no `skipCtrlPktOverlay` check. The switchbox paths do check
  (`:781`, `:793`, `:851`).
- Result: Mux_Config (shim 0x1F000) = 0x400 is written 2576 = 322 × 8 times per token, and teardown never
  clears it.
  - In **967 chains per token** that write is the chain's only content, in columns the config does not otherwise
    touch (e.g. op0_RMSNorm cols 1-7). Each such chain costs BW + PATCH + MASKWRITE + push + sync.
  - Total: **4835 TXN ops per token = 6.3% of 76858**, or 3.1× column multicast's whole saving (1544 ops).
  - At the prior audit's inferred h ≈ 70 ns (wide interval) that is about 0.34 ms per token.
- In the other 1609 cases, the same config overwrites the 0x400 with 0x4400 (the data mux bit, below).
- Who pays: every mode (off, column, span, serial). No epochs are removed, because col 0 still has a chain in
  those epochs.
- Fix: skip overlay-owned mux bits under `skipCtrlPktOverlay`, as the switchbox code already does.

**N2. Superseded writes inside one configuration. Generic, small.**
- 28694 data words per token are rewritten later in the same config (`dead.py`).
- Pulses that must stay: core_control and DMA channel reset toggles, 16.6k words.
- Dead values:
  - core lock zero-then-init double writes: about 9.7k words (locks 0x1F000-0x1F050);
  - libxaie read-modify-writes emitted as full writes: shim Mux 0x400 → 0x4400 (1609) and Demux 0x10 → 0x50 (788).
- Nearly all of these are 1-word packets (3 payload words each). About 12.1k removable words, roughly 36k payload
  words, **about 2.2% of off's 1.665M-word payload**. Less under multicast, where they sit in the prefix.

**N3. Configuration writes values already resident from earlier entries. Order-dependent.**
- 204272 of 810568 config+enable data words (25.2%) equal the tile's current value (`state.py`).
- Excluding hardware-mutated locks and action registers, the state-only share is **about 165k words per token
  (~20%)**:
  - PM 79.7k;
  - core DMA BDs 41.8k (81% of BD words);
  - memtile BDs 37.9k (87%);
  - switches 4.7k;
  - Mux 1k.
- Teardown resets channels but not BDs or PM (`AIEExpandLoadPdi.cpp:264-313`), so these values survive.
- This is the converse of item 14 (teardown clears state the next config writes). Removal needs the runlist
  order, like item 14. Under multicast, a word can be dropped from the prefix only if every member already holds it.

**N4. Program memory re-streams kernels already sent earlier in the token. Design-dependent (PM capacity) plus
toolchain.**
- 528308 of 563892 PM words per token (94%) belong to a class already streamed earlier in the same token. The 16
  layers repeat the same 18 classes.
- PM is 70% of config data words. In 4-word packets that is roughly half of off's payload.
- Per-core union of distinct kernels (`pm.py`): **15.7 KB on 6 of 8 cores**, against 16 KB of PM
  (`AIETargetModel.h:743`). (0,3) needs 18.2 KB and (0,2) 26.5 KB.
- Keeping kernels resident would need per-kernel PM base relocation at link time, plus dedupe of shared startup
  code. This is the largest byte redundancy left after multicast. Like multicast, its time value on llama is
  bounded by how much streaming is hidden under issue (prior audit H2).

**N5. `main:init` is re-dispatched every token. Unverified.**
- It is one extra command plus a firmware LOADPDI of the 4144 B overlay PDI (`npu_insts_full_elf_main_init.bin`:
  one op, opcode 8, id 21).
- The stated reason is that "the per-config self-clear teardown consumes the overlay over the pass"
  (`sequence.py:924-929`, marked verified). No code path I read clears overlay state: the switch teardown excludes
  overlay ports (`AIEExpandLoadPdi.cpp:274-296`), and the DMA reset skips the shim.
- `AIEExpandLoadPdi.cpp:155-158` also says the firmware caches a repeated load of the same PDI as a no-op, yet
  token N reloads the same PDI 21 as token N−1.
- The root cause is unknown. The cost is small (1 of 323 commands) but it hides a state leak that also bears on
  entry independence (item 17).

**N6. The host syncs 322 parameter scratchpads per token; 32 are read. Generic, host-side.**
- `_BroadcastParameterScratchpad` (`sequence.py:814-853`) calls `bo.sync(TO_DEVICE)` on every entry's
  scratchpad. Only 32 entries emit CREATE_SCRATCHPAD.
- The call sits outside the timed `_run`, so the 106.5 ms is not inflated. It adds 290 needless BO syncs to
  wall-clock token latency.

**N7. One control trunk channel per column. Unverified, HW-dependent.**
- During config epochs the data path is idle, yet each column's tiles are serialized on one MM2S stream (busiest
  shim: 4145 words for off op1).
- Splitting a column across both MM2S channels and two north ports would halve the busiest-shim streaming, if the
  trunk link rather than the tile control ports is the bottleneck.
- On llama, streaming is mostly hidden (prior audit), so this matters mainly where words are exposed (serial, big
  PM configs).

**N8. Per-BD DMA startup cost. Unmeasured; extends item 7.**
- Each of the 16881 control BDs per token pays BD load plus DDR first-read latency, serially within its chain.
- Many BDs are tiny: residuals of 18-48 words, enables of 3 words.
- So BD count costs on the DMA side as well as in host ops.

Out of scope, noted: the data path's own 7675 BD + patch pairs and data queue pushes per token. These are data
path, identical across modes, and not delivery overhead.

## (c) Corrections to listed items

- **(4) One sync per chain.**
  - The 26 syncs per 8-core config include the 8 data S2MM awaits (18 control + 8 data). Per token there are 7637
    syncs: 4668 control and 2969 data.
  - Feasibility evidence: every TCT op already has ncol/nrow fields (all = 1 here), and a MERGE_SYNC opcode (0x84)
    exists in the encoding. Semantics are still unverified.
- **(5) Teardown drain, and (1) the col-0 drain.**
  - Dropping an await is not enough. The push still issues a task-complete token.
  - The TCT sync matches only (col, row, dir, channel) (`TxnEncoding.h:152-163`), so a stale teardown token would
    satisfy the next entry's first sync on that channel early.
  - Removing a drain therefore also requires `issue_token=false` on that push, which also drops its maskwrite.
  - Per-column ordering against the next entry holds, because both ride the same trunk channel.
- **(6) The repeated maskwrite.**
  - Count: 7637 per token across all token pushes, control and data (not 5.9k).
  - It is state: exactly **16 distinct (register, value) pairs** over the token (one per shim channel ctrl
    register, value 0xF00, mask 0x1F00). All but 16 could be issued once, in init.
  - It is a read-modify-write (TXN op 3 with a mask), so each may cost more than a write32.
- **(7) Blockwrite + address_patch per BD.**
  - The patch is not forced by one-BD-per-packet-id. It is forced by BO addresses, which are fixed for the
    runlist's lifetime.
  - The ELF already carries 24583 relocations that XRT applies at bind, and the runtime DDR_PATCH op is still
    executed per BD per token. Whether it is redundant with the relocation is unverified.
  - The CONFIG_SHIMDMA_BD opcodes (14/15) may fuse the BD write with the patch.
  - See also N8.
- **(14) Teardown clears the next config rewrites.** Confirmed: 63.2% of teardown data words.
- **(15) Per-configuration dispatch floor.** 323 commands per token (init included), packed into ≥5 driver
  chains, at most 4 in flight.
- Not re-derived (accepted from the prior audit's counts): items 1-3 (193, 290), 8 (+322 BDs vs off, consistent
  with the BW counts 24556/23784/24878), 9 (`IRTransforms.h:1163-1210` confirms the sort gating), 10-13, 16 and 17.

## (d) Verdict

Coverage was good on waits, payload duplication across tiles and structure. It missed three things:
- **redundancy across time** (N3, N4: resident state and PM re-streaming);
- **a generic emission bug** that duplicates overlay state into every config (N1: 6.3% of host ops, more than
  multicast saves);
- **host-side and per-token items** (N5, N6).

Priority for action:
1. N1: generic, trivial, device-testable as a paired A/B.
2. The item 5/1 token caveat, before any drain-removal experiment.
3. N6.
4. N3/N4, which need runlist-order or PM-layout design work.

N7 and N8 need a per-word vs per-BD discriminator on device before they can be sized.
