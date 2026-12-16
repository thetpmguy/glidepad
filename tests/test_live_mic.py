import sys
import unittest
from unittest.mock import Mock, patch

from glidepad.live_mic import LIMIT, ONSET, PREROLL, RATE, SAMPLES, SILENCE, LiveMic

QUIET = bytes(2 * SAMPLES)
SPEECH = b"\x08\x08" * SAMPLES


class FakeVAD:
    def is_speech(self, chunk, rate):
        assert rate == 16000
        return chunk == SPEECH


class MicTests(unittest.TestCase):
    def setUp(self):
        self.mic = LiveMic(FakeVAD())
        self.addCleanup(self.mic.close)

    def feed(self, chunk, count):
        for _ in range(count):
            self.mic.feed(chunk, SAMPLES, None, False)

    def event(self):
        return self.mic.events.get_nowait()

    def test_continuous_capture_and_epoch_cancellation(self):
        self.assertEqual(self.mic.epoch, 0)
        self.feed(QUIET, 6000)
        self.feed(SPEECH, ONSET - 1)
        self.assertFalse(self.mic.interrupted(0))
        self.feed(SPEECH, 1)
        self.assertTrue(self.mic.interrupted(0))
        self.assertFalse(self.mic.interrupted(1))
        self.assertEqual(self.event(), ("speech", 1, None))
        self.feed(QUIET, SILENCE - 1)
        self.assertTrue(self.mic.events.empty())
        self.feed(QUIET, 1)
        pcm = QUIET * PREROLL + SPEECH * ONSET + QUIET * SILENCE
        self.assertEqual(self.event(), ("utterance", 1, pcm))
        self.feed(SPEECH, ONSET)
        self.assertTrue(self.mic.interrupted(1))
        self.assertEqual(self.event(), ("speech", 2, None))
        self.feed(QUIET, SILENCE)
        self.assertEqual(self.event(), ("utterance", 2, pcm))

    def test_brief_noise_and_short_pauses(self):
        self.feed(SPEECH, ONSET - 1)
        self.feed(QUIET, 15)
        self.assertTrue(self.mic.events.empty())
        self.feed(SPEECH, ONSET)
        self.feed(QUIET, SILENCE - 1)
        self.feed(SPEECH, ONSET)
        self.feed(QUIET, SILENCE)
        self.assertEqual(self.event(), ("speech", 1, None))
        self.assertEqual(self.event()[2].count(SPEECH), 2 * ONSET)
        self.assertTrue(self.mic.events.empty())

    def test_limit_excludes_preroll_and_trailing_silence(self):
        self.feed(QUIET, PREROLL)
        self.feed(SPEECH, LIMIT)
        self.assertEqual(self.event(), ("speech", 1, None))
        self.feed(QUIET, SILENCE)
        self.assertEqual(self.event(), ("utterance", 1, SPEECH * LIMIT))
        self.feed(SPEECH, LIMIT + 1)
        self.assertEqual(self.event()[:2], ("error", 3))
        self.assertTrue(self.mic.interrupted(3))
        self.feed(SPEECH, ONSET)
        self.assertTrue(self.mic.events.empty())

    def test_overflow_does_not_retain_stale_commands(self):
        for _ in range(self.mic.events.maxsize):
            self.feed(SPEECH, ONSET)
            self.feed(QUIET, SILENCE)
        self.assertEqual(self.event()[0], "error")
        self.assertTrue(self.mic.events.empty())
        self.assertTrue(self.mic.interrupted(self.mic.epoch))

    def test_invalid_audio_fails_closed(self):
        for data, frames, status in [
            (SPEECH, 1, False),
            (b"x", SAMPLES, False),
            (SPEECH, SAMPLES, True),
        ]:
            mic = LiveMic(FakeVAD())
            mic.feed(data, frames, None, status)
            self.assertTrue(mic.interrupted(0))
            self.assertEqual(mic.events.get_nowait()[:2], ("error", 1))

    def test_loss_invalidates_pending_and_latches(self):
        self.feed(SPEECH, ONSET)
        self.mic.stream = Mock(active=False)
        self.assertTrue(self.mic.interrupted(1))
        self.assertTrue(self.mic.interrupted(2))
        self.assertEqual(self.event()[:2], ("error", 2))
        self.assertTrue(self.mic.events.empty())

    def test_start_and_close_without_real_audio(self):
        sd = Mock()
        vad = Mock()
        vad.Vad.return_value = FakeVAD()
        stream = sd.RawInputStream.return_value
        with patch.dict(sys.modules, {"sounddevice": sd, "webrtcvad": vad}):
            mic = LiveMic.start()
        config = sd.RawInputStream.call_args.kwargs
        self.assertEqual(config["samplerate"], RATE)
        self.assertEqual(config["blocksize"], SAMPLES)
        stream.start.assert_called_once()
        for _ in range(ONSET):
            config["callback"](SPEECH, SAMPLES, None, False)
        self.assertTrue(mic.interrupted(0))
        stream.close.side_effect = config["finished_callback"]
        mic.close()
        mic.close()
        stream.close.assert_called_once()
        self.assertTrue(mic.interrupted(1))
        self.assertTrue(mic.events.empty())

    def test_backend_failure_discards_partial_audio(self):
        self.feed(SPEECH, ONSET)
        self.mic._detector = Mock()
        self.mic._detector.is_speech.side_effect = ValueError("vad failure")
        self.feed(SPEECH, 1)
        self.assertEqual(self.event()[:2], ("error", 2))
        self.assertTrue(self.mic.interrupted(2))
        self.assertTrue(self.mic.events.empty())
