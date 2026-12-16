import importlib.util
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageDraw, ImageFont

from . import hands_free
from .core import Desktop, Planner, png, preview
from .live import CHORD, LiveVoice, scroll_request
from .voice import VoiceStop

INK = "#12293a"
MINT = "#087765"
BG = "#f5f7f7"
EXAMPLE = "Complete the launch checklist"
PROVIDERS = {
    "Ollama (local)": ("http://localhost:11434/v1", "gemma3:4b"),
    "OpenAI": ("https://api.openai.com/v1", "gpt-4.1-mini"),
    "OpenRouter": ("https://openrouter.ai/api/v1", "openai/gpt-4.1-mini"),
    "llama.cpp (local)": ("http://127.0.0.1:17834/v1", "qwen"),
    "Custom": (os.getenv("GLIDEPAD_URL", ""), os.getenv("GLIDEPAD_MODEL", "")),
}


def sample(step):
    im = Image.new("RGB", (1080, 490), "#e0ede9")
    d = ImageDraw.Draw(im)

    def label(x, y, text, size, color=INK):
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", size)
        except OSError:
            font = ImageFont.load_default(size=size)
        d.text((x, y), text, font=font, fill=color)

    d.rounded_rectangle((132, 45, 948, 445), 24, "white")
    label(186, 90, "Launch checklist", 40)
    label(788, 102, f"{step + 1} of 3", 24, MINT)
    d.rounded_rectangle((187, 165, 893, 174), 4, "#e5ebed")
    d.rounded_rectangle((187, 165, 187 + 235 * (step + 1), 174), 4, MINT)
    for i, s in enumerate(
        ["Write release notes", "Review screenshots", "Check download link"]
    ):
        y = 220 + i * 69
        done = i <= step
        d.rounded_rectangle(
            (190, y, 223, y + 33), 8, MINT if done else "white", MINT, 3
        )
        if done:
            d.line([(197, y + 16), (205, y + 24), (217, y + 9)], "white", 4)
        label(248, y - 1, s, 27, MINT if done else INK)
    return im


def button(parent, text, fn, primary=False):
    return tk.Button(
        parent,
        text=text,
        command=fn,
        font=("Arial", 11, "bold"),
        bg=MINT if primary else "white",
        fg="white" if primary and sys.platform != "darwin" else INK,
        activebackground="#bfe6da",
        relief="flat",
        padx=14,
        pady=9,
        cursor="hand2",
    )


def audio():
    try:
        import numpy as np
        import sounddevice as sd
        from faster_whisper import WhisperModel
    except (ImportError, OSError):
        raise ValueError(
            "Voice needs PortAudio and the voice add-on. See README."
        ) from None
    return sd, np, WhisperModel


