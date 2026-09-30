#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""Self-test of c4_llama.py with a fake runner (no device, no build)."""

import os, sys, tempfile, unittest

tmp = tempfile.mkdtemp()
os.environ["TMPDIR"] = tmp
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c4_llama as C

LEVEL = {"expand": 1000.0, "write32": 950.0, "ctrlpkt_parallel": 850.0}


class R:
    def __init__(self, returncode):
        self.returncode = returncode


def fake(tokens=127, compile_at=None):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if "c_llama_stamp.py" in " ".join(cmd):
            return R(0)
        m = (
            cmd[cmd.index("--reconfig-method") + 1]
            if "--reconfig-method" in cmd
            else "expand"
        )
        disp = kw["env"]["LLAMA_DISPATCH_LOG"]
        # 8 slow warm-up tokens (discarded), then the arm's level
        open(disp, "w").write(
            "\n".join(["9999"] * 8 + [str(LEVEL[m])] * (tokens - 8)) + "\n"
        )
        if compile_at == m:
            kw["stdout"].write("Compiling ...\n")
        return R(0)

    return run, calls


class C4(unittest.TestCase):
    def test_session_contrasts(self):
        run, calls = fake()
        rc = C.main(
            ["--reps", "3", "--run", tmp, "--tag", "t"],
            runner=run,
            batch=lambda ph: True,
        )
        self.assertEqual(rc, 0)
        text = open(f"{tmp}/t.txt").read()
        self.assertIn("CPR - write32: -100.0 us/token", text)
        self.assertIn("write32: n=3 median of per-launch token medians 950.0", text)
        self.assertIn("C4 DONE", text)
        # every llama launch is 128 tokens, prompt 8, and expand passes no --reconfig-method
        launches = [c for c in calls if "llama_npu.py" in " ".join(c)]
        self.assertEqual(len(launches), 9)
        self.assertTrue(all(c[c.index("--num-tokens") + 1] == "128" for c in launches))

    def test_first_offsets_launch_range(self):
        run, calls = fake()
        rc = C.main(
            ["--reps", "2", "--first", "5", "--run", tmp, "--tag", "t4"],
            runner=run,
            batch=lambda ph: True,
        )
        self.assertEqual(rc, 0)
        self.assertIn("rep=6 write32", open(f"{tmp}/t4.txt").read())
        self.assertNotIn("rep=1 ", open(f"{tmp}/t4.txt").read())

    def test_recompile_stops_without_rerun(self):
        run, _ = fake(compile_at="write32")
        rc = C.main(
            ["--reps", "2", "--run", tmp, "--tag", "t2"],
            runner=run,
            batch=lambda ph: True,
        )
        self.assertEqual(rc, 1)
        self.assertIn("STOP rep=1 write32 (no re-run)", open(f"{tmp}/t2.txt").read())

    def test_short_run_stops(self):
        run, _ = fake(tokens=100)
        self.assertEqual(
            C.main(
                ["--reps", "1", "--run", tmp, "--tag", "t3"],
                runner=run,
                batch=lambda ph: True,
            ),
            1,
        )


if __name__ == "__main__":
    unittest.main()
