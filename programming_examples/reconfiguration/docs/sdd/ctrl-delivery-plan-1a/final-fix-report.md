# Final fix wave report (after the whole-branch review of Plan 1a)

Status: DONE. Base db151e8f6 (tools suite 157 OK). Head 2e4b83b90 (tools suite 160 OK).
`T` = programming_examples/reconfiguration/19-ctrl-multicast-bench/tools. Raw evidence is in `$TMPDIR/ff/` and
`$TMPDIR/ff_*`.

## Commits (subject only, no trailer, pre-commit clean on each)
- a2e8c22ae reconfig: sync_sat -- remove the image-diff snapshot and dirty-key leftovers (item 4)
- 3b547fe07 reconfig: sync_sat -- a chain's packets see every chain in flight with it, pushed before or after (item 1)
- fabf18b0a reconfig: sync_model -- refuse a payload write into the shim BD range; state which BD words are read (items 2, 7)
- 918b78b43 reconfig: sync_sat -- a decoder or file error is an input error (exit 2), not a traceback (item 5)
- 014715179 reconfig: sync_sat tests -- hop verdict on a wrong-arbiter master and a mixed master value set (item 3)
- abe47b32b reconfig: sync_sat -- label the merged-sync token assumption (item 6, docstring)
- 51267df93 reconfig: cleanup spec revision 5 -- sync_sat preconditions of V2 and S2 (item 9)
- 2e4b83b90 reconfig: rung 19 README -- sync_sat checkpoint re-run; open rung 20 finding, scope and assumptions (items 6 README, 8)

## Item 1: in-flight value set is push-order dependent
Change (`$T/sync_sat.py`): `Walk.entry` now groups every control push's writes and computes its landing window
(`landing()`) before the walk. A new `_in_flight(p, window)` returns every push whose window overlaps p's, pushed
before or after it. `chain()` takes its `others` from `_in_flight`, and `land()` uses the same helper, so both are
symmetric. The `suspect` value set now comes from `self.vals(k, {}, others)`, so the third inline copy is gone.
The module docstring says a chain's packets see every chain whose window overlaps its own. The README tool
paragraph says so too.
`land()` is unchanged in effect. A push after p's landing sync has a >= s1, so it was never in the overlap set.
Test: `Registers.test_in_flight_values_do_not_depend_on_push_order`. B's last packet writes col-0 Mux 0x4000 then
0x4400, and A is in flight with it. The test asserts MUX-CLEARED for B-then-A and for A-then-B. Its control (B
without the transient) is GREEN.
RED on the pre-fix code (`$TMPDIR/ff/red1.txt`): B-then-A gives MUX-CLEARED. A-then-B gives
`AssertionError: Lists differ: [] != ['MUX-CLEARED']` at the A-then-B assertion. So on the old code the probe was
GREEN for A-then-B. GREEN after the fix (full suite OK).

## Item 2: refuse payload writes into the shim BD range
Change (`$T/sync_model.py`, `load_entry`): a control-payload write to row 0 with offset in [0x1D000, 0x1D200)
raises `SystemExit("<prj> <entry>: a payload write reaches the shim BD range at shim <col> 0x<addr> (packet n, id
pid): BD state the payload sets is not modelled")`. The module docstring's refusal list names it.
Test: `Model.test_payload_write_into_shim_bd_range_refused`. It copies the r17 column fixture and retargets the
first shim-bound payload packet's header address to 0x1D004 (BD 0 word 1). It asserts SystemExit matching
`sequence: .*shim BD range .*shim 0 0x1d004`.
RED before the fix (`$TMPDIR/ff/red2.txt`): `AssertionError: SystemExit not raised`. GREEN after.
The checkpoint re-run shows no shipped arm trips the new refusal: 154/154 still load and are GREEN.

## Item 3: two `_hop_verdict` unit cases
Added to `Hops.test_hop_verdict_unit`:
- a master with the right msel bit and arbiter 4 instead of 5 fails with "does not carry arbiter 5 msel 3";
- a master value set {good, msel-2 value} fails with the same reason.
These pass on the current code, which is correct here. Mutation evidence that they discriminate
(`$TMPDIR/ff/red3.txt`): with the arbiter check dropped from `_carries`, the wrong-arbiter case returns ""
(accepted). With the per-value loop replaced by "any good value suffices", the mixed case returns "" (accepted).

## Item 4: dead code from the revert
Removed `Walk(snap=...)`, `snap_keys`, the `dpush` counter and its image-diff comment, every `snap` call site, and
`self.dirty` with its writes. The Walk docstring is now one line. Behaviour is unchanged: the full suite ran OK with
only the then-uncommitted item-1 test failing, as expected (`$TMPDIR/ff/suite_f4.txt`). grep finds no remaining
`snap`, `dirty` or `dpush`.

## Item 5: decoder errors vs the exit-2 contract
Change (`$T/sync_sat.py` `main`): `sync_model.load` is now wrapped in
`except (SystemExit, ValueError, OSError, struct.error)`, which prints `sync_sat: input error: ...` and returns 2.
`struct.error` is included because `cdo_decode.decode` unpacks before its own length checks, and `struct.error` is
not a ValueError.
Test: `Overlap.test_cli_decoder_error_is_an_input_error`. It runs the CLI on two inputs: a fixture copy with one
word appended to the sequence TXN (the ValueError "1 words after the header's 138 ops"), and a missing .prj
(OSError). Each must give rc 2 with "input error" and no traceback.
RED before (`$TMPDIR/ff/red5.txt`): `AssertionError: 1 != 2 : Traceback ... ValueError: 1 words after the header's
138 ops`. GREEN after.

