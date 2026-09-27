# Task 10 report: `sync_sat.py` checkpoint on every shipped arm and llama

## What changed since the brief (applied per the dispatch's rulings)
- G3 is dropped; Tasks 9 and 11-18 are withdrawn. This checkpoint gates the kept Revision-5 items (V2, G1, S2, V4,
  V1), not G3.
- `sync_sat.py` no longer has a seed cross-check, image diff or `stream_diff.py`; its CLI has no `--seed-required`
  or `--diff`. Confirmed by reading `main()` (`programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sync_sat.py:683-714`):
  args are `prj`, `--entries`, `--rules`, `--overlap`, `--trace`; the GREEN summary line has no `seed=` field.
- Rung 20: ran the 12 singles + the ordered 12-class list per arm (13 runs/arm), dropped the A,B,A runs and the
  `ALL12-SAME` check (G3-only).

## Step 1: rung arms (76 arms, `$TMPDIR/c1_arms.txt`)
Command run (adapted from the brief per ruling 1 -- no A,B,A, no ALL12-SAME):
```
grep -v '^#' $TMPDIR/c1_arms.txt | while read rung name flags; do
  prj=$(ls -d $(rdir $rung)/c0_$name/*.prj)
  if [ "$rung" = 20 ]; then
    all=$(python3 -c "...; print(','.join(sync_model.runlist('$prj')))")
    for cls in ${all//,/ }; do ss $prj $cls ${name}_$cls; done
    ss $prj $all ${name}_ALL12
  else ss $prj "" $name; fi
done > $TMPDIR/c10_rc_rungs.txt
```
Result: 70 single-runlist runs (rungs 17-19) + 78 rung-20 runs (6 arms x 13) = **148 runs, 148/148 `rc=0 GREEN`,
findings=0, overlap=0 on every single run.** Full output: `$TMPDIR/c10_rc_rungs.txt`.

## Step 2: llama arms (six, background, two at a time)
`$TMPDIR/llama_run/build_elf/<m>/fused_op_fused.mlir.d` (read-only), per ruling 2. Output: `$TMPDIR/c10_rc_llama.txt`.

```
ctrlpkt_column          rc=0 GREEN entries=322 findings=0 tokenless_data=4706 tokenless_data_unclosed=2393 unknown_words=32 overlap=2
ctrlpkt                 rc=0 GREEN entries=322 findings=0 tokenless_data=4706 tokenless_data_unclosed=2393 unknown_words=32 overlap=2
ctrlpkt_span            rc=0 GREEN entries=322 findings=0 tokenless_data=4706 tokenless_data_unclosed=2393 unknown_words=32 overlap=2
ctrlpkt_parallel_column rc=0 GREEN entries=322 findings=0 tokenless_data=4706 tokenless_data_unclosed=2393 unknown_words=32 overlap=2
ctrlpkt_parallel        rc=0 GREEN entries=322 findings=0 tokenless_data=4706 tokenless_data_unclosed=2393 unknown_words=32 overlap=2
ctrlpkt_parallel_span   rc=0 GREEN entries=322 findings=0 tokenless_data=4706 tokenless_data_unclosed=2393 unknown_words=32 overlap=2
```
**6/6 GREEN.** Wall times (`/usr/bin/time -v`, `$TMPDIR/c10_time_llama_<m>.log`): ctrlpkt 3:22.69, ctrlpkt_column
1:56.84, ctrlpkt_span 1:57.44, ctrlpkt_parallel 3:06.93, ctrlpkt_parallel_column 1:54.86, ctrlpkt_parallel_span
1:50.53. `tokenless_data`/`tokenless_data_unclosed` (4706/2393) match the audit's per-token figures exactly on
every arm.

Overlap check (`grep -P '^op9_Softmax\S*\t0\t2\t0x1f0[45]0'`): the op9_Softmax lock 4/5 addresses appear on every
arm, 16 occurrences each (32 rows), `cut -f2-4 | sort -u | wc -l` = 2 distinct addresses on every arm. No other
address appears (in particular 0x1400 does not, confirming it is host-written but not payload-written, so not an
overlap).

