"""Remember the app that had focus when a Live voice request started."""

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    pid: int
    handle: int
    started: int


@dataclass(frozen=True)
class _WindowTarget:
    """Restore the original window only from a Glidepad panel.

    Never raise a window over a different app. Activation is asynchronous,
    so capture and input must separately check is_current().
    """

    window: Window
    foreground: Callable[[], Window | None]
    activate: Callable[[Window], bool]

    def is_current(self) -> bool:
        return self.foreground() == self.window

    def restore(self) -> bool:
        current = self.foreground()
        if current == self.window:
            return True
        return (
            current is not None
            and current.pid == os.getpid()
            and self.activate(self.window)
        )


def _frontmost():
    try:
        from AppKit import NSWorkspace

        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is not None and not app.isTerminated():
            pid = app.processIdentifier()
            if pid > 0:
                return app, pid
    except Exception as exc:
        raise ValueError("Could not check the active macOS app. Try again.") from exc
    raise ValueError("Focus the app you want to use and try again.")


class Target:
    def __init__(self, app):
        # Keep NSRunningApplication itself. A PID can be reused after an exit.
        self._app = app

    @staticmethod
    def focus_panel(widget):
        """Give an explicitly selected field keyboard focus, including on X11."""
        if sys.platform.startswith("linux"):
            from .linux_target import focus_panel

            focus_panel(widget.winfo_toplevel().winfo_id())
        widget.focus_force()

    @classmethod
    def remember(cls) -> "Target | _WindowTarget | None":
        if sys.platform == "darwin":
            app, pid = _frontmost()
            return None if pid == os.getpid() else cls(app)
        if sys.platform.startswith("linux"):
            from .linux_target import activate, foreground
        elif sys.platform == "win32":
            from .windows_target import activate, foreground
        else:
            return None
        window = foreground()
        if window is None:
            raise ValueError("Focus the app you want to use and try again.")
        return (
            None
            if window.pid == os.getpid()
            else _WindowTarget(window, foreground, activate)
        )

    def is_current(self) -> bool:
        return self._check(restore=False)

    def restore(self) -> bool:
        """Request focus only from Glidepad. Recheck is_current before input."""
        return self._check(restore=True)

    def _check(self, *, restore):
        try:
            if self._app.isTerminated():
                return False
            current, pid = _frontmost()
            if self._app.isEqual_(current):
                return True
            if not restore or pid != os.getpid():
                return False
            # Never force activation over a different foreground application.
            if self._app.activateWithOptions_(0):
                return True
        except Exception as exc:
            raise ValueError(
                "Could not verify or restore the original macOS app."
            ) from exc
        raise ValueError(
            "macOS declined to focus the original app. Focus it and try again."
        )
