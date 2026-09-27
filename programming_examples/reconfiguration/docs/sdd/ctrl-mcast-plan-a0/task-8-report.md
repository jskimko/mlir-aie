# Task 8 report: decode union host, differential oracle against blockwrites

Status: DONE (offline part). Commit `51f2f3863` `reconfig: rung 20 -- decode union host, differential oracle against blockwrites`
(subject only; pre-commit pre-push passed: clang-format, REUSE, copyright, whitespace). I ran nothing on the device. The
only test.exe I ran is the Step 1 no-reference case. It ran under strace and made 0 device opens and 0 ioctls (details below).

## Files
- `programming_examples/reconfiguration/20-decode-union/test.cpp` (new, 481 lines)
- `programming_examples/reconfiguration/20-decode-union/Makefile` (union.elf is now a file target; bw rules; host/run knobs; `all`)
- `programming_examples/reconfiguration/20-decode-union/README.md` (union rebuild note; "Host and differential oracle" section)
- I did not change `common/harness.h`. I first extended `parse_args` there, then reverted it. Any edit to harness.h makes every
  other rung's `test.exe` older than it, so their next `make all` prints `==> clang`, and campaign.py treats that as NOTRUN
  for rung 17/19 arms. The rung-20 options are parsed in test.cpp instead: `take_rung_args` removes them from argv and
  passes the rest to `parse_args`. The revert gave harness.h a new mtime, so I set it back to its last-commit time
  (2026-09-24 23:58:28). Its content matches HEAD.

## Host design (test.cpp)
- `test.exe 1 --entry <cls> --gendir <abs build_gen> --refdir <abs REFDIR> [--tag T] [--bw 1] [--ref 1] --warmup W --iters I --timeout MS [--samples F]`.
  It loads `<T>.elf`. The Makefile passes `--tag union` for union arms and `--tag <cls>` for the bw arm.
- Args come from `manifest_<cls>.txt`, in order, one `xrt::ext::bo` each, bound at that arg index (the same order for
  `main:init` on the union, as in 17/test.cpp).
- **Before the device is opened** (files only):
  1. Parse the manifest.
  2. If this is not a `--ref` run, check `ref_<cls>.bin` (missing: `error: no reference for <cls> (<path>)`, rc 2; wrong
     size: rc 2) and load it.
  3. If `inputs_<cls>.bin` is missing, generate it: `std::mt19937(1234)`, bf16/f32 uniform in [-1,1), ints in [-8,7], in
     1M-element chunks, written to a tmp file and renamed. Check its size equals the total input bytes.
- **Stand-up**:
  - Open the device and the ELF, then allocate the BOs.
  - Read the inputs file straight into the mapped input BOs and sync them once. There is no host-side copy of the 525 MB
    gemv_out_head weight, and inputs are not re-copied per pass.
  - Then `measure_init`:
    - Warm: a temporary context each warmup. On the union it also dispatches `main:init`.
    - Timed `init`: create, lookups (`main:init` + `main:<cls>` on the union, only `main:<cls>` on bw), plus the
      `main:init` dispatch on the union.
    - Then one untimed `main:<cls>` dispatch, whose completion is required.
- **Step** (union and `--bw 1` do exactly the same thing, per Ruling 8):
  - Poison every output BO with 0xA5 and sync it.
  - `b.measure("run", ...)` times the `main:<cls>` `timed_dispatch`.
  - `b.require(...)` syncs each output back and `memcmp`s it against its slice of the ref (resync = `sched_yield`).
  - The first mismatch prints `mismatch: main:<cls> vs <ref>: argN: K byte(s) differ, first at byte X (got 0x.., want 0x..)`.
- The report is the standard `reconf_bench` report. A mismatch gives `result=FAIL` with rc 1; an error gives rc 2; a clean
  run gives `result=PASS` with rc 0.
