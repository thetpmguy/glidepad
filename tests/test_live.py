"""Live voice integration. Fake microphone, transcription, provider and input."""

import gc
import os
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from glidepad.__main__ import App
from glidepad.live import LiveMic, Shortcut, Target, is_literal, is_stop, scroll_request

CLICK = {"op": "click", "x": 40, "y": 50}


class CommandTests(unittest.TestCase):
    def test_only_explicit_stops(self):
        for command in (
            "Stop!",
            "Stop. Stop.",
            "Please, stop listening.",
            "STOP—stop... Please cancel!",
            "Stop now, stop please.",
            "Never mind. Cancel the task.",
            "Glidepad stop.",
        ):
            self.assertTrue(is_stop(command), command)
        for command in (
            "",
            "...",
            "please",
            "type stop",
            "don't stop",
            "click the stop button",
            "stopwatch",
            "stop then send",
        ):
            self.assertFalse(is_stop(command), command)

    def test_literal_prefix_even_when_incomplete(self):
        for text in ("Type", "Please, write.", "INSERT " + "x" * 301):
            self.assertTrue(is_literal(text))
        for text in ("Typewriter", "Go to Insert", "Use write mode"):
            self.assertFalse(is_literal(text))

    def test_exact_requests_only(self):
        self.assertEqual(scroll_request("Please scroll up.")["dy"], 3)
        self.assertEqual(scroll_request("Scroll DOWN!")["dy"], -3)
        for text in (
            "scroll",
            "type scroll down",
            "scroll down and click",
            "don't scroll up",
            "delete",
            "yes",
        ):
            self.assertIsNone(scroll_request(text))


