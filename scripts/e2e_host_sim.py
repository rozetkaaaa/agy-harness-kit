#!/usr/bin/env python3
"""Antigravity SEP-1865 Host Simulator & Automated E2E Visual/Geometry/Perf QA Harness.

Simulates an Antigravity chat transcript host (MCP Apps SEP-1865 `2026-01-26`) using
Playwright Chromium (or an optional Obscura CDP endpoint via `--cdp-url`, never port 9222).

Suites:
  - cls      : Bundle budget (< 55 KiB), 0 Studio DOM, 12 lazy IntersectionObserver iframes,
               init latency (< 15 ms median), 0 spikes > 300 px, 0 800->64 bounces, CLS == 0.000.
  - click    : 50/50 unfocused 1st clicks across all actions (card + Studio) under active
               focus/visibilitychange + fast app_get_state churn, pre-connect click queue,
               double-click idempotency lock, and toggle-aux-pane RFC 8089 + -32601/isError fallback.
  - geometry : Widths 360/420/480/640/900 x dark/light themes across idle, confirm bar,
               emerald launch morph + success status bar, warning status bar, missing badge,
               inline multi-file card, and Studio; 0 px overlap, 0 horizontal overflow,
               0 fixed toasts, plus visual proof PNG captures.
  - stress   : 50-card mount/unmount lifecycle via ui/resource-teardown, 0 console/page errors,
               bounded JS heap, keyboard A11y (Tab/Enter/Space/Escape/:focus-visible), and
               prefers-reduced-motion emulation.
"""

from __future__ import annotations

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import statistics
import sys
import threading
import time
from typing import Any
from urllib.parse import quote, urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CARD_HTML = REPO_ROOT / "ui" / "dist" / "harness_card.html"
DEFAULT_APP_HTML = REPO_ROOT / "ui" / "dist" / "harness_app.html"

CARD_HARD_CAP_BYTES = 55 * 1024  # 55 KiB hard verifier cap
CARD_TARGET_BYTES = 50 * 1024    # 50 KiB target budget
ALL_SUITES = ("cls", "click", "geometry", "stress")
GEOMETRY_WIDTHS = (360, 420, 480, 640, 900)
GEOMETRY_THEMES = ("dark", "light")


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _encode_file_uri(win_path: str) -> str:
    posix = win_path.replace("\\", "/")
    if len(posix) >= 2 and posix[1] == ":":
        drive = posix[0].upper() + ":"
        rest = posix[2:]
        if not rest.startswith("/"):
            rest = "/" + rest
        return f"file:///{drive}{quote(rest, safe='/')}"
    return "file:///" + quote(posix.lstrip("/"), safe="/:")


def _make_item(
    win_path: str,
    *,
    category: str,
    title: str = "",
    role: str = "",
    group: str = "",
    exists: bool = True,
    pinned: bool = False,
    is_executable: bool = False,
    is_binary_executable: bool = False,
    preview_supported: bool = False,
    omit_file_uri: bool = False,
) -> dict[str, Any]:
    norm = win_path.replace("/", "\\")
    parts = [p for p in norm.split("\\") if p]
    name = parts[-1] if parts else norm
    parent_dir = "\\".join(parts[:-1]) if len(parts) > 1 else norm
    ext = "" if category == "folder" else (os.path.splitext(name)[1].lower())
    item_id = hashlib.sha1(norm.lower().encode("utf-8")).hexdigest()[:12]
    return {
        "id": item_id,
        "path": norm,
        "posix_path": norm.replace("\\", "/"),
        "file_uri": "" if omit_file_uri else _encode_file_uri(norm),
        "parent_dir": parent_dir,
        "name": name,
        "ext": ext,
        "category": category,
        "is_executable": is_executable,
        "is_binary_executable": is_binary_executable,
        "preview_supported": preview_supported,
        "exists": exists,
        "title": title,
        "role": role,
        "group": group,
        "source": "present_files",
        "pinned": pinned,
    }


def _fixture_catalog() -> dict[str, dict[str, Any]]:
    return {
        "exe": _make_item(
            r"C:\Work\Tools\TabLens.exe",
            category="executable",
            title="TabLens Portable",
            role="Утилита быстрого переключения окон",
            group="Сборка",
            is_executable=True,
            is_binary_executable=True,
        ),
        "ps1": _make_item(
            r"C:\Work\Scripts\deploy.ps1",
            category="script",
            title="Деплой релиза",
            role="PowerShell-скрипт публикации сборки",
            group="Скрипты",
            is_executable=True,
            is_binary_executable=False,
        ),
        "docx": _make_item(
            r"C:\Work\Docs\Квартальный отчёт.docx",
            category="document",
            title="Квартальный отчёт",
            role="Сводка KPI и итогов спринта",
            group="Документы",
        ),
        "folder": _make_item(
            r"C:\Work\BuildOutput",
            category="folder",
            title="Артефакты сборки",
            role="Папка готовых релизных файлов",
            group="Сборка",
        ),
        "missing": _make_item(
            r"C:\Work\Old\deleted_report.pdf",
            category="document",
            title="Архивный отчёт",
            role="Удалённый документ для проверки бейджа",
            group="Документы",
            exists=False,
        ),
        "cyrillic_md": _make_item(
            r"C:\Work\Отчёты 2026\Итоговый отчёт #1 (финал).md",
            category="code",
            title="Итоговый отчёт #1",
            role="Markdown-сводка с кириллицей, пробелами и #",
            group="Документы",
            preview_supported=True,
        ),
        "cyrillic_md_no_uri": _make_item(
            r"C:\Work\Отчёты 2026\Итоговый отчёт #1 (финал).md",
            category="code",
            title="Итоговый отчёт #1",
            role="Проверка клиентского RFC 8089 fallback URI",
            group="Документы",
            preview_supported=True,
            omit_file_uri=True,
        ),
        "py": _make_item(
            r"C:\Work\App\server_main.py",
            category="code",
            title="Основной сервер",
            role="Точка входа сервиса обработки задач",
            group="Код",
            preview_supported=True,
        ),
        "png": _make_item(
            r"C:\Work\Design\preview_card.png",
            category="image",
            title="Макет карточки",
            role="Скриншот эталонного рендера",
            group="Дизайн",
            preview_supported=True,
        ),
        "zip": _make_item(
            r"C:\Work\Releases\agy-harness-kit-v2.1.zip",
            category="archive",
            title="Релизный архив",
            role="Пакет для переноса на другой ПК",
            group="Сборка",
        ),
        "json": _make_item(
            r"C:\Work\Config\settings.preset.json",
            category="code",
            title="Пресет настроек",
            role="Калибровочный JSON-профиль",
            group="Код",
            preview_supported=True,
        ),
        "bat": _make_item(
            r"C:\Work\Scripts\smoke_check.bat",
            category="script",
            title="Smoke Check",
            role="Быстрая проверка окружения Windows",
            group="Скрипты",
            is_executable=True,
            is_binary_executable=False,
        ),
    }


def _make_present_payload(
    items: list[dict[str, Any]],
    *,
    layout: str = "embed",
    title: str = "Файлы ответа",
    safe_script_confirm: bool = True,
    compact_file_rows: bool = True,
    all_files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    surface_mode = "embed" if layout == "embed" else ("studio" if layout == "deck" else "inline")
    structured: dict[str, Any] = {
        "version": "2.1.0",
        "activeTab": "files",
        "surfaceMode": surface_mode,
        "layout": layout,
        "title": title,
        "settings": {
            "safe_script_confirm": safe_script_confirm,
            "compact_file_rows": compact_file_rows,
        },
        "focusedItems": items,
        "focusedPaths": [it["path"] for it in items],
    }
    if layout == "deck":
        structured["settings"] = {
            "schema_version": 2,
            "anti_sycophancy_mode": "balanced",
            "epistemic_symmetry": True,
            "verify_before_edit_gate": True,
            "devils_advocate_mode": False,
            "force_copyable_file_paths": True,
            "inject_file_path_footer": False,
            "auto_track_file_deck": True,
            "compact_file_rows": compact_file_rows,
            "safe_script_confirm": safe_script_confirm,
            "auto_check_updates": True,
            "auto_install_updates": False,
        }
        structured["files"] = all_files if all_files is not None else items
    return {
        "content": [
            {
                "type": "text",
                "text": (
                    f"Показана встроенная карточка файла ({len(items)}). "
                    "Встроенная карточка файла показана прямо в этом месте ответа — "
                    "НЕ дублируйте рядом имя файла, markdown-ссылку или путь в бэктиках."
                ),
            }
        ],
        "structuredContent": structured,
        "isError": False,
    }


def _make_studio_payload(
    files: list[dict[str, Any]],
    *,
    active_tab: str = "files",
    safe_script_confirm: bool = False,
) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": "Открыта студия Antigravity Harness Kit."}],
        "structuredContent": {
            "version": "2.1.0",
            "activeTab": active_tab,
            "surfaceMode": "studio",
            "settings": {
                "schema_version": 2,
                "anti_sycophancy_mode": "balanced",
                "epistemic_symmetry": True,
                "verify_before_edit_gate": True,
                "devils_advocate_mode": False,
                "force_copyable_file_paths": True,
                "inject_file_path_footer": False,
                "auto_track_file_deck": True,
                "compact_file_rows": True,
                "safe_script_confirm": safe_script_confirm,
                "auto_check_updates": True,
                "auto_install_updates": False,
            },
            "metrics": {
                "schema_version": 2,
                "turns_audited": 12,
                "verifications_run": 8,
                "pushbacks_detected": 2,
                "sycophancy_caught": 0,
                "sycophancy_warnings": 0,
                "contrarianism_caught": 0,
                "contrarianism_warnings": 0,
                "unverified_edits_blocked": 0,
                "file_footers_injected": 0,
                "files_tracked": len(files),
                "last_event_at": "2026-12-13T12:00:00Z",
                "recent_events": [],
            },
            "files": files,
            "health": {
                "rules_estimated_tokens": 860,
                "rules_budget_limit": 20000,
                "hooks_count": 6,
                "mcp_servers_count": 1,
                "plugins": [],
                "recommendations": [],
                "runtime_env": {
                    "version": "2.1.0",
                    "mode": "main",
                    "running_as_clone": False,
                    "plugin_root_is_junction": False,
                    "plugin_data_is_junction": False,
                    "plugin_data_writable": True,
                    "shared_state_ok": True,
                    "plugin_root_real": r"C:\Work\plugins\agy-harness-kit",
                    "plugin_data_real": r"C:\Work\plugin-data\agy-harness-kit",
                },
            },
            "update_status": {
                "current_version": "2.1.0",
                "latest_version": "2.1.0",
                "update_available": False,
                "last_checked_at": "2026-12-13T12:00:00Z",
                "status": "up_to_date",
            },
        },
        "isError": False,
    }


def _build_host_html() -> str:
    return r"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Antigravity SEP-1865 Host Simulator</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: #0f1115;
      color: #e6e8ee;
    }
    body[data-host-theme="light"] {
      background: #f5f6f8;
      color: #16181d;
    }
    #hostTopBar {
      position: sticky;
      top: 0;
      z-index: 50;
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 8px 14px;
      background: rgba(15, 17, 21, 0.92);
      border-bottom: 1px solid rgba(255, 255, 255, 0.08);
      font-size: 12px;
    }
    body[data-host-theme="light"] #hostTopBar {
      background: rgba(245, 246, 248, 0.95);
      border-bottom-color: rgba(0, 0, 0, 0.08);
    }
    #hostFocusTrap {
      width: 180px;
      height: 24px;
      padding: 0 8px;
      border-radius: 6px;
      border: 1px solid rgba(128, 128, 128, 0.35);
      background: transparent;
      color: inherit;
      font-size: 11px;
    }
    #stage {
      padding: 12px 16px 80px;
      margin: 0 auto;
    }
    .chat-msg {
      margin: 0 0 12px;
      padding: 12px 14px;
      border-radius: 10px;
      background: rgba(255, 255, 255, 0.03);
      border: 1px solid rgba(255, 255, 255, 0.06);
      font-size: 13px;
      line-height: 1.5;
      min-height: 700px;
    }
    body[data-host-theme="light"] .chat-msg {
      background: rgba(0, 0, 0, 0.025);
      border-color: rgba(0, 0, 0, 0.07);
    }
    .card-slot {
      margin: 0 0 14px;
      padding: 0;
      position: relative;
      overflow: hidden;
    }
    .card-frame {
      display: block;
      width: 100%;
      border: 0;
      background: transparent;
      overflow: hidden;
    }
  </style>