- **`--ref 1`** (needs `--bw 1`; rc 2 otherwise):
  - Generate or read the inputs, poison the outputs, dispatch the blockwrites `main:<cls>` once, and require it to complete.
  - Print one `ref: <cls> argN: B bytes, P 0xA5A5 halfword(s)` line per output. P counts outputs the blockwrites dispatch
    left unwritten; the poison makes them match on both sides.
  - Write `ref_<cls>.bin` (tmp + rename), print `ref: wrote ...`, rc 0. No timing, no check.

## Makefile knobs
- `ENTRY=<cls>` is run-only (not in any stamp or artifact name). `run` stops with an error if it is empty or not a
  manifest class.
- `REF=1` is run-only and needs `BW=1` (make error otherwise). It emits `--bw 1 --ref 1`.
- `BW=1`: `all` = the 12 `$(BUILDDIR)/<cls>.elf` blockwrites ELFs + test.exe. Otherwise `all` = `$(BUILDDIR)/union.elf` + test.exe.
  `all` used to be `gen`; `gen` is still its own target.
- `REFDIR ?= $(srcdir)/build_refs`, passed as an absolute path. It is gitignored through `build*` and shared by every build dir.
- `SAMPLES`, `WARMUP`, `ITERS`, `TIMEOUT` are as in rungs 17/19. The whitespace padding in the lines comes from common.mk's
  inline-comment defaults, the same as rung 17.

### Union file target (the coordinator's review item)
- `$(BUILDDIR)/union.elf` depends on every folded class's `build_gen/<cls>.mlir` and kernel files, plus
  `$(BUILDDIR)/.aiecc_union`. That stamp is cmp-guarded, holds the union flags and the class list, and is rewritten only
  on a change.
- The recipe no longer runs `rm -rf $(BUILDDIR)`, which would delete test.exe and the stamp. It removes `union.prj`,
  `union.elf` and the copied top-level `*.mlir/*.o/*.a`, then copies and runs aiecc as before.
