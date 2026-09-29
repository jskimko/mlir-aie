# X8 llama: the reconfiguration / compute / host split — method and gate result

2026-09-28. mlir-aie 54a9b8812, amd-iron-ctrlpkt `ctrl-pkt-reconf-bcast-0-llama` (this task's commit), dummy model.

**Gate result: the decision gate tripped.** (b) fails for `inband3332`, and (a) holds for only 290 of the 322
entries. Step 5 stops here and no split is reported. The user picks an alternative (below).

## Proposed method (brief, Step 5)

- **Fold arms (write32, CPR, multicast).** Build them with `--data-only-entries`, then time one token part by
  part:
  - compute = Σ(`_data` − `nop`)
  - reconfiguration = Σ(`_cfg` + `_clr` − 2·`nop`)
  - host = normal-runlist token − Σ(all parts) + dispatches·`nop`
- **Shipped `expand` and `inband3332`** are one fused dispatch per token. Their compute is write32's `_data` sum
  only if their core ELFs are byte-identical to write32's. Then reconfiguration + host = token − compute.

## (a) Can IRON dispatch per-part entries? Yes, for the entries that are split

- `IRON_RECONFIG_PARTS=1` (amd-iron `iron/common/sequence.py`, `SequenceUnionRunlistCallable`) turns the mode on.
  - Each entry's `_cfg`, `_data` and `_clr`, `main:init` (ctrlpkt) and `main:nop` get their own `pyxrt.run`.
  - Runtime parameters are broadcast to the part runs too.
  - A call made with `parts_next` set dispatches the parts one by one and times each (perf_counter around
    start+wait), then samples `nop` 64 times.
- In `llama_npu.py`, after the normal tokens, one more token runs part by part. The same position then runs again
  as the normal runlist. The two tokens' logits must be bit-identical. The results go to
  `$IRON_RECONFIG_PARTS_LOG`.
- Device check (`$TMPDIR/x8_parts.sh write32`, validate 3/3 before and after, 0 driver complaints):
  - rc 0, no recompile, 31 normal tokens.
  - `parts_logits_equal_normal True`.
- **Coverage gap.** `--data-only-entries` splits 290 of the 322 write32 entries. The 32 left unsplit are
  op5_StridedCopy ×16 (`cache_offset`) and op9_Softmax ×16 (`softmax_vector_size`), the two scratchpad-parameter
  designs.
  - Their entry opens with `aiex.npu.create_scratchpad` before the load_pdi preamble. That is outside
    AIESplitDataEntries' `load_pdi* config+ data config*` shape, so the pass leaves them whole with a warning.
  - IRON dispatches them whole (`<name>:whole`). They can't be divided into reconfiguration and compute, so no
    per-token split covers the whole token.
- Numbers from the one parts token (indicative only: two `--data-only-entries` ctrlpkt builds were running on the
  CPU; 902 dispatches):

  | term | value |
  |---|---|
  | nop median (64 samples) | 51.6 µs (min 50.2, max 68.2) |
  | Σ(`_data` − nop), 290 entries | 95.1 ms |
  | Σ(`_cfg` − nop) + Σ(`_clr` − nop), 290 entries | 16.2 + 5.0 = 21.2 ms |
  | Σ(whole − nop), 32 unsplit entries | 4.1 ms (not separable) |
  | normal-runlist token, median of tokens 4..30 | 116.35 ms |
  | Σ(all parts) | 166.93 ms |
  | host by the formula: 116.35 − 166.93 + 902·0.0516 | **−4.0 ms** |

  The host term comes out negative. A standalone `nop` (start+wait, about 52 µs) costs more than one entry's
  share of dispatch inside the pipelined `pyxrt.runlist`. So "dispatch count × nop" over-subtracts, and the host
  term as defined is not a measurement of the host.

## (b) Core-ELF identity: holds for expand, fails for inband3332

Compared with `x8_core_elf.py`: the per-kernel `elfs_*/*.elf`, 103 per build.

| pair | result |
|---|---|
| expand vs write32 | 103/103 byte-identical |
| write32 vs write32 `--data-only-entries` | 103/103 byte-identical |
| expand (or write32) vs inband3332 | **3/103 byte-identical, 100 differ** |

- Diagnosis (`x8_core_sect.py`): the 100 differ only in `.symtab`/`.strtab`.
  - `.text`, `.comment` and `.stack_sizes` are byte-identical.
  - Every symbol's address, size, info, other and shndx are equal.
  - The #3332 flow names each consumer objectfifo buffer `<fifo>_relay_cons_buff_<i>`, where expand and write32
    have `<fifo>_cons_buff_<i>`.
- So the loaded program and its memory layout are the same. The byte-identity the gate asks for is not.
- Correctness (Steps 2–3) is independent of this. Each arm's logits are bit-identical to the rebuilt expand's.

## Alternatives for the user (the brief's two; no third method improvised)

1. **Device trace per kernel.** Hardware trace of core activity gives compute per kernel for every arm, fused
   ones included. It needs no core-ELF identity and no data-only split.
2. **Data-only entries on the fold arms only.** Report the part split for write32, CPR (`ctrlpkt_parallel`) and
   multicast (`ctrlpkt_parallel_column`), with no compute claim for expand and inband3332.
   - Ready to run: the three `--data-only-entries` builds under `$TMPDIR/x8/run_do/build_elf/<m>`, and
     `x8_parts.sh <m>`.
   - Open items:
     - the 32 unsplit scratchpad-parameter entries: a split-pass extension to accept a leading
       `create_scratchpad`, or report them as an unsplit "whole" term;
     - the negative host term: the per-dispatch floor inside a runlist is not the standalone nop.

Two decisions go to the user:

- Whether expand's compute may take write32's `_data`. Expand passes (b): 103/103 byte-identical.
- Whether inband3332's symbol-name-only difference counts as "compute unchanged" for P9. Only the user can
  relax the gate to that.
