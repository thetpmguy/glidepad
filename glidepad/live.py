"""Shortcut-driven voice sessions for the native desktop UI."""

import queue
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from . import hands_free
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
    "stop it",
    "stop that",
    "cancel the task",
    "cancel that",
    "abort",
    "stop glidepad",
    "glidepad stop",
}
STOP_COMMAND = re.compile(
    r"(?:please )?(?:"
    + "|".join(sorted(CANCEL, key=len, reverse=True))
    + r")(?: please)?(?: |$)"
)
APPROVAL = {"approve", "approve once", "yes", "continue", "go ahead", "confirm"}


def phrase(text):
    return " ".join(text.casefold().split()).strip(" .!?,…")


def is_stop(text):
    """Accept repeated stop commands, never a stop word inside dictation."""
    words = re.sub(r"[\s.,!?;:…–—-]+", " ", text.casefold()).strip()
    position = 0
    while match := STOP_COMMAND.match(words, position):
        position = match.end()
    return position > 0 and position == len(words)


def is_literal(text):
    """Detect the dictation prefix even when the local parser rejects the text."""
    return bool(
        re.match(
            r"(?:please[\s,!.]+)?(?:type|write|insert)\b", text.lstrip(), re.IGNORECASE
        )
    )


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
        self.hands_free = tk.BooleanVar(app.r)
        self.hands_toggle = ttk.Checkbutton(
            options,
            text="Hands-free",
            variable=self.hands_free,
            command=self.configure_hands_free,
        )
        self.hands_toggle.pack(side="left", padx=8)
        self.automatic = self.single_review = False
        self.editor = None
        self.shortcut = self.mic = self.target = self.banner = None
        self.start_requested = threading.Event()
        self.cancelled = threading.Event()
        self.epoch = 0
        self.deadline = self.listen_by = 0

    def configure_hands_free(self):
        app = self.app
        if not self.hands_free.get():
            if app.planner is None:
                app.connected(None)
            else:
                app.status.config(
                    text="Hands-free off. Live voice will ask before typing or clicking."
                )
            return
        if not app.ensure_voice():
            self.hands_free.set(False)
            return
        sharing = (
            "Other requests can share your instruction and selected screen data "
            "with your model. Model actions always need approval."
            if app.planner
            else "Local commands only. Connect a model for other tasks."
        )
        if not messagebox.askokcancel(
            "Enable hands-free voice?",
            f"Focus a document and press {CHORD}. In supported editors Glidepad "
            "can type short text, open menus and move the cursor without asking. "
            "Direct scrolling works under the pointer.\n\n"
            "Anyone nearby can trigger commands. Use a test document. Say stop "
            "or press Esc to end listening. Earlier input stays in place.\n\n"
            f"{sharing} Whisper runs locally and downloads on first use.",
            parent=app.r,
        ):
            self.hands_free.set(False)
            return
        if self.enabled.get():
            self._instructions()
        else:
            self._prepare()

    def configure(self):
        app = self.app
        if not self.enabled.get():
            self.disable()
            if app.planner is None:
                app.connected(None)
                return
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
        self._prepare()

    def _prepare(self):
        app = self.app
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
        if not app.live:
            app.live = True
            app.note.config(text="Local voice · No model")
            app.mode.config(text="  LOCAL  ")
            app.task.delete(0, "end")
            app.reset()
        app.voice_stop.set(False)
        app.toggle.pack_forget()
        app.mic.config(text="Talk")
        self._instructions()
        app.update_indicator()

    def _instructions(self):
        if self.hands_free.get():
            self.app.status.config(
                text=f"Focus a document and press {CHORD}. Try “Type hello” "
                "or “Click File”. Say “stop” when finished."
            )
        else:
            self.app.status.config(
                text=f"Focus the app you want to use and press {CHORD}."
            )

    def disable(self):
        self.enabled.set(False)
        self.hands_free.set(False)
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
            self.automatic = self.hands_free.get()
            self.listen_by = time.monotonic() + (25 if self.automatic else 12)
            self.deadline = time.monotonic() + 120
            app.ticket += 1
            app.lock(True)
            app.go.config(state="disabled")
            app.update_indicator()
            if self.automatic:
                self.editor = hands_free.current_editor()
                self.hint("Hands-free  ·  Listening")
                # Give the window manager time to return focus after Talk.
                # Pin one document for this session. Never rebind after speech.
                mic = self.mic

                def remember():
                    if self.mic is mic and self.automatic and not mic.epoch:
                        self.editor = hands_free.current_editor()

                if self.editor is None:
                    app.r.after(180, remember)
            else:
                self.hint("Listening…")
        except (ValueError, OSError, tk.TclError) as exc:
            app.reset(str(exc))

    def show_target(self):
        root = self.app.r
        if self.automatic and sys.platform.startswith("linux"):
            # Withdrawing the active X11 client can leave focus on PointerRoot.
            # Let the window manager return it to the previous application.
            if root.state() == "normal":
                root.iconify()
        else:
            root.withdraw()

    def hint(self, label):
        # Keep the target app visible. This window is hidden before every
        # screen capture and before handing control to the user for review.
        root = self.app.r
        self.show_target()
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
        self.automatic = self.single_review = False
        self.editor = None
        self.start_requested.clear()
        if self.banner is not None:
            self.banner.destroy()
            self.banner = None
        if mic:
            mic.close()

    def interrupted(self):
        return self.mic is not None and (
            self.cancelled.is_set()
            or self.mic.interrupted(self.epoch)
            or time.monotonic() >= self.deadline
        )

    def prepare(self):
        self.hide()
        if self.target is None:
            self.target = Target.remember()
        if self.target is None:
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
            if app.planner is None:
                app.connected(None)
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
                self.single_review = False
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
            app.reset(
                "Listening paused after 25 seconds of silence."
                if self.automatic
                else "No speech detected. Press the shortcut to try again."
            )

    def recognized(self, text):
        if not self.mic or self.interrupted():
            return
        app = self.app
        text = " ".join(text.split())
        if not text or not phrase(text):
            app.reset("No speech detected. Try again.")
            return
        if is_stop(text):
            app.reset("Stopped by voice. Previous inputs cannot be undone.")
            return
        if phrase(text) in APPROVAL:
            app.reset("Voice cannot approve a step. Review it and choose Approve once.")
            return
        if self.automatic:
            action = scroll_request(text) or hands_free.request(text)
            if action:
                self._local(text, action)
                return
            if is_literal(text):
                self.listen_again("Say a single line of 1–300 characters")
                return
            if app.planner is None:
                self.listen_again("Try “Click File” or “Type hello”")
                return
        self.plan(text)

    def plan(self, text):
        app = self.app
        app.task.config(state="normal")
        app.task.delete(0, "end")
        app.task.insert(0, text)
        app.task.config(state="disabled")
        app.advance()

    def listen_again(self, result):
        if self.interrupted() or self.mic is None:
            return
        self.single_review = False
        self.app.action = None
        self.app.history = []
        self.app.go.config(text="Start", state="disabled")
        self.listen_by = time.monotonic() + 25
        self.hint(f"{result}  ·  Listening")

    def _local(self, text, action):
        """Only a fresh utterance can arrive here. No model or history input."""
        app = self.app
        ticket = app.ticket
        try:
            self.prepare()
        except ValueError as exc:
            app.reset(str(exc))
            return

        def run():
            if ticket != app.ticket or self.interrupted():
                return
            try:
                self.check_focus()
                app.local_command(text, action)
            except Exception as exc:
                if not self.interrupted():
                    app.reset(str(exc)[:220])

        app.r.after(200, run)
