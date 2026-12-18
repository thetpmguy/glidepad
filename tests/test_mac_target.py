import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from glidepad.mac_target import Target


class FakeApp:
    def __init__(self, pid):
        self.pid = pid
        self.exited = False
        self.activateWithOptions_ = Mock(return_value=True)

    def processIdentifier(self):
        return self.pid

    def isTerminated(self):
        return self.exited

    def isEqual_(self, other):
        return self is other


class TestMacTarget(unittest.TestCase):
    def setUp(self):
        self.glidepad = FakeApp(100)
        self.editor = FakeApp(200)
        self.workspace = Mock()
        self.front = self.workspace.frontmostApplication
        self.front.return_value = self.editor
        kit = SimpleNamespace(
            NSWorkspace=SimpleNamespace(sharedWorkspace=lambda: self.workspace)
        )
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.enterContext(patch.dict(sys.modules, AppKit=kit))
        self.enterContext(patch("glidepad.mac_target.os.getpid", return_value=100))

    def test_no_target_on_other_systems_or_in_glidepad(self):
        with (
            patch.object(sys, "platform", "unsupported"),
            patch.dict(sys.modules, AppKit=None),
        ):
            self.assertIsNone(Target.remember())
        self.front.assert_not_called()
        self.front.return_value = self.glidepad
        self.assertIsNone(Target.remember())

    def test_current_target_needs_no_activation(self):
        target = Target.remember()
        self.assertTrue(target.is_current())
        self.assertTrue(target.restore())
        self.editor.activateWithOptions_.assert_not_called()

    def test_only_restore_from_glidepad_and_recheck_after_request(self):
        target = Target.remember()
        self.front.return_value = self.glidepad
        self.assertFalse(target.is_current())
        self.editor.activateWithOptions_.assert_not_called()
        self.assertTrue(target.restore())
        self.editor.activateWithOptions_.assert_called_once_with(0)
        self.assertFalse(target.is_current())
        self.front.return_value = self.editor
        self.assertTrue(target.is_current())

    def test_never_switch_away_from_another_app(self):
        target = Target.remember()
        self.front.return_value = FakeApp(300)
        self.assertFalse(target.restore())
        self.assertFalse(target.is_current())
        self.editor.activateWithOptions_.assert_not_called()

    def test_closed_target_or_reused_pid(self):
        target = Target.remember()
        self.front.return_value = FakeApp(self.editor.pid)
        self.assertFalse(target.is_current())
        self.assertFalse(target.restore())
        self.editor.exited = True
        self.front.return_value = self.glidepad
        self.assertFalse(target.restore())
        self.editor.activateWithOptions_.assert_not_called()

    def test_unknown_focus_fails_closed(self):
        target = Target.remember()
        for app in (None, FakeApp(-1)):
            self.front.return_value = app
            for action in (Target.remember, target.is_current, target.restore):
                with self.assertRaises(ValueError):
                    action()
        self.front.side_effect = PermissionError()
        with self.assertRaisesRegex(ValueError, "macOS"):
            target.restore()
        self.editor.activateWithOptions_.assert_not_called()

    def test_activation_denied_or_api_error(self):
        target = Target.remember()
        self.front.return_value = self.glidepad
        self.editor.activateWithOptions_.side_effect = [False, PermissionError()]
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "macOS"):
                target.restore()

    def test_missing_appkit_does_not_fall_back_to_unguarded_input(self):
        with (
            patch.dict(sys.modules, AppKit=None),
            self.assertRaisesRegex(ValueError, "macOS"),
        ):
            Target.remember()
