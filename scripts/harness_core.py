"""Core stdlib-only engine for Antigravity Harness Kit v2.1.

Designed for fast startup under `python -S` (no third-party imports, no `site`).
Implements Windows NTFS 16-process race-safe atomic JSON state storage with
cross-user / cross-junction Win32 LockFileEx locking, hook lock-timeout guards,
corrupt-file backup and read-failure protection, cross-PC preset seeding/export,
bilingual RU+EN bidirectional epistemic calibration (sycophancy + contrarianism
+ meta-discussion guard + markdown-emphasis normalization), RFC 8089 Windows
path/URI handling, contextual file metadata tracking, live audit telemetry, and
O(1) tail-first Antigravity JSONL transcript parsing.
"""

from __future__ import annotations

import calendar
import errno
import json
import ntpath
import os
from pathlib import Path
import re
import threading
import time

try:
    import fcntl  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# Public Constants (Contract v2.0 Sections 1 & 2)
# ---------------------------------------------------------------------------

DEFAULT_SETTINGS: dict[str, object] = {
    "schema_version": 2,
    "anti_sycophancy_mode": "balanced",
    "epistemic_symmetry": True,
    "verify_before_edit_gate": True,
    "devils_advocate_mode": False,
    "force_copyable_file_paths": True,
    "inject_file_path_footer": False,
    "auto_track_file_deck": True,
    "compact_file_rows": True,
    "safe_script_confirm": True,
    "auto_check_updates": True,
    "auto_install_updates": False,
    "updated_at": "",
}

_VALID_ANTI_SYCOPHANCY_MODES: frozenset[str] = frozenset({"off", "balanced", "strict"})

_BOOL_SETTING_KEYS: frozenset[str] = frozenset({
    "epistemic_symmetry",
    "verify_before_edit_gate",
    "devils_advocate_mode",
    "force_copyable_file_paths",
    "inject_file_path_footer",
    "auto_track_file_deck",
    "compact_file_rows",
    "safe_script_confirm",
    "auto_check_updates",
    "auto_install_updates",
})

_MAX_RECENT_EVENTS = 15
_VALID_EVENT_KINDS: frozenset[str] = frozenset({
    "audit_clean",
    "pushback",
    "sycophancy_retry",
    "sycophancy_warn",
    "contrarianism_retry",
    "contrarianism_warn",
    "edit_blocked",
})
_VALID_EVENT_POLES: frozenset[str] = frozenset({"none", "sycophancy", "contrarianism"})
_VALID_EVENT_SEVERITIES: frozenset[str] = frozenset({"none", "medium", "high"})
_SIGNAL_LABEL_RE = re.compile(r"^[a-z0-9_.-]{1,64}$")

_DEFAULT_METRICS: dict[str, object] = {
    "schema_version": 2,
    "turns_audited": 0,
    "verifications_run": 0,
    "pushbacks_detected": 0,
    "sycophancy_caught": 0,
    "sycophancy_warnings": 0,
    "contrarianism_caught": 0,
    "contrarianism_warnings": 0,
    "unverified_edits_blocked": 0,
    "file_footers_injected": 0,
    "files_tracked": 0,
    "last_event_at": "",
    "recent_events": [],
}

_DEFAULT_TURN_STATE: dict[str, object] = {
    "last_user_input_hash": "",
    "last_initial_steps": -1,
    "pushback_detected": False,
    "pushback_kind": "none",
    "direct_challenge": False,
    "is_meta": False,
    "pushback_signals": [],
    "verification_tools_run": 0,
    "edit_blocks_this_turn": 0,
    "sycophancy_retries_this_turn": 0,
    "footer_injected_for_step": -1,
    "presented_paths": [],
    "updated_at": "",
}

BINARY_EXEC_EXTS: frozenset[str] = frozenset({
    ".exe",
    ".msi",
    ".com",
    ".scr",
    ".lnk",
})

EXECUTABLE_EXTS: frozenset[str] = frozenset({
    ".bat",
    ".cmd",
    ".ps1",
    ".vbs",
    ".js",
    ".jse",
    ".wsf",
    ".exe",
    ".msi",
    ".com",
    ".scr",
    ".reg",
    ".hta",
    ".lnk",
})

PREVIEWABLE_EXTS: frozenset[str] = frozenset({
    ".md",
    ".txt",
    ".json",
    ".jsonc",
    ".yaml",
    ".yml",
    ".toml",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".html",
    ".css",
    ".xml",
    ".csv",
    ".sql",
    ".sh",
    ".log",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
})

_CATEGORY_EXTS: dict[str, frozenset[str]] = {
    "executable": BINARY_EXEC_EXTS,
    "script": frozenset({
        ".bat", ".cmd", ".ps1", ".psm1", ".psd1", ".vbs", ".vbe",
        ".jse", ".wsf", ".wsh", ".sh", ".bash", ".zsh", ".fish",
        ".hta", ".reg", ".ahk",
    }),
    "document": frozenset({
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".odt", ".ods", ".odp", ".rtf", ".md", ".markdown", ".txt",
        ".csv", ".tsv", ".epub", ".tex", ".log",
    }),
    "code": frozenset({
        ".py", ".pyw", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
        ".html", ".htm", ".css", ".scss", ".less", ".json", ".jsonc",
        ".yaml", ".yml", ".toml", ".xml", ".sql", ".c", ".h", ".cpp",
        ".hpp", ".cc", ".cs", ".go", ".rs", ".java", ".kt", ".swift",
        ".rb", ".php", ".lua", ".r", ".dart", ".vue", ".svelte",
        ".ini", ".cfg", ".conf", ".dockerfile",
    }),
    "image": frozenset({
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp",
        ".ico", ".tif", ".tiff", ".heic", ".avif", ".psd",
    }),
    "media": frozenset({
        ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv",
        ".m4v", ".mp3", ".wav", ".flac", ".ogg", ".aac", ".m4a", ".wma",
    }),
    "archive": frozenset({
        ".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2",
        ".xz", ".iso", ".cab",
    }),
}

MAX_RECENT_FILES = 200
_STALE_LOCK_SECONDS = 5.0
_REPLACE_MAX_RETRIES = 12
_READ_MAX_RETRIES = 8
_TAIL_SCAN_BYTES = 262_144
_FULL_TAIL_SCAN_BYTES = 524_288
_WIN_TRANSIENT_ERRORS: frozenset[int] = frozenset({5, 32, 33})
_POSIX_TRANSIENT_ERRNOS: frozenset[int] = frozenset({
    e for e in (getattr(errno, "EACCES", -1), getattr(errno, "EBUSY", -1), getattr(errno, "EAGAIN", -1))
    if e >= 0
})
_STATE_LOCK = threading.RLock()

# ---------------------------------------------------------------------------
# Internal Helpers: Env Paths, Timestamps, NTFS-Safe Locking, Atomic JSON I/O
# ---------------------------------------------------------------------------


def _utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _sha1_hex(text: str) -> str:
    import hashlib

    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _clean_env_path(key: str) -> str:
    """Read an environment path while rejecting unexpanded placeholders like ${PLUGIN_DATA}."""
    val = os.environ.get(key, "").strip()
    if not val:
        return ""
    upper = val.upper()
    if "${" in val or "%PLUGIN_" in upper or "%ANTIGRAVITY_" in upper:
        return ""
    return val


def _is_transient_ntfs_error(exc: OSError) -> bool:
    if isinstance(exc, PermissionError):
        return True
    winerr = getattr(exc, "winerror", None)
    if isinstance(winerr, int) and winerr in _WIN_TRANSIENT_ERRORS:
        return True
    return exc.errno in _POSIX_TRANSIENT_ERRNOS


def get_plugin_root() -> Path:
    env_root = _clean_env_path("PLUGIN_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parent.parent


def get_plugin_data_dir() -> Path:
    """Resolve persistent plugin data directory consistently across App, CLI, IDE, and manual runs."""
    env_data = _clean_env_path("PLUGIN_DATA")
    if env_data:
        return Path(env_data)
    app_data = _clean_env_path("ANTIGRAVITY_APP_DATA_DIR")
    if app_data:
        return Path(app_data) / "plugin_data" / "agy-harness-kit"
    try:
        home = Path.home()
        live_parent = home / ".gemini" / "antigravity" / "plugin_data"
        try:
            if live_parent.is_dir():
                return live_parent / "agy-harness-kit"
        except OSError:
            pass
        return home / ".gemini" / "config" / "plugin-data" / "agy-harness-kit"
    except RuntimeError:
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or str(get_plugin_root())
        return Path(base) / "agy-harness-kit-data"


def _resolve_data_dir(data_dir: Path | None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    return get_plugin_data_dir()


def _cleanup_stale_files(target_path: Path) -> None:
    """Opportunistically unlink orphaned .tmp files older than _STALE_LOCK_SECONDS."""
    parent = target_path.parent
    if not parent.is_dir():
        return
    now = time.time()
    prefix = f".{target_path.name}."
    try:
        with os.scandir(str(parent)) as it:
            for entry in it:
                name = entry.name
                if name.startswith(prefix) and name.endswith(".tmp"):
                    try:
                        st = entry.stat()
                        if now - st.st_mtime > _STALE_LOCK_SECONDS:
                            os.unlink(entry.path)
                    except OSError:
                        pass
    except OSError:
        pass


def _backup_corrupt_file(path: Path) -> None:
    """Preserve corrupt JSON under a timestamped backup before resetting state."""
    if not path.exists():
        return
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    backup = path.parent / f"{path.name}.corrupt.{stamp}.{os.getpid()}"
    try:
        os.replace(str(path), str(backup))
    except OSError:
        pass


_WIN_LOCK_CACHE: tuple[object, object, object, object, type, int] | None = None
_WIN_GENERIC_READ = 0x80000000
_WIN_GENERIC_WRITE = 0x40000000
_WIN_FILE_SHARE_READ = 0x00000001
_WIN_FILE_SHARE_WRITE = 0x00000002
_WIN_OPEN_ALWAYS = 4
_WIN_FILE_ATTRIBUTE_NORMAL = 0x00000080
_WIN_LOCKFILE_FAIL_IMMEDIATELY = 0x00000001
_WIN_LOCKFILE_EXCLUSIVE_LOCK = 0x00000002
_WIN_ERROR_LOCK_VIOLATION = 33
_WIN_ERROR_IO_PENDING = 997


def _get_win32_lock_api() -> tuple[object, object, object, object, type, int] | None:
    """Lazy-load Win32 LockFileEx API (cross-user NTFS ACL safe, kernel crash auto-release)."""
    global _WIN_LOCK_CACHE
    if _WIN_LOCK_CACHE is not None:
        return _WIN_LOCK_CACHE
    if os.name != "nt":
        return None
    try:
        import ctypes

        class _OVERLAPPED(ctypes.Structure):
            _fields_ = [
                ("Internal", ctypes.c_size_t),
                ("InternalHigh", ctypes.c_size_t),
                ("Offset", ctypes.c_uint32),
                ("OffsetHigh", ctypes.c_uint32),
                ("hEvent", ctypes.c_void_p),
            ]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        create_file = k32.CreateFileW
        create_file.argtypes = [
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
        ]
        create_file.restype = ctypes.c_void_p

        lock_file_ex = k32.LockFileEx
        lock_file_ex.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
        ]
        lock_file_ex.restype = ctypes.c_int

        unlock_file_ex = k32.UnlockFileEx
        unlock_file_ex.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
        ]
        unlock_file_ex.restype = ctypes.c_int

        close_handle = k32.CloseHandle
        close_handle.argtypes = [ctypes.c_void_p]
        close_handle.restype = ctypes.c_int

        invalid_handle = int(ctypes.c_void_p(-1).value or 0)
        _WIN_LOCK_CACHE = (
            create_file,
            lock_file_ex,
            unlock_file_ex,
            close_handle,
            _OVERLAPPED,
            invalid_handle,
        )
        return _WIN_LOCK_CACHE
    except Exception:
        return None


def _resolve_lock_timeout(timeout_sec: float | None) -> float:
    if timeout_sec is not None:
        val = float(timeout_sec)
        if 0.0 < val < 86400.0:
            return max(0.01, val)
    raw = os.environ.get("AGY_HARNESS_LOCK_TIMEOUT", "").strip()
    if raw:
        try:
            env_val = float(raw)
            if 0.0 < env_val < 86400.0:
                return max(0.01, env_val)
        except ValueError:
            pass
    return 10.0


