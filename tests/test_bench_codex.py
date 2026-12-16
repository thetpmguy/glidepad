import base64
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from benchmarks.codex_cli import step


class CodexAdapterTests(unittest.TestCase):
    def setUp(self):
        self.request = {"protocol": 1, "task": "Open", "instructions": "JSON only"}
        answer = json.dumps({"op": "click", "x": 4, "y": 5})
        self.result = SimpleNamespace(
            stdout=json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": answer},
                }
            )
        )

    @patch("benchmarks.codex_cli.subprocess.run")
    def test_frame_is_temporary(self, run):
        def invoke(cmd, cwd, input, **kwargs):
            self.assertIn("read-only", cmd)
            self.assertIn("--ignore-user-config", cmd)
            self.assertIn("--image=frame.png", cmd)
            self.assertEqual(Path(cwd, "frame.png").read_bytes(), b"frame")
            self.assertNotIn("png", input)
            return self.result

        run.side_effect = invoke
        request = dict(self.request, png=base64.b64encode(b"frame").decode())
        self.assertEqual(step(request)["x"], 4)
        self.assertFalse(Path(run.call_args.kwargs["cwd"]).exists())

    @patch("benchmarks.codex_cli.subprocess.run")
    def test_ocr_and_tool_rejection(self, run):
        request = dict(self.request, words_xy=[["Open", 4, 5]])
        run.return_value = self.result
        step(dict(request, model="model-id"))
        self.assertIn("model-id", run.call_args.args[0])
        self.assertIn("words_xy", run.call_args.kwargs["input"])
        run.return_value = SimpleNamespace(
            stdout='{"item":{"type":"command_execution"}}'
        )
        with self.assertRaises(ValueError):
            step(request)
