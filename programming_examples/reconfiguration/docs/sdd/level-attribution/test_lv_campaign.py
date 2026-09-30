#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""lv_campaign.run_arm's COND handling with a fake runner (no make, no device): the E1 C7 hb<L> co-runner bracket
(real hb_stream.sh on a fake STREAM binary), the pin modifier, gapG, and '#' header lines in a map.
"""

import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lv_campaign as lv  # noqa: E402

FAKE_STREAM = """#!/usr/bin/env bash
echo "Copy:           2000.0     0.1  0.1  0.1"
echo "Scale:          2000.0     0.1  0.1  0.1"
echo "Add:            3000.0     0.1  0.1  0.1"
echo "Triad:          1500.0     0.1  0.1  0.1"
sleep 0.2
"""


class FakeRunner:
    """make all: clean (no ==>); make -n run: one ./test.exe line; test.exe: records its command, env and what the
    co-runner log held when it started, then writes a PASS log."""

    def __init__(self, hblog):
        self.hblog, self.calls, self.at_start = hblog, [], None

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if cmd.startswith("make -n"):
            return subprocess.CompletedProcess(
                cmd, 0, stdout="cd d && ./test.exe 8 --iters 30\n", stderr=""
            )
        if cmd.startswith("make"):
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        self.at_start = open(self.hblog).read() if os.path.exists(self.hblog) else ""
        time.sleep(0.5)  # the "device command"
        kw["stdout"].write("0 timeouts\nresult=PASS\n")
        return subprocess.CompletedProcess(cmd, 0)


class HbCond(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.bin = os.path.join(self.d, "fake_stream")
        with open(self.bin, "w") as f:
            f.write(FAKE_STREAM)
        os.chmod(self.bin, 0o755)
        self.log = os.path.join(self.d, "arm.log")
        self.env0 = dict(os.environ)
        os.environ.update(
            HB_STREAM_BIN=self.bin,
            TMPDIR=self.d,
            HB_BUILD_PATTERN="[n]o_such_build_zz",
            HB_WARM_S="0.8",
        )

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env0)

    def run_arm(self, flags):
        fr = FakeRunner(self.log + ".hb")
        r = lv.run_arm("18", "e1_x", flags, self.log, "", runner=fr)
        return r, fr

    def test_hb_brackets_the_device_command_only(self):
        r, fr = self.run_arm("COND=gap60+hb2+pin0,16 COLS=8 ROWS=4 WARMUP=20 ITERS=30")
        self.assertEqual(r, (0, 0, "PASS"))
        # COND is stripped before make; make ran without a co-runner (the log did not exist yet)
        makes = [c for c, _ in fr.calls if c.startswith("make")]
        self.assertTrue(all("COND=" not in c for c in makes))
        cmd, kw = fr.calls[-1]
        self.assertTrue(cmd.startswith("taskset -c 0,16 ./test.exe"), cmd)
        self.assertEqual(kw["env"]["HARNESS_PREGAP_US"], "60")
        # STREAM was streaming when test.exe started: at least one level-2 run logged
        self.assertRegex(
            fr.at_start, r"level=2 threads=8 cpus=4-7,12-15 .*triad=1500.0"
        )
        self.assertNotIn("SUMMARY", fr.at_start)
        # stopped right after: a SUMMARY, and nothing appended afterwards
        hb = open(self.log + ".hb").read()
        self.assertRegex(
            hb.splitlines()[-1], r"level=2 SUMMARY runs=\d+ triad_median=1500"
        )
        time.sleep(0.6)
        self.assertEqual(open(self.log + ".hb").read(), hb)
        self.assertEqual(
            subprocess.run(["pgrep", "-f", self.bin]).returncode, 1
        )  # no STREAM left running

    def test_device_command_failure_still_stops_the_corunner(self):
        for exc in (
            RuntimeError("runner crashed"),
            subprocess.TimeoutExpired("./test.exe", 1),
        ):
            fr = FakeRunner(self.log + ".hb")

            def boom(cmd, _fr=fr, _e=exc, **kw):
                if "./test.exe" in cmd:
                    _fr.at_start = open(self.log + ".hb").read()
                    raise _e
                return FakeRunner.__call__(_fr, cmd, **kw)

            with self.assertRaises(type(exc)):
                lv.run_arm(
                    "18", "e1_x", "COND=gap60+hb3 COLS=8", self.log, "", runner=boom
                )
            self.assertIn(
                "level=3 threads=16", fr.at_start
            )  # STREAM was running when the command failed
            hb = open(self.log + ".hb").read()
            self.assertRegex(hb.splitlines()[-1], r"level=3 SUMMARY runs=\d+")
            self.assertEqual(
                subprocess.run(["pgrep", "-f", self.bin]).returncode, 1
            )  # STREAM stopped
            os.remove(self.log + ".hb")

    def test_level0_is_bracketed_and_leaves_nothing(self):
        r, fr = self.run_arm("COND=gap60+hb0 COLS=8")
        self.assertEqual(r, (0, 0, "PASS"))
        self.assertIn("level=0 threads=0 no co-runner", fr.at_start)
        self.assertTrue(fr.calls[-1][0].startswith("./test.exe"))  # no pin unless asked
        self.assertEqual(
            subprocess.run(
                ["pgrep", "-f", f"hb_stream.sh 0 {lv.HB_MAX_S} {self.log}"]
            ).returncode,
            1,
        )

    def test_refused_corunner_skips_the_device_command(self):
        os.environ["HB_BUILD_PATTERN"] = (
            "[t]est_lv_campaign|[u]nittest"  # "a build is running": this test itself
        )
        r, fr = self.run_arm("COND=gap60+hb1 COLS=8")
        self.assertNotIn("./test.exe", " ".join(c for c, _ in fr.calls))
        self.assertEqual(r[0], 5)
        self.assertIn("HB co-runner level 1 not running", open(self.log).read())
        self.assertIn("REFUSED: a build is running", open(self.log + ".hb").read())

    def _fake_gpu(self, body):
        g = os.path.join(self.d, "fake_gpu")
        with open(g, "w") as f:
            f.write("#!/usr/bin/env bash\n" + body)
        os.chmod(g, 0o755)
        os.environ["HB_GPU_BIN"] = g

    def test_gpu_levels_are_accepted_and_bracket_the_device_command(self):
        self._fake_gpu(
            'echo "$(date +%s) level=g gpu copy=100000.0 readwrite=200000.0" >> "$2"\nexec sleep "$1"\n'
        )
        for lev in ("g", "g2"):
            r, fr = self.run_arm(f"COND=gap60+hb{lev} COLS=8")
            self.assertEqual(r, (0, 0, "PASS"), lev)
            self.assertIn("level=g gpu copy=100000.0", fr.at_start)
            self.assertRegex(open(self.log + ".hb").read(), rf"level={lev} SUMMARY")
            os.remove(self.log + ".hb")
            self.assertEqual(
                subprocess.run(
                    ["pgrep", "-f", f"hb_stream.sh {lev} {lv.HB_MAX_S} {self.log}"]
                ).returncode,
                1,
            )

    def test_failing_gpu_corunner_skips_the_device_command(self):
        self._fake_gpu('echo "no vulkan" >&2\nexit 7\n')
        for lev in ("g", "g2"):
            r, fr = self.run_arm(f"COND=gap60+hb{lev} COLS=8")
            self.assertEqual(r[0], 5, lev)
            self.assertNotIn("./test.exe", " ".join(c for c, _ in fr.calls))
            self.assertIn(
                "ERROR: the GPU co-runner exited (rc=7)", open(self.log + ".hb").read()
            )
            os.remove(self.log + ".hb")

    def test_bad_modifiers(self):
        for f in (
            "COND=gap60+hb4 COLS=8",
            "COND=gap60+hbx COLS=8",
            "COND=gap60+zz COLS=8",
        ):
            with self.assertRaises(ValueError):
                self.run_arm(f)

    def test_plain_conditions_unchanged(self):
        r, fr = self.run_arm("COND=gap60 COLS=8")
        self.assertEqual(r, (0, 0, "PASS"))
        self.assertTrue(fr.calls[-1][0].startswith("./test.exe"))
        self.assertFalse(os.path.exists(self.log + ".hb"))
        r, fr = self.run_arm("COND=pin3 COLS=8")
        self.assertTrue(fr.calls[-1][0].startswith("taskset -c 3 ./test.exe"))


class ReadArms(unittest.TestCase):
    def test_header_comments_skipped(self):
        p = os.path.join(tempfile.mkdtemp(), "m.txt")
        with open(p, "w") as f:
            f.write(
                "# header: stop rule\n\n18 a@e1_a COND=gap60 COLS=8\n  # indented note\n17 b@e1_b COND=gap60 COLS=2\n"
            )
        self.assertEqual(
            lv.read_arms(p),
            [
                ("18", "a@e1_a", "COND=gap60 COLS=8"),
                ("17", "b@e1_b", "COND=gap60 COLS=2"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
