"""Safe Windows-native file, clipboard, preset export, and Antigravity health audit actions.

Stdlib-only module used by the Antigravity Harness Kit v2.1 MCP server.
All user-facing messages are in Russian, all paths are resolved dynamically
at runtime (zero hardcoded usernames), remote UNC paths and executable/script
extensions are strictly guarded, and filesystem/OS operations never raise
unhandled exceptions across the MCP stdio boundary.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import unquote, urlparse

# Ensure <plugin_root>/scripts is importable for harness_core.
_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS_DIR = _PLUGIN_ROOT / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

try:
    import harness_core as _harness_core
except ImportError:  # pragma: no cover - fallback only before harness_core lands
    _harness_core = None  # type: ignore[assignment]

_FALLBACK_EXECUTABLE_EXTS: frozenset[str] = frozenset(
    {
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
    }
)

_FALLBACK_BINARY_EXEC_EXTS: frozenset[str] = frozenset(
    {
        ".exe",
        ".msi",
        ".com",
        ".scr",
        ".lnk",
    }
)

_SW_SHOWNORMAL = 1
_SW_RESTORE = 9
_ASFW_ANY = 0xFFFFFFFF
_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_SHOWWINDOW = 0x0040
_SEE_MASK_NOCLOSEPROCESS = 0x00000040
_COINIT_APARTMENTTHREADED = 0x00000002
_S_OK = 0
_S_FALSE = 1
_ERROR_ACCESS_DENIED = 5
_ERROR_CANCELLED = 1223
_FOREGROUND_POLL_TIMEOUT_SEC = 0.60
_FOREGROUND_POLL_INTERVAL_SEC = 0.04
_STARTF_USESHOWWINDOW = 0x00000001
_SE_ERR_ACCESSDENIED = 5
_SHELLEXECUTE_ERRORS: dict[int, str] = {
    0: "Недостаточно системной памяти или ресурсов для запуска приложения.",
    2: "Файл не найден.",
    3: "Указанный путь или папка не найдены.",
    5: "Отказано в доступе или запуск отменён в окне контроля учётных записей (UAC).",
    8: "Недостаточно памяти для завершения операции.",
    11: "Повреждённый или несовместимый исполняемый файл.",
    26: "Файл занят другим процессом (нарушение совместного доступа).",
    27: "Неполная или некорректная ассоциация типа файла в Windows.",
    28: "Истекло время ожидания ответа приложения (DDE).",
    29: "Сбой обмена данными с приложением (DDE).",
    30: "Приложение занято другой операцией (DDE).",
    31: "Для данного типа файла не назначена программа по умолчанию.",
    32: "Не найдена необходимая системная библиотека (DLL).",
}

_PRESET_DEFAULTS_V2: dict[str, Any] = {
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
}
_PRESET_BOOL_KEYS: tuple[str, ...] = (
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
)
_VALID_MODES: frozenset[str] = frozenset({"off", "balanced", "strict"})

RULES_BUDGET_LIMIT_TOKENS = 20000
_RULE_EXTENSIONS = frozenset({".md", ".txt"})
_SKIP_SCAN_DIRS = frozenset({"node_modules", "__pycache__", ".git", ".venv", "venv"})
_CONSOLE_SCRIPT_EXTS = frozenset({".bat", ".cmd", ".ps1", ".py"})

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get_executable_exts() -> frozenset[str]:
    if _harness_core is not None and hasattr(_harness_core, "EXECUTABLE_EXTS"):
        return _harness_core.EXECUTABLE_EXTS
    return _FALLBACK_EXECUTABLE_EXTS


def _get_binary_exec_exts() -> frozenset[str]:
    if _harness_core is not None and hasattr(_harness_core, "BINARY_EXEC_EXTS"):
        return _harness_core.BINARY_EXEC_EXTS
    return _FALLBACK_BINARY_EXEC_EXTS


BINARY_EXEC_EXTS: frozenset[str] = _get_binary_exec_exts()


def _decode_shellexecute_error(code: int) -> str:
    """Translate Win32 ShellExecuteW return code (<= 32) into a clear Russian message."""
    if code in _SHELLEXECUTE_ERRORS:
        return _SHELLEXECUTE_ERRORS[code]
    return f"Не удалось запустить файл (код ShellExecuteW: {code})."


def _load_settings_safe(data_dir: Path | None = None) -> dict[str, Any]:
    if _harness_core is not None and hasattr(_harness_core, "load_settings"):
        try:
            loaded = _harness_core.load_settings(data_dir=data_dir)
            if isinstance(loaded, dict):
                return dict(loaded)
        except Exception:
            pass
    return dict(_PRESET_DEFAULTS_V2)


def _is_remote_unc_path(norm_path: str) -> bool:
    """Return True for remote UNC / device paths (\\host\\share, \\\\?\\UNC\\..., \\\\.\\...).

    Allows local extended-length drive paths like ``\\\\?\\C:\\...`` while rejecting
    any network UNC or device namespace path to prevent NTLM/SMB credential leaks.
    """
    if not norm_path:
        return False
    cleaned = norm_path.replace("/", "\\")
    if not cleaned.startswith("\\\\"):
        return False
    # Allow ONLY local extended-length drive paths: \\?\X:\...
    if cleaned.startswith("\\\\?\\") and len(cleaned) >= 7:
        if cleaned[4].isalpha() and cleaned[5] == ":" and cleaned[6] == "\\":
            return False
    return True


def _safe_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _safe_is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:
        return False


def _safe_resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _normalize_path_str(raw_path: str) -> str | None:
    """Normalize a Windows path, POSIX path, or file:/// URI into a clean local path."""
    if not isinstance(raw_path, str):
        return None
    text = raw_path.strip()
    if not text:
        return None
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'", "`"):
        text = text[1:-1].strip()
    if not text or any(ch in text for ch in ("\x00", "\r", "\n")):
        return None

    # Detect UNC file://host/share/ URIs explicitly so they are preserved for UNC guard.
    if text.lower().startswith("file://"):
        parsed = urlparse(text)
        decoded = unquote(parsed.path or "")
        netloc = (parsed.netloc or "").strip()
        if netloc and netloc.lower() != "localhost":
            unc_tail = decoded.replace("/", "\\")
            if not unc_tail.startswith("\\"):
                unc_tail = "\\" + unc_tail
            return f"\\\\{netloc}{unc_tail}"
        if len(decoded) >= 3 and decoded[0] == "/" and decoded[2] == ":":
            decoded = decoded[1:]
        text = decoded

    if _harness_core is not None and hasattr(_harness_core, "normalize_windows_path"):
        try:
            norm = _harness_core.normalize_windows_path(text)
            if norm:
                return norm
        except Exception:
            pass

    if text.startswith("~"):
        try:
            text = str(Path(text).expanduser())
        except Exception:
            return None

    if not text or any(ch in text for ch in ("\x00", "\r", "\n")):
        return None
    return os.path.normpath(text)


def _detached_creationflags() -> int:
    if os.name != "nt":
        return 0
    flags = 0
    flags |= getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    return flags


def _new_console_creationflags() -> int:
    if os.name != "nt":
        return 0
    flags = 0
    flags |= getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
    flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    return flags


def _shownormal_startupinfo() -> Any:
    """Return Windows STARTUPINFO forcing SW_SHOWNORMAL so child GUI/console apps never start hidden."""
    if os.name != "nt" or not hasattr(subprocess, "STARTUPINFO"):
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", _STARTF_USESHOWWINDOW)
    si.wShowWindow = _SW_SHOWNORMAL
    return si


class SHELLEXECUTEINFOW(ctypes.Structure):
    """Win32 SHELLEXECUTEINFOW structure (112 bytes on x64, 60 bytes on x86)."""

    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hMonitor", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


