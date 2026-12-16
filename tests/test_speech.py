"""Optional offline check of the real speech detector with generated audio."""

import importlib.util
import shutil
import subprocess
import unittest

from glidepad.voice import FRAME_MS, RATE, SAMPLES, VoiceStop


@unittest.skipUnless(
    shutil.which("ffmpeg") and importlib.util.find_spec("webrtcvad"),
    "Requires FFmpeg with Flite and the voice extra",
)
class SyntheticSpeech(unittest.TestCase):
    def test_speech_after_silence(self):
        import webrtcvad

        filters = subprocess.check_output(["ffmpeg", "-hide_banner", "-filters"])
        if b" flite " not in filters:
            self.skipTest("FFmpeg lacks the Flite filter")
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "flite=text='Stop. Wait a moment.':voice=slt",
                "-ar",
                str(RATE),
                "-ac",
                "1",
                "-f",
                "s16le",
                "pipe:1",
            ]
        )
        watcher = VoiceStop(webrtcvad.Vad(2))
        width = SAMPLES * 2
        for _ in range(2000 // FRAME_MS):
            watcher.feed(bytes(width), SAMPLES, None, False)
        self.assertFalse(watcher.interrupted())
        for start in range(0, len(data) - width + 1, width):
            watcher.feed(data[start : start + width], SAMPLES, None, False)
            if watcher.interrupted():
                break
        self.assertTrue(watcher.interrupted())
        self.assertIn("Speech detected", watcher.message)
