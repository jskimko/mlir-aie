# Task 0 report: baselines, toolchain snapshot, arm list, baseline builds

Status: **DONE**. All five steps complete and clean, with two deliberate (non-failure) deviations noted below,
both taken per explicit rulings, plus one controller mid-task addendum to the Step 3 read-only check scope.

## Step 1: Suites and toolchain snapshot -- DONE

```
git log --oneline -1
git status --short | grep -v '^??' | head -5
ninja -C build install > $TMPDIR/c_ninja_t0.log 2>&1; echo rc=$?; grep -c 'Building\|Linking' $TMPDIR/c_ninja_t0.log
cp install/bin/aie-opt $TMPDIR/aie-opt.c0base; cp install/bin/aiecc $TMPDIR/aiecc.c0base
lit -s build/test/create-packet-flows build/test/create-flows build/test/dialect/AIE build/test/dialect/AIEX \
    build/test/aiecc build/test/Passes build/test/Targets build/test/Conversion > $TMPDIR/c0_lit.log 2>&1
(cd programming_examples/reconfiguration/19-ctrl-multicast-bench/tools && \
 XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools > $TMPDIR/c0_tools.log 2>&1)
df -h /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0 | tail -1
```

- HEAD: `421299b7e` "reconfig: plan 1a -- no reboot-window asks; device commands run to completion (user)".
- `git status --short | grep -v '^??'`: empty. No tracked file modified.
- `ninja -C build install`: rc=0, but **not** a true no-op (deviation from Expected): 5 `Building`/`Linking`
  lines -- it rebuilt the `eudsl-python-extras` wheel and relinked `tools/aiecc/CMakeFiles/aiecc.dir/aiecc.cpp.o`
  -> `bin/aiecc`. `install/` was stale for `aiecc`. Per the brief's fallback instruction, used the **fresh**
  install as the baseline toolchain: `$TMPDIR/aie-opt.c0base` (212913040 bytes) and `$TMPDIR/aiecc.c0base`
  (219085720 bytes) were copied *after* this ninja run completed.
- L0 (lit, all 8 dirs): `Total Discovered Tests: 653`. Passed 642 (98.32%), Unsupported 10 (1.53%), Expectedly
  Failed 1 (0.15%), 0 Failed. rc=0.
- T0 (tools unittest, `XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul`): `Ran 75 tests ... OK`, rc=0.
  Matches the brief's expected 75 @ `20e72a66e`; no drift to record.
- Free space on the `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0` filesystem (`/dev/nvme0n1p2`): 1.4T free
  (384G used of 1.9T, 22% used) -- comfortably above the 600 GB floor.

## Step 2: Arm list -- DONE

`$TMPDIR/c1_arms.txt` written verbatim per the brief: B1's 54-line multicast regression list (from
`$TMPDIR/b1_regress.txt`) + 6 rung-17 `off` arms + 4 rung-19 `off` arms + 6 rung-18 8x4 arms + 6 rung-20 union
arms. `grep -vc '^#' $TMPDIR/c1_arms.txt` = 76. Matches Expected (76 arm lines).

## Step 3: Baseline builds -- DONE

```
rdir() { case $1 in 17) echo 17-whole-array-matmul;; 18) echo 18-reconfig-scaling;; \
                     19) echo 19-ctrl-multicast-bench;; 20) echo 20-decode-union;; esac; }
grep -v '^#' $TMPDIR/c1_arms.txt | xargs -P4 -L1 bash -c \
  'cd $(rdir $0) && make BUILDDIR=c0_$1 "${@:2}" all > $TMPDIR/c0_build_$1.log 2>&1; echo "$1 rc=$?"' \
  > $TMPDIR/c0_build_rc.txt
```

- 76-arm build (`xargs -P4 -L1`, `make BUILDDIR=c0_<name> ... all`), run detached (nohup, backgrounded, polled):
  **76/76 `rc=0`**. No failures; nothing dropped from `c1_arms.txt`; no comment-out needed.
- Baselines then made read-only: `chmod -R a-w` on every `rdir($rung)/c0_$name`.
- No-op `make all` re-check on read-only dirs. The controller sent a mid-task addendum extending the rung-18
  coverage from just `c0_r18_off_ps1` to all three `c0_r18_*_ps1` baselines that Task 17 dispatches on device
  (off, column, span). All five checks:
  - `c0_r17_c2_off_ps0`: rc=0 steps=0
  - `c0_r18_off_ps1`: rc=0 steps=0
  - `c0_r18_column_ps1` (controller addendum): rc=0 steps=0
  - `c0_r18_span_ps1` (controller addendum): rc=0 steps=0
  - `c0_r20_off_ps1`: rc=0 steps=0

  All five match Expected (`rc=0 steps=0`); the read-only protection holds.

## Step 4: Llama baselines (iron options stamp) -- DONE

```
cd $TMPDIR/llama_run; source $TMPDIR/llama_env.sh; export AIECC_EXTRA_FLAGS=--dump-intermediates
git -C .../amd-iron-ctrlpkt rev-parse HEAD > $TMPDIR/c0_amd_iron_head.txt
git -C .../amd-iron-ctrlpkt status --short | wc -l
mkdir -p build_elf_pre_stamp; for m in $M; do mv build_elf/$m build_elf_pre_stamp/$m; done
python3 $R/llama_build_only.py ctrlpkt > $TMPDIR/c0_llama_build_ctrlpkt.log 2>&1   # solo first
# then remaining 5 at -P2
for m in $M; do python3 $TMPDIR/c_llama_stamp.py $m build_elf/$m && cp build_elf/$m/fused_op.elf.aiecc_options \
    $TMPDIR/llama_stamp_$m.txt; done
for m in $M; do chmod -R a-w build_elf/$m; done
mkdir -p build_elf_c0/expand && cp -a build_elf/fused_op.elf build_elf/fused_op_fused.mlir.d build_elf_c0/expand/
```

