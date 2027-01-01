"""I testi di FEYORA che nascono in Python: overlay, pagina del telefono ed errori del server.

L'interfaccia ha il suo dizionario (tools/i18n_part*.py). Qui l'italiano e l'inglese stanno nel
codice che li usa, e le altre dieci lingue nelle tabelle texts_*.py, con l'inglese per chiave.
"""
from __future__ import annotations

import functools
import re

import texts_errors
import texts_helper
import texts_overlay

CODES = ("es", "fr", "de", "pt-BR", "ru", "zh", "ja", "ko", "tr", "pl")
LANGUAGES = ("it", "en", *CODES)


@functools.cache
def _table() -> dict[str, dict[str, str]]:
    table = {}
    for module in (texts_errors, texts_helper, texts_overlay):
        for line in module.TABLE.strip().splitlines():
            english, *others = line.split("|")
            if len(others) != len(CODES):
                raise ValueError(f"{module.__name__}: {len(others)} lingue in {english!r}")
            table[english] = dict(zip(CODES, others))
    return table


def language(tag) -> str:
    """La lingua di FEYORA piu' vicina a un codice o a un Accept-Language; l'inglese se non c'e'."""
    for part in str(tag or "").split(","):
        code = part.split(";")[0].strip().lower().split("-")[0].split("_")[0]
        for known in LANGUAGES:
            if code and known.lower().split("-")[0] == code:
                return known
    return "en"


def text(english: str, code: str, key: str = "") -> str:
    """Un testo scritto in inglese, in un'altra lingua."""
    table = _table()
    row = table.get(f"@{key}") or table.get(english) or {}
    return row.get(code, english)


def translator(code: str):
    """tr(italiano, inglese) -> il testo in quella lingua."""
    if code == "it":
        return lambda italian, _english: italian
    return lambda _italian, english: text(english, code)


def labels(source: dict[str, dict[str, str]], code: str) -> dict[str, str]:
    """Un dizionario {"it": {...}, "en": {...}} completato per la lingua chiesta."""
    if code in source:
        return source[code]
    return {key: text(english, code, key) for key, english in source["en"].items()}


@functools.cache
def _errors():
    """[(espressione dell'italiano, inglese)]: {nome} vale per qualsiasi testo."""
    found = []
    for line in texts_errors.ITALIAN.strip().splitlines():
        italian, english = line.split("|")
        pattern = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", re.escape(italian))
        found.append((re.compile(pattern, re.S), english))
    return found


def error(italian, code: str):
    """Un messaggio d'errore del server; cio' che non e' in tabella resta com'e'."""
    if code == "it" or not isinstance(italian, str) or " " not in italian:
        return italian
    for pattern, english in _errors():
        match = pattern.fullmatch(italian)
        if match:
            result = text(english, code)
            for name, value in match.groupdict().items():
                result = result.replace(f"{{{name}}}", error(value, code))
            return result
    return italian
