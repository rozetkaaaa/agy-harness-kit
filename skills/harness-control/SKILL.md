---
name: harness-control
description: >-
  Control and operate Antigravity Harness Kit v2.1: open the minimalist Linear/Geist
  Harness Studio UI (bidirectional Golden-Mean toggles, live auto-refreshing telemetry
  and audit event log, File Deck with safe .exe launch, AGY + Antigravity Clone
  diagnostics, 1-click GitHub auto-updater, cross-PC preset export), embed contextual
  local files inline via interleaved single-source present_files(path, title, role),
  conduct balanced zero-sycophancy & zero-contrarianism reviews, and optimize
  Antigravity 2.0 rules, hooks, and plugin settings. Use when the user asks to open
  Harness Studio, embed or show local files, check or install plugin updates, export
  portable presets, tune epistemic calibration, diagnose Clone/AGY health, or run a
  rigorous red-team review.
---

# Harness Control (`agy-harness-kit` v2.1)

Use this skill to operate the `agy-harness-kit` v2.1 MCP App tools, embed files cleanly with interleaved zero-duplication cards, apply bidirectional epistemic calibration (Золотая середина), manage GitHub updates, and audit Antigravity 2.0 & Antigravity Clone health safely.

## 1. Opening Harness Studio (`open_harness_studio`)

Call the MCP tool `open_harness_studio` (server `agy-harness-kit_harness`) whenever the user wants to inspect or tune live harness settings, check live telemetry and recent audit events, manage recent files, check/install GitHub updates, export a portable cross-PC preset, or diagnose Antigravity 2.0 / Clone configuration health.

- **Arguments** (all optional; returns `surfaceMode: "studio"`, `version: "2.1.0"`, and cached `update_status`):
  - `tab`: `"toggles"` | `"files"` | `"audit"`
  - `highlight_path`: Windows path string to highlight inside File Deck (optional)
- **What each tab controls**:
  - `tab: "toggles"` —
    - **3-way calibration mode**: `off` | `balanced` (recommended default: neutral verify prompt on real challenges, silent on meta-discussion, 0 `PreToolUse` blocks with zero mutex acquisition, `Stop` retries high-severity Pole 1 & Pole 2 and logs medium warnings) | `strict` (adds 1-shot `PreToolUse` edit-gate ONLY on `direct_challenge and not is_meta`, and retries high+medium in `Stop`). Detection is Markdown-safe (strips `**bold**`, `*italic*`, `__bold__`, `_italic_`, `~~strike~~` without mangling `snake_case`, closing the `Вы **абсолютно правы**` bypass).
    - **Live Telemetry & Privacy-Safe Audit Event Log**: auto-refreshes smoothly (debounced on tab focus, visibility change, Studio tab switch, and 15s Studio heartbeat). Displays 4 hero KPIs — `turns_audited` (*Проверено*), `pushbacks_detected` (*Возражения*), `sycophancy_caught` (*Подхалимство*), `contrarianism_caught` (*Упрямство*) — plus warnings/blocks/files counters and a collapsible `recent_events` feed (newest 15 events: `ts`, `kind`, `pole`, `severity`, `mode`, `signals`; strictly ZERO user prompts, ZERO assistant text, ZERO filenames/paths).
    - **Prioritized 10 boolean switches**:
      - *Core*: `epistemic_symmetry`, `verify_before_edit_gate`, `auto_track_file_deck`, `safe_script_confirm`, `auto_check_updates`.
      - *Advanced* (collapsible): `devils_advocate_mode`, `force_copyable_file_paths`, `inject_file_path_footer` (default `false`), `compact_file_rows`, `auto_install_updates` (default `false`).
    - **Updates & Portability card**: live version badge, 1-click **Проверить обновления** (`app_check_update`) / **Обновить** (`app_apply_update`), and 1-click **«Сохранить пресет для переноса на другой ПК»** (`app_export_preset` writes sanitized `defaults/settings.preset.json` with zero personal history).
  - `tab: "files"` — compact File Deck with smart primary CTA by file type (`Запустить` for `.exe`/`.msi`/`.lnk`, `Редактор` + `Запустить` for text scripts, `Открыть папку` for folders, `Открыть` for regular files), quiet Lucide 16px SVG icons (Explorer, Copy Path with green check, Preview via `toggle-aux-pane`, Pin, Remove), and in-flow execution confirmation.
  - `tab: "audit"` — live `defaultRulesBudget` meter (`rules_estimated_tokens / 20000`), **Runtime & Antigravity Clone Integration** card (`runtime_env`: `mode` `main|clone`, canonical `os.path.realpath()` for `plugin_root` & `plugin_data`, NTFS junction flags, `plugin_data_writable`, `shared_state_ok`), installed plugins/hooks/MCP counts, and prioritized recommendations.

