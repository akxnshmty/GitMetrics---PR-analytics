"""PostgreSQL-only startup configuration tests."""

import os
import subprocess
import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class DatabaseConfigurationTests(unittest.TestCase):
    def test_startup_without_database_url_fails_clearly(self):
        environment = os.environ.copy()
        environment.pop("DATABASE_URL", None)
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "from backend.main import app",
            ],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATABASE_URL is required", result.stderr)