- `union` is an alias for the file target. `mapunion` is unchanged (still phony; the campaign doesn't use it).
- Checks:
  - Identity: a fresh `make BUILDDIR=$TMPDIR/a0_t8_uchk MODE=off PARALLEL_SHIMS=1 union` against the existing
    `u_off_ps1` (old recipe, pre-00:18 aiecc) gives `artifact_diff.py`: **identical**. The same dir rebuilt at
    `MODE=span` against the rebuilt `u_span_ps1` is also **identical**.
  - Rebuild behaviour, in the scratch dir: same flags run nothing; `MODE=span` rebuilds; `span` again runs nothing;
    touching a kernel rebuilds. I restored that kernel's mtime afterwards.
- All six `u_*_ps*` dirs were rebuilt through `all`. Their earlier union.elf (00:05-00:09) predated install/bin/aiecc
  (00:18); they now postdate it. A second `make BUILDDIR=u_<m>_ps<s> MODE=<m> PARALLEL_SHIMS=<s> all` prints nothing for
  all six, and `BUILDDIR=bw BW=1 all` prints nothing too. `make ... ENTRY=rmsnorm REF=1 SAMPLES=/x all` also prints nothing
  (run-only knobs rebuild nothing).
- Note: `make -n ... run` still lists the union aiecc recipe. `-n` does not run the force-stamp recipe, so make assumes
  the stamp changed; rung 17's FLAGSTAMP behaves the same. It is harmless: campaign.py takes only the `./test.exe` line
  from `make -n`, and its real `make ... all` gate is quiet.

## Blockwrites ELFs (bw/) and entry-name evidence
- Built by replaying amd-iron's own path, `iron/common/compilation/base.py:560-598` (`AieccFullElfCompilationRule`):
  - aiecc options `-j1 --expand-load-pdis --get-scratchpad-parameters`, plus `compile_mlir_module`'s `--get-full-elf
    --full-elf-name=<abs> --tmpdir=<work> --output-dir=<work> --get-input-with-addresses`.
  - The input is the module with the op `Program.resolve_program` emits when `_iron_full_elf` is set
    (`python/iron/program.py:275-277`, `runtime.py:345-346`): `aiex.npu.load_pdi {device_ref = @main}` as the first op
    of the sequence. The Makefile inserts it with sed and checks exactly one is present.
  - Left out: `--verbose` and `--peano=<dir>`. Peano is aiecc's default, as in common.mk.
- Why the op is inserted: gen_designs.py leaves `_iron_full_elf` unset, so build_gen modules have no load_pdi. Without it,
  `--expand-load-pdis` would have nothing to expand.
- What aiecc makes of it (`npu_lowered.mlir` of a `--dump-intermediates` prototype, `$TMPDIR/a0_t8_proto/rmsnorm.prj/d2/`):
  load_pdi `@empty_0` (reset), then the config as `aiex.npu.blockwrite`/`maskwrite32`/`write32`, then the data path, then
  load_pdi `@empty_1`. Every dispatch starts from a reset.
- Entry name: **`main:<cls>`, not `main:sequence`**. The sequence keeps its class name. Every `bw/<cls>.prj/full_elf_config.json` has kernel `main` with a
  single instance id `<cls>` (checked for all 12). PDIs: `empty_1.pdi empty_0.pdi main.pdi`. Kernel arg count is 3 for
  every class except gemv_kv (4). repeat has 2 manifest args, and the host binds only those 2.
- ELF bytes: rmsnorm 17224, gemv_rope 69272, gemv_kv 78568, repeat 3816, gemv_scale 59992, transpose 14776,
  gemv_softmax 74072, gemv_attn_out 57688, residual_add 47784, gemv_ffn_rms 97880, gemv_ffn_swr 62872, gemv_out_head 65368.

## Dry-run test.exe lines (class gemv_attn_out, verbatim)
`G=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/20-decode-union` (the paths are absolute in the real output):
```
## BUILDDIR=u_off_ps1 MODE=off PARALLEL_SHIMS=1 ENTRY=gemv_attn_out
cd u_off_ps1 && ./test.exe 1 --tag union --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --warmup 1                               --iters 6                               --timeout 60000
## + SAMPLES=/x/s.txt
cd u_off_ps1 && ./test.exe 1 --tag union --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --warmup 1                               --iters 6                               --timeout 60000                           --samples /x/s.txt
## BUILDDIR=u_column_ps1 MODE=column PARALLEL_SHIMS=1 ENTRY=gemv_attn_out
cd u_column_ps1 && ./test.exe 1 --tag union --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --warmup 1                               --iters 6                               --timeout 60000
## + SAMPLES
cd u_column_ps1 && ./test.exe 1 --tag union --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --warmup 1                               --iters 6                               --timeout 60000                           --samples /x/s.txt
## BUILDDIR=u_span_ps1 MODE=span PARALLEL_SHIMS=1 ENTRY=gemv_attn_out
cd u_span_ps1 && ./test.exe 1 --tag union --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --warmup 1                               --iters 6                               --timeout 60000
## + SAMPLES
cd u_span_ps1 && ./test.exe 1 --tag union --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --warmup 1                               --iters 6                               --timeout 60000                           --samples /x/s.txt
## BUILDDIR=bw BW=1 ENTRY=gemv_attn_out
cd bw && ./test.exe 1 --tag gemv_attn_out --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --bw 1 --warmup 1                               --iters 6                               --timeout 60000
## + SAMPLES
cd bw && ./test.exe 1 --tag gemv_attn_out --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --bw 1 --warmup 1                               --iters 6                               --timeout 60000                           --samples /x/s.txt
## BUILDDIR=bw BW=1 ENTRY=gemv_attn_out REF=1
cd bw && ./test.exe 1 --tag gemv_attn_out --entry gemv_attn_out --gendir $G/build_gen --refdir $G/build_refs --bw 1 --ref 1 --warmup 1                               --iters 6                               --timeout 60000
## BUILDDIR=u_off_ps1 ENTRY=gemv_attn_out REF=1 run
Makefile:193: *** REF=1 needs BW=1: the reference is the blockwrites ELF's output.  Stop.
## BUILDDIR=u_off_ps1 run   (no ENTRY)
Makefile:186: *** run needs ENTRY=<cls>; the classes are the keys of build_gen/manifest.json.  Stop.
```
(The Makefile line numbers moved by one after a later comment edit; the messages are the same.)

## Step 1 (failing oracle), checked without the device
- RED: before this task there was no rung-20 host (no test.cpp, no test.exe), so the check could not run.
- GREEN: `cd u_off_ps1 && strace -f -o $TMPDIR/a0_t8_step1.strace ./test.exe 1 --tag union --entry gemv_attn_out --gendir <G>/build_gen --refdir $TMPDIR/a0_t8_norefs --warmup 1 --iters 30 --timeout 60000`
  printed `error: no reference for gemv_attn_out (/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/a0_t8_norefs/ref_gemv_attn_out.bin)`, rc=2.
  The strace shows 0 opens of /dev/accel, /dev/dri or amdxdna and 0 ioctls. The empty refdir stayed empty: the ref check
  comes before inputs generation.
- Also offline: I compiled a driver that `#include`s test.cpp (with main renamed) and ran `read_manifest` + `write_inputs`.
  gemv_kv gives 4 args, 4198528 input bytes and a file of exactly that size; rmsnorm gives 8192. Values are in [-1,1], two
  runs are byte-identical, and a missing manifest gives rc 2 (`$TMPDIR/a0_t8_gen/`).

## Recommended device commands (Steps 3-4), from the rung dir, after `source tmp/env.sh`
References land in `20-decode-union/build_refs/`: `inputs_<cls>.bin`, written by the first REF run, and `ref_<cls>.bin`.
```
xrt-smi validate
for c in rmsnorm gemv_rope gemv_kv repeat gemv_scale transpose gemv_softmax gemv_attn_out residual_add gemv_ffn_rms gemv_ffn_swr gemv_out_head; do
  make BUILDDIR=bw BW=1 ENTRY=$c REF=1 run
done
for c in <same 12>; do for m in off column span; do
  make BUILDDIR=u_${m}_ps1 MODE=$m PARALLEL_SHIMS=1 ENTRY=$c WARMUP=<frozen W> ITERS=30 run
done; done
xrt-smi validate
```
Step 4, the planted defect, using a copy so the real ref is never touched:
```
D=$TMPDIR/a0_t8_planted; mkdir -p $D; cp build_refs/inputs_rmsnorm.bin build_refs/ref_rmsnorm.bin $D/
python3 -c "p='$D/ref_rmsnorm.bin'; b=bytearray(open(p,'rb').read()); b[100]^=0xFF; open(p,'wb').write(b)"
make BUILDDIR=u_off_ps1 MODE=off PARALLEL_SHIMS=1 ENTRY=rmsnorm REFDIR=$D run   # expect mismatch ... first at byte 100, result=FAIL, rc 1
```
The blockwrites arm the gate times: `make BUILDDIR=bw BW=1 ENTRY=<cls> run`.

## Self-review
- Ruling 8: the union and `--bw 1` share the same poison, `measure("run")` and byte compare. They differ only in stand-up:
  bw has no `main:init`.
- Campaign contract: union ENTRY and REF are run-only. `all` is quiet when up to date for all 6 unions and bw. Inputs and
  refs are shared through an absolute REFDIR. The run lines match rung 17/19 (`--samples` only with SAMPLES).
  `result=PASS/FAIL`, and rc is non-zero on a mismatch.
- The "no reference" check happens before any XRT object is created, confirmed by strace.
- Untracked dirs: bw/ and the u_* dirs, as Task 7 left u_*. Scratch is in $TMPDIR (`a0_t8_uchk`, `a0_t8_proto`,
  `a0_t8_gen`, `a0_t8_norefs`, strace log). I staged only my three files. The working tree still holds other agents'
  changes: test_tools.py and many untracked 17-* dirs.
- Not run: the lit and tools suites (no toolchain or tools change).

## Concerns
- **The blockwrites ELF is a faithful replay, not a literal call.** I did not call amd-iron's Python compile rule. The
  Makefile runs the same aiecc options on the module plus the one op `_iron_full_elf` would add. To use iron itself, add a
  full-ELF option to gen_designs.py (amd-npu).
- The entry is `main:<cls>` for both ELFs. The brief assumed the bw entry would be `main:sequence`; it is not.
- On the union, `main:init` is bound with the class's buffers at args 0..n-1 (the rung-17 pattern). Its sequence
  signature is `(memref<?xi32>)`, the ctrlpkt slot, and XRT patches the class entry's trailing ctrlpkt arg itself. This
  works for rung 17 on device, but it is untested for rung 20's 4-arg gemv_kv.
- gemv_out_head needs one ~525 MB input BO per arm, and the first REF run writes a ~525 MB `inputs_gemv_out_head.bin`
  (a few seconds). Whether XRT allocates a 525 MB `xrt::ext::bo` is only visible on device.
- The oracle cannot tell an output region that both ELFs leave unwritten: both sides hold 0xA5. `--ref` reports the
  0xA5A5 halfword count per output; a non-zero count deserves a look.
- rmsnorm's lock-only shared-memory warning (Task 6) could show up as a union-versus-blockwrites mismatch that is not a
  fold error.
- `all` no longer means `gen`. Nothing in the repo documented `make all` for rung 20.

## Fix round 1: the host refuses an all-poison reference (commit `8af70fc18`)
Commit subject: `reconfig: rung 20 -- host refuses an all-poison reference`. Files: test.cpp and README.md.

### What changed
- `--ref 1` now reads every output back and counts its poison (0xA5) bytes **before** writing anything. The count is per
  byte; the old code counted 0xA5A5 halfwords.
- It prints `ref: <cls> argN: B bytes, P poison (0xA5) byte(s)` for each output.
- If any output is entirely poison, it prints
  `error: reference for <cls> arg<i> is all poison (the blockwrites dispatch wrote nothing)`, writes no reference, and
  exits with rc 3.
- Outputs that are only partly poison are still accepted.
- The coverage sidecar is written next to the reference as `REFDIR/ref_<cls>.poison.txt`, one `name bytes poison_bytes`
  line per output. Both files are written through a tmp file and renamed. The README documents the sidecar and the rc 3
  refusal.

### Timing rule
I wrote the code first, then waited until `$TMPDIR/a0_tok_aa.out` contained `TOKEN aa DONE` (an until-loop with
sleep 30). Only after that did I run any compile.

### Rebuild
- I ran `make ... all` for u_{off,column,span}_ps{1,0} and `bw BW=1`. Each printed only `==>  clang <dir>/test.exe`: no
  union and no bw aiecc ran.
- A second pass printed nothing for all 7 dirs.
- `clang -fsyntax-only -Wall -Wextra` on test.cpp is clean.
- pre-commit pre-push: clang-format reformatted the file on the first run, and every hook passed on the second.

### Pre-device check (re-run)
- The same `--entry gemv_attn_out` run with an empty refdir, under strace, printed
  `error: no reference for gemv_attn_out (...)` with rc=2.
- strace showed 0 device opens and 0 ioctls, and the refdir stayed empty.
- I have not exercised the rc 3 path: it needs a device dispatch.

### Note for Step 3
An rc 3 refusal leaves any older `ref_<cls>.bin` and `.poison.txt` in place. If a class's REF=1 exits with 3, delete its
old reference before the union runs so they cannot use it. `build_refs/` is empty today, so this only matters on a
re-take.
