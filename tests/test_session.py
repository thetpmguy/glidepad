import gc
import os
import sys
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from glidepad.live_mic import LiveMic
from glidepad.session import Session

POINT = {"op": "point", "text": "File", "x": 40, "y": 20}
CLICK = {"op": "click", "x": 40, "y": 20}


@unittest.skipUnless(
    os.environ.get("GLIDEPAD_ISOLATED") == "1", "Requires disposable X11"
)
class BarTests(unittest.TestCase):
    def setUp(self):
        gc.collect()
        root = self.root = tk.Tk()
        self.failures = []
        root.report_callback_exception = lambda *args: self.failures.append(args)
        s = self.s = Session(root, ["--test-bar"])
        self.addCleanup(s.close)
        self.target = Mock()
        self.editor = Mock(spec=["allows", "menu_point"])
        self.editor.menu_point.return_value = (40, 20)
        self.enterContext(
            patch("glidepad.session.Target.remember", return_value=self.target)
        )
        self.enterContext(
            patch("glidepad.hands_free.current_editor", return_value=self.editor)
        )
        desktop = s.desktop = Mock()
        desktop.original = (640, 400)
        self.im = desktop.capture.return_value = Image.new("RGB", desktop.original)
        self.mic = LiveMic(Mock())
        self.enterContext(patch.object(LiveMic, "start", return_value=self.mic))
        s.speech.voice_model = Mock()
        root.update()

    def tearDown(self):
        self.assertFalse(self.failures)

    def wait(self, condition, timeout=3):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.root.update()
            if condition():
                return
            time.sleep(0.008)
        self.fail(f"Timed out. {self.s.bar.message_text['text']} {self.failures}")

    def request(self, text):
        self.s.submit(text)
        self.wait(lambda: not self.s.waiting)

    def speech(self):
        self.mic.epoch += 1
        self.mic.events.put(("speech", self.mic.epoch, None))

    def test_guidance_and_click_it_use_new_frame(self):
        s = self.s
        self.request("Point to File")
        self.assertTrue(s.guide.visible)
        self.request("Make the background green")
        self.assertEqual(s.guide._bg, "#168049")
        self.editor.menu_point.return_value = (73, 50)
        self.request("Click it")
        self.assertEqual(s.pending[1], dict(CLICK, x=73, y=50))
        self.assertEqual(s.desktop.capture.call_count, 2)
        s.desktop.commit.assert_not_called()
        s.approve()
        s.approve()
        self.wait(lambda: s.desktop.commit.called)
        s.desktop.commit.assert_called_once()
        self.assertFalse(s.guide.visible)
        self.assertIsNone(s.pending)

    def test_clear_note_and_disable_control(self):
        s = self.s
        s.prefs.control = False
        s.prefs.hands_free = True
        self.request("Highlight File")
        self.assertTrue(s.guide.visible)
        self.request("Clear the drawing")
        self.assertFalse(s.guide.visible)
        self.request("Type hello")
        self.assertIsNone(s.pending)
        s.desktop.commit.assert_not_called()
        self.assertIn("off", s.bar.message_text["text"])

    def test_typed_dictation_preserves_punctuation_and_stays_local(self):
        s = self.s
        s.prefs.planner = Mock()
        s.voice()
        self.request("Type hello!")
        self.assertEqual(s.pending[1]["text"], "hello!")
        self.request("Type " + "x" * 301)
        self.assertIsNone(s.pending)
        s.prefs.planner.step.assert_not_called()
        s.desktop.commit.assert_not_called()

    def test_follow_up_question_context_and_reset(self):
        s = self.s
        p = s.prefs.planner = Mock()
        ask = {"op": "ask", "text": "Which of these files?"}
        p.step.side_effect = [ask, POINT]
        s.prefs.instructions = "Use the first window."
        s.prefs.hands_free = True
        self.request("Help with my document")
        self.assertIn(ask["text"], s.bar.message_text["text"])
        self.request("The second one")
        self.assertEqual(
            p.step.call_args.kwargs,
            {
                "context": [{"request": "Help with my document", "response": ask}],
                "instructions": s.prefs.instructions,
            },
        )
        self.assertTrue(s.guide.visible)
        s.stop()
        self.assertFalse(s.context)
        self.assertFalse(s.guide.visible)
        s.desktop.commit.assert_not_called()

    def test_never_send_pending_action_after_speech_starts(self):
        s = self.s
        s.voice()
        s.prefs.hands_free = True
        self.request("Press Enter")
        self.assertIsNotNone(s.pending)
        s.approve()
        self.speech()
        self.wait(lambda: s.hearing)
        self.mic.events.put(("utterance", self.mic.epoch, b"audio"))
        s.speech.transcribe_live = Mock(return_value="Stop! Stop!")
        self.wait(lambda: s.mic is None)
        s.desktop.commit.assert_not_called()
        self.assertFalse(s.pending)

    def test_typing_cancels_worker_and_late_result(self):
        s = self.s
        p = s.prefs.planner = Mock()
        gate = threading.Event()
        finished = threading.Event()

        def plan(*args, **kwargs):
            gate.wait(3)
            finished.set()
            return CLICK

        p.step.side_effect = plan
        s.submit("Help with my document")
        self.wait(lambda: p.step.called)
        s.editing()
        gate.set()
        self.wait(lambda: finished.is_set() and s.events.empty())
        self.assertIsNone(s.pending)
        s.desktop.commit.assert_not_called()
        self.assertEqual(
            s.context,
            [
                {
                    "request": "Help with my document",
                    "status": "interrupted",
                    "executed": [],
                }
            ],
        )

    def test_partial_screen_hint_sends_no_input(self):
        s = self.s
        s.voice()
        s.hearing = True
        s._preview_guide("Point to File")
        self.assertTrue(s.guide.visible)
        s.guide.clear()
        s._preview_guide("Click File")
        self.assertFalse(s.guide.visible)
        s.desktop.capture.assert_not_called()
        s.desktop.commit.assert_not_called()

    def test_approved_model_actions_observe_result(self):
        s = self.s
        s.prefs.hands_free = True
        p = s.prefs.planner = Mock()
        p.step.side_effect = [CLICK, {"op": "done", "text": "Done"}]
        self.request("Set a preference")
        self.assertEqual(s.pending[1], CLICK)
        s.desktop.commit.assert_not_called()
        s.approve()
        self.wait(lambda: "Done" in s.bar.message_text["text"])
        s.desktop.commit.assert_called_once()
        self.assertEqual(p.step.call_args.args[2], [CLICK])
        self.assertEqual(s.desktop.capture.call_count, 2)

    def test_stop_and_hide_do_not_leave_an_open_microphone(self):
        s = self.s
        s.shortcut = Mock()
        s.voice()
        self.assertTrue(s.bar.voice)
        s.escape()
        self.assertFalse(s.interrupted())
        s.escape()
        self.assertTrue(s.interrupted())
        self.wait(lambda: s.mic is None)
        self.assertFalse(s.bar.hidden)
        self.assertTrue(self.mic.interrupted(0))
        s.minimize()
        self.assertTrue(s.bar.hidden)

    def test_speech_preview_never_types_or_calls_planner(self):
        s = self.s
        s.prefs.planner = Mock()
        s.prefs.hands_free = True
        s.voice()
        self.speech()
        self.mic.partial = Mock(
            side_effect=lambda epoch, after: None if after else (12800, b"a")
        )
        s.speech.transcribe_live = Mock(return_value="Type guessed text")
        self.wait(lambda: s.partial_text)
        s.prefs.planner.step.assert_not_called()
        s.desktop.commit.assert_not_called()
        s.voice()
        self.assertFalse(s.mic)
        self.assertFalse(s.hearing)

    def test_input_guards_on_focus_and_user_input(self):
        s = self.s
        self.request("Press Enter")
        s.approve()
        self.target.is_current.return_value = False
        self.wait(lambda: "changed" in s.bar.message_text["text"])
        self.target.is_current.return_value = True
        self.request("Press Enter")
        s.approve()
        s.user_input.set()
        self.wait(lambda: "Keyboard" in s.bar.message_text["text"])
        s.desktop.commit.assert_not_called()

    def test_adapter_receives_streamed_frame_and_audio_before_final(self):
        s = self.s
        s.stream_command = (sys.executable, "examples/stream_adapter.py")
        s.prefs.planner = Mock()
        s.speech.transcribe_live = Mock(return_value="Mark the middle of the desktop")
        s.voice()
        self.mic._detector.is_speech.return_value = True
        for _ in range(9):
            self.mic.feed(bytes(640), 320, None, False)
        self.wait(lambda: s.hearing and s.desktop.capture.called)
        self.assertIsNone(s.pending)
        self.mic._detector.is_speech.return_value = False
        for _ in range(35):
            self.mic.feed(bytes(640), 320, None, False)
        self.wait(lambda: s.guide.visible)
        self.assertIn("Audio samples 14080", s.guide._action["text"])
        self.assertIsNone(s.stream)
        s.desktop.commit.assert_not_called()
        s.prefs.planner.step.assert_not_called()
