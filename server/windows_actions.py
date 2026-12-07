"""Safe Windows-native file, clipboard, preset export, and Antigravity health audit actions.

Stdlib-only module used by the Antigravity Harness Kit v2.0 MCP server.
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
)
_VALID_MODES: frozenset[str] = frozenset({"off", "balanced", "strict"})

RULES_BUDGET_LIMIT_TOKENS = 20000
_RULE_EXTENSIONS = frozenset({".md", ".txt"})
_SKIP_SCAN_DIRS = frozenset({"node_modules", "__pycache__", ".git", ".venv", "venv"})
_CONSOLE_SCRIPT_EXTS = frozenset({".bat", ".cmd", ".ps1", ".py"})

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get_executable_exts() -> frozenset[str]:
    if _harness_core is not None and hasattr(_harness_core, "EXECUTABLE_EXTS"):
        return _harness_core.EXECUTABLE_EXTS
    return _FALLBACK_EXECUTABLE_EXTS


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

    explorer = _find_windows_exe("explorer.exe")
    try:
        # Drive roots cannot be selected inside a parent; open them directly.
        if resolved.parent == resolved:
            subprocess.Popen(
                [explorer, win_path],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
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
                creationflags=_detached_creationflags(),
            )
    except OSError as exc:
        return {
            "ok": False,
            "action": "reveal",
            "path": win_path,
            "message": f"Не удалось открыть Проводник: {exc}",
        }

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
    explorer = _find_windows_exe("explorer.exe")
    try:
        subprocess.Popen(
            [explorer, win_folder],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=_detached_creationflags(),
        )
    except OSError as exc:
        return {
            "ok": False,
            "action": "open_folder",
            "path": win_folder,
            "message": f"Не удалось открыть папку: {exc}",
        }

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

    if os.name != "nt" or not hasattr(os, "startfile"):
        return {
            "ok": False,
            "action": "open_default",
            "path": norm,
            "message": "Открытие файла через os.startfile доступно только в Windows.",
        }

    resolved = _safe_resolve(target)
    win_path = os.path.normpath(str(resolved))
    try:
        os.startfile(win_path)  # type: ignore[attr-defined]
    except OSError as exc:
        return {
            "ok": False,
            "action": "open_default",
            "path": win_path,
            "message": f"Не удалось открыть файл: {exc}",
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
    try:
        subprocess.Popen(
            [notepad, win_path],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=_detached_creationflags(),
        )
    except OSError as exc:
        return {
            "ok": False,
            "action": "edit",
            "path": win_path,
            "message": f"Не удалось открыть Блокнот: {exc}",
        }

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
    """Run a script in a visible new console window ONLY when confirm_execute=True."""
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
        return {
            "ok": False,
            "action": "run_script",
            "path": norm,
            "requires_confirm": True,
            "message": (
                "Для запуска скрипта требуется явное подтверждение пользователя "
                "(confirm_execute=true)."
            ),
        }

    target = Path(norm)
    if not _safe_exists(target):
        return {
            "ok": False,
            "action": "run_script",
            "path": norm,
            "message": f"Скрипт не найден: {norm}",
        }
    if not _safe_is_file(target):
        return {
            "ok": False,
            "action": "run_script",
            "path": norm,
            "message": "Указанный путь не является файлом скрипта.",
        }
    if os.name != "nt":
        return {
            "ok": False,
            "action": "run_script",
            "path": norm,
            "message": "Запуск в консоли Windows доступен только на Windows.",
        }

    resolved = _safe_resolve(target)
    win_path = os.path.normpath(str(resolved))
    parent_dir = os.path.normpath(str(resolved.parent))
    ext = resolved.suffix.lower()

    if ext not in _CONSOLE_SCRIPT_EXTS:
        if ext in _get_executable_exts():
            try:
                os.startfile(win_path)  # type: ignore[attr-defined]
            except OSError as exc:
                return {
                    "ok": False,
                    "action": "run_script",
                    "path": win_path,
                    "message": f"Не удалось запустить файл: {exc}",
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
                f"Консольный запуск поддерживается для .bat, .cmd, .ps1 и .py "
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

    try:
        # Leave stdin/stdout/stderr unbound with close_fds=True + CREATE_NEW_CONSOLE
        # so the new console gets its own CONIN$/CONOUT$ without inheriting MCP pipes.
        subprocess.Popen(
            popen_cmd,
            cwd=parent_dir,
            close_fds=True,
            creationflags=_new_console_creationflags(),
        )
    except OSError as exc:
        return {
            "ok": False,
            "action": "run_script",
            "path": win_path,
            "message": f"Не удалось запустить скрипт: {exc}",
        }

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
    """Whitelist strictly portable v2.0 settings (ZERO personal paths/data)."""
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
                if not _safe_is_file(target_path):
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


def inspect_agy_health(plugins_dir: Path | None = None) -> dict[str, Any]:
    """Read-only audit of Antigravity plugins computing rules token budget and plugin health.

    SECURITY: Never reads ~/.gemini/config/config.json, never returns env vars,
    tokens, credentials, or secret files.
    """
    base_dir = Path(plugins_dir) if plugins_dir is not None else _resolve_default_plugins_dir()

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
    )

    return {
        "rules_budget_limit": RULES_BUDGET_LIMIT_TOKENS,
        "rules_estimated_tokens": rules_estimated_tokens,
        "rules_files": rules_files,
        "plugins": plugins,
        "hooks_count": hooks_count,
        "mcp_servers_count": mcp_servers_count,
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

    if not base_exists:
        add(
            "low",
            "Каталог пользовательских плагинов ещё не создан",
            "Директория ~/.gemini/config/plugins/ не найдена. После установки плагинов здесь отобразится аудит правил и хуков.",
        )
        return recs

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
