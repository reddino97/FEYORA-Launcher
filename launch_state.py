"""A che punto e' l'ultimo gioco avviato: lo chiede la schermata di avvio."""
import threading

import playtime_tracker

_lock = threading.Lock()
_current = {"phase": "none"}


def begin(game):
    """Il client ha accettato la richiesta. Un gioco non osservabile non ha un processo noto."""
    global _current
    with _lock:
        _current = {"id": game.get("id"), "phase": "starting",
                    "matcher": playtime_tracker.build_matcher(game)}


def started(sure=False):
    """Una finestra disegna di continuo. Falso se il processo del gioco non c'e' ancora:
    allora e' il launcher di qualcun altro. sure: aspettiamo da troppo, vale lo stesso."""
    launch = _current
    matcher = launch.get("matcher")
    if launch["phase"] in ("starting", "open") and not (
            sure or matcher is None or playtime_tracker.is_running(matcher)):
        return False
    launch["phase"] = "started"
    return True


def read():
    """starting, open (il processo c'e'), started (il gioco disegna) o ended (si e' chiuso)."""
    launch = _current
    playing = playtime_tracker.is_playing(launch.get("id"))
    if launch["phase"] == "starting" and playing:
        launch["phase"] = "open"
    elif launch["phase"] == "open" and not playing:
        launch["phase"] = "ended"
    return {"phase": launch["phase"], "known": launch.get("matcher") is not None}
