import os
import tkinter as tk
import unittest
from unittest.mock import Mock

from glidepad.core import Planner
from glidepad.preferences import ADAPTER, LOCAL, Preferences, _valid_endpoint, show
from glidepad.shortcut import CHORDS


class Defaults(unittest.TestCase):
    def test_defaults_are_reviewed_and_offline(self):
        p = Preferences()
        self.assertTrue(p.control)
        self.assertFalse(p.hands_free)
        self.assertIsNone(p.planner)
        self.assertEqual(p.instructions, "")
        self.assertEqual(p.speed, "Balanced")
        self.assertEqual(p.shortcut, "Ctrl+Space")

    def test_connection_validation(self):
        for url in (
            "https://api.example.com/v1",
            "http://127.0.0.1:123/v1",
            "http://[::1]",
        ):
            self.assertTrue(_valid_endpoint(url))
        for url in (
            "http://example.com",
            "http://localhost@evil.example/v1",
            "https://user:pwd@example.com/v1",
            "https://host/v1?token=secret",
            "https://host/v1#part",
            "http://[abc",
            "http://localhost:bad",
            "https://",
        ):
            self.assertFalse(_valid_endpoint(url))


@unittest.skipUnless(os.getenv("GLIDEPAD_ISOLATED") == "1", "Requires disposable X11")
class Settings(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.save = Mock()
        self.closed = Mock()

    def open(self, prefs=None):
        self.w = show(self.root, prefs or Preferences(), self.save, self.closed)
        self.w.update()
        self.get = self.w.nametowidget
        self.assertIs(self.w.grab_current(), self.w)

    def pick(self, field, value):
        box = self.get(field)
        box.set(value)
        box.event_generate("<<ComboboxSelected>>")
        self.w.update()

    def apply(self):
        self.get("actions.save").invoke()
        self.save.assert_called_once()
        self.closed.assert_called_once()
        self.assertFalse(self.w.winfo_exists())
        return self.save.call_args.args[0]

    def test_local_only_and_hands_free_require_explicit_selection(self):
        self.open()
        self.assertEqual(self.get("model.provider").get(), LOCAL)
        self.assertFalse(self.get("model.key").winfo_ismapped())
        self.get("general.hands").invoke()
        self.pick("general.shortcut", CHORDS[1])
        self.pick("general.speed", "Deliberate")
        result = self.apply()
        self.assertTrue(result.hands_free)
        self.assertEqual(result.shortcut, CHORDS[1])
        self.assertEqual(result.speed, "Deliberate")
        self.assertIsNone(result.planner)

    def test_guidance_only_blocks_hands_free(self):
        self.open(Preferences(hands_free=True))
        self.get("general.control").invoke()
        self.assertEqual(self.get("general.hands")["state"], "disabled")
        result = self.apply()
        self.assertFalse(result.control)
        self.assertFalse(result.hands_free)

    def test_escape_and_cancel_discard_edits(self):
        prefs = Preferences(planner=Planner("https://example.com/v1", "test", "secret"))
        for event in ("escape", "cancel"):
            self.closed.reset_mock()
            self.open(prefs)
            self.pick("model.provider", LOCAL)
            if event == "escape":
                self.w.event_generate("<Escape>")
            else:
                self.get("actions.cancel").invoke()
            self.closed.assert_called_once()
            self.save.assert_not_called()
            self.assertEqual(prefs.planner.key, "secret")
            self.assertNotIn("secret", repr(prefs))

    def test_connect_and_change_sharing(self):
        self.open()
        self.pick("model.provider", "llama.cpp (local)")
        self.assertEqual(self.get("model.mode").get(), "Task only")
        self.assertFalse(self.get("model.instructions").winfo_ismapped())
        self.assertIn("only your request", self.get("model.privacy")["text"])
        self.pick("model.mode", "Screen text")
        self.assertIn("screen text", self.get("model.privacy")["text"])
        self.get("model.instructions").insert("end", "Keep answers brief.")
        result = self.apply()
        self.assertEqual(result.instructions, "Keep answers brief.")
        self.assertTrue(result.planner.interactive)
        self.assertTrue(result.planner.text_only)
        self.assertFalse(result.planner.labels)

    def test_invalid_configuration_and_credential_isolation(self):
        prefs = Preferences(planner=Planner("https://example.com/v1", "test", "secret"))
        self.open(prefs)
        self.assertTrue(self.get("model.key")["show"])
        self.assertIn("screenshots", self.get("model.privacy")["text"])
        api = self.get("model.endpoint")
        api.delete(0, "end")
        api.insert(0, "http://example.org")
        self.assertEqual(self.get("model.key").get(), "")
        self.get("actions.save").invoke()
        self.save.assert_not_called()
        self.closed.assert_not_called()
        self.pick("model.provider", "OpenRouter")
        self.get("actions.save").invoke()
        self.save.assert_not_called()
        self.get("model.key").insert(0, "other")
        self.pick("model.provider", "Ollama (local)")
        result = self.apply()
        self.assertEqual(result.planner.key, "")
        self.assertEqual(prefs.planner.key, "secret")

    def test_remove_provider(self):
        self.open(Preferences(planner=Planner("https://example.com", "demo")))
        self.pick("model.provider", LOCAL)
        self.assertIsNone(self.apply().planner)

    def test_adapter_controls_readonly_other_settings_editable(self):
        planner = Planner("", "CLI", command=("adapter", "--demo"))
        self.open(Preferences(planner=planner))
        provider = self.get("model.provider")
        self.assertEqual(provider.get(), ADAPTER)
        self.assertTrue(provider.instate(["disabled"]))
        self.assertFalse(self.get("model.endpoint").winfo_ismapped())
        self.assertIn("adapter", self.get("model.privacy")["text"])
        self.pick("general.speed", "Fast")
        result = self.apply()
        self.assertEqual(result.speed, "Fast")
        self.assertEqual(result.planner.command, planner.command)
        self.assertTrue(result.planner.interactive)
        self.assertFalse(planner.interactive)
