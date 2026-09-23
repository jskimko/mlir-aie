<!--
Copyright (C) 2026 Advanced Micro Devices, Inc.
SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
-->

# Cross-column control multicast, Phase A (instruments, router correctness, per-group source shim): Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the offline instruments that check a control multicast's delivery, ordering and deadlock freedom on
the routed model,
fix the three router defects the audit found, and make a multicast group's source shim a real parameter.

**Architecture:**
- **Instruments.** Python tools under rung 19 `tools/` read a built overlay `.prj`.
  - A shared switchbox model (`sbx_model.py`) feeds a delivery and order oracle (`deliver.py`) and a wormhole
    deadlock check (`wormhole.py`).
  - The oracle's reference is the same build's own control stream before multicast dedup. It regenerates that stream
    from the dumped `npu_materialized.mlir` by running aiecc's expand, legalize and sort passes without the dedup, so
    the reference is independent of the pass under test.
- **Router fixes.** These land in the shared router (`AIECreatePathFindFlows.cpp`, `AIEPathFinder.cpp`).
- **Source-shim work.** This lands in the fork's overlay, dedup and lowering passes, plus one aiecc flag.
- **Phase B** (spec steps 2-4) is a separate plan gated on these instruments.

**Tech Stack:** C++17 MLIR passes (mlir-aie), lit + FileCheck, Python 3 (stdlib only), GNU make, `aiecc`, `aie-opt`.

**Spec:** `programming_examples/reconfiguration/docs/xcol-multicast-spec.md` (read §1-§8 first). The falsifiers this
plan implements are F0d, F0, F0c and F1 in spec §6.

## Global Constraints

- **Working directory and environment.** Every command block runs from the repo root
  `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie`. It starts with `source ../tmp/env.sh &&`, which also sets
  `$TMPDIR`. Scratch goes under `$TMPDIR`, never bare `/tmp`.
- **Commits.** Subject line only. The `commit-msg` hook rejects a body. No AI-attribution trailers. Commit at task
  checkpoints, not per step. mlir-aie subjects end with `(obsidian <hash>)` when a vault commit goes with them.
- **New files** carry the header `Copyright (C) 2026 Advanced Micro Devices, Inc.` +
  `SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception`, in the neighbours' comment style. The pre-push hooks run
  clang-format, black and ruff: run `pre-commit run --hook-stage pre-push --files <new files>` before each commit.
- **Rebuild:** `ninja -C build install > $TMPDIR/build.log 2>&1`. PATH uses `install/bin`.
- **No device commands in Phase A.** No `make run`, no `test.exe`, no `xrt-smi`. Rung `all` targets only compile.
- **Byte-identity.** Every existing mode must produce byte-identical artifacts unless a task says otherwise. Every
  diff is reported with its cause.
- **Byte-identity procedure.** Build the arm into a dir, move it to `<dir>.base`, rebuild the same knobs into `<dir>`,
  then run `diff -r <dir>.base <dir>` on every `.prj` file. Absolute build paths inside `loc(...)` are identical
  because the dir name is reused.
- **Fail loud.** No new silent fallback. A condition that would drop a fork branch or misdeliver is an error.
- **Comments and prose** describe the code's current state, never the history that produced it.

## Review Focus

- **Unnamed runtime sequence.** Rung 17's `ctrlpkt_to_dma.mlir` has an unnamed `aie.runtime_sequence(`. Its payload
  is `full_elf_main_sequence.ctrlpkt.bin`. Pinned in Task 2 step 6 (rung 17 arm).
- **Control on a data-named alloc.** Rung 17's control rides a data channel under a data-named alloc
  (`for  @B_L3L2_0_shim_alloc`). The tools must find control transfers by payload argument, not by alloc name, and
  must assert that they cover every payload word. Pinned in Task 2 step 6.
- **Serial schedule.** `PARALLEL_SHIMS=0` issues `dma_memcpy_nd` transfers closed by `npu.sync`, not chain pushes.
  Pinned in Task 2 step 6.
- **Bad `--ctrlpkt-span-src-col`.** An out-of-range value, or the flag without `multicast=span`, must be a clean
  error. Pinned in Task 6 step 1.
- **`xroute` / `array`.** These stamp `ctrl_pkt_src_col` and must be unaffected by the new issue-column logic. Pinned
  in Task 6 step 7.

---

### Task 0: Record the decision and commit the spec and plan

**Status: done in the decision session (2026-09-23).** Execution starts at Task 1.

**Files:**
- Create or commit: `programming_examples/reconfiguration/docs/xcol-multicast-spec.md` and
  `programming_examples/reconfiguration/docs/xcol-multicast-plan-phase-a.md` (both already written).
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`. Add a section, "Cross-column
  decision evidence (2026-09-22)", holding the measured figures the spec cites:
  - the whole-array matmul at C=2, 4 and 8 per mode;
  - the relabelled-ids 4 -> 3;
  - the real-router split results: 4-column `array` 5 -> 4, and rung 17's joint 5 at the overlay and 6 in
    `sequence_config`;
  - `kk0` / `kk4`.

  For each, say how it was produced. The session's scratch scripts are not committed, so name the method.
- Vault, on the branch worktree `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian`, never `~/obsidian`:
  - `3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md`: set `status: active` and add a `## Progress` entry for the decision.
    Record the six-lever analysis, the six audit rounds (what each overturned) and the chosen order. Link the spec by
    path and keep figures in the README (D6).
  - `1-maps/ctrl-pkt/ctrl-pkt.md`: add a Latest callout.

- [x] **Step 1: Write the README section and the vault entry.** Keep them code-free in the vault. Corrections go into
  `0-notes/ctrl-pkt/topic-control-broadcast.md` additively, with strikes rather than deletions:
  - the packet group takes the global maximum group id, not the first overlapped one;
  - data never uses the shim-row East/West channels;
  - the toolchain's memtile channel lock;
  - the msel budget per overlap component;
  - blind pinning has never run on device.
- [x] **Step 2: Commit the vault, then the repo, then land the vault.**

  ```bash
  source ../tmp/env.sh && cd ../obsidian && git add 3-lab/ctrl-pkt 0-notes/ctrl-pkt 1-maps/ctrl-pkt && \
  git commit -m "ctrl-pkt: xcol multicast decision -- six-round audit, ranked path, Phase A plan" && h=$(git rev-parse --short HEAD) && \
  cd ../mlir-aie && git add programming_examples/reconfiguration/docs/xcol-multicast-spec.md programming_examples/reconfiguration/docs/xcol-multicast-plan-phase-a.md programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md && \
  git commit -m "reconfig: cross-column multicast spec and Phase A plan; rung 19 README decision evidence (obsidian $h)" && \
  cd ../obsidian && git merge main && vault-land obsidian ctrl-pkt-reconf-bcast-0
  ```

  Resolve any merge conflict before landing. Pushes to any off-machine remote are the user's.

---

### Task 1: Wider congested vehicle, rung 17 at 4 and 8 columns

**Files:**
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/gen.py`
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/Makefile`
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/README.md`

**Interfaces:**
- Produces:
  - `make -C programming_examples/reconfiguration/17-whole-array-matmul BUILDDIR=<d> COLS={2,4,8} CTRL_MCAST={off,column,span,array} PIN={adapt,blind} <d>/overlay_1_ctrlpkt.elf`.
  - The prj lands at `<d>/overlay_1_ctrlpkt.prj`.

- [ ] **Step 1: Record the COLS=2 baseline.**

  ```bash
  source ../tmp/env.sh && cd programming_examples/reconfiguration/17-whole-array-matmul && \
  python3 gen.py --i 1 > $TMPDIR/r17_c2.base.mlir && grep -o 'link_with = "[^"]*"' $TMPDIR/r17_c2.base.mlir | sort -u
  ```

  Expected: one `.o` name. Record it as `KOBJ_EMITTED`. It is `matmul_i16_i32_5013e89c.o` today, and differs from
  the Makefile's `KOBJ`. That mismatch is pre-existing and not this task's to fix. Note it in the README.

- [ ] **Step 2: Make the geometry a flag.** In `gen.py`, replace the pinned-shape block with:

  ```python
  # Pinned shape (see header). N grows with the column count so that
  # N % (nn * cols) == 0 holds: 64 up to 4 columns, 128 at 8.
  M, K = 64, 64
  mm, kk, nn = 8, 4, 16
  DTYPE_IN, DTYPE_OUT = "i16", "i32"
  ```

  In `main()`, before `a = p.parse_args()`:

  ```python
  p.add_argument(
      "--cols",
      type=int,
      default=2,
      choices=(2, 4, 8),
      help="whole_array n_aie_cols (2 = the device-verified fixture; 4 and 8 "
      "are offline congested vehicles)",
  )
  ```

  After `a = p.parse_args()`:

  ```python
  cols = a.cols
  N = max(64, nn * cols)
  ```

  In the `wa._build_design(...)` call, pass `N` and `cols` in the positions that held `N` and `COLS`.

- [ ] **Step 3: Check byte-identity and the kernel name.**

  ```bash
  source ../tmp/env.sh && cd programming_examples/reconfiguration/17-whole-array-matmul && \
  python3 gen.py --i 1 > $TMPDIR/r17_c2.new.mlir && cmp $TMPDIR/r17_c2.new.mlir $TMPDIR/r17_c2.base.mlir && echo IDENTICAL && \
  for c in 4 8; do python3 gen.py --i 1 --cols $c > $TMPDIR/r17_c$c.mlir; grep -o 'link_with = "[^"]*"' $TMPDIR/r17_c$c.mlir | sort -u; done
  ```

  Expected: `IDENTICAL`, then `KOBJ_EMITTED` at both 4 and 8. A different name means the kernel digest depends on the
  geometry. In that case, stop and report.

- [ ] **Step 4: Add the Makefile knobs.** In `17-whole-array-matmul/Makefile`:

  - **Before `include ../common/common.mk`** (prerequisites expand at parse time, so the stamp must exist first):

    ```make
    # Offline congested vehicles (docs/xcol-multicast-spec.md): COLS=4|8 widen
    # the whole_array design. The host (test.cpp) is sized for COLS=2, so those
    # builds are offline-only.
    BUILDDIR ?= build
    COLS ?= 2
    GEN_FLAGS = $(if $(filter-out 2,$(COLS)), --cols $(COLS))
    DESIGN_STAMP := $(BUILDDIR)/.genflags
    ```

    `BUILDDIR ?= build` must come first: `DESIGN_STAMP` is a `:=` assignment, and common.mk sets the default only after
    the include. Without it, a plain `make` writes the stamp to `/.genflags`. Rung 19 does the same (its line 10).
    Copy rung 19's `force-genflags` / `$(BUILDDIR)/.genflags` rule pair verbatim, **after** the include, as rung 19
    has it.

  - **After the include**, next to `AUTOPKT`:

    ```make
    CTRL_MCAST ?= off
    PIN        ?= adapt
    ifneq ($(CTRL_MCAST),off)
    aiecc_flags += --ctrlpkt-multicast=$(CTRL_MCAST)
    endif
    ifneq ($(PIN),adapt)
    aiecc_flags += --ctrlpkt-pinned-overlay=$(PIN)
    endif
    ```

  - **Replace every build-dir literal in the rung's own rules with `$(BUILDDIR)`:** `build/`, `cd build &&`,
    `mkdir -p build`, and `--kernel-dir $(srcdir)/build`. Check with
    `grep -n 'build\b' Makefile | grep -v BUILDDIR` that none is left.

  - **Right after the include**, refuse a device target at parse time, before any prerequisite is built:

    ```make
    ifneq ($(COLS),2)
    ifneq ($(filter run wall wall-auto,$(MAKECMDGOALS)),)
    $(error 17-whole-array-matmul: COLS=$(COLS) is an offline vehicle; the host is sized for COLS=2)
    endif
    endif
    ```

  Verify with `make -n COLS=4 run 2>&1 | tail -1`. Expected: the error line, and nothing built.

  Also verify that a plain `make -n all 2>&1 | grep -c '/.genflags'` gives `0`, and that `build/.genflags` appears
  instead.

- [ ] **Step 5: Build the matrix and compare it with the audit's measurements.**

  ```bash
  source ../tmp/env.sh && cd programming_examples/reconfiguration/17-whole-array-matmul && \
  for c in 2 4 8; do for m in off column span; do \
    make BUILDDIR=build_c${c}_${m} COLS=$c CTRL_MCAST=$m build_c${c}_${m}/overlay_1_ctrlpkt.elf > $TMPDIR/r17_c${c}_${m}.log 2>&1; echo "c$c $m rc=$?"; done; done; \
  make BUILDDIR=build_c4_spanblind COLS=4 CTRL_MCAST=span PIN=blind build_c4_spanblind/overlay_1_ctrlpkt.elf > $TMPDIR/r17_c4_spanblind.log 2>&1; echo "c4 span blind rc=$?"; \
  grep -h "4-slot limit" $TMPDIR/r17_c4_span.log
  ```

  Expected:
  - rc=0 for every arm except `c4 span`, whose log has `exceed the 4-slot limit (4 + 1)`.
  - `c4 span blind` rc=0.
  - Confirm that `build_c2_*` build only under its own dir: no new files under `build/`.

- [ ] **Step 6: Update the README and commit.** Add `COLS` / `CTRL_MCAST` / `PIN` rows to rung 17's knob table and
  the step-5 results.

  ```bash
  git add programming_examples/reconfiguration/17-whole-array-matmul/{gen.py,Makefile,README.md} && \
  git commit -m "reconfig: rung 17 COLS=4|8 offline congested vehicles and CTRL_MCAST/PIN knobs"
  ```

---

### Task 2: Switchbox model and delivery/order oracle

**Files:**
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sbx_model.py`
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/deliver.py`
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py`

