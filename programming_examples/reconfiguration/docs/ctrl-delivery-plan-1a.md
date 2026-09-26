<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Delivery cleanup, Plan 1a: the sync-satisfiability tool and G3 (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the offline safety tool every later cleanup item is gated on (`sync_sat.py`), shown green on every
shipped arm, and then G3: the overlay's shim-mux enable no longer re-emitted per configuration, with the
overlay-seeded fold that keeps the control trunk's bit, verified offline and passed on device, rungs first, llama
last.

**Scope:** Plan 1a only, as the spec's "Order and decomposition" item 1 defines it. Follow-ons, each its own plan:
- Plan 1b: G2 (its `AIELegalizeControlPacket` refusal first, then the elision recounted on post-G3 artifacts), G4
  (after its classification table), K1.
- Plan 2: span (S1 as a knob with its paired measurement, the S3 investigation, S4 after its budget checks, S2's
  resource-dependency check and merge).
- Plan 3: G1 (the precondition checker, then the opt-in merge).
- Independent tracks: H1 (amd-iron) and V1-V6; the N4 spec after these.

**Architecture:**
- **Decoders.** Three small modules in rung 19's `tools/`:
  - `txn_decode.py` decodes the TXN, moved from the coverage audit's scratch `txn.py`.
  - `cdo_decode.py` decodes the PDIs a TXN loads, from their CDOs, masked records kept.
  - `regmap.py` holds register offsets, fields and DEFVALs parsed from aie-rt's `xaie2pgbl_params.h`, and the
    controller-id rule re-derived from `AIETargetModel.cpp`.
- **Model.** `sync_model.py` turns one build into ordered events per entry: host writes, shim pushes with their BD
  chains, the payload writes of each control push resolved to tiles, syncs and LOAD_PDIs.
- **Checker.** `sync_sat.py` runs on that model:
  - a token layer;
  - a register layer (value sets, both landing orders, both firmware LOAD_PDI models);
  - the host/payload overlap report;
  - the FT5 seed cross-check;
  - an image-diff mode for G3.
- **Identity.** `stream_diff.py` checks G3's whole-stream identity.
- **G3 in the compiler.** Four steps, each measured before the next:
  - a tag on the overlay's shim-mux connect in `AIECreatePathFindFlows`;
  - the overlay seed computed from `@ctrl_pkt_overlay` and exported as `ctrl_pkt_overlay_seed.json`;
  - the seed laid under the three block-sharing control-packet conversions' fold;
  - the skip in `AIERT`'s `ShimMux` loop.
- **Host.** Rung 20's host gains `--entries A,B,A` for G3's three-entry device case.

**Tech Stack:** Python 3 (unittest), C++17 (MLIR passes, `AIERT`, the rung 20 XRT host), lit/FileCheck, GNU make,
XRT and `xrt-smi`.

**Spec:** `programming_examples/reconfiguration/docs/ctrl-delivery-cleanup-spec.md` (commit `e8e0fe47a`):
- "Hardware-safety gate" (steps 1 and 2, the scope table);
- "G3";
- "Order and decomposition", item 1;
- "Constraints", "Verification and measurement", "Falsifiers".

Reviews: `.superpowers/sdd/ctrl-mcast-plan-a0/cleanup-spec-review*.md`. Parent constraints:
`xcol-multicast-spec.md` §5 and §6.

## Global Constraints

- **Environment.** Every shell starts with `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh`, which
  sets `TMPDIR=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp`. Scratch files go under `$TMPDIR`. The repo is
  `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie`, branch `ctrl-pkt-reconf-bcast-0`. Paths below are
  relative to it unless absolute. `T` = `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools`.
- **Toolchain:** `ninja -C build install > $TMPDIR/c_ninja_<task>.log 2>&1`. Builds must postdate
  `install/bin/aie-opt` and `install/bin/aiecc`.
- **Lit suite:**
  - The suite command is `lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE
    build/test/dialect/AIEX build/test/aiecc`.
  - Its baseline, L0, is measured in Task 0.
  - New lit tests go under `test/dialect/AIE` or `test/dialect/AIEX`, which the suite runs. `test/Passes` is not
    in the suite.
- **Tools suite:** `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools`.
  - It was 75 OK at `20e72a66e`. T0 is re-measured in Task 0.
  - New tests live in `$T/test_sync_sat.py`. `test_tools.py` star-imports them, so the command is unchanged.
- **Before every commit:** `pre-commit run --hook-stage pre-push --files <changed files>`. Commit messages are a
  subject line only, with no AI trailer.
- **Device safety** (spec "Hardware-safety gate", parent §5):
  - A predicted hang (`sync_sat.py` RED, or a gate red) means no device run.
  - `xrt-smi validate` runs to a file before and after every device batch, and must give 3 PASSED.
  - The kernel log is captured before and after each batch with `journalctl -k -b --no-pager > <file>`. `dmesg` is
    not readable by this user (verified 2026-09-25); `journalctl -k` is the kernel log.
  - Never pipe a device command. That means no `| head`, `grep -m`, `timeout` or `sed` on `xrt-smi`, `test.exe` or
    `llama_npu.py`. Redirect to a file and filter the file.
- **A device run** is a `make ... all` that prints no `==>` line, followed by the `./test.exe` command that
  `make -n ... run` prints, started directly in the build dir. Never `make run`.
- **Failures:**
  - A failed arm gets one re-run: a pass then is INTERMITTENT, and a second failure stops the batch.
  - There is no device reset; a wedge means a reboot.
  - First runs of an emitted change are scheduled when the user says a reboot is acceptable.
- **Order:**
  - Within every batch, a design's serial (`ps0`) arm runs before its shim-parallel (`ps1`) arm.
  - Shim-parallel runs only where `wormhole.py` is SAFE.
  - Never llama first. The rung hosts with `--timeout MS` come first.
  - A first run is one entry with `--timeout`, validate and the kernel log before and after.
- **Default power mode only.** Never propose, request or run `xrt-smi configure --pmode`. Latency is reported, not
  gated: interleaved, paired, under the frozen protocol (rung 17 README "Frozen latency protocol (A0)": `WARMUP=20
  ITERS=30`, q10 for shim-parallel arms).
- **Identity is a measurement:**
  - `$T/artifact_diff.py` (or a `cmp` of the `.bin` files for llama) lists every build a change touches.
  - Each changed build is explained, gated and device-run. An unexplained change is a defect.
  - A G3 comparison is always `c0_<name>` against `g3_<name>`: the same arm, the same flags, before and after. Never
    an `off` sibling.
- **Done means a device PASS** on every changed arm. Offline gates only admit an arm to the device.
- **`sync_sat.py`'s red is a finding.** It is resolved or scoped in writing, never tuned away. Its green is necessary,
  not sufficient (spec scope table).

## Review Focus

1. **A TXN opcode or CDO record the decoders do not model** (MERGE_SYNC 0x84, BLOCKSET, CONFIG_SHIMDMA_BD; CDO DMA
   write 0x105) must fail loudly, naming it, never be skipped. A skipped push or sync would make the tool green on a
   hang. Pinned in Task 1 (`test_txn_unmodelled_opcode_fails`) and Task 2 (`test_cdo_unmodelled_record_fails`).
2. **A control BD whose word is set at run time** (UPDATE_REG) or a push of a BD with no BD blockwrite before it must
   stop the model: the payload range would otherwise be guessed. Pinned in Task 4
   (`test_runtime_bd_and_missing_bd_refused`).
3. **A sync covering several columns** (`ncol` > 1: the encoding allows it, and V1 may use it) must consume one
   token per column it covers, not one in all. Pinned in Task 5 (`test_sync_ncol_expands`).
4. **A build dir that was moved or copied.** The JSON and the `.bif` keep absolute paths from the original build.
   The model must resolve files by basename inside the `.prj`, or it silently reads a different build. Pinned in
   Task 4 (`test_model_resolves_by_basename`).
5. **`--entries` naming a class twice, or a class with no reference.** A repeated class shares one set of buffers
   and must be re-poisoned before each of its dispatches; otherwise a stale output from the first `A` passes for
   the third. A missing reference must be rc 2 before the device opens. Pinned in Task 9 (pre-device checks, and
   the step lambda poisons before every dispatch).

---

## Files

| file | responsibility | task |
|---|---|---|
| `$T/txn_decode.py` (new) | TXN bytes <-> ops; `tile_of(addr)` | 1 |
| `$T/cdo_decode.py` (new) | CDO v2 records; a PDI id resolved to its records via the JSON `PDIs` list and its `.bif` | 2 |
| `$T/regmap.py` (new) | register offsets, fields, DEFVALs (aie-rt header); shim DMA/mux constants; `controller_id` | 3 |
| `$T/sync_model.py` (new) | one build -> `Model` of ordered per-entry events | 4 |
| `$T/sync_sat.py` (new) | token layer, register layer, overlap report, seed check, image diff, CLI | 5-8 |
| `$T/stream_diff.py` (new) | control-packet stream alignment; G3 whole-stream identity; FG3 residue count | 8 |
| `$T/test_sync_sat.py` (new), `$T/test_tools.py` | tests; `test_tools` star-imports `test_sync_sat` | 1-8 |
| `$T/sbx_model.py` | `schedule(..., ordered=)`: NO-TOKEN accepts a token-less push the token layer proves ordered | 5 |
| `programming_examples/reconfiguration/20-decode-union/test.cpp`, `Makefile` | `--entries A,B,...` / `ENTRIES=` | 9 |
| `lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp` | the shim-mux connect tagger | 11 |
| `include/aie/Conversion/AIEToConfiguration/AIEToConfiguration.h`, `lib/Conversion/AIEToConfiguration/AIEToConfiguration.cpp` | `computeCtrlPktOverlaySeed`; the seed threaded into the three conversions | 12, 13 |
| `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td`, `lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp` | `overlay-seed-file` option; seed computed once, exported, passed | 12, 13 |
| `tools/aiecc/IRTransforms.h`, `tools/aiecc/aiecc.cpp` | aiecc sets `overlay-seed-file=<workdir>/ctrl_pkt_overlay_seed.json` | 12 |
| `lib/Targets/AIERT.cpp` | the `ShimMux` loop skips tagged connects under `skipCtrlPktOverlay` | 14 |
| `test/dialect/AIE/ctrl_pkt_shim_mux_tag.mlir`, `test/dialect/AIE/ctrl_pkt_shim_mux_tag_chan.mlir`, `test/dialect/AIEX/ctrl_pkt_overlay_seed_domain.mlir`, `test/dialect/AIEX/ctrl_pkt_overlay_seeded_fold.mlir`, `test/dialect/AIEX/ctrl_pkt_overlay_mux_skip.mlir` (new) | G3 lit tests | 11-14 |
| rung 17/18/19/20 READMEs; vault lab note | records | 10, 19 |

---

### Task 0: baselines, toolchain snapshot, the arm list and its baseline builds

**Files:** none in any repo; `$TMPDIR/c_ledger.md` (the plan's ledger) and `$TMPDIR/c1_arms.txt`.

**Interfaces:**
- Produces:
  - `$TMPDIR/c1_arms.txt`: the plan's arm list, one `<rung> <name> <make flags>` per line (whole-line `#` comments
    only).
  - `c0_<name>` baseline builds of every arm, built with the pre-change toolchain.
  - The baselines L0 (lit) and T0 (tools).
  - `$TMPDIR/aie-opt.c0base`, `$TMPDIR/aiecc.c0base`.
  - `rdir`, the rung-to-directory shell function used by every later build loop.

- [ ] **Step 1: Suites and the toolchain snapshot.**

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
git log --oneline -1; git status --short | grep -v '^??' | head -5
cp install/bin/aie-opt $TMPDIR/aie-opt.c0base; cp install/bin/aiecc $TMPDIR/aiecc.c0base
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX build/test/aiecc > $TMPDIR/c0_lit.log 2>&1; tail -n 6 $TMPDIR/c0_lit.log
(cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/c0_tools.log 2>&1; tail -n 3 $TMPDIR/c0_tools.log)
df -h /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0 | tail -1
```

  Expected:
  - HEAD is the plan commit, and no tracked file is modified.
  - Lit gives Total Discovered = L0, with PASS, XFAIL and UNSUPPORTED counts and 0 FAIL.
  - Tools give `Ran T0 tests ... OK` (75 at `20e72a66e`; any change since is recorded, not fixed here).
  - At least 450 GB free: the llama rebuild in Task 15 keeps 6 baseline arms (~192 GB) beside 6 new ones.
  - Write L0, T0, the free space and the HEAD commit to `$TMPDIR/c_ledger.md` under `## Task 0`.

- [ ] **Step 2: Write the arm list.**
  - It holds Phase B1's 54-line multicast regression list verbatim, plus every `off` arm and rungs 18 and 20.
  - G3 changes every ctrl-pkt build (spec G3 "every ctrl-pkt build is device-run"), so `off` is in.

```bash
{ echo "# Phase B1's multicast regression list (b1_regress.txt), verbatim"
  grep -v '^#' $TMPDIR/b1_regress.txt
  cat <<'EOF'
# rung 17 off
17 r17_c2_off_ps0 COLS=2 CTRL_MCAST=off PARALLEL_SHIMS=0
17 r17_c2_off_ps1 COLS=2 CTRL_MCAST=off PARALLEL_SHIMS=1
17 r17_c4_off_ps0 COLS=4 CTRL_MCAST=off PARALLEL_SHIMS=0
17 r17_c4_off_ps1 COLS=4 CTRL_MCAST=off PARALLEL_SHIMS=1
17 r17_c8_off_ps0 COLS=8 CTRL_MCAST=off PARALLEL_SHIMS=0
17 r17_c8_off_ps1 COLS=8 CTRL_MCAST=off PARALLEL_SHIMS=1
# rung 19 off (README: `CLASS=dma FANOUT=4 NUM=4 CTRL_MCAST=off`, `COLS=2 NUM=2 CTRL_MCAST=off`)
19 r19_dma_f4_off_ps0 CLASS=dma FANOUT=4 NUM=4 CTRL_MCAST=off PARALLEL_SHIMS=0
19 r19_dma_f4_off_ps1 CLASS=dma FANOUT=4 NUM=4 CTRL_MCAST=off PARALLEL_SHIMS=1
19 r19_c2_off_ps0 COLS=2 NUM=2 CTRL_MCAST=off PARALLEL_SHIMS=0
19 r19_c2_off_ps1 COLS=2 NUM=2 CTRL_MCAST=off PARALLEL_SHIMS=1
# rung 18 8x4 (README: pr_<mode>_ps<p>)
18 r18_off_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=0
18 r18_off_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=off PARALLEL=1
18 r18_column_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=column PARALLEL=0
18 r18_column_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=column PARALLEL=1
18 r18_span_ps0 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=span PARALLEL=0
18 r18_span_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=span PARALLEL=1
# rung 20 union (README: u_<mode>_ps<s>)
20 r20_off_ps0 MODE=off PARALLEL_SHIMS=0
20 r20_off_ps1 MODE=off PARALLEL_SHIMS=1
20 r20_column_ps0 MODE=column PARALLEL_SHIMS=0
20 r20_column_ps1 MODE=column PARALLEL_SHIMS=1
20 r20_span_ps0 MODE=span PARALLEL_SHIMS=0
20 r20_span_ps1 MODE=span PARALLEL_SHIMS=1
EOF
} > $TMPDIR/c1_arms.txt
grep -vc '^#' $TMPDIR/c1_arms.txt
```

  Expected: 76 arm lines.

- [ ] **Step 3: Build every baseline** four at a time with the current toolchain. `rdir` is defined the same way in
  every later build loop.

```bash
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
export -f rdir
grep -v '^#' $TMPDIR/c1_arms.txt | xargs -P4 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=c0_$1 "${@:2}" all > $TMPDIR/c0_build_$1.log 2>&1; echo "$1 rc=$?"' \
  > $TMPDIR/c0_build_rc.txt
grep -c 'rc=0' $TMPDIR/c0_build_rc.txt; grep -v 'rc=0' $TMPDIR/c0_build_rc.txt
```

  Expected:
  - 76 `rc=0`.
  - An arm that fails to build is a finding. Record its log's error line in the ledger and drop it from
    `c1_arms.txt` with a `#` comment naming the reason. It is not silently omitted.

- [ ] **Step 4: Llama baselines.** The six ctrl-pkt arms under `$TMPDIR/llama_run/build_elf/<m>` are the
  baselines if they postdate the toolchain. Keep a copy of the `expand` arm (the top-level files of `build_elf/`).

```bash
cd $TMPDIR/llama_run/build_elf
for m in ctrlpkt ctrlpkt_column ctrlpkt_span ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do
  [ $m/fused_op.elf -nt /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/install/bin/aiecc ] && echo "$m newer" || echo "$m OLDER"; done
mkdir -p ../build_elf_c0/expand && cp -a fused_op.elf fused_op_fused.mlir.d ../build_elf_c0/expand/
ls $TMPDIR/llama_logits_expand.npy
```

  Expected:
  - Six `newer`. An `OLDER` arm is rebuilt now, with the Task 15 Step 6 command, before anything changes.
  - The expand copy exists, and so does the reference logits file.
  - Ledger it.

- [ ] **Step 5: Device health, no runs.** Run `xrt-smi validate > $TMPDIR/c0_validate.log 2>&1; grep -ac PASSED
  $TMPDIR/c0_validate.log`. Expected: 3. Ledger it.

### Task 1: the TXN decoder, moved into the repo

**Files:**
- Create: `$T/txn_decode.py`, `$T/test_sync_sat.py`
- Modify: `$T/test_tools.py` (append the star import)

**Interfaces:**
- Produces:
  - `txn_decode.Op` is a frozen dataclass with fields `kind`, `addr`, `value`, `mask`, `data`, `arg`, `plus`,
    `sync`, `pdi` and `raw`. `kind` is one of `W BW MW SYNC PATCH LOADPDI SCRATCH UPDREG PREEMPT`, and
    `sync = (col, row, dir, chan, ncol, nrow)`.
  - `decode(b: bytes) -> tuple[tuple[int, ...], list[Op]]` returns the 4-word header and the ops.
  - `decode_file(path) -> list[Op]`.
  - `encode(header, ops) -> bytes` is the inverse (recomputes op count and byte size).
  - `tile_of(addr) -> (col, row, offset)`.

- [ ] **Step 1: Write the failing tests** in the new `$T/test_sync_sat.py`:

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Tests for sync_sat.py and its decoders/model (spec: ctrl-delivery-cleanup-spec.md, "Hardware-safety gate").
# Star-imported by test_tools.py, so the tools suite command is unchanged. Artifact tests read the fixtures named
# by XCOL_FIXTURES / XCOL_R17 and the llama builds (XCOL_LLAMA, else $TMPDIR/llama_run/build_elf), and FAIL --
# never skip -- when those are missing.
import glob
import os
import struct
import unittest

from test_tools import r17, run

import txn_decode


class Txn(unittest.TestCase):
    def test_txn_roundtrip_fixture(self):
        bins = glob.glob(f"{r17('column')}/npu_insts_*.bin")
        self.assertTrue(bins)
        for b in bins:
            raw = open(b, "rb").read()
            self.assertEqual(txn_decode.encode(*txn_decode.decode(raw)), raw, b)

    def test_txn_fixture_content(self):
        ops = txn_decode.decode_file(f"{r17('column')}/npu_insts_full_elf_main_sequence.bin")
        kinds = {o.kind for o in ops}
        self.assertLessEqual(kinds, {"W", "BW", "MW", "SYNC", "PATCH"})
        queue = [o for o in ops if o.kind == "W" and txn_decode.tile_of(o.addr)[2] in (0x1D204, 0x1D20C, 0x1D214, 0x1D21C)]
        self.assertTrue(queue)
        self.assertIn((0, 0, 1, 0, 1, 1), [o.sync for o in ops if o.kind == "SYNC"])

    def test_txn_unmodelled_opcode_fails(self):  # Review Focus 1: MERGE_SYNC (0x84) is not modelled
        raw = struct.pack("<5I", 0x06040100, 0x108, 1, 20, 0x84)
        with self.assertRaisesRegex(ValueError, "unknown TXN opcode 0x84"):
            txn_decode.decode(raw)
```

  Append to the end of `$T/test_tools.py`:

```python
# sync_sat.py's tests live beside it; imported here so `python3 -m unittest test_tools` runs them too.
from test_sync_sat import *  # noqa: E402,F401,F403
```

- [ ] **Step 2: Run them.** Run the tools suite. Expected: import error `No module named 'txn_decode'`.

- [ ] **Step 3: Implement `$T/txn_decode.py`.**
  - It is the coverage audit's `$TMPDIR/audit/cov/txn.py`, completed with field names, `raw` and `encode`.
  - The layouts are those of `include/aie/Runtime/TxnEncoding.h`: write32 6 words, maskwrite32 7 words, sync 4
    words, address_patch 12 words, blockwrite 4 + n words.

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""TXN control-code decoder (the ELF's .ctrltext, npu_insts_full_elf_*.bin), moved from the coverage audit's
scratch txn.py. Layouts: include/aie/Runtime/TxnEncoding.h. An opcode not modelled here is an error, never
skipped: a skipped push or sync would make sync_sat green on a hang. encode() is decode()'s inverse, for
planted cases."""
import dataclasses
import struct

HEADER_WORDS = 4  # [2] = op count, [3] = stream size in bytes


@dataclasses.dataclass(frozen=True)
class Op:
    kind: str
    addr: int = 0
    value: int = 0
    mask: int = 0
    data: tuple = ()
    arg: int = -1
    plus: int = 0
    sync: tuple = ()  # (col, row, dir, chan, ncol, nrow); dir 0 = S2MM, 1 = MM2S
    pdi: int = -1
    raw: tuple = ()


def tile_of(addr):
    return (addr >> 25) & 0x7F, (addr >> 20) & 0x1F, addr & 0xFFFFF


def _one(w, i):
    op = w[i] & 0xFF
    if op == 0x00:
        return 6, Op("W", addr=w[i + 2], value=w[i + 4])
    if op == 0x01:
        n = w[i + 3] // 4
        return n, Op("BW", addr=w[i + 2], data=tuple(w[i + 4 : i + n]))
    if op == 0x03:
        return 7, Op("MW", addr=w[i + 2], value=w[i + 4], mask=w[i + 5])
    if op == 0x80:
        a, c = w[i + 2], w[i + 3]
        s = ((a >> 16) & 0xFF, (a >> 8) & 0xFF, a & 0xFF, (c >> 24) & 0xFF, (c >> 16) & 0xFF, (c >> 8) & 0xFF)
        return 4, Op("SYNC", sync=s)
    if op == 0x81:
        return 12, Op("PATCH", addr=w[i + 6], arg=w[i + 8], plus=w[i + 10])
    if op == 0x08:
        return 4, Op("LOADPDI", pdi=w[i] >> 16)
    if op == 0x0A:
        return 4, Op("SCRATCH")
    if op == 0x0C:
        return 3, Op("UPDREG", addr=w[i + 2])
    if op == 0x06:
        return 1, Op("PREEMPT")
    raise ValueError(f"unknown TXN opcode 0x{op:x} at word {i}")


def decode(b):
    if len(b) % 4:
        raise ValueError(f"TXN length {len(b)} is not a multiple of 4")
    w = struct.unpack(f"<{len(b) // 4}I", b)
    header, i, ops = w[:HEADER_WORDS], HEADER_WORDS, []
    for _ in range(w[2]):
        n, o = _one(w, i)
        ops.append(dataclasses.replace(o, raw=tuple(w[i : i + n])))
        i += n
    if i != len(w):
        raise ValueError(f"{len(w) - i} words after the header's {w[2]} ops")
    return header, ops


def decode_file(path):
    return decode(open(path, "rb").read())[1]


def encode(header, ops):
    body = [x for o in ops for x in o.raw]
    h = list(header)
    h[2], h[3] = len(ops), 4 * (HEADER_WORDS + len(body))
    return struct.pack(f"<{len(h) + len(body)}I", *h, *body)
```

- [ ] **Step 4: Run the tools suite.** Expected: T0 + 3 tests, OK.

- [ ] **Step 5: Commit.** Run pre-commit on the three files, then commit
  `reconfig: txn_decode -- the TXN decoder moved into rung 19 tools`.

### Task 2: the CDO decoder and PDI resolution (FT6)

**Files:**
- Create: `$T/cdo_decode.py`
- Test: `$T/test_sync_sat.py`

**Interfaces:**
- Consumes: `txn_decode.tile_of`.
- Produces:
  - `cdo_decode.Record = namedtuple("Record", "kind addr mask value")`, where `kind` is `"W"` (mask 0xFFFFFFFF) or
    `"MW"`.
  - `decode(b: bytes) -> list[Record]`.
  - `pdi_records(prj, pdi_id) -> list[Record]`, over every CDO of the PDI in `.bif` order.
  - `overlay_mux(records) -> dict[col, (mask, value)]`, the masked records on shim Mux_Config (0x1F000).
  - `mux_ok(records, cols) -> bool`, true iff every column in `cols` has (0xC00, 0x400). This is FT6's check.

- [ ] **Step 1: Write the failing tests** (append to `test_sync_sat.py`; add `import re`, `import cdo_decode` to its
  imports):

```python
def overlay_shim_cols(prj):
    seg = open(f"{prj}/input_physical.mlir").read().split("aie.device(npu2) @ctrl_pkt_overlay {")[1]
    seg = seg.split("aie.device(npu2)")[0]
    return {int(c) for c in re.findall(r"aie\.tile\((\d+), 0\)", seg)}


class Cdo(unittest.TestCase):
    def test_ft6_overlay_mux_records(self):
        # FT6: every shim of the overlay CDO carries Mux_Config as (mask 0xC00, value 0x400); a planted change in
        # one column must turn the check red.
        prj = r17("column")
        recs = cdo_decode.pdi_records(prj, 3)
        cols = overlay_shim_cols(prj)
        self.assertTrue(cols)
        self.assertTrue(cdo_decode.mux_ok(recs, cols))
        c = sorted(cols)[len(cols) // 2]
        planted = [r._replace(value=0) if r.kind == "MW" and r.addr == (c << 25) | 0x1F000 else r for r in recs]
        self.assertFalse(cdo_decode.mux_ok(planted, cols))

    def test_cdo_unmodelled_record_fails(self):  # Review Focus 1: a DMA write (0x105) is not modelled
        raw = struct.pack("<9I", 4, 0x004F4443, 0x200, 4, 0, 0x00030105, 0, 0x1F000, 1)
        with self.assertRaisesRegex(ValueError, "unmodelled CDO record 0x105"):
            cdo_decode.decode(raw)

    def test_pdi_unresolved_id_fails(self):
        with self.assertRaisesRegex(SystemExit, "LOAD_PDI id 99 is not in the PDIs list"):
            cdo_decode.pdi_records(r17("column"), 99)
```

  The fixture's overlay PDI id is 3: rung 17's JSON has `ctrl_pkt_overlay.pdi` as id 3. Confirm with `grep -A1
  ctrl_pkt_overlay.pdi <fixture>/ctrl_pkt_overlay_config.json`. If the id differs, use the JSON's id.

- [ ] **Step 2: Run them.** Expected: `No module named 'cdo_decode'`.

- [ ] **Step 3: Implement `$T/cdo_decode.py`.** The format was verified on
  `cdo_ctrl_pkt_overlay/ctrl_pkt_overlay_aie_cdo_init.bin`:
  - The header is 5 words: word 0 = 4, word 1 = `CDO\0`, word 2 = version 0x200, word 3 = record words, word 4 =
    checksum.
  - A record header has the id in bits 15:0 and the length in bits 23:16. Length 255 means the next word holds the
    length.
  - The overlay's records are 0x108 (addr_hi, addr_lo, value), 0x107 (addr_hi, addr_lo, mask, value) and one
    zero-length 0x111.

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""CDO v2 decoder for the PDIs a TXN loads (bootgen/cdoutil are not available here). A record is a full write
(0x108: addr_hi, addr_lo, value) or a masked write (0x107: addr_hi, addr_lo, mask, value); 0x111 records are
skipped by their length; any other id is an error. A PDI id is resolved through the build's
ctrl_pkt_overlay_config.json PDIs list (loud on an unresolved id) to bif_<name>.bif, whose CDO files are read in
bif order from cdo_<name>/ inside the .prj (by basename: builds are moved and copied)."""
import json
import os
import re
import struct
from collections import namedtuple

import txn_decode

Record = namedtuple("Record", "kind addr mask value")
MAGIC = 0x004F4443  # "CDO\0"


def decode(b):
    w = struct.unpack(f"<{len(b) // 4}I", b)
    if len(w) < 5 or w[1] != MAGIC:
        raise ValueError("not a CDO v2 stream (magic)")
    if len(w) - 5 != w[3]:
        raise ValueError(f"CDO length word {w[3]} != {len(w) - 5} record words")
    i, out = 5, []
    while i < len(w):
        h = w[i]
        rid, n = h & 0xFFFF, (h >> 16) & 0xFF
        if n == 0xFF:
            i += 1
            n = w[i]
        a = w[i + 1 : i + 1 + n]
        if rid == 0x108 and n == 3:
            if a[0]:
                raise ValueError("CDO address above 4 GiB")
            out.append(Record("W", a[1], 0xFFFFFFFF, a[2]))
        elif rid == 0x107 and n == 4:
            if a[0]:
                raise ValueError("CDO address above 4 GiB")
            out.append(Record("MW", a[1], a[2], a[3]))
        elif rid != 0x111:
            raise ValueError(f"unmodelled CDO record 0x{rid:x} (length {n}) at word {i}")
        i += 1 + n
    return out


def pdi_records(prj, pdi_id):
    cfg = json.load(open(f"{prj}/ctrl_pkt_overlay_config.json"))["xrt-kernels"][0]
    pdis = {p["id"]: p["PDI_file"] for p in cfg["PDIs"]}
    if pdi_id not in pdis:
        raise SystemExit(f"{prj}: LOAD_PDI id {pdi_id} is not in the PDIs list {sorted(pdis)}")
    name = os.path.basename(pdis[pdi_id])[: -len(".pdi")]
    files = re.findall(r"file=(\S+)", open(f"{prj}/bif_{name}.bif").read())
    recs = []
    for f in files:
        recs += decode(open(f"{prj}/cdo_{name}/{os.path.basename(f)}", "rb").read())
    return recs


def overlay_mux(records):
    out = {}
    for r in records:
        c, row, off = txn_decode.tile_of(r.addr)
        if r.kind == "MW" and row == 0 and off == 0x1F000:
            out[c] = (r.mask, r.value)
    return out


def mux_ok(records, cols):
    m = overlay_mux(records)
    return all(m.get(c) == (0xC00, 0x400) for c in cols)
```

- [ ] **Step 4: Run the tools suite.** Expected: T0 + 6, OK. FT6 is shown red on its plant, inside the test.

- [ ] **Step 5: Commit** `reconfig: cdo_decode -- CDO v2 records of the loaded PDIs (FT6)`.

### Task 3: the register map and the controller-id rule

**Files:**
- Create: `$T/regmap.py`
- Test: `$T/test_sync_sat.py`

**Interfaces:**
- Produces:
  - `regmap.tile_type(row) -> "shim" | "mem" | "core"` (npu2: row 0, row 1, rows 2-5).
  - `registers(tt) -> dict[offset, name]` (names without the `XAIE2PGBL_<T>_MODULE_` prefix).
  - `reg_mask(tt, off) -> int`, the register's defined bits (its `_MASK` macro), 0xFFFFFFFF if unknown.
  - `fields(tt, off) -> dict[field, (mask, defval << lsb)]`.
  - `defval(tt, off) -> int`, the OR of the field DEFVALs. It is 0 for an unknown register: a labelled assumption.
  - `is_switch_reg(tt, off) -> bool`.
  - Constants `MUX = 0x1F000`, `DEMUX = 0x1F004`, `QUEUE_TOKEN = 0x80000000`, `QUEUE_START_BD = 0xF` and
    `CONTROLLER_ID_MASK = 0xFF00`.
  - `shim_ctrl(dir, chan)` and `shim_queue(dir, chan)`, with dir 0 = S2MM and 1 = MM2S.
  - `controller_id(col, row, rows=6, column_wise=True) -> int`.

- [ ] **Step 1: Write the failing tests** (add `import regmap` and `import txn_decode` is already there):

```python
class RegMap(unittest.TestCase):
    def test_shim_registers(self):
        self.assertEqual(regmap.registers("shim")[0x1D214], "DMA_MM2S_0_TASK_QUEUE")
        self.assertEqual(regmap.registers("shim")[0x1F000], "MUX_CONFIG")
        self.assertEqual(regmap.shim_ctrl(1, 0), 0x1D210)
        self.assertEqual(regmap.shim_queue(0, 1), 0x1D20C)
        f = regmap.fields("shim", regmap.MUX)
        self.assertEqual(set(f), {"SOUTH2", "SOUTH3", "SOUTH6", "SOUTH7"})
        self.assertEqual(f["SOUTH3"][0], 0xC00)
        self.assertEqual(regmap.defval("shim", 0x1D210), 0)
        self.assertTrue(regmap.is_switch_reg("core", 0x3F000))
        self.assertFalse(regmap.is_switch_reg("shim", regmap.MUX))

    def test_controller_id_rule(self):
        # AIETargetModel.cpp:116-150: column-wise ids from kValidTileIds[0] up to 6 rows, sequential above.
        self.assertEqual(regmap.controller_id(3, 0), 15)
        self.assertEqual(regmap.controller_id(5, 2), 27)
        self.assertEqual(regmap.controller_id(1, 7, rows=8), 7)

    def test_controller_id_matches_host_maskwrites(self):
        ops = txn_decode.decode_file(f"{r17('column')}/npu_insts_full_elf_main_sequence.bin")
        mws = [o for o in ops if o.kind == "MW" and txn_decode.tile_of(o.addr)[2] in (0x1D210, 0x1D218)]
        self.assertTrue(mws)
        for o in mws:
            c = txn_decode.tile_of(o.addr)[0]
            self.assertEqual(o.value & o.mask, (regmap.controller_id(c, 0) << 8) & o.mask)
```

- [ ] **Step 2: Run them.** Expected: `No module named 'regmap'`.

- [ ] **Step 3: Implement `$T/regmap.py`.**

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Register offsets, fields and reset values of npu2 tiles, parsed from aie-rt's xaie2pgbl_params.h (a register
macro NAME has NAME_WIDTH and no NAME_LSB; its fields are NAME_<F>_LSB / _MASK / _DEFVAL), and the controller-id
rule of AIETargetModel::getTileToControllerIdMap, re-derived (kValidTileIds is parsed from the .cpp)."""
import functools
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "../../../.."))
HEADER = f"{REPO}/third_party/aie-rt/driver/src/global/xaie2pgbl_params.h"
TARGET_MODEL = f"{REPO}/lib/Dialect/AIE/IR/AIETargetModel.cpp"
PREFIX = {"shim": "XAIE2PGBL_NOC_MODULE_", "mem": "XAIE2PGBL_MEM_TILE_MODULE_", "core": "XAIE2PGBL_CORE_MODULE_"}
SUFFIX = ("_LSB", "_MASK", "_WIDTH", "_DEFVAL", "_MSB")
MUX, DEMUX = 0x1F000, 0x1F004
QUEUE_TOKEN, QUEUE_START_BD = 0x80000000, 0xF
CONTROLLER_ID_MASK = 0xFF00


