import os
import time
import tkinter as tk
import unittest

from PIL import ImageGrab

from glidepad.__main__ import App
from glidepad.core import Desktop


@unittest.skipUnless(
    os.getenv("GLIDEPAD_ISOLATED") == "1", "Requires disposable X11 display"
)
class UI(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.app = App(self.root)
        self.root.update()

    def tearDown(self):
        self.root.destroy()

    def test_checklist(self):
        a = self.app
        a.go.invoke()
        self.root.update()
        self.assertEqual(a.action["op"], "click")
        if os.getenv("GLIDEPAD_SCREENSHOT"):
            x, y = self.root.winfo_rootx(), self.root.winfo_rooty()
            ImageGrab.grab(
                (x, y, x + self.root.winfo_width(), y + self.root.winfo_height())
            ).save("preview.png")
        a.go.invoke()
        self.assertEqual(len(a.history), 1)
        a.go.invoke()
        self.assertIn("complete", a.status["text"])
        self.assertIsNone(a.desktop)

    def test_stop(self):
        a = self.app
        a.go.invoke()
        a.stop.invoke()
        self.assertIsNone(a.action)
        self.assertFalse(a.history)

    def test_real_click(self):
        calls = []
        target = tk.Button(self.root, text="Test", command=lambda: calls.append(1))
        target.pack()
        self.root.update()
        d = Desktop()
        old = d.capture()
        x = target.winfo_rootx() + target.winfo_width() // 2
        y = target.winfo_rooty() + target.winfo_height() // 2
        d.commit(
            old,
            {
                "op": "click",
                "x": round(x * old.width / d.original[0]),
                "y": round(y * old.height / d.original[1]),
            },
        )
        time.sleep(0.1)
        self.root.update()
        self.assertEqual(calls, [1])