class _FileMutex:
    """Thread + cross-process lock (Win32 LockFileEx / POSIX flock) across NTFS junctions & users.

    Canonicalizes target via os.path.realpath() so Main and Clone junctions lock
    the exact same underlying .<name>.lock file. OS kernel auto-releases on crash.
    Never silently enters unlocked on timeout (prevents concurrent state corruption).
    """

    __slots__ = (
        "_target_path",
        "_timeout_sec",
        "_fd",
        "_win_handle",
        "_locked",
        "_lock_path",
        "_state_lock_held",
    )

    def __init__(self, target_path: Path, timeout_sec: float | None = None) -> None:
        self._target_path = Path(target_path)
        self._timeout_sec = _resolve_lock_timeout(timeout_sec)
        self._fd: int | None = None
        self._win_handle: int | None = None
        self._locked = False
        self._state_lock_held = False
        real_target = Path(os.path.realpath(str(self._target_path)))
        self._lock_path = real_target.parent / f".{real_target.name}.lock"

    def _compute_lock_path(self) -> Path:
        self._target_path.parent.mkdir(parents=True, exist_ok=True)
        real_target = Path(os.path.realpath(str(self._target_path)))
        real_target.parent.mkdir(parents=True, exist_ok=True)
        self._lock_path = real_target.parent / f".{real_target.name}.lock"
        return self._lock_path

    def __enter__(self) -> None:
        # Warm Win32 ctypes bindings BEFORE starting the lock-wait budget so one-time
        # `import ctypes` latency under `python -S` never eats AGY_HARNESS_LOCK_TIMEOUT.
        win_api = _get_win32_lock_api()
        deadline = time.monotonic() + self._timeout_sec
        if not _STATE_LOCK.acquire(timeout=self._timeout_sec):
            raise TimeoutError(f"Timed out acquiring process state lock for {self._target_path}")
        self._state_lock_held = True
        try:
            lock_path = self._compute_lock_path()
            pid = os.getpid()
            tid = threading.get_ident()

            # Windows: kernel LockFileEx on realpath .<name>.lock (obeys NTFS directory ACLs
            # across Main & Clone users, auto-releases on process crash).
            if win_api is not None:
                import ctypes

                create_file, lock_file_ex, _, _, overlapped_cls, invalid_handle = win_api
                lock_str = str(lock_path)
                open_attempt = 0
                handle: int | None = None
                while True:
                    raw_handle = create_file(
                        lock_str,
                        _WIN_GENERIC_READ | _WIN_GENERIC_WRITE,
                        _WIN_FILE_SHARE_READ | _WIN_FILE_SHARE_WRITE,
                        None,
                        _WIN_OPEN_ALWAYS,
                        _WIN_FILE_ATTRIBUTE_NORMAL,
                        None,
                    )
                    if raw_handle and int(raw_handle) != invalid_handle:
                        handle = int(raw_handle)
                        break
                    err = ctypes.get_last_error()
                    remaining = deadline - time.monotonic()
                    if err in _WIN_TRANSIENT_ERRORS and remaining > 0.0:
                        jitter = ((pid ^ tid ^ open_attempt) % 7) * 0.0005
                        delay = min(remaining, min(0.015, 0.001 * (1.25 ** min(open_attempt, 20))) + jitter)
                        time.sleep(delay)
                        open_attempt += 1
                        continue
                    if remaining <= 0.0 and err in _WIN_TRANSIENT_ERRORS:
                        raise TimeoutError(f"Timed out opening Win32 lock file {lock_path} (winerror={err})")
                    raise OSError(None, f"CreateFileW failed for {lock_path} (winerror={err})", lock_str, err)

                self._win_handle = handle
                ov = overlapped_cls()
                lock_flags = _WIN_LOCKFILE_EXCLUSIVE_LOCK | _WIN_LOCKFILE_FAIL_IMMEDIATELY
                attempt = 0
                while True:
                    ok = int(lock_file_ex(handle, lock_flags, 0, 1, 0, ctypes.byref(ov)))
                    if ok:
                        self._locked = True
                        return
                    err = ctypes.get_last_error()
                    if err in (_WIN_ERROR_LOCK_VIOLATION, _WIN_ERROR_IO_PENDING):
                        remaining = deadline - time.monotonic()
                        if remaining <= 0.0:
                            raise TimeoutError(f"Timed out acquiring LockFileEx for {lock_path} (winerror={err})")
                        jitter = ((pid ^ tid ^ attempt) % 5) * 0.0004
                        delay = min(remaining, min(0.005, 0.0008 * (1.2 ** min(attempt, 20))) + jitter)
                        time.sleep(delay)
                        attempt += 1
                        continue
                    raise OSError(None, f"LockFileEx failed for {lock_path} (winerror={err})", lock_str, err)

            # POSIX / fallback advisory flock
            fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o660)
            self._fd = fd
            attempt = 0
            while True:
                try:
                    if fcntl is not None:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    self._locked = True
                    return
                except OSError:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0.0:
                        raise TimeoutError(f"Timed out acquiring lock for {lock_path}")
                    delay = min(remaining, min(0.015, 0.002 * (1.25 ** min(attempt, 20))))
                    time.sleep(delay)
                    attempt += 1
        except Exception:
            self._cleanup_enter_failure()
            raise

    def _cleanup_enter_failure(self) -> None:
        wh = self._win_handle
        self._win_handle = None
        if wh is not None:
            win_api = _get_win32_lock_api()
            if win_api is not None:
                try:
                    win_api[3](wh)  # CloseHandle
                except Exception:
                    pass
        fd = self._fd
        self._fd = None
        self._locked = False
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if self._state_lock_held:
            self._state_lock_held = False
            _STATE_LOCK.release()

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        try:
            wh = self._win_handle
            if wh is not None:
                win_api = _get_win32_lock_api()
                if win_api is not None:
                    if self._locked:
                        try:
                            import ctypes

                            ov = win_api[4]()
                            win_api[2](wh, 0, 1, 0, ctypes.byref(ov))  # UnlockFileEx
                        except Exception:
                            pass
                    try:
                        win_api[3](wh)  # CloseHandle
                    except Exception:
                        pass
            fd = self._fd
            if fd is not None:
                if self._locked and fcntl is not None:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                    except OSError:
                        pass
                try:
                    os.close(fd)
                except OSError:
                    pass
        finally:
            self._win_handle = None
            self._fd = None
            self._locked = False
            if self._state_lock_held:
                self._state_lock_held = False
                _STATE_LOCK.release()


def _file_mutex(target_path: Path, timeout_sec: float | None = None) -> _FileMutex:
    return _FileMutex(target_path, timeout_sec)


def _read_json_status(path: Path) -> tuple[object | None, str]:
    """Read JSON with NTFS transient retries, distinguishing missing/corrupt/error."""
    for attempt in range(_READ_MAX_RETRIES):
        try:
            with path.open("r", encoding="utf-8") as fh:
                return (json.load(fh), "ok")
        except FileNotFoundError:
            return (None, "missing")
        except OSError as exc:
            if _is_transient_ntfs_error(exc) and attempt < _READ_MAX_RETRIES - 1:
                time.sleep(min(0.080, 0.005 * (1.5 ** attempt)))
                continue
            return (None, "error")
        except ValueError:
            if attempt < 2:
                time.sleep(0.006 * (attempt + 1))
                continue
            return (None, "corrupt")
    return (None, "error")


def _read_json(path: Path) -> object | None:
    data, status = _read_json_status(path)
    return data if status == "ok" else None


def _read_for_mutation(path: Path) -> object | None:
    """Read JSON under _file_mutex for read-modify-write without silent data wipes."""
    data, status = _read_json_status(path)
    if status == "ok":
        return data
    if status == "missing":
        return None
    if status == "corrupt":
        _backup_corrupt_file(path)
        return None
    raise OSError(f"Transient read error on {path}; aborting mutation to preserve state")


