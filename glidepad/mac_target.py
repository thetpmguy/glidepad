"""Remember the app that had focus when a Live voice request started."""

import os
import sys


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

    @classmethod
    def remember(cls) -> "Target | None":
        if sys.platform != "darwin":
            return None
        app, pid = _frontmost()
        return None if pid == os.getpid() else cls(app)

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
