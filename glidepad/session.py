"""Own one floating desktop conversation. Only this module authorizes bar input."""

import importlib.util
import queue
import re
import subprocess
import sys
import threading
import time
from tkinter import messagebox

from . import hands_free, local_guide, local_keys, preferences
from .bar import Bar
from .core import GUIDANCE, POINTER_OPS, Desktop, Planner, validate
from .guidance import Guidance
from .live import APPROVAL, is_literal, is_stop, phrase, scroll_request
from .live_mic import LiveMic
from .mac_target import Target
from .shortcut import Shortcut
from .speech import Speech
from .streaming import Stream


def describe(a):
    op = a["op"]
    if op == "key":
        return f"Press {a['key'].title()}"
    if op == "hotkey":
        return "Press " + "+".join(key.title() for key in a["keys"])
    if op == "type":
        return f"Type “{a['text']}”"
    if op == "scroll":
        return f"Scroll {'up' if a['dy'] > 0 else 'down'} by {abs(a['dy'])}"
    label = op.capitalize().replace("_", " ") + f" at ({a['x']}, {a['y']})"
    if op == "drag":
        label += f" to ({a['to_x']}, {a['to_y']})"
    return label


def recolor(command):
    change = re.fullmatch(
        r"(?:please )?(?:make|change|set) (?:the )?(?:color (?:of|for) (?:the )?)?"
        r"(background|text|writing|arrow)(?: of (?:the )?(?:text|note))?(?: color)? (?:to )?([a-z]+)",
        command,
    )
    colors = {
        "black": "#151619",
        "white": "#ffffff",
        "green": "#168049",
        "yellow": "#ffe682",
        "red": "#c52236",
        "blue": "#136fea",
        "purple": "#6645d5",
        "pink": "#ffb4cc",
        "orange": "#ff9944",
    }
    if change and change[2] in colors:
        return {
            "background" if change[1] == "background" else "foreground": colors[
                change[2]
            ]
        }


