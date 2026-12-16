import io
import json
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from glidepad.bridge import Session
from glidepad.core import Desktop, Planner, unchanged, validate


class Tests(unittest.TestCase):
    def setUp(self):
        self.im = Image.new("RGB", (640, 400), "white")
        self.click = {"op": "click", "x": 100, "y": 100}

    def test_bad_actions(self):
        for bad in [
            [],
            None,
            {},
            {"op": "run"},
            dict(self.click, x=True),
            dict(self.click, y=400),
            dict(self.click, x=-1),
            dict(self.click, extra="bad"),
            {"op": "type", "text": "a\nb"},
            {"op": "scroll", "dy": 0},
            {"op": "key", "key": "ctrl"},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate(bad, self.im.size)

    def test_local_change(self):
        im = self.im.copy()
        ImageDraw.Draw(im).rectangle((97, 97, 105, 105), fill="black")
        self.assertFalse(unchanged(self.im, im, self.click))

    def test_movement(self):
        self.assertFalse(unchanged(self.im, self.im.resize((320, 200)), self.click))
        self.assertTrue(unchanged(self.im, self.im.copy(), self.click))

    def test_stale_no_input(self):
        d = Mock(original=self.im.size)
        d.capture.return_value = Image.new("RGB", self.im.size, "black")
        with self.assertRaises(ValueError):
            Desktop.commit(d, self.im, self.click)
        d.mouse.click.assert_not_called()

    def test_scale(self):
        d = Mock(original=(1280, 800))
        d.capture.return_value = self.im
        Desktop.commit(d, self.im, self.click)
        self.assertEqual(d.mouse.position, (200, 200))

    def test_adapter(self):
        self.assertEqual(
            Planner("", "test", command=(sys.executable, "examples/adapter.py")).step(
                "test", self.im, []
            )["op"],
            "done",
        )

    @patch("urllib.request.build_opener")
    def test_provider(self, client):
        client.return_value.open.return_value = io.BytesIO(
            json.dumps(
                {"choices": [{"message": {"content": json.dumps(self.click)}}]}
            ).encode()
        )
        self.assertEqual(
            Planner("https://example.com/v1", "demo").step("test", self.im, []),
            self.click,
        )
        req = client.return_value.open.call_args.args[0]
        self.assertTrue(
            json.loads(req.data)["messages"][1]["content"][1]["image_url"][
                "url"
            ].startswith("data:image/png;base64,")
        )

    def test_reject_plaintext(self):
        with self.assertRaises(ValueError):
            Planner("http://example.org", "foo").step("test", self.im, [])

    @patch("glidepad.bridge.Desktop")
    @patch("glidepad.bridge.confirm", side_effect=[True, False])
    def test_denial_consumes_token(self, confirm, device):
        device.return_value.capture.return_value = self.im
        s = Session()
        token, _ = s.observe()
        for _ in range(2):
            with self.assertRaises(ValueError):
                s.act(token, self.click)
        device.return_value.commit.assert_not_called()
        self.assertEqual(confirm.call_count, 2)
