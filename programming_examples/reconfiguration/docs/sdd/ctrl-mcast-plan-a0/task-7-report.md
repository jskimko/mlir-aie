# Task 7 report — union-overlay feasibility

Status: DONE. All 6 own-designs-only unions (Step 1) build and pass every offline gate;
`u_off_ps1` (the comparator) built and passed first, before the rest ran. Step 2 (map union)
found one FAIL (MODE=column) and one PASS (MODE=span) — both are results, not blockers, per the
brief ("decides nothing"). Step 3 not applicable (no class was left unfolded by Task 6). No
device runs.

## Makefile changes

`programming_examples/reconfiguration/20-decode-union/Makefile`: two new targets after
`single_flags`, both reusing `common.mk`'s `$(BUILDDIR)`/`$(Q)` knobs.

- `union` — `make BUILDDIR=<dir> MODE=off|column|span PARALLEL_SHIMS=0|1 union`. `CLASSES` is
  computed as the keys of `$(GENDIR)/manifest.json` filtered to those with a
  `$(SINGLEDIR)/<cls>/<cls>.elf` on disk (evidence the class's `single` fold PASSed — `single`
  only writes the ELF on success). I chose this over parsing `$TMPDIR/a0_fold_result.txt`
  directly: that path is workspace-specific scratch (not a repo file), so the Makefile derives
  "PASSed" from in-repo, machine-checkable evidence instead. A `copy_class` `define` copies a
  class's module + kernels into `$(BUILDDIR)/`, failing (`kernel conflict: ...`) if a same-name
  kernel object differs in content from an earlier class's copy (`cmp -s`); none of the 12
  classes actually conflicts (Task 6's manifest sha256 already showed `gemv_attn_out` and
  `gemv_out_head` share a byte-identical `gemv_2048k_64vs.o`). One aiecc call then folds every
  copied `<cls>.mlir`: `aiecc --no-progress --get-full-elf --reconfig-method=ctrlpkt
  --ctrlpkt-multicast=$(MODE) [--ctrlpkt-parallel-shims=false] --full-elf-name=union.elf
  --dump-intermediates --tmpdir=union.prj --output-dir=. <cls1>.mlir <cls2>.mlir ...` (the
  same multi-file-input pattern rung 19 and rung 17 already use for `CONFIG_DESIGNS`).
