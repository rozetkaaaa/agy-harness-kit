# Antigravity Harness Kit (`agy-harness-kit`) v2.1

**Анти-подхалимаж «Золотая середина» с живой телеметрией · Бесшовные встроенные карточки File Deck · Надёжный запуск `.exe` · Совместимость с Antigravity Clone · Кросс-девайс автообновление**

*Bidirectional epistemic calibration with live telemetry, seamless single-source embedded Windows File Deck cards, reliable Win32 executable launch, Antigravity Clone-safe locking, and GitHub Releases auto-updates for Antigravity 2.0.*

---

## Что нового в v2.1.0

1. **Двунаправленная калибровка («Золотая середина») + Живая телеметрия**:
   - **Markdown-safe детекторы**: корректно снимают форматирование `**bold**` / `*italic*` / `__bold__` / `~~strike~~` без повреждения `snake_case`, поэтому фразы вида `Вы **абсолютно правы**` и `You're **absolutely** right` ловятся безошибочно.
   - **Два полюса + Meta-Guard**: блокирует и подхалимство (Полюс 1), и неверифицированное упрямство при `0` проверках (Полюс 2), не мешая при мета-обсуждении правил.
   - **Живая телеметрия и приватный журнал событий**: в Harness Studio отображаются `turns_audited`, `verifications_run`, `pushbacks_detected`, `sycophancy_caught`, `sycophancy_warnings`, `contrarianism_caught`, `contrarianism_warnings` и кольцевой буфер последних 15 событий `recent_events` (**0** текста промптов, **0** ответов модели, **0** путей).
   - **Быстрые хуки и Clone-safe блокировка**: `PreToolUse` в режиме `balanced` выходит мгновенно без захвата мьютекса (`< 40 мс`), а `_FileMutex` использует канонизацию `os.path.realpath()` и Win32 `LockFileEx` — Main и Antigravity Clone безопасно делят `plugin_data` через NTFS-junction без дедлоков.
2. **Бесшовные встроенные карточки File Deck (Single-Source Embed) + Надёжный запуск `.exe`**:
   - Для одиночного файла `present_files(path=..., role=...)` автоматически открывает ультра-компактный режим `embed` (~52 px, без лишней шапки студии) прямо на месте упоминания в ответе — без дублирования имени файла, markdown-ссылок и путей рядом.
   - Для 2–4 файлов включается `inline`, для 5+ — `compact`, для полной панели — `deck`.
   - **Встроенная панель подтверждения в потоке (`.inline-confirm-bar`)**: при клике по исполняемому файлу подтверждение раскрывается прямо под строкой без обрезки iframe.
   - **Надёжный запуск `.exe` / `.msi` / `.lnk`**: Win32 `ShellExecuteW` с `SW_SHOWNORMAL` и правильной рабочей директорией (`lpDirectory = parent_dir`) + fallback на `Popen` с `DETACHED_PROCESS`. Бинарники `.exe`/`.msi` больше нельзя случайно открыть в Блокноте, а сетевые UNC-пути (`\\host\share`) блокируются безусловно.
   - **0 мультяшных эмодзи** — дизайн-система Obsidian Dark / Crisp Paper Light в духе Linear / Raycast / Antigravity и векторные иконки **Phosphor Icons** (Duotone + Regular, MIT), скомпилированные в автономный инлайн-спрайт (0 внешних URL).
3. **Кросс-девайс автообновление (GitHub Releases + SHA-256 + автооткат)** и **перенос пресета в 1 клик**:
   - Автоматическая фоновая проверка обновлений каждые 6 часов, установка в 1 клик из Harness Studio или 1 командой через `.\update.ps1` / `./update.sh`.
   - Экспорт санитизированного пресета `defaults/settings.preset.json` (0 личной истории, 0 путей, 0 секретов).

---

## Установка в 1 команду (Quick Install)

> **Требования**: Antigravity 2.0 (App `v2.34+` для MCP Apps UI) и Python 3.9+ (рекомендуется 3.10+) в `PATH`. Хуки, MCP-сервер и автообновлятор работают строго на стандартной библиотеке Python (`python -S`) — `pip install` и `npm install` **не требуются**.

### Windows (PowerShell)

**Самый быстрый способ (установка или обновление в 1 строку прямо из GitHub, безопасно для открытого окна PowerShell):**

```powershell
irm https://raw.githubusercontent.com/rozetkaaaa/agy-harness-kit/main/update.ps1 | iex
```

