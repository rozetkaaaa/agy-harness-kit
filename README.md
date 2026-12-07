# Antigravity Harness Kit (`agy-harness-kit`) v2.0

**Анти-подхалимаж «Золотая середина» · Контекстный File Deck в стиле Linear/Geist · Перенос настроек на другой ПК**

*Bidirectional epistemic calibration (no sycophancy, no stubborn contrarianism), compact Linear/Geist Lucide SVG contextual File Deck MCP App, and zero-dependency cross-PC portability for Antigravity 2.0.*

---

## Что внутри v2.0

1. **Двунаправленная калибровка («Золотая середина»)** — устраняет оба полюса ошибок:
   - **Полюс 1 (Подхалимство / Sycophancy)**: запрет лести-опенеров («Вы абсолютно правы», «You're absolutely right»), фантомных багов и самоуничижения без проверки.
   - **Полюс 2 (Упрямство / Contrarianism)**: запрет высокомерного отказа («Вы ошибаетесь», «Бага нет») при `0` инструментальных проверок.
   - **Защита от ложных срабатываний**: мета-обсуждения и проектирование промптов/правил (`is_meta=True`) больше **не** блокируют редактирование файлов.
   - **Режим по умолчанию — `balanced`**: нейтральная проверка на реальных возражениях + двунаправленный аудит на выходе (`Stop` с анти-лупом `continuationActive`).
2. **Контекстный поток файлов и компактный File Deck (Linear / Vercel Geist / Radix UI)**:
   - Вместо «стены файлов» агент органично вплетает ссылки в текст и вызывает `present_files(items=[{path, title, role, group}], layout="inline"|"compact"|"deck")`.
   - **0 мультяшных эмодзи** — только чёткие векторные **Lucide 16px SVG-иконки**, компактные строки `~42px`, инлайн-режим карточки без лишней «шапки» студии, адаптив для Dark и Light тем (`360px` / `640px` / `1040px`).
   - Безопасные Windows-действия в 1 клик: **Проводник** (`explorer.exe /select,`, `shell=False`), **Папка**, **Открыть** (с блокировкой 14 исполняемых расширений и UNC `\\host\share` без подтверждения), **Редактор / Запустить с модальным подтверждением**, **Win32 UTF-16LE Копировать путь**, **Превью (`toggle-aux-pane`)**.
3. **Перенос настроек на любой ПК (1-клик экспорт пресета + чистый ZIP/GitHub)**:
   - Во вкладке **«Тумблеры»** кнопка **«Сохранить пресет для переноса на другой ПК»** записывает только безопасные тумблеры в `defaults/settings.preset.json` (0 личной истории, 0 путей, 0 секретов).
   - На новом ПК при первом запуске `load_settings()` автоматически засеивает `PLUGIN_DATA/settings.json` из `defaults/settings.preset.json`!

---

## Установка в 1 команду (Quick Install)

> **Требования**: Antigravity 2.0 (App `v2.34+` для MCP Apps UI) и Python 3.10+ в `PATH` (хуки и MCP-сервер работают строго на стандартной библиотеке Python — `pip install` и `npm install` **не требуются**!).

### Windows (PowerShell)

Из распакованного `agy-harness-kit-v2.0.0-portable.zip` или клона репозитория:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Опции:
- `.\install.ps1 -ForcePreset` — перезаписать тумблеры в `settings.json` значениями из `defaults/settings.preset.json` (история File Deck и метрики сохраняются).
- `.\install.ps1 -TargetDir "C:\Path\To\Test"` — изолированная установка в произвольную папку для проверки.
- `.\uninstall.ps1` (или `.\uninstall.ps1 -PurgeData`) — чистое удаление без правки `config.json`.

### macOS / Linux (Bash)

```bash
chmod +x ./install.sh
./install.sh
```

Опции: `--force-preset`, `--target-dir <dir>`, `--data-dir <dir>`, `--skip-verify`.

### Прямая установка через Antigravity CLI (`agy`)

```powershell
agy plugin install ./agy-harness-kit-v2.0.0-portable.zip
# или напрямую из вашего GitHub-репозитория:
agy plugin install https://github.com/<your-username>/agy-harness-kit
```

### Активация в Antigravity 2.0 (без перезапуска)

1. Откройте страницу плагина: `[Antigravity Harness Kit](customization://agy-harness-kit)`.
2. Откройте интерфейс **Harness Studio**: боковая панель **Harness & Files** (`aux_pane`) или левый сайдбар **Plugins → Harness Kit** (`global`).
3. Файл `~/.gemini/config/config.json` установщиком **никогда не изменяется**.

---

## Как перенести на другой ПК или опубликовать на GitHub

### Вариант A: Через переносной архив `.zip` (без GitHub)

1. При необходимости сохраните свои текущие тумблеры кнопкой **«Сохранить пресет для переноса на другой ПК»** в Harness Studio (или соберите архив флагом `--sync-live-preset`):
   ```powershell
   python "$HOME/.gemini/config/plugins/agy-harness-kit/scripts/package_release.py" `
     --sync-live-preset `
     --zip-out ".\agy-harness-kit-v2.0.0-portable.zip" `
     --verify-full
   ```
2. Скопируйте `agy-harness-kit-v2.0.0-portable.zip` на новый ПК (флешка / облако / мессенджер).
3. Распакуйте архив и запустите `.\install.ps1` (Windows) или `./install.sh` (macOS/Linux). Все откалиброванные тумблеры применятся автоматически, при этом **0** личных файлов, путей и истории не попадёт в архив.

### Вариант B: Публикация в свой GitHub-репозиторий

Репозиторий уже инициализирован с чистой историей, `.gitignore` и MIT `LICENSE` (авто-пуш отключён для безопасности). Чтобы залить его в свой GitHub:

```powershell
# 1. Создайте пустой репозиторий `agy-harness-kit` на github.com (без README/LICENSE)
# 2. Подключите remote и выполните push:
git remote add origin https://github.com/<your-username>/agy-harness-kit.git
git branch -M main
git push -u origin main
```

На любом другом ПК затем достаточно выполнить:

```powershell
git clone https://github.com/<your-username>/agy-harness-kit.git
cd agy-harness-kit
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

---

## Калибровка и тумблеры (`defaults/settings.preset.json`)

| Параметр | По умолчанию (v2.0) | Назначение |
| :--- | :---: | :--- |
| `anti_sycophancy_mode` | `"balanced"` | `"off"` · `"balanced"` *(Золотая середина, реком.)* · `"strict"` *(жёсткий PreToolUse-гейт на прямых фактических возражениях)* |
| `epistemic_symmetry` | `true` | Двунаправленная проверка: ловит и подхалимство (Полюс 1), и неверифицированное упрямство (Полюс 2) |
| `verify_before_edit_gate` | `true` | Блокирует правку файлов в `strict` при прямом фактическом возражении до выполнения инструментальной проверки |
| `devils_advocate_mode` | `false` | Усиленный режим критического разбора (риски и альтернативы по умолчанию) |
| `force_copyable_file_paths` | `true` | Копируемые Windows-пути в бэктиках вплетены в текст ответа |
| `inject_file_path_footer` | `false` | Opt-in ультра-компактный автоподвал путей в `PostInvocation` (`metadata.user_markdown`, 0 токенов модели) |
| `auto_track_file_deck` | `true` | Автоматический трекинг созданных/прочитанных файлов в File Deck (до 200 записей) |
| `compact_file_rows` | `true` | Компактные однострочные карточки файлов `~42px` |
| `safe_script_confirm` | `true` | Модальное подтверждение перед запуском 14 исполняемых расширений (`.bat`, `.cmd`, `.ps1`, `.exe`, …) |

---

## Проверка и тесты (Verification)

```powershell
python -S scripts/verify_plugin.py
python -S -m unittest discover -s scripts -p "test_*.py" -v
python -m unittest discover -s server -p "test_*.py" -v
```

### Пересборка UI (опционально, для разработчиков)

Готовый автономный `ui/dist/harness_app.html` уже включён в репозиторий и архив — пересборка не требуется для обычного использования. Если вы правите `ui/src/app.js` или `ui/src/template.html`:

```powershell
cd ui
npm install
node build.mjs
```

---

## Структура репозитория

```text
agy-harness-kit/
├── plugin.json                     # Манифест Antigravity 2.0 (v2.0.0)
├── hooks.json                      # 6 lifecycle-хуков (python || py -3 || python3)
├── mcp_config.json                 # MCP-сервер harness (${PLUGIN_ROOT} / ${PLUGIN_DATA})
├── defaults/
│   └── settings.preset.json        # Санитизированный пресет для переноса на другой ПК
├── assets/logo.svg                 # Векторный логотип 128x128
├── rules/AGENTS.md                 # Компактные always-on правила (< 3.5 КБ)
├── skills/harness-control/SKILL.md # On-demand скилл управления и red-team разбора
├── scripts/
│   ├── harness_core.py             # Ядро (stdlib-only, NTFS atomic retry, 2-полюсные детекторы)
│   ├── hook_runner.py              # Обработчик 6 хуков (python -S, fail-open, анти-луп)
│   ├── verify_plugin.py            # E2E-валидатор (манифест, пресет, CSP, 0 эмодзи, тесты)
│   ├── package_release.py          # Сборщик чистого GitHub-репо и portable .zip
│   ├── test_harness_core.py        # 4-квадрантные + 16-процессные стресс-тесты ядра
│   └── test_hook_runner.py         # E2E + стресс-тесты хуков
├── server/
│   ├── mcp_server.py               # MCP stdio-сервер (SEP-1865 + контекстный present_files)
│   ├── windows_actions.py          # Безопасные Windows-действия (UNC/14-ext, Win32 clipboard)
│   └── test_mcp_server.py          # Интеграционные stdio-тесты MCP-сервера
├── ui/
│   ├── package.json                # Зависимости сборки UI (не требуются в рантайме)
│   ├── build.mjs                   # Однофайловый бандлер esbuild
│   ├── src/{template.html,app.js}  # Исходники Linear/Geist UI (Lucide SVG, 0 эмодзи)
│   └── dist/harness_app.html       # Готовый автономный HTML-бандл (CSP-clean)
├── install.ps1                     # 1-командный установщик Windows
├── install.sh                      # 1-командный установщик macOS / Linux
├── uninstall.ps1                   # Безопасное удаление Windows
├── LICENSE                         # MIT
└── .gitignore                      # Исключает node_modules, кэши и личные данные
```

---

## Лицензия

[MIT](LICENSE)
