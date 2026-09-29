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


class HbStream(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.bin = os.path.join(self.d, "fake_stream")
        with open(self.bin, "w") as f:
            f.write(FAKE)
        os.chmod(self.bin, 0o755)
        self.log = os.path.join(self.d, "hb.log")
        self.env = dict(os.environ, HB_STREAM_BIN=self.bin, TMPDIR=self.d, HB_BUILD_PATTERN="[n]o_such_build_zz")

    def run_hb(self, *args, env=None):
        return subprocess.run(["bash", HB, *args], env=env or self.env, capture_output=True, text=True)

    def lines(self):
        with open(self.log) as f:
            return f.read().splitlines()

    def test_level2_runs_pinned_and_logs_bandwidth(self):
        r = self.run_hb("2", "1", self.log)
        self.assertEqual(r.returncode, 0, r.stderr)
        runs = [l for l in self.lines() if "triad=" in l]
        self.assertGreaterEqual(len(runs), 1)
        # 8 threads, pinned to 8 CPUs, 4 per CCD (the fake reports nproc under taskset as its Scale rate)
        self.assertRegex(runs[0], r"level=2 threads=8 cpus=4-7,12-15 copy=8000.5 scale=8000.0 add=3000.0 triad=800.25$")
        self.assertRegex(self.lines()[-1], rf"level=2 SUMMARY runs={len(runs)} triad_median=800.25 copy_median=8000.5")

    def test_levels_map_to_threads(self):
        for lev, thr, ncpu in (("1", 4, 4), ("3", 16, 16)):
            os.path.exists(self.log) and os.remove(self.log)
            self.assertEqual(self.run_hb(lev, "1", self.log).returncode, 0)
            self.assertIn(f"threads={thr} ", self.lines()[0])
            self.assertIn(f"scale={ncpu * 1000}.0", self.lines()[0])
            self.assertNotRegex(self.lines()[0], r"cpus=(0|16)[,-]")  # core 0 stays the host's

    def test_level0_is_no_corunner_for_the_duration(self):
        t = time.time()
        r = self.run_hb("0", "1", self.log)
        self.assertEqual(r.returncode, 0)
        self.assertGreaterEqual(time.time() - t, 1.0)
        self.assertEqual(len(self.lines()), 1)
        self.assertIn("level=0 threads=0 no co-runner", self.lines()[0])

    def test_bad_arguments(self):
        self.assertEqual(self.run_hb("4", "1", self.log).returncode, 2)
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


if __name__ == "__main__":
    unittest.main()
