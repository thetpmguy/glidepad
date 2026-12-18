"""Floating command field. Only the text entry requests keyboard focus."""

import math
import sys
import tkinter as tk
from contextlib import closing
from tkinter.font import Font

from PIL import Image, ImageDraw

from .core import png
from .mac_target import Target

INK = "#15171b"
BLUE = "#1373ef"
PAPER = "#f3f5f8"
EDGE = "#c5cbd4"
KEY = "#fefbfe"


def floating(window):
    window.withdraw()
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    window.configure(background=KEY)
    if sys.platform == "win32":
        window.attributes("-transparentcolor", KEY)
    elif sys.platform == "darwin":
        window.attributes("-transparent", True)
        window.configure(bg="systemTransparent")


def shape(window, width, height, radius):
    """Round X11 input and painting boundaries, even without compositing."""
    if not sys.platform.startswith("linux"):
        return
    try:
        from Xlib.display import Display
        from Xlib.ext.shape import SK, SO

        with closing(Display()) as display:
            if not display.has_extension("SHAPE"):
                return
            rects = []
            for row in range(height):
                dy = max(0, radius - min(row, height - 1 - row) - 0.5)
                x = round(radius - math.sqrt(radius**2 - dy**2))
                rects.append((x, row, width - x * 2, 1))
            child = display.create_resource_object("window", window.winfo_id())
            child.query_tree().parent.shape_rectangles(
                SO.Set, SK.Bounding, 0, 0, 0, rects
            )
            display.sync()
    except Exception:
        # Rounded corners are optional on remote X servers.
        return


