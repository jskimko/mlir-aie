# Review round 2: ctrl-delivery-plan-1a.md (db8e672aa)

Reviewer: independent, read-only. Date 2026-09-25. No builds, device runs or repo edits. The scratch checks ran
under `tmp/r2rev/`:
- the plan's `regmap.py` against the real aie-rt header;
- a toy Makefile that copies the rungs' forced flag stamp;
- `make -n` / `make -q` on an existing rung 17 build dir;
- `journalctl --show-cursor`;
- the iron build-cache code that the llama runs use.

**Verdict: needs revision.** There are 2 Critical and 4 Important findings.
- The C1 and C2 fixes are correct.
- Most round-1 dispositions work.
- The I8 fix does not work. It adds a `make -n` pre-check to the device runner, and that check can never pass, so
  every rung device run is refused.
- The llama device tasks run into a build-cache rule the plan does not know about: iron's `.aiecc_options` stamp,
  added at `amd-iron-ctrlpkt` cd256e3 today.

## Critical

**R2-C1. The `make -n` pre-check refuses every rung device run, and Task 17 Step 2's baseline check always reads
"stale" (plan 3068-3069, 3082-3083, 4090-4092; Global 111-116).**
- Every rung re-writes a flag stamp that depends on a phony target, guarded by `cmp`:
  - rung 17 `.genflags` and `.aiecc_*` (`17-whole-array-matmul/Makefile:51-56, 141-148`);
  - rung 18 `.genflags` (`:89-91`);
  - rung 19 (`:87-89, 147-154`);
  - rung 20 `.aiecc_union` (`20-decode-union/Makefile`, `force-union-flags`).
- A real `make` re-stats the stamp and sees it unchanged. Under `-n`, GNU make 4.3 cannot run the recipe, so it
  assumes the stamp was remade and prints every dependent recipe, `@echo "==> ..."` lines included.
- Verified two ways:
  - A toy copy of the idiom: the real `make out` twice prints nothing the second time, but `make -n out` prints
    `echo "==>  build out"`.
  - `make -n BUILDDIR=b0_r17_c2_column_ps0 COLS=2 CTRL_MCAST=column PARALLEL_SHIMS=0 all` prints the `==> gen.py`,
    `==> kernel`, `==> aiecc` and `==> clang` lines. `make -q` also returns 1.
