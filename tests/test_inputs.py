import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

from PIL import Image, ImageDraw

from glidepad.core import (
    HOTKEYS,
    INTERACTIVE_RULES,
    RULES,
    Desktop,
    Planner,
    preview,
    unchanged,
    validate,
)

SIZE = (320, 200)
POINT = {"op": "point", "x": 10, "y": 20, "text": "Start here"}
DRAG = {"op": "drag", "x": 20, "y": 50, "to_x": 240, "to_y": 170}
BOX = dict(POINT, op="highlight", width=310, height=180)
CHORD = {"op": "hotkey", "keys": ["ctrl", "shift", "tab"]}


class InteractivePlanner(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", SIZE)
        self.context = [{"user": "prior request", "reply": "Which item?"}]
        self.options = {"context": self.context, "instructions": "Use short replies"}

    def test_guidance_and_input_require_opt_in(self):
        for action in (
            POINT,
            dict(POINT, op="note"),
            BOX,
            DRAG,
            CHORD,
            *(
                {"op": op, "x": 1, "y": 2}
                for op in ("move", "double_click", "right_click")
            ),
        ):
            with self.subTest(action=action):
                self.assertEqual(validate(action, SIZE, interactive=True), action)
                with self.assertRaises(ValueError):
                    validate(action, SIZE)

    def test_screen_and_text_bounds(self):
        for action in (
            dict(DRAG, to_x=False),
            dict(DRAG, to_y=200),
            dict(DRAG, x=-1),
            dict(POINT, text=""),
            dict(POINT, text="a" * 301),
            dict(POINT, text="line\nbreak"),
            dict(POINT, op="note", x=320),
            dict(POINT, click=True),
            dict(BOX, x=[]),
            dict(BOX, height=181),
            dict(BOX, width=311),
            dict(BOX, height=False),
            dict(BOX, width=0),
            dict(BOX, height=1.0),
        ):
            with self.subTest(action=action), self.assertRaises(ValueError):
                validate(action, SIZE, interactive=True)

    def test_hotkey_allowlist(self):
        self.assertIn(("cmd" if sys.platform == "darwin" else "ctrl", "c"), HOTKEYS)
        for keys in HOTKEYS:
            validate(dict(CHORD, keys=list(keys)), SIZE, interactive=True)
        for keys in (
            ["alt", "f4"],
            ["cmd", "r"],
            ["ctrl", "alt", "delete"],
            ["ctrl", "alt", "t"],
            ["ctrl", "shift", "space"],
            ["ctrl", "ctrl", "c"],
            ["ctrl", "enter"],
            ["ctrl", []],
            ["ctrl"],
            "ctrl+c",
            None,
        ):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                validate(dict(CHORD, keys=keys), SIZE, interactive=True)

    def test_context_and_preferences_are_data(self):
        planner = Planner("", "test")
        planner.complete = Mock(return_value=json.dumps(POINT))
        with self.assertRaises(ValueError):
            planner.step("Show me", self.image, [], **self.options)
        system, user = planner.complete.call_args.args[0]
        self.assertEqual(system["content"], RULES)
        self.assertNotIn("context", user["content"][0]["text"])
        self.assertNotIn("preferences", user["content"][0]["text"])

        planner.interactive = True
        self.assertEqual(planner.step("Show me", self.image, [], **self.options), POINT)
        system, user = planner.complete.call_args.args[0]
        self.assertEqual(system["content"], INTERACTIVE_RULES)
        state = json.loads(user["content"][0]["text"])
        self.assertEqual(state["context"], self.context)
        self.assertEqual(state["preferences"], self.options["instructions"])
        self.assertEqual(state["task"], "Show me")

    @patch("glidepad.core.subprocess.run")
    def test_adapter_keeps_protocol_and_separates_preferences(self, run):
        planner = Planner("", "test", command=("adapter",), interactive=True)
        run.return_value.stdout = json.dumps(DRAG)
        self.assertEqual(planner.step("Move", self.image, [], **self.options), DRAG)
        payload = json.loads(run.call_args.kwargs["input"])
        self.assertEqual(payload["protocol"], 1)
        self.assertEqual(payload["context"], self.context)
        self.assertEqual(payload["instructions"], INTERACTIVE_RULES)
        self.assertEqual(payload["preferences"], self.options["instructions"])

    @patch("glidepad.core.ocr", return_value=[["private", 10, 25]])
    def test_task_only_remains_task_only(self, ocr):
        from glidepad.labels import PROMPT

        planner = Planner("", "test", interactive=True, labels=True)
        planner.complete = Mock(return_value="CLICK private")
        planner.step(
            "Select", self.image, [{"op": "type", "text": "secret"}], **self.options
        )
        ocr.assert_called_once_with(self.image)
        self.assertEqual(
            planner.complete.call_args.args[0],
            [
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": "Select"},
            ],
        )


class Inputs(unittest.TestCase):
    def setUp(self):
        self.im = Image.new("RGB", SIZE, "white")
        self.desktop = Desktop.__new__(Desktop)
        self.desktop.original = (640, 400)
        self.desktop.capture = Mock(return_value=self.im)
        self.desktop.keys = SimpleNamespace(ctrl="CTRL", shift="SHIFT", tab="TAB")
        self.desktop.button = "LEFT"
        self.desktop.right_button = "RIGHT"
        self.desktop.speed = "Balanced"
        self.mouse = self.desktop.mouse = MagicMock()
        self.keyboard = self.desktop.keyboard = Mock()
        self.sleep = self.enterContext(patch("glidepad.core.time.sleep"))

    def test_guidance_never_sends_input_or_takes_another_screenshot(self):
        for action in (POINT, BOX, dict(POINT, op="note")):
            with self.assertRaises(ValueError):
                self.desktop.commit(self.im, action)
        self.desktop.capture.assert_not_called()
        self.assertFalse(self.mouse.mock_calls)
        self.assertFalse(self.keyboard.mock_calls)

    def test_drag_preview_and_stale_checks_at_both_ends(self):
        pic = preview(self.im, DRAG)
        for x, y in ((20, 50), (240, 170)):
            self.assertNotEqual(pic.getpixel((x + 4, y)), self.im.getpixel((x + 4, y)))
            altered = self.im.copy()
            ImageDraw.Draw(altered).rectangle((x, y, x + 6, y + 6), fill="black")
            self.assertFalse(unchanged(self.im, altered, DRAG))

    def test_scaled_drag(self):
        self.desktop.commit(self.im, DRAG)
        self.mouse.press.assert_called_once_with("LEFT")
        self.assertEqual(self.mouse.position, (480, 340))
        self.mouse.release.assert_called_once_with("LEFT")

    def test_cancel_drag_releases_button_before_destination(self):
        with self.assertRaises(InterruptedError):
            self.desktop.commit(
                self.im,
                DRAG,
                lambda: self.mouse.press.called and self.mouse.position[0] > 120,
            )
        self.mouse.release.assert_called_once_with("LEFT")
        self.assertLess(self.mouse.position[0], 480)

    def test_move_and_right_click(self):
        self.desktop.commit(self.im, {"op": "move", "x": 1, "y": 5})
        self.assertEqual(self.mouse.position, (2, 10))
        self.mouse.click.assert_not_called()
        self.desktop.commit(self.im, {"op": "right_click", "x": 3, "y": 6})
        self.mouse.click.assert_called_once_with("RIGHT")

    def test_pointer_takeover_stops_before_click(self):
        self.sleep.side_effect = lambda _: setattr(self.mouse, "position", (45, 70))
        with self.assertRaises(InterruptedError):
            self.desktop.commit(self.im, {"op": "click", "x": 1, "y": 5})
        self.mouse.click.assert_not_called()

    def test_double_click_cancel_between_presses(self):
        action = {"op": "double_click", "x": 50, "y": 5}
        with self.assertRaises(InterruptedError):
            self.desktop.commit(self.im, action, lambda: self.mouse.release.called)
        self.mouse.press.assert_called_once_with("LEFT")
        self.mouse.release.assert_called_once_with("LEFT")

    def test_hotkey_cancel_and_backend_error_release_modifiers(self):
        with self.assertRaises(InterruptedError):
            self.desktop.commit(self.im, CHORD, lambda: self.keyboard.press.called)
        self.keyboard.release.assert_called_once_with("CTRL")
        self.keyboard.reset_mock()
        self.keyboard.press.side_effect = [None, None, OSError("device lost")]
        with self.assertRaises(OSError):
            self.desktop.commit(self.im, CHORD)
        self.assertEqual(
            self.keyboard.release.call_args_list,
            [call("TAB"), call("SHIFT"), call("CTRL")],
        )

    def test_speed_controls_typing_clicks_and_drag(self):
        for action in (
            {"op": "type", "text": "hello"},
            {"op": "click", "x": 0, "y": 0},
            DRAG,
        ):
            timings = []
            for speed in ("Deliberate", "Balanced", "Fast"):
                self.desktop.speed = speed
                self.sleep.reset_mock()
                self.desktop.commit(self.im, action)
                timings.append(sum(c.args[0] for c in self.sleep.call_args_list))
            self.assertGreater(timings[0], timings[1])
            self.assertGreater(timings[1], timings[2])


@unittest.skipUnless(os.getenv("GLIDEPAD_ISOLATED") == "1", "Requires disposable X11")
class RealInputs(unittest.TestCase):
    def test_native_pointer_and_chord_events(self):
        import tkinter as tk

        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.geometry("300x200+50+50")
        root.update()
        root.focus_force()
        root.update()
        received = []
        for event in ("Double-Button-1", "Button-3", "B1-Motion", "Control-KeyPress-a"):
            root.bind(f"<{event}>", lambda _, key=event: received.append(key))
        desktop = Desktop()
        self.assertEqual(desktop.speed, "Balanced")

        size = desktop.capture().size

        def xy(offset):
            return tuple(
                round((pos + offset) * n / full)
                for pos, n, full in zip(
                    (root.winfo_rootx(), root.winfo_rooty()), size, desktop.original
                )
            )

        x, y = xy(40)
        to_x, to_y = xy(140)
        for action in (
            {"op": "double_click", "x": x, "y": y},
            {"op": "right_click", "x": x, "y": y},
            {"op": "drag", "x": x, "y": y, "to_x": to_x, "to_y": to_y},
            {"op": "hotkey", "keys": ["ctrl", "a"]},
        ):
            desktop.commit(desktop.capture(), action)
            root.update()
        self.assertIn("Double-Button-1", received)
        self.assertIn("Button-3", received)
        self.assertIn("B1-Motion", received)
        self.assertIn("Control-KeyPress-a", received)