- `mapunion` — `make BUILDDIR=umap_<mode> MODE=column|span mapunion`. Same class copy, plus:
  regenerates rung 17's whole-array matmul fresh at `COLS=8 NUM=1` into
  `../17-whole-array-matmul/mapc8/` (`make -C $(R17) BUILDDIR=mapc8 COLS=8 NUM=1
  mapc8/design_c1.mlir mapc8/.kernel.stamp`, never reusing another rung's leftover scratch),
  copies its module (`r17_matmul_c8.mlir`) and kernel object into `$(BUILDDIR)/`, and folds it
  alongside the 12 decode classes in the same aiecc call.
- `MODE` gate: `off|column|span` only (rejects anything else). `ALL_CLASSES`/`CLASSES` and
  `union_flags` are computed once and shared by both targets.

`programming_examples/reconfiguration/20-decode-union/README.md`: two new sections ("Union
overlay" and "Map union") with the gates table and the two Step-2 outcomes; see the diff for
exact wording.

No SAMPLES/run_args change: rung 20 has no host yet (Task 8), so nothing to forward it into —
matches the brief's "don't block it."

## `$TMPDIR/a0_union_gates.txt` (verbatim)

```
u_off_ps1 build=0 deliver=0 wormhole=0 reach=0 maxrules=4 hot=mem_tile_1_1 South:2
u_off_ps0 build=0 deliver=0 wormhole=0 reach=0 maxrules=4 hot=mem_tile_1_1 South:2
u_column_ps1 build=0 deliver=0 wormhole=0 reach=0 maxrules=4 hot=mem_tile_1_1 South:2
u_column_ps0 build=0 deliver=0 wormhole=0 reach=0 maxrules=4 hot=mem_tile_1_1 South:2
u_span_ps1 build=0 deliver=0 wormhole=0 reach=0 maxrules=4 hot=mem_tile_1_1 South:2
u_span_ps0 build=0 deliver=0 wormhole=0 reach=0 maxrules=4 hot=mem_tile_1_1 South:2
umap_column build=2 FAIL: aie.packet_rules exceed the 4-slot limit (4+1) on gemv_rope_config, gemv_kv_config, gemv_scale_config, gemv_softmax_config, gemv_attn_out_config, residual_add_config, gemv_ffn_rms_config, gemv_ffn_swr_config, gemv_out_head_config (all 9 of decode's 8-column classes); owning design: rung17 whole-array matmul C=8 (r17_matmul_c8.mlir) adds the 5th rule to each column-0..7 shim slave port already at maxrules=4 with zero headroom (u_column_ps1)
umap_span build=0 deliver=0 wormhole=0 reach=0 maxrules=4 hot=shim_noc_tile_0_0 South:3,mem_tile_6_1 South:2
```

Per-union build logs: `$TMPDIR/a0_t7_u_<mode>_ps<s>.log`, `$TMPDIR/a0_t7_umap_<mode>.log`.
Per-gate logs: `$TMPDIR/a0_t7_{deliver,wormhole,reach,ns}_<name>.log`.

`maxrules`/`hot` were computed by
`$TMPDIR/net_stats_max.py <net_stats_log>` (added this task), not by the brief's literal
`grep -m1 -oE 'max rules[^0-9]*[0-9]+'` — see "tool facts" below for why the brief's grep is
wrong for `--all`.

## Step 1 — own-designs-only unions

`u_off_ps1` (the comparator) was built and gated first, on its own, before the rest of the
loop ran — it PASSed, so the campaign proceeded. All 6 arms (`off`/`column`/`span` x
`PARALLEL_SHIMS=1`/`0`) build (rc=0), and every offline gate PASSes/SAFEs:

- `deliver.py`: PASS (0 problems) on every arm — the reference (pre-dedup stream from
  `npu_materialized.mlir`) matches what every tile actually receives, walked on both
  `ctrl_pkt_overlay` and each entry's own `<cls>_config` device.
- `wormhole.py`: SAFE (0 findings) on every arm — no cycle in the worm/resource bipartite
  graph for any epoch of any entry.
- `reach.py`: PASS (0 mismatched) on every arm — every declared `(source, id)` packet_flow's
  routed destinations exactly match its declaration, on every `aie.device` in the file (858
  flows checked for `u_off_ps1`, similarly for the other 5).
- ELF entries: every union carries `main:init` + `main:<cls>` for all 12 classes
  (`ctrl_pkt_overlay_config.json`; verified for `u_off_ps1`: 13 instance ids, `init` plus the
  12 class names).
- Every arm's global `net_stats.py --all` max is 4 packet rules on a slave port, at
  `mem_tile_1_1 South:2` — identical across `off`/`column`/`span` and `PARALLEL_SHIMS=1`/`0`.
  This port is a data leg (Task 6: `B_L3L1_*` auto-packetized shim ingress), not part of the
  control-multicast spine, so `CTRL_MCAST` mode doesn't move this particular bottleneck; it
  changes control delivery, not this data-leg's rule count.
- One pre-existing, non-fatal warning surfaced during every arm's build (not new to the
  union): `gemv_ffn_swr`'s `B_L3L1_*` buffers fail bank-aware allocation and fall back to
  "basic sequential allocation" (same warning already present in Task 6's single-class fold
  log, `$TMPDIR/a0_t6_fold_gemv_ffn_swr.log`) — benign (rc=0 both times), noted for
  completeness only.

No build failures in Step 1, so there is no "no admissible arm" outcome to report.

## Step 2 — map union (decides nothing)

`umap_column` (decode's 12 classes + rung 17's `COLS=8` whole-array matmul, `MODE=column`)
**FAILS to build** (`make` rc=2). aiecc's pathfinder rejects
`'aie.packet_rules' op slave port packet rules exceed the 4-slot limit (4 + 1)`
(`lib/Dialect/AIE/Transforms/AIECreatePathFindFlows.cpp:1244`, `slotLimit`=4 — an npu2
switchbox slave-port hardware limit, not a compiler default) on **all 9** of decode's
eight-column classes' own `@<cls>_config` device
(`gemv_rope`, `gemv_kv`, `gemv_scale`, `gemv_softmax`, `gemv_attn_out`, `residual_add`,
`gemv_ffn_rms`, `gemv_ffn_swr`, `gemv_out_head`) — the ones already reported at `maxrules=4`
(zero headroom) in `u_column_ps1`. **Owning design: rung 17's whole-array matmul at `COLS=8`**
(`r17_matmul_c8.mlir`) — it is the one new design added to the union, and it also routes its
own control packet id through the same column-0..7 shim slave ports `CTRL_MCAST=column`
collapses onto one shared per-column spine across every resident entry; the matmul's id is the
5th rule where only 4 slots exist. (The MLIR diagnostic's line/column points at the enclosing
`aie.device` op, not the switchbox body — location info for `aie.packet_rules` wasn't
preserved through the legalize/pathfinder passes in this build, so I could not narrow the
report past "the device's shim slave port"; the port identity (`mem_tile_1_1 South:2`-class
ports, columns 0-7) is inferred from Step 1's `net_stats` correlation, not printed directly by
the error.)

`umap_span` (same union, `MODE=span`) **builds** (rc=0) and passes every gate: `deliver.py`
PASS, `wormhole.py` SAFE, `reach.py` PASS (934 flows, 0 mismatched), and
`net_stats.py --all`'s global max is still 4, now at `shim_noc_tile_0_0 South:3` /
`mem_tile_6_1 South:2`. ELF entries: 14 (`init` + 12 decode classes + rung 17's unnamed
`sequence`) — confirmed via `ctrl_pkt_overlay_config.json`. `span`'s per-column residual trunk
(each column sourced from its own lowest column's shim, per the flag's default grouping)
evidently does not add a rule to the same port `column` saturates.

This is feasible within the Makefile's structure as designed (`mapunion` needed no new
mechanism beyond `union` plus one extra module + kernel copy) — the infeasibility at
`MODE=column` is a hardware capacity result, not a build-system limitation.

