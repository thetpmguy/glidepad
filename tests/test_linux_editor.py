import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from glidepad import linux_editor as linux


class TestWindow(unittest.TestCase):
    def setUp(self):
        # No real X server, accessibility bus or user input in these tests.
        display = Mock()
        root = display.screen.return_value.root
        window = display.create_resource_object.return_value
        self.display, self.root, self.window = display, root, window
        xlib = {
            "Xlib": NS(
                X=NS(IsViewable=2, LockMask=2, Mod2Mask=16),
                Xatom=NS(WINDOW=1, CARDINAL=2, ATOM=3),
            ),
            "Xlib.display": NS(Display=lambda: display),
            "Xlib.ext": NS(res=NS(LocalClientPIDMask=2)),
        }
        self.enterContext(patch.dict(sys.modules, xlib))
        self.enterContext(patch.object(sys, "platform", "linux"))
        self.enterContext(patch.dict(os.environ, XDG_SESSION_TYPE="x11"))
        self.exe = self.enterContext(patch.object(os, "readlink"))
        self.exe.return_value = "/usr/bin/mousepad"
        self.tree = self.enterContext(patch.object(linux, "_Tree"))
        self.snapshot = self.tree.return_value.__enter__.return_value.inspect
        self.snapshot.return_value = (0, {"file": (18, 72)}, None, True)
        display.intern_atom.side_effect = lambda name: name
        display.get_input_focus.return_value.focus = window
        display.res_query_client_ids.return_value.ids = [NS(value=[10])]
        root.get_full_property.return_value.value = [123]
        root.query_pointer.return_value.mask = 0
        root.translate_coords.return_value.child = window
        window.query_tree.return_value.parent = root
        window.get_wm_class.return_value = ("mousepad", "Mousepad")
        window.get_wm_transient_for.return_value = None
        window.get_attributes.return_value.map_state = 2
        window.get_full_text_property.return_value = "Notes"
        attrs = {"_NET_WM_WINDOW_TYPE": "_NET_WM_WINDOW_TYPE_NORMAL", "_NET_WM_PID": 10}
        window.get_full_property.side_effect = lambda name, _: NS(value=[attrs[name]])
        self.editor = linux.current_editor()
        self.assertIsNotNone(self.editor)

    def test_requires_matching_server_pid_and_system_executable(self):
        self.display.res_query_client_ids.return_value.ids = [NS(value=[11])]
        self.assertIsNone(linux.current_editor())
        self.display.res_query_client_ids.return_value.ids = [NS(value=[10])]
        self.exe.return_value = "/tmp/mousepad"
        self.assertIsNone(linux.current_editor())

    def test_refuses_pointer_root_dialog_and_held_modifiers(self):
        for mask in [1, 4, 8, 64, 256]:
            self.root.query_pointer.return_value.mask = mask
            self.assertIsNone(linux.current_editor())
        self.root.query_pointer.return_value.mask = 0
        self.window.get_wm_transient_for.return_value = self.root
        self.assertIsNone(linux.current_editor())
        self.window.get_wm_transient_for.return_value = None
        self.display.get_input_focus.return_value.focus = 1
        self.assertIsNone(linux.current_editor())

    def test_pin_to_document_even_if_modified(self):
        action = {"op": "type", "text": "hi"}
        self.window.get_full_text_property.return_value = "*Notes"
        self.assertTrue(self.editor.allows(action))
        self.snapshot.return_value = (0, {}, None, False)  # Text selected.
        self.assertFalse(self.editor.allows(action))
        self.snapshot.return_value = (1, {}, None, True)  # Different tab.
        self.assertFalse(self.editor.allows(action))
        self.snapshot.side_effect = OSError
        self.assertFalse(self.editor.allows(action))

    def test_menu_requires_same_unobscured_target(self):
        action = {"op": "menu", "name": "File"}
        self.assertTrue(self.editor.allows(action))
        self.assertEqual(self.editor.menu_point("File"), (18, 72))
        self.assertFalse(self.editor.allows({"op": "menu", "name": "Save"}))
        self.root.translate_coords.return_value.child = Mock()
        self.assertFalse(self.editor.allows(action))
        self.root.translate_coords.return_value.child = self.window
        self.snapshot.return_value = (0, {"file": (18, 75)}, None, True)
        self.assertFalse(self.editor.allows(action))

    def test_escape_while_menu_open_but_no_typing_or_enter(self):
        self.assertIsNone(self.editor.dismiss_point())
        self.snapshot.return_value = (0, {"file": (18, 72)}, "file", False)
        self.assertEqual(self.editor.dismiss_point(), (18, 72))
        self.assertTrue(self.editor.allows({"op": "key", "key": "escape"}))
        self.assertFalse(self.editor.allows({"op": "key", "key": "enter"}))
        self.assertFalse(self.editor.allows({"op": "type", "text": "f"}))
        self.snapshot.return_value = (0, {"file": (18, 80)}, "file", False)
        self.assertIsNone(self.editor.dismiss_point())
        self.snapshot.return_value = (1, {"file": (18, 72)}, "file", False)
        self.assertIsNone(self.editor.dismiss_point())


class TestDocument(unittest.TestCase):
    def setUp(self):
        # Synthetic accessible hierarchy with a single focused GTK document.
        with patch.object(linux, "_atspi"):
            tree = self.tree = linux._Tree()
        self.nodes = {
            "frame": ["menu bar", "page tab list"],
            "menu bar": ["menu"],
            "page tab list": ["page tab"],
            "page tab": ["scroll pane"],
            "scroll pane": ["text"],
        }
        tree.children = lambda node: self.nodes.get(node, [])
        tree.named = lambda node, field="name": node if field == "role_name" else "File"
        tree.rect = lambda node: (0, 50, 40 if node == "menu" else 800, 24)
        tree.states = lambda node, *states: not (
            node == "menu" and linux.SELECTED in states
        )
        tree.call = Mock(return_value=0)

    def test_full_document_and_scaled_menu(self):
        self.assertEqual(
            self.tree.inspect("frame", (0, 50), 800),
            (0, {"file": (20, 62)}, None, True),
        )
        self.assertEqual(self.tree.inspect("frame", (0, 50), 1600)[1], {})

    def test_search_field_or_unfocused_text_cannot_receive_input(self):
        self.nodes["frame"].append("text")
        self.tree.states = lambda node, *states: linux.FOCUSED not in states and (
            node != "menu" or linux.SELECTED not in states
        )
        with self.assertRaises(ValueError):
            self.tree.inspect("frame", (0, 50), 800)
        self.tree.call.assert_not_called()
