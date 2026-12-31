"""Dimensione e cartella dei giochi Steam, dalla cache del client (appcache/appinfo).

Il formato non e' documentato: se cambia, o se un file e' rotto, il gioco manca dalla risposta e
chi chiama se la cava senza la dimensione.
"""
import glob
import os
import struct

_MAGIC = 0x0756442A
_HEADER = struct.Struct("<9I")      # firma, universo, gruppo, 256, voci, indice, n. stringhe, stringhe, dati
_ENTRY = 80                         # appid, posizione, dimensione, ... (16 numeri e un'impronta)
_HASH = 20                          # davanti a ogni scheda
_BLOCK, _TEXT, _INT, _LONG, _END = 0, 1, 2, 7, 8
_known = {}                         # {appid: scheda}, valide finche' la cartella non cambia
_stamp = None


def _records(path):
    with open(path, "rb") as file:
        data = file.read()
    magic, _, _, _, count, index_size, strings_count, strings_size, _ = _HEADER.unpack_from(data)
    if magic != _MAGIC:
        return
    strings_at = _HEADER.size + 8 + index_size
    strings = data[strings_at:strings_at + strings_size].split(b"\0")[:strings_count]
    for number in range(count):
        appid, offset, _size = struct.unpack_from("<3I", data, _HEADER.size + 8 + _ENTRY * number)
        yield str(appid), (data, strings_at + strings_size + offset + _HASH, strings)


def _block(data, position, strings):
    found = {}
    while True:
        kind = data[position]
        position += 1
        if kind == _END:
            return found, position
        key = strings[struct.unpack_from("<I", data, position)[0]].decode()
        position += 4
        if kind == _BLOCK:
            found[key], position = _block(data, position, strings)
        elif kind == _TEXT:
            end = data.index(b"\0", position)
            found[key] = data[position:end].decode("utf-8", "replace")
            position = end + 1
        elif kind == _INT:
            found[key] = struct.unpack_from("<i", data, position)[0]
            position += 4
        elif kind == _LONG:
            found[key] = struct.unpack_from("<Q", data, position)[0]
            position += 8
        else:
            raise ValueError(f"tipo {kind} sconosciuto")


def _size(depots, system):
    """(spazio su disco, byte da scaricare) delle sole parti che Steam installerebbe."""
    disk = download = 0
    for key, depot in depots.items():
        if not key.isdigit() or not isinstance(depot, dict):
            continue
        config = depot.get("config") or {}
        if (depot.get("dlcappid") or depot.get("sharedinstall") or config.get("optionaldlc")
                or config.get("lowviolence") or config.get("language") not in (None, "", "english")
                or config.get("oslist") and system not in config["oslist"].split(",")):
            continue
        manifest = (depot.get("manifests") or {}).get("public") or {}
        disk += int(manifest.get("size", 0))
        download += int(manifest.get("download", 0))
    return disk, download


def _details(record):
    values = _block(*record)[0]
    values = values.get("appinfo", values)
    common = values.get("common") or {}
    system = "linux" if "linux" in str(common.get("oslist", "")).split(",") else "windows"
    disk, download = _size(values.get("depots") or {}, system)
    return {"name": common.get("name") or "", "size": disk, "download": download,
            "folder": str((values.get("config") or {}).get("installdir") or "")}


def details(steam, appids):
    """{appid: {name, folder, size, download}} dei giochi che la cache conosce."""
    global _stamp
    folder = os.path.join(steam or "", "appcache", "appinfo")
    try:
        stamp = folder, os.stat(folder).st_mtime_ns
    except OSError:
        return {}
    if stamp != _stamp:
        _known.clear()
        _stamp = stamp
    missing = {str(appid) for appid in appids} - _known.keys()
    if missing:
        _known.update(dict.fromkeys(missing))
        for path in glob.glob(os.path.join(glob.escape(folder), "appinfo_*.vdf")):
            try:
                for appid, record in _records(path):
                    if appid in missing:
                        _known[appid] = _details(record)
            except (OSError, ValueError, LookupError, AttributeError, TypeError, struct.error):
                continue
    return {str(appid): _known[str(appid)] for appid in appids if _known.get(str(appid))}
