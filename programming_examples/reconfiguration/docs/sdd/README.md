# SDD records (archived plan execution history)

Plans on this branch ran under subagent-driven development (SDD). Each plan kept a working directory under
`.superpowers/sdd/<plan>/`, which is git-ignored. This directory is the tracked copy of those records, including the
issues, failed attempts, fix rounds and rulings, so they survive a workspace teardown.

Each `<plan>/` directory holds:

- `progress.md`: the ledger. It records every task's status, commits, fix rounds, review verdicts and each
  `Ruling: <decision> — <why> — <cost if wrong>`.
- `task-*-report.md`: implementer reports. The task briefs are left out because they are verbatim extracts of the plan
  document `docs/<plan>.md`.
- `*review*.md` and `plan-review-*.md`: task, plan and whole-branch review reports.
- `review-ranges.txt`: the commit ranges the reviewers saw. The review diffs themselves are left out; regenerate one
  with `git diff <A>..<B>`.

`scratch-ledgers/` holds the controller's run-by-run notes: builds, gates, device batches and the numbers behind each
record. `c_ledger.md` covers Plan 1a, `g1_ledger.md` covers G1+M0 and `p1_ledger.md` covers P1.
`paper-reqs/` maps the paper draft's evidence requirements to P1 tasks.

| Plan (`docs/<plan>.md`) | Outcome (ledger's last line) |
|---|---|
| xcol-multicast-plan-phase-a | complete (d307e709f) |
| xcol-multicast-plan-phase-b1 | complete (750e1fb..f9ace82) |
| xcol-multicast-plan-independent-chains | complete (34dde9e..6ff47d2) |
| xcol-multicast-plan-shared-prefix-drain | complete (843ab83) |
| xcol-multicast-plan-groups | complete (device 8/8) |
| ctrl-mcast-plan-a0 | complete (device 84/84) |
| ctrl-delivery-plan-1a | complete (sync_sat.py; 148/148 rung + 6/6 llama GREEN) |
| ctrl-delivery-plan-g1-m0 | complete (718e2603e..3eeabbf67) |
| paper-evidence-plan-p1 | complete (3eeabbf67..c064f92bf) |

The records are copies. New plans write to `.superpowers/sdd/`, and are copied here when they finish.
