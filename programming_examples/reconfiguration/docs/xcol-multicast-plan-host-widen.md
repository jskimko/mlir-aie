# Rung 17 host at 4 and 8 columns: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** rung 17's host drives the whole-array matmul at `COLS=4` and `COLS=8`, and every existing 4- and 8-column
arm is run on device, so the Phase A router fixes are device-verified on every build they changed and Phase B has a
device vehicle at eight columns.

**Architecture:** the host's only column-dependent quantity is `N` (gen.py: `N = max(64, nn * cols)`, `nn = 16`; `M =
K = 64` fixed; A, B and C are flat row-major buffers at every width, argument order A, B, C). The host takes the
column count from the shared harness's existing `--cols` option, derives `N` from it, and refuses to run when that
disagrees with the build it is in (the build dir's `.genflags`). The Makefile passes `--cols $(COLS)` and stops
refusing `make run` at `COLS=4|8`. Everything else is builds, offline gates and device runs.

**Tech Stack:** C++17 host on XRT (`common/harness.h`), GNU make, aiecc, rung 19 `tools/` (`deliver.py`,
`wormhole.py`, `reach.py`), `xrt-smi`.

**Spec:** `programming_examples/reconfiguration/docs/xcol-multicast-spec.md` (§5 constraints, in particular "No
regressions", "Device safety" and "Done means a device PASS").

## Global Constraints

- Done means a device PASS: an arm is done only when it has passed on device; offline gates decide only whether it
  may run (spec §5).
- No regressions (spec §5): an arm whose build changes reports every diff with its cause.
- Device safety (spec §5): serial per-batch path first; a shim-parallel schedule runs only where `wormhole.py` is
  SAFE with data included; never a deliberate cycle on device.
- `xrt-smi validate` to a file before and after every device task; read it and confirm all three tests PASS.
- Never pipe `xrt-smi`, a `test.exe` or `make run` into anything; redirect to a file and read the file (a
  PreToolUse hook refuses `xrt-smi` with a pipe or `timeout`).
- One arm at a time; read each result before the next. Stop at the first failure or hang: there is no
  `xrt-smi reset`, a wedge means a reboot.
- **No build step runs on the way to the device.** Every device run is: a real `make ... all` for that arm, a check
  that its log has no `==>` line (nothing rebuilt), then `test.exe` started directly in the build dir. Never `make
  run`: a mistyped flag changes `.genflags` or the aiecc flags, and `make run` would then build and run an ungated
  ELF in one command. `make -q` / `make -n` cannot serve as the check: the phony `force-genflags` prerequisite
  makes them always report work.
- Every `$(MAKEFILE_LIST)` edit rebuilds every arm's design, kernel, ELF and host (`common/common.mk:122,126`,
  `17-whole-array-matmul/Makefile:105`). Back up an arm's artifacts before such an edit.
- A build run on device must postdate the installed `install/bin/aie-opt` and `aiecc` (make does not track them).
- All scratch output under the workspace `tmp/` (`$TMPDIR`), never bare `/tmp`.
- Commits: subject line only, no trailers (enforced by the `commit-msg` hook). The what and why go in the READMEs.
- Environment: `source <workspace>/tmp/env.sh` in every shell before any toolchain or device command.

## Review Focus

- A host whose `N` is SMALLER than the build's: the design would DMA past the host's B and C buffers. The host
  must refuse before opening the device. Pinned by Task 1 Step 4 (a `--cols 2` host in an eight-column build dir
  refuses).
- A host whose `N` is LARGER than the build's silently passing: the oracle must go red. Pinned by Task 2 Step 8
  (a two-column ELF under an eight-column host reports mismatches).
- `--cols` absent (the harness default is 1): the host must refuse before touching the device. Pinned by Task 1
  Step 4.
- A rebuild on the way to the device running an ungated ELF. Pinned by the "no build step" constraint and each
  device step's pre-run `make all` with no `==>` line.
- An 8-column build that the device cannot host in one hardware context (never run wider than five columns here)
  reading as a delivery failure. Pinned by Task 5 Step 2 (context-creation errors are stop-and-report).

---

### Task 1: host takes the column count and checks it against its build; `make run` allowed at 4 and 8 columns

**Files:**
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/test.cpp` (header comment, the `namespace {}`
  block, top of `main`, the report header)
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/Makefile` (`run_args`, the `COLS != 2` guard
  and its comment, the file header comment)
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/gen.py` (the `--cols` help text only)

