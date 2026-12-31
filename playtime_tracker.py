"""Misura il tempo di gioco reale osservando i processi del gioco.

I client (Steam, Epic, Nexus) ricevono la richiesta di avvio e terminano subito
o restano aperti anche a gioco chiuso: il processo lanciato da FEYORA non dice
quindi quanto si e' giocato. Qui si cerca il processo del gioco vero e proprio.
"""
import logging
import os
import re
import threading
import time

import host

POLL_SECONDS = 5
START_TIMEOUT_SECONDS = 600   # Steam puo' aggiornare il gioco prima di avviarlo
EXIT_GRACE_SECONDS = 15       # copre il passaggio launcher del gioco -> gioco
SAVE_INTERVAL_SECONDS = 60

_active = set()
_playing = {}       # id -> gioco in esecuzione, in ordine di avvio
on_change = None    # chiamata quando un gioco parte o finisce
_lock = threading.Lock()


def _normalize(path):
    """Uniforma i percorsi, compresi quelli Wine/Proton come Z:\\home\\..."""
    path = str(path or "")
    if os.name != "nt":
        path = re.sub(r"^[A-Za-z]:(?=[\\/])", "", path).replace("\\", "/")
    return os.path.normcase(os.path.normpath(path)) if path else ""


def _usable_install_path(path):
    """Scarta cartelle troppo generiche, che corrisponderebbero a processi estranei."""
    path = _normalize(path)
    if not path or not os.path.isabs(path) or path == _normalize(os.path.expanduser("~")):
        return ""
    depth = [part for part in os.path.splitdrive(path)[1].split(os.sep) if part]
    return path if len(depth) >= 2 else ""


def build_matcher(game):
    """Ritorna una funzione (exe, cmdline) -> bool, o None se il gioco non e' osservabile."""
    appid = str(game.get("appid") or "")
    steam_marker = f"AppId={appid}" if game.get("category") == "steam" and appid.isdigit() else ""
    custom = game.get("source") == "Custom"
    # Un gioco aggiunto a mano puo' stare in /usr/bin: vale solo il suo eseguibile.
    executable = _normalize(game.get("launch_exe")) if custom else ""
    install_path = "" if custom else _usable_install_path(game.get("install_path"))
    if not (steam_marker or executable or install_path):
        return None
    prefix = install_path + os.sep if install_path else ""

    def matches(exe, cmdline):
        if steam_marker and steam_marker in cmdline and "SteamLaunch" in cmdline:
            return True
        items = [item for item in (exe, *cmdline) if item]
        if game.get("category") == "prism":     # java riceve -Djava.library.path=<istanza>/natives
            items = [item.partition("=")[2] for item in items if item.startswith("-D")]
        candidates = [_normalize(item) for item in items]
        if executable and executable in candidates:
            return True
        return bool(prefix) and any(item.startswith(prefix) for item in candidates)

    return matches


def is_running(matcher):
    own_pid = host.pid()
    for process in host.psutil.process_iter(["pid", "exe", "cmdline"]):
        info = process.info
        if info["pid"] != own_pid and matcher(info["exe"] or "", info["cmdline"] or []):
            return True
    return False


def playing():
    """L'ultimo gioco avviato da FEYORA ancora in esecuzione: name, cover, started. O None."""
    with _lock:
        return next(reversed(_playing.values()), None)


def is_playing(game_id):
    with _lock:
        return game_id in _playing


def _set_playing(game_id, game):
    with _lock:
        changed = _playing.pop(game_id, None) != game
        if game:
            _playing[game_id] = game
    if changed and on_change:
        on_change()


def _watch(matcher, add_seconds, running, clock, sleep, started=lambda: None):
    deadline = clock() + START_TIMEOUT_SECONDS
    while not running(matcher):
        if clock() >= deadline:
            return
        sleep(POLL_SECONDS)

    started()
    counted_until = last_seen = clock()
    while True:
        sleep(POLL_SECONDS)
        now = clock()
        if running(matcher):
            last_seen = now
            if now - counted_until >= SAVE_INTERVAL_SECONDS:
                add_seconds(now - counted_until)
                counted_until = now
        elif now - last_seen >= EXIT_GRACE_SECONDS:
            if last_seen > counted_until:
                add_seconds(last_seen - counted_until)
            return


def track(game, add_seconds=lambda seconds: None, cover="", matcher=None):
    """Avvia la misurazione in background. add_seconds riceve i secondi giocati."""
    matcher = matcher or build_matcher(game)
    game_id = game.get("id")
    if matcher is None or not game_id:
        return False
    with _lock:
        if game_id in _active:
            return False
        _active.add(game_id)

    def started():
        _set_playing(game_id, {"name": str(game.get("name") or ""), "cover": str(cover or ""),
                               "started": time.time()})

    def run():
        try:
            _watch(matcher, add_seconds, is_running, time.monotonic, time.sleep, started)
        except Exception:
            logging.exception("Misurazione del tempo di gioco interrotta: %s", game_id)
        finally:
            _set_playing(game_id, None)
            with _lock:
                _active.discard(game_id)

    threading.Thread(target=run, name="FeyoraPlaytime", daemon=True).start()
    return True
