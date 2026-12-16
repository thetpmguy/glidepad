"""On-device speech detection for stopping a task. No samples leave the callback."""

from threading import Event

RATE = 16000
FRAME_MS = 20
SAMPLES = RATE * FRAME_MS // 1000


class VoiceStop:
    """Latch after six consecutive voiced frames. Fail closed on lost input."""

    def __init__(self, detector):
        self.detector = detector
        self.voiced = 0
        self.stopped = Event()
        self.stream = None
        self.message = (
            "Speech detected. Task stopped. Edit your request or start again."
        )

    def feed(self, data, frames, _time, status):
        if self.stopped.is_set():
            return
        try:
            if status or frames != SAMPLES:
                raise ValueError("Dropped microphone input")
            if self.detector.is_speech(bytes(data), RATE):
                self.voiced += 1
            else:
                self.voiced = 0
            if self.voiced >= 6:
                self.stopped.set()
        except Exception:
            self.fail()

    def fail(self):
        self.message = "Microphone interrupted. Task stopped. Check the input device."
        self.stopped.set()

    def interrupted(self):
        if not self.stopped.is_set() and self.stream is not None:
            try:
                if not self.stream.active:
                    self.fail()
            except Exception:
                self.fail()
        return self.stopped.is_set()

    @classmethod
    def start(cls):
        try:
            import sounddevice as sd
            import webrtcvad
        except (ImportError, OSError):
            raise ValueError(
                "Voice stop needs the voice add-on and PortAudio."
            ) from None
        watcher = cls(webrtcvad.Vad(2))
        try:
            watcher.stream = sd.RawInputStream(
                samplerate=RATE,
                blocksize=SAMPLES,
                channels=1,
                dtype="int16",
                callback=watcher.feed,
                finished_callback=watcher.fail,
            )
            watcher.stream.start()
        except Exception:
            watcher.close()
            raise ValueError(
                "Can't open the microphone. Check permission or uncheck voice stop."
            ) from None
        return watcher

    def close(self):
        if self.stream is not None:
            stream, self.stream = self.stream, None
            stream.close()
