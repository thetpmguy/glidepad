"""Single-screen annotations. These windows never move the system pointer."""

import re
import tkinter as tk
from contextlib import closing

from PIL import Image, ImageDraw

from .core import POINTER_OPS, png

PAPER = "#fafbfc"
INK = "#141518"


def _bounds(action, size, screen):
    """Scale both endpoints together so adjacent regions retain a shared edge."""
    w, h = screen
    sw, sh = size
    x, y = action["x"], action["y"]
    left = min(w - 1, round(x * w / sw))
    top = min(h - 1, round(y * h / sh))
    right = round((x + action.get("width", 0)) * w / sw)
    bottom = round((y + action.get("height", 0)) * h / sh)
    return left, top, max(left + 1, right), max(top + 1, bottom)


def _clip_x11(window, mask, pointer):
    """Clip to the artwork and let clicks pass through the visual pointer."""
    try:
        from Xlib import X, error
        from Xlib.display import Display
        from Xlib.ext import shape
    except ImportError:
        return

    try:
        with closing(Display(window.winfo_screen())) as display:
            if not display.has_extension("SHAPE"):
                return
            # Tk wraps each toplevel in a native parent, even in override mode.
            handle = display.create_resource_object("window", window.winfo_id())
            wrapper = handle.query_tree().parent
            rows = []
            data = mask.tobytes()
            for y in range(mask.height):
                offset = y * mask.width
                for run in re.finditer(rb"\xff+", data[offset : offset + mask.width]):
                    rows.append((run.start(), y, len(run[0]), 1))
            wrapper.shape_rectangles(
                shape.SO.Set, shape.SK.Bounding, X.Unsorted, 0, 0, rows
            )
            if pointer:
                wrapper.shape_rectangles(
                    shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0, []
                )
            display.sync()
    except (
        OSError,
        AttributeError,
        error.DisplayError,
        error.XError,
        error.ConnectionClosedError,
    ):
        # A server without shape support can still show the image on a tile.
        pass


def _paint(canvas, image, pointer=False):
    window = canvas.master
    backend = window.tk.call("tk", "windowingsystem")
    if backend == "win32":
        window.attributes("-transparentcolor", "#ff00fe")
        canvas.configure(bg="#ff00fe")
    elif backend == "aqua":
        window.attributes("-transparent", True)
        window.configure(bg="systemTransparent")
        canvas.configure(bg="systemTransparent")
    mask = image.getchannel("A").point(lambda a: 255 if a >= 110 else 0)
    image.putalpha(mask)
    canvas.photo = tk.PhotoImage(master=canvas, data=png(image), format="png")
    canvas.tag_lower(canvas.create_image(0, 0, image=canvas.photo, anchor="nw"))
    canvas.pack(fill="both", expand=True)
    if backend == "x11":
        window.update_idletasks()
        _clip_x11(window, mask, pointer)


