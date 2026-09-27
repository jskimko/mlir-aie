# Brief: independent design review — a delivery-cost probe campaign, judged for the paper

You advise on the DESIGN of a measurement campaign before it is specified. Judge it by what makes the strongest,
most defensible publication: understanding where in-band reconfiguration delivery time goes, and presenting that
cost clearly. You do not build or run anything. Do not dispatch subagents.

## The research context
- Research line (user): A = a validated cost model of in-band control-packet delivery on an AMD NPU (AIE2P, npu2,
  8 columns x 4 core rows); B = a regime where reconfiguration binds with real time saved; C = automatic choice of
  multicast sets. Spec: /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/docs/ctrl-mcast-cost-model-spec.md
  (read "Contribution and positioning", "A1: the model", "Exit criteria"). Prior art named there: "The Configuration
  Wall" (a configuration roofline), CGRA configuration multicast, "Unlocking the AMD NPU" (FCCM 2025).
- Mechanism: a resident overlay; each configuration is a runtime sequence the NPU's command processor executes:
  per shim DMA chain a blockwrite + address_patch per BD, a queue push (write32), a maskwrite32 on each token push,
  and a sync per drained epoch; the shim DMAs stream control packets (payload) into the array; then the data path.
  Shim-parallel delivery puts each column's transfers in one chain on its own shim (few epochs); serial delivery
  issues and awaits transfers one at a time. Multicast removes duplicated payload across tiles.

## Measured facts (device, default power mode, interleaved + paired, correctness-gated)
- Rung 18 pure reconfiguration (8x4, trivial compute, 30 reps): us per reconfiguration — serial off 832.0, column
  395.2, span 324.2; shim-parallel off 115.4, column 113.4, span 104.7. Config_1 structure: serial 287/112/98
  single-BD epochs; parallel 3/3/4 epochs with 128/112/98 BDs; payload 68.4/39.8/31.4 KB per config. CONFOUND: serial
  off is the only arm without the tile sort (the sort runs only with multicast or parallel shims), 287 vs 128 sorted
  transfers, so serial off-vs-multicast contrasts are mostly the sort (inference: ~460 us of the 443 us gap).
- Llama 3.2 1B decode, 322 configurations per token (20 reps): shim-parallel off 106.5 ms/token, +column saves
  0.14 ms [0.03, 0.23], span 0.64 ms slower; genuine serial off 334.8 ms; shipped blockwrites 124.6 ms.
- Decode's 12 designs (178 configs/token, 221 reps): the pre-registered 2% gate says multicast does not pay
  (0.12%-0.40% of a token) under shim-parallel delivery; per-class savings 0.1-7 us per configuration.
- An offline audit counted per 8-core llama configuration: off/column/span epochs 3/3/4, BDs 80/76/82, TXN ops
  302/294/306 (104 blockwrite + 104 address_patch + 42 write32 + 26 maskwrite32 + 26 sync for off). Its two-parameter
  fit suggested ~70-90 ns per op (interval -40..150) and ~3.2 us per extra drain. HYPOTHESIS: per-configuration
  delivery time is set by command-processor issue and drains; words stream in the shadow of issue because the
  heaviest chain is pushed first.

## The four terms the user wants measured (all in scope)
1. drains: +k drains at fixed bytes, BDs and chains (split an epoch where overlap gains nothing);
2. issued ops by type: redundant maskwrite32; redundant blockwrite+address_patch pairs; at fixed traffic;
3. the tile sort in serial delivery: serial off with the sort forced;
4. words vs issue: push the heaviest chain last instead of first, everything else fixed (tests "bytes are hidden").

## Candidate designs (the controller's; critique and improve them — a different design is welcome)
- A. One-term-at-a-time dose-response on rung 18 (k = 0,1,2,4,8 per term), a linear cost per unit, validated by
  predicting held-out real arms (llama, decode union, rung 17 matmul).
- B. A small factorial (drains x ops x chain order) on rung 18: main effects plus interactions (does issue hide
  behind in-flight streams?), ~2-4x A's device time.
- C. Isolate the command processor: runtime sequences that only issue ops/syncs against idle DMAs (pure issue/wait
  cost, no array traffic), then A for the in-situ numbers.
Device budget guide: a rung 18 run is ~2 s; a frozen-protocol arm needs 20-30 interleaved invocations for ~1 us
resolution on a ~115 us reconfiguration.

## What to answer (write to /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/.superpowers/sdd/ctrl-mcast-plan-a0/probe-design-review.md)
1. Which design (or combination / your own) best serves the paper — both for UNDERSTANDING (a decomposition that
   survives a skeptical reviewer: identifiability, confounds, interactions, falsifiers, positive controls) and for
   PRESENTING (the figure(s) and table(s) that would carry the claim; e.g. a waterfall/decomposition of a
   reconfiguration's time, a roofline-style bound, dose-response lines). Be specific about the figures.
2. For each of the four terms: the exact manipulation that isolates it, what must be held fixed, the confound to
   rule out, and the dose levels. Say if a term cannot be isolated as proposed and what would.
3. What is missing for a publishable claim (e.g. a per-word streaming rate measured directly, the command
   processor's cost vs the DMA's, scaling with columns, the floor, a real-workload validation, prior-art comparison).
   Rank additions by value per device-hour; say what to drop.
4. The pre-registration: which statistic, which n, which model form(s) to compare, and the decision rules that map
   outcomes to the next builds (drain merges, op cuts, span fixes, an on-device lock-sequenced delivery pipeline).
5. Risks: anything in the setup that would make the measured costs not transfer to real workloads.
Evidence standard: cite the spec/README/record lines you rely on. Reply with a summary of at most 20 lines.