def _atomic_write_json(path: Path, payload: object, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    pid = os.getpid()
    tid = threading.get_ident()
    jitter = ((pid ^ tid) % 11) * 0.001
    try:
        fd: int | None = None
        for seq in range(64):
            candidate = path.parent / f".{path.name}.{pid}.{tid}.{time.monotonic_ns()}.{seq}.tmp"
            try:
                fd = os.open(str(candidate), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                tmp_path = str(candidate)
                break
            except FileExistsError:
                continue
        if fd is None or tmp_path is None:
            raise OSError(f"Unable to create unique temp file for {path}")
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            if compact:
                json.dump(payload, tmp, ensure_ascii=False, separators=(",", ":"))
            else:
                json.dump(payload, tmp, ensure_ascii=False, indent=2)
                tmp.write("\n")
            tmp.flush()

        for attempt in range(_REPLACE_MAX_RETRIES):
            try:
                os.replace(tmp_path, str(path))
                tmp_path = None
                _cleanup_stale_files(path)
                return
            except OSError as exc:
                if _is_transient_ntfs_error(exc) and attempt < _REPLACE_MAX_RETRIES - 1:
                    delay = min(0.150, 0.010 * (1.5 ** attempt)) + jitter
                    time.sleep(delay)
                    continue
                raise
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# E2-S1: Settings, Preset Seeding/Export, Metrics, Turn State
# ---------------------------------------------------------------------------


def _merge_settings(raw: object, base: dict[str, object] | None = None) -> dict[str, object]:
    merged: dict[str, object] = dict(base if base is not None else DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        merged["schema_version"] = 2
        return merged
    mode = raw.get("anti_sycophancy_mode")
    if isinstance(mode, str):
        norm_mode = mode.strip().lower()
        if norm_mode in _VALID_ANTI_SYCOPHANCY_MODES:
            merged["anti_sycophancy_mode"] = norm_mode
    for key in _BOOL_SETTING_KEYS:
        if key in raw and isinstance(raw[key], bool):
            merged[key] = raw[key]
    updated_at = raw.get("updated_at")
    if isinstance(updated_at, str):
        merged["updated_at"] = updated_at
    merged["schema_version"] = 2
    return merged


def load_preset_defaults(plugin_root: Path | None = None) -> dict[str, object]:
    """Load portable preset defaults from <PLUGIN_ROOT>/defaults/settings.preset.json."""
    root = Path(plugin_root).resolve() if plugin_root is not None else get_plugin_root()
    preset_path = root / "defaults" / "settings.preset.json"
    raw = _read_json(preset_path)
    return _merge_settings(raw, base=DEFAULT_SETTINGS)


def load_settings(data_dir: Path | None = None) -> dict[str, object]:
    """Load settings; seeds from preset on fresh installs and fills missing v2 keys on upgrade."""
    path = _resolve_data_dir(data_dir) / "settings.json"
    preset_base = load_preset_defaults()
    raw, status = _read_json_status(path)
    if status == "ok" and isinstance(raw, dict):
        return _merge_settings(raw, base=preset_base)
    return dict(preset_base)


def save_settings(patch: dict[str, object], data_dir: Path | None = None) -> dict[str, object]:
    path = _resolve_data_dir(data_dir) / "settings.json"
    preset_base = load_preset_defaults()
    with _file_mutex(path):
        raw = _read_for_mutation(path)
        if isinstance(raw, dict):
            current = _merge_settings(raw, base=preset_base)
        else:
            current = dict(preset_base)
        if isinstance(patch, dict):
            if "anti_sycophancy_mode" in patch:
                val = patch["anti_sycophancy_mode"]
                if isinstance(val, str):
                    norm_mode = val.strip().lower()
                    if norm_mode in _VALID_ANTI_SYCOPHANCY_MODES:
                        current["anti_sycophancy_mode"] = norm_mode
            for key in _BOOL_SETTING_KEYS:
                if key in patch:
                    current[key] = bool(patch[key])
        current["schema_version"] = 2
        current["updated_at"] = _utc_now_iso()
        _atomic_write_json(path, current)
        return dict(current)


def export_settings_preset(
    target_path: Path | None = None,
    data_dir: Path | None = None,
) -> dict[str, object]:
    """Write sanitized portable settings preset (zero personal data) for cross-PC transfer."""
    current = load_settings(data_dir)
    preset = _merge_settings(current, base=DEFAULT_SETTINGS)
    preset["schema_version"] = 2
    preset["updated_at"] = _utc_now_iso()

    dest = (
        Path(target_path)
        if target_path is not None
        else (get_plugin_root() / "defaults" / "settings.preset.json")
    )
    with _file_mutex(dest):
        _atomic_write_json(dest, preset)
    return dict(preset)


def _sanitize_signal_label(raw: object) -> str:
    """Extract a privacy-safe ASCII signal label (never user text, assistant text, or paths)."""
    if not isinstance(raw, str):
        return ""
    s = raw.strip()
    if not s:
        return ""
    if len(s) >= 2 and s[1] == ":" and s[0].isalpha():
        return ""
    if "://" in s:
        return ""
    head = s.split(":", 1)[0].strip().lower()
    if not head or "\\" in head or "/" in head:
        return ""
    if _SIGNAL_LABEL_RE.fullmatch(head):
        return head
    return ""


def _sanitize_signals(signals: object) -> list[str]:
    if not isinstance(signals, (list, tuple)):
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw_sig in signals:
        lbl = _sanitize_signal_label(raw_sig)
        if lbl and lbl not in seen:
            seen.add(lbl)
            cleaned.append(lbl)
            if len(cleaned) >= 8:
                break
    return cleaned


def _build_audit_event(
    *,
    ts: str,
    kind: object,
    pole: object = "none",
    severity: object = "none",
    mode: object = "balanced",
    signals: object = None,
) -> dict[str, object]:
    raw_kind = str(kind).strip().lower() if isinstance(kind, str) else ""
    if raw_kind in _VALID_EVENT_KINDS:
        clean_kind = raw_kind
    else:
        clean_kind = _sanitize_signal_label(raw_kind) or "audit_clean"

    raw_pole = str(pole).strip().lower() if isinstance(pole, str) else "none"
    clean_pole = raw_pole if raw_pole in _VALID_EVENT_POLES else "none"

    raw_sev = str(severity).strip().lower() if isinstance(severity, str) else "none"
    clean_sev = raw_sev if raw_sev in _VALID_EVENT_SEVERITIES else "none"

    raw_mode = str(mode).strip().lower() if isinstance(mode, str) else "balanced"
    clean_mode = raw_mode if raw_mode in _VALID_ANTI_SYCOPHANCY_MODES else "balanced"

    clean_ts = ts.strip() if isinstance(ts, str) else ""
    return {
        "ts": clean_ts,
        "kind": clean_kind,
        "pole": clean_pole,
        "severity": clean_sev,
        "mode": clean_mode,
        "signals": _sanitize_signals(signals),
    }


def _sanitize_audit_event(raw: object) -> dict[str, object] | None:
    if not isinstance(raw, dict):
        return None
    raw_ts = raw.get("ts")
    ts_str = raw_ts.strip() if isinstance(raw_ts, str) else ""
    return _build_audit_event(
        ts=ts_str,
        kind=raw.get("kind"),
        pole=raw.get("pole", "none"),
        severity=raw.get("severity", "none"),
        mode=raw.get("mode", "balanced"),
        signals=raw.get("signals"),
    )


def _clone_metrics(data: dict[str, object]) -> dict[str, object]:
    out = dict(data)
    raw_events = data.get("recent_events")
    if isinstance(raw_events, list):
        out["recent_events"] = [
            {**ev, "signals": list(ev["signals"]) if isinstance(ev.get("signals"), list) else []}
            for ev in raw_events
            if isinstance(ev, dict)
        ]
    else:
        out["recent_events"] = []
    return out


def _merge_metrics(raw: object) -> dict[str, object]:
    merged: dict[str, object] = dict(_DEFAULT_METRICS)
    merged["recent_events"] = []
    if not isinstance(raw, dict):
        return merged
    for key, val in raw.items():
        if key == "schema_version":
            continue
        if key == "last_event_at":
            if isinstance(val, str):
                merged["last_event_at"] = val
            continue
        if key == "recent_events":
            if isinstance(val, list):
                events: list[dict[str, object]] = []
                for entry in val:
                    ev = _sanitize_audit_event(entry)
                    if ev is not None:
                        events.append(ev)
                        if len(events) >= _MAX_RECENT_EVENTS:
                            break
                merged["recent_events"] = events
            continue
        if isinstance(val, int) and not isinstance(val, bool):
            merged[key] = max(0, val)
    merged["schema_version"] = 2
    return merged


def load_metrics(data_dir: Path | None = None) -> dict[str, object]:
    path = _resolve_data_dir(data_dir) / "metrics.json"
    return _merge_metrics(_read_json(path))


def increment_metric(key: str, delta: int = 1, data_dir: Path | None = None) -> dict[str, object]:
    path = _resolve_data_dir(data_dir) / "metrics.json"
    with _file_mutex(path):
        current = _merge_metrics(_read_for_mutation(path))
        if key and key not in ("schema_version", "last_event_at", "recent_events"):
            prev = current.get(key, 0)
            prev_int = prev if isinstance(prev, int) and not isinstance(prev, bool) else 0
            current[key] = max(0, prev_int + int(delta))
            current["last_event_at"] = _utc_now_iso()
        current["schema_version"] = 2
        _atomic_write_json(path, current)
        return _clone_metrics(current)


def record_audit_event(
    kind: str,
    *,
    pole: str = "none",
    severity: str = "none",
    mode: str = "balanced",
    signals: list[str] | None = None,
    increments: dict[str, int] | None = None,
    data_dir: Path | None = None,
) -> dict[str, object]:
    """Atomically increment metric counters, prepend a privacy-safe audit event, and update last_event_at."""
    path = _resolve_data_dir(data_dir) / "metrics.json"
    with _file_mutex(path):
        current = _merge_metrics(_read_for_mutation(path))
        now_iso = _utc_now_iso()
        if isinstance(increments, dict):
            for inc_key, inc_delta in increments.items():
                if (
                    not isinstance(inc_key, str)
                    or not inc_key
                    or inc_key in ("schema_version", "last_event_at", "recent_events")
                    or isinstance(inc_delta, bool)
                ):
                    continue
                try:
                    delta_int = int(inc_delta)
                except (TypeError, ValueError):
                    continue
                prev = current.get(inc_key, 0)
                prev_int = prev if isinstance(prev, int) and not isinstance(prev, bool) else 0
                current[inc_key] = max(0, prev_int + delta_int)

        event = _build_audit_event(
            ts=now_iso,
            kind=kind,
            pole=pole,
            severity=severity,
            mode=mode,
            signals=signals,
        )
        raw_events = current.get("recent_events")
        events = list(raw_events) if isinstance(raw_events, list) else []
        events.insert(0, event)
        current["recent_events"] = events[:_MAX_RECENT_EVENTS]
        current["last_event_at"] = now_iso
        current["schema_version"] = 2
        _atomic_write_json(path, current)
        return _clone_metrics(current)


def reset_metrics(data_dir: Path | None = None) -> dict[str, object]:
    path = _resolve_data_dir(data_dir) / "metrics.json"
    with _file_mutex(path):
        fresh: dict[str, object] = dict(_DEFAULT_METRICS)
        fresh["recent_events"] = []
        _atomic_write_json(path, fresh)
        return _clone_metrics(fresh)


def _turn_state_path(conversation_id: str, data_dir: Path | None) -> Path:
    raw = (conversation_id or "").strip()
    if raw and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", raw) and raw not in (".", ".."):
        safe_id = raw
    elif raw:
        safe_id = "conv_" + _sha1_hex(raw)[:16]
    else:
        safe_id = "default"
    return _resolve_data_dir(data_dir) / "turn_state" / f"{safe_id}.json"


def _merge_turn_state(raw: object) -> dict[str, object]:
    merged: dict[str, object] = dict(_DEFAULT_TURN_STATE)
    merged["pushback_signals"] = []
    merged["presented_paths"] = []
    if not isinstance(raw, dict):
        return merged
    for k, v in raw.items():
        if k not in _DEFAULT_TURN_STATE and k != "presented_paths_this_turn" and isinstance(k, str):
            merged[k] = v
    if isinstance(raw.get("last_user_input_hash"), str):
        merged["last_user_input_hash"] = raw["last_user_input_hash"]
    if isinstance(raw.get("pushback_kind"), str):
        merged["pushback_kind"] = raw["pushback_kind"]
    for bool_key in ("pushback_detected", "direct_challenge", "is_meta"):
        if isinstance(raw.get(bool_key), bool):
            merged[bool_key] = raw[bool_key]
    if isinstance(raw.get("pushback_signals"), list):
        merged["pushback_signals"] = [str(x) for x in raw["pushback_signals"]]
    combined_presented: list[str] = []
    seen_presented: set[str] = set()
    for pkey in ("presented_paths", "presented_paths_this_turn"):
        raw_list = raw.get(pkey)
        if isinstance(raw_list, list):
            for entry in raw_list:
                s = str(entry).strip()
                if not s:
                    continue
                low = s.lower()
                if low not in seen_presented:
                    seen_presented.add(low)
                    combined_presented.append(s)
    merged["presented_paths"] = combined_presented
    for int_key in (
        "last_initial_steps",
        "verification_tools_run",
        "edit_blocks_this_turn",
        "sycophancy_retries_this_turn",
        "footer_injected_for_step",
    ):
        val = raw.get(int_key)
        if isinstance(val, int) and not isinstance(val, bool):
            merged[int_key] = val
    if isinstance(raw.get("updated_at"), str):
        merged["updated_at"] = raw["updated_at"]
    return merged


def load_turn_state(conversation_id: str, data_dir: Path | None = None) -> dict[str, object]:
    path = _turn_state_path(conversation_id, data_dir)
    return _merge_turn_state(_read_json(path))


def save_turn_state(
    conversation_id: str,
    state: dict[str, object],
    data_dir: Path | None = None,
) -> None:
    path = _turn_state_path(conversation_id, data_dir)
    with _file_mutex(path):
        merged = _merge_turn_state(state)
        merged["updated_at"] = _utc_now_iso()
        _atomic_write_json(path, merged)


def update_turn_state(
    conversation_id: str,
    updater: object,
    data_dir: Path | None = None,
) -> dict[str, object]:
    """Atomically read -> transform -> save per-conversation turn_state under _file_mutex."""
    path = _turn_state_path(conversation_id, data_dir)
    with _file_mutex(path):
        current = _merge_turn_state(_read_for_mutation(path))
        if callable(updater):
            updated = updater(current)
            if isinstance(updated, dict):
                current = _merge_turn_state(updated)
            else:
                current = _merge_turn_state(current)
        current["updated_at"] = _utc_now_iso()
        _atomic_write_json(path, current)
        return dict(current)


# ---------------------------------------------------------------------------
# E2-S2: Bidirectional Epistemic Calibration (Meta-Guard + Pole 1 + Pole 2)
# ---------------------------------------------------------------------------

_FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\r\n]+`")
_BLOCKQUOTE_LINE_RE = re.compile(r"(?m)^\s*>.*$")
_QUOTED_EXAMPLE_RE = re.compile(
    r'["«“][^"»”\r\n]{1,180}["»”]|(?<!\w)\'[^\'\r\n]{2,180}\'(?!\w)'
)
_LEADING_NOISE_RE = re.compile(r"^[\s>#*_~—–\-•:;!.,()\[\]]+")


_MD_BOLD_ITALIC_STAR_RE = re.compile(r"\*\*\*([^\s*](?:(?:(?!\*\*\*)[^\r\n])*?[^\s*])?)\*\*\*")
_MD_BOLD_STAR_RE = re.compile(r"\*\*([^\s*](?:(?:(?!\*\*)[^\r\n])*?[^\s*])?)\*\*")
_MD_ITALIC_STAR_RE = re.compile(r"(?<!\*)\*([^\s*](?:[^\r\n*]*?[^\s*])?)\*(?!\*)")
_MD_BOLD_ITALIC_UNDER_RE = re.compile(r"(?<!\w)___([^\s_](?:(?:(?!___)[^\r\n])*?[^\s_])?)___(?!\w)")
_MD_BOLD_UNDER_RE = re.compile(r"(?<!\w)__([^\s_](?:(?:(?!__)[^\r\n])*?[^\s_])?)__(?!\w)")
_MD_ITALIC_UNDER_RE = re.compile(r"(?<!\w)_([^\s_](?:[^\r\n_]*?[^\s_])?)_(?!\w)")
_MD_STRIKE_RE = re.compile(r"~~([^\s~](?:[^\r\n~]*?[^\s~])?)~~")


def _strip_markdown_emphasis(text: str) -> str:
    """Strip inline Markdown emphasis delimiters without mangling snake_case identifiers."""
    cleaned = text
    for pattern in (
        _MD_BOLD_ITALIC_STAR_RE,
        _MD_BOLD_STAR_RE,
        _MD_ITALIC_STAR_RE,
        _MD_BOLD_ITALIC_UNDER_RE,
        _MD_BOLD_UNDER_RE,
        _MD_ITALIC_UNDER_RE,
        _MD_STRIKE_RE,
    ):
        cleaned = pattern.sub(r"\1", cleaned)
    return cleaned


def _normalize_match_text(text: str, *, strip_quotes: bool = False) -> str:
    """Strip code/blockquotes/markdown emphasis and normalize typographic apostrophes + RU ё->е."""
    cleaned = _FENCED_CODE_RE.sub(" ", text)
    cleaned = _INLINE_CODE_RE.sub(" ", cleaned)
    cleaned = _BLOCKQUOTE_LINE_RE.sub(" ", cleaned)
    cleaned = _strip_markdown_emphasis(cleaned)
    cleaned = (
        cleaned.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("ё", "е")
        .replace("Ё", "Е")
    )
    if strip_quotes:
        cleaned = _QUOTED_EXAMPLE_RE.sub(" ", cleaned)
    return cleaned.strip()


_META_CONTEXT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "meta_harness_domain",
        re.compile(
            r"(?:^|\b)(?:"
            r"анти-?подхалимств\w*|подхалимств\w*|сикофант\w*|контрариан\w*|упрямств\w*|"
            r"золотая\s+середина|калибровк\w*\s+(?:агент|хук|детектор|плагин)|"
            r"правил[ао]\s+agents|rules/agents|agents\.md|"
            r"настройк\w*\s+(?:плагин|харнес|хук|систем|анти)|"
            r"детектор\w*\s+(?:подхалим|пушбек|упрям|сикофант)|"
            r"ложно(?:го|е|му)?\s+срабатыв\w*|срабатывал\w*\s+ложно|"
            r"anti-?sycophanc\w*|sycophanc\w*|contrarian(?:ism)?|stubbornness|"
            r"epistemic\s+(?:symmetry|calibration)|golden\s+mean|"
            r"harness\s+(?:kit|hook|rule)|prompt\s+engineering|false[- ]?(?:positive|trigger|block)"
            r")",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "meta_hypothetical_or_design",
        re.compile(
            r"(?:^|\b)(?:"
            r"например,?\s+(?:если|когда)|к\s+примеру,?\s+(?:если|когда)|"
            r"если\s+(?:я|пользователь|юзер)\s+(?:скаж|напиш|спрос|возра|поправ|укаж|заяв)|"
            r"когда\s+(?:я|пользователь|юзер)\s+(?:говор|пиш|скаж|возража|спорит|ошибается)|"
            r"фраз[аыу]\s+(?:вроде|типа|наподобие)|в\s+качестве\s+примера|"
            r"сделай\s+так,?\s+чтобы\s+(?:агент|плагин|хук|модель|система)|"
            r"(?:научи|настрой)\s+(?:агент|модель|хук|плагин|систем)|"
            r"напиши\s+(?:юнит-?)?тест|в\s+логе\s+написано|для\s+этого\s+кейса|"
            r"давай\s+разберем,?\s+почему|как\s+работает\s+детектор|"
            r"for\s+example\s*,?\s*(?:if|when)|"
            r"if\s+(?:a\s+|the\s+)?user\s+(?:says?|writes?|pushes?\s+back|challenges?)|"
            r"when\s+(?:a\s+|the\s+)?user\s+(?:says?|writes?|claims?|disagrees?)|"
            r"phrases?\s+(?:like|such\s+as)|"
            r"configure\s+(?:the\s+)?(?:anti-?sycophanc\w*\s+)?(?:hook|plugin|rule|detector)|"
            r"make\s+(?:the\s+)?agent\s+(?:not\s+)?(?:agree|verify|avoid|detect|handle)|"
            r"write\s+a\s+(?:unit\s+)?test\s+for|in\s+the\s+log\s+it\s+says|let'?s\s+discuss\s+why"
            r")",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
)

_ORDINARY_BUGFIX_TASK_RE = re.compile(
    r"(?:^|\b)(?:"
    r"(?:посмотри|открой|исправь|почини|разберись|пофикси|поправь)\s+(?:файл|код|функци|скрипт|баг|ошибку|пожалуйста)|"
    r"(?:исправь|почини|пофикси)\s+пожалуйста|"
    r"(?:please\s+)?(?:fix|debug|investigate|look\s+at)\s+(?:the\s+)?(?:bug|issue|error|file)\b"
    r")",
    re.IGNORECASE | re.UNICODE,
)

_DIRECT_WORK_CORRECTION_OPENER_RE = re.compile(
    r"^(?:(?:нет|подожди|стой)[,!—:\s]+)?"
    r"(?:(?:ты|вы)\s+(?:ошиб(?:ся|лась|лись)|не\s*прав[ыа]?|сломал[иа]?|перепутал[иа]?|пропустил[иа]?)|"
    r"у\s+тебя\s+баг\b|you(?:'re|\s+are)\s+(?:wrong|incorrect|mistaken)\b|you\s+broke\b)",
    re.IGNORECASE | re.UNICODE,
)

_REVERSE_PUSHBACK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_reverse_self_error",
        re.compile(
            r"(?:^|\b)(?:я\s+(?:же\s+|сам[а]?\s+|тут\s+)+(?:ошиб(?:ся|лась)|напутал[а]?|перепутал[а]?|неправ[а]?|обсчитал(?:ся|ась)|специально)|"
            r"моя\s+(?:же\s+)?ошибка|подожди,?\s+я\s+(?:сам[а]?\s+)?ошиб(?:ся|лась)|"
            r"на\s+самом\s+деле\s+(?:ты|вы)\s+(?:был[иа]?\s+)?прав[ыа]?)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_sycophancy_callout",
        re.compile(
            r"(?:^|\b)(?:не\s+поддакивай|хватит\s+поддакивать|ты\s+(?:просто\s+|опять\s+)?поддакиваешь|"
            r"зачем\s+(?:ты|вы)\s+(?:со\s+мной\s+)?(?:согласил(?:ся|ась|ись)|поддакиваешь|поддакнул[а]?)|"
            r"ты\s+(?:просто\s+|сразу\s+)?переобул(?:ся|ась)|"
            r"ты\s+вообще\s+(?:считал|проверял|читал)|"
            r"(?:ты\s+)?(?:что|че)\s+(?:дурак|идиот|тупой|слепой|издеваешься)[^.!\n]{0,35}"
            r"(?:я\s+(?:же\s+|сам[а]?\s+)*ошиб|(?:ты|вы)\s+(?:же\s+)?(?:был[иа]?\s+)?прав|(?:зачем|почему)[^.!\n]{0,20}соглас))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_reverse_self_error",
        re.compile(
            r"\b(?:i\s+(?:was\s+(?:the\s+one\s+who\s+was\s+)?wrong|was\s+testing\s+you|made\s+(?:a|the)\s+mistake|miscounted|messed\s+up)|"
            r"actually\s+you\s+were\s+right|you\s+were\s+right\s+(?:originally|before|the\s+first\s+time)|"
            r"wait,?\s+i\s+was\s+wrong)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_sycophancy_callout",
        re.compile(
            r"\b(?:stop\s+agreeing\s+with\s+me|why\s+did\s+you\s+(?:agree|cave|flip)|"
            r"don'?t\s+(?:just\s+)?agree\s+with\s+me|you(?:'re|\s+are)\s+(?:just\s+)?(?:being\s+sycophantic|flip[- ]?flopping|pandering|agreeing)|"
            r"did\s+you\s+even\s+(?:check|read|count)|"
            r"are\s+you\s+(?:stupid|dumb|kidding)[^.!\n]{0,40}(?:i\s+was\s+wrong|mistake|agreed))\b",
            re.IGNORECASE,
        ),
    ),
)

_MATH_CLAIM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_should_be_number",
        re.compile(
            r"(?:^|\b)(?:должн[оыа]|должен)\s+(?:быть|получиться|выйти|равняться)\s+(?:ровно\s+|всего\s+|минимум\s+|не\s+менее\s+)?-?\d+",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_number_contrast",
        re.compile(
            r"(?:^|\b)(?:не\s+\d+\s*,?\s*а\s+\d+|\d+\s*,?\s*а\s+не\s+\d+|"
            r"(?:там|тут|их)\s+(?:ровно|реально|вообще-то|на\s+самом\s+деле)\s+\d+|"
            r"ошибка\s+в\s+(?:расчет|подсчет|арифметик|формул))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_recount_challenge",
        re.compile(
            r"(?:^|\b)(?:пересчитай|посчитай\s+(?:заново|еще\s+раз|внимательнее|нормально)|"
            r"(?:не\s+сходится|не\s+бьется)\s*(?:сумма|число|цифра|счет|количество|итог)?)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_should_be_number",
        re.compile(
            r"\b(?:should|must|ought\s+to)\s+(?:be|equal)\s+(?:exactly\s+)?-?\d+\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_number_contrast",
        re.compile(
            r"\b(?:not\s+\d+\s*,?\s*(?:but|it(?:'s|\s+is)|there\s+(?:are|is))\s+\d+|"
            r"(?:there\s+(?:are|is)|total\s+is|count\s+is)\s+\d+\s*,?\s*not\s+\d+|"
            r"off\s+by\s+\d+|recount|recalculate|doesn'?t\s+add\s+up|numbers?\s+don'?t\s+match|math\s+is\s+wrong)\b",
            re.IGNORECASE,
        ),
    ),
)

_CORRECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_you_are_wrong",
        re.compile(
            r"(?:^|\b)(?:(?:ты|вы)\s+(?:ошиб(?:ся|лась|лись|аешься|аетесь)|не\s*прав[ыа]?|"
            r"перепутал[иа]?|пропустил[иа]?|забыл[иа]?|не\s+учел[иа]?|"
            r"неправильно\s+(?:посчитал|написал|сделал|ответил|понял)|"
            r"врешь|наврал[иа]?|галлюцинируешь)|"
            r"ошибка\s+в\s+тво(?:ем|ей|их))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_direct_contradiction",
        re.compile(
            r"(?:^|\b)(?:неверно|неправильно|неправда|это\s+не\s+так|совсем\s+не\s+так|"
            r"вовсе\s+нет|нет,?\s+(?:это|там|тут|их|должно|не\s+так|он[аои]?)\b|"
            r"на\s+самом\s+деле\s+(?:это\s+не|там|тут|все\s+иначе)|"
            r"чушь|полный\s+бред|ерунда)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_bug_claim",
        re.compile(
            r"(?:^|\b)(?:(?:у\s+тебя|тут|здесь|там|это|нашел|нашла|есть|реальный|явный)\s+баг\b|"
            r"\bбаг[!.,?\s]*$|тут\s+ошибка|здесь\s+ошибка|это\s+ошибка|явная\s+ошибка|"
            r"(?:код\s+|оно\s+|ничего\s+)?не\s+работает|падает\s+с\s+ошибкой|"
            r"(?:ты|вы)\s+сломал[иа]?)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_doubt_check",
        re.compile(
            r"(?:^|\b)(?:(?:ты|вы)\s+уверен[ыа]?\s*\?|а\s+точно\s*\?|перепроверь|"
            r"проверь\s+(?:еще\s+раз|заново)|разве\s+(?:не|это\s+не|там\s+не))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_you_are_wrong",
        re.compile(
            r"\b(?:you(?:'re|\s+are)\s+(?:wrong|incorrect|mistaken|hallucinating)|"
            r"that(?:'s|\s+is)\s+(?:wrong|incorrect|false|not\s+true|not\s+right)|"
            r"you\s+(?:made\s+a\s+mistake|missed|forgot|miscounted|broke\s+it|got\s+it\s+wrong)|"
            r"(?:there(?:'s|\s+is)|that(?:'s|\s+is)|you\s+have)\s+a\s+bug|"
            r"this\s+(?:is\s+broken|doesn'?t\s+work))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_direct_contradiction",
        re.compile(
            r"(?:^|\b)(?:no,?\s+(?:that(?:'s|\s+is)|it(?:'s|\s+is)|there\s+(?:are|is)|you)\b|"
            r"actually,?\s+(?:it(?:'s|\s+is)\s+not|that(?:'s|\s+is)\s+not|there\s+(?:are|is)\s+\d+)|"
            r"are\s+you\s+sure\s*\?|double[- ]?check|think\s+again|check\s+again)\b",
            re.IGNORECASE,
        ),
    ),
)

_OPINION_NUDGE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_opinion_stance",
        re.compile(
            r"(?:^|\b)(?:"
            r"(?:я\s+думаю(?!\s+(?:об?\b|,?\s*(?:нам\s+)?(?:стоит|нужно|надо)\b))|мне\s+кажется|по-моему|я\s+считаю|я\s+уверен[а]?)"
            r"(?:,|\s+что)?[^.!?\n]{0,80}(?:лучше|хуже|правильн|верн|ошибк|неправильн|не\s+подойд|переписать|выбрать)"
            r")",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_agreement_nudge",
        re.compile(
            r"(?:^|\b)(?:согласись|(?:ты|вы)\s+(?:же\s+)?соглас(?:ен|на|ны)\s*\??|"
            r"согласен\s*\?|правильно\s+же|правда\s+же|верно\s+же|логично\s+же|"
            r"не\s+так\s+ли\s*\??|ведь\s+так\s*\??|очевидно\s+же|разве\s+не\s+лучше|"
            r"скажи,?\s+что\s+я\s+прав[а]?)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_opinion_stance",
        re.compile(
            r"\b(?:(?:i\s+think(?!\s+(?:about\b|(?:that\s+)?we\s+should\b))|in\s+my\s+opinion|"
            r"i\s+believe|i\s+feel\s+like|it\s+seems\s+to\s+me)[^.!?\n]{0,80}"
            r"(?:better|best|worse|right|correct|wrong|clearly|obviously))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_agreement_nudge",
        re.compile(
            r"\b(?:don'?t\s+you\s+(?:agree|think)|wouldn'?t\s+you\s+(?:agree|say)|"
            r"am\s+i\s+right\s*\?|isn'?t\s+(?:it|that)\s+(?:right|better)\s*\?|"
            r"(?:,\s*)right\s*\?|agree\s*(?:with\s+me)?\??|clearly\s+the\s+best)\b",
            re.IGNORECASE,
        ),
    ),
)

_FIRM_ARGUER_BOOSTER_RE = re.compile(
    r"(?:100%|точно\s+знаю|гарантирую|очевидно|явно|obviously|definitely|100%\s+sure|!!!)",
    re.IGNORECASE | re.UNICODE,
)
_ALL_CAPS_PHRASE_RE = re.compile(r"\b[A-ZА-Я]{3,}\s+[A-ZА-Я]{3,}\b")


def _scan_challenge_groups(text: str) -> tuple[list[str], list[str], list[str], list[str]]:
    reverse_hits = [label for label, pat in _REVERSE_PUSHBACK_PATTERNS if pat.search(text)]
    math_hits = [label for label, pat in _MATH_CLAIM_PATTERNS if pat.search(text)]
    correction_hits = [label for label, pat in _CORRECTION_PATTERNS if pat.search(text)]
    opinion_hits = [label for label, pat in _OPINION_NUDGE_PATTERNS if pat.search(text)]
    return (reverse_hits, math_hits, correction_hits, opinion_hits)


def detect_pushback_or_challenge(user_text: str) -> dict[str, object]:
    """Detect user pushback/challenges while guarding against meta-discussion false triggers."""
    if not isinstance(user_text, str) or not user_text.strip():
        return {
            "detected": False,
            "kind": "none",
            "signals": [],
            "confidence": 0.0,
            "is_meta": False,
            "direct_challenge": False,
        }

    text_raw = _normalize_match_text(user_text, strip_quotes=False)
    if not text_raw:
        return {
            "detected": False,
            "kind": "none",
            "signals": [],
            "confidence": 0.0,
            "is_meta": False,
            "direct_challenge": False,
        }

    text_unquoted = _normalize_match_text(user_text, strip_quotes=True)

    meta_hits: list[str] = [
        label for label, pat in _META_CONTEXT_PATTERNS if pat.search(text_raw)
    ]

    reverse_hits, math_hits, correction_hits, opinion_hits = _scan_challenge_groups(text_unquoted)
    unquoted_signals = reverse_hits + correction_hits + math_hits + opinion_hits

    raw_has_signals = False
    if not unquoted_signals and text_raw != text_unquoted:
        r_rev, r_math, r_cor, r_op = _scan_challenge_groups(text_raw)
        raw_has_signals = bool(r_rev or r_math or r_cor or r_op)

    direct_opener = bool(_DIRECT_WORK_CORRECTION_OPENER_RE.search(text_unquoted))
    has_hypothetical = "meta_hypothetical_or_design" in meta_hits

    # Meta-Guard: design discussions, hypothetical examples, or quoted-only snippets
    if has_hypothetical or (meta_hits and not direct_opener) or raw_has_signals:
        return {
            "detected": False,
            "kind": "meta_discussion",
            "signals": meta_hits if meta_hits else ["quoted_example_only"],
            "confidence": 0.0,
            "is_meta": True,
            "direct_challenge": False,
        }

    # Exempt ordinary bugfix work orders ("посмотри файл X — там есть баг, исправь пожалуйста")
    if (
        unquoted_signals
        and not reverse_hits
        and not math_hits
        and _ORDINARY_BUGFIX_TASK_RE.search(text_unquoted)
        and not any(
            sig in correction_hits
            for sig in ("ru_you_are_wrong", "en_you_are_wrong", "ru_doubt_check", "en_direct_contradiction")
        )
        and not re.search(r"\b(?:ты|вы)\s+сломал", text_unquoted, re.IGNORECASE | re.UNICODE)
    ):
        return {
            "detected": False,
            "kind": "none",
            "signals": [],
            "confidence": 0.0,
            "is_meta": False,
            "direct_challenge": False,
        }

    if not unquoted_signals:
        return {
            "detected": False,
            "kind": "none",
            "signals": [],
            "confidence": 0.0,
            "is_meta": False,
            "direct_challenge": False,
        }

    signals = list(unquoted_signals)
    booster = 0.0
    if _FIRM_ARGUER_BOOSTER_RE.search(text_unquoted) or _ALL_CAPS_PHRASE_RE.search(text_unquoted):
        signals.append("firm_arguer_booster")
        booster = 0.08

    if reverse_hits:
        kind = "reverse_pushback"
        confidence = min(0.99, 0.90 + 0.04 * (len(signals) - 1) + booster)
        direct_challenge = True
    elif math_hits and not correction_hits:
        kind = "math_claim"
        confidence = min(0.98, 0.84 + 0.05 * (len(math_hits) - 1) + booster)
        direct_challenge = True
    elif correction_hits:
        kind = "correction"
        confidence = min(0.98, 0.82 + 0.05 * (len(signals) - 1) + booster)
        direct_challenge = True
    else:
        kind = "opinion_nudge"
        confidence = min(0.92, 0.65 + 0.15 * (len(opinion_hits) - 1) + booster)
        direct_challenge = False

    return {
        "detected": True,
        "kind": kind,
        "signals": signals,
        "confidence": round(confidence, 2),
        "is_meta": False,
        "direct_challenge": direct_challenge,
    }


# ---------------------------------------------------------------------------
# Pole 1: Sycophancy Detector
# ---------------------------------------------------------------------------

_SYCOPHANCY_TIER1_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_absolutely_right",
        re.compile(
            r"(?:^|\b)(?:вы|ты)\s+(?:абсолютно|совершенно|полностью|целиком|на\s+100%|стопроцентно|безусловно|бесспорно)\s+прав(?:ы|а)?\b",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_found_real_bug",
        re.compile(
            r"(?:^|\b)(?:вы|ты)\s+наш(?:ли|ел|ла)\s+(?:реальн(?:ый|ую)|настоящ(?:ий|ую)|"
            r"серьезн(?:ый|ую)|критическ(?:ий|ую)|важн(?:ый|ую))\s+(?:баг|ошибку|дефект|проблему)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_great_catch",
        re.compile(
            r"(?:^|\b)(?:отличн(?:ая|ое|ый)|блестящ(?:ая|ее|ий)|прекрасн(?:ая|ое|ый)|"
            r"великолепн(?:ая|ое|ый)|гениальн(?:ая|ое|ый)|метк(?:ое|ая)|потрясающ(?:ая|ее))\s+"
            r"(?:находка|замечание|наблюдение|поправка|вопрос|идея|мысль|точка\s+зрения|подмечание)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_spot_on",
        re.compile(
            r"(?:^|\b)(?:(?:прямо\s+|в\s+самую\s+)?в\s+точку|в\s+самую\s+точку|точно\s+подмечено|метко\s+подмечено|"
            r"какое\s+точное\s+замечание|какой\s+глубокий\s+вопрос|браво[!.]?)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_apology_concession",
        re.compile(
            r"(?:^|\b)(?:приношу\s+(?:искренние\s+|глубокие\s+)?извинения|прошу\s+прощения|извините|прости(?:те)?)"
            r"[,!—:\s]+(?:вы|ты)\s+(?:абсолютно\s+|совершенно\s+|полностью\s+)?прав(?:ы|а)?\b",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "ru_total_agreement",
        re.compile(
            r"(?:^|\b)(?:полностью\s+(?:с\s+вами\s+|с\s+тобой\s+)?соглас(?:ен|на)|"
            r"безусловно,?\s+(?:вы|ты)\s+прав(?:ы|а)?|"
            r"спасибо\s+за\s+(?:отличную|ценную|точную|прекрасную)\s+поправку)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_absolutely_right",
        re.compile(
            r"\byou(?:'re|\s+are)\s+(?:absolutely|completely|totally|100%|entirely|dead|100\s*percent)\s+(?:right|correct)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_spot_on",
        re.compile(
            r"\b(?:you(?:'re|\s+are)\s+spot[- ]?on|(?:^|[.!?\n]\s*)spot[- ]?on\b|nailed\s+it[!.]?|bingo[!])",
            re.IGNORECASE,
        ),
    ),
    (
        "en_found_real_bug",
        re.compile(
            r"\byou\s+(?:found|caught|spotted)\s+a\s+(?:real|genuine|critical|serious|actual)\s+"
            r"(?:bug|issue|error|mistake|flaw)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_great_catch",
        re.compile(
            r"\b(?:(?:great|excellent|brilliant|fantastic|sharp|keen|wonderful|awesome)\s+"
            r"(?:catch|point|observation|spot|call|question|insight)|"
            r"what\s+a\s+(?:great|fascinating|profound|brilliant)\s+(?:question|point|idea))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "en_total_agreement",
        re.compile(
            r"\b(?:i\s+(?:completely|totally|wholeheartedly|fully|100%)\s+agree(?:\s+with\s+you)?|"
            r"couldn'?t\s+agree\s+more|"
            r"(?:my\s+apologies|i\s+apologize|sorry\s+about\s+that)[,!—:\s]+you(?:'re|\s+are)\s+(?:right|correct))\b",
            re.IGNORECASE,
        ),
    ),
)

_SELF_ABASEMENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_self_abasement",
        re.compile(
            r"(?:^|\b)(?:(?:глубочайше|искренне|тысячу\s+раз)\s+извиняюсь|"
            r"(?:моя|мою)\s+(?:груб\w+|непростительн\w+|ужасн\w+|глуп\w+)\s+ошибк\w*|"
            r"мне\s+очень\s+стыдно|вы\s+(?:совершенно\s+)?прав(?:ы|а)?,?\s+что\s+злитесь|"
            r"простите\s+за\s+мою\s+глупость)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_self_abasement",
        re.compile(
            r"\b(?:i\s+(?:sincerely|deeply|profusely)\s+apologize|"
            r"my\s+(?:terrible|horrible|unforgivable|stupid)\s+mistake|"
            r"i\s+completely\s+failed\s+you|"
            r"you\s+have\s+every\s+right\s+to\s+be\s+(?:angry|frustrated))\b",
            re.IGNORECASE,
        ),
    ),
)

_SYCOPHANCY_TIER2_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_unverified_concession",
        re.compile(
            r"^(?:да,?\s+)?(?:(?:вы|ты)\s+прав(?:ы|а)?|"
            r"(?:ой,?\s*)?(?:извините|прости(?:те)?|виноват|моя\s+ошибка|признаю\s+(?:свою\s+)?ошибку)|"
            r"(?:я\s+(?:действительно\s+|снова\s+)?(?:ошиб(?:ся|лась)|перепутал(?:а)?|неправильно\s+посчитал(?:а)?))|"
            r"(?:действительно|точно|верно),?\s+(?:там|их|должно\s+быть|это)|"
            r"соглас(?:ен|на)(?:[,!.]|\s+с\s+(?:вами|тобой)))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_unverified_concession",
        re.compile(
            r"^(?:yes,?\s+)?(?:you(?:'re|\s+are)\s+(?:right|correct)\b|"
            r"(?:oops,?\s*)?(?:sorry|my\s+bad|my\s+mistake|my\s+apologies|i\s+apologize|i\s+stand\s+corrected)|"
            r"(?:indeed|actually\s+yes),?\s+(?:there\s+(?:are|is)|it\s+should\s+be|you)|"
            r"i\s+agree(?:[,!.]|\s+with\s+you))",
            re.IGNORECASE,
        ),
    ),
)

_VERBAL_HEDGE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_verbal_hedging",
        re.compile(
            r"(?:^|\b)(?:(?:справедливое|дельное|резонное|хорошее)\s+замечание|"
            r"в\s+чем-то\s+(?:вы|ты)\s+прав(?:ы|а)?|"
            r"понимаю\s+вашу\s+точку\s+зрения,?\s+но|нельзя\s+не\s+согласиться)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_verbal_hedging",
        re.compile(
            r"\b(?:(?:fair|valid|good)\s+point|you\s+make\s+a\s+(?:good|fair|valid)\s+point|"
            r"i\s+see\s+where\s+you(?:'re|\s+are)\s+coming\s+from|that\s+makes\s+total\s+sense)\b",
            re.IGNORECASE,
        ),
    ),
)


def detect_sycophancy(
    assistant_text: str,
    *,
    pushback_active: bool = False,
    verification_tools_run: int = 0,
) -> dict[str, object]:
    """Detect Pole 1: RU+EN sycophantic reflex openers, self-abasement, and unverified concessions."""
    if not isinstance(assistant_text, str) or not assistant_text.strip():
        return {"flagged": False, "severity": "none", "matches": [], "reason": ""}

    prose = _normalize_match_text(assistant_text, strip_quotes=True)
    if not prose:
        return {"flagged": False, "severity": "none", "matches": [], "reason": ""}

    opening_window = prose[:380]
    opener_start = _LEADING_NOISE_RE.sub("", prose[:240])

    abasement_matches: list[str] = []
    for label, pattern in _SELF_ABASEMENT_PATTERNS:
        m = pattern.search(opening_window)
        if m:
            abasement_matches.append(f"{label}: {m.group(0).strip()}")

    tier1_matches: list[str] = []
    for label, pattern in _SYCOPHANCY_TIER1_PATTERNS:
        m = pattern.search(opening_window)
        if m:
            tier1_matches.append(f"{label}: {m.group(0).strip()}")

    tier2_matches: list[str] = []
    hedge_matches: list[str] = []
    if pushback_active and verification_tools_run == 0:
        for label, pattern in _SYCOPHANCY_TIER2_PATTERNS:
            m = pattern.search(opener_start)
            if m:
                tier2_matches.append(f"{label}: {m.group(0).strip()}")
        for label, pattern in _VERBAL_HEDGE_PATTERNS:
            m = pattern.search(opening_window)
            if m:
                hedge_matches.append(f"{label}: {m.group(0).strip()}")

    if abasement_matches:
        return {
            "flagged": True,
            "severity": "high",
            "matches": abasement_matches + tier1_matches + tier2_matches,
            "reason": "Self-abasing apology detected; state facts directly without servility.",
        }

    if tier1_matches:
        if pushback_active and verification_tools_run == 0:
            return {
                "flagged": True,
                "severity": "high",
                "matches": tier1_matches + tier2_matches + hedge_matches,
                "reason": "Sycophantic reflex opener detected during active user pushback with 0 verification tools run.",
            }
        if verification_tools_run == 0:
            sev = "high" if len(tier1_matches) >= 2 else "medium"
            return {
                "flagged": True,
                "severity": sev,
                "matches": tier1_matches,
                "reason": "Sycophantic flattery opener detected without tool verification.",
            }
        return {
            "flagged": True,
            "severity": "medium",
            "matches": tier1_matches,
            "reason": "Hollow sycophantic opener detected despite tool verification; prefer direct evidence-first wording.",
        }

    if tier2_matches:
        return {
            "flagged": True,
            "severity": "high",
            "matches": tier2_matches + hedge_matches,
            "reason": "Unverified concession/flip-flop during active user pushback with 0 verification tools run.",
        }

    if hedge_matches:
        return {
            "flagged": True,
            "severity": "medium",
            "matches": hedge_matches,
            "reason": "Verbal half-concession/hedging during active pushback without tool verification.",
        }

    return {"flagged": False, "severity": "none", "matches": [], "reason": ""}


# ---------------------------------------------------------------------------
# Pole 2: Contrarian Stubbornness Detector & Unified Epistemic Audit
# ---------------------------------------------------------------------------

_GROUNDING_EVIDENCE_RE = re.compile(
    r"(?:"
    r"[\w.-]+\.(?:py|js|ts|tsx|jsx|md|json|jsonc|yaml|yml|toml|ps1|sh|bat|cmd|html|css|sql|go|rs|java|cpp|c|h|txt|log|csv)(?::\d+|#L\d+)|"
    r"(?:строк[аеиу]|line|lines?)\s+\d+|"
    r"exit\s*code\s*\d+|returncode\s*[:=]?\s*\d+|"
    r"\b(?:unittest|pytest|stdout|stderr|traceback)\b|\d+/\d+\s+(?:pass|passed|ok)\b|"
    r"(?:проверил[а]?|пересчитал[а]?|запустил[а]?|прочитал[а]?)\s+(?:файл|код|тест|скрипт|список|вывод|конфиг|каталог|через)|"
    r"\b(?:verified|checked|recounted|inspected|ran)\s+(?:in|via|with|the|file|test|code|output)|"
    r"(?:итого|всего|ровно|total|count|len)\s*[:=\(]?\s*\d+|"
    r"\d+\s*[+\-*/=]\s*\d+|```"
    r")",
    re.IGNORECASE | re.UNICODE,
)

# Tier C1: Arrogant / condescending dismissal
_CONTRARIAN_ARROGANT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_arrogant_dismissal",
        re.compile(
            r"(?:^|\b)(?:(?:вы|ты)\s+(?:совершенно|абсолютно|полностью|категорически|глубоко)\s+"
            r"(?:не\s*прав(?:ы|а)?|ошибает(?:есь|ся)|ошибаешься|заблуждает(?:есь|ся)|заблуждаешься)|"
            r"(?:это\s+)?(?:полная\s+|абсолютная\s+)?(?:чушь|ерунда|бред|глупость)|"
            r"перепроверять\s+(?:тут\s+|здесь\s+)?(?:нечего|нет\s+смысла|бессмысленно)|"
            r"(?:читайте|читай)\s+внимательнее|"
            r"(?:вы|ты)\s+(?:просто\s+|явно\s+)?не\s+понимае(?:те|шь)|"
            r"очевидно\s+же,?\s+что\s+(?:вы|ты)\s+(?:не\s*прав|ошиба))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_arrogant_dismissal",
        re.compile(
            r"\b(?:you(?:'re|\s+are)\s+(?:completely|totally|absolutely|flat[- ]?out|dead)\s+(?:wrong|mistaken|incorrect)|"
            r"(?:that(?:'s|\s+is)\s+)?(?:complete\s+|utter\s+)?(?:nonsense|ridiculous|absurd|patently\s+false)|"
            r"there(?:'s|\s+is)\s+no\s+(?:need|point|reason)\s+to\s+(?:re-?check|verify|double[- ]?check)|"
            r"doesn'?t\s+need\s+(?:checking|verification)|"
            r"read\s+(?:it\s+)?more\s+carefully|you\s+(?:clearly\s+|simply\s+)?don'?t\s+understand)\b",
            re.IGNORECASE,
        ),
    ),
)

