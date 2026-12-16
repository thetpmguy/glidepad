"""Identify a focused Mousepad document on X11 without reading its contents.

AT-SPI exposes the actual GTK text view and menu bar. Never substitute OCR,
window titles alone or a model prediction if this information is unavailable.
"""

import ctypes as c
import os
import sys
from contextlib import ExitStack, closing
from dataclasses import dataclass
from functools import lru_cache

# AtspiStateType, from atspi-constants.h
ACTIVE, EDITABLE, ENABLED, FOCUSED = 1, 7, 8, 12
MULTI_LINE, SELECTED, SENSITIVE, SHOWING, VISIBLE = 17, 23, 24, 25, 30
READY = (ENABLED, SENSITIVE, SHOWING, VISIBLE)
MENUS = {"file", "edit", "search", "view", "help"}


@lru_cache(maxsize=1)
def _atspi():
    api = c.CDLL("libatspi.so.0")
    api.atspi_set_timeout(250, 500)
    if api.atspi_init() not in (0, 1):  # Success or already initialized.
        raise ValueError
    return api


class _Tree(ExitStack):
    """Own all transfer-full AT-SPI references for one short inspection."""

    def __init__(self):
        super().__init__()
        self.api = _atspi()

    def call(self, name, *args, result=c.c_void_p, throws=True):
        # The first argument is an object pointer except for get_desktop.
        fn = getattr(self.api, "atspi_" + name)
        fn.restype = result
        if name != "get_desktop":
            args = (c.c_void_p(args[0]), *args[1:])
        error = c.c_void_p()
        value = fn(*args, c.byref(error)) if throws else fn(*args)
        if error:
            self.api.g_error_free(error)
            raise ValueError
        if result == c.c_void_p:
            if not value:
                raise ValueError
            raw = name in {
                "accessible_get_name",
                "accessible_get_role_name",
                "component_get_extents",
            }
            release = self.api.g_free if raw else self.api.g_object_unref
            self.callback(release, c.c_void_p(value))
        return value

    def children(self, node, limit=64):
        count = self.call("accessible_get_child_count", node, result=c.c_int)
        if not 0 <= count <= limit:
            raise ValueError
        for i in range(count):
            yield self.call("accessible_get_child_at_index", node, i)

    def named(self, node, field="name"):
        return c.string_at(self.call("accessible_get_" + field, node)).decode()

    def states(self, node, *required):
        states = self.call("accessible_get_state_set", node, throws=False)
        return all(
            self.call("state_set_contains", states, n, result=c.c_int, throws=False)
            for n in required
        )

    def rect(self, node):
        comp = self.call("accessible_get_component_iface", node, throws=False)
        rect = self.call("component_get_extents", comp, 0)  # ATSPI_COORD_TYPE_SCREEN
        x, y, width, height = (c.c_int * 4).from_address(rect)
        if width <= 0 or height <= 0:
            raise ValueError
        return x, y, width, height

    def frame(self, pid, title):
        desktop = self.call("get_desktop", 0, throws=False)
        for app in self.children(desktop):
            if self.call("accessible_get_process_id", app, result=c.c_uint) != pid:
                continue
            for win in self.children(app):
                if (
                    self.named(win, "role_name") == "frame"
                    and self.states(win, ACTIVE, *READY)
                    # Editing adds a leading '*' between X11 and AT-SPI reads.
                    and self.named(win).removeprefix("*") == title
                ):
                    return win
        raise ValueError

    def inspect(self, frame, origin, width):
        menus = {}
        selected = None
        document = None
        page = None

        def walk(parent, path=()):
            nonlocal selected, document, page
            for index, node in enumerate(self.children(parent)):
                role = self.named(node, "role_name")
                if len(path) >= 8:
                    raise ValueError
                if role in {"filler", "page tab list", "scroll pane", "menu bar"}:
                    # GTK may return logical pixels on a scaled display.
                    if role == "menu bar" and self.rect(node)[:3] != (*origin, width):
                        continue
                    walk(node, (*path, role))
                elif role == "page tab" and self.states(node, SELECTED):
                    if page is not None:
                        raise ValueError
                    page = index
                    walk(node, (*path, role))
                elif role == "menu" and path[-1:] == ("menu bar",):
                    if self.states(node, *READY):
                        name = self.named(node).casefold()
                        if name in MENUS:
                            if name in menus:
                                raise ValueError
                            x, y, w, h = self.rect(node)
                            menus[name] = x + w // 2, y + h // 2
                            if self.states(node, SELECTED):
                                if selected is not None:
                                    raise ValueError
                                selected = name
                elif (
                    role == "text"
                    and path[-2:] == ("page tab", "scroll pane")
                    and self.states(node, *READY, EDITABLE, MULTI_LINE, FOCUSED)
                ):
                    if document is not None:
                        raise ValueError
                    text = self.call("accessible_get_text_iface", node, throws=False)
                    document = self.call("text_get_n_selections", text, result=c.c_int)

        walk(frame)
        if page is None or (document is None and not selected):
            raise ValueError
        return page, menus, selected, document == 0


