import os
import sys
import unittest
from enum import Enum
from types import SimpleNamespace
from unittest.mock import Mock, patch

from glidepad.shortcut import Shortcut

Key = Enum("Key", "ctrl ctrl_l ctrl_r shift shift_l shift_r space esc")


class FakeListener:
    def __init__(self, *, on_press, on_release, suppress):
        self.press = on_press
        self.release = on_release
        self.suppress = suppress
        self.running = False

    def start(self):
        self.running = True

    def is_alive(self):
        return self.running

    def stop(self):
        self.running = False


class ShortcutTests(unittest.TestCase):
    def setUp(self):
        keyboard = SimpleNamespace(Key=Key, Listener=FakeListener)
        self.enterContext(
            patch.dict(sys.modules, pynput=SimpleNamespace(keyboard=keyboard))
        )
        self.enterContext(patch.dict(os.environ, XDG_SESSION_TYPE="x11"))
        self.enterContext(patch.object(sys, "platform", "linux"))
        self.toggle = Mock()
        self.cancel = Mock()

    def listen(self):
        self.shortcut = Shortcut.start(self.toggle, self.cancel)
        self.addCleanup(self.shortcut.close)
        return self.shortcut._listener

    def test_toggle_on_full_release_once_per_hold(self):
        listener = self.listen()
        self.assertTrue(self.shortcut.active())
        self.assertFalse(listener.suppress)
        for ctrl, shift in [(Key.ctrl_l, Key.shift_r), (Key.ctrl_r, Key.shift_l)]:
            listener.press(ctrl)
            listener.press(shift)
            listener.press(Key.space)
            listener.press(Key.space)
            listener.release(Key.space)
            listener.press(Key.space)
            listener.release(ctrl)
            listener.release(Key.space)
            self.toggle.assert_not_called()
            listener.release(shift)
            self.toggle.assert_called_once_with()
            self.toggle.reset_mock()
        self.cancel.assert_not_called()

    def test_only_shortcut_keys_held_and_injected_events_ignored(self):
        listener = self.listen()
        listener.press(None)
        listener.press(object())
        listener.press(Key.shift, True)
        listener.press(Key.esc, True)
        listener.press(Key.ctrl)
        listener.press(Key.space)
        self.assertEqual(self.shortcut._held, {Key.ctrl, Key.space})
        listener.release(Key.ctrl)
        listener.release(Key.space)
        self.toggle.assert_not_called()
        self.cancel.assert_not_called()

    def test_control_space_rejects_additional_modifiers(self):
        shortcut = Shortcut.start(self.toggle, self.cancel, "Ctrl+Space")
        self.addCleanup(shortcut.close)
        keys = shortcut._listener
        for shift in (False, True):
            chord = [Key.ctrl, Key.space] + ([Key.shift] if shift else [])
            for key in chord:
                keys.press(key)
            for key in reversed(chord):
                keys.release(key)
        self.toggle.assert_called_once_with()

    def test_escape_cancels_immediately_and_disarms_pending_toggle(self):
        listener = self.listen()
        chord = (Key.shift, Key.ctrl, Key.space)
        for key in chord:
            listener.press(key)
        listener.press(Key.esc)
        listener.press(Key.esc)
        self.cancel.assert_called_once_with()
        listener.release(Key.esc)
        listener.release(Key.space)
        listener.press(Key.space)
        for key in chord:
            listener.release(key)
        self.toggle.assert_not_called()

    def test_close_stops_listening_and_ignores_late_callbacks(self):
        listener = self.listen()
        listener.press(Key.ctrl_l)
        listener.press(Key.shift_l)
        listener.press(Key.space)
        self.shortcut.close()
        self.shortcut.close()
        self.assertFalse(listener.running)
        self.assertFalse(self.shortcut.active())
        listener.release(Key.space)
        listener.release(Key.ctrl_l)
        listener.release(Key.shift_l)
        listener.press(Key.esc)
        self.toggle.assert_not_called()
        self.cancel.assert_not_called()

    def test_detect_listener_loss(self):
        listener = self.listen()
        listener.stop()
        self.assertFalse(self.shortcut.active())

    def test_deny_wayland_before_start(self):
        with (
            patch.dict(os.environ, XDG_SESSION_TYPE="wayland"),
            patch.object(FakeListener, "start") as start,
        ):
            with self.assertRaisesRegex(ValueError, "X11"):
                self.listen()
            start.assert_not_called()

    def test_mac_permission_denied_before_listener_start(self):
        services = SimpleNamespace(AXIsProcessTrusted=lambda: False)
        with (
            patch.object(sys, "platform", "darwin"),
            patch.dict(sys.modules, HIServices=services),
            patch.object(FakeListener, "start") as start,
        ):
            with self.assertRaisesRegex(ValueError, "Accessibility"):
                self.listen()
            start.assert_not_called()

    def test_trusted_mac_and_windows(self):
        services = SimpleNamespace(AXIsProcessTrusted=lambda: True)
        for platform in ("darwin", "win32"):
            with (
                patch.object(sys, "platform", platform),
                patch.dict(sys.modules, HIServices=services),
            ):
                listener = self.listen()
                self.assertTrue(listener.running)
                self.shortcut.close()

    def test_start_failure_explains_permission(self):
        with (
            patch.object(FakeListener, "start", side_effect=OSError),
            self.assertRaisesRegex(ValueError, "permissions"),
        ):
            self.listen()
