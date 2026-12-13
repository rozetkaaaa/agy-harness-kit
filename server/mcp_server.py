#!/usr/bin/env python3
"""Stdlib-only MCP JSON-RPC 2.0 stdio server for Antigravity Harness Kit v2.1.

Implements the MCP Apps (SEP-1865) and Antigravity UI entrypoints specification:
- Resources:
  * ``ui://agy-harness/app.html`` (``text/html;profile=mcp-app``, Studio UI)
  * ``ui://agy-harness/card.html`` (``text/html;profile=mcp-app``, lightweight File Card UI)
- Model + App tools:
  * ``open_harness_studio`` (``surfaceMode="studio"``, ``aux_pane`` + ``global`` entrypoints)
  * ``present_files`` (``embed`` single-file card / ``inline`` / ``compact`` / ``deck``,
    single-file shorthand ``path``/``title``/``role``/``group`` + ``items`` + legacy ``paths``)
- App-only tools (``visibility: ["app"]``):
  ``app_get_state``, ``app_update_settings``, ``app_reset_metrics``,
  ``app_file_action``, ``app_add_file``, ``app_export_preset``,
  ``app_check_update``, ``app_apply_update``

Supports both standard MCP newline-delimited JSON-RPC 2.0 (UTF-8) AND
Content-Length framed JSON-RPC 2.0 on stdin/stdout, flushing immediately, with
clean Windows binary-mode stdio and graceful BrokenPipe/EOF handling.
All diagnostics go strictly to stderr so stdout remains valid JSON-RPC.
"""

from __future__ import annotations

import errno
import importlib
import inspect
import json
import os
from pathlib import Path
import stat
import sys
import traceback
from typing import Any, BinaryIO

