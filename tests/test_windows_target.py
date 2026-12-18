import os
import sys
import unittest
from unittest.mock import Mock, patch

from glidepad.mac_target import Target


class WindowsTargetTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, "platform", "win32"))
        self.enterContext(patch.object(os, "getpid", return_value=100))
        self.user, self.kernel = Mock(), Mock()
        self.enterContext(
            patch(
                "glidepad.windows_target._api",
                return_value=(self.user, self.kernel, None),
            )
        )
        self.pid = 200
        self.started = 25

        def thread(window, pid):
            pid._obj.value = 100 if window == 123 else self.pid
            return 55

        def times(proc, created, *_):
            created._obj.dwHighDateTime = self.started
            return 1

        self.user.GetForegroundWindow.return_value = 0xABC012340000
        self.user.GetWindowThreadProcessId.side_effect = thread
        self.kernel.GetProcessTimes.side_effect = times

    def test_pin_window_and_process_lifetime(self):
        target = Target.remember()
        self.assertTrue(target.is_current())
        self.started += 1
        self.assertFalse(target.is_current())
        self.assertFalse(target.restore())
        self.started -= 1
        self.user.GetForegroundWindow.return_value += 1
        self.assertFalse(target.is_current())
        self.assertFalse(target.restore())
        self.user.SetForegroundWindow.assert_not_called()
        self.user.GetForegroundWindow.return_value = 123
        self.assertTrue(target.restore())
        self.user.SetForegroundWindow.assert_called_once_with(0xABC012340000)
        self.assertFalse(target.is_current())
        self.assertIsNone(Target.remember())
        self.started += 1
        self.assertFalse(target.restore())
        self.assertEqual(self.user.SetForegroundWindow.call_count, 1)

    def test_no_focus_never_permits_input(self):
        target = Target.remember()
        self.user.GetForegroundWindow.return_value = None
        self.assertFalse(target.restore())
        self.assertFalse(target.is_current())
        with self.assertRaises(ValueError):
            Target.remember()
        self.user.GetForegroundWindow.side_effect = [0xABC012340000, 99]
        self.assertFalse(target.is_current())

    def test_permissions_and_closed_process(self):
        target = Target.remember()
        self.kernel.GetProcessTimes.side_effect = PermissionError
        with self.assertRaisesRegex(ValueError, "Windows"):
            target.is_current()
        self.kernel.OpenProcess.return_value = 0
        with self.assertRaisesRegex(ValueError, "Windows"):
            target.restore()
        self.assertEqual(self.kernel.CloseHandle.call_count, 2)
