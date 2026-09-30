#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of hb_stream.sh with a fake STREAM binary (HB_STREAM_BIN) and a build-guard pattern (HB_BUILD_PATTERN)."""

import os
import signal
import subprocess
import tempfile
import time
import unittest

HB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hb_stream.sh")
# STREAM's output shape; the rates encode the thread count and the CPU affinity it was given
FAKE = """#!/usr/bin/env bash
n=$(nproc)
echo "Function    Best Rate MB/s  Avg time     Min time     Max time"
echo "Copy:           $((OMP_NUM_THREADS * 1000)).5     0.1  0.1  0.1"
echo "Scale:          $((n * 1000)).0     0.1  0.1  0.1"
echo "Add:            3000.0     0.1  0.1  0.1"
echo "Triad:          $((OMP_NUM_THREADS * 100)).25     0.1  0.1  0.1"
sleep 0.3
"""

# a fake hb_gpu.py: <duration_s> <log>; writes a rate line, then runs for the duration (or exits nonzero when FAKE_GPU_FAIL is set)
FAKE_GPU = """#!/usr/bin/env bash
if [ -n "$FAKE_GPU_FAIL" ]; then echo "no vulkan device" >&2; exit 7; fi
echo "$(date +%s) level=g gpu copy=100000.0 readwrite=200000.0" >> "$2"
echo $$ > "$FAKE_GPU_PID"
exec sleep "$1"
"""


