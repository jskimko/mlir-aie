# Task D report -- code only (Steps 1-5; Steps 6-10 NOT done)

## Scope executed

Steps 1-5 of Task D (rung 18 ctrlpkt data-only floor: `DATA=1`, `DATA_ENTRY`,
host `--data-entry`; `sbx_model.design_device` reading split-off part
entries). Steps 6-10 (build the controller ELFs, gates, device run, records,
commit-after-device) are explicitly out of scope for this pass and were not
attempted -- no device command, no `p1d_`/`dt_` build dirs were created, no
README edits, no ledger entry.

## Makefile line-number note

Tasks B and C changed the rung 18 Makefile after the plan/brief were written:
B added `sort_tag` (`_sort`), C renamed the serial tag `_par` -> `_ser`
(`ser_tag`). The brief's line anchors (`:116-119`, `:146`, `:173-175`) are
stale; current locations (pre-edit) were `mcast_flag` line 115, `overlay_sel`
line 119, `elf_tag` line 151, `run_args` last line 198. I placed the new code
at the same *semantic* spots the brief describes (right after `mcast_flag`,
folded into `overlay_sel`, appended to `elf_tag`, appended to the last line of
`run_args`) and kept `elf_tag`'s existing tag order, appending `$(data_tag)`
last: `$(tag)$(ser_tag)$(bw_tag)$(mcast_tag)$(sort_tag)$(data_tag)`.

## Step 1: pre-edit host commands (BEFORE any edit)

Ran exactly the brief's Step 1 command against the (unmodified) Makefile,
`make -n` only, before touching any file:

```
cd 18-reconfig-scaling; for n in off_ps0 off_ps1 column_ps0 column_ps1 span_ps0 span_ps1; do f=$(grep " r18_$n " $TMPDIR/p1_arms.txt | cut -d' ' -f3-)
  make -n BUILDDIR=p1c_r18_$n $f run 2>/dev/null | grep -F '&& ./test.exe' > $TMPDIR/p1d_cmd_before_$n.txt; done; cd ..; wc -l $TMPDIR/p1d_cmd_before_*.txt | tail -n 1
```

Result: `6` (expected). Saved files:
- `$TMPDIR/p1d_cmd_before_off_ps0.txt`
- `$TMPDIR/p1d_cmd_before_off_ps1.txt`
- `$TMPDIR/p1d_cmd_before_column_ps0.txt`
- `$TMPDIR/p1d_cmd_before_column_ps1.txt`
- `$TMPDIR/p1d_cmd_before_span_ps0.txt`
- `$TMPDIR/p1d_cmd_before_span_ps1.txt`

(These are reused verbatim by Step 6's cmd-same check, which is out of scope
here.)

## Step 2: the failing test (RED)

Added `DesignDevice.test_part_entry_loads_its_parent_design_device` to
`$T/test_tools.py` (after `test_ambiguous_design_device_fails_naming_candidates`,
before class `SerialSync`), verbatim from the brief. Ran it alone against the
unmodified `sbx_model.design_device`:

```
SystemExit: no runtime sequence 'config_1_cfg' in the main device
```

Exactly the expected RED message.

## Step 3: `design_device` fix (GREEN)

Replaced `sbx_model.design_device` with the brief's version: a part entry
(`PARTS = ("_cfg", "_data", "_clr")`, already defined at `sbx_model.py:238`
from earlier work) that has no sequence of its own in `npu_materialized.mlir`
falls back to its base entry's sequence and reports that entry's design
device; a truly-unknown suffix (`_bogus`) still raises `SystemExit` (base is
`None`, so the original exception re-raises).

- New test alone: PASS.
- Full `DesignDevice` class (4 tests): PASS.
- Full tools suite: 174 OK (173 + 1 new).
- `sync_sat.py` on `fl_col8` with `--entries sequence_cfg,sequence_data,sequence_clr`:
  `rc=0`, `sync_sat: GREEN entries=3 findings=0 tokenless_data=24
  tokenless_data_unclosed=24 tokenless_ctrl_ordered=0 unknown_words=0
  overlap=0` -- log at `$TMPDIR/p1d_fl_col8_ss.log`.

## Step 4: the Makefile

