"""Optional, non-suppressing Ctrl+Shift+Space and Escape listener."""

import os
import sys


class Shortcut:
    """Callbacks run on the listener thread. Queue UI work for the Tk thread."""

    def __init__(self, keyboard, on_toggle, on_cancel):
        key = keyboard.Key
        self._ctrl = {key.ctrl, key.ctrl_l, key.ctrl_r}
        self._shift = {key.shift, key.shift_l, key.shift_r}
        self._space = key.space
        self._esc = key.esc
        self._keys = self._ctrl | self._shift | {self._space, self._esc}
        self._held = set()
        self._armed = False
        self._toggle = on_toggle
        self._cancel = on_cancel
        self._listener = keyboard.Listener(
            on_press=self._press, on_release=self._release, suppress=False
        )

    @classmethod
    def start(cls, on_toggle, on_cancel):
        if (
            sys.platform.startswith("linux")
            and os.getenv("XDG_SESSION_TYPE") == "wayland"
        ):
            raise ValueError("Use an X11 session for the global shortcut.")
        if sys.platform == "darwin":
            # pynput sets IS_TRUSTED asynchronously. Check the same permission
            # before starting instead of blocking Tk on Listener.wait().
            try:
                from HIServices import AXIsProcessTrusted

                trusted = AXIsProcessTrusted()
            except (ImportError, OSError):
                trusted = False
            if not trusted:
                raise ValueError(
                    "In System Settings > Privacy & Security, allow Glidepad or your "
                    "terminal in Accessibility and Input Monitoring, then reopen it."
                )
        try:
            from pynput import keyboard

            shortcut = cls(keyboard, on_toggle, on_cancel)
            shortcut._listener.start()
            return shortcut
        except (ImportError, OSError, RuntimeError, ValueError):
            raise ValueError(
                "Can't start the global shortcut. Check keyboard permissions "
                "and use an X11 session on Linux."
            ) from None

    def _press(self, key, injected=False):
        if injected or self._listener is None or key not in self._keys:
            return
        if key in self._held:
            return
        if key == self._esc:
            # A repeated Space must not rearm the cancelled chord.
            self._held = {key}
            self._armed = False
            self._cancel()
            return
        self._held.add(key)
        if (
            self._esc not in self._held
            and self._space in self._held
            and self._held & self._ctrl
            and self._held & self._shift
        ):
            self._armed = True

    def _release(self, key, injected=False):
        if injected or self._listener is None or key not in self._held:
            return
        self._held.remove(key)
        # X11 auto-repeat may send Space up/down pairs. Require a full release
        # so one hold toggles once and modifiers are up before the UI acts.
        if self._armed and not self._held:
            self._armed = False
            self._toggle()

    def active(self):
        listener = self._listener
        return listener is not None and listener.is_alive()

    def close(self):
        listener, self._listener = self._listener, None
        if listener is not None and listener.is_alive():
            listener.stop()
