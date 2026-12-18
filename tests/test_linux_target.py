import os
import subprocess
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from glidepad.mac_target import Target


class LinuxTargetTests(unittest.TestCase):
    def setUp(self):
        display = self.display = Mock()
        self.root = display.screen.return_value.root
        self.root.id = 1
        self.window = Mock(id=11)
        self.focus = display.get_input_focus.return_value
        self.focus.focus = self.window
        self.window.query_tree.return_value.parent = self.root
        self.window.get_attributes.return_value.map_state = 2
        display.create_resource_object.return_value = self.window
        self.root.get_full_property.return_value.value = [11]
        self.owner = display.res_query_client_ids.return_value
        self.owner.ids = [NS(value=[123])]
        self.enterContext(patch.object(sys, "platform", "linux"))
        self.enterContext(patch.object(os, "getpid", return_value=100))
        self.stat = self.enterContext(patch("glidepad.linux_target.Path.read_bytes"))
        self.stat.return_value = b"123 (test ) app) S " + b"0 " * 18 + b"25 43"
        self.enterContext(
            patch.dict(
                sys.modules,
                {
                    "Xlib": NS(
                        X=NS(IsViewable=2, RevertToParent=2, CurrentTime=0),
                        Xatom=NS(WINDOW=33),
                        error=NS(CatchError=lambda: NS(get_error=lambda: None)),
                    ),
                    "Xlib.display": NS(Display=lambda: display),
                    "Xlib.ext": NS(res=NS(LocalClientPIDMask=2)),
                },
            )
        )

    def test_owner_start_time_and_window_must_match(self):
        target = Target.remember()
        self.assertTrue(target.is_current())
        self.assertTrue(target.restore())
        self.stat.return_value = self.stat.return_value.replace(b"25", b"26")
        self.assertFalse(target.is_current())
        self.assertFalse(target.restore())
        self.owner.ids = [NS(value=[100])]
        self.assertFalse(target.restore())
        self.window.set_input_focus.assert_not_called()
        self.assertFalse(target.is_current())
        self.assertIsNone(Target.remember())

    def test_keyboard_focus_must_be_in_the_active_client(self):
        target = Target.remember()
        self.focus.focus = child = Mock(id=22)
        child.query_tree.return_value.parent = self.window
        child.get_attributes.return_value.map_state = 2
        self.assertFalse(target.is_current())
        self.assertTrue(Target.remember().is_current())
        child.query_tree.return_value.parent = self.root
        self.assertFalse(target.is_current())
        self.root.get_full_property.return_value.value = [22]
        child.get_attributes.return_value.map_state = 2
        self.assertFalse(target.is_current())
        self.assertFalse(target.restore())
        self.display.set_input_focus.assert_not_called()

    def test_restore_from_own_panel_while_wm_reports_original_app(self):
        target = Target.remember()
        self.focus.focus = panel = Mock(id=33)
        panel.get_attributes.return_value.map_state = 2
        self.display.res_query_client_ids.side_effect = lambda request: NS(
            ids=[NS(value=[{11: 123, 33: 100, 44: 300}[request[0]["client"]]])]
        )
        self.assertIsNone(Target.remember())
        self.assertTrue(target.restore())
        self.window.set_input_focus.assert_called_once()
        self.assertFalse(target.is_current())
        self.window.set_input_focus.reset_mock()
        self.root.get_full_property.return_value.value = [0]
        self.assertTrue(target.restore())
        self.window.set_input_focus.reset_mock()
        self.root.get_full_property.return_value.value = [44]
        self.assertFalse(target.restore())
        self.window.set_input_focus.assert_not_called()

    def test_request_panel_focus_only_for_own_window(self):
        widget = Mock()
        widget.winfo_toplevel.return_value.winfo_id.return_value = 11
        with self.assertRaisesRegex(ValueError, "panel"):
            Target.focus_panel(widget)
        self.window.set_input_focus.assert_not_called()
        widget.focus_force.assert_not_called()
        self.owner.ids = [NS(value=[100])]
        Target.focus_panel(widget)
        self.window.set_input_focus.assert_called_once()
        widget.focus_force.assert_called_once()

    def test_no_window_manager_or_focus_transition(self):
        self.root.get_full_property.return_value = None
        target = Target.remember()
        self.assertTrue(target.is_current())
        self.focus.focus = 1
        self.assertFalse(target.restore())
        self.assertFalse(target.is_current())
        with self.assertRaises(ValueError):
            Target.remember()
        self.focus.focus = self.window
        self.window.get_attributes.return_value.map_state = 0
        self.assertFalse(target.is_current())

    def test_unavailable_client_identity_fails_closed(self):
        target = Target.remember()
        self.owner.ids = []
        with self.assertRaisesRegex(ValueError, "X11"):
            target.is_current()
        self.owner.ids = [NS(value=[123])]
        self.stat.side_effect = FileNotFoundError
        with self.assertRaisesRegex(ValueError, "X11"):
            target.restore()
        self.assertEqual(self.display.close.call_count, 3)


@unittest.skipUnless(
    sys.platform.startswith("linux") and os.getenv("GLIDEPAD_ISOLATED") == "1",
    "Requires disposable X11 display",
)
class PanelFocus(unittest.TestCase):
    def other_window(self):
        # Separate X clients with real server-reported process identities.
        child = self.enterContext(
            subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    """import sys, tkinter as tk
root = tk.Tk()
root.update()
root.focus_force()
root.update()
print("ready", flush=True)
sys.stdin.readline()
""",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
        )
        self.assertEqual(child.stdout.readline(), "ready\n")
        return Target.remember()

    def test_restore_from_panel_but_not_another_program(self):
        import tkinter as tk

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.overrideredirect(True)
        entry = tk.Entry(root)
        entry.pack()
        root.update()
        original = self.other_window()
        self.assertTrue(original.is_current())
        Target.focus_panel(entry)
        root.update()
        self.assertIsNone(Target.remember())
        self.assertFalse(original.is_current())
        self.assertTrue(original.restore())
        self.assertTrue(original.is_current())
        other = self.other_window()
        self.assertFalse(original.restore())
        self.assertTrue(other.is_current())
