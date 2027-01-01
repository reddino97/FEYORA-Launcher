#!/usr/bin/python3
"""Il Core di Nexus, in piccolo: stesse cornici e stesse risposte viste con quello vero (0.6.4).

Lo stato sta in <profilo>/fake.json e sopravvive alla chiusura, come i file di Nexus.
"""
import json
import os
import struct
import sys
import threading
import time

profile = sys.argv[sys.argv.index("--rust-core") + 1] if "--rust-core" in sys.argv else sys.exit(0)
notes = os.path.join(profile, "fake.json")
state = {"protocol": "nexus-native-1", "signed": True, "size": 1000, "free": 100000, "step": 0, "stale": 0,
         "downloads": [], "games": [], "updates": {}, "libraries": []}
try:
    with open(notes) as file:
        state.update(json.load(file))
except OSError:
    pass
lock, log = threading.RLock(), open(os.path.join(profile, "fake.log"), "a", buffering=1)


def save():
    with open(notes, "w") as file:
        json.dump(state, file)


def send(message):
    body = json.dumps({"v": 1, **message}).encode()
    with lock:
        sys.stdout.buffer.write(struct.pack(">I", len(body)) + body)
        sys.stdout.buffer.flush()


def snapshot():
    places = [{"id": "default", "path": os.path.join(profile, "Games"), "default": True}, *state["libraries"]]
    return {"downloads": state["downloads"], "games": state["games"], "gameUpdates": state["updates"],
            "gameLibraries": {"locations": [{"available": True, "availableBytes": state["free"], "totalBytes": 10 ** 6,
                                             "name": "x", "default": False, **place} for place in places]}}


def changed():
    save()
    send({"kind": "event", "name": "snapshot", "data": snapshot()})


def work():
    while True:
        time.sleep(.05)
        with lock:
            for row in state["downloads"]:
                if row["status"] == "queued":
                    row.update(status="running", phase="metadata", waiting=False)
                elif row["status"] == "running" and state["step"]:
                    row["downloadedBytes"] = min(state["size"], row.get("downloadedBytes", 0) + state["step"])
                    row.update(phase="downloading", canPause=True, totalBytes=state["size"],
                               progress=min(99.9, 100 * row["downloadedBytes"] / state["size"]))
                    if row["downloadedBytes"] >= state["size"]:
                        row.update(status="completed")
                else:
                    continue
                changed()


def refuse(code, **more):
    raise RuntimeError(json.dumps({"code": code, "message": code, "retryable": False, **more}))


def find(number):
    return next(row for row in state["downloads"] if row["id"] == number)


def answer(method, args):
    active = next((row for row in state["downloads"] if row["status"] in ("running", "queued")), None)
    if method == "get-snapshot":
        return snapshot()
    if method == "account-refresh":
        return {"stored": state["signed"], "running": False}
    if method == "install-plan":
        if state["stale"]:
            state["stale"] -= 1
            refuse("STALE")
        return {"market": "IT", "choices": [{"contentId": "c-1", "productId": args[0], "downloadBytes": state["size"]}],
                "gameLibraries": snapshot()["gameLibraries"]}
    if method == "add-game-library":
        state["libraries"].append({"id": "library-1", "path": args[0]})
        return changed()
    if method in ("start-install", "update-installed-game"):
        update = method != "start-install"
        row = {"id": args[0] if update else args[0]["productId"] + "-1", "productId": "AAA000000009" if update else args[0]["productId"],
               "gameId": args[0] if update else None, "kind": "update" if update else "install", "title": "Gioco",
               "status": "queued", "waiting": True, "destination": "/x"}
        state["downloads"] = [item for item in state["downloads"] if item["id"] != row["id"]] + [row]
        changed()
        return {"id": row["id"], "status": "queued"}
    if method == "pause-download":
        if not find(args[0]).get("canPause"):
            refuse("INSTALL_CONTROL_UNAVAILABLE")
        find(args[0])["status"] = "paused"
        return changed()
    if method == "resume-download":
        find(args[0]).update(status="running", recovered=False)
        return changed()
    if method == "download-cancel-options":
        return {"id": args[0], "review": "visto"}
    if method == "cancel-download":
        assert args[1] == "keep" or args[1:] == ["delete-files", "visto"], args
        find(args[0])["status"] = "cancelled"
        return changed()
    if method == "check-game-updates":
        state["updates"] = {game["id"]: {"checking": False, "available": True} for game in state["games"]}
        return changed()
    if method == "shutdown":
        if active and args != [active["id"]]:
            refuse("ACTIVE_DOWNLOAD_CONFIRMATION", downloadId=active["id"])
        return {"stopping": True}
    refuse("NOT_IMPLEMENTED")


def leave():
    """Chiuso a meta' di un download, lo ritrova in pausa."""
    with lock:
        for row in state["downloads"]:
            if row["status"] in ("running", "queued", "paused"):
                row.update(status="paused", recovered=True, canPause=False)
        save()
        os._exit(0)


send({"kind": "ready", "protocol": state["protocol"], "profile": profile, "implementedMethods": [
    "get-snapshot", "account-refresh", "install-plan", "start-install", "pause-download", "resume-download",
    "cancel-download", "download-cancel-options", "shutdown", "add-game-library", "check-game-updates",
    "update-installed-game"]})
threading.Thread(target=work, daemon=True).start()
while True:
    head = sys.stdin.buffer.read(4)
    if len(head) < 4:
        leave()
    request = json.loads(sys.stdin.buffer.read(struct.unpack(">I", head)[0]))
    result = None
    log.write(json.dumps([request["method"], *request["args"]]) + "\n")
    try:
        with lock:
            result = answer(request["method"], request["args"])
        send({"kind": "response", "id": request["id"], "ok": True, "result": result})
    except RuntimeError as exc:
        send({"kind": "response", "id": request["id"], "ok": False, "error": json.loads(str(exc))})
    if request["method"] == "shutdown" and result:
        leave()
