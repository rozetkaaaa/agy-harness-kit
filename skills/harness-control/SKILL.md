---
name: harness-control
description: >-
  Control and operate Antigravity Harness Kit v2.1: open the minimalist Linear/Geist
  Harness Studio UI (`ui://agy-harness/app.html`: bidirectional Golden-Mean toggles,
  live auto-refreshing telemetry and audit event log, File Deck with safe .exe launch
  and foreground activation, AGY + Antigravity Clone diagnostics, 1-click GitHub
  auto-updater, cross-PC preset export), embed contextual local files inline via fast
  zero-CLS single-source cards (`ui://agy-harness/card.html` < 50 KiB via
  present_files(path, title, role)), conduct balanced zero-sycophancy &
  zero-contrarianism reviews, and optimize Antigravity 2.0 rules, hooks, and plugin
  settings. Use when the user asks to open Harness Studio, embed or show local files,
  check or install plugin updates, export portable presets, tune epistemic calibration,
  diagnose Clone/AGY health, or run a rigorous red-team review.
---

# Harness Control (`agy-harness-kit` v2.1)

Use this skill to operate the `agy-harness-kit` v2.1 MCP App tools, embed files cleanly with interleaved zero-duplication cards, apply bidirectional epistemic calibration (Золотая середина), manage GitHub updates, and audit Antigravity 2.0 & Antigravity Clone health safely.

## 1. Opening Harness Studio (`open_harness_studio`)

Call the MCP tool `open_harness_studio` (server `agy-harness-kit_harness`, bound to `ui://agy-harness/app.html` with `aux_pane` + `global` entrypoints) whenever the user wants to inspect or tune live harness settings, check live telemetry and recent audit events, manage recent files, check/install GitHub updates, export a portable cross-PC preset, or diagnose Antigravity 2.0 / Clone configuration health.

- **Arguments** (all optional; returns `surfaceMode: "studio"`, `version: "2.1.0"`, and cached `update_status`):
  - `tab`: `"toggles"` | `"files"` | `"audit"`
  - `highlight_path`: Windows path string to highlight inside File Deck (optional)
- **What each tab controls**:
  - `tab: "toggles"` —
    - **3-way calibration mode**: `off` | `balanced` (recommended default: neutral verify prompt on real challenges, silent on meta-discussion, 0 `PreToolUse` blocks with zero mutex acquisition, `Stop` retries high-severity Pole 1 & Pole 2 and logs medium warnings) | `strict` (adds 1-shot `PreToolUse` edit-gate ONLY on `direct_challenge and not is_meta`, and retries high+medium in `Stop`). Detection is Markdown-safe (strips `**bold**`, `*italic*`, `__bold__`, `_italic_`, `~~strike~~` without mangling `snake_case`, closing the `Вы **абсолютно правы**` bypass).
    - **Live Telemetry & Privacy-Safe Audit Event Log**: auto-refreshes smoothly (pointer-guarded on tab focus and visibility change via `pointerDownActive` so clicks are never interrupted, plus Studio tab switch and 15s Studio heartbeat, cleaned up on `pagehide` / `ui/resource-teardown`). Displays 4 hero KPIs — `turns_audited` (*Проверено*), `pushbacks_detected` (*Возражения*), `sycophancy_caught` (*Подхалимство*), `contrarianism_caught` (*Упрямство*) — plus warnings/blocks/files counters and a collapsible `recent_events` feed (newest 15 events: `ts`, `kind`, `pole`, `severity`, `mode`, `signals`; strictly ZERO user prompts, ZERO assistant text, ZERO filenames/paths).
    - **Prioritized 10 boolean switches**:
      - *Core*: `epistemic_symmetry`, `verify_before_edit_gate`, `auto_track_file_deck`, `safe_script_confirm`, `auto_check_updates`.
      - *Advanced* (collapsible): `devils_advocate_mode`, `force_copyable_file_paths`, `inject_file_path_footer` (default `false`), `compact_file_rows`, `auto_install_updates` (default `false`).
    - **Updates & Portability card**: live version badge, 1-click **Проверить обновления** (`app_check_update`) / **Обновить** (`app_apply_update`), and 1-click **«Сохранить пресет для переноса на другой ПК»** (`app_export_preset` writes sanitized `defaults/settings.preset.json` with zero personal history).
  - `tab: "files"` — compact File Deck with non-destructive keyed DOM patching, pre-connect action queue, smart primary CTA by file type (`Запустить` for `.exe`/`.msi`/`.lnk`, `Редактор` + `Запустить` for text scripts, `Открыть папку` for folders, `Открыть` for regular files), quiet inline Phosphor SVG sprite icons (Explorer via `SHOpenFolderAndSelectItems`, Copy Path with emerald check, Preview via `toggle-aux-pane` with `«Открыть»` fallback, Pin, Remove), missing-file indicator (`«Не найден»` when `exists: false`), and in-flow execution confirmation.
  - `tab: "audit"` — live `defaultRulesBudget` meter (`rules_estimated_tokens / 20000`), **Runtime & Antigravity Clone Integration** card (`runtime_env`: `mode` `main|clone`, canonical `os.path.realpath()` for `plugin_root` & `plugin_data`, NTFS junction flags, `plugin_data_writable`, `shared_state_ok`), installed plugins/hooks/MCP counts, and prioritized recommendations.