# Ensure sibling modules (`scripts/harness_core.py` and `server/windows_actions.py`) are importable.
_SERVER_DIR = Path(__file__).resolve().parent
_PLUGIN_ROOT_DEFAULT = _SERVER_DIR.parent
_SCRIPTS_DIR = _PLUGIN_ROOT_DEFAULT / "scripts"
for _p in (str(_SCRIPTS_DIR), str(_SERVER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import harness_core  # noqa: E402
import windows_actions  # noqa: E402

SERVER_NAME = "agy-harness-kit-harness"
SERVER_VERSION = "2.1.0"
DEFAULT_PROTOCOL_VERSION = "2025-03-26"

APP_RESOURCE_URI = "ui://agy-harness/app.html"
CARD_RESOURCE_URI = "ui://agy-harness/card.html"
APP_RESOURCE_MIME = "text/html;profile=mcp-app"
APP_HTML_MAX_BYTES = 10 * 1024 * 1024  # 10 MiB MCP Apps host limit
MAX_CONTENT_LENGTH_BYTES = 16 * 1024 * 1024  # Guard against malformed huge headers

VALID_TABS = frozenset({"toggles", "files", "audit"})
VALID_MODES = frozenset({"off", "balanced", "strict"})
VALID_LAYOUTS = frozenset({"embed", "inline", "compact", "deck"})
_FALLBACK_BINARY_EXEC_EXTS = frozenset({".exe", ".msi", ".com", ".scr", ".lnk"})
VALID_FILE_ACTIONS = (
    "reveal",
    "open_folder",
    "open_default",
    "edit",
    "run_script",
    "copy_path",
    "copy_folder",
    "pin",
    "remove",
    "clear_unpinned",
)

_FALLBACK_HTML = """<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Antigravity Harness Kit</title>
  <style>
    body {
      margin: 0;
      padding: 16px;
      font-family: var(--font-sans, system-ui, -apple-system, sans-serif);
      background: var(--color-background-primary, #141418);
      color: var(--color-text-primary, #f2f2f5);
    }
    .box {
      max-width: 560px;
      margin: 0 auto;
      padding: 14px 16px;
      border-radius: 8px;
      border: 1px solid var(--color-border-primary, rgba(127, 127, 127, 0.22));
      background: var(--color-background-secondary, #1c1c24);
    }
    h1 { margin: 0 0 6px; font-size: 14px; font-weight: 600; }
    p { margin: 0; font-size: 12px; line-height: 1.5; color: var(--color-text-secondary, #a1a1aa); }
  </style>
</head>
<body>
  <div class="box">
    <h1>Antigravity Harness Kit v2.1</h1>
    <p>Собранный файл интерфейса <code>ui/dist/harness_app.html</code> пока не найден. Запустите <code>node ui/build.mjs</code> или задайте <code>AGY_HARNESS_APP_HTML</code>.</p>
  </div>
</body>
</html>
"""

_FALLBACK_CARD_HTML = """<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>File Deck Card</title>
  <style>
    body {
      margin: 0;
      padding: 8px;
      font-family: var(--font-sans, system-ui, -apple-system, sans-serif);
      background: var(--color-background-primary, #141418);
      color: var(--color-text-primary, #f2f2f5);
    }
    .box {
      padding: 10px 12px;
      border-radius: 8px;
      border: 1px solid var(--color-border-primary, rgba(127, 127, 127, 0.22));
      background: var(--color-background-secondary, #1c1c24);
      font-size: 12px;
      line-height: 1.45;
      color: var(--color-text-secondary, #a1a1aa);
    }
  </style>
</head>
<body>
  <div class="box">Собранный файл карточки <code>ui/dist/harness_card.html</code> пока не найден. Запустите <code>node ui/build.mjs</code> или задайте <code>AGY_HARNESS_CARD_HTML</code>.</div>
</body>
</html>
"""


def _log_stderr(msg: str) -> None:
    try:
        sys.stderr.write(f"[agy-harness-mcp] {msg}\n")
        sys.stderr.flush()
    except Exception:
        pass


def _enable_windows_binary_stdio() -> None:
    """Force stdin/stdout into binary mode on Windows to avoid CRLF mangling."""
    if os.name != "nt":
        return
    try:
        import msvcrt  # type: ignore[import-not-found]

        for stream in (sys.stdin, sys.stdout):
            if stream is not None and hasattr(stream, "fileno"):
                try:
                    msvcrt.setmode(stream.fileno(), os.O_BINARY)
                except Exception:
                    pass
    except Exception:
        pass


def _record_recent_with_metadata(
    paths: list[str],
    *,
    source: str,
    metadata_by_path: dict[str, dict[str, str]] | None = None,
    data_dir: Path | None = None,
) -> int:
    """Call harness_core.record_recent_files safely across v1 and v2 signatures."""
    if not paths:
        return 0
    fn = harness_core.record_recent_files
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        params = {}

    if "metadata_by_path" in params and metadata_by_path:
        return int(
            fn(
                paths,
                source=source,
                metadata_by_path=metadata_by_path,
                data_dir=data_dir,
            )
        )
    return int(fn(paths, source=source, data_dir=data_dir))


def _clean_meta_text(value: Any, max_len: int = 160) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.replace("\r", " ").replace("\n", " ").split()).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def _get_binary_exec_exts() -> frozenset[str]:
    exts = getattr(harness_core, "BINARY_EXEC_EXTS", None)
    if isinstance(exts, (set, frozenset)):
        return frozenset(str(e).lower() for e in exts)
    return _FALLBACK_BINARY_EXEC_EXTS


def _is_remote_unc_path(path_str: str) -> bool:
    """Return True for remote UNC or device namespace paths (preventing SMB/NTLM I/O)."""
    if not path_str:
        return False
    cleaned = path_str.replace("/", "\\")
    if not cleaned.startswith("\\\\"):
        return False
    # Allow ONLY local extended-length drive paths: \\?\X:\...
    if cleaned.startswith("\\\\?\\") and len(cleaned) >= 7:
        if (
            cleaned[4].isascii()
            and cleaned[4].isalpha()
            and cleaned[5] == ":"
            and cleaned[6] == "\\"
        ):
            return False
    return True


def _annotate_item_exists(item: dict[str, Any]) -> dict[str, Any]:
    """Safely annotate a File Deck item with live local `exists` status without touching UNC paths."""
    raw_path = item.get("path")
    if not isinstance(raw_path, str):
        item["exists"] = False
        return item
    path_str = raw_path.strip()
    if (
        not path_str
        or "\x00" in path_str
        or "\r" in path_str
        or "\n" in path_str
        or path_str.lower().startswith("file://")
        or _is_remote_unc_path(path_str)
    ):
        item["exists"] = False
        return item
    try:
        item["exists"] = bool(os.path.exists(path_str))
    except (OSError, ValueError, TypeError):
        item["exists"] = False
    return item


def _ensure_item_v21_fields(item: dict[str, Any]) -> dict[str, Any]:
    """Ensure v2.1 file classification fields exist defensively (even for older cores/stores)."""
    if "is_binary_executable" not in item or not isinstance(item.get("is_binary_executable"), bool):
        is_folder = bool(item.get("is_folder", False))
        ext = str(item.get("ext") or "").lower()
        if not ext and isinstance(item.get("path"), str):
            ext = Path(item["path"]).suffix.lower()
        item["is_binary_executable"] = (not is_folder) and (ext in _get_binary_exec_exts())
    return item


def _ensure_files_v21(
    files: list[dict[str, Any]],
    *,
    check_exists: bool = True,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for it in files:
        if not isinstance(it, dict):
            continue
        item = _ensure_item_v21_fields(dict(it))
        if check_exists:
            _annotate_item_exists(item)
        result.append(item)
    return result


def _build_tool_definitions() -> list[dict[str, Any]]:
    """Return MCP tools/list descriptors conforming to SEP-1865 & Phase 0 Contract §2.8."""
    return [
        {
            "name": "open_harness_studio",
            "title": "Harness & Files Studio",
            "description": (
                "Открывает студию Antigravity Harness Kit v2.1: калибровка баланса "
                "(анти-подхалимство / анти-упрямство), живая телеметрия, File Deck для Windows, "
                "диагностика Clone и автообновления. Все аргументы необязательны."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "tab": {
                        "type": "string",
                        "enum": ["toggles", "files", "audit"],
                        "description": "Стартовая вкладка студии: toggles, files или audit.",
                    },
                    "highlight_path": {
                        "type": "string",
                        "description": "Необязательный локальный путь к файлу для выделения в File Deck.",
                    },
                },
            },
            "_meta": {
                "ui": {
                    "resourceUri": APP_RESOURCE_URI,
                    "visibility": ["model", "app"],
                },
                "com.google.antigravity/ui": {
                    "entrypoints": [
                        {"type": "aux_pane", "title": "Harness & Files"},
                        {"type": "global", "title": "Harness Kit"},
                    ]
                },
            },
        },
        {
            "name": "present_files",
            "title": "Встроить карточку файла (File Deck)",
            "description": (
                "Встраивает интерактивную карточку файла прямо в ответ (layout='embed' по умолчанию "
                "для 1 файла через сокращённый формат `path`/`title`/`role`/`group`, 'inline' для 2–4, "
                "'compact' для >=5, 'deck' для полного File Deck) с безопасными действиями Windows "
                "(Открыть/Запустить/Редактор, Проводник, Папка, Копировать, Превью). "
                "Встроенная карточка файла показана прямо в этом месте ответа — НЕ дублируйте рядом "
                "имя файла, markdown-ссылку или путь в бэктиках. Вызывайте по месту упоминания в тексте "
                "(interleaved), не сваливая все файлы одним списком в начале ответа."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": (
                            "Сокращённый формат для 1 файла: локальный путь Windows или file:/// URI "
                            "(автоматически выбирает layout='embed')."
                        ),
                    },
                    "title": {
                        "type": "string",
                        "description": (
                            "Необязательный заголовок файла (при одиночном `path`) "
                            "или заголовок контекстного блока файлов."
                        ),
                    },
                    "role": {
                        "type": "string",
                        "description": "Краткое пояснение роли файла (используется вместе с одиночным `path`).",
                    },
                    "group": {
                        "type": "string",
                        "description": "Необязательное имя логической группы (используется вместе с одиночным `path`).",
                    },
                    "items": {
                        "type": "array",
                        "description": "Контекстный список файлов с названием, ролью и группой.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "path": {
                                    "type": "string",
                                    "description": "Локальный путь Windows или file:/// URI.",
                                },
                                "title": {
                                    "type": "string",
                                    "description": "Короткий человекочитаемый заголовок файла.",
                                },
                                "role": {
                                    "type": "string",
                                    "description": "Краткое пояснение, зачем файл нужен пользователю.",
                                },
                                "group": {
                                    "type": "string",
                                    "description": "Необязательное имя логической группы.",
                                },
                            },
                            "required": ["path"],
                        },
                    },
                    "paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Обратно-совместимый список локальных путей Windows или file:/// URI.",
                    },
                    "layout": {
                        "type": "string",
                        "enum": ["embed", "inline", "compact", "deck"],
                        "description": (
                            "Режим карточки: embed (по умолчанию при 1 файле — встроенная карточка без шапки), "
                            "inline (2–4 файла), compact (>=5 файлов) или deck (полный File Deck)."
                        ),
                    },
                },
            },
            "_meta": {
                "ui": {
                    "resourceUri": CARD_RESOURCE_URI,
                    "visibility": ["model", "app"],
                }
            },
        },
        {
            "name": "app_get_state",
            "title": "Получить состояние Harness Kit",
            "description": "Внутренний инструмент UI: возвращает настройки, метрики, File Deck и аудит плагинов.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "include_health": {
                        "type": "boolean",
                        "description": "Включать ли аудит плагинов и бюджета правил (по умолчанию true).",
                    }
                },
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_update_settings",
            "title": "Обновить настройки Harness Kit",
            "description": "Внутренний инструмент UI: атомарно обновляет settings.json.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "patch": {
                        "type": "object",
                        "description": "Словарь изменяемых параметров настроек.",
                    }
                },
                "required": ["patch"],
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_reset_metrics",
            "title": "Сбросить счётчики телеметрии",
            "description": "Внутренний инструмент UI: обнуляет metrics.json.",
            "inputSchema": {
                "type": "object",
                "properties": {},
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_file_action",
            "title": "Выполнить действие над файлом File Deck",
            "description": (
                "Внутренний инструмент UI: безопасные Windows-действия над файлом "
                "(Проводник, папка, открытие, Блокнот, подтверждённый запуск скрипта, "
                "буфер обмена, закрепление и удаление)."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": list(VALID_FILE_ACTIONS),
                        "description": "Код действия над файлом.",
                    },
                    "path": {
                        "type": "string",
                        "description": "Локальный путь к файлу или папке.",
                    },
                    "file_id": {
                        "type": "string",
                        "description": "Идентификатор элемента в recent_files.json.",
                    },
                    "confirm_execute": {
                        "type": "boolean",
                        "description": "Явное подтверждение пользователя для запуска исполняемого файла/скрипта.",
                    },
                },
                "required": ["action"],
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_add_file",
            "title": "Добавить путь в File Deck",
            "description": "Внутренний инструмент UI: вручную добавляет файл или папку в File Deck.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Локальный путь Windows или file:/// URI.",
                    },
                    "title": {
                        "type": "string",
                        "description": "Необязательный короткий заголовок файла.",
                    },
                    "role": {
                        "type": "string",
                        "description": "Необязательное описание роли файла.",
                    },
                    "group": {
                        "type": "string",
                        "description": "Необязательное имя группы.",
                    },
                },
                "required": ["path"],
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_export_preset",
            "title": "Сохранить пресет настроек для переноса",
            "description": (
                "Внутренний инструмент UI: экспортирует текущие калиброванные тумблеры в "
                "defaults/settings.preset.json без личных данных и путей."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "write_to_plugin_defaults": {
                        "type": "boolean",
                        "description": "Записать пресет в defaults/settings.preset.json (по умолчанию true).",
                    },
                    "copy_to_clipboard": {
                        "type": "boolean",
                        "description": "Скопировать JSON пресета в буфер обмена Windows (по умолчанию false).",
                    },
                },
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_check_update",
            "title": "Проверить обновления Harness Kit",
            "description": (
                "Внутренний инструмент UI: проверяет наличие новой версии Antigravity Harness Kit "
                "в GitHub Releases / release_manifest.json и обновляет кэш update_state.json."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "force": {
                        "type": "boolean",
                        "description": "Игнорировать кэш интервала и выполнить немедленную проверку (по умолчанию false).",
                    }
                },
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
        {
            "name": "app_apply_update",
            "title": "Установить обновление Harness Kit",
            "description": (
                "Внутренний инструмент UI: безопасно скачивает и устанавливает обновление плагина "
                "с проверкой SHA-256, резервным копированием и автоматическим откатом при ошибке."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "confirm": {
                        "type": "boolean",
                        "description": "Подтверждение установки обновления (по умолчанию true).",
                    },
                    "download_url": {
                        "type": "string",
                        "description": "Необязательный HTTPS URL архива релиза из GitHub.",
                    },
                    "expected_sha256": {
                        "type": "string",
                        "description": "Необязательная ожидаемая контрольная сумма SHA-256 архива.",
                    },
                },
            },
            "_meta": {
                "ui": {
                    "visibility": ["app"],
                }
            },
        },
    ]