**Interfaces:**
- Consumes: `Config::cols` from `common/harness.h` (parsed from `--cols`, default 1, clamped to >= 1); the build
  dir's `.genflags`, written by the Makefile's `$(BUILDDIR)/.genflags` rule: empty at `COLS=2`, ` --cols <C>`
  otherwise.
- Produces: `test.exe ... --cols {2,4,8}`, run from its build dir, refusing (exit 2, before any XRT call) a value
  outside {2, 4, 8} or one that disagrees with `./.genflags`; `make run COLS={2,4,8}` passes `--cols $(COLS)`.

- [ ] **Step 1: Back up every two-column arm's device-run artifacts** (the Makefile edit in Step 5 rebuilds them
all). For each dir in `build_ser_{off,column,span}`, `build_c2_{off,column,span}`,
`build_blind_{off,column,span}_ps0`, `build_blind_{off,column,span}_ps1`:

```bash
B=$TMPDIR/hw_c2_baseline; mkdir -p $B
cp -a <dir> $B/
```

Expected: 12 full copies (about 13 MB each), with the `.prj` intact, so Task 2 can compare both the shipped
artifacts and the expanded control streams (`ctrlpkt_expanded_seq_*.mlir`) against them.

- [ ] **Step 2: Change the host.** In `test.cpp`, replace the constants block

```cpp
namespace {
constexpr int M = 64, K = 64, N = 64;
using A_T = int16_t;
using C_T = int32_t;
} // namespace
```

with

```cpp
namespace {
// gen.py's pinned shape: M = K = 64 and micro-tile n = 16 at every width;
// N = max(64, n * cols) so that N % (n * cols) == 0.
constexpr int M = 64, K = 64, kMicroN = 16;
using A_T = int16_t;
using C_T = int32_t;

// The column count this build dir was generated for: the Makefile's
// .genflags holds gen.py's extra flags, empty at COLS=2 and " --cols C"
// otherwise. -1 if the file is missing or unreadable.
int build_cols() {
  std::ifstream f(".genflags");
  if (!f)
    return -1;
  std::string tok;
  int cols = 2;
  while (f >> tok)
    if (tok == "--cols" && f >> tok)
      cols = std::atoi(tok.c_str());
  return cols;
}
} // namespace
```

and make the first lines of `main`

```cpp
int main(int argc, char **argv) {
  Config cfg = parse_args(argc, argv);
  if (cfg.cols != 2 && cfg.cols != 4 && cfg.cols != 8) {
    fprintf(stderr, "error: --cols must be 2, 4 or 8 (got %d)\n", cfg.cols);
    return 2;
  }
  // A host N smaller than the build's would let the design DMA past B and C.
  const int built = build_cols();
  if (built != cfg.cols) {
    fprintf(stderr,
            "error: --cols %d does not match this build dir's COLS (%d from "
            "./.genflags; -1 = missing); run test.exe from its build dir\n",
            cfg.cols, built);
    return 2;
  }
  // .genflags is rewritten at the start of a make, before gen.py and aiecc:
  // an interrupted rebuild can leave an older, wider ELF behind it.
  const std::string elf =
      "overlay_" + std::to_string(cfg.num) + cfg.tag + ".elf";
  struct stat gs, es;
  if (stat(".genflags", &gs) != 0 || stat(elf.c_str(), &es) != 0 ||
      std::make_pair(gs.st_mtim.tv_sec, gs.st_mtim.tv_nsec) >
          std::make_pair(es.st_mtim.tv_sec, es.st_mtim.tv_nsec)) {
    fprintf(stderr,
            "error: %s is missing or older than ./.genflags; rebuild this "
            "arm (make all) before running it\n",
            elf.c_str());
    return 2;
  }
  const int N = std::max(64, kMicroN * cfg.cols);
  const int Ncfg = cfg.num, timeout_ms = cfg.timeout_ms;
```

