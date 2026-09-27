# Brief: independent coverage audit — every removable overhead in in-band reconfiguration delivery

Goal: make sure the inventory below is COMPLETE. Find overheads it misses, anywhere on the path from the host's
dispatch call to the configured array running the next configuration's data path. "The list is complete" is an
acceptable answer if you walked every stage and found nothing — but show the walk. Also flag any listed item you
believe is wrong (mis-sized, mis-classified, actually forced, or actually not removable).

## Substrate (facts)
- AMD NPU2 (AIE2P, 8 columns; row 0 shim DMA tiles, row 1 memtiles, rows 2-5 cores). A resident overlay is loaded
  once; each configuration is one runtime-sequence entry of a multi-entry ELF, dispatched by the host (XRT kernel run,
  or a runlist of entries for llama). The NPU's command processor executes the entry's instruction stream (TXN ops):
  per BD a blockwrite + address_patch, a queue push (write32) per chain, a maskwrite32 per token-issuing push, a sync
  per awaited chain. Shim DMAs stream control packets (register writes, <=4 data words + 2 header words per packet)
  on the packet-switched stream network to tiles; then the data path runs (data DMAs + compute); then a self-clear
  teardown (control packets) resets state for the next entry.
- An epoch = transfers in flight together between two waits; a drain = the sync(s) ending it. Shim-parallel delivery:
  per llama GEMV config 3 epochs (config, enable, teardown); serial: one epoch per transfer.
- Source: /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie (lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp,
  AIECtrlPacketDedupMulticast.cpp, AIEGenerateColumnControlOverlay.cpp, AIEExpandLoadPdi.cpp (self-clear),
  lib/Targets/AIETargetNPU.cpp, AIEDmaToNpu.cpp, tools/aiecc/aiecc.cpp + IRTransforms.h, python/utils/hostruntime/
  (XRT dispatch paths), programming_examples/reconfiguration/common/harness.h (host timing)); amd-iron's llama path
  /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt/iron/common/sequence.py (SequenceUnionRunlistCallable).
- Built artifacts with intermediates (read-only): llama /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/llama_run/build_elf/<arm>/fused_op_fused.mlir.d/
  (arms ctrlpkt, ctrlpkt_parallel, ctrlpkt_parallel_column, ctrlpkt_parallel_span, ...; ctrlpkt_to_dma.mlir,
  npu_*.mlir, npu_insts_*.bin, *.ctrlpkt.bin, ctrl_pkt_overlay_config.json); rung 18 builds
  programming_examples/reconfiguration/18-reconfig-scaling/pr_{off,column,span}_ps{0,1}/.
- Prior audit (its findings are the basis of the list; check them, don't assume them):
  /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/.superpowers/sdd/ctrl-mcast-plan-a0/audit-mcast-overhead-report.md
- Measured: rung 18 8x4 pure reconfiguration us: serial off 832, column 395, span 324; shim-parallel off 115.4,
  column 113.4, span 104.7. Llama 322 configs/token: shim-parallel 106.5 ms, column 106.3, span 107.1, serial 334.8,
  shipped blockwrites 124.6. The per-dispatch floor and per-op / per-drain unit costs are NOT measured.

## The inventory to check (per 8-core llama GEMV config, shim-parallel off unless stated)
Waits: (1) span col-0 drain (193/token, same shim, stream order suffices); (2) span col-1 drain (needs order-aware
deadlock check); (3) enable-epoch drain (every mode, 290/token; design-dependent: every core's first action must wait
on host data); (4) one sync per chain vs one multi-column sync per epoch (26 syncs/config; HW support unverified);
(5) teardown epoch's drain at the end of each entry (unverified whether the next dispatch orders it anyway).
Issued ops: (6) repeated maskwrite32 (26/config, same controller-id value; verify it is state not an action);
(7) blockwrite + address_patch per BD (104+104/config; mostly forced by one-BD-per-packet-id; idea: resident control
BDs, bounded by shim BD slots); (8) span rerouting (+1480 BDs/token); (9) serial off skips the tile sort (287 vs 128
transfers per rung 18 config).
Payload: (10) duplicated content across tiles (done: multicast, -42..65% words); (11) span flat grouping loses
within-column dedup (two-level prefix fix); (12) packet headers 45-57% of words (HW limit); (13) consecutive-address
write merging 0.1-0.3% (negligible); (14) teardown clears the next config rewrites (63% of teardown words;
runlist-order-dependent).
Structural: (15) per-configuration dispatch floor (one runtime-sequence entry per config; unmeasured); (16) issue +
drains on the critical path between computes (a lock-sequenced on-device pipeline would hide them); (17) the
self-clear teardown itself (entry independence; a design choice).

## Stages to walk (at minimum)
host API + runtime (argument binding, buffer syncs, runlist construction/submission, per-entry overhead), driver/
firmware dispatch, command-processor instruction stream (every TXN op kind, redundancy, ordering), shim DMA (BD
setup, chaining, queue depth, channel use, task-complete tokens), stream network (routing, arbitration, multicast
forks, packet format), tile-side config application (core/memory/switch/lock registers, enables), teardown, and
anything between two consecutive configurations (incl. inter-entry gaps, repeated overlay/load_pdi preambles,
repeated identical writes across consecutive configs, host-side waits between runlist entries).

## Output
Write /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/.superpowers/sdd/ctrl-mcast-plan-a0/overhead-coverage-report.md:
(a) the walk: each stage, what you checked (file:line or artifact + count), overheads found; (b) NEW overheads not in
the list, each with evidence, size estimate, who pays, removability class (generic / design-dependent /
order-dependent / HW-limited / unverified); (c) corrections to listed items; (d) your verdict on coverage.
Read-only. No device runs, no builds, no edits, no subagents. Reply in at most 20 lines.
