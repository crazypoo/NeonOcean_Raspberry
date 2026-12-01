import subprocess
import unittest
from unittest.mock import patch
from deployment.boot_guard import check_script, BOOT_PARSE_FAILURE

class BootGuardTests(unittest.TestCase):
    @patch("deployment.boot_guard.subprocess.run")
    def test_success(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "Godot 4.3")
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), 0)
        self.assertIn("--check-only", run.call_args.args[0])

    @patch("deployment.boot_guard.subprocess.run")
    def test_parse_error_even_when_exit_zero(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, 'SCRIPT ERROR: Parse Error: Cannot infer the type of "next"')
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), BOOT_PARSE_FAILURE)

    @patch("deployment.boot_guard.subprocess.run")
    def test_transient_failure_not_permanent(self, run):
        run.side_effect = subprocess.TimeoutExpired("godot", 60)
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), 1)
        run.side_effect = FileNotFoundError()
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), 1)

    @patch("deployment.boot_guard.subprocess.run")
    def test_other_nonzero_exit(self, run):
        run.return_value = subprocess.CompletedProcess([], -11, "")
        self.assertEqual(check_script("godot", "godot", "res://render/ocean_view.gd"), 1)
