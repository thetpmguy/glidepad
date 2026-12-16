"""Read-only accessibility checks for hands-free commands in Apple TextEdit."""

import sys
from dataclasses import dataclass

from .mac_target import _frontmost

_EXECUTABLE = "/System/Applications/TextEdit.app/Contents/MacOS/TextEdit"
_MENUS = {"file", "edit", "view", "help", "window", "format", "search"}
_MOVES = {"up", "down", "left", "right", "home", "end"}


def _read(element, attribute):
    import HIServices as ax

    error, value = ax.AXUIElementCopyAttributeValue(element, attribute, None)
    if error or value is None:
        raise ValueError("Accessibility information unavailable")
    return value


def _pair(value, kind):
    import HIServices as ax

    ok, pair = ax.AXValueGetValue(value, kind, None)
    if not ok:
        raise ValueError("Invalid accessibility value")
    return pair


def current_editor():
    """Pin the system app and document window, including unsaved documents."""
    if sys.platform != "darwin":
        return None
    try:
        import HIServices as ax

        app, pid = _frontmost()
        if (
            app.bundleIdentifier() != "com.apple.TextEdit"
            or app.executableURL().path() != _EXECUTABLE
        ):
            return None
        ui = ax.AXUIElementCreateApplication(pid)
        window = _read(ui, "AXFocusedWindow")
        if (
            _read(window, "AXSubrole") != "AXStandardWindow"
            or _read(window, "AXModal")
            or _read(window, "AXRole") != "AXWindow"
            or not _read(window, "AXMain")
        ):
            return None
        return _Editor(app, window, ui)
    except Exception:
        # Permissions, OS versions and apps closing mid-query can all deny AX.
        return None


@dataclass(eq=False)
class _Document:
    app: object
    window: object

    def __eq__(self, other):
        # AX can return a fresh proxy for the same native window on every read.
        from CoreFoundation import CFEqual

        return (
            isinstance(other, _Document)
            and self.app.isEqual_(other.app)
            and CFEqual(self.window, other.window)
        )


class _Editor:
    def __init__(self, app, window, ui):
        self.token = _Document(app, window)
        self.ui = ui

    def _menus(self):
        import Quartz as cg

        current = current_editor()
        if not current or self.token != current.token:
            raise ValueError("TextEdit document changed")
        flags = cg.CGEventSourceFlagsState(cg.kCGEventSourceStateCombinedSessionState)
        if flags & (
            cg.kCGEventFlagMaskCommand
            | cg.kCGEventFlagMaskControl
            | cg.kCGEventFlagMaskAlternate
            | cg.kCGEventFlagMaskShift
            | cg.kCGEventFlagMaskSecondaryFn
        ):
            raise ValueError("Modifier key held")
        return _read(_read(self.ui, "AXMenuBar"), "AXChildren")

    def allows(self, action):
        try:
            import HIServices as ax
            from CoreFoundation import CFEqual

            op = action["op"]
            if op == "menu":
                return self.menu_point(action["name"]) is not None
            items = self._menus()
            if not items:
                return False
            if any(_read(item, "AXSelected") for item in items):
                return op == "key" and action["key"] == "escape"
            field = _read(self.ui, "AXFocusedUIElement")
            if (
                _read(field, "AXRole") != "AXTextArea"
                or not _read(field, "AXFocused")
                or not CFEqual(_read(field, "AXWindow"), self.token.window)
            ):
                return False
            if op == "type":
                # Inspect only selection geometry, never the document text.
                error, editable = ax.AXUIElementIsAttributeSettable(
                    field, "AXSelectedText", None
                )
                ranges = _read(field, "AXSelectedTextRanges")
                if error or not editable or len(ranges) != 1:
                    return False
                start, length = _pair(ranges[0], ax.kAXValueCFRangeType)
                return start >= 0 and length == 0
            return op == "scroll" or (op == "key" and action["key"] in _MOVES)
        except Exception:
            return False

    def menu_point(self, name):
        """Only visible, hit-tested main menu titles in Quartz coordinates."""
        try:
            import HIServices as ax
            from CoreFoundation import CFEqual

            title = name.casefold()
            if title not in _MENUS:
                return None
            (item,) = [
                entry
                for entry in self._menus()
                if _read(entry, "AXTitle").casefold() == title
            ]
            if _read(item, "AXRole") != "AXMenuBarItem" or not _read(item, "AXEnabled"):
                return None
            x, y = _pair(_read(item, "AXPosition"), ax.kAXValueCGPointType)
            width, height = _pair(_read(item, "AXSize"), ax.kAXValueCGSizeType)
            if min(x, y) < 0 or min(width, height) <= 0:
                return None
            point = round(x + width / 2), round(y + height / 2)
            error, hit = ax.AXUIElementCopyElementAtPosition(
                ax.AXUIElementCreateSystemWide(), *point, None
            )
            if not error and hit is not None and CFEqual(hit, item):
                return point
        except Exception:
            return None