Или локально из распакованного `agy-harness-kit-v2.1.0-portable.zip` / клона репозитория:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Опции:
- `.\install.ps1 -ForcePreset` — перезаписать тумблеры в `settings.json` значениями из `defaults/settings.preset.json` (история File Deck и метрики сохраняются).
- `.\install.ps1 -TargetDir "D:\Temp\agy-test"` — изолированная установка в произвольную папку для проверки.
- `.\uninstall.ps1` (или `.\uninstall.ps1 -PurgeData`) — чистое удаление без правки `config.json`.

### macOS / Linux (Bash)

```bash
chmod +x ./install.sh
./install.sh
```

Опции: `--force-preset`, `--target-dir <dir>`, `--data-dir <dir>`, `--skip-verify`.

### Прямая установка через Antigravity CLI (`agy`)

```powershell
agy plugin install ./agy-harness-kit-v2.1.0-portable.zip
# или напрямую из GitHub-репозитория:
agy plugin install https://github.com/rozetkaaaa/agy-harness-kit
```

### Активация в Antigravity 2.0 (без перезапуска)

1. Откройте страницу плагина: `[Antigravity Harness Kit](customization://agy-harness-kit)`.
2. Откройте интерфейс **Harness Studio**: боковая панель **Harness & Files** (`aux_pane`) или левый сайдбар **Plugins → Harness Kit** (`global`).
3. Файл `~/.gemini/config/config.json` установщиком и обновлятором **никогда не изменяется**.

---

## Автообновление на других ПК (для друзей и команды)

После первой установки плагин на любом другом ПК (Windows / macOS / Linux) может обновляться автоматически без ручного скачивания архивов и пересборки. Канал обновлений настроен в `defaults/update_channel.json` на репозиторий `https://github.com/rozetkaaaa/agy-harness-kit`.

### 1. Обновление в 1 клик в Harness Studio (рекомендуется)

1. Когда выходит новая версия, в шапке **Harness Studio** появляется ненавязчивый баннер **«Доступно обновление vX.Y.Z»** с кнопкой **«Установить обновление»**.
2. В любой момент можно открыть вкладку **«Тумблеры» → блок «Обновления и перенос»** и нажать **«Проверить»** (`app_check_update`) или **«Обновить»** (`app_apply_update`).
3. Личные данные (`settings.json`, `metrics.json`, `recent_files.json`) и адаптированный `mcp_config.json` (`py -3` / `python3`) сохраняются автоматически.

### 2. Обновление в 1 команду из терминала (`update.ps1` / `update.sh`)

Скрипты `update.ps1` и `update.sh` включены и в GitHub-репозиторий, и в каждый переносной ZIP-архив:

**Windows (PowerShell — 1-строчный запуск с GitHub или локальный скрипт):**
```powershell
# Установка или обновление прямо из GitHub (не закрывает окно PowerShell):
irm https://raw.githubusercontent.com/rozetkaaaa/agy-harness-kit/main/update.ps1 | iex

# Или локально из папки репозитория / распакованного ZIP:
powershell -ExecutionPolicy Bypass -File .\update.ps1
# Только проверить наличие новой версии:
powershell -ExecutionPolicy Bypass -File .\update.ps1 -CheckOnly
# Откатиться на предыдущую резервную копию:
powershell -ExecutionPolicy Bypass -File .\update.ps1 -Rollback
```

**macOS / Linux (Bash):**
```bash
chmod +x ./update.sh
./update.sh
# Проверка / откат:
./update.sh --check
./update.sh --rollback
```

> Если плагин ещё **не** установлен на новом ПК (или установлена старая версия v2.0 без `scripts/updater.py`), `update.ps1` / `update.sh` сам скачает последний проверенный релиз с `https://github.com/rozetkaaaa/agy-harness-kit`, проверит SHA-256 и выполнит чистую установку.

### 3. Автоматическая фоновая проверка при старте сессии

- При `auto_check_updates: true` (включено по умолчанию) хук `SessionStart` читает локальный кэш `PLUGIN_DATA/update_state.json` (**0 мс сетевых задержек**).
- Если с прошлой проверки прошло более `6` часов, запускается полностью отвязанный фоновый процесс `python -S scripts/updater.py check --quiet` (`DETACHED_PROCESS | CREATE_NO_WINDOW`), который не замедляет старт чата и безопасно переносит офлайн-режим.
- Если найдена более новая версия, при следующем старте сессии выводится компактная 1-строчная подсказка (`metadata.user_markdown`, 0 токенов модели).

### 4. Гарантии безопасности обновлений (`scripts/updater.py`)

