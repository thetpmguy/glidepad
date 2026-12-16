"""A small, local vocabulary. Model output never enters this path."""

import re
import sys


def current_editor():
    """Return a platform-verified document, or no automatic editor access."""
    try:
        if sys.platform == "darwin":
            from .mac_editor import current_editor as detect
        elif sys.platform == "win32":
            from .windows_editor import current_editor as detect
        elif sys.platform.startswith("linux"):
            from .linux_editor import current_editor as detect
        else:
            return None
        return detect()
    except Exception:
        # Accessibility may be unavailable, disabled or revoked at runtime.
        return None


MENU = re.compile(
    r"(?:click(?: on)?|open|show) (?:the )?"
    r"(file|edit|view|search|format|window|help)(?: menu)?"
)
MOVE = re.compile(
    r"(?:press|go|move)(?: the cursor)? (?:the )?"
    r"(left|right|up|down|home|end)(?: arrow)?(?: key)?"
)
# Never reinterpret a second instruction as permission to act. This filter is
# extra friction for sensitive dictation, not a detector for all private data.
REVIEW_TEXT = re.compile(
    r"\b(?:password|passcode|secret|token|key|pin|credit card|card number|"
    r"account number|social security|send|submit|delete|remove|transfer|"
    r"publish|buy|pay|run|execute|press|click|open|save|and then|enter)\b"
    r"|[0-9@:/\\]|https?|www\.",
    re.IGNORECASE,
)


def request(text):
    """Parse one explicit spoken instruction, never a model plan."""
    if not text.isprintable():
        return None
    text = " ".join(text.split()).rstrip(".!?…")
    text = re.sub(r"^please,? ", "", text, flags=re.IGNORECASE)
    command = text.casefold().removesuffix(" please").rstrip(",")
    if m := MENU.fullmatch(command):
        return {"op": "menu", "name": m[1].title()}
    if command in ("close menu", "close the menu", "dismiss menu", "press escape"):
        return {"op": "key", "key": "escape"}
    if m := MOVE.fullmatch(command):
        return {"op": "key", "key": m[1]}
    # Only a literal single line. Whisper often adds a final full stop.
    if m := re.fullmatch(r"(?:type|write|insert) (.{1,300})", text, re.IGNORECASE):
        return {"op": "type", "text": m[1]}
    if m := re.fullmatch(
        r"press (?:the )?(tab|enter|return|backspace)(?: key)?", command
    ):
        return {"op": "key", "key": "enter" if m[1] == "return" else m[1]}


def eligible(action):
    if action["op"] == "type":
        text = action["text"]
        return (
            0 < len(text) <= 120 and text.isprintable() and not REVIEW_TEXT.search(text)
        )
    if action["op"] == "key":
        return action["key"] in ("up", "down", "left", "right", "home", "end", "escape")
    return action["op"] == "menu" and bool(
        MENU.fullmatch("open " + action["name"].casefold())
    )


def resolve(editor, action, original, size):
    """Map an allowlisted menu title to the verified app's native menu bar."""
    if not editor or not eligible(action) or not editor.allows(action):
        return None
    if action["op"] == "menu":
        point = editor.menu_point(action["name"])
    elif action.get("key") == "escape" and hasattr(editor, "dismiss_point"):
        # XTEST's Escape can look identical to the user's emergency stop.
        # Dismiss a verified open menu via its title without suppressing Esc.
        point = editor.dismiss_point()
    else:
        return action
    if not point or not all(0 <= x < n for x, n in zip(point, original)):
        return None
    x, y = (round(p * n / d) for p, n, d in zip(point, size, original))
    if 0 <= x < size[0] and 0 <= y < size[1]:
        return {"op": "click", "x": x, "y": y}


def editor_name():
    if sys.platform == "darwin":
        return "TextEdit"
    if sys.platform == "win32":
        return "classic Notepad"
    return "Mousepad"
