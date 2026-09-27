# Brief: checkpoint records for cost-model phase A0 and what followed it

You write the durable record of work already done and measured. You do not run anything on the device and you do not
change code. Every number you write must come from the sources below; copy figures exactly, never recompute them
differently. Where the ledger labels something a hypothesis, the record says hypothesis.

## Sources (read all)
- Ledger (the chronological record, rulings included): /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/.superpowers/sdd/ctrl-mcast-plan-a0/progress.md
- Plan and spec: programming_examples/reconfiguration/docs/ctrl-mcast-plan-a0.md, docs/ctrl-mcast-cost-model-spec.md
- Result files in /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp: a0_protocol.json, a0_aa_grid.json, a0_pc_pccal.json,
  a0_pc_pcrec.json, a0_pc_pcmed.json, a0_token.json, a0_t10_sel.json, a0_gate_in.json, a0_gate_report.json,
  a0_fold_result.txt, a0_union_gates.txt, cp_fl.txt (floor), lt_L1.txt / lt_L2.txt (llama campaigns; parse with
  `source tmp/env.sh; python3 tmp/llama_timing_parse.py L1` and `... L2` for the tables), cp_r18.txt (rung 18).
- Reports: task-*-report.md, audit-mcast-overhead-report.md, rung18-mcast-report.md (same directory as the ledger).
- Vault conventions: read /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian/3-lab/ctrl-pkt/lab-ctrl-mcast-cost-model.md
  (existing Progress entries = the style) and 1-maps/ctrl-pkt/ctrl-pkt.md (the hub: "▶ Latest" callouts; the previous
  Latest becomes "~~▶ Latest~~ Prior (date)" exactly as the existing ones do). Vault notes are code-free prose.
  Edit ONLY the worktree /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/obsidian (branch ctrl-pkt-reconf-bcast-0),
  never ~/obsidian. Updates are additive.

## What to write
mlir-aie (repo /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie):
1. Rung 17 README: section "Frozen latency protocol (A0)": the A/A grid (curves, W=20 frozen and why, the statistic
   q10, sds, n_A1=221), the positive control (P=4000 calibration + recovery in q10, and the median half at the gate n),
   the build-noise fact (md5 differs, masked-identical), and the floor instrument result (fl_col8 full vs data).
2. Rung 19 README: the tools campaign.py (incl. label@builddir, NOTRUN rules), lat_stats.py, gate.py (the
   pre-registration commit 9978bdd71 and what it freezes). Short, engineering-tracker style like the rest of it.
3. Rung 18 README: the CTRL_MCAST knob and the pure-reconfiguration campaign (8x4, trivial compute): the 6-arm table,
   paired contrasts, structure (bytes/config, epochs/BDs), and the per-drained-transfer figures.
4. Rung 20 README: add (append) the device results: references + poison coverage (gemv_kv note), 84/84 correctness,
   planted defect, the selection block, the token denominator, the interval block (7956/7956), per-class table, and
   the gate outcome `does_not_pay lo=0.0012 hi=0.0040` with point fractions; then the llama 322-config end-to-end
   results (both campaigns, the serial-flag correction stated plainly: the first campaign's "serial" arms were
   parallel builds; the second campaign's serial arms are genuine), and the audit's findings (as findings, with its
   hypotheses labelled). Also add rung 20 to reconfiguration/README.md's rung index in the same style as its neighbours.
5. docs/ctrl-mcast-cost-model-spec.md: one dated Status line (2026-09-25) at the top: A0 outcome and a pointer to
   rung 20's README. Do not otherwise edit the spec.
Commit mlir-aie: `reconfig: cost model A0 -- protocol, floor, decode union, gate outcome, llama and pure-reconfig follow-ups`
(subject only, no trailer; run `pre-commit run --hook-stage pre-push --files <changed files>` first). Stage by path.

amd-iron (/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-iron-ctrlpkt, branch ctrl-pkt-reconf-bcast-0-llama):
the working tree holds an uncommitted fix (serial ctrlpkt methods pass --ctrlpkt-parallel-shims=false). Add to
iron/applications/llama_3.2_1b/README.md's reconfiguration section the new methods (ctrlpkt[_parallel][_column|_span]),
the default-parallel fact, AIECC_EXTRA_FLAGS and LLAMA_DISPATCH_LOG. Commit: `iron: serial ctrlpkt methods pass
--ctrlpkt-parallel-shims=false (aiecc defaults it on); README: multicast methods, dispatch log`. amd-iron has no
pre-commit config; subject only.

amd-npu (/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/amd-npu): if llama-fold/decode-ctrlpkt/README.md lacks the
fold result and a pointer to rung 20, add them; commit `llama-fold: decode-ctrlpkt README -- fold result, rung 20 pointer`.

Vault (commit on its branch, do NOT land — the controller lands):
6. lab-ctrl-mcast-cost-model.md: a Progress entry `### 2026-09-25 — A0 executed: multicast does not pay on decode;
   delivery cost is waits, not bytes` covering: what was built, the frozen instrument, the gate result, the llama
   end-to-end (both schedules, the correction), rung 18 pure reconfiguration, the audit, the reading (shim-parallel
   delivery and multicast remove the same per-transfer cost, so they substitute), the rulings the user should know
   (list them from the ledger's "Ruling" lines with their cost-if-wrong), and "Next" (checkpoint done; then planned
   fixes of span's avoidable costs, generic drain/op reductions, per-op/per-drain cost measurement toward an
   autonomous lock-sequenced pipeline). Update its frontmatter `verdict:` and `updated:` additively (append to the
   verdict, do not delete it).
7. Hub 1-maps/ctrl-pkt/ctrl-pkt.md: a new "▶ Latest (2026-09-25)" callout (demote the current Latest to Prior).
8. lab-ctrl-mcast-latency.md: a short dated Progress entry pointing to the cost-model lab for the serial-vs-parallel
   and pure-reconfiguration measurements that supersede its open questions (additive).
Vault commit: `ctrl-pkt: A0 executed -- multicast does not pay on decode; delivery cost is waits, not bytes`.

## Style
- Prose describes measured state; no "we", no process narration, no plan discussion. Plain sentences.
- Every figure: its unit, its n or interval where the source has one. Measured vs hypothesis explicit.
- Do not dispatch subagents. Report: files changed, the four commit hashes, anything in the sources you found
  inconsistent (do not resolve it yourself — list it). Write the report to
  /home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/mlir-aie/.superpowers/sdd/ctrl-mcast-plan-a0/records-report.md
  and reply in under 15 lines.
