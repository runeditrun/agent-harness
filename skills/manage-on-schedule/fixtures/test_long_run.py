"""A command started with long-run.py outlives its shell call and its result is picked up afterwards."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LONG_RUN = Path(__file__).resolve().parents[1] / "long-run.py"


class LongRun(unittest.TestCase):
    def run_here(self, company, *args):
        return subprocess.run([sys.executable, "-I", str(LONG_RUN), *args], cwd=company, capture_output=True, text=True, timeout=60)

    def test_a_run_outlives_its_start_and_reports_its_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            started = self.run_here(company, "start", "deploy-1", "--", "sh", "-c", "sleep 4; echo migrated; exit 7")
            self.assertEqual(started.returncode, 0, started.stderr)
            self.assertIn("running", self.run_here(company, "wait", "deploy-1", "1").stdout)
            done = self.run_here(company, "wait", "deploy-1", "30").stdout
            self.assertIn("deploy-1: exit 7", done)
            self.assertEqual((company / "work/long-runs/deploy-1/log").read_text(), "migrated\n")
            self.assertNotEqual(self.run_here(company, "start", "deploy-1", "--", "true").returncode, 0, "an id is used once")

    def test_stop_ends_only_that_runs_group(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            self.run_here(company, "start", "slow", "--", "sleep", "300")
            self.assertIn("slow: stopped", self.run_here(company, "stop", "slow").stdout)
            self.assertIn("stopped", self.run_here(company, "status", "slow").stdout)

    def test_a_run_whose_supervisor_is_gone_without_an_exit_is_lost(self):
        with tempfile.TemporaryDirectory() as directory:
            company = Path(directory)
            (company / "passes").mkdir()
            self.run_here(company, "start", "gone", "--", "sleep", "300")
            os.killpg(int((company / "work/long-runs/gone/pid").read_text()), 9)
            self.assertIn("gone: lost", self.run_here(company, "wait", "gone", "5").stdout)


if __name__ == "__main__":
    unittest.main()
