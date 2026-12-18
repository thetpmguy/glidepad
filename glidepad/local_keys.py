"""Translate a single editing or navigation request into a proposal for review."""

import re
import sys

from .core import HOTKEYS, KEYS, validate

_MAC = sys.platform == "darwin"
_MOD = "cmd" if _MAC else "ctrl"
# Only intent names use platform defaults. An explicit Control key is always
# Control, even on a Mac.
_COMMANDS = {
    "select all": (_MOD, "a"),
    "select all text": (_MOD, "a"),
    "copy": (_MOD, "c"),
    "cut": (_MOD, "x"),
    "paste": (_MOD, "v"),
    "undo": (_MOD, "z"),
    "redo": (_MOD, "shift", "z"),
    "find": (_MOD, "f"),
    "find on page": (_MOD, "f"),
    "focus the address bar": (_MOD, "l"),
    "new tab": (_MOD, "t"),
    "open new tab": (_MOD, "t"),
    "open a new tab": (_MOD, "t"),
    "next tab": ("ctrl", "tab"),
    "previous tab": ("ctrl", "shift", "tab"),
    "go back": ("cmd", "[") if _MAC else ("alt", "left"),
    "go forward": ("cmd", "]") if _MAC else ("alt", "right"),
    "bold": (_MOD, "b"),
    "italicize": (_MOD, "i"),
    "underline": (_MOD, "u"),
}
_ALIASES = {
    "control": "ctrl",
    "command": "cmd",
    "option": "alt",
    "return": "enter",
    "esc": "escape",
    "spacebar": "space",
}


def parse(text):
    """Return a validated key or hotkey, never an instruction to execute it."""
    if not text.isprintable():
        return None
    text = " ".join(text.casefold().split()).rstrip(".!?…")
    text = re.sub(r"^please,? |,? please$", "", text)
    text = re.sub(
        r"^(copy|cut|paste|undo|redo|bold|italicize|underline) (?:that|it)$",
        r"\1",
        text,
    )
    keys = _COMMANDS.get(text)
    if keys is None:
        # A single word like "left" may be an answer to a question. Require
        # an explicit keypress verb for single keys.
        press = re.fullmatch(r"(?:press|hit|tap) (?:the )?(.+?)(?: keys?)?", text)
        chord = press[1] if press else text
        chord = re.sub(r"\b(?:arrow )?(left|right|up|down)(?: arrow)?$", r"\1", chord)
        chord = chord.replace("space bar", "spacebar").replace(
            "back space", "backspace"
        )
        parts = re.split(r" ?[+-] ?| plus | ", chord)
        keys = tuple(_ALIASES.get(token, token) for token in parts)
        if press and len(keys) == 1 and keys[0] in KEYS:
            return validate({"op": "key", "key": keys[0]}, (), interactive=True)
    if keys in HOTKEYS:
        return validate({"op": "hotkey", "keys": list(keys)}, (), interactive=True)
    return None