Add `#include <algorithm>`, `#include <cstdio>`, `#include <cstdlib>`, `#include <fstream>`, `#include <utility>` and
`#include <sys/stat.h>` (harness.h already pulls in some of these; include what the file uses). In `rpt.header`,
after the `"x" + std::to_string(N)` term, add `+ ", " + std::to_string(cfg.cols) + " columns"`. Rewrite the header
comment's `Dims` paragraph to the current state: `M = K = 64`, `N = max(64, 16 * cols)` (64 at 2 and 4 columns, 128
at 8), micro-tile `m=8, k=4, n=16`, i16 in, i32 out; `--cols` is required (2, 4 or 8) and must match the build dir's
`COLS`, read from `./.genflags`, so `test.exe` runs from its build dir. Add `--cols C` to the usage lines.

- [ ] **Step 3: Build the new host in a scratch copy, not in a device-run dir.** Compile it by hand with the
Makefile's own host command so no build dir is touched:

```bash
cd programming_examples/reconfiguration/17-whole-array-matmul
make -n BUILDDIR=build_c2_off all 2>/dev/null | grep -- '-o build_c2_off/test.exe' > $TMPDIR/hw_t1_hostcmd.txt
cat $TMPDIR/hw_t1_hostcmd.txt
```

Take that `clang -o build_c2_off/test.exe test.cpp ...` line, change only the output to `$TMPDIR/hw_t1/test.exe`,
and run it (`mkdir -p $TMPDIR/hw_t1` first). Expected: rc 0.

- [ ] **Step 4: Verify every refusal offline** (each must exit 2 before any XRT output).

```bash
cd $TMPDIR/hw_t1
printf '\n' > .genflags                      # a COLS=2 build dir
./test.exe 1 --tag _ctrlpkt > nocols.log 2>&1; echo "nocols rc=$?"
./test.exe 1 --tag _ctrlpkt --cols 3 > c3.log 2>&1; echo "c3 rc=$?"
./test.exe 1 --tag _ctrlpkt --cols 8 > c8on2.log 2>&1; echo "c8on2 rc=$?"
printf ' --cols 8\n' > .genflags             # an eight-column build dir
./test.exe 1 --tag _ctrlpkt --cols 2 > c2on8.log 2>&1; echo "c2on8 rc=$?"
rm .genflags
./test.exe 1 --tag _ctrlpkt --cols 2 > nofile.log 2>&1; echo "nofile rc=$?"
printf '\n' > .genflags                      # matching width, no ELF
./test.exe 1 --tag _ctrlpkt --cols 2 > noelf.log 2>&1; echo "noelf rc=$?"
touch overlay_1_ctrlpkt.elf; sleep 1; touch .genflags   # ELF older than .genflags
./test.exe 1 --tag _ctrlpkt --cols 2 > stale.log 2>&1; echo "stale rc=$?"
rm overlay_1_ctrlpkt.elf
cat *.log
```

Do not run a case in which every check passes (a matching `.genflags` and an ELF newer than it): that one opens the
device.

Expected: all five rc 2, each log a single `error:` line: `--cols must be 2, 4 or 8 (got 1)`, `(got 3)`, then
`--cols 8 does not match this build dir's COLS (2 ...)`, `--cols 2 does not match ... (8 ...)`, `--cols 2 does not
match ... (-1 ...)`, then `overlay_1_ctrlpkt.elf is missing or older than ./.genflags` twice. No other output (the
device was not opened).

- [ ] **Step 5: Change the Makefile.** Append `--cols $(COLS)` to `run_args`:

```make
run_args    := $(NUM) --tag "$(tag)$(ser_tag)" --cols $(COLS) --warmup $(WARMUP) --iters $(ITERS) --timeout $(TIMEOUT)
```

Narrow the guard to the two gates defined at two columns, and fix its comment:

