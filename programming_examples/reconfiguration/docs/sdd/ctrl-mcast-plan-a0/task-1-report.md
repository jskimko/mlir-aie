# Task 1 report: record corrections owed

## What was done

Re-derived the critical-path-word figures the two drain corrections rest on, then wrote dated, additive
corrections in both rung READMEs and the vault lab, and committed mlir-aie and the vault separately.

### Step 1: decode (measured)

Command run verbatim from the brief, from
`/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/programming_examples/reconfiguration/17-whole-array-matmul`
with `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh`:

```
g3_ps1 critical-path words 3648
d_g3_ps1 critical-path words 2424
d_g4_ps1 critical-path words 7320
d3_g4_ps1 critical-path words 6849
```

All four figures match the brief's expected values exactly:
- `g3_ps1` 3648, `d_g3_ps1` 2424, difference 1224 words.
- `d_g4_ps1` 7320, `d3_g4_ps1` 6849, difference 471 words.

No divergence from the brief to ledger.

### Step 2: corrections written

- `programming_examples/reconfiguration/17-whole-array-matmul/README.md` — appended a new paragraph
  "**Correction (2026-09-24, cost-model review).**" at the end of "Latency: a drain against a byte" (after the
  existing "Independent rest chains (same day...)" paragraph, which was itself the section's last content).
  States both drain contrasts also moved critical-path bytes (with the measured figures above), that
  "a drain costs about 4 us" and "one drain ~ 27 KB" are therefore confounded contrasts and not measured drain
  costs, and that the smoke columns of the COLS tables (warmup 1, iters 6) sit 33-48 us above campaign figures
  (warmup 5, iters 30) for the same ELF. Original paragraphs untouched.
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md` — appended a new paragraph
  "**Correction (2026-09-24, cost-model review).**" immediately after the "Independent rest chains (2026-09-24)"
  subsection's last bullet ("Latency", the `g4`/`g3a` paragraph) and before the next `##` heading
  ("Offline multicast masterset check"). States the `d_g4_ps1` - `d3_g4_ps1` drain contrast also moved
  critical-path bytes (7320 vs 6849, 471-word difference), so the "+4.0 us" pairing is confounded, not a
  measured drain cost. Original paragraphs untouched.
- Vault `3-lab/ctrl-pkt/lab-ctrl-mcast-latency.md` (worktree at
  `/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian`, branch `ctrl-pkt-reconf-bcast-0`) — appended a new
  Progress entry `### 2026-09-24 — correction: the drain contrasts are confounded with critical-path bytes`
  after the "Open." paragraph of the prior 2026-09-24 entry and before "## Background". States both figures,
  the confounded-contrast conclusion for the `g3_ps1`/`d_g3_ps1` and `g4` pairs, the 33-48 us smoke offset
  (rung 17/18 tables, warmup 1/iters 6 vs warmup 5/iters 30), and cites the spec
  `ctrl-mcast-cost-model-spec.md` ("Facts the design rests on") plus the two mlir-aie README sections. Prior
  paragraphs untouched.

The smoke-offset figure (33-48 us) was not re-derived; it is cited from the spec's "Facts the design rests on" /
Noise bullet as instructed, which itself attributes it to warmup 1/iters 6 vs warmup 5/iters 30 on the same ELF.

## Verification

- `pre-commit run --hook-stage pre-push --files <the two READMEs>`: all applicable hooks passed (REUSE
  compliance, copyright notice format, trailing whitespace, end-of-file, merge-conflict/case-conflict/large-file
  checks; format/lint hooks skipped, no matching files).
- `git diff` on both READMEs before commit: confirmed each change is a pure append at the end of its section,
  no existing lines touched.
- `git status --short` on the two README paths after commit: clean (fully committed). The other untracked
  build-directory entries under `17-whole-array-matmul/` visible in `git status` predate this task (present in
  the conversation's starting git-status snapshot) and are untouched by this task.
- Vault `git status --short` after commit: clean; `git log --oneline -3` on the vault confirms the new commit
  is on top of the existing `ctrl-pkt-reconf-bcast-0` branch history, not landed to main.

## Files changed

- `programming_examples/reconfiguration/17-whole-array-matmul/README.md` (+7 lines)
- `programming_examples/reconfiguration/19-ctrl-multicast-bench/README.md` (+5 lines)
- (vault, separate repo) `3-lab/ctrl-pkt/lab-ctrl-mcast-latency.md` (+3 lines)

## Commits

- mlir-aie: `b5481c214` — `reconfig: correct the drain contrasts -- confounded with critical-path bytes`
- vault (`obsidian`, branch `ctrl-pkt-reconf-bcast-0`, not landed): `6de816f` —
  `ctrl-pkt: correction -- drain contrasts confounded with critical-path bytes`

## Self-review

Read both README diffs and the vault diff in full after writing (`git diff` before staging, `git show` after
commit). Confirmed:
- No device commands were run (decode is a pure Python/offline computation over persisted `.prj` project dirs).
- No original paragraph was edited in any of the three files — every change is a new paragraph/entry appended
  at a section boundary.
- The two commit subjects match the brief's mlir-aie subject verbatim and the task instructions' vault subject
  pattern.
- No AI trailer in either commit message (subject-only, per constraints.md).
- Figures quoted in all three files are internally consistent with each other and with the Step 1 output.
- The rung 19 correction paragraph is scoped to only the `d_g4_ps1`/`d3_g4_ps1` pair, per the brief ("the same
  drain statement for the g4 pair"), not a restatement of the full rung 17 correction.

## Concerns

None. All measured figures matched the brief's expected values exactly, so there was nothing to ledger as a
divergence. The vault commit is intentionally left unlanded, per the task instructions (landed in Task 11).