class App:
    def __init__(self, r):
        self.r = r
        r.title("Glidepad")
        r.configure(bg=BG)
        r.resizable(False, False)
        self.events = queue.Queue()
        self.ticket = 0
        self.stream = None
        self.listener = None
        self.voice_stop = tk.BooleanVar(r, False)
        self.voice_model = None
        self.model_lock = threading.Lock()
        self.planner = None
        self.live = False
        self.desktop = None
        self.action = None
        self.history = []
        self.frame = tk.Frame(r, bg=BG, padx=24, pady=18)
        self.frame.pack()
        f = self.frame
        bar = tk.Frame(f, bg=BG)
        bar.pack(fill="x")
        tk.Label(bar, text="Glidepad", font=("Arial", 21, "bold"), bg=BG, fg=INK).pack(
            side="left"
        )
        self.mode = tk.Label(
            bar,
            text="  PRACTICE  ",
            font=("Arial", 10, "bold"),
            fg=MINT,
            bg="#d3eee6",
            pady=5,
        )
        self.mode.pack(side="left", padx=12)
        self.settings = button(bar, "Connect model", self.configure)
        self.settings.pack(side="right")
        self.canvas = tk.Canvas(
            f, width=600, height=280, bg="#e0ede9", highlightthickness=0
        )
        self.canvas.pack(pady=(18, 10))
        self.status = tk.Label(
            f,
            anchor="w",
            justify="left",
            fg=INK,
            bg=BG,
            font=("Arial", 12),
            wraplength=590,
        )
        self.status.pack(fill="x", pady=(3, 12))
        row = tk.Frame(f, bg="white", pady=6, padx=6)
        row.pack(fill="x")
        self.task = tk.Entry(
            row,
            relief="flat",
            font=("Arial", 13),
            fg=INK,
            bg="white",
            insertbackground=INK,
        )
        self.task.pack(side="left", fill="x", expand=True, padx=8)
        self.mic = button(row, "Speak", self.record)
        self.mic.pack(side="right")
        options = tk.Frame(f, bg=BG)
        options.pack(fill="x", pady=(10, 0))
        self.toggle = ttk.Checkbutton(
            options,
            text="Stop when I speak",
            variable=self.voice_stop,
            command=self.on_toggle,
        )
        self.toggle.pack(side="left")
        self.talk = LiveVoice(self, options)
        self.indicator = tk.Label(
            options, text="Microphone off", bg=BG, fg="#516673", font=("Arial", 10)
        )
        self.indicator.pack(side="right")
        bottom = tk.Frame(f, bg=BG)
        bottom.pack(fill="x", pady=(14, 0))
        self.go = button(bottom, "Try example", self.advance, True)
        self.go.pack(side="right")
        self.stop = button(bottom, "Stop", self.reset)
        self.stop.pack(side="right", padx=8)
        self.note = tk.Label(
            bottom,
            text="No screen or model access",
            bg=BG,
            fg="#516673",
            font=("Arial", 10),
        )
        self.note.pack(side="left")
        r.bind("<Escape>", lambda e: self.reset())
        self.poll_id = None
        r.bind("<Destroy>", self._destroyed, add="+")
        r.protocol("WM_DELETE_WINDOW", self.close)
        self.reset()
        self.poll()

    def _destroyed(self, event):
        if event.widget is self.r and self.poll_id is not None:
            self.r.after_cancel(self.poll_id)
            self.poll_id = None

    def close(self):
        self.reset()
        self.talk.disable()
        self.r.destroy()

    def on_toggle(self):
        if self.voice_stop.get() and not self.ensure_voice():
            self.voice_stop.set(False)
        self.update_indicator()

    def update_indicator(self):
        if self.talk.mic:
            label = "Mic on · Speak to redirect or say stop"
        elif self.talk.enabled.get():
            label = f"Mic off · {CHORD} to talk"
        elif self.listener:
            label = "Listening locally. Speak to stop."
        elif self.stream:
            label = "Recording your request"
        elif self.voice_stop.get():
            label = "Mic will turn on during the task"
        else:
            label = "Microphone off"
        self.indicator.config(
            text=label,
            fg=MINT if self.listener or self.stream or self.talk.mic else "#516673",
        )

    def interrupted(self):
        return self.talk.interrupted() or (
            self.listener is not None and self.listener.interrupted()
        )

    def stop_if_interrupted(self):
        if self.talk.mic:
            # LiveVoice.poll owns a replacement utterance, including its audio.
            return self.talk.interrupted()
        if self.interrupted():
            self.reset(self.listener.message)
            return True
        return False

    def show(self, im, a=None):
        pic = preview(im, a)
        pic.thumbnail((600, 280))
        self.photo = tk.PhotoImage(master=self.r, data=png(pic), format="png")
        self.canvas.delete("all")
        self.canvas.create_image(300, 140, image=self.photo)

    def lock(self, on):
        for w in (
            self.task,
            self.mic,
            self.settings,
            self.toggle,
            self.talk.toggle,
            self.talk.hands_toggle,
        ):
            w.config(state="disabled" if on else "normal")

    def reset(self, msg=None):
        self.stop.config(state="normal")
        self.ticket += 1
        if self.talk.automatic:
            self.task.config(state="normal")
            self.task.delete(0, "end")
        self.talk.end()
        if not self.talk.enabled.get():
            self.talk.hands_free.set(False)
        self.r.deiconify()
        if self.listener is not None:
            listener, self.listener = self.listener, None
            listener.close()
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.chunks = []
        self.mic.config(text="Talk" if self.talk.enabled.get() else "Speak")
        self.update_indicator()
        self.action = None
        self.history = []
        self.lock(False)
        self.go.config(state="normal", text="Start" if self.live else "Try example")
        if self.live and self.talk.hands_free.get() and self.planner is None:
            self.task.config(state="disabled")
            self.go.config(state="disabled")
            self.canvas.delete("all")
            self.canvas.create_text(
                300, 104, text="Hands-free voice", font=("Arial", 21, "bold"), fill=INK
            )
            self.canvas.create_text(
                300,
                172,
                text=f"Open a document in {hands_free.editor_name()}.\n"
                f"Press {CHORD} and say “Type hello world”.\n"
                "Pause, then say “Click File” or “stop”.",
                justify="center",
                font=("Arial", 13),
                fill=INK,
            )
            self.status.config(
                text=msg or "Local commands only. Connect a model for other requests."
            )
            return
        if self.live:
            self.canvas.delete("all")
            self.canvas.create_text(
                300,
                140,
                text="Open the app you want to use.\nAfter Start, you have 3 seconds to focus it.",
                justify="center",
                font=("Arial", 14),
                fill=INK,
            )
            self.status.config(
                text=msg
                or (
                    "Name each control in order. Local OCR reads your screen. Only your request goes to the model."
                    if getattr(self.planner, "labels", False)
                    else "Each step shares screen data with the selected provider. Close private windows."
                )
            )
        else:
            self.task.delete(0, "end")
            self.task.insert(0, EXAMPLE)
            self.show(sample(0))
            self.status.config(
                text=msg
                or "Try two guided clicks here, or connect a model to use your desktop."
            )

    def configure(self):
        w = tk.Toplevel(self.r)
        w.title("Connect a model")
        w.configure(bg=BG, padx=20, pady=16)
        w.transient(self.r)
        w.grab_set()
        provider = tk.StringVar(
            value="Custom" if PROVIDERS["Custom"][0] else "Ollama (local)"
        )
        pick = ttk.Combobox(
            w, values=list(PROVIDERS), textvariable=provider, state="readonly", width=36
        )
        pick.pack(fill="x")
        fields = []
        for name in ("API base URL", "Model name", "API key (held in memory only)"):
            tk.Label(w, text=name, bg=BG, fg=INK).pack(anchor="w", pady=(10, 3))
            e = ttk.Entry(w, width=44, show="*" if "key" in name else "")
            e.pack(fill="x")
            fields.append(e)

        def preset(*_):
            for e, value in zip(fields, (*PROVIDERS[provider.get()], "")):
                e.delete(0, "end")
                e.insert(0, value)

        preset()
        pick.bind("<<ComboboxSelected>>", preset)
        tk.Label(w, text="What the model sees", bg=BG, fg=INK).pack(
            anchor="w", pady=(10, 3)
        )
        mode = ttk.Combobox(
            w,
            values=[
                "Screen image",
                "Screen text (Tesseract)",
                "Task only (match labels locally)",
            ],
            state="readonly",
        )
        mode.current(0)
        mode.pack(fill="x")
        info = tk.Label(
            w,
            text="Local use needs Ollama running with the chosen model.\nRemote providers receive screen data and task history.",
            bg=BG,
            fg=INK,
            justify="left",
        )
        info.pack(anchor="w", pady=6)

        def describe_mode(*_):
            info.config(
                text=[
                    "Choose a vision model. It receives screenshots,\nyour request and previous actions.",
                    "Local Tesseract is required. Your model receives\nscreen text, your request and previous actions.",
                    "Requires Tesseract. Name each button in order.\nOnly your request goes to the model.",
                ][mode.current()]
            )

        def provider_changed(*_):
            mode.current(2 if provider.get() == "llama.cpp (local)" else 0)
            describe_mode()

        mode.bind("<<ComboboxSelected>>", describe_mode)
        pick.bind("<<ComboboxSelected>>", provider_changed, add="+")

        def switch(live):
            url, model, key = [e.get().strip() for e in fields]
            if live and (not model or not url):
                info.config(text="Enter a URL and model name.")
                return
            self.planner = (
                Planner(
                    url,
                    model,
                    key,
                    text_only=mode.current() == 1,
                    labels=mode.current() == 2,
                )
                if live
                else None
            )
            self.connected(model if live else None)
            w.destroy()

        button(w, "Use desktop", lambda: switch(True), True).pack(side="right")
        button(w, "Practice", lambda: switch(False)).pack(side="left")

    def connected(self, name):
        self.live = bool(name)
        if self.talk.enabled.get():
            self.talk.disable()
        if self.live:
            self.talk.toggle.pack(side="left", padx=8)
        else:
            self.talk.toggle.pack_forget()
        self.settings.config(text="Settings" if name else "Connect model")
        self.mode.config(text="  DESKTOP  " if name else "  PRACTICE  ")
        self.note.config(text=name[:28] if name else "No screen or model access")
        self.task.delete(0, "end")
        self.reset()

    def work(self, fn, callback):
        ticket = self.ticket
        self.go.config(state="disabled")
        self.lock(True)

        def run():
            try:
                result = fn()
            except Exception as exc:
                result = exc
            self.events.put((ticket, callback, result))

        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        self.talk.poll()
        self.stop_if_interrupted()
        while not self.events.empty():
            t, fn, result = self.events.get()
            if self.ticket != t or self.talk.interrupted():
                continue
            if isinstance(result, Exception):
                self.reset(str(result)[:220])
            else:
                fn(result)
        if self.poll_id is not None:
            self.r.after_cancel(self.poll_id)
        self.poll_id = self.r.after(40, self.poll)

    def ensure_voice(self):
        if (
            not getattr(sys, "frozen", False)
            and sys.prefix != sys.base_prefix
            and any(
                importlib.util.find_spec(name) is None
                for name in ("sounddevice", "faster_whisper", "numpy", "webrtcvad")
            )
        ):
            if not messagebox.askyesno(
                "Set up voice",
                "Download the optional voice packages into this virtual environment? First transcription also downloads Whisper base. Linux needs PortAudio.",
            ):
                return False

            def install():
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "pip",
                        "install",
                        "sounddevice>=0.5",
                        "faster-whisper>=1.1",
                        "numpy>=1.26",
                        "webrtcvad-wheels>=2.0.14,<3",
                    ],
                    check=False,
                    timeout=600,
                )
                if result.returncode:
                    raise ValueError(
                        "Voice setup failed. Check the internet connection and see README."
                    )

            self.status.config(
                text="Installing voice packages. This can take a few minutes."
            )
            self.stop.config(state="disabled")
            self.work(
                install,
                lambda _: self.reset(
                    "Voice installed. Select Live voice, Speak or Stop when I speak."
                ),
            )
            return False
        return True

    def load_whisper(self):
        if self.voice_model is None:
            _, _, Model = audio()
            self.voice_model = Model("base", device="cpu", compute_type="int8")

    def prepare_voice(self):
        with self.model_lock:
            self.load_whisper()

    def transcribe(self, samples, *, live=False, cancelled=lambda: False):
        # Only one loading/decoding job at a time, including after a correction.
        with self.model_lock:
            if cancelled():
                return ""
            self.load_whisper()
            if cancelled():
                return ""
            segments, _ = self.voice_model.transcribe(
                samples,
                vad_filter=not live,
                beam_size=1 if live else 5,
                **(
                    {
                        "temperature": 0.0,
                        "without_timestamps": True,
                        "condition_on_previous_text": False,
                    }
                    if live
                    else {}
                ),
            )
            return "".join(s.text for s in segments).strip()

    def transcribe_live(self, pcm, cancelled):
        _, np, _ = audio()
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        return self.transcribe(samples, live=True, cancelled=cancelled)

    def record(self):
        if self.talk.enabled.get():
            self.talk.start()
            return
        if not self.live:
            self.status.config(
                text="Connect a model to dictate your own task. Practice uses the example below."
            )
            return
        if not self.ensure_voice():
            return
        if self.stream is None:
            try:
                sd, _, _ = audio()
                chunks = []
                self.stream = sd.InputStream(
                    samplerate=16000,
                    channels=1,
                    callback=lambda data, *_: chunks.append(data.copy()),
                )
                self.stream.start()
                self.update_indicator()
                self.toggle.config(state="disabled")
                self.talk.toggle.config(state="disabled")
                self.talk.hands_toggle.config(state="disabled")
                self.chunks = chunks
                self.mic.config(text="Finish")
                self.go.config(state="disabled")
                self.settings.config(state="disabled")
                self.status.config(
                    text="Listening locally for up to 30 seconds. Select Finish when ready."
                )
                stream = self.stream
                self.r.after(
                    30000, lambda: self.record() if self.stream is stream else None
                )
            except Exception as e:
                self.reset(str(e))
        else:
            self.stream.close()
            self.stream = None
            self.update_indicator()
            self.mic.config(text="Speak")
            self.status.config(
                text="Transcribing locally... First use downloads Whisper base."
            )
            chunks, self.chunks = self.chunks, []

            def transcribe():
                _, np, _ = audio()
                return self.transcribe(np.concatenate(chunks).flatten())

            def fill(s):
                self.reset(
                    "Check the transcript before starting."
                    if s
                    else "No speech detected. Try again."
                )
                self.task.delete(0, "end")
                self.task.insert(0, s)

            self.work(transcribe, fill)

    def local_command(self, text, action):
        """Local voice commands use the same fresh-screen and stop checks as review."""
        talk = self.talk
        if not talk.mic or not talk.automatic or talk.interrupted():
            return
        if self.desktop is None:
            self.desktop = Desktop()
        im = self.desktop.capture()
        if talk.interrupted():
            return
        editor = talk.editor
        scrolling = action["op"] == "scroll"
        direct = (
            action
            if scrolling
            else hands_free.resolve(editor, action, self.desktop.original, im.size)
        )
        if not direct:
            if action["op"] == "menu":
                if self.planner:
                    talk.plan(text)
                else:
                    talk.listen_again("No matching editor menu")
                return
            # Review the literal request locally, including sensitive dictation.
            # Never send it to a provider to obtain a second interpretation.
            talk.single_review = True
            self.task.config(state="normal")
            self.task.delete(0, "end")
            self.task.insert(0, text)
            self.review((im, action))
            return

        def cancelled():
            if talk.interrupted():
                return True
            talk.check_focus()
            if (
                not scrolling
                and hands_free.resolve(editor, action, self.desktop.original, im.size)
                != direct
            ):
                raise ValueError(
                    "Editor or focus changed. Stopped before the next input."
                )
            return talk.interrupted()

        self.desktop.commit(im, direct, cancelled)
        if scrolling:
            label = "Scrolled"
        elif action["op"] == "menu":
            label = action["name"] + " menu"
        elif action["op"] == "type":
            label = "Text inserted"
        elif action["key"] == "escape":
            label = "Menu dismissed"
        else:
            label = action["key"].title()
        talk.listen_again(label)

    def advance(self):
        if self.stop_if_interrupted():
            return
        if self.live and not self.task.get().strip():
            self.status.config(text="Type or speak a task first.")
            return
        if not self.live and self.task.get() != EXAMPLE:
            self.status.config(
                text="Practice runs the example only. Connect a model for your own task."
            )
            return
        if not self.talk.mic and self.voice_stop.get() and self.listener is None:
            try:
                self.listener = VoiceStop.start()
                self.update_indicator()
            except Exception as exc:
                self.reset(str(exc))
                return
        if not self.live:
            n = len(self.history)
            if self.action:
                self.history.append(self.action)
                n += 1
            if n == 2:
                self.reset("Checklist complete. Connect a model to try your own task.")
                self.show(sample(2))
                return
            self.review((sample(n), {"op": "click", "x": 206, "y": 305 + n * 69}))
            return
        task = self.task.get().strip()
        self.lock(True)
        self.go.config(state="disabled")
        a = self.action
        self.action = None
        ticket = self.ticket
        self.talk.show_target()
        mic, epoch = self.talk.mic, self.talk.epoch
        direct = scroll_request(task) if mic and not a and not self.history else None
        if mic:
            try:
                self.talk.prepare()
            except ValueError as exc:
                self.reset(str(exc))
                return

        def cancelled():
            if self.interrupted():
                return True
            if mic:
                self.talk.check_focus()
            return False

        def observe():
            if ticket != self.ticket or self.stop_if_interrupted():
                return
            try:
                if cancelled():
                    return
                if self.desktop is None:
                    self.desktop = Desktop()
                if direct:
                    im = self.desktop.capture()
                    self.desktop.commit(im, direct, cancelled)
                    if not self.interrupted():
                        self.reset("Scrolled. Press the shortcut for another task.")
                elif a:
                    self.desktop.commit(self.im, a, cancelled)
                    if mic and self.talk.single_review:
                        self.talk.listen_again("Step complete")
                        return
                    self.history.append(a)
                    if len(self.history) >= 12:
                        self.reset("Stopped at the 12-action limit.")
                        return
                    self.r.after(450, observe_next)
                else:
                    observe_next()
            except Exception as e:
                if not self.stop_if_interrupted():
                    self.reset(str(e))

        def observe_next():
            if ticket != self.ticket or self.stop_if_interrupted():
                return
            try:
                if cancelled():
                    return
                im = self.desktop.capture()
                if cancelled():
                    return
            except Exception as e:
                if not self.stop_if_interrupted():
                    self.reset(str(e))
                return
            if mic:
                self.talk.hint("Finding the next step… Speak to redirect")
            else:
                self.r.deiconify()
                self.show(im)
                self.status.config(text="Finding the next step...")
            planner = self.planner
            history = list(self.history)
            watcher = self.listener

            def plan():
                if (watcher is not None and watcher.stopped.is_set()) or (
                    mic and (mic.interrupted(epoch) or self.talk.cancelled.is_set())
                ):
                    raise InterruptedError("Stopped")
                return im, planner.step(task, im, history)

            self.work(plan, self.review)

        delay = (500 if a else 200) if mic else (1100 if a else 3000)
        self.r.after(delay, observe)

    def review(self, result):
        if self.stop_if_interrupted():
            return
        self.im, a = result
        if self.talk.automatic and a["op"] in ("ask", "done"):
            # No model text becomes an instruction or an automatic action.
            self.talk.listen_again(
                "Check the result" if self.history else "Try one command at a time"
            )
            return
        if self.talk.mic:
            self.talk.hide()
            self.r.deiconify()
            self.r.lift()
        if a["op"] in ("done", "ask"):
            self.reset(
                ("Model reports - " if a["op"] == "done" else "Model asks - ")
                + a["text"]
            )
            self.show(self.im)
            return
        self.lock(True)
        self.action = a
        self.show(self.im, a)
        self.status.config(
            text="Review step " + str(len(self.history) + 1) + "   |   " + describe(a)
        )
        self.go.config(text="Approve once", state="normal")


