# Brief: independent audit — does control-packet multicast delivery carry avoidable overhead?

You are auditing a toolchain feature with a clean slate. You get the substrate and the measurements; you do NOT get
anyone's explanation of them. Form your own. A "nothing avoidable found" verdict is an acceptable result if the
evidence supports it — but only after you have enumerated every emitted operation and tied each to a requirement.

## Hardware (AMD NPU2 "Strix Halo", AIE2P, device npu2)
- 8 columns. Row 0 = shim (NoC/DMA) tiles, row 1 = memtiles, rows 2-5 = compute cores.
- Stream switches route packets by a 5-bit packet id; each slave port has at most 4 packet rules (a rule = id + mask
  -> master set); each master arbiter has a limited set of msels. Packet routing is wormhole: a packet holds its path
  until TLAST.
- Configuration can be written in-band as *control packets* on the stream network: a control packet addresses one
  tile's registers; the switch routes a TLAST-delimited stream packet by the FIRST header after the preceding TLAST.
  Hence a shim control BD must be exactly one packet-id run (documented in lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp).
- The host command processor executes the runtime sequence: per shim DMA chain it issues a blockwrite of the BDs plus
  one address patch per BD, then a queue push; chains are awaited by sync / dma_await_task. Chains on different shims
  can be in flight together; the command processor issues them one at a time.

## The mechanism (mlir-aie branch ctrl-pkt-reconf-bcast-0, repo /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie)
- `aiecc --reconfig-method=ctrlpkt`: a resident overlay is loaded once (`main:init`); each configuration is a
  runtime-sequence entry that ships that configuration's register delta as control packets from shim DMAs, then runs
  the data path, then a self-clear teardown (also control packets).
- `--ctrlpkt-parallel-shims`: each column's control is issued from that column's own shim, columns in parallel
  (without it: one serial path).
- `--ctrlpkt-multicast=off|column|span`: off = one control stream per tile. column = within each column, the maximal
  common positional prefix of the tiles' streams is sent once as a multicast on a spare packet id; each tile keeps a
  per-tile residual. span = the common prefix across columns is multicast from one source shim; residuals stay per
  column.
- Key sources: lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp, AIECtrlPacketDedupMulticast.cpp,
  AIEGenerateColumnControlOverlay.cpp, lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp (+ AIEPathFinder.cpp),
  tools/aiecc/aiecc.cpp. Offline analysis tools: programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/
  (sbx_model.py: control transfers per entry, grouped into epochs; deliver.py, wormhole.py, reach.py, net_stats.py;
  a payload/ subdir). Design records: programming_examples/reconfiguration/docs/*.md and rung READMEs 17-20 —
  read them for WHAT was built and HOW it is emitted; treat any explanation of latency in them as unverified.

## Artifacts to inspect (all built, offline)
- Llama 3.2 1B decode, 322 configurations per token, one fused runtime sequence per configuration, built with
  intermediates (`ctrlpkt_to_dma.mlir`, `npu_*.mlir`, `input_physical.mlir`, `full_elf_main_<entry>.ctrlpkt.bin`,
  `ctrl_pkt_overlay_config.json`) under
  /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/llama_run/build_elf/<arm>/fused_op_fused.mlir.d/ for arms
  ctrlpkt, ctrlpkt_parallel, ctrlpkt_column, ctrlpkt_parallel_column, ctrlpkt_span, ctrlpkt_parallel_span.
- Decode's 12 designs as one union overlay per mode: programming_examples/reconfiguration/20-decode-union/u_{off,column,span}_ps{0,1}/union.prj.

## Measured facts (device, default power mode, correctness-gated, interleaved arms)
- Llama 322 configs/token, median per-token decode dispatch (13 reps, interim): ctrlpkt serial 106.5 ms;
  ctrlpkt_parallel 106.4; ctrlpkt_parallel_column 106.3 (vs parallel: +0.11 ms [-0.06, +0.23]);
  ctrlpkt_parallel_span 107.1 (-0.66 ms [-0.85, -0.58], slower in 13/13 reps); ctrlpkt_column (serial) 106.3
  (+0.23 ms vs serial off); ctrlpkt_span (serial) 107.1; shipped blockwrites 124.7. Every arm's logits are
  bit-identical.
- Control payload per token: off 6503 KB, column 3585 KB, span 3099 KB.
- Decode union, per single configuration dispatch (221 paired invocations), column vs off saving: 0.1-7 us per
  configuration class while column removes 2-19 KB of busiest-shim bytes per configuration; epochs 3 -> 3 and
  BDs 88 -> 84 for the GEMV classes. Earlier, on an 8-column matmul (rung 17), off - column was 18.5 us per
  reconfiguration for ~117 KB removed.

## Your job
1. For one representative llama configuration class (a GEMV and an elementwise op) and for the whole token, enumerate
   what each arm emits per configuration: epochs and their drains/awaits, chains, BDs, syncs/tokens, packets, packet
   headers, words on each shim, and their issue order — off vs column vs span, serial vs parallel. Use the artifacts;
   verify any number you use by reading the emitted IR, not a tool's summary alone.
2. For every operation multicast ADDS or KEEPS relative to off, state which requirement forces it (cite the HW
   constraint, the source line, or the documented invariant). Flag anything not forced: redundant drains/syncs,
   extra chains or BDs, split packets, re-sent headers, serialization that the hardware does not require, prefix
   content that is not actually common, residual content that could be in the prefix, setup/teardown emitted twice, etc.
3. Explain, mechanistically and with evidence from the artifacts, why span is slower than column and off on llama
   despite fewer bytes, and why serial and shim-parallel off are indistinguishable at 322 configurations.
4. Rank your hypotheses by evidence; for each, name the cheapest discriminating experiment (offline or on device) —
   do NOT run device experiments and do not build or modify the toolchain. Offline reading, parsing and aie-opt on
   copies in $TMPDIR are fine.
- Environment: `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh` (TMPDIR = workspace tmp). Never run
  xrt-smi, test.exe, or anything that opens the NPU.
- Do not dispatch subagents. Write the full report to
  /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/.superpowers/sdd/ctrl-mcast-plan-a0/audit-mcast-overhead-report.md
  (every claim with its evidence: file:line or artifact + the count you read), and reply with a 15-line summary.
