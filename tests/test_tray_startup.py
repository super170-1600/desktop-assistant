import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt

from desktop_assistant import app as app_module
from desktop_assistant.main_window import DesktopAssistant


class MainWindowHarness:
    autostart_command = DesktopAssistant.autostart_command
    autostart_command_belongs_to_app = DesktopAssistant.autostart_command_belongs_to_app
    autostart_command_is_current = DesktopAssistant.autostart_command_is_current
    autostart_expected_paths = DesktopAssistant.autostart_expected_paths
    autostart_python_path = DesktopAssistant.autostart_python_path
    autostart_uses_packaged_executable = DesktopAssistant.autostart_uses_packaged_executable
    closeEvent = DesktopAssistant.closeEvent
    clear_temporary_raise = DesktopAssistant.clear_temporary_raise
    open_settings_from_tray = DesktopAssistant.open_settings_from_tray
    packaged_executable_path = DesktopAssistant.packaged_executable_path
    quote_command_part = DesktopAssistant.quote_command_part
    shutdown_runtime_resources = DesktopAssistant.shutdown_runtime_resources
    show_and_activate = DesktopAssistant.show_and_activate


class FakeTrayIcon:
    def __init__(self, visible=True):
        self._visible = visible
        self.hidden = False
        self.messages = []

    def isVisible(self):
        return self._visible

    def hide(self):
        self.hidden = True

    def showMessage(self, *args):
        self.messages.append(args)


class FakeCloseEvent:
    def __init__(self):
        self.ignored = False
        self.accepted = False

    def ignore(self):
        self.ignored = True

    def accept(self):
        self.accepted = True