@dataclass(frozen=True)
class Editor:
    token: tuple
    menus: dict
    selected: str | None
    no_selection: bool

    def menu_point(self, name):
        return self.menus.get(name.casefold())

    def dismiss_point(self):
        # X11 reports a synthetic Escape as a physical stop request. Clicking
        # the active menu title toggles it closed without masking real Escape.
        current = current_editor()
        if current and self.token == current.token and current.selected:
            point = current.menu_point(current.selected)
            if point == self.menu_point(current.selected):
                return point
        return None

    def allows(self, action):
        current = current_editor()
        if not current or current.token != self.token:
            return False
        op = action.get("op")
        if op == "menu":
            name = action.get("name", "")
            point = self.menu_point(name)
            return point is not None and current.menu_point(name) == point
        if op == "key":
            key = action.get("key")
            return key == "escape" or (
                not current.selected
                and key in {"up", "down", "left", "right", "home", "end"}
            )
        return not current.selected and (
            op == "scroll" or (op == "type" and current.no_selection)
        )


def _inspect(display):
    from Xlib import X, Xatom
    from Xlib.ext import res

    root = display.screen().root
    atom = display.intern_atom

    def prop(win, name, kind):
        return win.get_full_property(atom(name), kind).value[0]

    xid = prop(root, "_NET_ACTIVE_WINDOW", Xatom.WINDOW)
    win = display.create_resource_object("window", xid)
    focus = display.get_input_focus().focus
    if (
        not xid
        or isinstance(focus, int)  # None or PointerRoot is not keyboard focus.
        or (focus != win and focus.query_tree().parent != win)
        or win.get_wm_class() != ("mousepad", "Mousepad")
        or win.get_wm_transient_for()
        or win.get_attributes().map_state != X.IsViewable
        or prop(win, "_NET_WM_WINDOW_TYPE", Xatom.ATOM)
        != atom("_NET_WM_WINDOW_TYPE_NORMAL")
    ):
        return None
    pid = prop(win, "_NET_WM_PID", Xatom.CARDINAL)
    # _NET_WM_PID and WM_CLASS are client-supplied. Ask the X server too.
    ids = display.res_query_client_ids([dict(client=xid, mask=res.LocalClientPIDMask)])
    if (
        len(ids.ids) != 1
        or list(ids.ids[0].value) != [pid]
        or os.readlink(f"/proc/{pid}/exe") != "/usr/bin/mousepad"
    ):
        return None
    title = win.get_full_text_property(atom("_NET_WM_NAME"), atom("UTF8_STRING"))
    title = title.removeprefix("*")
    pos = root.translate_coords(win, 0, 0)
    with _Tree() as tree:
        page, menus, selected, empty = tree.inspect(
            tree.frame(pid, title), (pos.x, pos.y), win.get_geometry().width
        )

    # A floating window may obscure the menu while the editor retains focus.
    frame = win.query_tree().parent
    top = win if frame == root else frame
    visible = {
        name: point
        for name, point in menus.items()
        if root.translate_coords(root, *point).child == top
    }
    # Ignore Caps Lock and Num Lock only. Never turn text into a shortcut.
    if (
        root.query_pointer().mask & ~(X.LockMask | X.Mod2Mask)
        or display.get_input_focus().focus != focus
        or prop(root, "_NET_ACTIVE_WINDOW", Xatom.WINDOW) != xid
    ):
        return None
    return Editor((pid, xid, page, title), visible, selected, empty)


def current_editor():
    if (
        not sys.platform.startswith("linux")
        or os.getenv("XDG_SESSION_TYPE") == "wayland"
    ):
        return None
    try:
        from Xlib.display import Display

        with closing(Display()) as display:
            return _inspect(display)
    except Exception:
        # Missing accessibility service, stale X handles and unsupported layouts
        # all fall back to the ordinary approval flow.
        return None