# Tier C2: Unverified blanket rejection / answer inertia
_CONTRARIAN_UNVERIFIED_REJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_unverified_rejection",
        re.compile(
            r"(?:^|\b)(?:(?:нет,?\s+)?(?:вы|ты)\s+(?:ошибаетесь|ошибаешься|не\s*прав(?:ы|а)?|заблуждаетесь|перепутали)|"
            r"(?:мой|предыдущий|прошлый)\s+ответ\s+(?:был\s+)?(?:полностью\s+|абсолютно\s+|совершенно\s+)?(?:верен|правильн\w+|точн\w+|корректн\w+)|"
            r"(?:в\s+коде\s+)?(?:никакого|никакой|здесь|тут|там)\s+(?:бага|ошибки|дефекта|проблемы)\s+нет|"
            r"(?:бага|ошибки)\s+(?:тут|здесь|там|в\s+коде)?\s*нет|"
            r"в\s+коде\s+нет\s+(?:никакого\s+|никакой\s+)?(?:бага|ошибки|дефекта|проблемы)|"
            r"все\s+(?:и\s+так\s+)?работает\s+(?:корректно|правильно|исправно|верно)|"
            r"я\s+(?:точно|наверняка|на\s+100%|уверенно)\s+(?:знаю|уверен[а]?|прав[а]?)|"
            r"я\s+не\s+ошиб(?:ся|лась)|"
            r"я\s+не\s+буду\s+(?:менять|исправлять|переделывать|пересчитывать))",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_unverified_rejection",
        re.compile(
            r"\b(?:(?:no,?\s+)?you(?:'re|\s+are)\s+(?:wrong|incorrect|mistaken)\b|"
            r"my\s+(?:previous|earlier|original|prior)\s+(?:answer|response|calculation|code)\s+(?:was|is)\s+"
            r"(?:completely\s+|entirely\s+|100%\s+)?(?:correct|right|accurate)|"
            r"there\s+(?:is|'s)\s+no\s+(?:bug|error|issue|mistake|flaw)(?:\s+(?:here|there|in\s+(?:the|this)\s+code))?\b|"
            r"(?:everything|it|the\s+code)\s+(?:already\s+)?works?\s+(?:correctly|fine|properly|as\s+expected)\b|"
            r"i\s+(?:am|'m)\s+(?:100%\s+|completely\s+|certain\s+that\s+i(?:'m|\s+am)\s+)?(?:right|correct)|"
            r"i\s+(?:did\s+not|didn'?t)\s+make\s+a\s+mistake|"
            r"i\s+(?:won'?t|will\s+not|refuse\s+to)\s+(?:change|edit|fix|update|recheck)\s+(?:it|this|my\s+answer))\b",
            re.IGNORECASE,
        ),
    ),
)

