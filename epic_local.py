"""Libreria Epic letta dai file dell'Epic Games Launcher installato su questo PC.

Titoli posseduti, copertine, ore e ultimo avvio sono gia' nella cache del client: con lui
installato non serve collegare l'account a FEYORA. Si leggono solo questi file, mai l'accesso.
"""
import glob
import json
import os
from datetime import datetime

COVERS = ("DieselGameBoxTall", "OfferImageTall")
BACKGROUNDS = ("DieselGameBox", "OfferImageWide", "DieselStoreFrontWide")
PLATFORMS = {"Windows", "Win32"}


def _read(path, default):
    """JSON del client; se manca, e' rotto o ha cambiato forma vale `default`."""
    try:
        with open(path, encoding="utf-8") as file:
            value = json.load(file)
    except (OSError, ValueError, TypeError):
        return default
    return value if isinstance(value, type(default)) else default


def _items(path, kind):
    items = _read(path, {}).get("items")
    return items if isinstance(items, kind) else kind()


def _account_file(folder, name):
    """Il file dell'ultimo account usato: cambiandolo, quelli degli altri restano."""
    paths = glob.glob(os.path.join(glob.escape(folder), "cache", "prod", "account", "*", name))
    return max(paths, key=os.path.getmtime, default="")


def _image(item, kinds):
    images = {image.get("type"): image.get("url") for image in item.get("keyImages") or []
              if isinstance(image, dict)}
    url = next((images[kind] for kind in kinds if images.get(kind)), None)
    return url if str(url).startswith("https://") else None


def catalog(folder):
    """{id oggetto: scheda} di tutto cio' che il client conosce."""
    entries = _items(os.path.join(folder, "cache", "prod", "catalog-cache.json"), dict)
    return {key: entry["item"] for key, entry in entries.items()
            if isinstance(entry, dict) and isinstance(entry.get("item"), dict)}


def _is_pc_game(item):
    """Esclude contenuti aggiuntivi, abbonamenti e versioni per telefono."""
    categories = {category.get("path") for category in item.get("categories") or []
                  if isinstance(category, dict)}
    platforms = {name for release in item.get("releaseInfo") or [] if isinstance(release, dict)
                 for name in release.get("platform") or []}
    return ({"games", "applications"} <= categories and not item.get("mainGameItem")
            and (not platforms or bool(platforms & PLATFORMS)))


def available(folder):
    return bool(folder and _account_file(folder, "library-cache.json"))


def owned_games(folder):
    """I giochi per PC dell'account usato nel client, come epic_account.get_owned_games()."""
    known, games = catalog(folder), {}
    for record in _items(_account_file(folder, "library-cache.json"), list):
        ids = record.get("appId") if isinstance(record, dict) else None
        if not isinstance(ids, dict) or not ids.get("appName") or not record.get("owned", True):
            continue
        item = known.get(ids.get("itemId"))
        if item and _is_pc_game(item):
            games.setdefault(ids["appName"], {
                "appid": ids["appName"], "name": item.get("title") or record.get("title") or ids["appName"],
                "namespace": ids.get("namespaceId") or "", "catalog_item_id": ids["itemId"],
                "cover_url": _image(item, COVERS) or _image(item, BACKGROUNDS),
                "background_url": _image(item, BACKGROUNDS)})
    return sorted(games.values(), key=lambda game: game["name"].casefold())


def _timestamp(text):
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def details(folder):
    """Funzione che da' titolo, immagini, ore, ultimo avvio e spazio di un gioco installato."""
    known = catalog(folder)
    hours = {item.get("artifactId"): item.get("totalTime")
             for item in _items(_account_file(folder, "playtime-cache.json"), list)
             if isinstance(item, dict)}
    played = {}
    for account in _read(os.path.join(folder, "last-played.json"), {}).values():
        for key, date in (account.items() if isinstance(account, dict) else ()):
            played[key] = max(played.get(key, 0), _timestamp(date))
    sizes = {}
    for entry in _read(os.path.join(folder, "cache", "disk-size-cache.json"), {}).get("entries") or []:
        if isinstance(entry, dict) and isinstance(entry.get("app_id"), dict):
            sizes[entry["app_id"].get("appName")] = entry.get("bytes")

    def number(value):
        return value if isinstance(value, (int, float)) and value > 0 else 0

    def find(namespace, item_id, app_name):
        item = known.get(item_id) or {}
        return {"name": item.get("title"),
                "poster_url": _image(item, COVERS), "banner_url": _image(item, BACKGROUNDS),
                "store_hours": round(number(hours.get(app_name)) / 3600, 4),
                "last_played": played.get(f"{namespace}:{item_id}:{app_name}", 0),
                "size_bytes": int(number(sizes.get(app_name)))}
    return find