def describe(a):
    if a["op"] == "click":
        return f"Click the red target at ({a['x']}, {a['y']})"
    if a["op"] == "type":
        return "Type " + repr(a["text"])
    if a["op"] == "key":
        return "Press " + a["key"]
    return "Scroll " + str(abs(a["dy"])) + (" up" if a["dy"] > 0 else " down")


def self_test():
    """Headless installer check. Never open a microphone or contact a provider."""
    import webrtcvad

    from .voice import SAMPLES

    sd, np, model = audio()
    if not sd.get_portaudio_version() or not model or not np:
        raise RuntimeError("Voice libraries unavailable")
    if webrtcvad.Vad(2).is_speech(bytes(SAMPLES * 2), 16000):
        raise RuntimeError("Silence classified as speech")
    sample(0).load()
    print("Glidepad self-test passed")


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    app = App(root)
    if sys.argv[1:] == ["--test-practice"]:
        try:
            for _ in range(3):
                root.update()
                app.go.invoke()
            if app.desktop is not None or "complete" not in app.status["text"]:
                raise RuntimeError("Practice task failed")
            print("Practice task passed")
            from .smoke import check_live_voice

            check_live_voice(app, sample(0))
        finally:
            root.destroy()
        return
    if "--adapter" in sys.argv:
        command = sys.argv[sys.argv.index("--adapter") + 1 :]
        if not command:
            raise SystemExit("Provide an executable after --adapter")
        app.planner = Planner("", "external", command=tuple(command))
        app.connected("External adapter")
    root.mainloop()


if __name__ == "__main__":
    main()