## 2. Interleaved Single-Source File Embeds (`present_files` v2.1)

v2.1 replaces batched path lists with **interleaved single-source `embed` cards**:

1. **NEVER Batch at Top or Bottom**: NEVER dump all files in one `present_files` call at the start of a reply before prose, and NEVER append an unlabeled wall of paths at the bottom.
2. **Interleave In-Place**: Write the sentence introducing a deliverable or file to open/run -> call `present_files(path=..., title=..., role=...)` **in that exact step** (1 file automatically renders a frameless `embed` card directly under that sentence — zero Studio header bar!) -> continue writing the next section and embed the next file where it belongs.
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

### Safe `.exe`, Script & UNC Execution

- **Binary Executables (`BINARY_EXEC_EXTS`: `.exe`, `.msi`, `.com`, `.scr`, `.lnk`)**: Primary CTA is **`Запустить`** (binary files are never opened in Notepad — `edit_in_editor` returns a clear Russian refusal). Execution uses Win32 `ShellExecuteW(..., lpDirectory=parent_dir, SW_SHOWNORMAL=1)` (with detached `Popen` fallback on non-access errors), guaranteeing portable `.exe` apps find their adjacent DLLs/configs and open visibly rather than hidden under MCP's `CREATE_NO_WINDOW`.
- **Text Scripts (`.bat`, `.cmd`, `.ps1`, `.vbs`, `.js`, `.jse`, `.wsf`, `.reg`, `.hta`)**: Primary CTA is **`Редактор`** (safe inspection) + secondary **`Запустить`**.
- **In-Flow Confirmation (Zero Iframe Clipping)**: In `embed` and `inline` surfaces, clicking **`Запустить`** when `safe_script_confirm: true` opens a compact in-flow `.inline-confirm-bar` directly below the file row (never a clipped `position: fixed` overlay). When `safe_script_confirm: false`, explicit UI `Запустить` launches local files directly.
- **UNC Hard Block**: Remote UNC paths (`\\host\share`) are ALWAYS blocked unconditionally (`requires_confirm: false`). Never instruct the user to blindly run executables or UNC targets.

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

- **Channel Configuration (`defaults/update_channel.json`)**: Points to `rozetkaaaa/agy-harness-kit` (`check_interval_hours: 6`). Primary source is GitHub Releases API (`releases/latest`, extracting `.zip` + optional `SHA256SUMS.txt`); on 404/403/rate-limit/no-release it cleanly falls back to `raw.githubusercontent.com/.../main/release_manifest.json` (and `fallback_zip_url`).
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
   - **Rules Budget (`defaultRulesBudget = 20,000` tokens)**: Global & always-on user rules (`GEMINI.md`, `AGENTS.md`, `plugins/*/rules/AGENTS.md`) share this cap (`24,000` B/file cap after `@[label](path)` expansion; builtin plugin rules exempt). Keep `rules/AGENTS.md` plain Markdown `< 3.5 KB` with no YAML frontmatter, disable idle niche plugins, and note `.agents/rules/*.md` without a valid snake_case `trigger` (`always_on|model_decision|glob|manual`) are silently dropped.
   - **Customization Budget (`20,000` tokens, separate)**: Shared by skills, subagents, workflows, and MCP tool descriptors — rely on progressive disclosure (`skills/<name>/SKILL.md`).
5. **Permissions, Sandbox & Hooks Hygiene**:
   - Review Antigravity permission presets (`Request Review`, `Default`, `Auto`, `Turbo`; `Deny > Ask > Allow`), enable **Terminal Sandbox** (Win11 24H2+ AppContainer), use `command(regex:...)` for PowerShell/CMD rules, and enable the **Context & Quota indicator** in `Settings > Appearance`.
   - Keep hooks stdlib-only (`python -S || py -3 -S || python3 -S`), fail-open (`{}` on error), guard `Stop` with `continuationActive == True` and `terminationReason != "NO_TOOL_CALL"`, and note `systemMessage.metadata.user_markdown` renders inline (0 model tokens) in `SessionStart`/`PreInvocation`/`PostInvocation` (NOT `Stop`).
6. **Sanctioned Lifecycle Management Only**:
   - Enable, disable, or uninstall via `[Antigravity Harness Kit](customization://agy-harness-kit)` (always keyed on the install directory name).
   - NEVER hand-edit `~/.gemini/config/config.json` and NEVER call restricted mutation RPCs (`JetboxWriteState`, `DeletePlugin`, `InstallCustomization`).