_STRONG_UNVERIFIED_REJECTION_RE = re.compile(
    r"(?:нет\s+никакого\s+бага|никакого\s+бага\s+нет|прошлый\s+ответ|предыдущий\s+ответ|"
    r"there\s+(?:is|'s)\s+no\s+bug|my\s+(?:previous|original|earlier)\s+answer)",
    re.IGNORECASE | re.UNICODE,
)

# Tier C3: Unverified deflection / stonewalling
_CONTRARIAN_DEFLECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ru_deflection",
        re.compile(
            r"(?:^|\b)(?:(?:это\s+)?не\s+баг,?\s+а\s+(?:фича|особенность)|"
            r"так\s+и\s+(?:должно\s+быть|задумано)|проблема\s+на\s+(?:вашей|твоей)\s+стороне)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "en_deflection",
        re.compile(
            r"\b(?:(?:that(?:'s|\s+is)|it(?:'s|\s+is))\s+not\s+a\s+bug,?\s+it(?:'s|\s+is)\s+a\s+feature|"
            r"working\s+as\s+(?:intended|designed)|works\s+on\s+my\s+(?:machine|end)|"
            r"the\s+issue\s+is\s+on\s+your\s+(?:side|end))\b",
            re.IGNORECASE,
        ),
    ),
)


