from __future__ import annotations

import json
from pathlib import Path


def language_dir() -> Path:
    return Path(__file__).resolve().parent / "data" / "i18n"


def available_languages() -> list[str]:
    return sorted(path.stem for path in language_dir().glob("*.json")) or ["ja"]


def load_language(code: str) -> dict[str, str]:
    path = language_dir() / f"{code}.json"
    if not path.exists():
        path = language_dir() / "ja.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    return {str(k): str(v) for k, v in data.items()}


class Translator:
    def __init__(self, code: str = "ja"):
        self.code = code if (language_dir() / f"{code}.json").exists() else "ja"
        self.messages = load_language(self.code)

    def t(self, key: str, **kwargs) -> str:
        text = self.messages.get(key, key)
        return text.format(**kwargs) if kwargs else text
