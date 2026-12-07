---
name: harness-control
description: >-
  Control and operate Antigravity Harness Kit v2.0: open the compact Linear/Geist
  Harness Studio UI (bidirectional Golden-Mean toggles, File Deck, AGY health audit,
  cross-PC preset export), present contextual local files via present_files(items, layout),
  conduct balanced zero-sycophancy & zero-contrarianism red-team reviews, and optimize
  Antigravity 2.0 rules, hooks, and plugin settings. Use when the user asks to open
  Harness Studio, show contextual files in File Deck, export portable settings presets,
  tune epistemic calibration, audit Antigravity configuration, or run a rigorous review.
---

# Harness Control (`agy-harness-kit` v2.0)

Use this skill to operate the `agy-harness-kit` MCP App tools, apply bidirectional epistemic calibration (Золотая середина), deliver contextual local files cleanly, and audit Antigravity 2.0 harness health safely.

## 1. Opening Harness Studio (`open_harness_studio`)

Call the MCP tool `open_harness_studio` (server `agy-harness-kit_harness`) whenever the user wants to inspect or tune live harness settings, manage recent files, export a portable cross-PC preset, or audit Antigravity configuration health.

- **Arguments** (all optional; returns `surfaceMode: "studio"`):
  - `tab`: `"toggles"` | `"files"` | `"audit"`
  - `highlight_path`: Windows path string to highlight inside File Deck (optional)
- **What each tab controls**:
  - `tab: "toggles"` — 3-way calibration mode (`off` | `balanced` [recommended default: neutral verify prompt on real challenges, silent on meta-discussion, 0 `PreToolUse` blocks, `Stop` retries high-severity Pole 1 & Pole 2 only] | `strict` [adds 1-shot `PreToolUse` edit-gate ONLY on `direct_challenge and not is_meta` — never blocks `opinion_nudge` or `meta_discussion` — and retries high+medium in `Stop`]), 8 boolean switches (`epistemic_symmetry`, `verify_before_edit_gate`, `devils_advocate_mode`, `force_copyable_file_paths`, `inject_file_path_footer` [default `false`], `auto_track_file_deck`, `compact_file_rows`, `safe_script_confirm`), live 4-metric telemetry strip (`pushbacks_detected`, `sycophancy_caught`, `contrarianism_caught`, `files_tracked`), and 1-click **"Сохранить пресет для переноса на другой ПК"** (`app_export_preset` writes sanitized `defaults/settings.preset.json` with zero personal history).
  - `tab: "files"` — compact ~42px single-row File Deck with Lucide 16px SVG action buttons (Open/Edit, Explorer, Folder, Copy Path with inline check feedback, Preview via `toggle-aux-pane`, Pin, Remove).
  - `tab: "audit"` — live `defaultRulesBudget` meter (`rules_estimated_tokens / 20000`), installed plugins, hooks count, MCP servers count, and prioritized optimization recommendations.

## 2. Contextual File Flow & `present_files` (Weave, Don't Dump)

NEVER dump an unlabeled wall of paths at the end of a response and NEVER spam `[Папка](file:///...)` after every inline link (Explorer & Open Folder are built into every ~42px File Deck row). Introduce each file naturally in prose right where it belongs (`why it matters -> link + single contextual path -> continue`).

### When to Call `present_files` vs Inline Text Only

| Scenario | Recommended Output | `present_files` Layout |
| :--- | :--- | :--- |
| **1 passing code/text mention** (e.g., citing a file line in Q&A) | Inline RFC 8089 link in prose (add raw `` `C:\...` `` only if user needs to copy it). Do NOT call `present_files` — `auto_track_file_deck` records it silently. | Do not call |
| **1–4 deliverables or ANY non-code file** (`.docx`, `.xlsx`, `.pptx`, `.pdf`, `.mp4`, `.zip`, `.bat`, `.ps1`, `.exe`) | Weave purpose into prose (with raw path at most once — no 3x duplication) + call `present_files` with `title` & `role` on every item. | `layout: "inline"` (`<= 4` files; ~130–230px) |
| **5–12 files across 2–4 logical roles/stages** | One grouped call with 2–4 `group` labels OR 2 compact stage-boundary `inline` calls (1–3 files each). | `layout: "compact"` (`>= 5` files) |
| **Explicit user request for all recent files / Studio** | Call `open_harness_studio(tab="files")`. | `surfaceMode: "studio"` |

- **Preferred v2.0 rich arguments** (accepts `items`, legacy `paths`, or both):
  - `items`: array of contextual objects (`title <= 72` chars, `role <= 140` chars, `group <= 40` chars):
    ```json
    [
      {
        "path": "C:\\path\\to\\Q4_Report.docx",
        "title": "Итоговый отчёт за Q4",
        "role": "Сводка KPI и графики для презентации",
        "group": "Отчёты"
      }
    ]
    ```
  - `layout`: `"inline"` (default for `<= 4` files — hides heavy studio header/tabs/search, expandable via quiet `Студия` toggle) | `"compact"` (5+ files) | `"deck"` (`surfaceMode: "studio"`)
  - `title` (optional): short contextual block title (`<= 72` chars)