## Step 3 — proxied classes

`no proxied class`. Task 6's fold table (`$TMPDIR/a0_fold_result.txt`, and this task's own
`CLASSES` computation from `$(SINGLEDIR)/*/​*.elf`) shows all 12 decode classes folded PASS;
none was left unfolded, so there is no candidate to proxy and step 3 does not apply.

## Tool CLI/output facts verified (file:line)

- `deliver.py <prj> [--device NAME]` (19-ctrl-multicast-bench/tools/deliver.py:27) — iterates
  `sbx_model.entries(prj)` (every `full_elf_main_*.ctrlpkt.bin`), so it has no hardcoded
  "sequence"-only assumption; a 12- or 13-entry union is walked per-entry automatically. Exit
  0 = PASS, prints `<prj>: PASS (N problems)` / `FAIL (...)`.
- `wormhole.py <prj> [--config-device NAME]` (wormhole.py:23) — same per-entry iteration;
  prints `<prj>: SAFE (N findings)` / `UNSAFE (...)`.
- `reach.py <prj>` (reach.py:13) — iterates every named `aie.device` in
  `input_physical.mlir` via regex, not a fixed device list; prints one
  `<name>: N (source, id) flows, M mismatched` line per device then
  `<prj>: PASS (N flows, M mismatched)` / `FAIL`.
- `net_stats.py <input_physical.mlir> <spare id> [--device NAME | --all]` (net_stats.py:9) —
  **verified fact that changed how I scripted Step 1's gate line**: `--all` prints one
  `device @<name>: max rules on a slave port: <n> at <k> port(s): <tile port:ch, ...>` line
  **per `aie.device` in the file**, in file declaration order (the union's fold order — i.e.
  whichever class's `.mlir` was listed first to aiecc, here `rmsnorm`, not `ctrl_pkt_overlay`).
  The brief's literal script (`grep -m1 -oE 'max rules[^0-9]*[0-9]+'`) therefore reads only the
  **first** device's number, which for a 13-device union is not the true maximum (confirmed:
  `rmsnorm_config`'s line reports 3, but several GEMV `_config` devices later in the same log
  report 4). I wrote `$TMPDIR/net_stats_max.py` instead: it regexes every "max rules" line in
  the `--all` output, tracks the true global max, and collects the (deduplicated) tile/port
  labels that reach it, so `maxrules=<n>` in the gates file is the real ceiling and `hot=<ports>`
  names the port(s) actually at it.

## Files

- `programming_examples/reconfiguration/20-decode-union/Makefile` (modified — `union`,
  `mapunion` targets)