def _allow_set_foreground_window() -> bool:
    """Best-effort Win32 AllowSetForegroundWindow(ASFW_ANY) before launching a GUI window."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        allow_fn = user32.AllowSetForegroundWindow
        allow_fn.argtypes = [wintypes.DWORD]
        allow_fn.restype = wintypes.BOOL
        return bool(allow_fn(_ASFW_ANY))
    except Exception:
        return False


def _snapshot_top_hwnds(class_name: str) -> set[int]:
    """Snapshot visible top-level HWNDs matching ``class_name`` (non-raising, <5ms)."""
    if os.name != "nt" or not isinstance(class_name, str) or not class_name.strip():
        return set()
    target_lower = class_name.strip().lower()
    found: set[int] = set()
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        enum_proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [enum_proc_t, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int

        buf = ctypes.create_unicode_buffer(256)

        def _cb(hwnd: int, _lparam: int) -> bool:
            try:
                if hwnd and user32.IsWindowVisible(hwnd):
                    n = user32.GetClassNameW(hwnd, buf, 256)
                    if n > 0 and buf.value.lower() == target_lower:
                        found.add(int(hwnd))
            except Exception:
                pass
            return True

        cb = enum_proc_t(_cb)
        user32.EnumWindows(cb, 0)
    except Exception:
        return set()
    return found


def _bring_hwnd_to_foreground(hwnd: int) -> bool:
    """Safely restore and raise a Win32 window above the background MCP host.

    Never raises unhandled exceptions. If direct SetForegroundWindow is blocked
    by Windows Foreground Lock, applies a bounded AttachThreadInput fallback
    (guaranteed detach in finally) and, if needed, a TOPMOST -> NOTOPMOST bump
    (guaranteed revert in finally) so the launched app surfaces on the first click.
    """
    if os.name != "nt" or not isinstance(hwnd, int) or isinstance(hwnd, bool) or hwnd <= 0:
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindow.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.BringWindowToTop.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
        user32.AllowSetForegroundWindow.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.AttachThreadInput.argtypes = [
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.BOOL,
        ]
        user32.AttachThreadInput.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD

        target_hwnd = wintypes.HWND(hwnd)
        if not user32.IsWindow(target_hwnd):
            return False

        if user32.IsIconic(target_hwnd):
            user32.ShowWindow(target_hwnd, _SW_RESTORE)

        user32.AllowSetForegroundWindow(_ASFW_ANY)
        user32.BringWindowToTop(target_hwnd)
        if user32.SetForegroundWindow(target_hwnd):
            return True

        # Fallback 1: bounded AttachThreadInput to current foreground thread
        fg_hwnd = user32.GetForegroundWindow()
        fg_tid = int(user32.GetWindowThreadProcessId(fg_hwnd, None) or 0) if fg_hwnd else 0
        cur_tid = int(kernel32.GetCurrentThreadId() or 0)
        target_tid = int(user32.GetWindowThreadProcessId(target_hwnd, None) or 0)

        attached_fg = False
        attached_target = False
        try:
            if fg_tid and cur_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if target_tid and cur_tid and target_tid != cur_tid and target_tid != fg_tid:
                attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            user32.BringWindowToTop(target_hwnd)
            if user32.SetForegroundWindow(target_hwnd):
                return True
        finally:
            if attached_target:
                try:
                    user32.AttachThreadInput(cur_tid, target_tid, False)
                except Exception:
                    pass
            if attached_fg:
                try:
                    user32.AttachThreadInput(cur_tid, fg_tid, False)
                except Exception:
                    pass

        # Fallback 2: brief TOPMOST -> NOTOPMOST Z-order surface (always reverted)
        flags = _SWP_NOMOVE | _SWP_NOSIZE | _SWP_SHOWWINDOW
        topped = bool(
            user32.SetWindowPos(
                target_hwnd,
                wintypes.HWND(_HWND_TOPMOST),
                0,
                0,
                0,
                0,
                flags,
            )
        )
        try:
            user32.BringWindowToTop(target_hwnd)
            fg_ok = bool(user32.SetForegroundWindow(target_hwnd))
        finally:
            if topped:
                try:
                    user32.SetWindowPos(
                        target_hwnd,
                        wintypes.HWND(_HWND_NOTOPMOST),
                        0,
                        0,
                        0,
                        0,
                        flags,
                    )
                except Exception:
                    pass
        return fg_ok or topped
    except Exception:
        return False


def _title_matches_hint(title: str, hint: str) -> bool:
    """Return True when a top-level Explorer/editor window title matches a folder/file hint."""
    t = title.strip().lower()
    h = hint.strip().lower()
    if not t or not h:
        return False
    # Drive root like "C:\" or "C:" -> match "(c:)" in "Local Disk (C:)" / "Локальный диск (C:)"
    if len(h) in (2, 3) and h[0].isalpha() and h[1] == ":" and (len(h) == 2 or h[2] in ("\\", "/")):
        drive = h[:2]
        return f"({drive})" in t or t == f"{drive}\\" or t.startswith(f"{drive}\\ ")
    if t == h:
        return True
    if t.startswith(
        (
            f"{h} -",
            f"{h} —",
            f"{h} –",
            f"{h} (",
            f"*{h} -",
            f"*{h} —",
            f"*{h} –",
        )
    ):
        return True
    # Windows Explorer "Display full path in title bar" mode
    if f"\\{h}" in t and (
        t.endswith(f"\\{h}")
        or f"\\{h} -" in t
        or f"\\{h} —" in t
        or f"\\{h} –" in t
    ):
        return True
    return False


def _nudge_process_foreground_async(
    pid: int | None = None,
    *,
    class_names: tuple[str, ...] = (),
    before_hwnds: set[int] | None = None,
    title_hint: str | None = None,
    timeout_sec: float = _FOREGROUND_POLL_TIMEOUT_SEC,
) -> None:
    """Spawn a short-lived daemon thread to raise a newly launched window non-blockingly.

    Never blocks the MCP response thread (<1ms to spawn) and never raises exceptions.
    Polls in 40ms steps up to ``timeout_sec`` (default 600ms) for a visible top-level
    window matching ``pid`` or a new/matching window in ``class_names``.
    """
    if os.name != "nt":
        return
    valid_pid = pid if (isinstance(pid, int) and not isinstance(pid, bool) and pid > 0) else None
    classes_lower = tuple(
        c.strip().lower() for c in class_names if isinstance(c, str) and c.strip()
    )
    if valid_pid is None and not classes_lower:
        return

    before_set = frozenset(
        h for h in (before_hwnds or ()) if isinstance(h, int) and not isinstance(h, bool)
    )
    hint_clean = title_hint.strip() if isinstance(title_hint, str) and title_hint.strip() else ""
    budget = min(max(float(timeout_sec), 0.05), 0.90)

    def _worker() -> None:
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            enum_proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            user32.EnumWindows.argtypes = [enum_proc_t, wintypes.LPARAM]
            user32.EnumWindows.restype = wintypes.BOOL
            user32.IsWindowVisible.argtypes = [wintypes.HWND]
            user32.IsWindowVisible.restype = wintypes.BOOL
            user32.GetWindowThreadProcessId.argtypes = [
                wintypes.HWND,
                ctypes.POINTER(wintypes.DWORD),
            ]
            user32.GetWindowThreadProcessId.restype = wintypes.DWORD
            user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetClassNameW.restype = ctypes.c_int
            user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            user32.GetWindowTextLengthW.restype = ctypes.c_int
            user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetWindowTextW.restype = ctypes.c_int

            cls_buf = ctypes.create_unicode_buffer(256)
            title_buf = ctypes.create_unicode_buffer(512)
            start = time.monotonic()
            deadline = start + budget
            poll_idx = 0

            while True:
                pid_titled: list[int] = []
                pid_any: list[int] = []
                new_cls: list[int] = []
                reused_cls: list[int] = []

                def _cb(hwnd: int, _lparam: int) -> bool:
                    try:
                        if not hwnd or not user32.IsWindowVisible(hwnd):
                            return True
                        if valid_pid is not None:
                            win_pid = wintypes.DWORD(0)
                            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
                            if win_pid.value == valid_pid:
                                if user32.GetWindowTextLengthW(hwnd) > 0:
                                    pid_titled.append(int(hwnd))
                                else:
                                    pid_any.append(int(hwnd))
                        if classes_lower:
                            n = user32.GetClassNameW(hwnd, cls_buf, 256)
                            if n > 0 and cls_buf.value.lower() in classes_lower:
                                ihwnd = int(hwnd)
                                if ihwnd not in before_set:
                                    new_cls.append(ihwnd)
                                elif hint_clean:
                                    tn = user32.GetWindowTextW(hwnd, title_buf, 512)
                                    if tn > 0 and _title_matches_hint(title_buf.value, hint_clean):
                                        reused_cls.append(ihwnd)
                    except Exception:
                        pass
                    return True

                cb = enum_proc_t(_cb)
                user32.EnumWindows(cb, 0)

                target_hwnd: int | None = None
                if pid_titled:
                    target_hwnd = pid_titled[0]
                elif new_cls:
                    target_hwnd = new_cls[0]
                elif poll_idx >= 2 and reused_cls:
                    target_hwnd = reused_cls[0]
                elif poll_idx >= 4 and pid_any:
                    target_hwnd = pid_any[0]

                if target_hwnd is not None:
                    _bring_hwnd_to_foreground(target_hwnd)
                    return

                now = time.monotonic()
                if now >= deadline:
                    if reused_cls:
                        _bring_hwnd_to_foreground(reused_cls[0])
                    elif pid_any:
                        _bring_hwnd_to_foreground(pid_any[0])
                    return

                poll_idx += 1
                time.sleep(min(_FOREGROUND_POLL_INTERVAL_SEC, max(0.0, deadline - now)))
        except Exception:
            return

    try:
        thread = threading.Thread(
            target=_worker,
            name="agy-fg-nudge",
            daemon=True,
        )
        thread.start()
    except Exception:
        return


def _launch_windows_executable(
    win_path: str,
    parent_dir: str,
    *,
    verb: str = "open",
) -> tuple[bool, str]:
    """Launch a local Windows executable or associated file visibly with explicit working directory.

    Primary: Win32 ``ShellExecuteExW`` with ``SEE_MASK_NOCLOSEPROCESS`` and
    ``SW_SHOWNORMAL`` so portable ``.exe`` apps find adjacent DLLs/configs, UAC
    elevation prompts work normally, and we obtain ``hProcess`` -> PID to nudge
    the newly created window above the background MCP host.
    Fallbacks: ``ShellExecuteW``, then detached ``subprocess.Popen`` for ``.exe``
    on non-access errors with explicit ``cwd=parent_dir`` and foreground nudge.
    """
    if os.name != "nt":
        return False, "Запуск через ShellExecuteW доступен только в среде Windows."

    _allow_set_foreground_window()
    work_dir = parent_dir or None
    rc = 0
    shell_exc: Exception | None = None
    skip_shell_exec_w = False

    # Primary: ShellExecuteExW (SEE_MASK_NOCLOSEPROCESS, keeping normal UAC/UI)
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell_exec_ex = shell32.ShellExecuteExW
        shell_exec_ex.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
        shell_exec_ex.restype = wintypes.BOOL

        sei = SHELLEXECUTEINFOW()
        sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
        sei.fMask = _SEE_MASK_NOCLOSEPROCESS
        sei.hwnd = None
        sei.lpVerb = verb
        sei.lpFile = win_path
        sei.lpParameters = None
        sei.lpDirectory = work_dir
        sei.nShow = _SW_SHOWNORMAL

        ctypes.set_last_error(0)
        res_ex = shell_exec_ex(ctypes.byref(sei))
        if isinstance(res_ex, (int, bool)):
            if bool(res_ex):
                h_proc = sei.hProcess
                if h_proc:
                    kernel32 = None
                    try:
                        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                        kernel32.GetProcessId.argtypes = [wintypes.HANDLE]
                        kernel32.GetProcessId.restype = wintypes.DWORD
                        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                        kernel32.CloseHandle.restype = wintypes.BOOL
                        pid_raw = kernel32.GetProcessId(h_proc)
                        if isinstance(pid_raw, int) and not isinstance(pid_raw, bool) and pid_raw > 0:
                            _nudge_process_foreground_async(pid_raw)
                    except Exception:
                        pass
                    finally:
                        try:
                            if kernel32 is None:
                                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                                kernel32.CloseHandle.restype = wintypes.BOOL
                            kernel32.CloseHandle(h_proc)
                        except Exception:
                            pass
                return True, ""

            hinst = int(sei.hInstApp or 0)
            win_err = ctypes.get_last_error()
            if hinst == _SE_ERR_ACCESSDENIED or win_err in (
                _ERROR_ACCESS_DENIED,
                _ERROR_CANCELLED,
            ):
                return False, _decode_shellexecute_error(_SE_ERR_ACCESSDENIED)
            if 0 < hinst <= 32:
                rc = hinst
                skip_shell_exec_w = True
    except (OSError, AttributeError, TypeError, ValueError):
        pass

    # Fallback 1: ShellExecuteW (also preserves compatibility with ShellExecuteW mocks)
    if not skip_shell_exec_w:
        try:
            shell32 = ctypes.WinDLL("shell32")
            shell_exec = shell32.ShellExecuteW
            shell_exec.argtypes = [
                wintypes.HWND,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                ctypes.c_int,
            ]
            shell_exec.restype = ctypes.c_void_p
            raw_res = shell_exec(
                None,
                verb,
                win_path,
                None,
                work_dir,
                _SW_SHOWNORMAL,
            )
            rc = int(raw_res or 0)
        except (OSError, AttributeError, TypeError, ValueError) as exc:
            shell_exc = exc
            rc = 0

        if rc > 32:
            return True, ""

    err_msg = (
        f"Ошибка ShellExecuteW: {shell_exc}"
        if shell_exc is not None
        else _decode_shellexecute_error(rc)
    )

    ext = Path(win_path).suffix.lower()
    if ext == ".exe" and rc != _SE_ERR_ACCESSDENIED:
        try:
            proc = subprocess.Popen(
                [win_path],
                cwd=work_dir,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                startupinfo=_shownormal_startupinfo(),
                creationflags=_detached_creationflags(),
            )
            _nudge_process_foreground_async(getattr(proc, "pid", None))
            return True, ""
        except OSError as popen_exc:
            return False, f"{err_msg} (резервный запуск не удался: {popen_exc})"

    return False, err_msg


def _find_windows_exe(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    for candidate in (
        Path(sys_root) / name,
        Path(sys_root) / "System32" / name,
        Path(sys_root) / "System32" / "WindowsPowerShell" / "v1.0" / name,
    ):
        if _safe_is_file(candidate):
            return str(candidate)
    return name


def _reveal_via_shell_api(win_path: str) -> bool:
    """Highlight an item in Windows Explorer natively via SHOpenFolderAndSelectItems.

    Uses STA COM (CoInitializeEx -> ILCreateFromPathW -> SHOpenFolderAndSelectItems
    -> ILFree -> CoUninitialize) so spaces, Cyrillic, commas, and long paths are
    handled natively without command-line escaping and existing Explorer windows
    are cleanly reused. Returns False on any COM/API failure so callers fall back
    to ``explorer.exe /select,``.
    """
    if os.name != "nt" or not win_path:
        return False
    ole32 = None
    co_initialized = False
    try:
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)

        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None

        shell32.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
        shell32.ILCreateFromPathW.restype = ctypes.c_void_p
        shell32.SHOpenFolderAndSelectItems.argtypes = [
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long
        shell32.ILFree.argtypes = [ctypes.c_void_p]
        shell32.ILFree.restype = None

        hr_co = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
        if not isinstance(hr_co, int) or hr_co not in (_S_OK, _S_FALSE):
            return False
        co_initialized = True

        pidl = shell32.ILCreateFromPathW(win_path)
        if not pidl:
            return False
        try:
            hr_open = shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
            return isinstance(hr_open, int) and hr_open >= 0
        finally:
            try:
                shell32.ILFree(pidl)
            except Exception:
                pass
    except Exception:
        return False
    finally:
        if co_initialized and ole32 is not None:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


def _open_folder_via_shell_api(win_folder: str) -> bool:
    """Open a local folder in Windows Explorer via ShellExecuteW('explore', ...)."""
    if os.name != "nt" or not win_folder:
        return False
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell_exec = shell32.ShellExecuteW
        shell_exec.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            ctypes.c_int,
        ]
        shell_exec.restype = ctypes.c_void_p
        raw_res = shell_exec(
            None,
            "explore",
            win_folder,
            None,
            win_folder,
            _SW_SHOWNORMAL,
        )
        return isinstance(raw_res, int) and raw_res > 32
    except Exception:
        return False


def reveal_in_explorer(path: str) -> dict[str, Any]:
    """Validate path exists and highlight it in Windows Explorer (non-blocking)."""
    norm = _normalize_path_str(path)
    if not norm:
        return {
            "ok": False,
            "action": "reveal",
            "message": "Указан пустой или некорректный путь.",
        }
    if _is_remote_unc_path(norm):
        return {
            "ok": False,
            "action": "reveal",
            "path": norm,
            "message": (
                "Открытие удалённого сетевого UNC-пути заблокировано политикой безопасности "
                "(защита от утечки NTLM/SMB)."
            ),
        }
    target = Path(norm)
    if not _safe_exists(target):
        return {
            "ok": False,
            "action": "reveal",
            "path": norm,
            "message": f"Файл или папка не найдены: {norm}",
        }
    if os.name != "nt":
        return {
            "ok": False,
            "action": "reveal",
            "path": norm,
            "message": "Проводник Windows доступен только в среде Windows.",
        }

    resolved = _safe_resolve(target)
    win_path = os.path.normpath(str(resolved))
    if '"' in win_path:
        return {
            "ok": False,
            "action": "reveal",
            "path": win_path,
            "message": "Недопустимый символ кавычки в пути.",
        }

    _allow_set_foreground_window()
    before_hwnds = _snapshot_top_hwnds("CabinetWClass")
    is_drive_root = resolved.parent == resolved
    title_hint = (
        (resolved.name or win_path)
        if is_drive_root
        else (resolved.parent.name or str(resolved.parent))
    )

    # Primary (non-drive-root): native COM SHOpenFolderAndSelectItems
    revealed = False
    if not is_drive_root:
        revealed = _reveal_via_shell_api(win_path)

    # Safe fallback: explorer.exe (or drive root direct open)
    if not revealed:
        explorer = _find_windows_exe("explorer.exe")
        try:
            if is_drive_root:
                subprocess.Popen(
                    [explorer, win_path],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                    startupinfo=_shownormal_startupinfo(),
                    creationflags=_detached_creationflags(),
                )
            else:
                # Pass "/select," and win_path as separate argv elements (shell=False)
                # so Python's list2cmdline never misquotes paths containing spaces/Cyrillic.
                subprocess.Popen(
                    [explorer, "/select,", win_path],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                    startupinfo=_shownormal_startupinfo(),
                    creationflags=_detached_creationflags(),
                )
        except OSError as exc:
            return {
                "ok": False,
                "action": "reveal",
                "path": win_path,
                "message": f"Не удалось открыть Проводник: {exc}",
            }

    _nudge_process_foreground_async(
        class_names=("CabinetWClass",),
        before_hwnds=before_hwnds,
        title_hint=title_hint,
    )

    label = resolved.name or win_path
    return {
        "ok": True,
        "action": "reveal",
        "path": win_path,
        "message": f"Показано в Проводнике: {label}",
    }


def open_folder(path: str) -> dict[str, Any]:
    """Open the folder itself (if dir) or its parent folder (if file) in Explorer."""
    norm = _normalize_path_str(path)
    if not norm:
        return {
            "ok": False,
            "action": "open_folder",
            "message": "Указан пустой или некорректный путь.",
        }
    if _is_remote_unc_path(norm):
        return {
            "ok": False,
            "action": "open_folder",
            "path": norm,
            "message": (
                "Открытие удалённой сетевой UNC-папки заблокировано политикой безопасности "
                "(защита от утечки NTLM/SMB)."
            ),
        }
    target = Path(norm)
    if not _safe_exists(target):
        return {
            "ok": False,
            "action": "open_folder",
            "path": norm,
            "message": f"Файл или папка не найдены: {norm}",
        }
    if os.name != "nt":
        return {
            "ok": False,
            "action": "open_folder",
            "path": norm,
            "message": "Открытие папки через Проводник доступно только в Windows.",
        }

    resolved = _safe_resolve(target)
    folder = resolved if _safe_is_dir(resolved) else resolved.parent
    win_folder = os.path.normpath(str(folder))

    _allow_set_foreground_window()
    before_hwnds = _snapshot_top_hwnds("CabinetWClass")
    title_hint = folder.name or win_folder

    if not _open_folder_via_shell_api(win_folder):
        explorer = _find_windows_exe("explorer.exe")
        try:
            subprocess.Popen(
                [explorer, win_folder],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                startupinfo=_shownormal_startupinfo(),
                creationflags=_detached_creationflags(),
            )
        except OSError as exc:
            return {
                "ok": False,
                "action": "open_folder",
                "path": win_folder,
                "message": f"Не удалось открыть папку: {exc}",
            }

    _nudge_process_foreground_async(
        class_names=("CabinetWClass",),
        before_hwnds=before_hwnds,
        title_hint=title_hint,
    )

    return {
        "ok": True,
        "action": "open_folder",
        "path": win_folder,
        "message": f"Открыта папка: {win_folder}",
    }


def open_file_default(
    path: str,
    confirm_execute: bool = False,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Open a file with the Windows default application.

    HARD SAFETY RULES:
    1. Unconditionally refuses remote UNC / device paths before touching the filesystem
       to prevent outbound NTLM/SMB credential leaks.
    2. Refuses executable/script extensions in EXECUTABLE_EXTS with
       ``requires_confirm=True`` unless ``confirm_execute=True`` is explicitly passed
       AND settings allow execution.
    """
    norm = _normalize_path_str(path)
    if not norm:
        return {
            "ok": False,
            "action": "open_default",
            "message": "Указан пустой или некорректный путь.",
        }

    if _is_remote_unc_path(norm):
        return {
            "ok": False,
            "action": "open_default",
            "path": norm,
            "requires_confirm": False,
            "message": (
                "Открытие удалённого сетевого UNC-пути заблокировано политикой безопасности "
                "(защита от утечки NTLM/SMB-учётных данных)."
            ),
        }

    target = Path(norm)
    ext = target.suffix.lower()
    exec_exts = _get_executable_exts()
    is_dir = _safe_is_dir(target)

    if not is_dir and ext in exec_exts:
        if not confirm_execute:
            return {
                "ok": False,
                "action": "open_default",
                "path": norm,
                "requires_confirm": True,
                "message": (
                    f"Запуск исполняемого файла/скрипта ({ext}) заблокирован для безопасности. "
                    "Подтвердите действие явно или используйте «Редактор» / «Проводник»."
                ),
            }

    if not _safe_exists(target):
        return {
            "ok": False,
            "action": "open_default",
            "path": norm,
            "message": f"Файл не найден: {norm}",
        }

    if os.name != "nt":
        return {
            "ok": False,
            "action": "open_default",
            "path": norm,
            "message": "Открытие файла в приложении по умолчанию доступно только в Windows.",
        }

    resolved = _safe_resolve(target)
    win_path = os.path.normpath(str(resolved))
    parent_dir = os.path.normpath(str(resolved if _safe_is_dir(resolved) else resolved.parent))

    ok, err_msg = _launch_windows_executable(win_path, parent_dir)
    if not ok:
        is_access_denied = (
            "отказано в доступе" in err_msg.lower() or "uac" in err_msg.lower()
        )
        is_binary_exec = (not is_dir) and (ext in _get_binary_exec_exts())
        if not is_access_denied and not is_binary_exec and hasattr(os, "startfile"):
            try:
                _allow_set_foreground_window()
                os.startfile(win_path)  # type: ignore[attr-defined]
                ok = True
                err_msg = ""
            except OSError as exc:
                err_msg = f"{err_msg} ({exc})" if err_msg else str(exc)

    if not ok:
        return {
            "ok": False,
            "action": "open_default",
            "path": win_path,
            "message": f"Не удалось открыть файл: {err_msg}",
        }

    return {
        "ok": True,
        "action": "open_default",
        "path": win_path,
        "message": f"Открыто в приложении по умолчанию: {resolved.name or win_path}",
    }


