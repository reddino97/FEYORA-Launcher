"""Bounded two-level cache for reconstructible FEYORA resources.

L1 stores weighted Python objects in an LRU. L2 stores JSON metadata in a small
SQLite index and binary resources as atomic files in the user's cache directory. Cache keys
are hashed before persistence so URLs, search terms and account identifiers are
not written to the index. This module must never be used for settings, tokens,
game saves, or user-selected artwork.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator


CATEGORIES = {
    "Covers": 180 * 86400,
    "Backgrounds": 180 * 86400,
    "Thumbnails": 90 * 86400,
    "Store": 1800,
    "Metadata": 7 * 86400,
    "Widgets": 86400,
    "Emulators": 86400,
    "Temporary": 3600,
}
_MISSING = object()


@dataclass
class _Pending:
    event: threading.Event
    value: Any = _MISSING
    error: BaseException | None = None


def _cache_root() -> Path:
    override = os.environ.get("FEYORA_CACHE_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return root / "FEYORA" / "Cache"


@dataclass
class _MemoryEntry:
    value: Any
    weight: int
    expires: float
    priority: int
    pins: int
    hits: int
    accessed: float


class CacheManager:
    """Thread-safe, byte-bounded, read-through L1/L2 cache."""

    def __init__(self, root: Path | None = None, ram_budget: int | None = None,
                 disk_budget: int | None = None):
        self.root = Path(root) if root else _cache_root()
        self.ram_budget = ram_budget or int(os.environ.get("FEYORA_RAM_CACHE_MB", "48")) * 1024 * 1024
        self.disk_budget = disk_budget or int(os.environ.get("FEYORA_DISK_CACHE_MB", "768")) * 1024 * 1024
        self._ram_target = self.ram_budget
        self._memory_pressure = False
        self._game_mode = False
        self._l1: OrderedDict[tuple[str, str], _MemoryEntry] = OrderedDict()
        self._ram_size = 0
        self._lock = threading.RLock()
        self._db_lock = threading.RLock()
        self._inflight: dict[tuple[str, str], _Pending] = {}
        self._verified_files: OrderedDict[tuple[str, int, int], None] = OrderedDict()
        self._db_path = self.root / "index.sqlite3"
        self._stats = {"l1_hits": 0, "l2_hits": 0, "misses": 0, "evictions": 0,
                       "disk_reads": 0, "disk_writes": 0, "load_ms": 0.0,
                       "diagnostics_enabled": os.environ.get("FEYORA_DIAGNOSTICS", "1").lower() not in ("0", "false", "off")}
        self._semaphore = threading.BoundedSemaphore(6)
        self.root.mkdir(parents=True, exist_ok=True)
        self._initialize()
        self._prune_expired()
        self._prune_orphans()

    @staticmethod
    def _digest(category: str, key: Any) -> str:
        raw = json.dumps([category, key], ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._db_path, timeout=5, check_same_thread=False)
        try:
            db.execute("PRAGMA busy_timeout=5000")
            db.execute("PRAGMA synchronous=NORMAL")
            with db:
                yield db
        finally:
            db.close()

    def _initialize(self) -> None:
        try:
            self._create_schema()
        except sqlite3.DatabaseError:
            stamp = str(int(time.time()))
            for path in (self._db_path, Path(str(self._db_path) + "-wal"), Path(str(self._db_path) + "-shm")):
                if path.exists():
                    try:
                        os.replace(path, Path(str(path) + f".corrupt-{stamp}"))
                    except OSError:
                        pass
            self._create_schema()

    def _create_schema(self) -> None:
        with self._db_lock, self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS entries (
                category TEXT NOT NULL, key_hash TEXT NOT NULL, kind TEXT NOT NULL,
                payload BLOB, relative_path TEXT, size INTEGER NOT NULL,
                created REAL NOT NULL, accessed REAL NOT NULL, expires REAL NOT NULL,
                checksum TEXT, PRIMARY KEY(category, key_hash))""")
            db.execute("CREATE INDEX IF NOT EXISTS entries_lru ON entries(accessed)")

    def _touch(self, category: str, key_hash: str) -> None:
        with self._db_lock, self._connect() as db:
            db.execute("UPDATE entries SET accessed=? WHERE category=? AND key_hash=?",
                       (time.time(), category, key_hash))

    def _l1_get(self, category: str, key_hash: str) -> Any:
        now = time.time()
        with self._lock:
            entry = self._l1.get((category, key_hash))
            if entry is None:
                return _MISSING
            if now >= entry.expires:
                self._l1.pop((category, key_hash), None)
                self._ram_size -= entry.weight
                return _MISSING
            entry.hits += 1
            entry.accessed = now
            self._l1.move_to_end((category, key_hash))
            self._stats["l1_hits"] += 1
            return entry.value

    def _l1_put(self, category: str, key_hash: str, value: Any, expires: float, priority: int = 0) -> None:
        try:
            weight = len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8"))
        except (TypeError, ValueError):
            return
        if weight > self.ram_budget:
            return
        key = (category, key_hash)
        with self._lock:
            old = self._l1.pop(key, None)
            if old:
                self._ram_size -= old.weight
            self._l1[key] = _MemoryEntry(value, weight, expires, priority, 0, 0, time.time())
            self._ram_size += weight
            self._evict_l1_locked()

    def _evict_l1_locked(self) -> None:
        while self._ram_size > self._ram_target:
            candidates = [(entry.priority, entry.accessed, key)
                          for key, entry in self._l1.items() if not entry.pins]
            candidate = min(candidates)[2] if candidates else None
            if candidate is None:
                break
            entry = self._l1.pop(candidate)
            self._ram_size -= entry.weight
            self._stats["evictions"] += 1

    def pin(self, category: str, key: Any) -> bool:
        key_hash = self._digest(category, key)
        with self._lock:
            entry = self._l1.get((category, key_hash))
            if not entry or time.time() >= entry.expires:
                return False
            entry.pins += 1
            return True

    def unpin(self, category: str, key: Any) -> None:
        key_hash = self._digest(category, key)
        with self._lock:
            entry = self._l1.get((category, key_hash))
            if entry:
                entry.pins = max(0, entry.pins - 1)
                self._evict_l1_locked()

    def get(self, category: str, key: Any) -> Any:
        if category not in CATEGORIES:
            raise ValueError(f"Unknown cache category: {category}")
        key_hash = self._digest(category, key)
        value = self._l1_get(category, key_hash)
        if value is not _MISSING:
            return value
        now = time.time()
        with self._db_lock, self._connect() as db:
            row = db.execute("SELECT payload, size, expires FROM entries WHERE category=? AND key_hash=? AND kind='json'",
                             (category, key_hash)).fetchone()
            if not row:
                with self._lock:
                    self._stats["misses"] += 1
                return None
            payload, _, expires = row
            if now >= expires:
                db.execute("DELETE FROM entries WHERE category=? AND key_hash=?", (category, key_hash))
                with self._lock:
                    self._stats["misses"] += 1
                return None
            try:
                value = json.loads(payload)
            except (TypeError, ValueError, UnicodeDecodeError):
                db.execute("DELETE FROM entries WHERE category=? AND key_hash=?", (category, key_hash))
                with self._lock:
                    self._stats["misses"] += 1
                return None
            db.execute("UPDATE entries SET accessed=? WHERE category=? AND key_hash=?", (now, category, key_hash))
        with self._lock:
            self._stats["l2_hits"] += 1
        self._l1_put(category, key_hash, value, expires)
        return value

    def put(self, category: str, key: Any, value: Any, ttl: float | None = None, priority: int = 0) -> bool:
        if category not in CATEGORIES:
            raise ValueError(f"Unknown cache category: {category}")
        try:
            payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        except (TypeError, ValueError):
            return False
        now = time.time()
        expires = now + (ttl if ttl is not None else CATEGORIES[category])
        key_hash = self._digest(category, key)
        with self._db_lock, self._connect() as db:
            db.execute("INSERT OR REPLACE INTO entries(category,key_hash,kind,payload,relative_path,size,created,accessed,expires,checksum) "
                       "VALUES(?,?,'json',?,NULL,?,?,?,?,?)",
                       (category, key_hash, payload, len(payload), now, now, expires,
                        hashlib.sha256(payload).hexdigest()))
        self._l1_put(category, key_hash, value, expires, priority)
        self._prune_disk()
        return True

    def get_or_load(self, category: str, key: Any, ttl: float | None,
                    loader: Callable[[], Any], priority: int = 0) -> Any:
        value = self.get(category, key)
        if value is not None:
            return value
        key_hash = self._digest(category, key)
        inflight_key = (category, key_hash)
        with self._lock:
            pending = self._inflight.get(inflight_key)
            owner = pending is None
            if owner:
                pending = _Pending(threading.Event())
                self._inflight[inflight_key] = pending
        if not owner:
            pending.event.wait()
            if pending.error:
                raise pending.error
            return pending.value
        started = time.perf_counter()
        try:
            with self._semaphore:
                value = loader()
            self.put(category, key, value, ttl, priority)
            pending.value = value
            return value
        except BaseException as exc:
            pending.error = exc
            raise
        finally:
            if self._stats["diagnostics_enabled"]:
                with self._lock:
                    self._stats["load_ms"] += (time.perf_counter() - started) * 1000
            with self._lock:
                self._inflight.pop(inflight_key, None)
                pending.event.set()

    def get_file(self, category: str, key: Any) -> tuple[str, str] | None:
        if category not in CATEGORIES:
            raise ValueError(f"Unknown cache category: {category}")
        key_hash = self._digest(category, key)
        now = time.time()
        with self._db_lock, self._connect() as db:
            row = db.execute("SELECT relative_path, size, expires, checksum FROM entries WHERE category=? AND key_hash=? AND kind='file'",
                             (category, key_hash)).fetchone()
            if not row:
                with self._lock:
                    self._stats["misses"] += 1
                return None
            relative_path, size, expires, checksum = row
            path = (self.root / relative_path).resolve()
            if self.root.resolve() not in path.parents or now >= expires or not path.is_file() or path.stat().st_size != size:
                db.execute("DELETE FROM entries WHERE category=? AND key_hash=?", (category, key_hash))
                self._remove_if_unreferenced(relative_path, db)
                with self._lock:
                    self._stats["misses"] += 1
                return None
            stat = path.stat()
            verification = (str(path), stat.st_size, stat.st_mtime_ns)
            with self._lock:
                verified = verification in self._verified_files
            if checksum and not verified and self._file_hash(path) != checksum:
                db.execute("DELETE FROM entries WHERE category=? AND key_hash=?", (category, key_hash))
                self._remove_if_unreferenced(relative_path, db)
                with self._lock:
                    self._stats["misses"] += 1
                return None
            if checksum and not verified:
                with self._lock:
                    self._remember_verified(verification)
            db.execute("UPDATE entries SET accessed=? WHERE category=? AND key_hash=?", (now, category, key_hash))
        with self._lock:
            self._stats["disk_reads"] += 1
            self._stats["l2_hits"] += 1
        return str(path), path.suffix.lstrip(".")

    def put_file(self, category: str, key: Any, data: bytes, extension: str,
                 ttl: float | None = None) -> str:
        if category not in CATEGORIES:
            raise ValueError(f"Unknown cache category: {category}")
        extension = "".join(c for c in extension.lower().lstrip(".") if c.isalnum())[:8] or "bin"
        key_hash = self._digest(category, key)
        checksum = hashlib.sha256(data).hexdigest()
        relative = str(Path(category) / f"{checksum[:2]}" / f"{checksum}.{extension}")
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        expires = now + (ttl if ttl is not None else CATEGORIES[category])
        rewrite = not path.exists()
        if not rewrite:
            try:
                stat = path.stat()
                checked = (str(path), stat.st_size, stat.st_mtime_ns)
                with self._lock:
                    verified = checked in self._verified_files
                rewrite = stat.st_size != len(data) or (not verified and self._file_hash(path) != checksum)
            except OSError:
                rewrite = True
        if rewrite:
            temp_name = None
            try:
                with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".cache-", suffix=".tmp", delete=False) as temp:
                    temp_name = temp.name
                    temp.write(data)
                    temp.flush()
                    os.fsync(temp.fileno())
                os.replace(temp_name, path)
                temp_name = None
                stat = path.stat()
                with self._lock:
                    self._stats["disk_writes"] += 1
                    self._remember_verified((str(path), stat.st_size, stat.st_mtime_ns))
            finally:
                if temp_name and os.path.exists(temp_name):
                    os.unlink(temp_name)
        with self._db_lock, self._connect() as db:
            db.execute("INSERT OR REPLACE INTO entries(category,key_hash,kind,payload,relative_path,size,created,accessed,expires,checksum) "
                       "VALUES(?,?,'file',NULL,?,?,?,?,?,?)",
                       (category, key_hash, relative, len(data), now, now, expires, checksum))
        self._prune_disk()
        return str(path)

    def get_file_or_load(self, category: str, key: Any, ttl: float | None,
                         loader: Callable[[], tuple[bytes, str]]) -> tuple[str, str]:
        hit = self.get_file(category, key)
        if hit:
            return hit
        key_hash = self._digest(category, key)
        inflight_key = (category, key_hash)
        with self._lock:
            pending = self._inflight.get(inflight_key)
            owner = pending is None
            if owner:
                pending = _Pending(threading.Event())
                self._inflight[inflight_key] = pending
        if not owner:
            pending.event.wait()
            if pending.error:
                raise pending.error
            return pending.value
        started = time.perf_counter()
        try:
            with self._semaphore:
                data, extension = loader()
            path = self.put_file(category, key, data, extension, ttl)
            pending.value = (path, extension)
            return pending.value
        except BaseException as exc:
            pending.error = exc
            raise
        finally:
            if self._stats["diagnostics_enabled"]:
                with self._lock:
                    self._stats["load_ms"] += (time.perf_counter() - started) * 1000
            with self._lock:
                self._inflight.pop(inflight_key, None)
                pending.event.set()

    def _remember_verified(self, key: tuple[str, int, int]) -> None:
        # Bound bookkeeping too; evicted checksums are safely rechecked on next read.
        with self._lock:
            self._verified_files[key] = None
            self._verified_files.move_to_end(key)
            while len(self._verified_files) > 4096:
                self._verified_files.popitem(last=False)

    def _remove_if_unreferenced(self, relative_path: str, db: sqlite3.Connection) -> None:
        if not db.execute("SELECT 1 FROM entries WHERE relative_path=? LIMIT 1", (relative_path,)).fetchone():
            try:
                (self.root / relative_path).unlink(missing_ok=True)
            except OSError:
                pass

    @staticmethod
    def _file_hash(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 256), b""):
                digest.update(block)
        return digest.hexdigest()

    def _prune_expired(self) -> None:
        now = time.time()
        with self._db_lock, self._connect() as db:
            rows = db.execute("SELECT relative_path FROM entries WHERE expires<=? AND relative_path IS NOT NULL", (now,)).fetchall()
            db.execute("DELETE FROM entries WHERE expires<=?", (now,))
            for (relative,) in rows:
                self._remove_if_unreferenced(relative, db)

    def _prune_orphans(self) -> None:
        with self._db_lock, self._connect() as db:
            referenced = {row[0] for row in db.execute(
                "SELECT DISTINCT relative_path FROM entries WHERE relative_path IS NOT NULL")}
        for category in CATEGORIES:
            folder = self.root / category
            if not folder.exists():
                continue
            for path in folder.rglob("*"):
                if not path.is_file():
                    continue
                relative = str(path.relative_to(self.root))
                try:
                    if relative not in referenced or path.name.startswith(".cache-"):
                        path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _prune_disk(self) -> None:
        with self._db_lock, self._connect() as db:
            def disk_usage() -> int:
                metadata = db.execute("SELECT COALESCE(SUM(size),0) FROM entries WHERE relative_path IS NULL").fetchone()[0]
                files = db.execute("SELECT COALESCE(SUM(size),0) FROM (SELECT MAX(size) AS size FROM entries WHERE relative_path IS NOT NULL GROUP BY relative_path)").fetchone()[0]
                return int(metadata + files)

            total = disk_usage()
            while total > self.disk_budget:
                row = db.execute("SELECT category,key_hash,relative_path,size FROM entries ORDER BY accessed ASC LIMIT 1").fetchone()
                if not row:
                    break
                category, key_hash, relative, size = row
                db.execute("DELETE FROM entries WHERE category=? AND key_hash=?", (category, key_hash))
                if relative:
                    self._remove_if_unreferenced(relative, db)
                total = disk_usage()
                with self._lock:
                    self._stats["evictions"] += 1

    def clear(self, category: str | None = None) -> int:
        with self._lock:
            self._verified_files.clear()
            keys = [key for key in self._l1 if category is None or key[0] == category]
            for key in keys:
                self._ram_size -= self._l1.pop(key).weight
        with self._db_lock, self._connect() as db:
            if category is None:
                rows = db.execute("SELECT relative_path FROM entries WHERE relative_path IS NOT NULL").fetchall()
                count = db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
                db.execute("DELETE FROM entries")
            else:
                rows = db.execute("SELECT relative_path FROM entries WHERE category=? AND relative_path IS NOT NULL", (category,)).fetchall()
                count = db.execute("SELECT COUNT(*) FROM entries WHERE category=?", (category,)).fetchone()[0]
                db.execute("DELETE FROM entries WHERE category=?", (category,))
            for (relative,) in rows:
                self._remove_if_unreferenced(relative, db)
        return int(count)

    def delete(self, category: str, key: Any) -> bool:
        key_hash = self._digest(category, key)
        with self._lock:
            entry = self._l1.pop((category, key_hash), None)
            if entry:
                self._ram_size -= entry.weight
        with self._db_lock, self._connect() as db:
            row = db.execute("SELECT relative_path FROM entries WHERE category=? AND key_hash=?",
                             (category, key_hash)).fetchone()
            if not row:
                return bool(entry)
            db.execute("DELETE FROM entries WHERE category=? AND key_hash=?", (category, key_hash))
            if row[0]:
                self._remove_if_unreferenced(row[0], db)
            return True

    def set_pressure(self, high: bool) -> None:
        with self._lock:
            self._memory_pressure = bool(high)
            self._apply_budget_locked()
            self._evict_l1_locked()

    def set_game_mode(self, active: bool) -> None:
        with self._lock:
            self._game_mode = bool(active)
            self._apply_budget_locked()
            self._evict_l1_locked()

    def _apply_budget_locked(self) -> None:
        if self._game_mode:
            self._ram_target = max(4 * 1024 * 1024, self.ram_budget // 6)
        elif self._memory_pressure:
            self._ram_target = max(4 * 1024 * 1024, self.ram_budget // 4)
        else:
            self._ram_target = self.ram_budget

    def diagnostics(self) -> dict[str, Any]:
        with self._lock:
            result = dict(self._stats)
            result.update(ram_bytes=self._ram_size, ram_budget_bytes=self.ram_budget,
                          effective_ram_budget_bytes=self._ram_target,
                          memory_pressure=self._memory_pressure, game_mode=self._game_mode,
                          loaded_resources=len(self._l1), inflight=len(self._inflight),
                          pinned_resources=sum(entry.pins > 0 for entry in self._l1.values()))
        with self._db_lock, self._connect() as db:
            metadata = db.execute("SELECT COALESCE(SUM(size),0) FROM entries WHERE relative_path IS NULL").fetchone()[0]
            files = db.execute("SELECT COALESCE(SUM(size),0) FROM (SELECT MAX(size) AS size FROM entries WHERE relative_path IS NOT NULL GROUP BY relative_path)").fetchone()[0]
            result["disk_bytes"] = int(metadata + files)
            result["disk_budget_bytes"] = self.disk_budget
            result["categories"] = {category: int(size) for category, size in db.execute(
                "SELECT category,COALESCE(SUM(size),0) FROM entries GROUP BY category")}
        return result


class MemoryManager:
    """Low-frequency pressure monitor with separate enter/exit thresholds."""

    def __init__(self, cache: CacheManager):
        self.cache = cache
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="feyora-memory", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1)

    def _run(self) -> None:
        try:
            import psutil
        except ImportError:
            return
        pressured = False
        while not self._stop.is_set():
            try:
                percent = psutil.virtual_memory().percent
                if not pressured and percent >= 85:
                    pressured = True
                    self.cache.set_pressure(True)
                elif pressured and percent <= 75:
                    pressured = False
                    self.cache.set_pressure(False)
            except Exception:
                pass
            self._stop.wait(30)


cache_manager = CacheManager()
memory_manager = MemoryManager(cache_manager)