**Interfaces:**
- Produces:
  - `sbx_model.Device(text, name)` with `.rules`, `.masters`, `.mux` and
    `.walk(col, dma_ch, pid) -> (dict[tile, trail], hops, problems)`. The trail is the tuple of slave ports passed,
    and `hops` is `(c, r, bundle, ch, (arbiter, msel))`.
  - `sbx_model.device_segment(text, name)`, `sbx_model.seq_text(text, entry)`, `sbx_model.entries(prj)`,
    `sbx_model.words(prj, entry)`, `sbx_model.packets(w, off, n)`, `sbx_model.allocs(prj)`, and
    `sbx_model.epochs(prj, entry) -> list[list[(alloc, off, n)]]`.
  - `deliver.received(prj, entry, device) -> (dict[tile, list[(addr, data)]], list[str])`,
    `deliver.reference(prj, entry) -> dict[tile, list[(addr, data)]]`, and `deliver.order_hazards(arrivals)`.
  - CLI: `python3 deliver.py <prj> [--device ctrl_pkt_overlay]`. Exits 0 on PASS, 1 otherwise.

- [ ] **Step 1: Write the failing unit tests** in `tools/test_tools.py`:

  ```python
  #!/usr/bin/env python3
  # Copyright (C) 2026 Advanced Micro Devices, Inc.
  # SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
  #
  # Tests for the offline control-multicast instruments. Unit tests use
  # synthetic inputs; artifact tests read built fixtures named by XCOL_FIXTURES
  # (the rung 19 bench dir) and XCOL_R17 (the rung 17 dir), and FAIL -- never
  # skip -- when those are unset.   python3 -m unittest test_tools -v
  import glob
  import os
  import re
  import shutil
  import subprocess
  import tempfile
  import unittest

  import deliver
  import sbx_model

  HERE = os.path.dirname(os.path.abspath(__file__))


  class Packets(unittest.TestCase):
      def test_packet_walk(self):
          # id 28 with 1 beat; id 29 with 2 beats (beats-1 in [21:20])
          w = [28, 0x00000010, 7, 29, (1 << 20) | 0x20, 8, 9]
          got = sbx_model.packets(w, 0, len(w))
          self.assertEqual([p[0] for p in got], [28, 29])
          self.assertEqual(got[1][2], (8, 9))


  class Order(unittest.TestCase):
      def test_one_route_is_safe(self):
          a = [(0, (0, 2), "c0", ("p",)), (0, (0, 2), "c0", ("p",))]
          self.assertEqual(deliver.order_hazards(a), [])

      def test_two_routes_in_one_epoch_is_a_hazard(self):
          a = [(0, (0, 2), "c0", ("p",)), (0, (0, 2), "c0", ("q",))]
          self.assertEqual(len(deliver.order_hazards(a)), 1)

      def test_two_sources_in_one_epoch_is_a_hazard(self):
          a = [(0, (0, 2), "c0", ("p",)), (0, (0, 2), "c1", ("p",))]
          self.assertEqual(len(deliver.order_hazards(a)), 1)

      def test_different_epochs_are_ordered(self):
          a = [(0, (0, 2), "c0", ("p",)), (1, (0, 2), "c1", ("q",))]
          self.assertEqual(deliver.order_hazards(a), [])


  if __name__ == "__main__":
      unittest.main()
  ```

- [ ] **Step 2: Run them and confirm they fail.**

  ```bash
  source ../tmp/env.sh && cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && python3 -m unittest test_tools -v
  ```

  Expected: `ModuleNotFoundError: No module named 'deliver'`.

- [ ] **Step 3: Write `sbx_model.py`.**

  ```python
  #!/usr/bin/env python3
  # Copyright (C) 2026 Advanced Micro Devices, Inc.
  # SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
  #
  # Routed stream-switch model of one device in a built overlay's
  # input_physical.mlir, and the control transfers of one runtime entry in
  # ctrlpkt_to_dma.mlir. Shared by deliver.py and wormhole.py.
  #
  # A switchbox slave port holds packet rules (mask, value) -> amsel; an amsel
  # <arbiter>(msel) drives every master whose masterset lists it. Masters
  # North/South/East/West feed the neighbour's opposite slave on the same
  # channel; TileControl delivers to the tile. A shim MM2S enters its switch on
  # the South slave that aie.shim_mux connects DMA:<ch> to.
  import os
  import re
  import struct

  DIR = {
      "North": (0, 1, "South"),
      "South": (0, -1, "North"),
      "East": (1, 0, "West"),
      "West": (-1, 0, "East"),
  }


  def device_segment(text, name):
      """Text of `aie.device(npu2) @name`; name None = the unnamed (main) device."""
      heads = list(re.finditer(r"aie\.device\(npu2\)( @(\w+))? \{", text))
      for i, h in enumerate(heads):
          if h.group(2) == name:
              end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
              return text[h.end() : end]
      raise SystemExit(f"no device {name!r}")


  def seq_text(text, entry):
      """Body of the main device's runtime sequence `entry`; an unnamed sequence
      is entry 'sequence' (its payload is full_elf_main_sequence.ctrlpkt.bin)."""
      main = device_segment(text, None)
      for m in re.finditer(r"aie\.runtime_sequence(?: @(\w+))?\(", main):
          if (m.group(1) or "sequence") == entry:
              return main[m.end() :].split("aie.runtime_sequence")[0]
      raise SystemExit(f"no runtime sequence {entry!r} in the main device")


  class Device:
      def __init__(self, text, name):
          seg = device_segment(text, name)
          tiles = {
              m.group(1): (int(m.group(2)), int(m.group(3)))
              for m in re.finditer(r"%(\w+) = aie\.tile\((\d+), (\d+)\)", seg)
          }
          self.rules = {}  # (c, r, bundle, ch) -> [(mask, value, amsel, is_ctrl)]
          self.masters = {}  # (c, r, amsel) -> [(bundle, ch)]
          self.mux = {}  # (col, dma_ch) -> shim-switch South slave channel
          for m in re.finditer(r"aie\.switchbox\(%(\w+)\)\s*\{(.*?)\n    \}", seg, re.S):
              c, r = tiles[m.group(1)]
              body = m.group(2)
              amsel = {
                  a.group(1): (int(a.group(2)), int(a.group(3)))
                  for a in re.finditer(r"%(\w+) = aie\.amsel<(\d+)> \((\d+)\)", body)
              }
              for ms in re.finditer(r"aie\.masterset\((\w+) : (\d+), ([^)]*)\)", body):
                  for ref in re.findall(r"%(\w+)", ms.group(3)):
                      self.masters.setdefault((c, r, amsel[ref]), []).append(
                          (ms.group(1), int(ms.group(2)))
                      )
              for pr in re.finditer(
                  r"aie\.packet_rules\((\w+) : (\d+)\) \{(.*?)\n      \}", body, re.S
              ):
                  key = (c, r, pr.group(1), int(pr.group(2)))
                  for ru in re.finditer(
                      r"aie\.rule\((\d+), (\d+), %(\w+)\)( \{is_ctrl_pkt_overlay\})?",
                      pr.group(3),
                  ):
                      self.rules.setdefault(key, []).append(
                          (int(ru.group(1)), int(ru.group(2)), amsel[ru.group(3)], bool(ru.group(4)))
                      )
          for m in re.finditer(r"aie\.shim_mux\(%(\w+)\)\s*\{(.*?)\n    \}", seg, re.S):
              c, _ = tiles[m.group(1)]
              for cn in re.finditer(r"aie\.connect<DMA : (\d+), North : (\d+)>", m.group(2)):
                  self.mux[(c, int(cn.group(1)))] = int(cn.group(2))

      def walk(self, col, dma_ch, pid):
          """Follow packet id `pid` from shim `col` MM2S `dma_ch`; see walk_from."""
          if (col, dma_ch) not in self.mux:
              return {}, (), [f"NO-MUX column {col} DMA:{dma_ch}"]
          return self.walk_from((col, 0, "South", self.mux[(col, dma_ch)]), pid)

      def walk_from(self, start, pid, exit_ok=False):
          """Follow packet id `pid` from slave port `start` (c, r, bundle, ch).
          Returns (tile -> the slave ports it was reached through, sorted hops
          with amsels, problems). The trail is PHYSICAL (ports only): ids that
          share every port on the way to a tile arrive there in order even on
          different amsels. A tile whose control port the walk reaches more than
          once is a DUPLICATE delivery. A shim South master leaves the array: an
          EXIT, which is a problem unless exit_ok (completion-token legs)."""
          stack = [(start, ())]
          seen, reach, hops, problems = set(), {}, [], []
          while stack:
              port, trail = stack.pop()
              if port in seen:
                  continue
              seen.add(port)
              trail = trail + (port,)
              c, r, b, ch = port
              match = [ru for ru in self.rules.get(port, []) if (pid & ru[0]) == ru[1]]
              if not match:
                  problems.append(f"UNMATCHED id {pid} at ({c},{r}) {b}:{ch}")
                  continue
              if len(match) > 1:
                  problems.append(f"MULTIMATCH id {pid} at ({c},{r}) {b}:{ch} ({len(match)} rules)")
              am = match[0][2]
              hops.append((c, r, b, ch, am))
              for mb, mch in self.masters.get((c, r, am), []):
                  if mb == "TileControl":
                      reach.setdefault((c, r), []).append(trail)
                  elif mb == "South" and r == 0:
                      if not exit_ok:
                          problems.append(f"EXIT id {pid} leaves the array at ({c},{r}) South:{mch}")
                  elif mb in DIR:
                      dc, dr, sb = DIR[mb]
                      stack.append(((c + dc, r + dr, sb, mch), trail))
                  else:
                      problems.append(f"NONCONTROL id {pid} reaches ({c},{r}) {mb}:{mch}")
          for t, trails in reach.items():
              if len(trails) > 1:
                  problems.append(f"DUPLICATE id {pid} reaches tile {t} {len(trails)} times")
          return {t: trails[0] for t, trails in reach.items()}, tuple(sorted(hops)), problems


  def entries(prj):
      return sorted(
          f[len("full_elf_main_") : -len(".ctrlpkt.bin")]
          for f in os.listdir(prj)
          if f.startswith("full_elf_main_") and f.endswith(".ctrlpkt.bin")
      )


  def words(prj, entry):
      raw = open(f"{prj}/full_elf_main_{entry}.ctrlpkt.bin", "rb").read()
      return struct.unpack(f"<{len(raw) // 4}I", raw)


  def packets(w, off, n):
      """Packets in w[off:off+n] as (pid, control header, data words). Layout as
      check_bd_ids.py: stream header pid[4:0]; control header beats-1 [21:20]."""
      out, k, end = [], off, off + n
      while k < end:
          beats = ((w[k + 1] >> 20) & 0x3) + 1
          out.append((w[k] & 0x1F, w[k + 1], tuple(w[k + 2 : k + 2 + beats])))
          k += 2 + beats
      if k != end:
          raise SystemExit(f"transfer [{off},{end}) does not end on a packet boundary")
      return out


  def allocs(prj):
      main = device_segment(open(f"{prj}/ctrlpkt_to_dma.mlir").read(), None)
      return {
          m.group(1): (int(m.group(2)), int(m.group(3)))
          for m in re.finditer(r"aie\.shim_dma_allocation @(\w+)\s*\(%\w*?_(\d+)_0, MM2S, (\d+)", main)
      }


  PUSH = re.compile(
      r"(?P<ssa>%\w+) = aiex\.dma_start_bd_chain_for @(?P<chain>\w+)\((?P<carg>%\w+)\)[^@]*for\s+@(?P<alloc>\w+)"
      r"|dma_memcpy_nd\((?P<marg>%\w+)\[0, 0, 0, (?P<off>\d+)\]\[1, 1, 1, (?P<len>\d+)\][^{]*\{[^}]*metadata = @(?P<meta>\w+)"
      r"|dma_await_task\((?P<await>%\w+)\)"
      r"|(?P<sync>npu\.sync)"
  )


  def epochs(prj, entry):
      """Control transfers of `entry`, grouped into epochs of transfers in flight
      together. Control transfers are those on the runtime argument whose
      transfers exactly cover the shipped payload (control may ride a
      data-named alloc). A chain push is in flight until dma_await_task on its
      SSA value; a serial dma_memcpy_nd until the next npu.sync."""
      txt = open(f"{prj}/ctrlpkt_to_dma.mlir").read()
      seq = seq_text(txt, entry)
      nwords = len(words(prj, entry))

      def chain_bds(name):
          body = txt.split(f"aie.bd_chain @{name}(")[1].split("\n    }")[0]
          return [(int(o), int(n)) for o, n in re.findall(r"offset = (\d+) len = (\d+)", body)]

      total = {}
      for m in PUSH.finditer(seq):
          if m.group("chain"):
              total[m.group("carg")] = total.get(m.group("carg"), 0) + sum(n for _, n in chain_bds(m.group("chain")))
          elif m.group("meta"):
              total[m.group("marg")] = total.get(m.group("marg"), 0) + int(m.group("len"))
      payload = [a for a, t in total.items() if t == nwords]
      if len(payload) != 1:
          raise SystemExit(f"{prj} {entry}: no unique argument covers the {nwords}-word payload: {total}")
      arg = payload[0]
      out, cur, inflight, covered = [], [], set(), 0
      for m in PUSH.finditer(seq):
          if m.group("chain") and m.group("carg") == arg:
              for o, n in chain_bds(m.group("chain")):
                  cur.append((m.group("alloc"), o, n))
                  covered += n
              inflight.add(m.group("ssa"))
          elif m.group("meta") and m.group("marg") == arg:
              cur.append((m.group("meta"), int(m.group("off")), int(m.group("len"))))
              covered += int(m.group("len"))
              inflight.add("serial")
          elif m.group("await"):
              inflight.discard(m.group("await"))
          elif m.group("sync"):
              inflight.discard("serial")
          if cur and not inflight:
              out.append(cur)
              cur = []
      if cur:
          out.append(cur)
      if covered != nwords:
          raise SystemExit(f"{prj} {entry}: control transfers cover {covered} of {nwords} payload words")
      return out
  ```