def edit_in_editor(path: str) -> dict[str, Any]:
    """Open a text/script file safely in Windows Notepad without executing it."""
    norm = _normalize_path_str(path)
    if not norm:
        return {
            "ok": False,
            "action": "edit",
            "message": "Указан пустой или некорректный путь.",
        }
    if _is_remote_unc_path(norm):
        return {
            "ok": False,
            "action": "edit",
            "path": norm,
            "message": (
                "Открытие файла по удалённому сетевому UNC-пути заблокировано политикой безопасности."
            ),
        }
    target = Path(norm)
    if not _safe_is_dir(target) and target.suffix.lower() in _get_binary_exec_exts():
        return {
            "ok": False,
            "action": "edit",
            "path": norm,
            "message": (
                "Бинарный файл (.exe/.msi) нельзя открыть в Блокноте — используйте "
                "«Запустить» или «Проводник»."
            ),
        }
    if not _safe_exists(target):
        return {
            "ok": False,
            "action": "edit",
            "path": norm,
            "message": f"Файл не найден: {norm}",
        }
    if _safe_is_dir(target):
        return {
            "ok": False,
            "action": "edit",
            "path": norm,
            "message": "Нельзя открыть папку в текстовом редакторе; используйте «Открыть папку».",
        }
    if os.name != "nt":
        return {
            "ok": False,
            "action": "edit",
            "path": norm,
            "message": "Открытие в Блокноте доступно только в Windows.",
        }

    resolved = _safe_resolve(target)
    win_path = os.path.normpath(str(resolved))
    notepad = _find_windows_exe("notepad.exe")
    _allow_set_foreground_window()
    before_notepad = _snapshot_top_hwnds("Notepad")
    try:
        proc = subprocess.Popen(
            [notepad, win_path],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            startupinfo=_shownormal_startupinfo(),
            creationflags=_detached_creationflags(),
        )
    except OSError as exc:
        return {
            "ok": False,
            "action": "edit",
            "path": win_path,
            "message": f"Не удалось открыть Блокнот: {exc}",
        }

    raw_pid = getattr(proc, "pid", None)
    if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) and raw_pid > 0:
        _nudge_process_foreground_async(
            raw_pid,
            class_names=("Notepad",),
            before_hwnds=before_notepad,
            title_hint=resolved.name,
        )
    else:
        _nudge_process_foreground_async(raw_pid)

    return {
        "ok": True,
        "action": "edit",
        "path": win_path,
        "message": f"Открыто в Блокноте без выполнения: {resolved.name}",
    }


