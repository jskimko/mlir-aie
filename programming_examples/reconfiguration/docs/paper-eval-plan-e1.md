<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Paper evaluation E1: the redesigned evaluation's missing arms, floors, probes, model and campaigns (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Revision 1 (2026-09-28).** Not yet reviewed.

**Goal.** Build and run everything the evaluation handoff lists as missing or partial. That is P0-1 to P0-7, P1-1 to
P1-6 and P2, each with the handoff's shared protocol.

**Spec.** vault `1-maps/ctrl-pkt/paper-inband-reconfig-handoff-eval.md` (the handoff; the "shared protocol" section is
the campaign contract). The plan it summarizes is the paper workspace's `tmp/evaldesign/plan.md` §§2, 4, 7, and the
mapping is `tmp/evaldesign/mapping.md`. Executors read the handoff first.

**Architecture.**
- **Compiler (Task 1).** Self-clear moves behind `--reconfig-method` (ctrlpkt, write32). Bare `--load-pdi-to-ctrl-pkt`
  is #3332 again. That is a bug fix: today it rejects upstream's own two-configure test
  (`test/npu-xrt/reconfigure_loadpdi/aie.mlir`, reproduced 2026-09-28: "ctrl-pkt self-clear requires exactly one
  load_pdi per runtime-sequence block, found 2").
- **One-context packaging (Task 2).** A new pair of rung 18 methods builds every configuration into ONE plain full ELF:
  - `METHOD=fused_bw`, blockwrites: `--expand-load-pdis`, the shipped Llama packaging (an `@empty` reset plus
    blockwrites per configuration);
  - `METHOD=fused_cp`, L0 (#3332): `--load-pdi-to-ctrl-pkt`, an overlay reload plus serial control packets per
    configuration.

  Both take the input module from the fold's own `config_union.mlir` (written by `--reconfig-method=loadpdi`) with the
  method marker stripped, so no fold pass runs. The host is unchanged: `--model union`, `main:config_i` in one
  context. Checked offline on 2026-09-28: `fbw.elf` builds in 64 s, and `arm_counts --resets` gives 2 empty loads
  per entry with alternating parity, so each entry's opening reset lands on the PDI the previous entry loaded
  (effective reset count 1).
- **Floors (Task 4).**
  - `aie-split-data-entries` learns the out-of-band shape, where direct writes (and their constant operands) are the
    configuration run. It also learns the plain flow, where there is no marker; the load_pdi preamble then becomes its
    own `<name>_pre` part.
  - It emits a `nop` entry, the empty-dispatch floor.
  - The run-only floor is then `_data` for every union-hosted arm: write32, `fused_bw`, `fused_cp` and every ctrlpkt
    arm.
- **Protocol (Task 5).**
  - `campaign.py` gains a validate bracket and a tally mode: a mismatch is discarded and counted, never re-run, and a
    hang still stops.
  - `lat_stats.py` gains a paired ratio, a floor-subtracted paired ratio and a 2×2 interaction, each with a bootstrap
    CI.
  - `e1_analyze.py` reads its contrasts from a JSON file committed with the predictions.
- **Counts and model (Tasks 3, 9).**
  - `arm_counts.py --model6` gives the six model counts for every method, with one definition per method.
  - `model_fit.py` fits at most 5 of them and reports LOO error, Kendall τ, term necessity and the X5 check. It emits
    the held-out Llama prediction.
- **Falsifiers (Tasks 6, 7).**
  - One new hidden probe, port and rule-slot teardown.
  - Evidence that `PROBE_NODMARESET` is the memory-tile channel teardown on rung 11.
  - An auto-packetize bypass probe, if the compiler walls `AUTOPKT=0`.
  - A seeded config-order permutation in the harness, plus a rung 18 `SUBSET` design, so that a configuration can
    touch a subset of the previous one's tiles.
- **Primitives (Task 8).** A `gen.py --prim rtt` loopback design (shim → memory tile → shim, one element). Its `_data`
  is the RTT. The reset primitive is the `fused_bw` `_pre` part, timed alone.
- **Llama (Task 10).** Offline reconciliations. A `write32` correctness check (it has been built, 322/322, but never
  run on this device). A #3332 arm in amd-iron. A per-part split, through a fused per-entry twin of each arm plus
  data-only entries (a spike with a decision gate).
- **Campaigns (Tasks 11, 12).** Predictions and arm maps are committed first. Then the device runs, in the order the
  handoff requires: micro campaigns, the fit, the committed Llama prediction, the Llama session, and the TDR-prone
  probes last with the user's go-ahead.

**Tech stack:** C++17 (MLIR passes, aiecc), lit/FileCheck, Python 3 (unittest, numpy; the rung 19 tools), GNU make,
XRT and `xrt-smi`, IRON (amd-iron-ctrlpkt).

## Global Constraints
- **Campaign condition:** `HARNESS_PREGAP_US=60` (the arm-map `COND=gap60`), default power mode (never pass or ask for
  `--pmode`), the RunPool host.
- **Statistics floor:** at least 3 launches × 20 passes × 8 reconfigurations, first pass discarded. This plan uses
  T12's 40 reps × `ITERS=30`, `WARMUP=20`.
- **Contrasts are paired within one campaign only.** Never quote a cross-campaign delta.
- **Correctness gate:** every timed dispatch is checked against a sentinel-filled output. A failing run is discarded
  and tallied, never silently re-run.
- **Device discipline:**
  - `xrt-smi validate --run gemm` before and after every session;
  - never pipe, truncate or interrupt a device command (redirect to a file, then read it);
  - wedge-prone items run last, and any TDR-inducing probe needs the user's go-ahead;
  - never ask for a reboot.
- **No build edits during a campaign:** no `common.mk`, Makefile, harness, test.cpp or heavy CPU work while a device
  campaign runs.
- **Rungs 18 and 20 have no aiecc flag stamp:** use a fresh `BUILDDIR` per flag setting.
- **Branch changes stay on `--reconfig-method`:** bare upstream flags keep upstream behaviour. The new
  `--data-only-entries` plain-flow support is our opt-in measurement flag, and changes nothing unless passed.
- **Done means device PASS:** an increment is done only when every changed arm passed on device.
- **Commits:** subject only, prefixed `reconfig: `, no trailers. Commit at task checkpoints.
- **Records:** every number carries its commit, arm map, raw-output path and parsed table.

## Review Focus
1. **An entry whose opening PDI load is skipped by the firmware.** The firmware skips a load at the address it
   just loaded. Two cases need guarding: an odd `NUM` on `fused_cp` (the overlay copies wrap onto the same parity),
   and the host's config order under a permutation (Task 7). Expected: every timed entry pays its reset or overlay
   reload. Pinned by the `NUM` even guard (Task 2) and by `arm_counts --resets` parity per entry, with the order check
   in Task 7 Step 5.
2. **A register write inside the data path under the generalized split** (for example an RTP lock write between two
   DMA tasks). Expected: the entry is left unsplit with the warning, never split with the write moved into `_cfg`.
   Pinned by lit `split_data_entries_write32.mlir` (rewritten) prefix `MIDDLE`.
3. **A split entry with no teardown** (`fused_cp` after Task 1, or a fold entry whose self-clear is empty). Expected:
   no `_clr` is emitted, and the host treats a missing `_clr` as a no-op, not an exception. Pinned by lit prefix
   `NOCLR` and by the `fused_cp DATA=1` device run.
4. **A timeout under tally mode.** Expected: the campaign stops (a hang is never tallied past). Pinned by unittest
   `test_tally_timeout_stops`.
5. **A permuted config order checked against the positional expected value.** Expected: each dispatch is checked
   against `in + 11*config_id`. Pinned by Task 7 Step 4, a device run with `HARNESS_ORDER_SEED`, and by the unittest on
   the permutation helper.

---

## File map

| file | change | task |
|---|---|---|
| `tools/aiecc/aiecc.cpp:1395-1400` | self-clear gated on method | 1 |
| `test/aiecc/load_pdi_to_ctrl_pkt_upstream.mlir` (new) | #3332 two-configure compile, no self-clear | 1 |
| `programming_examples/reconfiguration/common/common.mk:47-81` | `fused_bw`, `fused_cp` methods | 2 |
| `programming_examples/reconfiguration/18-reconfig-scaling/Makefile` | fused rules, `NUM` even guard, `DATA` for all union arms, `SUBSET`, `PRIM` | 2, 4, 7, 8 |
| `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/arm_counts.py` | plain-flow ctrl payload, `--model6`, `--unique` | 3, 10 |
| `lib/Dialect/AIEX/Transforms/AIESplitDataEntries.cpp` | out-of-band shape, plain flow `_pre`, `nop` | 4 |
| `test/dialect/AIEX/split_data_entries_{write32,no_marker,plain,nop}.mlir` | pins | 4 |
| `programming_examples/reconfiguration/18-reconfig-scaling/test.cpp` | sentinel fill, optional `_clr`, `--time-part`, `--empty-entry`, subset check | 4, 7, 8 |
| `programming_examples/reconfiguration/common/harness.h` | `HARNESS_ORDER_SEED` permutation | 7 |
| `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/{campaign,lat_stats}.py`, `test_tools.py` | validate bracket, tally, ratios, interaction | 5 |
| `programming_examples/reconfiguration/docs/sdd/e1/` (new) | `e1_analyze.py`, `model_fit.py`, `orderings.py`, arm maps, predictions, README | 5, 7, 9, 11, 12 |
| `tools/aiecc/CommandLineOptions.h`, `aiecc.cpp`, `AIEXPasses.td`, `AIEExpandLoadPdi.cpp`, `lib/Targets/AIERT.cpp` | `--ctrlpkt-probe-no-port-teardown` | 6 |
| `programming_examples/reconfiguration/18-reconfig-scaling/gen.py` | `--subset-from`, `--prim rtt` | 7, 8 |
| `amd-iron-ctrlpkt/iron/common/compilation/base.py`, `llama_inference_harness.py` | `inband3332` method; twin build | 10 |

`$R` = `programming_examples/reconfiguration`, `$T` = `$R/19-ctrl-multicast-bench/tools`, `$E` = `$R/docs/sdd/e1`.
The ledger is `.superpowers/sdd/paper-eval-plan-e1/progress.md` (untracked; one entry per step with its numbers).

---

### Task 0: start gate, state and suites

**Files:** none tracked. Creates the ledger.

- [ ] **Step 1: Environment and gates.**

```bash
source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh; cd /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie
pgrep -af 'test[.]exe|[x]rt-smi|[l]lama_npu|[r]econfig_correctness' && echo "GATE: a device command is running -- stop" || echo "no device command"
git log --oneline -1; git status --short --untracked-files=no | wc -l
mkdir -p .superpowers/sdd/paper-eval-plan-e1 $TMPDIR/e1
```

  Expected: `no device command`, 0 modified tracked files. Ledger the HEAD hash as `E1_BASE`.

- [ ] **Step 2: Baseline suites** (the numbers every later task compares against).

```bash
ninja -C build install > $TMPDIR/e1/ninja_t0.log 2>&1; echo rc=$?
lit -s build/test/dialect/AIEX build/test/aiecc build/test/Targets > $TMPDIR/e1/lit_t0.log 2>&1; tail -n 6 $TMPDIR/e1/lit_t0.log
(cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/e1/tools_t0.log 2>&1; tail -n 3 $TMPDIR/e1/tools_t0.log)
xrt-smi validate --run gemm > $TMPDIR/e1/validate_t0.log 2>&1; grep -c PASSED $TMPDIR/e1/validate_t0.log
```

  Expected: rc=0, the lit and unittest pass counts (ledger them), and validate PASSED. A failure here is ledgered
  and stops the plan.

---

### Task 1: self-clear only on the fold methods; bare `--load-pdi-to-ctrl-pkt` is #3332 again

**Files:**
- Modify: `tools/aiecc/aiecc.cpp:1395-1400`
- Create: `test/aiecc/load_pdi_to_ctrl_pkt_upstream.mlir`

**Interfaces:** Produces: bare `--load-pdi-to-ctrl-pkt` emits no `selfclear_*` ops and accepts several load_pdis
per block (Task 2's `fused_cp`, Task 10's Llama #3332 arm).

- [ ] **Step 1: Write the failing lit test.**

```mlir
//===- load_pdi_to_ctrl_pkt_upstream.mlir -----------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// REQUIRES: peano

// Bare --load-pdi-to-ctrl-pkt is the #3332 drop-in: every load_pdi becomes an
// overlay reload plus control packets, and the reload resets the array, so no
// self-clear teardown is emitted (self-clear belongs to the resident-overlay
// --reconfig-method folds). Upstream's own two-configure design, with both
// load_pdis in one runtime-sequence block, must compile.

// RUN: rm -rf %t && mkdir -p %t && cd %t
// RUN: aiecc --no-progress --get-full-elf --load-pdi-to-ctrl-pkt --get-ctrlpkt --dump-intermediates --tmpdir=%t/prj %S/../npu-xrt/reconfigure_loadpdi/aie.mlir
// RUN: FileCheck %s --input-file=%t/prj/npu_expanded.mlir

// CHECK:     aiex.npu.load_pdi {device_ref = @ctrl_pkt_overlay
// CHECK:     aiex.npu.load_pdi {device_ref = @ctrl_pkt_overlay_copy
// CHECK-NOT: selfclear_
```

- [ ] **Step 2: Run it, and check that it fails.**

  Run: `lit -v build/test/aiecc/load_pdi_to_ctrl_pkt_upstream.mlir`

  Expected: FAIL, with `ctrl-pkt self-clear requires exactly one load_pdi per runtime-sequence block, found 2`. If
  the overlay symbol names differ from `@ctrl_pkt_overlay` / `_copy`, read them from `%t/prj/npu_expanded.mlir` of the
  passing build in Step 4 and correct the two CHECK lines. The CHECK-NOT is the assertion that matters.

- [ ] **Step 3: Gate self-clear on the method.** Replace `aiecc.cpp:1397-1400`:

```cpp
  // Self-clear teardown belongs to the resident-overlay folds
  // (--reconfig-method=ctrlpkt|write32): the overlay stays live across
  // configs, so each config must tear down the data ports and DMA state it
  // left. Bare --load-pdi-to-ctrl-pkt is the #3332 drop-in: every config
  // reloads the overlay PDI, which resets the array, so it needs none (and
  // must accept several load_pdis per block, as upstream does).
  bool selfClear = method == ReconfigMethod::Ctrlpkt || resetFree;
```

- [ ] **Step 4: Rebuild; the test passes; no regressions.**

```bash
ninja -C build install > $TMPDIR/e1/ninja_t1.log 2>&1; echo rc=$?
lit -v build/test/aiecc/load_pdi_to_ctrl_pkt_upstream.mlir 2>&1 | tail -n 3
lit -s build/test/dialect/AIEX build/test/aiecc build/test/Targets > $TMPDIR/e1/lit_t1.log 2>&1; tail -n 6 $TMPDIR/e1/lit_t1.log
```

  Expected: PASS, and the suite counts equal Task 0 plus 1.

- [ ] **Step 5: The fold arms are byte-identical.** Rebuild T12's `pg1_P0`, `sser_P0`, `w32_P0` and `ps8_P0` into
  fresh dirs, then compare every `.bin` and the ELF against the `t12_*` builds, masking the bootgen PDI headers (4-8
  nondeterministic bytes: compare `npu_insts*.bin` and `*.ctrlpkt.bin` with `cmp`, and PDIs from byte 64).

```bash
cd $R/18-reconfig-scaling
for a in "pg1_P0 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1" "sser_P0 METHOD=ctrlpkt PARALLEL=0 SORT=on" "w32_P0 METHOD=write32" "ps8_P0 METHOD=ctrlpkt PARALLEL=1 PROBE_SPLIT=8"; do
  set -- $a; n=$1; shift
  make BUILDDIR=e1id_$n COLS=8 ROWS=4 NUM=8 PAD=0 "$@" all > $TMPDIR/e1/id_$n.log 2>&1 || echo "BUILD FAIL $n"
  for f in $(cd t12_$n && ls */npu_insts*.bin */*.ctrlpkt.bin 2>/dev/null); do cmp -s t12_$n/$f e1id_$n/$f || echo "DIFF $n $f"; done
done; echo done
```

  Expected: `done` with no `DIFF` or `BUILD FAIL` lines.

- [ ] **Step 6: The bare path against the merge-base aiecc** (the #3332 identity). Build the merge-base's aiecc in a
  worktree against the same LLVM, then compile upstream's design with both and diff.

```bash
git worktree add $TMPDIR/e1/mb af819a802 > /dev/null 2>&1
grep -E '^(MLIR_DIR|LLVM_DIR|CMAKE_BUILD_TYPE|Python3_EXECUTABLE|PEANO_INSTALL_DIR|XRT_ROOT)[:=]' build/CMakeCache.txt > $TMPDIR/e1/mb_cache.txt
cmake -G Ninja -S $TMPDIR/e1/mb -B $TMPDIR/e1/mb/build $(sed -E 's/^([A-Z_0-9]+):[A-Z]+=/-D\1=/' $TMPDIR/e1/mb_cache.txt) > $TMPDIR/e1/mb_cmake.log 2>&1
ninja -C $TMPDIR/e1/mb/build install > $TMPDIR/e1/mb_ninja.log 2>&1; echo rc=$?
for w in cur mb; do A=$([ $w = cur ] && echo aiecc || echo $TMPDIR/e1/mb/build/../install/bin/aiecc)
  rm -rf $TMPDIR/e1/l0_$w && mkdir -p $TMPDIR/e1/l0_$w && (cd $TMPDIR/e1/l0_$w && $A --no-progress --get-full-elf --load-pdi-to-ctrl-pkt --get-ctrlpkt --dump-intermediates --tmpdir=prj $PWD/test/npu-xrt/reconfigure_loadpdi/aie.mlir > aiecc.log 2>&1; echo "$w rc=$?"); done
for f in $(cd $TMPDIR/e1/l0_mb/prj && ls *.bin); do cmp -s $TMPDIR/e1/l0_mb/prj/$f $TMPDIR/e1/l0_cur/prj/$f && echo "SAME $f" || echo "DIFF $f"; done
```

  Expected: both builds rc=0, and `SAME` on every instruction and ctrlpkt `.bin`. Ledger any `DIFF`; each one is a
  count difference the paper records, per the identity-is-a-measurement rule. Never narrow the fix to make one go
  away. If the merge-base install cannot run from the worktree (for example, a runtime-library path), ledger the
  reason and diff the two `npu_expanded.mlir` with the source locations stripped (`sed 's/ loc(.*)//'`) instead.

- [ ] **Step 7: Upstream's positive control on device.**

  Run: `lit -v build/test/npu-xrt/reconfigure_loadpdi/run_ctrlpkt.lit > $TMPDIR/e1/l0_lit_dev.log 2>&1; tail -n 4 $TMPDIR/e1/l0_lit_dev.log`

  Expected: PASS. Also run `run_loadpdi.lit` and `run_write32s.lit` the same way, and expect PASS.

- [ ] **Step 8: Commit.**

```bash
git add tools/aiecc/aiecc.cpp test/aiecc/load_pdi_to_ctrl_pkt_upstream.mlir
git commit -m "reconfig: self-clear only on the --reconfig-method folds -- bare --load-pdi-to-ctrl-pkt is #3332 again (upstream's two-configure test compiles and passes on device); fold arms byte-identical"
```

---

### Task 2: one-context packaging on rung 18: `fused_bw` (blockwrites) and `fused_cp` (L0, #3332)

**Files:**
- Modify: `$R/common/common.mk:57-81`
- Modify: `$R/18-reconfig-scaling/Makefile` (the union rule at the end; `MODEL`; guards)

**Interfaces:**
- Consumes: Task 1 (`fused_cp` needs the bare path without self-clear).
- Produces: `METHOD=fused_bw|fused_cp` builds `$(BUILDDIR)/overlay_<NUM>_fbw…elf` / `_fcp…elf` exposing
  `main:config_1..NUM`, run with `--model union`; `$(BUILDDIR)/fused_union.mlir`.

- [ ] **Step 1: Accept the methods** (`common.mk`). In the method check and the `ifeq` chain:

```make
ifeq ($(filter $(METHOD),loadpdi write32 ctrlpkt cold warm fused_bw fused_cp),)
$(error METHOD must be loadpdi, write32, ctrlpkt, cold, warm, fused_bw or fused_cp)
endif
```

  Add these branches before the final `else`:

```make
else ifeq ($(METHOD),fused_bw)
ARM      := 6
arm_tag  := _fbw
arm_desc := arm6 fused blockwrites (one context, @empty reset + blockwrites per config)
else ifeq ($(METHOD),fused_cp)
ARM      := 7
arm_tag  := _fcp
arm_desc := arm7 fused #3332 (one context, overlay reload + serial ctrl packets per config)
```

  Add the comment lines under `METHOD=ctrlpkt` in the header block:

```make
#   METHOD=fused_bw -> arm 6: every config in ONE plain full ELF, --expand-load-pdis (llama's shipped packaging).
#   METHOD=fused_cp -> arm 7: every config in ONE plain full ELF, --load-pdi-to-ctrl-pkt (#3332 as upstream, L0).
```

- [ ] **Step 2: Rung 18 rules.** Replace the final union rule (`$(BUILDDIR)/$(overlay_elf): $(CONFIG_DESIGNS)` …)
  with:

```make
# fused_bw / fused_cp: the fold writes its union module (a tile-less host
# @main with one @config_i sequence = aiex.configure of @config_i_config) to
# <tmpdir>/config_union.mlir before any pass runs. With the method marker
# stripped, a PLAIN aiecc builds it into one ELF, one hw_context, per-config
# entries main:config_i -- no --reconfig-method pass runs. The fold used to
# write it is loadpdi (the only one that adds nothing to the union module).
FUSED := $(filter fused_bw fused_cp,$(METHOD))
ifneq ($(FUSED),)
ifneq ($(shell echo $$(( $(NUM) % 2 ))),0)
$(error METHOD=$(METHOD) needs an even NUM: the reset/overlay PDIs alternate parity per entry, and an odd NUM wraps config_1 onto the PDI config_NUM just loaded, which the firmware skips)
endif
fused_flag := $(if $(filter fused_bw,$(METHOD)),--expand-load-pdis,--load-pdi-to-ctrl-pkt --get-ctrlpkt)
$(BUILDDIR)/fused_union.mlir: $(CONFIG_DESIGNS)
	@echo "==>  aiecc    $@  (union module for $(METHOD))"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) --get-full-elf --reconfig-method=loadpdi \
	  --full-elf-name=fused_scratch.elf --tmpdir=fused_union.prj --output-dir=fused_scratch \
	  $(notdir $(CONFIG_DESIGNS))
	$(Q)sed 's/ {aiex.entry_device = {[^}]*}}//' $(BUILDDIR)/fused_union.prj/config_union.mlir > $@
	$(Q)! grep -q entry_device $@
$(BUILDDIR)/$(overlay_elf): $(BUILDDIR)/fused_union.mlir
	@echo "==>  aiecc    $@  ($(METHOD) ROWS=$(ROWS) COLS=$(COLS), plain $(fused_flag))"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) --get-full-elf $(fused_flag) $(strip $(data_flag)) \
	  --full-elf-name=$(overlay_elf) --dump-intermediates --tmpdir=$(overlay_prj) \
	  --output-dir=. fused_union.mlir
else
$(BUILDDIR)/$(overlay_elf): $(CONFIG_DESIGNS)
	@echo "==>  aiecc    $@  (ROWS=$(ROWS) COLS=$(COLS) METHOD=$(METHOD) PARALLEL=$(PARALLEL))"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) $(overlay_sel) \
	  --full-elf-name=$(overlay_elf) --dump-intermediates --tmpdir=$(overlay_prj) \
	  --output-dir=. $(notdir $(CONFIG_DESIGNS))
endif
```

  `MODEL` stays `union` for them (only `cold`/`warm` are wholectx). `par_flag`, `mcast_on` and `sort_tag` already
  key on `METHOD=ctrlpkt`, so they are empty for the fused arms. Also add the two arms to the header's "Arms" comment.

- [ ] **Step 3: Build both, and check their shape offline.**

```bash
cd $R/18-reconfig-scaling
for m in fused_bw fused_cp; do make BUILDDIR=e1_${m}_P0 METHOD=$m COLS=8 ROWS=4 NUM=8 PAD=0 all > $TMPDIR/e1/b_$m.log 2>&1; echo "$m rc=$?"
  python3 $T/arm_counts.py e1_${m}_P0 --resets > $TMPDIR/e1/c_$m.txt 2>&1; grep -E "^config_|RESETS" $TMPDIR/e1/c_$m.txt; done
make METHOD=fused_cp NUM=7 BUILDDIR=e1_odd all 2>&1 | grep -c "needs an even NUM"
```

  Expected:
  - Both rc=0.
  - `fused_bw`: every entry has `loadpdi=2 empty=2`, with `devices` alternating `empty_0;empty_1` and
    `empty_1;empty_0`.
  - `fused_cp`: every entry has one overlay load, alternating `ctrl_pkt_overlay` / `ctrl_pkt_overlay_copy`, and no
    `empty`.
  - The odd `NUM` build refuses (count 1).

- [ ] **Step 4: Device correctness** (Done means device PASS).

```bash
for m in fused_bw fused_cp; do make BUILDDIR=e1_${m}_P0 METHOD=$m COLS=8 ROWS=4 NUM=8 PAD=0 WARMUP=2 ITERS=5 run > $TMPDIR/e1/r_$m.log 2>&1; echo "$m rc=$?"; grep -E "result=|timeouts|mismatch" $TMPDIR/e1/r_$m.log; done
```

  Expected: `result=PASS`, 0 timeouts for both. `fused_cp` is the first device run of #3332 on this rung. If it
  hangs, stop, run validate (let it finish) and ledger it. Do not retry; a hang is a finding about #3332 at 8x4 and
  goes to the user.

- [ ] **Step 5: Commit.**

```bash
git add $R/common/common.mk $R/18-reconfig-scaling/Makefile
git commit -m "reconfig: rung 18 fused_bw / fused_cp -- every config in one plain full ELF and one context (blockwrites as llama ships it; #3332 as upstream), from the fold's union module; device PASS 8x4"
```

---

### Task 3: counts: plain-flow ctrl payload, the six model counts for every method, and the L1 decision

**Files:**
- Modify: `$T/arm_counts.py`
- Modify: `$T/test_tools.py` (a `Model6` class)

**Interfaces:**
- Consumes: Task 2 builds.
- Produces: `arm_counts.py <path> --model6 [--json F]` prints one row per entry,
  `entry,awaits_crit,epochs,transfers,total_words,lane_words,resets`, the six model terms (definitions below; the
  model reads only these). A `MODEL6` row is also written in `--json` output as `{"entry": {...six keys...}}`.

**Definitions** (one per method; the paper's methods sentence quotes this table):

| term | ctrlpkt fold (any schedule) | `fused_cp` (#3332) | write32 fold, `fused_bw` | loadpdi fold, warm |
|---|---|---|---|---|
| `awaits_crit` | `crit_awaits` | its ctrl awaits (serial: all critical) | 0 | 0 |
| `epochs` | `epochs` | its epochs from `sbx_model` | 0 | 0 |
| `transfers` | `transfers` | `transfers` | 0 | 0 |
| `total_words` | `ctrl_bytes / 4` | `ctrl_bytes / 4` | `cp_write_bytes / 4` | 0 |
| `lane_words` | `max_lane_words` | `max_lane_words` | `cp_write_bytes / 4` (one CP lane) | 0 |
| `resets` | 0 | effective PDI loads (overlay reloads that are not skipped) | `fused_bw`: effective `@empty` loads; write32: 0 | effective PDI loads |

An effective load is a LOAD_PDI whose device differs from the last device loaded in the previous entry, following the
host's config order 1..N, cyclic.

- [ ] **Step 1: Find the plain flow's ctrl payload.** `ls $R/18-reconfig-scaling/e1_fused_cp_P0/*.prj | grep -i ctrl`,
  and read how `arm_counts.py` loads the fold's payload (its `ctrl_pkt_overlay_config.json` branch). Ledger the file
  names the plain flow writes. Expected: a per-sequence `*.ctrlpkt.bin`, like the fold's
  `full_elf_main_configs_<i>.ctrlpkt.bin`.

- [ ] **Step 2: Write the failing tests** (add to `test_tools.py`; the fixtures are the Task 2 builds, skipped when
  absent, like `Artifacts`).

```python
class Model6(unittest.TestCase):
    R18 = os.path.join(os.path.dirname(__file__), "..", "..", "18-reconfig-scaling")

    def rows(self, d):
        p = os.path.join(self.R18, d)
        if not os.path.isdir(p):
            self.skipTest(f"{d} not built")
        return arm_counts.model6(arm_counts.load(p))

    def test_fused_bw_one_effective_reset_per_entry(self):
        rows = self.rows("e1_fused_bw_P0")
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r["resets"] == 1 for r in rows.values()))
        self.assertTrue(all(r["awaits_crit"] == 0 for r in rows.values()))

    def test_fused_cp_is_serial_with_ctrl_counts(self):
        rows = self.rows("e1_fused_cp_P0")
        self.assertTrue(all(r["resets"] == 1 for r in rows.values()))
        self.assertTrue(all(r["transfers"] > 0 for r in rows.values()))
        self.assertTrue(all(r["lane_words"] == r["total_words"] for r in rows.values()))

    def test_pg1_matches_t12_counts(self):
        rows = self.rows("t12_pg1_P0")
        self.assertEqual(rows["config_1"]["lane_words"], 2137)
        self.assertEqual(rows["config_1"]["awaits_crit"], 2)
        self.assertEqual(rows["config_1"]["resets"], 0)
```

  `arm_counts.load` and `arm_counts.model6` are the names this task adds. If `arm_counts.py` already has a loader
  function, name it `load`, or make `load` a thin alias of it.

- [ ] **Step 3: Run; the tests fail** (`AttributeError: module 'arm_counts' has no attribute 'model6'`).

- [ ] **Step 4: Implement.**
  - A plain-ELF ctrl branch: when the `.prj` holds `full_elf_config.json` and per-sequence ctrlpkt payloads (Step
    1), fill the ctrl fields through the same readers the fold branch uses (`sync_model`, `sync_sat.match_syncs`,
    `sbx_model.epochs`).
  - `model6(counts)` applies the table above.
  - `effective_resets(entries)` implements the cyclic rule.
  - A `--model6` CLI flag prints the rows.

- [ ] **Step 5: Run the tests; they pass.** Also check that `arm_counts.py t12_pg1_P0` without `--model6` prints
  exactly what it printed at Task 0 (`diff` against `$TMPDIR/ac_t12_pg1_P0.txt`).

- [ ] **Step 6: The L1 decision (P0-1).** L1 is "L0's stream with the reset removed and the overlay resident". Build
  the unsorted serial fold (`METHOD=ctrlpkt PARALLEL=0 SORT=auto`, `BUILDDIR=e1_user_P0`) and compare it against
  `fused_cp`, per config:

```bash
python3 $T/arm_counts.py $R/18-reconfig-scaling/e1_fused_cp_P0 --vs $R/18-reconfig-scaling/e1_user_P0 > $TMPDIR/e1/l1_vs.txt; cat $TMPDIR/e1/l1_vs.txt
python3 - <<'EOF'
import glob, hashlib, os, sys
R = os.environ["R"] + "/18-reconfig-scaling"
def pk(d, i):
    f = sorted(glob.glob(f"{R}/{d}/*.prj/*config*_{i}*.ctrlpkt.bin")) or sorted(glob.glob(f"{R}/{d}/*.prj/*config_{i}*ctrlpkt*.bin"))
    return hashlib.sha256(open(f[0], "rb").read()).hexdigest() if f else None
for i in range(1, 9):
    print(i, pk("e1_fused_cp_P0", i) == pk("e1_user_P0", i))
EOF
```

  Decision rule, ledgered:
  - If the configuration packets match per config and the only `--vs` differences are the overlay reload and the
    self-clear run, L1 = `e1_user_P0`. The self-clear is part of the L0→L1 step: residency requires it.
  - Otherwise L1 is still `e1_user_P0`, and the `--vs` table is the recorded count difference (the handoff allows
    either).
  - State in the ledger whether #3332 already batches same-tile writes. That is the P0-1 prediction for L1 − L2:
    compare `transfers` of `e1_user_P0` and `sser` (`SORT=on`).

- [ ] **Step 7: Commit.**

```bash
git add $T/arm_counts.py $T/test_tools.py
git commit -m "reconfig: arm_counts --model6 -- the six model counts for every method (plain #3332 ctrl payload read, effective resets by cyclic entry order); L1 = unsorted serial fold, count differences recorded"
```

---

### Task 4: floors for every arm: out-of-band and plain-flow data-only entries, and the empty dispatch

**Files:**
- Modify: `lib/Dialect/AIEX/Transforms/AIESplitDataEntries.cpp`
- Modify: `test/dialect/AIEX/split_data_entries_write32.mlir`, `split_data_entries_no_marker.mlir`
- Create: `test/dialect/AIEX/split_data_entries_plain.mlir`, `split_data_entries_nop.mlir`
- Modify: `$R/18-reconfig-scaling/Makefile` (DATA gate), `$R/18-reconfig-scaling/test.cpp`

**Interfaces:**
- Consumes: Task 2 builds.
- Produces:
  - With `--data-only-entries`, each reconfiguring entry `<n>` gains `<n>_cfg`, `<n>_data` and `<n>_clr`. `<n>_clr`
    is omitted when there is no teardown. In the plain flow only, a `<n>_pre` (the load_pdi preamble) is also added.
  - One `nop` sequence (no arguments, no ops) on the host device.
  - Host flags `--time-part entry|pre|data` (`--data-entry 1` stays as an alias of `--time-part data`) and
    `--empty-entry 1`.

**Split rules** (the pass header comment is rewritten to say exactly this):
- A configuration op is a `control_packet`, `npu.write32`, `npu.maskwrite32` or `npu.blockwrite`. A memory-effect-free
  op (`arith.constant`, `memref.get_global`) belongs to the run of the op that uses it, provided every user of it is a
  configuration op.
- The entry shape is `load_pdi* config+ data config*`, plus a trailing `load_pdi*` in the plain flow.
  - `_cfg` is the leading configuration run.
  - `_data` is everything between the runs. It must contain no configuration op or load_pdi at any depth; otherwise
    the entry is unsplit with the warning.
  - `_clr` is the trailing configuration run and any trailing load_pdis. It is omitted when empty.
- **The host device.** With a marker, the marked device only; the preamble is dropped from the parts, as today (the
  fold's apply pass owns it). Without a marker in the module, every device with a sequence holding a load_pdi; the
  preamble becomes `<n>_pre`, because nothing downstream owns it.

- [ ] **Step 1: Write the failing lit tests.**
  - Rewrite `split_data_entries_write32.mlir` with two prefixes:
    - `LEAD` (a write32 before the first DMA op joins `_cfg` and the entry splits);
    - `MIDDLE` (a write32 between two DMA tasks: unsplit, with the warning).
  - Create `split_data_entries_plain.mlir`:
    - no marker; `load_pdi @empty_0`, constants plus maskwrite32s, a DMA task, trailing maskwrites, `load_pdi
      @empty_1`;
    - CHECK `@cfg_pre` holding only the first load_pdi;
    - `@cfg_cfg` holding the maskwrites and their constants;
    - `@cfg_data` holding the DMA ops and no `npu.`-write;
    - `@cfg_clr` holding the trailing writes and the second load_pdi.
    - A second device in the same file, with a ctrl-packet entry and no teardown (prefix `NOCLR`), gets `_cfg` and
      `_data` and no `_clr`.
  - Create `split_data_entries_nop.mlir`: every run of the pass on a module with a host adds exactly one
    `aie.runtime_sequence @nop()` with an empty body (CHECK plus `CHECK-COUNT-1`).
  - Update `split_data_entries_no_marker.mlir`: its entry has a load_pdi, so under the new rule it now splits with a
    `_pre`. Rename it `split_data_entries_no_marker_plain.mlir` if the old name misleads, and fix the header comment to
    say that the pass is opt-in (`--data-only-entries`), so an unmarked module is the plain flow, not a no-op.

  The MLIR bodies follow the existing `split_data_entries_write32.mlir` fixture: an `aie.device(npu2)` with `%t =
  aie.tile(0, 0)`, `aie.shim_dma_allocation @shim_alloc (%t, MM2S, 0)`, and one `aie.runtime_sequence
  @cfg(%s: memref<8xi32>)`.

- [ ] **Step 2: Run them; they fail.** `lit -v build/test/dialect/AIEX/split_data_entries*.mlir`. Expected: the new
  prefixes fail, and the old write32 test fails as rewritten.

- [ ] **Step 3: Implement.** In `AIESplitDataEntries.cpp`:

```cpp
// A configuration op: the control packets of in-band delivery, or the direct
// register writes of out-of-band delivery (write32 / blockwrites).
bool isConfigOp(Operation *op) {
  return isa<AIEX::NpuControlPacketOp, AIEX::NpuWrite32Op,
             AIEX::NpuBlockWriteOp, AIEX::NpuMaskWrite32Op>(op);
}

// Part of a configuration run: a configuration op, or a side-effect-free
// value producer (arith.constant, memref.get_global) whose every user is one.
bool inConfigRun(Operation *op) {
  if (isConfigOp(op))
    return true;
  return mlir::isMemoryEffectFree(op) && !op->use_empty() &&
         llvm::all_of(op->getUsers(), isConfigOp);
}
```

  `findParts(ops, why, plain)` becomes:

```cpp
  size_t n = ops.size(), i = 0;
  while (i < n && isa<AIEX::NpuLoadPdiOp>(ops[i]))
    ++i;
  Parts p{i, i, n};
  while (p.dataBegin < n && inConfigRun(ops[p.dataBegin]))
    ++p.dataBegin;
  while (p.clrBegin > p.dataBegin &&
         (inConfigRun(ops[p.clrBegin - 1]) ||
          (plain && isa<AIEX::NpuLoadPdiOp>(ops[p.clrBegin - 1]))))
    --p.clrBegin;
  if (p.dataBegin == p.cfgBegin) {
    why = "no leading configuration run";
    return failure();
  }
  if (p.clrBegin == p.dataBegin) {
    why = "no data-path ops between the configuration runs";
    return failure();
  }
  // the existing walk over [dataBegin, clrBegin) for a control_packet,
  // load_pdi or register write, unchanged
```

  `runOnOperation`:
  - Collect the host devices per the rule above (`plain` = no device in the module carries `kEntryDeviceAttr`).
  - For each split entry, emit `_pre` over `[0, cfgBegin)` only when `plain && cfgBegin > 0`, then `_cfg` and
    `_data`, and `_clr` only when `clrBegin < n`.
  - After the loop, add one `@nop` per host device:

```cpp
      OpBuilder nb(dev.getBody()->getTerminator());
      auto nop = AIE::RuntimeSequenceOp::create(nb, dev.getLoc(),
                                                nb.getStringAttr("nop"));
      nop.getBody().emplaceBlock();
```

  If `RuntimeSequenceOp` has no such builder, clone the first entry with `emitPart(b, s, "nop", 0, 0)` and erase its
  block arguments. `emitPart` with an empty range already keeps no ops.

- [ ] **Step 4: Rebuild; the lit tests pass; the existing fold floors are byte-identical.**

```bash
ninja -C build install > $TMPDIR/e1/ninja_t4.log 2>&1; echo rc=$?
lit -v build/test/dialect/AIEX/split_data_entries*.mlir 2>&1 | tail -n 4
cd $R/18-reconfig-scaling; make BUILDDIR=e1id_floor_pg1 COLS=8 ROWS=4 NUM=8 PAD=0 METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1 DATA=1 all > $TMPDIR/e1/id_floor.log 2>&1
for f in $(cd t12_floor_pg1 && ls */npu_insts*.bin */*.ctrlpkt.bin); do cmp -s t12_floor_pg1/$f e1id_floor_pg1/$f || echo "DIFF $f"; done; echo done
```

  Expected: PASS, `done`, and no `DIFF` other than the one new `nop` entry's instruction file (ledger its name). If
  the fold's apply pass or the ELF writer rejects an empty `nop` sequence, ledger the error and give `nop` a single
  `aiex.npu.maskwrite32` with mask 0 to a shim tile's scratch address (no state change). Record that in the pass
  header.

- [ ] **Step 5: The rung and the host.**
  - Makefile: drop the `DATA=1 needs METHOD=ctrlpkt` error. Allow `DATA=1` for `write32`, `fused_bw`, `fused_cp` and
    `ctrlpkt`; keep refusing `loadpdi`, `cold` and `warm`, whose floors are T12's `N1` arms. Pass `data_flag` in the
    fused rule (Task 2 already includes it). Add `TIME_PART ?= $(if $(filter-out 0,$(strip $(DATA_ENTRY))),data,entry)`
    and `EMPTY_ENTRY ?= 0` to `run_args` (`--time-part $(TIME_PART)$(if $(filter 1,$(EMPTY_ENTRY)), --empty-entry 1)`).
  - `test.cpp`:
    - The sentinel: replace `std::memset(out_map[c], 0, bytes)` with `std::fill_n(out_map[c], per, (T)0x5EED5EED)`.
      Change the `WEDGE_DIAG` class `zero` to `sentinel` (`v == (T)0x5EED5EED`).
    - `_clr` is optional: look it up with the same `try`/`catch` pattern as `try_init_kernel`. Keep a
      `std::vector<std::optional<xrt::ext::kernel>>`, and skip the dispatch when absent.
    - `--time-part pre`: time `main:config_<i>_pre` alone, with no data, no output check and no other part.
      `--time-part data`: today's `--data-entry`, with the untimed `_pre` (when present) and `_cfg` before it and
      `_clr` after it.
    - `--empty-entry 1`: time `main:nop`, with a run built without `bind` (it takes no arguments) and no output check.
    - Parse `--time-part` and `--empty-entry` in `harness.h` next to `--data-entry` (`Config` gains
      `std::string time_part = "entry"` and `int empty_entry = 0`; `--data-entry 1` sets `time_part = "data"`).

- [ ] **Step 6: Build and run every floor on device.** For `m` in write32, `fused_bw`, `fused_cp`, and ctrlpkt
  `PARALLEL=1 MERGE_ENABLE=1`, build with `DATA=1` (fresh `BUILDDIR=e1_<m>_floor`), then run three times: the whole
  entry (`TIME_PART=entry`), the run-only floor (`TIME_PART=data`) and the empty dispatch (`EMPTY_ENTRY=1`). Use
  `WARMUP=2 ITERS=5`, each redirected to `$TMPDIR/e1/floor_<m>_<part>.log`.

  Expected: 12/12 `result=PASS`, 0 timeouts. The `data` level is below the `entry` level for every arm, and `nop` is
  below every `data`. A `data` arm that fails correctness is not accepted, because the split changed what runs.
  Ledger it and stop the task.

- [ ] **Step 7: Commit.**

```bash
git add lib/Dialect/AIEX/Transforms/AIESplitDataEntries.cpp test/dialect/AIEX/split_data_entries*.mlir $R/18-reconfig-scaling/Makefile $R/18-reconfig-scaling/test.cpp $R/common/harness.h
git commit -m "reconfig: floors for every arm -- data-only entries split direct-write configs and the plain flow (_pre), plus a nop empty-dispatch entry; rung 18 DATA=1 on write32/fused_bw/fused_cp, sentinel-filled outputs; device PASS"
```

---

### Task 5: campaign protocol: validate bracket, tally, ratios, interaction, JSON contrasts

**Files:**
- Modify: `$T/campaign.py`, `$T/lat_stats.py`, `$T/test_tools.py`
- Create: `$E/e1_analyze.py`

**Interfaces:**
- Produces:
  - `lat_stats.paired_ratio(a, b, fa=None, fb=None) -> {n, median_ratio, lo, hi}` (`a`, `b`, `fa` and `fb` are dicts
    rep → level; with floors, the per-rep ratio is (a−fa)/(b−fb));
  - `lat_stats.interaction(y00, y10, y01, y11) -> {n, median_I, lo, hi}` with I = (y11−y01)−(y10−y00) per rep;
  - `campaign.run_campaign(..., tally=False, validate=None)`;
  - `e1_analyze.py <tag> <contrasts.json> [--out F]`.

- [ ] **Step 1: Write the failing tests** (`test_tools.py`).

```python
class Stats(unittest.TestCase):
    def test_paired_ratio_exact(self):
        a = {k: 2.0 * k for k in range(1, 21)}
        b = {k: 1.0 * k for k in range(1, 21)}
        r = lat_stats.paired_ratio(a, b)
        self.assertEqual(r["n"], 20)
        self.assertAlmostEqual(r["median_ratio"], 2.0)
        self.assertAlmostEqual(r["lo"], 2.0)
        self.assertAlmostEqual(r["hi"], 2.0)

    def test_paired_ratio_floor_subtracted(self):
        a = {k: 110.0 for k in range(1, 11)}
        b = {k: 60.0 for k in range(1, 11)}
        f = {k: 10.0 for k in range(1, 11)}
        self.assertAlmostEqual(lat_stats.paired_ratio(a, b, f, f)["median_ratio"], 2.0)

    def test_interaction_additive_is_zero(self):
        y00 = {k: 100.0 + k for k in range(1, 21)}
        y10 = {k: v - 30 for k, v in y00.items()}
        y01 = {k: v - 20 for k, v in y00.items()}
        y11 = {k: v - 50 for k, v in y00.items()}
        self.assertAlmostEqual(lat_stats.interaction(y00, y10, y01, y11)["median_I"], 0.0)


class Tally(unittest.TestCase):
    def fake(self, results):
        it = iter(results)
        def run_arm(rung, name, flags, log, smp):
            rc, to, res, mism = next(it)
            open(log, "w").write("3 mismatch(es)\n" if mism else "")
            return rc, to, res
        return run_arm

    def test_tally_mismatch_is_discarded_not_rerun(self):
        out = os.path.join(os.environ.get("TMPDIR", "/tmp"), "e1_tally_test.txt")
        ok = campaign.run_campaign([("18", "x", "")], 2, 1, "t", run_arm=self.fake(
            [(1, 0, "FAIL", True), (0, 0, "PASS", False)]), out=out, tally=True)
        t = open(out).read()
        self.assertTrue(ok)
        self.assertIn("rep=1 x FAIL discarded", t)
        self.assertIn("TALLY x pass=1 fail=1", t)
        self.assertNotIn("try=2", t)

    def test_tally_timeout_stops(self):
        out = os.path.join(os.environ.get("TMPDIR", "/tmp"), "e1_tally_test2.txt")
        ok = campaign.run_campaign([("18", "x", "")], 2, 1, "t", run_arm=self.fake(
            [(1, 1, "FAIL", False)]), out=out, tally=True)
        self.assertFalse(ok)
        self.assertIn("STOP", open(out).read())
```

- [ ] **Step 2: Run; they fail** (`AttributeError ... paired_ratio`, `TypeError ... tally`).

- [ ] **Step 3: Implement.** In `lat_stats.py`:

```python
def _reps(*ds):
    return sorted(set.intersection(*(set(d) for d in ds)))


def paired_ratio(a, b, fa=None, fb=None):
    fa = fa or {k: 0.0 for k in a}
    fb = fb or {k: 0.0 for k in b}
    reps = _reps(a, b, fa, fb)
    r = [(a[k] - fa[k]) / (b[k] - fb[k]) for k in reps if b[k] - fb[k] > 0]
    lo, hi = boot_ci(r) if len(r) > 1 else (float("nan"),) * 2
    return {"n": len(r), "median_ratio": st.median(r) if r else float("nan"), "lo": lo, "hi": hi}


def interaction(y00, y10, y01, y11):
    reps = _reps(y00, y10, y01, y11)
    d = [(y11[k] - y01[k]) - (y10[k] - y00[k]) for k in reps]
    lo, hi = boot_ci(d) if len(d) > 1 else (float("nan"),) * 2
    return {"n": len(d), "median_I": st.median(d) if d else float("nan"), "lo": lo, "hi": hi}
```

  In `campaign.py`:
  - A `validate(path)` helper runs `xrt-smi validate --run gemm` with stdout and stderr redirected to `path`, and
    returns whether `PASSED` is in the file.
  - `run_campaign(..., tally=False, validate=None)`:
    - When `validate` is given, call it before the first rep into `<out>.validate_pre.log`; if it fails, write
      `STOP validate pre` and return False. Call it again after the last rep (`validate_post`, recorded, never
      retried).
    - Under `tally`, each (rep, label) gets one try:
      - PASS counts pass;
      - a completed mismatch (`mism` and `to == 0`) writes `rep=k label FAIL discarded` and counts fail, then
        continues;
      - a timeout or an incomplete check still writes STOP and returns False.
    - At the end, write `TALLY <label> pass=P fail=F` per label, then `CAMPAIGN DONE`.
    - Without `tally`, the behaviour is unchanged.
  - The `__main__` CLI gains `--tally` and `--validate`; `lv_campaign.py` passes both through.

  Create `$E/e1_analyze.py`. It reuses `t12_analyze.py`'s sample reader, with two fixes:
  - It keeps only (rep, label) pairs whose `cp_<tag>.txt` line is `result=PASS` under tally (FAIL runs are discarded).
  - It keys files by `rep` only (tally never writes `r2`).

  The contrasts JSON:

```json
{"levels": ["g_pg1_P0", "g_bw_P0"],
 "diff": [["S1", "g_fbw_P0", "g_w32_P0"]],
 "ratio": [["CPR/bw", "g_pg1_P0", "g_fbw_P0", "g_pg1_P0_fl", "g_fbw_P0_fl"]],
 "interaction": [["2x2A", "g_sser_P0", "g_pcs_P0", "g_ps8_P0", "g_p_P0"]]}
```

  The script prints and writes (`--out`) one line per level (median, CI, n), diff, ratio (with and without floors)
  and interaction. Its statistic is the median of per-invocation medians over configs 2..NUM, as T12.

- [ ] **Step 4: Run the tests; they pass.** Run the whole `test_tools` suite; the count is Task 0's plus the new tests.

- [ ] **Step 5: The analysis reproduces T12.** Run `e1_analyze.py t12e` with a contrasts JSON holding T12's headline
  `pg1_P0` − `bw_P0` diff.

  Expected: −260.3 [−260.8, −258.0], as `t12e_result.txt`.

- [ ] **Step 6: Commit.**

```bash
git add $T/campaign.py $T/lat_stats.py $T/test_tools.py $E/e1_analyze.py $R/docs/sdd/level-attribution/lv_campaign.py
git commit -m "reconfig: campaign protocol -- validate bracket, tally mode (a mismatch discarded and counted, a hang stops), paired ratios with floors, 2x2 interaction, JSON contrasts; reproduces T12's headline"
```

---

### Task 6: falsifier probes: port and rule-slot teardown, memory-tile channel teardown, auto-packetize

**Files:**
- Modify: `tools/aiecc/CommandLineOptions.h` (next to `ctrlpktProbeNoCircuitTeardown`, :536),
  `tools/aiecc/aiecc.cpp` (:1430-1455), `tools/aiecc/IRTransforms.h` (`getExpandLoadPdiPipeline`),
  `include/aie/Dialect/AIEX/Transforms/AIEXPasses.td` (:733-756),
  `lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp` (:112-124, 299-329),
  `lib/Targets/AIERT.cpp` (`disableDataSwitches`, :916-1018), and the header declaring
  `generateAndInsertSwitchDisableOps`
- Create: `test/dialect/AIEX/expand_load_pdi_probe_no_port_teardown.mlir`
- Modify: `$R/common/common.mk` (knob `PROBE_NOPORT=1`)

**Interfaces:** Produces: hidden `--ctrlpkt-probe-no-port-teardown` (pass option `probe-no-port-teardown`) removes
the packet-switch port and rule-slot disables (`XAie_StrmPktSwSlavePortDisable`, `XAie_StrmPktSwSlaveSlotDisable`)
from self-clear and keeps the circuit disables. It applies wherever self-clear runs, the same gate as the other E3
probes.

- [ ] **Step 1: Write the failing lit test.** Copy the fixture and RUN line of the existing circuit-teardown probe test
  (`grep -l probe-no-circuit-teardown test/dialect/AIEX/*.mlir`; use that file's input). Then:
  - RUN the default and the new probe on it;
  - `DEF` CHECKs the packet-port disable writes the default emits (their `selfclear_disable_` names);
  - `PROBE` CHECK-NOTs them and CHECKs that the circuit disables are still there.

- [ ] **Step 2: Run it; it fails** (unknown option).

- [ ] **Step 3: Implement.**
  - Thread a `bool packetTeardown` (default true) through `generateAndInsertSwitchDisableOps` to
    `disableDataSwitches`, which skips the whole-port and per-slot packet disables when it is false.
  - `AIEExpandLoadPdi.cpp` passes `!probeNoPortTeardown`.
  - The option follows `probe-no-circuit-teardown` in all four places: the `.td` option, `aiecc` `cl::opt` (hidden),
    the `aiecc.cpp` flag capture and the `getExpandLoadPdiPipeline` string.
  - Rung knob in `common.mk`: `ifeq ($(PROBE_NOPORT),1)` → `aiecc_flags += --ctrlpkt-probe-no-port-teardown`, with a
    comment matching `PROBE_NOCIRCUIT`'s.

- [ ] **Step 4: Rebuild; the lit test passes; defaults are byte-identical** (rebuild `pg1_P0` and `w32_P0` and compare
  them as in Task 1 Step 5).

- [ ] **Step 5: Memory-tile teardown is `PROBE_NODMARESET` on rung 11.** Build rung 11 at its E3 setting with and
  without `PROBE_NODMARESET=1` (fresh dirs, `make clean` per its README note). Then diff the self-clear DMA reset ops.

```bash
cd $R/11-memtile-dma-reconfig
make clean > /dev/null; make BUILDDIR=e1_nodma_def METHOD=ctrlpkt NUM=4 OVERPRODUCE=8 all > $TMPDIR/e1/r11_def.log 2>&1
make clean > /dev/null; make BUILDDIR=e1_nodma_prb METHOD=ctrlpkt NUM=4 OVERPRODUCE=8 PROBE_NODMARESET=1 all > $TMPDIR/e1/r11_prb.log 2>&1
for d in e1_nodma_def e1_nodma_prb; do grep -o 'selfclear_dma_reset_[0-9]*_[a-z0-9_]*' $d/*.prj/npu_expanded.mlir | sort -u > $TMPDIR/e1/$d.resets; done
diff $TMPDIR/e1/e1_nodma_def.resets $TMPDIR/e1/e1_nodma_prb.resets | grep '^<' | wc -l
```

  Read the tile of every removed reset from its address (`$T/regmap.py`). Expected: every removed reset is on a
  memory tile (row 1). Compute tiles with an ELF are skipped by `resetDataDmaChannels`, and shim is never reset. If so,
  the ledger records that `PROBE_NODMARESET` on rung 11 is the memory-tile channel teardown. If not, add a
  `probe-no-dma-reset=memtile` mode instead (same four places; `resetDataDmaChannels` skips only `MemTileDMAOp`) and
  pin it with a lit test.

- [ ] **Step 6: Auto-packetize.** On rung 17 (the matmul) at its default geometry, build `AUTOPKT=0`:
  `make BUILDDIR=e1_autopkt0 AUTOPKT=0 all`.
  - If it builds, it is the probe: the device cell is its run, in Task 12's falsifier session.
  - If the compiler refuses (the `wall` gate: `test/aiecc/reconfig_autopacketize_wall.mlir`), the refusal is the
    compile-time cell ("reject"). Add a hidden `--ctrlpkt-probe-no-autopacketize` that skips the pass and the wall,
    and pin it with a lit test whose isolation is "the auto-packetize op set is absent, everything else identical".
    Then the device cell is its run.

  Ledger which case applies.

- [ ] **Step 7: Commit.**

```bash
git add tools/aiecc include/aie/Dialect/AIEX/Transforms/AIEXPasses.td lib/Dialect/AIEX/Transforms/AIEExpandLoadPdi.cpp lib/Targets/AIERT.cpp include/aie/Targets test/dialect/AIEX/expand_load_pdi_probe_no_port_teardown.mlir $R/common/common.mk
git commit -m "reconfig: E3 probe --ctrlpkt-probe-no-port-teardown (packet port and rule-slot disables removed, circuit disables kept); rung 11 PROBE_NODMARESET shown to be the memtile channel teardown; auto-packetize cell"
```

  Adjust the subject to what Steps 5 and 6 found.

---

### Task 7: random orderings, and configurations that touch a subset of the previous one's tiles

**Files:**
- Modify: `$R/common/harness.h` (`step_pass`, :1063-1071), `$R/18-reconfig-scaling/gen.py`,
  `$R/18-reconfig-scaling/Makefile` (`SUBSET`), `$R/18-reconfig-scaling/test.cpp` (the subset check)
- Create: `$E/orderings.py`, and the `test_harness_samples.cpp`-style unit test `$R/common/test_harness_order.cpp`

**Interfaces:**
- Produces: `HARNESS_ORDER_SEED=s` (environment) makes each timed and warm-up pass visit a seeded permutation of
  `1..steps` (seed `s * 1000 + pass`). Unset, the order is `1..steps`.
- Produces: `SUBSET=K` (rung 18) builds configs `i >= K` on the first `max(1, COLS/2)` columns only. It is passed to
  the host as `--subset-from K`.

- [ ] **Step 1: Write the failing unit test** (`test_harness_order.cpp`, built and run like
  `test_harness_samples.cpp`; check how that one is built in `common/` and copy its command).

```cpp
#include "harness.h"
#include <cassert>
#include <set>
int main() {
  auto p = harness_order(8, /*seed=*/7, /*pass=*/3);
  assert(p.size() == 8);
  assert(std::set<int>(p.begin(), p.end()) == std::set<int>({1, 2, 3, 4, 5, 6, 7, 8}));
  assert(p == harness_order(8, 7, 3));
  assert(p != harness_order(8, 7, 4));
  auto id = harness_order(8, /*seed=*/0, 3); // seed 0 = identity
  for (int i = 0; i < 8; i++) assert(id[i] == i + 1);
  return 0;
}
```

- [ ] **Step 2: Run; it fails** (`harness_order` undeclared).

- [ ] **Step 3: Implement.**

```cpp
// The config order of one pass: 1..steps, or, with HARNESS_ORDER_SEED=s != 0,
// a permutation seeded by (s, pass) -- the E1 random-ordering falsifier. The
// step callback still receives the config id, so each dispatch is checked
// against its own config's expected output.
inline std::vector<int> harness_order(int steps, unsigned seed, int pass) {
  std::vector<int> v(steps);
  std::iota(v.begin(), v.end(), 1);
  if (seed) {
    std::mt19937 g(seed * 1000u + (unsigned)pass);
    std::shuffle(v.begin(), v.end(), g);
  }
  return v;
}
```

  In `step_pass`, iterate `for (int i : harness_order(steps, order_seed(), b.pass_()))`, where `order_seed()` reads
  `HARNESS_ORDER_SEED` once (0 when unset). If `Bench` has no pass accessor, add one next to `set_instance_`. Include
  `<numeric>`, `<random>` and `<algorithm>`.

- [ ] **Step 4: The subset design.**
  - `gen.py` gains `--subset-from K` (default 0 = off). In `full_array`, a new `act: CompileTime[int]` parameter
    (default = `cols`) limits the column loops (fifos, workers) and the fills and drains to `range(act)`. The runtime
    signature keeps `2*cols` tensors, and the inactive columns' tensors are unused. `main()` passes
    `act = max(1, a.cols // 2) if a.subset_from and a.i >= a.subset_from else a.cols`.
  - Makefile: `SUBSET ?= 0`, appended to `GEN_FLAGS` as `--subset-from $(SUBSET)` when non-zero, and to `run_args`.
    Add `_sub$(SUBSET)` to `elf_tag` when non-zero.
  - `test.cpp`: `--subset-from K`. For config `i >= K`, columns `c >= max(1, cols/2)` must still hold the sentinel
    after the dispatch, and the active columns must hold `in + 11*i`.

  Device check: build `SUBSET=5 NUM=8` for `METHOD=ctrlpkt PARALLEL=1` and `METHOD=write32` (`BUILDDIR=e1_sub_<m>`).
  Run each with `HARNESS_ORDER_SEED=3 WARMUP=0 ITERS=3`. Expected: PASS, 0 timeouts. Before running, check with
  `arm_counts --model6` that configs 5-8 carry about half the words of 1-4.

- [ ] **Step 5: The orderings driver** (`$E/orderings.py`). For `seed in 1..50` and each transport build
  (`e1_sub_ctrlpkt`, `e1_sub_write32`), run `make BUILDDIR=<d> ... run` with `HARNESS_ORDER_SEED=seed WARMUP=0
  ITERS=1`. Use `campaign.run_arm` for the no-rebuild guard and log capture. Tally PASS, mismatch and hang per
  transport:
  - it stops on a hang (with validate after);
  - it continues on a mismatch;
  - it writes `$TMPDIR/e1/orderings_<tag>.txt`, one line per run plus a final `ORDERINGS <transport>
    pass=P/50 mismatch=M hang=H` line.

  Each run is one pass of 8 configs, so each seed is one ordering. The PDI-parity rule (Review Focus 1) does not
  arise here: both transports use the fold (no per-entry PDI load).

- [ ] **Step 6: Commit.**

```bash
git add $R/common/harness.h $R/common/test_harness_order.cpp $R/18-reconfig-scaling/gen.py $R/18-reconfig-scaling/Makefile $R/18-reconfig-scaling/test.cpp $E/orderings.py
git commit -m "reconfig: E3 orderings -- HARNESS_ORDER_SEED permutes each pass's config order; rung 18 SUBSET=K builds configs >= K on half the columns (a subset of the previous config's tiles); orderings driver"
```

---

### Task 8: primitives (X5): the round trip and the partition reset

**Files:** Modify: `$R/18-reconfig-scaling/gen.py` (`--prim rtt`), `$R/18-reconfig-scaling/Makefile` (`PRIM`).

**Interfaces:**
- Consumes: Task 4 (`_data`, `--time-part pre`).
- Produces:
  - `PRIM=rtt`: config i is a one-element loopback, shim → memory tile → shim, with no core. Its
    `TIME_PART=data` level minus `EMPTY_ENTRY=1` is one shim DMA start plus await (the RTT).
  - The reset primitive is `fused_bw` `TIME_PART=pre`: one `@empty` load per dispatch, with parity alternating by
    config.

- [ ] **Step 1: The design.** In `gen.py`, add a function `loopback` (`@iron.jit`) and `--prim rtt`.

```python
@iron.jit
def loopback(*args, cfg: CompileTime[int] = 1):
    one_ty = np.ndarray[(1,), np.dtype[np.int32]]
    of_in = ObjectFifo(one_ty, name=f"l{cfg}_in")
    of_out = of_in.cons().forward(name=f"l{cfg}_out")

    def seq(a, o, a_h, o_h):
        a_h.fill(a)
        o_h.drain(o, wait=True)

    rt = Runtime(seq, [one_ty, one_ty, of_in.prod(), of_out.cons()])
    return Program(iron.get_current_device(), rt).resolve_program()
```

  `main()` with `--prim rtt` emits `loopback.as_mlir(None, None, cfg=a.i, reconfig=True)`, renamed to `@config_<i>`
  as today. Match the argument order of the existing `Runtime(seq, tys + handles)` call; `forward` is IRON's
  memory-tile forward. The Makefile passes `--prim rtt` via `GEN_FLAGS` when `PRIM=rtt` (with `COLS=1`, `ROWS=0`).
  The host needs a mode where config i's output is `in` (no `+11*i`): add `--expect-identity 1` to test.cpp, set by
  the Makefile when `PRIM=rtt`.

  Every config is the same design with a different name, so the fold still sees 8 distinct configs, but there is
  nothing to reconfigure. That is intended: only `_data` is timed.

- [ ] **Step 2: Build and run it** with `METHOD=write32 DATA=1` (`BUILDDIR=e1_rtt`), under
  `TIME_PART=data`, `TIME_PART=entry` and `EMPTY_ENTRY=1`, with `WARMUP=2 ITERS=5`. Expected: PASS on all three, and
  data > nop. Ledger both.

- [ ] **Step 3: The reset primitive** runs on the Task 4 build `e1_fused_bw_floor` with `TIME_PART=pre`. Expected:
  PASS (no output check), 0 timeouts. Ledger the level.

- [ ] **Step 4: Commit.**

```bash
git add $R/18-reconfig-scaling/gen.py $R/18-reconfig-scaling/Makefile $R/18-reconfig-scaling/test.cpp
git commit -m "reconfig: X5 primitives -- rung 18 PRIM=rtt (one-element shim->memtile->shim loopback; its _data is one shim DMA start+await), the partition reset as fused_bw's _pre part; device PASS"
```

---

### Task 9: the model (X7) and the held-out Llama prediction tool (P0-5)

**Files:** Create: `$E/model_fit.py`, `$E/test_model_fit.py`.

**Interfaces:**
- Consumes: `arm_counts --model6 --json` per point (Task 3), and `e1_analyze.py --out` levels with floors (Task 5).
- Produces:
  - `model_fit.py fit <points.json> [--out F]` for the fit report;
  - `model_fit.py predict <fit.json> <llama_counts_dir>... --out <pred.txt>` for the per-arm Llama prediction and
    ranking.

  `points.json` is `[{"label", "counts": {six keys}, "R": us, "lo": us, "hi": us}]`, where `R` is the floor-subtracted
  reconfiguration time per configuration.

**Model** (committed with the predictions in Task 11, so the rule is fixed before the data):
- R = Σ βⱼ xⱼ, with no intercept (a floor-subtracted time is 0 at zero counts), and βⱼ ≥ 0.
- The candidate terms are the six counts, plus `lane_hinge = max(0, lane_words − K)`. K is grid-searched in steps of
  100 over 0..12000, as `c6_refit.py`, and counts as one term.
- **Selection:** over every subset of at most 5 terms, pick the one with the smallest leave-one-out median relative
  error. A tie goes to fewer terms.
- **Reports:**
  - β with its bootstrap CI (resampling points);
  - the LOO median and worst error;
  - Kendall τ (predicted against measured, over points);
  - for each term, whether dropping it changes any LOO prediction by more than that point's CI half-width ("every
    term changes a prediction");
  - β_awaits against the X5 RTT and β_resets against the X5 reset (their ratio, with CI).

- [ ] **Step 1: Write the failing tests.**

```python
import unittest, random
import model_fit as mf

class Fit(unittest.TestCase):
    def pts(self):
        r = random.Random(1)
        out = []
        for i in range(30):
            c = {"awaits_crit": r.randint(1, 130), "epochs": r.randint(1, 4), "transfers": r.randint(0, 300),
                 "total_words": r.randint(1000, 60000), "lane_words": r.randint(500, 50000), "resets": r.randint(0, 1)}
            R = 2.0 * c["awaits_crit"] + 28.0 * c["resets"] + 0.0012 * max(0, c["lane_words"] - 4000)
            out.append({"label": f"p{i}", "counts": c, "R": R, "lo": R - 1, "hi": R + 1})
        return out

    def test_recovers_terms(self):
        f = mf.fit(self.pts())
        self.assertEqual(set(f["terms"]), {"awaits_crit", "resets", "lane_hinge"})
        self.assertAlmostEqual(f["beta"]["awaits_crit"], 2.0, places=2)
        self.assertLess(f["loo_median_err"], 0.01)
        self.assertGreater(f["kendall_tau"], 0.99)

    def test_kendall_tau(self):
        self.assertAlmostEqual(mf.kendall_tau([1, 2, 3], [1, 2, 3]), 1.0)
        self.assertAlmostEqual(mf.kendall_tau([1, 2, 3], [3, 2, 1]), -1.0)

    def test_predict_ranks(self):
        f = mf.fit(self.pts())
        arms = {"a": [{"awaits_crit": 100, "epochs": 1, "transfers": 0, "total_words": 1, "lane_words": 1, "resets": 1}],
                "b": [{"awaits_crit": 2, "epochs": 1, "transfers": 0, "total_words": 1, "lane_words": 1, "resets": 0}]}
        p = mf.predict(f, arms)
        self.assertEqual(p["ranking"], ["b", "a"])
```

- [ ] **Step 2: Run; they fail** (`ModuleNotFoundError: model_fit`).

- [ ] **Step 3: Implement `model_fit.py`** with numpy only:
  - `fit(points)` does the subset × K search, with a non-negative least-squares solve per subset: an active-set loop
    over `numpy.linalg.lstsq` that drops the most negative β and refits until all β ≥ 0.
  - `kendall_tau(a, b)` is a hand-written O(n²) τ-a.
  - `predict(fit, arms)` sums per-config predictions per arm (per token for Llama) and ranks ascending.
  - The CLI writes a text report and a JSON with `terms`, `K`, `beta`, the CIs, the LOO errors, τ, term necessity and
    the X5 check.

- [ ] **Step 4: Run; the tests pass.** Then run `fit` on the `t12e` shim-parallel points (counts from
  `docs/sdd/t12/counts`, R = level − `floor_pg1`) as a smoke test. Its LOO median should be the same order as
  `c6_refit.py`'s hinge fit (2.0%). Ledger it, but do not commit it as a result: T12 has no per-arm floors.

- [ ] **Step 5: Commit.**

```bash
git add $E/model_fit.py $E/test_model_fit.py
git commit -m "reconfig: X7 model tool -- <=5 of the six counts (+ one lane hinge), non-negative, LOO-selected; LOO error, Kendall tau, term necessity, X5 coefficient check, per-arm llama prediction and ranking"
```

---

### Task 10: Llama (X8): offline reconciliations, write32 correctness, the #3332 arm, the reconfiguration split

**Files:**
- Modify: `amd-iron-ctrlpkt/iron/common/compilation/base.py:646-712`,
  `iron/applications/llama_3.2_1b/llama_inference_harness.py:193-211`
- Modify: `$T/arm_counts.py` (`--unique`)
- Create: `$E/llama_split.md` (the split design decision) and `$E/llama_offline.txt`

**Interfaces:**
- Produces:
  - `--reconfig-method inband3332` (Llama harness) → aiecc `--load-pdi-to-ctrl-pkt` on the shipped static sequence;
  - `arm_counts --unique` (distinct per-entry payload hashes);
  - the per-arm reconfiguration / compute / host split method (Step 5).

- [ ] **Step 1: Offline P0-4 items** (all written to `$E/llama_offline.txt`).
  1. **Configuration count.** Run `arm_counts.py <write32 llama build> --unique`. `--unique` hashes each entry's
     config payload (the TXN bin for write32; the ctrlpkt bin for ctrlpkt), so it prints `entries=N unique=U`.
     Reconcile N with 322 per token, and U with the 12 folded designs (19 config devices).
  2. **Host diff.** Take `git -C amd-iron-ctrlpkt merge-base HEAD <upstream devel>`, then
     `git diff --stat <mb>..HEAD -- iron/common iron/applications/llama_3.2_1b` (lines added and removed, host files
     only).
  3. **`expand` against `235ace1`.** Build the shipped `expand` at `235ace1` (a detached worktree of amd-iron-ctrlpkt)
     and at HEAD, and compare the ELF's TXN bins and PDIs from byte 64. Ledger identical or the byte ranges that
     differ.

- [ ] **Step 2: write32 on Llama: build and correctness.** Build with `--reconfig-method write32` (as `l3_llama.py`
  builds its arms). Run `reconfig_correctness.py --out` once. Compare with `numpy.array_equal` against the rebuilt
  `expand` reference (`l3_correct.sh`'s pattern).
  - **Known hazard:** the host write to Softmax RTP locks 4/5 races that config's own lock-4 init
    (`topic-delivery-overheads.md:92`). If the run hangs, stop and validate (let it finish), then ledger it as a
    finding and bring it to the user.
  - Expected: bit-identical logits.

- [ ] **Step 3: The #3332 arm.** In `base.py`, add `"inband3332"` to `_RECONFIG_METHODS`, mapping to
  `["--load-pdi-to-ctrl-pkt"]` in place of the `--expand-load-pdis` pair, on the same shipped static-sequence path
  (not the union path: `sequence.py:181-183` must not route it to the fold). Add it to the harness `choices`, then
  build and check correctness as in Step 2. This depends on Task 1: the static sequence holds many load_pdis per block.

- [ ] **Step 4: CPR + multicast** (`ctrlpkt_parallel_column` with the merged enable) exists. Only its correctness is
  re-checked at the campaign commit.

- [ ] **Step 5: The split (spike, with a decision gate).** The per-arm split into reconfiguration, compute and host
  needs per-part timing, and each arm is one dispatch per token. Proposed method: the rung 18 approach, applied per
  arm.
  - **Fold arms (write32, CPR, multicast).** Build with `--data-only-entries`, then time one token part by part: each
    `config_i_cfg`, `_data` and `_clr` dispatched and timed separately.
    - compute = Σ(`_data` − `nop`);
    - reconfiguration = Σ(`_cfg` + `_clr` − 2·`nop`);
    - host = the token latency of the normal runlist − Σ(everything) + (dispatch count × `nop`).
  - **Shipped `expand` and `inband3332`.** Build a per-entry twin from the write32 build's `.prj/config_union.mlir`
    (marker stripped, as Task 2), with plain `--expand-load-pdis` (or `--load-pdi-to-ctrl-pkt`) and
    `--data-only-entries`. Its parts give the split (`_pre` + `_cfg` + `_clr` = reconfiguration). The twin is valid
    only if its runlist token latency is within the shipped arm's CI.

  Steps:
  - (a) Check that IRON can dispatch per-part entries: find where `sequence.py` builds the runlist, and add an
    `IRON_RECONFIG_PARTS=1` mode that times the parts over one token after the normal tokens.
  - (b) Build the twin and compare its token latency.
  - (c) Write `$E/llama_split.md` with the method, what worked and the twin's latency check.

  **Decision gate:** if (a) or (b) fails, stop this step and bring `llama_split.md` to the user with the alternatives
  (device trace per kernel; data-only entries on fold arms only). Do not improvise a third method.

- [ ] **Step 6: Commit** (mlir-aie; amd-iron commits go to its local bare branch `ctrl-pkt-reconf-bcast-0-llama` as
  before).

```bash
git add $T/arm_counts.py $E/llama_offline.txt $E/llama_split.md
git commit -m "reconfig: X8 llama offline -- config count reconciled, host diff, expand vs 235ace1; write32 and #3332 llama arms correct; reconfiguration split method"
git -C ../amd-iron-ctrlpkt add iron/common/compilation/base.py iron/applications/llama_3.2_1b/llama_inference_harness.py && git -C ../amd-iron-ctrlpkt commit -m "llama: --reconfig-method inband3332 (#3332 drop-in on the shipped static sequence); per-part timing mode"
```

---

### Task 11: register the campaigns: arm maps, counts, predictions, contrasts

**Files:** Create in `$E/`:
- `c1_arms.txt` (ladder + floors + X5 + X6);
- `c2_arms.txt` (knee + X3b + P2);
- `c3_arms.txt` (X4);
- `c4_llama.py` (the Llama session);
- `c5_falsifiers.txt`;
- `predictions.md`, `contrasts_c1.json` to `contrasts_c3.json`;
- `counts/` (`arm_counts --model6 --json` for every arm);
- `README.md`.

All arm lines use T12's format: `18 <label>@<builddir> COND=gap60 COLS=.. ROWS=4 NUM=8 PAD=.. <knobs> WARMUP=20
ITERS=30`. Builds use `e1_<label>` dirs at one commit. Floors are the same arm built with `DATA=1`, timed with
`TIME_PART=data` (label suffix `_fl`). The empty dispatch is `EMPTY_ENTRY=1` on that build (suffix `_nop`).

- [ ] **Step 1: C1, the ladder (P0-1, P0-2, P0-3), plus X5 and X6 on rung 18.** 8x4, PAD 0.

  | step | label | knobs |
  |---|---|---|
  | L0 #3332 | `fcp` | `METHOD=fused_cp` |
  | L1 | `user` | `METHOD=ctrlpkt PARALLEL=0` |
  | L2 | `sser` | `METHOD=ctrlpkt PARALLEL=0 SORT=on` |
  | L3 | `pcs` | `METHOD=ctrlpkt PARALLEL=1 PROBE_COLSEQ=1` |
  | L4 | `p` | `METHOD=ctrlpkt PARALLEL=1` |
  | L5 | `pg1` (CPR) | `METHOD=ctrlpkt PARALLEL=1 MERGE_ENABLE=1` |
  | L6 | `pcolg1` | `METHOD=ctrlpkt PARALLEL=1 CTRL_MCAST=column MERGE_ENABLE=1` |
  | blockwrites, one context | `fbw` | `METHOD=fused_bw` |
  | reset-free write32 | `w32` | `METHOD=write32` |
  | matched awaits | `ps8` | `METHOD=ctrlpkt PARALLEL=1 PROBE_SPLIT=8` |
  | warm | `warm` | `METHOD=warm` (its floor is `warm_N1`, NUM=1) |
  | A/A | `aa_pg1@e1_pg1` | same build as `pg1` |
  | packaging offset (kept, P0-2 fallback) | `bw` | `METHOD=warm EXPAND=1` |
  | X5 | `rtt_fl`, `rtt_nop`, `fbw_pre` | Task 8 |
  | X6 | `w32_fl` vs `pg1_fl` | overlay against no overlay on the same data path |

  Every arm except warm and bw also gets `_fl` and `_nop`. Contrasts (`contrasts_c1.json`):
  - the 6 step ratios and diffs (L0/L1 … L5/L6), with and without floors;
  - S1 `fbw`−`w32`, S2 `w32`−`sser`, S3 `fcp`−`fbw`;
  - CPR against `fbw`, `warm` and `fcp` (P4);
  - 2×2 A (`sser`, `pcs`, `ps8`, `p`) with I;
  - the derived overlay re-install (L0 − L1) − S1;
  - X6 `pg1_fl`/`w32_fl`.

- [ ] **Step 1b: X6 on the matmul, and the overlay counts (P1-5).** These join C1 as extra labels.
  - **Kernel time.** Rung 17 at its default geometry, `METHOD=write32 DATA=1` against `METHOD=ctrlpkt DATA=1`, both
    timed at `TIME_PART=data`. This is kernel time standalone against under the pinned overlay, with the same data.
    Its auto-packetized leg against the circuit leg is the same pair, because write32 keeps the circuit leg
    (auto-packetize runs only in the ctrlpkt overlay flow).
  - **Rung 17 changes.** Lift rung 17's `DATA=1` method gate as Task 4 Step 5 did for rung 18, and give it the same
    `--time-part` run arg. That is a Makefile edit in this step, made before registration.
  - **Install time** is the `init` measure's laps (`init_ctx`, `init_kernel`, `init_run`, `init_dispatch`), already
    in every run's report. Tabulate it per arm from C1's logs.
  - **Offline counts:** hops changed, rule slots used and legs packetized. Run `$T/router_diff.py` between each
    config's standalone routing and its routing under the overlay, on `pg1` (rung 18) and the rung 17 ctrlpkt build,
    and write the result to `counts/x6_routing.txt`.

- [ ] **Step 2: C2 (P0-6 knee, X3b, P2).**
  - **Knee.** First compute the PAD values: 1× is the PAD at which a column's busiest lane gains 2137 words. Use
    `make sizesweep VAR=PAD VALUES="0 300 350 400"` and `arm_counts --model6` on `pg1`, and pick the PAD nearest 1×.
    Then take {0, 1, 2, 4, 8, 16}× for five arms: `w32`, `sser`, `p`, `pg1` and `pcolg1` (30 points, each with
    `_fl`).
  - **X3b.** `p` at PAD 0 with `PROBE_SPLIT` ∈ {1, 2, 4, 6} (6 = one per tile; per-column config BDs = 6) plus the
    unsplit `p`.
  - **P2.** `p` and `pcol` (unmerged) at the PAD above the knee, from C2's knee (pre-registered as the 8× point),
    against `pg1` / `pcolg1` there.

- [ ] **Step 3: C3 (X4, P1-2).** Arms: `fbw`, `w32`, `fcp`, `sser`, `pcs`, `p` and `pg1`, at `COLS` ∈ {1, 2, 4, 8},
  `ROWS=4`, PAD 0, each with `_fl`. The device stays full npu2 at every COLS (gen.py uses the current device;
  verified: `t12_wC1_w32_P0/design_c1.mlir:2`). Also write in `predictions.md` the "nearly flat" threshold the paper
  gives before this runs. If the paper workspace has not given one, stop and ask the user for it: a threshold chosen
  after the data is not a prediction.

- [ ] **Step 4: C5 (falsifiers, P0-7).** One cell per probe × transport × NUM ∈ {4, 8, 16}, on rung 18 at 8x4 (rung
  11 for NODMARESET, rung 17 for auto-packetize, rung 19 for merge-routing-ids, as E3). The probes are:
  - DMA reset (`PROBE_NODMARESET`), circuit teardown (`PROBE_NOCIRCUIT`), port and slot teardown (`PROBE_NOPORT`),
    folding (`PROBE_UNFOLDMASK`), one tile per descriptor (`PROBE_MERGETILES`), merged routing ids
    (`PROBE_MERGEIDS`), pinning (`--ctrlpkt-pinned-overlay=off`), auto-packetize (Task 6), memory-tile teardown (on
    rung 11, = NODMARESET per Task 6);
  - on ctrlpkt, and on write32 where the obligation exists (DMA reset, circuit, port).

  A wedge at 4 fills that probe's 8 and 16 cells as "wedge at 4" without running them. The 50 orderings (Task 7) run on
  the default builds.

- [ ] **Step 5: Predictions** (`predictions.md`). Copy the handoff's predictions verbatim per campaign. Add the counts
  each one uses (from `counts/`) and the numbers to be compared:
  - the P0-1 step predictions, each with its `--model6` delta;
  - the knee shape;
  - the X3b slope ≈ RTT (from the Task 8 smoke level);
  - the X4 shapes and threshold;
  - X6 within noise;
  - the 2×2 A I ≈ +178 from `t12e` levels, as the handoff states it.

  The P0-5 Llama prediction is NOT here. It is fitted after C1-C3 (Task 12 Step 4).

- [ ] **Step 6: Build every arm, and run the offline gates at one commit.**
  - Build every arm into `e1_*` with `AIECC_JOBS=4`, sequentially (no device commands meanwhile).
  - Run the offline gate suite on every ctrlpkt arm, as T12 did (`sync_sat`, `deliver`, `wormhole`, `reach`; the
    `_fl` parts too).
  - Write `counts/`.
  - Record the commit in `README.md`.

  Expected: all builds rc=0 and the gates green. Any red gate stops the task for that arm.

- [ ] **Step 7: Commit** before any campaign data exists (this is the registration).

```bash
git add $E
git commit -m "reconfig: E1 registration -- C1-C5 arm maps, counts, contrasts and predictions committed before any device run"
```

---

### Task 12: device campaigns and the held-out prediction

Each campaign:
- runs through `lv_campaign.py <arms> 40 <seed> <tag> --tally --validate` (seeds 2101…2105; tags `e1c1`…);
- is followed by `e1_analyze.py <tag> contrasts_cN.json --out $E/<tag>_result.txt` and a check of the kernel journal
  (`journalctl -k --since <start>`, NPU/driver lines only).

No build edits happen during a campaign.

- [ ] **Step 1: C1** (ladder, floors, X5, X6). Expected: `CAMPAIGN DONE`, and a TALLY per label. Validate before and
  after. Write `$E/e1c1_result.txt` and a ledger summary. Flag the refuters: a CPR-versus-baseline CI that includes 1,
  and a non-significant step not predicted ≈ 0.
- [ ] **Step 2: C2** (knee, X3b, P2).
- [ ] **Step 3: C3** (X4). Flag CPR being linear in columns beyond the registered threshold.
- [ ] **Step 4: The fit and the held-out Llama prediction (P0-5).**
  - Build `points.json` from C1-C3: every micro point with its `_fl` floor, R = level − floor per config.
  - Run `model_fit.py fit`.
  - Run `model_fit.py predict` on the Task 10 Llama builds' `--model6` counts (expand, write32, CPR, and the P1 arms
    `inband3332` and multicast).
  - Commit `$E/p05_prediction.txt` alone, with the fit report:
    `git commit -m "reconfig: P0-5 held-out llama prediction (micro fit only), committed before the llama session"`.
  - Ledger the hash. That hash must predate Step 5's first dispatch.
- [ ] **Step 5: C4, Llama** (`c4_llama.py`).
  - **Arms:** `expand`, `write32` and CPR (`ctrlpkt_parallel` + merged enable). Add `inband3332` and multicast if the
    session fits (P1-6).
  - **Protocol:** a fixed prompt (`--prompt-len 8`), 128 tokens with the first 8 discarded, interleaved over at least
    3 launches (use 10), with the default per-token `main:init`.
  - **Then:** the per-part split pass per arm (Task 10 Step 5), and a logits check per arm against `expand`.
  - **Flag the refuters:** compute changing between arms (non-overlapping CIs on the compute share), logits
    differing, and the P0-5 ranking wrong.
- [ ] **Step 6: C5, falsifiers** (last).
  - First the 50 orderings (default builds, safe).
  - Then **ask the user for the go-ahead** for the TDR-inducing probes: pinning-off, merged tiles, merged ids,
    unfolded mask, and any cell predicted to wedge. List them with the expected mode.
  - Run in the order safe-mismatch probes → wedge probes, validate after each wedge (letting it finish), and stop on
    a hang that validate does not clear.
  - Write Table 1 as `$E/e1c5_table1.txt`.

---

### Task 13: records

**Files:** Modify: `$E/README.md`; vault (the ctrl-pkt workspace's `~/obsidian`): `3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md`,
`1-maps/ctrl-pkt/ctrl-pkt.md`, `1-maps/ctrl-pkt/paper-inband-reconfig-findings-2026-09-28.md` (or a new dated findings
note).

- [ ] **Step 1:** Write one dated Progress entry per campaign in `lab-ctrl-mcast-cost-model`, each with the commit,
  arm map, raw-output path, the prediction beside the measurement, and the tally.
- [ ] **Step 2:** Put the paper-facing numbers in the findings note. **Refutations go first**, at the top of the
  findings note and in the hub's Latest line: a CPR ratio CI including 1, a probe passing at 16, CPR linear in
  columns, a mis-ranked held-out prediction, compute changing on Llama.
- [ ] **Step 3:** Update the `ctrl-pkt` hub Status and commit the vault (the push is the user's). Commit
  `$E/README.md` in mlir-aie.

---

## Order and dependencies
- **Code tasks.** 0 → 1 → 2 → 3 → 4, then 5, 6, 7, 8, 9 and 10 in any order (5 before 11). Tasks 6, 7, 9 and 10's
  offline steps are independent of each other.
- **Registration and device runs.** 11 needs every code task. 12 runs C1 → C2 → C3 → fit and commit P0-5 → C4 →
  C5. 13 follows each campaign.
- **Device use outside Task 12.** The correctness checks (Tasks 1, 2, 4, 7, 8, 10) run one at a time, never during
  another device command.

## Out of scope
- Everything under the handoff's "Not needed" list.
- The fabric arrival probe (optional in the handoff).
- The warm switch on Llama, and designs-count sweeps past 32 contexts.
- **Open for the user:**
  - the X4 "nearly flat" threshold, if the paper workspace does not give it (Task 11 Step 3);
  - the go-ahead for the TDR-inducing probes (Task 12 Step 6);
  - the Llama split method, if the Task 10 spike's gate trips.