- `$TMPDIR/c_llama_stamp.py` written verbatim per the brief.
- `amd-iron-ctrlpkt` HEAD: `cd256e3156dc0ff8ddf0a19f7f9da52e99e1288c` (matches the `cd256e3` commit named in the
  brief). `git status --short | wc -l` = 0 (clean tree).
- Existing (pre-stamp) `build_elf/{ctrlpkt,ctrlpkt_column,ctrlpkt_span,ctrlpkt_parallel,ctrlpkt_parallel_column,
  ctrlpkt_parallel_span}` moved to `build_elf_pre_stamp/` (about 250 GB).
- Rebuild logs (one arm alone first, then five at `-P2`, `AIECC_EXTRA_FLAGS=--dump-intermediates`), each ending
  `[build-only] <m> fused decode compiled in <N>s`:
  - `ctrlpkt` (solo): rc=0, N=1256s
  - `ctrlpkt_column`: rc=0, N=1046s
  - `ctrlpkt_span`: rc=0, N=1053s
  - `ctrlpkt_parallel`: rc=0, N=1210s
  - `ctrlpkt_parallel_column`: rc=0, N=1134s
  - `ctrlpkt_parallel_span`: rc=0, N=1102s

  **6/6 rc=0**, all N > 600s (real compiles, no cache hits). All match Expected.
- STAMP check (`c_llama_stamp.py <m> build_elf/<m>`): **6/6 STAMP-OK**. Each stamp saved to
  `$TMPDIR/llama_stamp_<m>.txt`. No STAMP-BAD anywhere.
- All six `build_elf/<m>` then made read-only (`chmod -R a-w`).
- `build_elf_c0/expand/` created and populated: `fused_op.elf` (13113344 bytes) and `fused_op_fused.mlir.d/`
  (230 entries) both present.
- Reference logits file `$TMPDIR/llama_logits_expand.npy` exists (513152 bytes).
- `build_elf_pre_stamp/` (about 250 GB): **kept, deletion deferred** per controller ruling 3 (1.4 TB free, cost
  of keeping is zero, deletion is irreversible) -- NOT removed, overriding the brief's Step 4 instruction to
  remove it once logged.
- Concurrency note: another agent ran the offline tools suite in rung-19 `tools/` while this step's builds and
  Step 5 ran; it does not touch llama or the device, and no interference was observed.

## Step 5: Device health (`xrt-smi validate`) -- DONE

```
xrt-smi validate > $TMPDIR/c0_validate.log 2>&1
grep -ac PASSED $TMPDIR/c0_validate.log
```

- Run detached (`run_in_background`, full output redirected to `$TMPDIR/c0_validate.log`, never piped, never
  wrapped in `timeout`, never killed), polled for exit rather than interrupted.
- Finished well within the 15-minute cap. rc=0 ("Validation completed").
- `grep -ac PASSED $TMPDIR/c0_validate.log` = **3**. No `FAILED` lines. Matches Expected (3).

## Deviations from the brief

1. Ninja install was not a true no-op (rebuilt `aiecc` + the `eudsl-python-extras` wheel) -- handled per the
   brief's own fallback (used the fresh install as baseline toolchain).
2. `build_elf_pre_stamp/` was **not** deleted, per controller ruling 3 (deferred, noted "kept, deletion
   deferred" instead of removed) -- this supersedes the brief's Step 4 instruction to remove it. 1.4 TB free
   makes the ~250 GB cost of keeping it a non-issue, and the deletion is irreversible.
3. Controller mid-task addendum (Step 3): the read-only no-op check was extended from `c0_r18_off_ps1` alone to
   all three rung-18 `c0_r18_*_ps1` baselines Task 17 dispatches on device (off, column, span). Both additional
   checks passed (`rc=0 steps=0`).

No arm failed to build, no read-only no-op check failed, no llama build failed, no STAMP-BAD occurred, and the
tools suite count matched 75 exactly -- none of the "stop and report" conditions in the brief or the controller
rulings were triggered.

## Concerns

- None. Every gate in the brief was met exactly as specified, aside from the three noted (non-failure)
  deviations above, each taken per an explicit ruling or addendum rather than an ad-hoc decision.
- The two "kept" toolchain/install deviations (fresh aiecc install, retained `build_elf_pre_stamp/`) should be
  visible to whoever reviews Task 0 before later tasks (sync_sat.py, G3, llama rebuilds in Task 15/18) rely on
  these baselines, since both are deliberate departures from the brief's literal text.

## Artifacts produced

- `$TMPDIR/c1_arms.txt` -- the 76-line arm list.
- `$TMPDIR/c_ledger.md` -- `## Task 0` section with all five steps' results.
- `$TMPDIR/aie-opt.c0base`, `$TMPDIR/aiecc.c0base` -- toolchain snapshot (post-fresh-install).
- `c0_<name>` build dirs for all 76 arms (read-only).
- `$TMPDIR/c0_amd_iron_head.txt`, `$TMPDIR/llama_stamp_<m>.txt` (6 files), `$TMPDIR/c_llama_stamp.py`.
- `build_elf_c0/expand/` (fused_op.elf + fused_op_fused.mlir.d).
- `$TMPDIR/c0_validate.log`.