def run_script_confirmed(
    path: str,
    confirm_execute: bool = False,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Run a local script or executable cleanly after safety and confirmation checks."""
    norm = _normalize_path_str(path)
    if not norm:
        return {
            "ok": False,
            "action": "run_script",
            "message": "Указан пустой или некорректный путь.",
        }

    if _is_remote_unc_path(norm):
        return {
            "ok": False,
            "action": "run_script",
            "path": norm,
            "requires_confirm": False,
            "message": (
                "Запуск скриптов по удалённому сетевому UNC-пути заблокирован политикой безопасности "
                "(защита от утечки NTLM/SMB-учётных данных)."
            ),
        }

    if not confirm_execute:
        settings = _load_settings_safe(data_dir=data_dir)
        if bool(settings.get("safe_script_confirm", True)):
            return {
                "ok": False,
                "action": "run_script",
                "path": norm,
                "requires_confirm": True,
                "message": (
                    "Для запуска исполняемого файла/скрипта требуется явное подтверждение пользователя "
                    "(confirm_execute=true)."
                ),
            }

    target = Path(norm)
    if not _safe_exists(target):
        return {
            "ok": False,
            "action": "run_script",
            "path": norm,
            "message": f"Файл или скрипт не найден: {norm}",
        }
    if not _safe_is_file(target):
        return {
            "ok": False,
            "action": "run_script",
            "path": norm,
            "message": "Указанный путь не является файлом.",
        }
    if os.name != "nt":
        return {
            "ok": False,
            "action": "run_script",
            "path": norm,
            "message": "Запуск в Windows доступен только на платформе Windows.",
        }

    resolved = _safe_resolve(target)
    win_path = os.path.normpath(str(resolved))
    parent_dir = os.path.normpath(str(resolved.parent))
    ext = resolved.suffix.lower()

    if ext not in _CONSOLE_SCRIPT_EXTS:
        if ext in _get_executable_exts() or ext in _get_binary_exec_exts():
            ok, err_msg = _launch_windows_executable(win_path, parent_dir)
            if not ok:
                return {
                    "ok": False,
                    "action": "run_script",
                    "path": win_path,
                    "message": f"Не удалось запустить файл: {err_msg}",
                }
            return {
                "ok": True,
                "action": "run_script",
                "path": win_path,
                "message": f"Подтверждённый запуск выполнен: {resolved.name}",
            }
        return {
            "ok": False,
            "action": "run_script",
            "path": win_path,
            "message": (
                f"Запуск поддерживается для исполняемых файлов и скриптов .bat, .cmd, .ps1, .py "
                f"(получено: {ext or 'без расширения'})."
            ),
        }

    if '"' in win_path:
        return {
            "ok": False,
            "action": "run_script",
            "path": win_path,
            "message": "Недопустимый символ кавычки в пути скрипта.",
        }

    if ext in (".bat", ".cmd"):
        cmd_exe = os.environ.get("ComSpec") or _find_windows_exe("cmd.exe")
        # Use `cmd.exe /s /k ""path""` (CreateProcess raw cmdline, shell=False) so paths
        # containing spaces or special characters are never stripped/broken by cmd.exe quoting.
        popen_cmd: str | list[str] = f'"{cmd_exe}" /s /k ""{win_path}""'
    elif ext == ".ps1":
        ps_exe = _find_windows_exe("powershell.exe")
        popen_cmd = [ps_exe, "-NoExit", "-File", win_path]
    else:  # .py
        cmd_exe = os.environ.get("ComSpec") or _find_windows_exe("cmd.exe")
        popen_cmd = f'"{cmd_exe}" /s /k ""{sys.executable}" "{win_path}""'

    _allow_set_foreground_window()
    before_console = _snapshot_top_hwnds("ConsoleWindowClass") | _snapshot_top_hwnds(
        "CASCADIA_HOSTING_WINDOW_CLASS"
    )
    try:
        # Leave stdin/stdout/stderr unbound with close_fds=True + CREATE_NEW_CONSOLE
        # so the new console gets its own CONIN$/CONOUT$ without inheriting MCP pipes.
        proc = subprocess.Popen(
            popen_cmd,
            cwd=parent_dir,
            close_fds=True,
            startupinfo=_shownormal_startupinfo(),
            creationflags=_new_console_creationflags(),
        )
    except OSError as exc:
        return {
            "ok": False,
            "action": "run_script",
            "path": win_path,
            "message": f"Не удалось запустить скрипт: {exc}",
        }

    raw_pid = getattr(proc, "pid", None)
    if isinstance(raw_pid, int) and not isinstance(raw_pid, bool) and raw_pid > 0:
        _nudge_process_foreground_async(
            raw_pid,
            class_names=("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"),
            before_hwnds=before_console,
        )
    else:
        _nudge_process_foreground_async(raw_pid)

    return {
        "ok": True,
        "action": "run_script",
        "path": win_path,
        "message": f"Скрипт запущен в новом окне консоли: {resolved.name}",
    }


def _copy_clipboard_win32(text: str) -> bool:
    """Copy Unicode text to the Windows clipboard via Win32 CF_UNICODETEXT."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    raw = text.encode("utf-16-le") + b"\x00\x00"

    opened = False
    for attempt in range(8):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.015 * (attempt + 1))
    if not opened:
        return False

    hmem = None
    try:
        if not user32.EmptyClipboard():
            return False
        hmem = kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(raw))
        if not hmem:
            return False
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            kernel32.GlobalFree(hmem)
            hmem = None
            return False
        try:
            ctypes.memmove(ptr, raw, len(raw))
        finally:
            kernel32.GlobalUnlock(hmem)

        if not user32.SetClipboardData(_CF_UNICODETEXT, hmem):
            kernel32.GlobalFree(hmem)
            hmem = None
            return False
        # Ownership transferred to Windows clipboard on success.
        hmem = None
        return True
    finally:
        if hmem:
            kernel32.GlobalFree(hmem)
        user32.CloseClipboard()