## Item 6: merged-sync assumption
The sync_sat docstring now says: "A sync with ncol or nrow > 1 (a merged sync) consumes one token per (col, row,
dir, chan) key it covers: an assumption V1's investigation must confirm before a green result counts for V1." The
README "Labelled assumptions" list has a matching **Merged syncs** bullet.

## Item 7: comment above `CRITICAL_BD_WORDS`
The comment now reads as follows. Words 0 and 7 are read. Word 1 (the address) matters only on the control path,
where require_known refuses any run-time-set word. Word 2 (the packet fields) is not read and is refused
conservatively. Words 3-6 are never read.
The module docstring and `_chain`'s docstring made the same wrong claim, that word 2 is read for packet routing,
so both were corrected to match.

## Item 8: README checkpoint section
- **Open finding** paragraph: on rung 20, the 12-class list dispatched in one hardware context (host mode since
  removed, `0533d6117`) timed out with a TDR at position 10, `main:gemv_ffn_rms`. This was on `c0_r20_off_ps0`'s
  writable copy, `h9_r20_off_ps0`, and positions 1-9 matched. sync_sat is GREEN on that list. The cause is
  unexplained (a host-mode bug, or cross-entry state outside the tool's domain), and it must be attributed before
  the tool gates V2 or V4.
- Dropped "every runlist a device step uses".
- Added the necessary-not-sufficient sentence. It points to the spec's scope table: G1's core-start class is G1's
  checker; V2's BD liveness is a written argument; queue/TCT depth and ERT packing are written arguments.
- The repeat-skip LOAD_PDI models are the "no overlay reload" model for V4, over the tracked register domain only.
  Locks, BDs, program memory and memtile state stay V4's own argument.
- The multi-value claim is now marked as an ad-hoc measurement, and I measured it again after item 1.
  `$TMPDIR/ff_multival.py` is a `sync_sat.Walk` subclass that records the largest value set in `settled` after
  every entry, for all four models and both passes, plus the image at the end of the walk. Driver:
  `$TMPDIR/ff_multival.sh`, output `$TMPDIR/ff_multival.txt`. It covered all 154 runs (same runlists): 154/154
  have max_set_entry_end=1, max_set_walk_end=1 and entry_ends_with_multi=0. The README states it per entry end,
  which is stronger than the old "ends the checkpoint" wording.
- All figures were updated: the new wall times, a 148-run rung total of 4:25, and the suite count of 160. The
  README now lists the three new falsifier or input tests by name.

## Item 9: spec preconditions (Revision 5 section, "Preconditions of later plans (not built yet)")
- V2: carry the teardown chain's pending writes into the next entry in the register layer, pass `carried` to the
  register layer's and `ordered_tokenless`'s `match_syncs`, and extend the overlap report across the boundary.
  Falsifier: a teardown write still in flight under the next entry's control packet must be RED. Until then a
  token-corrected teardown is RED (fails closed). The rung 20 12-class TDR must also be attributed first.
- S2: circuit-mode masters that select a slave port the prefix walks are not considered by the hop check. Extend
  the check, or make it part of S2's pre-device argument.

## Checkpoint re-run (Task 10 commands exactly, outputs prefixed `ff_` instead of `c10_`)
Driver: `$TMPDIR/ff_checkpoint.sh` (log `$TMPDIR/ff_driver.log`). It runs the rung loop over `$TMPDIR/c1_arms.txt`
with the same `ss()` and `rdir()`. It then runs the six llama arms under `xargs -P2` with `/usr/bin/time -v`,
read-only.
- Rung arms: **148/148 `rc=0 GREEN`**, findings=0 (`$TMPDIR/ff_rc_rungs.txt`). That is 70 rung 17-19 runs plus 6
  rung 20 arms x 13 (12 singles + the 12-class list in `sync_model.runlist` order). Every summary line is
  byte-identical to Task 10's `c10_rc_rungs.txt` (diff empty). All 148 overlap TSVs are empty. Rung phase wall
  time: 265 s.
- Llama: **6/6 `rc=0 GREEN`** (`$TMPDIR/ff_rc_llama.txt`). Each run has entries=322, tokenless_data=4706,
  unclosed=2393, tokenless_ctrl_ordered=0, unknown_words=32 and overlap=2. Each overlap TSV is byte-identical to
  Task 10's: 32 rows, the op9_Softmax lock 4/5 pair 0x1F040/0x1F050 at (0,2). Wall times:
  | arm | wall |
  |---|---|
  | ctrlpkt | 3:37.39 |
  | ctrlpkt_column | 2:09.75 |
  | ctrlpkt_span | 2:03.33 |
  | ctrlpkt_parallel | 3:08.19 |
  | ctrlpkt_parallel_column | 1:56.50 |
  | ctrlpkt_parallel_span | 1:52.36 |

  These are 1-15 s slower than Task 10. The fix does extra overlap work, and the host was shared with the multival
  measurement (4 jobs on 32 cores). The README records both conditions.
- No new RED on any shipped arm.

## Tests
- Full suite: `cd $T && XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools` gives
  `Ran 160 tests ... OK` (`$TMPDIR/ff/suite_final.txt`). That is 157 plus 3 new tests; item 3 extends an existing
  test.

## Self-review
- Item 1 changes the value sets `hops_ok` sees as well (it takes `others`). This is intended, because the hop
  check now also sees values from later-pushed overlapping chains. The shipped results did not move.
- The item 2 refusal is in `load_entry`, so it covers every trail and every walked tile at row 0. A shim-BD write
  from a host TXN was already refused separately.
- The ad-hoc measurement script lives in `$TMPDIR`, not the repo, since the README labels it ad hoc.

## Concerns
None beyond the recorded open finding (rung 20 12-class TDR, unattributed). It is in the README and the spec, and
it blocks the tool gating V2 or V4.
