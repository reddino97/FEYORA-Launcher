"""Libreria Steam letta dai file del client, senza chiave Web API ne' account da collegare.

`packageinfo.vdf` elenca le applicazioni delle licenze possedute. Nomi e copertine arrivano
dal catalogo pubblico di Steam, a cui si inviano soltanto gli AppID.
"""
import glob
import json
import os
import re
import struct
import threading

import requests

from cache_manager import cache_manager

_CATALOG = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
_IMAGES = "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/"
_GAME = 0           # tipo "gioco" del catalogo: demo, DLC, strumenti e video ne hanno altri
_TOOLS = {"250820", "1118310", "3029110", "3056000"}   # SteamVR, RetroArch, Lepton
_CACHE = "steam-apps:1"
_lock = threading.Lock()


def _package_file(steam):
    return os.path.join(steam or "", "appcache", "packageinfo.vdf")


def available(steam):
    return bool(steam) and os.path.isfile(_package_file(steam))


def owned_ids(steam):
    """AppID delle licenze, tolti quelli che il client non mostra nella propria libreria."""
    try:
        with open(_package_file(steam), "rb") as file:
            data = file.read(64 * 1024 * 1024)
        shown = set(os.listdir(os.path.join(steam, "appcache", "librarycache")))
    except OSError:
        return set()
    owned = set()
    # VDF binario: "appids" apre un gruppo di interi a 32 bit con chiavi "0", "1", ...
    for group in re.finditer(rb"\x00appids\x00((?:\x02\d+\x00.{4})*)\x08", data, re.S):
        owned.update(str(struct.unpack("<I", value)[0])
                     for value in re.findall(rb"\x02\d+\x00(.{4})", group[1], re.S))
    return (owned & {name.partition("_")[0] for name in shown}) - _TOOLS


def _image(appid, assets, *names):
    """L'indirizzo, solo se diverso da quello che si ricava dall'AppID."""
    name = next((assets[name] for name in names if assets.get(name)), "")
    return f"{_IMAGES}{appid}/{name}" if re.fullmatch(r"[0-9a-f]{40}/[\w.]+", name) else None


def _download(appids):
    found = {appid: {} for appid in appids}    # vuoto = non e' un gioco: non si richiede ogni volta
    for start in range(0, len(appids), 50):
        query = {"ids": [{"appid": int(appid)} for appid in appids[start:start + 50]],
                 "context": {"language": "english", "country_code": "US"},
                 "data_request": {"include_assets": True}}
        answer = requests.get(_CATALOG, params={"input_json": json.dumps(query)}, timeout=15)
        answer.raise_for_status()
        for item in answer.json().get("response", {}).get("store_items") or []:
            appid, assets = str(item.get("appid")), item.get("assets") or {}
            if appid in found and item.get("success") == 1 and item.get("type") == _GAME and item.get("name"):
                found[appid] = {
                    "name": item["name"],
                    "cover": _image(appid, assets, "library_capsule_2x", "library_capsule"),
                    "background": _image(appid, assets, "library_hero_2x", "library_hero")}
    return found


def details(appids, download=True):
    """{AppID: {name, cover, background}} dei soli giochi, in cache per un mese."""
    appids = sorted({str(appid) for appid in appids}, key=int)
    with _lock:
        known = cache_manager.get("Metadata", _CACHE) or {}
        missing = [appid for appid in appids if appid not in known]
        if missing and download:
            known = {**known, **_download(missing)}
            cache_manager.put("Metadata", _CACHE, known, ttl=30 * 86400, priority=1)
    return {appid: known[appid] for appid in appids if known.get(appid)}


def activity(steam):
    """{AppID: (minuti giocati, ultimo avvio)} dell'ultimo account usato."""
    paths = glob.glob(os.path.join(glob.escape(steam or ""), "userdata", "*", "config", "localconfig.vdf"))
    try:
        with open(max(paths, key=os.path.getmtime), encoding="utf-8", errors="replace") as file:
            text = file.read().replace("\r\n", "\n")
    except (OSError, ValueError):
        return {}
    apps = re.search(r'\n(\t+)"apps"\n\1\{\n(.*?)\n\1\}', text, re.S)
    if not apps:
        return {}
    inside = apps[1] + "\t"
    found = {}
    for appid, block in re.findall(rf'^{inside}"(\d+)"\n{inside}\{{\n(.*?)^{inside}\}}', apps[2] + "\n",
                                   re.M | re.S):
        values = dict(re.findall(rf'^{inside}\t"(Playtime|LastPlayed)"\t+"(\d+)"', block, re.M))
        found[appid] = int(values.get("Playtime", 0)), int(values.get("LastPlayed", 0))
    return found


def owned_games(steam):
    """I giochi posseduti, nella stessa forma della Web API di Steam."""
    played = activity(steam)
    return [{"appid": int(appid), "name": item["name"], "cover_url": item["cover"],
             "playtime_forever": played.get(appid, (0, 0))[0]}
            for appid, item in details(owned_ids(steam)).items()]