def artwork(width, height, focused, voice, busy):
    # Draw at 3x for subpixel strokes on 1x screens.
    unit = 3
    w, h = width * unit, height * unit
    pic = Image.new("RGBA", (w, h))
    pen = ImageDraw.Draw(pic)
    pen.rounded_rectangle(
        (0, 0, w - 1, h - 1),
        h // 2,
        PAPER,
        outline=BLUE if focused else EDGE,
        width=6 if focused else 3,
    )
    pen.rounded_rectangle((6, 6, w - 7, h - 7), h // 2 - 6, outline="white", width=3)
    x, y = w - (54 if busy else 22) * unit, h // 2
    if voice:
        for dx, size in ((-21, 9), (-7, 21), (7, 15), (21, 8)):
            pen.rounded_rectangle((x + dx - 4, y - size, x + dx + 4, y + size), 4, BLUE)
    else:
        pen.rounded_rectangle((x - 10, y - 24, x + 10, y + 6), 10, outline=INK, width=5)
        pen.arc((x - 19, y - 24, x + 19, y + 15), 14, 166, fill=INK, width=5)
        pen.line((x, y + 14, x, y + 23), INK, 5)
    if busy:
        x = w - 60
        pen.ellipse((x - 39, y - 39, x + 39, y + 39), INK)
        pen.rounded_rectangle((x - 14, y - 14, x + 14, y + 14), 4, "white")
    return pic.resize((width, height), Image.Resampling.LANCZOS)


class Bar:
    def __init__(self, root, session):
        self.root, self.session = root, session
        root.title("Glidepad")
        floating(root)
        self.width = 264
        self.height = 42
        self.screen = root.winfo_screenwidth()
        self.position = 1
        self._art = None
        self.hidden = self.focused = self.busy = self.voice = False
        self.drag = None
        self.hover = False
        self.prompt = ""
        self.value = tk.StringVar(root)
        self.font = Font(root, family="Helvetica", size=-15)
        self.canvas = tk.Canvas(
            root, borderwidth=0, highlightthickness=0, bg=root["bg"]
        )
        self.canvas.pack(fill="both", expand=True)
        self.entry = tk.Entry(
            root,
            relief="flat",
            highlightthickness=0,
            borderwidth=0,
            font=self.font,
            bg=PAPER,
            fg=INK,
            insertbackground=BLUE,
            insertwidth=2,
            textvariable=self.value,
        )
        self.value.trace_add("write", self._edit)
        self.entry.bind("<Return>", self.submit)
        self.entry.bind("<FocusIn>", lambda e: self._focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._focus(False))
        self.entry.bind("<Escape>", self._escape)
        for chord, fn in [
            ("d", session.voice),
            ("comma", session.settings),
            ("q", session.close),
        ]:
            key = "Command" if sys.platform == "darwin" else "Control"
            root.bind(f"<{key}-{chord}>", lambda e, fn=fn: self._key(fn))
        self.canvas.bind("<ButtonPress-1>", self._down)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._up)
        self.canvas.bind("<Button-3>", lambda e: session.menu(e.x_root, e.y_root))
        self.canvas.bind("<Motion>", self._cursor)
        root.bind("<Enter>", lambda e: self._hover(True))
        root.bind("<Leave>", lambda e: self._hover(False))
        root.protocol("WM_DELETE_WINDOW", session.close)
        self.card = tk.Toplevel(root)
        floating(self.card)
        self.card.configure(bg=EDGE)
        self.body = tk.Frame(self.card, bg="white", padx=12, pady=9)
        self.body.pack(padx=1, pady=1, fill="both")
        self.message_text = tk.Label(
            self.body,
            fg=INK,
            bg="white",
            justify="left",
            font=("Helvetica", -14),
            wraplength=min(385, self.screen - 66),
        )
        self.message_text.pack(anchor="w")
        self.actions = tk.Frame(self.body, bg="white")
        self.actions.pack(fill="x")
        self.render()

    def _key(self, fn):
        fn()
        return "break"

    def _escape(self, event):
        if self.value.get():
            self.value.set("")
        else:
            self.session.release_focus()
        return "break"

    def _focus(self, focused):
        self.focused = focused
        self.render()

    def _edit(self, *_):
        if self.focused and self.value.get():
            self.session.editing()
        self.render()

    def submit(self, event=None):
        text = self.value.get().strip()
        if text:
            self.value.set("")
            self.session.submit(text)
        return "break"

    def _hover(self, on):
        if self.hover != on:
            self.hover = on
            self.render()

    def _region(self, x):
        if self.busy and x >= self.width - 37:
            return "stop"
        if x >= self.width - (72 if self.busy else 40):
            return "mic"
        if x < 25 and self.hover:
            return "minimize"
        if x < 48 and self.hover:
            return "settings"
        return "type"

    def _cursor(self, e):
        self.canvas.config(cursor="xterm" if self._region(e.x) == "type" else "hand2")

    def _down(self, e):
        self.drag = (e.x_root, self.root.winfo_x(), self._region(e.x))

    def _motion(self, e):
        if self.drag and abs(e.x_root - self.drag[0]) > 6:
            x, origin, _ = self.drag
            self.drag = x, origin, "drag"
            self.place(min(max(0, origin + e.x_root - x), self.screen - self.width))

    def _up(self, e):
        if not self.drag:
            return
        _, _, region = self.drag
        self.drag = None
        if region == "drag":
            self.position = min(
                2,
                max(
                    0, round(2 * self.root.winfo_x() / max(self.screen - self.width, 1))
                ),
            )
            self.place()
        elif region == "minimize":
            self.session.minimize()
        elif region == "settings":
            self.session.menu(e.x_root, e.y_root)
        elif region == "mic":
            self.session.voice()
        elif region == "stop":
            self.session.stop()
        else:
            self.activate()

    def activate(self):
        self.session.remember()
        self.show()
        self.entry.place(x=18, y=10, height=22, width=self.width - 90)
        try:
            Target.focus_panel(self.entry)
        except ValueError as exc:
            self.message(str(exc))
            return
        self.entry.icursor("end")

    def place(self, x=None):
        if x is None:
            x = [12, (self.screen - self.width) // 2, self.screen - self.width - 12][
                self.position
            ]
        self.root.geometry(f"{self.width}x{self.height}+{x}+10")
        card_x = max(
            4,
            min(
                self.screen - self.card.winfo_reqwidth() - 4,
                x + (self.width - self.card.winfo_reqwidth()) // 2,
            ),
        )
        self.card.geometry(f"+{card_x}+{self.height + 18}")

    def render(self, *, prompt=None, busy=None, voice=None):
        if prompt is not None:
            self.prompt = prompt
        if busy is not None:
            self.busy = busy
        if voice is not None:
            self.voice = voice
        text = (
            self.value.get()
            or self.prompt
            or ("Listening..." if self.voice else "Control computer")
        )
        left = 53 if self.hover else 18
        right = 76 if self.busy else 43
        self.width = max(
            264, min(self.screen - 30, 700, self.font.measure(text) + left + right + 18)
        )
        key = self.width, self.height, self.focused, self.voice, self.busy
        self.canvas.delete("all")
        if key != self._art:
            self._art = key
            self.photo = tk.PhotoImage(
                master=self.root, data=png(artwork(*key)), format="png"
            )
            self.place()
            self.root.update_idletasks()
            shape(self.root, self.width, self.height, self.height // 2)
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        if self.hover:
            self.canvas.create_line(12, 17, 20, 25, fill="#51545b", width=2)
            self.canvas.create_line(20, 17, 12, 25, fill="#51545b", width=2)
            for x in (31, 36, 41):
                self.canvas.create_oval(
                    x - 1, 20, x + 2, 23, fill="#51545b", outline=""
                )
        if self.focused and self.value.get():
            self.entry.place(x=left, y=10, width=self.width - left - right, height=22)
        else:
            # Keep the caret in a narrow live entry instead of inserting placeholder text.
            if self.focused:
                self.entry.place(x=left - 2, y=10, width=3, height=22)
            else:
                self.entry.place_forget()
            budget = self.width - left - right - 5
            if self.font.measure(text) > budget:
                start, end = 0, len(text)
                while start < end:
                    mid = (start + end + 1) // 2
                    if self.font.measure(text[:mid] + "...") <= budget:
                        start = mid
                    else:
                        end = mid - 1
                text = text[:start] + "..."
            self.canvas.create_text(
                left,
                21,
                anchor="w",
                text=text,
                font=self.font,
                fill=INK if self.value.get() else "#343940",
            )
        self.place()

    def message(self, text="", buttons=()):
        for child in self.actions.winfo_children():
            child.destroy()
        # Core X11 fonts can lack typographic quotes in minimal installations.
        if sys.platform.startswith("linux"):
            text = text.translate(
                str.maketrans({"“": '"', "”": '"', "…": "...", "–": "-", "’": "'"})
            )
        self.message_text.config(text=text)
        for i, (label, fn) in enumerate(buttons):
            color = BLUE if i == 0 else "#e9edf3"
            tk.Button(
                self.actions,
                text=label,
                command=fn,
                bg=color,
                fg="white" if i == 0 and sys.platform != "darwin" else INK,
                font=("Helvetica", -13, "bold"),
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=12,
                pady=5,
                takefocus=False,
            ).pack(side="left", padx=(0, 5), pady=(8, 0))
        if text and not self.hidden:
            self.card.update_idletasks()
            self.place()
            self.card.deiconify()
            self.card.lift()
            shape(
                self.card, self.card.winfo_reqwidth(), self.card.winfo_reqheight(), 12
            )
        else:
            self.card.withdraw()

    def hide(self):
        self.hidden = True
        self.card.withdraw()
        self.root.withdraw()

    def show(self):
        self.hidden = False
        self.root.deiconify()
        self.root.lift()
        if self.message_text["text"]:
            self.card.deiconify()
            self.card.lift()
