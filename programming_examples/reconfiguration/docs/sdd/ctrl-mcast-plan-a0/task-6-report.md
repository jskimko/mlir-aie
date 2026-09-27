# Task 6 report — decode's own designs, build 2048, one ctrlpkt fold per design

Status: DONE. All 12 classes fold (PASS). No device runs. Last aiecc invocation finished before
commit (per-class fold loop ended; nothing of mine is running) — the toolchain is free for Task 5.

## What I wrote
- amd-npu `llama-fold/decode-ctrlpkt/gen_designs.py`
  - `--out <dir> --prompt-len N`: binds `set_current_device(NPU2())` first, builds the 12
    operators with build_folded2's constructor args (demo :99-178) at prompt_len, and per class
    generates MLIR inside `compile_context(_iron_sequence_name=<cls>)`, compiles kernels via
    `comp.compile(op.context.compilation_rules, CompilationArtifactGraph(op.get_kernel_artifacts()), kbuild/<cls>)`
    (one AIEContext/build dir per class; kbuild and kernels wiped each run to avoid iron's
    mtime-only stale-object reuse), copies the top-level link files into `kernels/<cls>/`,
    writes `manifest_<cls>.txt` and `manifest.json`.
  - Dispatch counts are derived, not hardcoded: `decode_runlist()` mirrors build_folded2's
    runlist for AFOLDS=scale,softmax,rope,strided,kv / fold_mode full (demo :198-327) and
    `dispatch_counts()` counts runs of consecutive equal keys (demo_fullforward.count_configs).
  - Arg dtype/count come from the runtime_sequence signature; direction/shape from
    get_arg_spec(); the generator raises if spec and signature disagree in count or size.
  - Columns: the modules carry unplaced `aie.logical_tile`s, so columns come from
    `aie-opt --aie-place-tiles` (manifest `columns` = all tiles, `core_columns` = rows >= 2).
    Cross-checked against each fold's per-core ELF dirs: identical for all 12 classes.
  - `--check <dir>`: brief's assertions plus one aie.device, link_with files present,
    manifest args == signature == manifest_<cls>.txt, directions in|out.
- amd-npu `llama-fold/decode-ctrlpkt/README.md`.
- mlir-aie `programming_examples/reconfiguration/20-decode-union/Makefile`: includes
  ../common/common.mk; `gen` (DECODE required; generate + --check into build_gen/), `single`
  (CLS required; copies module + kernels into build_single/<cls>/, runs
  `aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=off
  --full-elf-name=<cls>.elf --dump-intermediates --tmpdir=<cls>.prj --output-dir=. <cls>.mlir`),
  `clean-gen`, `clean-single`; `all: gen`. Union/host targets can be added alongside.
- mlir-aie rung 20 README with the fold table.

## API facts verified (file:line)
- `aie.utils.hostruntime.set_current_device` — mlir-aie/python/utils/hostruntime/__init__.py:22
  (sets `_CURRENT_DEVICE`); `get_current_device` returns it before probing the runtime —
  python/utils/__init__.py:94-119.
- `MLIROperator.name` calls `aie_utils.get_current_device()` — amd-iron/iron/common/base.py:147.
- `compile_context` — python/utils/compile/jit/context.py:32 (ContextVar merge);
  `get_compile_arg` :58; program.py imports it at :16.
- `Program.resolve_program(device_name="main")` — python/iron/program.py:123; load_pdi only when
  `get_compile_arg("_iron_full_elf")` (:275-277); `sequence_name=get_compile_arg("_iron_sequence_name")`
  (:280-286) -> `RuntimeSequenceOp(sym_name=sequence_name or "sequence")` runtime.py:340,
  load_pdi emitted only with a device ref (:345-346).
- All 12 designs go through `Program(...).resolve_program()` (iron operators' design.py,
  binary_elementwise_design.py:124-126, decode-ffn-fold design_*.py).
- `DesignGenerator.__call__` runs in-process (compilation/base.py:67-73), so the ContextVar applies.
- Kernel rules: KernelCompilationRule / ArchiveCompilationRule (compilation/base.py:752, 878);
  move_artifacts puts objects under build_dir/aie2p (:220-236); archive rule is
  `_PropagatingArchive` in decode-ffn-fold/op.py:35-69 (prefix unused here).
- Output device prints as `aie.device(npu2)` with no visible `@main` symbol.

## --check RED/GREEN
- RED (empty dir `$TMPDIR/a0_t6_empty`): `FAIL: missing classes (12/12): rmsnorm ... gemv_out_head`, `CHECK FAIL`, rc=1.
- First real generation: FAIL "device has no aie.tile" x12 — my check assumed placed tiles; the
  modules use `aie.logical_tile`. Fixed the check (accept logical tiles) and added placed columns
  via aie-opt. (Generator-side fix; the designs were unchanged.)
