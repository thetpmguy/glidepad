"""Exercise TextEdit guards without activating a window or sending an event."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from glidepad.mac_editor import current_editor

TYPE = {"op": "type", "text": "Hello"}
MOVE = {"op": "key", "key": "right"}
ESCAPE = {"op": "key", "key": "escape"}
MENU = {"op": "menu", "name": "Edit"}


def menu(title, x):
    return SimpleNamespace(
        AXTitle=title,
        AXRole="AXMenuBarItem",
        AXPosition=(x, 0),
        AXSize=(40, 24),
        AXEnabled=True,
        AXSelected=False,
    )


class TextEditTests(unittest.TestCase):
    def setUp(self):
        self.app = Mock()
        self.app.isEqual_.side_effect = lambda other: other is self.app
        self.app.bundleIdentifier.return_value = "com.apple.TextEdit"
        self.app.executableURL().path.return_value = (
            "/System/Applications/TextEdit.app/Contents/MacOS/TextEdit"
        )
        self.window = SimpleNamespace(
            AXRole="AXWindow", AXSubrole="AXStandardWindow", AXModal=False, AXMain=True
        )
        self.field = SimpleNamespace(
            AXRole="AXTextArea",
            AXFocused=True,
            AXWindow=self.window,
            AXSelectedTextRanges=[(0, 0)],
        )
        self.file, self.edit = menu("File", 100), menu("Edit", 140)
        self.ui = SimpleNamespace(
            AXMenuBar=SimpleNamespace(AXChildren=[self.file, self.edit]),
            AXFocusedWindow=self.window,
            AXFocusedUIElement=self.field,
        )
        self.ax = SimpleNamespace(
            AXUIElementCreateApplication=lambda pid: self.ui,
            AXUIElementCreateSystemWide=object,
            AXUIElementCopyAttributeValue=lambda el, k, _: (0, getattr(el, k, None)),
            AXUIElementIsAttributeSettable=Mock(return_value=(0, True)),
            AXUIElementCopyElementAtPosition=Mock(return_value=(0, self.edit)),
            AXValueGetValue=lambda val, kind, _: (True, val),
            kAXValueCFRangeType=4,
            kAXValueCGPointType=1,
            kAXValueCGSizeType=2,
        )
        self.cg = SimpleNamespace(
            CGEventSourceFlagsState=Mock(return_value=0),
            kCGEventSourceStateCombinedSessionState=0,
            kCGEventFlagMaskCommand=1,
            kCGEventFlagMaskControl=2,
            kCGEventFlagMaskShift=4,
            kCGEventFlagMaskSecondaryFn=8,
            kCGEventFlagMaskAlternate=16,
        )
        self.enterContext(patch.object(sys, "platform", "darwin"))
        cf = SimpleNamespace(CFEqual=lambda a, b: a is b)
        self.enterContext(
            patch.dict(
                sys.modules, HIServices=self.ax, Quartz=self.cg, CoreFoundation=cf
            )
        )
        self.front = self.enterContext(
            patch("glidepad.mac_editor._frontmost", return_value=(self.app, 123))
        )
        self.editor = current_editor()

    def test_document_only(self):
        self.assertTrue(self.editor.allows(TYPE))
        self.assertTrue(self.editor.allows(MOVE))
        self.assertFalse(self.editor.allows({"op": "key", "key": "enter"}))
        self.assertFalse(self.editor.allows({"op": "click", "x": 5, "y": 2}))
        for role in ("AXSecureTextField", "AXTextField", None):
            self.field.AXRole = role
            self.assertFalse(self.editor.allows(TYPE))

    def test_no_replacement_or_multiple_selection(self):
        self.ax.AXUIElementIsAttributeSettable.return_value = (0, False)
        self.assertFalse(self.editor.allows(TYPE))
        self.ax.AXUIElementIsAttributeSettable.return_value = (0, True)
        self.field.AXSelectedTextRanges = [(3, 7)]
        self.assertFalse(self.editor.allows(TYPE))
        self.field.AXSelectedTextRanges = [(3, 0), (5, 0)]
        self.assertFalse(self.editor.allows(TYPE))
        self.field.AXSelectedTextRanges = None
        self.assertFalse(self.editor.allows(TYPE))

    def test_menu_switch_and_escape_only(self):
        self.assertFalse(self.editor.allows(ESCAPE))
        self.file.AXSelected = True
        self.assertTrue(self.editor.allows(ESCAPE))
        self.assertTrue(self.editor.allows(MENU))
        self.assertEqual(self.editor.menu_point("Edit"), (160, 12))
        self.assertFalse(self.editor.allows(TYPE))
        self.assertFalse(self.editor.allows(MOVE))
        self.assertIsNone(self.editor.menu_point("Delete"))

    def test_no_covered_ambiguous_or_disabled_targets(self):
        self.ax.AXUIElementCopyElementAtPosition.return_value = (0, self.file)
        self.assertIsNone(self.editor.menu_point("Edit"))
        self.ax.AXUIElementCopyElementAtPosition.return_value = (0, self.edit)
        self.edit.AXEnabled = False
        self.assertFalse(self.editor.allows(MENU))
        self.edit.AXEnabled = True
        self.ui.AXMenuBar.AXChildren.append(menu("Edit", 180))
        self.assertIsNone(self.editor.menu_point("Edit"))

    def test_changed_focus_dialog_or_modifier(self):
        self.assertEqual(current_editor().token, self.editor.token)
        self.cg.CGEventSourceFlagsState.return_value = 2
        self.assertFalse(self.editor.allows(TYPE))
        self.assertIsNone(self.editor.menu_point("Edit"))
        self.cg.CGEventSourceFlagsState.return_value = 0
        self.window.AXModal = True
        self.assertIsNone(current_editor())
        self.window.AXModal = False
        self.ui.AXFocusedWindow = SimpleNamespace(**vars(self.window))
        self.assertNotEqual(current_editor().token, self.editor.token)
        self.assertFalse(self.editor.allows(TYPE))
        self.assertIsNone(self.editor.menu_point("Edit"))

    def test_verify_system_app_fail_closed(self):
        with patch.object(sys, "platform", "linux"):
            self.assertIsNone(current_editor())
        with patch.dict(sys.modules, HIServices=None):
            self.assertIsNone(current_editor())
            self.assertFalse(self.editor.allows(TYPE))
        self.app.executableURL().path.return_value = "/tmp/TextEdit"
        self.assertIsNone(current_editor())
        self.front.side_effect = PermissionError()
        self.assertIsNone(current_editor())
        self.assertFalse(self.editor.allows(MENU))
