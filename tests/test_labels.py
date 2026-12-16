import io
import json
import unittest
from unittest.mock import patch

from glidepad.labels import resolve
from glidepad.core import Planner
from PIL import Image


class Labels(unittest.TestCase):
    def test_label_must_be_unique(self):
        for words in ([], [["Edit", 1, 1], ["edit", 2, 2]], [["Editor", 1, 2]]):
            self.assertEqual(resolve("CLICK Edit", words, [])["op"], "ask")
        self.assertEqual(
            resolve("CLICK Edit", [["edit", 12, 30]], []),
            {"op": "click", "x": 12, "y": 30},
        )

    def test_continues_one_step_after_approval(self):
        commands = "CLICK Name\nTYPE Alice\nKEY tab\nSCROLL down"
        previous = [{"op": "click", "x": 10, "y": 30}]
        for action in [
            {"op": "type", "text": "Alice"},
            {"op": "key", "key": "tab"},
            {"op": "scroll", "dy": -3},
        ]:
            self.assertEqual(resolve(commands, [], previous), action)
            previous.append(action)
        self.assertEqual(resolve(commands, [], previous)["op"], "ask")

    def test_does_not_follow_unknown_or_conflicting_steps(self):
        self.assertEqual(
            resolve("CLICK Edit\nunknown", [["Edit", 1, 3]], [])["op"], "ask"
        )
        self.assertEqual(
            resolve("TYPE beta\nKEY enter", [], [{"op": "type", "text": "alpha"}])[
                "op"
            ],
            "ask",
        )

    @patch("urllib.request.build_opener")
    def test_local_request(self, opener):
        opener.return_value.open.return_value = io.BytesIO(
            b'{"choices":[{"message":{"content":"CLICK Edit"}}]}'
        )
        with patch("glidepad.core.ocr", return_value=[["Edit", 10, 15]]):
            model = Planner("http://127.0.0.1:17834/v1", "qwen", labels=True)
            action = model.step("Choose Edit", Image.new("RGB", (20, 20)), [])
            self.assertEqual(action, {"op": "click", "x": 10, "y": 15})
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.host, "127.0.0.1:17834")
        self.assertEqual(
            json.loads(request.data)["messages"][-1],
            {"role": "user", "content": "Choose Edit"},
        )
