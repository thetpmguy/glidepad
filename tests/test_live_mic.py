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

    def test_streaming_is_opt_in_and_excludes_earlier_audio(self):
        self.assertFalse(self.mic.streaming)
        self.feed(SPEECH, ONSET)
        self.assertEqual(self.mic.drain(1), b"")
        self.mic.streaming = True
        self.feed(QUIET, SILENCE)
        self.assertEqual(self.mic.drain(1), b"")
        self.mic.streaming = False
        self.feed(QUIET, PREROLL)
        self.mic.streaming = True
        self.feed(QUIET, 2)
        self.feed(SPEECH, ONSET - 1)
        self.assertEqual(self.mic.drain(1), b"")
        self.feed(SPEECH, 1)
        self.assertEqual(self.mic.drain(2), QUIET * 2 + SPEECH * ONSET)
        self.feed(SPEECH, 2)
        self.mic.streaming = False
        self.mic.streaming = True
        self.feed(SPEECH, 2)
        self.assertEqual(self.mic.drain(2), b"")

    def test_stream_drains_incrementally_even_after_final_event(self):
        self.mic.streaming = True
        self.feed(QUIET, 200)
        self.assertEqual(self.mic.drain(0), b"")
        self.feed(SPEECH, ONSET)
        self.assertEqual(self.event(), ("speech", 1, None))
        first = self.mic.drain(1)
        self.assertEqual(first, QUIET * PREROLL + SPEECH * ONSET)
        self.assertEqual(self.mic.drain(1), b"")
        self.feed(SPEECH, 40)
        self.feed(QUIET, 5)
        self.feed(SPEECH, 2)
        second = self.mic.drain(1)
        self.assertEqual(second, SPEECH * 40 + QUIET * 5 + SPEECH * 2)
        self.assertEqual(self.mic.partial(1)[1], first + second)
        self.feed(QUIET, SILENCE + 200)
        self.assertEqual(
            self.event(), ("utterance", 1, first + second + QUIET * SILENCE)
        )
        self.assertEqual(self.mic.drain(1), QUIET * SILENCE)
        self.assertEqual(self.mic.drain(1), b"")

    def test_new_epoch_discards_previous_stream_without_losing_new_audio(self):
        self.mic.streaming = True
        self.feed(SPEECH, 40)
        self.feed(QUIET, SILENCE)
        self.feed(SPEECH, ONSET)
        self.assertEqual(self.mic.drain(1), b"")
        self.assertEqual(self.mic.drain(2), QUIET * PREROLL + SPEECH * ONSET)
        self.feed(SPEECH, 4)
        self.mic.stream = Mock(active=False)
        self.assertEqual(self.mic.drain(2), b"")
        self.assertFalse(self.mic.streaming)

    def test_stream_drops_on_close_or_revocation_during_encoding(self):
        self.mic.streaming = True
        self.feed(SPEECH, ONSET)

        def revoke_during_join(frames):
            self.mic.streaming = False
            return b"".join(frames)

        with patch("glidepad.live_mic._pcm", side_effect=revoke_during_join):
            self.assertEqual(self.mic.drain(1), b"")
        self.mic.streaming = True
        self.feed(QUIET, SILENCE)
        self.feed(SPEECH, ONSET)
        self.mic.close()
        self.assertEqual(self.mic.drain(2), b"")
        self.assertFalse(self.mic.streaming)

    def test_stream_is_bounded_by_speech_limit_with_preroll_and_end_pause(self):
        self.mic.streaming = True
        self.feed(QUIET, PREROLL)
        self.feed(SPEECH, LIMIT)
        self.feed(QUIET, SILENCE)
        self.assertEqual(
            self.mic.drain(1), QUIET * PREROLL + SPEECH * LIMIT + QUIET * SILENCE
        )
        self.feed(SPEECH, LIMIT + 1)
        self.assertEqual(self.mic.drain(2), b"")
        self.assertFalse(self.mic.streaming)

    def test_partial_is_throttled_and_non_consuming(self):
        self.feed(QUIET, PREROLL)
        self.feed(SPEECH, 39)
        self.assertIsNone(self.mic.partial(1))
        self.feed(SPEECH, 1)
        count, pcm = self.mic.partial(1)
        self.assertEqual(count, len(pcm) // 2)
        self.assertEqual(pcm, QUIET * PREROLL + SPEECH * 40)
        self.feed(SPEECH, 34)
        self.assertIsNone(self.mic.partial(1, after=count))
        self.feed(SPEECH, 1)
        second = QUIET * PREROLL + SPEECH * 75
        self.assertEqual(self.mic.partial(1, count), (len(second) // 2, second))
        self.feed(QUIET, 1)
        self.assertIsNone(self.mic.partial(1))
        self.feed(QUIET, SILENCE - 1)
        self.assertIsNone(self.mic.partial(1))
        self.assertEqual(self.event(), ("speech", 1, None))
        self.assertEqual(self.event(), ("utterance", 1, second + QUIET * SILENCE))
        self.assertTrue(self.mic.events.empty())

    def test_partial_ignores_old_epoch_and_stream_failure(self):
        self.feed(SPEECH, 40)
        self.feed(QUIET, SILENCE)
        self.feed(SPEECH, 40)
        self.assertIsNone(self.mic.partial(1))
        self.assertIsNotNone(self.mic.partial(2))
        self.mic.stream = Mock(active=False)
        self.assertIsNone(self.mic.partial(2))
        self.assertEqual(self.event()[:2], ("error", 3))

    def test_partial_closed_during_encoding(self):
        self.feed(SPEECH, 40)

        def close_during_join(frames):
            self.mic.close()
            return b"".join(frames)

        with patch("glidepad.live_mic._pcm", side_effect=close_during_join):
            self.assertIsNone(self.mic.partial(1))
        self.assertIsNone(self.mic.partial(1))

    def test_partial_and_utterance_are_little_endian(self):
        self.mic.streaming = True
        self.mic._detector = Mock()
        self.mic._detector.is_speech.side_effect = lambda chunk, _: chunk != QUIET
        with patch.object(sys, "byteorder", "big"):
            self.feed(b"\x01\x02" * SAMPLES, 40)
            data = b"\x02\x01" * (SAMPLES * 40)
            self.assertEqual(self.mic.drain(1), data)
            self.assertEqual(self.mic.partial(1), (SAMPLES * 40, data))
            self.feed(QUIET, SILENCE)
            self.assertEqual(self.event(), ("speech", 1, None))
            self.assertEqual(self.event(), ("utterance", 1, data + QUIET * SILENCE))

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