class Session:
    def __init__(self, root, args=()):
        self.root = root
        self.prefs = preferences.Preferences()
        self.stream_command = ()
        self.testing = list(args) == ["--test-bar"]
        if args and not self.testing:
            if args[0] not in ("--adapter", "--stream-adapter") or len(args) < 2:
                raise SystemExit(
                    "Use --practice, --adapter PROGRAM or --stream-adapter PROGRAM"
                )
            if args[0] == "--stream-adapter":
                self.stream_command = tuple(args[1:])
            self.prefs.planner = Planner(
                "", "External adapter", command=tuple(args[1:]), interactive=True
            )
        self.desktop = self.target = self.editor = None
        self.guide = Guidance(root)
        self.mic = self.stream = self.shortcut = self.dialog = None
        self.speech = Speech()
        self.hearing = self.partial_busy = self.waiting = False
        self.epoch = self.samples = self.deadline = self.last_escape = 0
        self.partial_text = ""
        self.ticket = 0
        self.delays = set()
        self.events = queue.Queue()
        self.halt = threading.Event()
        self.toggle = threading.Event()
        self.user_input = threading.Event()
        self.pending = None
        self.model_task = False
        self.context = []
        self.history = []
        self.task = ""
        self.last_label = None
        self.authed = self.voice_allowed = self.testing
        self.closed = False
        self.bar = Bar(root, self)
        self.bar.show()
        if not self.testing:
            self.welcome()
        self.timer = root.after(35, self.poll)

    def welcome(self):
        text = (
            "Glidepad\nType a request or select the mic. Try “Point to File” or “Type hello”. "
            "Enable the shortcut to open this bar over an app. Desktop requests "
            "use the visible screen. You review each input by default."
        )
        if self.stream_command:
            text += (
                "\nYour stream adapter receives live screen frames, speech audio, "
                "transcripts and history during requests. Only enable a trusted program."
            )
        elif self.prefs.planner and self.prefs.planner.command:
            text += "\nYour adapter receives the screen, request and previous steps."
        elif self.prefs.planner:
            text += (
                "\nOnly your request is shared with the model."
                if self.prefs.planner.labels
                else "\nYour model receives the request, selected screen data, instructions and recent conversation."
            )
        self.bar.message(
            text,
            [
                ("Enable", self.enable),
                ("Settings", self.settings),
                ("Quit", self.close),
            ],
        )

    def enable(self):
        if self.shortcut:
            self.shortcut.close()
            self.shortcut = None
        self.authed = True
        self.release_focus()
        try:
            self.shortcut = Shortcut.start(
                self.toggle.set, self.escape, self.prefs.shortcut, self.user_input.set
            )
        except ValueError as exc:
            self.bar.message(
                str(exc), [("Settings", self.settings), ("Quit", self.close)]
            )
            return
        self.bar.message(
            f"Click the field to type or select the mic. Press {self.prefs.shortcut} to hide or reopen it. "
            "Hover over the bar for settings.",
            [("Got it", self.bar.message)],
        )

    def escape(self):
        # On the global listener thread. No keystrokes are stored.
        now = time.monotonic()
        if now - self.last_escape <= 1:
            self.halt.set()
            self.last_escape = 0
        else:
            self.last_escape = now

    def menu(self, x, y):
        from tkinter import Menu

        actions = Menu(self.root, tearoff=False)
        actions.add_command(label="Settings...", command=self.settings)
        actions.add_command(label="New conversation", command=self.stop)
        actions.add_separator()
        actions.add_command(label="Minimize", command=self.minimize)
        actions.add_command(label="Quit Glidepad", command=self.close)
        try:
            actions.tk_popup(x, y)
        finally:
            actions.grab_release()

    def settings(self):
        if self.dialog:
            self.dialog.lift()
            return
        self.stop()

        def save(prefs):
            self.prefs = prefs
            if self.authed:
                self.enable()

        def dismissed():
            self.dialog = None
            if not self.authed:
                self.welcome()

        self.dialog = preferences.show(self.root, self.prefs, save, dismissed)

    def remember(self):
        # The field can be focused again while a task or a review is pending.
        # Do not silently rebind such a task to a newly selected document.
        if self.pending or self.waiting or self.mic:
            return
        try:
            target = Target.remember()
            if target:
                if self.target and not self.target.is_current():
                    self.clear_context()
                self.target = target
                self.editor = hands_free.current_editor()
        except ValueError:
            self.clear_context()

    def release_focus(self):
        if self.target:
            try:
                return self.target.restore()
            except ValueError:
                return False
        return False

    def clear_context(self):
        self.context.clear()
        self.last_label = self.editor = self.target = None

    def minimize(self):
        self.stop()
        if self.shortcut and self.shortcut.active():
            self.bar.hide()
        else:
            self.bar.message(
                "Enable a keyboard shortcut before minimizing.",
                [("Enable", self.enable), ("Quit", self.close)],
            )

    def _close_stream(self):
        if self.stream:
            self.stream.close()
            self.stream = None

    def invalidate(self, *, keep_stream=False, keep_guide=False):
        # Keep a correction tied to the unfinished model request, without
        # turning an old proposal or a private local command into new consent.
        if self.model_task:
            self.context = (
                self.context
                + [
                    {
                        "request": self.task,
                        "status": "interrupted",
                        "executed": self.history,
                    }
                ]
            )[-6:]
            self.model_task = False
        for job in self.delays:
            self.root.after_cancel(job)
        self.delays.clear()
        self.ticket += 1
        if not keep_stream:
            self._close_stream()
        self.hearing = self.partial_busy = self.waiting = False
        self.pending = None
        self.history = []
        self.task = ""
        if not keep_guide:
            self.guide.clear()
        self.bar.message()

    def editing(self):
        if self.waiting or self.pending or self.hearing:
            self.invalidate()
            self.bar.show()
            self.state()

    def mute(self):
        if self.mic:
            mic, self.mic = self.mic, None
            mic.close()
        self.hearing = False
        self.epoch = 0

    def state(self, prompt=""):
        self.bar.render(
            prompt=prompt,
            busy=bool(self.mic or self.pending or self.waiting),
            voice=self.mic is not None,
        )

    def stop(self, reason=""):
        self.halt.clear()
        self.invalidate()
        self.mute()
        self.release_focus()
        self.clear_context()
        self.state()
        self.bar.show()
        if not self.authed:
            self.welcome()
        if reason:
            self.bar.message(
                reason, [("Dismiss", self.bar.message), ("Settings", self.settings)]
            )

    def close(self):
        self.closed = True
        self.root.after_cancel(self.timer)
        self.stop()
        if self.shortcut:
            self.shortcut.close()
        self.root.destroy()

    def guarded(self, fn):
        try:
            fn()
        except Exception as exc:
            if not self.interrupted():
                self.stop(str(exc)[:260] or "Task stopped. Check the active app.")

    def delayed(self, delay, fn):
        ticket = self.ticket

        def run():
            self.delays.discard(job)
            if ticket == self.ticket and not self.interrupted():
                self.guarded(fn)

        job = self.root.after(delay, run)
        self.delays.add(job)

    def work(self, fn, callback):
        ticket = self.ticket

        def run():
            try:
                result = fn()
            except Exception as exc:
                result = exc
            self.events.put((ticket, callback, result))

        threading.Thread(target=run, daemon=True).start()

    def interrupted(self):
        return (
            self.halt.is_set()
            or self.toggle.is_set()
            or bool(
                self.mic
                and (
                    self.mic.interrupted(self.epoch)
                    or time.monotonic() >= self.deadline
                )
            )
        )

    def poll(self):
        self.guarded(self._tick)
        if not self.closed:
            self.timer = self.root.after(35, self.poll)

    def _tick(self):
        if self.halt.is_set():
            self.stop()
        if self.shortcut and not self.shortcut.active():
            self.shortcut.close()
            self.shortcut = None
            self.stop(
                "Shortcut unavailable. Check permissions and enable it in Settings."
            )
        if self.toggle.is_set():
            self.toggle.clear()
            if not self.dialog:
                if self.bar.hidden and not self.waiting:
                    self.bar.activate()
                else:
                    self.minimize()
        if self.mic:
            self._hear()
        if self.stream and not self.interrupted() and (self.hearing or self.requested):
            self._pump()
        while not self.events.empty():
            ticket, callback, result = self.events.get()
            if ticket != self.ticket or self.interrupted():
                continue
            if isinstance(result, Exception):
                raise result
            callback(result)

    def voice(self):
        if not self.authed:
            self.welcome()
            return
        if self.waiting and not self.mic and not self.task:
            return
        if self.mic:
            if self.hearing or (self.waiting and not self.task):
                self.invalidate()
                self.bar.show()
            self.mute()
            self.state()
            return
        self.remember()
        if not self.voice_allowed:
            notice = (
                "Use your microphone for up to two minutes? Speech is transcribed locally. "
                "First use downloads the voice packages and model. Nearby voices can trigger requests."
            )
            if self.stream_command:
                notice += " Your adapter receives speech audio and live screen frames."
            elif self.prefs.planner:
                notice += " Model requests share transcripts and the screen data selected in Settings."
            if not messagebox.askokcancel("Enable voice", notice, parent=self.root):
                return
            self.voice_allowed = True
        if self.speech.voice_model is not None:
            self.guarded(self._listen)
            return
        self.invalidate()
        self.waiting = True
        self.state("Preparing voice · Mic off")

        def prepare():
            if (
                not getattr(sys, "frozen", False)
                and sys.prefix != sys.base_prefix
                and any(
                    importlib.util.find_spec(name) is None
                    for name in ("sounddevice", "webrtcvad", "faster_whisper", "numpy")
                )
            ):
                subprocess.run(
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
                    check=True,
                    timeout=600,
                )
            self.speech.prepare_voice()

        def ready(_):
            self.waiting = False
            self._listen()

        self.work(prepare, ready)

    def _listen(self):
        if self.mic:
            return
        if not self.target:
            self.remember()
        if not self.release_focus():
            self.stop("Select a document first, then click the microphone.")
            return
        self.speech.local_commands = self.prefs.planner is None
        self.mic = LiveMic.start()
        self.mic.streaming = bool(self.stream_command)
        self.deadline = time.monotonic() + 120
        self.epoch = 0
        if not self.pending:
            self.bar.message()
        self.state()

    def _hear(self):
        mic = self.mic
        if time.monotonic() >= self.deadline:
            self.stop(
                "Listening ended after two minutes. Select the mic again to resume."
            )
            return
        mic.interrupted(self.epoch)
        while not mic.events.empty():
            kind, epoch, data = mic.events.get_nowait()
            if kind == "error":
                self.stop(data)
                return
            if epoch != mic.epoch:
                continue
            if kind == "speech":
                self.epoch = epoch
                self.invalidate(keep_guide=self.pending is None)
                self.hearing = True
                self.partial_text = ""
                self.samples = 0
                self.bar.show()
                self.state("Listening...")
                if self.stream_command:
                    self._open_stream()
            elif kind == "utterance" and self.hearing:
                if self.stream:
                    self._audio()
                self.hearing = False
                self.waiting = True
                self.state(self.partial_text or "Understanding...")
                self._decode(data, False)
        if self.hearing and not self.partial_busy:
            partial = mic.partial(self.epoch, self.samples)
            if partial:
                self.samples, pcm = partial
                self.partial_busy = True
                self._decode(pcm, True)

    def _decode(self, pcm, partial):
        mic, epoch, ticket = self.mic, self.epoch, self.ticket

        def decode():
            return self.speech.transcribe_live(
                pcm,
                lambda: (
                    mic.interrupted(epoch)
                    or ticket != self.ticket
                    or (partial and not self.hearing)
                ),
            )

        def received(text):
            if partial:
                self.partial_busy = False
                if self.hearing and text:
                    self.partial_text = text
                    self.state(text)
                    self._preview_guide(text)
                return
            self.waiting = False
            if text:
                self.submit(
                    re.sub(
                        r"^((?:please,? )?(?:click|show|type|press|open)), +",
                        r"\1 ",
                        text,
                        flags=re.IGNORECASE,
                    ),
                    spoken=True,
                )
            else:
                self._close_stream()
                self.state("Try speaking again")

        self.work(decode, received)

    def _preview_guide(self, text):
        """A partial can point at a verified menu, never click or call a model."""
        query = local_guide.parse(text)
        if (
            not query
            or query[0] not in ("point", "highlight")
            or not self.editor
            or not hands_free.MENU.fullmatch("open " + query[1].casefold())
            or not self.target
            or not self.target.is_current()
        ):
            return
        screen = (self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        coords = self.editor.menu_point(query[1])
        if not coords or self.interrupted() or not self.hearing:
            return
        x, y = coords
        action = {"op": "point", "x": x, "y": y, "text": query[1]}
        if all(type(v) is int and 0 <= v < n for v, n in zip(coords, screen)):
            self.guide.show(action, screen)

    def _focus(self):
        if not self.target or not self.target.is_current():
            raise ValueError(
                "The active app changed. Focus the intended window and try again."
            )

    def _open_stream(self):
        if self.stream is None:
            self._focus()
            self.desktop = self.desktop or Desktop()
            self.stream = Stream(self.stream_command)
            self.next_frame = 0
            self.requested = False

    def _audio(self):
        if self.mic:
            pcm = self.mic.drain(self.epoch)
            if pcm:
                self.stream.audio(pcm)

    def _pump(self):
        self._focus()
        self._audio()
        if self.requested:
            result = self.stream.poll()
            if result:
                self.requested = False
                self.propose(*result, model=True)
                return
        if (self.hearing or self.requested) and time.monotonic() >= self.next_frame:
            frame = self.desktop.capture()
            self._focus()
            if not self.interrupted():
                self.stream.frame(frame)
            self.next_frame = time.monotonic() + 0.35

    def submit(self, text, spoken=False):
        if not self.authed:
            self.bar.value.set(text)
            self.welcome()
            return
        text = " ".join(text.split()) if spoken else text.strip()
        command = phrase(text)
        if is_stop(text):
            self.stop()
            return
        if command in APPROVAL:
            self.invalidate()
            self.state()
            self.release_focus()
            self.bar.message(
                "Repeat your request, then use Approve once to confirm an input.",
                [("Cancel", self.stop)],
            )
            return
        if not spoken:
            self.remember()
        self.invalidate(keep_stream=spoken, keep_guide=self.pending is None)
        self.bar.show()
        if not text or len(text) > 2000 or not text.isprintable():
            self.stop("Use one line of up to 2,000 characters.")
            return
        if re.fullmatch(
            r"(?:please )?(?:clear|remove|dismiss|hide)(?: the)?(?: pointer| drawing| note| annotation| highlight| arrow| that| it)?",
            command,
        ):
            self.guide.clear()
            self.last_label = None
            self.finish()
            return
        colors = recolor(command)
        if colors and self.guide.recolor(**colors):
            self.finish()
            return
        if not self.target or not self.release_focus():
            self.stop(
                "Focus the app you want to use, then click the command bar or microphone."
            )
            return
        self.guide.clear()
        self.spoken = spoken
        self.task = text
        self.user_input.clear()
        self.waiting = True
        self.state("Working...")
        self.bar.hide()
        self.delayed(120, self._route)

    def _route(self):
        self._focus()
        text = self.task
        command = phrase(text)
        action = scroll_request(text) or hands_free.request(text)
        literal = is_literal(text)
        if literal and not action:
            self.finish("Dictation needs 1–300 printable characters after “Type”.")
            return
        if action and action["op"] == "type" and not self.spoken:
            # Preserve punctuation in explicitly typed instructions.
            exact = re.match(
                r"(?:please,? )?(?:type|write|insert) (.+)$", text, re.IGNORECASE
            )
            if exact:
                if len(exact[1]) > 300:
                    self.finish(
                        "Please split the text into lines under 300 characters."
                    )
                    return
                action["text"] = exact[1]
        direct = bool(action)
        action = action or local_keys.parse(text)
        query = local_guide.parse(text)
        if command in (
            "click it",
            "click that",
            "click there",
            "can you click it",
            "click on it",
        ):
            query = ("click", self.last_label) if self.last_label else None
        self.last_label = None
        self.desktop = self.desktop or Desktop()
        im = self.desktop.capture()
        self._focus()
        if self.interrupted():
            return
        if action:
            actual = None
            if direct:
                actual = (
                    action
                    if action["op"] == "scroll"
                    else hands_free.resolve(
                        self.editor, action, self.desktop.original, im.size
                    )
                )
            if actual and self.prefs.control and self.prefs.hands_free:
                self._close_stream()
                self._commit(im, actual, automatic=action)
                return
            if action["op"] == "menu":
                if not actual:
                    query = "click", action["name"]
                action = actual
            if action:
                self.propose(im, action)
                return
        if query and not self.stream_command:
            self.bar.show()
            self.state("Finding " + query[1] + "...")
            original = self.desktop.original

            def found(a):
                if a["op"] == "ask" and self.prefs.planner:
                    self.plan(im)
                    return
                if a["op"] in GUIDANCE:
                    self.last_label = query[1]
                self.propose(im, a)

            if self.editor and hands_free.MENU.fullmatch("open " + query[1].casefold()):
                found(local_guide.resolve(query, im, original, self.editor))
            else:
                self.work(lambda: local_guide.resolve(query, im, original), found)
            return
        if self.prefs.planner:
            self.plan(im)
        else:
            self.finish(
                "Try “Point to File”, “Click File”, “Select all” or “Type hello”. "
                "Connect a model in Settings for other requests.",
                options=True,
            )

    def plan(self, im):
        self._focus()
        self.model_task = True
        self.waiting = True
        self.state("Working...")
        self.bar.show()
        task, history, context = self.task, list(self.history), list(self.context)
        planner, instructions = self.prefs.planner, self.prefs.instructions
        if self.stream_command:
            self._open_stream()
            self.stream.frame(im)
            self.stream.request(task, history, context, instructions)
            self.next_frame = time.monotonic() + 0.35
            self.requested = True
            return
        ticket = self.ticket

        def ask():
            if ticket != self.ticket or self.interrupted():
                raise InterruptedError()
            return planner.step(
                task, im, history, context=context, instructions=instructions
            )

        self.work(ask, lambda a: self.propose(im, a, model=True))

    def propose(self, im, a, model=False):
        if self.interrupted():
            return
        self._focus()
        validate(a, im.size, interactive=True)
        op = a["op"]
        self.waiting = False
        self.bar.show()
        if op in GUIDANCE or op in ("ask", "done"):
            if model:
                self.context = (self.context + [{"request": self.task, "response": a}])[
                    -6:
                ]
            if op in GUIDANCE:
                self.guide.show(a, im.size)
                self.finish()
            else:
                self.finish(("Model · " if model else "") + a["text"])
            return
        if not self.prefs.control:
            self.finish(
                "Desktop input is off. Enable it in Settings to take this step.",
                options=True,
            )
            return
        if not model:
            self._close_stream()
        self.pending = im, a, model
        self.state("Review step")
        if op in POINTER_OPS:
            self.guide.show(a, im.size)
        ticket = self.ticket
        self.bar.message(
            describe(a),
            [("Approve once", lambda: self.approve(ticket)), ("Stop", self.stop)],
        )

    def approve(self, ticket=None):
        if (
            (ticket is not None and ticket != self.ticket)
            or not self.pending
            or self.interrupted()
        ):
            return
        im, a, model = self.pending
        self.pending = None
        self.waiting = True
        self.user_input.clear()
        self.guide.clear()
        self.bar.message()
        if not self.release_focus():
            self.stop("Active window changed. No input sent.")
            return
        self.bar.hide()
        self.delayed(160, lambda: self._commit(im, a, model=model))

    def _commit(self, im, a, model=False, automatic=None):
        self._focus()
        self.desktop.speed = self.prefs.speed
        if self.user_input.is_set():
            raise InterruptedError("Keyboard in use. Stopped for manual control.")
        initial = self.root.winfo_pointerxy()

        def cancel():
            if self.interrupted():
                return True
            self._focus()
            if a["op"] not in POINTER_OPS and self.root.winfo_pointerxy() != initial:
                raise InterruptedError("Pointer moved. Stopped for manual control.")
            if (
                automatic
                and automatic["op"] != "scroll"
                and hands_free.resolve(
                    self.editor, automatic, self.desktop.original, im.size
                )
                != a
            ):
                raise ValueError("The editor changed. Stopped before the next input.")
            return self.interrupted()

        self.desktop.commit(im, a, cancel)
        if self.interrupted():
            return
        if not model:
            self.finish()
            return
        self.history.append(a)
        if len(self.history) >= 12:
            self.stop("Stopped at the 12-action limit.")
            return

        def observe():
            self._focus()
            self.plan(self.desktop.capture())

        self.delayed(
            {"Deliberate": 680, "Balanced": 350, "Fast": 160}[self.prefs.speed], observe
        )

    def finish(self, text="", options=False):
        self.model_task = False
        self.waiting = False
        self.pending = None
        self.history = []
        self._close_stream()
        self.release_focus()
        self.bar.show()
        self.state()
        buttons = [("Dismiss", self.bar.message)]
        if options:
            buttons.append(("Settings", self.settings))
        self.bar.message(text, buttons if text else ())

    def smoke_test(self):
        """Probe the installed window without permission prompts or devices."""
        try:
            self.root.update()
            self.bar.value.set("Point to File")
            self.bar.render(busy=True)
            self.guide.show(
                {"op": "point", "text": "File", "x": 60, "y": 100}, (600, 400)
            )
            self.root.update()
            if not self.guide.visible or not self.bar.busy:
                raise RuntimeError("Unable to display a suggestion")
            self.stop()
            if self.guide.visible or self.bar.busy:
                raise RuntimeError("Stop left a stale suggestion")
            print("Floating bar passed")
        finally:
            self.close()