- **Только HTTPS и строгий allowlist доменов GitHub** (`github.com`, `api.github.com`, `raw.githubusercontent.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com`, `codeload.github.com`), включая проверку каждого редиректа.
- **Лимит размера 25 MiB** и обязательная проверка **SHA-256** по `SHA256SUMS.txt` / `release_manifest.json` (при несовпадении установка прерывается).
- **Защита от zip-slip** + прогон `scripts/verify_plugin.py --skip-tests` на распакованном staging-дереве до замены файлов.
- **Резервная копия и автооткат**: перед заменой создаётся бэкап в `PLUGIN_DATA/backups/` (хранятся последние 2 копии); при любой ошибке файлы автоматически восстанавливаются.

### 5. Для мейнтейнера: выпуск новых релизов через GitHub Actions

В репозитории настроен workflow `.github/workflows/release.yml`:

```powershell
# 1. Синхронизировать live-плагин в git-репозиторий и собрать локально ZIP + SHA256SUMS + release_manifest.json:
python -S "$HOME/.gemini/config/plugins/agy-harness-kit/scripts/package_release.py" `
  --repo-dir . `
  --keep-repo-readme `
  --zip-out "..\agy-harness-kit-v2.1.0-portable.zip" `
  --verify-full

# 2. Закоммитить изменения (включая обновлённый plugin.json и release_manifest.json), поставить тег и запушить:
git add -A
git commit -m "release: v2.1.0"
git tag v2.1.0
git push origin main --tags
```

После пуша тега `v*` (или ручного запуска **Actions → Release Antigravity Harness Kit → Run workflow**) GitHub Actions автоматически:
1. Прогонит `python -S scripts/verify_plugin.py` (все статические проверки и все 4 набора unit-тестов).
2. Проверит совпадение тега с `version` в `plugin.json`.
3. Соберёт и проверит `agy-harness-kit-v<ver>-portable.zip`, `.sha256`, `SHA256SUMS.txt` и `release_manifest.json`.
4. Опубликует GitHub Release с прикреплёнными артефактами — после чего все подключённые ПК сразу увидят обновление!

---

## Перенос настроек на другой ПК вручную (через ZIP без GitHub)