def tile_type(row):
    return "shim" if row == 0 else "mem" if row == 1 else "core"


def shim_ctrl(d, chan):
    return 0x1D200 + 0x10 * d + 8 * chan


def shim_queue(d, chan):
    return shim_ctrl(d, chan) + 4


@functools.lru_cache(maxsize=None)
def _defs():
    return {
        m.group(1): int(m.group(2), 0)
        for m in re.finditer(r"^#define (XAIE2PGBL_\w+)\s+(0x[0-9A-Fa-f]+|\d+)", open(HEADER).read(), re.M)
    }


@functools.lru_cache(maxsize=None)
def _regs(tt):
    d, p = _defs(), PREFIX[tt]
    return {
        v: k[len(p) :]
        for k, v in d.items()
        if k.startswith(p) and not k.endswith(SUFFIX) and k + "_WIDTH" in d and k + "_LSB" not in d
    }


def registers(tt):
    return _regs(tt)


def reg_mask(tt, off):
    name = _regs(tt).get(off)
    return _defs().get(PREFIX[tt] + name + "_MASK", 0xFFFFFFFF) if name else 0xFFFFFFFF


@functools.lru_cache(maxsize=None)
def fields(tt, off):
    name = _regs(tt).get(off)
    if not name:
        return {}
    d, base, regs = _defs(), PREFIX[tt] + name + "_", set(_regs(tt).values())
    out = {}
    for k, lsb in d.items():
        if k.startswith(base) and k.endswith("_LSB"):
            f = k[len(base) : -len("_LSB")]
            if name + "_" + f in regs:
                continue
            out[f] = (d[base + f + "_MASK"], d.get(base + f + "_DEFVAL", 0) << lsb)
    return out


def defval(tt, off):
    v = 0
    for _, dv in fields(tt, off).values():
        v |= dv
    return v


@functools.lru_cache(maxsize=None)
def is_switch_reg(tt, off):
    name = _regs(tt).get(off, "")
    return name.startswith("STREAM_SWITCH_") and ("MASTER_CONFIG" in name or "SLAVE_CONFIG" in name or "_SLOT" in name)


@functools.lru_cache(maxsize=None)
def _valid_tile_ids():
    body = re.search(r"kValidTileIds\[\d+\]\[\d+\] = \{(.*?)\};", open(TARGET_MODEL).read(), re.S).group(1)
    return [[int(x) for x in re.findall(r"\d+", row)] for row in re.findall(r"\{([^{}]*)\}", body)]


def controller_id(col, row, rows=6, column_wise=True):
    if rows <= 6:
        ids = _valid_tile_ids()
        return ids[0][row] if column_wise else ids[col][row]
    if not column_wise:
        raise ValueError("more than 6 rows needs column-wise unique ids")
    return row
```

- [ ] **Step 4: Run the tools suite.** Expected: T0 + 9, OK.
  - If `is_switch_reg("core", 0x3F000)` fails, print `registers("core")[0x3F000]` and fix the name test to the
    header's actual spelling.
  - The expected register is `STREAM_SWITCH_MASTER_CONFIG_AIE_CORE0`.

- [ ] **Step 5: Commit** `reconfig: regmap -- npu2 register map (aie-rt header) and the controller-id rule`.

### Task 4: the event model of a build

**Files:**
- Create: `$T/sync_model.py`
- Test: `$T/test_sync_sat.py`

**Interfaces:**
- Consumes:
  - `txn_decode.decode_file` and `tile_of`;
  - `cdo_decode.pdi_records`;
  - the `regmap` constants;
  - `sbx_model.design_device(prj, entry)`, `sbx_model.Device(text, name).walk_all(col, dma_ch, pid) -> (tile ->
    [trail], hops, problems)`, and `sbx_model.packets`.
- Produces (dataclasses; field order is load-bearing, since tests build them positionally):
  - `BD(bd, arg, off, words, unknown=False)`, where `off` is the payload word offset (DDR patch bytes / 4).
  - `PayloadWrite(col, row, offset, value, chain, trail, pkt)`, where `pkt` is the packet's index in the entry's
    payload.
  - `Push(col, row, dir, chan, token, bds=[], control=False, source="host", writes=[], chain=-1, at=0)`.
  - `Sync(col, row, dir, chan, ncol=1, nrow=1, at=0)`.
  - `HostWrite(col, row, offset, value, mask=0xFFFFFFFF, kind="W", at=0)`.
  - `LoadPdi(pdi, records, at=0)`.
  - `Entry(name, events, control_arg=-1, payload_words=0)`.
  - `Model(prj, init, runlist, seed=None)`, where `seed` maps `(col, row, offset) -> value` from
    `ctrl_pkt_overlay_seed.json`, or is None when absent.
  - `instances(prj) -> (dict id -> instance, [ids in order])`.
  - `runlist(prj, entries=None) -> [names]`. The default is the JSON instance order without `init`, which is rung
    18's cycling rule and llama's dispatch order.
  - `packet_list(words) -> [(off, pid, hdr, data)]`.
  - `host_events(prj, ops) -> [events]`.
  - `require_known(push, where)`.
  - `load(prj, entries=None) -> Model`.

- [ ] **Step 1: Write the failing tests** (add `import shutil`, `import tempfile`, `import sync_model`):

```python
class Model(unittest.TestCase):
    def test_model_r17_column(self):
        m = sync_model.load(r17("column"))
        self.assertEqual(m.runlist[0].name, "sequence")
        self.assertIsNone(m.seed)
        self.assertEqual(sum(isinstance(x, sync_model.LoadPdi) for x in m.init.events), 1)
        e = m.runlist[0]
        ctl = [x for x in e.events if isinstance(x, sync_model.Push) and x.control]
        self.assertTrue(ctl)
        self.assertEqual(sum(b.words for p in ctl for b in p.bds), e.payload_words)
        self.assertTrue(all(p.writes for p in ctl))
        self.assertTrue(all(0 <= w.row < 6 for p in ctl for w in p.writes))
        mux = [w for p in ctl for w in p.writes if (w.row, w.offset) == (0, 0x1F000)]
        self.assertIn(0x4400, {w.value for w in mux})

    def test_model_resolves_by_basename(self):  # Review Focus 4: a moved copy reads its own files
        src = r17("column")
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            dst = f"{t}/moved.prj"
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("elfs_*", "objects_*", "*.ll", "lowered_*"))
            a, b = sync_model.load(src), sync_model.load(dst)
            self.assertEqual(len(a.runlist[0].events), len(b.runlist[0].events))
            os.remove(f"{dst}/npu_insts_full_elf_main_sequence.bin")
            with self.assertRaisesRegex(SystemExit, "missing npu_insts_full_elf_main_sequence.bin"):
                sync_model.load(dst)

    def test_runtime_bd_and_missing_bd_refused(self):  # Review Focus 2
        Op = txn_decode.Op
        bd0 = Op("BW", addr=0x1D000, data=(4, 0, 0, 0, 0, 0, 0, 0x02000000))
        ev = sync_model.host_events("x", [bd0, Op("UPDREG", addr=0x1D004), Op("W", addr=0x1D214, value=0x80000000)])
        p = [x for x in ev if isinstance(x, sync_model.Push)][0]
        self.assertTrue(p.bds[0].unknown)
        with self.assertRaisesRegex(SystemExit, "set at run time"):
            sync_model.require_known(p, "x")
        with self.assertRaisesRegex(SystemExit, "no BD blockwrite"):
            sync_model.host_events("x", [Op("W", addr=0x1D214, value=0x80000003)])

    def test_runlist_unknown_entry(self):
        with self.assertRaisesRegex(SystemExit, "not a runtime entry"):
            sync_model.runlist(r17("column"), ["nosuch"])
```

- [ ] **Step 2: Run them.** Expected: `No module named 'sync_model'`.

- [ ] **Step 3: Implement `$T/sync_model.py`.**
  - Shim BDs are 8-word blockwrites at 0x1D000 + 0x20·bd, bd < 16. Word 0 is the length in words. Word 1 is the
    address, which the DDR patch at BD + 4 overrides with (arg, byte offset).
  - Word 7 holds `next_bd` in bits 30:27, `use_next` in bit 26 and `valid` in bit 25 (`xaie2pgbl_params.h:16419-16429`).
  - A queue write holds the token in bit 31 and the start BD in bits 3:0.

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""sync_sat's input: what the device executes, as ordered events per runtime entry.

From each entry's TXN: host register writes, shim pushes (a write to a shim task-queue register; bit 31 = token
issue) with the BD chain each starts (resolved from the BD blockwrites and DDR patches before it), syncs, and
LOAD_PDIs with their CDO records. A push is control when its BDs lie on the one argument whose BD lengths over the
entry's MM2S pushes cover the shipped payload exactly (sbx_model's rule, here from the TXN); a control push carries
the payload writes its BDs cover, in chain order, each resolved to the tiles its packet reaches by sbx_model's walk
of the entry's design device in input_physical.mlir -- the one intermediate read, for packet destinations only. A
payload write to a shim task-queue register is itself a push (source 'payload'). Files the JSON names are found
in the .prj by basename."""
import json
import os
import struct
from collections import Counter
from dataclasses import dataclass, field

import cdo_decode
import regmap
import sbx_model
import txn_decode

QUEUES = {regmap.shim_queue(d, c): (d, c) for d in (0, 1) for c in (0, 1)}
BD_BASE, BD_STRIDE, BD_END = 0x1D000, 0x20, 0x1D200


@dataclass
class BD:
    bd: int
    arg: int
    off: int
    words: int
    unknown: bool = False


@dataclass
class PayloadWrite:
    col: int
    row: int
    offset: int
    value: int
    chain: int
    trail: tuple
    pkt: int


@dataclass
class Push:
    col: int
    row: int
    dir: int
    chan: int
    token: bool
    bds: list = field(default_factory=list)
    control: bool = False
    source: str = "host"
    writes: list = field(default_factory=list)
    chain: int = -1
    at: int = 0


@dataclass
class Sync:
    col: int
    row: int
    dir: int
    chan: int
    ncol: int = 1
    nrow: int = 1
    at: int = 0


@dataclass
class HostWrite:
    col: int
    row: int
    offset: int
    value: int
    mask: int = 0xFFFFFFFF
    kind: str = "W"
    at: int = 0


@dataclass
class LoadPdi:
    pdi: int
    records: list
    at: int = 0


@dataclass
class Entry:
    name: str
    events: list
    control_arg: int = -1
    payload_words: int = 0


@dataclass
class Model:
    prj: str
    init: Entry
    runlist: list
    seed: dict = None


def _local(prj, path):
    p = os.path.join(prj, os.path.basename(path))
    if not os.path.exists(p):
        raise SystemExit(f"{prj}: missing {os.path.basename(path)}")
    return p


def instances(prj):
    cfg = json.load(open(f"{prj}/ctrl_pkt_overlay_config.json"))["xrt-kernels"][0]
    return {i["id"]: i for i in cfg["instance"]}, [i["id"] for i in cfg["instance"]]


def runlist(prj, entries=None):
    inst, order = instances(prj)
    names = list(entries) if entries else [n for n in order if n != "init"]
    bad = [n for n in names if n not in inst or n == "init"]
    if bad:
        raise SystemExit(f"{prj}: not a runtime entry of ctrl_pkt_overlay_config.json: {bad}")
    return names


def packet_list(words):
    """(word offset, pid, control header, data) per packet; layout as sbx_model.packets."""
    out, k = [], 0
    while k < len(words):
        beats = ((words[k + 1] >> 20) & 0x3) + 1
        out.append((k, words[k] & 0x1F, words[k + 1], tuple(words[k + 2 : k + 2 + beats])))
        k += 2 + beats
    return out


def _bd(off):
    if BD_BASE <= off < BD_END and (off - BD_BASE) % BD_STRIDE == 0:
        return (off - BD_BASE) // BD_STRIDE
    return None


def _chain(bdw, patch, unknown, col, start):
    out, bd, seen = [], start, set()
    while True:
        if bd in seen:
            raise SystemExit(f"shim {col}: BD chain loops at BD {bd}")
        seen.add(bd)
        if (col, bd) not in bdw:
            raise SystemExit(f"shim {col}: push of BD {bd} with no BD blockwrite before it")
        w = bdw[(col, bd)]
        arg, plus = patch.get((col, bd), (-1, w[1]))
        out.append(BD(bd, arg, plus // 4, w[0], (col, bd) in unknown))
        if not (w[7] >> 26) & 1:
            return out
        bd = (w[7] >> 27) & 0xF


def host_events(prj, ops):
    ev, bdw, patch, unknown = [], {}, {}, set()
    for k, o in enumerate(ops):
        if o.kind in ("W", "MW", "BW"):
            c, r, off = txn_decode.tile_of(o.addr)
            if o.kind == "BW":
                i = _bd(off) if r == 0 else None
                if i is not None and len(o.data) == 8:
                    bdw[(c, i)] = o.data
                    patch.pop((c, i), None)
                    unknown.discard((c, i))
                ev += [HostWrite(c, r, off + 4 * j, v, kind="BW", at=k) for j, v in enumerate(o.data)]
                continue
            ev.append(HostWrite(c, r, off, o.value, o.mask if o.kind == "MW" else 0xFFFFFFFF, o.kind, k))
            if o.kind == "W" and r == 0 and off in QUEUES:
                d, ch = QUEUES[off]
                bds = _chain(bdw, patch, unknown, c, o.value & regmap.QUEUE_START_BD)
                ev.append(Push(c, 0, d, ch, bool(o.value & regmap.QUEUE_TOKEN), bds, at=k))
        elif o.kind == "PATCH":
            c, r, off = txn_decode.tile_of(o.addr)
            i = _bd(off - 4) if r == 0 else None
            if i is not None:
                patch[(c, i)] = (o.arg, o.plus)
        elif o.kind == "UPDREG":
            c, r, off = txn_decode.tile_of(o.addr)
            if r == 0 and BD_BASE <= off < BD_END:
                unknown.add((c, (off - BD_BASE) // BD_STRIDE))
        elif o.kind == "SYNC":
            ev.append(Sync(*o.sync, at=k))
        elif o.kind == "LOADPDI":
            ev.append(LoadPdi(o.pdi, cdo_decode.pdi_records(prj, o.pdi), at=k))
        # SCRATCH, PREEMPT: no register, token or payload effect modelled
    return ev


def require_known(p, where):
    for b in p.bds:
        if b.unknown:
            raise SystemExit(f"{where}: control BD {b.bd} on shim {p.col} is set at run time (UPDATE_REG)")


def load_entry(prj, name, inst, devices):
    i = inst[name]
    ev = host_events(prj, txn_decode.decode_file(_local(prj, i["TXN_ctrl_code_file"])))
    e = Entry(name, ev)
    if "ctrl_packet_file" not in i:
        return e
    raw = open(_local(prj, i["ctrl_packet_file"]), "rb").read()
    words = struct.unpack(f"<{len(raw) // 4}I", raw)
    e.payload_words = len(words)
    tot = Counter()
    for p in ev:
        if isinstance(p, Push) and p.dir == 1:
            for b in p.bds:
                tot[b.arg] += b.words
    args = [a for a, t in tot.items() if t == len(words)]
    if len(args) != 1:
        raise SystemExit(f"{prj} {name}: no unique argument covers the {len(words)}-word payload: {dict(tot)}")
    e.control_arg = args[0]
    dname = sbx_model.design_device(prj, name)
    if dname not in devices:
        devices[dname] = sbx_model.Device(open(f"{prj}/input_physical.mlir").read(), dname)
    dev, pkts = devices[dname], packet_list(words)
    index = {off: n for n, (off, _, _, _) in enumerate(pkts)}
    out, chain = [], 0
    for x in ev:
        out.append(x)
        if not (isinstance(x, Push) and x.dir == 1 and any(b.arg == e.control_arg for b in x.bds)):
            continue
        if any(b.arg != e.control_arg for b in x.bds):
            raise SystemExit(f"{prj} {name}: shim {x.col} chain mixes control and data BDs")
        require_known(x, f"{prj} {name}")
        x.control, x.chain = True, chain
        for b in x.bds:
            if b.off not in index:
                raise SystemExit(f"{prj} {name}: BD {b.bd} on shim {x.col} starts inside a packet")
            n = index[b.off]
            while n < len(pkts) and pkts[n][0] < b.off + b.words:
                _, pid, hdr, data = pkts[n]
                tiles, _, probs = dev.walk_all(x.col, x.chan, pid)
                if not tiles:
                    raise SystemExit(f"{prj} {name}: id {pid} from shim {x.col} MM2S {x.chan} reaches no tile: {probs}")
                for (tc, tr), trails in sorted(tiles.items()):
                    for trail in trails:
                        for j, v in enumerate(data):
                            off = (hdr & 0xFFFFF) + 4 * j
                            x.writes.append(PayloadWrite(tc, tr, off, v, chain, trail, n))
                            if tr == 0 and off in QUEUES:
                                d, ch = QUEUES[off]
                                out.append(Push(tc, 0, d, ch, bool(v & regmap.QUEUE_TOKEN), source="payload", at=x.at))
                n += 1
        chain += 1
    e.events = out
    return e


def load(prj, entries=None):
    inst, _ = instances(prj)
    devices, cache = {}, {}
    init = load_entry(prj, "init", inst, devices)
    run = []
    for n in runlist(prj, entries):
        if n not in cache:
            cache[n] = load_entry(prj, n, inst, devices)
        run.append(cache[n])
    seedf = f"{prj}/ctrl_pkt_overlay_seed.json"
    seed = None
    if os.path.exists(seedf):
        seed = {(s["col"], s["row"], s["offset"]): s["value"] for s in json.load(open(seedf))["seed"]}
    return Model(prj, init, run, seed)
```

