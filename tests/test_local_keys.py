import sys
import unittest

from glidepad.core import HOTKEYS, KEYS
from glidepad.local_keys import parse


class LocalKeys(unittest.TestCase):
    def test_editing_and_navigation(self):
        mac = sys.platform == "darwin"
        mod = "cmd" if mac else "ctrl"
        for text, keys in (
            ("Select all", [mod, "a"]),
            ("Undo that.", [mod, "z"]),
            ("Please redo it", [mod, "shift", "z"]),
            ("Find!", [mod, "f"]),
            ("Copy that, please", [mod, "c"]),
            ("Cut it", [mod, "x"]),
            ("Paste", [mod, "v"]),
            ("New tab", [mod, "t"]),
            ("Previous tab", ["ctrl", "shift", "tab"]),
            ("Next tab", ["ctrl", "tab"]),
            ("Go back", ["cmd", "["] if mac else ["alt", "left"]),
            ("Go forward", ["cmd", "]"] if mac else ["alt", "right"]),
            ("Bold that", [mod, "b"]),
            ("Italicize", [mod, "i"]),
            ("Underline it", [mod, "u"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse(text), {"op": "hotkey", "keys": keys})

    def test_explicit_combinations_and_aliases(self):
        mod, wrong = (
            ("command", "control")
            if sys.platform == "darwin"
            else ("control", "command")
        )
        name = "cmd" if mod == "command" else "ctrl"
        self.assertEqual(
            parse(f"Press {mod} C."), {"op": "hotkey", "keys": [name, "c"]}
        )
        self.assertIsNone(parse(f"Press {wrong} C"))
        for phrase in (
            "CTRL+Shift+Tab",
            "Ctrl-Shift-Tab",
            "press control plus shift plus tab",
            "Press the Ctrl + Shift + Tab keys",
        ):
            self.assertEqual(
                parse(phrase),
                {"op": "hotkey", "keys": ["ctrl", "shift", "tab"]},
                phrase,
            )
        for phrase in (
            "press shift left arrow",
            "shift+left arrow",
            "shift+arrow left",
        ):
            self.assertEqual(parse(phrase), {"op": "hotkey", "keys": ["shift", "left"]})

    def test_press_one_key(self):
        for text, key in (
            ("Press space", "space"),
            ("Hit the space bar", "space"),
            ("Tap Return", "enter"),
            ("Press the backspace key", "backspace"),
            ("Press the left arrow key", "left"),
            ("Press arrow down", "down"),
            ("Press Esc", "escape"),
        ):
            self.assertEqual(parse(text), {"op": "key", "key": key}, text)

    def test_each_allowed_chord_and_key(self):
        for chord in HOTKEYS:
            self.assertEqual(
                parse("+".join(chord)), {"op": "hotkey", "keys": list(chord)}
            )
        for key in KEYS:
            self.assertEqual(parse("press " + key), {"op": "key", "key": key})

    def test_unsafe_unsupported_and_ambiguous_requests_do_not_match(self):
        for text in (
            "Do not paste",
            "Copy that and paste it",
            "Find my file",
            "What does Select all do?",
            "type press space",
            "press space twice",
            "Press Enter\n",
            "go back and click",
            "select all then cut",
            "left",
            "yes",
            "press ctrl",
            "Ctrl++Tab",
            "control alt delete",
            "alt+f4",
            "ctrl+enter",
            "cmd+q",
            "press control R",
            "zoom in",
            "zoom out",
        ):
            self.assertIsNone(parse(text), text)
