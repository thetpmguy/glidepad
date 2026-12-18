"""Pin the keyboard focus of a local X11 client, with or without a WM."""

import os
from contextlib import closing
from pathlib import Path

from .mac_target import Window


def _owner(display, xid):
    from Xlib.ext import res

    # Obtain the local PID from the server, not a client-defined property.
    ids = display.res_query_client_ids(
        [{"client": xid, "mask": res.LocalClientPIDMask}]
    )
    (entry,) = ids.ids
    (pid,) = entry.value
    return pid


def _identify(display, window):
    from Xlib import X

    if window.get_attributes().map_state != X.IsViewable:
        return None
    pid = _owner(display, window.id)
    # Field 22 of proc_pid_stat is the process start tick. The command
    # between parentheses can itself contain spaces and parentheses.
    stat = Path(f"/proc/{pid}/stat").read_bytes()
    started = int(stat.rpartition(b")")[2].split()[19])
    return Window(pid, window.id, started)


def _active(display, window, *, restoring=False):
    from Xlib import Xatom

    root = display.screen().root
    prop = root.get_full_property(
        display.intern_atom("_NET_ACTIVE_WINDOW"), Xatom.WINDOW
    )
    if prop is None:  # Without EWMH, use the exact keyboard focus alone.
        return True
    xid = prop.value[0]
    if not xid:
        # Some WMs publish None while an override-redirect panel has focus.
        # Activation still requires a positive check of the panel's owner.
        return restoring
    if restoring and _owner(display, xid) == os.getpid():
        return True
    for _ in range(32):
        if window.id == xid:
            return True
        if window == root:
            return False
        window = window.query_tree().parent
    return False


def _inspect(display):
    focus = display.get_input_focus().focus
    if isinstance(focus, int) or focus == display.screen().root:  # None or PointerRoot
        return None
    window = _identify(display, focus)
    # An override-redirect panel may have keyboard focus while the WM still
    # reports the underlying application as active.
    if window and window.pid != os.getpid() and not _active(display, focus):
        return None
    if display.get_input_focus().focus == focus:
        return window


def foreground():
    try:
        from Xlib.display import Display

        with closing(Display()) as display:
            return _inspect(display)
    except Exception as exc:
        raise ValueError(
            "Could not verify the focused window. Use a local X11 session with X-Resource."
        ) from exc


def _focus(display, window):
    from Xlib import X, error

    failed = error.CatchError()
    window.set_input_focus(X.RevertToParent, X.CurrentTime, onerror=failed)
    display.sync()
    return failed.get_error() is None


def focus_panel(xid):
    """Tk's focus_force alone can leave keys going to the app underneath."""
    try:
        from Xlib.display import Display

        with closing(Display()) as display:
            window = display.create_resource_object("window", xid)
            panel = _identify(display, window)
            if (
                not panel
                or panel.pid != os.getpid()
                or not _focus(display, window)
                or _inspect(display) != panel
            ):
                raise ValueError
    except Exception as exc:
        raise ValueError("Could not focus the Glidepad panel.") from exc


def activate(target):
    """Restore the exact previous focus, only while we hold it ourselves."""
    try:
        from Xlib.display import Display

        with closing(Display()) as display:
            window = display.create_resource_object("window", target.handle)
            if _identify(display, window) != target or not _active(
                display, window, restoring=True
            ):
                return False
            current = _inspect(display)
            if not current or current.pid != os.getpid():
                return False
            return _focus(display, window)
    except Exception as exc:
        raise ValueError("Could not restore the original X11 window.") from exc
