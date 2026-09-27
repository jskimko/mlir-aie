<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Rung 20 — decode's own designs through the ctrlpkt fold

LLM decode's real runlist as the fold's input: the 12 distinct designs amd-npu's folded decode
(llama-3.2-1B, `AFOLDS=scale,softmax,rope,strided,kv`, prompt_len 2048) dispatches 178 times
per token, each folded alone with `--reconfig-method=ctrlpkt`. Offline only.

## What runs

amd-npu's `llama-fold/decode-ctrlpkt/gen_designs.py` builds each design from amd-iron's
operators at the decode shapes and writes, per class `<cls>`, a standalone `<cls>.mlir` (one
`aie.device`, one `aie.runtime_sequence @<cls>`, no `load_pdi`), the kernel objects its
`link_with` names (`kernels/<cls>/`), and `manifest_<cls>.txt` (`name dtype count in|out` per
runtime-sequence arg); `manifest.json` holds the classes, their placed columns, args, dispatch
counts and shape parameters. See that directory's README for the class list.

```
source <workspace>/tmp/decode_env.sh
make DECODE=<amd-npu root> gen     # generate into build_gen/, then gen_designs.py --check
make CLS=<cls> single              # fold one class into build_single/<cls>/<cls>.elf
```

`single` copies the class's module and kernels into `build_single/<cls>/` and runs
`aiecc --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=off` there, with
auto-packetize at its default (on) and `--dump-intermediates` into `<cls>.prj/`.

## Per-design fold (build 2048)

Every class folds:

```
rmsnorm fold=PASS
gemv_rope fold=PASS
gemv_kv fold=PASS
repeat fold=PASS
gemv_scale fold=PASS
transpose fold=PASS
gemv_softmax fold=PASS
gemv_attn_out fold=PASS
residual_add fold=PASS
gemv_ffn_rms fold=PASS
gemv_ffn_swr fold=PASS
gemv_out_head fold=PASS
```

| class | dispatches/token | core columns (cores) | shim columns | auto-packetized legs | ELF bytes |
|-------|----:|------|------|----:|------:|
| `rmsnorm` | 17 | 0 (2) | 0 | 1 | 22600 |
| `gemv_rope` | 16 | 0-1 (8) | 0-7 | 8 | 65736 |
| `gemv_kv` | 16 | 0-1 (8) | 0-7 | 8 | 72920 |
| `repeat` | 16 | none | 0 | 0 | 12632 |
| `gemv_scale` | 16 | 0-1 (8) | 0-7 | 8 | 59000 |
| `transpose` | 16 | 0 (2) | 0 | 1 | 20232 |
| `gemv_softmax` | 16 | 0-1 (8) | 0-7 | 8 | 69560 |
| `gemv_attn_out` | 16 | 0-1 (8) | 0-7 | 8 | 57272 |
| `residual_add` | 16 | 0-1 (8) | 0-7 | 8 | 50136 |
| `gemv_ffn_rms` | 16 | 0-1 (8) | 0-7 | 8 | 87416 |
| `gemv_ffn_swr` | 16 | 0-1 (8) | 0-7 | 8 | 60952 |
| `gemv_out_head` | 1 | 0-1 (8) | 0-7 | 8 | 63032 |

- The data legs are packetized where control needs the channel: each 8-column design has two
  circuit shim-ingress legs on every shim column (the GEMVs' `A_L3L1_*` / `B_L3L1_*`,
  `residual_add`'s `in1_*` / `in2_*`), and aiecc packet-switches one per column (8 warnings);
  `rmsnorm` (`in2_weights_0`) and `transpose` (`of_in1s_L3L2_1_0`) packetize one leg on
  column 0; `repeat` (a DMA-only memtile design) needs none.
- `num_aie_columns=8` places the 8 cores at columns 0-1, rows 2-5 (aiecc's default placer
  packs four cores per column), while the shim legs span columns 0-7. The manifest's
  `core_columns` (from `aie-opt --aie-place-tiles`) match the fold's per-core ELFs for every
  class.
- `rmsnorm` also warns that objectfifo `out1_0_0` uses a cross-tile core-to-core lock-only
  shared-memory path with no write-completion barrier (`--dma-fence-shared-mem` would carry it
  via DMA). The fold does not act on it.
- The ELFs are built, not run: none of them has been dispatched.

## Union overlay (build 2048, offline only)

```
make BUILDDIR=u_<mode>_ps<s> MODE=off|column|span PARALLEL_SHIMS=0|1 union
```

`union.elf` is a file target: it rebuilds only when a class module or kernel changes or when
the aiecc flags or the folded class list do (`$(BUILDDIR)/.aiecc_union`, rewritten only on a
change), so a second `make ... union` (or `all`) runs nothing.

folds every class whose `single` fold PASSed (all 12) into ONE aiecc `--get-full-elf
--reconfig-method=ctrlpkt --ctrlpkt-multicast=<mode>` call, copying each class's module and
kernels into `$(BUILDDIR)/` first (a same-name kernel with different content across classes
would fail the copy; none does -- `gemv_attn_out` and `gemv_out_head` share a byte-identical
`gemv_2048k_64vs.o`). aiecc places each class's tiles independently (a separate named
`aie.device(npu2) @<cls>_config` per class inside its `config_union.mlir`, one physical
placement per entry since only one entry's config is resident at a time), so folding N classes
collides only over shared kernel-object names. The resulting ELF carries `main:init` plus
`main:<cls>` for every class (`ctrl_pkt_overlay_config.json`).

All 6 own-designs-only unions build and pass every offline gate (`deliver.py` PASS,
`wormhole.py` SAFE, `reach.py` PASS). `net_stats.py --all` prints one "max rules on a slave
port" line per `aie.device` in the file (13: the 12 `<cls>_config` devices plus
`ctrl_pkt_overlay`, in the union's fold order) -- a bare `grep -m1` therefore reads whichever
class was folded first, not the true maximum; the table below is the max taken over every
device's line (`tools/net_stats_max.py <net_stats log>`). Every arm bottlenecks identically at
4 packet rules on `mem_tile_1_1 South:2` regardless of `MODE`: the ceiling is the
auto-packetized GEMV data legs (`A_L3L1_*`/`B_L3L1_*`, Task 6), not the control overlay's own routing, so column/span multicast grouping changes
delivery, not this particular port's rule count.

| union | build | deliver | wormhole | reach | maxrules | hot port |
|---|---|---|---|---|---:|---|
| `u_off_ps1` | PASS | PASS | SAFE | PASS | 4 | `mem_tile_1_1 South:2` |
| `u_off_ps0` | PASS | PASS | SAFE | PASS | 4 | `mem_tile_1_1 South:2` |
| `u_column_ps1` | PASS | PASS | SAFE | PASS | 4 | `mem_tile_1_1 South:2` |
| `u_column_ps0` | PASS | PASS | SAFE | PASS | 4 | `mem_tile_1_1 South:2` |
| `u_span_ps1` | PASS | PASS | SAFE | PASS | 4 | `mem_tile_1_1 South:2` |
| `u_span_ps0` | PASS | PASS | SAFE | PASS | 4 | `mem_tile_1_1 South:2` |

`u_off_ps1` (the comparator) built first and stood alone as evidence the gate loop admits at
least one arm before the rest ran.

### Map union (step 2 -- decides nothing)

```
make BUILDDIR=umap_<mode> MODE=column|span mapunion
```

adds rung 17's whole-array matmul at `COLS=8` (regenerated fresh into
`../17-whole-array-matmul/mapc8/`, its own unnamed `aie.runtime_sequence` folding to entry
`sequence`) to the same 12 classes, to see whether the Makefile's union structure and aiecc's
ctrlpkt fold admit a design outside decode's own 12.