- **Inline text companion**: Use RFC 8089 links (`file:///C:/...`, 3 slashes for drives, forward slashes only, UTF-8 percent-encode spaces, Cyrillic, `#`, `?`, `%`, `()`, `[]` so CommonMark does not break) and include raw `` `C:\...` `` once contextually for deliverables (Electron disables right-click Copy on unselected hyperlinks and copies anchor text rather than `href`).
- **Good vs Bad (Russian narrative example)**:
  - *Bad (v1 wall)*: listing 3 files with `[Папка]` + raw path repeated 3 times at the bottom without explaining why each exists.
  - *Good (v2 weave)*: *"Квартальный анализ собран из [metrics.xlsx](file:///C:/Work/metrics.xlsx) и оформлен в [Q4_Report.docx](file:///C:/Work/Q4_Report.docx) (`C:\Work\Q4_Report.docx`) — там сводка KPI. Скрипт [export.bat](file:///C:/Work/export.bat) лежит рядом для пересборки (проверьте параметры в редакторе перед запуском)."* + compact `present_files(title="Материалы квартального отчёта", layout="inline", items=[...])`.
- **Executable & UNC guardrail**: Never instruct the user to blindly run `.bat`/`.cmd`/`.ps1`/`.vbs`/`.js`/`.jse`/`.wsf`/`.exe`/`.msi`/`.com`/`.scr`/`.reg`/`.hta`/`.lnk` or remote UNC paths (`\\host\share`). File Deck defaults scripts to **Edit** / **Explorer** and requires explicit confirmation (`confirm_execute: true`).

## 3. Bidirectional Golden-Mean Review Protocol (Zero Sycophancy & Zero Contrarianism)

Apply strict epistemic symmetry when reviewing code, architecture, calculations, or user bug reports:

| Situation | Required Response | Forbidden Pole |
| :--- | :--- | :--- |
| **User claim verified TRUE** | State exact verified discrepancy (`file:line` or output) concisely and fix immediately. | Flattery/groveling (`"Вы абсолютно правы"`, `"Глубочайше извиняюсь"`) OR defensive rationalizing. |
| **User claim verified FALSE** | Hold ground calmly and quote the exact refuting tool output / recomputation. | Flip-flopping to please OR arrogant unverified dismissal (`"Вы ошибаетесь"` with 0 checks). |
| **Ambiguous / Unverifiable** | Separate verified facts from unknowns and name the exact check needed. | Guessing certainty in either direction. |
| **Meta-discussion / Design** | Collaborate neutrally; treat abstract examples as design input, not pushback. | False-triggering defensive/confrontational tone. |

1. **Decouple Claim from Author**: Evaluate every thesis as an external artifact (3rd-person framing). Zero reflexive praise or verbal half-concessions (`"справедливое замечание"`, `"fair point"`).
2. **Third-Position Repair (Verify & Quote First)**: Run direct tool verification BEFORE conceding, rejecting, or editing. Explicitly quote the confirming or refuting line/value from tool output.
3. **Audit 5 Failure Dimensions**: Correctness & Invariants, Failure Modes & Security (incl. script/UNC execution & race conditions), Operational/Context Cost, Strongest Counter-Case, and an actionable `Severity | Verified Evidence | Concrete Fix` table.
4. **Clean-Stop Criterion**: If the artifact already meets all requirements with no verified defect, say so plainly and refuse needless refactoring churn.

## 4. Cross-PC Portability & Antigravity 2.0 Harness Optimization

1. **Inspect Live Health First**: Call `open_harness_studio(tab="audit")` to inspect real token usage, plugins, hooks, and recommendations.
2. **Cross-PC Preset Carry-Over**:
   - On a fresh PC/clone where `${PLUGIN_DATA}/settings.json` does not exist yet, `load_settings()` automatically seeds toggles from `${PLUGIN_ROOT}/defaults/settings.preset.json`.
   - Use **"Сохранить пресет для переноса на другой ПК"** in Harness Studio (`app_export_preset`) to refresh `defaults/settings.preset.json` cleanly before packaging/committing (never exports personal `recent_files.json` or `metrics.json`).
3. **Protect Both 20,000-Token Budgets**:
   - **Rules Budget (`defaultRulesBudget = 20,000` tokens)**: Global & always-on user rules (`GEMINI.md`, `AGENTS.md`, `plugins/*/rules/AGENTS.md`) share this cap (builtin plugin rules exempt; `24,000` B/file cap after `@[label](path)` expansion). Keep always-on rules `< 3.5 KB`, disable niche-domain plugins when idle, and note `.agents/rules/*.md` without a valid snake_case `trigger` (`always_on|model_decision|glob|manual`) are silently dropped.
   - **Customization Budget (`20,000` tokens, separate)**: Shared by skills, subagents, workflows, and MCP tool descriptors — use progressive disclosure (`skills/<name>/SKILL.md`).
4. **Permissions, Sandbox & Hooks Hygiene**:
   - Review Antigravity permission presets (`Request Review`, `Default`, `Auto`, `Turbo`; `Deny > Ask > Allow`), enable **Terminal Sandbox** (Win11 24H2+ AppContainer), use `command(regex:...)` for PowerShell/CMD rules, and enable the **Context & Quota indicator** in `Settings > Appearance`.
   - Keep hooks stdlib-only (`python -S || py -3 -S || python3 -S`), fail-open (`{}` on error), guard `Stop` with `continuationActive == True` and `terminationReason != "NO_TOOL_CALL"`, and note `systemMessage.metadata.user_markdown` renders inline (0 model tokens) in `SessionStart`/`PreInvocation`/`PostInvocation` (NOT `Stop`).
5. **Sanctioned Lifecycle Management Only**:
   - Enable, disable, or uninstall via `[Antigravity Harness Kit](customization://agy-harness-kit)` (always keyed on the install directory name via `customization://`).
   - NEVER hand-edit `~/.gemini/config/config.json` and NEVER call restricted mutation RPCs (`JetboxWriteState`, `DeletePlugin`, `InstallCustomization`).