def _build_resource_definitions() -> list[dict[str, Any]]:
    return [
        {
            "uri": APP_RESOURCE_URI,
            "name": "Antigravity Harness Studio",
            "title": "Harness Kit Studio & File Deck",
            "description": (
                "Интерактивный интерфейс Antigravity Harness Kit v2.1: калибровка баланса, "
                "живая телеметрия, встроенные карточки File Deck для Windows и автообновления."
            ),
            "mimeType": APP_RESOURCE_MIME,
            "_meta": {
                "ui": {
                    "prefersBorder": False,
                }
            },
        },
        {
            "uri": CARD_RESOURCE_URI,
            "name": "Antigravity Harness File Card",
            "title": "File Deck Card",
            "description": (
                "Лёгкая встроенная карточка файлов Antigravity Harness Kit v2.1 для Windows "
                "(режимы embed, inline, compact и deck) без накладных расходов Studio."
            ),
            "mimeType": APP_RESOURCE_MIME,
            "_meta": {
                "ui": {
                    "prefersBorder": False,
                }
            },
        },
    ]


class _UnknownToolError(Exception):
    """Raised when tools/call names a tool not registered on this MCP server."""


class HarnessMcpServer:
    """JSON-RPC 2.0 MCP server implementation (transport-agnostic core)."""

    def __init__(
        self,
        *,
        plugin_root: Path | None = None,
        data_dir: Path | None = None,
        plugins_dir: Path | None = None,
    ) -> None:
        self.plugin_root = plugin_root or harness_core.get_plugin_root()
        self.data_dir = data_dir  # None -> resolved dynamically via harness_core.get_plugin_data_dir()
        self.plugins_dir = plugins_dir
        self._tools = _build_tool_definitions()
        self._resources = _build_resource_definitions()
        self._html_cache: dict[str, tuple[str, int, int, str]] = {}
        self._initialized = False

    def _resolve_plugins_dir(self) -> Path | None:
        if self.plugins_dir is not None:
            return self.plugins_dir
        override = os.environ.get("AGY_PLUGINS_DIR", "").strip()
        if override:
            return Path(override)
        return None

    def _resolve_app_html_path(self) -> Path:
        env_html = os.environ.get("AGY_HARNESS_APP_HTML", "").strip()
        if env_html:
            return Path(env_html)
        return self.plugin_root / "ui" / "dist" / "harness_app.html"

    def _resolve_card_html_path(self) -> Path:
        env_html = os.environ.get("AGY_HARNESS_CARD_HTML", "").strip()
        if env_html:
            return Path(env_html)
        return self.plugin_root / "ui" / "dist" / "harness_card.html"

    def _import_updater(self) -> Any | None:
        """Lazy-import scripts/updater.py without failing if unavailable."""
        scripts_candidate = self.plugin_root / "scripts"
        if scripts_candidate.is_dir():
            s_str = str(scripts_candidate)
            if s_str not in sys.path:
                sys.path.insert(0, s_str)
        try:
            return importlib.import_module("updater")
        except ImportError:
            return None
        except Exception as exc:
            _log_stderr(f"Failed importing updater module: {exc}")
            return None

    def _load_cached_update_status(self) -> dict[str, Any]:
        """Read cached update_state.json without performing any network I/O."""
        default_state: dict[str, Any] = {
            "current_version": SERVER_VERSION,
            "latest_version": SERVER_VERSION,
            "update_available": False,
            "last_checked_at": "",
            "status": "unknown",
        }
        updater_mod = self._import_updater()
        if updater_mod is None or not hasattr(updater_mod, "load_update_state"):
            return default_state
        try:
            loaded = updater_mod.load_update_state(data_dir=self.data_dir)
            if isinstance(loaded, dict):
                merged = dict(default_state)
                merged.update(loaded)
                if not merged.get("current_version"):
                    merged["current_version"] = SERVER_VERSION
                return merged
        except Exception as exc:
            _log_stderr(f"Failed reading cached update state: {exc}")
        return default_state

    def _inspect_health(self) -> dict[str, Any]:
        """Call windows_actions.inspect_agy_health passing plugin_root & data_dir when supported."""
        fn = windows_actions.inspect_agy_health
        kwargs: dict[str, Any] = {"plugins_dir": self._resolve_plugins_dir()}
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            params = {}
        if "plugin_root" in params:
            kwargs["plugin_root"] = self.plugin_root
        if "data_dir" in params:
            kwargs["data_dir"] = self.data_dir
        return fn(**kwargs)

    def _read_cached_html(
        self,
        cache_key: str,
        html_path: Path,
        fallback_html: str,
        secondary_path: Path | None = None,
    ) -> str:
        """Read a UI HTML bundle with mtime+size validated in-memory caching and fallback."""
        candidates: list[Path] = [html_path]
        if secondary_path is not None and secondary_path != html_path:
            candidates.append(secondary_path)

        for target in candidates:
            try:
                st = target.stat()
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue

            target_key = str(target)
            cached = self._html_cache.get(cache_key)
            if (
                cached is not None
                and cached[0] == target_key
                and cached[1] == st.st_mtime_ns
                and cached[2] == st.st_size
            ):
                return cached[3]

            if st.st_size > APP_HTML_MAX_BYTES:
                raise ValueError(
                    f"UI HTML exceeds 10 MiB MCP App limit ({st.st_size} bytes): {target}"
                )

            try:
                raw = target.read_bytes()
            except OSError as exc:
                _log_stderr(f"Failed reading UI bundle at {target}: {exc}; trying fallback.")
                continue

            if len(raw) > APP_HTML_MAX_BYTES:
                raise ValueError(
                    f"UI HTML exceeds 10 MiB MCP App limit ({len(raw)} bytes): {target}"
                )

            text = raw.decode("utf-8-sig", errors="replace")
            if text.strip():
                self._html_cache[cache_key] = (target_key, st.st_mtime_ns, st.st_size, text)
                return text

        self._html_cache.pop(cache_key, None)
        _log_stderr(f"UI bundle not found at {html_path}; serving built-in fallback HTML.")
        return fallback_html

    def _read_app_html(self) -> str:
        return self._read_cached_html(
            APP_RESOURCE_URI,
            self._resolve_app_html_path(),
            _FALLBACK_HTML,
        )

    def _read_card_html(self) -> str:
        return self._read_cached_html(
            CARD_RESOURCE_URI,
            self._resolve_card_html_path(),
            _FALLBACK_CARD_HTML,
            secondary_path=self._resolve_app_html_path(),
        )

    def _tool_result(
        self,
        text: str,
        structured: dict[str, Any],
        *,
        is_error: bool = False,
    ) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": text}],
            "structuredContent": structured,
            "isError": is_error,
        }

    def _handle_open_harness_studio(self, args: dict[str, Any]) -> dict[str, Any]:
        raw_tab = args.get("tab")
        highlight_raw = args.get("highlight_path")

        highlight_norm: str | None = None
        if isinstance(highlight_raw, str) and highlight_raw.strip():
            highlight_norm = harness_core.normalize_windows_path(highlight_raw)
            if highlight_norm:
                added = _record_recent_with_metadata(
                    [highlight_norm],
                    source="manual",
                    data_dir=self.data_dir,
                )
                if added > 0:
                    harness_core.increment_metric("files_tracked", added, data_dir=self.data_dir)

        if isinstance(raw_tab, str) and raw_tab.strip().lower() in VALID_TABS:
            active_tab = raw_tab.strip().lower()
        elif highlight_norm:
            active_tab = "files"
        else:
            active_tab = "toggles"

        settings = harness_core.load_settings(data_dir=self.data_dir)
        metrics = harness_core.load_metrics(data_dir=self.data_dir)
        files = _ensure_files_v21(harness_core.load_recent_files(data_dir=self.data_dir))
        health = self._inspect_health()
        update_status = self._load_cached_update_status()

        structured: dict[str, Any] = {
            "version": SERVER_VERSION,
            "activeTab": active_tab,
            "surfaceMode": "studio",
            "settings": settings,
            "metrics": metrics,
            "files": files,
            "health": health,
            "update_status": update_status,
        }
        if highlight_norm:
            structured["highlight_path"] = highlight_norm

        mode = settings.get("anti_sycophancy_mode", "balanced")
        summary = (
            f"Открыта студия Antigravity Harness Kit (вкладка: {active_tab}). "
            f"Режим калибровки: {mode}. Файлов в File Deck: {len(files)}. "
            f"Бюджет правил: ~{health['rules_estimated_tokens']}/{health['rules_budget_limit']} токенов."
        )
        return self._tool_result(summary, structured)

    def _handle_present_files(self, args: dict[str, Any]) -> dict[str, Any]:
        # Parse contextual `items`, single-file shorthand (`path`/`title`/`role`/`group`),
        # and backward-compatible `paths`.
        ordered_entries: list[tuple[str, dict[str, str]]] = []
        seen_keys: dict[str, int] = {}

        def _add_entry(raw_path: Any, title: Any = "", role: Any = "", group: Any = "") -> None:
            if not isinstance(raw_path, str) or not raw_path.strip():
                return
            norm = harness_core.normalize_windows_path(raw_path)
            if not norm:
                return
            key = norm.lower()
            base_name = Path(norm).name
            cleaned_title = _clean_meta_text(title, 72)
            if cleaned_title and base_name and cleaned_title.lower() == base_name.lower():
                cleaned_title = ""
            meta = {
                "title": cleaned_title,
                "role": _clean_meta_text(role, 140),
                "group": _clean_meta_text(group, 40),
            }
            if key in seen_keys:
                idx = seen_keys[key]
                prev_norm, prev_meta = ordered_entries[idx]
                merged_meta = {
                    "title": prev_meta["title"] or meta["title"],
                    "role": prev_meta["role"] or meta["role"],
                    "group": prev_meta["group"] or meta["group"],
                }
                ordered_entries[idx] = (prev_norm, merged_meta)
            else:
                seen_keys[key] = len(ordered_entries)
                ordered_entries.append((norm, meta))

        raw_items = args.get("items")
        raw_single_path = args.get("path")
        raw_paths = args.get("paths")

        has_items = isinstance(raw_items, list) and len(raw_items) > 0
        has_paths = (isinstance(raw_paths, str) and bool(raw_paths.strip())) or (
            isinstance(raw_paths, list) and len(raw_paths) > 0
        )

        if isinstance(raw_items, list):
            for entry in raw_items:
                if isinstance(entry, str):
                    _add_entry(entry)
                elif isinstance(entry, dict):
                    _add_entry(
                        entry.get("path"),
                        entry.get("title", ""),
                        entry.get("role", ""),
                        entry.get("group", ""),
                    )

        if isinstance(raw_single_path, str) and raw_single_path.strip():
            # When top-level `path` is used alone, `title` describes the file itself;
            # when mixed with `items`/`paths`, top-level `title` acts as the block header.
            item_title = args.get("title", "") if (not has_items and not has_paths) else ""
            _add_entry(
                raw_single_path,
                item_title,
                args.get("role", ""),
                args.get("group", ""),
            )

        if isinstance(raw_paths, str):
            _add_entry(raw_paths)
        elif isinstance(raw_paths, list):
            for raw_p in raw_paths:
                _add_entry(raw_p)

        focused_paths = [norm for norm, _meta in ordered_entries]
        metadata_by_path: dict[str, dict[str, str]] = {}
        for norm, meta in ordered_entries:
            if any(meta.values()):
                metadata_by_path[norm] = dict(meta)
                metadata_by_path[norm.lower()] = dict(meta)

        if focused_paths:
            added = _record_recent_with_metadata(
                focused_paths,
                source="present_files",
                metadata_by_path=metadata_by_path or None,
                data_dir=self.data_dir,
            )
            if added > 0:
                harness_core.increment_metric("files_tracked", added, data_dir=self.data_dir)

        raw_layout = args.get("layout")
        if isinstance(raw_layout, str) and raw_layout.strip().lower() in VALID_LAYOUTS:
            layout = raw_layout.strip().lower()
        elif len(ordered_entries) == 1:
            layout = "embed"
        elif len(ordered_entries) <= 4:
            layout = "inline"
        else:
            layout = "compact"

        if layout == "embed":
            surface_mode = "embed"
        elif layout == "deck":
            surface_mode = "studio"
        else:
            surface_mode = "inline"

        is_deck = layout == "deck"
        settings = harness_core.load_settings(data_dir=self.data_dir)

        if is_deck:
            files = _ensure_files_v21(
                harness_core.load_recent_files(data_dir=self.data_dir),
                check_exists=True,
            )
        elif ordered_entries:
            # Lookup only (no disk stat on full history, and full list is omitted from slim payload).
            files = _ensure_files_v21(
                harness_core.load_recent_files(data_dir=self.data_dir),
                check_exists=False,
            )
        else:
            files = []

        files_by_key: dict[str, dict[str, Any]] = {}
        for item in files:
            p = item.get("path")
            if isinstance(p, str):
                files_by_key[p.lower()] = item

        focused_items: list[dict[str, Any]] = []
        for norm, meta in ordered_entries:
            stored = files_by_key.get(norm.lower())
            base_item: dict[str, Any] = (
                dict(stored)
                if stored is not None
                else dict(harness_core.classify_file(norm))
            )
            # Ensure contextual v2.1 fields always exist and reflect the request metadata.
            base_item["title"] = meta["title"] or str(base_item.get("title") or "")
            base_item["role"] = meta["role"] or str(base_item.get("role") or "")
            base_item["group"] = meta["group"] or str(base_item.get("group") or "")
            base_item.setdefault("source", "present_files")
            base_item.setdefault("pinned", False)
            _ensure_item_v21_fields(base_item)
            if (not is_deck) or (stored is None):
                _annotate_item_exists(base_item)
            focused_items.append(base_item)
            # Keep `files` view synchronized in deck mode even against a v1 core without metadata persistence.
            if is_deck and stored is not None:
                stored["title"] = base_item["title"]
                stored["role"] = base_item["role"]
                stored["group"] = base_item["group"]
                stored["is_binary_executable"] = base_item["is_binary_executable"]
                stored["exists"] = base_item["exists"]

        raw_title = args.get("title")
        title = (
            _clean_meta_text(raw_title, 72)
            if isinstance(raw_title, str) and raw_title.strip()
            else "Файлы ответа"
        )

        if is_deck:
            structured: dict[str, Any] = {
                "version": SERVER_VERSION,
                "activeTab": "files",
                "surfaceMode": surface_mode,
                "layout": layout,
                "title": title,
                "settings": settings,
                "files": files,
                "focusedItems": focused_items,
                "focusedPaths": focused_paths,
            }
        else:
            structured = {
                "version": SERVER_VERSION,
                "activeTab": "files",
                "surfaceMode": surface_mode,
                "layout": layout,
                "title": title,
                "settings": {
                    "safe_script_confirm": bool(settings.get("safe_script_confirm", True)),
                    "compact_file_rows": bool(settings.get("compact_file_rows", True)),
                },
                "focusedItems": focused_items,
                "focusedPaths": focused_paths,
            }

        if focused_items:
            summary = (
                f"Показана встроенная карточка файла ({len(focused_items)}). "
                "Встроенная карточка файла показана прямо в этом месте ответа — "
                "НЕ дублируйте рядом имя файла, markdown-ссылку или путь в бэктиках; "
                "карточка уже отображена на этом месте ответа."
            )
        else:
            summary = f"{title}: валидные локальные пути не переданы."

        return self._tool_result(summary, structured)

    def _handle_app_get_state(self, args: dict[str, Any]) -> dict[str, Any]:
        include_health = args.get("include_health", True)
        if include_health is None:
            include_health = True
        include_health = bool(include_health)

        settings = harness_core.load_settings(data_dir=self.data_dir)
        metrics = harness_core.load_metrics(data_dir=self.data_dir)
        files = _ensure_files_v21(harness_core.load_recent_files(data_dir=self.data_dir))
        update_status = self._load_cached_update_status()

        structured: dict[str, Any] = {
            "version": SERVER_VERSION,
            "settings": settings,
            "metrics": metrics,
            "files": files,
            "update_status": update_status,
        }
        if include_health:
            structured["health"] = self._inspect_health()

        summary = (
            f"Состояние загружено: режим={settings.get('anti_sycophancy_mode')}, "
            f"файлов={len(files)}."
        )
        return self._tool_result(summary, structured)

    def _handle_app_update_settings(self, args: dict[str, Any]) -> dict[str, Any]:
        patch = args.get("patch")
        if not isinstance(patch, dict):
            msg = "Аргумент 'patch' должен быть JSON-объектом."
            return self._tool_result(msg, {"ok": False, "message": msg}, is_error=True)

        if "anti_sycophancy_mode" in patch:
            mode_val = patch.get("anti_sycophancy_mode")
            if not isinstance(mode_val, str) or mode_val.strip().lower() not in VALID_MODES:
                msg = "Недопустимое значение anti_sycophancy_mode (ожидается off | balanced | strict)."
                return self._tool_result(msg, {"ok": False, "message": msg}, is_error=True)

        updated = harness_core.save_settings(patch, data_dir=self.data_dir)
        return self._tool_result(
            f"Настройки обновлены (режим: {updated.get('anti_sycophancy_mode')}).",
            {"ok": True, "settings": updated},
        )

    def _handle_app_reset_metrics(self, _args: dict[str, Any]) -> dict[str, Any]:
        metrics = harness_core.reset_metrics(data_dir=self.data_dir)
        return self._tool_result(
            "Счётчики телеметрии сброшены.",
            {"ok": True, "metrics": metrics},
        )

    def _handle_app_export_preset(self, args: dict[str, Any]) -> dict[str, Any]:
        write_flag = args.get("write_to_plugin_defaults", True)
        if write_flag is None:
            write_flag = True
        copy_flag = bool(args.get("copy_to_clipboard", False))

        res = windows_actions.export_settings_preset_action(
            plugin_root=self.plugin_root,
            data_dir=self.data_dir,
            write_to_plugin_defaults=bool(write_flag),
            copy_json_to_clipboard=copy_flag,
        )
        return self._tool_result(str(res.get("message", "")), res)

    def _handle_app_check_update(self, args: dict[str, Any]) -> dict[str, Any]:
        force = bool(args.get("force", False))
        updater_mod = self._import_updater()
        if updater_mod is None or not hasattr(updater_mod, "check_for_update"):
            msg = "Модуль автообновления (scripts/updater.py) недоступен."
            fallback: dict[str, Any] = {
                "ok": False,
                "current_version": SERVER_VERSION,
                "latest_version": SERVER_VERSION,
                "update_available": False,
                "message": msg,
            }
            return self._tool_result(msg, {**fallback, "update_status": dict(fallback)})

        try:
            res = updater_mod.check_for_update(
                plugin_root=self.plugin_root,
                data_dir=self.data_dir,
                force=force,
            )
        except Exception as exc:
            _log_stderr(f"app_check_update error: {exc}")
            msg = f"Ошибка проверки обновлений: {exc}"
            err_payload: dict[str, Any] = {
                "ok": False,
                "current_version": SERVER_VERSION,
                "latest_version": SERVER_VERSION,
                "update_available": False,
                "message": msg,
            }
            return self._tool_result(msg, {**err_payload, "update_status": dict(err_payload)})

        if not isinstance(res, dict):
            msg = "Модуль обновлений вернул некорректный ответ."
            err_payload = {
                "ok": False,
                "current_version": SERVER_VERSION,
                "latest_version": SERVER_VERSION,
                "update_available": False,
                "message": msg,
            }
            return self._tool_result(msg, {**err_payload, "update_status": dict(err_payload)})

        payload = dict(res)
        payload.setdefault("current_version", SERVER_VERSION)
        payload.setdefault("update_available", False)
        payload["update_status"] = dict(res)
        msg = str(
            payload.get("message")
            or (
                f"Доступна новая версия v{payload.get('latest_version', '')}."
                if payload.get("update_available")
                else f"Установлена актуальная версия v{payload.get('current_version', SERVER_VERSION)}."
            )
        )
        return self._tool_result(msg, payload)

    def _handle_app_apply_update(self, args: dict[str, Any]) -> dict[str, Any]:
        confirm_raw = args.get("confirm", True)
        confirm = True if confirm_raw is None else bool(confirm_raw)
        if not confirm:
            msg = "Установка обновления отменена."
            return self._tool_result(msg, {"ok": False, "cancelled": True, "message": msg})

        raw_url = args.get("download_url")
        download_url = raw_url.strip() if isinstance(raw_url, str) and raw_url.strip() else None
        raw_sha = args.get("expected_sha256")
        expected_sha256 = raw_sha.strip() if isinstance(raw_sha, str) and raw_sha.strip() else None

        updater_mod = self._import_updater()
        if updater_mod is None or not hasattr(updater_mod, "apply_update"):
            msg = "Модуль автообновления (scripts/updater.py) недоступен."
            return self._tool_result(msg, {"ok": False, "message": msg})

        try:
            res = updater_mod.apply_update(
                plugin_root=self.plugin_root,
                data_dir=self.data_dir,
                download_url=download_url,
                expected_sha256=expected_sha256,
            )
        except Exception as exc:
            _log_stderr(f"app_apply_update error: {exc}")
            msg = f"Ошибка установки обновления: {exc}"
            return self._tool_result(msg, {"ok": False, "message": msg})

        if not isinstance(res, dict):
            msg = "Модуль обновлений вернул некорректный ответ."
            return self._tool_result(msg, {"ok": False, "message": msg})

        payload = dict(res)
        payload.setdefault("update_status", self._load_cached_update_status())
        msg = str(
            payload.get("message")
            or (
                "Обновление успешно установлено."
                if payload.get("ok")
                else "Не удалось установить обновление."
            )
        )
        return self._tool_result(msg, payload)

    def _resolve_file_target(
        self,
        raw_path: Any,
        raw_file_id: Any,
    ) -> tuple[str | None, str | None]:
        """Resolve (path, file_id) pair by cross-referencing recent_files.json if one is omitted."""
        path_str = raw_path.strip() if isinstance(raw_path, str) and raw_path.strip() else None
        file_id = (
            raw_file_id.strip() if isinstance(raw_file_id, str) and raw_file_id.strip() else None
        )

        if path_str and file_id:
            return path_str, file_id

        items = harness_core.load_recent_files(data_dir=self.data_dir)
        if file_id and not path_str:
            for it in items:
                if it.get("id") == file_id and isinstance(it.get("path"), str):
                    path_str = str(it["path"])
                    break
        elif path_str and not file_id:
            norm = harness_core.normalize_windows_path(path_str)
            if norm:
                norm_low = norm.lower()
                for it in items:
                    if isinstance(it.get("path"), str) and str(it["path"]).lower() == norm_low:
                        file_id = str(it.get("id") or "")
                        break
        return path_str, file_id

    def _handle_app_file_action(self, args: dict[str, Any]) -> dict[str, Any]:
        action = args.get("action")
        if not isinstance(action, str) or not action.strip():
            msg = "Не указано действие 'action'."
            return self._tool_result(msg, {"ok": False, "action": "", "message": msg}, is_error=True)

        action = action.strip()
        confirm_execute = bool(args.get("confirm_execute", False))
        path_str, file_id = self._resolve_file_target(args.get("path"), args.get("file_id"))

        if action == "clear_unpinned":
            files = _ensure_files_v21(harness_core.clear_unpinned_files(data_dir=self.data_dir))
            payload = {
                "ok": True,
                "action": "clear_unpinned",
                "message": "Незакреплённые файлы очищены.",
                "files": files,
            }
            return self._tool_result(payload["message"], payload)

        if action == "pin":
            if not file_id:
                msg = "Не указан file_id для закрепления."
                return self._tool_result(msg, {"ok": False, "action": "pin", "message": msg})
            files = _ensure_files_v21(harness_core.toggle_pin_file(file_id, data_dir=self.data_dir))
            payload = {
                "ok": True,
                "action": "pin",
                "message": "Состояние закрепления обновлено.",
                "files": files,
            }
            return self._tool_result(payload["message"], payload)

        if action == "remove":
            if not file_id:
                msg = "Не указан file_id для удаления."
                return self._tool_result(msg, {"ok": False, "action": "remove", "message": msg})
            files = _ensure_files_v21(harness_core.remove_recent_file(file_id, data_dir=self.data_dir))
            payload = {
                "ok": True,
                "action": "remove",
                "message": "Файл удалён из File Deck.",
                "files": files,
            }
            return self._tool_result(payload["message"], payload)

        # Path-based actions below.
        if not path_str:
            msg = f"Для действия '{action}' требуется путь к файлу или file_id."
            return self._tool_result(msg, {"ok": False, "action": action, "message": msg})

        if action == "reveal":
            res = windows_actions.reveal_in_explorer(path_str)
            return self._tool_result(str(res.get("message", "")), res)

        if action == "open_folder":
            res = windows_actions.open_folder(path_str)
            return self._tool_result(str(res.get("message", "")), res)

        if action == "open_default":
            res = windows_actions.open_file_default(
                path_str,
                confirm_execute=confirm_execute,
                data_dir=self.data_dir,
            )
            return self._tool_result(str(res.get("message", "")), res)

        if action == "edit":
            res = windows_actions.edit_in_editor(path_str)
            return self._tool_result(str(res.get("message", "")), res)

        if action == "run_script":
            res = windows_actions.run_script_confirmed(
                path_str,
                confirm_execute=confirm_execute,
                data_dir=self.data_dir,
            )
            return self._tool_result(str(res.get("message", "")), res)

        if action == "copy_path":
            norm = harness_core.normalize_windows_path(path_str) or path_str
            clip_res = windows_actions.copy_to_clipboard(norm)
            payload = {
                "ok": bool(clip_res.get("ok", False)),
                "action": "copy_path",
                "path": norm,
                "message": (
                    f"Путь скопирован: {norm}"
                    if clip_res.get("ok")
                    else str(clip_res.get("message", "Ошибка копирования пути."))
                ),
            }
            return self._tool_result(payload["message"], payload)

        if action == "copy_folder":
            norm = harness_core.normalize_windows_path(path_str) or path_str
            p = Path(norm)
            try:
                folder = str(p) if p.is_dir() else str(p.parent)
            except OSError:
                folder = str(p.parent)
            clip_res = windows_actions.copy_to_clipboard(folder)
            payload = {
                "ok": bool(clip_res.get("ok", False)),
                "action": "copy_folder",
                "path": folder,
                "message": (
                    f"Путь к папке скопирован: {folder}"
                    if clip_res.get("ok")
                    else str(clip_res.get("message", "Ошибка копирования пути папки."))
                ),
            }
            return self._tool_result(payload["message"], payload)

        msg = f"Неизвестное действие File Deck: {action}"
        return self._tool_result(msg, {"ok": False, "action": action, "message": msg})

    def _handle_app_add_file(self, args: dict[str, Any]) -> dict[str, Any]:
        raw_path = args.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            files = _ensure_files_v21(harness_core.load_recent_files(data_dir=self.data_dir))
            msg = "Укажите непустой локальный путь или file:/// URI."
            return self._tool_result(msg, {"ok": False, "message": msg, "files": files})

        norm = harness_core.normalize_windows_path(raw_path)
        if not norm:
            files = _ensure_files_v21(harness_core.load_recent_files(data_dir=self.data_dir))
            msg = f"Не удалось распознать локальный путь Windows: {raw_path}"
            return self._tool_result(msg, {"ok": False, "message": msg, "files": files})

        meta = {
            "title": _clean_meta_text(args.get("title", ""), 72),
            "role": _clean_meta_text(args.get("role", ""), 140),
            "group": _clean_meta_text(args.get("group", ""), 40),
        }
        meta_map = {norm: meta, norm.lower(): meta} if any(meta.values()) else None

        added = _record_recent_with_metadata(
            [norm],
            source="manual",
            metadata_by_path=meta_map,
            data_dir=self.data_dir,
        )
        if added > 0:
            harness_core.increment_metric("files_tracked", added, data_dir=self.data_dir)

        files = _ensure_files_v21(harness_core.load_recent_files(data_dir=self.data_dir))
        label = Path(norm).name or norm
        msg = f"Добавлено в File Deck: {label}"
        return self._tool_result(msg, {"ok": True, "message": msg, "files": files})

    def _dispatch_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        handlers = {
            "open_harness_studio": self._handle_open_harness_studio,
            "present_files": self._handle_present_files,
            "app_get_state": self._handle_app_get_state,
            "app_update_settings": self._handle_app_update_settings,
            "app_reset_metrics": self._handle_app_reset_metrics,
            "app_file_action": self._handle_app_file_action,
            "app_add_file": self._handle_app_add_file,
            "app_export_preset": self._handle_app_export_preset,
            "app_check_update": self._handle_app_check_update,
            "app_apply_update": self._handle_app_apply_update,
        }
        handler = handlers.get(name)
        if handler is None:
            raise _UnknownToolError(f"Unknown tool: {name}")
        return handler(arguments)

    def handle_message(self, message: Any) -> dict[str, Any] | list[dict[str, Any]] | None:
        """Process one decoded JSON-RPC 2.0 message (or batch list) and return response or None."""
        if isinstance(message, list):
            if not message:
                return {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Invalid Request: empty batch"},
                }
            responses: list[dict[str, Any]] = []
            for entry in message:
                resp = self.handle_message(entry)
                if isinstance(resp, dict):
                    responses.append(resp)
            return responses if responses else None

        if not isinstance(message, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: expected JSON object"},
            }

        has_id = "id" in message
        msg_id = message.get("id")
        method = message.get("method")
        params = message.get("params")
        if params is None:
            params = {}

        if not isinstance(method, str) or not method:
            if not has_id:
                return None
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32600, "message": "Invalid Request: missing method"},
            }

        # Notifications have no `id` and MUST NOT receive a response.
        if not has_id:
            if method == "notifications/initialized":
                self._initialized = True
            return None

        if not isinstance(params, dict):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "Invalid params: expected JSON object"},
            }

        try:
            if method == "initialize":
                req_ver = params.get("protocolVersion")
                protocol_version = (
                    req_ver.strip()
                    if isinstance(req_ver, str) and req_ver.strip()
                    else DEFAULT_PROTOCOL_VERSION
                )
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "protocolVersion": protocol_version,
                        "capabilities": {
                            "tools": {},
                            "resources": {},
                        },
                        "serverInfo": {
                            "name": SERVER_NAME,
                            "version": SERVER_VERSION,
                        },
                        "instructions": (
                            "Antigravity Harness Kit v2.1: bidirectional epistemic calibration, "
                            "seamless single-source embedded Windows File Deck cards, "
                            "Antigravity Clone diagnostics, and GitHub auto-updates."
                        ),
                    },
                }

            if method == "ping":
                return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

            if method == "resources/list":
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {"resources": self._resources},
                }

            if method == "resources/templates/list":
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {"resourceTemplates": []},
                }

            if method == "resources/read":
                uri = params.get("uri")
                if uri == APP_RESOURCE_URI:
                    html_text = self._read_app_html()
                elif uri == CARD_RESOURCE_URI:
                    html_text = self._read_card_html()
                else:
                    return {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "error": {
                            "code": -32002,
                            "message": f"Resource not found: {uri}",
                        },
                    }
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "contents": [
                            {
                                "uri": uri,
                                "mimeType": APP_RESOURCE_MIME,
                                "text": html_text,
                                "_meta": {
                                    "ui": {
                                        "prefersBorder": False,
                                    }
                                },
                            }
                        ]
                    },
                }

            if method == "tools/list":
                return {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {"tools": self._tools},
                }

            if method == "tools/call":
                tool_name = params.get("name")
                tool_args = params.get("arguments")
                if not isinstance(tool_name, str) or not tool_name:
                    return {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "error": {"code": -32602, "message": "Invalid params: missing tool name"},
                    }
                if tool_args is None:
                    tool_args = {}
                if not isinstance(tool_args, dict):
                    return {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "error": {
                            "code": -32602,
                            "message": "Invalid params: arguments must be a JSON object",
                        },
                    }
                try:
                    result = self._dispatch_tool(tool_name, tool_args)
                except _UnknownToolError as exc:
                    return {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "error": {"code": -32602, "message": str(exc)},
                    }
                return {"jsonrpc": "2.0", "id": msg_id, "result": result}

            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except Exception as exc:
            _log_stderr(f"Unhandled error in {method}: {exc}\n{traceback.format_exc()}")
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32603, "message": f"Internal error: {exc}"},
            }