- `umap_column` **FAILS to build**: aiecc's pathfinder rejects `aie.packet_rules` on every one
  of decode's 9 eight-column classes (`gemv_rope`, `gemv_kv`, `gemv_scale`, `gemv_softmax`,
  `gemv_attn_out`, `residual_add`, `gemv_ffn_rms`, `gemv_ffn_swr`, `gemv_out_head`) with
  "slave port packet rules exceed the 4-slot limit (4 + 1)"
  (`lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp:1244`, `slotLimit`=4, an npu2
  switchbox slave-port hardware limit). `u_column_ps1` above already sits at that ceiling
  (maxrules=4) with zero headroom on the shim slave ports `CTRL_MCAST=column`'s per-column
  spine shares across every resident entry; the matmul's own control packet id is the 5th rule
  those ports cannot hold. **Owning design: rung 17's whole-array matmul (C=8)** -- it is the
  one new consumer of already-saturated column-0..7 shim ports.
- `umap_span` **builds** and passes every gate (`deliver.py` PASS, `wormhole.py` SAFE,
  `reach.py` PASS, `net_stats.py --all` max still 4, now at
  `shim_noc_tile_0_0 South:3`/`mem_tile_6_1 South:2`): `CTRL_MCAST=span`'s per-column residual
  trunk does not add a rule to the port `column` saturates.

No proxied class: Task 6 folded all 12 decode classes (no class was left unfolded), so Task 7
step 3 does not apply.

Every ELF above is built, not run (offline only; no device opened).

## Host and differential oracle

Each class has a differential pair: its entry `main:<cls>` in a union, and the class alone as a
**blockwrites** ELF compiled the way amd-iron compiles a full ELF
(`AieccFullElfCompilationRule`): the module's runtime sequence opens with the design's own
`aiex.npu.load_pdi {device_ref = @main}` (what `Program.resolve_program` emits when
`_iron_full_elf` is set) and aiecc runs with `-j1 --expand-load-pdis
--get-scratchpad-parameters --get-full-elf`, so every dispatch of `main:<cls>` resets the array
(`empty_0`), writes the class's whole configuration as block writes, runs, and resets again
(`empty_1`). The blockwrites output is the reference.

```
make BUILDDIR=bw BW=1 all                          # the 12 blockwrites ELFs bw/<cls>.elf + test.exe
make BUILDDIR=bw BW=1 ENTRY=<cls> REF=1 run        # dispatch bw/<cls>.elf once -> build_refs/ref_<cls>.bin
make BUILDDIR=u_<mode>_ps<s> MODE=<mode> PARALLEL_SHIMS=<s> all        # union.elf + test.exe
make BUILDDIR=u_<mode>_ps<s> MODE=<mode> PARALLEL_SHIMS=<s> ENTRY=<cls> run
make BUILDDIR=bw BW=1 ENTRY=<cls> run              # the blockwrites arm, timed like a union
```

