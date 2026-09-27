# Plan 1a pre-flight conflict scan

Plan: `programming_examples/reconfiguration/docs/ctrl-delivery-plan-1a.md` (4677 lines, read in full).
Spec: `ctrl-delivery-cleanup-spec.md` ("Hardware-safety gate", "G3", "Order and decomposition", "Constraints",
"Falsifiers"); parent `xcol-multicast-spec.md` §5, §6. Line numbers below are plan lines unless marked.
Repo facts checked read-only: `test_tools.py` (helpers `HERE`, `r17`, `run`, `fixture`, `Planted`; no top-level name
collides with `test_sync_sat`'s star-exported names), `sbx_model.py` (`walk_all` returns `(tile -> [trails], hops
(c,r,b,ch,amsel), problems)`, `Device.masters`, `device_segment`, `allocs`, `entries`, `seq_text` exist),
`deliver.py:147` / `wormhole.py:90` (one `sbx_model.schedule(prj, entry)` each), `campaign.py` (`run_arm` returns
`(3,-1,"NOTRUN")` on a failed or rebuilding make), `harness.h` (prints `N timeouts`, `N mismatch(es)`,
`N timeout(s)` only when N > 0, `result=`), rung 20 `test.cpp` symbols, `b1_regress.txt` (54 lines, sample arms
present), rung 18 Makefile (no `$(AIECC_BIN)` dependency; `WARMUP`/`ITERS` not in the flag stamp), fixture
Mux_Config packets (all pid 15; no multicast shim-mux packet, so `is_shim_mux`'s pid test holds).

## 1. Pair table

| tasks | shared file/interface | earlier produces | later consumes | agree? |
|---|---|---|---|---|
| 0 -> 10, 11, 13, 15 | `$TMPDIR/c1_arms.txt` | `<rung> <name> <make flags>`, `#` whole-line comments, 76 lines (54 + 22) (L231, L267-298) | `grep -v '^#' \| while read rung name flags` (L3340, L3932, L4084, L4102); `grep " $n "` (L3586) | yes |
| 0 -> 10, 13, 15 | `rdir` shell fn | defined + `export -f` (L308-309) | re-defined verbatim L3338, L3585, L4101; used undefined in L3932 (T13 S4) and L4073 (T15 S1) | yes (T13 S4 / T15 S1 rely on the same shell; minor) |
| 0 -> 9 | `c0_r20_*` dirs | read-only baselines (L324) | `cp -a c0_r20_X h9_r20_X && chmod -R u+w` (L3091) | yes |
| 0 -> 11, 12, 13, 15 | `c0_<name>` vs `t11_/t12_/t13_/g3_<name>` | baselines, same flags | `artifact_diff.py c0_X t1N_X` / `g3_X` (L3587, L3819, L3932, L4085) | yes (same arm, never an `off` sibling) |
| 0 -> 14 | `c0_r17_c2_off_ps1` | baseline | probe compared to `c0_r17_c2_off_ps1` with identical flags (L4037-4039) | yes |
| 0 -> 17 | `c0_r18_*_ps1` read-only, no-op `make all` | no-op check on `c0_r18_off_ps1` only, called "the one baseline that is dispatched" (L325, L329-330) | campaign dispatches `c0_r18_{off,column,span}_ps1` (L4314-4315, L4332) | CONFLICT: two of the three dispatched c0 dirs never got the read-only no-op check; the "one baseline" wording is wrong (Finding 2) |
| 0 -> 10, 7 | llama `build_elf/<m>` | 6 rebuilt baselines with stamp (L365-370) | T7 FT7 test default path (L2249), T10 S2 (L3361) | yes |
| 0 -> 15, 18 | `c_llama_stamp.py`, `llama_stamp_<m>.txt`, `c0_amd_iron_head.txt` | L345-369, L364 | L4209, L4365, L4449, L4357-4359 | yes |
| 0 -> 15 | `build_elf_c0/expand` | `cp -a` of expand ELF + `.d` (L371) | `cmp` of `.bin` (L4201); T15 also moves c0 arms into `build_elf_c0` (L4192-4194) | yes |
| 0 -> 18 | `llama_logits_expand.npy` | existence checked (L372) | reference for bit-identity (L4368) | yes |
| 0 -> (none) | `aie-opt.c0base`, `aiecc.c0base` | produced (L244) | never consumed | yes (unused artifact; harmless) |
| 1 -> 2, 3, 4, 6, 8 | `txn_decode.Op/decode/decode_file/tile_of` | fields `kind addr value mask data arg plus sync pdi raw`; `decode -> (header, ops)` (L401-407, L481-540) | T2 `tile_of` (L684); T3 `decode(...)[0]` (L767); T4 `Op("BW"...)`, `o.sync` (L1044, L1262); T6 `tile_of` (L1830) | yes |
| 1 -> 2..9 | `test_sync_sat.py` + star import in `test_tools.py` | `from test_tools import HERE, r17, run`; star import appended last (L425, L455-456) | each task appends tests + imports; no name collides with `test_tools` top-level names | yes |
| 2 -> 4 | `cdo_decode.pdi_records(prj, id)` | L567, L668-678 | `LoadPdi(o.pdi, cdo_decode.pdi_records(prj, o.pdi))` (L1264) | yes |
| 2 -> 6, 6a, 8 | `cdo_decode.Record(kind addr mask value)` | L564, L636 | `Record("MW", addr, 0xC00, 0x400)` (L1692), `Record("W", addr, 0xFFFFFFFF, v)` (L2119), `r.mask/r.value` (L2639) | yes |
| 3 -> 4 | `regmap.shim_queue`, `QUEUE_TOKEN`, `QUEUE_START_BD`, `rows_of` | L731-733, L826-831, L908 | L1092, L1250-1251, L1357 | yes |
| 3 -> 6 | `tile_type`, `is_switch_reg`, `reg_mask`, `defval`, `controller_id(col,row,rows=)`, `CONTROLLER_ID_MASK`, `registers`, `MUX/DEMUX` | L707-734 | L1805-1817, L1838, L1879, L1953, L1997 | yes |
| 3 -> 6a | `master_reg`, `slave_cfg_reg`, `slot_regs`, `master_regs`, `SLOT_*`, `PORT_EN`, `PKT_EN`, `MST_ARB`, `MST_DROP_HEADER` | L720-730, L814-815, L890-905 | L2154-2158, L2173-2194 | yes (`MST_ARB` is in the code block, not in the Interfaces bullet; harmless) |
| 3 -> 8 | `regmap.controller_id(0,0)`, `fields`, `registers` | as above | `SHIM_ID` (L2505), `fields` (L2682) | yes |
| 4 -> 5 | `sync_model` dataclasses, positional `Push(col,row,dir,chan,token,bds,control,source,writes,chain)` | L985, L1116-1129 | test builder L1409-1410; `sync_model.load(prj,[entry])` in `schedule_ordered` (L1640) | yes |
| 4 -> 6a | `Push.hops` `{pkt: (pid, ((c,r,b,ch,(arb,msel),masters),...))}`, `Entry.problems` | L985-992, L1281, L1325-1326 | `pid, hops = x.hops[pkt]`, unpack 6-tuples (L2151-2152, L2099, L2114); `e.problems` (L2138) | yes |
| 4 -> 8 | `packet_list`, `instances`, `_local`, `load`, `Model.seed` key `(col,row,offset)` | L999, L1186, L1179, L1343-1357 | L2509-2514, L2564, L2634 | yes |
| 12 -> 4 (read side) | `ctrl_pkt_overlay_seed.json` in the `.prj` | `{"seed":[{"col","row","offset","value"}]}` sorted, at `getWorkDir()/ctrl_pkt_overlay_seed.json` (L3622-3625, L3783-3804) | `json.load(...)["seed"]`, keys `col row offset value`, path `{prj}/ctrl_pkt_overlay_seed.json` (L1352-1355); T12 S4 `ls $d/*.prj/ctrl_pkt_overlay_seed.json` (L3825) | yes |
| 5 -> deliver/wormhole | `sbx_model.schedule_ordered(prj, entry)`; `schedule(..., ordered=)` tuple `(col, chan, off, words)` | L1385-1390, L1621, L1630-1643 | `ordered_tokenless` returns `(p.col, p.chan, b.off, b.words)` (L1607); test builds `(*allocs[meta], off, len)` (L1466) | yes |
| 5 -> 6 | `match_syncs`, `sequence`, `_later_awaited`, `Finding`, `INF` | L1519-1561 | L1852-1853, L1887, L1906 | yes |
| 5 -> 7 | `token_layer` Counter keys | `tokenless_data`, `tokenless_data_unclosed`, `tokenless_ctrl_ordered` (L1382-1383) | printed in the CLI last line (L2359-2360) | yes |
| 6 -> 6a | `Walk.chain/report/view`, `hop_cache` | L1866-1982 | `hops_ok` called after `pkt = w.pkt` (L2141) | yes |
| 6a -> 7 | `walk_problems(model)` into `check()` | 6a S3: "In `check()` (Task 7), add `red += walk_problems(model)`" (L2134) | Task 7's `check()` block has no `walk_problems` (L2311-2319) | CONFLICT: a verbatim Task 7 drops every `WALK` finding from the CLI, and no test pins it (Finding 1) |
| 6 -> 7 | `register_layer(model, pdi_model, repeat, rules, trace)`, `MODELS` | L1686, L1798, L2003 | `register_layer(model, pm, rp, rules, trace)` over `MODELS` (L2314-2315) | yes |
| 6 -> 8 | `Walk.snap/snap_keys/dirty/settled/last_pdi`, `overlay_invariants` key `(col,row,tt,off)`, `fmt`, `hexs` | L1679-1685, L1868-1872, L1824-1842 | L2652-2675, L2696, L2707 | yes |
| 7 -> 8 | `seed_check` stub, `image_diff_main` stub, `--diff` branch | L2307-2308, L2344-2345, L2366-2367 | replaced (L2618, L2625-2641, L2703-2710) | yes (the `# Task 8` comment on L2345 survives; see section 3) |
| 7 -> 9, 10, 14, 15 | sync_sat CLI flags and output | `--entries --rules --overlap --diff --seed-required --trace`; last line `sync_sat: GREEN\|RED ...`; `TRACE [pm/rp] entry=<e> pass=<p> end <reg> = {..}`; exit 0/1/2 (L2239-2243, L1941, L2356) | L3177-3178 (grep/sed on TRACE), L3196-3207, L3339, L4040, L4105-4106 | yes |
| 7 -> 10 | overlap TSV | `entry\tcol\trow\t0x<off>\tkind\top` (L2351) | `grep -P '^op9_Softmax\S*\t0\t2\t0x1f0[45]0'`, `cut -f2-4` (L3363) | yes |
| 8 -> 14, 15 | stream_diff CLI | per-entry `k=v` rows, `TOTAL ...`, last line `IDENTITY: PASS\|FAIL`, exit 0/1 (L2604-2611) | `tail -1`, `grep '^TOTAL'` (L4039, L4086, L4204) | yes |
| 8 -> 15 | `--diff` output | last line `IMAGE-DIFF: <n> field(s); G3-CLASS: OK\|BAD` (L2709) | `grep -c 'G3-CLASS: OK'` (L4111) | yes |
| 11 -> 8 | printed tag form | `aie.connect<DMA : k, North : n> {is_ctrl_pkt_overlay}` (lit CHECK L3443, L3447) | `predicted_removed` regex `aie\.connect<DMA : \d+, North : \d+> \{is_ctrl_pkt_overlay\}` (L2553) | yes |
| 11 -> 9 (pre-G3) | pair finder reads untagged mux connects | tag absent before Task 11 | substring tests `"aie.connect<DMA : 0, North : 3>"` (L3145, L3150) hold with or without the tag | yes |
| 11 -> 14 | `is_ctrl_pkt_overlay` on `ConnectOp` | L3563-3564 | `connectOp->hasAttr("is_ctrl_pkt_overlay")` (L4022) | yes |
| 12 -> 13 | `overlaySeed` (`std::optional<DenseMap>`) in `runOnOperation` | L3765-3771 | `overlaySeed ? &*overlaySeed : nullptr` at three calls (L3921) | yes |
| 13 -> 14 | the seed pointer the probe nulls | three inline ternaries, no named variable (L3921) | `seedPtr = nullptr` "at the point the seed pointer is passed" (L4031-4032) | CONFLICT (minor): `seedPtr` does not exist, and there are three pass points (Finding 10) |
| 9 -> 10, 15, 16, 17 | `$TMPDIR/c9_pair.txt` | one line `A B X` (L2745, L3180) | `read A B X` (L3194, L3280, L3337, L4083, L4100, L4244) | yes |
| 9 -> 10, 15, 17 | `$TMPDIR/c10_r20_all12.txt` | comma list of the JSON runlist (L3205) | `cmp` (L3350), `$(cat ...)` (L4103, L4303) | yes |
| 9 -> 16, 17 | `c_run1.sh <rung> <builddir> "<flags>" "<runvars>" <tag>`, exits 0/3/4/5 | L3224-3245 | L3286-3295, L4252, L4261, L4272, L4300 | yes |
| 9 -> 16, 17, 18 | `c_batch.sh pre\|post <tag>` | L3258-3272 | L3284, L4251, L4262, L4271, L4299, L4322, L4366, L4380, L4484 | yes |
| 9 -> 16, 17 | host `--entries`, Makefile `ENTRIES=` | L2734-2744, L3051-3082 | runvars `ENTRIES=...` (L4261, L4303) | yes |
| 9 -> 17 | campaign one re-run rule | NOTRUN/timeout -> `STOP ... no re-run` (L2791-2796) | T17 S2 expects NOTRUN to stop without re-run (L4340-4342) | yes |
| 9 S0 tests -> campaign | `run_arm(rung, name, flags, log, smp, runner=)` | existing signature (campaign.py:27) | fakes with the same signature (L2757, L2770) | yes |
| 9 -> 10 | `h9_r20_*` stand-in | `artifact_diff c0 h9` identical (L3101, L3113) | sync_sat on `c0_r20_*` prjs admits `h9_` runs (L3190-3198) | yes |
| 15 -> 16, 17 | `g3_<name>` dirs (read-only after S3), `g3_devrun.txt` `<rung> g3_<name> <flags>` | L4126, L4181 | `c_run1.sh <rung> g3_<name> "<flags>"` (L4300) | yes |
| 15 -> 16 | `$TMPDIR/g3_S.txt`; step-2 arm choice | L4169, L4145-4146 | L4244, L4252 | yes |
| 15 -> 18 | gated read-only `build_elf/<m>` (G3), `build_elf_c0/<m>` | L4192-4194, L4209 | stamp check + dispatch (L4365), A/B symlinks (L4394-4397, L4432-4438) | yes |
| 15 -> tools suite | `XCOL_LLAMA=.../build_elf_c0` | L4189, L4228 | FT7 `llama()` reads `$XCOL_LLAMA/<arm>/fused_op_fused.mlir.d` (L2249-2250) | yes (Global L78's suite command does not name it; T15 does) |
| 10/15 -> 17/18 | "shim-parallel only where SAFE" gate | wormhole run on `h9_`/`c0_r20` ps1 (L3208) and every `g3_*_ps1` + G3 llama (L4109, L4207) | T17 S2 dispatches `c0_r18_*_ps1`; T18 S3 dispatches c0 llama `ctrlpkt_parallel*` | CONFLICT: no wormhole check on those c0 shim-parallel builds anywhere in the plan (Finding 3) |
| 7/10 -> 19 | rung 19 README "tools table" | T7 S5 "add the five tool rows to rung 19's README tools table" (L2390) | T19 "the tools table from Task 7" (L4496) | CONFLICT (minor): the README has no tools table; the instruments are a bullet list under "Correctness instruments in `tools/`" (README.md:846ff) (Finding 9) |
| all tasks | test names in Review Focus / Falsifier map | L180-197, L4532-4551 | defined at L446, L594, L1031, L1042, L1450, L1425-1446, L1716-1770, L2092-2108, L2261, L2435-2468, L3439-3977 | yes |
| 1-9 | tools-suite counts | T0+3, +6, +11, +16, +25, +32, +36, +38, +43, +44 (L550, L695, L957, L1360, L1654, L2011, L2205, L2377, L2716, L2803) | class sizes 3, 3, 5, 5, 9, 7, 4, 2, 5, +1 net | yes |
| 11-14 | lit counts | L0+2, +3, +4, +5 (L3573, L3816, L3927, L4051) | one or two new files each | yes |

Pair rows: 50.

## 2. Self-consistency table

| task | checked | result |
|---|---|---|
| 0 | arm count 76; xargs arg mapping; no-op check loop; stamp script vs later callers; Expected vs commands | ok; minor: Budget "3 × 4 sample arms (`t11`, `t12`)" (L160) is 2 × 4 |
| 1 | 3 tests vs `decode`/`encode`/`tile_of`; `0x84` planted header decodes to the named error | ok |
| 2 | 3 tests vs `decode`/`pdi_records`/`mux_ok`; planted 0x105 record length math; `SystemExit` regex | ok |
| 3 | 5 tests vs offsets (`shim_queue(0,1)=0x1D20C`, `shim_ctrl(1,0)=0x1D210`), KeyError text, `controller_id` branches | ok |
| 4 | 5 tests vs dataclass field order, `host_events` UPDREG/`_chain` paths, `packet_list` op bits, `_local` message | ok |
| 5 | 9 tests traced through `token_layer` (both passes, ncol, FT8 ordering), `ordered` tuple shape, source-count test vs call sites | ok |
| 6 | 7 tests; helper signatures; FT3 fixture mutation of a non-frozen dataclass | ISSUE (minor): L2015 says `test_overlay_invariants_cover_the_shim_row` "runs before the fixture green assertion"; unittest runs methods alphabetically, so `test_ft3_naive_skip_on_fixture` runs first. Harmless (both must pass), but the claim is false |
| 6a | 4 tests vs `_hop_verdict` branches (all 9 assertions traced), hop tuple unpacking, detail strings | ISSUE: (a) S3 edits `check()`, which does not exist until Task 7 and whose Task 7 block omits it (Finding 1); (b) Interfaces signature `_hop_verdict(pid, arb, msel, cfg_vals, slot_vals, master_vals)` (L2062) omits the `extra=()` parameter the code and tests use (L2180, L2086) |
| 7 | 2 tests; CLI exit codes; overlap TSV; README target | ISSUE: no tools table in rung 19's README (Finding 9); `check()` lacks `walk_problems` (Finding 1) |
| 8 | 5 tests traced (`align` three cases, FT5 masks, FG3d four diffs); identity row keys vs Interfaces | ISSUE (minor): Task 7 Interfaces fix exit 2 for input errors (L2243), but `image_diff` raises `SystemExit("...")` outside `main`'s try (L2656, L2661, L2345), so a misaligned stream exits 1, the same code as `G3-CLASS: BAD`. T15 treats any nonzero as a failure, so no gate is weakened |
| 9 | S0 tests vs `run_campaign` (log path, `to`, re-run); pre-device messages vs `main` order; `at(s)` 1-based; Makefile errors vs Expected; 14-run count | ok; minor: S6 item 4 "The same on the other five arms" (L3292) is ambiguous (items 1-3 or item 3), but Budget (L171) and Expected "All 14 runs" (L3307) pin it to item 3 |
| 10 | 70 + 6 × 14 runs; `ss` tag/overlap naming vs Interfaces; `ALL12-SAME` | ok |
| 11 | lit CHECKs vs C++ (message text, attribute print); sample arms exist in `c1_arms.txt`; Expected "identical, rc=0" vs `artifact_diff` exit | ok |
| 12 | lit CHECK vs `emitError` text; JSON writer vs sync_model reader; Step 4 script vs file location | ok |
| 13 | lit expectation 17408/16384; "No other caller changes" vs threading three conversions | ok (probe variable: see 13 -> 14 pair) |
| 14 | lit CHECKs vs skip; probe flags equal `c0_r17_c2_off_ps1`'s; Expected FAIL/RED follow from seed still exported | ok; `seedPtr` undefined (Finding 10) |
| 15 | S1-S6 commands vs Expected; tags `${name}_${L//,/-}` vs S4's `g3_ss_r20_off_ps1_$A-$B-$A.log`; freeze order | ISSUE (minor): L4077 says the `-newer` STALE check "follows every other rebuild in this plan (`t11`, `t12`, `t13`, llama)", but Tasks 11 S4, 12 S4, 13 S4 and 15 S6 do not contain it |
| 16 | variables set in-shell; runs 2+2+2 = 6 (Budget); stop rule | ok |
| 17 | arms-file format vs `campaign.py` CLI; sample-file glob vs `run_campaign` base names; `lat_stats` API | ok |
| 18 | stamp check before every dispatch; symlink `point()` guard; `finally` restore | ok |
| 19 | falsifier list vs Falsifier map | ok (FT9b named only in the destinations bullet, L4514; fine) |
| 20 | review step | ok |

Self-consistency rows: 22 (0-20 plus 6a).

## 3. Rubric conflicts

1. **A test that cannot go red on a broken implementation.** `test_image_diff_self_is_empty` (L2448-2450) passes for
   `def image_diff(a, b): return []`. FG3d's only red plant is on the classifier `g3_diffs_ok` (L2468-2478); no test
   or probe ever shows `image_diff` listing a difference. `test_identity_self` (L2452-2454) is the same shape, but
   `identity` does go red on the real naive-skip probe (Task 14 S4), so only `image_diff` is uncovered. (Finding 5)
2. **Verbatim duplication mandated.**
   - Task 9 S2 has `load_class` re-do the `--entry` path's manifest, reference, inputs and size checks with the same
     messages (plan L2862-2901 vs `test.cpp:255-295`). It also duplicates the poison memset (L2950-2956 vs
     `test.cpp:330`) and the mismatch-detail loop (L3023-3031 vs `test.cpp:~495-505`). Meanwhile S2 says "Leave the
     existing `--entry` and `--ref` paths as they are" (L2822). (Finding 6)
   - Task 6a adds `Walk.vals` (L2145-2146) but leaves the same expression inline twice in `Walk.chain` (L1969,
     L1974), so the file ends with three copies. (Finding 7)
3. **Comments describing history or plan process rather than the current state** (Finding 8):
   - Committed C++: `// ... (used from Task 13 on)` (L3763); `(review m1)`, `(review I4)`, `(review m2)` in
     `test.cpp` (L2991, L3002, L3038).
   - Committed Python:
     - `txn_decode` docstring "moved from the coverage audit's scratch txn.py" (L471-472);
     - `regmap` "(review C2)" (L805);
     - `g3_diffs_ok` "(review M6)" (L2695);
     - `# Task 8` on the `image_diff_main` call, which Task 8 does not touch, so it survives (L2345);
     - `# noqa: F401 (register layer, Task 6)`, stale and unneeded once Task 6 uses the names (L1503);
     - the test comments "Review Focus N" / "review C2/I1/M5/M12/R2-I1" (L446, L594, L752, L1031, L1042, L1450,
       L1456, L1723, L1742, L2109, L2444).
4. **Low severity.** `test_deliver_uses_schedule_ordered` (L1473-1476) asserts on source text: counts of a call
   string in two files. It can go red, but a reviewer may flag it as brittle.
5. **Skips instead of fails.** None. Every artifact test raises (`llama()` raises `AssertionError`, L2251-2252, as
   the file header promises at L417-419).

## 4. Constraint conflicts

1. **Shim-parallel without SAFE** (Global L138, spec "Constraints", parent §5 "concurrent only where the deadlock
   check is green"). Two steps dispatch baseline shim-parallel builds that no step of this plan runs `wormhole.py`
   on:
   - Task 17 S2 dispatches `c0_r18_{off,column,span}_ps1` (L4314-4315);
   - Task 18 S3 dispatches `build_elf_c0/ctrlpkt_parallel{,_column,_span}` (L4425-4445).

   Task 10 runs sync_sat only (L3339-3361). The `h9_`/`c0_r20` ps1 arms (L3208) and every G3 ps1 build (L4109,
   L4207) are checked. (Finding 3)
2. **Read-only baseline protection unverified for two dispatched dirs** (Global L117-135). The only c0 dirs a
   device step dispatches through a real `make all` are the three `c0_r18_*_ps1`. Task 0 S3 proves the no-op on
   `c0_r18_off_ps1` alone and calls it "the one baseline that is dispatched" (L329-330). This fails closed (NOTRUN
   stops the campaign), so it is not a safety hole, only a possible surprise mid-campaign. (Finding 2)
3. **"Within every batch, ps0 before ps1"** (Global L137). Batches `g3r18` (Task 17 S2) and `g3ab` (Task 18 S3)
   contain only ps1 arms, including c0 ps1 baselines whose ps0 siblings never run in this plan. The spec states the
   rule for first runs ("this applies to G2, G3 and G4's first runs", spec L202-204). The G3 ps0 arms did run first
   in earlier batches (Task 17 S1; Task 18 S1-S2). Needs a one-line ruling or a Global rewording. (Finding 4)
4. **No other constraint violations found:**
   - no device command is piped: every `xrt-smi`, `test.exe`, `reconfig_correctness.py`, `campaign.py` and
     `llama_npu.py` call redirects to a file; the pipes seen are on `make -n`, `echo` or file reads;
   - `make -n` is used only to read the run command (L3099, L3237), never for staleness;
   - llama always runs after the rungs (Task 18 after 17);
   - ps0 comes before ps1 in every first-run batch (L3286-3295, L4252-4256, L4261-4262, L4272-4273);
   - no step rebuilds into a `c0_` dir (host rebuild in `h9_`, L3091; runner guard L3233);
   - every G3 comparison is `c0_<same>` vs `g3_<same>`, and the probe compares against `c0_r17_c2_off_ps1` with
     identical flags;
   - `--pmode` appears nowhere;
   - every dispatched runlist is sync_sat-checked on the same build. The rung 20 lists run on `h9_` are checked on
     `c0_`, which is byte-identical per L3101.

## Findings needing a ruling

1. **`WALK` findings never reach the CLI.** Task 6a S3 (L2134): "In `check()` (Task 7), add `red +=
   walk_problems(model)` after the token layer". Task 7's `check()` block (L2311-2319) omits it, and no test pins it.
   *Suggest:* put the line in Task 7's code block. Add a Task 7 test that `check()` on `ent("e")` with `e.problems`
   set returns `WALK`, and drop the forward instruction from 6a.
2. **Read-only no-op check misses two dispatched baselines.** Task 0 S3 (L325-330): "`c0_r18_off_ps1`, the one
   baseline that is dispatched on device, in Task 17's campaign". Task 17 S2 (L4314-4315) dispatches all three
   `c0_r18_*_ps1`. *Suggest:* run the no-op check on all three in Task 0 S3, and reword.
3. **c0 shim-parallel builds dispatched with no in-plan wormhole check.** Global L138: "Shim-parallel runs only where
   `wormhole.py` is SAFE". Task 17 S2 and Task 18 S3 dispatch c0 ps1 builds that nothing in the plan wormhole-checks.
   *Suggest:* in Task 10, run `wormhole.py` on `c0_r18_{off,column,span}_ps1`, and run `llama_gates.sh` on the c0
   llama arms before Task 15 moves them (they sit at `build_elf/<m>` then). Record SAFE.
4. **ps0-before-ps1 scope.** Global L137: "Within every batch, a design's serial (ps0) arm runs before its
   shim-parallel (ps1) arm". The `g3r18` and `g3ab` batches are ps1-only. *Suggest:* reword Global to the spec's
   scope (first runs of a changed build; latency campaigns follow a batch where that design's ps0 passed), or
   prepend one ps0 run per design to those batches.
5. **`image_diff` has no red test.** Task 8 `test_image_diff_self_is_empty` (L2448-2450) is its only test. *Suggest:*
   add a plant: in the second model, change one control payload write's value on an in-domain register, or append
   one overlay CDO record. Assert that `image_diff` returns a `Diff` naming that register and field.
6. **Duplicated host checks in rung 20's `test.cpp`.** Task 9 S2 has `load_class`, `poison` and the mismatch loop
   duplicate the `--entry` path, and says "Leave the existing `--entry` and `--ref` paths as they are" (L2822).
   *Suggest:* route `--entry` through `load_class` (a one-class list) and shared poison/compare helpers. Or accept the
   duplication explicitly as a scoped exception, so the Task 20 review does not re-open it.
7. **Three copies of the value-set expression in `Walk`.** Task 6a adds `Walk.vals` (L2145) while `Walk.chain` keeps
   two inline copies (L1969, L1974). *Suggest:* Task 6a replaces both with `self.vals(k, own, others)`.
8. **History, plan-task and review references in committed comments** (section 3.3, e.g. L3763 "(used from Task 13
   on)", L2345 `# Task 8`, L1503 noqa comment, L2991/L3002/L3038 review tags, L471 "moved from..."). *Suggest:*
   strip task and review IDs when the code is written, keeping the rationale text. Drop the L1503 `noqa` in Task 6
   and the L2345 comment in Task 8.
9. **No tools table in rung 19's README.** Task 7 S5 (L2390): "Add the five tool rows to rung 19's README tools
   table". No such table exists; the instruments are bullets under "Correctness instruments in `tools/`". *Suggest:*
   add five bullets there in that list's style, and fix Task 19's reference (L4496).
10. **Undefined `seedPtr` in the probe.** Task 14 S4 (L4031-4032): "`if (std::getenv("AIE_PROBE_G3_NAIVE")) seedPtr =
    nullptr;`". Task 13 (L3921) passes an inline ternary at three call sites, so no `seedPtr` exists. *Suggest:* in
    Task 13, hoist `const llvm::DenseMap<uint32_t, uint32_t> *seedPtr = overlaySeed ? &*overlaySeed : nullptr;` once
    and pass it to all three calls. The probe then nulls that one variable.

Minor, no ruling needed (fix in passing):
- Budget "3 × 4" should read 2 × 4 (L160).
- L2015's "runs before" claim is wrong under unittest's alphabetical order.
- `_hop_verdict`'s interface omits `extra` (L2062).
- `--diff` input errors exit 1, not 2 (L2656 vs L2243).
- The STALE check is claimed after the t11/t12/t13/llama rebuilds but not written there (L4077).
- "The same" in L3292 is ambiguous.
- `rdir` is used undefined at L3932 and L4073.