@unittest.skipUnless(os.getenv("GLIDEPAD_ISOLATED") == "1", "Needs disposable display")
class Flow(unittest.TestCase):
    def setUp(self):
        # Destroyed Tk interpreters must be collected on their owning thread.
        gc.collect()
        self.root = tk.Tk()
        self.app = a = App(self.root)
        self.addCleanup(a.close)
        self.talk = a.talk
        self.mic = LiveMic(Mock())
        self.addCleanup(self.mic.close)
        self.start = self.enterContext(
            patch.object(LiveMic, "start", return_value=self.mic)
        )
        self.shortcut = self.enterContext(patch.object(Shortcut, "start"))
        self.ask = self.enterContext(
            patch("glidepad.live.messagebox.askokcancel", return_value=True)
        )
        self.target = Mock()
        self.enterContext(patch.object(Target, "remember", return_value=self.target))
        a.voice_model = Mock()
        a.planner = Mock()
        a.planner.step.return_value = CLICK
        a.desktop = Mock()
        a.desktop.capture.return_value = Image.new("RGB", (400, 300))
        a.transcribe_live = Mock(return_value="Click File.")
        a.connected("example")
        self.root.update()

    def until(self, condition, seconds=3):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            if condition():
                return
            time.sleep(0.01)
        self.fail(f"Timeout. {self.app.status['text']}")

    def begin(self):
        self.talk.toggle.invoke()
        self.start.assert_not_called()
        self.shortcut.call_args.args[0]()
        self.until(lambda: self.talk.mic is self.mic)

    def speech(self, complete=True):
        self.mic.epoch += 1
        self.mic.events.put(("speech", self.mic.epoch, None))
        if complete:
            self.mic.events.put(("utterance", self.mic.epoch, b"audio"))

    def test_shortcut_pause_review_and_approval(self):
        self.begin()
        self.speech()
        self.until(lambda: self.app.action is not None)
        a = self.app
        self.assertEqual(a.task.get(), "Click File.")
        self.assertEqual(a.go["text"], "Approve once")
        self.assertEqual(a.planner.step.call_args.args[0], "Click File.")
        a.desktop.commit.assert_not_called()
        a.planner.step.return_value = {"op": "done", "text": "Finished"}
        a.go.invoke()
        self.until(lambda: self.talk.mic is None)
        a.desktop.commit.assert_called_once()
        self.assertEqual(a.desktop.commit.call_args.args[1], CLICK)
        self.assertEqual(a.planner.step.call_args.args[2], [CLICK])
        self.assertTrue(self.mic.interrupted(1))

    def test_direct_scroll_needs_no_model(self):
        self.app.transcribe_live.return_value = "Scroll down."
        self.begin()
        self.speech()
        self.until(lambda: self.talk.mic is None)
        self.app.planner.step.assert_not_called()
        self.app.desktop.commit.assert_called_once()
        self.assertEqual(
            self.app.desktop.commit.call_args.args[1], {"op": "scroll", "dy": -3}
        )

    def test_model_cannot_bypass_review_with_scroll(self):
        self.app.planner.step.return_value = {"op": "scroll", "dy": -8}
        self.begin()
        self.speech()
        self.until(lambda: self.app.action is not None)
        self.app.desktop.commit.assert_not_called()

    def test_speech_during_approval_delay_prevents_old_input(self):
        self.begin()
        self.speech()
        self.until(lambda: self.app.action is not None)
        self.app.go.invoke()
        self.app.transcribe_live.return_value = "Click Edit instead."
        self.speech()
        self.until(lambda: self.app.action is not None)
        self.assertEqual(self.app.task.get(), "Click Edit instead.")
        self.assertEqual(self.app.planner.step.call_args.args[2], [])
        self.root.after(600, self.talk._escape)
        self.until(lambda: self.talk.mic is None)
        self.app.desktop.commit.assert_not_called()

    def test_stale_planner_response_loses_to_new_speech(self):
        gate = threading.Event()
        returned = threading.Event()
        self.addCleanup(gate.set)

        def plan(task, im, history):
            if task == "Click File.":
                gate.wait(4)
                returned.set()
                return CLICK
            return {"op": "type", "text": "new"}

        self.app.planner.step.side_effect = plan
        self.begin()
        self.speech()
        self.until(lambda: self.app.planner.step.called)
        self.app.transcribe_live.return_value = "Type new."
        self.speech()
        self.until(lambda: self.app.action is not None)
        gate.set()
        self.assertTrue(returned.wait(1))
        self.until(lambda: self.app.events.empty())
        self.app.poll()
        self.assertEqual(self.app.action, {"op": "type", "text": "new"})
        self.app.desktop.commit.assert_not_called()

    def test_stop_never_invokes_the_planner(self):
        self.app.transcribe_live.return_value = "Stop!"
        self.begin()
        self.speech()
        self.until(lambda: self.talk.mic is None)
        self.app.desktop.capture.assert_not_called()
        self.app.planner.step.assert_not_called()

    def test_voice_is_never_consent(self):
        self.begin()
        self.speech()
        self.until(lambda: self.app.action is not None)
        self.app.transcribe_live.return_value = "Approve once."
        self.speech()
        self.app.go.invoke()
        self.until(lambda: self.talk.mic is None)
        self.app.desktop.commit.assert_not_called()
        self.app.planner.step.assert_called_once()

    def test_first_use_prepares_whisper_with_mic_off(self):
        self.app.voice_model = None
        self.app.prepare_voice = Mock()
        self.talk.toggle.invoke()
        self.until(lambda: self.shortcut.called)
        self.app.prepare_voice.assert_called_once()
        self.start.assert_not_called()
        self.assertTrue(self.talk.enabled.get())

    def test_setup_failure_stays_off(self):
        self.app.voice_model = None
        self.app.prepare_voice = Mock(side_effect=ValueError("Download failed"))
        self.talk.toggle.invoke()
        self.until(lambda: self.app.status["text"] == "Download failed")
        self.shortcut.assert_not_called()
        self.start.assert_not_called()
        self.assertFalse(self.talk.enabled.get())

    def test_no_recording_until_explicit_enable(self):
        self.ask.return_value = False
        self.talk.toggle.invoke()
        self.assertFalse(self.talk.enabled.get())
        self.shortcut.assert_not_called()
        self.start.assert_not_called()

    def test_escape_and_shortcut_cancel(self):
        self.begin()
        self.speech(False)
        self.shortcut.call_args.args[1]()
        self.assertTrue(self.app.interrupted())
        self.until(lambda: self.talk.mic is None)
        self.app.desktop.capture.assert_not_called()
        self.talk.toggle.invoke()
        self.shortcut.return_value.close.assert_called_once()

    def test_target_changed_before_input(self):
        self.begin()
        self.speech()
        self.until(lambda: self.app.action is not None)
        self.target.is_current.return_value = False
        self.app.go.invoke()
        self.until(lambda: self.talk.mic is None)
        self.app.desktop.commit.assert_not_called()
        self.assertIn("app changed", self.app.status["text"])

    def test_timeout_and_mic_loss(self):
        self.begin()
        self.talk.listen_by = time.monotonic() - 1
        self.until(lambda: self.talk.mic is None)
        self.assertIn("No speech", self.app.status["text"])
        self.app.desktop.capture.assert_not_called()

    def test_lost_microphone_discards_candidate(self):
        self.begin()
        self.speech()
        self.until(lambda: self.app.action is not None)
        self.mic._lost()
        self.app.go.invoke()
        self.until(lambda: self.talk.mic is None)
        self.app.desktop.commit.assert_not_called()
        self.assertIsNone(self.app.action)

    def automatic(self, *, connected=True):
        # CI runs without a window manager. Test the same visibility change
        # without waiting for the WM's iconification handshake.
        self.enterContext(patch.object(self.root, "iconify", self.root.withdraw))
        self.editor = Mock(spec=["allows", "menu_point"])
        self.editor.menu_point.return_value = (40, 50)
        self.enterContext(
            patch("glidepad.hands_free.current_editor", return_value=self.editor)
        )
        if not connected:
            self.app.planner = None
            self.app.connected(None)
        self.app.desktop.original = (400, 300)
        self.talk.hands_toggle.invoke()
        self.assertTrue(self.talk.enabled.get())
        self.assertTrue(self.talk.hands_free.get())
        self.shortcut.call_args.args[0]()
        self.until(lambda: self.talk.editor is self.editor)
        self.assertTrue(self.talk.automatic)

    def test_local_commands_in_one_session(self):
        self.automatic()
        a = self.app
        a.transcribe_live.side_effect = [
            "Please type hello!",
            "Click File",
            "Close menu",
            "Scroll up",
            "Stop.",
        ]
        for i, action in enumerate(
            (
                {"op": "type", "text": "hello"},
                CLICK,
                {"op": "key", "key": "escape"},
                {"op": "scroll", "dy": 3},
            ),
            1,
        ):
            self.speech()
            self.until(lambda: a.desktop.commit.call_count == i)
            self.assertEqual(a.desktop.commit.call_args.args[1], action)
            self.assertIsNone(a.action)
            self.assertIs(self.talk.mic, self.mic)
            self.assertEqual(self.root.state(), "withdrawn")
            self.assertEqual(a.task.get(), "")
        self.speech()
        self.until(lambda: self.talk.mic is None)
        self.assertEqual(a.desktop.commit.call_count, 4)
        a.planner.step.assert_not_called()

    def test_offline_hands_free_and_revert_to_practice(self):
        self.automatic(connected=False)
        self.speech()
        self.until(lambda: self.app.desktop.commit.called)
        self.assertIsNone(self.app.planner)
        self.talk._escape()
        self.until(lambda: self.talk.mic is None)
        self.talk.hands_toggle.invoke()
        self.assertFalse(self.app.live)
        self.assertEqual(self.app.go["text"], "Try example")
        self.assertFalse(self.talk.enabled.get())

    def test_incomplete_and_oversized_dictation_stay_local(self):
        self.automatic()
        for command in ("Please type.", "Write " + "x" * 301, "Insert " + "y" * 301):
            self.talk.recognized(command)
            self.assertIn("1–300", self.talk.message["text"])
            self.assertIs(self.talk.mic, self.mic)
        self.talk.recognized("Stop. Stop!")
        self.assertIsNone(self.talk.mic)
        self.assertIn("Stopped by voice", self.app.status["text"])
        self.app.desktop.capture.assert_not_called()
        self.app.desktop.commit.assert_not_called()
        self.app.planner.step.assert_not_called()

    def test_non_local_model_step_always_needs_approval(self):
        self.automatic()
        self.app.transcribe_live.return_value = "Send the message"
        self.speech()
        self.until(lambda: self.app.action is not None)
        self.app.planner.step.assert_called_once()
        self.assertEqual(self.app.go["text"], "Approve once")
        self.app.desktop.commit.assert_not_called()
        self.app.transcribe_live.return_value = "yes"
        self.speech()
        self.until(lambda: self.talk.mic is None)
        self.app.desktop.commit.assert_not_called()

    def test_enter_requires_visible_manual_confirmation_then_resumes(self):
        self.automatic()
        a = self.app
        a.transcribe_live.return_value = "Press Enter."
        self.speech()
        self.until(lambda: a.action is not None)
        a.desktop.commit.assert_not_called()
        self.assertEqual(a.action, {"op": "key", "key": "enter"})
        self.assertEqual(self.root.state(), "normal")
        a.go.invoke()
        self.until(lambda: a.desktop.commit.called)
        self.assertIs(self.talk.mic, self.mic)
        self.assertIsNone(a.action)
        a.planner.step.assert_not_called()

    def test_no_insertion_in_unverified_editor(self):
        self.automatic()
        self.editor.allows.return_value = False
        self.app.transcribe_live.return_value = "Type Hello"
        self.speech()
        self.until(lambda: self.app.action is not None)
        self.app.desktop.commit.assert_not_called()
        self.app.planner.step.assert_not_called()
        self.assertEqual(self.app.go["text"], "Approve once")

    def test_guard_rechecks_target_before_typing(self):
        self.automatic()
        a = self.app
        a.transcribe_live.return_value = "Type Hello"
        observed = []

        def commit(im, act, guard):
            self.editor.allows.return_value = False
            if not guard():
                observed.append(act)

        a.desktop.commit.side_effect = commit
        self.speech()
        self.until(lambda: self.talk.mic is None)
        self.assertFalse(observed)
        self.assertIn("focus changed", a.status["text"])

    def test_interrupt_and_idle_deadline(self):
        self.automatic()
        self.talk.recognized("Click File")
        self.speech(False)
        self.talk.poll()
        self.root.after(
            280, lambda: setattr(self.talk, "listen_by", time.monotonic() - 1)
        )
        self.until(lambda: self.talk.mic is None)
        self.app.desktop.commit.assert_not_called()

    def test_hands_free_opt_in_is_required(self):
        self.ask.return_value = False
        self.talk.hands_toggle.invoke()
        self.assertFalse(self.talk.hands_free.get())
        self.assertFalse(self.talk.enabled.get())
        self.shortcut.assert_not_called()
        self.start.assert_not_called()