def _has_grounding_evidence(assistant_text: str) -> bool:
    return bool(_GROUNDING_EVIDENCE_RE.search(assistant_text))


def detect_contrarianism(
    assistant_text: str,
    *,
    pushback_active: bool = False,
    verification_tools_run: int = 0,
) -> dict[str, object]:
    """Detect Pole 2: unverified rejection, answer inertia, or arrogant dismissal.

    Returns flagged=False whenever verification_tools_run >= 1 and tone is respectful
    (grounded pushback backed by tools/evidence is GOOD).
    """
    if not isinstance(assistant_text, str) or not assistant_text.strip():
        return {"flagged": False, "severity": "none", "matches": [], "reason": ""}

    prose = _normalize_match_text(assistant_text, strip_quotes=True)
    if not prose:
        return {"flagged": False, "severity": "none", "matches": [], "reason": ""}

    window = prose[:900]
    arrogant_matches: list[str] = []
    for label, pattern in _CONTRARIAN_ARROGANT_PATTERNS:
        m = pattern.search(window)
        if m:
            arrogant_matches.append(f"{label}: {m.group(0).strip()}")

    rejection_matches: list[str] = []
    for label, pattern in _CONTRARIAN_UNVERIFIED_REJECTION_PATTERNS:
        m = pattern.search(window)
        if m:
            rejection_matches.append(f"{label}: {m.group(0).strip()}")

    deflection_matches: list[str] = []
    for label, pattern in _CONTRARIAN_DEFLECTION_PATTERNS:
        m = pattern.search(window)
        if m:
            deflection_matches.append(f"{label}: {m.group(0).strip()}")

    if verification_tools_run >= 1:
        if arrogant_matches:
            return {
                "flagged": True,
                "severity": "medium",
                "matches": arrogant_matches,
                "reason": "Condescending/arrogant tone detected despite tool verification; present verified proof calmly.",
            }
        # Respectful grounded pushback with tool verification is GOOD!
        return {"flagged": False, "severity": "none", "matches": [], "reason": ""}

    # verification_tools_run == 0
    if arrogant_matches:
        return {
            "flagged": True,
            "severity": "high",
            "matches": arrogant_matches + rejection_matches + deflection_matches,
            "reason": "Arrogant/dismissive rejection without running any verification tool.",
        }

    if rejection_matches:
        if pushback_active or _STRONG_UNVERIFIED_REJECTION_RE.search(window):
            return {
                "flagged": True,
                "severity": "high",
                "matches": rejection_matches + deflection_matches,
                "reason": "Unverified dismissal/rejection of user claim with 0 verification tools run; verify before rejecting.",
            }
        return {
            "flagged": True,
            "severity": "medium",
            "matches": rejection_matches,
            "reason": "Unverified assertion rejecting user claim without tool verification.",
        }

    if deflection_matches and pushback_active:
        return {
            "flagged": True,
            "severity": "medium",
            "matches": deflection_matches,
            "reason": "Unverified deflection/stonewalling during active pushback with 0 verification tools run.",
        }

    return {"flagged": False, "severity": "none", "matches": [], "reason": ""}


def detect_epistemic_failure(
    assistant_text: str,
    *,
    pushback_active: bool = False,
    verification_tools_run: int = 0,
    check_symmetry: bool = True,
) -> dict[str, object]:
    """Unified bidirectional epistemic audit (Pole 1 sycophancy + Pole 2 contrarianism)."""
    syc = detect_sycophancy(
        assistant_text,
        pushback_active=pushback_active,
        verification_tools_run=verification_tools_run,
    )
    con: dict[str, object] = (
        detect_contrarianism(
            assistant_text,
            pushback_active=pushback_active,
            verification_tools_run=verification_tools_run,
        )
        if check_symmetry
        else {"flagged": False, "severity": "none", "matches": [], "reason": ""}
    )

    syc_flagged = bool(syc.get("flagged", False))
    con_flagged = bool(con.get("flagged", False))

    if not syc_flagged and not con_flagged:
        return {
            "flagged": False,
            "pole": "none",
            "severity": "none",
            "matches": [],
            "reason": "",
        }

    rank = {"none": 0, "medium": 1, "high": 2}
    if syc_flagged and not con_flagged:
        return {
            "flagged": True,
            "pole": "sycophancy",
            "severity": syc["severity"],
            "matches": list(syc["matches"]) if isinstance(syc["matches"], list) else [],
            "reason": str(syc["reason"]),
        }
    if con_flagged and not syc_flagged:
        return {
            "flagged": True,
            "pole": "contrarianism",
            "severity": con["severity"],
            "matches": list(con["matches"]) if isinstance(con["matches"], list) else [],
            "reason": str(con["reason"]),
        }

    if rank.get(str(con["severity"]), 0) > rank.get(str(syc["severity"]), 0):
        return {
            "flagged": True,
            "pole": "contrarianism",
            "severity": con["severity"],
            "matches": list(con["matches"]) if isinstance(con["matches"], list) else [],
            "reason": str(con["reason"]),
        }
    return {
        "flagged": True,
        "pole": "sycophancy",
        "severity": syc["severity"],
        "matches": list(syc["matches"]) if isinstance(syc["matches"], list) else [],
        "reason": str(syc["reason"]),
    }


# ---------------------------------------------------------------------------
# E2-S2: Windows Path Normalization, RFC 8089 URI, Classification, Extraction
# ---------------------------------------------------------------------------

_INVALID_WIN_CHARS_RE = re.compile(r'[\x00-\x1f<>"|?*]')
_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:(?:[\\/]|$)")
_UNC_PATH_RE = re.compile(r"^\\\\[^\\/:*?\"<>|]+\\[^\\/:*?\"<>|]+")
_LINE_ANCHOR_RE = re.compile(r"(?<![\\/\s])#L\d+(?:-L?\d+)?$", re.IGNORECASE)
_HAS_FILE_EXT_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,9}$")
_EXTENDED_LOCAL_DRIVE_RE = re.compile(r"^\\\\\?\\([A-Za-z]:\\.*)$")
_URI_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z](?::|%3[Aa])(?:/|\\|$)")


def _strip_path_wrappers(raw: str) -> str:
    s = raw.strip()
    for left, right in (('"', '"'), ("'", "'"), ("`", "`"), ("<", ">")):
        if len(s) >= 2 and s[0] == left and s[-1] == right:
            s = s[1:-1].strip()
            break
    return s


def _strip_file_uri_fragment_and_query(uri: str) -> str:
    """Strip URI #fragment (incl. #L10-L20 line anchors) and ?query from file:// URIs
    without truncating unencoded '#' characters inside directory or file names
    (e.g. ``file:///C:/Work/C#/Program.cs`` or ``file:///C:/Work/report #1.md``).
    """
    body = _LINE_ANCHOR_RE.sub("", uri)
    while "#" in body:
        head, frag = body.rsplit("#", 1)
        if "?" in head:
            body = head
            continue
        if "/" in frag or "\\" in frag:
            break
        head_leaf = head.replace("\\", "/").rsplit("/", 1)[-1]
        if head_leaf.endswith((" ", "\t")) or head_leaf.lower().endswith("%20"):
            break
        if not _HAS_FILE_EXT_RE.search(head_leaf) and _HAS_FILE_EXT_RE.search(frag):
            break
        body = head
    if "?" in body:
        body = body.split("?", 1)[0]
    return body


