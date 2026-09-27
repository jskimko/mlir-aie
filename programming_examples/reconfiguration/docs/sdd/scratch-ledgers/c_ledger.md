## Task 0

### Step 1: Suites and toolchain snapshot
- HEAD: 421299b7e "reconfig: plan 1a -- no reboot-window asks; device commands run to completion (user)"
- `git status --short | grep -v '^??'`: empty (no tracked file modified).
- `ninja -C build install`: rc=0, but NOT a no-op: 5 Building/Linking lines (rebuilt the `eudsl-python-extras`
  wheel and relinked `tools/aiecc/CMakeFiles/aiecc.dir/aiecc.cpp.o` -> `bin/aiecc`). install/ was stale for
  aiecc; used the fresh install as baseline toolchain (aie-opt.c0base / aiecc.c0base copied AFTER this ninja run).
- Toolchain snapshot: `$TMPDIR/aie-opt.c0base` (212913040 bytes), `$TMPDIR/aiecc.c0base` (219085720 bytes).
- L0 (lit, 8 dirs): Total Discovered Tests = 653. Passed 642 (98.32%), Unsupported 10 (1.53%), XFAIL 1 (0.15%),
  0 Failed. rc=0.
- T0 (tools, XCOL_FIXTURES/XCOL_R17 unittest): Ran 75 tests ... OK. rc=0. Matches expected 75 @ 20e72a66e; no
  change recorded.
- Free space on /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0 filesystem (/dev/nvme0n1p2): 1.4T free (384G used,
  1.9T total, 22% used) -- well above the 600 GB floor.

### Step 2: Arm list
- `$TMPDIR/c1_arms.txt` written: B1's 54-line multicast regression list (verbatim from b1_regress.txt) + 6 rung-17
  `off` arms + 4 rung-19 `off` arms + 6 rung-18 8x4 arms + 6 rung-20 union arms.
- `grep -vc '^#'`: 76 arm lines. Matches Expected (76).

### Step 3: Baseline builds
- 76-arm build (`xargs -P4 -L1`, `make BUILDDIR=c0_<name> ... all`), run detached via nohup (background):
  76/76 `rc=0`. No failures -- no arm dropped from `c1_arms.txt`.
- Baselines then made read-only (`chmod -R a-w`) for every `c0_<name>` dir.
- No-op `make all` re-check on read-only dirs (per brief, plus controller addendum extending rung-18 coverage to
  all three c0_r18_*_ps1 baselines Task 17 dispatches, not only off):
  - rung 17 (`c0_r17_c2_off_ps0`): rc=0 steps=0
  - rung 18 (`c0_r18_off_ps1`): rc=0 steps=0
  - rung 18 (`c0_r18_column_ps1`, controller addendum): rc=0 steps=0
  - rung 18 (`c0_r18_span_ps1`, controller addendum): rc=0 steps=0
  - rung 20 (`c0_r20_off_ps1`): rc=0 steps=0
  All five match Expected (rc=0 steps=0).

### Step 4: Llama baselines (iron options stamp)
- `$TMPDIR/c_llama_stamp.py` written verbatim per the brief.
- `amd-iron-ctrlpkt` HEAD (`$TMPDIR/c0_amd_iron_head.txt`): `cd256e3156dc0ff8ddf0a19f7f9da52e99e1288c` (matches the
  `cd256e3` commit named in the brief). `git status --short | wc -l` = 0 (clean tree).
- Existing (pre-stamp) `build_elf/{ctrlpkt,ctrlpkt_column,ctrlpkt_span,ctrlpkt_parallel,ctrlpkt_parallel_column,
  ctrlpkt_parallel_span}` moved to `build_elf_pre_stamp/` (about 250 GB).
- Rebuild logs, one arm alone first then five at `-P2` (`AIECC_EXTRA_FLAGS=--dump-intermediates`):
  - `ctrlpkt` (solo): rc=0, "[build-only] ctrlpkt fused decode compiled in 1256s"
  - `ctrlpkt_column`: rc=0, "... compiled in 1046s"
  - `ctrlpkt_span`: rc=0, "... compiled in 1053s"
  - `ctrlpkt_parallel`: rc=0, "... compiled in 1210s"
  - `ctrlpkt_parallel_column`: rc=0, "... compiled in 1134s"
  - `ctrlpkt_parallel_span`: rc=0, "... compiled in 1102s"
  All 6/6 rc=0, all N > 600s (real compiles, no cache hits). All match Expected.
- STAMP check (`c_llama_stamp.py <m> build_elf/<m>`): **6/6 STAMP-OK** (ctrlpkt, ctrlpkt_column, ctrlpkt_span,
  ctrlpkt_parallel, ctrlpkt_parallel_column, ctrlpkt_parallel_span). Each stamp saved to
  `$TMPDIR/llama_stamp_<m>.txt`. No STAMP-BAD.
