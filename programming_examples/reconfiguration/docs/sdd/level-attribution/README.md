# Latency-level attribution (2026-09-27/28)

Scripts, arm lists and parsed results of campaigns `lv1`-`lv10`, which attribute rung 18's discrete latency levels.
The record is rung 18 README, "What the latency levels are: the NPU's idle state between dispatches". The
step-by-step log is the vault lab note `lab-ctrl-mcast-cost-model`.

- **Driver.** `lv_campaign.py` wraps the unchanged `19-ctrl-multicast-bench/tools/campaign.py` `run_arm`. It adds
  host-side conditions per invocation: `spin`, `spinN,M`, `pinN`, `memdram`, `memcache` and `gapG`. It also records
  per-invocation cpuidle, child-CPU and kworker deltas.
- **Bracket.** `lv_run.sh` puts the validate and kernel-journal bracket around it.
- **Paths.** The scripts carry the workspace paths they ran with; raw samples stayed in the workspace `tmp/`.
- **Harness patch.** `ts_patch.py` is the first harness patch (timestamps). The final harness code is in
  `common/harness.h`.
