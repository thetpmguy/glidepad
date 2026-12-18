"""Bounded, task-scoped media transport for a trusted local process."""

import base64
import json
import secrets
import subprocess
import threading
import time
from collections import deque

from .core import INTERACTIVE_RULES, png, validate

_MAX_FRAMES = 6
_MAX_AUDIO = 1_048_576
_TIMEOUT = 60


def _line(message):
    return json.dumps(message, separators=(",", ":")).encode() + b"\n"


class Stream:
    """Call the public methods from the UI thread. Pipe I/O runs in workers.

    A frame is a snapshot. The first response to each fresh request consumes
    that request, and never constitutes permission to perform desktop input.
    """

    def __init__(self, command):
        if not command or isinstance(command, (bytes, str)):
            raise ValueError("Provide an adapter executable and its arguments.")
        self._changed = threading.Condition()
        self._out = deque()
        self._frames = {}
        self._sent = set()
        self._last = self._minimum = self._queued_audio = 0
        self._request = self._reply = self._error = None
        self._closed = False
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            raise ValueError(
                "Cannot start the stream adapter. Check the command."
            ) from None
        self._out.append(
            (
                "hello",
                _line(
                    {"type": "hello", "protocol": 2, "instructions": INTERACTIVE_RULES}
                ),
            )
        )
        for worker in (self._write, self._read):
            threading.Thread(target=worker, daemon=True).start()

    def _check(self):
        if self._closed:
            raise ValueError("Stream closed.")
        if self._error:
            raise ValueError(self._error)
        if self._request and time.monotonic() >= self._deadline:
            raise ValueError("The stream adapter took too long to reply.")

    def _fail(self, message):
        with self._changed:
            self._error = self._error or message
            self._changed.notify_all()

    def frame(self, image):
        """Offer a new screenshot. Keep only the latest unsent video update."""
        if image.mode != "RGB" or not (
            0 < image.width <= 1280 and 0 < image.height <= 900
        ):
            raise ValueError("Expected an RGB screen thumbnail up to 1280 by 900.")
        with self._changed:
            self._check()
            self._last += 1
            self._frames[self._last] = image.copy()
            if len(self._frames) > _MAX_FRAMES:
                expired = next(iter(self._frames))
                del self._frames[expired]
                self._sent.discard(expired)
            # Preserve the frame immediately preceding an outstanding request.
            self._out = deque(
                (kind, item)
                for kind, item in self._out
                if kind != "frame" or (self._request and item == self._minimum)
            )
            self._out.append(("frame", self._last))
            self._changed.notify()
            return self._last

    def audio(self, pcm):
        """Supply authorized mono 16 kHz signed little-endian 16-bit samples."""
        if not isinstance(pcm, bytes) or not pcm or len(pcm) % 2:
            raise ValueError("Expected complete signed 16-bit audio samples.")
        with self._changed:
            self._check()
            if len(self._out) >= 128 or self._queued_audio + len(pcm) > _MAX_AUDIO:
                self._fail("Stream adapter stopped consuming audio.")
                raise ValueError(self._error)
            self._queued_audio += len(pcm)
            self._out.append(("audio", pcm))
            self._changed.notify()

    def request(self, text, history, context=(), instructions=""):
        """Request a proposal based on the latest frame or a newer update."""
        with self._changed:
            self._check()
            if not self._last:
                raise ValueError("Send a fresh screen before requesting a step.")
            ticket = secrets.token_hex(16)
            packet = _line(
                {
                    "type": "request",
                    "id": ticket,
                    "frame": self._last,
                    "task": text,
                    "previous": history,
                    "context": context,
                    "preferences": instructions,
                }
            )
            if len(packet) > 262144:
                raise ValueError("Please shorten the task or conversation.")
            self._request, self._reply = ticket, None
            self._minimum = self._last
            self._deadline = time.monotonic() + _TIMEOUT
            self._out = deque((k, v) for k, v in self._out if k != "request")
            self._out.append(("request", packet))
            self._changed.notify()
            return ticket

    def _eligible(self, frame):
        # Check at receipt and delivery. A guessed future frame must not
        # become valid while Tk is busy, and a slow response can age out.
        return type(frame) is int and frame >= self._minimum and frame in self._sent

    def poll(self):
        """Return one validated (snapshot, action) or None without waiting."""
        with self._changed:
            self._check()
            if self._reply is None:
                return None
            response, self._reply = self._reply, None
            self._request = None
            if set(response) != {"request", "frame", "action"}:
                raise ValueError("Malformed adapter response.")
            frame = response["frame"]
            if not self._eligible(frame):
                raise ValueError("The adapter used an expired or unknown screen.")
            image = self._frames[frame]
            return image, validate(response["action"], image.size, interactive=True)

    def _read(self):
        try:
            with self._process.stdout as source:
                while line := source.readline(8193):
                    if len(line) > 8192 or not line.endswith(b"\n"):
                        raise ValueError
                    response = json.loads(line.decode())
                    if not isinstance(response, dict) or not isinstance(
                        response.get("request"), str
                    ):
                        return self._fail("Malformed adapter response.")
                    with self._changed:
                        if self._closed or self._error:
                            return
                        if self._request == response["request"] and self._reply is None:
                            if not self._eligible(response.get("frame")):
                                return self._fail(
                                    "The adapter used an expired or unknown screen."
                                )
                            self._reply = response
            self._fail("Stream adapter disconnected.")
        except (ValueError, RecursionError):
            self._fail("Malformed adapter response.")
        except OSError:
            self._fail("Cannot read from stream adapter.")

    def _write(self):
        try:
            with self._process.stdin as sink:
                while True:
                    with self._changed:
                        self._changed.wait_for(
                            lambda: self._out or self._closed or self._error
                        )
                        if self._closed or self._error:
                            return
                        kind, item = self._out.popleft()
                        if kind == "frame":
                            image = self._frames.get(item)
                            if image is None:
                                continue
                        elif kind == "audio":
                            self._queued_audio -= len(item)
                    # Encoding and blocking writes must not hold the UI lock.
                    if kind == "frame":
                        packet = _line(
                            {
                                "type": kind,
                                "id": item,
                                "size": image.size,
                                "png": base64.b64encode(png(image)).decode(),
                            }
                        )
                        with self._changed:
                            if self._closed or self._error:
                                return
                            if item not in self._frames:
                                continue
                            self._sent.add(item)
                    elif kind == "audio":
                        packet = _line(
                            {"type": kind, "pcm": base64.b64encode(item).decode()}
                        )
                    else:
                        packet = item
                    sink.write(packet)
                    sink.flush()
        except (OSError, ValueError):
            self._fail("Cannot write to stream adapter.")

    def close(self):
        """Invalidate all pending work before terminating even a blocked writer."""
        with self._changed:
            if self._closed:
                return
            self._closed = True
            self._request = self._reply = None
            self._out.clear()
            self._frames.clear()
            self._sent.clear()
            self._changed.notify_all()
        self._process.kill()
        try:
            self._process.wait(timeout=0.1)
        except subprocess.TimeoutExpired:
            threading.Thread(target=self._process.wait, daemon=True).start()
