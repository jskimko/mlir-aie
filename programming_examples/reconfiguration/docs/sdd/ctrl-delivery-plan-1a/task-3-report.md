# Task 3 report: regmap.py -- register map and controller-id rule

## What was implemented

Created `$T/regmap.py` (T = `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools`) exactly per
the brief's code (Step 3), parsing `third_party/aie-rt/driver/src/global/xaie2pgbl_params.h` for register
offsets/fields/DEFVALs and `lib/Dialect/AIE/IR/AIETargetModel.cpp` for `kValidTileIds`. Added the brief's
`RegMap` test class to `$T/test_sync_sat.py` (with `import regmap` added next to the existing `import txn_decode`).

No deviation from the brief's code was made. Every offset, field name, and register count in the brief was
independently verified against the current pinned source before accepting it (see "Source verification" below);
none disagreed, so there was nothing to correct.

## Source verification (brief vs. source, since the source is the stated authority)

Checked directly in `third_party/aie-rt/driver/src/global/xaie2pgbl_params.h`:
- `XAIE2PGBL_NOC_MODULE_MUX_CONFIG 0x1F000` (:19156), `..._DEMUX_CONFIG 0x1F004` (:19176) -- match.
- `..._DMA_MM2S_0_TASK_QUEUE 0x1D214` (:18768) -- match.
- `..._DMA_S2MM_0_CTRL 0x1D200`, `..._DMA_S2MM_1_CTRL 0x1D208`, `..._DMA_MM2S_0_CTRL 0x1D210`,
  `..._DMA_MM2S_1_CTRL 0x1D218`, and their `_TASK_QUEUE` registers at `+4` -- match `shim_ctrl`/`shim_queue`'s
  formula (`shim_ctrl(1,0)=0x1D210`, `shim_queue(0,1)=0x1D20C`).
- `MUX_CONFIG`'s four `SOUTH{2,3,6,7}` fields (LSB/MASK/DEFVAL) -- match (`SOUTH3` mask `0xC00`, all DEFVAL 0).
- `PL_MODULE_STREAM_SWITCH_MASTER_CONFIG_TILE_CTRL 0x3F000` (:12557), `..._SLAVE_CONFIG_SOUTH_3 0x3F114`
  (:13057), `..._SLAVE_SOUTH_3_SLOT0 0x3F250` (:13753) -- match.
- `MEMORY_MODULE_LOCK0_VALUE 0x1F000` -- match (confirms the (col,row,tile-type,offset) collision the spec
  calls out: shim `MUX_CONFIG` and core `LOCK0_VALUE` share the bare offset 0x1F000 but live in disjoint tile
  types, so `registers("shim")` and `registers("core")` never collide).
- `CORE_MODULE_STREAM_SWITCH_MASTER_CONFIG_TILE_CTRL 0x3F00C` (:3691), `..._SOUTH0 0x3F014` (:3731),
  `..._SLAVE_NORTH_1_SLOT0 0x3F300` (:5927) -- match.

