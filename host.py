"""Ponte fra FEYORA e il sistema quando FEYORA gira in un Flatpak.

Nella sandbox /usr e' quello del runtime e i processi del sistema non si vedono: Steam,
Gamescope, emulatori e comandi audio vanno eseguiti fuori con flatpak-spawn, e i processi
dei giochi si leggono da host_agent.py. Fuori da un Flatpak ogni funzione si limita a
passare la richiesta a subprocess, shutil e psutil.
"""
import collections
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time

import psutil as _psutil

_INFO = "/.flatpak-info"


def _read_info(path=_INFO):
    try:
        with open(path, encoding="utf-8") as file:
            return dict(re.findall(r"^(name|app-path)=(.*)$", file.read(), re.M))
    except OSError:
        return {}


_info = _read_info()
SANDBOXED = bool(_info)


# ------------------------------------------------------------------ percorsi

def _outside(text):
    """Un percorso della sandbox, da solo o dentro NOME=a:b, come lo vede il sistema."""
    text = re.sub(r"(^|[=:])/app/", lambda m: f"{m[1]}{_info.get('app-path', '/app')}/", text)
    return re.sub(r"(^|[=:])/run/host/(usr|etc|opt)/", r"\1/\2/", text)


def system_path(path):
    """Dove si legge, da qui, un percorso di sistema come /usr/share."""
    return f"/run/host{path}" if SANDBOXED else path


def runtime_directory():
    """XDG_RUNTIME_DIR, o la sua parte che la sandbox condivide col sistema."""
    directory = os.environ.get("XDG_RUNTIME_DIR")
    if directory and SANDBOXED:
        directory = os.path.join(directory, "app", _info["name"])
        os.makedirs(directory, exist_ok=True)
    return directory


# ------------------------------------------------------------------ comandi

def _session_environment():
    """Ambiente della sessione Gamescope, salvato da flatpak-session.sh. None sul desktop."""
    try:
        with open(os.environ.get("FEYORA_HOST_ENVIRONMENT") or "", "rb") as file:
            entries = file.read().decode("utf-8", "surrogateescape").split("\0")
    except OSError:
        return None
    return dict(entry.split("=", 1) for entry in entries if "=" in entry)


# FEYORA Legacy: cio' che si apre usa X11, dove l'overlay lo vede, e si riconosce come suo.
_LEGACY = {"FEYORA_LEGACY": "1", "WAYLAND_DISPLAY": ""}


def command(arguments, env=None, cwd=None):
    """Il comando che esegue `arguments` sul sistema, con le sole variabili cambiate da `env`."""
    if not SANDBOXED:
        return list(arguments)
    result = ["flatpak-spawn", "--host"]
    session = _session_environment()
    if session is not None:
        result.append("--clear-env")
    variables = dict(session or (_LEGACY if os.environ.get("FEYORA_LEGACY") == "1" else {}))
    if env is not None:
        variables.update((name, value) for name, value in env.items()
                         if os.environ.get(name) != value)
        result += [f"--unset-env={name}" for name in os.environ
                   if name not in env and variables.pop(name, None) is None and session is None]
    result += [f"--env={name}={_outside(value)}" for name, value in variables.items()]
    if cwd:
        result.append(f"--directory={_outside(str(cwd))}")
    return result + [_outside(str(item)) for item in arguments]


def _options(options):
    if not SANDBOXED:
        return {}, options
    options = dict(options)
    return {name: options.pop(name, None) for name in ("env", "cwd")}, options


def popen(arguments, **options):
    outside, options = _options(options)
    return subprocess.Popen(command(arguments, **outside) if SANDBOXED else arguments, **options)


def run(arguments, **options):
    outside, options = _options(options)
    return subprocess.run(command(arguments, **outside) if SANDBOXED else arguments, **options)


_programs = {}


def which(name):
    """shutil.which sul sistema. Nella sandbox la risposta vale per mezzo minuto."""
    if not SANDBOXED:
        return shutil.which(name)
    path, expires = _programs.get(name, (None, 0))
    if time.monotonic() >= expires:
        try:
            found = run(["sh", "-c", 'command -v -- "$1"', "sh", name], capture_output=True,
                        text=True, timeout=5, check=False)
            path = found.stdout.strip() if found.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            path = ""
        path = path if path.startswith("/") else None
        _programs[name] = path, time.monotonic() + 30
    return path


# ------------------------------------------------------------------ processi