- All six `build_elf/<m>` then made read-only (`chmod -R a-w`).
- `build_elf_c0/expand/` created and populated: `cp -a build_elf/fused_op.elf build_elf/fused_op_fused.mlir.d
  build_elf_c0/expand/` -- both present (`fused_op.elf` 13113344 bytes, `fused_op_fused.mlir.d/` 230 entries).
- Reference logits file `$TMPDIR/llama_logits_expand.npy` exists (513152 bytes, from the earlier expand run).
- `build_elf_pre_stamp/` (about 250 GB): **kept, deletion deferred** per controller ruling 3 (1.4 TB free, cost
  of keeping is zero, deletion is irreversible) -- NOT removed, overriding the brief's Step 4 instruction to
  remove it once logged.
- All of the above matches Expected except the deliberate ruling-3 deviation (kept, not deleted).

### Step 5: Device health (`xrt-smi validate`)
- Run detached (`run_in_background`, output redirected to `$TMPDIR/c0_validate.log`, never piped/killed/
  timeout-wrapped), polled for exit. Finished well within the 15-minute cap.
- `grep -ac PASSED $TMPDIR/c0_validate.log` = **3**. No `FAILED` lines. rc=0 ("Validation completed").
- Matches Expected (3).

### Task 0 concurrency note
- Another agent ran the offline tools suite in rung 19 `tools/` concurrently with this task's Step 4/5 work; it
  did not touch llama or the device, and no interference was observed.

### Task 0 summary
All five steps DONE, clean:
- L0 = 653 discovered / 642 pass / 10 unsupported / 1 xfail / 0 fail. T0 = 75 tests OK.
- 76/76 baseline arms built rc=0; 5/5 read-only no-op checks rc=0 steps=0.
- 6/6 llama arms rebuilt rc=0 (all N>600s); 6/6 STAMP-OK; expand copy and logits reference both present.
- `xrt-smi validate`: 3 PASSED.
- Two deliberate deviations, both per explicit rulings, neither a failure: (1) ninja install rebuilt aiecc +
  a wheel, so the *fresh* install was used as the baseline toolchain; (2) `build_elf_pre_stamp/` kept in place
  (deletion deferred), not removed.
Task 9 Step 6: A=gemv_rope B=rmsnorm X=1

## Task 9: rung 20 --entries A,B,A (2026-09-26) -- BLOCKED at the 12-class control
- Commits: 7444edaee campaign.py one re-run rule; 0533d6117 rung 20 host --entries.
- Pair search: `c9_pair.py` on c0_r20_off_ps1 gave 189 candidates. The first one tried matched:
  `gemv_rope rmsnorm 1: {0x4400} {0x400} {0x4400}` (over/apply, pass 0, shim (1,0) MUX_CONFIG, 0x1F000). It is the
  only candidate traced. Chosen: A=gemv_rope B=rmsnorm X=1 (`$TMPDIR/c9_pair.txt`).
  - input_physical.mlir: gemv_rope shim_mux_1_0 = {DMA:0->North:3, DMA:1->North:7, North:2->DMA:0, North:3->DMA:1}.
    rmsnorm shim_mux_1_0 = {DMA:0->North:3} only. rmsnorm switchbox_1_0 packet_rules(South:3) has overlay rules
    only, and no South:3 connect (`$TMPDIR/c9_pair_evidence.txt`).
- Offline gates on all six c0_r20 builds: sync_sat A,B,A 6/6 GREEN; A 6/6 GREEN; all12 6/6 GREEN
  (`c10_r20_all12.txt` = rmsnorm,gemv_rope,gemv_kv,repeat,gemv_scale,transpose,gemv_softmax,gemv_attn_out,
  residual_add,gemv_ffn_rms,gemv_ffn_swr,gemv_out_head). wormhole SAFE on off/column/span ps1. artifact_diff
  c0 vs h9: 6/6 identical.
- Device batch c9d (h9_ copies; WARMUP=0 ITERS=1 TIMEOUT=10000):
  - pre: validate 3.

  | # | arm | list | exit | result |
  |---|---|---|---|---|
  | 1 | off_ps0 | ENTRIES=A | 0 | PASS lat 1570 us |
  | 2 | off_ps0 | ENTRY=A | 0 | PASS lat 1629 us |
  | 3 | off_ps0 | A,B,A | 0 | PASS lat 1367 us |
  | 4 | off_ps1 | A,B,A | 0 | PASS lat 289 us |
  | 5 | column_ps0 | A,B,A | 0 | PASS lat 405 us |
  | 6 | column_ps1 | A,B,A | 0 | PASS lat 274 us |
  | 7 | span_ps0 | A,B,A | 0 | PASS lat 739 us |
  | 8 | span_ps1 | A,B,A | 0 | PASS lat 278 us |
  | 9 | off_ps0 | all12 | 4 | rc=2 `error: main:gemv_ffn_rms (list position 10) timed out; no further dispatch` |
  | 10-14 | off_ps1, column_ps0/1, span_ps0/1 | all12 | not run | batch stopped |

  - Run 9: positions 1-9 completed and matched (no mismatch line); position 10 hung. No re-run.
  - post: validate 3. 14 new kernel lines, all amdxdna: `aie2_tdr_detect: TDR timeout detected` + health report
    (Context ID 15, DPU PC 0xffffffff, TXN OP ID 0xffffffff, Context PC 0x28b060ad, fatal error fields 0).
  - Logs: `$TMPDIR/c9_device.log`, `c9d_run9_t1.log`, `c9d_kmsg_new.log`, `c9d_validate_{pre,post}.log`.