class Guidance:
    def __init__(self, root):
        self.root = root
        self._windows = []
        self._animation = None
        self._action = None

    @property
    def visible(self):
        return bool(self._windows)

    def _stop_animation(self):
        if self._animation is not None:
            self.root.after_cancel(self._animation)
            self._animation = None

    def clear(self):
        self._stop_animation()
        for widget in self._windows:
            widget.destroy()
        self._windows.clear()
        self._action = None

    def recolor(self, foreground=None, background=None):
        """Only change the displayed annotation. Ignore invalid color requests."""
        if not self.visible:
            return False
        for color in (foreground, background):
            if color is not None and not (
                isinstance(color, str) and re.fullmatch("#[0-9a-fA-F]{6}", color)
            ):
                return False
        self._render(
            self._action, self._size, foreground or self._fg, background or self._bg
        )
        return True

    def _window(self, color):
        # Let Tk map at idle once positioned. An explicit deiconify can raise
        # and activate the window on Windows.
        window = tk.Toplevel(self.root, bg=color, takefocus=False)
        self._windows.append(window)
        window.overrideredirect(True)
        window.focusmodel("active")
        window.attributes("-topmost", True)
        return window

    def show(self, action, size):
        """Display one validated guide. Clear it before capturing or acting."""
        self._render(dict(action), size, INK, PAPER)

    def _render(self, action, size, fg, bg):
        self.clear()
        self._action, self._size = action, size
        self._fg, self._bg = fg, bg
        screen = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y, right, bottom = bounds = _bounds(action, size, screen)
        op = action["op"]
        if op == "highlight":
            # Only the four edges are windows. Leave the control itself usable.
            sw, sh = screen
            left, top = max(x - 4, 0), max(y - 4, 0)
            end, base = min(right + 4, sw), min(bottom + 4, sh)
            for px in (left, end - 3):
                self._edge(px, top, 3, base - top)
            for py in (top, base - 3):
                self._edge(left, py, end - left, 3)
        elif op == "point" or op in POINTER_OPS:
            self._pointer(x, y, screen, op == "point")
        if action.get("text"):
            self._label(action, bounds, screen)

    def _edge(self, x, y, width, height):
        edge = self._window("#6952f2" if self._bg == PAPER else self._bg)
        edge.geometry(f"{width}x{height}+{x}+{y}")

    def _pointer(self, x, y, screen, arrow):
        # Mirror toward the middle of the display so the tip remains on target
        # even in a corner. Leave the target pixel uncovered throughout.
        west, north = x > screen[0] // 2, y > screen[1] // 2
        side = 38 if arrow else 18
        image = Image.new("RGBA", (side * 3, side * 3))
        pen = ImageDraw.Draw(image)
        if arrow:
            for color, weight in (("#52555a", 15), (self._bg, 10)):
                pen.line([(9, 9), (105, 105)], fill=color, width=weight)
                pen.line([(10, 48), (9, 9), (48, 10)], fill=color, width=weight)
        else:
            pen.ellipse((1, 1, 52, 52), fill=self._bg, outline="#777b80", width=3)
            pen.ellipse((16, 16, 37, 37), fill=self._fg)
        image = image.resize((side, side), Image.Resampling.LANCZOS)
        if west:
            image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if north:
            image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        window = self._window(self._bg)
        cursor = tk.Canvas(window, bg=self._bg, highlightthickness=0)
        # A host closing its root directly still needs to release the timer.
        cursor.bind("<Destroy>", lambda _: self._stop_animation())

        def approach(frame):
            d = 3 + round(22 * (1 - frame / 9) ** 3)
            left = x - d - side if west else x + d
            top = y - d - side if north else y + d
            window.geometry(f"{side}x{side}+{left}+{top}")
            self._animation = (
                self.root.after(16, approach, frame + 1) if frame < 9 else None
            )

        approach(0)
        _paint(cursor, image, pointer=True)

    def _label(self, action, bounds, screen):
        x, y, right, bottom = bounds
        sw, sh = screen
        window = self._window(self._bg)
        card = tk.Canvas(window, highlightthickness=0, bg=self._bg)
        text = card.create_text(
            16,
            11,
            text=action["text"],
            anchor="nw",
            width=min(380, sw - 44),
            font=("Arial", 12),
            fill=self._fg,
        )
        _, _, end, base = card.bbox(text)
        width, height = end + 15, base + 11
        image = Image.new("RGBA", (width, height))
        ImageDraw.Draw(image).rounded_rectangle(
            (0, 0, width - 1, height - 1), 15, fill=self._bg, outline="#b5b7bc"
        )
        card.create_oval(3, 3, 23, 23, fill=INK, outline=PAPER, tags="close")
        card.create_text(13, 13, text="×", font=("Arial", 13), fill=PAPER, tags="close")
        card.itemconfigure("close", state="hidden")
        card.bind("<Enter>", lambda _: card.itemconfigure("close", state="normal"))
        card.bind("<Leave>", lambda _: card.itemconfigure("close", state="hidden"))
        card.tag_bind("close", "<ButtonRelease-1>", lambda _: self.clear())

        point = action["op"] == "point"
        gap = 48 if point else 10
        left = (x + right - width) // 2
        top = bottom + gap if sh - bottom >= y else y - gap - height
        # Place point labels beside the arrow, and fit tall regions at the side.
        room_at_side = max(sw - right, x) >= width + gap
        if room_at_side and (point or top < 0 or top + height > sh):
            left = right + gap if sw - right >= x else x - gap - width
            top = (y + bottom - height) // 2
            if point:
                top += 32 if y <= sh // 2 else -32
        left = max(0, min(left, sw - width))
        top = max(0, min(top, sh - height))
        window.geometry(f"{width}x{height}+{left}+{top}")
        _paint(card, image)