## Step 3: decide
All green everywhere -- no RED, so no finding to root-cause and no G3-style "stop the plan" branch. Wrote
`$TMPDIR/c10_table.txt` (154 rows: 148 rung + 6 llama, all GREEN, with entries/tokenless_data/
tokenless_data_unclosed/tokenless_ctrl_ordered/overlap per row).

## Step 4: overlap lists scoped in writing
- Every rung 17-20 arm/runlist: empty (0 addresses across all 148 runs).
- Every llama arm: exactly the `op9_Softmax` core-lock-4/5 pair (0x1F040/0x1F050, col 0, row 2; 0x21F040/0x21F050
  full-address form), written by the host after the config payload's own zero-then-init of the same locks
  (`AIERT.cpp:681-711`). This is the FT4b-x race class, live in shipped code: MMIO and stream packets are unordered
  on hardware, so nothing shows the payload's lock-4 init lands before the host's RTP-lock set; if it does not, the
  core waits and the output sync hangs. It rests on the stream-landing assumption plus the enable epoch's extra
  drain and host round trip between the config drain and the RTP writes.
- Recorded that **G1** (removes the enable epoch) and **V2** (moves the entry boundary) must address this lock pair
  in their own pre-device argument, since both shrink or remove that slack.
- Known coverage limit recorded: every shipped build carries exactly one LOAD_PDI, so the tool's four LOAD_PDI
  models cannot diverge on any shipped arm; no register in any of the 154 runs ends with more than one possible
  value in its tracked image.

Full detail in `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`, new section
"`sync_sat.py` checkpoint".

## Step 5: record and commit
- Rung 19 README, new section "`sync_sat.py` checkpoint" (current-state prose, no task/review IDs): tool
  inputs/rules/models paragraph; the FT1, FT1b, FT1c, FT2, FT3, FT4a, FT4b-x, FT4b-s, FT6, FT7, FT8, FT9, FT9b
  falsifier list, each with its `test_sync_sat.py` test name (FT5 noted as removed with G3); per-arm counts
  (148/148 rung GREEN broken out by rung, 6/6 llama GREEN with the table above); the overlap lists and their
  written scope; the known coverage limit; the four labelled assumptions (stream landing by drain, host MMIO vs
  payload, DEFVAL initial image, tokens surviving command boundaries); the `input_physical.mlir` intermediate read
  and the hop-presence/`WALK` mechanism.
- `pre-commit run --hook-stage pre-push --files programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md`:
  clean (all applicable hooks Passed, rest Skipped -- no files of their type).
- Committed `db151e8f6 reconfig: rung 19 README -- sync_sat checkpoint on every shipped arm and llama` (subject
  only, no trailer; 1 file changed, 94 insertions).
- Appended `## Task 10` to `$TMPDIR/c_ledger.md`.

## Self-review
- Confirmed via `main()`'s source that the removed CLI surface (`--seed-required`, `--diff`) is in fact gone, not
  just undocumented, before relying on the ruling.
- Confirmed FT5 has no corresponding test in `test_sync_sat.py` (removed with G3), so it is left out of the
  falsifier list rather than reported as still gated.
- Ran the full offline tools suite once (`XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m
  unittest test_tools`) as a health check: 157 tests OK, no failures -- includes every FT1-FT9b unit test cited in
  the README.
- Verified the rung run count (148) and the "70 non-rung-20 + 6x13" breakdown arithmetically against
  `c1_arms.txt`'s 76 lines (70 non-rung-20, 6 rung-20) before writing it into the record.
- No RED anywhere, so no user ruling on a finding is outstanding; the only "decision" surface left is the standing
  one already scoped in writing (G1/V2 must carry the Softmax lock argument pre-device), not a new one this task
  raises.

## Concerns
None. All shipped arms and all six llama arms are GREEN; the one known live overlap instance (llama's op9_Softmax
RTP locks) was already anticipated by the spec and is scoped in writing here, not a new surprise.
