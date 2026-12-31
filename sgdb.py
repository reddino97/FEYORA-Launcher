"""Minimal SteamGridDB client for covers and backgrounds."""
import re
import unicodedata
import urllib.parse

import requests

BASE = "https://www.steamgriddb.com/api/v2"
TIMEOUT = 10
UA = "FEYORA-Launcher/1.0"


class SgdbError(Exception):
    pass


def _get(key, path, params=None):
    try:
        response = requests.get(
            BASE + path,
            headers={"Authorization": f"Bearer {key}", "User-Agent": UA},
            params=params,
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise SgdbError("SteamGridDB non raggiungibile") from exc
    if response.status_code in (401, 403):
        raise SgdbError("Chiave API SteamGridDB non valida")
    try:
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise SgdbError("Risposta non valida da SteamGridDB") from exc
    if not isinstance(payload, dict) or payload.get("success") is not True:
        errors = payload.get("errors") if isinstance(payload, dict) else None
        raise SgdbError(str(errors or "Risposta non valida da SteamGridDB"))
    return payload.get("data") or []


def _norm(value):
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def validate(key):
    _get(key, "/search/autocomplete/portal")
    return True


def search(key, name):
    """The game with this title, or the most similar one."""
    results = _get(key, "/search/autocomplete/" + urllib.parse.quote(name or "", safe=""))
    if not isinstance(results, list) or not results:
        return {}
    wanted = _norm(name)
    return next((game for game in results if _norm(game.get("name")) == wanted), results[0])


def find_game_id(key, name, appid=None):
    if appid:
        try:
            game = _get(key, f"/games/steam/{urllib.parse.quote(str(appid), safe='')}")
            if isinstance(game, dict) and game.get("id"):
                return game["id"]
        except SgdbError:
            pass
    return search(key, name).get("id")


def _art(data, kind, limit):
    """The most voted first, after the ones too small for the screen are moved to the end."""
    import artwork      # it imports this module

    if not isinstance(data, list):
        return []
    data = [item for item in data if isinstance(item, dict) and item.get("url")]
    data.sort(key=lambda item: item.get("score") or 0, reverse=True)
    return artwork.rank(kind, [
        {"url": item["url"], "thumb": item.get("thumb") or item["url"],
         "width": item.get("width") or 0, "height": item.get("height") or 0}
        for item in data
    ])[:limit]


def covers(key, gid, limit=12):
    """Available cover artwork, vertical and sharp first."""
    return _art(_get(key, f"/grids/game/{gid}"), "cover", limit)


def backgrounds(key, gid, limit=12):
    """Available background artwork, large enough for the whole screen first."""
    return _art(_get(key, f"/heroes/game/{gid}"), "background", limit)


def art_for(key, name, appid=None):
    gid = find_game_id(key, name, appid)
    if not gid:
        return {"gid": None, "cover": None, "background": None}
    cover = next(iter(covers(key, gid, 1)), None)
    background = next(iter(backgrounds(key, gid, 1)), None)
    return {
        "gid": gid,
        "cover": cover and cover["url"],
        "background": background and background["url"],
        "found": {"cover": cover, "background": background},
    }
