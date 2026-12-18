import shutil
import subprocess
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw, ImageFont

from glidepad.local_guide import parse, resolve

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def word(label, x, y, width, line=1, confidence=90, block=1):
    return (
        f"5\t1\t{block}\t1\t{line}\t1\t{x}\t{y}\t{width}\t20\t{confidence}\t{label}\n"
    )


class Commands(unittest.TestCase):
    def test_one_visible_label(self):
        for request, op, name in (
            ("Show me where Save As is.", "point", "Save As"),
            ("Where's Help?", "point", "Help"),
            ("Where is the Edit menu?", "point", "Edit"),
            ("Where do I turn on dark mode?", "point", "dark mode"),
            ("Show me where to change the chart type", "point", "chart type"),
            ("Could you please point to the Send button?", "point", "Send"),
            ("Please, highlight Next.", "highlight", "Next"),
            ("Draw a circle around the New File button", "highlight", "New File"),
            ("circle the File menu", "highlight", "File"),
            ("Click on the Next button, please!", "click", "Next"),
            ("Double click on Budget", "double_click", "Budget"),
            ("Right-click the “New Link” button", "right_click", "New Link"),
        ):
            with self.subTest(request=request):
                self.assertEqual(parse(request), (op, name))

    def test_skip_incomplete_or_unrelated_requests(self):
        for text in (
            "open File",
            "Type click Send",
            "click on",
            "click the",
            "click File\nclick Next",
            "click Next and then click Submit",
            "show me how to print",
            "don't click Remove",
            "Highlight " + "a" * 121,
        ):
            self.assertIsNone(parse(text), text)


class Guidance(unittest.TestCase):
    def setUp(self):
        self.image = Image.new("RGB", (320, 160), "white")
        self.original = (640, 320)

    def result(self, request, body):
        with patch("glidepad.local_guide.subprocess.run") as run:
            run.return_value.stdout = (HEADER + body).encode()
            result = resolve(parse(request), self.image, self.original)
        self.assertEqual(run.call_args.args[0][0], "tesseract")
        self.assertEqual(run.call_args.args[0][-1], "tsv")
        return result

    def test_trusted_menu_coordinates(self):
        editor = Mock()
        editor.menu_point.return_value = (422, 80)
        with patch("glidepad.local_guide.subprocess.run") as run:
            op = resolve(parse("Where is File?"), self.image, self.original, editor)
            self.assertEqual(op, {"op": "point", "x": 211, "y": 40, "text": "File"})
            editor.menu_point.return_value = (0, 0)
            op = resolve(parse("Highlight File"), self.image, self.original, editor)
            self.assertEqual((op["x"], op["y"]), (0, 0))
            self.assertTrue(0 < op["width"] <= 320 and 0 < op["height"] <= 160)
            for point in ((-1, 40), (640, 320), (639, 319), (0, False)):
                editor.menu_point.return_value = point
                op = resolve(parse("Click View"), self.image, self.original, editor)
                self.assertEqual(op["op"], "ask")
            run.assert_not_called()

    def test_multiword_labels_scaled_and_clipped(self):
        body = word("Save", 2, 2, 40) + word("AS...", 46, 2, 20)
        self.assertEqual(
            self.result("Highlight Save As", body),
            {
                "op": "highlight",
                "text": "Save As",
                "x": 0,
                "y": 0,
                "width": 38,
                "height": 15,
            },
        )
        for text, op in (
            ("Click Save As", "click"),
            ("Double-click Save As", "double_click"),
            ("Right click Save As", "right_click"),
        ):
            self.assertEqual(self.result(text, body), {"op": op, "x": 17, "y": 6})
        mark = self.result("circle next", word("Next", 600, 300, 40))
        self.assertEqual(mark["x"] + mark["width"], self.image.width)
        self.assertEqual(mark["y"] + mark["height"], self.image.height)

    def test_no_accidental_merge(self):
        start = word("Save", 20, 20, 60)
        for last in (
            word("As", 84, 20, 20, line=2),
            word("As", 84, 20, 20, block=2),
            word("As", 84, 20, 20, confidence=10),
            word("As", 84, 60, 20),
            word("As", 150, 20, 20),
            word("Aside", 84, 20, 20),
        ):
            self.assertEqual(self.result("click Save As", start + last)["op"], "ask")

    def test_missing_ambiguous_and_malformed(self):
        first = word("Next", 20, 20, 32)
        for body in (
            "",
            first + word("NEXT", 100, 20, 32),
            first + word("NEXT", 100, 20, 32, confidence=5),
            word("Next", -1, 20, 40),
            word("Next", 630, 20, 40),
        ):
            self.assertEqual(self.result("click Next", body)["op"], "ask")

    def test_missing_or_stalled_ocr(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("tesseract", 15)):
            with patch("glidepad.local_guide.subprocess.run", side_effect=error):
                result = resolve(parse("Point to Save"), self.image, self.original)
                self.assertEqual(result["op"], "ask")
                self.assertIn("Tesseract", result["text"])

    @unittest.skipUnless(shutil.which("tesseract"), "Needs Tesseract")
    def test_reads_visible_label_in_real_image(self):
        draw = ImageDraw.Draw(self.image)
        draw.text(
            (60, 50), "Save As", font=ImageFont.load_default(size=26), fill="black"
        )
        action = resolve(parse("Point to Save As"), self.image, self.original)
        self.assertEqual(action["op"], "point", action)
        self.assertTrue(60 <= action["x"] <= 160 and 50 <= action["y"] <= 80)


if __name__ == "__main__":
    unittest.main()