- Consequences:
  - `c_run1.sh` exits 3 (NOT RUN) on every arm: Task 9 Step 6, Tasks 16 and 17.
  - Task 17 Step 2's three `make -n ... | grep -c '==>'` counts are never 0, and the plan says to stop there.
  - This fails closed, so it is safe, but it blocks execution. The I8 disposition ("`c_run1.sh` refuses ... any run
    whose `make -n` would rebuild") does not work.
- **Fix:**
  - Delete the `make -n ... all` pre-check (3068-3069) and its bullet (3082).
  - Protect baselines by permission instead. At the end of Task 0 Step 3 (and after Task 15 Step 6 for llama), run
    `chmod -R a-w` on every `c0_*` dir. A no-op `make all` still succeeds there: the `cmp` guard writes nothing,
    `mkdir -p` finds the dir, and the rung hosts write only to `$TMPDIR` (`--samples`); `harness.h:682` is the only
    `ofstream`. A would-be rebuild fails at its first `rm`/`aiecc` write, so `rc != 0` and the run is NOT RUN, with
    nothing overwritten. `cp -a c0_X h9_X` then needs `chmod -R u+w h9_X`.
  - Keep the real `make all` plus the `==>` refusal (3070-3071) for `h9_`/`g3_` dirs. There a rebuild has already
    happened by the time it is refused, so state that the arm must be re-gated (sync_sat, identity) before it runs.
  - In Task 17 Step 2, replace the `make -n` loop with "c0 dirs are read-only (Task 0), so campaign.py's
    `make all` either does nothing or fails, and a failure is NOT RUN".
  - Fix Global 113: campaign.py runs `make all` in `c0_r18_*` (4094). This is harmless, since rung 18 does not
    depend on `aiecc`, but it contradicts "never run make in c0_*".

**R2-C2. The llama device tasks recompile, or run an ungated build, because iron now requires an options stamp
(plan 3979-3984, 4127-4143, 4150-4230; Task 0 Step 4 at 300-311).**
- Since `amd-iron-ctrlpkt` cd256e3 (2026-09-25 13:57), `FullElfArtifact.is_available_in_filesystem`
  (`iron/common/compilation/base.py:354-364`) requires `fused_op.elf.aiecc_options` to exist and to equal the
  options the ELF would be built with now. Those options include `$AIECC_EXTRA_FLAGS` (`:720-721`). "An ELF with no
  stamp is rebuilt."
- `llama_env.sh` resolves `iron` to this checkout (verified: `_full_elf_options_stamp` present) and leaves
  `AIECC_EXTRA_FLAGS` empty.
- Consequences:
  - **The G3 arms.** Task 15 builds them with `AIECC_EXTRA_FLAGS=--dump-intermediates` (3982, 3984), so their stamp
    contains `--dump-intermediates`. Task 18 Steps 1 and 2 run `reconfig_correctness.py` without it, so the stamp
    does not match and the arm recompiles, about 20 minutes inside the command.
  - It then dispatches the fresh ELF on device. That build was never gated by sync_sat or identity, which breaks
    Global "every runlist ... checked ... on the same build". `compiled=0` detects this only after the device run
    (4129, 4134).
  - **The baselines.** None of the six `build_elf/<m>` dirs has a `.aiecc_options` file (verified; they were built
    at 09:29-11:34, before cd256e3). So in Task 18 Step 3, every `c0` llama invocation tries to recompile into a
    read-only dir and fails. The plan's fallback then records "not measured": the llama A/B never happens.
  - Task 0 Step 4 checks only `-nt aiecc`, which these pass.
- **Fix:**
  - In Task 0 Step 4, also require `fused_op.elf.aiecc_options` for each baseline arm. Where it is missing (today:
    every arm), rebuild the baselines in Task 0 with the pre-change toolchain and
    `AIECC_EXTRA_FLAGS=--dump-intermediates`, via `llama_build_only.py`, before Task 11.
  - Export `AIECC_EXTRA_FLAGS=--dump-intermediates` in every llama device invocation (Task 18 Steps 1-3,
    `g3_llama_ab.py`'s `env`), so stamps match.
  - Before each llama device command, add a pre-device check. For each arm, compare the stamp file with iron's
    `_full_elf_options_text` for that method (a short Python snippet run under `llama_env.sh`), and stop on a
    mismatch.
  - Make the G3 dirs read-only for Steps 1-2 too, so a recompile fails before any dispatch rather than after it.

## Important

**R2-I1. Task 6a checks that the walked hops are present, not that the destinations are complete. An image that also
forwards the packet elsewhere passes (plan 1950-1958, 2013-2051; claims at 3208-3210, 4323-4330).**
- `_hop_verdict` checks only the masters `sbx_model` lists for the amsel (`Device.masters`, from MLIR).
- A master port that the image enables in packet mode with the same arbiter and msel bit forwards the packet to a
  tile the model does not track, and nothing flags it. Examples: a stale multicast master left by an earlier
  configuration's payload, or a CDO/emission error.
- So the claims "no destination is trusted unchecked" and "destinations follow from the bytes" overstate what the
  check does. It never reads the master's `DROP_HEADER` (0x80) either.
- Walk problems are also dropped whenever at least one tile is reached (1237: only `if not tiles` refuses).
- **Fix:**
  - In `hops_ok`, for every `STREAM_SWITCH_MASTER_CONFIG_*` register of the tile (from `regmap.registers(tt)`),
    require that no master outside the hop's `masters` could carry (arb, msel) in any possible value.
  - Require `DROP_HEADER` clear on non-final hops.
  - Refuse a non-empty `probs`, or record it as a finding.
  - Add one `_hop_verdict` unit case for an extra master.
  - Or narrow the claims in 3208-3210, 4297 and 4323-4330 to "every walked hop is implemented; extra fan-out is not
    checked".

**R2-I2. Task 9 Step 6 runs on device without the reboot-window gate the plan itself requires (153, 106 vs
3051-3112).**
- The Budget says the reboot window must cover Task 9 Step 6.
- The step dispatches new sequences in one context: A, B, A across classes, never done on device before. A hang
  means a reboot.
- Only Task 16 Step 1 asks the user.
- **Fix:** open Step 6 with "Ask the user whether a reboot is acceptable now; wait for a yes."
- Also align Step 6 with Global 125 ("a first run is one entry"): run `ENTRIES=$A` (one entry, new code path) on
  `h9_r20_off_ps0` before the first `A,B,A`.

**R2-I3. The rung 20 12-class list reaches the device for the first time on the G3 build, with no pre-G3 control
(plan 4071-4073 vs 3106-3112).**
- Task 17 runs `ENTRIES=<12 classes>` per rung 20 arm, 12 different classes in one hw context. Neither the README
  campaign (one `--entry` per process) nor Task 9 Step 6 (`A,B,A` only) ever ran that on device.
- A Task 17 failure therefore cannot be told apart between G3 and cross-class sequencing, which is the
  same-build-oracle problem.
- **Fix:**
  - Add `ENTRIES=$(cat c10_r20_all12.txt)` on the six `h9_r20_*` copies to Task 9 Step 6, as the pre-G3 control.
  - Its sync_sat check must then move from Task 10 into Task 9 Step 5, or Step 6 must run after Task 10 Step 1.
  - Alternatively, run rung 20 per class in Task 17, as round-1 I3 offered.

**R2-I4. Some rules and counts do not match each other. Individually small, but they change what an executor
does.**
- Budget 149 says "Task 9: 12 runs", but Step 6 lists 7.
- Task 9 Step 6 (3109-3110) does not say what exit 3 (NOT RUN) means; Task 17 does (4075).
- Global 113 is contradicted by 4094 (see R2-C1).
- Task 9 Step 4 runs `artifact_diff` for `h9_r20_off_ps1` only (2951), yet Step 5 (3040) says "all six `c0_r20_*`
  are the same build as their `h9_` copies". Run it for all six, since device runs use h9 and sync_sat checks c0.
- Task 9 Step 6 runs `h9_r20_*_ps1` arms without the `wormhole.py` SAFE check that Global 122 requires for
  shim-parallel runs. Add `wormhole.py` on the six c0 prjs to Step 5, or state that shipped arms were run before.

## Minor

- **m1 (2760-2766).** In the `A,B,A` path the stand-up binds `classes[0]`'s buffers to `main:init`. This matches the
  single-entry path, which binds its own class. Say in the comment that `main:init` ignores its buffer arguments, or
  that every class's init signature matches.
- **m2 (2890-2893).** A mismatch in a warmup pass prints the `mismatch:` detail once (`reported`) but does not fail
  the run, so a later timed-pass mismatch prints no detail. This is inherited from the single-entry path. Print it
  only when the pass is recording, or on every timed failure.
- **m3 (4155, 4212).** `finally` restores `u+w`, but the dirs were `rwxrwxr-x`. Record the original mode (for
  example `stat -c %a`) and restore it.
- **m4 (4196-4197).** `compiled` counts every "aiecc" and "Compiling" in the llama log, and nothing checks that a
  normal cached run prints neither. After R2-C2, a mismatched stamp is the real signal: check it before the run.
  Keep the grep as a backstop only.
- **m5 (4131 region, Task 7 fixture).** `test_ft7_softmax_lock4` reads `build_elf/ctrlpkt_parallel`. During Task 15
  Step 6 that dir is absent (moved, then being rebuilt), so a tools-suite run in that window FAILs. Point
  `XCOL_LLAMA` at `build_elf_c0` from Task 15 on.
- **m6 (3066).** `c_run1.sh` exits 1 when `cd` fails, a code outside its 0/3/4/5 scheme. Make it 3.
- **m7 (304).** Task 0 Step 4 says an `OLDER` llama arm "is rebuilt now, with the Task 15 Step 6 command". That
  command also moves dirs into `build_elf_c0`. Name only the `llama_build_only.py` line, with the R2-C2 env.

## Round-1 dispositions checked

| finding | status |
|---|---|
| C1 | **Fixed.** `at(s) = classes[slot[s-1]]` matches `step_pass` (`harness.h:873-879`, s = 1..steps). The order line is printed before `device.emplace`. `--dry-order 1` returns before the device opens; `load_class` may write missing inputs to refdir, which is harmless. `repeat` has a manifest and a reference. A timeout throws, so `reconf_report` prints `error: ... timed out`, rc 2, and `c_run1.sh` exits 4. A mismatch reads `FAIL! n mismatch(es)`, so exit 5. `test.cpp` already includes `<sstream>`. |
| C2 | **Fixed** (the plan's `regmap.py` ran against the header): 446/696/734 registers; `0x3F000` shim is `STREAM_SWITCH_MASTER_CONFIG_TILE_CTRL`; `0x3F250`/`0x3F114`/`0x3F00C`/`0x3F014`/`0x3F300`/`LOCK0_VALUE` are all as pinned; slot fields ID/MASK/ENABLE/MSEL/ARBIT = 0x1F000000/0x1F0000/0x100/0x30/0x7 and master MASTER_ENABLE/PACKET_ENABLE/DROP_HEADER/CONFIGURATION match the constants; the shim `Core` port raises the named KeyError. |
| I1 | **Fixed.** `repair(1)` removes column 1's DEFVAL-0 false red. The unplanted controls are `[]`. FT4b-x is red only through `late` under `both`, and green under `stream`. |
| I2 / (a) | **Partly fixed:** walked hops are checked against the decoded image only (`view`/`own`/`others`, never MLIR values). Extra fan-out is not checked (R2-I1). FT9 can go red (slot DEFVAL 0 → "no slot"). |
| I3 | **Fixed** for `A,B,A`/`A`/12-class. See R2-I3 for the device-side control. |
| I4 | **Fixed** (init and step throw; `run_engine` catch at `harness.h:780-783`). |
| I5 | **Fixed** in Global, `campaign.py` (the new tests are correct; `to=-1` with no summary also stops), `c_run1.sh` 0/3/4/5, Tasks 16-18 and `g3_llama_ab.py`. |
| I6 | **Fixed**: all eight `build/test/*` dirs exist; `lit` resolves via `env.sh` (`ironenv/bin/lit`). |
| I7 | **Fixed** (B must carry the trunk connect; candidate loop with an exact trace match, else stop). |
| I8 | **Not fixed** (R2-C1). The h9 copies are workable. The llama read-only rule turns into R2-C2. |
| M3 | **Fixed**: `journalctl -k -b -n 0 --show-cursor` prints a cursor (verified); amdxdna logs only `*ERROR*` lines, so the complaint grep does not fire on healthy runs. |
| other M | Adopted as stated; spot checks (M8, M9, M10, M11, M13, M15) are consistent with the code. |

The task interfaces are otherwise consistent:
- The test counts step correctly (T0+3 … +41, +42 after Task 9 Step 0's split).
- `Walk.chain`'s hop insertion point has `own`/`others` in scope.
- `image_diff` tolerates the extra `hops_ok` calls.
- `artifact_diff` compares only `.bin`/`.elf`, so Task 12's new seed JSON keeps `identical`.
- Tasks 15-17 consume `c9_pair.txt`, `c10_r20_all12.txt` and `g3_devrun.txt` as they are produced.