class _Agent:
    """Dialoga con host_agent.py, una riga JSON per domanda e una per risposta."""

    def __init__(self):
        self._lock = threading.Lock()
        self._process = None
        self._retry_at = 0

    def ask(self, operation, **values):
        with self._lock:
            for _attempt in range(2):   # il secondo tentativo riavvia un agente terminato
                process = self._start()
                if process is None:
                    return None
                try:
                    process.stdin.write(json.dumps({"op": operation, **values}) + "\n")
                    process.stdin.flush()
                    return json.loads(process.stdout.readline())
                except (OSError, ValueError):
                    self._stop()
            self._retry_at = time.monotonic() + 30
            logging.warning("Processi del sistema non leggibili: python3 manca fuori dal Flatpak?")
            return None

    def _start(self):
        if self._process is None and time.monotonic() >= self._retry_at:
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "host_agent.py")
            try:
                self._process = popen(["python3", "-I", "-u", script], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            except OSError:
                logging.exception("Agente dei processi non avviato")
                self._retry_at = time.monotonic() + 30
        return self._process

    def _stop(self):
        process, self._process = self._process, None
        if process:
            process.kill()
            process.wait()
            process.stdout.close()
            try:
                process.stdin.close()
            except OSError:   # una richiesta rimasta a meta'
                pass


_agent = _Agent()
_own_pids = {}


def pid(number=None):
    """Il PID visto dal sistema: nella sandbox la numerazione e' un'altra."""
    number = os.getpid() if number is None else number
    if not SANDBOXED:
        return number
    if number not in _own_pids:
        found = _agent.ask("find", namespace=os.readlink("/proc/self/ns/pid"), pid=number)
        if not found:
            return -1
        _own_pids[number] = found
    return _own_pids[number]


def has_environment(process_id, text):
    """True se `text` (NOME=valore) e' nell'ambiente del processo; None se non si puo' leggere."""
    if SANDBOXED:
        return _agent.ask("environ", pid=int(process_id), text=text)
    try:
        with open(f"/proc/{process_id}/environ", "rb") as file:
            return text.encode() in file.read().split(b"\0")
    except OSError:
        return None


class _Process:
    """La parte di psutil.Process usata da FEYORA, per i processi del sistema."""

    uids_type = collections.namedtuple("uids", "real")

    def __init__(self, number=None, data=None):
        number = pid() if number is None else number
        self._data = data or _agent.ask("process", pid=number)
        if not self._data:
            raise _psutil.NoSuchProcess(number)
        self.pid = number

    @property
    def info(self):
        return self._data

    def name(self):
        return self._data["name"]

    def exe(self):
        return self._data["exe"]

    def cmdline(self):
        return self._data["cmdline"]

    def create_time(self):
        return self._data["create_time"]

    def uids(self):
        return self.uids_type(self._data["uid"])

    def parents(self):
        everyone, found, item = _everyone(), [], self._data
        while (item := everyone.get(item["ppid"])) and len(found) < 100:
            found.append(_Process(item["pid"], item))
        return found

    def children(self, recursive=False):
        everyone = _everyone()
        found, parents = [], {self.pid}
        while parents:
            parents = {number for number, item in everyone.items() if item["ppid"] in parents}
            found += [_Process(number, everyone[number]) for number in sorted(parents)]
            if not recursive:
                break
        return found

    def is_running(self):
        now = _agent.ask("process", pid=self.pid)
        return bool(now) and now["ticks"] == self._data["ticks"] and not now["zombie"]

    def _signal(self, number):
        # L'agente ricontrolla l'istante di avvio: il PID potrebbe essere stato riusato.
        if not _agent.ask("signal", pid=self.pid, ticks=self._data["ticks"], signal=number):
            raise _psutil.NoSuchProcess(self.pid)

    def terminate(self):
        self._signal(15)

    def kill(self):
        self._signal(9)


def _everyone():
    return {item["pid"]: item for item in _agent.ask("list") or []}


class _HostPsutil:
    """psutil, ma con i processi del sistema. Il resto (CPU, RAM, sensori) e' gia' giusto."""

    Process = _Process

    def __getattr__(self, name):
        return getattr(_psutil, name)

    @staticmethod
    def process_iter(_attributes=None):
        return [_Process(number, item) for number, item in _everyone().items()]

    @staticmethod
    def wait_procs(processes, timeout):
        deadline, alive = time.monotonic() + timeout, list(processes)
        while alive and time.monotonic() < deadline:
            alive = [item for item in alive if item.is_running()]
            time.sleep(0.1 if alive else 0)
        return [item for item in processes if item not in alive], alive


psutil = _HostPsutil() if SANDBOXED else _psutil
