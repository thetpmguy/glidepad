"""Offline GUI check for installed builds. No devices, model or shortcuts."""

import time
from types import SimpleNamespace

from .live_mic import LiveMic


def check_live_voice(app, image):
    app.connected("Offline test")
    app.planner = SimpleNamespace(step=lambda *_: {"op": "click", "x": 20, "y": 30})
    app.desktop = SimpleNamespace(capture=lambda: image)
    app.transcribe_live = lambda *_: "Click File"
    voice = app.talk
    voice.enabled.set(True)
    voice.cancelled.clear()
    voice.deadline = time.monotonic() + 10
    voice.target = SimpleNamespace(restore=lambda: True, is_current=lambda: True)
    mic = voice.mic = LiveMic(None)
    try:
        mic.epoch = 1
        mic.events.put(("speech", 1, None))
        mic.events.put(("utterance", 1, b"synthetic"))
        while time.monotonic() < voice.deadline and voice.mic and not app.action:
            app.r.update()
            time.sleep(0.01)
        if not app.action or app.go["text"] != "Approve once":
            raise RuntimeError("Live voice did not wait for approval")
        mic.epoch = 2
        mic.events.put(("speech", 2, None))
        voice.poll()
        if app.action or app.go["state"] != "disabled":
            raise RuntimeError("Live voice did not interrupt the old request")
        print("Live voice simulation passed")

        committed = []
        app.desktop.original = image.size
        app.desktop.commit = lambda _, action, guard: (
            None if guard() else committed.append(action)
        )
        voice.automatic = True
        voice.editor = SimpleNamespace(allows=lambda _: True)
        voice.recognized("Please type hello")
        while time.monotonic() < voice.deadline and voice.mic and not committed:
            app.r.update()
            time.sleep(0.01)
        if committed != [{"op": "type", "text": "hello"}] or voice.mic is not mic:
            raise RuntimeError("Hands-free typing did not keep listening")
        voice.recognized("Press Enter")
        while time.monotonic() < voice.deadline and voice.mic and not app.action:
            app.r.update()
            time.sleep(0.01)
        if app.action != {"op": "key", "key": "enter"} or len(committed) != 1:
            raise RuntimeError("Hands-free Enter did not wait for review")
        voice.recognized("Stop")
        if voice.mic or app.action or len(committed) != 1:
            raise RuntimeError("Stop did not cancel the pending step")
        print("Hands-free simulation passed")
    finally:
        app.reset()
