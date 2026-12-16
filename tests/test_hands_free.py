import unittest
from unittest.mock import Mock

from glidepad.hands_free import eligible, request, resolve


class Vocabulary(unittest.TestCase):
    def test_natural_single_requests(self):
        for phrase in (
            "Click File!",
            "Please open the File menu.",
            "Click on file",
            "Show File please",
        ):
            self.assertEqual(request(phrase), {"op": "menu", "name": "File"})
        for phrase in (
            "Type Hello world.",
            "Please write Hello world",
            "Insert Hello world",
        ):
            self.assertEqual(request(phrase), {"op": "type", "text": "Hello world"})
        self.assertEqual(request("Move the cursor right")["key"], "right")
        self.assertEqual(request("Close the menu")["key"], "escape")

    def test_not_permissions(self):
        for phrase in (
            "Click File and then Save",
            "Click Send",
            "Click Download",
            "File",
            "Click the OK button",
            "Don't click File",
            "open a terminal",
            "Yes",
            "Approve",
            "Transfer money",
            "click file on my browser",
            "Type a\nb",
        ):
            with self.subTest(phrase=phrase):
                self.assertIsNone(request(phrase))

    def test_sensitive_and_compound_never_automatic(self):
        for phrase in (
            "Press Enter",
            "Press return",
            "Press tab",
            "Press Backspace",
            "Type 452329",
            "Type my password",
            "Type hello and click send",
            "Type hello then press enter",
            "Type https://example.org",
            "Type " + "a" * 121,
        ):
            with self.subTest(phrase=phrase):
                self.assertFalse(eligible(request(phrase)))
        self.assertFalse(eligible({"op": "click", "x": 1, "y": 1}))
        self.assertFalse(eligible({"op": "menu", "name": "Pay"}))

    def test_verified_positions_only(self):
        editor = Mock()
        action = request("Open File")

        def point():
            return resolve(editor, action, (1200, 800), (600, 400))

        editor.menu_point.return_value = (100, 60)
        self.assertEqual(point(), {"op": "click", "x": 50, "y": 30})
        for coord in (None, (-1, 9), (1201, 200), (42, 800)):
            editor.menu_point.return_value = coord
            self.assertIsNone(point())
        editor.menu_point.return_value = (100, 60)
        editor.allows.return_value = False
        self.assertIsNone(point())
        self.assertIsNone(resolve(None, request("Type hi"), (1, 1), (1, 1)))

    def test_close_menu_never_masks_the_stop_key_on_x11(self):
        editor = Mock()
        editor.dismiss_point.return_value = (24, 72)
        action = request("Close menu")
        self.assertEqual(
            resolve(editor, action, (600, 400), (600, 400)),
            {"op": "click", "x": 24, "y": 72},
        )
        editor.dismiss_point.return_value = None
        self.assertIsNone(resolve(editor, action, (600, 400), (600, 400)))
