import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import main
import settings


class SettingsTests(unittest.TestCase):
    def test_defaults_and_env_override_path(self):
        cfg = settings.AppSettings()
        self.assertTrue(cfg.auto_layout_switch)
        self.assertTrue(cfg.spellcheck_enabled)
        self.assertTrue(cfg.spellcheck_sentence_context)
        self.assertEqual(cfg.custom_dictionary, [])

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {settings.CONFIG_DIR_ENV: tmpdir}):
                resolved = settings.settings_path()
                self.assertEqual(resolved, Path(tmpdir) / "settings.json")

    def test_save_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "settings.json"
            original = settings.AppSettings(
                auto_layout_switch=False,
                spellcheck_enabled=True,
                spellcheck_sentence_context=False,
                custom_dictionary=["Wayland", "wayland", "المتصفح", " bad word "],
            )
            settings.save_settings(original, target)
            loaded = settings.load_settings(target)
            self.assertFalse(loaded.auto_layout_switch)
            self.assertTrue(loaded.spellcheck_enabled)
            self.assertFalse(loaded.spellcheck_sentence_context)
            self.assertEqual(loaded.custom_dictionary, ["wayland", "المتصفح"])

    def test_corrupt_or_missing_json_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = Path(tmpdir) / "missing.json"
            self.assertEqual(settings.load_settings(missing), settings.AppSettings())

            corrupt = Path(tmpdir) / "corrupt.json"
            corrupt.write_text("{not valid json", encoding="utf-8")
            self.assertEqual(settings.load_settings(corrupt), settings.AppSettings())

            wrong_type = Path(tmpdir) / "array.json"
            wrong_type.write_text("[1, 2, 3]", encoding="utf-8")
            self.assertEqual(settings.load_settings(wrong_type), settings.AppSettings())

    def test_custom_dictionary_add_remove_and_casefold(self):
        cfg = settings.AppSettings()
        self.assertTrue(cfg.add_custom_word("  GitHub "))
        self.assertFalse(cfg.add_custom_word("github"))
        self.assertFalse(cfg.add_custom_word("two words"))
        self.assertFalse(cfg.add_custom_word(""))
        self.assertTrue(cfg.has_custom_word("GITHUB"))
        self.assertTrue(cfg.remove_custom_word("GitHub"))
        self.assertFalse(cfg.has_custom_word("github"))

    def test_typing_monitor_uses_default_settings_without_reading_disk(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            custom_file = Path(tmpdir) / "settings.json"
            settings.save_settings(
                settings.AppSettings(auto_layout_switch=False, spellcheck_enabled=False),
                custom_file,
            )
            with patch.dict(os.environ, {settings.CONFIG_DIR_ENV: tmpdir}):
                monitor = main.TypingMonitor(lambda _status: None)
            self.assertTrue(monitor.settings.auto_layout_switch)
            self.assertTrue(monitor.settings.spellcheck_enabled)


if __name__ == "__main__":
    unittest.main()