Checked directly in `lib/Dialect/AIE/IR/AIETargetModel.cpp:100-152`:
- `kValidTileIds[4][6]` literal values -- match (`[0] = {15, 26, 27, 29, 30, 31}`), so
  `controller_id(3,0)=15` and `controller_id(5,2)=27` both resolve via `ids[0][row]` (column-wise mode ignores
  `col` for the lookup, matching `getTileToControllerIdMap`'s `tileIDMap[{col,row}] = validTileIds[0][row]`
  branch, which itself does not bounds-check `col` against the 4-column table when `columnWiseUniqueIDs` is
  true -- brief's code correctly mirrors that).
- rows > 6 branch: `unusedPacketIdFrom` is reset to 0 at the top of every column's loop (line 146-147) whenever
  `columnWiseUniqueIDs` is true, and the >6-rows branch is only reachable with `columnWiseUniqueIDs == true`
  (enforced by the `assert`, non-column-wise falls through to `report_fatal_error`'s message only in the <=6
  branch). Since the counter resets every column, the id assigned to `(col, row)` is simply `row` --
  matching the brief's `return row`. Verified against `regmap.controller_id(1, 7, rows=8) == 7`.

No disagreement found between brief and source. Register counts also match the brief's claimed totals exactly:
`shim 446, core 696, mem 734` registers, 0 collisions (spot-checked by direct count in a REPL against `registers()`).

## RED evidence

```
$ mv regmap.py <tmp>; XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
...
  File ".../test_sync_sat.py", line 18, in <module>
    import regmap
ModuleNotFoundError: No module named 'regmap'
FAILED (errors=1)
```
(module restored immediately after)

## GREEN evidence

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
----------------------------------------------------------------------
Ran 86 tests in 5.5s
OK
```
T0 (75) + 11 = 86, matching the brief's Step 4 expectation exactly (Task 1 brought T0 to 78, Task 2 to 81, this
task's 5 new `RegMap` tests bring it to 86).

## pre-commit

`pre-commit run --hook-stage pre-push --files programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/regmap.py programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py`

First run: `black` reformatted both files (wrapped a few multi-line tuple/dict literals and the module
docstring's closing `"""` onto its own line -- no logic changes). Second run: all hooks Passed (black, REUSE
compliance, copyright notice format, etc.). Re-ran the full tools suite after the reformat: still 86 OK, confirming
black's changes were purely cosmetic.

## Files changed
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/regmap.py` (new)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py` (added `import regmap`
  and the `RegMap` test class)

## Self-review
- Every function in the "Produces" list from the brief's interface section is present: `tile_type`, `registers`,
  `reg_mask`, `fields`, `defval`, `is_switch_reg`, `master_reg`, `slave_cfg_reg`, `slot_regs`, the packet-switch
  field constants, `master_regs`, `rows_of`, `MUX`/`DEMUX`/`QUEUE_TOKEN`/`QUEUE_START_BD`/`CONTROLLER_ID_MASK`,
  `shim_ctrl`, `shim_queue`, `controller_id`.
- `master_reg("shim", "Core", 0)` raises `KeyError` naming `STREAM_SWITCH_MASTER_CONFIG_AIE_CORE0` (a shim tile
  has no core port) -- verified by the test, per the brief's "they raise KeyError, naming the register, for a
  port the tile type does not have."
- Comments in the committed file avoid plan-task/review IDs and history references, per the controller ruling in
  `implementer-common.md`.
- No test was loosened or skipped to make it pass; all values came from a direct read of the pinned source.

## Concerns

None found. Brief's code matched the source everywhere checked; register counts and every specific offset/field
value verified independently against the header and target-model source rather than trusted from the brief
text alone.

## Commit

`reconfig: regmap -- npu2 register map (aie-rt header) and the controller-id rule`

---

# Fix round 1: classify field macros by structure, not suffix

## Finding addressed

Review Critical: `_full()`'s guard `not k.endswith(SUFFIX)` (SUFFIX = `("_LSB", "_MASK", "_WIDTH", "_DEFVAL",
"_MSB")`) excluded any macro whose *own name* happens to end in one of those strings, not just genuine
`<base>_<suffix>` attribute macros. `XAIE2PGBL_NOC_MODULE_INTERRUPT_CONTROLLER_2ND_LEVEL_MASK` (offset 0x15000,
`xaie2pgbl_params.h:16256-16262`) is a real register -- its base name literally ends in `_MASK` -- with its own
`_WIDTH` (32), its own `_MASK` (0xFFFF), and a real field `IRQ_MASK_A`. The blanket suffix check dropped it from
`registers("shim")` entirely, silently falling back to the unknown-register defaults for `reg_mask`/`fields`/
`defval`.

## Fix

Replaced the name-based guard with a structural one. Added `_is_suffix_macro(k, d)`:

```python
def _is_suffix_macro(k, d):
    """k is a register's or field's own _LSB/_MASK/_WIDTH/_DEFVAL/_MSB attribute -- not itself a register, even
    when its name happens to end in one of those strings -- only if stripping the suffix leaves the name of a
    register or field that is itself defined (has its own _WIDTH)."""
    return any(k.endswith(s) and k[: -len(s)] + "_WIDTH" in d for s in SUFFIX)
```

`_full()`'s guard changed from `not k.endswith(SUFFIX)` to `not _is_suffix_macro(k, d)`. This decides "is k a
suffix/attribute macro of some shorter, actually-defined register or field" by checking that `k`'s
suffix-stripped base itself has its own `_WIDTH` companion (the same marker the rest of the module already uses
to recognize a real register/field) -- not by pattern-matching `k`'s tail alone. A register's own `_WIDTH` and
`_MASK` macros (e.g. `..._MASK_WIDTH`, `..._MASK_MASK`) and a field's own `_LSB`/`_WIDTH`/`_MASK`/`_DEFVAL`
macros still correctly resolve to `True` (their stripped base -- the register's or field's own full name -- has
a `_WIDTH` macro), while a register whose own name coincidentally ends in a suffix string, but whose
suffix-stripped remainder is not itself a defined entity, correctly resolves to `False` and is kept as a
register.

Diff (`regmap.py`):
```
+def _is_suffix_macro(k, d):
+    """k is a register's or field's own _LSB/_MASK/_WIDTH/_DEFVAL/_MSB attribute -- not itself a register, even
+    when its name happens to end in one of those strings -- only if stripping the suffix leaves the name of a
+    register or field that is itself defined (has its own _WIDTH)."""
+    return any(k.endswith(s) and k[: -len(s)] + "_WIDTH" in d for s in SUFFIX)
+
+
 @functools.lru_cache(maxsize=None)
 def _full(tt):
     ...
             if (
                 k.startswith(p)
-                and not k.endswith(SUFFIX)
+                and not _is_suffix_macro(k, d)
                 and k + "_WIDTH" in d
                 and k + "_LSB" not in d
             ):
```

Interfaces are unchanged: no function signature, constant, or existing test was touched.

## Tests added (`test_sync_sat.py`, class `RegMap`)

1. `test_register_whose_name_ends_in_a_field_suffix` -- the regression test named in the finding: shim register
   at 0x15000 is present as `"INTERRUPT_CONTROLLER_2ND_LEVEL_MASK"`, `reg_mask("shim", 0x15000) == 0xFFFF`,
   `fields("shim", 0x15000) == {"IRQ_MASK_A": (0xFFFF, 0)}` (its real LSB=0/width=16/mask=0xFFFF/defval=0 read
   from the header), `defval("shim", 0x15000) == 0`.
2. `test_every_offset_macro_is_a_register_or_an_attribute_of_one` -- the completeness test: for every macro `k`
   in the header under all five module prefixes (`NOC_MODULE`, `PL_MODULE`, `MEM_TILE_MODULE`, `CORE_MODULE`,
   `MEMORY_MODULE`), asserts `k in {registered full names for that tile type} or regmap._is_suffix_macro(k, d)`.
   This is the "can go red" invariant: it fails loudly the moment a future macro is neither claimed as a register
   nor correctly recognized as a genuine attribute of one, instead of silently vanishing the way 0x15000 did.

## RED evidence (completeness + regression tests against the pre-fix guard)

Temporarily reverted `_full()`'s guard in-place to the old `not k.endswith(SUFFIX)` (keeping the new
`_is_suffix_macro` helper defined, since the completeness test calls it directly with the *correct* structural
rule, independent of what `_full()` itself uses):

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_sync_sat.RegMap -v
test_register_whose_name_ends_in_a_field_suffix ... ERROR
test_every_offset_macro_is_a_register_or_an_attribute_of_one ... FAIL
...
ERROR: test_register_whose_name_ends_in_a_field_suffix
    regmap.registers("shim")[0x15000], "INTERRUPT_CONTROLLER_2ND_LEVEL_MASK"
KeyError: 86016

FAIL: test_every_offset_macro_is_a_register_or_an_attribute_of_one
    AssertionError: False is not true : XAIE2PGBL_NOC_MODULE_INTERRUPT_CONTROLLER_2ND_LEVEL_MASK is neither a
    register nor a field/attribute macro of one

Ran 7 tests in 0.036s
FAILED (failures=1, errors=1)
```

Both new tests fail on the pre-fix guard, for the reason the finding names; every other `RegMap` test still
passes (the bug affects exactly the one register). Guard restored to `not _is_suffix_macro(k, d)` immediately
after capturing this.

## GREEN evidence (post-fix)

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 88 tests in 5.5s
OK
```
86 (Task 3 baseline) + 2 new tests = 88, all OK.

## Register counts and collisions

```
>>> import regmap
>>> {tt: len(regmap.registers(tt)) for tt in ("shim", "core", "mem")}
{'shim': 447, 'core': 696, 'mem': 734}
```

`shim` went from 446 to 447 (the one recovered register, `INTERRUPT_CONTROLLER_2ND_LEVEL_MASK` at 0x15000);
`core` (696) and `mem` (734) are unchanged -- the affected macro only occurs under the shim's `NOC_MODULE`
prefix. `registers()` succeeding for all three tile types (no `ValueError` raised by `_full()`'s collision
guard) confirms 0 collisions, matching the brief's original claim for `core`/`mem` and updating only the
`shim` count. Independently swept every macro under all five module prefixes with the fixed classification
rule outside the test suite and found 0 completeness violations across the whole header, not just at 0x15000
-- this was the only register the bug affected in the pinned aie-rt.

## pre-commit

`pre-commit run --hook-stage pre-push --files programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/regmap.py programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py`
-- all hooks Passed (black made no changes this round).

## Files changed
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/regmap.py` (added `_is_suffix_macro`,
  changed `_full()`'s guard)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py` (added the regression
  test and the completeness test to class `RegMap`)

## Concerns

None. The fix is structural and narrow; it changes classification for exactly the one register the finding
named, verified against the header directly and by an independent full-header sweep outside the module.

## Commit

`reconfig: regmap -- classify field macros by structure, not suffix`

---

# Fix round 2: a suffix macro needs a corroborating macro

## Finding addressed

Review Important: in round 1's `_is_suffix_macro`, the `s == "_WIDTH"` branch was tautological, not structural:
`k[:-len("_WIDTH")] + "_WIDTH"` reconstructs `k` itself, so the check degenerated to "is k a key of d" --
trivially true for every `k` (since `_is_suffix_macro` is always called with a `k` that came from iterating
`d`). `regmap._is_suffix_macro("X_FAKE_REG_WIDTH", {"X_FAKE_REG_WIDTH": 0x99999})` returned `True` with no
companion macro at all: a future register whose own name ends in `_WIDTH` would be silently dropped by
`_full()`, and `test_every_offset_macro_is_a_register_or_an_attribute_of_one` would not catch it, since it
calls the very same (broken) helper. Not triggered by the pinned header (it has no `_WIDTH_(WIDTH|MASK|LSB|
DEFVAL|MSB)` macro), so round 1's fix and its tests still passed.

## Fix

Replaced the "does X + `_WIDTH` exist" check (which only ever re-derives k for s = `_WIDTH`) with a
corroboration requirement: `k = X + s` is a suffix/attribute macro only when some macro *other than k itself*
backs X -- either X is itself defined as a macro, or X plus a *different* suffix is defined.

```python
def _is_suffix_macro(k, d):
    """k = X + suffix is a register's or field's own attribute -- not itself a register, even when its own name
    happens to end in a suffix -- only when some OTHER macro corroborates X: X itself is defined, or X plus a
    different suffix is defined. (Checking X + the same suffix would just reconstruct k and always be true.)
    """
    for s in SUFFIX:
        if not k.endswith(s):
            continue
        base = k[: -len(s)]
        if base in d or any(s2 != s and base + s2 in d for s2 in SUFFIX):
            return True
    return False
```

Re-verified this still gives the round-1 fix's intended results:
- `..._2ND_LEVEL_MASK` (the register): suffix `_MASK`, base `..._2ND_LEVEL` -- not in `d`, and none of
  `..._2ND_LEVEL_LSB` / `_WIDTH` / `_DEFVAL` exist either -- no corroboration, so it correctly stays a register.
- `..._2ND_LEVEL_MASK_MASK` / `..._2ND_LEVEL_MASK_WIDTH` (the register's own mask/width): base
  `..._2ND_LEVEL_MASK` *is itself defined* (it's the register) -- corroborated, correctly a suffix macro.
- `..._2ND_LEVEL_MASK_IRQ_MASK_A_LSB` / `_WIDTH` (the field): base `..._IRQ_MASK_A` is not itself defined, but
  `..._IRQ_MASK_A_WIDTH` / `_LSB` (the other suffix) is -- corroborated, correctly a suffix macro.
- `MUX_CONFIG_MASK` (a register's own overall mask): base `MUX_CONFIG` is itself defined (the register) --
  corroborated.
- `MUX_CONFIG_SOUTH7_LSB` (a field's LSB): base `MUX_CONFIG_SOUTH7` is not itself defined, but
  `MUX_CONFIG_SOUTH7_WIDTH` is -- corroborated.

Also dropped `_MSB` from `SUFFIX` per the controller's condition ("drop only if the header has no `_MSB` macros
AND removing it changes no count"): grepped the pinned header for `_MSB` (0 matches) and recomputed all three
tile types' register counts with and without `_MSB` in `SUFFIX` -- identical (447/696/734 both ways), so both
conditions held and it was dropped, with a comment recording why.

Interfaces unchanged; no existing test touched.

## Test added (`test_sync_sat.py`, class `RegMap`)

`test_suffix_macro_needs_a_corroborating_macro` -- plants a synthetic dict, per the controller's spec:
- `{"P_FOO_WIDTH": 0x1000, "P_FOO_WIDTH_WIDTH": 32, "P_FOO_WIDTH_MASK": 0xFFFFFFFF}`: `P_FOO_WIDTH` (a register
  whose own name ends in `_WIDTH`, with no macro named plain `P_FOO`) must NOT be classified a suffix macro;
  its own `_WIDTH`/`_MASK` companions must be (corroborated by `P_FOO_WIDTH` itself being defined).
- `{"P_BAR_WIDTH": 0x2000}` alone (no companions at all): `P_BAR_WIDTH` must NOT be classified a suffix macro
  (no corroboration exists).

## RED evidence (against round 1's tautological helper)

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest \
    test_sync_sat.RegMap.test_suffix_macro_needs_a_corroborating_macro -v
FAIL: test_suffix_macro_needs_a_corroborating_macro
    self.assertFalse(regmap._is_suffix_macro("P_FOO_WIDTH", reg))
AssertionError: True is not false

Ran 1 test in 0.000s
FAILED (failures=1)
```
(the round-1 helper called `P_FOO_WIDTH` a suffix macro of nothing, exactly the bug named in the finding; test
added and run against the not-yet-fixed helper, then the fix applied.)

## GREEN evidence (post-fix)

```
$ XCOL_FIXTURES=.. XCOL_R17=../../17-whole-array-matmul python3 -m unittest test_tools
Ran 89 tests in 5.5s
OK
```
88 (round 1) + 1 new test = 89, all OK.

## Register counts and collisions (re-confirmed)

```
>>> import regmap
>>> {tt: len(regmap.registers(tt)) for tt in ("shim", "core", "mem")}
{'shim': 447, 'core': 696, 'mem': 734}
```
Unchanged from round 1 (447/696/734), as expected -- this round fixes a latent structural gap that the pinned
header does not happen to trigger, so no register moves in or out of any tile type. `registers()` succeeding
for all three tile types confirms 0 collisions, still.

## pre-commit

`pre-commit run --hook-stage pre-push --files programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/regmap.py programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py`
-- first run: `black` reformatted `regmap.py` (wrapped the `SUFFIX` tuple and the docstring's closing `"""`
onto their own lines; no logic change). Second run: all hooks Passed. Full suite re-run after the reformat:
still 89 OK.

## Files changed
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/regmap.py` (`_is_suffix_macro` rewritten
  to require corroboration; `_MSB` dropped from `SUFFIX`)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/tools/test_sync_sat.py` (added
  `test_suffix_macro_needs_a_corroborating_macro` to class `RegMap`)

## Concerns

None. The corroboration rule was checked by hand against every real suffix-vs-register case in the pinned
header (the round-1 register and its fields, plus a routine register/field pair (`MUX_CONFIG`)), and the
completeness test (`test_every_offset_macro_is_a_register_or_an_attribute_of_one`, which calls the very same
helper) still passes over the whole header with the corrected helper, so the fix does not trade the round-1 bug
for a new blind spot the completeness test would fail to see.

## Commit

`reconfig: regmap -- a suffix macro needs a corroborating macro`