```make
# wall / wall-auto are the two-column shim-MM2S gates; they are defined at COLS=2.
ifneq ($(COLS),2)
ifneq ($(filter wall wall-auto,$(MAKECMDGOALS)),)
$(error 17-whole-array-matmul: wall and wall-auto are defined at COLS=2 (got COLS=$(COLS)))
endif
endif
```

In the file header comment, replace "COLS=2 is the device-verified fixture; COLS=4|8 are offline congested vehicles"
with "COLS=2, 4 and 8 all run on device (the host takes --cols and checks it against .genflags)". Also rewrite the COLS
block's comment (`Makefile:29-31`, "The host (test.cpp) is sized for COLS=2, so those builds are offline-only") to say
the host takes `--cols`. In `gen.py`, change the `--cols` help to `"whole_array n_aie_cols (2, 4 or 8; the host
takes the same value as --cols)"` and the header comment's "default 2, the device-verified fixture" (`gen.py:23-24`)
to "default 2; 2, 4 and 8 all run on device".

- [ ] **Step 6: Verify the Makefile offline** (dry runs only; no build dir is modified).

```bash
make -n BUILDDIR=build_c2_off run 2>/dev/null | grep 'test.exe 1'                        # contains --cols 2
make -n BUILDDIR=build_c8_off COLS=8 CTRL_MCAST=off run 2>/dev/null | grep 'test.exe 1'   # contains --cols 8, no $(error)
make -n BUILDDIR=build_c8_off COLS=8 wall > $TMPDIR/hw_t1_wall.log 2>&1; echo rc=$?; cat $TMPDIR/hw_t1_wall.log
```

Expected: the first two print the `test.exe` command with `--cols 2` / `--cols 8`; the third fails with
`wall and wall-auto are defined at COLS=2 (got COLS=8)`.

- [ ] **Step 7: Commit.**

```bash
git add programming_examples/reconfiguration/17-whole-array-matmul/{test.cpp,Makefile,gen.py}
git commit -m "reconfig: rung 17 host takes --cols, derives N and checks it against the build; make run allowed at COLS=4|8"
```

### Task 2: the two-column arms rebuilt, compared, gated and re-run; the oracle goes red on a width mismatch

Task 1's Makefile edit rebuilds every two-column arm in full, so each is compared with its baseline, gated and
re-run on device.

**Files:**
- Create: `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/artifact_diff.py` (Step 2)
- Otherwise builds, verdicts and device runs; results recorded in Task 6.

**Interfaces:**
- Consumes: Task 1's host and Makefile; Task 1 Step 1's baselines in `$TMPDIR/hw_c2_baseline/<dir>/`.
- Produces: per arm, a line in `$TMPDIR/hw_t2_table.txt`:
  `<dir> identical|changed(<cause>) deliver=<v> wormhole=<v> reach=<v> device=<result>/<timeouts>`; the red-control
  log `$TMPDIR/hw_t2_red.log`.

The 12 arms and their flags:

| dir | flags |
|---|---|
| `build_ser_<m>` (m = off, column, span) | `COLS=2 CTRL_MCAST=<m> PARALLEL_SHIMS=0` |
| `build_c2_<m>` | `COLS=2 CTRL_MCAST=<m>` |
| `build_blind_<m>_ps0` | `COLS=2 CTRL_MCAST=<m> PIN=blind PARALLEL_SHIMS=0` |
| `build_blind_<m>_ps1` | `COLS=2 CTRL_MCAST=<m> PIN=blind PARALLEL_SHIMS=1` |

- [ ] **Step 1: Rebuild each arm** (the full rebuild is expected):

```bash
make BUILDDIR=<dir> <flags> all > $TMPDIR/hw_t2_b_<dir>.log 2>&1; echo "<dir> rc=$?"
```

Expected: rc 0 for all 12.

- [ ] **Step 2: Add the masked artifact comparison as a tool, and prove it can go red.** Create
`programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/artifact_diff.py`:

```python
#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Build identity of two build dirs of one arm, up to the measured build noise:
# every .bin in the overlay .prj must match byte for byte, and the overlay ELF
# may differ only in PDI header bytes 152-155 and 204-207 of each .pdi.*
# section and in the .note.xrt.UID descriptor (bytes 16-31 of the note), which
# also differ between two builds from the same binary. test.exe is not compared.
#   python3 artifact_diff.py <old build dir> <new build dir>
# ELF and .bin names are compared in both directions (a file present on one
# side only is a difference, as is a new .prj with no .bin at all).
# Prints "identical" or one line per difference; exit 0 identical, 1 otherwise.
import glob
import os
import struct
import sys


def sections(b):
    shoff = struct.unpack_from("<I", b, 0x20)[0]
    es, n, si = struct.unpack_from("<HHH", b, 0x2E)
    hdrs = [struct.unpack_from("<IIIIII", b, shoff + i * es) for i in range(n)]
    so = hdrs[si][4]
    name = lambda x: b[so + x : b.index(b"\0", so + x)].decode()
    # (name, file offset, size); SHT_NOBITS (8) has no file bytes
    return [(name(h[0]), h[4], h[5]) for h in hdrs if h[1] != 8]


def noise(sec, rel):
    if sec.startswith(".pdi."):
        return 152 <= rel <= 155 or 204 <= rel <= 207
    return sec == ".note.xrt.UID" and 16 <= rel < 32


def read(path):
    with open(path, "rb") as f:
        return f.read()


def elf_diffs(a, b):
    if len(a) != len(b):
        return [f"elf size {len(a)} -> {len(b)}"]
    secs = sections(b)
    out = []
    for o in (i for i in range(len(a)) if a[i] != b[i]):
        hit = [(s, o - off) for s, off, sz in secs if off <= o < off + sz]
        sec, rel = hit[0] if hit else ("<none>", o)
        if not noise(sec, rel):
            out.append(f"elf {sec}+{rel}")
    return out


def names(d, pattern):
    return {os.path.basename(p) for p in glob.glob(os.path.join(d, pattern))}


def main():
    old, new = sys.argv[1], sys.argv[2]
    diffs = []
    eo, en = names(old, "*.elf"), names(new, "*.elf")
    diffs += [f"elf only in old: {e}" for e in sorted(eo - en)]
    diffs += [f"elf only in new: {e}" for e in sorted(en - eo)]
    if not en:
        diffs.append("no .elf in new dir")
    for e in sorted(eo & en):
        diffs += elf_diffs(read(os.path.join(old, e)), read(os.path.join(new, e)))
        prj = e[:-4] + ".prj"
        po, pn = os.path.join(old, prj), os.path.join(new, prj)
        bo, bn = names(po, "*.bin"), names(pn, "*.bin")
        if not bn:
            diffs.append(f"no .bin in {pn}")
        diffs += [f"bin only in old: {b}" for b in sorted(bo - bn)]
        diffs += [f"bin only in new: {b}" for b in sorted(bn - bo)]
        for b in sorted(bo & bn):
            if read(os.path.join(po, b)) != read(os.path.join(pn, b)):
                diffs.append(f"bin {b}")
    print("\n".join(diffs) if diffs else "identical")
    sys.exit(1 if diffs else 0)


if __name__ == "__main__":
    main()
```

Prove it: (a) a dir against itself prints `identical`, exit 0; (b) a copy with one byte flipped inside the ELF's
`.ctrltext.1` section (offset from `readelf -S`) prints `elf .ctrltext.1+<n>`, exit 1; (c) a copy with PDI header
byte 152 of `.pdi.1` flipped prints `identical`; (d) a copy with one `.bin` byte flipped prints `bin <name>`, exit 1; (e) a copy with one `.bin` deleted prints
`bin only in old: <name>`, exit 1; (f) a copy whose `.prj` holds no `.bin` prints `no .bin in ...`, exit 1.
Commit: `git commit -m "reconfig: rung 19 tools -- artifact_diff.py, build identity up to the measured noise"`.

- [ ] **Step 3: Compare each arm with its baseline** with `python3 $T/artifact_diff.py $B/<dir> <dir>` (`T` as in
Step 4). Record `identical` or `changed` per arm; for `changed`, a cause line naming the tiles and registers that
differ in the expanded control stream (`<prj>/ctrlpkt_expanded_seq_*.mlir`), as in the rung 19 README's 5x1 note.