- [ ] **Step 4: Write `deliver.py`.**

  ```python
  #!/usr/bin/env python3
  # Copyright (C) 2026 Advanced Micro Devices, Inc.
  # SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
  #
  # Delivery + order oracle for a control-packet build. For every runtime entry
  # it rebuilds the write sequence each tile's control port receives: a
  # transfer is ONE stream packet routed by its first header, so every control
  # packet it carries lands on every tile that header's route reaches. The
  # reference is the SAME build's control stream before multicast dedup,
  # regenerated from the dumped npu_materialized.mlir by aiecc's expand +
  # legalize + tile-sort passes without the dedup. It is therefore independent
  # of the dedup, the DMA lowering and the routing, and it does NOT check
  # materialize, expand, legalize or sort, which reference and payload share.
  # (Address and data are compared; the control opcode is not.) Also flags: a transfer carrying more than one packet id
  # (the BD == packet-id invariant), an id matching several rules at a port, a
  # route ending at a non-control master, and an ORDER hazard -- a tile reached
  # within one epoch from two shims or over two routes, where nothing orders
  # the writes.   python3 deliver.py <prj> [--device ctrl_pkt_overlay]
  import re
  import subprocess
  import sys

  import sbx_model

  # aiecc's ctrlpkt expand edge (getExpandLoadPdiPipeline) minus the dedup.
  REF_PIPELINE = (
      "builtin.module(aie-expand-load-pdi{ctrl-pkt=true reset-free=false "
      "self-clear=true with-reset=false},"
      "aie.device(aie-legalize-ctrl-packet,aie-sort-control-packets-by-tile))"
  )


  def reference(prj, entry):
      out = subprocess.run(
          ["aie-opt", f"{prj}/npu_materialized.mlir", f"--pass-pipeline={REF_PIPELINE}"],
          capture_output=True, text=True, check=True,
      ).stdout
      seq, want = sbx_model.seq_text(out, entry), {}
      for m in re.finditer(r"aiex\.control_packet \{address = (\d+) : ui32,[^}]*?data = array<i32: ([^>]*)>", seq):
          a = int(m.group(1))
          data = tuple(int(x) & 0xFFFFFFFF for x in m.group(2).split(","))
          want.setdefault((a >> 25, (a >> 20) & 0x1F), []).append((a & 0xFFFFF, data))
      return want


  def received(prj, entry, device):
      dev = sbx_model.Device(open(f"{prj}/input_physical.mlir").read(), device)
      al = sbx_model.allocs(prj)
      w = sbx_model.words(prj, entry)
      seq, arrivals, problems = {}, [], []
      for e, epoch in enumerate(sbx_model.epochs(prj, entry)):
          for alloc, off, n in epoch:
              pk = sbx_model.packets(w, off, n)
              ids = {p[0] for p in pk}
              if len(ids) != 1:
                  problems.append(f"{entry}: MIXED-ID transfer @{off}+{n} ids {sorted(ids)}")
              col, ch = al[alloc]
              tiles, _, probs = dev.walk(col, ch, pk[0][0])
              problems += [f"{entry} [{device}]: {p}" for p in probs]
              for t, trail in tiles.items():
                  arrivals.append((e, t, alloc, trail))
                  seq.setdefault(t, []).extend((hdr & 0xFFFFF, data) for _, hdr, data in pk)
      problems += [f"{entry}: {h}" for h in order_hazards(arrivals)]
      return seq, problems


  def order_hazards(arrivals):
      """arrivals: (epoch, tile, source, trail). Two sources, or two trails from
      one source, reaching one tile within one epoch leave its writes unordered."""
      keys = {}
      for e, t, src, trail in arrivals:
          keys.setdefault((e, t), set()).add((src, trail))
      return [
          f"ORDER epoch {e} tile {t}: {len(k)} unordered routes"
          for (e, t), k in sorted(keys.items())
          if len(k) > 1
      ]


  def main():
      args = sys.argv[1:]
      device = "ctrl_pkt_overlay"
      if "--device" in args:
          i = args.index("--device")
          device = args[i + 1]
          del args[i : i + 2]
      (prj,) = args
      bad = []
      for entry in sbx_model.entries(prj):
          got, probs = received(prj, entry, device)
          want = reference(prj, entry)
          bad += probs
          for t in sorted(set(got) | set(want)):
              if got.get(t, []) != want.get(t, []):
                  bad.append(
                      f"{entry}: tile {t} receives {len(got.get(t, []))} writes, reference "
                      f"{len(want.get(t, []))}; sequences differ"
                  )
      for b in bad:
          print(b)
      print(f"{prj}: {'PASS' if not bad else 'FAIL'} ({len(bad)} problems)")
      sys.exit(1 if bad else 0)


  if __name__ == "__main__":
      main()
  ```

- [ ] **Step 5: Run the unit tests and build the fixtures.**

  ```bash
  source ../tmp/env.sh && cd programming_examples/reconfiguration/19-ctrl-multicast-bench && \
  (cd tools && python3 -m unittest test_tools -v > $TMPDIR/t2_unit.log 2>&1; tail -3 $TMPDIR/t2_unit.log) && \
  b() { n=$1; shift; make BUILDDIR=build_t0d_$n NUM=2 "$@" all > $TMPDIR/t0d_$n.log 2>&1; echo "$n rc=$?"; }; \
  b span     CTRL_MCAST=span   COLS=2 FANOUT=2 PARALLEL_SHIMS=1; \
  b span_ser CTRL_MCAST=span   COLS=2 FANOUT=2 PARALLEL_SHIMS=0; \
  b col4     CTRL_MCAST=column COLS=1 FANOUT=4 PARALLEL_SHIMS=1; \
  b off4     CTRL_MCAST=off    COLS=1 FANOUT=4 PARALLEL_SHIMS=1; \
  cd ../17-whole-array-matmul && for m in span column; do \
    make BUILDDIR=build_t0d_r17$m CTRL_MCAST=$m build_t0d_r17$m/overlay_1_ctrlpkt.elf > $TMPDIR/t0d_r17$m.log 2>&1; echo "r17 $m rc=$?"; done
  ```

  Expected: 5 unit tests OK, and every `rc=0`.

