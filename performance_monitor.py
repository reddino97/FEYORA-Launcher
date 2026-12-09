"""On-demand performance sampling for the native HUD."""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path


class PerformanceMonitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._frames_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._present = None
        self._present_thread = None
        self._present_error_thread = None
        self._present_error = ""
        self._present_status = "PresentMon in attesa"
        self._present_started_at = 0.0
        self._frames = deque(maxlen=6000)
        self._sensor_data = {}
        self._data = {"status": "Apri Prestazioni per iniziare la raccolta"}
        self._pid = None

    @staticmethod
    def presentmon_path():
        root = Path(os.environ.get("APPDATA", Path.home())) / "FEYORA" / "components" / "PresentMon"
        def version(path):
            found = re.search(r"PresentMon-(\d+(?:\.\d+)+)-x64\.exe$", path.name, re.I)
            return tuple(int(part) for part in found.group(1).split(".")) if found else ()
        matches = sorted(root.glob("PresentMon-*-x64.exe"), key=version, reverse=True)
        return matches[0] if matches else None

    @staticmethod
    def sensor_bridge_path():
        if getattr(sys, "frozen", False):
            base = Path(sys.executable).resolve().parent
        else:
            base = Path(__file__).resolve().parent
        return base / "components" / "PerformanceSensors" / "Feyora.PerformanceSensors.exe"

    def start(self, pid=None):
        if self._thread and self._thread.is_alive():
            if pid != self._pid:
                self._pid = pid
                with self._frames_lock:
                    self._frames.clear()
                self._restart_presentmon()
            return
        self._pid = pid
        with self._frames_lock:
            self._frames.clear()
        self._stop.clear()
        self._thread = threading.Thread(target=self._sample, name="FeyoraPerformance", daemon=True)
        self._thread.start()
        self._restart_presentmon()

    def stop(self):
        self._stop.set()
        self._stop_presentmon()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        self._thread = None

    def snapshot(self):
        with self._lock:
            return dict(self._data)

    def _sample(self):
        try:
            import psutil
            psutil.cpu_percent(interval=None)
        except Exception:
            psutil = None
        sensor_process = None
        sensor_path = self.sensor_bridge_path()
        if sensor_path.is_file():
            try:
                sensor_process = subprocess.Popen(
                    [str(sensor_path)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                    bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
                sensor_process = None
        last_sensor = 0.0
        while not self._stop.wait(1.0):
            now = time.monotonic()
            cpu = None
            ram_used = ram_total = None
            if psutil:
                try:
                    cpu = psutil.cpu_percent(interval=None)
                    memory = psutil.virtual_memory()
                    ram_used, ram_total = memory.used, memory.total
                except Exception:
                    pass
            if sensor_process and sensor_process.poll() is None and sensor_process.stdout and now - last_sensor >= 0.9:
                last_sensor = now
                try:
                    line = sensor_process.stdout.readline()
                    if line:
                        self._sensor_data = json.loads(line)
                except Exception:
                    pass
            frame_stats = self._frame_stats(now)
            sensors = self._sensor_data
            if cpu is None:
                cpu = sensors.get("cpu_percent")
            if ram_used is None and sensors.get("ram_used_gb") is not None:
                ram_used = sensors["ram_used_gb"] * (1024 ** 3)
                ram_total = ram_used + sensors.get("ram_free_gb", 0) * (1024 ** 3)
            data = {
                **frame_stats,
                "cpu_percent": cpu,
                "gpu_percent": sensors.get("gpu_percent"),
                "ram_used": ram_used,
                "ram_total": ram_total,
                "vram_used_mb": sensors.get("vram_used_mb"),
                "vram_total_mb": sensors.get("vram_total_mb"),
                "status": self._status_text(),
                "presentmon_status": self._present_status,
                "target_pid": self._pid,
                "presentmon_installed": bool(self.presentmon_path()),
            }
            with self._lock:
                self._data = data
        if sensor_process:
            try:
                sensor_process.terminate()
                sensor_process.wait(timeout=1)
            except Exception:
                try:
                    sensor_process.kill()
                except Exception:
                    pass

    def _frame_stats(self, now):
        with self._frames_lock:
            frames = list(self._frames)
        recent = [duration for timestamp, duration in frames if now - timestamp <= 1.0]
        history = [duration for timestamp, duration in frames if now - timestamp <= 30.0]
        elapsed = min(1.0, max(0.1, now - frames[0][0])) if frames else 1.0
        fps = len(recent) / elapsed if recent else None
        low = None
        if len(history) >= 100:
            slowest_count = max(1, math.ceil(len(history) * 0.01))
            low = 1000.0 / (sum(sorted(history, reverse=True)[:slowest_count]) / slowest_count)
        return {"fps": fps, "one_percent_low": low}

    def _restart_presentmon(self):
        self._stop_presentmon()
        exe = self.presentmon_path()
        self._present_error = ""
        if not exe:
            self._present_status = "PresentMon non installato"
            return
        if not self._pid:
            self._present_status = "Nessun processo di gioco in primo piano"
            return
        try:
            self._present = subprocess.Popen(
                [str(exe), "--process_id", str(self._pid), "--session_name",
                 f"FeyoraHUD-{os.getpid()}", "--stop_existing_session", "--output_stdout", "--no_console_stats",
                 "--exclude_dropped", "--no_track_input", "--no_track_gpu"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self._present_status = f"Avvio PresentMon per PID {self._pid}"
            self._present_started_at = time.monotonic()
            self._present_thread = threading.Thread(target=self._read_presentmon, args=(self._present,),
                                                    name="FeyoraPresentMon", daemon=True)
            self._present_thread.start()
            self._present_error_thread = threading.Thread(target=self._read_presentmon_errors,
                                                          args=(self._present,),
                                                          name="FeyoraPresentMonErrors", daemon=True)
            self._present_error_thread.start()
        except OSError:
            self._present = None
            self._present_status = "Impossibile avviare PresentMon"

    def _status_text(self):
        if not self.presentmon_path():
            return "Installa PresentMon per rilevare gli FPS"
        if not self._pid:
            return "Porta il gioco in primo piano per rilevare gli FPS"
        if self._present and self._present.poll() is not None:
            detail = self._present_error.strip()
            return detail or f"PresentMon terminato (codice {self._present.returncode})"
        if self._present_error:
            return self._present_error.strip()
        with self._frames_lock:
            has_frames = bool(self._frames)
        if has_frames:
            return f"FPS rilevati dal PID {self._pid}"
        if self._present_started_at and time.monotonic() - self._present_started_at >= 3.0:
            return f"Nessun frame ricevuto dal PID {self._pid}"
        return f"PresentMon in ascolto - PID {self._pid}"

    def _read_presentmon_errors(self, process):
        if not process.stderr:
            return
        for line in process.stderr:
            line = line.strip()
            if line:
                self._present_error = line[:240]

    def _stop_presentmon(self):
        process, self._present = self._present, None
        if process:
            try:
                process.terminate()
                process.wait(timeout=1)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass

    def _read_presentmon(self, process):
        if not process or not process.stdout:
            return
        reader = csv.reader(process.stdout)
        headers = None
        frame_time_index = None
        for row in reader:
            if self._stop.is_set():
                break
            if not row:
                continue
            if headers is None:
                candidate = [item.strip().lstrip("\ufeff") for item in row]
                normalized = [item.casefold() for item in candidate]
                frame_time_index = next((index for index, name in enumerate(normalized)
                                         if name in ("msbetweenpresents", "frametime")), None)
                if frame_time_index is not None:
                    headers = candidate
                    self._present_status = "PresentMon sta leggendo i frame"
                continue
            if row == headers or len(row) != len(headers):
                continue
            raw = row[frame_time_index] if frame_time_index is not None else ""
            try:
                duration = float(raw)
            except ValueError:
                continue
            if math.isfinite(duration) and 0.1 <= duration <= 1000:
                with self._frames_lock:
                    self._frames.append((time.monotonic(), duration))
                self._present_status = "FPS rilevati"

    @classmethod
    def install_presentmon(cls):
        """Download the official PresentMon CLI release into the per-user component folder."""
        request = urllib.request.Request(
            "https://api.github.com/repos/GameTechDev/PresentMon/releases/latest",
            headers={"User-Agent": "FEYORA-Launcher", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            release = json.load(response)
        asset = next((item for item in release.get("assets", [])
                      if item.get("name", "").lower().startswith("presentmon-") and
                      item.get("name", "").lower().endswith("x64.exe")), None)
        if not asset or int(asset.get("size", 0)) > 25 * 1024 * 1024:
            raise RuntimeError("Eseguibile PresentMon x64 non trovato nella release ufficiale.")
        root = Path(os.environ.get("APPDATA", Path.home())) / "FEYORA" / "components" / "PresentMon"
        root.mkdir(parents=True, exist_ok=True)
        target = root / asset["name"]
        temporary = target.with_suffix(target.suffix + ".download")
        download = urllib.request.Request(asset["browser_download_url"],
                                         headers={"User-Agent": "FEYORA-Launcher"})
        try:
            with urllib.request.urlopen(download, timeout=60) as response, temporary.open("wb") as output:
                while True:
                    block = response.read(128 * 1024)
                    if not block:
                        break
                    output.write(block)
            if temporary.stat().st_size != int(asset["size"]):
                raise RuntimeError("Download PresentMon incompleto.")
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                temporary.unlink()
        return str(target)