- GREEN: `CHECK PASS: 12 classes, 178 dispatches/token` (make gen rc=0, log $TMPDIR/a0_t6_gen.log).

## Fold table ($TMPDIR/a0_fold_result.txt, verbatim)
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
Per-class logs: $TMPDIR/a0_t6_fold_<cls>.log. ELF bytes: rmsnorm 22600, gemv_rope 65736,
gemv_kv 72920, repeat 12632, gemv_scale 59000, transpose 20232, gemv_softmax 69560,
gemv_attn_out 57272, residual_add 50136, gemv_ffn_rms 87416, gemv_ffn_swr 60952, gemv_out_head 63032.
Each ELF has entry `main:<cls>` (prj full_elf_main_<cls>.ctrlpkt.bin).

## Packetization warnings
- Every 8-column design (the 9 GEMVs + residual_add): 8 warnings, one per shim column 0-7,
  "auto-packetized objectFifo 'A_L3L1_{1,3,5,7}' / 'B_L3L1_{1,3,5,7}' (residual_add: in1_*/in2_*)
  ... from circuit -> packet for resident control coexistence (2 circuit shim-ingress legs on
  column N leave no free channel for the control overlay)". Data legs were packetized.
- rmsnorm: 1 (`in2_weights_0`, col 0); transpose: 1 (`of_in1s_L3L2_1_0`, col 0); repeat: 0.
- Other warning: rmsnorm objectfifo `out1_0_0` cross-tile core-to-core lock-only shared-memory
  path with no write-completion barrier (suggests --dma-fence-shared-mem). Not acted on.

## Arg shapes (manifest, bf16 element counts)
rmsnorm 2048/2048 in, 2048 out; gemv_rope 4194304, 2112 in, 2048 out; gemv_kv 2097152, 2112 in,
1048576 + 1048576 out; repeat 1048576 in, 4194304 out; gemv_scale 4194304, 2048 in, 65536 out;
transpose 131072 in/out; gemv_softmax 4194304, 65536 in, 2048 out; gemv_attn_out 4194304, 2048 in,
2048 out; residual_add 2048, 2048 in, 2048 out; gemv_ffn_rms 16777216, 4096 in, 8192 out;
gemv_ffn_swr 16777216, 18432 in, 2048 out; gemv_out_head 262668288 (~525 MB), 2048 in, 128256 out.

## Files
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-npu/llama-fold/decode-ctrlpkt/gen_designs.py
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-npu/llama-fold/decode-ctrlpkt/README.md
- /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union/{Makefile,README.md}
- Generated (gitignored build*): 20-decode-union/build_gen/, build_single/<cls>/

## Commits
- amd-npu (ctrl-pkt-reconf-bcast-0): 3f96fae `llama-fold: decode-ctrlpkt -- generate decode's folded-runlist designs as standalone modules (build 2048)` (amd-npu has no .pre-commit-config.yaml; header follows neighbours: `# SPDX-License-Identifier: Apache-2.0`).
- mlir-aie (ctrl-pkt-reconf-bcast-0): 5a4e81785 `reconfig: rung 20 -- decode designs, per-design ctrlpkt fold` (pre-commit pre-push passed: REUSE, copyright, whitespace).

## Self-review
- Class keys, counts (17/16x10/1 = 178), and the three build-2048 shape asserts all checked by --check.
- No device opened: only offline set_current_device; no NPUKernel/get_callable; no test.exe/xrt-smi.
- Makefile `single` uses $(wildcard) so the kernel-less `repeat` class copies cleanly.
- Builds postdate install/bin/aiecc and aie-opt (both 14:50 today).
- Not done: no identity diff needed (no existing build touched); reconfiguration/README.md rung index not updated (not in the brief's file list).

## Concerns
- 8-column designs place their 8 cores in columns 0-1 (rows 2-5) with shims across 0-7 — aiecc's
  default placer, same as iron's own compile path. Relevant for multicast cost modelling: core
  control traffic concentrates in 2 columns while data ingress spans 8.
- gemv_out_head's weight arg is ~525 MB (262668288 bf16) — the C++ host must allocate it.
- rmsnorm's lock-only shared-memory warning could matter on device (stale data); not a fold issue.
- Manifest arg names are positional (`arg0..`), since AIERuntimeArgSpec carries no name.
- Kernel file names recur across classes (gemv_2048k_64vs.o in gemv_attn_out and gemv_out_head);
  manifest records sha256 per file so a union can detect content conflicts.