## Task 10: `sync_sat.py` checkpoint on every shipped arm and llama (2026-09-26) -- the gate for V2/G1/S2/V4/V1

- Ruling: G3 dropped (Tasks 9, 11-18 withdrawn); this checkpoint now gates the kept revision-5 items (V2, G1, S2,
  V4, V1), not G3. sync_sat's seed cross-check, image diff and `stream_diff.py` are gone (`--seed-required`/`--diff`
  removed with them); the tool's own `--entries` and `--overlap` stay. The rung 20 12-class-run protocol (12 singles
  + the ordered 12-class list, 13 runs/arm) is kept; the A,B,A runs and the `ALL12-SAME` check are dropped (G3-only).
- Step 1 (rung arms, 76 arms from `c1_arms.txt`): 70 single-runlist runs (rungs 17-19) + 78 rung-20 runs (6 arms x
  13) = 148 runs. **148/148 rc=0 GREEN, findings=0, overlap=0 on every run.**
- Step 2 (six llama arms, background, 2 at a time, `$TMPDIR/llama_run/build_elf/<m>/fused_op_fused.mlir.d`
  read-only): **6/6 GREEN**, entries=322, tokenless_data=4706, tokenless_data_unclosed=2393, unknown_words=32,
  overlap=2 on every arm (matches the audit's per-token figures exactly). Wall times: ctrlpkt 3:22.69, ctrlpkt_column
  1:56.84, ctrlpkt_span 1:57.44, ctrlpkt_parallel 3:06.93, ctrlpkt_parallel_column 1:54.86, ctrlpkt_parallel_span
  1:50.53 (all well under the brief's ~3 min estimate except the two unpaired-with-a-faster-sibling runs, ctrlpkt and
  ctrlpkt_parallel, which land right at it).
- Step 3: all green, no RED anywhere -- no finding to root-cause, no scope decision needed from the user beyond the
  overlap scoping below.
- Step 4 (overlap scoping): every rung arm's overlap list is empty (154 runs total, 0 overlap addresses outside
  llama). Every llama arm's list holds exactly the same one instance at two addresses: `op9_Softmax` host-writes of
  core locks 4/5 (0x1F040/0x1F050, col 0, row 2; 0x21F040/0x21F050 full-address form), recurring at all 16
  `op9_Softmax` occurrences/token, after the payload's own zero-then-init of the same locks (`AIERT.cpp:681-711`).
  Data memory 0x1400 (also host-written there) is not in the report: no payload write reaches it. This is the
  FT4b-x race class (live): MMIO vs. stream packets are unordered on hardware, so nothing shows the payload's lock-4
  init lands before the host's set; a loss there hangs the output sync on that core. It rests on the stream-landing
  assumption plus the enable epoch's extra drain and host round trip between the config drain and the RTP writes.
  G1 (drops the enable epoch) and V2 (moves the entry boundary) must address it in their pre-device argument --
  recorded, not silently green.
- Known coverage limit: every shipped build carries exactly one LOAD_PDI (`main:init`'s only), so the tool's four
  LOAD_PDI models cannot diverge on any shipped arm; no register across all 154 runs ends with more than one
  possible value in its tracked image.
- Step 5: rung 19 README section "`sync_sat.py` checkpoint" written in current-state prose (inputs/rules/models,
  the FT1-FT9b falsifier list with test names, the per-arm counts and llama table, the overlap lists and their
  written scope, the known coverage limit and the four labelled assumptions -- stream landing by drain, host MMIO
  vs payload, DEFVAL initial image, tokens surviving command boundaries -- and the `input_physical.mlir` read).
  Committed subject-only, no trailer.
- Full raw results: `$TMPDIR/c10_rc_rungs.txt`, `$TMPDIR/c10_rc_llama.txt`, `$TMPDIR/c10_table.txt` (154 rows),
  `$TMPDIR/c10_overlap_<arm>[_<cls>].tsv` (rung arms) and `$TMPDIR/c10_overlap_llama_<m>.tsv` (llama).

### Task 10 summary
All green: 148/148 rung runs + 6/6 llama arms, zero findings anywhere. No RED, so no user ruling needed on a
finding; the overlap lists are recorded and scoped in writing (rung: none; llama: the op9_Softmax RTP lock pair,
already a known, named FT4b-x instance that G1 and V2 must carry into their own pre-device arguments). The
checkpoint that gates V2, G1, S2, V4 and V1 is satisfied.