class TrayStartupTests(unittest.TestCase):
    def test_startup_arguments_parse_silent_modes(self):
        self.assertFalse(app_module.should_start_silently([]))
        self.assertTrue(app_module.should_start_silently(["--startup"]))
        self.assertTrue(app_module.should_start_silently(["--autostart"]))
        self.assertTrue(app_module.should_start_silently(["--silent"]))
        self.assertFalse(app_module.should_start_silently(["--unknown"]))

    def test_second_instance_sends_activate_and_skips_window_creation(self):
        qapp = Mock()
        with (
            patch("desktop_assistant.app.QApplication", return_value=qapp),
            patch("desktop_assistant.app.acquire_instance_lock", return_value=None),
            patch("desktop_assistant.app.send_activate_request", return_value=True) as send_activate,
            patch("desktop_assistant.app.DesktopAssistant") as window_class,
            patch("desktop_assistant.app.ERROR_LOG_PATH", SimpleNamespace(exists=lambda: False)),
        ):
            result = app_module.main(["desktop-assistant.py"])

        self.assertEqual(result, 0)
        send_activate.assert_called_once_with()
        window_class.assert_not_called()
        qapp.setQuitOnLastWindowClosed.assert_called_once_with(False)
        qapp.quit.assert_called_once_with()

    def test_startup_mode_hides_first_instance_to_tray(self):
        qapp = Mock()
        qapp.exec.return_value = 7
        window = Mock()
        lock = object()
        with (
            patch("desktop_assistant.app.QApplication", return_value=qapp),
            patch("desktop_assistant.app.acquire_instance_lock", return_value=lock),
            patch("desktop_assistant.app.DesktopAssistant", return_value=window) as window_class,
            patch("desktop_assistant.app.install_activation_server") as install_server,
            patch("desktop_assistant.app.ERROR_LOG_PATH", SimpleNamespace(exists=lambda: False)),
        ):
            result = app_module.main(["desktop-assistant.py", "--startup"])

        self.assertEqual(result, 7)
        self.assertIs(qapp._desktop_assistant_instance_lock, lock)
        window_class.assert_called_once_with(startup_options={"silent_start": True})
        install_server.assert_called_once_with(qapp, window)
        window.start_hidden_to_tray.assert_called_once_with()
        window.show_and_activate.assert_not_called()

    def test_normal_mode_shows_first_instance(self):
        qapp = Mock()
        qapp.exec.return_value = 11
        window = Mock()
        with (
            patch("desktop_assistant.app.QApplication", return_value=qapp),
            patch("desktop_assistant.app.acquire_instance_lock", return_value=object()),
            patch("desktop_assistant.app.DesktopAssistant", return_value=window),
            patch("desktop_assistant.app.install_activation_server"),
            patch("desktop_assistant.app.ERROR_LOG_PATH", SimpleNamespace(exists=lambda: False)),
        ):
            result = app_module.main(["desktop-assistant.py"])

        self.assertEqual(result, 11)
        window.show_and_activate.assert_called_once_with()
        window.start_hidden_to_tray.assert_not_called()

    def test_autostart_command_includes_startup_for_frozen_exe_with_spaces(self):
        harness = MainWindowHarness()
        exe_path = Path(tempfile.gettempdir()) / "Desktop Assistant" / "DesktopAssistant.exe"
        with (
            patch("desktop_assistant.main_window.sys.executable", str(exe_path)),
            patch("desktop_assistant.main_window.sys.frozen", True, create=True),
        ):
            command = harness.autostart_command()

        self.assertEqual(command, f'"{exe_path.resolve()}" --startup')

    def test_autostart_command_includes_python_script_and_startup_in_dev(self):
        harness = MainWindowHarness()
        with tempfile.TemporaryDirectory() as temp_dir:
            python_path = Path(temp_dir) / "pythonw.exe"
            python_path.touch()
            missing_exe = Path(temp_dir) / "missing" / "DesktopAssistant.exe"
            with (
                patch.object(harness, "autostart_python_path", return_value=python_path),
                patch.object(harness, "packaged_executable_path", return_value=missing_exe),
            ):
                command = harness.autostart_command()

        self.assertIn(f'"{python_path.resolve()}"', command)
        expected_script = (Path(__file__).resolve().parents[1] / "desktop-assistant.py").resolve()
        self.assertIn(f'"{expected_script}"', command)
        self.assertTrue(command.endswith(" --startup"))

    def test_autostart_command_prefers_packaged_exe_when_available_in_dev(self):
        harness = MainWindowHarness()
        with tempfile.TemporaryDirectory() as temp_dir:
            exe_path = Path(temp_dir) / "Desktop Assistant" / "DesktopAssistant.exe"
            exe_path.parent.mkdir()
            exe_path.touch()
            with patch.object(harness, "packaged_executable_path", return_value=exe_path):
                command = harness.autostart_command()

        self.assertEqual(command, f'"{exe_path}" --startup')

    def test_old_autostart_command_is_detected_as_outdated_but_owned(self):
        harness = MainWindowHarness()
        expected_script = str((Path(__file__).resolve().parents[1] / "desktop-assistant.py").resolve())
        old_command = f'"C:\\Python\\pythonw.exe" "{expected_script}"'
        with (
            patch.object(harness, "autostart_python_path", return_value=Path("C:/Python/pythonw.exe")),
            patch.object(harness, "packaged_executable_path", return_value=Path("C:/App/DesktopAssistant.exe")),
        ):
            self.assertTrue(harness.autostart_command_belongs_to_app(old_command))
            self.assertFalse(harness.autostart_command_is_current(old_command))

    def test_close_button_hides_to_tray_and_persists_single_notice(self):
        harness = MainWindowHarness()
        harness.config = {"close_to_tray": True, "tray_notification_shown": False}
        harness._force_quit = False
        harness._tray_notice_shown = False
        harness.tray_icon = FakeTrayIcon()
        harness.save_window_position = Mock()
        harness.hide_to_tray = Mock()

        event = FakeCloseEvent()
        with (
            patch("desktop_assistant.main_window.QSystemTrayIcon.isSystemTrayAvailable", return_value=True),
            patch("desktop_assistant.main_window.save_config") as save_config,
        ):
            harness.closeEvent(event)

        self.assertTrue(event.ignored)
        self.assertFalse(event.accepted)
        harness.hide_to_tray.assert_called_once_with()
        self.assertTrue(harness.config["tray_notification_shown"])
        save_config.assert_called_once_with(harness.config)
        self.assertEqual(len(harness.tray_icon.messages), 1)

    def test_explicit_exit_close_releases_resources_and_accepts(self):
        harness = MainWindowHarness()
        harness.config = {"close_to_tray": True}
        harness._force_quit = True
        harness.tray_icon = FakeTrayIcon()
        harness.save_window_position = Mock()
        harness.shutdown_runtime_resources = Mock()
        harness.unregister_global_hotkey = Mock()

        event = FakeCloseEvent()
        with (
            patch("desktop_assistant.main_window.QSystemTrayIcon.isSystemTrayAvailable", return_value=True),
            patch("desktop_assistant.main_window.QApplication.instance", return_value=None),
        ):
            harness.closeEvent(event)

        self.assertTrue(event.accepted)
        harness.shutdown_runtime_resources.assert_called_once_with()
        harness.unregister_global_hotkey.assert_called_once_with()
        self.assertTrue(harness.tray_icon.hidden)

    def test_open_settings_from_tray_uses_existing_more_menu_entry(self):
        harness = MainWindowHarness()
        harness.show_and_activate = Mock()
        harness.show_more_actions_menu = Mock()
        with patch("desktop_assistant.main_window.QTimer.singleShot", side_effect=lambda _delay, callback: callback()):
            harness.open_settings_from_tray()

        harness.show_and_activate.assert_called_once_with()
        harness.show_more_actions_menu.assert_called_once_with()

    def test_show_and_activate_raises_control_panel_after_container_windows(self):
        harness = MainWindowHarness()
        harness.isMinimized = Mock(return_value=False)
        harness.show = Mock()
        harness._hidden_container_keys = None
        harness.show_container_windows = Mock()
        harness.windowState = Mock(return_value=Qt.WindowState.WindowNoState)
        harness.setWindowState = Mock()
        harness.raise_ = Mock()
        harness.activateWindow = Mock()
        harness.temporarily_raise_window = Mock()
        harness.search_input = Mock()

        calls = Mock()
        calls.attach_mock(harness.show_container_windows, "containers")
        calls.attach_mock(harness.temporarily_raise_window, "raise_panel")

        harness.show_and_activate()

        self.assertLess(
            calls.mock_calls.index(unittest.mock.call.containers()),
            calls.mock_calls.index(unittest.mock.call.raise_panel()),
        )

    def test_clear_temporary_raise_restores_window_after_flag_change(self):
        harness = MainWindowHarness()
        harness.isVisible = Mock(return_value=True)
        harness.setWindowFlag = Mock()
        harness.show = Mock()
        harness.raise_ = Mock()
        harness.activateWindow = Mock()

        harness.clear_temporary_raise()

        harness.setWindowFlag.assert_called_once_with(Qt.WindowType.WindowStaysOnTopHint, False)
        harness.show.assert_called_once_with()
        harness.raise_.assert_called_once_with()
        harness.activateWindow.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
