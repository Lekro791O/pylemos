"""Проверка запуска пакета до подключения сценариев хакатона."""

import subprocess
import sys
import unittest


class CliTests(unittest.TestCase):
    def test_module_entry_point(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "pylemos", "--help"],
            check=True,
            capture_output=True,
            text=True,
        )

        self.assertIn("usage: pylemos", result.stdout)