def _copy_clipboard_powershell(text: str) -> bool:
    """Fallback Unicode-safe clipboard copy via PowerShell Set-Clipboard."""
    ps_exe = _find_windows_exe("powershell.exe")
    script = (
        "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; "
        "$val = [Console]::In.ReadToEnd(); "
        "if ($null -eq $val) { $val = '' }; "
        "Set-Clipboard -Value $val"
    )
    proc = subprocess.run(
        [ps_exe, "-NoProfile", "-NonInteractive", "-Command", script],
        input=text.encode("utf-8"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=5,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
    )
    return proc.returncode == 0


def copy_to_clipboard(text: str) -> dict[str, Any]:
    """Copy arbitrary Unicode text (including Cyrillic Windows paths) to clipboard."""
    if not isinstance(text, str):
        return {
            "ok": False,
            "action": "copy_clipboard",
            "message": "Текст для копирования должен быть строкой.",
        }
    if os.name != "nt":
        return {
            "ok": False,
            "action": "copy_clipboard",
            "message": "Буфер обмена Windows доступен только в среде Windows.",
        }

    ok = False
    try:
        ok = _copy_clipboard_win32(text)
    except Exception:
        ok = False

    if not ok:
        try:
            ok = _copy_clipboard_powershell(text)
        except Exception:
            ok = False

    if not ok:
        return {
            "ok": False,
            "action": "copy_clipboard",
            "message": "Не удалось скопировать текст в буфер обмена Windows.",
        }

    return {
        "ok": True,
        "action": "copy_clipboard",
        "chars": len(text),
        "message": "Скопировано в буфер обмена.",
    }


def _sanitize_portable_preset(raw: dict[str, Any]) -> dict[str, Any]:
    """Whitelist strictly portable v2.1 settings (ZERO personal paths/data)."""
    preset: dict[str, Any] = dict(_PRESET_DEFAULTS_V2)
    mode = raw.get("anti_sycophancy_mode")
    if isinstance(mode, str) and mode.strip().lower() in _VALID_MODES:
        preset["anti_sycophancy_mode"] = mode.strip().lower()
    for key in _PRESET_BOOL_KEYS:
        if key in raw and isinstance(raw[key], bool):
            preset[key] = raw[key]
    preset["schema_version"] = 2
    preset["updated_at"] = _utc_now_iso()
    return preset


def _atomic_write_json_ntfs(path: Path, payload: dict[str, Any]) -> None:
    """Atomic JSON write with Windows NTFS PermissionError retry + backoff."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.{os.getpid()}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = tmp.name
            json.dump(payload, tmp, ensure_ascii=False, indent=2)
            tmp.write("\n")
            tmp.flush()
        for attempt in range(12):
            try:
                os.replace(tmp_path, str(path))
                tmp_path = None
                return
            except (PermissionError, OSError):
                if attempt < 11:
                    time.sleep(min(0.15, 0.01 * (2 ** min(attempt, 4))))
                    continue
                raise
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def export_settings_preset_action(
    *,
    plugin_root: Path | None = None,
    data_dir: Path | None = None,
    write_to_plugin_defaults: bool = True,
    copy_json_to_clipboard: bool = False,
) -> dict[str, Any]:
    """Export current calibrated toggles into sanitized defaults/settings.preset.json.

    Guarantees zero personal data, zero filenames/history, and zero machine paths
    in the exported preset so it can be safely transferred across PCs or committed.
    """
    resolved_root = plugin_root or (
        _harness_core.get_plugin_root()
        if _harness_core is not None and hasattr(_harness_core, "get_plugin_root")
        else _PLUGIN_ROOT
    )
    target_path = Path(resolved_root) / "defaults" / "settings.preset.json"
    current = _load_settings_safe(data_dir=data_dir)
    preset = _sanitize_portable_preset(current)

    write_error: str | None = None
    if write_to_plugin_defaults:
        try:
            if (
                _harness_core is not None
                and hasattr(_harness_core, "export_settings_preset")
            ):
                exported = _harness_core.export_settings_preset(
                    target_path=target_path,
                    data_dir=data_dir,
                )
                if isinstance(exported, dict):
                    preset = _sanitize_portable_preset(exported)
                needs_sync = (
                    not _safe_is_file(target_path)
                    or not isinstance(exported, dict)
                    or any(k not in exported for k in _PRESET_BOOL_KEYS)
                )
                if needs_sync:
                    _atomic_write_json_ntfs(target_path, preset)
            else:
                _atomic_write_json_ntfs(target_path, preset)
        except OSError as exc:
            write_error = str(exc)

    copied = False
    if copy_json_to_clipboard:
        clip_res = copy_to_clipboard(json.dumps(preset, ensure_ascii=False, indent=2))
        copied = bool(clip_res.get("ok", False))

    if write_error is not None:
        msg = (
            f"Не удалось записать defaults/settings.preset.json ({write_error}); "
            + (
                "JSON-пресет скопирован в буфер обмена."
                if copied
                else "пресет возвращён в ответе без записи на диск."
            )
        )
        return {
            "ok": False,
            "preset": preset,
            "preset_path": "",
            "copied_to_clipboard": copied,
            "message": msg,
        }

    preset_path_str = os.path.normpath(str(target_path)) if write_to_plugin_defaults else ""
    if write_to_plugin_defaults and copied:
        msg = "Пресет сохранён в defaults/settings.preset.json и скопирован в буфер обмена."
    elif write_to_plugin_defaults:
        msg = "Пресет настроек сохранён в defaults/settings.preset.json (готов к переносу на другой ПК)."
    elif copied:
        msg = "Портативный JSON-пресет настроек скопирован в буфер обмена."
    else:
        msg = "Портативный пресет настроек сформирован (без записи на диск)."

    return {
        "ok": True,
        "preset": preset,
        "preset_path": preset_path_str,
        "copied_to_clipboard": copied,
        "message": msg,
    }


def _count_hook_entries(obj: Any) -> int:
    """Count configured hook entries in an Antigravity hooks.json object without reading secrets."""
    if isinstance(obj, list):
        total = 0
        for item in obj:
            if isinstance(item, dict):
                if isinstance(item.get("hooks"), list):
                    total += _count_hook_entries(item["hooks"])
                elif "command" in item or "type" in item or "url" in item or "prompt" in item:
                    total += 1
                else:
                    total += _count_hook_entries(item)
            elif isinstance(item, list):
                total += _count_hook_entries(item)
        return total
    if isinstance(obj, dict):
        if "command" in obj and ("type" in obj or "timeout" in obj):
            return 1
        total = 0
        for value in obj.values():
            if isinstance(value, (dict, list)):
                total += _count_hook_entries(value)
        return total
    return 0


def _strip_jsonc(raw: str) -> str:
    """Strip // and /* */ comments and trailing commas outside JSON string literals."""
    out: list[str] = []
    n = len(raw)
    i = 0
    in_str = False
    escaped = False
    while i < n:
        ch = raw[i]
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and raw[i + 1] == "/":
            i += 2
            while i < n and raw[i] not in ("\r", "\n"):
                i += 1
            continue
        if ch == "/" and i + 1 < n and raw[i + 1] == "*":
            i += 2
            while i + 1 < n and not (raw[i] == "*" and raw[i + 1] == "/"):
                if raw[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1

    no_comments = "".join(out)
    cleaned: list[str] = []
    m = len(no_comments)
    i = 0
    in_str = False
    escaped = False
    while i < m:
        ch = no_comments[i]
        if in_str:
            cleaned.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            cleaned.append(ch)
            i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < m and no_comments[j] in " \t\r\n":
                j += 1
            if j < m and no_comments[j] in "}]":
                i += 1
                continue
        cleaned.append(ch)
        i += 1
    return "".join(cleaned)


def _read_json_safe(file_path: Path) -> Any:
    try:
        raw = file_path.read_text(encoding="utf-8")
        try:
            return json.loads(raw)
        except ValueError:
            return json.loads(_strip_jsonc(raw))
    except Exception:
        return None


def _resolve_default_plugins_dir() -> Path:
    """Resolve active Antigravity plugins dir across App, CLI, IDE, and custom clones."""
    env_override = os.environ.get("AGY_PLUGINS_DIR", "").strip()
    if env_override and "${" not in env_override:
        return Path(env_override)
    gemini_dir = os.environ.get("ANTIGRAVITY_GEMINI_DIR", "").strip()
    if gemini_dir and "${" not in gemini_dir:
        config_rel = os.environ.get("ANTIGRAVITY_CONFIG_REL_DIR", "").strip() or "config"
        return Path(gemini_dir) / config_rel / "plugins"
    sibling_plugins = _PLUGIN_ROOT.parent
    if sibling_plugins.name.lower() == "plugins" and _safe_is_dir(sibling_plugins):
        return sibling_plugins
    return Path.home() / ".gemini" / "config" / "plugins"


def _is_always_on_rule_file(rule_path: Path) -> bool:
    """Return False if a rule file declares a non-always_on YAML frontmatter trigger."""
    try:
        with rule_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            head = fh.read(1024)
    except OSError:
        return True
    stripped = head.lstrip()
    if not stripped.startswith("---"):
        return True
    lines = stripped.splitlines()
    if not lines or lines[0].strip() != "---":
        return True
    for line in lines[1:30]:
        s = line.strip()
        if s == "---":
            break
        if s.lower().startswith("trigger:"):
            val = s.split(":", 1)[1].strip().strip("\"'").lower()
            if val and val != "always_on":
                return False
            return True
    return True


def _clean_env_dir(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if not val or "${" in val:
        return ""
    upper = val.upper()
    if "%PLUGIN_" in upper or "%ANTIGRAVITY_" in upper:
        return ""
    return val


def _is_reparse_or_link(path: Path) -> bool:
    """Return True if path itself is an NTFS junction, reparse point, or symlink."""
    path_str = str(path)
    try:
        isjunction = getattr(os.path, "isjunction", None)
        if callable(isjunction) and isjunction(path_str):
            return True
    except OSError:
        pass
    try:
        if os.path.islink(path_str):
            return True
    except OSError:
        pass
    if os.name == "nt":
        try:
            st = os.lstat(path_str)
            attrs = getattr(st, "st_file_attributes", 0)
            if isinstance(attrs, int) and (attrs & _FILE_ATTRIBUTE_REPARSE_POINT):
                return True
        except OSError:
            pass
    return False


def _path_is_or_via_junction(path: Path) -> tuple[bool, str]:
    """Detect whether path or any ancestor traverses a junction/symlink and return realpath."""
    try:
        logical_str = os.path.normpath(os.path.abspath(str(path)))
    except OSError:
        logical_str = os.path.normpath(str(path))

    try:
        real_str = os.path.normpath(os.path.realpath(logical_str))
    except OSError:
        real_str = logical_str

    is_junction = False
    cur = Path(logical_str)
    for _ in range(16):
        if cur.parent == cur:
            break
        if _is_reparse_or_link(cur):
            is_junction = True
            break
        cur = cur.parent

    # Also honor symlink/junction redirection (and mocked realpath) when not an 8.3 short path.
    if not is_junction and "~" not in logical_str and "~" not in real_str:
        if os.path.normcase(logical_str) != os.path.normcase(real_str):
            is_junction = True

    return is_junction, real_str


def _is_clone_username() -> bool:
    """Detect isolated Antigravity clone user identity dynamically without hardcoded usernames."""
    candidates: list[str] = []
    for env_key in ("USERNAME", "USER"):
        val = os.environ.get(env_key, "").strip()
        if val:
            candidates.append(val)
    try:
        home_name = Path.home().name
        if home_name:
            candidates.append(home_name)
    except Exception:
        pass
    for raw in candidates:
        low = raw.lower()
        if "antigravity" in low and "clone" in low:
            return True
    return False


def _resolve_runtime_plugin_root(plugin_root: Path | None = None) -> Path:
    """Resolve logical plugin root preserving NTFS junction paths when present."""
    env_root = _clean_env_dir("PLUGIN_ROOT")
    if plugin_root is not None:
        cand = Path(plugin_root)
        if env_root:
            try:
                env_path = Path(env_root)
                env_is_junc, env_real = _path_is_or_via_junction(env_path)
                cand_real = os.path.normpath(os.path.realpath(str(cand)))
                if env_is_junc and os.path.normcase(env_real) == os.path.normcase(cand_real):
                    return env_path
            except OSError:
                pass
        return cand
    if env_root:
        return Path(env_root)
    return Path(os.path.abspath(__file__)).parent.parent


def _resolve_runtime_data_dir(data_dir: Path | None = None) -> Path:
    """Resolve logical plugin_data dir preserving NTFS junction paths when present."""
    if data_dir is not None:
        return Path(data_dir)
    if _harness_core is not None and hasattr(_harness_core, "get_plugin_data_dir"):
        try:
            return Path(_harness_core.get_plugin_data_dir())
        except Exception:
            pass
    env_data = _clean_env_dir("PLUGIN_DATA")
    if env_data:
        return Path(env_data)
    app_data = _clean_env_dir("ANTIGRAVITY_APP_DATA_DIR")
    if app_data:
        return Path(app_data) / "plugin_data" / "agy-harness-kit"
    return Path.home() / ".gemini" / "antigravity" / "plugin_data" / "agy-harness-kit"


def _probe_dir_writable(dir_path: Path) -> bool:
    """Verify real filesystem write permission via a transient probe file (zero stray files)."""
    try:
        if _safe_exists(dir_path):
            if not _safe_is_dir(dir_path):
                return False
            probe_dir = dir_path
        else:
            cur = dir_path.parent
            while cur != cur.parent and not _safe_exists(cur):
                cur = cur.parent
            if not _safe_is_dir(cur):
                return False
            probe_dir = cur

        probe_file = probe_dir / f".agy_write_probe_{os.getpid()}_{time.monotonic_ns()}.tmp"
        fd = os.open(str(probe_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.write(fd, b"ok")
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(str(probe_file))
            except OSError:
                pass
        return True
    except OSError:
        return False


def _read_plugin_version(eff_root: Path) -> str:
    """Read plugin version from plugin.json with safe v2.1.0 fallback."""
    manifest = _read_json_safe(eff_root / "plugin.json")
    if isinstance(manifest, dict):
        ver = manifest.get("version")
        if isinstance(ver, str) and ver.strip():
            return ver.strip()
    return "2.1.0"


def _inspect_runtime_env(
    *,
    plugin_root: Path | None = None,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Collect Main/Clone runtime diagnostics, junction topology, and plugin_data writability."""
    eff_root = _resolve_runtime_plugin_root(plugin_root)
    eff_data = _resolve_runtime_data_dir(data_dir)

    try:
        plugin_root_str = os.path.normpath(os.path.abspath(str(eff_root)))
    except OSError:
        plugin_root_str = os.path.normpath(str(eff_root))

    try:
        plugin_data_str = os.path.normpath(os.path.abspath(str(eff_data)))
    except OSError:
        plugin_data_str = os.path.normpath(str(eff_data))

    plugin_root_is_junction, plugin_root_real = _path_is_or_via_junction(eff_root)
    plugin_data_is_junction, plugin_data_real = _path_is_or_via_junction(eff_data)
    running_as_clone = _is_clone_username() or plugin_root_is_junction or plugin_data_is_junction
    plugin_data_writable = _probe_dir_writable(eff_data)
    shared_state_ok = (
        bool(plugin_data_writable and plugin_data_is_junction)
        if running_as_clone
        else bool(plugin_data_writable)
    )
    version = _read_plugin_version(eff_root)

    return {
        "version": version,
        "mode": "clone" if running_as_clone else "main",
        "running_as_clone": running_as_clone,
        "plugin_root": plugin_root_str,
        "plugin_root_real": plugin_root_real,
        "plugin_root_is_junction": plugin_root_is_junction,
        "plugin_data_dir": plugin_data_str,
        "plugin_data_real": plugin_data_real,
        "plugin_data_is_junction": plugin_data_is_junction,
        "plugin_data_writable": plugin_data_writable,
        "shared_state_ok": shared_state_ok,
    }


def inspect_agy_health(
    plugins_dir: Path | None = None,
    *,
    plugin_root: Path | None = None,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Read-only audit of Antigravity plugins computing rules token budget, health, and runtime_env.

    SECURITY: Never reads ~/.gemini/config/config.json, never returns env vars,
    tokens, credentials, or secret files.
    """
    base_dir = Path(plugins_dir) if plugins_dir is not None else _resolve_default_plugins_dir()
    runtime_env = _inspect_runtime_env(plugin_root=plugin_root, data_dir=data_dir)

    rules_files: list[dict[str, Any]] = []
    plugins: list[dict[str, Any]] = []
    hooks_count = 0
    mcp_servers_count = 0

    if _safe_is_dir(base_dir):
        try:
            entries = sorted(base_dir.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            entries = []

        for pdir in entries:
            if not _safe_is_dir(pdir) or pdir.name.startswith("."):
                continue

            # 1. Plugin metadata (only safe non-secret fields from JSON/JSONC plugin.json)
            manifest_path = pdir / "plugin.json"
            has_manifest = _safe_is_file(manifest_path)
            manifest = _read_json_safe(manifest_path) if has_manifest else None
            if isinstance(manifest, dict):
                if manifest.get("disabled") is True:
                    continue
                plugin_name = str(manifest.get("name") or pdir.name)
                display_name = str(
                    manifest.get("displayName") or manifest.get("name") or pdir.name
                )
            else:
                plugin_name = pdir.name
                display_name = pdir.name

            # 2. Always-on rules files scan under <plugin>/rules/
            plugin_has_rules = False
            rules_dir = pdir / "rules"
            if _safe_is_dir(rules_dir):
                try:
                    candidates = sorted(rules_dir.rglob("*"), key=lambda p: str(p).lower())
                except OSError:
                    candidates = []
                for rf in candidates:
                    if not _safe_is_file(rf):
                        continue
                    rel_parts = rf.relative_to(rules_dir).parts
                    if any(part.startswith(".") or part in _SKIP_SCAN_DIRS for part in rel_parts):
                        continue
                    if rf.suffix.lower() not in _RULE_EXTENSIONS:
                        continue
                    if not _is_always_on_rule_file(rf):
                        continue
                    try:
                        size_bytes = rf.stat().st_size
                    except OSError:
                        continue
                    est_tokens = (size_bytes + 3) // 4
                    rules_files.append(
                        {
                            "plugin": plugin_name,
                            "path": os.path.normpath(str(rf)),
                            "bytes": size_bytes,
                            "est_tokens": est_tokens,
                        }
                    )
                    plugin_has_rules = True

            # 3. Hooks count (native plugins load root hooks.json only; never reads secrets)
            plugin_hooks = 0
            hook_candidates = (
                (pdir / "hooks.json",)
                if has_manifest
                else (pdir / "hooks.json", pdir / "hooks" / "hooks.json")
            )
            for hook_file in hook_candidates:
                if _safe_is_file(hook_file):
                    hook_data = _read_json_safe(hook_file)
                    if hook_data is not None:
                        plugin_hooks += _count_hook_entries(hook_data)
            hooks_count += plugin_hooks

            # 4. MCP server count (counts server names ONLY; never reads env/headers/urls)
            plugin_mcp = 0
            mcp_file = pdir / "mcp_config.json"
            if _safe_is_file(mcp_file):
                mcp_data = _read_json_safe(mcp_file)
                if isinstance(mcp_data, dict):
                    servers_map = mcp_data.get("mcpServers")
                    if isinstance(servers_map, dict):
                        plugin_mcp = len(servers_map)
            mcp_servers_count += plugin_mcp

            plugins.append(
                {
                    "dir": pdir.name,
                    "name": plugin_name,
                    "displayName": display_name,
                    "hasHooks": plugin_hooks > 0,
                    "hasMcp": plugin_mcp > 0,
                    "hasRules": plugin_has_rules,
                }
            )

    rules_files.sort(key=lambda item: (-int(item["bytes"]), str(item["plugin"]).lower()))
    rules_estimated_tokens = sum(int(item["est_tokens"]) for item in rules_files)
    recommendations = _build_recommendations(
        rules_estimated_tokens=rules_estimated_tokens,
        rules_files=rules_files,
        plugins=plugins,
        hooks_count=hooks_count,
        mcp_servers_count=mcp_servers_count,
        base_exists=_safe_is_dir(base_dir),
        runtime_env=runtime_env,
    )

    return {
        "rules_budget_limit": RULES_BUDGET_LIMIT_TOKENS,
        "rules_estimated_tokens": rules_estimated_tokens,
        "rules_files": rules_files,
        "plugins": plugins,
        "hooks_count": hooks_count,
        "mcp_servers_count": mcp_servers_count,
        "runtime_env": runtime_env,
        "recommendations": recommendations,
    }


def _build_recommendations(
    *,
    rules_estimated_tokens: int,
    rules_files: list[dict[str, Any]],
    plugins: list[dict[str, Any]],
    hooks_count: int,
    mcp_servers_count: int,
    base_exists: bool,
    runtime_env: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    recs: list[dict[str, str]] = []
    idx = 1

    def add(priority: str, title: str, detail: str) -> None:
        nonlocal idx
        recs.append(
            {
                "id": f"rec_{idx}",
                "priority": priority,
                "title": title,
                "detail": detail,
            }
        )
        idx += 1

    def add_runtime_env_issues() -> None:
        if not isinstance(runtime_env, dict):
            return
        if runtime_env.get("shared_state_ok", True):
            return
        is_clone = bool(runtime_env.get("running_as_clone", False))
        writable = bool(runtime_env.get("plugin_data_writable", True))
        data_is_junc = bool(runtime_env.get("plugin_data_is_junction", False))
        if is_clone and not writable:
            add(
                "high",
                "Клон не может записывать в каталог данных плагина (plugin_data)",
                (
                    "В изолированной среде клона отсутствуют права NTFS Modify на каталог "
                    "plugin_data — настройки, метрики и File Deck не сохраняются. "
                    "Обновите права доступа клона на общий каталог .gemini."
                ),
            )
        elif is_clone and not data_is_junc:
            add(
                "medium",
                "В режиме клона plugin_data не связан через NTFS-junction",
                (
                    "Каталог plugin_data работает локально в профиле клона и не ссылается на "
                    "основной профиль — настройки и File Deck не синхронизируются между окнами."
                ),
            )
        elif not writable:
            add(
                "high",
                "Нет прав на запись в каталог данных плагина (plugin_data)",
                (
                    "Не удалось записать тестовый файл в plugin_data. Проверьте права NTFS "
                    "на каталог данных Antigravity Harness Kit."
                ),
            )

    if not base_exists:
        add_runtime_env_issues()
        add(
            "low",
            "Каталог пользовательских плагинов ещё не создан",
            "Директория ~/.gemini/config/plugins/ не найдена. После установки плагинов здесь отобразится аудит правил и хуков.",
        )
        return recs

    add_runtime_env_issues()

    pct = round((rules_estimated_tokens / RULES_BUDGET_LIMIT_TOKENS) * 100, 1)
    if rules_estimated_tokens > RULES_BUDGET_LIMIT_TOKENS:
        top = rules_files[0] if rules_files else None
        top_hint = (
            f" Самый крупный файл: {top['plugin']} (~{top['est_tokens']} токенов)."
            if top
            else ""
        )
        add(
            "high",
            "Превышен бюджет токенов глобальных правил",
            (
                f"Оценка объёма правил: {rules_estimated_tokens} из {RULES_BUDGET_LIMIT_TOKENS} "
                f"токенов ({pct}%). Перенесите подробные инструкции из rules/ в skills/*/SKILL.md "
                f"(ленивая загрузка по запросу).{top_hint}"
            ),
        )
    elif rules_estimated_tokens >= int(RULES_BUDGET_LIMIT_TOKENS * 0.7):
        add(
            "medium",
            "Высокая загрузка бюджета правил (>70%)",
            (
                f"Использовано ~{rules_estimated_tokens} из {RULES_BUDGET_LIMIT_TOKENS} токенов "
                f"({pct}%). Старайтесь держать каждый файл rules/ компактным (<4 КБ), чтобы "
                "не размывать внимание модели."
            ),
        )

    oversized = [rf for rf in rules_files if int(rf["bytes"]) > 4096]
    if oversized:
        names = ", ".join(
            f"{rf['plugin']} ({round(int(rf['bytes']) / 1024, 1)} КБ)"
            for rf in oversized[:4]
        )
        add(
            "medium",
            "Найдены крупные файлы правил (>4 КБ)",
            (
                f"Крупные файлы rules/ загружаются в каждый ход: {names}. "
                "Оставьте в rules/ только краткие инварианты, а детали вынесите в SKILL.md."
            ),
        )

    if hooks_count > 12:
        add(
            "medium",
            "Большое число активных хуков",
            (
                f"Обнаружено {hooks_count} записей в hooks.json. Убедитесь, что хуки запускаются "
                "через `python -S` и укладываются в <150 мс, чтобы не замедлять каждый шаг агента."
            ),
        )

    if mcp_servers_count > 6:
        add(
            "medium",
            "Много подключённых MCP-серверов",
            (
                f"Зарегистрировано {mcp_servers_count} MCP-серверов. Каждый сервер добавляет схемы "
                "инструментов в контекст — отключайте редко используемые плагины в Plugins Manager."
            ),
        )

    if not recs:
        add(
            "low",
            "Конфигурация Harness и плагинов в норме",
            (
                f"Бюджет правил: ~{rules_estimated_tokens} / {RULES_BUDGET_LIMIT_TOKENS} токенов "
                f"({pct}%), плагинов: {len(plugins)}, хуков: {hooks_count}, MCP-серверов: {mcp_servers_count}."
            ),
        )

    return recs