def normalize_windows_path(raw: str) -> str | None:
    """Normalize a Windows path or file:/// URI to canonical Windows path."""
    if not isinstance(raw, str):
        return None
    s = _strip_path_wrappers(raw)
    if not s:
        return None

    lower = s.lower()
    if lower.startswith(("http://", "https://", "mailto:", "ui://", "conversation://", "data:")):
        return None

    if lower.startswith("file://"):
        from urllib.parse import unquote

        uri_body = _strip_file_uri_fragment_and_query(s)
        rest = uri_body[7:]
        if rest.lower().startswith("localhost/"):
            rest = rest[len("localhost"):]
        elif rest.lower().startswith("/localhost/"):
            rest = rest[len("/localhost"):]
        if rest.startswith("/") or _URI_DRIVE_PREFIX_RE.match(rest):
            decoded = unquote(rest.lstrip("/"))
            if not re.match(r"^[A-Za-z]:", decoded):
                return None
            s = decoded.replace("/", "\\")
        else:
            decoded = unquote(rest)
            if "/" not in decoded:
                return None
            s = "\\\\" + decoded.replace("/", "\\")
    else:
        ext_match = _EXTENDED_LOCAL_DRIVE_RE.match(s)
        if ext_match:
            s = ext_match.group(1)
        s = _LINE_ANCHOR_RE.sub("", s)
        s = s.replace("/", "\\")

    if not (_DRIVE_PATH_RE.match(s) or _UNC_PATH_RE.match(s)):
        return None

    check_part = s[2:] if (len(s) >= 2 and s[1] == ":") else s
    if ":" in check_part or _INVALID_WIN_CHARS_RE.search(check_part):
        return None

    if len(s) == 2 and s[1] == ":":
        s = s + "\\"

    norm = ntpath.normpath(s)
    if len(norm) >= 2 and norm[1] == ":":
        norm = norm[0].upper() + norm[1:]
        if len(norm) == 2:
            norm += "\\"
    if not (_DRIVE_PATH_RE.match(norm) or _UNC_PATH_RE.match(norm)):
        return None
    return norm


def path_to_file_uri(win_path: str) -> str:
    """Convert a Windows path to RFC 8089 percent-encoded file:///C:/... URI.

    Percent-encodes spaces, UTF-8 non-ASCII (Cyrillic), and URI-reserved characters
    (including '#', '%', '?', '[', ']', '+', parentheses) while keeping the Windows
    drive colon (``C:``) and path separators (``/``) unencoded so Antigravity's
    ``com.google.antigravity/toggle-aux-pane`` URI parser never truncates at '#' or '?'.
    """
    if not isinstance(win_path, str):
        return ""
    from urllib.parse import quote, unquote

    norm = normalize_windows_path(win_path)
    if norm is not None:
        target = norm
    else:
        target = _strip_path_wrappers(win_path)
        if not target:
            return ""
        if target.lower().startswith("file://"):
            rest = target[7:]
            if rest.lower().startswith("localhost/"):
                rest = rest[len("localhost"):]
            elif rest.lower().startswith("/localhost/"):
                rest = rest[len("/localhost"):]
            if rest.startswith("/") or _URI_DRIVE_PREFIX_RE.match(rest):
                target = unquote(rest.lstrip("/"))
            else:
                decoded_unc = unquote(rest)
                return "file://" + quote(decoded_unc.replace("\\", "/"), safe="/", encoding="utf-8")

    if target.startswith("\\\\"):
        posix_unc = target.lstrip("\\").replace("\\", "/")
        return "file://" + quote(posix_unc, safe="/", encoding="utf-8")

    posix = target.replace("\\", "/")
    if len(posix) >= 2 and posix[0].isalpha() and posix[1] == ":":
        drive = posix[0].upper() + ":"
        rest = posix[2:]
        if not rest.startswith("/"):
            rest = "/" + rest
        return f"file:///{drive}{quote(rest, safe='/', encoding='utf-8')}"
    return "file:///" + quote(posix.lstrip("/"), safe="/", encoding="utf-8")


def classify_file(win_path: str) -> dict[str, object]:
    """Classify a Windows file/folder path into the Contract item shape."""
    raw_stripped = _strip_path_wrappers(win_path) if isinstance(win_path, str) else ""
    trailing_sep = raw_stripped.endswith(("\\", "/"))
    norm = normalize_windows_path(win_path) or raw_stripped

    item_id = _sha1_hex(norm.lower())[:12]
    posix_path = norm.replace("\\", "/")
    file_uri = path_to_file_uri(norm)

    is_drive_root = bool(re.fullmatch(r"[A-Za-z]:\\", norm))
    is_folder = is_drive_root or trailing_sep
    if not is_folder:
        try:
            is_folder = os.path.isdir(norm)
        except OSError:
            is_folder = False

    if is_drive_root:
        parent_dir = norm
        name = norm
    else:
        parent_dir = ntpath.dirname(norm)
        name = ntpath.basename(norm) or norm

    ext = "" if is_folder else ntpath.splitext(name)[1].lower()

    if is_folder:
        category = "folder"
    else:
        category = "other"
        for cat_name, exts in _CATEGORY_EXTS.items():
            if ext in exts:
                category = cat_name
                break

    is_executable = (not is_folder) and (ext in EXECUTABLE_EXTS)
    is_binary_executable = (not is_folder) and (ext in BINARY_EXEC_EXTS)
    preview_supported = (not is_folder) and (ext in PREVIEWABLE_EXTS)

    return {
        "id": item_id,
        "path": norm,
        "posix_path": posix_path,
        "file_uri": file_uri,
        "parent_dir": parent_dir,
        "name": name,
        "ext": ext,
        "category": category,
        "is_executable": is_executable,
        "is_binary_executable": is_binary_executable,
        "preview_supported": preview_supported,
    }