- [ ] **Step 4: Gate each arm.** With `T=../19-ctrl-multicast-bench/tools` and `PRJ=$(ls -d <dir>/*.prj)`:

```bash
python3 $T/deliver.py $PRJ > $TMPDIR/hw_t2_<dir>.dl 2>&1
python3 $T/wormhole.py $PRJ > $TMPDIR/hw_t2_<dir>.wh 2>&1
python3 $T/reach.py $PRJ > $TMPDIR/hw_t2_<dir>.rc 2>&1
```

(`deliver.py <prj>` walks the overlay and the design device.) Expected: `PASS (0 problems)`, `SAFE (0 findings)`,
`PASS (170|176|173 flows, 0 mismatched)` for off / column / span. An arm not green on all three does not go on
device; stop and report.

- [ ] **Step 5: `xrt-smi validate` to a file; confirm gemm, latency and throughput PASS.**

```bash
xrt-smi validate > $TMPDIR/hw_t2_validate_pre.log 2>&1; echo rc=$?
```

- [ ] **Step 6: Run the six serial arms, one at a time**, in the order `build_ser_off`, `build_ser_column`,
`build_ser_span`, `build_blind_off_ps0`, `build_blind_column_ps0`, `build_blind_span_ps0`. For each:

```bash
make BUILDDIR=<dir> <flags> all > $TMPDIR/hw_t2_pre_<dir>.log 2>&1; grep -c '==>' $TMPDIR/hw_t2_pre_<dir>.log   # expect 0
(cd <dir> && ./test.exe 1 --tag _ctrlpkt_ser --cols 2 --warmup 1 --iters 6 --timeout 60000 > $TMPDIR/hw_t2_run_<dir>.log 2>&1; echo rc=$?)
grep -E 'summary|latency per|result=|PASS!|FAIL' $TMPDIR/hw_t2_run_<dir>.log
```

Expected each: 0 `==>` lines, rc 0, `0 timeouts`, `result=PASS`. A nonzero `==>` count: do not run; the arm rebuilt,
go back to Steps 3-4 for it.

- [ ] **Step 7: Run the six shim-parallel arms, one at a time**: `build_c2_off`, `build_c2_column`, `build_c2_span`,
`build_blind_{off,column,span}_ps1`, the same way with `--tag _ctrlpkt`. Expected the same.

- [ ] **Step 8: The red control.** A two-column ELF under an eight-column host. The host's buffers are twice what
the design uses, so every DMA stays inside them and the dispatch completes. The host checks row stride 128 against
a result written at stride 64, and the upper half of C, which the design never writes, stays 0 while every expected
value there is nonzero. So it must report mismatches. The host's width check would refuse this in the real build
dir, so run it from a scratch dir whose `.genflags` names eight columns:

```bash
R=$TMPDIR/hw_t2_redrun; mkdir -p $R
printf ' --cols 8\n' > $R/.genflags && cp build_c2_off/overlay_1_ctrlpkt.elf build_c2_off/test.exe $R/   # .genflags first: the host refuses an ELF older than it
(cd $R && ./test.exe 1 --tag _ctrlpkt --cols 8 --warmup 1 --iters 6 --timeout 60000 > $TMPDIR/hw_t2_red.log 2>&1; echo rc=$?)
grep -E 'summary|timeouts|result=|FAIL' $TMPDIR/hw_t2_red.log
```

Expected: `FAIL! <n> mismatch(es)` and `result=FAIL`, with `0 timeouts`. A timeout means the control proved nothing
about the oracle: stop and report it.

- [ ] **Step 9: `xrt-smi validate` to a file again; confirm all three PASS.**

- [ ] **Step 10: Write `$TMPDIR/hw_t2_table.txt`**, one line per arm in the Interfaces format, from the Step 3
comparison, the Step 4 gate files (last line of each) and the Step 6-7 run logs (`timeouts` and `result=`), plus a
final line `red-control <result>/<timeouts>` from Step 8. Task 6 reads this file.

```bash
xrt-smi validate > $TMPDIR/hw_t2_validate_post.log 2>&1; echo rc=$?
```