`test.cpp` binds the class's runtime-sequence args in order from `manifest_<cls>.txt`, one
buffer each. The inputs are random (seed 1234), written to `REFDIR/inputs_<cls>.bin` on first
use and read from it after; `REFDIR` (default `build_refs/`) is shared by every build dir, so
every arm of a class reads the same bytes and checks against the same `ref_<cls>.bin`. Before
each dispatch every output buffer is poisoned with 0xA5; `run` times the dispatch of
`main:<cls>` (stream `run`) and byte-compares every output against the reference. On the
union, the timed `init` is the context create, the `main:init` + `main:<cls>` lookups and the
`main:init` dispatch; on the blockwrites ELF (no `main:init`) it is the create and the lookup.
One untimed `main:<cls>` dispatch follows either. A mismatch prints its first differing byte
and ends in `result=FAIL` (rc 1); a missing reference fails before the device is opened
(`error: no reference for <cls>`, rc 2).

`ENTRY` and `REF` are run-only; `SAMPLES=<path>` adds `--samples`. `REF=1` needs `BW=1`: the
reference is never taken from a union. `REF=1` counts each output's poison (0xA5) bytes -- the
bytes the blockwrites dispatch left unwritten, which the oracle cannot check -- prints them and
records them beside the reference in `ref_<cls>.poison.txt` (`name bytes poison_bytes` per
output), the oracle's coverage for that class. An output that is entirely poison (the dispatch
wrote nothing to it) is refused: no reference is written, and the run exits 3 with
`error: reference for <cls> <arg> is all poison (the blockwrites dispatch wrote nothing)`.
Partial poison is kept (e.g. an output the design writes only in one slice).

## Device: references, correctness, planted defect (2026-09-25, npu2)

Default power mode; `xrt-smi validate` 3/3 before and after every batch; every run through
`../19-ctrl-multicast-bench/tools/campaign.py` (a `make ... all` that rebuilds nothing, then the `test.exe` line
`make -n run` prints).

- **References.** 12 `REF=1` runs of the blockwrites ELFs, rc 0; no output is all poison. `ref_<cls>.poison.txt`
  gives each output's unwritten bytes, which the oracle cannot check: 7-561 bytes per output (the chance 0xA5 bytes
  of random bf16, ~0.3%) except `gemv_kv`, whose two cache outputs are 2096129 and 2096130 poison bytes of 2097152.
  At `cache_pos` 0 the design writes one position's K and V, so the oracle covers ~1 KB of each KV output.
- **Correctness.** Every union x schedule x class, serial first: `u_{off,column,span}_ps0` 36/36 PASS, then
  `u_{off,column,span}_ps1` plus the 12 timed blockwrites arms (`BW=1`) 48/48 PASS, all on the first run. Each is
  byte-identical to its blockwrites reference: 84/84.
- **Planted defect.** `ref_rmsnorm.bin` byte 100 flipped: `u_off_ps1` `ENTRY=rmsnorm` reports 30 mismatches, the
  first at byte 100, `result=FAIL`, rc 1, no latency. The oracle goes red.

## The A0 gate on decode (2026-09-25, npu2)