class HbStream(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.bin = os.path.join(self.d, "fake_stream")
        with open(self.bin, "w") as f:
            f.write(FAKE)
        os.chmod(self.bin, 0o755)
        self.log = os.path.join(self.d, "hb.log")
        self.gpu = os.path.join(self.d, "fake_gpu")
        with open(self.gpu, "w") as f:
            f.write(FAKE_GPU)
        os.chmod(self.gpu, 0o755)
        self.gpupid = os.path.join(self.d, "gpu.pid")
        self.env = dict(
            os.environ,
            HB_GPU_BIN=self.gpu,
            FAKE_GPU_PID=self.gpupid,
            HB_STREAM_BIN=self.bin,
            TMPDIR=self.d,
            HB_BUILD_PATTERN="[n]o_such_build_zz",
        )

    def run_hb(self, *args, env=None):
        return subprocess.run(
            ["bash", HB, *args], env=env or self.env, capture_output=True, text=True
        )

    def lines(self):
        with open(self.log) as f:
            return f.read().splitlines()

    def test_level2_runs_pinned_and_logs_bandwidth(self):
        r = self.run_hb("2", "1", self.log)
        self.assertEqual(r.returncode, 0, r.stderr)
        runs = [l for l in self.lines() if "triad=" in l]
        self.assertGreaterEqual(len(runs), 1)
        # 8 threads, pinned to 8 CPUs, 4 per CCD (the fake reports nproc under taskset as its Scale rate)
        self.assertRegex(
            runs[0],
            r"level=2 threads=8 cpus=4-7,12-15 copy=8000.5 scale=8000.0 add=3000.0 triad=800.25$",
        )
        self.assertRegex(
            self.lines()[-1],
            rf"level=2 SUMMARY runs={len(runs)} triad_median=800.25 copy_median=8000.5",
        )

    def test_levels_map_to_threads(self):
        for lev, thr, ncpu in (("1", 4, 4), ("3", 16, 16)):
            os.path.exists(self.log) and os.remove(self.log)
            self.assertEqual(self.run_hb(lev, "1", self.log).returncode, 0)
            self.assertIn(f"threads={thr} ", self.lines()[0])
            self.assertIn(f"scale={ncpu * 1000}.0", self.lines()[0])
            self.assertNotRegex(
                self.lines()[0], r"cpus=(0|16)[,-]"
            )  # core 0 stays the host's

    def test_level0_is_no_corunner_for_the_duration(self):
        t = time.time()
        r = self.run_hb("0", "1", self.log)
        self.assertEqual(r.returncode, 0)
        self.assertGreaterEqual(time.time() - t, 1.0)
        self.assertEqual(len(self.lines()), 1)
        self.assertIn("level=0 threads=0 no co-runner", self.lines()[0])

    def test_bad_arguments(self):
        self.assertEqual(self.run_hb("4", "1", self.log).returncode, 2)
        self.assertEqual(self.run_hb("gx", "1", self.log).returncode, 2)
        self.assertEqual(self.run_hb("1", "x", self.log).returncode, 2)
        self.assertEqual(self.run_hb("1", "1").returncode, 2)

    def test_refuses_during_a_build(self):
        tag = "hbguard_zz_build"
        p = subprocess.Popen(["bash", "-c", f"exec -a {tag} sleep 30"])
        try:
            env = dict(self.env, HB_BUILD_PATTERN=f"[h]bguard_zz_build")
            r = self.run_hb("1", "5", self.log, env=env)
            self.assertEqual(r.returncode, 3)
            self.assertIn("REFUSED: a build is running", self.lines()[0])
        finally:
            p.kill()
            p.wait()

    def test_sigterm_ends_it(self):
        p = subprocess.Popen(["bash", HB, "2", "60", self.log], env=self.env)
        time.sleep(0.8)
        t = time.time()
        p.send_signal(signal.SIGTERM)
        p.wait(timeout=5)
        self.assertLess(time.time() - t, 2.0)
        self.assertRegex(self.lines()[-1], r"level=2 SUMMARY runs=\d+ ")

    def test_hup_kills_the_child_and_summarizes(self):
        p = subprocess.Popen(["bash", HB, "1", "60", self.log], env=self.env)
        time.sleep(0.8)
        p.send_signal(signal.SIGHUP)
        p.wait(timeout=5)
        self.assertIn("SUMMARY", self.lines()[-1])

    def test_no_run_outlasts_the_duration(self):
        slow = os.path.join(self.d, "slow_stream")
        with open(slow, "w") as f:
            f.write(FAKE.replace("sleep 0.3", "sleep 5"))
        os.chmod(slow, 0o755)
        t = time.time()
        r = self.run_hb("1", "1", self.log, env=dict(self.env, HB_STREAM_BIN=slow))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(time.time() - t, 3.0)
        self.assertIn("run cut at the duration (discarded)", self.lines()[0])
        self.assertIn("SUMMARY runs=0 triad_median=NA copy_median=NA", self.lines()[-1])

    def test_g2_runs_stream_beside_the_gpu_and_term_kills_the_gpu_child(self):
        p = subprocess.Popen(["bash", HB, "g2", "60", self.log], env=self.env)
        time.sleep(2.0)
        pid = int(open(self.gpupid).read())
        os.kill(pid, 0)  # the fake GPU child is alive
        p.send_signal(signal.SIGTERM)
        p.wait(timeout=5)
        time.sleep(0.3)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        txt = "\n".join(self.lines())
        self.assertIn("level=g gpu copy=100000.0", txt)
        self.assertRegex(txt, r"level=g2 threads=8 cpus=4-7,12-15 ")
        self.assertRegex(self.lines()[-1], r"level=g2 SUMMARY runs=\d+ ")

    def test_g_alone_logs_the_gpu_and_term_summarizes(self):
        p = subprocess.Popen(["bash", HB, "g", "60", self.log], env=self.env)
        time.sleep(1.0)
        pid = int(open(self.gpupid).read())
        p.send_signal(signal.SIGTERM)
        p.wait(timeout=5)
        time.sleep(0.3)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertIn("level=g gpu copy=", self.lines()[0])
        self.assertRegex(self.lines()[-1], r"level=g SUMMARY ")

    def test_failing_gpu_child_is_an_error_at_both_gpu_levels(self):
        env = dict(self.env, FAKE_GPU_FAIL="1")
        for lev in ("g", "g2"):
            if os.path.exists(self.log):
                os.remove(self.log)
            r = self.run_hb(lev, "20", self.log, env=env)
            self.assertEqual(r.returncode, 1, lev)
            self.assertIn(
                f"level={lev} ERROR: the GPU co-runner exited (rc=7)",
                "\n".join(self.lines()),
            )

    def test_gpu_child_dying_mid_run_fails_g2(self):
        die = os.path.join(self.d, "die_gpu")
        with open(die, "w") as f:
            f.write(
                '#!/usr/bin/env bash\necho "$(date +%s) level=g gpu copy=1.0 readwrite=2.0" >> "$2"\nsleep 1.5\nexit 9\n'
            )
        os.chmod(die, 0o755)
        r = self.run_hb("g2", "20", self.log, env=dict(self.env, HB_GPU_BIN=die))
        self.assertEqual(r.returncode, 1)
        self.assertIn("ERROR: the GPU co-runner exited (rc=9)", "\n".join(self.lines()))

    def test_stream_source_sha256_is_checked(self):
        os.makedirs(os.path.join(self.d, "hb_stream"))
        with open(os.path.join(self.d, "hb_stream", "stream.c"), "w") as f:
            f.write("int main(void) { return 0; }\n")
        env = {k: v for k, v in self.env.items() if k != "HB_STREAM_BIN"}
        r = self.run_hb("1", "1", self.log, env=env)
        self.assertEqual(r.returncode, 4)
        self.assertIn("is not the reference a52bae5e", self.lines()[0])
        self.assertFalse(
            os.path.exists(os.path.join(self.d, "hb_stream", "stream_80M"))
        )


if __name__ == "__main__":
    unittest.main()