- [ ] **Step 4: Run the tools suite.** Expected: T0 + 13, OK.
  - If `test_model_r17_column`'s 0x4400 assertion fails, the fixture's shim group has no DMA:1 mux. Grep its
    `input_physical.mlir` for `DMA : 1, North : 7` (2 hits expected) before changing anything.

- [ ] **Step 5: Commit** `reconfig: sync_model -- a build as ordered per-entry events (host, pushes, payload writes, syncs, PDIs)`.

### Task 5: the token layer (FT1, FT1b, FT1c, FT2, FT8)

**Files:**
- Create: `$T/sync_sat.py`
- Modify: `$T/sbx_model.py:317` (`schedule`), the NO-TOKEN branch
- Test: `$T/test_sync_sat.py`

**Interfaces:**
- Consumes: the `sync_model` dataclasses.
- Produces:
  - `sync_sat.Finding(rule, entry, pas, detail)`, which prints as `RED <rule> <entry> pass=<p> <detail>`.
  - `sequence(model)` yields `(pas, entry)` in the order init, runlist, init, runlist.
  - `keys(sync) -> [(col, row, dir, chan)]`, one per covered tile.
  - `qkey(push)`.
  - `match_syncs(events) -> (push idx -> sync idx, unawaited push idxs, [(sync idx, key)] with no push)`.
  - `token_layer(model) -> ([Finding], Counter)`. The Counter carries `tokenless_data`, `tokenless_data_unclosed` and
    `tokenless_ctrl_ordered`, counted over pass 1 (one token).
  - `ordered_tokenless(model, name) -> set[(col, chan, off, words)]`.
  - `sbx_model.schedule(prj, entry, ordered=frozenset())`.
  - Rules: `UNAWAITED` (FT1), `TOKENLESS-CTRL` (FT1b), `PAYLOAD-TOKEN` (FT1c), `NO-TOKEN-SYNC` (FT2),
    `CTRL-BEHIND-DATA` (FT8).

- [ ] **Step 1: Write the failing tests.** Add `import sync_sat`, `import sbx_model`, `import test_tools` and the
  builders:

```python
SM = sync_model


def ent(name, *events):
    return SM.Entry(name, list(events))


def model(*entries, init=None):
    return SM.Model("synthetic", init or ent("init"), list(entries), None)


def push(col, chan, token=True, control=False, writes=(), d=1, chain=-1):
    return SM.Push(col, 0, d, chan, token, [], control, "host", list(writes), chain)


def sync(col, chan, d=1, ncol=1):
    return SM.Sync(col, 0, d, chan, ncol)


def rules(red):
    return sorted({f.rule for f in red})


class Tokens(unittest.TestCase):
    def test_green_pair(self):
        self.assertEqual(sync_sat.token_layer(model(ent("e", push(0, 0), sync(0, 0))))[0], [])

    def test_ft1_unawaited(self):
        self.assertEqual(rules(sync_sat.token_layer(model(ent("e", push(0, 0))))[0]), ["UNAWAITED"])

    def test_ft1b_tokenless_control(self):
        red = sync_sat.token_layer(model(ent("e", push(0, 0, token=False, control=True))))[0]
        self.assertEqual(rules(red), ["TOKENLESS-CTRL"])
        ok = model(ent("e", push(0, 0, token=False, control=True), push(0, 0, control=True), sync(0, 0)))
        red, st = sync_sat.token_layer(ok)
        self.assertEqual(red, [])
        self.assertEqual(st["tokenless_ctrl_ordered"], 1)

    def test_ft1c_payload_token(self):
        p = SM.Push(0, 0, 0, 0, True, source="payload")
        self.assertIn("PAYLOAD-TOKEN", rules(sync_sat.token_layer(model(ent("e", p)))[0]))

    def test_ft2_sync_without_token(self):
        self.assertEqual(rules(sync_sat.token_layer(model(ent("e", sync(0, 0))))[0]), ["NO-TOKEN-SYNC"])

    def test_ft8_control_behind_data(self):
        out_push, out_sync = push(0, 0, d=0), sync(0, 0, d=0)
        bad = ent("e", out_push, push(0, 0, token=False), push(0, 0, control=True), sync(0, 0), out_sync)
        self.assertEqual(rules(sync_sat.token_layer(model(bad))[0]), ["CTRL-BEHIND-DATA"])
        ok = ent("e", out_push, push(0, 0, token=False), push(0, 0, control=True), out_sync, sync(0, 0))
        self.assertEqual(sync_sat.token_layer(model(ok))[0], [])

    def test_sync_ncol_expands(self):  # Review Focus 3
        self.assertEqual(sync_sat.token_layer(model(ent("e", push(0, 0), push(1, 0), sync(0, 0, ncol=2))))[0], [])
        self.assertEqual(rules(sync_sat.token_layer(model(ent("e", push(0, 0), sync(0, 0, ncol=2))))[0]), ["NO-TOKEN-SYNC"])

    def test_sbx_no_token_accepts_ordered(self):
        # A serial fixture's first CONTROL memcpy (its (offset, len) is one of the entry's control transfers)
        # planted token-less: NO-TOKEN without `ordered`, none when the token layer vouches for it.
        prj = test_tools.fixture("span_ser")
        e = sbx_model.entries(prj)[0]
        ctl = {(o, n) for ep in sbx_model.epochs(prj, e) for (_, o, n) in ep}
        seq = sbx_model.seq_text(open(f"{prj}/ctrlpkt_to_dma.mlir").read(), e)
        pat = re.compile(r"\[0, 0, 0, (\d+)\]\[1, 1, 1, (\d+)\][^{]*\{[^}]*metadata = @(\w+)")
        line, m = next((l, pat.search(l)) for l in seq.splitlines()
                       if "issue_token = true" in l and pat.search(l) and (int(pat.search(l).group(1)), int(pat.search(l).group(2))) in ctl)
        tr = (*sbx_model.allocs(prj)[m.group(3)], int(m.group(1)), int(m.group(2)))
        with test_tools.Planted(prj, lambda t: t.replace(line, line.replace("issue_token = true", "issue_token = false"), 1)) as p:
            self.assertTrue(any(x.startswith("NO-TOKEN") for x in sbx_model.schedule(p, e)[1]))
            self.assertFalse(any(x.startswith("NO-TOKEN") for x in sbx_model.schedule(p, e, ordered={tr})[1]))
```

- [ ] **Step 2: Run them.** Expected: `No module named 'sync_sat'`.

- [ ] **Step 3: Implement.** Create `$T/sync_sat.py` with the token layer. The register layer, reports and CLI
  arrive in Tasks 6-8.

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""Offline sync-satisfiability of a built overlay (spec ctrl-delivery-cleanup-spec.md, "Hardware-safety gate",
step 1). Input: sync_model's events (the TXN of every entry, each control payload, the runlist order, the PDIs the
TXN loads). Walks main:init then every entry, twice (the second pass starts from steady state).