</head>
<body data-host-theme="dark">
  <div id="hostTopBar">
    <span>Antigravity Host Sim (SEP-1865)</span>
    <input id="hostFocusTrap" type="text" value="host-focus-trap" aria-label="Host focus trap" />
  </div>
  <main id="stage"></main>

  <script>
  (() => {
    const THEME_VARS = {
      dark: {
        '--color-background-primary': '#0f1115',
        '--color-background-secondary': '#171a21',
        '--color-background-tertiary': '#1f242e',
        '--color-text-primary': '#eceef4',
        '--color-text-secondary': '#9aa3b2',
        '--color-border-primary': 'rgba(255, 255, 255, 0.10)',
        '--font-sans': 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
        '--font-mono': 'ui-monospace, SFMono-Regular, Consolas, monospace',
      },
      light: {
        '--color-background-primary': '#ffffff',
        '--color-background-secondary': '#f7f8fa',
        '--color-background-tertiary': '#eef0f4',
        '--color-text-primary': '#151821',
        '--color-text-secondary': '#596375',
        '--color-border-primary': 'rgba(15, 23, 42, 0.12)',
        '--font-sans': 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
        '--font-mono': 'ui-monospace, SFMono-Regular, Consolas, monospace',
      },
    };

    const stage = document.getElementById('stage');
    const cardsById = new Map();
    const cardsByWin = new Map();
    const pendingHostReqs = new Map();
    let hostReqSeq = 10000;
    let lazyObserver = null;

    const logs = {
      toolCalls: [],
      auxPaneCalls: [],
      openLinkCalls: [],
      clsEntries: [],
      clsTotal: 0,
    };
    const htmlCache = new Map();

    async function preloadHtml(srcPath) {
      if (htmlCache.has(srcPath)) return htmlCache.get(srcPath);
      const resp = await fetch(srcPath, { cache: 'force-cache' });
      const txt = await resp.text();
      htmlCache.set(srcPath, txt);
      return txt;
    }

    try {
      const po = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) {
            logs.clsTotal += entry.value;
            logs.clsEntries.push({ t: entry.startTime, value: entry.value });
          }
        }
      });
      po.observe({ type: 'layout-shift', buffered: true });
    } catch {
      // layout-shift unsupported in some contexts
    }

    function setHostTheme(theme) {
      document.body.dataset.hostTheme = theme === 'light' ? 'light' : 'dark';
    }

    function postToCard(card, msg) {
      if (!card || !card.iframe || !card.iframe.contentWindow) return false;
      card.iframe.contentWindow.postMessage(msg, '*');
      return true;
    }

    function sendHostRequest(card, method, params = {}, timeoutMs = 1500) {
      const id = hostReqSeq++;
      return new Promise((resolve) => {
        const timer = window.setTimeout(() => {
          if (pendingHostReqs.delete(id)) {
            resolve({ ok: false, timeout: true });
          }
        }, timeoutMs);
        pendingHostReqs.set(id, {
          resolve: (res) => {
            window.clearTimeout(timer);
            resolve({ ok: true, result: res });
          },
          reject: (err) => {
            window.clearTimeout(timer);
            resolve({ ok: false, error: err });
          },
        });
        if (!postToCard(card, { jsonrpc: '2.0', id, method, params })) {
          window.clearTimeout(timer);
          pendingHostReqs.delete(id);
          resolve({ ok: false, detached: true });
        }
      });
    }

    function buildToolResponse(card, toolName, args) {
      if (toolName === 'app_get_state') {
        const statePayload = card.mockStatePayload || (card.resultPayload && card.resultPayload.structuredContent) || {};
        return {
          content: [{ type: 'text', text: 'Состояние загружено.' }],
          structuredContent: {
            version: '2.1.0',
            settings: statePayload.settings || {
              anti_sycophancy_mode: 'balanced',
              safe_script_confirm: true,
              compact_file_rows: true,
            },
            metrics: statePayload.metrics || { turns_audited: 1, files_tracked: (statePayload.files || []).length },
            files: statePayload.files || statePayload.focusedItems || [],
            health: statePayload.health || { rules_estimated_tokens: 860, rules_budget_limit: 20000, plugins: [], recommendations: [] },
            update_status: statePayload.update_status || { current_version: '2.1.0', latest_version: '2.1.0', update_available: false },
          },
          isError: false,
        };
      }
      if (toolName === 'app_file_action') {
        const action = String((args && args.action) || '');
        const p = String((args && args.path) || '');
        const name = p.split('\\').pop() || p || 'файл';
        if (action === 'run_script' && card.forceRequiresConfirm && !(args && args.confirm_execute)) {
          return {
            content: [{ type: 'text', text: 'Требуется подтверждение запуска.' }],
            structuredContent: { ok: false, requires_confirm: true, action, path: p, message: 'Требуется подтверждение запуска.' },
            isError: false,
          };
        }
        const msg = action === 'run_script'
          ? `Запущено: ${name}`
          : action === 'open_default'
            ? `Открыто: ${name}`
            : action === 'reveal'
              ? `Показано в Проводнике: ${name}`
              : action === 'edit'
                ? `Открыто в редакторе: ${name}`
                : action === 'copy_path'
                  ? `Путь скопирован: ${p}`
                  : `Выполнено: ${action}`;
        return {
          content: [{ type: 'text', text: msg }],
          structuredContent: { ok: true, action, path: p, message: msg },
          isError: false,
        };
      }
      return {
        content: [{ type: 'text', text: 'OK' }],
        structuredContent: { ok: true },
        isError: false,
      };
    }

    window.addEventListener('message', (ev) => {
      const msg = ev.data;
      if (!msg || typeof msg !== 'object' || msg.jsonrpc !== '2.0') return;
      const card = cardsByWin.get(ev.source);
      if (!card) return;

      const hasId = msg.id !== undefined && msg.id !== null;
      const hasMethod = typeof msg.method === 'string';

      if (hasId && !hasMethod) {
        const pending = pendingHostReqs.get(msg.id);
        if (!pending) return;
        pendingHostReqs.delete(msg.id);
        if (msg.error != null) pending.reject(msg.error);
        else pending.resolve(msg.result);
        return;
      }

      if (!hasMethod) return;

      if (msg.method === 'ui/initialize') {
        card.initReceivedAt = performance.now();
        card.initMs = card.initReceivedAt - card.mountT0;
        try {
          card.iframeInitMs = card.iframe && card.iframe.contentWindow
            ? card.iframe.contentWindow.performance.now()
            : card.initMs;
        } catch {
          card.iframeInitMs = card.initMs;
        }
        const theme = card.theme || 'dark';
        const reply = () => {
          if (card.destroyed) return;
          postToCard(card, {
            jsonrpc: '2.0',
            id: msg.id,
            result: {
              protocolVersion: '2026-01-26',
              hostInfo: { name: 'antigravity-host-sim', version: '2.0.0' },
              hostCapabilities: { openLinks: {}, serverTools: {} },
              hostContext: {
                theme,
                styles: { variables: THEME_VARS[theme] || THEME_VARS.dark },
              },
            },
          });
        };
        if (card.sendToolInputBeforeInit && card.toolInputArgs) {
          window.setTimeout(() => {
            if (!card.destroyed) {
              postToCard(card, {
                jsonrpc: '2.0',
                method: 'ui/notifications/tool-input',
                params: { arguments: card.toolInputArgs },
              });
            }
          }, card.toolInputDelayMs || 15);
        }
        if (card.initDelayMs > 0) {
          window.setTimeout(reply, card.initDelayMs);
        } else {
          reply();
        }
        return;
      }

      if (msg.method === 'ui/notifications/initialized') {
        card.initialized = true;
        card.initializedAt = performance.now();
        if (!card.sendToolInputBeforeInit && card.toolInputArgs) {
          postToCard(card, {
            jsonrpc: '2.0',
            method: 'ui/notifications/tool-input',
            params: { arguments: card.toolInputArgs },
          });
        }
        if (card.resultPayload) {
          const deliverResult = () => {
            if (card.destroyed) return;
            card.resultSentAt = performance.now();
            postToCard(card, {
              jsonrpc: '2.0',
              method: 'ui/notifications/tool-result',
              params: card.resultPayload,
            });
            if (typeof card.notifySettled === 'function') {
              window.setTimeout(() => card.notifySettled(), 25);
            }
          };
          if (card.resultDelayMs > 0) {
            window.setTimeout(deliverResult, card.resultDelayMs);
          } else {
            deliverResult();
          }
        }
        return;
      }

      if (msg.method === 'ui/notifications/size-changed') {
        const params = msg.params || {};
        const h = Number(params.height || 0);
        const w = Number(params.width || 0);
        let surfaceAttr = '';
        try {
          const rootEl = card.iframe.contentDocument && card.iframe.contentDocument.getElementById('cardRoot');
          surfaceAttr = rootEl ? (rootEl.dataset.surface || '') : '';
        } catch {
          surfaceAttr = '';
        }
        card.sizeHistory.push({ t: performance.now(), width: w, height: h, surface: surfaceAttr });
        if (h > 0) {
          const clamped = Math.min(800, Math.ceil(h));
          card.iframe.style.height = `${clamped}px`;
        }
        if (card.resultSentAt > 0 && typeof card.notifySettled === 'function') {
          window.requestAnimationFrame(() => card.notifySettled());
        }
        return;
      }

      if (msg.method === 'tools/call') {
        const p = msg.params || {};
        const toolName = String(p.name || '');
        const toolArgs = p.arguments && typeof p.arguments === 'object' ? p.arguments : {};
        const record = { t: performance.now(), cardId: card.id, name: toolName, arguments: toolArgs };
        logs.toolCalls.push(record);
        card.toolCalls.push(record);

        const delay = toolName === 'app_get_state'
          ? (card.stateCallDelayMs ?? 12)
          : (card.toolCallDelayMs ?? 5);
        const respond = () => {
          if (card.destroyed) return;
          postToCard(card, {
            jsonrpc: '2.0',
            id: msg.id,
            result: buildToolResponse(card, toolName, toolArgs),
          });
        };
        if (delay > 0) window.setTimeout(respond, delay);
        else respond();
        return;
      }

      if (msg.method === 'com.google.antigravity/toggle-aux-pane') {
        const p = msg.params || {};
        const record = { t: performance.now(), cardId: card.id, params: p };
        logs.auxPaneCalls.push(record);
        card.auxPaneCalls.push(record);
        const mode = card.auxPaneMode || 'ok';
        const respond = () => {
          if (card.destroyed) return;
          if (mode === '-32601') {
            postToCard(card, {
              jsonrpc: '2.0',
              id: msg.id,
              error: { code: -32601, message: 'Method not found: com.google.antigravity/toggle-aux-pane' },
            });
          } else if (mode === 'isError') {
            postToCard(card, {
              jsonrpc: '2.0',
              id: msg.id,
              result: { isError: true, content: [{ type: 'text', text: 'Preview unavailable' }] },
            });
          } else {
            postToCard(card, {
              jsonrpc: '2.0',
              id: msg.id,
              result: { ok: true },
            });
          }
        };
        window.setTimeout(respond, card.toolCallDelayMs ?? 5);
        return;
      }

      if (msg.method === 'ui/open-link') {
        logs.openLinkCalls.push({ t: performance.now(), cardId: card.id, params: msg.params || {} });
        postToCard(card, { jsonrpc: '2.0', id: msg.id, result: { ok: true } });
        return;
      }

      if (hasId) {
        postToCard(card, {
          jsonrpc: '2.0',
          id: msg.id,
          error: { code: -32601, message: `Method not found: ${msg.method}` },
        });
      }
    });

    function mountCardIframe(card) {
      if (card.mounted || card.destroyed) return;
      card.mounted = true;
      const iframe = document.createElement('iframe');
      iframe.className = 'card-frame';
      iframe.id = `frame-${card.id}`;
      iframe.style.height = `${card.initialHeightPx || 150}px`;
      iframe.setAttribute('title', `Card ${card.id}`);
      card.iframe = iframe;
      card.slotEl.appendChild(iframe);
      cardsByWin.set(iframe.contentWindow, card);
      const srcPath = card.src || '/card.html';
      const cachedHtml = htmlCache.get(srcPath);
      card.mountT0 = performance.now();
      if (typeof cachedHtml === 'string' && cachedHtml.length > 0) {
        iframe.srcdoc = cachedHtml;
      } else {
        iframe.src = srcPath;
      }
    }

    function clearStage() {
      if (lazyObserver) {
        lazyObserver.disconnect();
        lazyObserver = null;
      }
      for (const card of cardsById.values()) {
        card.destroyed = true;
        if (card.iframe && card.iframe.contentWindow) {
          cardsByWin.delete(card.iframe.contentWindow);
        }
      }
      cardsById.clear();
      cardsByWin.clear();
      stage.replaceChildren();
    }

    function createCardEntry(spec, defaultOpts = {}) {
      const id = spec.id || `card-${cardsById.size + 1}`;
      const slot = document.createElement('div');
      slot.className = 'card-slot';
      slot.id = `slot-${id}`;
      const widthPx = spec.widthPx || defaultOpts.widthPx || 480;
      slot.style.width = `${widthPx}px`;
      slot.style.maxWidth = '100%';
      const card = {
        id,
        slotEl: slot,
        iframe: null,
        mounted: false,
        destroyed: false,
        src: spec.src || defaultOpts.src || '/card.html',
        theme: spec.theme || defaultOpts.theme || 'dark',
        initialHeightPx: spec.initialHeightPx || defaultOpts.initialHeightPx || 150,
        initDelayMs: spec.initDelayMs ?? defaultOpts.initDelayMs ?? 0,
        toolInputDelayMs: spec.toolInputDelayMs ?? defaultOpts.toolInputDelayMs ?? 15,
        sendToolInputBeforeInit: Boolean(spec.sendToolInputBeforeInit ?? defaultOpts.sendToolInputBeforeInit),
        resultDelayMs: spec.resultDelayMs ?? defaultOpts.resultDelayMs ?? 0,
        toolCallDelayMs: spec.toolCallDelayMs ?? defaultOpts.toolCallDelayMs ?? 5,
        stateCallDelayMs: spec.stateCallDelayMs ?? defaultOpts.stateCallDelayMs ?? 12,
        auxPaneMode: spec.auxPaneMode || defaultOpts.auxPaneMode || 'ok',
        forceRequiresConfirm: Boolean(spec.forceRequiresConfirm),
        toolInputArgs: spec.toolInputArgs || null,
        resultPayload: spec.resultPayload || null,
        mockStatePayload: spec.mockStatePayload || null,
        kind: spec.kind || 'embed',
        mountT0: 0,
        initReceivedAt: 0,
        initMs: null,
        iframeInitMs: null,
        initialized: false,
        initializedAt: 0,
        resultSentAt: 0,
        sizeHistory: [],
        toolCalls: [],
        auxPaneCalls: [],
        settleWaiters: [],
        notifySettled() {
          if (!this.initialized || this.resultSentAt <= 0) return;
          if (!this.settleWaiters.length) return;
          const waiters = this.settleWaiters.splice(0, this.settleWaiters.length);
          for (const fn of waiters) fn();
        },
      };
      cardsById.set(id, card);
      return card;
    }

    function rectOverlapArea(a, b, tol = 0.5) {
      const ix = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const iy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ix > tol && iy > tol) return Math.round(ix * iy);
      return 0;
    }

    function isVisibleRect(el, win) {
      if (!el) return null;
      const cs = win.getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return null;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) return null;
      return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height, cs };
    }

    window.__sim = {
      clearStage,
      clearLogs() {
        logs.toolCalls.length = 0;
        logs.auxPaneCalls.length = 0;
        logs.openLinkCalls.length = 0;
        logs.clsEntries.length = 0;
        logs.clsTotal = 0;
        for (const card of cardsById.values()) {
          card.toolCalls.length = 0;
          card.auxPaneCalls.length = 0;
        }
      },
      getLogs() {
        return {
          toolCalls: logs.toolCalls.slice(),
          auxPaneCalls: logs.auxPaneCalls.slice(),
          openLinkCalls: logs.openLinkCalls.slice(),
          clsTotal: logs.clsTotal,
          clsEntries: logs.clsEntries.slice(),
        };
      },
      async setupFeed(specs, opts = {}) {
        clearStage();
        await preloadHtml(opts.src || '/card.html');
        setHostTheme(opts.theme || 'dark');
        stage.style.maxWidth = `${(opts.widthPx || 480) + 32}px`;

        lazyObserver = new IntersectionObserver(
          (entries) => {
            for (const entry of entries) {
              if (!entry.isIntersecting) continue;
              const cid = entry.target.dataset.cardId;
              const card = cardsById.get(cid);
              if (card && !card.mounted) {
                mountCardIframe(card);
                lazyObserver.unobserve(entry.target);
              }
            }
          },
          { rootMargin: '0px' }
        );

        specs.forEach((spec, idx) => {
          const p = document.createElement('div');
          p.className = 'chat-msg';
          p.textContent = `Сообщение ассистента #${idx + 1}: подготовлен артефакт для проверки ленивой загрузки карточки в потоке ответа.`;
          stage.appendChild(p);

          const card = createCardEntry(spec, opts);
          card.slotEl.dataset.cardId = card.id;
          stage.appendChild(card.slotEl);
          lazyObserver.observe(card.slotEl);
        });
        return specs.map((s, i) => s.id || `card-${i + 1}`);
      },
      async mountSingle(spec, opts = {}) {
        if (!opts.keepExisting) clearStage();
        await preloadHtml(spec.src || opts.src || '/card.html');
        setHostTheme(spec.theme || opts.theme || 'dark');
        stage.style.maxWidth = `${Math.max(960, (spec.widthPx || opts.widthPx || 480) + 64)}px`;
        const card = createCardEntry(spec, opts);
        stage.appendChild(card.slotEl);
        mountCardIframe(card);
        return card.id;
      },
      setTheme(cardId, theme) {
        setHostTheme(theme);
        const card = cardsById.get(cardId);
        if (!card) return false;
        card.theme = theme;
        return postToCard(card, {
          jsonrpc: '2.0',
          method: 'ui/notifications/host-context-changed',
          params: {
            theme,
            styles: { variables: THEME_VARS[theme] || THEME_VARS.dark },
          },
        });
      },
      setContainerWidth(cardId, widthPx) {
        const card = cardsById.get(cardId);
        if (!card) return false;
        card.slotEl.style.width = `${widthPx}px`;
        return true;
      },
      setAuxPaneMode(cardId, mode) {
        const card = cardsById.get(cardId);
        if (card) card.auxPaneMode = mode;
      },
      setToolCallDelay(cardId, ms) {
        const card = cardsById.get(cardId);
        if (card) card.toolCallDelayMs = ms;
      },
      async sendPing(cardId) {
        const card = cardsById.get(cardId);
        if (!card) return { ok: false };
        return sendHostRequest(card, 'ping', {}, 1500);
      },
      async teardownCard(cardId) {
        const card = cardsById.get(cardId);
        if (!card) return { acked: false, elapsedMs: 0 };
        const t0 = performance.now();
        const res = await sendHostRequest(card, 'ui/resource-teardown', {}, 1500);
        const elapsedMs = performance.now() - t0;
        card.destroyed = true;
        if (card.iframe) {
          if (card.iframe.contentWindow) cardsByWin.delete(card.iframe.contentWindow);
          card.iframe.remove();
        }
        if (card.slotEl && card.slotEl.parentNode) card.slotEl.remove();
        cardsById.delete(cardId);
        return { acked: Boolean(res.ok), elapsedMs };
      },
      focusHostTrap() {
        const trap = document.getElementById('hostFocusTrap');
        if (trap) trap.focus();
      },
      triggerFocusChurn(cardId) {
        const card = cardsById.get(cardId);
        if (!card || !card.iframe || !card.iframe.contentWindow) return false;
        const win = card.iframe.contentWindow;
        const doc = card.iframe.contentDocument;
        try {
          win.dispatchEvent(new win.Event('focus'));
          if (doc) doc.dispatchEvent(new win.Event('visibilitychange'));
          return true;
        } catch {
          return false;
        }
      },
      getCardState(cardId) {
        const card = cardsById.get(cardId);
        if (!card) return null;
        let studioDomCount = 0;
        let surface = '';
        let rootHeight = 0;
        try {
          const doc = card.iframe && card.iframe.contentDocument;
          if (doc) {
            studioDomCount = doc.querySelectorAll('#panelToggles, .topbar, #toastRegion').length;
            const root = doc.getElementById('cardRoot');
            if (root) {
              surface = root.dataset.surface || '';
              rootHeight = Math.ceil(root.getBoundingClientRect().height);
            }
          }
        } catch {
          // ignore detached
        }
        return {
          id: card.id,
          kind: card.kind,
          mounted: card.mounted,
          initialized: card.initialized,
          initMs: card.initMs,
          iframeInitMs: card.iframeInitMs,
          resultSentAt: card.resultSentAt,
          sizeHistory: card.sizeHistory.slice(),
          toolCalls: card.toolCalls.slice(),
          auxPaneCalls: card.auxPaneCalls.slice(),
          studioDomCount,
          surface,
          rootHeight,
        };
      },
      getAllCardIds() {
        return Array.from(cardsById.keys());
      },
      now() {
        return performance.now();
      },
      waitForCardSettled(cardId, timeoutMs = 4000) {
        const card = cardsById.get(cardId);
        if (!card) return Promise.resolve(null);
        if (card.initialized && card.resultSentAt > 0 && card.sizeHistory.length > 0) {
          return Promise.resolve(this.getCardState(cardId));
        }
        return new Promise((resolve) => {
          let done = false;
          const finish = () => {
            if (done) return;
            done = true;
            window.clearTimeout(timer);
            resolve(this.getCardState(cardId));
          };
          const timer = window.setTimeout(finish, timeoutMs);
          card.settleWaiters.push(finish);
        });
      },
      async waitForFiniteAnimations(cardId) {
        const card = cardsById.get(cardId);
        if (!card || !card.iframe || !card.iframe.contentDocument) return;
        const doc = card.iframe.contentDocument;
        const win = card.iframe.contentWindow;
        const finite = [];
        try {
          for (const anim of doc.getAnimations()) {
            const timing = anim.effect && anim.effect.getComputedTiming ? anim.effect.getComputedTiming() : null;
            if (!timing || timing.iterations !== Infinity) {
              finite.push(anim.finished.catch(() => {}));
            }
          }
        } catch {
          // ignore if getAnimations unsupported
        }
        if (finite.length > 0) {
          await Promise.race([
            Promise.all(finite),
            new Promise((r) => window.setTimeout(r, 350)),
          ]);
        }
        await new Promise((r) => (win ? win.requestAnimationFrame(() => win.requestAnimationFrame(r)) : window.setTimeout(r, 20)));
      },
      inspectGeometry(cardId) {
        const card = cardsById.get(cardId);
        if (!card || !card.iframe || !card.iframe.contentDocument) {
          return { error: 'Card iframe unavailable' };
        }
        const doc = card.iframe.contentDocument;
        const win = card.iframe.contentWindow;
        const docEl = doc.documentElement;
        const overflowPx = Math.max(0, Math.ceil(docEl.scrollWidth - docEl.clientWidth));

        // 1. Check ZERO position:fixed visible elements
        const fixedElements = [];
        for (const el of doc.querySelectorAll('*')) {
          const info = isVisibleRect(el, win);
          if (info && info.cs.position === 'fixed') {
            fixedElements.push({ tag: el.tagName, cls: String(el.className || ''), width: Math.round(info.width), height: Math.round(info.height) });
          }
        }

        // 2. Check status/confirm bars are in-flow (not fixed/absolute)
        const barPositions = [];
        const statusBars = Array.from(doc.querySelectorAll('.card-status-bar'))
          .map((el) => ({ el, label: `.card-status-bar[${el.dataset.tone || ''}]`, info: isVisibleRect(el, win) }))
          .filter((x) => x.info);
        const confirmBars = Array.from(doc.querySelectorAll('.inline-confirm-bar'))
          .map((el) => ({ el, label: '.inline-confirm-bar', info: isVisibleRect(el, win) }))
          .filter((x) => x.info);

        for (const b of [...statusBars, ...confirmBars]) {
          barPositions.push({ label: b.label, position: b.info.cs.position });
        }

        // 3. Pairwise overlap checks
        const overlaps = [];
        const rowTargets = [];
        const targetSelectors = ['.file-row', '.file-title', '.file-line2', '.file-path-mono', '.file-actions'];
        for (const sel of targetSelectors) {
          for (const el of doc.querySelectorAll(sel)) {
            const info = isVisibleRect(el, win);
            if (info) rowTargets.push({ el, label: sel, info });
          }
        }

        // Status bars vs every row target & confirm bar
        for (const sb of statusBars) {
          for (const rt of rowTargets) {
            if (sb.el.contains(rt.el) || rt.el.contains(sb.el)) continue;
            const area = rectOverlapArea(sb.info, rt.info);
            if (area > 0) overlaps.push({ a: sb.label, b: rt.label, areaPx: area });
          }
          for (const cb of confirmBars) {
            const area = rectOverlapArea(sb.info, cb.info);
            if (area > 0) overlaps.push({ a: sb.label, b: cb.label, areaPx: area });
          }
        }

        // Confirm bars vs every row target
        for (const cb of confirmBars) {
          for (const rt of rowTargets) {
            if (cb.el.contains(rt.el) || rt.el.contains(cb.el)) continue;
            const area = rectOverlapArea(cb.info, rt.info);
            if (area > 0) overlaps.push({ a: cb.label, b: rt.label, areaPx: area });
          }
        }

        // Intra-row layout checks (icon vs main, main vs actions, line1 vs line2, sibling action buttons)
        for (const row of doc.querySelectorAll('.file-row')) {
          const rowInfo = isVisibleRect(row, win);
          if (!rowInfo) continue;
          const icon = isVisibleRect(row.querySelector('.file-icon'), win);
          const main = isVisibleRect(row.querySelector('.file-main'), win);
          const actions = isVisibleRect(row.querySelector('.file-actions'), win);
          const line1 = isVisibleRect(row.querySelector('.file-line1'), win);
          const line2 = isVisibleRect(row.querySelector('.file-line2'), win);
          if (icon && main) {
            const a = rectOverlapArea(icon, main);
            if (a > 0) overlaps.push({ a: '.file-icon', b: '.file-main', areaPx: a });
          }
          if (main && actions) {
            const a = rectOverlapArea(main, actions);
            if (a > 0) overlaps.push({ a: '.file-main', b: '.file-actions', areaPx: a });
          }
          if (line1 && line2) {
            const a = rectOverlapArea(line1, line2);
            if (a > 0) overlaps.push({ a: '.file-line1', b: '.file-line2', areaPx: a });
          }
          const btns = Array.from(row.querySelectorAll('.file-actions button'))
            .map((b) => ({ b, info: isVisibleRect(b, win) }))
            .filter((x) => x.info);
          for (let i = 0; i < btns.length; i++) {
            for (let j = i + 1; j < btns.length; j++) {
              const a = rectOverlapArea(btns[i].info, btns[j].info);
              if (a > 0) {
                overlaps.push({
                  a: `btn[${btns[i].b.dataset.act || i}]`,
                  b: `btn[${btns[j].b.dataset.act || j}]`,
                  areaPx: a,
                });
              }
            }
          }
        }

        const actionButtons = Array.from(doc.querySelectorAll('.file-actions button'))
          .map((b) => {
            const info = isVisibleRect(b, win);
            if (!info) return null;
            return {
              act: b.dataset.act || b.getAttribute('aria-label') || b.textContent.trim(),
              left: Math.round(info.left * 10) / 10,
              width: Math.round(info.width * 10) / 10,
              isDone: b.classList.contains('is-done'),
            };
          })
          .filter(Boolean);

        const rootEl = doc.getElementById('cardRoot');
        const skelEl = doc.getElementById('cardSkeleton');
        const skeletonDisplay = skelEl ? win.getComputedStyle(skelEl).display : 'none';
        const skeletonHeight = skelEl ? Math.round(skelEl.getBoundingClientRect().height) : 0;

        return {
          surface: rootEl ? (rootEl.dataset.surface || '') : '',
          skeletonDisplay,
          skeletonHeight,
          clientWidth: docEl.clientWidth,
          scrollWidth: docEl.scrollWidth,
          overflowPx,
          fixedElements,
          barPositions,
          overlaps,
          statusBarCount: statusBars.length,
          confirmBarCount: confirmBars.length,
          missingTagCount: doc.querySelectorAll('.missing-tag').length,
          actionButtons,
        };
      },
    };
  })();
  </script>