- [ ] **Step 6: Write the artifact tests.** They must be green on real builds, including the Review Focus arms, and
  red on planted defects. Insert above the `if __name__` block of `test_tools.py`:

  ```python
  def fixture(name):
      d = os.environ.get("XCOL_FIXTURES")
      if not d:
          raise AssertionError("set XCOL_FIXTURES to the rung 19 bench dir")
      hits = glob.glob(f"{d}/build_t0d_{name}/*.prj")
      if len(hits) != 1:
          raise AssertionError(f"fixture build_t0d_{name}: {hits}")
      return hits[0]


  def r17(mode):
      d = os.environ.get("XCOL_R17")
      if not d:
          raise AssertionError("set XCOL_R17 to the rung 17 dir")
      return f"{d}/build_t0d_r17{mode}/overlay_1_ctrlpkt.prj"


  def run(tool, prj):
      r = subprocess.run(["python3", f"{HERE}/{tool}", prj], capture_output=True, text=True)
      return r.returncode, r.stdout + r.stderr


  KEEP = ("ctrlpkt_to_dma.mlir", "input_physical.mlir", "npu_materialized.mlir")


  class Planted:
      """A trimmed copy of `prj` (the files the tools read) with `edit(text) ->
      text` applied to one of them (default ctrlpkt_to_dma.mlir); removed on
      exit."""

      def __init__(self, prj, edit, target="ctrlpkt_to_dma.mlir"):
          self.prj, self.edit, self.target = prj, edit, target

      def __enter__(self):
          self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
          dst = f"{self.tmp.name}/p.prj"
          os.makedirs(dst)
          for f in os.listdir(self.prj):
              if f in KEEP or f.endswith(".ctrlpkt.bin"):
                  shutil.copy(f"{self.prj}/{f}", dst)
          p = f"{dst}/{self.target}"
          src = open(p).read()
          out = self.edit(src)
          if out == src:
              raise AssertionError("planted edit changed nothing")
          open(p, "w").write(out)
          return dst

      def __exit__(self, *exc):
          self.tmp.cleanup()


  class Artifacts(unittest.TestCase):
      def test_real_builds_deliver(self):
          for prj in (fixture("span"), fixture("span_ser"), fixture("col4"), fixture("off4"), r17("span"), r17("column")):
              rc, out = run("deliver.py", prj)
              self.assertEqual(rc, 0, f"{prj}\n{out}")

      def test_planted_bd_merge_is_red(self):
          # Two adjacent BDs of one chain whose first headers carry different
          # ids (the representative's multicast prefix and its own residual),
          # fused into one BD: the residual then rides the multicast header.
          mc = fixture("col4")
          w = sbx_model.words(mc, sbx_model.entries(mc)[0])

          def edit(text):
              for chain in re.finditer(r"aie\.bd_chain @\w+\(.*?\n    \}", text, re.S):
                  body = chain.group(0)
                  bds = list(re.finditer(r"offset = (\d+) len = (\d+)", body))
                  for a, b in zip(bds, bds[1:]):
                      oa, na, ob, nb = map(int, (*a.groups(), *b.groups()))
                      if oa + na == ob and (w[oa] & 0x1F) != (w[ob] & 0x1F):
                          fused = body.replace(a.group(0), f"offset = {oa} len = {na + nb}", 1)
                          fused = re.sub(rf"[^\n]*offset = {ob} len = {nb}[^\n]*\n", "", fused, count=1)
                          return text.replace(body, fused, 1)
              return text

          with Planted(mc, edit) as p:
              rc, out = run("deliver.py", p)
          self.assertEqual(rc, 1, out)
          self.assertIn("MIXED-ID", out)
          self.assertIn("sequences differ", out)

      def test_planted_wrong_prefix_shim_is_red(self):
          def edit(text):
              return text.replace("for  @ctrlpkt_col0_mm2s_chan0", "for  @ctrlpkt_col1_mm2s_chan0", 1)

          with Planted(fixture("span"), edit) as p:
              rc, out = run("deliver.py", p)
          self.assertEqual(rc, 1, out)
          self.assertIn("UNMATCHED", out)

      def overlay_edit(self, fn):
          """Apply fn to the @ctrl_pkt_overlay device's text only."""

          def edit(text):
              i = text.index("aie.device(npu2) @ctrl_pkt_overlay")
              return text[:i] + fn(text[i:])

          return edit

      def test_planted_overlapping_rule_is_multimatch(self):
          # A catch-all rule added beside the first control rule of the source
          # shim's switchbox, a port every control route walks (the check covers
          # walked ports only).
          def fn(t):
              i = t.index("%switchbox_0_0 = aie.switchbox")
              m = re.search(r"\n(\s*)aie\.rule\(\d+, \d+, (%\w+)\) \{is_ctrl_pkt_overlay\}", t[i:])
              j = i + m.end()
              return t[:j] + f"\n{m.group(1)}aie.rule(0, 0, {m.group(2)}) {{is_ctrl_pkt_overlay}}" + t[j:]

          with Planted(fixture("span"), self.overlay_edit(fn), "input_physical.mlir") as p:
              rc, out = run("deliver.py", p)
          self.assertEqual(rc, 1, out)
          self.assertIn("MULTIMATCH", out)

      def test_planted_dropped_rule_is_unmatched(self):
          # The overlay's first multicast (id 28) rule removed.
          def fn(t):
              return re.sub(r"\n[^\n]*aie\.rule\(31, 28, %\w+\)[^\n]*", "", t, count=1)

          with Planted(fixture("span"), self.overlay_edit(fn), "input_physical.mlir") as p:
              rc, out = run("deliver.py", p)
          self.assertEqual(rc, 1, out)
          self.assertIn("UNMATCHED", out)

      def test_planted_retargeted_master_is_noncontrol(self):
          # The overlay's first core-tile TileControl masterset retargeted to DMA.
          def fn(t):
              i = t.index("%switchbox_0_2 = aie.switchbox")
              return t[:i] + t[i:].replace("aie.masterset(TileControl : 0,", "aie.masterset(DMA : 0,", 1)

          with Planted(fixture("col4"), self.overlay_edit(fn), "input_physical.mlir") as p:
              rc, out = run("deliver.py", p)
          self.assertEqual(rc, 1, out)
          self.assertIn("NONCONTROL", out)

      def test_planted_undrained_prefix_is_red(self):
          # Drop the await that drains the prefix phase: prefix and residuals are
          # then in flight together and a member in column 1 is reached from two
          # shims in one epoch.
          def edit(text):
              return re.sub(r"\n[^\n]*aiex\.dma_await_task\(%0\)[^\n]*", "", text, count=1)

          with Planted(fixture("span"), edit) as p:
              rc, out = run("deliver.py", p)
          self.assertEqual(rc, 1, out)
          self.assertIn("ORDER", out)
  ```

  Before running, check the two edits against the fixture's actual text:
  - `grep -n "for  @ctrlpkt_col0_mm2s_chan0" build_t0d_span/*.prj/ctrlpkt_to_dma.mlir`: the first hit must be the
    prefix push.
  - `grep -n "dma_await_task(%0)"`: the first hit must be the prefix phase's await.

  `Planted` raises if an edit changed nothing. A separate "one BD spanning two tiles" plant is not needed: in a
  column every tile has its own native id, so any cross-tile fusion is a MIXED-ID fusion, which the merge plant
  covers.

- [ ] **Step 7: Run the whole suite.**

  ```bash
  source ../tmp/env.sh && cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && \
  XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools -v > $TMPDIR/t2.log 2>&1; tail -6 $TMPDIR/t2.log
  ```

  Expected: every test OK.
  - A real build red: first decide whether the model or the build is wrong. If the model is wrong, fix it and say
    what was wrong. If the build carries a latent defect, stop and report it with the problem lines.
  - A planted test green: the oracle cannot see that defect class. Fix the oracle.

- [ ] **Step 8: Commit.**

  ```bash
  git add programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/{sbx_model.py,deliver.py,test_tools.py} && \
  git commit -m "reconfig: rung 19 tools -- delivery and order oracle against the pre-dedup control stream"
  ```

---

### Task 3: Wormhole deadlock check

**Files:**
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/wormhole.py`
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py`

**Interfaces:**
- Consumes: `sbx_model.Device`, `sbx_model.epochs`, `sbx_model.allocs`, `sbx_model.packets`, `sbx_model.words`,
  `sbx_model.entries` (Task 2).
- Produces:
  - `wormhole.cycles(worms: dict[str, tuple[bool, set]]) -> list[str]`. Each worm maps to `(is_control, resources)`.
    The result lists the cycles that involve at least one control worm.
  - CLI: `python3 wormhole.py <prj> [--config-device NAME]`. Exits 0 on SAFE, 1 on a cycle or a walk problem.

- [ ] **Step 1: Write the failing tests.** Insert above `if __name__` in `test_tools.py`:

  ```python
  import wormhole


  class Deadlock(unittest.TestCase):
      def test_two_shared_arbiters_is_a_cycle(self):
          w = {"g1": (True, {((1, 2), 5), ((2, 2), 5)}), "g2": (True, {((1, 2), 5), ((2, 2), 5)})}
          self.assertEqual(len(wormhole.cycles(w)), 1)

      # A tree worm holds every arbiter on every branch, so its resources are one
      # unordered set: a cross-branch cycle is the two-shared case above by
      # construction.

      def test_single_shared_arbiter_is_safe(self):
          w = {"a": (True, {("s1", 5), ("s2", 5)}), "b": (True, {("s2", 5), ("s3", 4)})}
          self.assertEqual(wormhole.cycles(w), [])

      def test_control_vs_data_cycle(self):
          w = {"ctl": (True, {("m", 5), ("c", 5)}), "dat": (False, {("m", 5), ("c", 5)})}
          self.assertEqual(len(wormhole.cycles(w)), 1)

      def test_data_only_cycle_is_not_reported(self):
          w = {"d1": (False, {("m", 0), ("c", 0)}), "d2": (False, {("m", 0), ("c", 0)})}
          self.assertEqual(wormhole.cycles(w), [])
  ```

  Run `source ../tmp/env.sh && cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && python3 -m unittest test_tools.Deadlock -v`.
  Expected: `No module named 'wormhole'`.

