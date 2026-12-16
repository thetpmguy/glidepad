import os
import importlib.util
import subprocess
from tkinter import messagebox
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageFont

from .core import Desktop, Planner, png, preview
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
        r.protocol("WM_DELETE_WINDOW", self.close)
        self.reset()
        self.poll()

    def close(self):
        self.reset()
        self.r.destroy()

    def on_toggle(self):
        if self.voice_stop.get() and not self.ensure_voice():
            self.voice_stop.set(False)
        self.update_indicator()

    def update_indicator(self):
        if self.listener:
            label = "Listening locally. Speak to stop."
        elif self.stream:
            label = "Recording your request"
        elif self.voice_stop.get():
            label = "Mic will turn on during the task"
        else:
            label = "Microphone off"
        self.indicator.config(
            text=label, fg=MINT if self.listener or self.stream else "#516673"
        )

    def interrupted(self):
        return self.listener is not None and self.listener.interrupted()

    def stop_if_interrupted(self):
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
        for w in (self.task, self.mic, self.settings, self.toggle):
            w.config(state="disabled" if on else "normal")

    def reset(self, msg=None):
        self.stop.config(state="normal")
        self.ticket += 1
        self.r.deiconify()
        if self.listener is not None:
            listener, self.listener = self.listener, None
            listener.close()
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.chunks = []
        self.mic.config(text="Speak")
        self.update_indicator()
        self.action = None
        self.history = []
        self.lock(False)
        self.go.config(state="normal", text="Start" if self.live else "Try example")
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
        self.stop_if_interrupted()
        while not self.events.empty():
            t, fn, result = self.events.get()
            if self.ticket != t:
                continue
            if isinstance(result, Exception):
                self.reset(str(result)[:220])
            else:
                fn(result)
        self.r.after(50, self.poll)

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
                    "Voice installed. Select Speak or enable voice stop."
                ),
            )
            return False
        return True

    def record(self):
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
                _, np, Model = audio()
                if self.voice_model is None:
                    self.voice_model = Model("base", device="cpu", compute_type="int8")
                segments, _ = self.voice_model.transcribe(
                    np.concatenate(chunks).flatten(), vad_filter=True
                )
                return "".join(s.text for s in segments).strip()

            def fill(s):
                self.reset(
                    "Check the transcript before starting."
                    if s
                    else "No speech detected. Try again."
                )
                self.task.delete(0, "end")
                self.task.insert(0, s)

            self.work(transcribe, fill)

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
        if self.voice_stop.get() and self.listener is None:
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
        self.r.withdraw()

        def observe():
            if ticket != self.ticket or self.stop_if_interrupted():
                return
            try:
                if self.desktop is None:
                    self.desktop = Desktop()
                if a:
                    self.desktop.commit(self.im, a, self.interrupted)
                    self.history.append(a)
                    if len(self.history) >= 12:
                        self.reset("Stopped at the 12-action limit.")
                        return
                    self.r.after(450, observe_next)
                else:
                    observe_next()
            except Exception as e:
                self.reset(str(e))

        def observe_next():
            if ticket != self.ticket or self.stop_if_interrupted():
                return
            try:
                im = self.desktop.capture()
            except Exception as e:
                self.reset(str(e))
                return
            if self.stop_if_interrupted():
                return
            self.r.deiconify()
            self.show(im)
            self.status.config(text="Finding the next step...")
            planner = self.planner
            history = list(self.history)
            watcher = self.listener

            def plan():
                if watcher is not None and watcher.stopped.is_set():
                    raise InterruptedError("Stopped")
                return im, planner.step(task, im, history)

            self.work(plan, self.review)

        self.r.after(1100 if a else 3000, observe)

    def review(self, result):
        self.im, a = result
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
