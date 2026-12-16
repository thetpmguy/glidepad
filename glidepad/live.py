"""Shortcut-driven voice sessions for the native desktop UI."""

import queue
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from .live_mic import LiveMic
from .mac_target import Target
from .shortcut import Shortcut

CHORD = "Ctrl+Shift+Space"
CANCEL = {
    "stop",
    "cancel",
    "never mind",
    "nevermind",
    "stop listening",
    "stop now",
    "stop please",
    "stop it",
    "stop that",
    "please cancel",
    "cancel the task",
    "please stop",
    "cancel that",
    "abort",
    "stop glidepad",
    "glidepad stop",
}
APPROVAL = {"approve", "approve once", "yes", "continue", "go ahead", "confirm"}


def phrase(text):
    return " ".join(text.casefold().split()).strip(" .!?,…")


def scroll_request(text):
    """Only an explicit, standalone scroll command can run without a click."""
    match = re.fullmatch(
        r"(?:please )?scroll (up|down)(?: a (?:little|bit))?(?: please)?",
        phrase(text),
    )
    if match:
        return {"op": "scroll", "dy": 3 if match[1] == "up" else -3}


class LiveVoice:
    def __init__(self, app, options):
        self.app = app
        self.enabled = tk.BooleanVar(app.r)
        self.toggle = ttk.Checkbutton(
            options, text="Live voice", variable=self.enabled, command=self.configure
        )
        self.shortcut = self.mic = self.target = self.banner = None
        self.start_requested = threading.Event()
        self.cancelled = threading.Event()
        self.epoch = 0
        self.deadline = self.listen_by = 0

    def configure(self):
        app = self.app
        if not self.enabled.get():
            self.disable()
            app.status.config(text="Live voice off. Speak records a draft.")
            return
        if not app.live or not app.ensure_voice():
            self.enabled.set(False)
            return
        if not messagebox.askokcancel(
            "Turn on Live voice?",
            f"Press {CHORD} in the target app to speak. Pause to start. "
            "Speak again to replace the task, or press Escape to stop.\n\n"
            "Whisper transcribes locally. Your words and the screen data selected "
            "in Settings go to your model. Nearby voices can also trigger a request. "
            "A direct scroll command runs automatically. Clicks, typing and keys "
            "require your approval.\n\n"
            "The shortcut works while Glidepad is open. Your microphone is off "
            "between sessions. First use downloads Whisper base.",
            parent=app.r,
        ):
            self.enabled.set(False)
            return
        if app.voice_model is None:
            # Prepare before recording. A slow download should not keep a
            # microphone open or send the first request after a long delay.
            self.enabled.set(False)
            app.status.config(
                text="Preparing Whisper locally… First use downloads the model. Microphone off."
            )
            app.work(app.prepare_voice, self._ready)
            return
        self._ready(None)

    def _ready(self, _):
        app = self.app
        app.lock(False)
        app.go.config(state="normal")
        self.enabled.set(True)
        try:
            self.shortcut = Shortcut.start(self._shortcut, self._escape)
        except ValueError as exc:
            self.disable()
            app.status.config(text=str(exc))
            return
        app.voice_stop.set(False)
        app.toggle.pack_forget()
        app.mic.config(text="Talk")
        app.status.config(text=f"Focus the app you want to use and press {CHORD}.")
        app.update_indicator()

    def disable(self):
        self.enabled.set(False)
        if self.shortcut:
            self.shortcut.close()
            self.shortcut = None
        self.start_requested.clear()
        self.app.toggle.pack(side="left")
        self.app.mic.config(text="Speak")
        self.app.update_indicator()

    def _shortcut(self):
        # Listener callbacks must never touch Tk. Escape also blocks input
        # between characters while the UI thread is inside Desktop.commit.
        if self.mic is not None:
            self.cancelled.set()
        else:
            self.start_requested.set()

    def _escape(self):
        if self.mic is not None:
            self.cancelled.set()
        self.start_requested.clear()

    def start(self):
        app = self.app
        if (
            not self.enabled.get()
            or not app.live
            or self.mic is not None
            or app.r.grab_current()
            or app.mic["state"] != "normal"
        ):
            return
        self.cancelled.clear()
        self.epoch = 0
        try:
            self.target = Target.remember()
            self.mic = LiveMic.start()
            self.listen_by = time.monotonic() + 12
            self.deadline = time.monotonic() + 120
            app.ticket += 1
            app.lock(True)
            app.go.config(state="disabled")
            app.update_indicator()
            self.hint("Listening…")
        except (ValueError, OSError, tk.TclError) as exc:
            app.reset(str(exc))

    def hint(self, label):
        # Keep the target app visible. This window is hidden before every
        # screen capture and before handing control to the user for review.
        root = self.app.r
        root.withdraw()
        if self.banner is None:
            self.banner = tk.Toplevel(root)
            self.banner.withdraw()
            self.banner.overrideredirect(True)
            self.banner.attributes("-topmost", True)
            self.banner.configure(bg="#12293a", padx=12, pady=9)
            self.message = tk.Label(
                self.banner, bg="#12293a", fg="#adf4dd", font=("Arial", 12, "bold")
            )
            self.message.pack(side="left", padx=6)
            tk.Button(
                self.banner,
                text="Stop  ·  Esc",
                command=self.app.reset,
                takefocus=False,
            ).pack(side="right", padx=6)
        self.message.config(text=label)
        self.banner.update_idletasks()
        x = max(0, (root.winfo_screenwidth() - self.banner.winfo_reqwidth()) // 2)
        self.banner.geometry(f"+{x}+42")
        self.banner.deiconify()

    def hide(self):
        if self.banner is not None:
            self.banner.withdraw()

    def end(self):
        self.cancelled.set()
        mic, self.mic = self.mic, None
        self.target = None
        self.start_requested.clear()
        if self.banner is not None:
            self.banner.destroy()
            self.banner = None
        if mic:
            mic.close()

    def interrupted(self):
        return self.mic is not None and (
            self.cancelled.is_set() or self.mic.interrupted(self.epoch)
        )

    def prepare(self):
        self.hide()
        if self.target is None:
            self.target = Target.remember()
        if sys.platform == "darwin" and self.target is None:
            raise ValueError(f"Focus the target app and press {CHORD} to try again.")
        if self.target and not self.target.restore():
            raise ValueError("Active app changed. Focus the target and try again.")

    def check_focus(self):
        if self.target and not self.target.is_current():
            raise ValueError("Active app changed. Stopped before using the new app.")

    def poll(self):
        app = self.app
        if self.shortcut and not self.shortcut.active():
            self.disable()
            app.reset(
                "Shortcut unavailable. Check Accessibility and Input Monitoring, then enable Live voice again."
            )
            return
        if self.start_requested.is_set():
            self.start_requested.clear()
            self.start()
        mic = self.mic
        if not mic:
            return
        if self.cancelled.is_set():
            app.reset("Live voice stopped.")
            return
        if time.monotonic() >= self.deadline:
            app.reset("Live voice timed out after two minutes. Start a new session.")
            return
        mic.interrupted(self.epoch)  # also checks whether the stream has died
        while self.mic is mic:
            try:
                event, epoch, data = mic.events.get_nowait()
            except queue.Empty:
                break
            if event == "error":
                app.reset(data)
                return
            if epoch != mic.epoch:
                continue
            if event == "speech":
                # Invalidate delayed callbacks, worker results and old approvals
                # immediately. A correction always starts from a fresh screen.
                self.epoch = epoch
                self.listen_by = 0
                app.ticket += 1
                app.action = None
                app.history = []
                app.go.config(text="Start", state="disabled")
                self.hint("Listening… Pause when done")
            elif event == "utterance":
                self.hint("Transcribing locally…")
                app.work(
                    lambda pcm=data, token=epoch: app.transcribe_live(
                        pcm, lambda: mic.interrupted(token) or self.cancelled.is_set()
                    ),
                    self.recognized,
                )
        if self.listen_by and time.monotonic() >= self.listen_by:
            app.reset("No speech detected. Press the shortcut to try again.")

    def recognized(self, text):
        if not self.mic or self.interrupted():
            return
        app = self.app
        text = " ".join(text.split())
        if not text or not phrase(text):
            app.reset("No speech detected. Try again.")
            return
        if phrase(text).replace(",", "") in CANCEL:
            app.reset("Stopped by voice. Previous inputs cannot be undone.")
            return
        if phrase(text) in APPROVAL:
            app.reset("Voice cannot approve a step. Review it and choose Approve once.")
            return
        app.task.config(state="normal")
        app.task.delete(0, "end")
        app.task.insert(0, text)
        app.task.config(state="disabled")
        app.advance()
