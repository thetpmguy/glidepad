"""Read-only checks for the classic Win32 Notepad document and menu bar."""

import ctypes as c
import ntpath
import sys
from ctypes import wintypes as w
from dataclasses import dataclass
from functools import cache

_MENUS = {"file", "edit", "format", "view", "help"}
_MOVES = {"up", "down", "left", "right", "home", "end"}


class _GUIThreadInfo(c.Structure):
    _fields_ = [
        ("cbSize", w.DWORD),
        ("flags", w.DWORD),
        ("active", w.HWND),
        ("focus", w.HWND),
        ("capture", w.HWND),
        ("menu", w.HWND),
        ("move", w.HWND),
        ("caret", w.HWND),
        ("rect", w.RECT),
    ]


@cache
def _api():
    # Use private DLL objects. Default ctypes return types truncate 64-bit handles.
    u, k, sh = c.WinDLL("user32"), c.WinDLL("kernel32"), c.WinDLL("shcore")

    def bind(fn, result, *args):
        fn.restype, fn.argtypes = result, args

    bind(u.GetForegroundWindow, w.HWND)
    bind(u.GetWindowThreadProcessId, w.DWORD, w.HWND, w.LPDWORD)
    bind(u.GetGUIThreadInfo, w.BOOL, w.DWORD, c.POINTER(_GUIThreadInfo))
    bind(u.GetClassNameW, c.c_int, w.HWND, w.LPWSTR, c.c_int)
    bind(u.GetParent, w.HWND, w.HWND)
    bind(u.IsWindowEnabled, w.BOOL, w.HWND)
    bind(u.IsWindowVisible, w.BOOL, w.HWND)
    bind(u.GetWindowLongW, w.LONG, w.HWND, c.c_int)
    bind(u.GetAsyncKeyState, c.c_short, c.c_int)
    bind(
        u.SendMessageTimeoutW,
        c.c_ssize_t,
        w.HWND,
        w.UINT,
        w.WPARAM,
        w.LPARAM,
        w.UINT,
        w.UINT,
        c.POINTER(c.c_size_t),
    )
    bind(u.GetMenu, w.HMENU, w.HWND)
    bind(u.GetSubMenu, w.HMENU, w.HMENU, c.c_int)
    bind(u.GetMenuItemCount, c.c_int, w.HMENU)
    bind(u.GetMenuStringW, c.c_int, w.HMENU, w.UINT, w.LPWSTR, c.c_int, w.UINT)
    bind(u.GetMenuState, w.UINT, w.HMENU, w.UINT, w.UINT)
    bind(u.GetMenuItemRect, w.BOOL, w.HWND, w.HMENU, w.UINT, w.LPRECT)
    bind(u.MenuItemFromPoint, c.c_int, w.HWND, w.HMENU, w.POINT)
    bind(u.WindowFromPoint, w.HWND, w.POINT)
    bind(u.MonitorFromWindow, w.HANDLE, w.HWND, w.DWORD)
    bind(sh.GetScaleFactorForMonitor, w.LONG, w.HANDLE, w.LPINT)
    bind(k.GetSystemDirectoryW, w.UINT, w.LPWSTR, w.UINT)
    bind(k.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    bind(k.QueryFullProcessImageNameW, w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, w.LPDWORD)
    bind(k.GetProcessTimes, w.BOOL, w.HANDLE, *([w.LPFILETIME] * 4))
    bind(k.CloseHandle, w.BOOL, w.HANDLE)
    return u, k, sh


def _notepad(k, pid):
    process = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return None
    try:
        system = c.create_unicode_buffer(512)
        path = c.create_unicode_buffer(512)
        length = w.DWORD(len(path))
        times = [w.FILETIME() for _ in range(4)]
        if (
            0 < k.GetSystemDirectoryW(system, len(system)) < len(system)
            and k.QueryFullProcessImageNameW(process, 0, path, c.byref(length))
            and path.value.lower() == ntpath.join(system.value, "notepad.exe").lower()
            and k.GetProcessTimes(process, *(c.byref(t) for t in times))
        ):
            return times[0].dwHighDateTime, times[0].dwLowDateTime
    finally:
        k.CloseHandle(process)


def _matches(u, hwnd, expected):
    name = c.create_unicode_buffer(64)
    return (
        u.IsWindowEnabled(hwnd)
        and u.IsWindowVisible(hwnd)
        and u.GetClassNameW(hwnd, name, len(name))
        and name.value.lower() == expected
    )


def _no_selection(u, edit):
    # EM_GETSEL returns two 16-bit positions, or -1 for unrepresentable offsets.
    result = c.c_size_t(0xFFFFFFFF)
    abort_on_hang_or_exit = 0x22
    if not u.SendMessageTimeoutW(
        edit, 0xB0, 0, 0, abort_on_hang_or_exit, 100, c.byref(result)
    ):
        return False
    value = result.value
    return value < 0xFFFFFFFF and value & 0xFFFF == value >> 16


def _menu_point(window, name):
    if name not in _MENUS:
        return None
    u, _, sh = _api()
    # Avoid virtualized screen coordinates when desktop scaling is active.
    scale = c.c_int()
    monitor = u.MonitorFromWindow(window, 0)
    if (
        not monitor
        or sh.GetScaleFactorForMonitor(monitor, c.byref(scale))
        or scale.value != 100
    ):
        return None
    menu = u.GetMenu(window)
    by_position = 0x400
    for index in range(u.GetMenuItemCount(menu) if menu else 0):
        label = c.create_unicode_buffer(64)
        if not u.GetMenuStringW(menu, index, label, len(label), by_position):
            continue
        if label.value.replace("&", "").lower() != name:
            continue
        rect = w.RECT()
        if (
            not u.GetSubMenu(menu, index)
            or u.GetMenuState(menu, index, by_position) & 3  # disabled or grayed
            or not u.GetMenuItemRect(window, menu, index, c.byref(rect))
            or rect.right <= rect.left
            or rect.bottom <= rect.top
        ):
            break
        p = w.POINT((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
        if (
            u.WindowFromPoint(p) == window
            and u.MenuItemFromPoint(window, menu, p) == index
        ):
            return p.x, p.y


@dataclass(frozen=True)
class _Editor:
    window: int
    edit: int
    process: tuple
    menu_open: bool

    @property
    def token(self):
        return self.window, self.edit, self.process

    def allows(self, action):
        try:
            op = action["op"]
            if op == "menu":
                return self.menu_point(action["name"]) is not None
            now = current_editor()
            if not now or now.token != self.token:
                return False
            if now.menu_open:
                return action == {"op": "key", "key": "escape"}
            if op == "type":
                u, _, _ = _api()
                return (
                    _no_selection(u, self.edit)
                    and u.GetForegroundWindow() == self.window
                )
            return op == "scroll" or (op == "key" and action["key"] in _MOVES)
        except (OSError, AttributeError, TypeError, KeyError):
            return False

    def menu_point(self, name):
        now = current_editor()
        if now and now.token == self.token and not now.menu_open:
            try:
                return _menu_point(self.window, name.lower())
            except (OSError, AttributeError):
                return None


def current_editor():
    """Require an active classic Notepad Edit child. Modern WinUI needs review."""
    if sys.platform != "win32":
        return None
    try:
        u, k, _ = _api()
        window = u.GetForegroundWindow()
        if not window or not _matches(u, window, "notepad"):
            return None
        pid = w.DWORD()
        thread = u.GetWindowThreadProcessId(window, c.byref(pid))
        info = _GUIThreadInfo(c.sizeof(_GUIThreadInfo))
        if not thread or not u.GetGUIThreadInfo(thread, c.byref(info)):
            return None
        edit = info.focus
        menu_open = bool(info.flags & 0x14)  # GUI_INMENUMODE or GUI_POPUPMENUMODE
        if (
            info.active != window
            or info.flags & ~0x15  # allow only caret blinking and menu flags
            or info.move
            or info.menu != (window if menu_open else None)
            or (info.capture and not menu_open)
            or not edit
            or u.GetParent(edit) != window
            or u.GetWindowThreadProcessId(edit, None) != thread
            or not _matches(u, edit, "edit")
        ):
            return None
        style = u.GetWindowLongW(edit, -16)  # ES_MULTILINE, no password or read-only
        if not style & 4 or style & 0x820:
            return None
        started = _notepad(k, pid.value)
        if not started or u.GetForegroundWindow() != window:
            return None
        # Held modifiers could turn plain input into application shortcuts.
        if any(u.GetAsyncKeyState(vk) & 0x8000 for vk in (16, 17, 18, 91, 92)):
            return None
        return _Editor(window, edit, (pid.value, started), menu_open)
    except (OSError, AttributeError):
        return None