- [ ] **Step 2: Write `wormhole.py`.**

  ```python
  #!/usr/bin/env python3
  # Copyright (C) 2026 Advanced Micro Devices, Inc.
  # SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
  #
  # Wormhole deadlock check for control delivery. A switch arbiter holds its
  # grant until the end of a packet, and a control transfer is ONE packet of
  # hundreds of words, so a worm holds every (switchbox, arbiter) on every
  # branch of its route at once. The check is SOUND and CONSERVATIVE: it builds
  # the bipartite graph worm -- resource over the worms of one epoch and reports
  # any cycle closed by a control worm. No cycle => no wait-for cycle. It
  # ignores acquisition order, so worms sharing two arbiters in the same order
  # are reported too. Worms per epoch: one per shim alloc (the union of its
  # transfers, which run one after another), plus every packet DATA flow of the
  # config device, always in flight (the running design may be), plus every
  # completion-token leg (a control flow sourced at a TileControl port).
  #   python3 wormhole.py <prj> [--config-device NAME]
  import sys

  import sbx_model


  def cycles(worms):
      parent = {}

      def find(x):
          parent.setdefault(x, x)
          while parent[x] != x:
              parent[x] = parent[parent[x]]
              x = parent[x]
          return x

      found = []
      for name, (is_ctl, res) in sorted(worms.items(), key=lambda kv: (kv[1][0], kv[0])):
          for r in sorted(res, key=repr):
              a, b = find(("w", name)), find(("r", r))
              if a == b:
                  if is_ctl:
                      found.append(f"CYCLE closed by worm {name} at resource {r}")
              else:
                  parent[a] = b
      return found


  def epoch_worms(prj, entry, device):
      dev = sbx_model.Device(open(f"{prj}/input_physical.mlir").read(), device)
      al = sbx_model.allocs(prj)
      w = sbx_model.words(prj, entry)
      data = {}
      for (c, r, _b, _ch), rules in dev.rules.items():
          for mask, value, am, is_ctl in rules:
              if not is_ctl:
                  for pid in range(32):
                      if (pid & mask) == value:
                          data.setdefault(f"data{pid}", set()).add(((c, r), am[0]))
      # Completion-token (TCT) legs: control flows sourced at a TileControl port,
      # always in flight; one worm per (port, id), walked from its source.
      tct, problems = {}, []
      for (c, r, b, ch), rules in dev.rules.items():
          if b == "TileControl":
              for mask, value, am, is_ctl in rules:
                  if is_ctl:
                      for pid in range(32):
                          if (pid & mask) == value:
                              _, hops, probs = dev.walk_from((c, r, b, ch), pid, exit_ok=True)
                              problems += probs
                              tct[f"tct:({c},{r}):{pid}"] = {((hc, hr), a[0]) for hc, hr, _, _, a in hops}
      out = []
      for e, epoch in enumerate(sbx_model.epochs(prj, entry)):
          worms = {k: (False, set(v)) for k, v in data.items()}
          worms.update({k: (True, set(v)) for k, v in tct.items()})
          for alloc, off, n in epoch:
              pid = sbx_model.packets(w, off, n)[0][0]
              col, ch = al[alloc]
              _, hops, probs = dev.walk(col, ch, pid)
              problems += probs
              worms.setdefault(f"ctl:{alloc}", (True, set()))[1].update(((c, r), am[0]) for c, r, _, _, am in hops)
          out.append((e, worms))
      return out, problems


  def main():
      args = sys.argv[1:]
      forced = None
      if "--config-device" in args:
          i = args.index("--config-device")
          forced = args[i + 1]
          del args[i : i + 2]
      (prj,) = args
      bad = []
      for entry in sbx_model.entries(prj):
          per_epoch, problems = epoch_worms(prj, entry, forced or f"{entry}_config")
          bad += [f"{entry}: {p}" for p in problems]
          for e, worms in per_epoch:
              bad += [f"{entry} epoch {e}: {c}" for c in cycles(worms)]
      for b in bad:
          print(b)
      print(f"{prj}: {'SAFE' if not bad else 'UNSAFE'} ({len(bad)} findings)")
      sys.exit(1 if bad else 0)


  if __name__ == "__main__":
      main()
  ```

- [ ] **Step 3: Run the unit tests.** Run the same command as in step 1. Expected: 5 OK.

- [ ] **Step 4: Run the check on every fixture and on the rung 17 matrix, and record the verdicts.**

  ```bash
  source ../tmp/env.sh && cd programming_examples/reconfiguration/19-ctrl-multicast-bench && \
  for p in build_t0d_*/*.prj ../17-whole-array-matmul/build_c[248]_*/overlay_1_ctrlpkt.prj ../17-whole-array-matmul/build_c4_spanblind/overlay_1_ctrlpkt.prj; do \
    [ -f $p/ctrlpkt_to_dma.mlir ] || continue; python3 tools/wormhole.py $p > $TMPDIR/wh_$(echo $p | tr / _).log 2>&1; echo "$p rc=$?"; done
  ```

  Expected: record every verdict.
  - Add `test_tct_legs_are_modelled` to `test_tools.py`: `wormhole.epoch_worms(fixture("span"), entry,
    f"{entry}_config")` must yield at least one `tct:` worm in every epoch, so the completion-token legs are in the
    graph.
  - For any UNSAFE, print its resources and read the two worms' routes. Classify it as a conservative false alarm
    (same-order sharing) or a latent hazard, and write the classification into the Task 7 record.
  - UNSAFE blocks concurrent device schedules only, not Phase A.

- [ ] **Step 5: Commit.**

  ```bash
  git add programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/{wormhole.py,test_tools.py} && \
  git commit -m "reconfig: rung 19 tools -- conservative wormhole deadlock check over control and data worms"
  ```

---

### Task 4: Router allocator correctness (0a + 0b)

**Files:**
- Modify: `lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp`: the `assignPortsToAmsel` lambda (~768-789), the
  amsel search loop (~836-876), and the partial-match branch (~920-938).
- Create: `test/create-packet-flows/amsel_exact_match_first.mlir`, `amsel_exhausted_arbiter.mlir`,
  `amsel_port_other_arbiter.mlir`
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/router_diff.py`

**Interfaces:**
- Produces: `python3 tools/router_diff.py <old aie-opt> <new aie-opt> [test root]`, which Tasks 5 and 6 reuse.

- [ ] **Step 1: Save the base binary, record the base lit results, and write the corpus diff.**

  ```bash
  source ../tmp/env.sh && cp install/bin/aie-opt $TMPDIR/aie-opt.base && \
  lit -sv build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX > $TMPDIR/lit_base.log 2>&1; \
  grep -E "^(FAIL|XPASS|UNRESOLVED):" $TMPDIR/lit_base.log | sort > $TMPDIR/lit_base.fail; wc -l < $TMPDIR/lit_base.fail
  ```

  Create `tools/router_diff.py`:

  ```python
  #!/usr/bin/env python3
  # Copyright (C) 2026 Advanced Micro Devices, Inc.
  # SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
  #
  # Byte-identity of a router change over the lit corpus: runs every test file
  # that mentions --aie-create-pathfinder-flows through two aie-opt binaries
  # with the same flags (the pass alone, --split-input-file) and reports each
  # file whose stdout, stderr or exit code differs. It does not replay a file's
  # own RUN-line flags, so it is a coarse net; the lit suite is the fine one.
  #   python3 router_diff.py <old aie-opt> <new aie-opt> [test root]
  import glob
  import subprocess
  import sys

  old, new = sys.argv[1], sys.argv[2]
  root = sys.argv[3] if len(sys.argv) > 3 else "test"
  diffs = files = 0
  for f in sorted(glob.glob(f"{root}/**/*.mlir", recursive=True)):
      if "aie-create-pathfinder-flows" not in open(f, errors="replace").read():
          continue
      files += 1
      args = ["--aie-create-pathfinder-flows", "--split-input-file", f]
      a = subprocess.run([old, *args], capture_output=True, text=True)
      b = subprocess.run([new, *args], capture_output=True, text=True)
      if (a.returncode, a.stdout, a.stderr) != (b.returncode, b.stdout, b.stderr):
          diffs += 1
          print(f"DIFF {f}: rc {a.returncode}->{b.returncode}")
  print(f"{files} files, {diffs} differ")
  sys.exit(1 if diffs else 0)
  ```

- [ ] **Step 2: Write the three tests.** Each starts with the license header of
  `test/dialect/AIE/pathfinder_packet_shared_trunk_overflow.mlir`.

  `amsel_exact_match_first.mlir`: put the block below first, then copy the device body verbatim from
  `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/rf_model/kk0.mlir`, which makes the test durable.

  ```mlir
  // Two multicast groups plus per-tile residuals from one shim DMA. At tile
  // (0,2) the destination sets {Ctrl,N,E}, {Ctrl,N}, {Ctrl} and {N} form one
  // overlap component of four sets, which one arbiter's four msels hold when
  // each flow reuses the amsel whose destination set equals its own. The
  // design still needs five rule slots at (0,0) DMA:0, so the pass fails on
  // rules and on nothing else.

  // RUN: not aie-opt --aie-create-pathfinder-flows %s 2>&1 | FileCheck %s
  // RUN: not aie-opt --aie-create-pathfinder-flows %s 2>&1 | FileCheck %s --check-prefix=NOMSEL
  // CHECK: slave port packet rules exceed the 4-slot limit (4 + 1)
  // NOMSEL-NOT: has used up all its msels
  ```

  `amsel_exhausted_arbiter.mlir`: the block below, then the body of `tmp/rf_model/kk4.mlir`.

  ```mlir
  // Four heterogeneous multicast groups: at tile (1,3) one overlap component
  // needs five destination sets, more than an arbiter's four msels, so the
  // pass reports the exhausted arbiter and fails.

  // RUN: not aie-opt --aie-create-pathfinder-flows %s 2>&1 | FileCheck %s
  // CHECK: arbiter {{[0-9]+}} has used up all its msels
  ```

  `amsel_port_other_arbiter.mlir`:

  ```mlir
  // Three data packet flows from one shim DMA (one routing tree): id 1 leaves
  // the shim switch North, id 2 East, id 3 both. Data flows take amsels in id
  // order, so ids 1 and 2 bind North and East to different arbiters before id 3
  // is assigned; a master port listens to one arbiter, so id 3 cannot reach
  // both, and the pass reports the unreachable port.

  // RUN: not aie-opt --aie-create-pathfinder-flows %s 2>&1 | FileCheck %s
  // CHECK: cannot reach master port

  aie.device(npu2) {
    %t00 = aie.tile(0, 0)
    %t10 = aie.tile(1, 0)
    %t01 = aie.tile(0, 1)
    aie.packet_flow(1) { aie.packet_source<%t00, DMA : 0> aie.packet_dest<%t01, DMA : 0> }
    aie.packet_flow(2) { aie.packet_source<%t00, DMA : 0> aie.packet_dest<%t10, DMA : 0> }
    aie.packet_flow(3) { aie.packet_source<%t00, DMA : 0> aie.packet_dest<%t01, DMA : 0> aie.packet_dest<%t10, DMA : 0> }
  }
  ```

- [ ] **Step 3: Confirm all three are red on the base binary.**

  ```bash
  source ../tmp/env.sh && lit -v build/test/create-packet-flows/amsel_exact_match_first.mlir build/test/create-packet-flows/amsel_exhausted_arbiter.mlir build/test/create-packet-flows/amsel_port_other_arbiter.mlir > $TMPDIR/t4_red.log 2>&1; grep -cE "^FAIL" $TMPDIR/t4_red.log; \
  $TMPDIR/aie-opt.base --aie-create-pathfinder-flows test/create-packet-flows/amsel_port_other_arbiter.mlir > $TMPDIR/t4_drop.mlir 2>&1; grep -n "rule(31, 3\|masterset(North\|masterset(East" $TMPDIR/t4_drop.mlir
  ```

  Expected: `3`. In `%switchbox_0_0`, id 3's rule selects an amsel that appears in only one of the North/East
  mastersets. That is the dropped branch. If both mastersets list it, stop: the router routed
  differently, and the test would be vacuous.

- [ ] **Step 4: Implement.**

  **(a)** Replace the `assignPortsToAmsel` lambda:

  ```cpp
    // Assign a flow's master ports to its amsel. A master port listens to
    // exactly one arbiter, so a port already bound to another arbiter cannot
    // receive this flow: that fork branch would be dropped, so fail instead.
    auto assignPortsToAmsel =
        [&](TileOp tileOp, int amselValue,
            const SmallVector<PhysPort, 4> &destinations) -> LogicalResult {
      TileID tileId = tileOp.getTileID();
      int targetArbiter = getArbiterIDFromAmsel(amselValue);
      for (auto dest : destinations) {
        Port port = dest.second;
        PhysPort physPort = {tileId, port};
        if (portToArbiter.count(physPort) &&
            portToArbiter[physPort] != targetArbiter)
          return tileOp->emitOpError("packet flow cannot reach master port ")
                 << stringifyWireBundle(port.bundle) << ":" << port.channel
                 << ": the port listens to arbiter " << portToArbiter[physPort]
                 << " but the flow's amsel is on arbiter " << targetArbiter;
        masterAMSels[{tileId, amselValue}].push_back(port);
        portToArbiter[physPort] = targetArbiter;
      }
      return success();
    };
  ```

  Replace both calls `assignPortsToAmsel(tileId, amselValue, packetFlow.second);` with:

  ```cpp
        if (failed(assignPortsToAmsel(tileOp, amselValue, packetFlow.second)))
          return failure();
  ```

  **(b)** Immediately before the comment `// Search for matching amsel entries, prioritizing those that match the`,
  insert:

  ```cpp
      // An amsel whose destination set EQUALS this flow's is the flow's own and
      // is reused as a complete match; only without one does the scan below
      // look for a partial overlap, which opens a new msel on that arbiter.
      for (const auto &amselEntry : masterAMSels) {
        if (amselEntry.first.first != tileId)
          continue;
        int candidate = amselEntry.first.second;
        if (existingArbiter != INVALID_ARBITER_VALUE &&
            existingArbiter != getArbiterIDFromAmsel(candidate))
          continue;
        const SmallVector<Port, 4> &existingPorts = amselEntry.second;
        if (existingPorts.size() == packetFlow.second.size() &&
            llvm::all_of(packetFlow.second, [&](const PhysPort &dest) {
              return llvm::is_contained(existingPorts, dest.second);
            })) {
          amselValue = candidate;
          hasMatchingAmselEntry = true;
          break;
        }
      }
  ```

  Then change the scan's header, the `for (const auto &amselEntry : masterAMSels) {` directly under that comment, to
  `if (!hasMatchingAmselEntry) for (const auto &amselEntry : masterAMSels) {`. Leave the body unchanged.

  **(c)** In the partial-match branch, right after
  `amselValue = getNewUniqueAmselPerArbiterID(masterAMSels, tileOp, targetArbiter);`, add:

  ```cpp
        // getNewUniqueAmselPerArbiterID has emitted the diagnostic.
        if (amselValue == INVALID_AMSEL_VALUE)
          return failure();
  ```

