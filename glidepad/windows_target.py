"""Check the foreground Win32 window and the process that owns it."""

import ctypes as c
import os
from ctypes import wintypes as w

from .mac_target import Window
from .windows_editor import _api


def _identify(user, kernel, hwnd):
    if not hwnd or not user.IsWindowVisible(hwnd):
        return None
    pid = w.DWORD()
    if not user.GetWindowThreadProcessId(hwnd, c.byref(pid)) or not pid.value:
        raise ValueError
    # HWNDs and PIDs can both be recycled after a process exits.
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if not process:
        raise ValueError
    try:
        times = [w.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(process, *(c.byref(t) for t in times)):
            raise ValueError
        started = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        return Window(pid.value, hwnd, started)
    finally:
        kernel.CloseHandle(process)


def foreground():
    try:
        user, kernel, _ = _api()
        hwnd = user.GetForegroundWindow()
        window = _identify(user, kernel, hwnd)
        if user.GetForegroundWindow() == hwnd:
            return window
    except (OSError, AttributeError, ValueError) as exc:
        raise ValueError("Could not verify the focused Windows app.") from exc


def activate(target):
    try:
        user, kernel, _ = _api()
        if _identify(user, kernel, target.handle) != target:
            return False
        current = foreground()
        if not current or current.pid != os.getpid():
            return False
        user.SetForegroundWindow.argtypes = (w.HWND,)
        user.SetForegroundWindow.restype = w.BOOL
        return bool(user.SetForegroundWindow(target.handle))
    except (OSError, AttributeError, ValueError) as exc:
        raise ValueError("Could not restore the original Windows app.") from exc
