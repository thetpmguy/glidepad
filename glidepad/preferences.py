"""Session-only controls for the floating desktop assistant."""

import sys
import tkinter as tk
from dataclasses import dataclass, field, replace
from tkinter import ttk
from urllib.parse import urlsplit

from .bar import BLUE, INK, PAPER
from .core import Planner
from .shortcut import CHORDS

LOCAL = "Local commands only"
ADAPTER = "External adapter"
MODES = ("Screen image", "Screen text", "Task only")
SPEEDS = ("Deliberate", "Balanced", "Fast")
MUTED = "#525e6c"
FONT = ("Helvetica", -14)


@dataclass
class Preferences:
    shortcut: str = CHORDS[0]
    speed: str = "Balanced"
    instructions: str = ""
    control: bool = True
    hands_free: bool = False
    planner: Planner | None = field(default=None, repr=False)


def _valid_endpoint(url):
    try:
        parts = urlsplit(url)
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        return bool(
            parts.hostname
            and parts.username is None
            and not parts.query
            and not parts.fragment
            and parts.port != 0
            and not any(c.isspace() for c in url)
            and (parts.scheme == "https" or (local and parts.scheme == "http"))
        )
    except ValueError:
        return False


def show(root, prefs, on_save, on_close) -> tk.Toplevel:
    # Import lazily so both the launcher and the practice window can use this.
    from .__main__ import PROVIDERS

    w = tk.Toplevel(root, bg=PAPER, padx=18, pady=15)
    w.withdraw()
    w.title("Glidepad")
    w.resizable(False, False)
    w.attributes("-topmost", True)
    width = min(448, w.winfo_screenwidth() - 76)
    current = prefs.planner
    adapter = bool(current and current.command)
    control = tk.BooleanVar(w, prefs.control)
    hands = tk.BooleanVar(w, prefs.control and prefs.hands_free)
    endpoint = tk.StringVar(w)
    model = tk.StringVar(w)
    key = tk.StringVar(w)

    def section(name, bg="white", pad=14):
        frame = tk.Frame(w, name=name, bg=bg, padx=pad, pady=pad)
        frame.pack(fill="x")
        return frame

    def label(parent, text="", color=INK, font=FONT, name=None):
        return tk.Label(
            parent,
            text=text,
            name=name,
            justify="left",
            anchor="w",
            bg=parent["bg"],
            fg=color,
            font=font,
            wraplength=width,
            padx=0,
            pady=0,
        )

    style = ttk.Style(w)
    style.configure("Glidepad.TCombobox", padding=3)
    style.map(
        "Glidepad.TCombobox",
        fieldbackground=[("readonly", PAPER)],
        foreground=[("readonly", INK)],
    )

    def choice(parent, name, values, value):
        box = ttk.Combobox(
            parent,
            name=name,
            values=values,
            style="Glidepad.TCombobox",
            state="readonly",
            font=FONT,
            width=1,
            exportselection=False,
        )
        box.set(value)
        return box

    header = section("heading", PAPER, 0)
    label(header, "Settings", font=("Helvetica", -21, "bold")).pack(
        side="left", pady=(0, 12)
    )
    label(header, "For this session", MUTED).pack(side="right", pady=(0, 10))
    general = section("general")
    general.columnconfigure((1, 3), weight=1)
    label(general, "Shortcut").grid(row=0, column=0, padx=(0, 8))
    chord = choice(general, "shortcut", CHORDS, prefs.shortcut)
    chord.grid(row=0, column=1, sticky="ew")
    label(general, "Speed").grid(row=0, column=2, padx=(18, 8))
    speed = choice(general, "speed", SPEEDS, prefs.speed)
    speed.grid(row=0, column=3, sticky="ew")
    help_text = label(general, color=MUTED, name="hint")
    help_text.grid(row=2, column=0, columnspan=4, sticky="w")

    def access():
        if not control.get():
            hands.set(False)
            hint = "Guidance only. Glidepad can still read your screen and show hints."
        elif hands.get():
            hint = (
                "Nearby voices can scroll anywhere and trigger typing, navigation "
                "and menus in supported editors. Review all model actions."
            )
        else:
            hint = "Review every step. Voice cannot approve a desktop action."
        auto.configure(state="normal" if control.get() else "disabled")
        help_text.configure(text=hint)

    def check(name, text, var, col):
        widget = tk.Checkbutton(
            general,
            name=name,
            text=text,
            variable=var,
            command=access,
            bg="white",
            fg=INK,
            activebackground="white",
            activeforeground=INK,
            selectcolor="white",
            highlightbackground="white",
            highlightcolor=BLUE,
            font=FONT,
            cursor="hand2",
            padx=2,
        )
        widget.grid(row=1, column=col, columnspan=2, sticky="w", pady=(10, 4))
        return widget

    check("control", "Allow desktop input", control, 0)
    auto = check("hands", "Hands-free", hands, 2)
    access()
    tk.Frame(w, bg=PAPER, height=10).pack()
    panel = section("model")
    panel.columnconfigure(1, weight=1, minsize=width - 105)
    panel.columnconfigure(0, minsize=105)
    label(panel, "Provider").grid(row=0, column=0, sticky="w")
    source = ADAPTER if adapter else LOCAL
    if current and not adapter:
        source = next(
            (name for name, (url, _) in PROVIDERS.items() if url == current.endpoint),
            "Custom",
        )
    provider = choice(
        panel, "provider", (ADAPTER,) if adapter else (LOCAL, *PROVIDERS), source
    )
    provider.grid(row=0, column=1, sticky="ew")
    if adapter:
        provider.config(state="disabled")

    def row(index, caption, widget):
        title = label(panel, caption)
        title.grid(row=index, column=0, sticky="nw", pady=(10, 0))
        widget.grid(row=index, column=1, sticky="ew", pady=(8, 0))
        return title, widget

    def entry(name, value, **options):
        return ttk.Entry(panel, name=name, textvariable=value, font=FONT, **options)

    api = entry("endpoint", endpoint)
    fields = [
        *row(1, "API base URL", api),
        *row(2, "Model name", entry("name", model)),
        *row(3, "API key", entry("key", key, show="•", exportselection=False)),
    ]
    mode = choice(panel, "mode", MODES, MODES[0])
    fields.extend(row(4, "Share", mode))
    notes = tk.Text(
        panel,
        name="instructions",
        font=FONT,
        height=2,
        width=1,
        wrap="word",
        bg=PAPER,
        fg=INK,
        insertbackground=INK,
        relief="flat",
        padx=6,
        pady=5,
        highlightthickness=1,
        highlightcolor=BLUE,
        highlightbackground="#d4dae3",
        exportselection=False,
    )
    notes.insert("1.0", prefs.instructions)
    notes_row = row(5, "Instructions", notes)
    privacy = label(panel, color=MUTED, name="privacy")
    privacy.grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))
    error = label(panel, color="#b71c31", name="warning")

    def sharing(event=None):
        error.grid_remove()
        local = provider.get() == LOCAL
        for group, hide in [
            (fields, local or adapter),
            (notes_row, local or mode.current() == 2),
        ]:
            for item in group:
                if hide:
                    item.grid_remove()
                else:
                    item.grid()
        if local:
            text = "Commands stay on your device. Connect a model to ask questions or plan tasks."
        elif adapter:
            text = (
                "The adapter can receive screenshots, requests, history and instructions. "
                "Streaming also sends live screen frames and speech audio."
            )
        elif mode.current() == 2:
            text = "Save to share only your request and a fixed prompt. Tesseract reads labels locally."
        else:
            data = (
                "screenshots" if mode.current() == 0 else "screen text from Tesseract"
            )
            text = (
                f"Save to share {data}, requests, prior turns and instructions "
                "with this model. Glidepad keeps keys in memory only."
            )
        privacy.config(text=text)
        w.update_idletasks()
        x = max(0, (w.winfo_screenwidth() - w.winfo_reqwidth()) // 2)
        y = max(0, (w.winfo_screenheight() - w.winfo_reqheight()) // 2)
        w.geometry(f"+{x}+{y}")

    def preset(event=None):
        name = provider.get()
        url, default = PROVIDERS.get(name, ("", ""))
        endpoint.set(url)
        model.set(default)
        key.set("")
        api.config(state="normal" if name == "Custom" else "readonly")
        mode.current(2 if name == "llama.cpp (local)" else 0)
        sharing()

    preset()
    if current:
        endpoint.set(current.endpoint)
        model.set(current.model)
        key.set(current.key)
        mode.current(2 if current.labels else 1 if current.text_only else 0)
    # A credential never follows an edited destination.
    endpoint.trace_add("write", lambda *_: key.set(""))
    provider.bind("<<ComboboxSelected>>", preset)
    mode.bind("<<ComboboxSelected>>", sharing)

    def finish(updated=None):
        w.destroy()
        try:
            if updated is not None:
                on_save(updated)
        finally:
            on_close()

    def invalid(reason):
        error.config(text=reason)
        error.grid(row=7, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def save():
        planner = None
        if adapter:
            planner = replace(current, interactive=True)
        elif provider.get() != LOCAL:
            url, name, secret = (
                endpoint.get().strip().rstrip("/"),
                model.get().strip(),
                key.get().strip(),
            )
            if not _valid_endpoint(url):
                return invalid("Enter an HTTPS URL. HTTP works only on this computer.")
            if not name or not name.isprintable():
                return invalid("Enter the model name from your provider.")
            if provider.get() == "OpenRouter" and not secret:
                return invalid("Enter an API key for this provider.")
            planner = Planner(
                url,
                name,
                secret,
                text_only=mode.current() == 1,
                labels=mode.current() == 2,
                interactive=True,
            )
        finish(
            Preferences(
                shortcut=chord.get(),
                speed=speed.get(),
                instructions=notes.get("1.0", "end-1c").strip(),
                control=control.get(),
                hands_free=control.get() and hands.get(),
                planner=planner,
            )
        )

    actions = section("actions", PAPER, 0)
    for name, text, command in (("save", "Save", save), ("cancel", "Cancel", finish)):
        primary = name == "save"
        tk.Button(
            actions,
            name=name,
            text=text,
            command=command,
            font=("Helvetica", -14, "bold"),
            relief="flat",
            bd=0,
            highlightbackground=PAPER,
            highlightcolor=BLUE,
            bg=BLUE if primary else PAPER,
            fg="white" if primary and sys.platform != "darwin" else INK,
            activebackground="#dbe8ff",
            activeforeground=INK,
            cursor="hand2",
            padx=18,
            pady=7,
        ).pack(side="right", padx=(10, 0), pady=(14, 0))
    w.protocol("WM_DELETE_WINDOW", finish)
    w.bind("<Escape>", lambda _: finish())
    sharing()
    w.deiconify()
    w.lift()
    w.grab_set()
    w.focus_force()
    return w