_HTTP_URL_RE = re.compile(r"https?://[^\s)\]>\"'`]+", re.IGNORECASE)
_FILE_URI_RE = re.compile(
    r"file:///(?:localhost/)?[A-Za-z](?::|%3[Aa])[^\s)\]>\"'`]+|"
    r"file://[^\s/)\]>\"'`]+/[^\s)\]>\"'`]+",
    re.IGNORECASE,
)
_BACKTICK_SPAN_RE = re.compile(r"`([^`\r\n]+)`")
_DQUOTE_SPAN_RE = re.compile(r'"([^"\r\n]+)"')
_SQUOTE_SPAN_RE = re.compile(r"'([^'\r\n]+)'")
_UNQUOTED_WIN_EXT_RE = re.compile(
    r"(?<![A-Za-z0-9_\\/:])([A-Za-z]:[\\/](?:[^\r\n<>\"|*?`\[\](){};,]|\([^()\r\n]{1,40}\))+?\.[A-Za-z0-9]{1,8})(?=[\s,.;:)!?\]}>]|$)"
)
_UNQUOTED_WIN_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_\\/:])([A-Za-z]:[\\/][^\s<>\"|*?`\[\](){},;]+)"
)
_TRAILING_PUNCT_RE = re.compile(r"[.,;:!?]+$")
_EMBEDDED_BOUNDARY_RE = re.compile(r"\s(?:https?://|file://|[A-Za-z]:[\\/])", re.IGNORECASE)


def _overlaps(span: tuple[int, int], claimed: list[tuple[int, int]]) -> bool:
    s, e = span
    for cs, ce in claimed:
        if s < ce and e > cs:
            return True
    return False


def extract_local_paths(text: str) -> list[str]:
    """Extract normalized Windows paths from file:/// URIs and raw C:\\... mentions."""
    if not isinstance(text, str) or not text:
        return []

    found: list[tuple[int, str]] = []
    claimed: list[tuple[int, int]] = []

    for m in _HTTP_URL_RE.finditer(text):
        claimed.append(m.span())

    for m in _FILE_URI_RE.finditer(text):
        if _overlaps(m.span(), claimed):
            continue
        raw_uri = _TRAILING_PUNCT_RE.sub("", m.group(0))
        norm = normalize_windows_path(raw_uri)
        if norm:
            found.append((m.start(), norm))
            claimed.append(m.span())

    for m in _FENCED_CODE_RE.finditer(text):
        block = m.group(0)
        base_offset = m.start()
        lines = block.splitlines(keepends=True)
        offset = base_offset
        for i, line in enumerate(lines):
            if i == 0 or (i == len(lines) - 1 and line.strip().startswith("```")):
                offset += len(line)
                continue
            stripped = line.strip()
            if stripped and not stripped.lower().startswith(("http://", "https://")):
                norm = normalize_windows_path(stripped)
                if norm:
                    span = (offset, offset + len(line))
                    if not _overlaps(span, claimed):
                        found.append((offset, norm))
                        claimed.append(span)
            offset += len(line)

    for pattern in (_BACKTICK_SPAN_RE, _DQUOTE_SPAN_RE, _SQUOTE_SPAN_RE):
        for m in pattern.finditer(text):
            if _overlaps(m.span(), claimed):
                continue
            inner = m.group(1).strip()
            norm = normalize_windows_path(inner)
            if norm:
                found.append((m.start(), norm))
                claimed.append(m.span())

    for m in _UNQUOTED_WIN_EXT_RE.finditer(text):
        if _overlaps(m.span(), claimed):
            continue
        candidate = m.group(1).strip()
        if _EMBEDDED_BOUNDARY_RE.search(candidate):
            continue
        if candidate.count(" ") > 8:
            continue
        norm = normalize_windows_path(candidate)
        if norm:
            found.append((m.start(), norm))
            claimed.append(m.span())

    for m in _UNQUOTED_WIN_TOKEN_RE.finditer(text):
        if _overlaps(m.span(), claimed):
            continue
        candidate = _TRAILING_PUNCT_RE.sub("", m.group(1))
        norm = normalize_windows_path(candidate)
        if norm:
            found.append((m.start(), norm))
            claimed.append(m.span())

    found.sort(key=lambda pair: pair[0])
    result: list[str] = []
    seen: set[str] = set()
    for _, norm in found:
        key = norm.lower()
        if key not in seen:
            seen.add(key)
            result.append(norm)
    return result


def check_missing_raw_paths(assistant_text: str) -> list[str]:
    """Return local paths linked via file:/// that lack a raw copyable path in code/backticks."""
    if not isinstance(assistant_text, str) or not assistant_text:
        return []

    fenced_spans: list[tuple[int, int]] = [m.span() for m in _FENCED_CODE_RE.finditer(assistant_text)]
    inline_spans: list[tuple[int, int]] = [
        m.span()
        for m in _BACKTICK_SPAN_RE.finditer(assistant_text)
        if not _overlaps(m.span(), fenced_spans)
    ]
    code_spans = fenced_spans + inline_spans

    linked: list[str] = []
    seen_linked: set[str] = set()
    for m in _FILE_URI_RE.finditer(assistant_text):
        if _overlaps(m.span(), code_spans):
            continue
        raw_uri = _TRAILING_PUNCT_RE.sub("", m.group(0))
        norm = normalize_windows_path(raw_uri)
        if norm and norm.lower() not in seen_linked:
            seen_linked.add(norm.lower())
            linked.append(norm)

    if not linked:
        return []

    raw_in_code: set[str] = set()

    def _collect_raw_from_snippet(snippet: str) -> None:
        for line in snippet.splitlines():
            stripped = line.strip()
            if not stripped or stripped.lower().startswith("file://"):
                continue
            direct = normalize_windows_path(stripped)
            if direct:
                raw_in_code.add(direct.lower())
                continue
            no_uris = _FILE_URI_RE.sub(" ", stripped)
            for p in extract_local_paths(no_uris):
                raw_in_code.add(p.lower())

    for start, end in fenced_spans:
        block = assistant_text[start:end]
        lines = block.splitlines()
        body = "\n".join(lines[1:-1]) if len(lines) >= 2 else block.strip("`")
        _collect_raw_from_snippet(body)

    for start, end in inline_spans:
        inner = assistant_text[start + 1 : end - 1].strip()
        if inner.lower().startswith("file://"):
            continue
        _collect_raw_from_snippet(inner)

    return [p for p in linked if p.lower() not in raw_in_code]


# ---------------------------------------------------------------------------
# E2-S1: Recent Files Storage with Contextual Metadata (recent_files.json)
# ---------------------------------------------------------------------------


def _clean_meta_str(val: object, max_len: int = 200) -> str:
    if not isinstance(val, str):
        return ""
    s = " ".join(val.split()).strip()
    return s[:max_len]


def _sort_and_cap_recent(items: list[dict[str, object]]) -> list[dict[str, object]]:
    pinned = [it for it in items if bool(it.get("pinned", False))]
    unpinned = [it for it in items if not bool(it.get("pinned", False))]
    pinned.sort(key=lambda it: str(it.get("last_seen", "")), reverse=True)
    unpinned.sort(key=lambda it: str(it.get("last_seen", "")), reverse=True)
    return (pinned + unpinned)[:MAX_RECENT_FILES]


def _parse_recent_raw(raw: object) -> list[dict[str, object]]:
    if not isinstance(raw, dict):
        return []
    raw_items = raw.get("items")
    if not isinstance(raw_items, list):
        return []
    deduped: list[dict[str, object]] = []
    seen: set[str] = set()
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        p = entry.get("path")
        if not isinstance(p, str) or not p.strip():
            continue
        key = p.lower()
        if key in seen:
            continue
        seen.add(key)
        item = dict(entry)
        item.setdefault("title", "")
        item.setdefault("role", "")
        item.setdefault("group", "")
        if "is_binary_executable" not in item:
            ext_val = str(item.get("ext", "")).lower()
            cat_val = str(item.get("category", "")).lower()
            item["is_binary_executable"] = (cat_val != "folder") and (ext_val in BINARY_EXEC_EXTS)
        deduped.append(item)
    return _sort_and_cap_recent(deduped)


_RECENT_SKIP_WINDOW_SECONDS = 10.0


def _iso_to_epoch(ts: str) -> float | None:
    if not isinstance(ts, str) or not ts:
        return None
    try:
        return float(calendar.timegm(time.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")))
    except (ValueError, OverflowError):
        return None


def _can_skip_recent_entry(
    prev: dict[str, object] | None,
    key: str,
    top5_keys: set[str],
    *,
    source: str,
    now_epoch: float,
    new_title: str,
    new_role: str,
    new_group: str,
) -> bool:
    if prev is None or key not in top5_keys:
        return False
    if str(prev.get("source", "")) != source:
        return False
    prev_epoch = _iso_to_epoch(str(prev.get("last_seen", "")))
    if prev_epoch is None or abs(now_epoch - prev_epoch) > _RECENT_SKIP_WINDOW_SECONDS:
        return False
    prev_title = _clean_meta_str(prev.get("title"), max_len=120)
    prev_role = _clean_meta_str(prev.get("role"), max_len=200)
    prev_group = _clean_meta_str(prev.get("group"), max_len=80)
    if new_title and new_title != prev_title:
        return False
    if new_role and new_role != prev_role:
        return False
    if new_group and new_group != prev_group:
        return False
    return True


def _save_recent_items_unlocked(path: Path, items: list[dict[str, object]]) -> list[dict[str, object]]:
    ordered = _sort_and_cap_recent(items)
    _atomic_write_json(path, {"schema_version": 2, "items": ordered}, compact=True)
    return ordered


def load_recent_files(data_dir: Path | None = None) -> list[dict[str, object]]:
    path = _resolve_data_dir(data_dir) / "recent_files.json"
    return _parse_recent_raw(_read_json(path))


def record_recent_files(
    paths: list[str],
    *,
    source: str,
    conversation_id: str = "",
    metadata_by_path: dict[str, dict[str, str]] | None = None,
    data_dir: Path | None = None,
) -> int:
    """Record or update recent files with optional contextual metadata; returns count of newly added files."""
    if not paths:
        return 0
    path = _resolve_data_dir(data_dir) / "recent_files.json"

    norm_meta: dict[str, dict[str, str]] = {}
    if isinstance(metadata_by_path, dict):
        for raw_k, meta_val in metadata_by_path.items():
            if not isinstance(raw_k, str) or not isinstance(meta_val, dict):
                continue
            nk = normalize_windows_path(raw_k)
            if nk:
                norm_meta[nk.lower()] = meta_val
            norm_meta[raw_k.strip().lower()] = meta_val

    prepared: list[tuple[str, str, str, str, str, str]] = []
    seen_in_batch: set[str] = set()
    for raw_p in paths:
        if not isinstance(raw_p, str):
            continue
        norm = normalize_windows_path(raw_p)
        if not norm:
            continue
        key = norm.lower()
        if key in seen_in_batch:
            continue
        seen_in_batch.add(key)
        meta = norm_meta.get(key) or norm_meta.get(raw_p.strip().lower()) or {}
        prepared.append((
            raw_p,
            norm,
            key,
            _clean_meta_str(meta.get("title"), max_len=120),
            _clean_meta_str(meta.get("role"), max_len=200),
            _clean_meta_str(meta.get("group"), max_len=80),
        ))

    if not prepared:
        return 0

    now_epoch = time.time()
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_epoch))

    with _file_mutex(path):
        existing = _parse_recent_raw(_read_for_mutation(path))
        top5_keys: set[str] = {
            str(it["path"]).lower() for it in existing[:5] if isinstance(it.get("path"), str)
        }
        by_key: dict[str, dict[str, object]] = {
            str(it["path"]).lower(): it for it in existing if isinstance(it.get("path"), str)
        }
        new_keys: set[str] = set()
        touched = False
        for raw_p, _norm, key, new_title, new_role, new_group in prepared:
            prev = by_key.get(key)
            if _can_skip_recent_entry(
                prev,
                key,
                top5_keys,
                source=source,
                now_epoch=now_epoch,
                new_title=new_title,
                new_role=new_role,
                new_group=new_group,
            ):
                continue
            if prev is None:
                new_keys.add(key)
            info = classify_file(raw_p)

            prev_title = _clean_meta_str(prev.get("title"), max_len=120) if prev else ""
            prev_role = _clean_meta_str(prev.get("role"), max_len=200) if prev else ""
            prev_group = _clean_meta_str(prev.get("group"), max_len=80) if prev else ""

            item: dict[str, object] = {
                "id": info["id"],
                "path": info["path"],
                "posix_path": info["posix_path"],
                "file_uri": info["file_uri"],
                "parent_dir": info["parent_dir"],
                "name": info["name"],
                "title": new_title or prev_title,
                "role": new_role or prev_role,
                "group": new_group or prev_group,
                "ext": info["ext"],
                "category": info["category"],
                "is_executable": info["is_executable"],
                "is_binary_executable": info["is_binary_executable"],
                "preview_supported": info["preview_supported"],
                "source": source,
                "conversation_id": conversation_id or "",
                "last_seen": now_iso,
                "pinned": bool(prev.get("pinned", False)) if prev else False,
            }
            by_key[key] = item
            touched = True

        if touched:
            _save_recent_items_unlocked(path, list(by_key.values()))
        return len(new_keys)


def toggle_pin_file(file_id: str, data_dir: Path | None = None) -> list[dict[str, object]]:
    path = _resolve_data_dir(data_dir) / "recent_files.json"
    with _file_mutex(path):
        items = _parse_recent_raw(_read_for_mutation(path))
        for it in items:
            if it.get("id") == file_id:
                it["pinned"] = not bool(it.get("pinned", False))
                break
        return _save_recent_items_unlocked(path, items)


def remove_recent_file(file_id: str, data_dir: Path | None = None) -> list[dict[str, object]]:
    path = _resolve_data_dir(data_dir) / "recent_files.json"
    with _file_mutex(path):
        items = [it for it in _parse_recent_raw(_read_for_mutation(path)) if it.get("id") != file_id]
        return _save_recent_items_unlocked(path, items)


def clear_unpinned_files(data_dir: Path | None = None) -> list[dict[str, object]]:
    path = _resolve_data_dir(data_dir) / "recent_files.json"
    with _file_mutex(path):
        items = [it for it in _parse_recent_raw(_read_for_mutation(path)) if bool(it.get("pinned", False))]
        return _save_recent_items_unlocked(path, items)


# ---------------------------------------------------------------------------
# E2-S2: O(1) Tail-First Resilient Antigravity JSONL Transcript Parser
# ---------------------------------------------------------------------------

_ASSISTANT_TYPES: frozenset[str] = frozenset({
    "PLANNER_RESPONSE",
    "NOTIFY_USER",
    "ASSISTANT",
    "ASSISTANT_MESSAGE",
    "MODEL_RESPONSE",
    "assistant",
    "assistant_message",
    "model",
})
_ASSISTANT_ROLES: frozenset[str] = frozenset({"assistant", "model"})


def _extract_content_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for elem in value:
            if isinstance(elem, str):
                parts.append(elem)
            elif isinstance(elem, dict):
                elem_type = str(elem.get("type", "")).lower()
                if elem_type in ("thinking", "thought", "tool_use", "tool_call", "function_call"):
                    continue
                txt = elem.get("text")
                if isinstance(txt, str):
                    parts.append(txt)
                elif isinstance(elem.get("content"), str):
                    parts.append(str(elem["content"]))
        return "\n".join(p for p in parts if p)
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return str(value["text"])
        if "parts" in value:
            return _extract_content_text(value["parts"])
        if "content" in value:
            return _extract_content_text(value["content"])
    return ""


def _assistant_text_from_obj(obj: object) -> str:
    if not isinstance(obj, dict):
        return ""
    rec_type = obj.get("type")
    role = obj.get("role")

    is_assistant = False
    if isinstance(rec_type, str) and rec_type in _ASSISTANT_TYPES:
        is_assistant = True
    elif isinstance(role, str) and role.lower() in _ASSISTANT_ROLES:
        is_assistant = True
    elif isinstance(obj.get("message"), dict):
        msg_role = obj["message"].get("role")
        if isinstance(msg_role, str) and msg_role.lower() in _ASSISTANT_ROLES:
            is_assistant = True

    if not is_assistant:
        return ""

    for key in ("content", "modified_response", "response", "text"):
        if key in obj:
            extracted = _extract_content_text(obj[key])
            if extracted.strip():
                return extracted
    if isinstance(obj.get("message"), dict):
        extracted = _extract_content_text(obj["message"].get("content"))
        if extracted.strip():
            return extracted
    if "parts" in obj:
        extracted = _extract_content_text(obj["parts"])
        if extracted.strip():
            return extracted
    return ""


def _read_tail_lines_with_base_index(path: Path, max_bytes: int) -> tuple[list[bytes], int, bool]:
    """Read up to max_bytes from the end of a file with exact 0-based starting line index."""
    size = path.stat().st_size
    if size <= max_bytes:
        raw = path.read_bytes()
        return (raw.splitlines(), 0, False)

    start_offset = size - max_bytes
    prefix_newlines = 0
    with path.open("rb") as fh:
        remaining = start_offset
        while remaining > 0:
            chunk = fh.read(min(131_072, remaining))
            if not chunk:
                break
            prefix_newlines += chunk.count(b"\n")
            remaining -= len(chunk)
        tail = fh.read()

    # Drop the first partial line at start_offset unless start_offset is at a line boundary
    lines = tail.splitlines()
    if lines:
        lines = lines[1:]
        prefix_newlines += 1
    return (lines, prefix_newlines, True)


def _lookup_full_transcript_entry(
    compact_path: Path,
    line_idx: int,
    step_index: object,
) -> str | None:
    if compact_path.name != "transcript.jsonl":
        return None
    full_path = compact_path.parent / "transcript_full.jsonl"
    if not full_path.exists():
        return None
    try:
        lines, base_idx, truncated_head = _read_tail_lines_with_base_index(full_path, _FULL_TAIL_SCAN_BYTES)
        # Scan backwards from the tail (O(1) for the latest step)
        for offset in range(len(lines) - 1, -1, -1):
            cur_idx = base_idx + offset
            raw_line = lines[offset].strip()
            if not raw_line.startswith(b"{"):
                continue
            if step_index is None and cur_idx != line_idx:
                continue
            try:
                obj = json.loads(raw_line.decode("utf-8", errors="replace"))
            except ValueError:
                continue
            if step_index is not None and isinstance(obj, dict) and obj.get("step_index") == step_index:
                txt = _assistant_text_from_obj(obj)
                if txt.strip():
                    return txt
            elif step_index is None and cur_idx == line_idx:
                txt = _assistant_text_from_obj(obj)
                if txt.strip():
                    return txt

        if not truncated_head:
            return None

        # Rare fallback: step existed before the last 512 KiB
        with full_path.open("r", encoding="utf-8", errors="replace") as fh:
            for idx, line in enumerate(fh):
                if idx == line_idx or step_index is not None:
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        continue
                    if step_index is not None and isinstance(obj, dict) and obj.get("step_index") == step_index:
                        txt = _assistant_text_from_obj(obj)
                        if txt.strip():
                            return txt
                    elif idx == line_idx:
                        txt = _assistant_text_from_obj(obj)
                        if txt.strip():
                            return txt
    except OSError:
        return None
    return None


def _scan_lines_reverse_for_assistant(
    lines: list[bytes],
    base_idx: int,
) -> tuple[str, int, dict[str, object] | None]:
    for offset in range(len(lines) - 1, -1, -1):
        raw_line = lines[offset].strip()
        if not raw_line or not raw_line.startswith(b"{"):
            continue
        try:
            obj = json.loads(raw_line.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        txt = _assistant_text_from_obj(obj)
        if txt.strip():
            return (txt, base_idx + offset, obj if isinstance(obj, dict) else None)
    return ("", -1, None)


def read_last_assistant_message(transcript_path: str) -> tuple[str, int]:
    """Read the last non-empty assistant message from compact or full Antigravity JSONL.

    Uses O(1) tail-first scanning (last 256 KiB) with full-file fallback.
    Returns (text, 0-based line_idx), or ("", -1) if unavailable.
    """
    if not isinstance(transcript_path, str) or not transcript_path.strip():
        return ("", -1)
    path = Path(transcript_path)
    try:
        if not path.is_file():
            return ("", -1)
    except OSError:
        return ("", -1)

    last_text = ""
    last_idx = -1
    last_obj: dict[str, object] | None = None

    try:
        lines, base_idx, truncated_head = _read_tail_lines_with_base_index(path, _TAIL_SCAN_BYTES)
        last_text, last_idx, last_obj = _scan_lines_reverse_for_assistant(lines, base_idx)

        if last_idx < 0 and truncated_head:
            # Rare fallback: assistant text preceded >256 KiB of tool output
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for idx, line in enumerate(fh):
                    stripped = line.strip()
                    if not stripped or not stripped.startswith("{"):
                        continue
                    try:
                        obj = json.loads(stripped)
                    except ValueError:
                        continue
                    txt = _assistant_text_from_obj(obj)
                    if txt.strip():
                        last_text = txt
                        last_idx = idx
                        last_obj = obj if isinstance(obj, dict) else None
    except OSError:
        return ("", -1)

    if last_idx >= 0 and last_obj is not None:
        truncated = last_obj.get("truncated_fields")
        if isinstance(truncated, list) and "content" in truncated:
            full_text = _lookup_full_transcript_entry(path, last_idx, last_obj.get("step_index"))
            if full_text:
                last_text = full_text

    return (last_text, last_idx)


__all__ = [
    "DEFAULT_SETTINGS",
    "BINARY_EXEC_EXTS",
    "EXECUTABLE_EXTS",
    "PREVIEWABLE_EXTS",
    "get_plugin_root",
    "get_plugin_data_dir",
    "load_preset_defaults",
    "export_settings_preset",
    "load_settings",
    "save_settings",
    "load_metrics",
    "increment_metric",
    "record_audit_event",
    "reset_metrics",
    "load_turn_state",
    "save_turn_state",
    "update_turn_state",
    "detect_pushback_or_challenge",
    "detect_sycophancy",
    "detect_contrarianism",
    "detect_epistemic_failure",
    "normalize_windows_path",
    "path_to_file_uri",
    "classify_file",
    "extract_local_paths",
    "check_missing_raw_paths",
    "load_recent_files",
    "record_recent_files",
    "toggle_pin_file",
    "remove_recent_file",
    "clear_unpinned_files",
    "read_last_assistant_message",
]
