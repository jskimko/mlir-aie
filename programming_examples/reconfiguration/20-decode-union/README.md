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