The gate of `../docs/ctrl-mcast-cost-model-spec.md` ("Gate (pre-registered)"), read by `gate.py` at `9978bdd71`
(rung 19 README, "Latency campaign tools"), under the frozen protocol (rung 17 README, "Frozen latency protocol
(A0)"): W=20 I=30 per invocation, shim-parallel statistic q10, but the gate's statistic is the median (spec).
Every class folds (above), so no class is proxied.

**Selection block.** 5 repetitions of `off`, `column`, `span` (shim-parallel unions) and blockwrites per class,
240/240 PASS. Median of per-invocation medians [between-invocation sd], us:

| class | count | off | column | span | blockwrites |
|---|--:|--:|--:|--:|--:|
| `rmsnorm` | 17 | 72.6 [4.3] | 77.8 [3.9] | 71.8 [3.4] | 164.6 [0.5] |
| `gemv_rope` | 16 | 275.0 [4.9] | 263.8 [5.9] | 278.8 [5.8] | 370.6 [1.7] |
| `gemv_kv` | 16 | 188.0 [2.8] | 186.9 [3.1] | 196.4 [5.0] | 317.0 [7.4] |
| `repeat` | 16 | 749.6 [5.4] | 745.3 [7.5] | 745.5 [1.9] | 808.8 [2.3] |
| `gemv_scale` | 16 | 421.6 [2.7] | 419.8 [3.1] | 423.1 [2.1] | 548.1 [15.9] |
| `transpose` | 16 | 122.7 [6.8] | 121.9 [6.5] | 111.4 [6.8] | 191.7 [2.4] |
| `gemv_softmax` | 16 | 267.2 [5.5] | 270.2 [7.5] | 260.7 [6.6] | 389.4 [2.0] |
| `gemv_attn_out` | 16 | 250.5 [5.8] | 253.6 [7.5] | 243.7 [6.7] | 360.5 [1.5] |
| `residual_add` | 16 | 98.4 [5.1] | 96.2 [6.7] | 106.1 [5.8] | 207.3 [1.7] |
| `gemv_ffn_rms` | 16 | 705.3 [6.6] | 694.7 [5.5] | 698.4 [19.5] | 851.1 [6.9] |
| `gemv_ffn_swr` | 16 | 809.8 [11.8] | 811.5 [5.3] | 817.9 [6.0] | 834.2 [5.9] |
| `gemv_out_head` | 1 | 9843.5 [80.4] | 9789.2 [7.9] | 9848.6 [61.7] | 9991.6 [66.0] |
| token (count-weighted) | 178 | 73288.3 | 72933.7 | 73181.2 | 90850.8 |

The count-weighted saving over `off` is 354.6 us/token for `column` and 107.2 us/token for `span`, so the
multicast arm is **`column`** (shim-parallel). The comparator is shim-parallel `off` (`ps_off`): blockwrites is
~17.6 ms/token slower. The largest per-arm median sd is 80.4 us (`gemv_out_head`, `off`).

**Gate n = 221**, the power n of the frozen instrument, fixed before the selection data. The plan's
`power_n(80.4, 1)` would be ~101k invocations per arm. At 221 the median positive control can go red (median SE
~0.28 us against its 0.84 us step), and it recovered (rung 17 README).

**Token denominator.** The token is the folded runlist (178 configurations) on amd-npu's decode, delivered as
blockwrites. One driver process is one invocation: it builds only the folded arm as the demo's `main` does, runs W
untimed and I=30 timed token dispatches, and records each; the completion check is logits nonzero and finite
(weaker than this rung's poison oracle). A demo full run beforehand: baseline 322 configurations min 120535.9 / med
121438.4 us, folded 178 configurations min 109289.1 / med 109931.5 us, the demo's own `[GATE] L0` PASS.
- Token A/A, 20 invocations, W=0: the first dispatch is 110.48 ms, then flat at 109.18-109.37 ms, so W=3 is
  frozen. Between-invocation sd of the per-invocation medians 131.5 us (0.12%); A/A pairs (10, W=3): median
  -4.7 us [-97.6, +102.8].
- Measurement, 20 fresh invocations, W=3 I=30: median of per-invocation medians **109211.0 us** [109168.4,
  109243.6], sd 123.8 us. Median of minima 108883.5 us (reported only).

**Interval block.** `column`, `off` and blockwrites per class (36 arms) x 221 repetitions, in 3 batches of 4
classes, arms shuffled per repetition within a batch: 7956/7956 PASS on the first run, no `INTERMITTENT`,
`xrt-smi validate` 3/3 before and after each batch. Medians of per-invocation medians and paired differences
[95%], us:

| class | count | off | column | blockwrites | saving: off - column | part (a): blockwrites - off | saving in the minimum |
|---|--:|--:|--:|--:|---|---|---|
| `rmsnorm` | 17 | 75.3 | 72.7 | 164.6 | +0.06 [-0.09, 0.22], 117+/104- | +90.03 [89.05, 90.86] | +0.24 [-0.43, 0.87] |
| `gemv_rope` | 16 | 274.6 | 267.3 | 373.1 | +0.49 [0.02, 0.73], 127+/94- | +99.62 [98.53, 102.93] | +2.44 [1.44, 3.24] |
| `gemv_kv` | 16 | 192.4 | 189.1 | 325.5 | +1.32 [1.13, 1.87], 153+/68- | +135.00 [134.02, 135.43] | +0.75 [0.03, 1.70] |
| `repeat` | 16 | 746.9 | 746.3 | 807.4 | +0.31 [-0.56, 1.19], 115+/106- | +59.87 [58.93, 60.71] | +0.66 [-1.30, 1.99] |
| `gemv_scale` | 16 | 422.6 | 420.4 | 548.4 | +1.03 [0.84, 1.26], 169+/52- | +124.81 [124.25, 125.92] | +1.15 [0.69, 1.70] |
| `transpose` | 16 | 113.3 | 114.3 | 195.6 | -0.09 [-0.43, 0.21], 105+/115- | +78.94 [74.64, 79.79] | +0.02 [-0.56, 0.96] |
| `gemv_softmax` | 16 | 266.2 | 258.3 | 388.5 | +0.92 [0.27, 1.12], 132+/89- | +122.63 [121.03, 125.52] | +1.74 [0.95, 2.41] |
| `gemv_attn_out` | 16 | 250.0 | 241.8 | 359.1 | +0.28 [-0.12, 0.51], 123+/98- | +110.70 [108.57, 114.90] | +1.16 [0.22, 1.93] |
| `residual_add` | 16 | 99.7 | 97.7 | 209.1 | +4.00 [2.67, 6.71], 166+/55- | +108.48 [108.16, 108.84] | +2.61 [2.07, 3.17] |
| `gemv_ffn_rms` | 16 | 703.0 | 697.6 | 850.6 | +2.77 [1.21, 4.89], 139+/82- | +145.78 [145.57, 146.82] | +2.58 [1.35, 3.74] |
| `gemv_ffn_swr` | 16 | 809.1 | 805.7 | 835.2 | +2.55 [1.78, 3.33], 149+/72- | +23.29 [21.68, 25.01] | +2.93 [2.04, 3.65] |
| `gemv_out_head` | 1 | 9801.0 | 9793.9 | 9925.8 | +7.14 [1.24, 13.54], 127+/94- | +120.66 [113.85, 125.45] | +12.15 [1.55, 27.77] |

**Gate outcome** (pre-registered, `python3 gate.py a0_gate_in.json`; `tools/a0_t10_gate_in.py` writes
`a0_gate_in.json` from the interval block's PASS tries, pairing `off` with `column` and blockwrites with `off`, and
runs `gate.py` on it):

```
does_not_pay lo=0.0012 hi=0.0040
```

The upper bound, 0.40% of the comparator's token (shim-parallel off, 91.4 ms), is below 2%: **control multicast
does not pay on decode in shim-parallel delivery.** Point figures: numerator 225.3 us/token (`column` against
`ps_off`, count-weighted paired medians); part (a) 17797.0 us/token; token 109211.0 us, so the comparator's token is
91414.0 us. Point fractions: the gate's denominator 0.2465%; the token unsubtracted 0.2063%; minimum-based 0.2985%;
at 322 configurations 0.1877% against a nominal 120 ms pre-fold token (all reported only). The savings are largest
on `gemv_out_head` (7.14 us, 1 per token) and on `residual_add` (4.00), `gemv_ffn_rms` (2.77) and `gemv_ffn_swr`
(2.55), 16 each.

**The interval block's per-invocation medians are bimodal** (measured 2026-09-25, offline, from the block's
`.samples` by `tools/interval_modes.py`: the median of each invocation's 30 timed dispatches, split at the histogram
trough). Most classes show
two modes. On `gemv_rope`, `transpose`, `gemv_softmax` and `gemv_attn_out` they sit 10.7-13.1 us apart (for example
`gemv_rope` 264.8 | 276.1 us); on `rmsnorm` and `gemv_kv` ~6 us apart. The share of invocations in the low mode
differs by arm: `gemv_rope` 95/221 (`off`) against 113/221 (`column`), `gemv_softmax` 96 against 129,
`gemv_attn_out` 107 against 120, `transpose` 113 against 115. So the `off` and `column` level columns above differ by
7-8 us on those classes while their paired median saving is 0.3-0.9 us: a level column reflects mode occupancy, and
is not a contrast. The paired median sits in the central same-mode peak; it measures the within-mode saving and is
blind to a shift in occupancy. Two statistics that do see the shift give the same outcome: the count-weighted mean
of paired differences is 319.9 us/token (0.35% of the comparator's token), and the difference of the level medians
0.74%, both under 2%. This bears on A1's n and statistic (`power_n` assumes one mode, and a 12 us mode structure
dominates a 1 us term), not on A0's paired gate.

Not run: the serial (`ps0`) union arms, planned as reported-only at n=30 (serial arms decide nothing).

## Llama 3.2 1B end to end at 322 configurations per token (2026-09-25, npu2)

amd-iron's llama decode (branch `ctrl-pkt-reconf-bcast-0-llama`, from `ctrl-pkt-reconf` `235ace1`), where the fused
decode reconfigures 322 times per token, run with every ctrlpkt method: `ctrlpkt[_parallel][_column|_span]`
(`--reconfig-method`; its README, "Running the reconfiguration examples"), against `expand`, the shipped
blockwrites delivery (`--expand-load-pdis`). Dummy model (random weights), 32-token decode, prompt 8. The
per-invocation statistic is the median per-token decode dispatch over tokens 4-31 (`LLAMA_DISPATCH_LOG`); each
repetition runs every arm once, interleaved; tables give the median over invocations [sd].

**Builds and gates.** `expand` builds in 120 s, each ctrlpkt arm in ~1250-1340 s (`AIECC_EXTRA_FLAGS=--dump-intermediates`;
a dump build is identical to a no-dump build under the `artifact_diff` mask); 322 ctrlpkt payloads per ctrlpkt arm.
Control payload per token: off 6503 KB, column 3585 KB (-45%), span 3099 KB (-52%). Every ctrlpkt arm passes
`deliver.py` (0 problems) and `reach.py` (1272 / 1314 / 1293 flows for off / column / span); every shim-parallel arm
is `wormhole.py` SAFE (0 findings).

**Correctness.** One fixed decode step's 128256 logits are bit-identical to `expand` on every ctrlpkt arm, serial and
shim-parallel, off, column and span. The check can go red: token 42 against token 1000 changes the logits (argmax
80281 -> 94189, max |d| 5.06), and `expand` equals `ctrlpkt_parallel_column` bit for bit at token 1000 too.

**Campaign L1** (20 repetitions x 7 arms, seed 131, 140/140 PASS, `xrt-smi validate` 3/3 before and after).
Its `ctrlpkt`, `ctrlpkt_column` and `ctrlpkt_span` arms were **not serial**: aiecc defaults
`--ctrlpkt-parallel-shims` to on, and amd-iron's serial methods passed no flag, so they were shim-parallel builds,
masked-identical to their `_parallel` twins (same ELF, 4668 `bd_chain`s and 0 `memcpy_nd` each). Here they are
duplicate shim-parallel arms.

| arm | delivery as built | median (us) [sd] |
|---|---|---|
| `expand` | blockwrites | 124556.7 [263.2] |
| `ctrlpkt_parallel` | shim-parallel, off | 106450.3 [130.1] |
| `ctrlpkt_parallel_column` | shim-parallel, column | 106320.0 [116.8] |
| `ctrlpkt_parallel_span` | shim-parallel, span | 107115.3 [116.4] |
| `ctrlpkt` | shim-parallel, off (duplicate) | 106508.7 [210.4] |
| `ctrlpkt_column` | shim-parallel, column (duplicate) | 106268.2 [137.5] |
| `ctrlpkt_span` | shim-parallel, span (duplicate) | 107100.3 [120.4] |

| paired contrast | us [95%], sign | of the token |
|---|---|---|
| `ctrlpkt_parallel` - `ctrlpkt_parallel_column` | +137.0 [+28.8, +231.0], 14+/6- | +0.129% |
| `ctrlpkt_parallel` - `ctrlpkt_parallel_span` | -640.2 [-780.6, -585.7], 0+/20- | -0.601% |
| `ctrlpkt_parallel` - `expand` | -18066.0 [-18222.9, -17990.0], 0+/20- | -16.971% |
| `ctrlpkt` - `ctrlpkt_parallel` (identical builds: an A/A) | +37.5 [-86.3, +173.0], 12+/8- | +0.035% |
| `ctrlpkt` - `ctrlpkt_column` (duplicates) | +231.5 [+181.1, +308.0], 16+/4- | +0.217% |

The A/A of identical builds contains 0; it is an instrument check, not a serial-against-parallel result.

**Campaign L2**, after the fix (amd-iron's serial methods pass `--ctrlpkt-parallel-shims=false`): the serial builds
have 0 `bd_chain`s and 29595 / 16109 / 17203 `memcpy_nd` (= `npu.sync`) per token for off / column / span; they
pass `deliver.py` and `reach.py`, and their logits are bit-identical to `expand`. 20 repetitions x 5 arms, 100/100
PASS, `xrt-smi validate` 3/3.

| arm | delivery | median (us) [sd] |
|---|---|---|
| `ctrlpkt` | serial, off | 334794.0 [16396.9] |
| `ctrlpkt_column` | serial, column | 208223.4 [5581.2] |
| `ctrlpkt_span` | serial, span | 220002.6 [5395.7] |
| `ctrlpkt_parallel` | shim-parallel, off | 106524.8 [151.7] |
| `expand` | blockwrites | 124544.2 [179.0] |

| paired contrast | us [95%], sign | of `ctrlpkt`'s token |
|---|---|---|
| serial off - serial column | **+129032.3** [124398.8, 139922.4], 20+/0- | +38.541% |
| serial off - serial span | +119770.5 [113313.5, 128203.9], 20+/0- | +35.774% |
| serial off - shim-parallel off | +228503.0 [225325.1, 249908.4], 20+/0- | +68.252% |
| shim-parallel off - `expand` | -18014.8 [-18228.1, -17967.0], 0+/20- | -16.911% of `ctrlpkt_parallel`'s |

Serial ctrlpkt is 2.7x the shipped blockwrites token. Serial multicast recovers ~38% of it (confounded with the
tile sort; see the correction below), and shim-parallel delivery without multicast beats every serial arm. Under shim-parallel delivery `column` saves 0.13% of the token
and `span` costs 0.60%. The shipped blockwrites delivery takes ~18.0 ms more per token than shim-parallel ctrlpkt
(17% of its token).

**Correction (2026-09-25): the L2 serial contrasts are serial off (unsorted) against serial multicast (sorted).**
aiecc runs `AIESortControlPacketsByTile` only when shim-parallel delivery or multicast is on
(`tools/aiecc/IRTransforms.h:1203`), so serial `off` is the only L2 ctrlpkt arm without the tile sort.
- Measured: serial off - serial column +129032.3 us (38.5% of `ctrlpkt`'s token), serial off - serial span
  +119770.5 us (35.8%).
- The confound, in transfer counts per token: serial column and serial span drain as many transfers as their sorted
  shim-parallel builds have BDs (16109 and 17203, the audit's table below), while serial off drains 29595 against
  the 16881 BDs of its sorted shim-parallel build. The sort takes 29595 -> 16881 (-43%); multicast then takes
  16881 -> 16109 for column (-4.6%) and 16881 -> 17203 for span (+1.9%).
- Inferred, not measured: of the 13486 transfers serial column removes, 12714 (94%) are the sort's; span's serial
  saving is, by transfer count, entirely the sort's. Multicast's own serial effect is not measured.
- The arm that separates them, not built: serial `off` with the tile sort forced (an aiecc knob that does not exist
  yet), timed against serial off and serial column. Rung 18 README ("Control multicast on pure reconfiguration")
  carries the same correction for its serial arms.

## Audit of multicast delivery overhead (2026-09-25, offline)

An independent audit read every emitted operation of the llama builds and the unions (IR and payloads; no device,
no toolchain change). Its counts are exact; its latency attributions are fits, marked as hypotheses.

**Per token (322 configurations, shim-parallel)**, off / column / span:

| | off | column | span |
|---|---|---|---|
| drained epochs | 934 | 934 | 1127 (+193) |
| chains | 4668 | 4668 | 4668 |
| BDs | 16881 | 16109 | 17203 |
| host ops | 76857 | 75313 | 77501 |
| payload | 6503.7 KB | 3585.6 KB | 3099.2 KB |
| busiest-shim words, summed over epochs | 786271 | 412747 | 384355 |

Every llama configuration places its cores in columns 0-1 (at most 8 cores); its data shims are all 8 columns. An
8-core configuration drains 3 / 3 / 4 epochs.

**Findings.**
- **Column's overhead over off is forced and near minimal.** One prefix BD per column, one enable multicast per
  column, and residuals that are per-tile content (stream-switch writes only; at most 6 words per tile could move
  into the prefix). The prefix is exactly the common positional prefix (op1: 165 packets, 863 words per core).
  Header overhead is a hardware limit: a packet carries at most 4 data words, and merging consecutive-address
  writes saves 0.1-0.3% of words.
- **Span carries three avoidable costs.**
  - One drain per 8-core configuration (+193 per token): `emitPhase` drains the prefix before the column 0 and
    column 1 residual chains (`AIECtrlPacketToDma.cpp:704-733`). Column 0's wait is not forced (its residual rides
    the prefix's shim channel). Column 1's is not forced by content (its residual addresses are disjoint from the
    prefix's); `wormhole.cycles` on the merged epoch reports cycles at (1,3)-(1,5), arbiter 5, from a check that
    ignores acquisition order, so its deadlock safety is unproven either way.
  - Routing churn: 43 of op1's 48 switchboxes differ from off (column: 13), +1480 BDs per token in columns 2-7 and
    +2188 host ops against column. It is a pathfinder side effect of the cross-column spare flow.
  - Flat grouping: one positional prefix across all members, not stacked on a per-column prefix, so span can lose
    column's dedup (union `gemv_kv`: span 11905 words, column 5017, off 12031). It does not occur on llama.
- **Kept in every mode, not forced by multicast.**
  - The enable epoch: 290 drains per token (`AIECtrlPacketToDma.cpp:735-748`); appending each column's enable to
    its config chain removes them if every core's first action waits on host-fed data (a per-design proof).
  - Serial `off` skips the tile sort (`IRTransforms.h:1203`, it runs only with shim-parallel or multicast): the
    union `gemv_ffn_rms` serial configuration has 151 / 84 / 86 transfers against 88 / 84 / 86 BDs in the
    shim-parallel builds, so every serial off-against-multicast contrast (rung 17 serial, union `ps0`, the L2 serial
    arms) is confounded with the sort.
  - One maskwrite per token-issuing push with the same value (26 host ops per 8-core configuration); one sync per
    chain; 63% of teardown words clear registers the next configuration rewrites.
- **Artifact validity.** The audit found the L1 serial arms byte-identical to their `_parallel` twins (645 files per
  pair) independently of the correction above.

**Hypotheses** (fits to the interim 13-repetition L1 figures, not measured):
- H1: span's llama penalty is the extra drain, ~3.2 us per drain (span - off and span - column give the same value).
- H2: words on early-pushed chains are hidden under host command issue, so byte savings barely register.
- H3: span's routing churn costs ~0.15 ms per token.
- H4 (lowest): the span data path is slower.
- H5: a host op costs ~70 ns.

Each has a named discriminator in the audit report: an extra drain at fixed bytes, BDs and chains; the heaviest
chain pushed last; span with its data routes pinned to off's; the data-only entries paired across modes; k
redundant host ops at fixed traffic. By the same fit, span with all three avoidable costs removed gains under
0.1 ms per token over column, and the enable epoch's 290 drains are ~0.9 ms.

## G1 (merge-enable) per class and on llama (2026-09-26, npu2)

`MERGE_ENABLE=1` (aiecc `--ctrlpkt-merge-enable`; rung 19 README, "G1: merge-enable (the enable-epoch drain,
opt-in)", for the checker, the merge rule, the gates and the Softmax argument) on the union and on llama.

**Per class** (the union, shim-parallel; the checker proves 76/76 cores on every arm). Epochs per entry, `c0_` ->
`g1_`:

| arm | one fewer (3 -> 2) | same |
|---|---|---|
| `off_ps1`, `column_ps1` | 11 classes (all but `repeat`) | `repeat` (no cores, 2 -> 2) |
| `span_ps1` | `rmsnorm`, `transpose` (single-column span groups, no prefix) | the other 9 with cores keep the epoch, "a cross-column multicast prefix (span)" (4 -> 4); `repeat` 2 -> 2 |

The serial arms are byte-identical to their `c0_`. `sync_sat.py` is GREEN on each of the 12 classes of each changed
arm. **Device:** each changed arm's 12 classes on `ps1` plus a `ps0` control (`rmsnorm`), 39/39 PASS on the first
run, inside the 71-run G1 batch (rung 19 README).

**`rmsnorm`, paired** (campaign `g1r20`: `d1_` and `g1_` `off`/`column` `ps1`, 60 repetitions, seed 2020, the
frozen protocol, q10 per invocation; clean brackets; default power mode, clock not pinned). G1 removes per
configuration epochs 3 -> 2 and one push (a write), one controller-id `maskwrite32` and one sync (one enabling
column); payload 2397 words unchanged.

| mode | `d1_` level (us) | `g1_` level (us) | `g1_` - `d1_` (us) [95%], sign |
|---|---|---|---|
| off | 74.14 | 72.18 | **-1.959** [-2.399, -1.159], 18+/42- |
| column | 75.38 | 71.46 | **-2.264** [-3.521, -1.550], 13+/47- |

M0 reading (a model): one enable-epoch drain plus one maskwrite, ~1.9-2.6 us (rung 18 README, "M0"): consistent.

**Llama.** Default identity: `ctrlpkt_parallel_column` rebuilt without the flag against `build_elf_c0`, 0 of 683
`.bin` differ. With `MERGE_ENABLE`, the three shim-parallel arms (102 of 103 cores proved; `op9_Softmax` refused):

| arm | `.bin` changed | configurations merged per token (one epoch fewer) | kept (same) |
|---|---|---|---|
| `ctrlpkt_parallel` | 274 | 274 | 48: `op5_StridedCopy` 16 and `op6_Repeat` 16 (no cores), `op9_Softmax` 16 (refused) |
| `ctrlpkt_parallel_column` | 274 | 274 | 48, the same |
| `ctrlpkt_parallel_span` | 81 | 81 | 241: the prefix entries, and the 48 above |

Gates on each: `sync_sat.py` GREEN over the 322-entry runlist (token-less data 4706 / 2393 unclosed, as before), the
order check none out of order, overlap `op9_Softmax`'s locks 0x1F040 / 0x1F050 only (unchanged); `deliver.py` PASS,
`reach.py` PASS and `wormhole.py` SAFE (`llama_gates.sh`, all six arms). **Correctness on device**, each arm in its
own `xrt-smi validate` bracket (3/3, 0 kernel lines), stamp checked, nothing recompiled: the fixed decode step's
logits are **bit-identical** to `expand` on all three.

**A/B** (`g1_llama_ab.py`: 10 repetitions x 3 arms x {`c0`, `g1`}, interleaved by switching `build_elf/<m>`, stamp
and hash checked per invocation; 60/60 rc 0, 31 tokens, nothing compiled; `xrt-smi validate` 3/3; one kernel line, a
host "workqueue: vmstat_update hogged CPU" at 18:02, not the NPU). Per-invocation median of the per-token dispatch
over tokens 4-31; default power mode, clock not pinned:

| arm | `c0` level (us) | `g1` level (us) | `g1` - `c0` (us) [95%], sign | of the token |
|---|---|---|---|---|
| `ctrlpkt_parallel` | 106443 | 105900 | **-478** [-788, -188], 1+/9- | -0.45% |
| `ctrlpkt_parallel_column` | 106194 | 105791 | **-357** [-710, -205], 0+/10- | -0.34% |
| `ctrlpkt_parallel_span` | 107157 | 106999 | -181 [-355, +101], 3+/7-, unresolved at n = 10 | |

M0 reading (a model): 274 merged configurations per token (81 on span), each one enable-epoch drain (at most ~2.4 us,
the `off`-mode upper end) plus 2 maskwrites at ~0.12 us (llama's cores sit in columns 0-1), is ~0.6-0.7 ms per token
at the upper end (no lower end computed); the measured 0.36-0.48 ms (`ctrlpkt_parallel`, `ctrlpkt_parallel_column`)
is below that upper end.

## Analysis scripts (`tools/`)

The figures above come from these scripts over the campaign logs and samples in `$TMPDIR` (campaign tags as named in
each section). The offline parsers import `lat_stats` from `../19-ctrl-multicast-bench/tools`.

| script | kind | produces |
|---|---|---|
| `a0_t4_aa_parse.py` | offline | the A/A warmup grid (tags `aaW1`, `aaW5`, `aaW20`): curve, statistic, sds (rung 17 README, "Frozen latency protocol (A0)") |
| `a0_t4_pc_parse.py TAG...` | offline | the positive control, calibration and recovery, q10 and median (tags `pccal`, `pcrec`, `pcmed`) |
| `a0_token_driver.py W I OUT` | device | one invocation of the folded blockwrites runlist (`DECODE_FOLD_DIR`, amd-npu's decode) |
| `a0_token_campaign.sh PHASE W N` | device | the token A/A and the token measurement, N driver invocations with `xrt-smi validate` around them |
| `a0_t10_sel_parse.py [TAG]` | offline | the selection block: per-class medians and sds, the multicast arm and the comparator |
| `a0_t10_gate_in.py` | offline | the interval block's per-class paired intervals, `a0_gate_in.json`, the point figures, and `gate.py`'s outcome |
| `interval_modes.py [COMPARATOR_US]` | offline | the interval block's mode structure and the mean of paired differences |
| `net_stats_max.py LOG` | offline | the maximum packet rules on a slave port over every device of a `net_stats.py --all` log |
| `llama_build_only.py METHOD` | offline | one llama fused-decode build, with every operator's device load stubbed (`LLAMA_DIR`, amd-iron's llama) |
| `llama_gates.sh` | offline | `deliver.py`, `reach.py` and `wormhole.py` on every llama ctrlpkt build |
| `llama_timing.py REPS SEED TAG` | device | an interleaved llama campaign (`LT_ARMS` selects arms; L1: 20 131 L1, all 7 arms) |
| `llama_timing_parse.py TAG` | offline | the llama campaign's per-arm medians and paired contrasts (L1, L2) |

## The multi-entry timeout, attributed to host setup (2026-09-26, npu2)

The reverted multi-entry host (`--entries A,B,...`, mlir-aie `0533d6117`) timed out at `main:gemv_ffn_rms` (list
position 10) on the 12-class list, on `h9_r20_off_ps0`, a writable copy of `c0_r20_off_ps0`. `sync_sat.py` had been
GREEN on that list. The host was rebuilt unchanged from `0533d6117` into the build dir as a scratch binary, since
deleted, and run with its defaults (warmup 1, iters 6, timeout 60 s). Each run was validate-bracketed and ran once;
no timeout was re-run.

| run | list | result |
|---|---|---|
| A | `gemv_ffn_rms` | PASS |
| B | `residual_add,gemv_ffn_rms` | timeout at `gemv_ffn_rms` (position 2) |
| B2 | `gemv_rope,gemv_ffn_rms` | PASS |
| B4 | `gemv_ffn_rms,residual_add` | timeout at `gemv_ffn_rms` (position 1, first warm-up dispatch) |

`xrt-smi validate` passed 3/3 before and after every run; each timeout added the driver's TDR report (14 lines), from
which the device recovered.

**Reading.** B4 hangs before `residual_add` has run, and up to that dispatch it executes the same device commands as
A (`main:init` bound to `gemv_ffn_rms`'s buffers, then `gemv_ffn_rms`). The only difference is host setup in the same
hardware context: `residual_add`'s buffers are allocated and synced, and its `main:residual_add` kernel object is
created. So the timeout is not device state carried across entries, and not delivery. Offline, `residual_add`
leaves every register that `gemv_ffn_rms` depends on rewritten by `gemv_ffn_rms` (locks, channels), except inert
stale BDs whose channels its teardown resets. The mechanism inside host or XRT setup (the union ELF has separate
per-entry section groups) is not chased. This removes the timeout as a precondition of the teardown-drain (V2) and
per-token-init (V4) work, which concern device state across entries.