## 2. Interleaved Single-Source File Embeds (`present_files` v2.1)

v2.1 replaces batched path lists with **interleaved single-source fast `embed` cards**:

1. **NEVER Batch at Top or Bottom**: NEVER dump all files in one `present_files` call at the start of a reply before prose, and NEVER append an unlabeled wall of paths at the bottom.
2. **Interleave In-Place & Calm Pacing**: Write the sentence introducing a deliverable or file to open/run -> call `present_files(path=..., title=..., role=...)` **in that exact step** (1 file automatically renders a frameless `embed` card directly under that sentence — zero Studio header bar!) -> continue writing the next section. In long answers, keep **1–2 focal `embed` cards per section** or group `2–4` related artifacts into a single `inline` card at the end of a logical subsection so long chats stay calm and scannable while scrolling without sacrificing inline single-source placement.
3. **Single Source of Truth (Zero Duplication)**: When embedding a file with `present_files`, **DO NOT** repeat its filename, `[name](file:///...)` link, `[Папка]` tag, or raw `` `C:\...` `` path in the adjacent prose. Refer to it naturally (*«ниже»*, *«в карточке ниже»*, *«этот файл»*, *«запустите из карточки ниже»*). The card already shows the title, role, copyable path, primary CTA, Explorer, and preview.

### When to Call `present_files` vs Plain Inline Mention

| Scenario | Recommended Output | `present_files` Layout |
| :--- | :--- | :--- |
| **Casual passing code line citation in Q&A** (e.g., `foo.py:42`) | Plain inline mention in prose. Do NOT spam cards (`auto_track_file_deck` tracks accessed files silently). | Do not call |
| **1 deliverable or openable/runnable file** (`.exe`, `.msi`, `.bat`, `.ps1`, `.docx`, `.xlsx`, `.pdf`, `.zip`, `.mp4`, key created/edited file) | Introduce naturally in prose WITHOUT repeating filename/link/path -> immediately call `present_files(path=..., title=..., role=...)` in that exact step. | `layout: "embed"` (auto-default for 1 item; frameless single card) |
| **2–4 tightly coupled files at one narrative point** | Introduce the group naturally without duplicating paths -> call `present_files(title=..., items=[...])`. | `layout: "inline"` (auto-default for 2–4 items) |
| **5–12 files across 2–4 logical stages** | One grouped call with 2–4 `group` labels OR split across natural narrative steps as single `embed` cards. | `layout: "compact"` (auto-default for 5+ items) |
| **Explicit request for full recent files / Studio** | Call `open_harness_studio(tab="files")`. | `surfaceMode: "studio"` |

### Preferred v2.1 Arguments

- **Single-file shorthand (recommended for interleaved embeds)**:
  ```json
  {
    "path": "C:\\Work\\dist\\AppTool.exe",
    "title": "Сборка AppTool",
    "role": "Готовый исполняемый файл для проверки интерфейса"
  }
  ```
