"""UI translations. Strings live in app/i18n/<lang>.json; API data stays language-independent (codes, enums)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LANGS = {"en": "ltr", "ar": "rtl"}
DEFAULT = "en"
DIR = Path(__file__).resolve().parents[1] / "i18n"


@lru_cache
def messages(lang: str) -> dict[str, str]:
    base = json.loads((DIR / f"{DEFAULT}.json").read_text(encoding="utf-8"))
    if lang != DEFAULT:
        base = base | json.loads((DIR / f"{lang}.json").read_text(encoding="utf-8"))
    return base


def pick_lang(cookie: str | None, accept: str | None) -> str:
    if cookie in LANGS:
        return cookie
    if accept and accept.lower().startswith("ar"):
        return "ar"
    return DEFAULT


def translator(lang: str):
    table = messages(lang)

    def t(key: str, **kw) -> str:
        text = table.get(key, key)
        return text.format(**kw) if kw else text

    return t
