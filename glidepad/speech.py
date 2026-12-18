"""One serialized local speech model per window."""

import threading


def audio():
    try:
        import numpy as np
        import sounddevice as sd
        from faster_whisper import WhisperModel
    except (ImportError, OSError):
        raise ValueError(
            "Voice needs PortAudio and the voice add-on. See README."
        ) from None
    return sd, np, WhisperModel


class Speech:
    def __init__(self):
        self.voice_model = None
        self.local_commands = False
        self.model_lock = threading.Lock()

    def load_whisper(self):
        if self.voice_model is None:
            _, _, Model = audio()
            self.voice_model = Model(
                "base", device="cpu", compute_type="int8", cpu_threads=4
            )

    def prepare_voice(self):
        with self.model_lock:
            self.load_whisper()

    def transcribe(self, samples, *, live=False, cancelled=lambda: False):
        # Only one loading/decoding job at a time, including after a correction.
        with self.model_lock:
            if cancelled():
                return ""
            self.load_whisper()
            if cancelled():
                return ""
            hints = {}
            if live and self.local_commands:
                # Short English verbs are otherwise easily decoded as homophones.
                hints = {
                    "language": "en",
                    "initial_prompt": "Voice controls. Please type, point to, click, close, press, scroll or stop.",
                }
            segments, _ = self.voice_model.transcribe(
                samples,
                vad_filter=not live,
                **hints,
                beam_size=1 if live else 5,
                **(
                    {
                        "temperature": 0.0,
                        "without_timestamps": True,
                        "condition_on_previous_text": False,
                    }
                    if live
                    else {}
                ),
            )
            return "".join(s.text for s in segments).strip()

    def transcribe_live(self, pcm, cancelled):
        _, np, _ = audio()
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        return self.transcribe(samples, live=True, cancelled=cancelled)