- [ ] **Step 5: Rebuild and turn the three tests green.**

  ```bash
  source ../tmp/env.sh && ninja -C build install > $TMPDIR/build.log 2>&1 && \
  lit -v build/test/create-packet-flows/amsel_exact_match_first.mlir build/test/create-packet-flows/amsel_exhausted_arbiter.mlir build/test/create-packet-flows/amsel_port_other_arbiter.mlir > $TMPDIR/t4_green.log 2>&1; grep -cE "^PASS" $TMPDIR/t4_green.log
  ```

  Expected: `3`.

- [ ] **Step 6: Check byte-identity.**

  1. Corpus:
     `source ../tmp/env.sh && python3 programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/router_diff.py $TMPDIR/aie-opt.base install/bin/aie-opt > $TMPDIR/t4_diff.log 2>&1; tail -4 $TMPDIR/t4_diff.log`.
     Expected: only the three new files differ.
  2. Lit:
     `lit -sv build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX > $TMPDIR/lit_t4.log 2>&1; grep -E "^(FAIL|XPASS|UNRESOLVED):" $TMPDIR/lit_t4.log | sort | diff $TMPDIR/lit_base.fail -`.
     Expected: no output.
  3. Artifacts, with the byte-identity procedure from the Global Constraints:
     - the Task 2 fixtures;
     - the Task 1 rung 17 matrix;
     - rung 19 `CTRL_MCAST=array COLS=2 FANOUT=2` and `CTRL_MCAST=xroute COLS=2 FANOUT=2`, the modes most exposed to
       exact-match-first;
     - rung 15, 16 and 18 default builds (`make -C programming_examples/reconfiguration/<rung> BUILDDIR=build_t4 all`,
       compile-only).

     Expected: no differences. The only admissible cause of a difference is a design where a partial amsel match
     preceded an exact one, and it must be shown in the emitted amsels.

- [ ] **Step 7: Commit.**

  ```bash
  git add lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp test/create-packet-flows/amsel_*.mlir programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/router_diff.py && \
  git commit -m "pathfinder: reuse an exact-match amsel first; fail loud on an unreachable master port and an exhausted arbiter"
  ```

---

### Task 5: Packet-group assignment (0c), gated on a red-on-old repro

**Files:**
- Modify: `lib/Dialect/AIE/Transforms/AIEPathFinder.cpp`, `Pathfinder::addFlow` (~379-425)
- Create: `test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir`

**Interfaces:**
- Consumes: `tools/router_diff.py`, `tools/deliver.py`, `tools/wormhole.py`, `tools/net_stats.py`.
- Produces: the spec's chosen group semantics. A flow joins, and merges, every group whose flows share one of its
  destinations. Phase B's class split depends on it.

A simple two-source destination overlap routes fine on today's binary: the router lets two groups share a
destination master (run the step-1 base case to see it). The failure the audit measured is narrower. Two pinned trees that
share a crossbar cell are counted over capacity at replay. So the repro must come from that case.

- [ ] **Step 1: Build a minimal red-on-old repro from the audit's measured failure.**
  - Start from `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/audit/r5_split/`: the `ss3` inputs, a class
    re-keyed onto a second source key at the same physical port with trees that share cells, and the audit's
    "null" case of the class re-keyed onto identical cells.
  - Reduce it to the smallest `aie-create-pathfinder-flows` input (with the pinned-route annotations the replay
    reads) that still fails on `$TMPDIR/aie-opt.t4` (copy `install/bin/aie-opt` there first) with
    `Unable to find a legal routing`.
  - Write it as `test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir`, with a header and a comment stating the
    invariant (two pinned trees whose flows share a destination belong to one packet group and may share cells).
    Use `RUN: aie-opt --aie-create-pathfinder-flows %s | FileCheck %s`, with a CHECK on the switchbox where the
    trees share a cell.
  - **Cause check:** before implementing, show from the reduced input that the failing trees' flows share a
    destination. Only then does join-on-destination address the cause (cross-group cell sharing in `accountEdge`,
    `AIEPathFinder.cpp` ~841-860). If they share no destination, the fix does not reach this failure: stop and report.
  - **Gate:** if no reduction reproduces the failure on the old binary, stop Task 5. 0c then stays a recorded defect,
    deferred to Phase B where the split needs it. Record that in Task 7. Do not land a behaviour change that no test
    shows is needed.

- [ ] **Step 2: Implement.** Replace the group-assignment block in `Pathfinder::addFlow`, from
  `// Assign a group ID for packet flows` through the end of `if (packetId.has_value()) { ... }`, with:

  ```cpp
    // Assign a packet group: channel sharing happens only within a group, so a
    // flow joins the group of every existing flow that shares its destination,
    // and those groups merge into one. A flow that overlaps nothing opens a
    // new group. Circuit flows keep group -1 and never share.
    int packetGroupId = -1;
    if (packetId.has_value()) {
      std::set<int> joined;
      int maxGroupId = -1;
      for (auto &[existingId, _prio, src, dsts, pid, dstPids] : flows) {
        maxGroupId = std::max(maxGroupId, existingId);
        if (existingId >= 0 && llvm::any_of(dsts, [&](const PathEndPoint &d) {
              return d.coords == dstCoords && d.port == dstPort;
            }))
          joined.insert(existingId);
      }
      if (joined.empty()) {
        packetGroupId = maxGroupId + 1;
      } else {
        packetGroupId = *joined.begin();
        for (auto &f : flows)
          if (joined.count(f.packetGroupId))
            f.packetGroupId = packetGroupId;
      }
    }
  ```

  Replace the same-source loop at the top of `addFlow` with:

  ```cpp
    // A flow from an existing source adds a destination to that source's
    // routing tree; any other packet flow already ending at that destination
    // joins the tree's group.
    for (auto &flow : flows) {
      if (flow.src.coords == srcCoords && flow.src.port == srcPort) {
        if (isPriorityFlow) {
          flow.isPriorityFlow = true;
          flow.dsts.emplace(flow.dsts.begin(), dstCoords, dstPort);
          flow.dstPacketIds.emplace(flow.dstPacketIds.begin(), packetId);
        } else {
          flow.dsts.emplace_back(dstCoords, dstPort);
          flow.dstPacketIds.emplace_back(packetId);
        }
        int groupId = flow.packetGroupId;
        if (packetId.has_value() && groupId >= 0) {
          std::set<int> joined;
          for (auto &other : flows)
            if (other.packetGroupId >= 0 && other.packetGroupId != groupId &&
                llvm::any_of(other.dsts, [&](const PathEndPoint &d) {
                  return d.coords == dstCoords && d.port == dstPort;
                }))
              joined.insert(other.packetGroupId);
          for (auto &f : flows)
            if (joined.count(f.packetGroupId))
              f.packetGroupId = groupId;
        }
        return;
      }
    }
  ```

  The `joined` sets are collected before any relabel, so the relabel compares stable ids. Add `#include <set>` if it
  is missing.

- [ ] **Step 3: Rebuild; the new test goes green.** If it is still red after step 2, stop and report. Do not widen the
  change to make it pass.

  ```bash
  source ../tmp/env.sh && ninja -C build install > $TMPDIR/build.log 2>&1 && lit -v build/test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir > $TMPDIR/t5.log 2>&1; grep -E "^(PASS|FAIL)" $TMPDIR/t5.log
  ```

  Expected: PASS.

- [ ] **Step 4: Before/after report.** This task changes behaviour.
  1. Run `router_diff.py $TMPDIR/aie-opt.t4 install/bin/aie-opt`.
  2. Run the lit comparison of Task 4 step 6.
  3. Rebuild every artifact set from Task 4 step 6 with the byte-identity procedure.
  4. Write `$TMPDIR/t5_report.md`, one row per differing file or artifact:
     - max rules per slave port before/after (`net_stats.py`);
     - the `deliver.py` verdict;
     - the `wormhole.py` verdict before/after.

  **Decision point.** Any differing artifact or lit file (including ones that still fit) means stop. Bring the
  report to the user before committing.

