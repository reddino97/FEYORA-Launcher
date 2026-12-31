"""Copertine e sfondi: da dove arrivano e quali sono abbastanza definiti per lo schermo."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import requests

import sgdb
import steam_local

# Quanti pixel servono perche' l'immagine, ritagliata per riempire, non venga ingrandita:
# la tessera scelta della Home e lo schermo intero.
NEEDED = {"cover": (600, 800), "wide": (600, 375), "background": (1920, 1080)}
ENOUGH = .95
FAILED = (requests.RequestException, sgdb.SgdbError, ValueError, KeyError, TypeError,
          AttributeError)
STEAM_IMAGES = "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/"
SCREENSHOTS = 8


def definition(kind: str, size) -> float:
    """1 = giusta, meno di 1 = verra' ingrandita e si vedra' sgranata. Senza misure vale 0."""
    if not size or not all(size):
        return 0
    return min(size[0] / NEEDED[kind][0], size[1] / NEEDED[kind][1])


def is_sharp(kind: str, size) -> bool:
    return definition(kind, size) >= ENOUGH


def _size(item: dict):
    return item.get("width"), item.get("height")


def rank(kind: str, items: list[dict]) -> list[dict]:
    """Prima quelle definite, nell'ordine in cui sono; poi le altre, dalla piu' grande."""
    sharp = [item for item in items if is_sharp(kind, _size(item))]
    small = [item for item in items if not is_sharp(kind, _size(item))]
    upright = kind == "cover"
    if kind != "background":        # copertine: prima quelle con la forma della tessera
        sharp.sort(key=lambda item: (item["height"] >= item["width"]) != upright)
    return sharp + sorted(small, key=lambda item: -definition(kind, _size(item)))


def choose(kind: str, official: str | None, measure, found: dict | None) -> str | None:
    """Fra l'immagine ufficiale e quella di SteamGridDB: la seconda, se non e' piu' sgranata."""
    if not found or not official:
        return (found or {}).get("url") or official
    size = _size(found)
    if not all(size) or is_sharp(kind, size):
        return found["url"]
    better = definition(kind, measure(official)) > definition(kind, size)
    return official if better else found["url"]


def _steam_app(name: str, similar: bool = False) -> dict:
    """Il gioco con questo titolo; similar = in mancanza, il piu' vicino (cercato a mano)."""
    answer = requests.get("https://store.steampowered.com/api/storesearch/",
                          params={"term": name, "l": "english", "cc": "US"}, timeout=4)
    answer.raise_for_status()
    found = answer.json().get("items") or []
    return next((item for item in found if sgdb._norm(item.get("name")) == sgdb._norm(name)),
                found[0] if found and similar else {})


def _screenshots(appid) -> list[dict]:
    answer = requests.get("https://store.steampowered.com/api/appdetails",
                          params={"appids": appid, "filters": "screenshots"}, timeout=6)
    answer.raise_for_status()
    data = (answer.json().get(str(appid)) or {}).get("data") or {}
    return [{"url": shot["path_full"], "thumb": shot["path_thumbnail"], "source": "Steam",
             "shot": True, "width": 1920, "height": 1080}
            for shot in (data.get("screenshots") or [])[:SCREENSHOTS]]


def _steam(name: str, appid, similar: bool = False) -> tuple[list[dict], list[dict]]:
    """Copertine e sfondi dal catalogo di Steam, che ha anche i giochi venduti altrove."""
    title = ""
    try:
        if not appid:
            app = _steam_app(name, similar)
            appid, title = app.get("id"), app.get("name")
        if not appid:
            return [], []
    except FAILED:
        return [], []
    try:
        art = steam_local.details([appid]).get(str(appid)) or {}
    except FAILED:
        art = {}
    covers = [{"url": art.get("cover") or f"{STEAM_IMAGES}{appid}/library_600x900.jpg"},
              {"url": f"{STEAM_IMAGES}{appid}/header.jpg"}]
    backgrounds = [{"url": art.get("background") or f"{STEAM_IMAGES}{appid}/library_hero.jpg"}]
    for item in covers + backgrounds:
        item["source"] = "Steam"
    try:
        backgrounds += _screenshots(appid)
    except FAILED:
        pass
    if similar:
        for item in covers + backgrounds:
            item["game"] = title
    return covers, backgrounds


def _steamgriddb(key: str, gid, name: str, appid,
                 similar: bool = False) -> tuple[list[dict], list[dict]]:
    if not key:
        return [], []
    extra = {"source": "SteamGridDB"}
    try:
        if similar:
            game = sgdb.search(key, name)
            gid, extra["game"] = game.get("id"), game.get("name")
        else:
            gid = gid or sgdb.find_game_id(key, name, appid)
        found = (sgdb.covers(key, gid, 30), sgdb.backgrounds(key, gid, 30)) if gid else ([], [])
    except FAILED:
        return [], []
    return tuple([{**item, **extra} for item in items] for items in found)


def search(name: str, key: str, wide: bool, measure) -> tuple[list[dict], list[dict]]:
    """Come suggestions, per un titolo scritto dall'utente. "game" = a quale gioco appartiene."""
    return suggestions({"name": name}, key, None, wide, measure, similar=True)


def suggestions(game: dict, key: str, gid, wide: bool, measure,
                similar: bool = False) -> tuple[list[dict], list[dict]]:
    """(copertine, sfondi) da proporre, le piu' definite per prime. measure(url) -> misure."""
    name, appid = game["name"], game.get("appid")
    with ThreadPoolExecutor(8) as pool:
        steam = pool.submit(_steam, name, appid, similar)
        others = pool.submit(_steamgriddb, key, gid, name, appid, similar).result()
        result = []
        for kind, own, catalog, community in zip(
                ("wide" if wide else "cover", "background"),
                (game.get("poster_url"), game.get("banner_url")), steam.result(), others):
            official = [{"url": own, "source": game.get("source") or "FEYORA"}] if own else []
            seen, items = set(), []
            for item in official + catalog + community:
                if item["url"] not in seen:
                    seen.add(item["url"])
                    items.append(item)
            # Le misure mancano solo per le ufficiali: chi non risponde non si propone.
            unknown = [item for item in items if not item.get("width")
                       and item["source"] != "SteamGridDB"]
            for item, size in zip(unknown, pool.map(measure, [item["url"] for item in unknown])):
                item["width"], item["height"] = size or (0, 0)
            items = [item for item in items if item not in unknown or item["width"]
                     or item["url"] == own]
            result.append([{**item, "sharp": is_sharp(kind, _size(item))}
                           for item in rank(kind, items)])
    return result[0], result[1]