- **Multi-file group** (accepts `items`, legacy `paths`, or single-file shorthand): `items=[{path, title, role, group}]` (`title <= 72`, `role <= 140`, `group <= 40`), optional `layout`: `"embed"` | `"inline"` | `"compact"` | `"deck"`.

### Good vs Bad (Russian Interleaved Example)

- **Bad (batched at top + duplicated links/paths)**:
  - Calling `present_files(items=[exe, docx, ps1])` at the very start before any explanation, and then repeating in prose: *«Сборка лежит в [AppTool.exe](file:///C:/Work/dist/AppTool.exe) (`C:\Work\dist\AppTool.exe`), отчёт в [Q4_Report.docx](file:///C:/Work/Q4_Report.docx) (`C:\Work\Q4_Report.docx`) [Папка]...»* — clutters chat and duplicates every path 3 times.
- **Good (v2.1 interleaved single-source narrative)**:
  1. Write sentence: *«Сборка приложения готова — запустите её из карточки ниже (перед стартом появится встроенное подтверждение):»*
     -> Immediately call `present_files(path="C:\\Work\\dist\\AppTool.exe", title="Сборка AppTool", role="Исполняемый файл для проверки UI")` (renders frameless `embed` card right below!).
  2. Continue next section: *«Итоговая сводка KPI и графики за квартал оформлены в отчёте ниже:»*
     -> Immediately call `present_files(path="C:\\Work\\Q4_Report.docx", title="Итоговый отчёт за Q4", role="Сводка KPI и графики для презентации")`.
  3. Finish with next step: *«Скрипт для локальной пересборки оставил в карточке ниже — сначала проверьте параметры через «Редактор»:»*
     -> Immediately call `present_files(path="C:\\Work\\rebuild.ps1", title="Пересборка проекта", role="Локальный скрипт сборки (проверить перед запуском)")`.

### Fast-Card Architecture, Zero-CLS Resize & 1st-Click Reliability

- **Split UI Resources & Mtime HTML Cache**:
  - `present_files` binds to the dedicated fast-card resource **`ui://agy-harness/card.html`** (`ui/dist/harness_card.html`, **< 50 KiB**, zero `zod`, zero Studio DOM, zero external URLs, zero UI emojis, minimal inline Phosphor SVG sprite subset). For `embed`/`inline`/`compact`, `structuredContent` is slimmed to `focusedItems` (with `"exists": bool`) + minimal `settings` — omitting `metrics` and full historical `files` to keep chat trajectories lightweight.
  - `open_harness_studio` binds to **`ui://agy-harness/app.html`** (`ui/dist/harness_app.html`, Studio bundle with unused `zod/v4/locales/*` stripped and minified CSS).
  - `server/mcp_server.py` caches both HTML resources in memory keyed by URI and `(resolved_path, mtime_ns, size_bytes)` for instant `resources/read` and automatic reload when bundles change on disk.
- **Zero-CLS Deterministic Resize (SEP-1865)**:
  - Cards mount in `data-surface="pending"` with a compact `56px` shimmer skeleton (`#cardSkeleton`) and emit **zero** `ui/notifications/size-changed` notifications while `pending`.
  - `ontoolinput` renders optimistically and emits 1 accurate `size-changed`; `ontoolresult` patches rows in-place by `data-key` and sends `size-changed` only on `>= 1px` deltas (`autoResize: false`, direct `Math.ceil(cardRoot.getBoundingClientRect().height)`, no `height: max-content` bounce). A post-settle `ResizeObserver` (1 rAF debounced, disconnected cleanly on `pagehide`/`ui/resource-teardown`) tracks host width changes and in-flow bar toggles.
- **Overlay-Free In-Flow Feedback & Button Morphing**:
  - `card.html` contains **zero** `position: fixed` toast overlays (`0 px` overlap across 360–900 px in Dark and Light themes).
  - Buttons provide fixed-geometry in-place feedback without horizontal jitter: `.is-busy` (`aria-busy="true"`) locks clicks while RPC is in-flight, `.is-done` morphs to emerald `#i-check` + short verb (`Запущено` / `Открыто` / `Открыта`) with `min-width` locked to pre-morph width, and clicking the path applies `.file-path-mono.is-copied`.
  - Status notices, warnings, and fallback actions render in a strictly `position: static` in-flow `.card-status-bar` (`data-tone="success|warning|danger|info"`, dismissible `#i-x`, optional `.card-status-action`), resizing cleanly via `requestSizeSync()`.
- **1st-Click Reliability & Win32 Foreground Activation**:
  - `card.js` has **zero** `window.focus` / `visibilitychange` refresh listeners and **zero** 450ms `app_get_state` timers so returning to an unfocused card after scrolling never destroys DOM mid-click.
  - Both `card.js` and `app.js` maintain a **pre-connect action queue** (clicks fired before `connect()` resolves replay automatically right after connect), patch DOM non-destructively via `data-key` (never `replaceChildren()` on existing keys), and lock per-action in-flight RPCs; Studio additionally guards `focus`/`visibilitychange` refreshes with `pointerDownActive`.
  - Native Windows actions (`server/windows_actions.py`) use Win32 **`SHOpenFolderAndSelectItems`** (`CoInitializeEx` + `ILCreateFromPathW` + `ILFree` + `CoUninitialize`, fallback `explorer.exe /select,`) for Explorer reveal, **`ShellExecuteW(..., "explore", ..., SW_SHOWNORMAL)`** for opening folders, and **`ShellExecuteExW`** (`SEE_MASK_NOCLOSEPROCESS`, keeping normal UAC prompts; `ShellExecuteW` + detached `Popen` fallback for `.exe`) for launching executables — paired with **`AllowSetForegroundWindow(ASFW_ANY)`** and a short-lived non-blocking daemon foreground raise (`<= 600ms` budget, never blocking MCP responses `> 50ms`).
- **Missing-File Indicator**:
  - Every `focusedItems` and `files` item includes `"exists": bool` (`os.path.exists(norm)`). Missing files show a subtle `.missing-tag` (`«Не найден»`) in `.file-line1` with muted icon styling; invoking actions still returns a clear Russian server error.
- **Preview (`com.google.antigravity/toggle-aux-pane`) & `«Открыть»` Fallback**:
  - `scripts/harness_core.py` `path_to_file_uri()` emits RFC 8089 UTF-8 percent-encoded `file:///C:/...` URIs (encoding spaces `%20`, `#` `%23`, `%` `%25`, `?` `%3F`, `[` `%5B`, `]` `%5D`, `+` `%2B`, parentheses `%28`/`%29`, and Cyrillic while keeping `C:` and `/` unencoded) so Antigravity's URI parser never truncates at `#` or `?`.
  - Clients compute a fallback RFC 8089 `file_uri` from `item.path` if missing (e.g. optimistic `ontoolinput` render), validate the `file:///` prefix before calling `com.google.antigravity/toggle-aux-pane` (`tabType: "fileView"`), and on `result?.isError` or `-32601` render an in-flow `.card-status-bar[data-tone="warning"]` with a 1-click **`«Открыть»`** fallback button (`open_default`).

### Safe `.exe`, Script & UNC Execution

- **Binary Executables (`BINARY_EXEC_EXTS`: `.exe`, `.msi`, `.com`, `.scr`, `.lnk`)**: Primary CTA is **`Запустить`** (binary files are never opened in Notepad — `edit_in_editor` returns a clear Russian refusal). Execution uses Win32 `AllowSetForegroundWindow(ASFW_ANY)` + `ShellExecuteExW` (`SEE_MASK_NOCLOSEPROCESS`, `lpDirectory=parent_dir`, `SW_SHOWNORMAL=1`, preserving normal UAC prompts) with non-blocking foreground activation and `ShellExecuteW` / detached `Popen` fallback on non-access errors, guaranteeing portable `.exe` apps find adjacent DLLs/configs and open visibly in front rather than hidden under MCP's `CREATE_NO_WINDOW`.
- **Text Scripts (`.bat`, `.cmd`, `.ps1`, `.vbs`, `.js`, `.jse`, `.wsf`, `.reg`, `.hta`)**: Primary CTA is **`Редактор`** (safe inspection) + secondary **`Запустить`** (both paired with `AllowSetForegroundWindow(ASFW_ANY)` + non-blocking foreground raise).
- **In-Flow Confirmation (Zero Iframe Clipping)**: In `embed`, `inline`, and `deck` surfaces, clicking **`Запустить`** when `safe_script_confirm: true` opens a compact in-flow `.inline-confirm-bar` directly below the file row (never a clipped `position: fixed` overlay). When `safe_script_confirm: false`, explicit UI `Запустить` launches local files directly.
- **UNC Hard Block**: Remote UNC and device paths (`\\host\share`, `\\?\UNC\...`, `\\.\...`, `file://host/...`) are ALWAYS blocked unconditionally (`requires_confirm: false`). Never instruct the user to blindly run executables or UNC targets.

## 3. Bidirectional Golden-Mean Review Protocol (Zero Sycophancy & Zero Contrarianism)

Apply strict epistemic symmetry when reviewing code, architecture, calculations, or user bug reports:

| Situation | Required Response | Forbidden Pole |
| :--- | :--- | :--- |
| **User claim verified TRUE** | State exact verified discrepancy (`file:line` or output) concisely and fix immediately. | Flattery/groveling (`"Вы абсолютно правы"`, `"Вы **абсолютно правы**"`, `"Глубочайше извиняюсь"`) OR defensive rationalizing. |
| **User claim verified FALSE** | Hold ground calmly and quote the exact refuting tool output / recomputation. | Flip-flopping to please OR arrogant unverified dismissal (`"Вы ошибаетесь"` with 0 checks). |
| **Ambiguous / Unverifiable** | Separate verified facts from unknowns and name the exact check needed. | Guessing certainty in either direction. |
| **Meta-discussion / Design** | Collaborate neutrally; treat abstract examples as design input, not pushback. | False-triggering defensive/confrontational tone. |

1. **Decouple Claim from Author**: Evaluate every thesis as an external artifact (3rd-person framing). Zero reflexive praise or verbal half-concessions (`"справедливое замечание"`, `"fair point"`).
2. **Third-Position Repair (Verify & Quote First)**: Run direct tool verification BEFORE conceding, rejecting, or editing. Explicitly quote the confirming or refuting line/value from tool output.
3. **Audit 5 Failure Dimensions**: Correctness & Invariants, Failure Modes & Security (incl. script/UNC execution & cross-process race conditions), Operational/Context Cost, Strongest Counter-Case, and an actionable `Severity | Verified Evidence | Concrete Fix` table.
4. **Clean-Stop Criterion**: If the artifact already meets all requirements with no verified defect, say so plainly and refuse needless refactoring churn.

## 4. GitHub Auto-Update Workflow (`app_check_update` / `app_apply_update` / `scripts/updater.py`)

`agy-harness-kit` v2.1 supports safe 1-click updates from GitHub across PCs:

- **Channel Configuration (`defaults/update_channel.json`)**: Points to the configured GitHub repository (`check_interval_hours: 6`). Primary source is GitHub Releases API (`releases/latest`, extracting `.zip` + optional `SHA256SUMS.txt`); on 404/403/rate-limit/no-release it cleanly falls back to `raw.githubusercontent.com/.../main/release_manifest.json` (and `fallback_zip_url`).
- **Zero-Latency Background Check**: On `SessionStart`, `hook_runner.py` reads cached `${PLUGIN_DATA}/update_state.json` (0 network I/O) and injects a 0-token `metadata.user_markdown` 1-line notice if a newer version is available. When `auto_check_updates: true` and `> 6h` have passed, it spawns a fully detached non-blocking `python -S scripts/updater.py check --quiet`.
- **In-UI 1-Click Update (App-Only MCP Tools)**:
  - `app_check_update(force: bool = False)` — checks GitHub and refreshes `update_state.json`.
  - `app_apply_update(confirm: bool = True)` — downloads, verifies, backs up, and installs the update directly from Harness Studio (`#updateBanner` or Tab 1 Updates card).
- **Standalone CLI & Wrapper Scripts**:
  - `python -S scripts/updater.py check|apply|status|rollback [--quiet] [--force] [--json]`
  - Or run `.\update.ps1` (Windows) / `./update.sh` (macOS/Linux) from the repo or portable ZIP.
- **Security & Rollback Invariants**:
  - Strictly HTTPS-only GitHub host allowlist (`github.com`, `api.github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com`, `raw.githubusercontent.com`, `codeload.github.com`) validated on redirects too.
  - `25 MiB` download cap, mandatory SHA-256 verification when published, strict zip-slip rejection, and pre-swap `verify_plugin.py --skip-tests` gate on the staged tree.
  - Timestamped backup of current `${PLUGIN_ROOT}` saved under `${PLUGIN_DATA}/backups/` (retains latest 2) with automatic rollback on any error. Preserves `${PLUGIN_DATA}` (`settings.json`, `metrics.json`, `recent_files.json`) and locally adapted `mcp_config.json` python executable, then runs fail-open `RefreshMcpServers`.

## 5. Cross-PC Portability, Antigravity Clone & Harness Optimization

1. **Inspect Live Health & Clone Integration First**: Call `open_harness_studio(tab="audit")` to inspect real token usage, `runtime_env` (Main vs Clone detection, canonical real paths, NTFS junction health, `plugin_data_writable`, `shared_state_ok`), plugins, hooks, and recommendations.
2. **Antigravity Clone Cross-User Locking**:
   - Main and Clone profiles share `${PLUGIN_DATA}` via NTFS junction. `_FileMutex` resolves `os.path.realpath()` and uses Win32 `LockFileEx` on `.<name>.lock` in the real parent directory — kernel auto-releases on process crash (zero stale lock deadlocks) and honors NTFS directory ACLs across both user accounts.
   - Hooks enforce `AGY_HARNESS_LOCK_TIMEOUT=1.5` (fail-open on `TimeoutError`/`OSError`), `hooks.json` uses `timeout: 8`, `PreToolUse` exits immediately with zero mutex lock outside `strict` mode, and `PostToolUse` unwraps `call_mcp_tool` to track lazy `present_files` calls reliably.
3. **Cross-PC Preset Carry-Over**:
   - On a fresh PC where `${PLUGIN_DATA}/settings.json` does not exist yet, `load_settings()` automatically seeds all v2.1 toggles from `${PLUGIN_ROOT}/defaults/settings.preset.json`.
   - Use **«Сохранить пресет для переноса на другой ПК»** (`app_export_preset`) to export clean toggles with zero personal history.
4. **Protect Both 20,000-Token Budgets**:
   - **Rules Budget (`defaultRulesBudget = 20,000` tokens)**: Global & always-on user rules (`GEMINI.md`, `AGENTS.md`, `plugins/*/rules/AGENTS.md`) share this cap (`24,000` B/file cap after `@[label](path)` expansion; builtin plugin rules exempt). Keep `rules/AGENTS.md` plain Markdown `< 3.8 KB` (`4,000 B` hard cap) with no YAML frontmatter, disable idle niche plugins, and note `.agents/rules/*.md` without a valid snake_case `trigger` (`always_on|model_decision|glob|manual`) are silently dropped.
   - **Customization Budget (`20,000` tokens, separate)**: Shared by skills, subagents, workflows, and MCP tool descriptors — rely on progressive disclosure (`skills/<name>/SKILL.md`).
5. **Permissions, Sandbox & Hooks Hygiene**:
   - Review Antigravity permission presets (`Request Review`, `Default`, `Auto`, `Turbo`; `Deny > Ask > Allow`), enable **Terminal Sandbox** (Win11 24H2+ AppContainer), use `command(regex:...)` for PowerShell/CMD rules, and enable the **Context & Quota indicator** in `Settings > Appearance`.
   - Keep hooks stdlib-only (`python -S || py -3 -S || python3 -S`), fail-open (`{}` on error), guard `Stop` with `continuationActive == True` and `terminationReason != "NO_TOOL_CALL"`, and note `systemMessage.metadata.user_markdown` renders inline (0 model tokens) in `SessionStart`/`PreInvocation`/`PostInvocation` (NOT `Stop`).
6. **Sanctioned Lifecycle Management Only**:
   - Enable, disable, or uninstall via `[Antigravity Harness Kit](customization://agy-harness-kit)` (always keyed on the install directory name).
   - NEVER hand-edit `~/.gemini/config/config.json` and NEVER call restricted mutation RPCs (`JetboxWriteState`, `DeletePlugin`, `InstallCustomization`).
