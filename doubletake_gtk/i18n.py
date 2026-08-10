"""Runtime language selection backed by standard gettext catalogs."""

from __future__ import annotations

import gettext
import json
import locale
import os
from pathlib import Path
from typing import Any


DOMAIN = "doubletake-gtk"
LANGUAGE_CODES = ("en", "ko", "ja")
LANGUAGE_NAMES = ("English", "한국어", "日本語")


def system_language() -> str:
    """Choose one of the supported languages from the current locale."""
    current = locale.getlocale()[0] or os.environ.get("LANG", "")
    code = current.split("_", 1)[0].split("-", 1)[0].lower()
    return code if code in LANGUAGE_CODES else "en"


def load_language(settings_path: Path) -> str:
    try:
        raw = json.loads(settings_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return system_language()
    language = raw.get("language") if isinstance(raw, dict) else None
    return language if language in LANGUAGE_CODES else system_language()


def save_language(settings_path: Path, language: str) -> None:
    if language not in LANGUAGE_CODES:
        raise ValueError(f"Unsupported language: {language}")
    settings: dict[str, Any] = {}
    try:
        raw = json.loads(settings_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            settings.update(raw)
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        pass
    settings["language"] = language
    settings_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    settings_path.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    settings_path.chmod(0o600)


class I18n:
    def __init__(self, settings_path: Path, locale_dir: Path):
        self.settings_path = settings_path
        self.locale_dir = locale_dir
        self.language = load_language(settings_path)
        self._translation: gettext.NullTranslations = gettext.NullTranslations()
        self.set_language(self.language, persist=False)

    def set_language(self, language: str, persist: bool = True) -> None:
        if language not in LANGUAGE_CODES:
            raise ValueError(f"Unsupported language: {language}")
        self.language = language
        self._translation = gettext.translation(
            DOMAIN,
            localedir=self.locale_dir,
            languages=[language],
            fallback=True,
        )
        if persist:
            save_language(self.settings_path, language)

    def gettext(self, message: str, **values: object) -> str:
        translated = self._translation.gettext(message)
        return translated.format(**values) if values else translated