After `mcast_flag`, added the `DATA`/`DATA_ENTRY` knob block verbatim from the
brief (comment + `DATA ?= 0`, `DATA_ENTRY ?= $(DATA)`, `data_on`,
the `METHOD=ctrlpkt` guard via `$(error ...)`, `data_flag`, `data_tag`).
`overlay_sel` now folds in `$(data_flag)`; `elf_tag` appends `$(data_tag)`
last; `run_args`'s last line appends
`$(if $(filter-out 0,$(strip $(DATA_ENTRY))), --data-entry 1)`; the "Arms"
comment block gained the brief's `DATA` line.

Verified with `make -n` (no BUILDDIR write, scratch `/tmp/nope*` dirs only,
never touching any tracked build dir):
- `DATA=1` on a ctrlpkt off/ps0 arm: `overlay_8_ctrlpkt_n16_ser_data.elf`,
  `--data-only-entries` present in the aiecc line.
- `METHOD=write32 DATA=1`: `Makefile:130: *** DATA=1 needs METHOD=ctrlpkt...
  Stop.` (the make error fires).
- `DATA=1` with default `DATA_ENTRY` (defaults to `DATA`, i.e. 1): `run`
  target's `./test.exe ...` line carries `--data-entry 1`.
- `DATA=1 DATA_ENTRY=0`: no `--data-entry` on the run line.
- No `DATA`: flag/tag text is unchanged from before this knob (byte-identical
  strings, confirmed by inspection of the `make -n` aiecc line).

## Step 5: the host (`test.cpp`)

Applied the brief's edits verbatim:
- Usage synopsis: `[--data-entry D]` and the new `D` line.
- After `wholectx` is computed: refuse `--data-entry` under `wholectx` with
  `return 2` (this code sits in `int main`, so the early return is valid).
- After `k_cfg` declaration: `k_part_cfg`/`k_part_clr` vectors and the
  `timed_name` lambda.
- `measure_init`: `k_cfg.emplace_back(*context, timed_name(i));` and, after
  `setup_us`, before the `!ki` check, the untimed `k_part_cfg`/`k_part_clr`
  lookup loop.
- `rpt.lat_detail`: now captures `&cfg` and reports `main:config_i_data` vs
  `main:config_i`.
- The step's `b.measure("run", ...)` block: wrapped with the `part(...)`
  helper (using `b.require`, matching rung 17's existing pattern in
  `common/harness.h:726/737` and `17-whole-array-matmul/test.cpp`), dispatched
  untimed before/after the timed run when `cfg.data_entry`.

`Config::data_entry` and `--data-entry` argument parsing already existed in
`common/harness.h:221,279-280` (from earlier rung-17 DATA work) -- no harness
change needed.

Verification:
```
clang -std=c++17 -fsyntax-only -I/opt/xilinx/xrt/include 18-reconfig-scaling/test.cpp; echo rc=$?
```
gave `rc=0` (clean, no warnings printed), both before and after `pre-commit`'s
`clang-format` hook reflowed a couple of lines (comment wrap, ternary
indentation -- no semantic change; re-verified with a second `-fsyntax-only`
pass after the reformat, still `rc=0`). No `test.exe` was linked or run (not
required by the brief's Step 5 gate; scope note allowed a scratch-BUILDDIR
compile only "if needed", and the syntax check alone satisfied the gate).

## Tests / suite

- `test_tools.py` full run: **174 OK** (173 before Task D + the 1 new
  `test_part_entry_loads_its_parent_design_device`).
- `pre-commit run --hook-stage pre-push` on the 4 changed files: PASS (one
  `clang-format` auto-fix applied and re-verified, everything else green).

## Files touched

- `programming_examples/reconfiguration/18-reconfig-scaling/Makefile`
- `programming_examples/reconfiguration/18-reconfig-scaling/test.cpp`
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/sbx_model.py`
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_tools.py`

Not touched (Step 9, out of scope): rung 18 README, rung 19 README, ledger.

## Concerns / deviations

- Makefile line anchors in the brief were stale (see note above); semantics
  preserved, and I recorded exactly what I did instead of the brief's line
  numbers. No behavioral ambiguity: the brief's code blocks were used
  verbatim, only their insertion points were re-derived from the current
  file.
- No device command was run; no controller-side ELF (`p1d_`/`dt_`) was built.
  Steps 6-10 remain entirely for a later pass.
- `git diff` shows `test.cpp`'s comment/ternary reflowed by the pre-commit
  `clang-format` hook (whitespace/wrap only); flagged per the harness's
  "note when a change looks unexpected" convention even though this one is
  routine and expected from running the hook.
