"""Real pipe, subprocess and gesture validation tests. No desktop access."""

import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from glidepad.streaming import Stream

DEMO = Path(__file__).resolve().parents[1] / "examples" / "stream_adapter.py"
# A small protocol peer used for adversarial cases. It stays connected until
# shutdown even after returning a response.
PEER = """
import json, sys
for line in sys.stdin.buffer:
    event = json.loads(line)
    if event["type"] != "request":
        continue
    response = {
        "request": event["id"], "frame": event["frame"],
        "action": {"op": "click", "x": 2, "y": 3}
    }
    def send():
        print(json.dumps(response), flush=True)
"""


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (80, 48), "white")

    def stream(self, code=None):
        args = ("-c", code) if code else (str(DEMO),)
        stream = Stream((sys.executable, *args))
        self.addCleanup(stream.close)
        return stream

    def peer(self, code):
        return self.stream(
            PEER + "\n".join("    " + line for line in code.splitlines())
        )

    def wait(self, stream):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            result = stream.poll()
            if result is not None:
                return result
            time.sleep(0.01)
        self.fail("No adapter response")

    def test_demo_snapshot_and_multiple_turns(self):
        stream = self.stream()
        with self.assertRaisesRegex(ValueError, "screen"):
            stream.request("First", [])
        self.assertIsNone(stream.poll())
        stream.frame(self.image)
        self.image.paste("black", (0, 0, 80, 48))
        stream.request("Show me the center", [])
        snapshot, action = self.wait(stream)
        self.assertEqual(snapshot.getpixel((0, 0)), (255, 255, 255))
        self.assertEqual(
            action,
            {
                "op": "point",
                "x": 40,
                "y": 24,
                "text": "Screen center · Frames 1 · Audio samples 0",
            },
        )
        stream.audio(bytes(640))
        stream.frame(self.image)
        stream.audio(bytes(640))
        stream.request("Update", [], [{"task": "First"}], "Show a pointer")
        snapshot, action = self.wait(stream)
        self.assertEqual(snapshot.getpixel((0, 0)), (0, 0, 0))
        self.assertIn("Frames 2 · Audio samples 640", action["text"])
        self.assertIsNone(stream.poll())

    def test_duplicate_and_stale_reply_never_become_input(self):
        stream = self.peer("""response["action"] = {"op":"done","text":event["task"]}
send()
send()""")
        stream.frame(self.image)
        stream.request("Previous", [])
        stream.request("Current", [])
        self.assertEqual(self.wait(stream)[1]["text"], "Current")
        self.assertIsNone(stream.poll())

    def test_snapshot_can_update_mid_request(self):
        stream = self.peer("""next_frame = json.loads(next(sys.stdin.buffer))
response["frame"] = next_frame["id"]
send()""")
        stream.frame(self.image)
        stream.request("Use latest frame", [])
        stream.frame(Image.new("RGB", (12, 18)))
        image, action = self.wait(stream)
        self.assertEqual(image.size, (12, 18))
        self.assertEqual(action["op"], "click")

    def test_expiry_and_schema_validation(self):
        for code in (
            'response["frame"] = True',
            'response["frame"] += 12',
            'response["frame"] -= 1',
            'response["extra"] = True',
            'response["action"]["x"] = 80',
            'response["action"]["op"] = "invalid"',
        ):
            with self.subTest(code=code):
                stream = self.peer(code + "\nsend()")
                stream.frame(self.image)
                stream.frame(self.image)
                stream.request("Now", [])
                with self.assertRaises(ValueError):
                    self.wait(stream)
                stream.close()

    def test_frame_no_longer_retained(self):
        stream = self.peer("send()")
        stream.frame(self.image)
        stream.request("Now", [])
        for _ in range(6):
            stream.frame(self.image)
        with self.assertRaisesRegex(ValueError, "expired"):
            self.wait(stream)

    def test_malformed_and_lost_connection(self):
        for code in (
            'print("not json", flush=True)',
            'print("x"*8193, flush=True)',
            "pass",
        ):
            with self.subTest(code=code):
                stream = self.stream(code)
                with self.assertRaises(ValueError):
                    self.wait(stream)

    def test_explicit_audio_and_screen_bounds(self):
        stream = self.stream()
        for data in (b"", b"a", "a", bytes(1_048_578)):
            with self.assertRaises(ValueError):
                stream.audio(data)
        with self.assertRaises(ValueError):
            stream.frame(Image.new("RGB", (1281, 1)))

    def test_timeout_and_blocked_child_cancellation(self):
        stream = self.stream("import time; time.sleep(15)")
        stream.frame(self.image)
        stream.request("Never replies", [])
        stream.audio(bytes(1_048_576))
        for _ in range(120):
            stream.frame(self.image)
        self.assertLessEqual(len(stream._frames), 6)
        self.assertLessEqual(len(stream._out), 5)
        with (
            patch(
                "glidepad.streaming.time.monotonic", return_value=time.monotonic() + 61
            ),
            self.assertRaisesRegex(ValueError, "too long"),
        ):
            stream.poll()
        stream.close()
        stream.close()
        self.assertIsNotNone(stream._process.wait(timeout=1))
        with self.assertRaisesRegex(ValueError, "closed"):
            stream.poll()

    def test_bad_executable(self):
        for command in ([], "echo hello", ["glidepad-no-such-program-01234"]):
            with self.assertRaises(ValueError):
                Stream(command)