- [ ] **Step 5: Commit** (only after a clean step 4, or the user's approval of the report).

  ```bash
  git add lib/Dialect/AIE/Transforms/AIEPathFinder.cpp test/dialect/AIE/pathfinder_packet_group_shared_cell.mlir && \
  git commit -m "pathfinder: a packet flow joins and merges the groups of flows sharing its destination"
  ```

---

### Task 6: Per-group source shim (spec step 1)

**Files:**
- Modify: `include/aie/Dialect/AIE/Transforms/AIEPasses.td` (overlay option)
- Modify: `lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp` (validation ~226-238; source choice
  ~326-333)
- Modify: `tools/aiecc/CommandLineOptions.h`, `tools/aiecc/IRTransforms.h` (~781, ~855-861), `tools/aiecc/aiecc.cpp`
  (~1062-1075, ~2354-2365)
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketDedupMulticast.cpp` (membership loop ~192-205)
- Modify: `lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp` (~118-133, ~268-285, ~310, ~445-484, ~590-606)
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/Makefile`
- Create: `test/dialect/AIE/column_control_overlay_span_src_col.mlir`,
  `test/dialect/AIEX/ctrl_pkt_to_dma_span_src_col.mlir`, `test/dialect/AIEX/ctrl_pkt_to_dma_prefix_per_source.mlir`,
  `test/dialect/AIEX/ctrlpkt_dedup_multicast_foreign_src.mlir`

**Interfaces:**
- Consumes: the tile attrs `ctrl_pkt_mcast_src_col` (`kCtrlPktMcastSrcColAttr`) and `ctrl_pkt_mcast_group`, and the
  control-packet attrs `mcast_pkt_id` and `ctrl_pkt_xcol_prefix` (`kCtrlPktXcolPrefixAttr`).
- Produces:
  - aiecc `--ctrlpkt-span-src-col=<col>` (default -1 = the lowest core column);
  - overlay option `span-src-col`;
  - rung 19 knob `SPAN_SRC_COL`;
  - a span prefix issued from its group's source shim, drained whenever that shim differs from any member's residual
    shim, and delivered one source shim at a time.

- [ ] **Step 1: Write the four tests.**

  `test/dialect/AIEX/ctrl_pkt_to_dma_span_src_col.mlir` (header as `ctrl_pkt_to_dma_mcast_split.mlir`):

  ```mlir
  // RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=false" | FileCheck %s --check-prefix=SERIAL
  // RUN: aie-opt %s -aie-ctrl-packet-to-dma="parallel-shims=true" | FileCheck %s --check-prefix=PARALLEL

  // A span group sourced from column 1 whose representative (the lowest
  // member, (0,2)) sits in column 0: the common prefix (mcast_pkt_id = 28,
  // tagged ctrl_pkt_xcol_prefix) leaves from the SOURCE column's shim, each
  // member's residual from its own column's shim.
  // (0,2): offsets 0x0/0x4 -> 2097152/2097156; (1,2): 1<<25 | 2<<20 -> 35651584.

  // SERIAL-LABEL: aie.runtime_sequence @m
  // SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 0][1, 1, 1, 6]{{.*}}metadata = @ctrlpkt_col1_mm2s_chan0
  // SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 6][1, 1, 1, 3]{{.*}}metadata = @ctrlpkt_col0_mm2s_chan0
  // SERIAL: aiex.npu.dma_memcpy_nd(%{{.*}}[0, 0, 0, 9][1, 1, 1, 3]{{.*}}metadata = @ctrlpkt_col1_mm2s_chan0

  // PARALLEL: aie.bd_chain @[[P:ctrlpkt_bd_chain_[0-9]+]](
  // PARALLEL-NEXT: offset = 0 len = 6
  // PARALLEL: dma_start_bd_chain_for @[[P]](%arg0) : (memref<?xi32>) for  @ctrlpkt_col1_mm2s_chan0
  // PARALLEL-NEXT: aiex.dma_await_task

  aie.device(npu2) {
    %tile_0_0 = aie.tile(0, 0)
    %tile_1_0 = aie.tile(1, 0)
    %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 28 : i32, ctrl_pkt_mcast_src_col = 1 : i32, ctrl_pkt_shim_chan = 0 : i32}
    %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_mcast_group = 28 : i32, ctrl_pkt_mcast_src_col = 1 : i32, ctrl_pkt_shim_chan = 0 : i32}
    aie.runtime_sequence @m() {
      aiex.control_packet {address = 2097152 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 1>, mcast_pkt_id = 28 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 2097156 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 2>, mcast_pkt_id = 28 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 2097152 : ui32, data = array<i32: 3>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 35651584 : ui32, data = array<i32: 4>, opcode = 0 : i32, stream_id = 0 : i32}
    }
    aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
    aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
  } {has_ctrl_pkt_overlay = true}
  ```

  Run the pass once on the current binary and copy the exact printed spellings into the PARALLEL lines: the chain
  name, `offset = 0 len = 6`, and `for  @` with two spaces. The line that must go red on the old code is the
  chain-name match. Today the prefix chain is pushed on `@ctrlpkt_col0_mm2s_chan0`.

  `test/dialect/AIEX/ctrl_pkt_to_dma_prefix_per_source.mlir` (the two-source serialization) uses the same header and
  RUN line as the `PARALLEL` one above:

  ```mlir
  // Two span groups' prefixes from two source shims (group 28 from column 0,
  // group 27 from column 1) in one phase: they are delivered one source at a
  // time -- push and await column 0's prefix, then column 1's -- so two prefix
  // packets never stream concurrently.
  // (0,2): 2097152; (1,2): 35651584.

  // PARALLEL: dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col0_mm2s_chan0
  // PARALLEL-NEXT: aiex.dma_await_task
  // PARALLEL-NEXT: aiex.dma_start_bd_chain_for {{.*}} for  @ctrlpkt_col1_mm2s_chan0
  // PARALLEL-NEXT: aiex.dma_await_task

  aie.device(npu2) {
    %tile_0_0 = aie.tile(0, 0)
    %tile_1_0 = aie.tile(1, 0)
    %tile_0_2 = aie.tile(0, 2) {ctrl_pkt_mcast_group = 28 : i32, ctrl_pkt_mcast_src_col = 0 : i32, ctrl_pkt_shim_chan = 0 : i32}
    %tile_1_2 = aie.tile(1, 2) {ctrl_pkt_mcast_group = 27 : i32, ctrl_pkt_mcast_src_col = 1 : i32, ctrl_pkt_shim_chan = 0 : i32}
    aie.runtime_sequence @m() {
      aiex.control_packet {address = 2097152 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 1>, mcast_pkt_id = 28 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 35651584 : ui32, ctrl_pkt_xcol_prefix, data = array<i32: 2>, mcast_pkt_id = 27 : ui32, opcode = 0 : i32, stream_id = 0 : i32}
    }
    aie.shim_dma_allocation @ctrlpkt_col0_mm2s_chan0 (%tile_0_0, MM2S, 0)
    aie.shim_dma_allocation @ctrlpkt_col1_mm2s_chan0 (%tile_1_0, MM2S, 0)
  } {has_ctrl_pkt_overlay = true}
  ```

  Old code pushes both prefix chains and then awaits both, so the first `-NEXT` fails: red.

  `test/dialect/AIEX/ctrlpkt_dedup_multicast_foreign_src.mlir` (header as `ctrlpkt_dedup_multicast.mlir`):

  ```mlir
  // RUN: aie-opt %s -aie-ctrlpkt-dedup-multicast | FileCheck %s
  // A span group whose members sit in column 1 with its prefix sourced from
  // column 0: prefix and residuals leave from different shims, so the prefix
  // is tagged for its own drained phase although every residual comes from one
  // shim. (col 1 adds 1<<25 = 33554432.)
  //   row2: 35770368(100) 35770384(200) 35909684(1)
  //   row3: 36818944(100) 36818960(200) 36958260(2)
  // CHECK-LABEL: aie.runtime_sequence @m
  // CHECK: address = 35770368 : ui32, ctrl_pkt_xcol_prefix
  // CHECK: address = 35770384 : ui32, ctrl_pkt_xcol_prefix
  aie.device(npu2) {
    %t12 = aie.tile(1, 2) {ctrl_pkt_mcast_group = 5 : i32, ctrl_pkt_mcast_src_col = 0 : i32}
    %t13 = aie.tile(1, 3) {ctrl_pkt_mcast_group = 5 : i32, ctrl_pkt_mcast_src_col = 0 : i32}
    aie.runtime_sequence @m() {
      aiex.control_packet {address = 35770368 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 35770384 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 35909684 : ui32, data = array<i32: 1>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 36818944 : ui32, data = array<i32: 100>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 36818960 : ui32, data = array<i32: 200>, opcode = 0 : i32, stream_id = 0 : i32}
      aiex.control_packet {address = 36958260 : ui32, data = array<i32: 2>, opcode = 0 : i32, stream_id = 0 : i32}
    }
  } {has_ctrl_pkt_overlay = true}
  ```

  `test/dialect/AIE/column_control_overlay_span_src_col.mlir`: copy the RUN pipeline and the two-column,
  one-core-per-column device of an existing `test/dialect/AIE/column_control_overlay_*.mlir` test that already uses
  `multicast=span`. If none exists, use a device with `aie.core` on (0,2) and (1,2), so the overlay forms one
  two-column span group. Add:
  - RUN 1: `span-src-col=1`. CHECK every member tile has `ctrl_pkt_mcast_src_col = 1 : i32`.
  - RUN 2: `not aie-opt ... span-src-col=9 ... 2>&1 | FileCheck --check-prefix=RANGE`, with RANGE `span-src-col 9 is not a column`.
  - RUN 3: `not aie-opt ... multicast=column span-src-col=1 ... 2>&1 | FileCheck --check-prefix=MODE`, with MODE `span-src-col requires multicast=span`.

- [ ] **Step 2: Confirm all four are red.**

  ```bash
  source ../tmp/env.sh && lit -v build/test/dialect/AIEX/ctrl_pkt_to_dma_span_src_col.mlir build/test/dialect/AIEX/ctrl_pkt_to_dma_prefix_per_source.mlir build/test/dialect/AIEX/ctrlpkt_dedup_multicast_foreign_src.mlir build/test/dialect/AIE/column_control_overlay_span_src_col.mlir > $TMPDIR/t6_red.log 2>&1; grep -cE "^FAIL" $TMPDIR/t6_red.log
  ```

  Expected: `4`. Check that `ctrl_pkt_to_dma_span_src_col` fails on the PARALLEL prefix as well as SERIAL: run its
  PARALLEL RUN line alone and see the chain-name mismatch.

- [ ] **Step 3: Add the overlay option and use it.**

  In `AIEPasses.td`, after the `clMulticast` option:

  ```
         Option<"clSpanSrcCol", "span-src-col", "int", /*default=*/"-1",
                "multicast=span: the column whose shim sources the group's "
                "common prefix (default -1: the lowest core column). Must be a "
                "column of the device.">,
  ```

  In `runOnOperation`, directly after the unknown-mode check:

  ```cpp
      if (clSpanSrcCol < -1) {
        module.emitError("aie-generate-column-control-overlay: span-src-col ")
            << clSpanSrcCol << " is not a column of the device";
        return signalPassFailure();
      }
      if (clSpanSrcCol >= 0 && clMulticast != "span") {
        module.emitError("aie-generate-column-control-overlay: span-src-col "
                         "requires multicast=span");
        return signalPassFailure();
      }
  ```

  Replace `spanSrcCol = moduleCoreTiles.begin()->first;` with:

  ```cpp
        spanSrcCol =
            clSpanSrcCol >= 0 ? (int)clSpanSrcCol : moduleCoreTiles.begin()->first;
        if (spanSrcCol >= participating.front().getTargetModel().columns()) {
          module.emitError("aie-generate-column-control-overlay: span-src-col ")
              << spanSrcCol << " is not a column of the device";
          return signalPassFailure();
        }
  ```

- [ ] **Step 4: Thread the aiecc flag.**

  In `CommandLineOptions.h`, after `ctrlpktMulticast`:

  ```cpp
  inline cl::opt<int> ctrlpktSpanSrcCol(
      "ctrlpkt-span-src-col",
      cl::desc("With --ctrlpkt-multicast=span: the column whose shim sources "
               "the group's common prefix (default: the lowest core column)"),
      cl::init(-1));
  ```

  In `IRTransforms.h`:
  - Add the parameter `int ctrlpktSpanSrcCol = -1` after `llvm::StringRef ctrlpktMulticast = "off"` in
    `getInputWithAddressesPipeline`.
  - Change the overlay pipeline format to:

    ```cpp
                "aie-generate-column-control-overlay{{route-shim-to-tile-ctrl="
                "true emit-standalone-overlay={0} multicast={1} span-src-col={2}}",
                loadPdiToCtrlPkt, ctrlpktMulticast, ctrlpktSpanSrcCol)
    ```

  In `aiecc.cpp`:
  - In the `getInputWithAddressesPipeline` lambda (~1062-1075), add the capture
    `spanSrc = ctrlpktSpanSrcCol.getValue()` and pass `spanSrc` as the last argument.
  - Next to the existing `--ctrlpkt-multicast` requirement check (~2360), add:

    ```cpp
      if (ctrlpktSpanSrcCol >= 0 && ctrlpktMulticast != CtrlpktMulticast::Span) {
        llvm::errs() << "aiecc: --ctrlpkt-span-src-col requires "
                        "--ctrlpkt-multicast=span\n";
        return 1;
      }
    ```

    Match the surrounding error-return convention if it differs from `return 1`.

- [ ] **Step 5: Change the dedup and the lowering.**

  In `AIECtrlPacketDedupMulticast.cpp`, after `issueCols[{src, (uint32_t)a.getInt()}].insert(issue);`:

  ```cpp
          // A span prefix leaves from the source column's shim, so that shim is
          // one of the group's issuers: a group whose residuals all come from
          // one other shim still has its prefix drained first.
          if (tile->hasAttr(AIE::kCtrlPktMcastSrcColAttr))
            issueCols[{src, (uint32_t)a.getInt()}].insert(src);
  ```

  In `AIECtrlPacketToDma.cpp`, directly after the `srcCol` lambda:

  ```cpp
      // multicast=span: a group's common packets (mcast_pkt_id) leave from the
      // group's source column, which need not be the representative's column.
      std::map<TileID, int> mcastSrcColOf;
      for (auto tileOp : device.getOps<AIE::TileOp>())
        if (auto a = tileOp->getAttrOfType<IntegerAttr>(kCtrlPktMcastSrcColAttr))
          mcastSrcColOf[{tileOp.colIndex(), tileOp.rowIndex()}] = (int)a.getInt();
      auto issueCol = [&](int col, int row, int mcastId) {
        if (mcastId >= 0)
          if (auto it = mcastSrcColOf.find({col, row}); it != mcastSrcColOf.end())
            return it->second;
        return srcCol(col, row);
      };
  ```

  - **Serial:** replace `resolveShimAlloc(srcCol(col, row))` with `resolveShimAlloc(issueCol(col, row, mcastId))`,
    and `int col = srcCol(batchIt->tileId.col, batchIt->tileId.row);` with
    `int col = issueCol(batchIt->tileId.col, batchIt->tileId.row, batchIt->mcastId);`.
  - **`buildGroups`:** move the `mcastId` block (the `mcast_pkt_id` read) above `int src = srcCol(col, row);`, then
    make that line `int src = issueCol(col, row, mcastId);`.
  - **Merge condition:** in the condition that extends `cur.back()`, add `cur.back().srcCol == src &&`.

  In `emitPhase`, replace the prefix/rest split with:

  ```cpp
          // Prefixes from different source shims are delivered one source at a
          // time: a switch arbiter holds its grant until the end of a packet, so
          // two prefix packets streaming at once that share arbiters at two
          // switchboxes can each hold one and wait for the other.
          std::map<int, std::vector<TileGroup>> prefixBySrc;
          std::vector<TileGroup> rest;
          for (auto &g : groups)
            if (g.xcolPrefix)
              prefixBySrc[g.srcCol].push_back(g);
            else
              rest.push_back(g);
          for (auto &entry : prefixBySrc)
            emitOne(entry.second);
          emitOne(rest);
  ```

- [ ] **Step 6: Rebuild; all four tests go green.**

  ```bash
  source ../tmp/env.sh && ninja -C build install > $TMPDIR/build.log 2>&1 && lit -v build/test/dialect/AIEX/ctrl_pkt_to_dma_span_src_col.mlir build/test/dialect/AIEX/ctrl_pkt_to_dma_prefix_per_source.mlir build/test/dialect/AIEX/ctrlpkt_dedup_multicast_foreign_src.mlir build/test/dialect/AIE/column_control_overlay_span_src_col.mlir > $TMPDIR/t6.log 2>&1; grep -cE "^PASS" $TMPDIR/t6.log
  ```

  Expected: `4`.

- [ ] **Step 7: Check byte-identity for every existing mode, including the Review Focus arm.** Use the
  byte-identity procedure on:
  - the Task 2 fixtures;
  - the rung 17 matrix;
  - rung 15, 16 and 18 defaults;
  - rung 19 `CTRL_MCAST=array COLS=2 FANOUT=2` and `CTRL_MCAST=xroute COLS=2 FANOUT=2`.

  Expected: no differences. The default source is the lowest core column, which is the representative's column,
  and the other modes carry no `ctrl_pkt_mcast_src_col`. Also run the lit comparison of Task 4 step 6; expect no new
  failures.

- [ ] **Step 8: Add the rung 19 knob and run the end-to-end falsifier offline.**

  In rung 19's Makefile, directly after the `overlay_sel :=` definition (it sits after the include, so the flag is
  not reset by `common.mk`), add:

  ```make
  # multicast=span: the column whose shim sources the prefix (-1 = lowest core
  # column). It changes only aiecc flags, not gen.py's, so give each value its
  # own BUILDDIR.
  SPAN_SRC_COL ?= -1
  ifneq ($(SPAN_SRC_COL),-1)
  overlay_sel += --ctrlpkt-span-src-col=$(SPAN_SRC_COL)
  endif
  ```

  Then:

  ```bash
  source ../tmp/env.sh && cd programming_examples/reconfiguration/19-ctrl-multicast-bench && \
  for ps in 1 0; do \
    make V=1 BUILDDIR=build_t6_src1_ps$ps NUM=2 COLS=2 FANOUT=2 CTRL_MCAST=span SPAN_SRC_COL=1 PARALLEL_SHIMS=$ps all > $TMPDIR/t6_b$ps.log 2>&1; echo "ps$ps build rc=$?"; \
    grep -c "ctrlpkt-span-src-col=1" $TMPDIR/t6_b$ps.log; \
    python3 tools/deliver.py build_t6_src1_ps$ps/*.prj > $TMPDIR/t6_d$ps.log 2>&1; echo "deliver rc=$?"; \
    python3 tools/wormhole.py build_t6_src1_ps$ps/*.prj > $TMPDIR/t6_w$ps.log 2>&1; echo "wormhole rc=$?"; done
  ```

  Expected:
  - build rc=0, and the flag appears in the aiecc command line (count ≥ 1; `V=1` shows the command);
  - `deliver` rc=0;
  - record the `wormhole` verdict.

  **Positive control:** check out the pre-step-5 `AIECtrlPacketToDma.cpp` and `AIECtrlPacketDedupMulticast.cpp`,
  keeping steps 3-4. Rebuild, rebuild `build_t6_src1_ps1`, and run `deliver.py`. It must be red (members missing
  prefix writes, an UNMATCHED at the column-0 shim, or an ORDER hazard). Restore the step-5 code and rebuild. If it
  stays green, the falsifier cannot see a mis-sourced prefix: stop and report.