- `programming_examples/reconfiguration/20-decode-union/README.md` (modified — two new
  sections)
- `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/net_stats_max.py` (workspace scratch, not
  committed — the `net_stats --all` max-rules parser used for every gate line)
- `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/t7_union_gates.sh` (workspace scratch, not
  committed — the Step 1 gate-loop driver)
- Generated, untracked (not gitignored — `u_*`/`umap_*` don't match the root `.gitignore`'s
  `build*` pattern, same as other rungs' ad-hoc `BUILDDIR=` scratch already left untracked in
  this tree, e.g. `17-whole-array-matmul/b0_r17_*`): `20-decode-union/{u_off_ps1,u_off_ps0,
  u_column_ps1,u_column_ps0,u_span_ps1,u_span_ps0,umap_column,umap_span}/`,
  `17-whole-array-matmul/mapc8/`.

## Commit

`3463dbb66` `reconfig: rung 20 -- decode union overlays, feasibility and gates` (subject only,
no body/trailer — the repo's commit-msg hook enforces this). Staged only the two files above;
verified `git status` before commit showed no other paths staged, and the pre-existing
unrelated working-tree modifications (`AIEXPasses.td`, `AIESplitDataEntries.cpp`,
`split_data_entries_interleaved.mlir` — another task's in-progress work) were stashed and
restored untouched by pre-commit's own unstaged-files handling. `pre-commit run
--hook-stage pre-push` on the two changed files passed (REUSE, copyright header, trailing
whitespace, end-of-file).

## Self-review

- `u_off_ps1` built and gated first, standing alone, before the other 5 arms ran (satisfies
  "must build ... comparator" as a first-class check, not just membership in a loop).
- Verified ELF entries (`main:init` + `main:<cls>` x 12) directly from
  `ctrl_pkt_overlay_config.json` for `u_off_ps1`, not inferred from the build log.
- Verified `net_stats.py --all`'s per-device line format and file-order behavior by reading
  the tool source and by comparing the raw `--all` log against a naive `grep -m1`, before
  trusting either number.
- Confirmed the kernel-name-dedup logic never actually triggers a conflict for the real 12
  classes (checked every class's manifest sha256 pairwise for name collisions) before relying
  on `cmp -s` as the union's collision gate.
- Did not run `make run`, `test.exe`, `xrt-smi`, or any device-touching command; every build
  and gate above is offline (`aiecc`, `deliver.py`, `wormhole.py`, `reach.py`, `net_stats.py`).
- Did not modify `build_gen/`/`build_single/` (Task 6's artifacts); confirmed their mtimes are
  unchanged (23:39, before this task started) and `git status` shows no diff under those paths
  (they're covered by the root `.gitignore`'s `build*`, so they show as fully ignored, not
  untracked).

## Concerns

- `umap_column`'s failure is a genuine hardware-capacity result, not a bug: decode's own
  8-column classes already consume all 4 packet-rule slots on the shim ports
  `CTRL_MCAST=column` shares across every resident entry, so **no** additional wide design
  (not just rung 17's matmul) can join a `MODE=column` decode union on those columns without
  first freeing a rule elsewhere (e.g. dropping one of decode's own auto-packetized data legs,
  or narrowing the matmul's column footprint below 8). This bounds "how much can share one
  resident overlay" for Task 8/9 planning under column-mode multicast specifically; `span`
  mode does not hit this wall for the one design tested.
- I could not pin `umap_column`'s packet_rules error to a specific physical tile/port beyond
  the owning class device, because the pass that emits the diagnostic didn't preserve a
  switchbox-body source location for that op in this build — only device-level location
  survived. The `net_stats`-based port identity in the README/gates line is inferred by
  correlation with Step 1's numbers, not read off the error itself.
- `mapunion`'s two arms (`column`, `span`) were run at the Makefile's default
  `PARALLEL_SHIMS=1` only, since the brief's Step 2 text names only `MODE`, not a
  `PARALLEL_SHIMS` sweep; `PARALLEL_SHIMS=0` map unions were not built.
- `CLASSES` is derived from `$(SINGLEDIR)/<cls>/<cls>.elf` existing on disk, not by parsing
  `$TMPDIR/a0_fold_result.txt` — a deliberate choice (see "Makefile changes") since the latter
  is workspace scratch, not a repo input; flagging in case the intended interface was meant to
  read that file literally.
