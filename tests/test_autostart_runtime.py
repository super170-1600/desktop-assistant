import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from desktop_assistant.main_window import DesktopAssistant


class AutostartHarness:
    autostart_command = DesktopAssistant.autostart_command
    autostart_command_belongs_to_app = DesktopAssistant.autostart_command_belongs_to_app
    autostart_command_is_current = DesktopAssistant.autostart_command_is_current
    autostart_expected_paths = DesktopAssistant.autostart_expected_paths
    autostart_python_path = DesktopAssistant.autostart_python_path
    autostart_run_key_value = DesktopAssistant.autostart_run_key_value
    autostart_uses_packaged_executable = DesktopAssistant.autostart_uses_packaged_executable
    packaged_executable_path = DesktopAssistant.packaged_executable_path
    quote_command_part = DesktopAssistant.quote_command_part
    write_autostart_launcher = DesktopAssistant.write_autostart_launcher
    write_autostart_run_key = DesktopAssistant.write_autostart_run_key
    remove_autostart_fallback_files = DesktopAssistant.remove_autostart_fallback_files
    remove_legacy_autostart_run_keys = DesktopAssistant.remove_legacy_autostart_run_keys
    write_autostart_fallback_launcher = DesktopAssistant.write_autostart_fallback_launcher


class AutostartRuntimeTests(unittest.TestCase):
    def test_pythonw_next_to_current_python_is_preferred(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            python = Path(temp_dir) / "python.exe"
            pythonw = Path(temp_dir) / "pythonw.exe"
            python.touch()
            pythonw.touch()

            with patch("desktop_assistant.main_window.sys.executable", str(python)):
                selected = DesktopAssistant.autostart_python_path(object())

        self.assertEqual(selected, pythonw)

    def test_successful_run_key_registration_removes_fallback_files(self):
        harness = AutostartHarness()
        with (
            patch("desktop_assistant.main_window.os", SimpleNamespace(name="nt")),
            patch.object(harness, "autostart_run_key_value", return_value='"C:\\App\\DesktopAssistant.exe"'),
            patch.object(harness, "autostart_command_is_current", return_value=False),
            patch.object(harness, "write_autostart_run_key") as write_run_key,
            patch.object(harness, "remove_legacy_autostart_run_keys") as remove_legacy,
            patch.object(harness, "remove_autostart_fallback_files") as remove_fallback,
            patch.object(harness, "write_autostart_fallback_launcher") as write_fallback,
        ):
            harness.write_autostart_launcher()

        write_run_key.assert_called_once_with()
        remove_legacy.assert_called_once_with()
        remove_fallback.assert_called_once_with()
        write_fallback.assert_not_called()

    def test_run_key_failure_uses_startup_folder_fallback(self):
        harness = AutostartHarness()
        with (
            patch("desktop_assistant.main_window.os", SimpleNamespace(name="nt")),
            patch.object(harness, "autostart_run_key_value", return_value=None),
            patch.object(harness, "write_autostart_run_key", side_effect=OSError("registry blocked")),
            patch.object(harness, "remove_autostart_fallback_files") as remove_fallback,
            patch.object(harness, "write_autostart_fallback_launcher") as write_fallback,
        ):
            harness.write_autostart_launcher()

        remove_fallback.assert_not_called()
        write_fallback.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
