# Review round 3: ctrl-delivery-plan-1a.md (d5819cbf5)

Reviewer: independent, read-only. Date 2026-09-25. No toolchain builds, device runs or repo edits. The scratch checks
ran under `tmp/r3rev/`, and the large copies were removed afterwards:
- `make all` on read-only copies of one build dir per rung;
- a directory-rename test on read-only dirs;
- the plan's `c_llama_stamp.py` under `llama_env.sh`;
- reading iron's `base.py`, `sequence.py` and `llama_npu.py` at cd256e3.

**Verdict: needs revision.** There is 1 Critical finding, and it is decision-level:
- It blocks execution. It fails closed, so it is not a safety problem, and it needs a one-line fix in two places.
- The revisions introduced it: the R2-C2 read-only llama dirs conflict with the plan's own `mv` of those dirs.

Everything else is Important or Minor. Neither the round-1 nor the round-2 dispositions need re-raising: they work,
with the exceptions noted below.

## Critical

**R3-C1. The read-only llama dirs cannot be moved, so Task 15 Step 6 and Task 18 Step 3 break (plan 360, 4151,
4165, 4331; Global 116-117; R2-m3 disposition).**
- Task 0 Step 4 runs `chmod -R a-w build_elf/$m` (360).
- Task 15 Step 6 then runs `mv build_elf/$m build_elf_c0/$m` (4151).
- Linux needs write permission on a *directory itself* to move it to a different parent, because its `..` entry
  changes. Verified: `mv` of an `a-w` dir to a sibling parent gives `Permission denied` (rc 1). A same-parent
  rename works, and so does `chmod u+w <top>` on the top dir alone before the move.
- In Task 15 Step 6 the loop continues past the failed `mv`s:
  - `llama_build_only.py` finds the read-only Task 0 baseline still in `build_elf/$m`, with a matching stamp, and
    compiles nothing ("compiled in" well under 600 s).
  - `stream_diff`/`--diff` get a missing `build_elf_c0/$m`.
  - `sync_sat --seed-required` runs on the *baseline*. A pre-G3 build has no seed, so it is RED.
  - `c_llama_stamp.py` still prints six `STAMP-OK` (on the baseline) and chmods it.
- The Expected checks (N > 600, IDENTITY, GREEN) catch this, so nothing ungated reaches the device. But G3 llama
  cannot proceed, and the six `STAMP-OK` lines mislead.
- Task 18 Step 3 has the same problem. `mv build_elf/<m> build_elf_g3/<m>` fails on the G3 dirs made read-only at
  4165. `g3_llama_ab.py`'s `point()` then calls `os.symlink` onto an existing directory, and `FileExistsError`
  raises in both the loop and the `finally`. There is no dispatch, and the A/B never runs.
- **Fix:**
  - Every such move becomes `chmod u+w build_elf/$m && mv build_elf/$m build_elf_c0/$m && chmod a-w
    build_elf_c0/$m`. The same applies to `build_elf_g3` in Task 18 Step 3. Only the top dir needs `u+w` (verified).
  - Alternatively, in Task 0 Step 4, move the rebuilt baselines to `build_elf_c0/<m>` *before* the chmod, and let
    `build_elf/<m>` be a symlink to them until Task 15 removes the symlinks.
  - Also restate R2-m3 ("changes no permission") to match.
  - Add a guard to Task 15 Step 6: `[ ! -e build_elf/$m ] || { echo "move failed"; exit 1; }` before the builds.

## Important

**R3-I1. Several device steps use shell variables that no earlier line in their shell sets (plan 3160-3178 vs
3224-3246; 4130 vs 4206-4213).**
- Task 9 Step 6 passes `ENTRIES=$A`, `$A,$B,$A`. Task 16 Steps 3-4 pass `$A`, `$B` and `$S`.
- `A B X` are read only inside Step 5's and Task 15's code blocks, and `S` is never assigned: Task 15 Step 4 only
  says "the first is `S`; ledger it".
