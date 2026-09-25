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
device's line. Every arm bottlenecks identically at 4 packet rules on `mem_tile_1_1 South:2`
regardless of `MODE`: the ceiling is the auto-packetized GEMV data legs (`A_L3L1_*`/`B_L3L1_*`,
Task 6), not the control overlay's own routing, so column/span multicast grouping changes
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