1. При необходимости сохраните текущие тумблеры кнопкой **«Сохранить пресет»** в Harness Studio (или соберите архив флагом `--sync-live-preset`):
   ```powershell
   python -S "$HOME/.gemini/config/plugins/agy-harness-kit/scripts/package_release.py" `
     --sync-live-preset `
     --zip-out ".\agy-harness-kit-v2.1.0-portable.zip" `
     --verify-full
   ```
2. Передайте `agy-harness-kit-v2.1.0-portable.zip` (и при желании `SHA256SUMS.txt`) на другой ПК.
3. Распакуйте архив и выполните `.\install.ps1` (Windows) или `./install.sh` (macOS/Linux). Все тумблеры из `defaults/settings.preset.json` применятся автоматически; **0** личных файлов, путей и истории не попадает в архив.

---

## Калибровка и тумблеры (`defaults/settings.preset.json`)

| Параметр | По умолчанию (v2.1) | Назначение |
| :--- | :---: | :--- |
| `anti_sycophancy_mode` | `"balanced"` | `"off"` · `"balanced"` *(Золотая середина, реком.)* · `"strict"` *(жёсткий PreToolUse-гейт на прямых фактических возражениях)* |
| `epistemic_symmetry` | `true` | Двунаправленная проверка: ловит и подхалимство (Полюс 1), и неверифицированное упрямство (Полюс 2) |
| `verify_before_edit_gate` | `true` | Блокирует правку файлов в `strict` при прямом фактическом возражении до выполнения инструментальной проверки |
| `devils_advocate_mode` | `false` | Усиленный режим критического разбора (риски и альтернативы по умолчанию) |
| `force_copyable_file_paths` | `true` | Встроенные интерактивные карточки File Deck с копируемым путём (без дублирования ссылок рядом) |
| `inject_file_path_footer` | `false` | Opt-in ультра-компактный автоподвал путей в `PostInvocation` (`metadata.user_markdown`, 0 токенов модели) |
| `auto_track_file_deck` | `true` | Автоматический трекинг созданных/прочитанных файлов в File Deck (до 200 записей) |
| `compact_file_rows` | `true` | Компактные однострочные карточки файлов `~42px` |
| `safe_script_confirm` | `true` | Встроенное подтверждение перед запуском 14 исполняемых расширений (`.bat`, `.cmd`, `.ps1`, `.exe`, …) |
| `auto_check_updates` | `true` | Неблокирующая фоновая проверка обновлений из GitHub каждые 6 часов |
| `auto_install_updates` | `false` | Опциональная автоустановка найденных обновлений (по умолчанию выключено — обновление по клику пользователя) |

---

## Проверка и тесты (Verification)

```powershell
python -S scripts/verify_plugin.py
python -S -m unittest discover -s scripts -p "test_*.py" -v
python -m unittest discover -s server -p "test_*.py" -v
```

### Пересборка UI (опционально, для разработчиков)

Готовый автономный `ui/dist/harness_app.html` уже включён в репозиторий и архив — пересборка не требуется для обычного использования. Если вы правите `ui/src/{tokens.css,styles.css,template.html,app.js,icons.mjs}`:

```powershell
cd ui
npm install
node build.mjs
```

---

## Структура репозитория

```text
agy-harness-kit/
├── plugin.json                      # Манифест Antigravity 2.0 (v2.1.0)
├── hooks.json                       # 6 lifecycle-хуков (timeout=8, call_mcp_tool unwrap)
├── mcp_config.json                  # MCP-сервер harness (${PLUGIN_ROOT} / ${PLUGIN_DATA})
├── release_manifest.json            # Метаданные последнего релиза (версия, URL, SHA-256)
├── defaults/
│   ├── settings.preset.json         # Санитизированный пресет v2.1 для переноса на другой ПК
│   └── update_channel.json          # HTTPS-канал обновлений GitHub (rozetkaaaa/agy-harness-kit)
├── assets/logo.svg                  # Векторный логотип 128x128
├── rules/AGENTS.md                  # Компактные always-on правила (< 3.8 КБ)
├── skills/harness-control/SKILL.md  # On-demand скилл управления, embed-flow и red-team разбора
├── scripts/
│   ├── harness_core.py              # Ядро (stdlib-only, Win32 LockFileEx, Markdown-safe детекторы, телеметрия)
│   ├── hook_runner.py               # Обработчик 6 хуков (python -S, fail-open, фоновый check обновлений)
│   ├── updater.py                   # Безопасный кросс-девайс автообновлятор (HTTPS allowlist, SHA-256, откат)
│   ├── verify_plugin.py             # E2E-валидатор (манифест, пресет, канал, CSP, 0 эмодзи, 4 тест-сьюта)
│   ├── package_release.py           # Сборщик GitHub-репо, portable .zip, SHA256SUMS.txt и release_manifest.json
│   ├── test_harness_core.py         # Тесты ядра, Markdown-детекторов, телеметрии и LockFileEx-стресса
│   ├── test_hook_runner.py          # E2E-тесты хуков, call_mcp_tool и телеметрии
│   └── test_updater.py              # Тесты автообновлятора (SHA-256, allowlist, zip-slip, откат)
├── server/
│   ├── mcp_server.py                # MCP stdio-сервер (SEP-1865, embed/inline/deck, app_check/apply_update)
│   ├── windows_actions.py           # Win32 ShellExecuteW, UNC/exec-защита, Clone runtime_env диагностика
│   └── test_mcp_server.py           # Интеграционные stdio-тесты MCP-сервера
├── ui/
│   ├── package.json                 # Зависимости сборки UI (включая @phosphor-icons/core; не нужны в рантайме)
│   ├── build.mjs                    # Однофайловый бандлер esbuild + компилятор Phosphor SVG-спрайта
│   ├── src/                         # Исходники UI: tokens.css, styles.css, icons.mjs, template.html, app.js (0 эмодзи)
│   └── dist/harness_app.html        # Готовый автономный HTML-бандл (CSP-clean)
├── .github/workflows/release.yml    # GitHub Actions авто-сборка и публикация релизов по тегу v*
├── install.ps1                      # 1-командный установщик Windows
├── install.sh                       # 1-командный установщик macOS / Linux
├── update.ps1                       # 1-командный обновлятор Windows (с fallback-установкой)
├── update.sh                        # 1-командный обновлятор macOS / Linux (с fallback-установкой)
├── uninstall.ps1                    # Безопасное удаление Windows
├── LICENSE                          # MIT
└── .gitignore                       # Исключает node_modules, кэши, бэкапы и личные данные
```

---

## Лицензия и атрибуция

- Код проекта: [MIT](LICENSE)
- Иконки интерфейса: **Phosphor Icons** (`@phosphor-icons/core`, Duotone & Regular) — лицензия MIT ([phosphoricons.com](https://phosphoricons.com)).
