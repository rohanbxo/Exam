"""The parts of the desktop app that only Windows has."""

import ctypes
import threading
from ctypes import wintypes

APP_ID = "Inkling"

ERROR_ALREADY_EXISTS = 183
ANY_PROCESS = -1
FOREVER = 0xFFFFFFFF
SM_SHUTTINGDOWN = 0x2000
SW_RESTORE = 9

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [
    wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR,
]
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]

# Exists for as long as the app is open. Opening Inkling a second time signals it.
_opened_again = None


def use_own_taskbar_button() -> None:
    """Without this, the taskbar shows Python's icon."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def is_first() -> bool:
    """Whether Inkling isn't open yet. If it is, that window comes to the front."""
    global _opened_again
    _opened_again = kernel32.CreateEventW(None, False, False, f"Local\\{APP_ID}")
    if ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
        return True
    # Windows lets only the program that was just clicked bring a window forward.
    user32.AllowSetForegroundWindow(ANY_PROCESS)
    kernel32.SetEvent(_opened_again)
    return False


def come_forward_when_opened_again(window) -> None:
    def listen() -> None:
        while kernel32.WaitForSingleObject(_opened_again, FOREVER) == 0:
            window.events.shown.wait()
            handle = window.native.Handle.ToInt64()
            if user32.IsIconic(handle):
                user32.ShowWindow(handle, SW_RESTORE)
            user32.SetForegroundWindow(handle)

    threading.Thread(target=listen, daemon=True).start()


def redraw(window) -> None:
    """The first page, and any page after minimising, can stay blank until hidden and shown."""
    from System import Action

    def hide_and_show() -> None:
        page = window.native.webview
        page.Visible = False
        page.Visible = True
        page.Focus()

    window.native.BeginInvoke(Action(hide_and_show))


def redraw_after_minimising(window) -> None:
    minimised = threading.Event()

    def on_back() -> None:
        if minimised.is_set():
            minimised.clear()
            redraw(window)

    window.events.minimized += minimised.set
    window.events.restored += on_back
    window.events.maximized += on_back


def is_shutting_down() -> bool:
    return bool(user32.GetSystemMetrics(SM_SHUTTINGDOWN))
