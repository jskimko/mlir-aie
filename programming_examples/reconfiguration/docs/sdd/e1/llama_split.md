# X8 llama: the reconfiguration / compute / host split (P9)

2026-09-28. mlir-aie 54a9b8812 + the split-pass fix, amd-iron-ctrlpkt `ctrl-pkt-reconf-bcast-0-llama`, dummy
model. The first gate result (the brief's Step 5) tripped. The controller's rulings R1–R3 below replace the
brief's method; this note records that method and the offline and indicative device results.

## Controller's rulings

- **R1: core-ELF identity.** Identity is judged on the ELF a strip leaves, not the whole file, because symbol
  names are not loaded.
  - No `objcopy` exists for the AIE machine, so `$TMPDIR/x8_core_strip.py` does the comparison. It checks every
    section except `.symtab`/`.strtab` (name, type, flags, address, size, bytes), plus the program headers.
  - A code or data byte that differs is a finding, not a gate trip.
- **R2: split coverage.** An entry whose preamble holds `aiex.npu.create_scratchpad` must split, with the
  create_scratchpad always kept in `_cfg`. Target: 322/322 on write32 and CPR.
- **R3: the split method** (below). The first method's host formula is dropped: a standalone `nop` is not the
  dispatch floor inside a runlist.

## R1 result: core ELFs

| pair | whole file | stripped (R1) |
|---|---|---|
| expand vs write32 | 103/103 | 103/103 |
| inband3332 vs write32 | 3/103 | **103/103** |
| inband3332 vs expand | 3/103 | 103/103 |
| write32 vs write32 `--data-only-entries` | 103/103 | 103/103 |

- The whole-file differences are symbol names only. The #3332 flow names objectfifo consumer buffers
  `<fifo>_relay_cons_buff_<i>`; addresses and sizes are equal.
- No code or data byte differs. So expand and inband3332 run the same core programs as write32.
- Their compute is the fold arms' measured Σ`_data`; they get no part timing.

## R2 result: split coverage

- AIESplitDataEntries now splits llama's two scratchpad-parameter designs:
  - op5_StridedCopy (`cache_offset`), 16 entries;
  - op9_Softmax (`softmax_vector_size`), 16 entries.
- The pass (`lib/Dialect/AIEX/Transforms/AIESplitDataEntries.cpp`) changes in three ways:
  - **Preamble.** The preamble is any run of `load_pdi`, `npu.create_scratchpad` and floating producers. The
    lowering puts the create_scratchpad before the load_pdi and hoists the parameter write's constant above both.
    `_cfg` always keeps the create_scratchpad (the marked flow drops only the preamble's load_pdis).
  - **Floating producers.** These are memory-effect-free, region-free, used ops: constants, `memref.subview`,
    `memref.reinterpret_cast`. They no longer end a run, and each is cloned into every part that uses it.
    Softmax's data-path buffer views sit between its configuration writes and its runtime-parameter write
    (`npu.write32 {buffer = @__param_*}`). The write now closes `_cfg`, and the views go to `_data` with their
    DMA users.
  - **Rest of the entry.** `_data` opens with the parameter's `npu.update_from_scratchpad` and holds the set_locks
    and the DMA tasks. `_clr` holds the trailing writes.
- Lit test: `test/dialect/AIEX/split_data_entries_scratchpad.mlir`, with marked and plain cases.
  - It fails on the old pass: 2 warnings. After the create_scratchpad-only change, 1 warning remained.
  - `lit -s build/test/dialect/AIEX build/test/aiecc build/test/Targets`: 253 passed, 10 unsupported, 0 failed
    (252 + this test).
- Coverage, from `$TMPDIR/x8_cov.py`:
  - write32: **322/322** split (306/322 after the create_scratchpad-only change; 290/322 before it);
  - `ctrlpkt_parallel` (merged enable): **322/322**;
  - `ctrlpkt_parallel_column` (merged enable): **322/322**.
- Identity of the normal entries in the `--data-only-entries` ELFs:
  - write32: the 322 normal entries' TXNs (323/323 with init) are byte-identical to the plain write32 build's, and
    the core ELFs are 103/103 identical.
  - ctrlpkt arms: TXNs 323/323 and ctrlpkt payloads 322/322 are byte-identical to the T12 g1 builds
    (`llama_run/build_elf/<m>`).
- Why `_cfg` alone holds the create_scratchpad:
  - The op has XRT allocate the run's scratchpad BO, and the command processor copies the host's parameter values
    in when it runs.
  - The host writes the parameters to every part's BO, and `_cfg` runs immediately before `_data`.
  - So `_data`'s `update_from_scratchpad` reads the copy `_cfg` has just refreshed.
  - Device check: the part-by-part token's logits are bit-identical to the normal token's on all three fold
    arms, including the 32 scratchpad-parameter entries. So no second copy in `_data` is needed.
- Caveat: `_data` dispatched alone, without its `_cfg`, would read whatever parameter state the command processor
  last loaded. The param buffer is zeroed by the `_cfg` write that `update_from_scratchpad` adds to. Parts must run
  in order within an entry, which the parts mode does.

## R3: the split method

- **Fold arms: write32, CPR (`ctrlpkt_parallel`, merged enable), and CPR+multicast (`ctrlpkt_parallel_column`,
  merged enable).**
  - Build with `--data-only-entries`.
  - Run with `IRON_RECONFIG_PARTS=1` (amd-iron `SequenceUnionRunlistCallable` + `llama_npu.time_parts`). After the
    normal tokens, one token dispatches every part standalone and in schedule order: `main:init` (ctrlpkt), then
    each entry's `_cfg`, `_data`, `_clr`. Each part is timed with perf_counter around start+wait.
  - The same position then re-runs as the normal runlist, and the two tokens' logits must be bit-identical.
  - The terms, all timed standalone the same way:
    - Σ`_data`
    - Σ(`_cfg` + `_clr`)
    - `main:init`, reported on its own
- **Compute unchanged.** Σ`_data` is compared across the fold arms, paired over tokens or launches, with a
  bootstrap CI.
  - In the campaign the pairing is over parts passes; in this single indicative pass it is over entries.
  - expand and inband3332 take compute by R1 identity: the same core ELFs as write32, so the same compute. They get
    no part timing.
- **Gain from reconfiguration.** Δtoken of an arm pair (normal-runlist token, paired over tokens), set against
  ΔΣ(`_cfg` + `_clr`) of the same pair.
- **Host share.** The unattributed residual, token − Σ(all parts). It is reported and not interpreted.

## Indicative numbers (one parts pass per fold arm; the real numbers come in the campaign)

Produced by `$TMPDIR/x8_parts.sh write32 ctrlpkt_parallel ctrlpkt_parallel_column` and
`$TMPDIR/x8_parts_summary.py`.

- Conditions: validate 3/3 before and after, 0 driver complaints, no compile running.
- Per arm: rc 0, 31 normal tokens, 322/322 entries split, parts logits equal to normal logits.
- Timing: each part is dispatched standalone (start+wait), so every Σ includes one standalone dispatch per part.
- Token: the median of normal tokens 4..30.

| arm | Σ`_data` | Σ(`_cfg`+`_clr`) | `main:init` | token | residual (token − Σ all parts) |
|---|---|---|---|---|---|
| write32 | 114.86 ms | 54.18 ms | — | 116.51 ms | −52.53 ms |
| CPR (`ctrlpkt_parallel`) | 115.99 ms | 46.65 ms | 0.417 ms | 105.63 ms | −57.42 ms |
| CPR+multicast (`ctrlpkt_parallel_column`) | 116.66 ms | 46.95 ms | 0.415 ms | 105.89 ms | −58.13 ms |

For each pair (B − A), ΔΣ values are paired per entry, with a 95% bootstrap CI of the sum over the 322 entries.
Δtoken is paired per token index, with a 95% bootstrap CI of the median.

| pair | ΔΣ`_data` (compute) | Δtoken | ΔΣ(`_cfg`+`_clr`) |
|---|---|---|---|
| CPR − write32 | +1.13 ms [+0.20, +2.22] (+1.0%) | −10.65 ms [−11.06, −10.40] | −7.54 ms [−8.69, −6.35] |
| CPR+mc − write32 | +1.80 ms [+0.84, +2.89] (+1.6%) | −10.71 ms [−10.89, −10.48] | −7.23 ms [−8.37, −6.07] |
| CPR+mc − CPR | +0.66 ms [+0.33, +1.11] (+0.6%) | +0.04 ms [−0.11, +0.17] | +0.30 ms [−0.33, +0.86] |

These numbers come from one pass and are not a result.

- The residual is negative because the standalone per-part dispatches cost more than the runlist's pipelined
  ones. It is reported and not interpreted, per R3.
- ΔΣ`_data` between arms is 0.6–1.6% of Σ`_data`, with the per-entry CIs excluding 0. One pass cannot say
  whether that is compute or dispatch/order noise. The campaign's pairing over passes decides.
  - Evidence for noise: the core ELFs are the same (R1), and the `_data` TXNs have the same op sequence
    (322/322 op-kind sequences equal).
  - What does differ between the arms' `_data` TXNs are shim-row (row 0) writes: 4706 write32 and 2313
    blockwrite ops across the 322 entries. These are the shim BD and task-queue numbering, since the ctrlpkt
    overlay takes shim BDs of its own.
  - The CPR and CPR+multicast `_data` TXNs are byte-identical (322/322).
