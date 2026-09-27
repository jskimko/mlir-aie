# Spot-check: round-3 fix round (plan `b27e2e512` against review `plan-1a-review-r3.md`)

**R3-C1 (read-only llama dirs cannot move).** ADDRESSED. Task 15 Step 6 (:4188-4191) and Task 17 Step 3
(:4394-4399, the same pattern under the "First move the three G3 dirs aside" text at :4390-4400) both now do
`chmod u+w <dir> && mv ... && chmod a-w <dest>` followed by an `[ ! -e src ] && [ -d dest ] || { echo ...; exit 1;
}` assert. `g3_llama_ab.py`'s `point()` at :4433-4436 refuses (`SystemExit`) if `build_elf/<m>` is still a real
directory. R2-m3 restated at :4407-4410 ("the script itself changes no permission... there is no mode to
restore"). Tested the exact sequence on an empty scratch tree under `tmp/spot3/`: the fixed sequence moves a
read-only dir cleanly and the destination stays `a-w` (write into it correctly refused); a repro of the *old* bug
(bare `mv` on an `a-w` dir with no prior `chmod u+w`) reproduces `Permission denied`, and the assert correctly
flags it as a failed move. Scratch tree removed after the test.

**R3-I1 (unset shell variables).** ADDRESSED. Task 9 Step 6 (:3273-3280) and Task 16 Step 1 (:4237-4247) both open
with `read A B X < $TMPDIR/c9_pair.txt` (and Task 16 adds `S=$(cat $TMPDIR/g3_S.txt 2>/dev/null)`), echo into the
ledger, and stop on an incomplete pair. Task 15 Step 3 (:4097-4098) reads the pair itself rather than inheriting
it. Task 15 Step 4 (:4166-4169) writes `S` to `$TMPDIR/g3_S.txt` before Task 16 reads it — write-before-read order
confirmed (:4166 precedes :4242 in task order). `c9_pair.txt` is itself written earlier, at Task 9 Step 4 (:3177),
before every read site.

**R3-I2 (read-only check only on rung 17).** ADDRESSED. Task 0 Step 3 (:322-330) now runs the no-op `make all`
check on `c0_r17_c2_off_ps0`, `c0_r18_off_ps1` (named in-line as "the one baseline that is dispatched on device")
and `c0_r20_off_ps1` — matches the disposition and the reviewer's fix exactly.

**R3-I3 (G3 rung dirs stay writable).** ADDRESSED. Task 15, after Step 3's gates pass (:4120-4131), runs
`chmod -R a-w` on every `g3_$name` dir; text notes a no-op `make all` still passes there and any intended rebuild
goes to a new `g3b_` copy that is re-gated. Consistent with the R2-C1 no-op proof already established for `c0_`
dirs.

**m1 (stamp loop doesn't stop on bad stamp).** ADDRESSED at :4206 — `chmod -R a-w build_elf/$m || { echo "$m
STAMP-BAD: stop"; exit 1; }`.

**m2 (`llama_gates.sh` deliver claim).** ADDRESSED. :4207 runs `deliver.py` separately for `ctrlpkt_parallel`;
Expected text at :4219-4221 states `llama_gates.sh`'s deliver covers five arms and all six arms must PASS overall.

**m3 (reboot ask only in Task 16).** ADDRESSED. Task 17 Step 1 (:4296-4298) and Task 18 Step 1 (:4356-4357) both
add "ask again if this task starts in a later session... or after a pause."

**m4 (rebuilding a dropped baseline after chmod).** ADDRESSED at :329-330 — states `chmod -R u+w <rung
dir>/c0_<name>` first, `chmod -R a-w` again after rebuild.

**m5 (shared prefill context race).** ADDRESSED. Task 0 Step 4 (:363-365) builds the first arm alone, then the
other five with `xargs -P2`. Task 15 Step 6 (:4193-4194) does the identical thing.

**m6 (amd-iron checkout drift).** ADDRESSED. Task 0 Step 4 (:361, :373-376) records amd-iron's HEAD and dirty-file
count and states Task 18 must check it. Task 18 Step 1 (:4358-4361) checks `HEAD` equality against
`c0_amd_iron_head.txt` and stops otherwise.

## New problems found

1. **Minor, Global Constraints :115-132 ("Baseline directories are read-only").** This section explicitly lists
   `c0_*` dirs, llama baselines, and "the G3 llama dirs once Task 15 has gated them" as read-only, but was not
   updated to mention that Task 15 (R3-I3, :4120-4131) now also freezes the rung `g3_*` dirs. Purely a documentation
   omission in the summary section — the operative step text is correct and the behavior does not contradict
   anything, but a reader skimming only Global Constraints would miss that G3 rung dirs are frozen too.

2. **Minor, Task 18 Step 1 :4358-4361.** Prose says to check amd-iron HEAD "with a clean working tree," but the
   shown bash line only asserts HEAD equality — it does not gate on `git status --short` being empty the way it
   asserts HEAD. This mirrors Task 0's own style (dirty-count is recorded, not asserted, at :361/:373), so it is
   consistent with existing plan idiom rather than a new contradiction, but the clean-tree half of the check is not
   actually enforced by the code shown.

Neither is blocking: both fail closed already (a stray writable g3_ dir would just mean Task 17/18's own checks
still work as designed; a dirty amd-iron tree with unchanged HEAD is an edge case the plan's other stamp/hash
checks would still catch before dispatch).

**Verdict: ready to execute.**
