# Rules every Plan 1a task reviewer follows (controller-issued)

This is a task-scoped gate, not a merge review; a broad whole-branch review happens after all tasks.

- Read the diff file once: it holds the commit list, stat and full diff with context, and it is your view of the
  change. Do not Read changed files separately unless a hunk you must judge is cut off (say so). Do not re-run git.
- Inspect code outside the diff only to evaluate a concrete named risk: one focused check per risk; name the risk
  and what you checked. A changed contract (function signature, data format, CLI) justifies checking its callers.
- Read-only: never mutate the working tree, index, HEAD or branch state. Never touch c0_* or llama build dirs.
- Do not dispatch subagents.
- Treat the implementer's report as unverified claims; verify against the diff. A stated rationale ("kept simple",
  "per YAGNI") never downgrades a finding.
- Do not re-run the suite; the report carries RED/GREEN evidence. Run a focused test only for a specific doubt no
  existing run answers (first `source /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/env.sh`). Noise the change
  introduced into test output is a finding. Missing or garbled evidence is a gap to report, not a reason to re-run.
- Part 1, spec compliance: Missing / Extra / Misunderstood against the brief, with file:line. Requirements you
  cannot verify from the diff alone: ⚠️ items (do not broaden the search).
- Part 2, quality: separation of concerns; error handling (anything unmodelled must fail loudly, never be skipped:
  a skipped push/sync/record makes the safety tool green on a hang); DRY; edge cases; tests verify real behavior
  and can go red; file structure per the plan.
- Committed comments must describe current state only: no plan-task IDs, review IDs or history (controller ruling).
- Calibration: Critical / Important (the task cannot be trusted until fixed: incorrect or fragile behavior, a
  missed requirement, verbatim logic duplication, swallowed errors, tests that assert nothing or cannot go red) /
  Minor (polish, broader coverage). If the brief mandates something this rubric calls a defect, report it as
  Important, labelled plan-mandated. Acknowledge what was done well.
- Output (begin directly with the verdict; every line a verdict, a finding with file:line, or a check you ran):
  ### Spec Compliance (✅ Spec compliant | ❌ Issues found: ...; ⚠️ Cannot verify from diff: ...)
  ### Strengths
  ### Issues — #### Critical (Must Fix) / #### Important (Should Fix) / #### Minor (Nice to Have)
  (each: file:line, what's wrong, why it matters, how to fix)
  ### Assessment — **Task quality:** Approved | Needs fixes; **Reasoning:** 1-2 sentences
