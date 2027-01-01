"""Il file di backup di FEYORA: impostazioni, chiavi dei servizi e scelte fatte sui giochi.

Restano fuori gli accessi agli account (Steam, Epic): sul nuovo computer si rifanno, e un file
finito nelle mani sbagliate non li contiene.
"""
import json
import re
import time

import themes

KIND, VERSION = "feyora-backup", 1
MAX_BYTES = 8 * 1024 * 1024
PRIVATE = ("steam_web_api_key", "steam_id", "onboarding_version", "setup_step")
KEYS = ("sgdb_key", "itad_key")     # assenti nel backup, non cancellano quelle che ci sono
LISTS = ("favorites", "hidden_games", "emu_dlc_games")
LINKS = ("custom_covers", "custom_backgrounds")     # solo indirizzi web: i file restano sul PC
NUMBERS = ("playtime", "last_played")
_MAX_TEXT, _MAX_ITEMS = 4096, 20000


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1e12


def _text(value):
    return isinstance(value, str) and len(value) <= _MAX_TEXT


def _link(value):
    return _text(value) and re.match(r"https?://", value)


def _position(value):
    return isinstance(value, dict) and all(
        _number(value.get(axis)) and value[axis] <= 100 for axis in "xy")


def _matching(default, value):
    """Le parti di `value` con la stessa forma di `default`; None se non ce ne sono."""
    if isinstance(default, dict):
        if not isinstance(value, dict):
            return None
        found = {name: _matching(item, value[name]) for name, item in default.items() if name in value}
        return {name: item for name, item in found.items() if item is not None}
    if isinstance(default, bool) or isinstance(value, bool):
        return value if isinstance(default, bool) and isinstance(value, bool) else None
    if isinstance(default, int):
        return value if _number(value) else None
    if isinstance(default, str):
        return value if _text(value) else None
    return value if isinstance(value, list) and len(value) <= _MAX_ITEMS else None


def _entries(value, valid):
    if not isinstance(value, dict):
        return {}
    return {name: item for name, item in list(value.items())[:_MAX_ITEMS] if _text(name) and valid(item)}


def filename():
    return f"FEYORA-backup-{time.strftime('%Y-%m-%d')}.json"


def export(data, defaults):
    """defaults: le impostazioni di fabbrica, che dicono anche quali esistono."""
    settings = _matching(defaults, data.get("settings") or {})
    for name in PRIVATE:
        settings.pop(name, None)
    customs = [{name: game[name] for name in ("name", "desktop_id", "launch_exe") if game.get(name)}
               for game in data.get("custom_games") or ()]
    content = {
        "kind": KIND, "version": VERSION, "created": int(time.time()), "settings": settings,
        "custom_games": customs,
        "cover_positions": _entries(data.get("cover_positions"), _position),
        **{name: list(data.get(name) or ()) for name in LISTS},
        **{name: _entries(data.get(name), _link) for name in LINKS},
        **{name: _entries(data.get(name), _number) for name in NUMBERS}}
    return json.dumps(content, ensure_ascii=False, indent=1).encode()


def read(raw, defaults):
    """Il contenuto controllato di un file di backup. ValueError se non lo e'."""
    try:
        content = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ValueError("not_backup") from exc
    if not isinstance(content, dict) or content.get("kind") != KIND:
        raise ValueError("not_backup")
    if not isinstance(content.get("version"), int) or content["version"] > VERSION:
        raise ValueError("newer")
    settings = _matching(defaults, content.get("settings")) or {}
    if "theme" in settings:
        themes.migrate(settings)
    for name in (*PRIVATE, *(name for name in KEYS if not settings.get(name))):
        settings.pop(name, None)
    customs = content.get("custom_games")
    return {
        "settings": settings,
        "custom_games": [
            {name: game[name] for name in ("name", "desktop_id", "launch_exe") if _text(game.get(name))}
            for game in (customs if isinstance(customs, list) else ())[:_MAX_ITEMS]
            if isinstance(game, dict)],
        "cover_positions": _entries(content.get("cover_positions"), _position),
        **{name: [item for item in (content.get(name) if isinstance(content.get(name), list) else ())
                  if _text(item)][:_MAX_ITEMS] for name in LISTS},
        **{name: _entries(content.get(name), _link) for name in LINKS},
        **{name: _entries(content.get(name), _number) for name in NUMBERS}}


def merge(data, content):
    """Unisce a `data` tutto tranne impostazioni e app: niente di cio' che c'e' va perso."""
    for name in LISTS:
        data[name] = list(dict.fromkeys([*(data.get(name) or ()), *content[name]]))
    for name in (*LINKS, "cover_positions"):
        data[name] = {**(data.get(name) or {}), **content[name]}
    for name in NUMBERS:
        current = data.setdefault(name, {})
        for game, value in content[name].items():
            current[game] = max(current.get(game) or 0, value)