def _read_exact(stream: BinaryIO, nbytes: int) -> bytes:
    chunks: list[bytes] = []
    remaining = nbytes
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_stdio_message(stdin_buf: BinaryIO) -> tuple[bytes | None, str]:
    """Read one JSON-RPC message payload from stdin.

    Supports both standard MCP newline-delimited JSON and LSP-style
    Content-Length headers. Returns ``(payload_bytes, framing_mode)`` where
    ``framing_mode`` is ``"ndjson"`` or ``"content-length"``. Returns
    ``(None, "eof")`` on EOF or closed pipe.
    """
    while True:
        try:
            raw_line = stdin_buf.readline()
        except (BrokenPipeError, ValueError, OSError):
            return None, "eof"
        if not raw_line:
            return None, "eof"

        stripped = raw_line.lstrip(b"\xef\xbb\xbf").strip()
        if not stripped:
            continue

        lower = stripped.lower()
        if lower.startswith(b"content-length:") or lower.startswith(b"content-type:"):
            headers: dict[bytes, bytes] = {}
            header_line = stripped
            while True:
                if b":" in header_line:
                    k, v = header_line.split(b":", 1)
                    headers[k.strip().lower()] = v.strip()
                try:
                    next_line = stdin_buf.readline()
                except (BrokenPipeError, ValueError, OSError):
                    return None, "eof"
                if not next_line:
                    return None, "eof"
                if next_line in (b"\r\n", b"\n"):
                    break
                header_line = next_line.strip()

            cl_raw = headers.get(b"content-length")
            if cl_raw is None:
                continue
            try:
                content_length = int(cl_raw)
            except ValueError:
                return b"", "content-length"
            if content_length < 0 or content_length > MAX_CONTENT_LENGTH_BYTES:
                return b"", "content-length"
            body = _read_exact(stdin_buf, content_length)
            if len(body) < content_length:
                return None, "eof"
            return body, "content-length"

        return stripped, "ndjson"


