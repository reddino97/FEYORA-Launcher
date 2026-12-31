"""Eseguito dal sistema per conto di FEYORA in Flatpak: legge e chiude i processi dei giochi.

Una riga JSON in ingresso, una in uscita; termina con FEYORA, quando l'ingresso si chiude.
Usa solo la libreria standard, perche' gira con il Python del sistema.
"""
import json
import os
import sys

TICKS = os.sysconf("SC_CLK_TCK")


def _boot_time():
    with open("/proc/stat", encoding="ascii") as file:
        return next(int(line.split()[1]) for line in file if line.startswith("btime"))


BOOT = _boot_time()


def process(pid):
    """None se il processo non esiste piu'."""
    folder = f"/proc/{int(pid)}"
    try:
        with open(f"{folder}/stat", encoding="utf-8", errors="replace") as file:
            text = file.read()
        # Il nome sta fra parentesi e puo' contenerne altre.
        name, fields = text[text.index("(") + 1:text.rindex(")")], text[text.rindex(")") + 2:].split()
        with open(f"{folder}/cmdline", encoding="utf-8", errors="replace") as file:
            command = file.read().rstrip("\0").split("\0")
        uid = os.stat(folder).st_uid
    except (OSError, ValueError):
        return None
    try:
        executable = os.readlink(f"{folder}/exe")
    except OSError:
        executable = ""
    # Il kernel tronca il nome a 15 caratteri: quello intero e' nel comando, come fa psutil.
    first = os.path.basename(command[0])
    return {"pid": int(pid), "ppid": int(fields[1]), "zombie": fields[0] == "Z",
            "name": first if len(name) >= 15 and first.startswith(name) else name,
            "exe": executable, "cmdline": command if command != [""] else [], "uid": uid,
            "ticks": int(fields[19]), "create_time": BOOT + int(fields[19]) / TICKS}


def _pids():
    return [int(name) for name in os.listdir("/proc") if name.isdigit()]


def find(namespace, pid):
    """Il PID di sistema del processo `pid` di una sandbox."""
    for number in _pids():
        try:
            if os.readlink(f"/proc/{number}/ns/pid") != namespace:
                continue
            with open(f"/proc/{number}/status", encoding="utf-8", errors="replace") as file:
                line = next((line for line in file if line.startswith("NSpid:")), "")
        except OSError:
            continue
        if line.split()[-1:] == [str(pid)]:
            return number
    return None


def answer(request):
    operation = request["op"]
    if operation == "list":
        return [item for item in map(process, _pids()) if item]
    if operation == "process":
        return process(request["pid"])
    if operation == "find":
        return find(request["namespace"], request["pid"])
    if operation == "environ":
        try:
            with open(f"/proc/{int(request['pid'])}/environ", "rb") as file:
                return request["text"].encode() in file.read().split(b"\0")
        except OSError:
            return None
    if operation == "signal":
        found = process(request["pid"])
        if not found or found["ticks"] != request["ticks"] or request["signal"] not in (9, 15):
            return False
        try:
            os.kill(found["pid"], request["signal"])
        except OSError:
            return False
        return True
    return None


def main():
    for line in sys.stdin:
        print(json.dumps(answer(json.loads(line))), flush=True)


if __name__ == "__main__":
    main()
