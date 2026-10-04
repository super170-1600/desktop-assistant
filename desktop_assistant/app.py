import ctypes
import os
import re
import sys
import time
import traceback

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from desktop_assistant.main_window import DesktopAssistant
from desktop_assistant.storage import CONFIG_PATH, ERROR_LOG_PATH


ERROR_ALREADY_EXISTS = 183
SERVER_NAME = "DesktopAssistantSingleInstanceServer"
INSTANCE_NAMESPACE_ENV = "DESKTOP_ASSISTANT_INSTANCE_NAMESPACE"
SILENT_STARTUP_ARGS = {"--startup", "--autostart", "--silent"}


def write_startup_trace(message):
    if not getattr(sys, "frozen", False):
        return
    trace_path = os.path.join(os.path.dirname(sys.executable), "desktop-assistant-startup.log")
    with open(trace_path, "a", encoding="utf-8") as file:
        file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")


def instance_name(base_name):
    namespace = os.environ.get(INSTANCE_NAMESPACE_ENV, "").strip()
    if not namespace:
        return base_name
    safe_namespace = re.sub(r"[^A-Za-z0-9_.-]+", "-", namespace).strip("-")
    return f"{base_name}-{safe_namespace}" if safe_namespace else base_name


def acquire_instance_lock():
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        mutex_name = instance_name("DesktopAssistantSingleInstance")
        handle = kernel32.CreateMutexW(None, False, f"Local\\{mutex_name}")
        if not handle:
            return None
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return None
        return handle

    instance_lock = QLockFile(str(CONFIG_PATH.with_suffix(".lock")))
    instance_lock.setStaleLockTime(5000)
    if not instance_lock.tryLock(100) and not (instance_lock.removeStaleLockFile() and instance_lock.tryLock(100)):
        return None
    return instance_lock


def release_instance_lock(instance_lock):
    if not instance_lock:
        return
    if sys.platform == "win32":
        try:
            ctypes.windll.kernel32.CloseHandle(instance_lock)
        except (AttributeError, OSError):
            pass
        return
    if hasattr(instance_lock, "unlock"):
        instance_lock.unlock()


def parse_startup_options(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    return {
        "silent_start": any(str(arg).casefold() in SILENT_STARTUP_ARGS for arg in args),
    }


def should_start_silently(argv=None):
    return parse_startup_options(argv)["silent_start"]


def send_activate_request(retries=5, wait_ms=250):
    for attempt in range(max(1, retries)):
        socket = QLocalSocket()
        socket.connectToServer(instance_name(SERVER_NAME))
        if not socket.waitForConnected(wait_ms):
            socket.abort()
            if attempt < retries - 1:
                time.sleep(wait_ms / 1000)
            continue

        socket.write(b"activate")
        socket.flush()
        socket.waitForBytesWritten(wait_ms)
        socket.disconnectFromServer()
        return True
    return False


def install_activation_server(app, window):
    server_name = instance_name(SERVER_NAME)
    QLocalServer.removeServer(server_name)
    server = QLocalServer(app)

    def handle_connection():
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            socket.readAll()
            socket.disconnectFromServer()
        window.show_and_activate()

    server.newConnection.connect(handle_connection)
    if not server.listen(server_name):
        QLocalServer.removeServer(server_name)
        server.listen(server_name)
    app._desktop_assistant_activation_server = server
    return server


def write_exception_log(exc_type, exc_value, exc_traceback):
    with open(ERROR_LOG_PATH, "a", encoding="utf-8") as file:
        traceback.print_exception(exc_type, exc_value, exc_traceback, file=file)
        file.write("\n")


def handle_unhandled_exception(exc_type, exc_value, exc_traceback):
    write_exception_log(exc_type, exc_value, exc_traceback)
    QMessageBox.critical(
        None,
        "桌面助手出错",
        f"程序遇到一个未处理错误，已写入日志：\n{ERROR_LOG_PATH}\n\n{exc_value}",
    )


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    startup_options = parse_startup_options(argv[1:])
    write_startup_trace(f"main argv={argv!r} silent={startup_options['silent_start']}")

    if ERROR_LOG_PATH.exists():
        ERROR_LOG_PATH.unlink()

    sys.excepthook = handle_unhandled_exception
    app = QApplication(argv)
    app.setQuitOnLastWindowClosed(False)
    write_startup_trace("QApplication created")

    instance_lock = acquire_instance_lock()
    if not instance_lock:
        write_startup_trace("existing instance detected; sending activation")
        send_activate_request()
        app.quit()
        return 0

    app._desktop_assistant_instance_lock = instance_lock
    app.aboutToQuit.connect(lambda: release_instance_lock(instance_lock))
    write_startup_trace("creating main window")
    window = DesktopAssistant(startup_options=startup_options)
    write_startup_trace("main window created")
    install_activation_server(app, window)
    if startup_options["silent_start"]:
        window.start_hidden_to_tray()
    else:
        window.show_and_activate()
        # Repeat after the native event loop starts. This makes the first
        # launch reliable for frozen one-file builds on Windows.
        QTimer.singleShot(250, window.show_and_activate)
    write_startup_trace(f"entering event loop visible={window.isVisible()}")
    return app.exec()


def run():
    try:
        sys.exit(main())
    except Exception as error:
        write_exception_log(type(error), error, error.__traceback__)
        raise