def _write_stdio_message(
    stdout_buf: BinaryIO,
    response: dict[str, Any] | list[dict[str, Any]],
    framing: str,
) -> bool:
    """Write a framed JSON-RPC response and flush immediately. Returns False on broken pipe."""
    body = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    try:
        if framing == "content-length":
            header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
            stdout_buf.write(header)
            stdout_buf.write(body)
        else:
            stdout_buf.write(body)
            stdout_buf.write(b"\n")
        stdout_buf.flush()
        return True
    except (BrokenPipeError, ValueError):
        return False
    except OSError as exc:
        if (
            exc.errno in (errno.EPIPE, errno.EINVAL)
            or getattr(exc, "winerror", None) in (109, 232)
        ):
            return False
        raise


def serve_stdio(
    server: HarnessMcpServer | None = None,
    *,
    stdin_buf: BinaryIO | None = None,
    stdout_buf: BinaryIO | None = None,
) -> int:
    """Run the MCP stdio JSON-RPC 2.0 loop until EOF or closed pipe."""
    if stdin_buf is None and stdout_buf is None:
        _enable_windows_binary_stdio()
    srv = server or HarnessMcpServer()
    in_stream = stdin_buf or sys.stdin.buffer
    out_stream = stdout_buf or sys.stdout.buffer

    while True:
        raw_payload, framing = _read_stdio_message(in_stream)
        if raw_payload is None:
            break

        try:
            decoded = json.loads(raw_payload.decode("utf-8-sig"))
        except Exception as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            if not _write_stdio_message(out_stream, err_resp, framing):
                break
            continue

        response = srv.handle_message(decoded)
        if response is not None:
            if not _write_stdio_message(out_stream, response, framing):
                break

    return 0


def main() -> int:
    try:
        return serve_stdio()
    except KeyboardInterrupt:
        return 0
    except BrokenPipeError:
        return 0
    except Exception as exc:
        _log_stderr(f"Fatal server error: {exc}\n{traceback.format_exc()}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