- Step 6 is a separate block after the reboot-window ask, so it may well run in a new shell. There, `ENTRIES=` is
  empty and the Makefile then demands `ENTRY` (rc 2, exit 3, NOT RUN). That fails closed, but it is a sure stumble.
- For `$A,$B,$A` it gives `ENTRIES=,,`. That passes the Makefile's class check, because the `subst` loop is empty,
  and reaches the host as `--entries ,,`. The host's empty-list check has to catch it (rc 2 before the device
  opens). That also fails closed, but only through the host's check.
- **Fix:** open Task 9 Step 6 and Task 16 with `read A B X < $TMPDIR/c9_pair.txt; S=$(head -n 1
  $TMPDIR/g3_shared.txt)`, and echo them into the ledger.

**R3-I2. The read-only check in Task 0 Step 3 covers only rung 17. The one baseline that goes to the device is rung
18's (plan 263-268; Task 17 Step 2 at 4262-4290).**
- My scratch test copied one build dir per rung, each with every build file touched to a single time and made
  `a-w`. Command: `make ... all` with the arm's flags.
  - Rungs 17 and 19: first `rc=2`. Those old builds predate the `.aiecc_<elf>` flag stamp, so the `cmp` fails and
    `printf >` hits the read-only dir.
  - After writing the stamp with its make target and re-touching: `rc=0 steps=0`.
  - Rungs 18 (`pr_column_ps1`) and 20 (`u_off_ps0`, with `build_gen`/`build_single` copied): `rc=0 steps=0`.
  - So the scheme works on fresh, stamped builds, which Task 0 produces.
- But the only baseline dispatched on device is `c0_r18_*_ps1` (the campaign). A rung 18 difference would surface
  only in Task 17, as NOTRUN mid-campaign.
- **Fix:** in Task 0 Step 3, also run the no-op check on `c0_r18_off_ps1` and one `c0_r20_*`, each expecting
  `rc=0 steps=0`.

**R3-I3. Rung G3 dirs stay writable, unlike the llama G3 dirs (Global 121-124, Task 15 Step 1).**
- A `make all` that rebuilds in a `g3_` dir, for example after any later `ninja install` (rung 20's `union.elf`
  depends on `$(AIECC_BIN)`), replaces the gated build before `c_run1.sh` refuses it.
- It fails closed (exit 3, then re-gate), but the gated artifact is lost, and with it the `c0`/`g3` identity
  evidence.
- **Fix:** after Task 15 Step 3 passes, run `chmod -R a-w` on every `g3_*` rung dir. The same no-op property holds
  there. Say that any later rebuild goes to a new `g3b_` copy.

## Minor

- **m1 (4165).** `c_llama_stamp.py ... && chmod -R a-w build_elf/$m` skips the chmod when a stamp is bad, but the
  loop does not stop. Add `|| { echo "$m STAMP-BAD: stop"; exit 1; }`.
- **m2 (4168 region, Expected).** "`llama_gates.sh` gives deliver and reach PASS" is not what the script does:
  `llama_gates.sh` runs no `deliver` for `ctrlpkt_parallel` (only wormhole and reach). Either add it, or say that
  deliver covers five arms.
- **m3 (Global 142-143, Task 16 Step 1).** The reboot-window ask sits in Task 16 only. If Task 17 or 18 starts in a
  later session or after a pause, ask again. Add one line to each.
- **m4 (Task 0 Step 3).** Rebuilding a failed baseline after the chmod needs `chmod -R u+w c0_X` first. Say so, so
  that an executor rebuilding a dropped arm is not confused by a permission error.
- **m5 (Task 0 Step 4, 358).** Two `llama_build_only.py` processes share `llama_run/build` (the prefill context).
  It is cached today, but if it is stale, the two compile the same prefill artifacts concurrently. Either run the
  first arm alone, or check that `build/` is current first.
