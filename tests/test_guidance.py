import os
import tkinter as tk
import unittest

from glidepad.guidance import Guidance, _bounds


class TestMapping(unittest.TestCase):
    def test_display_scaling_uses_logical_units_and_shared_edges(self):
        box = {"x": 32, "y": 60, "width": 132, "height": 66}
        logical = _bounds(box, (480, 360), (1440, 1080))
        self.assertEqual(logical, (96, 180, 492, 378))
        edge = _bounds({"x": 1919, "y": 1079}, (1920, 1080), (800, 450))
        self.assertEqual(edge, (799, 449, 800, 450))


@unittest.skipUnless(
    os.getenv("GLIDEPAD_ISOLATED") == "1", "Requires disposable X11 display"
)
class TestGuidance(unittest.TestCase):
    def setUp(self):
        root = self.root = tk.Tk()
        self.addCleanup(root.destroy)
        self.target = tk.Entry(root)
        self.target.pack()
        root.update()
        self.target.focus_force()
        root.update()
        self.pointer = root.winfo_pointerxy()
        self.screen = root.winfo_screenwidth(), root.winfo_screenheight()
        self.guide = Guidance(root)
        self.addCleanup(self.guide.clear)

    def test_point_at_display_edges_without_taking_focus_or_moving_mouse(self):
        w, h = self.screen
        for x, y in ((0, 0), (639, 0), (639, 359), (0, 359)):
            with self.subTest(x=x, y=y):
                self.guide.show(
                    {"op": "point", "x": x, "y": y, "text": "Start here"}, (640, 360)
                )
                self.root.update()
                self.assertTrue(self.guide.visible)
                for window in self.guide._windows:
                    self.assertTrue(window.winfo_ismapped())
                    self.assertGreaterEqual(window.winfo_x(), 0)
                    self.assertGreaterEqual(window.winfo_y(), 0)
                    self.assertLessEqual(window.winfo_x() + window.winfo_width(), w)
                    self.assertLessEqual(window.winfo_y() + window.winfo_height(), h)
                self.assertEqual(self.root.focus_get(), self.target)
                self.assertEqual(self.root.winfo_pointerxy(), self.pointer)

    def test_highlight_center_remains_uncovered(self):
        self.guide.show(
            {
                "op": "highlight",
                "x": 80,
                "y": 60,
                "width": 40,
                "height": 20,
                "text": "Search",
            },
            self.screen,
        )
        self.root.update()
        for window in self.guide._windows:
            x, y = window.winfo_x(), window.winfo_y()
            self.assertFalse(
                x <= 100 < x + window.winfo_width()
                and y <= 70 < y + window.winfo_height()
            )

    def test_recolor_and_dismiss_while_root_is_hidden(self):
        self.root.withdraw()
        guide = self.guide
        self.assertFalse(guide.recolor(background="#00ff55"))
        guide.show(
            {"op": "note", "x": 200, "y": 80, "text": "Keep this visible"}, self.screen
        )
        self.assertTrue(guide.recolor(background="#00ff55"))
        self.assertTrue(guide.recolor(foreground="#001122"))
        self.assertFalse(guide.recolor(background="invalid"))
        self.assertEqual((guide._fg, guide._bg), ("#001122", "#00ff55"))
        self.root.update()
        card = guide._windows[-1].winfo_children()[0]
        self.assertTrue(card.winfo_ismapped())
        card.event_generate("<Enter>", x=13, y=13)
        card.event_generate("<Motion>", x=13, y=13)
        card.event_generate("<ButtonPress-1>", x=13, y=13)
        card.event_generate("<ButtonRelease-1>", x=13, y=13)
        self.root.update()
        self.assertFalse(guide.visible)
        self.assertEqual(self.root.state(), "withdrawn")

    def test_clear_cancels_pending_cursor_animation(self):
        self.guide.show({"op": "click", "x": 120, "y": 100}, self.screen)
        pending = self.guide._animation
        self.assertTrue(pending)
        self.guide.clear()
        self.guide.clear()
        self.assertFalse(self.guide.visible)
        self.assertNotIn(pending, self.root.tk.call("after", "info"))
        self.assertEqual(self.root.winfo_pointerxy(), self.pointer)
