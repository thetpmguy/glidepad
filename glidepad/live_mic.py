"""Continuous local command segmentation for an explicitly enabled microphone."""

import sys
from collections import deque
from queue import Empty, Full, Queue
from threading import Lock

from .voice import FRAME_MS, RATE, SAMPLES

ONSET = 100 // FRAME_MS
PREROLL = 200 // FRAME_MS
SILENCE = 700 // FRAME_MS
LIMIT = 30_000 // FRAME_MS


class LiveMic:
    """Each speech onset invalidates the preceding epoch before transcription.

    Call interrupted(epoch) before acting on asynchronous work. The queue
    contains at most four complete commands. Lost input or a stalled consumer
    invalidates all pending work and leaves just one terminal error.
    """

    def __init__(self, detector):
        self.events = Queue(maxsize=8)
        self.epoch = 0
        self.stream = None
        self._detector = detector
        self._lock = Lock()
        self._failed = self._closed = False
        self._recent = deque(maxlen=PREROLL + ONSET)
        self._audio = []
        self._prefix = self._voiced = self._quiet = 0

    @classmethod
    def start(cls):
        try:
            import sounddevice as sd
            import webrtcvad
        except (ImportError, OSError):
            raise ValueError(
                "Live commands need the voice add-on and PortAudio."
            ) from None

        mic = cls(webrtcvad.Vad(2))

        def callback(*args):
            mic.feed(*args)
            if mic._failed or mic._closed:
                raise sd.CallbackAbort

        try:
            mic.stream = sd.RawInputStream(
                samplerate=RATE,
                channels=1,
                blocksize=SAMPLES,
                dtype="int16",
                callback=callback,
                finished_callback=mic._lost,
            )
            mic.stream.start()
        except Exception:
            mic.close()
            raise ValueError(
                "Can't open the microphone. Check the input and permissions."
            ) from None
        return mic

    def _clear(self):
        self._audio.clear()
        self._recent.clear()
        while True:
            try:
                self.events.get_nowait()
            except Empty:
                return

    def _fail(self, message):
        # Caller holds _lock. Never stop or close a PortAudio stream here.
        if self._failed or self._closed:
            return
        self._failed = True
        self.epoch += 1
        self._clear()
        self.events.put_nowait(("error", self.epoch, message))

    def _lost(self):
        with self._lock:
            self._fail("Microphone interrupted. Check your audio input and restart.")

    def interrupted(self, epoch):
        stream = self.stream
        if stream is not None and not self._failed:
            try:
                active = stream.active
            except Exception:
                active = False
            if not active:
                self._lost()
        return self._closed or self._failed or epoch != self.epoch

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            stream, self.stream = self.stream, None
            self._clear()
        # Closing can wait for the callback or invoke _lost synchronously.
        if stream is not None:
            stream.close()

    def feed(self, data, frames, _time, status):
        with self._lock:
            if self._failed or self._closed:
                return
            try:
                if status or frames != SAMPLES or len(data) != SAMPLES * 2:
                    self._fail(
                        "Microphone dropped audio. Check the device and restart."
                    )
                    return
                chunk = bytes(data)
                self._segment(chunk, self._detector.is_speech(chunk, RATE))
            except Full:
                self._fail("Too many pending commands. Restart live listening.")
            except Exception:
                self._fail(
                    "Could not process microphone input. Restart live listening."
                )

    def _segment(self, chunk, voiced):
        if not self._audio:
            self._recent.append(chunk)
            self._voiced = self._voiced + 1 if voiced else 0
            if self._voiced == ONSET:
                self.epoch += 1
                self._audio.extend(self._recent)
                self._prefix = len(self._audio) - ONSET
                self._recent.clear()
                self._voiced = 0
                self.events.put_nowait(("speech", self.epoch, None))
            return

        self._audio.append(chunk)
        self._quiet = 0 if voiced else self._quiet + 1
        if voiced and len(self._audio) - self._prefix > LIMIT:
            self._fail("Command exceeded 30 seconds. Try a shorter instruction.")
            return
        if self._quiet < SILENCE:
            return

        # Keep the spoken command intact. Drop trailing silence first, then
        # pre-roll if needed, so even a 30-second command fits the worker.
        start = max(0, len(self._audio) - SILENCE - LIMIT)
        pcm = b"".join(self._audio[start : start + LIMIT])
        if sys.byteorder == "big":
            from array import array

            samples = array("h", pcm)
            samples.byteswap()
            pcm = samples.tobytes()
        self._recent.extend(self._audio[-PREROLL:])
        self._quiet = 0
        self._audio.clear()
        self.events.put_nowait(("utterance", self.epoch, pcm))