- **m6 (Task 18, general).** Iron's cache also depends on the mtimes of the amd-iron generator and kernel sources.
  An amd-iron checkout change between Task 0 and Task 18 would make both sides "stale". The read-only dirs turn
  that into a failed run with no dispatch, which is safe. Record the amd-iron HEAD in the ledger at Task 0 and
  check it before Task 18.

## Checks that hold

- **Read-only baselines (R2-C1).**
  - Verified as above on all four rungs, with fresh, stamped builds.
  - `cp -a` of an `a-w` dir followed by `chmod -R u+w` works (Task 9 Step 4).
  - `.DELETE_ON_ERROR` cannot delete inside an `a-w` dir, so a failed rebuild overwrites nothing.
  - The rung hosts write only `--samples` (`harness.h:682`); rung 18's `test.cpp` has no other writes.
  - The campaign's extra `WARMUP`/`ITERS` enter no stamp.
  - Nothing edits `common/*.h`, `common.mk` or rung 18's sources, so `c0_r18` stays fresh through Task 17.
- **Iron options stamp (R2-C2).**
  - The plan's expected list matches `base.py`. `_full_elf_aiecc_options` is the reconfig options, then
    `shlex.split(AIECC_EXTRA_FLAGS)`, then `artifact.extra_flags`, then the trace flag. The script checks this
    prefix and then byte equality with the Task 0 reference, which covers the tail.
  - I ran the script. On `ctrlpkt_parallel_span` it gives `want=[--reconfig-method=ctrlpkt,
    --ctrlpkt-parallel-shims, --ctrlpkt-multicast=span, --get-scratchpad-parameters, --dump-intermediates]`. It is
    `STAMP-BAD` on today's stamp-less dir and `STAMP-OK` on a matching stamp.
  - Iron writes the stamp only inside a compile (`base.py:763-775`, after `stamp.unlink`). A cache hit writes
    nothing, so exporting the flag on runs avoids any rebuild.
  - `compile()`'s `mkdir(parents, exist_ok)` succeeds on existing dirs under an `a-w` parent (verified).
  - A forced recompile in a read-only dir fails at its first write, before any dispatch.
  - `AIECC_EXTRA_FLAGS` affects only full-ELF builds, not prefill.
- **Single-destination hop check and FT9b (R2-I1).**
  - The extra masters are every `master_regs(tt)` offset not in the walked set.
  - `_carries` requires enable, packet mode, the arbiter and the msel bit, over every possible value.
  - The unit cases cover both an extra master on the same msel (red) and one on a different msel (green).
  - The FT9b plant appends an enabling CDO write at the first hop.
  - The `DROP_HEADER` rule is correct for control packets.
  - `WALK` findings are kept even for walks that reached some tile.
  - The scope claim ("a master on a tile the walk never reaches cannot carry the packet") follows, because the check
    runs at every walked hop.
- **Task 9 Step 6 order (R2-I2, R2-I3).** The steps run in this order:
  1. the reboot-window ask;
  2. `ENTRIES=$A`;
  3. `ENTRY=$A`;
  4. `A,B,A` on `off_ps0`, then the other five arms, serial first;
  5. the 12-class list on all six.
  - Every one of these lists is sync_sat-checked on the same six builds in Step 5, with `wormhole` on the three
    shim-parallel arms.
  - `c_run1.sh` classifies correctly. The harness prints `N timeout(s)` only when N > 0 (`harness.h:840-841`), so a
    PASS is never taken for exit 4.
- **Counts.**
  - The tests step to T0 + 44.
  - Device runs: Task 9 has 14 (1 + 1 + 6 + 6), Task 16 has 6, the rung 18 campaign has 60 (6 × 10), and the llama
    A/B has 60 (3 × 2 × 10).
  - There are 13 llama builds.
  - Disk: about 500 GB peak in Task 0 Step 4 before `build_elf_pre_stamp` is removed, then about 550 GB in Task 15,
    against 1.4 TB free.