### Task 3: build every four- and eight-column arm on the current toolchain and gate it offline

**Files:** none modified (builds and offline verdicts; results recorded in Task 6).

**Interfaces:**
- Consumes: Task 1's Makefile.
- Produces: build dirs `build_w_c<C>_<name>_ps<S>` and a verdict table `$TMPDIR/hw_t3_gate.txt`, one line per arm:
  `<dir> build=<rc> deliver=<v> wormhole=<v> reach=<v> vs_old=identical|changed(<cause>)|none`.

The arms, each on both schedules `S` in 0, 1:

| C | name | flags | expectation |
|---|---|---|---|
| 4 | off | `CTRL_MCAST=off` | builds |
| 4 | column | `CTRL_MCAST=column` | builds |
| 4 | span | `CTRL_MCAST=span` | recorded to fail at build with `(4 + 1)` (Phase B step 2), on builds older than the current toolchain; re-measured here |
| 4 | spanblind | `CTRL_MCAST=span PIN=blind` | builds |
| 8 | off | `CTRL_MCAST=off` | builds |
| 8 | column | `CTRL_MCAST=column` | builds |
| 8 | span | `CTRL_MCAST=span` | builds |

- [ ] **Step 1: Confirm the toolchain is current.** `ls -l ../../../install/bin/aie-opt ../../../install/bin/aiecc` (from the rung dir); the build dirs
below are all new, so every build postdates them.

- [ ] **Step 2: Build the 14 arms.**

```bash
make BUILDDIR=build_w_c<C>_<name>_ps<S> COLS=<C> <flags> PARALLEL_SHIMS=<S> all \
  > $TMPDIR/hw_t3_b_<dir>.log 2>&1; echo "<dir> rc=$?"
```

A build that fails is a result, not an arm: record its last diagnostic line (`grep -E 'error|exceed' <log> | tail -1`)
and drop it from Tasks 4 and 5. If `c4 span` (adapt) now builds, it is a gated arm like the others; record that the
`(4 + 1)` failure no longer reproduces.

- [ ] **Step 3: Gate each arm that built.** With `T=../19-ctrl-multicast-bench/tools` and `PRJ=$(ls -d <dir>/*.prj)`:

```bash
python3 $T/deliver.py $PRJ > $TMPDIR/hw_t3_<dir>.dl 2>&1
python3 $T/wormhole.py $PRJ > $TMPDIR/hw_t3_<dir>.wh 2>&1
python3 $T/reach.py $PRJ > $TMPDIR/hw_t3_<dir>.rc 2>&1
```

Expected: `PASS (0 problems)`, `SAFE (0 findings)`, `PASS (<n> flows, 0 mismatched)`. An arm not green on all
three does not go on device; record why. A serial arm that is green but whose shim-parallel sibling is not SAFE
still runs (serial only).

- [ ] **Step 4: Compare with the older builds where one exists** (`build_c4_off`, `build_c4_column`,
`build_c4_spanblind`, `build_c8_{off,column,span}`, shim-parallel only), with `artifact_diff.py` as in Task 2 Step 3. Record `identical`,
`changed(<cause>)` or `none`.

- [ ] **Step 5: Write `$TMPDIR/hw_t3_gate.txt`**, one line per arm in the Interfaces format, from the Step 2 build
logs, the Step 3 gate files (last line of each) and the Step 4 comparison. Tasks 4 and 5 run only the arms this
table marks green; Task 6 reads it.

### Task 4: four-column arms on device

**Files:** none modified.

**Interfaces:**
- Consumes: Task 3's gate table (serial: green on all three; shim-parallel: green on all three, including SAFE).
- Produces: `$TMPDIR/hw_t4_run_<dir>.log` per arm.

- [ ] **Step 1: `xrt-smi validate` to `$TMPDIR/hw_t4_validate_pre.log`; confirm all three PASS.**
- [ ] **Step 2: Serial arms, one at a time**, in the order off, column, spanblind (and span if it built):