</body>
</html>
"""


class _SimHttpServer:
    """Ephemeral localhost HTTP server serving Host Simulator + card/studio HTML bundles."""

    def __init__(self, card_html_bytes: bytes, app_html_bytes: bytes) -> None:
        self._host_bytes = _build_host_html().encode("utf-8")
        self._card_bytes = card_html_bytes
        self._app_bytes = app_html_bytes
        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path in ("/", "/index.html"):
                    body = outer._host_bytes
                    ctype = "text/html; charset=utf-8"
                elif path == "/card.html":
                    body = outer._card_bytes
                    ctype = "text/html; charset=utf-8"
                elif path == "/app.html":
                    body = outer._app_bytes
                    ctype = "text/html; charset=utf-8"
                elif path == "/favicon.ico":
                    self.send_response(204)
                    self.end_headers()
                    return
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                cache_hdr = "public, max-age=300" if path in ("/card.html", "/app.html") else "no-store"
                self.send_header("Cache-Control", cache_hdr)
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except BrokenPipeError:
                    pass

            def log_message(self, _fmt: str, *_args: Any) -> None:
                return

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._httpd.daemon_threads = True
        self.port = int(self._httpd.server_address[1])
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        try:
            self._httpd.shutdown()
            self._httpd.server_close()
        except Exception:
            pass


def _attach_error_collectors(page: Any) -> tuple[list[str], list[str]]:
    console_errors: list[str] = []
    page_errors: list[str] = []

    def _on_console(msg: Any) -> None:
        if msg.type == "error":
            console_errors.append(msg.text)

    def _on_page_error(err: Any) -> None:
        page_errors.append(str(err))

    page.on("console", _on_console)
    page.on("pageerror", _on_page_error)
    return console_errors, page_errors


def _wait_for_card_settled(page: Any, card_id: str, timeout_ms: int = 4000) -> dict[str, Any]:
    st = page.evaluate("([cid, ms]) => window.__sim.waitForCardSettled(cid, ms)", [card_id, timeout_ms])
    return st if isinstance(st, dict) else {}


def _get_button_center_in_viewport(page: Any, card_id: str, selector: str) -> tuple[float, float] | None:
    pos = page.evaluate(
        """([cid, sel]) => {
          const iframe = document.getElementById(`frame-${cid}`);
          if (!iframe || !iframe.contentDocument) return null;
          const btn = iframe.contentDocument.querySelector(sel);
          if (!btn) return null;
          btn.scrollIntoView({ block: 'center', inline: 'nearest' });
          const ir = iframe.getBoundingClientRect();
          const br = btn.getBoundingClientRect();
          if (br.width < 1 || br.height < 1) return null;
          return { x: ir.left + br.left + br.width / 2, y: ir.top + br.top + br.height / 2 };
        }""",
        [card_id, selector],
    )
    if not pos:
        return None
    return float(pos["x"]), float(pos["y"])


# ---------------------------------------------------------------------------
# Suite 1: Bundle, Init Speed & Zero-CLS (`--suite cls`)
# ---------------------------------------------------------------------------


def run_suite_cls(
    browser: Any,
    base_url: str,
    card_path: Path,
    *,
    is_fallback_app: bool,
) -> dict[str, Any]:
    errors: list[str] = []
    checks: dict[str, bool] = {}

    card_bytes = card_path.stat().st_size
    card_kib = round(card_bytes / 1024.0, 2)
    checks["bundle_under_55kib"] = card_bytes < CARD_HARD_CAP_BYTES
    if not checks["bundle_under_55kib"]:
        errors.append(
            f"Bundle size {card_bytes} B ({card_kib} KiB) exceeds 55 KiB cap ({CARD_HARD_CAP_BYTES} B)"
        )

    cat = _fixture_catalog()
    inline_items = [cat["exe"], cat["docx"], cat["ps1"]]
    compact_items = [cat["exe"], cat["ps1"], cat["docx"], cat["py"], cat["png"], cat["zip"]]
    deck_items = [
        cat["exe"], cat["ps1"], cat["docx"], cat["folder"],
        cat["missing"], cat["cyrillic_md"], cat["py"], cat["json"],
    ]

    feed_specs: list[dict[str, Any]] = [
        {
            "id": "c1-exe",
            "kind": "embed",
            "resultDelayMs": 20,
            "toolInputArgs": {"path": cat["exe"]["path"], "title": cat["exe"]["title"], "role": cat["exe"]["role"]},
            "resultPayload": _make_present_payload([cat["exe"]], layout="embed"),
        },
        {
            "id": "c2-ps1",
            "kind": "embed",
            "resultDelayMs": 60,
            "toolInputArgs": {"path": cat["ps1"]["path"], "title": cat["ps1"]["title"], "role": cat["ps1"]["role"]},
            "resultPayload": _make_present_payload([cat["ps1"]], layout="embed"),
        },
        {
            "id": "c3-docx",
            "kind": "embed",
            "resultDelayMs": 0,
            "toolInputArgs": {"path": cat["docx"]["path"], "title": cat["docx"]["title"], "role": cat["docx"]["role"]},
            "resultPayload": _make_present_payload([cat["docx"]], layout="embed"),
        },
        {
            "id": "c4-folder",
            "kind": "embed",
            "resultDelayMs": 90,
            "toolInputArgs": {"path": cat["folder"]["path"] + "\\", "title": cat["folder"]["title"]},
            "resultPayload": _make_present_payload([cat["folder"]], layout="embed"),
        },
        {
            "id": "c5-missing",
            "kind": "embed",
            "resultDelayMs": 45,
            "toolInputArgs": {"path": cat["missing"]["path"], "title": cat["missing"]["title"]},
            "resultPayload": _make_present_payload([cat["missing"]], layout="embed"),
        },
        {
            "id": "c6-cyrillic",
            "kind": "embed",
            "resultDelayMs": 120,
            "toolInputArgs": {"path": cat["cyrillic_md"]["path"], "title": cat["cyrillic_md"]["title"]},
            "resultPayload": _make_present_payload([cat["cyrillic_md"]], layout="embed"),
        },
        {
            "id": "c7-inline",
            "kind": "inline",
            "resultDelayMs": 50,
            "toolInputArgs": {"title": "Файлы релиза", "items": inline_items, "layout": "inline"},
            "resultPayload": _make_present_payload(inline_items, layout="inline", title="Файлы релиза"),
        },
        {
            "id": "c8-compact",
            "kind": "compact",
            "resultDelayMs": 80,
            "toolInputArgs": {"title": "Все изменения", "items": compact_items, "layout": "compact"},
            "resultPayload": _make_present_payload(compact_items, layout="compact", title="Все изменения"),
        },
        {
            "id": "c9-deck",
            "kind": "deck",
            "resultDelayMs": 35,
            "toolInputArgs": {"paths": [cat["exe"]["path"]], "layout": "deck"},
            "resultPayload": _make_present_payload([cat["exe"]], layout="deck", all_files=deck_items),
        },
        {
            "id": "c10-py",
            "kind": "embed",
            "resultDelayMs": 0,
            "toolInputArgs": {"path": cat["py"]["path"], "title": cat["py"]["title"]},
            "resultPayload": _make_present_payload([cat["py"]], layout="embed"),
        },
        {
            "id": "c11-png",
            "kind": "embed",
            "resultDelayMs": 75,
            "toolInputArgs": {"path": cat["png"]["path"], "title": cat["png"]["title"]},
            "resultPayload": _make_present_payload([cat["png"]], layout="embed"),
        },
        {
            "id": "c12-zip",
            "kind": "embed",
            "resultDelayMs": 150,
            "toolInputArgs": {"path": cat["zip"]["path"], "title": cat["zip"]["title"]},
            "resultPayload": _make_present_payload([cat["zip"]], layout="embed"),
        },
    ]

    context = browser.new_context(viewport={"width": 640, "height": 760})
    page = context.new_page()
    console_errors, page_errors = _attach_error_collectors(page)
    try:
        page.goto(base_url, wait_until="domcontentloaded")
        card_ids: list[str] = page.evaluate(
            "([specs, opts]) => window.__sim.setupFeed(specs, opts)",
            [feed_specs, {"widthPx": 480, "theme": "dark", "initialHeightPx": 150}],
        )

        # Scroll sequentially so IntersectionObserver lazily mounts each card one-by-one.
        for cid in card_ids:
            page.wait_for_timeout(35)
            page.evaluate(
                "(id) => { const el = document.getElementById(`slot-${id}`); if (el) el.scrollIntoView({ block: 'center' }); }",
                cid,
            )
            _wait_for_card_settled(page, cid, timeout_ms=4000)

        # Wait briefly after final card settles, then record post-settle CLS baseline.
        page.wait_for_timeout(120)
        settled_ts = float(page.evaluate("() => window.__sim.now()"))

        # Verify ping roundtrip & zero post-settle CLS under idle + focus interaction.
        ping_res = page.evaluate("(id) => window.__sim.sendPing(id)", card_ids[0])
        checks["ping_roundtrip"] = bool(ping_res and ping_res.get("ok"))
        if not checks["ping_roundtrip"]:
            errors.append(f"Card ping roundtrip failed: {ping_res}")

        page.wait_for_timeout(320)
        logs = page.evaluate("() => window.__sim.getLogs()")
        post_settle_cls = sum(
            float(e["value"]) for e in logs.get("clsEntries", []) if float(e.get("t", 0)) >= settled_ts
        )

        card_states = [page.evaluate("(id) => window.__sim.getCardState(id)", cid) for cid in card_ids]
        init_times = [float(st["initMs"]) for st in card_states if st and st.get("initMs") is not None]
        iframe_init_times = [
            float(st["iframeInitMs"]) for st in card_states if st and st.get("iframeInitMs") is not None
        ]
        median_init_ms = round(statistics.median(init_times), 2) if init_times else 9999.0
        median_iframe_init_ms = (
            round(statistics.median(iframe_init_times), 2) if iframe_init_times else median_init_ms
        )
        sorted_inits = sorted(init_times)
        p95_idx = min(len(sorted_inits) - 1, int(round(0.95 * (len(sorted_inits) - 1)))) if sorted_inits else 0
        p95_init_ms = round(sorted_inits[p95_idx], 2) if sorted_inits else 9999.0

        studio_dom_total = sum(int(st.get("studioDomCount", 0)) for st in card_states if st)
        pending_size_emissions = 0
        embed_spikes = []
        bounces = []
        size_counts: dict[str, int] = {}

        for st in card_states:
            if not st:
                continue
            cid = st["id"]
            hist = st.get("sizeHistory", [])
            size_counts[cid] = len(hist)
            for ev in hist:
                if ev.get("surface") == "pending":
                    pending_size_emissions += 1
            heights = [int(ev.get("height", 0)) for ev in hist]
            if st.get("kind") == "embed":
                max_h = max(heights) if heights else 0
                if max_h > 300:
                    embed_spikes.append({"cardId": cid, "maxHeight": max_h, "heights": heights})
            for prev_h, cur_h in zip(heights, heights[1:]):
                if prev_h >= 400 and cur_h <= 140 and (prev_h - cur_h) >= 250:
                    bounces.append({"cardId": cid, "from": prev_h, "to": cur_h})

        checks["all_12_initialized"] = len(init_times) == 12
        checks["zero_studio_dom_in_card"] = studio_dom_total == 0
        checks["median_init_under_15ms"] = median_iframe_init_ms < 15.0
        checks["zero_embed_spikes_gt_300px"] = len(embed_spikes) == 0
        checks["zero_height_bounces"] = len(bounces) == 0
        checks["zero_pending_size_changed"] = pending_size_emissions == 0
        checks["post_settle_cls_zero"] = round(post_settle_cls, 4) == 0.0
        checks["zero_console_or_page_errors"] = (len(console_errors) == 0 and len(page_errors) == 0)

        if not checks["all_12_initialized"]:
            errors.append(f"Only {len(init_times)}/12 lazy iframes initialized")
        if not checks["zero_studio_dom_in_card"]:
            errors.append(f"Found {studio_dom_total} Studio DOM nodes inside card bundle")
        if not checks["median_init_under_15ms"]:
            errors.append(
                f"Median card iframe init {median_iframe_init_ms} ms >= 15.0 ms "
                f"(host mount median={median_init_ms} ms, p95={p95_init_ms} ms)"
            )
        if not checks["zero_embed_spikes_gt_300px"]:
            errors.append(f"Embed height spikes > 300px: {embed_spikes}")
        if not checks["zero_height_bounces"]:
            errors.append(f"Height bounces detected: {bounces}")
        if not checks["zero_pending_size_changed"]:
            errors.append(f"size-changed emitted {pending_size_emissions} times while surface=pending")
        if not checks["post_settle_cls_zero"]:
            errors.append(f"Post-settle CLS={post_settle_cls:.4f} (expected 0.000)")
        if not checks["zero_console_or_page_errors"]:
            errors.append(f"Errors: console={console_errors}, page={page_errors}")

        return {
            "suite": "cls",
            "passed": len(errors) == 0,
            "checks": checks,
            "metrics": {
                "card_bundle_bytes": card_bytes,
                "card_bundle_kib": card_kib,
                "card_under_50kib_target": card_bytes < CARD_TARGET_BYTES,
                "is_fallback_app": is_fallback_app,
                "cards_mounted": len(init_times),
                "median_init_ms": median_iframe_init_ms,
                "median_mount_to_init_ms": median_init_ms,
                "p95_mount_to_init_ms": p95_init_ms,
                "iframe_init_times_ms": [round(x, 2) for x in iframe_init_times],
                "init_times_ms": [round(x, 2) for x in init_times],
                "size_changed_counts": size_counts,
                "studio_dom_count": studio_dom_total,
                "embed_spikes": embed_spikes,
                "bounces": bounces,
                "post_settle_cls": round(post_settle_cls, 4),
                "total_feed_cls": round(float(logs.get("clsTotal", 0.0)), 4),
            },
            "errors": errors,
        }
    finally:
        context.close()


# ---------------------------------------------------------------------------
# Suite 2: 50/50 1st-Click Reliability, Pre-Connect Queue & Preview (`--suite click`)
# ---------------------------------------------------------------------------


def _perform_unfocused_click(
    page: Any,
    card_id: str,
    selector: str,
    *,
    hold_ms: int = 72,
    churn_at_ms: int = 12,
) -> bool:
    page.evaluate("() => window.__sim.focusHostTrap()")
    page.wait_for_timeout(10)
    center = _get_button_center_in_viewport(page, card_id, selector)
    if center is None:
        return False
    cx, cy = center
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.wait_for_timeout(churn_at_ms)
    page.evaluate("(cid) => window.__sim.triggerFocusChurn(cid)", card_id)
    page.wait_for_timeout(max(10, hold_ms - churn_at_ms))
    page.mouse.up()
    return True


def run_suite_click(
    browser: Any,
    base_url: str,
    *,
    has_app_html: bool,
) -> dict[str, Any]:
    errors: list[str] = []
    checks: dict[str, bool] = {}
    cat = _fixture_catalog()

    context = browser.new_context(viewport={"width": 720, "height": 760})
    page = context.new_page()
    console_errors, page_errors = _attach_error_collectors(page)
    try:
        page.goto(base_url, wait_until="domcontentloaded")

        # --- Part A: 50 consecutive unfocused 1st clicks (40 on card.html + 10 on Studio app.html) ---
        card_cases = [
            ("launch_exe", cat["exe"], '[data-act="primary"]', "tools/call", "run_script"),
            ("open_docx", cat["docx"], '[data-act="primary"]', "tools/call", "open_default"),
            ("reveal_docx", cat["docx"], '[data-act="reveal"]', "tools/call", "reveal"),
            ("edit_ps1", cat["ps1"], '[data-act="primary"]', "tools/call", "edit"),
            ("copy_ps1", cat["ps1"], '[data-act="copy"]', "tools/call", "copy_path"),
            ("preview_md", cat["cyrillic_md"], '[data-act="preview"]', "aux_pane", "fileView"),
        ]

        card_click_target = 40 if has_app_html else 50
        studio_click_target = 50 - card_click_target
        click_successes = 0
        click_total = 0
        click_failures: list[dict[str, Any]] = []

        # Mount reusable cards for the 6 action scenarios (safe_script_confirm=False on exe for direct 1st-click launch).
        mounted_cases: list[tuple[str, str, str, str, str]] = []
        for idx, (label, item, sel, rpc_kind, expected_act) in enumerate(card_cases):
            cid = page.evaluate(
                "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                [
                    {
                        "id": f"clk-{label}",
                        "src": "/card.html",
                        "widthPx": 520,
                        "theme": "dark",
                        "toolCallDelayMs": 6,
                        "stateCallDelayMs": 12,
                        "toolInputArgs": {"path": item["path"], "title": item["title"]},
                        "resultPayload": _make_present_payload(
                            [item],
                            layout="embed",
                            safe_script_confirm=False,
                        ),
                    },
                    {"keepExisting": idx > 0},
                ],
            )
            _wait_for_card_settled(page, cid)
            mounted_cases.append((cid, label, sel, rpc_kind, expected_act))

        for i in range(card_click_target):
            cid, label, sel, rpc_kind, expected_act = mounted_cases[i % len(mounted_cases)]
            before = page.evaluate("() => window.__sim.getLogs()")
            before_count = len(before["auxPaneCalls"] if rpc_kind == "aux_pane" else before["toolCalls"])
            clicked = _perform_unfocused_click(page, cid, sel, hold_ms=65 + (i % 4) * 7, churn_at_ms=14)
            matched = False
            if clicked:
                deadline = time.monotonic() + 0.45
                while time.monotonic() < deadline:
                    after = page.evaluate("() => window.__sim.getLogs()")
                    bucket = after["auxPaneCalls"] if rpc_kind == "aux_pane" else after["toolCalls"]
                    if len(bucket) > before_count:
                        new_calls = bucket[before_count:]
                        if rpc_kind == "aux_pane":
                            if any(c.get("params", {}).get("tabType") == expected_act for c in new_calls):
                                matched = True
                                break
                        else:
                            if any(
                                c.get("name") == "app_file_action"
                                and c.get("arguments", {}).get("action") == expected_act
                                for c in new_calls
                            ):
                                matched = True
                                break
                    page.wait_for_timeout(15)
            click_total += 1
            if matched:
                click_successes += 1
            else:
                click_failures.append({"index": click_total, "surface": "card", "case": label})

        # Studio unfocused 1st clicks (10 clicks) under active focus + visibilitychange + fast app_get_state churn
        if studio_click_target > 0:
            studio_files = [cat["docx"], cat["ps1"], cat["cyrillic_md"]]
            studio_id = page.evaluate(
                "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                [
                    {
                        "id": "clk-studio",
                        "src": "/app.html",
                        "widthPx": 660,
                        "initialHeightPx": 520,
                        "theme": "dark",
                        "toolCallDelayMs": 6,
                        "stateCallDelayMs": 10,
                        "resultPayload": _make_studio_payload(studio_files, active_tab="files", safe_script_confirm=False),
                    },
                    {"keepExisting": False},
                ],
            )
            _wait_for_card_settled(page, studio_id, timeout_ms=5000)
            page.wait_for_timeout(180)
            studio_selectors = [
                ('.file-item-wrap .btn-row-primary', "open_default"),
                ('.file-item-wrap button[aria-label="Показать в Проводнике"]', "reveal"),
                ('.file-item-wrap button[aria-label="Копировать путь"]', "copy_path"),
            ]
            for j in range(studio_click_target):
                sel, expected_act = studio_selectors[j % len(studio_selectors)]
                before = page.evaluate("() => window.__sim.getLogs()")
                before_count = len(before["toolCalls"])
                clicked = _perform_unfocused_click(page, studio_id, sel, hold_ms=75, churn_at_ms=10)
                matched = False
                if clicked:
                    deadline = time.monotonic() + 0.55
                    while time.monotonic() < deadline:
                        after = page.evaluate("() => window.__sim.getLogs()")
                        new_calls = after["toolCalls"][before_count:]
                        if any(
                            c.get("name") == "app_file_action"
                            and c.get("arguments", {}).get("action") == expected_act
                            for c in new_calls
                        ):
                            matched = True
                            break
                        page.wait_for_timeout(15)
                click_total += 1
                if matched:
                    click_successes += 1
                else:
                    click_failures.append({"index": click_total, "surface": "studio", "action": expected_act})

        checks["first_click_50_of_50"] = (click_total == 50 and click_successes == 50)
        if not checks["first_click_50_of_50"]:
            errors.append(f"Unfocused 1st-click rate {click_successes}/{click_total} (failures={click_failures[:5]})")

        # --- Part B: Pre-connect queued click (click BEFORE ui/initialize resolves) ---
        page.evaluate("() => window.__sim.clearLogs()")
        pre_id = page.evaluate(
            "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
            [
                {
                    "id": "pre-connect",
                    "src": "/card.html",
                    "widthPx": 480,
                    "theme": "dark",
                    "initDelayMs": 280,
                    "toolInputDelayMs": 15,
                    "sendToolInputBeforeInit": True,
                    "resultDelayMs": 0,
                    "toolCallDelayMs": 5,
                    "toolInputArgs": {"path": cat["docx"]["path"], "title": cat["docx"]["title"]},
                    "resultPayload": _make_present_payload([cat["docx"]], layout="embed"),
                },
                {"keepExisting": False},
            ],
        )
        # Wait for optimistic button to render while ui/initialize is STILL pending!
        btn_pos = None
        deadline = time.monotonic() + 0.22
        while time.monotonic() < deadline:
            btn_pos = _get_button_center_in_viewport(page, pre_id, '[data-act="primary"]')
            if btn_pos is not None:
                break
            page.wait_for_timeout(10)

        pre_clicked_before_init = False
        pre_drains_after_init = False
        if btn_pos is not None:
            st_before = page.evaluate("(id) => window.__sim.getCardState(id)", pre_id)
            pre_clicked_before_init = not bool(st_before and st_before.get("initialized"))
            page.mouse.click(btn_pos[0], btn_pos[1])
            page.wait_for_timeout(450)
            logs_pre = page.evaluate("() => window.__sim.getLogs()")
            pre_drains_after_init = any(
                c.get("cardId") == pre_id
                and c.get("name") == "app_file_action"
                and c.get("arguments", {}).get("action") == "open_default"
                for c in logs_pre["toolCalls"]
            )
        checks["pre_connect_queue_executes"] = pre_clicked_before_init and pre_drains_after_init
        if not checks["pre_connect_queue_executes"]:
            errors.append(
                f"Pre-connect click queue failed (clickedBeforeInit={pre_clicked_before_init}, drained={pre_drains_after_init})"
            )

        # --- Part C: Double-click idempotency lock during slow 140ms RPC ---
        page.evaluate("() => window.__sim.clearLogs()")
        dbl_id = page.evaluate(
            "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
            [
                {
                    "id": "dbl-lock",
                    "src": "/card.html",
                    "widthPx": 480,
                    "theme": "dark",
                    "toolCallDelayMs": 150,
                    "toolInputArgs": {"path": cat["docx"]["path"], "title": cat["docx"]["title"]},
                    "resultPayload": _make_present_payload([cat["docx"]], layout="embed"),
                },
                {"keepExisting": False},
            ],
        )
        _wait_for_card_settled(page, dbl_id)
        dbl_pos = _get_button_center_in_viewport(page, dbl_id, '[data-act="primary"]')
        dbl_calls = 0
        if dbl_pos is not None:
            page.mouse.click(dbl_pos[0], dbl_pos[1])
            page.wait_for_timeout(20)
            page.mouse.click(dbl_pos[0], dbl_pos[1])
            page.wait_for_timeout(260)
            logs_dbl = page.evaluate("() => window.__sim.getLogs()")
            dbl_calls = sum(
                1
                for c in logs_dbl["toolCalls"]
                if c.get("cardId") == dbl_id and c.get("arguments", {}).get("action") == "open_default"
            )
        checks["double_click_idempotent_single_rpc"] = (dbl_calls == 1)
        if not checks["double_click_idempotent_single_rpc"]:
            errors.append(f"Double-click lock expected 1 RPC, got {dbl_calls}")

        # --- Part D: toggle-aux-pane Cyrillic+space+# RFC 8089 URI + -32601 & isError fallback CTA ---
        page.evaluate("() => window.__sim.clearLogs()")
        prev_id = page.evaluate(
            "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
            [
                {
                    "id": "preview-test",
                    "src": "/card.html",
                    "widthPx": 480,
                    "theme": "dark",
                    "auxPaneMode": "ok",
                    "toolCallDelayMs": 5,
                    "toolInputArgs": {"path": cat["cyrillic_md_no_uri"]["path"]},
                    "resultPayload": _make_present_payload([cat["cyrillic_md_no_uri"]], layout="embed"),
                },
                {"keepExisting": False},
            ],
        )
        _wait_for_card_settled(page, prev_id)
        pbtn = _get_button_center_in_viewport(page, prev_id, '[data-act="preview"]')
        uri_sent = ""
        if pbtn is not None:
            page.mouse.click(pbtn[0], pbtn[1])
            page.wait_for_timeout(120)
            logs_prev = page.evaluate("() => window.__sim.getLogs()")
            if logs_prev["auxPaneCalls"]:
                uri_sent = str(logs_prev["auxPaneCalls"][-1].get("params", {}).get("uri", ""))

        checks["preview_rfc8089_uri_encoded"] = (
            uri_sent.startswith("file:///C:/")
            and "%20" in uri_sent
            and "%23" in uri_sent
            and " " not in uri_sent
            and "#" not in uri_sent
            and "%D0%" in uri_sent.upper()
        )
        if not checks["preview_rfc8089_uri_encoded"]:
            errors.append(f"Preview URI encoding failed: {uri_sent!r}")

        # Mode -32601 -> warning status bar + "Открыть" CTA triggers open_default
        page.evaluate("([cid, m]) => window.__sim.setAuxPaneMode(cid, m)", [prev_id, "-32601"])
        page.evaluate("() => window.__sim.clearLogs()")
        if pbtn is not None:
            page.mouse.click(pbtn[0], pbtn[1])
            page.wait_for_timeout(140)
        cta_info_32601 = page.evaluate(
            """(cid) => {
              const doc = document.getElementById(`frame-${cid}`).contentDocument;
              const bar = doc.querySelector('.card-status-bar[data-tone="warning"]');
              const cta = bar ? bar.querySelector('.card-status-action') : null;
              return { hasBar: Boolean(bar), ctaText: cta ? cta.textContent.trim() : '' };
            }""",
            prev_id,
        )
        cta_clicked_ok = False
        if cta_info_32601.get("hasBar") and cta_info_32601.get("ctaText") == "Открыть":
            cta_pos = _get_button_center_in_viewport(page, prev_id, ".card-status-bar .card-status-action")
            if cta_pos is not None:
                page.mouse.click(cta_pos[0], cta_pos[1])
                page.wait_for_timeout(140)
                logs_cta = page.evaluate("() => window.__sim.getLogs()")
                cta_clicked_ok = any(
                    c.get("name") == "app_file_action" and c.get("arguments", {}).get("action") == "open_default"
                    for c in logs_cta["toolCalls"]
                )
        checks["preview_32601_fallback_cta"] = bool(cta_clicked_ok)
        if not checks["preview_32601_fallback_cta"]:
            errors.append(f"Preview -32601 fallback bar/CTA failed: {cta_info_32601}")

        # Mode isError -> warning status bar with "Открыть" CTA
        page.evaluate("([cid, m]) => window.__sim.setAuxPaneMode(cid, m)", [prev_id, "isError"])
        if pbtn is not None:
            page.mouse.click(pbtn[0], pbtn[1])
            page.wait_for_timeout(140)
        cta_info_iserr = page.evaluate(
            """(cid) => {
              const doc = document.getElementById(`frame-${cid}`).contentDocument;
              const bar = doc.querySelector('.card-status-bar[data-tone="warning"]');
              const cta = bar ? bar.querySelector('.card-status-action') : null;
              return { hasBar: Boolean(bar), ctaText: cta ? cta.textContent.trim() : '' };
            }""",
            prev_id,
        )
        checks["preview_iserror_fallback_cta"] = bool(
            cta_info_iserr.get("hasBar") and cta_info_iserr.get("ctaText") == "Открыть"
        )
        if not checks["preview_iserror_fallback_cta"]:
            errors.append(f"Preview isError fallback bar failed: {cta_info_iserr}")

        # --- Part E: Security regression — 4-slash UNC `file:////host/share` MUST be blocked client-side ---
        page.evaluate("() => window.__sim.clearLogs()")
        unc4_item = _make_item(
            r"C:\Work\placeholder.md",
            category="code",
            title="UNC Leak Probe",
            preview_supported=True,
            exists=False,
        )
        unc4_item["path"] = "file:////evil-server/share/leak.md"
        unc4_item["file_uri"] = "file:////evil-server/share/leak.md"
        unc4_id = page.evaluate(
            "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
            [
                {
                    "id": "preview-unc4",
                    "src": "/card.html",
                    "widthPx": 480,
                    "theme": "dark",
                    "auxPaneMode": "ok",
                    "toolCallDelayMs": 5,
                    "resultPayload": _make_present_payload([unc4_item], layout="embed"),
                },
                {"keepExisting": False},
            ],
        )
        _wait_for_card_settled(page, unc4_id)
        unc4_btn = _get_button_center_in_viewport(page, unc4_id, '[data-act="preview"]')
        unc4_aux_calls: list[Any] = []
        unc4_has_warn = False
        if unc4_btn is not None:
            page.mouse.click(unc4_btn[0], unc4_btn[1])
            page.wait_for_timeout(120)
            logs_unc4 = page.evaluate("() => window.__sim.getLogs()")
            unc4_aux_calls = logs_unc4.get("auxPaneCalls", [])
            unc4_has_warn = bool(
                page.evaluate(
                    "(cid) => Boolean(document.getElementById(`frame-${cid}`).contentDocument.querySelector('.card-status-bar[data-tone=\"warning\"]'))",
                    unc4_id,
                )
            )
        checks["preview_blocks_4slash_unc"] = (len(unc4_aux_calls) == 0 and unc4_has_warn)
        if not checks["preview_blocks_4slash_unc"]:
            errors.append(
                f"4-slash UNC preview bypass detected (auxPaneCalls={unc4_aux_calls}, warnBar={unc4_has_warn})"
            )

        checks["zero_console_or_page_errors"] = (len(console_errors) == 0 and len(page_errors) == 0)
        if not checks["zero_console_or_page_errors"]:
            errors.append(f"Errors: console={console_errors}, page={page_errors}")

        return {
            "suite": "click",
            "passed": len(errors) == 0,
            "checks": checks,
            "metrics": {
                "first_click_passed": click_successes,
                "first_click_total": click_total,
                "card_clicks_tested": card_click_target,
                "studio_clicks_tested": studio_click_target,
                "double_click_rpc_count": dbl_calls,
                "preview_uri_encoded": uri_sent,
            },
            "errors": errors,
        }
    finally:
        context.close()


# ---------------------------------------------------------------------------
# Suite 3: Zero-Overlap Geometry & Visual Proof (`--suite geometry`)
# ---------------------------------------------------------------------------


def _save_slot_screenshot(page: Any, card_id: str, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    locator = page.locator(f"#slot-{card_id}")
    locator.screenshot(path=str(out_path))


def run_suite_geometry(
    browser: Any,
    base_url: str,
    *,
    screenshots_dir: Path | None,
    has_app_html: bool,
) -> dict[str, Any]:
    errors: list[str] = []
    checks: dict[str, bool] = {}
    saved_screenshots: list[str] = []
    cat = _fixture_catalog()

    context = browser.new_context(viewport={"width": 1024, "height": 900})
    page = context.new_page()
    console_errors, page_errors = _attach_error_collectors(page)
    total_cases = 0
    overlap_violations: list[dict[str, Any]] = []
    overflow_violations: list[dict[str, Any]] = []
    fixed_violations: list[dict[str, Any]] = []
    bar_position_violations: list[dict[str, Any]] = []
    morph_jitter_violations: list[dict[str, Any]] = []
    skeleton_violations: list[dict[str, Any]] = []

    def _audit(tag: str, cid: str) -> dict[str, Any]:
        nonlocal total_cases
        total_cases += 1
        page.wait_for_timeout(15)
        page.evaluate("(id) => window.__sim.waitForFiniteAnimations(id)", cid)
        geo = page.evaluate("(id) => window.__sim.inspectGeometry(id)", cid)
        if geo.get("overlaps"):
            overlap_violations.append({"case": tag, "overlaps": geo["overlaps"]})
        if int(geo.get("overflowPx", 0)) > 1:
            overflow_violations.append(
                {"case": tag, "overflowPx": geo["overflowPx"], "scrollWidth": geo["scrollWidth"], "clientWidth": geo["clientWidth"]}
            )
        if geo.get("fixedElements"):
            fixed_violations.append({"case": tag, "fixedElements": geo["fixedElements"]})
        for bp in geo.get("barPositions", []):
            if bp.get("position") in ("fixed", "absolute", "sticky"):
                bar_position_violations.append({"case": tag, "bar": bp})
        if geo.get("surface") in ("embed", "inline", "deck"):
            if geo.get("skeletonDisplay") != "none" or int(geo.get("skeletonHeight", 0)) > 0:
                skeleton_violations.append(
                    {
                        "case": tag,
                        "surface": geo.get("surface"),
                        "skeletonDisplay": geo.get("skeletonDisplay"),
                        "skeletonHeight": geo.get("skeletonHeight"),
                    }
                )
        return geo

    try:
        page.goto(base_url, wait_until="domcontentloaded")
        inline_items = [cat["exe"], cat["ps1"], cat["cyrillic_md"]]

        for theme in GEOMETRY_THEMES:
            for width in GEOMETRY_WIDTHS:
                tag_prefix = f"{theme}_{width}px"

                # (a) embed idle + (b) inline-confirm-bar + (c) post-launch emerald morph + success status bar
                exe_id = page.evaluate(
                    "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                    [
                        {
                            "id": f"geo-exe-{theme}-{width}",
                            "src": "/card.html",
                            "widthPx": width,
                            "theme": theme,
                            "toolCallDelayMs": 5,
                            "resultPayload": _make_present_payload([cat["exe"]], layout="embed", safe_script_confirm=True),
                        },
                        {"keepExisting": False},
                    ],
                )
                _wait_for_card_settled(page, exe_id)
                geo_idle = _audit(f"{tag_prefix}:embed_idle", exe_id)
                before_btns = {b["act"]: b["left"] for b in geo_idle.get("actionButtons", [])}
                if screenshots_dir and width == 480:
                    shot = screenshots_dir / f"card_embed_{theme}_480.png"
                    _save_slot_screenshot(page, exe_id, shot)
                    saved_screenshots.append(str(shot))

                # Open .inline-confirm-bar
                p_pos = _get_button_center_in_viewport(page, exe_id, '[data-act="primary"]')
                if p_pos:
                    page.mouse.click(p_pos[0], p_pos[1])
                geo_confirm = _audit(f"{tag_prefix}:embed_confirm", exe_id)
                if geo_confirm.get("confirmBarCount", 0) < 1:
                    errors.append(f"{tag_prefix}: .inline-confirm-bar did not open")
                if screenshots_dir and theme == "dark" and width == 360:
                    shot = screenshots_dir / "card_confirm_dark_360.png"
                    _save_slot_screenshot(page, exe_id, shot)
                    saved_screenshots.append(str(shot))

                # Confirm launch -> emerald button morph + in-flow success .card-status-bar
                c_pos = _get_button_center_in_viewport(page, exe_id, ".inline-confirm-bar .btn-danger-solid")
                if c_pos:
                    page.mouse.click(c_pos[0], c_pos[1])
                geo_launch = _audit(f"{tag_prefix}:embed_launch_status", exe_id)
                if geo_launch.get("statusBarCount", 0) < 1:
                    errors.append(f"{tag_prefix}: post-launch .card-status-bar[data-tone=success] missing")
                # Check fixed-geometry morph (adjacent icon buttons do not jump horizontally > 1.5px)
                for b in geo_launch.get("actionButtons", []):
                    act = b["act"]
                    if act != "primary" and act in before_btns:
                        delta = abs(float(b["left"]) - float(before_btns[act]))
                        if delta > 1.5:
                            morph_jitter_violations.append({"case": tag_prefix, "act": act, "shiftPx": round(delta, 2)})
                if screenshots_dir and theme == "dark" and width == 480:
                    shot = screenshots_dir / "card_launch_status_dark_480.png"
                    _save_slot_screenshot(page, exe_id, shot)
                    saved_screenshots.append(str(shot))

                # (d) warning status bar (preview -32601)
                warn_id = page.evaluate(
                    "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                    [
                        {
                            "id": f"geo-warn-{theme}-{width}",
                            "src": "/card.html",
                            "widthPx": width,
                            "theme": theme,
                            "auxPaneMode": "-32601",
                            "toolCallDelayMs": 5,
                            "resultPayload": _make_present_payload([cat["cyrillic_md"]], layout="embed"),
                        },
                        {"keepExisting": False},
                    ],
                )
                _wait_for_card_settled(page, warn_id)
                pv_pos = _get_button_center_in_viewport(page, warn_id, '[data-act="preview"]')
                if pv_pos:
                    page.mouse.click(pv_pos[0], pv_pos[1])
                geo_warn = _audit(f"{tag_prefix}:embed_warning_status", warn_id)
                if geo_warn.get("statusBarCount", 0) < 1:
                    errors.append(f"{tag_prefix}: warning .card-status-bar missing after -32601 preview")
                if screenshots_dir and theme == "light" and width == 360:
                    shot = screenshots_dir / "card_warning_light_360.png"
                    _save_slot_screenshot(page, warn_id, shot)
                    saved_screenshots.append(str(shot))

                # (e) missing file badge (`exists: false`)
                miss_id = page.evaluate(
                    "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                    [
                        {
                            "id": f"geo-miss-{theme}-{width}",
                            "src": "/card.html",
                            "widthPx": width,
                            "theme": theme,
                            "resultPayload": _make_present_payload([cat["missing"]], layout="embed"),
                        },
                        {"keepExisting": False},
                    ],
                )
                _wait_for_card_settled(page, miss_id)
                geo_miss = _audit(f"{tag_prefix}:embed_missing", miss_id)
                if geo_miss.get("missingTagCount", 0) < 1:
                    errors.append(f"{tag_prefix}: .missing-tag badge missing for exists=false item")
                if screenshots_dir and theme == "dark" and width == 480:
                    shot = screenshots_dir / "card_missing_dark_480.png"
                    _save_slot_screenshot(page, miss_id, shot)
                    saved_screenshots.append(str(shot))

                # (f) inline multi-file card with confirm bar + warning status bar
                inl_id = page.evaluate(
                    "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                    [
                        {
                            "id": f"geo-inl-{theme}-{width}",
                            "src": "/card.html",
                            "widthPx": width,
                            "theme": theme,
                            "auxPaneMode": "-32601",
                            "toolCallDelayMs": 5,
                            "resultPayload": _make_present_payload(
                                inline_items, layout="inline", title="Материалы спринта", safe_script_confirm=True
                            ),
                        },
                        {"keepExisting": False},
                    ],
                )
                _wait_for_card_settled(page, inl_id)
                inl_exec = _get_button_center_in_viewport(page, inl_id, '[data-act="primary"]')
                if inl_exec:
                    page.mouse.click(inl_exec[0], inl_exec[1])
                inl_prev = _get_button_center_in_viewport(page, inl_id, '[data-act="preview"]')
                if inl_prev:
                    page.mouse.click(inl_prev[0], inl_prev[1])
                _audit(f"{tag_prefix}:inline_confirm_and_status", inl_id)
                if screenshots_dir and theme == "dark" and width == 640:
                    shot = screenshots_dir / "card_inline_dark_640.png"
                    _save_slot_screenshot(page, inl_id, shot)
                    saved_screenshots.append(str(shot))

        # Also verify settled deck surface hides #cardSkeleton cleanly
        deck_id = page.evaluate(
            "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
            [
                {
                    "id": "geo-deck-480",
                    "src": "/card.html",
                    "widthPx": 480,
                    "theme": "dark",
                    "resultPayload": _make_present_payload(
                        [cat["exe"]], layout="deck", all_files=[cat["exe"], cat["ps1"], cat["docx"], cat["cyrillic_md"]]
                    ),
                },
                {"keepExisting": False},
            ],
        )
        _wait_for_card_settled(page, deck_id)
        _audit("dark_480px:deck_settled", deck_id)

        # Capture Studio visual proof screenshot if requested
        if screenshots_dir and has_app_html:
            st_id = page.evaluate(
                "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                [
                    {
                        "id": "geo-studio-640",
                        "src": "/app.html",
                        "widthPx": 640,
                        "initialHeightPx": 560,
                        "theme": "dark",
                        "resultPayload": _make_studio_payload(
                            [cat["exe"], cat["ps1"], cat["docx"], cat["cyrillic_md"], cat["missing"]],
                            active_tab="files",
                        ),
                    },
                    {"keepExisting": False},
                ],
            )
            _wait_for_card_settled(page, st_id, timeout_ms=5000)
            page.wait_for_timeout(150)
            shot = screenshots_dir / "studio_dark_640.png"
            _save_slot_screenshot(page, st_id, shot)
            saved_screenshots.append(str(shot))

        checks["zero_px_overlap_all_matrix"] = len(overlap_violations) == 0
        checks["zero_horizontal_overflow"] = len(overflow_violations) == 0
        checks["zero_fixed_toasts_in_card"] = len(fixed_violations) == 0
        checks["all_bars_in_flow_static"] = len(bar_position_violations) == 0
        checks["zero_button_morph_jitter"] = len(morph_jitter_violations) == 0
        checks["skeleton_hidden_when_settled"] = len(skeleton_violations) == 0
        checks["zero_console_or_page_errors"] = (len(console_errors) == 0 and len(page_errors) == 0)

        if not checks["zero_px_overlap_all_matrix"]:
            errors.append(f"Geometry overlaps ({len(overlap_violations)}): {overlap_violations[:5]}")
        if not checks["zero_horizontal_overflow"]:
            errors.append(f"Horizontal overflows ({len(overflow_violations)}): {overflow_violations[:5]}")
        if not checks["zero_fixed_toasts_in_card"]:
            errors.append(f"Fixed elements found in card: {fixed_violations[:5]}")
        if not checks["all_bars_in_flow_static"]:
            errors.append(f"Non-static bars found: {bar_position_violations[:5]}")
        if not checks["zero_button_morph_jitter"]:
            errors.append(f"Button morph horizontal shift: {morph_jitter_violations[:5]}")
        if not checks["skeleton_hidden_when_settled"]:
            errors.append(f"#cardSkeleton remained visible after settle ({len(skeleton_violations)}): {skeleton_violations[:3]}")
        if not checks["zero_console_or_page_errors"]:
            errors.append(f"Errors: console={console_errors}, page={page_errors}")

        return {
            "suite": "geometry",
            "passed": len(errors) == 0,
            "checks": checks,
            "metrics": {
                "widths_tested": list(GEOMETRY_WIDTHS),
                "themes_tested": list(GEOMETRY_THEMES),
                "total_matrix_checks": total_cases,
                "overlap_violations": len(overlap_violations),
                "overflow_violations": len(overflow_violations),
                "fixed_violations": len(fixed_violations),
                "morph_jitter_violations": len(morph_jitter_violations),
                "skeleton_violations": len(skeleton_violations),
                "screenshots_saved": saved_screenshots,
            },
            "errors": errors,
        }
    finally:
        context.close()


# ---------------------------------------------------------------------------
# Suite 4: 50-Card Leak Stress, Keyboard A11y & Reduced Motion (`--suite stress`)
# ---------------------------------------------------------------------------


def _sample_js_heap_bytes(context: Any, page: Any) -> int | None:
    try:
        cdp = context.new_cdp_session(page)
        try:
            try:
                cdp.send("HeapProfiler.collectGarbage")
            except Exception:
                pass
            res = cdp.send("Performance.getMetrics")
            for m in res.get("metrics", []):
                if m.get("name") == "JSHeapUsedSize":
                    return int(m.get("value", 0))
        finally:
            cdp.detach()
    except Exception:
        pass
    try:
        val = page.evaluate("() => (performance.memory ? performance.memory.usedJSHeapSize : null)")
        return int(val) if val is not None else None
    except Exception:
        return None


def run_suite_stress(browser: Any, base_url: str) -> dict[str, Any]:
    errors: list[str] = []
    checks: dict[str, bool] = {}
    cat = _fixture_catalog()
    cycle_items = [cat["exe"], cat["ps1"], cat["docx"], cat["cyrillic_md"], cat["missing"]]

    context = browser.new_context(viewport={"width": 640, "height": 760})
    page = context.new_page()
    console_errors, page_errors = _attach_error_collectors(page)
    try:
        page.goto(base_url, wait_until="domcontentloaded")

        # Warm-up 5 cards to stabilize V8 baseline heap
        for i in range(5):
            wid = page.evaluate(
                "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                [
                    {
                        "id": f"warm-{i}",
                        "src": "/card.html",
                        "widthPx": 480,
                        "theme": "dark",
                        "resultPayload": _make_present_payload([cycle_items[i % len(cycle_items)]], layout="embed"),
                    },
                    {"keepExisting": False},
                ],
            )
            _wait_for_card_settled(page, wid)
            page.evaluate("(id) => window.__sim.teardownCard(id)", wid)

        heap_before = _sample_js_heap_bytes(context, page)

        # Mount & teardown 50 cards in 10 batches of 5
        teardown_acked = 0
        total_cards = 50
        batch_size = 5
        for batch in range(total_cards // batch_size):
            batch_ids: list[str] = []
            for j in range(batch_size):
                idx = batch * batch_size + j
                item = cycle_items[idx % len(cycle_items)]
                cid = page.evaluate(
                    "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
                    [
                        {
                            "id": f"stress-{idx}",
                            "src": "/card.html",
                            "widthPx": 480,
                            "theme": "dark" if idx % 2 == 0 else "light",
                            "toolCallDelayMs": 2,
                            "toolInputArgs": {"path": item["path"], "title": item["title"]},
                            "resultPayload": _make_present_payload([item], layout="embed"),
                        },
                        {"keepExisting": j > 0},
                    ],
                )
                batch_ids.append(cid)
            for cid in batch_ids:
                _wait_for_card_settled(page, cid)
            for cid in batch_ids:
                td_res = page.evaluate("(id) => window.__sim.teardownCard(id)", cid)
                if td_res and td_res.get("acked"):
                    teardown_acked += 1

        heap_after = _sample_js_heap_bytes(context, page)
        heap_delta_mb: float | None = None
        if heap_before is not None and heap_after is not None:
            heap_delta_mb = round((heap_after - heap_before) / (1024.0 * 1024.0), 2)

        checks["teardown_50_of_50_acked"] = teardown_acked == total_cards
        checks["heap_bounded"] = heap_delta_mb is None or heap_delta_mb < 30.0
        if not checks["teardown_50_of_50_acked"]:
            errors.append(f"Only {teardown_acked}/{total_cards} cards acknowledged ui/resource-teardown")
        if not checks["heap_bounded"]:
            errors.append(f"Excessive JS heap growth across 50 mount/unmount cycles: +{heap_delta_mb} MiB")

        # --- Keyboard A11y (Tab, :focus-visible, Enter/Space, Escape closing confirm + status bar) ---
        a11y_id = page.evaluate(
            "([spec, opts]) => window.__sim.mountSingle(spec, opts)",
            [
                {
                    "id": "a11y-card",
                    "src": "/card.html",
                    "widthPx": 480,
                    "theme": "dark",
                    "auxPaneMode": "-32601",
                    "resultPayload": _make_present_payload([cat["exe"]], layout="embed", safe_script_confirm=True),
                },
                {"keepExisting": False},
            ],
        )
        _wait_for_card_settled(page, a11y_id)
        frame = page.frame_locator(f"#frame-{a11y_id}")
        # Focus inside iframe via Tab from document start so :focus-visible engages via keyboard!
        page.evaluate("() => window.__sim.focusHostTrap()")
        reached_primary = False
        focus_visible_styled = False
        for _ in range(10):
            page.keyboard.press("Tab")
            info = page.evaluate(
                """(cid) => {
                  const doc = document.getElementById(`frame-${cid}`).contentDocument;
                  const win = document.getElementById(`frame-${cid}`).contentWindow;
                  const ae = doc.activeElement;
                  if (!ae || !ae.matches || !ae.matches('[data-act="primary"]')) return null;
                  const cs = win.getComputedStyle(ae);
                  return {
                    matchesFocusVisible: ae.matches(':focus-visible'),
                    boxShadow: cs.boxShadow,
                    outlineStyle: cs.outlineStyle,
                  };
                }""",
                a11y_id,
            )
            if info:
                reached_primary = True
                focus_visible_styled = bool(
                    info.get("matchesFocusVisible")
                    and (info.get("boxShadow") not in ("", "none") or info.get("outlineStyle") not in ("", "none"))
                )
                break

        # Press Enter -> opens .inline-confirm-bar with safe default focus (Отмена, NOT Запустить!)
        confirm_opened_safe = False
        escape_closed_confirm = False
        if reached_primary:
            page.keyboard.press("Enter")
            page.wait_for_timeout(80)
            c_state = page.evaluate(
                """(cid) => {
                  const doc = document.getElementById(`frame-${cid}`).contentDocument;
                  const bar = doc.querySelector('.inline-confirm-bar');
                  const ae = doc.activeElement;
                  return {
                    hasBar: Boolean(bar),
                    activeIsDangerous: Boolean(ae && ae.classList && ae.classList.contains('btn-danger-solid')),
                    activeText: ae ? ae.textContent.trim() : '',
                  };
                }""",
                a11y_id,
            )
            confirm_opened_safe = bool(c_state.get("hasBar") and not c_state.get("activeIsDangerous"))

            # Press Escape -> closes .inline-confirm-bar cleanly
            page.keyboard.press("Escape")
            page.wait_for_timeout(80)
            after_esc = page.evaluate(
                "(cid) => document.getElementById(`frame-${cid}`).contentDocument.querySelectorAll('.inline-confirm-bar').length",
                a11y_id,
            )
            escape_closed_confirm = (after_esc == 0)

        # Space on .file-path-mono triggers copy_path
        page.evaluate("() => window.__sim.clearLogs()")
        frame.locator(".file-path-mono").focus()
        page.keyboard.press("Space")
        page.wait_for_timeout(120)
        logs_kb = page.evaluate("() => window.__sim.getLogs()")
        space_copied = any(
            c.get("name") == "app_file_action" and c.get("arguments", {}).get("action") == "copy_path"
            for c in logs_kb["toolCalls"]
        )

        checks["keyboard_tab_focus_visible"] = reached_primary and focus_visible_styled
        checks["keyboard_enter_safe_confirm"] = confirm_opened_safe
        checks["keyboard_escape_closes_confirm"] = escape_closed_confirm
        checks["keyboard_space_copies_path"] = space_copied
        if not checks["keyboard_tab_focus_visible"]:
            errors.append(f"Keyboard Tab/:focus-visible failed (reached={reached_primary}, styled={focus_visible_styled})")
        if not checks["keyboard_enter_safe_confirm"]:
            errors.append("Keyboard Enter did not open safe-focused .inline-confirm-bar")
        if not checks["keyboard_escape_closes_confirm"]:
            errors.append("Keyboard Escape did not close .inline-confirm-bar")
        if not checks["keyboard_space_copies_path"]:
            errors.append("Keyboard Space on .file-path-mono did not trigger copy_path")

        # --- prefers-reduced-motion emulation ---
        page.emulate_media(reduced_motion="reduce")
        rm_info = page.evaluate(
            """(cid) => {
              const doc = document.getElementById(`frame-${cid}`).contentDocument;
              const win = document.getElementById(`frame-${cid}`).contentWindow;
              const btn = doc.querySelector('.btn-row-primary');
              const skel = doc.getElementById('cardSkeleton');
              const btnCs = btn ? win.getComputedStyle(btn) : null;
              const afterCs = skel ? win.getComputedStyle(skel, '::after') : null;
              return {
                matchesMedia: win.matchMedia('(prefers-reduced-motion: reduce)').matches,
                transitionSec: btnCs ? parseFloat(btnCs.transitionDuration || '0') : 0,
                skelAfterDisplay: afterCs ? afterCs.display : '',
              };
            }""",
            a11y_id,
        )
        checks["prefers_reduced_motion_respected"] = bool(
            rm_info.get("matchesMedia")
            and float(rm_info.get("transitionSec", 9.0)) <= 0.001
            and rm_info.get("skelAfterDisplay") == "none"
        )
        if not checks["prefers_reduced_motion_respected"]:
            errors.append(f"prefers-reduced-motion check failed: {rm_info}")

        checks["zero_console_or_page_errors"] = (len(console_errors) == 0 and len(page_errors) == 0)
        if not checks["zero_console_or_page_errors"]:
            errors.append(f"Errors: console={console_errors}, page={page_errors}")

        return {
            "suite": "stress",
            "passed": len(errors) == 0,
            "checks": checks,
            "metrics": {
                "cards_cycled": total_cards,
                "teardown_acked": teardown_acked,
                "heap_before_bytes": heap_before,
                "heap_after_bytes": heap_after,
                "heap_delta_mib": heap_delta_mb,
                "reduced_motion": rm_info,
            },
            "errors": errors,
        }
    finally:
        context.close()


# ---------------------------------------------------------------------------
# Main CLI Entrypoint
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Antigravity SEP-1865 Host Simulator & Automated E2E QA Harness",
    )
    parser.add_argument("--all", action="store_true", help="Run all 4 suites (cls, click, geometry, stress).")
    parser.add_argument(
        "--suite",
        action="append",
        choices=list(ALL_SUITES),
        default=[],
        help="Suite to run (repeatable: cls, click, geometry, stress).",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Path to write JSON metrics report.")
    parser.add_argument(
        "--screenshots-dir",
        type=Path,
        default=None,
        help="Directory to save geometry visual proof PNG screenshots.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Optional base output directory for screenshots and JSON report when specific paths are omitted.",
    )
    parser.add_argument(
        "--cdp-url",
        type=str,
        default=None,
        help="Optional CDP URL (e.g., http://127.0.0.1:9333 for Obscura Browser; port 9222 is forbidden).",
    )
    parser.add_argument("--card-html", type=Path, default=DEFAULT_CARD_HTML, help="Path to built harness_card.html.")
    parser.add_argument("--app-html", type=Path, default=DEFAULT_APP_HTML, help="Path to built harness_app.html.")
    parser.add_argument(
        "--allow-fallback-app",
        action="store_true",
        help="Allow falling back to harness_app.html when harness_card.html is not yet built.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    args = _parse_args(argv)

    if args.cdp_url:
        parsed_cdp = urlparse(args.cdp_url)
        if parsed_cdp.port == 9222 or ":9222" in args.cdp_url:
            sys.stderr.write("ERROR: Refusing to connect to forbidden CDP port 9222. Use Obscura :9333 or local Chromium.\n")
            return 2

    suites: list[str] = list(ALL_SUITES) if args.all else (args.suite or list(ALL_SUITES))
    # Deduplicate while preserving order
    seen: set[str] = set()
    ordered_suites = [s for s in suites if not (s in seen or seen.add(s))]

    screenshots_dir: Path | None = args.screenshots_dir
    json_out: Path | None = args.json_out
    if args.out_dir is not None:
        if screenshots_dir is None:
            screenshots_dir = args.out_dir / "screenshots"
        if json_out is None:
            json_out = args.out_dir / "e2e_report.json"

    card_path: Path = args.card_html
    app_path: Path = args.app_html
    is_fallback_app = False
    if not card_path.is_file():
        if args.allow_fallback_app and app_path.is_file():
            card_path = app_path
            is_fallback_app = True
        else:
            sys.stderr.write(
                f"ERROR: Card bundle not found at {card_path}. Build it via `cd ui && node build.mjs` "
                "(or pass --allow-fallback-app for baseline dry-runs).\n"
            )
            return 2

    card_bytes = card_path.read_bytes()
    has_app_html = app_path.is_file()
    app_bytes = app_path.read_bytes() if has_app_html else card_bytes

    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError as exc:
        sys.stderr.write(f"ERROR: Playwright is required to run e2e_host_sim.py: {exc}\n")
        return 2

    t0 = time.monotonic()
    server = _SimHttpServer(card_bytes, app_bytes)
    results: list[dict[str, Any]] = []
    try:
        with sync_playwright() as pw:
            owns_browser = not bool(args.cdp_url)
            if args.cdp_url:
                browser = pw.chromium.connect_over_cdp(args.cdp_url)
            else:
                browser = pw.chromium.launch(
                    headless=True,
                    args=["--enable-precise-memory-info"],
                )
            try:
                for suite_name in ordered_suites:
                    if suite_name == "cls":
                        res = run_suite_cls(browser, server.base_url, card_path, is_fallback_app=is_fallback_app)
                    elif suite_name == "click":
                        res = run_suite_click(browser, server.base_url, has_app_html=has_app_html)
                    elif suite_name == "geometry":
                        res = run_suite_geometry(
                            browser,
                            server.base_url,
                            screenshots_dir=screenshots_dir,
                            has_app_html=has_app_html,
                        )
                    elif suite_name == "stress":
                        res = run_suite_stress(browser, server.base_url)
                    else:
                        continue
                    results.append(res)
            finally:
                if owns_browser:
                    browser.close()
    finally:
        server.stop()

    elapsed_s = round(time.monotonic() - t0, 2)
    all_passed = all(r["passed"] for r in results)
    report = {
        "passed": all_passed,
        "elapsed_seconds": elapsed_s,
        "suites_run": ordered_suites,
        "card_html": str(card_path.name),
        "cdp_url": args.cdp_url,
        "results": results,
    }

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        print(f"[{status}] suite={r['suite']} checks={sum(r['checks'].values())}/{len(r['checks'])}")
        for err in r["errors"]:
            print(f"  - {err}")
    print(f"E2E SUMMARY: {'ALL PASS' if all_passed else 'FAILED'} in {elapsed_s}s")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