Token layer, per (col, row, dir, chan), over host pushes and payload task-queue writes: every sync consumes an
earlier unconsumed token; every token push is awaited in its own entry; a token-less control push must be ordered
by a later awaited push on its queue; a token-less data push is assumed complete by the entry's awaited output (the
data-plane contract; counted, not checked); a control push queued behind an open token-less data push is RED unless
its sync follows the entry's last S2MM (output) sync. Tokens left over survive the entry boundary (conservative:
firmware TCT state across runlist commands is unverified). Green is necessary, not sufficient."""
import sys
from collections import Counter
from dataclasses import dataclass

from sync_model import HostWrite, LoadPdi, Push, Sync  # noqa: F401 (register layer, Task 6)

INF = float("inf")


@dataclass(frozen=True)
class Finding:
    rule: str
    entry: str
    pas: int
    detail: str

    def __str__(self):
        return f"RED {self.rule} {self.entry} pass={self.pas} {self.detail}"


def sequence(model):
    for pas in (0, 1):
        yield pas, model.init
        for e in model.runlist:
            yield pas, e


def keys(s):
    return [(c, r, s.dir, s.chan) for c in range(s.col, s.col + s.ncol) for r in range(s.row, s.row + s.nrow)]


def qkey(p):
    return (p.col, p.row, p.dir, p.chan)


def match_syncs(ev):
    fifo, match, stray = {}, {}, []
    for i, x in enumerate(ev):
        if isinstance(x, Push) and x.token and x.source == "host":
            fifo.setdefault(qkey(x), []).append(i)
        elif isinstance(x, Sync):
            for k in keys(x):
                if fifo.get(k):
                    match[fifo[k].pop(0)] = i
                else:
                    stray.append((i, k))
    return match, sorted(i for q in fifo.values() for i in q), stray


def _behind_open_data(ev, i, match):
    k, open_ = qkey(ev[i]), False
    for j in range(i):
        x = ev[j]
        if isinstance(x, Push) and x.source == "host" and qkey(x) == k:
            if not x.token and not x.control:
                open_ = True
            elif x.token and match.get(j, INF) < i:
                open_ = False
    return open_


def _later_awaited(ev, i, match):
    return [j for j in range(i + 1, len(ev)) if isinstance(ev[j], Push) and ev[j].token and qkey(ev[j]) == qkey(ev[i]) and j in match]


def token_layer(model):
    red, stats, carried = [], Counter(), Counter()
    for pas, e in sequence(model):
        ev = e.events
        match, unawaited, stray = match_syncs(ev)
        for i in unawaited:
            carried[qkey(ev[i])] += 1
            red.append(Finding("UNAWAITED", e.name, pas, f"token push on {qkey(ev[i])} (op {ev[i].at}) has no sync in its entry"))
        for i, k in stray:
            if carried[k]:
                carried[k] -= 1
            else:
                red.append(Finding("NO-TOKEN-SYNC", e.name, pas, f"sync on {k} (op {ev[i].at}): no token-issuing push precedes it"))
        outs = [i for i, x in enumerate(ev) if isinstance(x, Sync) and x.dir == 0]
        last_out = outs[-1] if outs else None
        for i, p in enumerate(ev):
            if not isinstance(p, Push):
                continue
            if p.source == "payload":
                if p.token:
                    red.append(Finding("PAYLOAD-TOKEN", e.name, pas, f"a payload write to the task queue of {qkey(p)} issues a token no host sync accounts for"))
                continue
            if not p.token:
                later = _later_awaited(ev, i, match)
                if p.control and not later:
                    red.append(Finding("TOKENLESS-CTRL", e.name, pas, f"token-less control push on {qkey(p)} (op {p.at}) with no later awaited push on its queue"))
                elif pas == 1:
                    stats["tokenless_ctrl_ordered" if p.control else "tokenless_data"] += 1
                    if not p.control and not later:
                        stats["tokenless_data_unclosed"] += 1
                continue
            if p.control and i in match and _behind_open_data(ev, i, match):
                if last_out is None or match[i] < last_out:
                    red.append(Finding("CTRL-BEHIND-DATA", e.name, pas, f"control push on {qkey(p)} (op {p.at}) is queued behind a token-less data push and its sync precedes the entry's awaited output"))
    return red, stats


def ordered_tokenless(model, name):
    e = next(x for x in model.runlist if x.name == name)
    match = match_syncs(e.events)[0]
    out = set()
    for i, p in enumerate(e.events):
        if isinstance(p, Push) and p.control and not p.token and _later_awaited(e.events, i, match):
            out |= {(p.col, p.chan, b.off, b.words) for b in p.bds}
    return out


if __name__ == "__main__":
    sys.exit("sync_sat: the CLI arrives with the register layer (Task 7)")
```

  - `test_ft1b`'s green variant counts `tokenless_ctrl_ordered` only on pass 1. `sequence` walks each synthetic
    entry twice, so the count is 1.
  - In `sbx_model.schedule`, change the signature to `def schedule(prj, entry, ordered=frozenset()):` and the
    NO-TOKEN condition to:

```python
            if "issue_token = true" not in line and (*al.get(tr[0], (-1, -1)), tr[1], tr[2]) not in ordered:
```

  - Add one sentence to the docstring: "A control transfer in `ordered` (col, MM2S channel, word offset, words) --
    a token-less push sync_sat's token layer proves ordered by a later awaited push on its queue -- is not
    NO-TOKEN."

- [ ] **Step 4: Run the tools suite.** Expected: T0 + 21, OK. Each of FT1, FT1b, FT1c, FT2 and FT8 is red on its
  plant, and the green variants are clean.

- [ ] **Step 5: Commit** `reconfig: sync_sat -- token layer (FT1, FT1b, FT1c, FT2, FT8); sbx_model NO-TOKEN accepts ordered pushes`.

### Task 6: the register layer (FT3, FT4a, FT4b-x, FT4b-s)

**Files:**
- Modify: `$T/sync_sat.py`
- Test: `$T/test_sync_sat.py`

**Interfaces:**
- Consumes: `regmap`, `txn_decode.tile_of`, `cdo_decode.Record`, and `match_syncs`/`sequence` from Task 5.
- Produces:
  - `MODELS = (("over","apply"), ("over","skip"), ("reset","apply"), ("reset","skip"))`: the firmware LOAD_PDI model
    crossed with the handling of a repeated load of the same PDI.
  - `rkey(col, row, off) -> (col, row, tile type, off)`.
  - `overlay_invariants(model) -> {key: (mask, value, rule)}`: the net effect of the init PDI's records on shim
    Mux/Demux (`MUX-CLEARED`) and stream-switch registers (`OVERLAY-ROUTE`).
  - `landing(events, match) -> {control push idx: sync idx | INF}`.
  - `_in_domain(key) -> bool` gives the register layer's registers (spec "Register layer"): every shim's
    Mux_Config, Demux_Config, DMA channel ctrl and task queue, plus every stream-switch master/slave/slot register
    (a superset of those on control routes). No other address is tracked, which keeps llama tractable. The overlap
    report reads all addresses from the model instead.
  - `class Walk(model, pdi_model, repeat, rules, trace=(), snap=None)` has `.entry(pas, e)` (one entry) and
    `.run() -> ([Finding], [trace lines])`.
    - `.dirty` holds the domain keys written in the current entry.
    - When `snap` is set, `snap(point, image)` is called at each control packet (`("pkt", idx)`) and at the entry end
      (`("end",)`), with `image = {k: value set}` for `k in .snap_keys`.
  - `register_layer(model, pdi_model="over", repeat="apply", rules="both", trace=()) -> ([Finding], [str])`.
  - Rules: `MUX-CLEARED` (FT3), `OVERLAY-ROUTE`, `CTRL-ID` (FT4a/FT4b-x/FT4b-s), `CTRL-ID-HOST`.

- [ ] **Step 1: Write the failing tests:**

```python
MUXREC = [cdo_decode.Record("MW", (c << 25) | 0x1F000, 0xC00, 0x400) for c in (0, 1)]


def init_with_overlay():
    return ent("init", SM.LoadPdi(3, MUXREC))


def pw(col, row, off, val, chain, pkt):
    return SM.PayloadWrite(col, row, off, val, chain, (), pkt)


def repair():
    return SM.HostWrite(0, 0, 0x1D210, 0xF00, 0x1F00, "MW")


def zero_ctrl(chain):  # a payload write of Controller_ID = 0 to shim 0's MM2S0 ctrl (a config ShimDMAOp would emit it)
    return pw(0, 0, 0x1D210, 0x0, chain, 0)


def regs(e, rules_="both"):
    return rules(sync_sat.register_layer(model(e, init=init_with_overlay()), rules=rules_)[0])


class Registers(unittest.TestCase):
    def test_ft3_mux_cleared_in_chain(self):
        # repair() first: the chain's token push needs Controller_ID 15, or CTRL-ID would fire too
        e = ent("e", repair(), push(0, 0, control=True, chain=0, writes=[pw(0, 0, 0x1F000, 0x4000, 0, 0), pw(0, 2, 0x100, 1, 0, 1)]), sync(0, 0))
        self.assertEqual(regs(e), ["MUX-CLEARED"])
        ok = ent("e", repair(), push(0, 0, control=True, chain=0, writes=[pw(0, 0, 0x1F000, 0x4400, 0, 0), pw(0, 2, 0x100, 1, 0, 1)]), sync(0, 0))
        self.assertEqual(regs(ok), [])

    def test_ft3_naive_skip_on_fixture(self):
        # FT3 on a real build: the shim group's 0x4400 folded as the naive skip would (0x4000) goes red in-chain,
        # in the first entry of the first pass.
        m = sync_model.load(r17("column"))
        e = m.runlist[0]
        cand = [(p, w) for p in e.events if isinstance(p, SM.Push) and p.control for w in p.writes
                if (w.row, w.offset, w.value) == (0, 0x1F000, 0x4400) and w.pkt < p.writes[-1].pkt]
        self.assertTrue(cand)
        self.assertEqual(sync_sat.register_layer(m)[0], [])
        cand[0][1].value = 0x4000
        red = sync_sat.register_layer(m)[0]
        self.assertTrue(any(f.rule == "MUX-CLEARED" and f.entry == "sequence" and f.pas == 0 for f in red), red)

    def test_ft4a_payload_write_with_elided_repair(self):
        e = ent("e", repair(), push(0, 0), sync(0, 0),
                push(1, 0, control=True, chain=0, writes=[zero_ctrl(0)]), sync(1, 0),
                push(0, 0), sync(0, 0))
        self.assertEqual(regs(e), ["CTRL-ID"])

    def test_ft4b_x_earlier_epoch_repaired(self):
        e = ent("e", repair(), push(0, 0), sync(0, 0),
                push(1, 0, control=True, chain=0, writes=[zero_ctrl(0)]), sync(1, 0),
                repair(), push(0, 0), sync(0, 0))
        self.assertEqual(regs(e, "both"), ["CTRL-ID"])  # RED under the host-MMIO rule: the latent race
        self.assertEqual(regs(e, "stream"), [])  # green under the stream rule alone

    def test_ft4b_s_pushing_chain_writes_its_ctrl(self):
        e = ent("e", repair(), push(0, 0, control=True, chain=0, writes=[zero_ctrl(0)]), sync(0, 0))
        self.assertEqual(regs(e, "both"), ["CTRL-ID"])
        self.assertEqual(regs(e, "stream"), ["CTRL-ID"])

    def test_ctrl_id_host_mismatch(self):
        e = ent("e", SM.HostWrite(0, 0, 0x1D210, 0xE00, 0x1F00, "MW"), push(0, 0), sync(0, 0))
        red = sync_sat.register_layer(model(e, init=init_with_overlay()))[0]
        self.assertIn("CTRL-ID-HOST", rules(red))
        self.assertTrue(any("expected 15 (columnWiseUniqueIDs=true, rows=6)" in f.detail for f in red))
```

- [ ] **Step 2: Run them.** Expected: `AttributeError: module 'sync_sat' has no attribute 'register_layer'`.

- [ ] **Step 3: Implement.** Append to `$T/sync_sat.py` and add `import functools`, `import regmap` and
  `import txn_decode` to its imports.
  The semantics are the spec's "Register layer", "Landing rule", "LOAD_PDI" and "Invariants":
  - An image of value sets keyed `(col, row, tile type, offset)`. An unseen register reads its DEFVAL.
  - A payload write is pending from its push until its chain lands. A token push lands at its own sync. A
    token-less control push lands at the sync of the next awaited token push on its queue.
  - At landing, the register takes the chain's last value per trail, together with every value of each chain whose
    window overlapped it. Different columns in one epoch land in no defined order.
  - A host write applies to every value of (settled ∪ pending), and every pending value may also land after it.
  - Under `rules="both"`, every payload value issued earlier in the same entry may also land after the host write
    (host MMIO and stream packets are unordered).
  - At each control packet, a chain's own earlier writes on a trail count as landed (stream order), and the other
    chains' pending values stay possible.
  - Every overlay invariant must hold for every possible value.
  - Controller_ID is checked over each token push's push-to-sync interval.

```python
MODELS = (("over", "apply"), ("over", "skip"), ("reset", "apply"), ("reset", "skip"))
CTRL_REGS = {regmap.shim_ctrl(d, c) for d in (0, 1) for c in (0, 1)}
QUEUE_REGS = {regmap.shim_queue(d, c) for d in (0, 1) for c in (0, 1)}
DIRN = {0: "S2MM", 1: "MM2S"}


def rkey(col, row, off):
    return (col, row, regmap.tile_type(row), off)


@functools.lru_cache(maxsize=None)
def _in_domain(k):
    c, row, tt, off = k
    if tt == "shim" and (off in (regmap.MUX, regmap.DEMUX) or off in CTRL_REGS or off in QUEUE_REGS):
        return True
    return regmap.is_switch_reg(tt, off)


def fmt(k):
    return f"({k[0]},{k[1]}) {regmap.registers(k[2]).get(k[3], hex(k[3]))}"


def hexs(vals):
    return "{" + ", ".join(f"0x{v:x}" for v in sorted(vals)) + "}"


def overlay_invariants(model):
    net = {}
    for x in model.init.events:
        if not isinstance(x, LoadPdi):
            continue
        for r in x.records:
            c, row, off = txn_decode.tile_of(r.addr)
            tt = regmap.tile_type(row)
            if tt == "shim" and off in (regmap.MUX, regmap.DEMUX):
                rule = "MUX-CLEARED"
            elif regmap.is_switch_reg(tt, off):
                rule = "OVERLAY-ROUTE"
            else:
                continue
            m = r.mask if r.kind == "MW" else regmap.reg_mask(tt, off)
            k = rkey(c, row, off)
            pm, pv, _ = net.get(k, (0, 0, rule))
            net[k] = (pm | m, (pv & ~m) | (r.value & m), rule)
    return net


def landing(ev, match):
    out = {}
    for i, x in enumerate(ev):
        if isinstance(x, Push) and x.control:
            if x.token:
                out[i] = match.get(i, INF)
            else:
                nxt = _later_awaited(ev, i, match)
                out[i] = match[nxt[0]] if nxt else INF
    return out


def _group(writes):
    g = {}
    for w in writes:
        k = rkey(w.col, w.row, w.offset)
        if _in_domain(k):
            g.setdefault(k, []).append((w.trail, w.value))
    return g


class Walk:
    def __init__(self, model, pdi_model="over", repeat="apply", rules="both", trace=(), snap=None):
        self.m, self.pm, self.rp, self.rules = model, pdi_model, repeat, rules
        self.inv = overlay_invariants(model)
        self.trace, self.snap, self.snap_keys = list(trace), snap, frozenset()
        self.settled, self.red, self.traces, self.seen, self.last_pdi = {}, [], [], set(), None
        self.dirty = set()

    def put(self, k, vals):
        self.settled[k] = frozenset(vals)
        self.dirty.add(k)

    def view(self, k):
        return self.settled.get(k) or frozenset([regmap.defval(k[2], k[3])])

    def report(self, rule, e, pas, key, detail):
        if (rule, e, pas, key) not in self.seen:
            self.seen.add((rule, e, pas, key))
            self.red.append(Finding(rule, e, pas, detail))

    def run(self):
        for pas, e in sequence(self.m):
            self.entry(pas, e)
        return self.red, self.traces

    def load_pdi(self, x):
        if x.pdi == self.last_pdi and self.rp == "skip":
            return
        self.last_pdi = x.pdi
        if self.pm == "reset":
            self.settled.clear()
        for r in x.records:
            c, row, off = txn_decode.tile_of(r.addr)
            k = rkey(c, row, off)
            if _in_domain(k):
                self.put(k, ((v & ~r.mask) | (r.value & r.mask) for v in self.view(k)))

    def entry(self, pas, e):
        ev = e.events
        self.dirty = set()
        match = match_syncs(ev)[0]
        land = landing(ev, match)
        writes, window, active, late, open_tok = {}, {}, set(), {}, {}

        def pending(k, skip=None):
            return {v for p in active if p != skip for (_, v) in writes[p].get(k, ())}

        for i, x in enumerate(ev):
            if isinstance(x, LoadPdi):
                self.load_pdi(x)
            elif isinstance(x, HostWrite):
                self.host(e.name, pas, x, pending, late)
            elif isinstance(x, Push):
                if x.token and x.source == "host" and x.row == 0 and i in match:
                    open_tok[i] = match[i]
                if x.control:
                    self.chain(e.name, pas, x, active, writes, pending)
                    writes[i], window[i] = _group(x.writes), (i, land.get(i, INF))
                    active.add(i)
            elif isinstance(x, Sync):
                for p in [p for p in active if land.get(p) == i]:
                    self.land(p, active, writes, window, late)
            for t, s in list(open_tok.items()):
                self.ctrl_id(e.name, pas, ev[t], pending)
                if i >= s:
                    del open_tok[t]
        for p in list(active):
            self.land(p, active, writes, window, late)
        if self.snap:
            self.snap(("end",), {k: self.view(k) for k in self.snap_keys})
        for k in self.trace:
            self.traces.append(f"entry={e.name} pass={pas} end {fmt(k)} = {hexs(self.view(k))}")

    def host(self, name, pas, x, pending, late):
        k = rkey(x.col, x.row, x.offset)
        if not _in_domain(k):
            return
        pend = pending(k)
        res = {(v & ~x.mask) | (x.value & x.mask) for v in set(self.view(k)) | pend} | pend
        if self.rules == "both":
            res |= late.get(k, set())
        self.put(k, res)
        if x.row == 0 and x.offset in CTRL_REGS and x.kind == "MW" and x.mask & regmap.CONTROLLER_ID_MASK:
            want = regmap.controller_id(x.col, 0)
            if (x.value ^ (want << 8)) & x.mask & regmap.CONTROLLER_ID_MASK:
                self.report("CTRL-ID-HOST", name, pas, (k, x.at), f"host maskwrite on {fmt(k)} (op {x.at}) writes id {(x.value & x.mask) >> 8}, expected {want} (columnWiseUniqueIDs=true, rows=6)")

    def chain(self, name, pas, x, active, writes, pending):
        others = {}
        for p in active:
            for k, lst in writes[p].items():
                others.setdefault(k, set()).update(v for _, v in lst)
        suspect = {k for k, (m, v, _) in self.inv.items() if any((u & m) != v for u in set(self.view(k)) | others.get(k, set()))}
        own, own_inv, pkt = {}, set(), None
        for w in x.writes:
            if w.pkt != pkt:
                pkt = w.pkt
                for k in suspect | own_inv:
                    m, v, rule = self.inv[k]
                    vals = (set(own[k].values()) if k in own else set(self.view(k))) | others.get(k, set())
                    bad = [u for u in vals if (u & m) != v]
                    if bad:
                        self.report(rule, name, pas, k, f"at packet {pkt} of the chain on shim {x.col} MM2S {x.chan} (op {x.at}): {fmt(k)} may hold {hexs(bad)}; the overlay needs (mask 0x{m:x}) = 0x{v:x}")
                if self.snap:
                    img = {k: frozenset((set(own[k].values()) if k in own else set(self.view(k))) | others.get(k, set()))
                           for k in self.snap_keys}
                    self.snap(("pkt", pkt), img)
            k = rkey(w.col, w.row, w.offset)
            if not _in_domain(k):
                continue
            own.setdefault(k, {})[w.trail] = w.value
            if k in self.inv:
                own_inv.add(k)

    def land(self, p, active, writes, window, late):
        active.discard(p)
        s0, s1 = window[p]
        ov = [q for q, (a, b) in window.items() if q != p and a < s1 and s0 < b]  # in flight together with p
        for k, lst in writes[p].items():
            vals = set({t: v for t, v in lst}.values())
            late.setdefault(k, set()).update(v for _, v in lst)
            for q in ov:
                vals |= {v for _, v in writes[q].get(k, ())}
            self.put(k, vals)

    def ctrl_id(self, name, pas, p, pending):
        k = rkey(p.col, 0, regmap.shim_ctrl(p.dir, p.chan))
        want = regmap.controller_id(p.col, 0)
        bad = sorted({(v & regmap.CONTROLLER_ID_MASK) >> 8 for v in set(self.view(k)) | pending(k)} - {want})
        if bad:
            self.report("CTRL-ID", name, pas, (k, p.at), f"token push on shim {p.col} {DIRN[p.dir]} {p.chan} (op {p.at}): Controller_ID may be {bad} before its sync, expected {want} (columnWiseUniqueIDs=true, rows=6)")


def register_layer(model, pdi_model="over", repeat="apply", rules="both", trace=()):
    return Walk(model, pdi_model, repeat, rules, trace).run()
```

  - `Walk.entry` calls `ctrl_id` at every event while a token is open. That covers the push itself (the event
    that opened it) through its sync.
  - The `(k, p.at)` report key reports each push once.

- [ ] **Step 4: Run the tools suite.** Expected: T0 + 27, OK. FT3 (synthetic and on the fixture), FT4a, FT4b-x
  (red under `both`, green under `stream`) and FT4b-s are red on their plants.
  - If `test_ft3_naive_skip_on_fixture`'s unplanted assertion (`== []`) fails, the tool is red on a shipped
    fixture. Stop and report the finding with its lines. Do not relax an invariant to make it pass.

- [ ] **Step 5: Commit** `reconfig: sync_sat -- register layer, value sets, host-MMIO rule, LOAD_PDI models (FT3, FT4a, FT4b-x, FT4b-s)`.

### Task 7: the host/payload overlap report (FT7) and the CLI

**Files:**
- Modify: `$T/sync_sat.py`
- Test: `$T/test_sync_sat.py`
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md` (tools table: `sync_sat.py`,
  `sync_model.py`, `txn_decode.py`, `cdo_decode.py`, `regmap.py`, one line each)

**Interfaces:**
- Produces:
  - `overlap_report(model) -> [(entry, col, row, offset, host kind, push op index)]`. It is pass 0 only, which is one
    token.
  - `check(model, rules="both", seed_required=False, trace=()) -> ([Finding], Counter, {model: [trace lines]})`. It
    runs the token layer and the register layer under all four `MODELS`, plus `seed_check` (stubbed here as `[]`,
    implemented in Task 8).
  - The CLI `sync_sat.py <prj> [--entries a,b,...] [--rules both|stream] [--overlap FILE] [--diff OTHER_PRJ]
    [--seed-required] [--trace C,R,OFF ...]`.
  - Its last line is `sync_sat: GREEN|RED entries=<n> findings=<n> tokenless_data=<n> tokenless_data_unclosed=<n>
    tokenless_ctrl_ordered=<n> overlap=<distinct addresses> seed=absent|present`.
  - Exit codes: 0 green, 1 red, 2 on an input error (the model's `SystemExit` message, on stderr).

- [ ] **Step 1: Write the failing tests:**

```python
def llama(arm):
    d = os.environ.get("XCOL_LLAMA") or os.path.join(os.environ["TMPDIR"], "llama_run/build_elf")
    p = f"{d}/{arm}/fused_op_fused.mlir.d"
    if not os.path.isdir(p):
        raise AssertionError(f"llama build missing: {p} (set XCOL_LLAMA)")
    return p


def lists_lock4(rows):
    return any((r[1], r[2], r[3]) == (0, 2, 0x1F040) for r in rows)


class Overlap(unittest.TestCase):
    def test_ft7_softmax_lock4(self):
        # FT7: llama op9_Softmax host-writes core lock 4 (0x21F040) that its payload also writes; the report must
        # list it, and must not once the host writes are planted away.
        prj = llama("ctrlpkt_parallel")
        name = next(n for n in sync_model.runlist(prj) if n.startswith("op9_Softmax"))
        m = sync_model.load(prj, [name])
        self.assertTrue(lists_lock4(sync_sat.overlap_report(m)))
        e = m.runlist[0]
        e.events = [x for x in e.events if not (isinstance(x, SM.HostWrite) and (x.col, x.row, x.offset) == (0, 2, 0x1F040))]
        self.assertFalse(lists_lock4(sync_sat.overlap_report(m)))

    def test_cli_green_on_fixture(self):
        rc, out = run("sync_sat.py", r17("column"))
        self.assertEqual(rc, 0, out)
        self.assertIn("sync_sat: GREEN", out)
        self.assertIn("seed=absent", out)
```

- [ ] **Step 2: Run them.** Expected: `overlap_report` missing, and the CLI exits with "arrives with the register
  layer".

- [ ] **Step 3: Implement.** Append the following, and replace the placeholder `__main__` block:

```python
import argparse

import sync_model


def overlap_report(model):
    rows = []
    for pas, e in sequence(model):
        if pas:
            break
        written = {}
        for x in e.events:
            if isinstance(x, Push) and x.control:
                for w in x.writes:
                    written.setdefault((w.col, w.row, w.offset), x.at)
            elif isinstance(x, HostWrite):
                a = (x.col, x.row, x.offset)
                if a in written and written[a] < x.at:
                    rows.append((e.name, x.col, x.row, x.offset, x.kind, written[a]))
    return rows


def seed_check(model, required=False):
    return []  # Task 8 (FT5)


def check(model, rules="both", seed_required=False, trace=()):
    red, stats = token_layer(model)
    traces = {}
    for pm, rp in MODELS:
        r, t = register_layer(model, pm, rp, rules, trace)
        red += [Finding(f.rule, f.entry, f.pas, f"[{pm}/{rp}] {f.detail}") for f in r]
        traces[(pm, rp)] = t
    red += seed_check(model, seed_required)
    return red, stats, traces


def _trace_arg(s):
    c, r, off = s.split(",")
    return rkey(int(c), int(r), int(off, 0))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("prj")
    ap.add_argument("--entries")
    ap.add_argument("--rules", choices=("both", "stream"), default="both")
    ap.add_argument("--overlap")
    ap.add_argument("--diff")
    ap.add_argument("--seed-required", action="store_true")
    ap.add_argument("--trace", action="append", default=[])
    a = ap.parse_args(argv)
    ents = a.entries.split(",") if a.entries else None
    try:
        m = sync_model.load(a.prj, ents)
        other = sync_model.load(a.diff, ents) if a.diff else None
    except SystemExit as e:
        print(f"sync_sat: input error: {e}", file=sys.stderr)
        return 2
    if other is not None:
        return image_diff_main(m, other)  # Task 8
    red, stats, traces = check(m, a.rules, a.seed_required, [_trace_arg(t) for t in a.trace])
    rows = overlap_report(m)
    if a.overlap:
        with open(a.overlap, "w") as f:
            for r in rows:
                f.write(f"{r[0]}\t{r[1]}\t{r[2]}\t0x{r[3]:x}\t{r[4]}\t{r[5]}\n")
    for f in red:
        print(f)
    for (pm, rp), t in traces.items():
        for line in t:
            print(f"TRACE [{pm}/{rp}] {line}")
    print(
        f"sync_sat: {'RED' if red else 'GREEN'} entries={len(m.runlist)} findings={len(red)} "
        f"tokenless_data={stats['tokenless_data']} tokenless_data_unclosed={stats['tokenless_data_unclosed']} "
        f"tokenless_ctrl_ordered={stats['tokenless_ctrl_ordered']} "
        f"overlap={len({(r[1], r[2], r[3]) for r in rows})} seed={'absent' if m.seed is None else 'present'}"
    )
    return 1 if red else 0


def image_diff_main(base, new):
    raise SystemExit("sync_sat: --diff arrives in Task 8")


if __name__ == "__main__":
    sys.exit(main())
```

  Move the `import argparse` and `import sync_model` lines to the module's import block (pre-commit's linters flag
  late imports).

- [ ] **Step 4: Run the tools suite.** Expected: T0 + 29, OK. Also run the CLI on the llama `ctrlpkt_parallel`
  build as a timing check:

```bash
cd $T; /usr/bin/time -v python3 sync_sat.py $TMPDIR/llama_run/build_elf/ctrlpkt_parallel/fused_op_fused.mlir.d --overlap $TMPDIR/c7_llama_overlap.tsv > $TMPDIR/c7_llama_ss.log 2> $TMPDIR/c7_llama_time.log; echo rc=$?; tail -n 1 $TMPDIR/c7_llama_ss.log; grep -E 'Elapsed|Maximum resident' $TMPDIR/c7_llama_time.log
```

  Expected:
  - It finishes. Record the wall time and memory in the ledger; this is not the checkpoint.
  - If it takes more than 60 minutes or 32 GB, profile (`python3 -m cProfile -s cumtime`) and fix the hot spot
    (`Walk.chain`'s `suspect` set or `pending`) before Task 10.
  - The findings are read at the checkpoint, not here.

- [ ] **Step 5: README and commit.** Add the five tool rows to rung 19's README tools table, in the format of the
  existing rows. Commit `reconfig: sync_sat -- host/payload overlap report (FT7) and CLI`.

### Task 8: G3 support: stream identity, the image diff (FG3d) and the seed cross-check (FT5)

**Files:**
- Create: `$T/stream_diff.py`
- Modify: `$T/sync_sat.py` (`seed_check`, `image_diff`, `g3_diffs_ok`, `image_diff_main`)
- Test: `$T/test_sync_sat.py`

**Interfaces:**
- Consumes: `sync_model.packet_list`, `instances`, `_local`, `load`; `Walk`.
- Produces:
  - `stream_diff.entry_words(prj, name) -> tuple`.
  - `is_shim_mux(pkt) -> bool`: a one-word write to offset 0x1F000 on a packet whose id is the shim's controller id
    (15).
  - `align(base, new, removable) -> (removed base idxs, {new idx: base idx}, bad | None)`.
  - `predicted_removed(prj, name) -> int`: the tagged shim-mux connects of the entry's design device.
  - `overlay_only(model) -> int`: the FG3 residue, i.e. shim Mux_Config payload writes whose value has no bit
    outside the seed.
  - `identity(base_prj, new_prj, entries=None) -> [dict]`, keyed `entry removed predicted pushes_dropped
    chains_emptied overlay_only bad`.
  - The CLI `stream_diff.py <base prj> <new prj> [--entries ...]`. Its last line is `IDENTITY: PASS|FAIL`.
  - `sync_sat.Diff(key, reg, field, mask, base, new, first, count)`.
  - `image_diff(base_model, new_model) -> [Diff]`.
  - `g3_diffs_ok(diffs, model) -> (bool, [Diff])`: OK iff every diff is on MUX_CONFIG, outside the column's trunk
    field, where the trunk mask comes from the overlay's own record.
  - `seed_check(model, required=False) -> [Finding]` (`SEED-MISMATCH`, `SEED-NO-RECORD`, `SEED-ABSENT`).
  - The `--diff` CLI mode. Its last line is `IMAGE-DIFF: <n> field(s); G3-CLASS: OK|BAD`, with exit 0 when OK.

- [ ] **Step 1: Write the failing tests** (add `import stream_diff`):

```python
MUXPID = 15


def pk(off, val, pid=MUXPID):
    return (0, pid, off & 0xFFFFF, (val,))


class G3Support(unittest.TestCase):
    def test_align_removal_only(self):
        a, m400, m4400, c = pk(0x100, 1, 27), pk(0x1F000, 0x400), pk(0x1F000, 0x4400), pk(0x200, 2, 27)
        removed, mapping, bad = stream_diff.align([a, m400, m4400, c], [a, m4400, c], stream_diff.is_shim_mux)
        self.assertEqual((removed, bad), ([1], None))
        self.assertEqual(mapping, {0: 0, 1: 2, 2: 3})
        # FG3b's shape: the naive skip's surviving mux write differs in value -> not a removal-only stream
        _, _, bad = stream_diff.align([a, m400, m4400, c], [a, pk(0x1F000, 0x4000), c], stream_diff.is_shim_mux)
        self.assertIsNotNone(bad)

    def test_identity_self(self):
        rows = stream_diff.identity(r17("column"), r17("column"))
        self.assertTrue(all(r["removed"] == 0 and r["bad"] is None for r in rows), rows)

    def test_ft5_seed_cross_check(self):
        m = model(ent("e"), init=init_with_overlay())
        m.seed = {(0, 0, 0x1F000): 0x400, (1, 0, 0x1F000): 0x4400}  # under the record's mask 0xC00 both agree
        self.assertEqual(sync_sat.seed_check(m), [])
        m.seed = {(0, 0, 0x1F000): 0x0}
        self.assertEqual(rules(sync_sat.seed_check(m)), ["SEED-MISMATCH"])
        m.seed = {(0, 0, 0x1F004): 0x10}
        self.assertEqual(rules(sync_sat.seed_check(m)), ["SEED-NO-RECORD"])
        m.seed = None
        self.assertEqual(sync_sat.seed_check(m), [])
        self.assertEqual(rules(sync_sat.seed_check(m, required=True)), ["SEED-ABSENT"])

    def test_fg3d_classifier(self):
        m = model(ent("e"), init=init_with_overlay())
        k = sync_sat.rkey(0, 0, 0x1F000)
        stale = sync_sat.Diff(k, "MUX_CONFIG", "SOUTH7", 0xC000, frozenset({0}), frozenset({0x4000}), None, 1)
        trunk = stale._replace(field="SOUTH3", mask=0xC00)
        demux = stale._replace(key=sync_sat.rkey(0, 0, 0x1F004), reg="DEMUX_CONFIG", field="SOUTH3", mask=0xC0)
        self.assertTrue(sync_sat.g3_diffs_ok([stale], m)[0])
        self.assertFalse(sync_sat.g3_diffs_ok([stale, trunk], m)[0])
        self.assertFalse(sync_sat.g3_diffs_ok([stale, demux], m)[0])
```

- [ ] **Step 2: Run them.** Expected: `No module named 'stream_diff'`.

- [ ] **Step 3: Implement `$T/stream_diff.py`:**

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
"""G3's whole-stream identity (spec G3 proof obligations): per entry, the new control-packet stream must equal the
base stream with only shim Mux_Config packets removed, every surviving packet byte-identical (stream header,
control header, data; offsets shift and are not compared); the count removed must equal the tagged shim-mux
connects of the entry's design device; the control pushes dropped must equal the base chains whose packets were
all removed (a chain left empty is not emitted); and no overlay-only mux write may remain (FG3).
  python3 stream_diff.py <base prj> <new prj> [--entries a,b]"""
import argparse
import re
import struct
import sys

import regmap
import sbx_model
import sync_model

SHIM_ID = regmap.controller_id(0, 0)


def entry_words(prj, name):
    inst, _ = sync_model.instances(prj)
    i = inst[name]
    if "ctrl_packet_file" not in i:
        return ()
    raw = open(sync_model._local(prj, i["ctrl_packet_file"]), "rb").read()
    return struct.unpack(f"<{len(raw) // 4}I", raw)


def is_shim_mux(pkt):
    _, pid, hdr, data = pkt
    return pid == SHIM_ID and (hdr & 0xFFFFF) == regmap.MUX and len(data) == 1


def align(base, new, removable):
    i = j = 0
    removed, mapping = [], {}
    while j < len(new):
        if i == len(base):
            return removed, mapping, f"new packet {j} has no base counterpart"
        if base[i][1:] == new[j][1:]:
            mapping[j] = i
            i, j = i + 1, j + 1
        elif removable(base[i]):
            removed.append(i)
            i += 1
        else:
            return removed, mapping, f"base packet {i} {base[i][1:]} vs new packet {j} {new[j][1:]}"
    for k in range(i, len(base)):
        if not removable(base[k]):
            return removed, mapping, f"base packet {k} {base[k][1:]} missing from new"
        removed.append(k)
    return removed, mapping, None


def predicted_removed(prj, name):
    seg = sbx_model.device_segment(open(f"{prj}/input_physical.mlir").read(), sbx_model.design_device(prj, name))
    return len(re.findall(r"aie\.connect<DMA : \d+, North : \d+> \{is_ctrl_pkt_overlay\}", seg))


def overlay_only(model):
    if model.seed is None:
        return 0
    n = 0
    for e in model.runlist:
        for p in e.events:
            if isinstance(p, sync_model.Push) and p.control:
                for w in p.writes:
                    s = model.seed.get((w.col, w.row, w.offset))
                    if w.row == 0 and w.offset == regmap.MUX and s is not None and not (w.value & ~s):
                        n += 1
    return n


def _chains_emptied(entry, removed_pkts):
    n = 0
    for p in entry.events:
        if isinstance(p, sync_model.Push) and p.control and p.writes and {w.pkt for w in p.writes} <= removed_pkts:
            n += 1
    return n


def identity(base_prj, new_prj, entries=None):
    bm, nm = sync_model.load(base_prj, entries), sync_model.load(new_prj, entries)
    rows = []
    for be, ne in zip(bm.runlist, nm.runlist):
        b = sync_model.packet_list(entry_words(base_prj, be.name))
        n = sync_model.packet_list(entry_words(new_prj, ne.name))
        removed, _, bad = align(b, n, is_shim_mux)
        ctl = lambda e: sum(isinstance(p, sync_model.Push) and p.control for p in e.events)  # noqa: E731
        rows.append({
            "entry": be.name, "removed": len(removed), "predicted": predicted_removed(new_prj, ne.name),
            "pushes_dropped": ctl(be) - ctl(ne), "chains_emptied": _chains_emptied(be, set(removed)),
            "overlay_only": 0, "bad": bad,
        })
    if rows:
        rows[-1]["overlay_only"] = overlay_only(nm)  # whole-runlist count, reported once
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("base")
    ap.add_argument("new")
    ap.add_argument("--entries")
    a = ap.parse_args(argv)
    rows = identity(a.base, a.new, a.entries.split(",") if a.entries else None)
    ok = True
    for r in rows:
        good = r["bad"] is None and r["removed"] == r["predicted"] and r["pushes_dropped"] == r["chains_emptied"] and r["overlay_only"] == 0
        ok &= good
        print(" ".join(f"{k}={v}" for k, v in r.items()) + ("" if good else "  <-- FAIL"))
    tot = {k: sum(r[k] for r in rows) for k in ("removed", "predicted", "pushes_dropped", "chains_emptied")}
    print("TOTAL " + " ".join(f"{k}={v}" for k, v in tot.items()))
    print(f"IDENTITY: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
```

  In `sync_sat.py`, replace the `seed_check` stub and `image_diff_main`, and add (with `import stream_diff` and
  `from collections import namedtuple` in the import block):

```python
Diff = namedtuple("Diff", "key reg field mask base new first count")


def seed_check(model, required=False):
    if model.seed is None:
        return [Finding("SEED-ABSENT", "init", 0, "no ctrl_pkt_overlay_seed.json")] if required else []
    recs = {}
    for x in model.init.events:
        if isinstance(x, LoadPdi):
            for r in x.records:
                recs.setdefault(txn_decode.tile_of(r.addr), []).append(r)
    red = []
    for (c, row, off), v in sorted(model.seed.items()):
        rs = recs.get((c, row, off))
        if not rs:
            red.append(Finding("SEED-NO-RECORD", "init", 0, f"seed ({c},{row},0x{off:x}) = 0x{v:x} has no CDO record in the loaded overlay"))
        for r in rs or ():
            if (v & r.mask) != (r.value & r.mask):
                red.append(Finding("SEED-MISMATCH", "init", 0, f"({c},{row},0x{off:x}): seed 0x{v:x}, CDO record (mask 0x{r.mask:x}, value 0x{r.value:x})"))
    return red


def image_diff(base, new):
    """Register-layer images of two builds of one arm (CDO over current, repeated loads applied), compared at every
    surviving control packet (stream_diff alignment) and every entry end, across the runlist twice; one Diff per
    distinct (register field, base values, new values), with its first point and count.

    Per entry, two runs of both walkers: a dry run finds the keys either build writes in the entry; the walkers are
    rewound to their state before it; the real run snapshots those keys plus every key whose value already differs
    between the builds (a stale bit from an earlier entry differs at every point without being written)."""
    wb, wn = Walk(base), Walk(new)
    seen = {}
    for (pas, eb), (_, en) in zip(sequence(base), sequence(new)):
        if eb.name != en.name:
            raise SystemExit(f"image diff: runlists differ ({eb.name} vs {en.name})")
        bp = sync_model.packet_list(stream_diff.entry_words(base.prj, eb.name)) if eb.name != "init" else []
        np_ = sync_model.packet_list(stream_diff.entry_words(new.prj, en.name)) if en.name != "init" else []
        _, mapping, bad = stream_diff.align(bp, np_, stream_diff.is_shim_mux)
        if bad:
            raise SystemExit(f"image diff: {eb.name}: streams do not align ({bad}); run stream_diff.py first")
        saved = [(w, dict(w.settled), w.last_pdi) for w in (wb, wn)]
        stale = {k for k in wb.settled.keys() | wn.settled.keys() if wb.view(k) != wn.view(k)}
        for w, e in ((wb, eb), (wn, en)):
            w.snap = None
            w.entry(pas, e)
        watch = frozenset(stale | wb.dirty | wn.dirty)
        for w, st, lp in saved:
            w.settled, w.last_pdi = st, lp
        sb, sn = {}, {}
        wb.snap_keys = wn.snap_keys = watch
        wb.snap = lambda pt, img: sb.__setitem__(pt, img)
        wn.snap = lambda pt, img: sn.__setitem__(("pkt", mapping[pt[1]]) if pt[0] == "pkt" else pt, img)
        wb.entry(pas, eb)
        wn.entry(pas, en)
        for pt in sb.keys() & sn.keys():
            for k in watch:
                a, b = sb[pt][k], sn[pt][k]
                if a == b:
                    continue
                name = regmap.registers(k[2]).get(k[3], hex(k[3]))
                for f, (fm, _) in (regmap.fields(k[2], k[3]) or {"WORD": (0xFFFFFFFF, 0)}).items():
                    fa, fb = frozenset(v & fm for v in a), frozenset(v & fm for v in b)
                    if fa != fb:
                        key = (k, name, f, fm, fa, fb)
                        if key in seen:
                            seen[key][1] += 1
                        else:
                            seen[key] = [(eb.name, pas, pt), 1]
    return [Diff(k, name, f, fm, fa, fb, first, n) for (k, name, f, fm, fa, fb), (first, n) in seen.items()]


def g3_diffs_ok(diffs, model):
    trunk = {k[0]: m for k, (m, _, _) in overlay_invariants(model).items() if k[2] == "shim" and k[3] == regmap.MUX}
    bad = [d for d in diffs if d.reg != "MUX_CONFIG" or d.mask & trunk.get(d.key[0], 0xFFFFFFFF)]
    return not bad, bad


def image_diff_main(base, new):
    diffs = image_diff(base, new)
    ok, bad = g3_diffs_ok(diffs, base)
    for d in diffs:
        print(f"DIFF {fmt(d.key)} {d.field} base={hexs(d.base)} new={hexs(d.new)} first={d.first} count={d.count}"
              + ("  <-- not a stale data mux bit" if d in bad else ""))
    print(f"IMAGE-DIFF: {len(diffs)} field(s); G3-CLASS: {'OK' if ok else 'BAD'}")
    return 0 if ok else 1
```

  - `init` has no payload, so `align([], [], ...)` gives an empty mapping.
  - Findings the walkers collect in diff mode are not reported: the CLI's plain mode reports them.

- [ ] **Step 4: Run the tools suite.** Expected: T0 + 33, OK. FT5 is red on its planted mismatch, and FG3d's
  classifier is red on a trunk-field diff and on a Demux diff.

- [ ] **Step 5: Commit** `reconfig: stream_diff and sync_sat image diff / seed check -- G3's offline obligations (FT5, FG3d)`.

### Task 9: rung 20 host mode `--entries A,B,A`

**Files:**
- Modify: `programming_examples/reconfiguration/20-decode-union/test.cpp` (`RungArgs`, `take_rung_args`, new
  `ClassRun`, `load_class`, `run_entries`, dispatch in `main`), `20-decode-union/Makefile` (the `run` checks and
  `run_args`), `20-decode-union/README.md` (usage)

**Interfaces:**
- Produces:
  - `./test.exe 1 --entries A,B,A --gendir G --refdir R [--tag T] [--warmup W] [--iters I] [--timeout MS]
    [--samples F]`. One process on the union ELF: `main:init` once, then each timed pass dispatches every listed
    class in order, each poisoned, timed and checked against its own reference.
  - `make ... ENTRIES=A,B,A run` (run-only, exclusive with `ENTRY` and `BW=1`).
  - Pre-device errors (rc 2): `--entry` with `--entries`; `--entries` with `--bw`/`--ref`; an empty list; any
    class's manifest, reference or inputs error.
  - `$TMPDIR/c9_pair.txt`: the chosen three-entry case `A B col`.

- [ ] **Step 1: The failing pre-device checks.** These exit before the device opens, but test.exe still runs:
  redirect, never pipe.

```bash
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union/c0_r20_off_ps1
./test.exe 1 --entries gemv_kv,nosuch,gemv_kv --gendir ../build_gen --refdir ../build_refs > $TMPDIR/c9_pre1.log 2>&1; echo rc=$?; cat $TMPDIR/c9_pre1.log
./test.exe 1 --entry gemv_kv --entries gemv_kv --gendir ../build_gen --refdir ../build_refs > $TMPDIR/c9_pre2.log 2>&1; echo rc=$?; cat $TMPDIR/c9_pre2.log
```

  Expected today: rc=2 and `error: unknown option --entries` for both. That is the RED. The wanted messages are
  `error: cannot read ../build_gen/manifest_nosuch.txt` and `error: --entry and --entries are exclusive`.

- [ ] **Step 2: Implement the host.**
  - In `RungArgs` add `std::string entries;`.
  - In `take_rung_args` add `|| arg == "--entries"` to `ours` and `else if (arg == "--entries") r.entries = v;`
    before the final `else`.
  - Leave the existing `--entry` and `--ref` paths as they are.
  - In `main`, right after `parse_args`, add:

```cpp
  if (!ra.entries.empty()) {
    if (!ra.entry.empty()) {
      fprintf(stderr, "error: --entry and --entries are exclusive\n");
      return 2;
    }
    if (ra.bw || ra.ref) {
      fprintf(stderr, "error: --entries runs the union ELF only (no --bw, no --ref)\n");
      return 2;
    }
    if (ra.gendir.empty() || ra.refdir.empty()) {
      fprintf(stderr, "error: --gendir and --refdir are required\n");
      return 2;
    }
    return run_entries(cfg, ra);
  }
```

  Add above `main`, after `take_rung_args` (inside the anonymous namespace for the helpers):

```cpp
// --entries A,B,...: G3's three-entry device case needs several classes in order inside one hardware context
// (one --entry per process cannot give it). One process on the union ELF: main:init once, then each timed pass
// dispatches main:A, main:B, ... in list order, each against its own reference. A class listed twice shares one
// set of buffers and is re-poisoned before every dispatch, so a stale output cannot pass for a later one.
struct ClassRun {
  std::string cls, ref_path, in_path;
  std::vector<Arg> args;
  std::vector<unsigned char> ref;
  size_t in_bytes = 0, out_bytes = 0;
  std::vector<xrt::bo> bos;
  std::vector<unsigned char *> maps;
  std::optional<xrt::ext::kernel> k;
};

// Every file check of one class before the device opens, as the --entry path does them; false (message printed)
// on any error.
bool load_class(ClassRun &c, const RungArgs &ra) {
  c.args = read_manifest(ra.gendir + "/manifest_" + c.cls + ".txt");
  if (c.args.empty())
    return false;
  for (const auto &a : c.args)
    (a.out ? c.out_bytes : c.in_bytes) += a.bytes;
  if (!c.out_bytes) {
    fprintf(stderr, "error: %s has no output arg to check\n", c.cls.c_str());
    return false;
  }
  c.ref_path = ra.refdir + "/ref_" + c.cls + ".bin";
  c.in_path = ra.refdir + "/inputs_" + c.cls + ".bin";
  const long long rs = file_size(c.ref_path);
  if (rs < 0) {
    fprintf(stderr, "error: no reference for %s (%s)\n", c.cls.c_str(), c.ref_path.c_str());
    return false;
  }
  if ((size_t)rs != c.out_bytes) {
    fprintf(stderr, "error: %s is %lld bytes, the outputs are %zu\n", c.ref_path.c_str(), rs, c.out_bytes);
    return false;
  }
  c.ref.resize(c.out_bytes);
  std::ifstream rf(c.ref_path, std::ios::binary);
  if (!read_into(rf, c.ref.data(), c.out_bytes)) {
    fprintf(stderr, "error: short read of %s\n", c.ref_path.c_str());
    return false;
  }
  long long is = file_size(c.in_path);
  if (is < 0) {
    mkdir(ra.refdir.c_str(), 0775);
    if (!write_inputs(c.args, c.in_path))
      return false;
    is = file_size(c.in_path);
  }
  if ((size_t)is != c.in_bytes) {
    fprintf(stderr, "error: %s is %lld bytes, the inputs are %zu\n", c.in_path.c_str(), is, c.in_bytes);
    return false;
  }
  return true;
}

int run_entries(Config &cfg, const RungArgs &ra) {
  std::vector<std::string> order;
  {
    std::stringstream s(ra.entries);
    std::string t;
    while (std::getline(s, t, ','))
      if (!t.empty())
        order.push_back(t);
  }
  if (order.empty()) {
    fprintf(stderr, "error: --entries is empty\n");
    return 2;
  }
  std::vector<ClassRun> classes;
  std::vector<size_t> slot;
  for (const auto &n : order) {
    size_t i = 0;
    while (i < classes.size() && classes[i].cls != n)
      i++;
    if (i == classes.size()) {
      classes.emplace_back();
      classes.back().cls = n;
      if (!load_class(classes.back(), ra))
        return 2;
    }
    slot.push_back(i);
  }
  const std::string elf = (cfg.tag.empty() ? std::string("union") : cfg.tag) + ".elf";
  const int timeout_ms = cfg.timeout_ms;
  std::optional<xrt::device> device;
  std::optional<xrt::elf> overlay;
  std::optional<xrt::hw_context> context;
  std::optional<xrt::ext::kernel> k_init;
  auto bind = [](ClassRun &c, xrt::run &r) {
    for (size_t i = 0; i < c.bos.size(); i++)
      r.set_arg((int)i, c.bos[i]);
  };
  auto poison = [](ClassRun &c) {
    for (size_t i = 0; i < c.args.size(); i++)
      if (c.args[i].out) {
        std::memset(c.maps[i], kPoison, c.args[i].bytes);
        c.bos[i].sync(XCL_BO_SYNC_BO_TO_DEVICE);
      }
  };
  ReconfReport rpt;
  rpt.unit = "decode entry";
  rpt.header = "decode-union (rung 20) -- --entries " + ra.entries + " from " + elf + " (union overlay), warmup " +
               std::to_string(cfg.warmup) + ", iters " + std::to_string(cfg.iters) + ", timeout " +
               std::to_string(timeout_ms) + " ms";
  rpt.init_note = "init overlay";
  rpt.init_detail = [] { return std::string("create + kernel lookups + 1 load_pdi dispatch, "); };
  rpt.lat_detail = [] { return std::string("one main:<cls> dispatch of the list"); };
  bool reported = false;
  return reconf_bench(
      cfg, rpt, /*steps=*/(int)order.size(),
      [&](Bench &b) {
        device.emplace(0);
        overlay.emplace(elf);
        for (auto &c : classes) {
          std::ifstream inf(c.in_path, std::ios::binary);
          for (const auto &a : c.args) {
            c.bos.push_back(xrt::ext::bo{*device, a.bytes});
            c.maps.push_back(c.bos.back().map<unsigned char *>());
            if (a.out)
              continue;
            if (!read_into(inf, c.maps.back(), a.bytes))
              throw std::runtime_error("short read of " + c.in_path);
            c.bos.back().sync(XCL_BO_SYNC_BO_TO_DEVICE);
          }
        }
        b.measure("init", [&]() -> DispatchResult {
          auto t = std::chrono::high_resolution_clock::now();
          context.emplace(*device, *overlay);
          k_init.emplace(*context, "main:init");
          for (auto &c : classes)
            c.k.emplace(*context, "main:" + c.cls);
          double setup_us = us_since(t);
          xrt::run r_init(*k_init);
          bind(classes[0], r_init);
          auto d = timed_dispatch(r_init, timeout_ms);
          return {setup_us + d.us, d.completed};
        });
      },
      [&](Bench &b, int s) {
        ClassRun &c = classes[slot[s]];
        poison(c);
        b.measure("run", [&]() -> DispatchResult {
          xrt::run r(*c.k);
          bind(c, r);
          return timed_dispatch(r, timeout_ms);
        });
        std::string detail;
        bool ok = b.require(
            [&] {
              size_t off = 0;
              detail.clear();
              for (size_t i = 0; i < c.args.size(); i++) {
                if (!c.args[i].out)
                  continue;
                c.bos[i].sync(XCL_BO_SYNC_BO_FROM_DEVICE);
                const unsigned char *want = c.ref.data() + off;
                off += c.args[i].bytes;
                if (std::memcmp(c.maps[i], want, c.args[i].bytes) == 0)
                  continue;
                size_t first = 0, n = 0;
                for (size_t e = c.args[i].bytes; e-- > 0;)
                  if (c.maps[i][e] != want[e]) {
                    first = e;
                    n++;
                  }
                char msg[200];
                snprintf(msg, sizeof msg, "%s: %zu byte(s) differ, first at byte %zu (got 0x%02x, want 0x%02x)",
                         c.args[i].name.c_str(), n, first, c.maps[i][first], want[first]);
                detail = msg;
                return false;
              }
              return true;
            },
            "output mismatch vs " + c.ref_path, [] { sched_yield(); });
        if (!ok && !reported) {
          reported = true;
          fprintf(stderr, "\nmismatch: main:%s (list position %d) vs %s: %s\n", c.cls.c_str(), s,
                  c.ref_path.c_str(), detail.c_str());
        }
      });
}
```

  Update the file's head comment usage block with the `--entries` line and one sentence on what it does.

- [ ] **Step 3: Makefile.** Replace the `ifneq ($(filter run,$(MAKECMDGOALS)),)` block's `ENTRY` checks and
  `run_args`:

```make
ENTRIES ?=
comma   := ,

ifneq ($(filter run,$(MAKECMDGOALS)),)
ifneq ($(ENTRIES),)
ifneq ($(ENTRY),)
$(error ENTRY and ENTRIES are exclusive)
endif
ifneq ($(BW),0)
$(error ENTRIES runs union.elf only (no BW=1))
endif
$(foreach c,$(subst $(comma), ,$(ENTRIES)),$(if $(filter $(c),$(ALL_CLASSES)),,$(error ENTRIES: $(c) is not a class of $(GENDIR)/manifest.json)))
else
ifeq ($(ENTRY),)
$(error run needs ENTRY=<cls> or ENTRIES=<cls>,<cls>,...; the classes are the keys of $(GENDIR)/manifest.json)
endif
ifeq ($(filter $(ENTRY),$(ALL_CLASSES)),)
$(error ENTRY=$(ENTRY) is not a class of $(GENDIR)/manifest.json)
endif
endif
ifneq ($(REF),0)
ifneq ($(BW),1)
$(error REF=1 needs BW=1: the reference is the blockwrites ELF's output)
endif
endif
endif
```

  Keep the existing REF check where it is if it already sits in that block. Its text must not be duplicated. In
  `run_desc` and `run_args`, replace `--entry $(ENTRY)` with `$(if $(ENTRIES),--entries $(ENTRIES),--entry
  $(ENTRY))`, and make `run_desc` read `$(or $(ENTRIES),$(ENTRY)) from ...`.

- [ ] **Step 4: Rebuild the hosts and rerun the checks.** `test.exe` depends on `test.cpp` and `$(MAKEFILE_LIST)`,
  so `make all` rebuilds it (and only it) in every rung 20 build dir.

```bash
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union
for m in off column span; do for s in 0 1; do make BUILDDIR=c0_r20_${m}_ps$s MODE=$m PARALLEL_SHIMS=$s all > $TMPDIR/c9_host_${m}_$s.log 2>&1; echo "$m $s rc=$? $(grep '==>' $TMPDIR/c9_host_${m}_$s.log | tr '\n' ' ')"; done; done
cd c0_r20_off_ps1
./test.exe 1 --entries gemv_kv,nosuch,gemv_kv --gendir ../build_gen --refdir ../build_refs > $TMPDIR/c9_pre1.log 2>&1; echo rc=$?; cat $TMPDIR/c9_pre1.log
./test.exe 1 --entry gemv_kv --entries gemv_kv --gendir ../build_gen --refdir ../build_refs > $TMPDIR/c9_pre2.log 2>&1; echo rc=$?; cat $TMPDIR/c9_pre2.log
./test.exe 1 --entries gemv_kv --bw 1 --gendir ../build_gen --refdir ../build_refs > $TMPDIR/c9_pre3.log 2>&1; echo rc=$?; cat $TMPDIR/c9_pre3.log
cd ..; make -n BUILDDIR=c0_r20_off_ps1 MODE=off PARALLEL_SHIMS=1 ENTRIES=gemv_kv,repeat,gemv_kv run | grep test.exe
make -n BUILDDIR=c0_r20_off_ps1 MODE=off PARALLEL_SHIMS=1 ENTRIES=nosuch run > $TMPDIR/c9_mk.log 2>&1; echo rc=$?; tail -1 $TMPDIR/c9_mk.log
```

  Expected:
  - Each `make all` prints only the `test.exe` build line, with no `aiecc` or `union` line.
  - The three test.exe runs give rc=2 with, in order, `cannot read ../build_gen/manifest_nosuch.txt`, `--entry and
    --entries are exclusive` and `--entries runs the union ELF only`.
  - The dry run prints a `./test.exe ... --entries gemv_kv,repeat,gemv_kv ...` line.
  - `ENTRIES=nosuch` stops with `ENTRIES: nosuch is not a class`.
  - Build warnings are fixed before continuing (pre-commit runs clang-format and clang-tidy).

- [ ] **Step 5: Choose the three-entry case.** It needs (1) a class A that sets South7 (DMA:1 -> North:7) on some
  shim column X, and (2) a class B that at X uses neither MM2S1 nor data on MM2S0: no `DMA : 1` mux connect, no
  untagged rule in `switchbox_X_0`'s `packet_rules(South : 3)`, and no `South : 3` circuit connect. Write
  `$TMPDIR/c9_pair.py`:

```python
import re, sys
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import sbx_model, sync_model

prj = sys.argv[1]
text = open(f"{prj}/input_physical.mlir").read()


def block(seg, name):
    i = seg.find(f"%{name} = ")
    return "" if i < 0 else seg[i : seg.index("\n    }", i)]


def seg(cls):
    return sbx_model.device_segment(text, sbx_model.design_device(prj, cls))


def sets_s7(s, x):
    return "aie.connect<DMA : 1, North : 7>" in block(s, f"shim_mux_{x}_0")


def idle(s, x):
    if "DMA : 1," in block(s, f"shim_mux_{x}_0"):
        return False
    sb = block(s, f"switchbox_{x}_0")
    m = re.search(r"aie\.packet_rules\(South : 3\) \{(.*?)\n      \}", sb, re.S)
    data_rule = m and any("aie.rule(" in l and "is_ctrl_pkt_overlay" not in l for l in m.group(1).splitlines())
    return not data_rule and "aie.connect<South : 3," not in sb


classes = sync_model.runlist(prj)
for x in range(8):
    a = [c for c in classes if sets_s7(seg(c), x)]
    b = [c for c in classes if idle(seg(c), x)]
    for ca in a:
        for cb in b:
            if ca != cb:
                print(ca, cb, x)
```

```bash
python3 $TMPDIR/c9_pair.py programming_examples/reconfiguration/20-decode-union/c0_r20_off_ps1/union.prj > $TMPDIR/c9_pairs.txt; wc -l < $TMPDIR/c9_pairs.txt; head -n 1 $TMPDIR/c9_pairs.txt | tee $TMPDIR/c9_pair.txt
```

  Expected:
  - At least one candidate. The first line is the chosen `A B X`; write it and the reason to the ledger.
  - If there is none, stop and report: the three-entry case has no rung 20 instance, and the user decides.

  Then check the chosen pair offline on today's build. It must be green, and pre-G3 the trace shows B resetting
  South7 (B's overlay-only write, 0x400):

```bash
read A B X < $TMPDIR/c9_pair.txt
cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools
python3 sync_sat.py ../../20-decode-union/c0_r20_off_ps1/union.prj --entries $A,$B,$A --trace $X,0,0x1F000 > $TMPDIR/c9_ss_pair.log 2>&1; echo rc=$?; grep 'TRACE \[over/apply\]' $TMPDIR/c9_ss_pair.log; tail -1 $TMPDIR/c9_ss_pair.log
```

  Expected: rc=0 GREEN. The traces show `{0x4400}` after A, `{0x400}` after B, and `{0x4400}` after the second A.

- [ ] **Step 6: Device, the host itself** (a changed artifact: every rung 20 `test.exe`).
  - Validate and capture the kernel log. Then run with the runner below, serial first:
    1. `c0_r20_off_ps0` with `ENTRIES=$A,$B,$A WARMUP=0 ITERS=1 TIMEOUT=10000`;
    2. `c0_r20_off_ps1` with the same;
    3. `c0_r20_off_ps1` with `ENTRY=$A WARMUP=0 ITERS=1 TIMEOUT=10000` (the single-entry path, unchanged code);
    4. the other four arms (column and span, `ps0` first) with `ENTRIES=$A,$B,$A`.
  - Validate and capture the kernel log again.

  Write the runner once to `$TMPDIR/c_run1.sh`; later tasks reuse it:

```bash
#!/bin/bash
# One arm on device: `make all` must rebuild nothing, then the test.exe command `make -n run` prints, started
# directly in the build dir, never piped. usage: c_run1.sh <rung> <builddir> "<make flags>" "<run vars>" <tag>
root=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0; source $root/tmp/env.sh >/dev/null 2>&1
rung=$1 dir=$2 flags=$3 runvars=$4 tag=$5
case $rung in 17) r=17-whole-array-matmul;; 18) r=18-reconfig-scaling;; 19) r=19-ctrl-multicast-bench;; 20) r=20-decode-union;; esac
cd $root/mlir-aie/programming_examples/reconfiguration/$r || exit 1
make BUILDDIR=$dir $flags all > $TMPDIR/${tag}_pre_$dir.log 2>&1; mrc=$?; k=$(grep -c '==>' $TMPDIR/${tag}_pre_$dir.log)
if [ $mrc != 0 ] || [ $k != 0 ]; then echo "$dir NOT RUN: make rc=$mrc, $k build step(s)"; exit 3; fi
cmd=$(make -n BUILDDIR=$dir $flags $runvars run 2>/dev/null | grep './test.exe' | grep -v '^echo' | sed 's/^cd [^ ]* && //')
[ -n "$cmd" ] || { echo "$dir NOT RUN: no test.exe command"; exit 3; }
(cd $dir && eval "$cmd" > $TMPDIR/${tag}_run_$dir.log 2>&1); rc=$?
echo "$dir rc=$rc"; grep -a -E 'summary|latency per|result=|PASS!|FAIL|timed out|did not complete' $TMPDIR/${tag}_run_$dir.log | grep -v 'warm 1/'
exit $rc
```

  And the batch bracket, used before and after every batch in this plan:

```bash
xrt-smi validate > $TMPDIR/<tag>_validate_<pre|post>.log 2>&1; grep -ac PASSED $TMPDIR/<tag>_validate_<pre|post>.log
journalctl -k -b --no-pager > $TMPDIR/<tag>_kmsg_<pre|post>.log 2>&1; wc -l < $TMPDIR/<tag>_kmsg_<pre|post>.log
# after: the new kernel lines, and any driver complaint among them
tail -n +$(( $(wc -l < $TMPDIR/<tag>_kmsg_pre.log) + 1 )) $TMPDIR/<tag>_kmsg_post.log > $TMPDIR/<tag>_kmsg_new.log; grep -aicE 'amdxdna|timeout|tdr|error' $TMPDIR/<tag>_kmsg_new.log
```

  Expected:
  - Validate gives 3 before and after, and the new kernel lines hold 0 driver complaints.
  - Every run is rc 0, `result=PASS`, 0 timeouts.
  - Record the table in the ledger.

- [ ] **Step 7: README and commit.** Add the `--entries` / `ENTRIES=` usage to rung 20's README, with its purpose
  (G3's three-entry case) and the pair chosen. Commit
  `reconfig: rung 20 host -- --entries A,B,A: several classes in order in one context`.

### Task 10: the checkpoint: `sync_sat.py` on every shipped arm

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md` (a "sync_sat checkpoint" section)

**Interfaces:**
- Consumes: Tasks 1-9, the `c0_*` builds and the llama baselines.
- Produces:
  - `$TMPDIR/c10_table.txt`, one line per (arm, runlist) with the verdict and the counts.
  - `$TMPDIR/c10_overlap_<arm>[_<cls>].tsv`.
  - The written scope of every red and of every overlap list.
  - The gate G3 starts on.

- [ ] **Step 1: Run the tool on every rung arm.** Rungs 17-19 use the JSON runlist. Rung 20 runs one class per
  runlist (12 per arm) plus the three-entry list.

```bash
cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration
T=19-ctrl-multicast-bench/tools; read A B X < $TMPDIR/c9_pair.txt
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
ss() { python3 $T/sync_sat.py "$1" ${2:+--entries $2} --overlap $TMPDIR/c10_overlap_$3.tsv > $TMPDIR/c10_ss_$3.log 2>&1; echo "$3 rc=$? $(tail -1 $TMPDIR/c10_ss_$3.log)"; }
grep -v '^#' $TMPDIR/c1_arms.txt | while read rung name flags; do
  prj=$(ls -d $(rdir $rung)/c0_$name/*.prj)
  if [ $rung = 20 ]; then
    for cls in $(python3 -c "import sys; sys.path.insert(0,'$T'); import sync_model; print(' '.join(sync_model.runlist('$prj')))"); do ss $prj $cls ${name}_$cls; done
    ss $prj $A,$B,$A ${name}_ABA
  else ss $prj "" $name; fi
done > $TMPDIR/c10_rc_rungs.txt
grep -c 'rc=0' $TMPDIR/c10_rc_rungs.txt; grep -v 'rc=0' $TMPDIR/c10_rc_rungs.txt
```

  Expected: every line `rc=0 sync_sat: GREEN`. That is 70 non-rung-20 arms plus 6 × 13 rung 20 runs.

- [ ] **Step 2: Run it on the six llama arms,** two at a time:

```bash
for m in ctrlpkt ctrlpkt_column ctrlpkt_span ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do echo $m; done | xargs -P2 -I{} bash -c \
  'python3 '$T'/sync_sat.py $TMPDIR/llama_run/build_elf/{}/fused_op_fused.mlir.d --overlap $TMPDIR/c10_overlap_llama_{}.tsv > $TMPDIR/c10_ss_llama_{}.log 2>&1; echo "{} rc=$? $(tail -1 $TMPDIR/c10_ss_llama_{}.log)"' > $TMPDIR/c10_rc_llama.txt
cat $TMPDIR/c10_rc_llama.txt
for m in ctrlpkt_parallel; do grep -P '^op9_Softmax\S*\t0\t2\t0x1f0[45]0' $TMPDIR/c10_overlap_llama_$m.tsv | head -n 4; cut -f2-4 $TMPDIR/c10_overlap_llama_$m.tsv | sort -u | wc -l; done
```

  Expected:
  - Six `rc=0 GREEN`.
  - The overlap list holds the op9_Softmax lock 4 and 5 addresses (0x1f040, 0x1f050, row 2) and data memory
    0x1400 (FT7 on every arm).
  - The token-less data counts are near the audit's 4706 per token and 2393 unclosed. A difference is recorded
    with its cause, not "fixed".

- [ ] **Step 3: Decide.**
  - **All green:** write the table (arm, runlist, verdict, `tokenless_data`, `tokenless_data_unclosed`,
    `tokenless_ctrl_ordered`, distinct overlap addresses) to `$TMPDIR/c10_table.txt`.
  - **Any RED:** stop the plan here. Write each finding (rule, entry, pass, detail, the four model variants it
    appears under) to the ledger, root-cause it read-only from the artifacts, and report to the user. A red is
    resolved (a tool bug fixed with a regression test, or a design defect filed) or scoped in writing by the user.
    It is never tuned away. G3 (Task 11) does not start until the user rules.

- [ ] **Step 4: Scope the overlap lists in writing** (spec "Host/payload overlap report").
  - For llama, the Softmax RTP handshake is the live FT4b-x race class. The host writes locks 4/5 and data memory
    0x1400 after the enable epoch's sync and before the output sync, while the config payload zeroes then inits
    lock 4.
  - Record the slack it rests on: the stream-landing assumption, plus the enable epoch's extra drain and host round
    trip between the config drain and the RTP writes.
  - Record that G1 (which removes the enable epoch) and V2 (which changes entry boundaries) must argue it
    pre-device.
  - For each rung arm, record its list or "none".

- [ ] **Step 5: Record and commit.**
  - Rung 19 README, section "sync_sat checkpoint (Plan 1a)":
    - the tool's inputs, rules and models, one paragraph;
    - the falsifier results: FT1, FT1b, FT1c, FT2, FT3, FT4a, FT4b-x, FT4b-s, FT5, FT6, FT7 and FT8, each red on its
      plant, with the test name;
    - the per-arm table;
    - the overlap lists and their written scope;
    - the stated assumptions: DEFVAL initial image, landing by the drain, cross-command landing, token survival,
      the data-plane contract;
    - the one intermediate read (packet destinations from `input_physical.mlir`).
  - Commit `reconfig: sync_sat checkpoint -- green on every shipped arm; overlap lists scoped`.

### Task 11: G3 part 1, the shim-mux connect tagger

**Files:**
- Modify: `lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp:1318-1344`
- Create: `test/dialect/AIE/ctrl_pkt_shim_mux_tag.mlir`, `test/dialect/AIE/ctrl_pkt_shim_mux_tag_chan.mlir`

**Interfaces:**
- Produces: in every device the pathfinder routes, the `aie.connect<DMA : k, North : 3|7>` it creates in a shim mux
  for a DMA-sourced packet-rules block carries `{is_ctrl_pkt_overlay}` iff that block holds an
  `is_ctrl_pkt_overlay` rule. It fails loudly if k differs from the shim tile's `ctrl_pkt_shim_chan`
  (`kCtrlPktShimChanAttr`, set at `AIEGenerateColumnControlOverlay.cpp:1178` in `lib/Dialect/AIE/Transforms/`).
  Circuit-flow mux connects are untouched.

- [ ] **Step 1: Write the failing lit tests.** Control flows are marked by `priority_route = true`
  (`AIECreatePathFindFlows.cpp:562`), as in `pinned_control_overlay_two_configs.mlir`.
  `test/dialect/AIE/ctrl_pkt_shim_mux_tag.mlir`:

```mlir
//===- ctrl_pkt_shim_mux_tag.mlir ------------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// G3 tagger (ctrl-delivery-cleanup-spec.md, G3 part 1): the shim-mux connect the pathfinder creates for a
// DMA-sourced packet-rules block is tagged is_ctrl_pkt_overlay when the block holds overlay (control) rules --
// including a block shared with a data flow on the same channel -- and not otherwise; a circuit flow's mux connect
// is never tagged. Without the tag, AIERT cannot skip the overlay's own shim-mux enable.

// RUN: aie-opt %s --aie-create-pathfinder-flows | FileCheck %s

// CHECK-LABEL: aie.device(npu2) @split
// CHECK: aie.shim_mux
// CHECK-DAG: aie.connect<DMA : 0, North : 3> {is_ctrl_pkt_overlay}
// CHECK-DAG: aie.connect<DMA : 1, North : 7>{{$}}
// CHECK-LABEL: aie.device(npu2) @shared
// CHECK: aie.shim_mux
// CHECK: aie.connect<DMA : 0, North : 3> {is_ctrl_pkt_overlay}
// CHECK-LABEL: aie.device(npu2) @circuit
// CHECK: aie.shim_mux
// CHECK-DAG: aie.connect<DMA : 0, North : 3> {is_ctrl_pkt_overlay}
// CHECK-DAG: aie.connect<DMA : 1, North : 7>{{$}}

module {
  aie.device(npu2) @split {
    %t00 = aie.tile(0, 0) {ctrl_pkt_shim_chan = 0 : i32}
    %t01 = aie.tile(0, 1)
    %t02 = aie.tile(0, 2)
    aie.packet_flow(1) {
      aie.packet_source<%t00, DMA : 0>
      aie.packet_dest<%t01, TileControl : 0>
    } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(7) {
      aie.packet_source<%t00, DMA : 1>
      aie.packet_dest<%t02, DMA : 0>
    }
  }
  aie.device(npu2) @shared {
    %t00 = aie.tile(0, 0) {ctrl_pkt_shim_chan = 0 : i32}
    %t01 = aie.tile(0, 1)
    %t02 = aie.tile(0, 2)
    aie.packet_flow(1) {
      aie.packet_source<%t00, DMA : 0>
      aie.packet_dest<%t01, TileControl : 0>
    } {keep_pkt_header = true, priority_route = true}
    aie.packet_flow(7) {
      aie.packet_source<%t00, DMA : 0>
      aie.packet_dest<%t02, DMA : 0>
    }
  }
  aie.device(npu2) @circuit {
    %t00 = aie.tile(0, 0) {ctrl_pkt_shim_chan = 0 : i32}
    %t01 = aie.tile(0, 1)
    %t02 = aie.tile(0, 2)
    aie.packet_flow(1) {
      aie.packet_source<%t00, DMA : 0>
      aie.packet_dest<%t01, TileControl : 0>
    } {keep_pkt_header = true, priority_route = true}
    aie.flow(%t00, DMA : 1, %t02, DMA : 0)
  }
}
```

  `test/dialect/AIE/ctrl_pkt_shim_mux_tag_chan.mlir`:

```mlir
//===- ctrl_pkt_shim_mux_tag_chan.mlir -------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// G3 tagger: overlay rules on a shim DMA channel other than the column's ctrl_pkt_shim_chan are a routing
// inconsistency (the trunk channel is fixed per column), so the tagger fails loudly rather than tag it.

// RUN: not aie-opt %s --aie-create-pathfinder-flows 2>&1 | FileCheck %s
// CHECK: overlay control rules on shim DMA:0 but the column's ctrl_pkt_shim_chan is 1

module {
  aie.device(npu2) {
    %t00 = aie.tile(0, 0) {ctrl_pkt_shim_chan = 1 : i32}
    %t01 = aie.tile(0, 1)
    aie.packet_flow(1) {
      aie.packet_source<%t00, DMA : 0>
      aie.packet_dest<%t01, TileControl : 0>
    } {keep_pkt_header = true, priority_route = true}
  }
}
```

- [ ] **Step 2: Run them red.**
  - Rebuild the toolchain, then run `lit -v build/test/dialect/AIE/ctrl_pkt_shim_mux_tag.mlir
    build/test/dialect/AIE/ctrl_pkt_shim_mux_tag_chan.mlir`.
  - Expected: both FAIL. The first has no `{is_ctrl_pkt_overlay}` on any shim-mux connect. The second exits 0, so
    `not` fails.
  - If the first fails for a different reason (a routing error on the shared channel, say), fix the test input,
    not the pass, and rerun until it fails only on the tag.

- [ ] **Step 3: Implement.** Replace the DMA-sourced block's rewrite in `runOnPacketFlow` (the
  `if (pktrules.getSourceBundle() == WireBundle::DMA)` body after the shim-mux lookup, `:1318-1344`):

```cpp
          // G3 tagger (ctrl-delivery-cleanup-spec.md): tag the connect that
          // replaces a DMA-sourced packet-rules block when the block holds
          // overlay (control) rules -- tagged at emitClass above -- so AIERT
          // under skipCtrlPktOverlay drops the overlay's own shim-mux enable,
          // which the resident overlay PDI already holds. A block shared with a
          // data flow is tagged too: the overlay-seeded control-packet fold
          // keeps the overlay bit in the data connect's full-word write. The
          // overlay's trunk is the column's ctrl_pkt_shim_chan; overlay rules on
          // any other channel are a routing inconsistency.
          int dmaChan = pktrules.getSourceChannel();
          bool overlayRules = llvm::any_of(
              pktrules.getRules().front().getOps<PacketRuleOp>(),
              [](PacketRuleOp r) { return r->hasAttr("is_ctrl_pkt_overlay"); });
          if (overlayRules)
            if (auto k = tileOp->getAttrOfType<IntegerAttr>(kCtrlPktShimChanAttr);
                k && k.getInt() != dmaChan)
              return tileOp.emitOpError("overlay control rules on shim DMA:")
                     << dmaChan << " but the column's ctrl_pkt_shim_chan is "
                     << k.getInt();

          Region &r0 = shimOp.getConnections();
          Block &b0 = r0.front();
          builder.setInsertionPointToStart(&b0);

          pktrules.setSourceBundle(WireBundle::South);
          if (dmaChan == 0 || dmaChan == 1) {
            int north = dmaChan == 0 ? 3 : 7;
            pktrules.setSourceChannel(north);
            auto c = ConnectOp::create(builder, tileOp.getLoc(), WireBundle::DMA,
                                       dmaChan, WireBundle::North, north);
            if (overlayRules)
              c->setAttr("is_ctrl_pkt_overlay", builder.getUnitAttr());
          }
```

  Keep the lines before it unchanged (the `if (!shimExist)` creation). `kCtrlPktShimChanAttr` is in
  `aie/Dialect/AIE/IR/AIEDialect.h`, which the file already includes; confirm with `grep -n AIEDialect.h
  lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp`.

- [ ] **Step 4: Suites and identity.**
  - Rebuild. Both tests PASS, and the lit suite gives L0 + 2 discovered with no new FAIL.
  - The tag alone changes no TXN or payload: AIERT's `ShimMux` loop reads no tag yet, and the connect skips at
    `AIERT.cpp:781` and `:1008` iterate switchbox blocks only.
  - Rebuild four sample arms into `t11_<name>` (`r17_c2_column_ps1`, `r18_off_ps1`, `r19_span22_ps0`,
    `r20_off_ps1`, with the Task 0 flags) and compare:

```bash
cd programming_examples/reconfiguration; rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; 19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
for n in r17_c2_column_ps1 r18_off_ps1 r19_span22_ps0 r20_off_ps1; do l=$(grep " $n " $TMPDIR/c1_arms.txt); set -- $l
  (cd $(rdir $1) && make BUILDDIR=t11_$2 "${@:3}" all > $TMPDIR/t11_build_$2.log 2>&1 && python3 ../19-ctrl-multicast-bench/tools/artifact_diff.py c0_$2 t11_$2; echo "$2 rc=$?"
   grep -c '{is_ctrl_pkt_overlay}' t11_$2/*.prj/input_physical.mlir); done
```

  Expected:
  - Four `identical`, `rc=0`.
  - A positive count of tagged connects in each `input_physical.mlir`: at least one per overlay column per device.
  - A changed arm is a finding. Trace it before continuing.

- [ ] **Step 5: Commit** (pre-commit: clang-format, clang-tidy):
  `aie: tag the overlay's shim-mux connect is_ctrl_pkt_overlay (G3 tagger; fails loudly off the trunk channel)`.

### Task 12: G3 part 2a, the overlay seed and its artifact (FG3c)

**Files:**
- Modify: `include/aie/Conversion/AIEToConfiguration/AIEToConfiguration.h`,
  `lib/Conversion/AIEToConfiguration/AIEToConfiguration.cpp`
- Modify: `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` (`AIEExpandLoadPdi`: `overlay-seed-file` option),
  `lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp`
- Modify: `tools/aiecc/IRTransforms.h` (`getExpandLoadPdiPipeline`), `tools/aiecc/aiecc.cpp:1415`
- Create: `test/dialect/AIEX/ctrl_pkt_overlay_seed_domain.mlir`

**Interfaces:**
- Produces:
  - `xilinx::AIE::computeCtrlPktOverlaySeed(DeviceOp overlay) -> FailureOr<DenseMap<uint32_t, uint32_t>>` (absolute
    address -> value). It is AIERT on the overlay with `skipCtrlPktOverlay=false`, folded from 0, restricted to the
    registers the overlay maskwrites. It fails (error on the overlay device) if any of them lies outside shim
    Mux_Config (0x1F000) / Demux_Config (0x1F004).
  - The `aie-expand-load-pdi` option `overlay-seed-file` (string, default empty). When set under `ctrl-pkt=true`
    with the resident overlay, the pass writes `{"seed": [{"col": c, "row": r, "offset": o, "value": v}, ...]}`
    there, sorted by address.
  - `getExpandLoadPdiPipeline(..., llvm::StringRef overlaySeedFile = "")`. aiecc passes
    `getWorkDir() + "/ctrl_pkt_overlay_seed.json"` for ctrl-pkt, non-reset-free builds.
  - In this task the seed is computed and exported but not used by the fold.

- [ ] **Step 1: Write the failing lit test.**
  - The overlay here carries a DMA channel. aie-rt's channel enable is a masked write (`xaie_dma.c`,
    `XAie_MaskWrite32`), so the overlay maskwrites a register outside the seed domain.
  - The design is `convert_maskwrite_rmw.mlir`'s `@cfg`, moved into the overlay.

```mlir
//===- ctrl_pkt_overlay_seed_domain.mlir -----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// FG3c (ctrl-delivery-cleanup-spec.md, G3 part 2): the overlay seed the control-packet fold starts from is
// restricted to shim Mux_Config / Demux_Config; an overlay that maskwrites any other register (here a tile DMA
// channel's control register, which aie-rt enables by a masked write) fails loudly, so a future overlay change
// cannot silently alter other folded values.

// RUN: not aie-opt --aie-expand-load-pdi="ctrl-pkt=true" %s 2>&1 | FileCheck %s
// CHECK: ctrl_pkt_overlay seed: the overlay maskwrites register
// CHECK-SAME: outside shim Mux_Config/Demux_Config

module {
  aie.device(npu2_1col) @ctrl_pkt_overlay {
    %compute = aie.tile(0, 2)
    %buf = aie.buffer(%compute) {address = 1024 : i32, sym_name = "obuf"} : memref<16xi32>
    %lock = aie.lock(%compute, 0) {init = 1 : i32}
    %mem = aie.mem(%compute) {
      %0 = aie.dma(MM2S, 0) [{
        %c1 = arith.constant 1 : i32
        aie.use_lock(%lock, AcquireGreaterEqual, %c1)
        aie.dma_bd(%buf : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32}
        aie.use_lock(%lock, Release, %c1)
      }]
      aie.end
    }
  }
  aie.device(npu2_1col) @cfg {
    %t = aie.tile(0, 2)
  }
  aie.device(npu2_1col) @main {
    aie.runtime_sequence(%arg0: memref<16xi32>) {
      aiex.npu.load_pdi { device_ref = @cfg }
    }
  }
}
```

- [ ] **Step 2: Run it red.** Run `lit -v build/test/dialect/AIEX/ctrl_pkt_overlay_seed_domain.mlir`. Expected:
  FAIL, because the pass succeeds, so `not` fails.

- [ ] **Step 3: Implement.** Declare in `AIEToConfiguration.h`, next to `generateAndInsertConfigOps`:

```cpp
// G3: the resident overlay's register image the control-packet fold must
// start from -- AIERT on @ctrl_pkt_overlay with skipCtrlPktOverlay=false,
// folded from 0 -- restricted to the registers the overlay maskwrites (the
// field-sharing registers a per-config maskwrite can fold against). Keyed by
// absolute address. Fails, with an error on `overlay`, if any of them lies
// outside shim Mux_Config / Demux_Config.
mlir::FailureOr<llvm::DenseMap<uint32_t, uint32_t>>
computeCtrlPktOverlaySeed(xilinx::AIE::DeviceOp overlay);
```

  Define it in `AIEToConfiguration.cpp` after `generateAndInsertDmaChannelResetOps`:

```cpp
FailureOr<llvm::DenseMap<uint32_t, uint32_t>>
xilinx::AIE::computeCtrlPktOverlaySeed(DeviceOp overlay) {
  const AIETargetModel &tm = (const AIETargetModel &)overlay.getTargetModel();
  AIERTControl ctl(tm);
  if (failed(ctl.setIOBackend(/*aieSim=*/false, /*xaieDebug=*/false)))
    return failure();
  ctl.startTransaction();
  if (failed(generateTransactions(ctl, /*workDirPath=*/"", overlay,
                                  /*aieSim=*/false, /*enableElfs=*/false,
                                  /*enableInit=*/true, /*enableCores=*/true,
                                  /*skipCtrlPktOverlay=*/false)))
    return failure();
  std::vector<uint8_t> txn = ctl.exportSerializedTransaction();
  std::vector<TransactionBinaryOperation> ops;
  if (!parseTransactionBinary(txn, ops))
    return overlay.emitError("ctrl_pkt_overlay seed: cannot parse the "
                             "overlay transaction"),
           failure();
  llvm::DenseMap<uint32_t, uint32_t> state;
  llvm::DenseSet<uint32_t> masked;
  for (auto &op : ops) {
    uint32_t a = op.cmd.RegOff;
    if (op.cmd.Opcode == XAie_TxnOpcode::XAIE_IO_WRITE) {
      state[a] = op.cmd.Value;
    } else if (op.cmd.Opcode == XAie_TxnOpcode::XAIE_IO_MASKWRITE) {
      state[a] = (state.lookup(a) & ~op.cmd.Mask) | (op.cmd.Value & op.cmd.Mask);
      masked.insert(a);
    } else if (op.cmd.Opcode == XAie_TxnOpcode::XAIE_IO_BLOCKWRITE) {
      const uint32_t *d = reinterpret_cast<const uint32_t *>(op.cmd.DataPtr);
      for (uint32_t i = 0; i < op.cmd.Size / 4; ++i)
        state[a + 4 * i] = d[i];
    }
  }
  llvm::DenseMap<uint32_t, uint32_t> seed;
  for (uint32_t a : masked) {
    uint32_t row = (a >> tm.getRowShift()) & ((1u << (tm.getColumnShift() - tm.getRowShift())) - 1);
    uint32_t off = a & ((1u << tm.getRowShift()) - 1);
    if (row != 0 || (off != 0x1F000 && off != 0x1F004))
      return overlay.emitError()
                 << "ctrl_pkt_overlay seed: the overlay maskwrites register 0x"
                 << llvm::utohexstr(a) << " (row " << row << ", offset 0x"
                 << llvm::utohexstr(off)
                 << ") outside shim Mux_Config/Demux_Config",
             failure();
    seed[a] = state[a];
  }
  return seed;
}
```

  - Check how `parseTransactionBinary` fills a BLOCKWRITE's `DataPtr` and `Size` (grep the parser in this file).
    If `Size` counts words, not bytes, drop the `/ 4`.
  - The blockwrite branch matters only for an overlay that blockwrites a maskwritten register. Today's overlay
    CDO holds none (Task 2: 316 full writes, 8 masked).
  - In `AIEXPasses.td`, add to `AIEExpandLoadPdi`'s options:

```tablegen
       Option<"clOverlaySeedFile", "overlay-seed-file", "std::string", /*default=*/"\"\"",
              "Under ctrl-pkt delivery with the resident overlay, write the "
              "overlay seed the control-packet fold starts from (G3) to this "
              "JSON file (read by sync_sat.py's FT5 cross-check); empty = do "
              "not write it.">,
```

  In `AIEExpandLoadPdi.cpp`'s `runOnOperation`, before the walk over `load_pdi` ops, add:

```cpp
    // G3: the resident overlay's image, the base of every control-packet fold
    // (used from Task 13 on); computed once per module, only under ctrl-pkt
    // delivery with the resident overlay (reset-free write32 has none).
    std::optional<llvm::DenseMap<uint32_t, uint32_t>> overlaySeed;
    if (clCtrlPkt && !clResetFree)
      if (auto ov = getOperation().lookupSymbol<AIE::DeviceOp>(kCtrlPktOverlayName)) {
        auto s = xilinx::AIE::computeCtrlPktOverlaySeed(ov);
        if (failed(s))
          return signalPassFailure();
        overlaySeed = std::move(*s);
        if (!clOverlaySeedFile.empty() && failed(writeOverlaySeed(ov, *overlaySeed, clOverlaySeedFile)))
          return signalPassFailure();
      }
```

  - Match the pass's actual member names for the ctrl-pkt and reset-free options (`clCtrlPkt`, `clResetFree` per
    the `.td`). If the pass computes `useOverlay` per op from other state, use the same condition it uses at
    `:205-211`.
  - Add the static helper:

```cpp
// {"seed": [{"col", "row", "offset", "value"}, ...]} sorted by address.
static LogicalResult writeOverlaySeed(AIE::DeviceOp ov,
                                      const llvm::DenseMap<uint32_t, uint32_t> &seed,
                                      llvm::StringRef path) {
  const auto &tm = ov.getTargetModel();
  llvm::SmallVector<uint32_t> addrs;
  for (auto &kv : seed)
    addrs.push_back(kv.first);
  llvm::sort(addrs);
  llvm::json::Array arr;
  for (uint32_t a : addrs)
    arr.push_back(llvm::json::Object{
        {"col", int64_t(a >> tm.getColumnShift())},
        {"row", int64_t((a >> tm.getRowShift()) & ((1u << (tm.getColumnShift() - tm.getRowShift())) - 1))},
        {"offset", int64_t(a & ((1u << tm.getRowShift()) - 1))},
        {"value", int64_t(seed.lookup(a))}});
  std::error_code ec;
  llvm::raw_fd_ostream os(path, ec);
  if (ec)
    return ov.emitError("cannot write ") << path << ": " << ec.message();
  os << llvm::formatv("{0:2}", llvm::json::Value(llvm::json::Object{{"seed", std::move(arr)}})) << "\n";
  return success();
}
```

  - Include `llvm/Support/JSON.h` and `llvm/Support/FormatVariadic.h`.
  - In `getExpandLoadPdiPipeline`, add the parameter `llvm::StringRef overlaySeedFile = ""`. Append `"
    overlay-seed-file=" + overlaySeedFile.str()` inside the braces when `ctrlPkt && !resetFree &&
    !overlaySeedFile.empty()`.
  - In `aiecc.cpp` at the `getExpandLoadPdiPipeline(...)` call (`:1415`), capture and pass
    `ctrlPkt && !resetFree ? getWorkDir() + "/ctrl_pkt_overlay_seed.json" : std::string()`.

- [ ] **Step 4: Suites, identity and the artifact.**
  - Rebuild. The lit test PASSES, and the lit suite gives L0 + 3 with no new FAIL. `convert_maskwrite_rmw.mlir` (in
    `test/Passes`, run it directly: `lit -v build/test/Passes/expand-load-pdi/convert_maskwrite_rmw.mlir`, or `llvm-lit
    test/Passes/expand-load-pdi/convert_maskwrite_rmw.mlir` if the build path does not resolve) still passes: its
    overlay has no maskwrite.
  - Rebuild the four sample arms into `t12_<name>` as in Task 11 Step 4, and run `artifact_diff.py c0_<name>
    t12_<name>`. Expected: `identical`, since the seed is not used yet.
  - Then:

```bash
for d in 17-whole-array-matmul/t12_r17_c2_column_ps1 18-reconfig-scaling/t12_r18_off_ps1 19-ctrl-multicast-bench/t12_r19_span22_ps0 20-decode-union/t12_r20_off_ps1; do
  f=$(ls $d/*.prj/ctrl_pkt_overlay_seed.json); python3 -c "import json,sys; s=json.load(open('$f'))['seed']; print('$d', len(s), sorted({(e['row'], hex(e['offset']), hex(e['value'])) for e in s}))"; done
```

  Expected: one entry per overlay shim column, each `(0, '0x1f000', '0x400')`. Anything else is a finding: the
  overlay maskwrites more than the audit found.

- [ ] **Step 5: Commit**
  `aiex: overlay seed for the control-packet fold -- computed once, restricted to Mux/Demux (FG3c), exported for FT5`.

### Task 13: G3 part 2b, the seed laid under the fold

**Files:**
- Modify: `lib/Conversion/AIEToConfiguration/AIEToConfiguration.cpp` (`convertTransactionOpsToMLIR`,
  `finalizeRecordedTransaction`, the three `generateAndInsert*`), `AIEToConfiguration.h` (their declarations),
  `lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp` (pass the seed at `:209`, `:297`, `:309`)
- Create: `test/dialect/AIEX/ctrl_pkt_overlay_seeded_fold.mlir`

**Interfaces:**
- Consumes: Task 12's `overlaySeed`.
- Produces: `generateAndInsertConfigOps(..., bool skipCtrlPktOverlay, const llvm::DenseMap<uint32_t, uint32_t>
  *overlaySeed = nullptr)`, and likewise a trailing `overlaySeed` parameter (default `nullptr`) on
  `generateAndInsertSwitchDisableOps` and `generateAndInsertDmaChannelResetOps`. In the control-packet branch the
  running register map starts from `*overlaySeed`, and the in-block packets (`:726-740`) are laid on top.

- [ ] **Step 1: Write the failing lit test.**
  - This configuration's shim mux has only a data connect, so today it folds against 0 to 0x4000. Seeded with the
    overlay's 0x400 it folds to 0x4400.
  - No shipped build has this shape (every config carries the overlay connect too), which is why the whole-arm
    identity below must hold.

```mlir
//===- ctrl_pkt_overlay_seeded_fold.mlir -----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// G3 part 2 (ctrl-delivery-cleanup-spec.md): control packets have no masked write, so every maskwrite folds to a
// full word against a running value. That value must start from the resident overlay's image, not from 0: a
// data connect DMA:1 -> North:7 (Mux_Config South7) on a shim whose overlay trunk is DMA:0 -> North:3 (South3,
// 0x400) must fold to 0x4400; folded from 0 it writes 0x4000 and clears the control trunk.

// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true" %s | FileCheck %s
// CHECK: aiex.control_packet {address = 126976 : ui32, data = array<i32: 17408>
// CHECK-NOT: data = array<i32: 16384>

module {
  aie.device(npu2_1col) @ctrl_pkt_overlay {
    %s = aie.tile(0, 0)
    %m = aie.shim_mux(%s) {
      aie.connect<DMA : 0, North : 3>
    }
  }
  aie.device(npu2_1col) @cfg {
    %s = aie.tile(0, 0)
    %m = aie.shim_mux(%s) {
      aie.connect<DMA : 1, North : 7>
    }
  }
  aie.device(npu2_1col) @main {
    aie.runtime_sequence(%arg0: memref<16xi32>) {
      aiex.npu.load_pdi { device_ref = @cfg }
    }
  }
}
```

- [ ] **Step 2: Run it red.** Expected: FAIL. The emitted packet is `data = array<i32: 16384>`.
  - If the pass rejects `aie.shim_mux` on `npu2_1col`'s (0,0) or the address differs, print the pass output first.
    Fix the test so it fails only on the value.
  - `126976` = 0x1F000 is column 0's Mux_Config.

- [ ] **Step 3: Implement.**
  - In `convertTransactionOpsToMLIR`, add a trailing parameter `const llvm::DenseMap<uint32_t, uint32_t>
    *overlaySeed = nullptr`. In its ControlPacket branch, initialise the map from the seed before the in-block
    loop:

```cpp
    // G3: the resident overlay's image is the base (it is on device before
    // any configuration's packets); control packets earlier in this block
    // override it, exactly as they land after it.
    llvm::DenseMap<uint32_t, uint32_t> seedRegState;
    if (overlaySeed)
      seedRegState = *overlaySeed;
```

  - Replace the existing `llvm::DenseMap<uint32_t, uint32_t> seedRegState;` declaration at `:726` with this. The
    in-block loop that follows writes over it.
  - Thread the parameter: `finalizeRecordedTransaction(..., bool foldMaskWrites = true, const
    llvm::DenseMap<uint32_t, uint32_t> *overlaySeed = nullptr)` passes it on, and each `generateAndInsert*` passes
    its new trailing parameter to `finalizeRecordedTransaction`. Update the three declarations in the header with
    `= nullptr` defaults. No other caller changes.
  - In `AIEExpandLoadPdi.cpp`, pass `overlaySeed ? &*overlaySeed : nullptr` as the new last argument at the config
    call (`:209`) and at the switch-disable (`:297`) and DMA-reset (`:309`) calls. The seed is non-null only under
    ctrl-pkt with the resident overlay (Task 12), which is exactly `skipCtrlPktOverlay=true`. If the expansion
    function does not see `overlaySeed`, add it as a parameter from `runOnOperation`.

- [ ] **Step 4: Suites and the whole-arm identity.**
  - Rebuild. The test PASSES. The lit suite gives L0 + 4 with no new FAIL, and `convert_maskwrite_rmw.mlir` still
    passes.
  - Rebuild all 76 arms into `t13_<name>` (the Task 0 Step 3 loop with `t13_` for `c0_`), then:

```bash
grep -v '^#' $TMPDIR/c1_arms.txt | while read rung name flags; do (cd $(rdir $rung) && python3 ../19-ctrl-multicast-bench/tools/artifact_diff.py c0_$name t13_$name > $TMPDIR/t13_diff_$name.txt; echo "$name $(head -1 $TMPDIR/t13_diff_$name.txt)"); done > $TMPDIR/t13_table.txt
grep -c ' identical$' $TMPDIR/t13_table.txt; grep -v ' identical$' $TMPDIR/t13_table.txt
```

  Expected:
  - 76 `identical`. With the overlay connect still emitted first in every config's shim mux (Task 0's
    `input_physical.mlir`: `DMA : 0, North : 3` precedes `DMA : 1, North : 7`), it folds to 0x400 against the seed
    just as against 0, and the data connect to 0x4400. No emitted word changes.
  - Any `changed` arm is a finding. Trace which packet differs with `stream_diff.py c0 t13` before continuing.
  - Remove the `t13_*` dirs once the table is ledgered.

- [ ] **Step 5: Commit** `aie: the control-packet fold starts from the overlay seed (G3 part 2; identity on every arm)`.

### Task 14: G3 part 3, the skip (FG3, FG3b)

**Files:**
- Modify: `lib/Targets/AIERT.cpp:877-895` (the `ShimMux` loop)
- Create: `test/dialect/AIEX/ctrl_pkt_overlay_mux_skip.mlir`

**Interfaces:**
- Consumes: Task 11's tag and Task 13's seeded fold.
- Produces: under `skipCtrlPktOverlay`, `AIERT` emits no shim-mux enable for an `is_ctrl_pkt_overlay` connect. A
  configuration whose shim mux holds only the overlay connect emits no Mux_Config packet, and its chain, left
  empty, is not emitted (checked in Task 15).

- [ ] **Step 1: Write the failing lit test.**

```mlir
//===- ctrl_pkt_overlay_mux_skip.mlir --------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// G3 part 3 / FG3 (ctrl-delivery-cleanup-spec.md): under ctrl-pkt delivery with the resident overlay, the
// overlay's own shim-mux enable (the tagged connect) is not re-emitted per configuration. @a: only the data
// connect's write remains, folded against the overlay seed to 0x4400 (the trunk bit kept); @b: an overlay-only
// shim mux emits no Mux_Config packet at all.

// RUN: aie-opt --aie-expand-load-pdi="ctrl-pkt=true" %s | FileCheck %s
// CHECK-LABEL: aie.runtime_sequence @a
// CHECK-NOT: data = array<i32: 1024>
// CHECK: aiex.control_packet {address = 126976 : ui32, data = array<i32: 17408>
// CHECK-LABEL: aie.runtime_sequence @b
// CHECK-NOT: address = 126976

module {
  aie.device(npu2_1col) @ctrl_pkt_overlay {
    %s = aie.tile(0, 0)
    %m = aie.shim_mux(%s) {
      aie.connect<DMA : 0, North : 3>
    }
  }
  aie.device(npu2_1col) @cfg {
    %s = aie.tile(0, 0)
    %m = aie.shim_mux(%s) {
      aie.connect<DMA : 0, North : 3> {is_ctrl_pkt_overlay}
      aie.connect<DMA : 1, North : 7>
    }
  }
  aie.device(npu2_1col) @cfg2 {
    %s = aie.tile(0, 0)
    %m = aie.shim_mux(%s) {
      aie.connect<DMA : 0, North : 3> {is_ctrl_pkt_overlay}
    }
  }
  aie.device(npu2_1col) @main {
    aie.runtime_sequence @a(%arg0: memref<16xi32>) {
      aiex.npu.load_pdi { device_ref = @cfg }
    }
    aie.runtime_sequence @b(%arg0: memref<16xi32>) {
      aiex.npu.load_pdi { device_ref = @cfg2 }
    }
  }
}
```

- [ ] **Step 2: Run it red.** Expected: FAIL. On today's emission (after Task 13) `@a` emits the overlay connect's
  `1024` packet before `17408`, and `@b` emits `126976`. That is FG3 red on today's code.

- [ ] **Step 3: Implement.** In the `ShimMux` loop, as the first statement inside `for (auto connectOp :
  b.getOps<ConnectOp>())`:

```cpp
      // G3: the overlay's own shim-mux enable is resident (the overlay PDI
      // loaded by main:init holds it) and is not re-emitted per
      // configuration under ctrl-pkt delivery; the overlay-seeded
      // control-packet fold keeps its bit in any data connect's full-word
      // write on the same Mux_Config (AIEToConfiguration.cpp).
      if (skipCtrlPktOverlay && connectOp->hasAttr("is_ctrl_pkt_overlay"))
        continue;
```

  Confirm `skipCtrlPktOverlay` is in scope there: it is the same function as the switchbox skip at `:781`. If the
  loop is in a different function, thread the flag the way that function's caller passes it at `:781`.

- [ ] **Step 4: The naive-skip probe (FG3b, FT3 on a real build).** This is a throwaway, never committed. It shows
  that the skip without the seed is caught offline.
  - In `AIEExpandLoadPdi.cpp`, at the point the seed pointer is passed, add
    `if (std::getenv("AIE_PROBE_G3_NAIVE")) seedPtr = nullptr;` (with `<cstdlib>`).
  - Rebuild the toolchain, then build one arm with the probe set and gate it:

```bash
cd programming_examples/reconfiguration/17-whole-array-matmul
AIE_PROBE_G3_NAIVE=1 make BUILDDIR=probe_naive_r17_c2_off_ps1 COLS=2 CTRL_MCAST=off PARALLEL_SHIMS=1 all > $TMPDIR/c14_probe_build.log 2>&1; echo rc=$?
T=../19-ctrl-multicast-bench/tools; p=$(ls -d probe_naive_r17_c2_off_ps1/*.prj)
python3 $T/stream_diff.py $(ls -d c0_r17_c2_off_ps1/*.prj) $p > $TMPDIR/c14_probe_identity.log 2>&1; echo identity rc=$?; tail -1 $TMPDIR/c14_probe_identity.log
python3 $T/sync_sat.py $p > $TMPDIR/c14_probe_ss.log 2>&1; echo sync_sat rc=$?; grep -m3 'MUX-CLEARED' $TMPDIR/c14_probe_ss.log; tail -1 $TMPDIR/c14_probe_ss.log
```

  Expected:
  - `IDENTITY: FAIL` (a surviving mux packet reads 0x4000 against the base's 0x4400).
  - sync_sat `RED` with `MUX-CLEARED` in entry `sequence`, pass 0. That is FT3/FG3b red on the real naive skip.
  - **Never run this build on device.**
  - Then remove the probe line, rebuild the toolchain, and confirm `git diff lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp`
    shows no probe. `rm -rf probe_naive_r17_c2_off_ps1`. Ledger both outputs.

- [ ] **Step 5: Suites and commit.**
  - The lit test PASSES, and the lit suite gives L0 + 5 with no new FAIL. The tools suite is unchanged.
  - Commit `aie: skip the overlay's shim-mux enable per configuration under ctrl-pkt delivery (G3)`.
  - This commit changes emitted artifacts. G3 is done only when Tasks 15-18 have passed every changed arm on
    device.

### Task 15: G3 offline gates on every arm and llama

**Files:** none modified; results in the ledger and `$TMPDIR/g3_*`.

**Interfaces:**
- Consumes: the Task 14 toolchain, `c0_*`, and `build_elf_c0` (created here).
- Produces:
  - `g3_<name>` builds of every arm.
  - The rebuilt llama arms in `$TMPDIR/llama_run/build_elf/<m>` (baselines moved to `build_elf_c0/<m>`).
  - `$TMPDIR/g3_table.txt`: one line per arm with `artifact_diff`, IDENTITY (removed / predicted / pushes dropped /
    chains emptied / overlay_only), sync_sat, IMAGE-DIFF class, deliver, reach and wormhole.
  - `$TMPDIR/g3_devrun.txt`: the device run list.

- [ ] **Step 1: Build every arm** into `g3_<name>` (the Task 0 Step 3 loop with `g3_`). Expected: 76 `rc=0`.

- [ ] **Step 2: Identity, as a measurement.**

```bash
cd programming_examples/reconfiguration; T=19-ctrl-multicast-bench/tools; read A B X < $TMPDIR/c9_pair.txt
grep -v '^#' $TMPDIR/c1_arms.txt | while read rung name flags; do d=$(rdir $rung); b=$(ls -d $d/c0_$name/*.prj); n=$(ls -d $d/g3_$name/*.prj)
  ad=$(cd $d && python3 ../19-ctrl-multicast-bench/tools/artifact_diff.py c0_$name g3_$name > $TMPDIR/g3_ad_$name.txt; [ $? = 0 ] && echo identical || echo changed)
  python3 $T/stream_diff.py $b $n > $TMPDIR/g3_id_$name.log 2>&1; id=$(tail -1 $TMPDIR/g3_id_$name.log); tot=$(grep '^TOTAL' $TMPDIR/g3_id_$name.log)
  echo "$name ad=$ad $id $tot"; done > $TMPDIR/g3_identity.txt
grep -c 'ad=changed IDENTITY: PASS' $TMPDIR/g3_identity.txt; grep -v 'ad=changed IDENTITY: PASS' $TMPDIR/g3_identity.txt
```

  Expected:
  - 76 `ad=changed IDENTITY: PASS`. Every ctrl-pkt build changes (`skipCtrlPktOverlay=true`) and only by removing
    overlay shim-mux packets.
  - `removed == predicted` and `pushes_dropped == chains_emptied`, with `overlay_only=0` (FG3).
  - An `identical` arm, or any FAIL, is a finding. Trace it before any device run.

- [ ] **Step 3: sync_sat (seed required, FT5 live), the image diff (FG3d) and the order gates.**

```bash
grep -v '^#' $TMPDIR/c1_arms.txt | while read rung name flags; do d=$(rdir $rung); b=$(ls -d $d/c0_$name/*.prj); n=$(ls -d $d/g3_$name/*.prj)
  if [ $rung = 20 ]; then lists="$(python3 -c "import sys; sys.path.insert(0,'$T'); import sync_model; print(' '.join(sync_model.runlist('$n')))") $A,$B,$A"; else lists=ALL; fi
  for L in $lists; do e=$([ $L = ALL ] && echo "" || echo "--entries $L"); tag=${name}_${L//,/-}
    python3 $T/sync_sat.py $n $e --seed-required --trace $X,0,0x1F000 > $TMPDIR/g3_ss_$tag.log 2>&1; s=$?
    python3 $T/sync_sat.py $b $e --diff $n > $TMPDIR/g3_img_$tag.log 2>&1; i=$?
    echo "$tag ss=$s img=$i $(tail -1 $TMPDIR/g3_img_$tag.log)"; done
  for g in deliver reach; do python3 $T/$g.py $n > $TMPDIR/g3_${g}_$name.log 2>&1; echo "$name $g rc=$?"; done
  case $name in *_ps1) python3 $T/wormhole.py $n > $TMPDIR/g3_wormhole_$name.log 2>&1; echo "$name wormhole rc=$? $(tail -1 $TMPDIR/g3_wormhole_$name.log)";; esac
done > $TMPDIR/g3_gates.txt
grep -E ' ss=[^0]| img=[^0]|rc=[^0]' $TMPDIR/g3_gates.txt; grep -c 'G3-CLASS: OK' $TMPDIR/g3_gates.txt
```

  Expected:
  - No line with a non-zero `ss`, `img` or `rc`: every build is GREEN with the seed present and FT5 clean, and
    every image diff is `G3-CLASS: OK`, listing stale Mux_Config data fields only.
  - Every shim-parallel arm is `SAFE`.
  - For each arm, list the distinct stale fields (`DIFF` lines) in the ledger with the inertness argument (spec G3
    "Device state changes"). An NPU shim has no PL, so a mux bit only selects which shim MM2S channel feeds the
    South port. An idle MM2S channel drives nothing, and any configuration that uses the channel rewrites the whole
    word through the fold.
  - Any other field is a defect (FG3d red on a real build). Stop.

- [ ] **Step 4: Confirm the step 2 designs offline.**
  - The first rung 17 entry holds a 0x4400 fold:

```bash
p=$(ls -d 17-whole-array-matmul/g3_r17_c2_off_ps0/*.prj)
python3 -c "import sys; sys.path.insert(0, '$T'); import stream_diff, sync_model; print(sorted({d[0] for _, pid, h, d in sync_model.packet_list(stream_diff.entry_words('$p', 'sequence')) if pid == 15 and (h & 0xFFFFF) == 0x1F000}))"
```

    Expected: the list contains 17408 (0x4400). If it does not, choose the smallest rung 17 arm whose list does, and
    use it in Task 16 Step 2.
  - The three-entry trace in `g3_ss_r20_off_ps1_$A-$B-$A.log` (`TRACE [over/apply]`) shows South7 set after A,
    untouched after B (still `{0x4400}`, where pre-G3 it was `{0x400}`) and re-used after the second A.
  - The shared-channel GEMV class: find a rung 20 GEMV class whose `switchbox_0_0 packet_rules(South : 3)` carries
    data and overlay rules together:

```bash
python3 - <<'EOF' > $TMPDIR/g3_shared.txt
import re, sys
sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import sbx_model, sync_model
prj = sys.argv[1] if len(sys.argv) > 1 else "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union/g3_r20_off_ps1/union.prj"
t = open(f"{prj}/input_physical.mlir").read()
for c in sync_model.runlist(prj):
    if not c.startswith("gemv"):
        continue
    s = sbx_model.device_segment(t, sbx_model.design_device(prj, c))
    i = s.find("%switchbox_0_0 = "); sb = s[i : s.index("\n    }", i)] if i >= 0 else ""
    m = re.search(r"aie\.packet_rules\(South : 3\) \{(.*?)\n      \}", sb, re.S)
    rl = [l for l in (m.group(1).splitlines() if m else []) if "aie.rule(" in l]
    if any("is_ctrl_pkt_overlay" in l for l in rl) and any("is_ctrl_pkt_overlay" not in l for l in rl):
        print(c)
EOF
head -n 1 $TMPDIR/g3_shared.txt
```

  Expected: at least one class. The first is `S`; ledger it. If there is none, record that rung 20 has no
  shared-channel instance, and llama's op1 shim 0 is then the only one. Report it before Task 16, since the user
  may want a planted rung case.

- [ ] **Step 5: The run list.**
  - It holds every arm whose `artifact_diff` is `changed`, ordered with serial before shim-parallel, rung 19 → 17 →
    18 → 20, narrow builds before wide.
  - Shim-parallel arms are included only if `SAFE`.
  - Write it to `$TMPDIR/g3_devrun.txt`, one `<rung> g3_<name> <flags>` per line.

- [ ] **Step 6: Llama rebuild and gates.** This takes about 20 minutes per arm; run two at a time.

```bash
cd $TMPDIR/llama_run; source $TMPDIR/llama_env.sh
mkdir -p build_elf_c0
for m in ctrlpkt ctrlpkt_column ctrlpkt_span ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do mv build_elf/$m build_elf_c0/$m; done
R=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union/tools
for m in ctrlpkt ctrlpkt_column ctrlpkt_span ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do echo $m; done | xargs -P2 -I{} bash -c \
  'AIECC_EXTRA_FLAGS=--dump-intermediates python3 '$R'/llama_build_only.py {} > $TMPDIR/g3_llama_build_{}.log 2>&1; echo "{} rc=$? $(tail -1 $TMPDIR/g3_llama_build_{}.log)"'
rm -rf build_elf/fused_op.elf build_elf/fused_op_fused.mlir.d
AIECC_EXTRA_FLAGS=--dump-intermediates python3 $R/llama_build_only.py expand > $TMPDIR/g3_llama_build_expand.log 2>&1; echo "expand rc=$? $(tail -1 $TMPDIR/g3_llama_build_expand.log)"
for f in build_elf_c0/expand/fused_op_fused.mlir.d/*.bin; do cmp -s $f build_elf/fused_op_fused.mlir.d/$(basename $f) || echo "expand differs: $(basename $f)"; done | tee $TMPDIR/g3_llama_expand_cmp.txt | wc -l
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools
for m in ctrlpkt ctrlpkt_column ctrlpkt_span ctrlpkt_parallel ctrlpkt_parallel_column ctrlpkt_parallel_span; do b=build_elf_c0/$m/fused_op_fused.mlir.d n=build_elf/$m/fused_op_fused.mlir.d
  python3 $T/stream_diff.py $b $n > $TMPDIR/g3_llama_id_$m.log 2>&1; echo "$m $(tail -1 $TMPDIR/g3_llama_id_$m.log) $(grep ^TOTAL $TMPDIR/g3_llama_id_$m.log)"
  python3 $T/sync_sat.py $n --seed-required > $TMPDIR/g3_llama_ss_$m.log 2>&1; echo "$m ss rc=$? $(tail -1 $TMPDIR/g3_llama_ss_$m.log)"
  python3 $T/sync_sat.py $b --diff $n > $TMPDIR/g3_llama_img_$m.log 2>&1; echo "$m img rc=$? $(tail -1 $TMPDIR/g3_llama_img_$m.log)"; done > $TMPDIR/g3_llama_gates.txt
cat $TMPDIR/g3_llama_gates.txt; bash $R/llama_gates.sh > $TMPDIR/g3_llama_order_gates.txt 2>&1; tail -n 20 $TMPDIR/g3_llama_order_gates.txt
```

  Expected:
  - Each build log ends `[build-only] <m> fused decode compiled in <N>s` with N > 600, i.e. it really compiled.
  - `expand` differs in 0 `.bin` files: its TXN is unchanged, since write32 passes `skipCtrlPktOverlay=false`. A
    difference is a finding, and expand then joins the device list.
  - Every arm gives `IDENTITY: PASS`. For the `off` arms (`ctrlpkt`, `ctrlpkt_parallel`), `TOTAL removed` is 2576
    and `pushes_dropped` 967, the spec's per-token counts. A different count is traced (which entries differ) and
    recorded before device.
  - sync_sat is GREEN with the seed present, and the image diff is `G3-CLASS: OK` (stale data mux bits on op1 GEMV's
    DMA1 -> North7, say).
  - `llama_gates.sh` gives deliver and reach PASS, and wormhole SAFE on the shim-parallel arms.

- [ ] **Step 7: Record** `$TMPDIR/g3_table.txt` and the ledger. No commit: nothing tracked changed.

### Task 16: G3 on device, the staged first runs

**Files:** none modified.

**Interfaces:**
- Consumes: Task 15's gates (all green), `$TMPDIR/c_run1.sh`, the chosen `A B X` and `S`.
- Produces: `$TMPDIR/g3_dev_stage.txt`, one line per run with rc, timeouts and result.

- [ ] **Step 1: Schedule.** Ask the user whether a reboot is acceptable now (spec step 2: first runs are scheduled
  when one is). Wait for a yes before any device command.

- [ ] **Step 2: Step 2 of the safety gate: one rung 17 entry whose shim group folds to 0x4400.**
  - Run the batch bracket (validate + kernel log, tag `g3s1`).
  - Then `bash $TMPDIR/c_run1.sh 17 g3_r17_c2_off_ps0 "COLS=2 CTRL_MCAST=off PARALLEL_SHIMS=0" "WARMUP=0 ITERS=1
    TIMEOUT=10000" g3s1`.
  - Check the result before the next run: rc 0, `result=PASS`, 0 timeouts. Otherwise stop, do the post-bracket, and
    report. Do not re-run a timeout: a hung sync is not intermittent.
  - Then the same with `g3_r17_c2_off_ps1` and `PARALLEL_SHIMS=1`.
  - Then the post-bracket. Expected: validate 3/3 and no new driver lines.

- [ ] **Step 3: The three-entry case on one shim.**
  - Run the bracket (tag `g3s2`).
  - Then `bash $TMPDIR/c_run1.sh 20 g3_r20_off_ps0 "MODE=off PARALLEL_SHIMS=0" "ENTRIES=$A,$B,$A WARMUP=0 ITERS=1
    TIMEOUT=10000" g3s2`, followed by `g3_r20_off_ps1` (`PARALLEL_SHIMS=1`).
  - Then the post-bracket.
  - Expected: PASS for both. Each pass checks every listed dispatch against its own reference.

- [ ] **Step 4: The shared-channel case.**
  - Run the bracket (tag `g3s3`).
  - Then `bash $TMPDIR/c_run1.sh 20 g3_r20_off_ps0 "MODE=off PARALLEL_SHIMS=0" "ENTRY=$S WARMUP=0 ITERS=1
    TIMEOUT=10000" g3s3`, then `ps1`.
  - Then the post-bracket.
  - Expected: PASS. If Task 15 found no `S`, skip this step and record the fact; llama's op1 is then the only shared
    case, and the user was told before this task.

- [ ] **Step 5: Record** the stage table in the ledger. Any failure stops G3 here. Report it with the logs, the
  sync_sat trace and the kernel log. Nothing further runs on device until the user rules.

### Task 17: G3 rung regressions on device, and the rung 18 latency

**Files:** none modified.

**Interfaces:**
- Consumes: `$TMPDIR/g3_devrun.txt`; Task 16 all PASS.
- Produces: `$TMPDIR/g3_dev_table.txt` (every changed rung arm: rc, timeouts, result, med/min) and
  `$TMPDIR/cp_g3r18.txt` (the paired campaign).

- [ ] **Step 1: Every changed rung arm.**
  - Run the bracket (tag `g3r`).
  - Then, one arm at a time in `g3_devrun.txt` order (serial first), run `bash $TMPDIR/c_run1.sh <rung> g3_<name>
    "<flags>" "<runvars>" g3r`.
  - `<runvars>` is empty for rungs 17-19, which use the default `WARMUP=1 ITERS=6 TIMEOUT=60000`. For rung 20 it is
    `ENTRIES=<all 12 classes, comma-separated, in the JSON order>`, one process per arm.
  - A failed arm gets one re-run: a pass is INTERMITTENT, and a second failure stops the batch.
  - Then the post-bracket.
  - Expected: every arm rc 0, `result=PASS`, 0 timeouts. Validate 3/3 before and after.

- [ ] **Step 2: Rung 18 8x4 before and after, paired** (reported, not gated).
  - This uses the frozen protocol. Write the arms file:

```bash
for m in off column span; do for v in c0 g3; do
  echo "18 ${v}_r18_${m}_ps1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt CTRL_MCAST=$m PARALLEL=1 WARMUP=20 ITERS=30"; done; done > $TMPDIR/g3_r18_arms.txt
```

  Then:

```bash
cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools
xrt-smi validate > $TMPDIR/g3r18_validate_pre.log 2>&1; grep -ac PASSED $TMPDIR/g3r18_validate_pre.log
python3 campaign.py $TMPDIR/g3_r18_arms.txt --reps 10 --seed 181 --tag g3r18 --samples > $TMPDIR/g3r18_campaign.out 2>&1; echo rc=$?; tail -1 $TMPDIR/cp_g3r18.txt
xrt-smi validate > $TMPDIR/g3r18_validate_post.log 2>&1; grep -ac PASSED $TMPDIR/g3r18_validate_post.log
python3 - <<'EOF'
import glob, os, re, lat_stats as L
T = os.environ["TMPDIR"]; q = {}
for f in glob.glob(f"{T}/cp_g3r18_*_rep*_r*.samples"):
    arm, rep = re.search(r"cp_g3r18_(.+)_rep(\d+)_r\d", f).groups()
    q.setdefault(arm, {})[int(rep)] = L.invocation_stats(L.read_samples(f))["q10"]
for mode in ("off", "column", "span"):
    a, b = q.get(f"g3_r18_{mode}_ps1", {}), q.get(f"c0_r18_{mode}_ps1", {})
    print(mode, "g3 - c0 q10 (us):", L.paired(a, b))
EOF
```

  - Expected: `CAMPAIGN DONE`, and every invocation PASS.
  - The paired g3 − c0 differences are recorded as measured, with their interval and signs. They are reported, not
    gated, and no expectation is imposed.

### Task 18: G3 on llama, device

**Files:** none modified.

**Interfaces:**
- Consumes: Task 15's llama gates (all green) and Task 17 all PASS.
- Produces: `$TMPDIR/g3_llama_correct.txt` and `$TMPDIR/g3_llama_ab.txt` (paired latency).

- [ ] **Step 1: The first llama run, one arm** (never before the rungs; here after Task 17).

```bash
source $TMPDIR/llama_env.sh; cd $TMPDIR/llama_run
Rl=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt/iron/applications/llama_3.2_1b
xrt-smi validate > $TMPDIR/g3l_validate_pre.log 2>&1; grep -ac PASSED $TMPDIR/g3l_validate_pre.log; journalctl -k -b --no-pager > $TMPDIR/g3l_kmsg_pre.log 2>&1
python $Rl/reconfig_correctness.py llama-dummy/model.safetensors llama-dummy/tokenizer.model --reconfig-method ctrlpkt --out $TMPDIR/llama_logits_g3_ctrlpkt.npy > $TMPDIR/g3l_ctrlpkt.log 2>&1; echo "rc=$? compiled=$(grep -ac 'aiecc\|Compiling' $TMPDIR/g3l_ctrlpkt.log)"
python3 -c "import numpy as n; print('bit-identical', n.array_equal(n.load('$TMPDIR/llama_logits_expand.npy'), n.load('$TMPDIR/llama_logits_g3_ctrlpkt.npy')))"
xrt-smi validate > $TMPDIR/g3l_validate_mid.log 2>&1; grep -ac PASSED $TMPDIR/g3l_validate_mid.log
```

  Expected: `rc=0 compiled=0` (the G3 build was used, not recompiled), `bit-identical True`, and validate 3.

- [ ] **Step 2: The other five arms,** serial first (`ctrlpkt_column`, `ctrlpkt_span`, then `ctrlpkt_parallel`,
  `ctrlpkt_parallel_column`, `ctrlpkt_parallel_span`). Use the same command and comparison, one re-run on failure,
  then the post-validate and kernel log. Expected: every arm `rc=0 compiled=0 bit-identical True`, and validate 3/3.

- [ ] **Step 3: Paired latency, c0 against G3** (reported, not gated).
  - The shim-parallel arms are `ctrlpkt_parallel`, `ctrlpkt_parallel_column` and `ctrlpkt_parallel_span`. They run
    interleaved by swapping `build_elf/<m>` between the two builds through a symlink.
  - First, in `$TMPDIR/llama_run`, `mkdir -p build_elf_g3 && mv build_elf/<m> build_elf_g3/<m>` for those three.
  - Then write `$TMPDIR/g3_llama_ab.py`, modelled on `20-decode-union/tools/llama_timing.py`:

```python
#!/usr/bin/env python3
"""Paired llama latency, c0 against G3, interleaved: build_elf/<m> is a symlink switched before each invocation.
One re-run per failure; a recompilation or a second failure stops. usage: g3_llama_ab.py"""
import os, random, statistics as st, subprocess, sys

sys.path.insert(0, "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/19-ctrl-multicast-bench/tools")
import lat_stats as L

T = os.environ["TMPDIR"]
RUN = f"{T}/llama_run"
R = "/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt/iron/applications/llama_3.2_1b"
ARMS = ["ctrlpkt_parallel", "ctrlpkt_parallel_column", "ctrlpkt_parallel_span"]


def point(m, v):
    link = f"{RUN}/build_elf/{m}"
    if os.path.islink(link):
        os.remove(link)
    os.symlink(f"../build_elf_{v}/{m}", link)


out, med = open(f"{T}/g3_llama_ab.txt", "w"), {}
try:
    for k in range(1, 11):
        order = [(m, v) for m in ARMS for v in ("c0", "g3")]
        random.Random(4200 + k).shuffle(order)
        for m, v in order:
            point(m, v)
            for t in (1, 2):
                base = f"{T}/g3ab_{m}_{v}_rep{k}_r{t}"
                cmd = [sys.executable, f"{R}/llama_npu.py", "llama-dummy/model.safetensors", "llama-dummy/tokenizer.model",
                       "--num-tokens", "32", "--prompt-len", "8", "--reconfig-method", m]
                with open(base + ".log", "w") as f:
                    rc = subprocess.run(cmd, cwd=RUN, env=dict(os.environ, LLAMA_DISPATCH_LOG=base + ".disp"),
                                        stdout=f, stderr=subprocess.STDOUT).returncode
                log = open(base + ".log", errors="replace").read()
                comp = log.count("aiecc") + log.count("Compiling")
                d = open(base + ".disp").read().split() if os.path.exists(base + ".disp") else []
                out.write(f"rep={k} {m} {v} try={t} rc={rc} tokens={len(d)} compiled={comp}\n")
                out.flush()
                if comp:
                    out.write("STOP: recompiled\n")
                    sys.exit(1)
                if rc == 0 and len(d) >= 31:
                    med.setdefault((m, v), {})[k] = st.median(float(x) for x in d[4:32])
                    break
                if t == 2:
                    out.write(f"STOP at rep={k} {m} {v}\n")
                    sys.exit(1)
    for m in ARMS:
        out.write(f"{m} g3 - c0, per-invocation median of tokens 4-31: {L.paired(med[(m, 'g3')], med[(m, 'c0')])}\n")
    out.write("AB DONE\n")
finally:
    for m in ARMS:
        point(m, "g3")
    out.close()
```

  - It reads one number per token from the `.disp` file, as `llama_timing.py` counts tokens. If
    `llama_timing_parse.py` reads that file differently (other fields, other units), parse it the way
    `llama_timing_parse.py` does.
  - Run it after a validate, with `python3 $TMPDIR/g3_llama_ab.py > $TMPDIR/g3_llama_ab.out 2>&1`, then validate
    again.
  - It always leaves `build_elf/<m>` pointing at `build_elf_g3/<m>`; ledger that.
  - Expected: every invocation PASS with no recompilation. The paired differences are recorded as measured.
  - If the first symlinked invocation recompiles or fails, stop the campaign. Restore the directory, and record
    that llama's before/after latency was not measured and why.

### Task 19: records

**Files:**
- Modify:
  - rung 19 README (the tools table from Task 7; the checkpoint section from Task 10; a "G3" section with the
    tagger, seed, fold and skip, the identity and image-diff results, the step 2 designs, and the device and latency
    tables);
  - rung 17, 18 and 20 READMEs (a dated G3 line in each device table; rung 20: the `--entries` mode, the pair, the
    shared-channel class);
  - `docs/ctrl-delivery-cleanup-spec.md` (a dated Status line: Plan 1a executed, with pointers to rung 19's
    sections).
- Vault (worktree `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian`, branch `ctrl-pkt-reconf-bcast-0`):
  `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md`, a Progress entry.

- [ ] **Step 1: Write the repo records** from the ledger and the `$TMPDIR` tables:
  - every falsifier with the test or probe that showed it red: FT1, FT1b, FT1c, FT2, FT3, FT4a, FT4b-x, FT4b-s, FT5,
    FT6, FT7, FT8, FG3, FG3b, FG3c and FG3d;
  - the checkpoint table and the overlap scope;
  - G3's counts against the spec's predictions (llama `off`: 2576 packets and 967 chains per token);
  - the stale-field lists with the inertness argument;
  - the device tables and the latency results, "reported, not gated";
  - the one spec deviation: packet destinations are read from `input_physical.mlir`.
- [ ] **Step 2: Commit** `reconfig: records -- Plan 1a (sync_sat checkpoint, G3 on device)`, after pre-commit.
- [ ] **Step 3: Vault Progress entry.** Add `### <date> — Plan 1a: sync_sat and G3`. It covers what was built,
  the checkpoint verdict, G3's measured removal, the device outcome, and what is next (Plan 1b: G2's refusal first,
  G2 recounted on post-G3 artifacts). Commit it in the obsidian worktree. **Do not land**: no merge to `main`, no
  `vault-land`.

### Task 20: whole-branch review

- [ ] **Step 1:** Request a fresh whole-branch review of this plan's commits (base: the plan commit) on the most
  capable model, per superpowers:requesting-code-review. Give it the spec, this plan, the ledger and the Task 15-18
  tables. Address its findings per superpowers:receiving-code-review, and re-run the gates any fix touches.

---

## Falsifier map

| id | where it is shown red (planted) | task |
|---|---|---|
| FT1 | `test_ft1_unawaited` | 5 |
| FT1b | `test_ft1b_tokenless_control` | 5 |
| FT1c | `test_ft1c_payload_token` | 5 |
| FT2 | `test_ft2_sync_without_token` | 5 |
| FT3 | `test_ft3_mux_cleared_in_chain`, `test_ft3_naive_skip_on_fixture`; the real naive-skip build | 6, 14 |
| FT4a | `test_ft4a_payload_write_with_elided_repair` | 6 |
| FT4b-x | `test_ft4b_x_earlier_epoch_repaired` (RED `both`, green `stream`) | 6 |
| FT4b-s | `test_ft4b_s_pushing_chain_writes_its_ctrl` | 6 |
| FT5 | `test_ft5_seed_cross_check`; live on every post-G3 build (`--seed-required`) | 8, 15 |
| FT6 | `test_ft6_overlay_mux_records` | 2 |
| FT7 | `test_ft7_softmax_lock4`; every llama arm at the checkpoint | 7, 10 |
| FT8 | `test_ft8_control_behind_data` | 5 |
| FG3 | `ctrl_pkt_overlay_mux_skip.mlir` red on today's emission; `overlay_only=0` on every arm | 14, 15 |
| FG3b | the `AIE_PROBE_G3_NAIVE` build: `IDENTITY: FAIL` and sync_sat RED; `test_align_removal_only` | 14, 8 |
| FG3c | `ctrl_pkt_overlay_seed_domain.mlir` | 12 |
| FG3d | `test_fg3d_classifier`; `G3-CLASS` on every arm | 8, 15 |

## Spec coverage

| spec item | task |
|---|---|
| TXN decoder moved into the repo | 1 |
| CDO decoder, masked records; PDIs from LOAD_PDI ids via `PDIs`, loud on unresolved | 2 |
| DEFVAL initial image; field maps; Controller_ID re-derived with `columnWiseUniqueIDs = true` and rows, cross-checked against host maskwrites | 3, 6 |
| inputs: TXN, `*.ctrlpkt.bin`, runlist (JSON order + host rule / `--entries`), PDIs, seed file; control vs data | 4 |
| token layer, token-less data contract and counts, control behind data on MM2S0, token survival | 5 |
| NO-TOKEN taught to accept an ordered token-less push | 5 |
| register layer keyed with tile type; LOAD_PDI "CDO over current" / "DEFVAL, then CDO", repeated applied and skipped | 6 |
| landing rule: stream vs stream, host MMIO vs payload, value sets, in-chain self-cut | 6 |
| invariants: mux/demux bits, overlay route, Controller_ID over push-to-sync | 6 |
| host/payload overlap report, per arm, scoped in writing (Softmax RTP) | 7, 10 |
| image diff mode | 8 |
| rung 20 `--entries A,B,A` | 9 |
| checkpoint on every shipped arm, green or scoped, before G3 | 10 |
| G3 tagger, mixed channel, trunk-channel assertion, circuit mux untagged | 11 |
| seed from the overlay, restricted, loud outside Mux/Demux, exported to `.prj` by `aie-expand-load-pdi` under an aiecc option | 12 |
| seed as the base of all three conversions, in-block packets on top, `skipCtrlPktOverlay` only | 13 |
| skip; empty chain not emitted | 14, 15 |
| identity over the whole packet stream; `artifact_diff` of every build; every ctrl-pkt build device-run | 15, 17, 18 |
| sync_sat green on every arm post-G3; RED on the naive skip | 14, 15 |
| device: step 2 on one rung 17 entry (0x4400), three-entry case, shared-channel case, rungs, then llama; ps0 first | 16, 17, 18 |
| latency reported: rung 18 8x4 and llama, paired | 17, 18 |
| records; review | 19, 20 |

**Deviation, recorded:** packet destinations come from `sbx_model`'s walk of the entry's design device in
`input_physical.mlir` (with `npu_materialized.mlir` to name it). The spec says intermediate MLIR is not an input. No
CDO-level route model exists, and building one is not in Plan 1a. The overlay's switch registers the walk assumes
are themselves checked intact against the decoded CDO at every control packet (invariant `OVERLAY-ROUTE`).