```bash
make BUILDDIR=<dir> COLS=4 <flags> PARALLEL_SHIMS=0 all > $TMPDIR/hw_t4_pre_<dir>.log 2>&1; grep -c '==>' $TMPDIR/hw_t4_pre_<dir>.log   # expect 0
(cd <dir> && ./test.exe 1 --tag _ctrlpkt_ser --cols 4 --warmup 1 --iters 6 --timeout 60000 > $TMPDIR/hw_t4_run_<dir>.log 2>&1; echo rc=$?)
grep -E 'summary|latency per|result=|PASS!|FAIL' $TMPDIR/hw_t4_run_<dir>.log
```

Expected each: 0 `==>` lines, rc 0, `0 timeouts`, `result=PASS`. Stop at the first other outcome.

- [ ] **Step 3: Shim-parallel arms, one at a time, gated only**: the same order with `PARALLEL_SHIMS=1` in the
`make all` and `--tag _ctrlpkt` on `test.exe`.
- [ ] **Step 4: `xrt-smi validate` to `$TMPDIR/hw_t4_validate_post.log`; confirm all three PASS.**

### Task 5: eight-column arms on device

**Files:** none modified.

**Interfaces:**
- Consumes: Task 3's gate table; Task 4 complete with a green post-validate.
- Produces: `$TMPDIR/hw_t5_run_<dir>.log` per arm.

- [ ] **Step 1: `xrt-smi validate` to `$TMPDIR/hw_t5_validate_pre.log`; confirm all three PASS.**
- [ ] **Step 2: Serial arms, one at a time**, in the order off, column, span, as in Task 4 Step 2 with `COLS=8` and
`--cols 8`. Nothing has run wider than five columns on this box (rung 19's 5x1). If the first arm fails at
hardware-context creation (an XRT exception before any dispatch, with no timeout in the event table), that is a
partition limit, not a delivery result: stop, run the post-validate, and record the exception text.
- [ ] **Step 3: Shim-parallel arms, one at a time, gated only**: the same order with `PARALLEL_SHIMS=1` and
`--tag _ctrlpkt`.
- [ ] **Step 4: `xrt-smi validate` to `$TMPDIR/hw_t5_validate_post.log`; confirm all three PASS.**

### Task 6: record

**Files:**
- Modify: `programming_examples/reconfiguration/17-whole-array-matmul/README.md` (Knobs `COLS` row; the
  "`run`/`wall`/`wall-auto` refuse at `COLS != 2`" paragraph; the "COLS=4|8 offline congested vehicles" section; a
  new "Device result at four and eight columns" section; the two-column device sections get Task 2's rebuild
  identity or change causes, the re-run results and the red control)
- Modify: `programming_examples/reconfiguration/docs/xcol-multicast-spec.md` §5 (the "for example rung 17 at
  `COLS=4|8`" clause) and §8 (the blind-pinning line: the four-column blind `span` result)
- Modify (vault, on the workspace branch worktree): `3-lab/ctrl-pkt/lab-ctrl-xcol-rule-slots.md` (dated Progress
  entry), `1-maps/ctrl-pkt/ctrl-pkt.md` (Latest line)

- [ ] **Step 1: Write the README sections.** Per arm: build rc, the three offline verdicts, the comparison with the
older build, device result, timeouts, latency med/min (labelled a smoke figure: warmup 1, iters 6, clock not pinned).
State that device runs start `test.exe` directly after a no-op `make all`, and why. The stack line: XRT, amdxdna and
NPU firmware versions from `xrt-smi examine` to a file.
- [ ] **Step 2: Update the spec lines** to the measured state.
- [ ] **Step 3: Commit mlir-aie.**

```bash
git add programming_examples/reconfiguration/17-whole-array-matmul/README.md programming_examples/reconfiguration/docs/xcol-multicast-spec.md
git commit -m "reconfig: rung 17 at COLS=4|8 device results; two-column arms rebuilt and re-run on the --cols host"
```

- [ ] **Step 4: Vault.** A dated Progress entry: what ran, the verdicts, anything that failed and where it stopped,
the mlir-aie hash. Update the hub's Latest line. Commit, merge `main` into the branch, `catalog-check`, then
`vault-land obsidian <workspace-id>`.
