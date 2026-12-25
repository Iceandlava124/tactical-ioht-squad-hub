"""Unittest discovery entry point for the standalone integration smoke scripts."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path


class PipelineSmokeTests(unittest.TestCase):
    def run_script(self, name: str) -> None:
        root = Path(__file__).resolve().parent.parent
        script = root / "tests" / name
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_smoke(self) -> None:
        self.run_script("smoke_test.py")

    def test_worker(self) -> None:
        self.run_script("worker_test.py")

    def test_ingest(self) -> None:
        self.run_script("ingest_test.py")

    def test_wifi_link(self) -> None:
        self.run_script("wifi_link_test.py")


if __name__ == "__main__":
    unittest.main(verbosity=2)
