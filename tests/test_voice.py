import os
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from glidepad.core import Desktop
from glidepad.voice import SAMPLES, VoiceStop


class Interruption(unittest.TestCase):
    def test_only_sustained_activity_latches(self):
        detector = Mock()
        detector.is_speech.side_effect = [True] * 5 + [False] + [True] * 6
        voice = VoiceStop(detector)
        for _ in range(11):
            voice.feed(bytes(SAMPLES * 2), SAMPLES, None, False)
            self.assertFalse(voice.interrupted())
        voice.feed(bytes(SAMPLES * 2), SAMPLES, None, False)
        self.assertTrue(voice.interrupted())
        voice.feed(bytes(SAMPLES * 2), SAMPLES, None, False)
        self.assertTrue(voice.interrupted())
        self.assertEqual(detector.is_speech.call_count, 12)

    def test_lost_microphone_stops_task(self):
        for frames, status in [(0, False), (SAMPLES, True)]:
            voice = VoiceStop(Mock())
            voice.feed(b"", frames, None, status)
            self.assertTrue(voice.interrupted())
        other = VoiceStop(Mock())
        other.stream = Mock(active=False)
        self.assertTrue(other.interrupted())

    def test_stop_between_capture_and_input(self):
        im = Image.new("RGB", (500, 300))
        desktop = Mock(original=im.size)
        desktop.capture.return_value = im
        with self.assertRaises(InterruptedError):
            Desktop.commit(
                desktop,
                im,
                dict(op="click", x=50, y=40),
                Mock(side_effect=[False, True]),
            )
        desktop.mouse.click.assert_not_called()

    def test_interrupted_typing_does_not_continue(self):
        im = Image.new("RGB", (500, 300))
        desktop = Mock(original=im.size)
        desktop.capture.return_value = im
        with self.assertRaises(InterruptedError):
            Desktop.commit(
                desktop,
                im,
                dict(op="type", text="hello"),
                lambda: desktop.keyboard.type.called,
            )
        desktop.keyboard.type.assert_called_once_with("h")


@unittest.skipUnless(os.getenv("GLIDEPAD_ISOLATED") == "1", "Needs test display")
class TaskLifecycle(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from glidepad.__main__ import App

        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.app = App(self.root)
        self.app.voice_stop.set(True)
        self.voice = VoiceStop(Mock())

    def test_interrupt_during_approval_and_ignore_late_result(self):
        app = self.app
        with patch.object(VoiceStop, "start", return_value=self.voice):
            app.go.invoke()
        self.assertIsNotNone(app.action)
        late = Mock()
        app.events.put((app.ticket, late, None))
        self.voice.stopped.set()
        app.poll()
        late.assert_not_called()
        self.assertIsNone(app.listener)
        self.assertIsNone(app.action)
        self.assertIn("Speech", app.status["text"])

    def test_no_screen_if_microphone_denied(self):
        app = self.app
        app.connected("demo")
        app.task.insert(0, "click")
        app.desktop = Mock()
        with patch.object(VoiceStop, "start", side_effect=ValueError("Denied")):
            app.go.invoke()
        self.assertEqual(app.status["text"], "Denied")
        app.desktop.capture.assert_not_called()

    def test_interrupt_during_hidden_countdown(self):
        app = self.app
        app.connected("demo")
        app.task.insert(0, "click")
        app.desktop = Mock()
        with (
            patch.object(VoiceStop, "start", return_value=self.voice),
            patch.object(self.root, "after") as after,
        ):
            app.go.invoke()
            pending = after.call_args.args[1]
            self.voice.stopped.set()
            pending()
            self.assertIsNone(app.listener)
            app.desktop.capture.assert_not_called()
            app.desktop.commit.assert_not_called()
