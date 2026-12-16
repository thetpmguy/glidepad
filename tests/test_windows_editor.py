import sys
import unittest
from unittest.mock import Mock, patch

from glidepad import windows_editor as editor

TYPE = {"op": "type", "text": "Hello"}
MENU = {"op": "menu", "name": "File"}
ESCAPE = {"op": "key", "key": "escape"}


def output(ptr, result=1, **fields):
    for key, value in fields.items():
        setattr(ptr._obj, key, value)
    return result


def string(buf, value):
    buf.value = value
    return len(value)


class WindowsEditorTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, "platform", "win32"))
        u, k, sh = self.u, self.k, self.sh = Mock(), Mock(), Mock()
        self.enterContext(patch.object(editor, "_api", return_value=(u, k, sh)))
        self.classes = {11: "Notepad", 22: "Edit"}
        self.info = dict(active=11, focus=22)
        self.path = r"C:\Windows\System32\notepad.exe"
        self.start = 100
        self.selection = 0
        self.scale = 100
        u.GetForegroundWindow.return_value = 11
        u.GetWindowThreadProcessId.side_effect = lambda _, p: (
            42 if p is None else output(p, 42, value=7)
        )
        u.GetGUIThreadInfo.side_effect = lambda _, p: output(p, **self.info)
        u.GetClassNameW.side_effect = lambda h, b, n: string(b, self.classes[h])
        u.GetParent.return_value = 11
        u.GetWindowLongW.return_value = 4
        u.GetAsyncKeyState.return_value = 0
        u.SendMessageTimeoutW.side_effect = lambda *a: output(
            a[-1], value=self.selection
        )
        k.GetSystemDirectoryW.side_effect = lambda b, _: string(
            b, r"C:\Windows\System32"
        )
        k.QueryFullProcessImageNameW.side_effect = lambda h, f, b, n: string(
            b, self.path
        )
        k.GetProcessTimes.side_effect = lambda h, p, *args: output(
            p, dwLowDateTime=self.start
        )
        sh.GetScaleFactorForMonitor.side_effect = lambda h, p: output(
            p, 0, value=self.scale
        )
        u.GetMenuItemCount.return_value = 2
        u.GetMenuStringW.side_effect = lambda m, i, b, n, f: string(
            b, ("&File", "&Edit")[i]
        )
        u.GetMenuItemRect.side_effect = lambda h, m, i, p: output(
            p, left=20, top=40, right=60, bottom=56
        )
        u.GetMenuState.return_value = 0
        u.WindowFromPoint.return_value = 11
        u.MenuItemFromPoint.return_value = 0

    def test_only_classic_notepad_from_system_directory(self):
        with patch.object(sys, "platform", "linux"):
            self.assertIsNone(editor.current_editor())
        self.assertIsNotNone(editor.current_editor())
        self.path = r"C:\Users\Guest\notepad.exe"
        self.assertIsNone(editor.current_editor())
        self.assertEqual(self.k.CloseHandle.call_count, 2)
        self.classes[22] = "RichEditD2DPT"
        self.assertIsNone(editor.current_editor())
        self.assertEqual(self.k.OpenProcess.call_count, 2)

    def test_invalid_focus_modifier_and_styles_fail_closed(self):
        target = editor.current_editor()
        for changes in [{"focus": 0}, {"active": 77}, {"capture": 99}, {"flags": 8}]:
            with patch.dict(self.info, changes):
                self.assertFalse(target.allows(TYPE))
        for style in (0, 4 | 0x20, 4 | 0x800):
            self.u.GetWindowLongW.return_value = style
            self.assertIsNone(editor.current_editor())
        self.u.GetWindowLongW.return_value = 4
        self.u.GetAsyncKeyState.return_value = 0x8000
        self.assertFalse(target.allows(TYPE))
        self.u.SendMessageTimeoutW.assert_not_called()

    def test_reused_handles_and_api_errors(self):
        target = editor.current_editor()
        self.start += 1
        self.assertFalse(target.allows(TYPE))
        self.assertIsNone(target.menu_point("File"))
        self.k.QueryFullProcessImageNameW.side_effect = PermissionError()
        self.assertIsNone(editor.current_editor())
        self.assertEqual(self.k.CloseHandle.call_count, 4)

    def test_selection_and_timeout(self):
        target = editor.current_editor()
        self.selection = (5 << 16) + 5
        self.assertTrue(target.allows(TYPE))
        for self.selection in (5 << 16, 0xFFFFFFFF):
            self.assertFalse(target.allows(TYPE))
        self.u.SendMessageTimeoutW.side_effect = lambda *_: 0
        self.assertFalse(target.allows(TYPE))
        self.u.SendMessageTimeoutW.side_effect = OSError()
        self.assertFalse(target.allows(TYPE))
        self.assertTrue(target.allows({"op": "key", "key": "home"}))
        self.assertFalse(target.allows({"op": "key", "key": "enter"}))

    def test_only_verified_menu_titles(self):
        target = editor.current_editor()
        self.assertEqual(target.menu_point("File"), (40, 48))
        self.assertTrue(target.allows(MENU))
        self.assertIsNone(target.menu_point("Delete"))
        self.assertFalse(target.allows({"op": "click", "x": 40, "y": 48}))
        self.u.WindowFromPoint.return_value = 77
        self.assertIsNone(target.menu_point("File"))
        self.u.WindowFromPoint.return_value = 11
        self.u.GetMenuState.return_value = 3
        self.assertIsNone(target.menu_point("File"))
        self.u.GetMenuState.return_value = 0
        self.scale = 150
        self.assertIsNone(target.menu_point("File"))

    def test_only_escape_when_the_editors_own_menu_is_open(self):
        target = editor.current_editor()
        self.info.update(flags=4, menu=11)
        self.assertTrue(target.allows(ESCAPE))
        self.assertFalse(target.allows(TYPE))
        self.assertFalse(target.allows(MENU))
        self.info.update(menu=42)
        self.assertFalse(target.allows(ESCAPE))
