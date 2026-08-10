import json
from pathlib import Path
import tempfile
import unittest

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "doubletake_gtk"))

from i18n import I18n, load_language, save_language  # noqa: E402


LOCALE_DIR = Path(__file__).resolve().parents[1] / "doubletake_gtk" / "locale"


class I18nTests(unittest.TestCase):
    def test_all_languages_translate_and_format(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            i18n = I18n(settings, LOCALE_DIR)
            expected = {
                "en": "Apple TV · Available",
                "ko": "Apple TV · 연결 가능",
                "ja": "Apple TV · 接続可能",
            }
            for language, text in expected.items():
                i18n.set_language(language, persist=False)
                self.assertEqual(i18n.gettext("{kind} · Available", kind="Apple TV"), text)

    def test_language_is_persisted_without_discarding_other_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            settings.write_text(json.dumps({"future-option": True}), encoding="utf-8")
            save_language(settings, "ja")
            self.assertEqual(load_language(settings), "ja")
            self.assertTrue(json.loads(settings.read_text())["future-option"])
            self.assertEqual(settings.stat().st_mode & 0o777, 0o600)

    def test_invalid_saved_language_falls_back_to_supported_language(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            settings.write_text('{"language": "xx"}', encoding="utf-8")
            self.assertIn(load_language(settings), {"en", "ko", "ja"})


if __name__ == "__main__":
    unittest.main()