- [ ] **Step 9: Commit.**

  ```bash
  git add include/aie/Dialect/AIE/Transforms/AIEPasses.td lib/Dialect/AIE/Transforms/AIEGenerateColumnControlOverlay.cpp tools/aiecc/CommandLineOptions.h tools/aiecc/IRTransforms.h tools/aiecc/aiecc.cpp lib/Dialect/AIEX/Transforms/AIECtrlPacketDedupMulticast.cpp lib/Dialect/AIEX/Transforms/AIECtrlPacketToDma.cpp test/dialect/AIE/column_control_overlay_span_src_col.mlir test/dialect/AIEX/ctrl_pkt_to_dma_span_src_col.mlir test/dialect/AIEX/ctrl_pkt_to_dma_prefix_per_source.mlir test/dialect/AIEX/ctrlpkt_dedup_multicast_foreign_src.mlir programming_examples/reconfiguration/19-ctrl-multicast-bench/Makefile && \
  git commit -m "reconfig: span source shim is a parameter; the prefix is issued, drained and serialized per source shim"
  ```

---

### Task 7: Record the Phase A results

**Files:**
- Modify: `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`, adding:
  - the tools section (what each tool proves, and the planted defects each is shown red on);
  - `SPAN_SRC_COL`;
  - the Task 3 step 4 verdicts with their classification;
  - the Task 6 step 8 results;
  - Task 5's outcome (landed, or deferred at its gate).
- Modify: `programming_examples/reconfiguration/README.md` (one line pointing at the spec and plan).
- Vault (branch worktree): a `## Progress` entry for Phase A results in `3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md`,
  plus the hub Latest callout.

- [ ] **Step 1: Write the README sections.** Grep the diff for history words ("now", "previously", "we changed",
  "used to") and rewrite them to describe the current state.
- [ ] **Step 2: Write the vault Progress entry.**
  - It is code-free and links to the README figures.
  - It says what Phase A proved, and what it did not: nothing ran on device, and F1 with two groups on C=8 is in
    Phase B.
  - It records the open decisions of spec §8 and the open net-selection item of spec §7.
  - It names Task 5's outcome: landed, or deferred at its gate, and why.
- [ ] **Step 3: Commit both repos, then land the vault.**

  ```bash
  source ../tmp/env.sh && cd ../obsidian && git add 3-lab/ctrl-pkt 1-maps/ctrl-pkt && \
  git commit -m "ctrl-pkt: xcol multicast Phase A results -- instruments, router correctness, per-group source shim" && h=$(git rev-parse --short HEAD) && \
  cd ../mlir-aie && git add programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md programming_examples/reconfiguration/README.md && \
  git commit -m "reconfig: rung 19 README -- Phase A tools, verdicts and source-shim results (obsidian $h)" && \
  cd ../obsidian && git merge main && vault-land obsidian ctrl-pkt-reconf-bcast-0
  ```

---

## Out of scope for Phase A (the Phase B plan)

Each is gated on this plan's instruments.
- **Spec steps 2-8:**
  - the class split (F2a', F2b);
  - spares (F3);
  - group search (F4s);
  - ids (F5);
  - the second DMA channel (F6);
  - first-match rules;
  - headers.
- **Unclaimed payload savings** (spec §3): teardown dedup, multi-round dedup for heterogeneous groups, and
  order-insensitive dedup where it is safe.
- **Selecting each group's multicast net** (spec §7). This is an open design item with no plan yet.
- **F1 with two groups on whole_array C=8.** This needs a multi-group interface.
- **A precise ordered wait-for deadlock check.** It is needed only if the conservative one blocks a needed schedule.
- **Every device run.** These go on the serial per-batch path first, with `xrt-smi validate` to a file before and
  after.
