"""Find one named control locally. This module never sends desktop input."""

import csv
import io
import re
import subprocess
from collections import deque

from .core import png
from .hands_free import MENU
from .labels import ask

_COMMANDS = {
    "point": (
        r"where(?: is|['’]s| (?:do|can) I (?:find|turn on|turn off|change|enable|disable))"
        r"|point (?:to|at|out)|show me(?: where(?: to (?:find|change|turn on|turn off))?)?|locate"
    ),
    "highlight": r"highlight|circle|outline|draw a (?:circle|box) around",
    "click": r"(?:left[- ]|single[- ])?click(?: on)?",
    "double_click": r"double[- ]click(?: on)?",
    "right_click": r"right[- ]click(?: on)?",
}


def parse(text):
    """Return a single (operation, visible label) request or None."""
    if not text.isprintable():
        return None
    text = " ".join(text.split()).rstrip("?.!…")
    text = re.sub(
        r"^(?:(?:can|could|would) you )?(?:please,? )?", "", text, flags=re.IGNORECASE
    )
    text = re.sub(r",? please$", "", text, flags=re.IGNORECASE)
    for op, pattern in _COMMANDS.items():
        match = re.fullmatch(rf"({pattern}) (.+)", text, re.IGNORECASE)
        if not match:
            continue
        prefix, label = match.groups()
        if prefix.casefold() == "show me where":
            label = re.sub(" is$", "", label, flags=re.IGNORECASE)
        label = re.sub("^the ", "", label, flags=re.IGNORECASE)
        label = re.sub(" (?:button|menu|link|switch)$", "", label, flags=re.IGNORECASE)
        if label.startswith(('"', "“", "'")) and label.endswith(('"', "”", "'")):
            label = label[1:-1].strip()
        elif re.search(
            r"^(?:on|the|how|to|where|I can)(?: |$)|\bthen\b|\band (?:click|type|press|open)\b",
            label,
            re.IGNORECASE,
        ):
            return None
        if 0 < len(label) <= 120:
            return op, label
    return None


def _rows(image):
    # Sparse text mode keeps separate controls apart. Enlarge small UI fonts
    # before recognition, then map the edges back to capture pixels.
    large = image.resize((image.width * 2, image.height * 2))
    output = subprocess.run(
        ["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
        input=png(large),
        capture_output=True,
        check=True,
        timeout=15,
    )
    rows = csv.DictReader(
        io.StringIO(output.stdout.decode()), delimiter="\t", quoting=csv.QUOTE_NONE
    )
    for row in rows:
        if row["level"] != "5":
            continue
        line = tuple(row[k] for k in ("page_num", "block_num", "par_num", "line_num"))
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        if not (0 <= x < x + w <= large.width and 0 <= y < y + h <= large.height):
            raise ValueError("Invalid OCR bounds")
        box = (x // 2, y // 2, (x + w + 1) // 2, (y + h + 1) // 2)
        confidence = float(row["conf"])
        if not 0 <= confidence <= 100:
            raise ValueError("Invalid OCR confidence")
        yield line, row["text"], box, confidence


def _matches(image, label):
    def normalize(word):
        return word.casefold().rstrip(".…:")

    target = [normalize(word) for word in label.split()]
    if not all(target):
        return
    window = deque(maxlen=len(target))
    previous = None
    for line, text, box, confidence in _rows(image):
        x, y, _, bottom = box
        if window:
            _, (_, top, right, base), _ = window[-1]
            # A single OCR line can span whole columns or adjacent buttons.
            gap = x - right
            if (
                line != previous
                or min(bottom, base) <= max(y, top)
                or not -2 <= gap <= max(bottom - y, base - top)
            ):
                window.clear()
        previous = line
        window.append((normalize(text), box, confidence))
        if [w for w, _, _ in window] == target:
            left, top, right, base = zip(*(b for _, b, _ in window))
            yield (
                (min(left), min(top), max(right), max(base)),
                min(c for _, _, c in window),
            )


def _menu_box(editor, label, original, size):
    if editor is None or not MENU.fullmatch("open " + label.casefold()):
        return None
    point = editor.menu_point(label)
    if point is None:
        return None
    if not all(
        type(p) is int and 0 <= p < n for p, n in zip(point, original, strict=True)
    ):
        raise ValueError("Invalid menu location")
    x, y = (round(p * s / n) for p, s, n in zip(point, size, original, strict=True))
    if not (0 <= x < size[0] and 0 <= y < size[1]):
        raise ValueError("Menu outside the captured screen")
    # Native menu APIs report the center only. A small outline is enough.
    return x - 20, y - 10, x + 20, y + 10


def resolve(query, image, original, editor=None):
    """Produce a guidance annotation, a click for review, or a clarification."""
    if not query:
        return ask("Name one visible control.")
    op, label = query
    if (
        op not in _COMMANDS
        or not label.strip()
        or not label.isprintable()
        or len(label) > 120
    ):
        return ask("Name one visible control.")
    try:
        box = _menu_box(editor, label, original, image.size)
    except (ValueError, OSError, TypeError, AttributeError):
        return ask("I couldn't verify this menu. Focus the app and try again.")
    if box is None:
        try:
            matches = _matches(image, label)
            match = next(matches, None)
            if match is None:
                return ask(f"I couldn't find “{label}”. Try the exact words on screen.")
            if next(matches, None):
                return ask(f"More than one “{label}” is visible. Try a longer label.")
            box, confidence = match
            if confidence < 45:
                return ask("I couldn't read that label clearly. Try zooming in.")
        except FileNotFoundError:
            return ask("Install Tesseract to find labels on screen without a model.")
        except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
            return ask("I couldn't read this screen. Check the Tesseract installation.")
    left, top, right, bottom = box
    if op == "highlight":
        x, y = max(0, left - 5), max(0, top - 4)
        return {
            "op": op,
            "text": label,
            "x": x,
            "y": y,
            "width": min(image.width, right + 5) - x,
            "height": min(image.height, bottom + 4) - y,
        }
    result = {"op": op, "x": (left + right) // 2, "y": (top + bottom) // 2}
    if op == "point":
        result["text"] = label
    return result
