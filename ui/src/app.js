import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';
import { z } from 'zod';

const DEFAULT_SETTINGS = {
  schema_version: 2,
  anti_sycophancy_mode: 'balanced',
  epistemic_symmetry: true,
  verify_before_edit_gate: true,
  devils_advocate_mode: false,
  force_copyable_file_paths: true,
  inject_file_path_footer: false,
  auto_track_file_deck: true,
  compact_file_rows: true,
  safe_script_confirm: true,
  updated_at: '',
};

const DEFAULT_METRICS = {
  schema_version: 2,
  pushbacks_detected: 0,
  sycophancy_caught: 0,
  contrarianism_caught: 0,
  unverified_edits_blocked: 0,
  file_footers_injected: 0,
  files_tracked: 0,
  last_event_at: '',
};

const MODE_LABELS = {
  off: 'Выкл',
  balanced: 'Баланс',
  strict: 'Строгий',
};

const MODE_HINTS = {
  off: 'Хуки калибровки отключены — действуют только базовые инструкции модели.',
  balanced: 'Золотая середина: проверяет факты до уступки и до возражения; не блокирует правки в дизайн-обсуждениях.',
  strict: 'Жёсткий режим: дополнительно блокирует правки файла до инструментальной проверки при прямом фактическом возражении.',
};

const TOGGLE_GROUPS = [
  {
    title: 'Калибровка ответов',
    items: [
      {
        key: 'epistemic_symmetry',
        label: 'Симметрия проверки (Золотая середина)',
        help: 'Ловит и подхалимскую уступку, и упрямое несогласие без инструментальной проверки.',
      },
      {
        key: 'verify_before_edit_gate',
        label: 'Проверка перед правкой',
        help: 'В строгом режиме требует сначала проверить код и факты перед редактированием.',
      },
      {
        key: 'devils_advocate_mode',
        label: 'Адвокат дьявола',
        help: 'Ищет контрпримеры и крайние случаи перед согласием с тезисом.',
      },
    ],
  },
  {
    title: 'Файлы и безопасность',
    items: [
      {
        key: 'force_copyable_file_paths',
        label: 'Копируемые пути в ответе',
        help: 'Сопровождает локальные ссылки читаемым путём Windows в контексте ответа.',
      },
      {
        key: 'inject_file_path_footer',
        label: 'Авто-футер путей (опционально)',
        help: 'Добавляет компактный блок путей в конец ответа, если модель пропустила путь.',
      },
      {
        key: 'auto_track_file_deck',
        label: 'Авто-сбор в File Deck',
        help: 'Запоминает созданные, изменённые и упомянутые файлы во вкладке «Файлы».',
      },
      {
        key: 'compact_file_rows',
        label: 'Компактные строки файлов (42px)',
        help: 'Однострочный вид с икон-действиями; выключите для показа полного пути в строке.',
      },
      {
        key: 'safe_script_confirm',
        label: 'Защита запуска скриптов',
        help: 'Требует подтверждение перед запуском .bat/.cmd/.ps1/.exe и UNC-путей.',
      },
    ],
  },
];

const TELEMETRY_PILLS = [
  { key: 'pushbacks_detected', label: 'Проверки', tone: 'info' },
  { key: 'sycophancy_caught', label: 'Подхалимство', tone: 'danger' },
  { key: 'contrarianism_caught', label: 'Упрямство', tone: 'warn' },
  { key: 'files_tracked', label: 'Файлы', tone: 'success' },
];

const PRIORITY_META = {
  high: { label: 'Высокий', badgeClass: 'badge-danger', order: 0 },
  medium: { label: 'Средний', badgeClass: 'badge-warn', order: 1 },
  low: { label: 'Низкий', badgeClass: 'badge-info', order: 2 },
};

const ToggleAuxPaneResultSchema = z
  .object({
    isError: z.boolean().optional(),
  })
  .passthrough();

const state = {
  connected: false,
  hydrated: false,
  surfaceMode: 'studio', // 'inline' | 'studio'
  layout: 'deck', // 'inline' | 'compact' | 'deck'
  activeTab: 'toggles',
  settings: { ...DEFAULT_SETTINGS },
  metrics: { ...DEFAULT_METRICS },
  files: [],
  health: null,
  focusTitle: '',
  focusedItems: [],
  focusedPaths: new Set(),
  showFocusedOnly: false,
  searchQuery: '',
  categoryFilter: 'all',
  addDrawerOpen: false,
  savingKeys: new Set(),
  pendingExecItem: null,
  healthLoading: false,
};

const dom = {
  appRoot: document.getElementById('appRoot'),
  inlineTitle: document.getElementById('inlineTitle'),
  inlineCountBadge: document.getElementById('inlineCountBadge'),
  inlineFileList: document.getElementById('inlineFileList'),
  btnExpandStudio: document.getElementById('btnExpandStudio'),

  modeBadge: document.getElementById('modeBadge'),
  modeBadgeText: document.getElementById('modeBadgeText'),
  btnRefreshTop: document.getElementById('btnRefreshTop'),
  tabButtons: Array.from(document.querySelectorAll('.tab-btn[data-tab]')),
  panels: {
    toggles: document.getElementById('panelToggles'),
    files: document.getElementById('panelFiles'),
    audit: document.getElementById('panelAudit'),
  },
  filesCountBadge: document.getElementById('filesCountBadge'),
  healthTabDot: document.getElementById('healthTabDot'),
  loadingBanner: document.getElementById('loadingBanner'),
  loadingText: document.getElementById('loadingText'),

  // Toggles tab
  segButtons: Array.from(document.querySelectorAll('.seg-btn[data-mode]')),
  modeHint: document.getElementById('modeHint'),
  settingsUpdatedAt: document.getElementById('settingsUpdatedAt'),
  toggleList: document.getElementById('toggleList'),
  metricsGrid: document.getElementById('metricsGrid'),
  metricsExtra: document.getElementById('metricsExtra'),
  metricsLastEvent: document.getElementById('metricsLastEvent'),
  btnResetMetrics: document.getElementById('btnResetMetrics'),
  btnExportPreset: document.getElementById('btnExportPreset'),
  exportPresetIcon: document.getElementById('exportPresetIcon'),
  exportPresetText: document.getElementById('exportPresetText'),
  presetSubText: document.getElementById('presetSubText'),

  // Files tab
  focusBanner: document.getElementById('focusBanner'),
  focusBannerText: document.getElementById('focusBannerText'),
  btnToggleFocusOnly: document.getElementById('btnToggleFocusOnly'),
  btnToggleAddDrawer: document.getElementById('btnToggleAddDrawer'),
  btnClearUnpinned: document.getElementById('btnClearUnpinned'),
  addFileForm: document.getElementById('addFileForm'),
  addPathInput: document.getElementById('addPathInput'),
  btnAddPath: document.getElementById('btnAddPath'),
  fileSearchInput: document.getElementById('fileSearchInput'),
  categoryChips: Array.from(document.querySelectorAll('.chip-btn[data-cat]')),
  fileList: document.getElementById('fileList'),

  // Audit tab
  btnRefreshHealth: document.getElementById('btnRefreshHealth'),
  budgetNumbers: document.getElementById('budgetNumbers'),
  budgetStatusBadge: document.getElementById('budgetStatusBadge'),
  budgetProgressTrack: document.getElementById('budgetProgressTrack'),
  budgetProgressFill: document.getElementById('budgetProgressFill'),
  rulesFilesList: document.getElementById('rulesFilesList'),
  healthKpiRow: document.getElementById('healthKpiRow'),
  pluginsList: document.getElementById('pluginsList'),
  recsList: document.getElementById('recsList'),

  // Exec modal
  execModal: document.getElementById('execModal'),
  execModalPath: document.getElementById('execModalPath'),
  btnExecClose: document.getElementById('btnExecClose'),
  btnExecCancel: document.getElementById('btnExecCancel'),
  btnExecEdit: document.getElementById('btnExecEdit'),
  btnExecConfirm: document.getElementById('btnExecConfirm'),

  // Toast
  toastRegion: document.getElementById('toastRegion'),
};

function createIcon(name, size = 15) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', size === 14 ? 'ic ic-14' : size === 16 ? 'ic ic-16' : 'ic');
  svg.setAttribute('width', String(size));
  svg.setAttribute('height', String(size));
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.appendChild(use);
  return svg;
}

function setIconUse(svgEl, name) {
  if (!svgEl) return;
  let use = svgEl.querySelector('use');
  if (!use) {
    use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    svgEl.appendChild(use);
  }
  use.setAttribute('href', `#i-${name}`);
}

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'className') {
      node.className = v;
    } else if (k === 'text') {
      node.textContent = String(v);
    } else if (k === 'dataset' && typeof v === 'object') {
      for (const [dk, dv] of Object.entries(v)) {
        if (dv !== undefined && dv !== null) node.dataset[dk] = String(dv);
      }
    } else if (k.startsWith('on') && typeof v === 'function') {
      node.addEventListener(k.slice(2).toLowerCase(), v);
    } else if (v === true) {
      node.setAttribute(k, '');
    } else {
      node.setAttribute(k, String(v));
    }
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    if (typeof child === 'string' || typeof child === 'number') {
      node.appendChild(document.createTextNode(String(child)));
    } else {
      node.appendChild(child);
    }
  }
  return node;
}

function normalizePathKey(p) {
  if (!p || typeof p !== 'string') return '';
  return p.trim().replace(/\//g, '\\').replace(/\\+$/, '').toLowerCase();
}

function truncateMiddlePath(rawPath, maxLen = 46) {
  if (!rawPath || typeof rawPath !== 'string') return '';
  const text = rawPath.trim();
  if (text.length <= maxLen) return text;

  const sep = text.includes('\\') ? '\\' : '/';
  const parts = text.split(/[\\/]+/).filter(Boolean);
  if (parts.length >= 3) {
    const head = `${parts[0]}${sep}${parts[1]}`;
    const tail2 = `${parts[parts.length - 2]}${sep}${parts[parts.length - 1]}`;
    const candidate2 = `${head}${sep}\u2026${sep}${tail2}`;
    if (candidate2.length <= maxLen) return candidate2;

    const tail1 = parts[parts.length - 1];
    const candidate1 = `${parts[0]}${sep}\u2026${sep}${parts[parts.length - 2]}${sep}${tail1}`;
    if (candidate1.length <= maxLen) return candidate1;

    const shortHead = parts[0];
    const candidateShort = `${shortHead}${sep}\u2026${sep}${tail1}`;
    if (candidateShort.length <= maxLen) return candidateShort;
  }

  const headLen = Math.min(14, Math.floor(maxLen * 0.34));
  const tailLen = Math.max(8, maxLen - headLen - 1);
  return `${text.slice(0, headLen)}\u2026${text.slice(text.length - tailLen)}`;
}

function formatNumber(n) {
  const num = Number(n) || 0;
  try {
    return new Intl.NumberFormat('ru-RU').format(num);
  } catch {
    return String(num);
  }
}

function formatBytes(bytes) {
  const b = Number(bytes) || 0;
  if (b < 1024) return `${b} Б`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} КБ`;
  return `${(b / (1024 * 1024)).toFixed(2)} МБ`;
}

function formatDateTime(iso) {
  if (!iso || typeof iso !== 'string') return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  try {
    return new Intl.DateTimeFormat('ru-RU', {
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(d);
  } catch {
    return iso;
  }
}

function showToast(message, tone = 'info', durationMs = 2800) {
  if (!message) return;
  const iconName =
    tone === 'success'
      ? 'check'
      : tone === 'warning' || tone === 'danger'
        ? 'alert-triangle'
        : 'shield-check';
  const toast = el('div', { className: 'toast', dataset: { tone } }, [
    createIcon(iconName, 14),
    el('span', { text: message }),
  ]);
  dom.toastRegion.appendChild(toast);
  while (dom.toastRegion.children.length > 3) {
    dom.toastRegion.removeChild(dom.toastRegion.firstChild);
  }
  window.setTimeout(() => {
    if (toast.parentNode) toast.parentNode.removeChild(toast);
  }, durationMs);
}

function flashButtonCheck(buttonEl, originalIconName, durationMs = 1400) {
  if (!buttonEl) return;
  const svg = buttonEl.querySelector('svg');
  if (buttonEl._checkTimer) {
    window.clearTimeout(buttonEl._checkTimer);
  }
  buttonEl.classList.add('is-done');
  if (svg) setIconUse(svg, 'check');
  buttonEl._checkTimer = window.setTimeout(() => {
    buttonEl.classList.remove('is-done');
    if (svg) setIconUse(svg, originalIconName);
    buttonEl._checkTimer = null;
  }, durationMs);
}

function setLoading(isLoading, text = 'Синхронизация состояния...') {
  dom.loadingText.textContent = text;
  dom.loadingBanner.classList.toggle('hidden', !isLoading);
}

function applyHostTheme(ctx) {
  if (!ctx) return;
  try {
    if (ctx.theme) {
      document.documentElement.setAttribute('data-theme', ctx.theme);
      applyDocumentTheme(ctx.theme);
    }
    if (ctx.styles && ctx.styles.variables) {
      applyHostStyleVariables(ctx.styles.variables);
    }
  } catch {
    // Theme helpers are best-effort; CSS fallbacks always preserve AA contrast.
  }
}

function extractPayload(result) {
  if (!result || typeof result !== 'object') return null;
  if (result.structuredContent && typeof result.structuredContent === 'object') {
    return result.structuredContent;
  }
  if (Array.isArray(result.content)) {
    for (const block of result.content) {
      if (block && block.type === 'text' && typeof block.text === 'string') {
        const trimmed = block.text.trim();
        if (trimmed.startsWith('{') && trimmed.endsWith('}')) {
          try {
            return JSON.parse(trimmed);
          } catch {
            // Non-JSON text block.
          }
        }
      }
    }
  }
  return null;
}

function extractErrorText(result, fallback = 'Не удалось выполнить операцию') {
  const payload = extractPayload(result);
  if (payload && typeof payload.message === 'string' && payload.message.trim()) {
    return payload.message.trim();
  }
  if (Array.isArray(result?.content)) {
    const textBlock = result.content.find((b) => b && b.type === 'text' && b.text);
    if (textBlock) return String(textBlock.text).trim();
  }
  return fallback;
}

// Instantiate MCP App and register ALL lifecycle handlers BEFORE app.connect().
const app = new App({ name: 'Antigravity Harness Kit', version: '2.0.0' }, {});

async function callServerTool(name, args = {}) {
  if (!state.connected) {
    throw new Error('Нет активного подключения к MCP-серверу');
  }
  const result = await app.callServerTool({
    name,
    arguments: args,
  });
  if (result?.isError) {
    throw new Error(extractErrorText(result));
  }
  return {
    raw: result,
    data: extractPayload(result) || {},
  };
}

function inferSurfaceMode(payload) {
  if (payload.surfaceMode === 'inline' || payload.surfaceMode === 'studio') {
    return payload.surfaceMode;
  }
  if (payload.layout === 'deck') return 'studio';
  if (payload.layout === 'inline' || payload.layout === 'compact') return 'inline';
  if (Array.isArray(payload.focusedItems) && payload.focusedItems.length > 0 && !payload.health) {
    return 'inline';
  }
  return 'studio';
}

function applyStatePayload(payload, { fromToolResult = false } = {}) {
  if (!payload || typeof payload !== 'object') return;
  state.hydrated = true;

  if (payload.settings && typeof payload.settings === 'object') {
    state.settings = { ...DEFAULT_SETTINGS, ...payload.settings };
  }
  if (payload.metrics && typeof payload.metrics === 'object') {
    state.metrics = { ...DEFAULT_METRICS, ...payload.metrics };
  }
  if (Array.isArray(payload.files)) {
    state.files = payload.files;
  }
  if (payload.health && typeof payload.health === 'object') {
    state.health = payload.health;
  }
  if (typeof payload.layout === 'string') {
    state.layout = payload.layout;
  }

  if (fromToolResult) {
    state.surfaceMode = inferSurfaceMode(payload);

    if (Array.isArray(payload.focusedItems) && payload.focusedItems.length > 0) {
      state.focusedItems = payload.focusedItems;
      state.focusedPaths = new Set(
        payload.focusedItems.map((it) => normalizePathKey(it?.path)).filter(Boolean)
      );
      state.focusTitle = typeof payload.title === 'string' ? payload.title : 'Файлы ответа';
      state.showFocusedOnly = true;
    } else if (Array.isArray(payload.focusedPaths) && payload.focusedPaths.length > 0) {
      state.focusedPaths = new Set(payload.focusedPaths.map(normalizePathKey).filter(Boolean));
      const byKey = new Map(state.files.map((f) => [normalizePathKey(f?.path), f]));
      state.focusedItems = payload.focusedPaths
        .map((p) => byKey.get(normalizePathKey(p)))
        .filter(Boolean);
      state.focusTitle = typeof payload.title === 'string' ? payload.title : 'Файлы ответа';
      state.showFocusedOnly = true;
    } else if (typeof payload.highlight_path === 'string' && payload.highlight_path.trim()) {
      state.focusedItems = [];
      state.focusedPaths = new Set([normalizePathKey(payload.highlight_path)]);
      state.focusTitle = 'Выделенный файл';
      state.showFocusedOnly = false;
    } else {
      state.focusedItems = [];
      state.focusedPaths = new Set();
      state.focusTitle = '';
      state.showFocusedOnly = false;
    }

    if (
      typeof payload.activeTab === 'string' &&
      ['toggles', 'files', 'audit'].includes(payload.activeTab)
    ) {
      state.activeTab = payload.activeTab;
    }
  } else if (state.focusedItems.length > 0 && Array.isArray(payload.files)) {
    // Sync pin/metadata updates into focusedItems without losing exact order.
    const byKey = new Map(payload.files.map((f) => [normalizePathKey(f?.path), f]));
    state.focusedItems = state.focusedItems.map((item) => {
      const fresh = byKey.get(normalizePathKey(item?.path));
      return fresh ? { ...fresh, title: item.title || fresh.title, role: item.role || fresh.role, group: item.group || fresh.group } : item;
    });
  }

  renderAll();
}

function switchTab(tabId) {
  if (!['toggles', 'files', 'audit'].includes(tabId)) return;
  state.activeTab = tabId;
  renderTabs();
  if (tabId === 'audit' && !state.health && state.connected && !state.healthLoading) {
    refreshState({ includeHealth: true, silent: true });
  }
}

async function refreshState({ includeHealth = true, silent = false } = {}) {
  if (!state.connected) return;
  if (includeHealth) state.healthLoading = true;
  if (!silent) setLoading(true, 'Обновление данных...');
  try {
    const { data } = await callServerTool('app_get_state', {
      include_health: includeHealth,
    });
    applyStatePayload(data, { fromToolResult: false });
    if (!silent) showToast('Данные обновлены', 'success', 1800);
  } catch (err) {
    showToast(`Ошибка обновления: ${err.message}`, 'danger');
  } finally {
    state.healthLoading = false;
    if (!silent) setLoading(false);
  }
}

async function updateSettingPatch(patch, label = '') {
  const keys = Object.keys(patch);
  const previous = { ...state.settings };
  keys.forEach((k) => state.savingKeys.add(k));
  state.settings = { ...state.settings, ...patch };
  renderAll();

  try {
    const { data } = await callServerTool('app_update_settings', { patch });
    if (data.settings && typeof data.settings === 'object') {
      state.settings = { ...DEFAULT_SETTINGS, ...data.settings };
    }
    showToast(label ? `Сохранено: ${label}` : 'Настройки сохранены', 'success', 1800);
  } catch (err) {
    state.settings = previous;
    showToast(`Ошибка сохранения: ${err.message}`, 'danger');
  } finally {
    keys.forEach((k) => state.savingKeys.delete(k));
    renderAll();
  }
}

async function copyTextFallback(text) {
  if (!text) return false;
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Sandboxed iframe clipboard restriction; try execCommand fallback.
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.select();
    const copied = document.execCommand('copy');
    document.body.removeChild(ta);
    return Boolean(copied);
  } catch {
    return false;
  }
}

async function runFileAction(item, action, extraArgs = {}, triggerBtn = null, iconName = null) {
  try {
    const { data } = await callServerTool('app_file_action', {
      action,
      path: item?.path,
      file_id: item?.id,
      ...extraArgs,
    });

    if (Array.isArray(data.files)) {
      state.files = data.files;
      if (state.focusedItems.length > 0) {
        const byKey = new Map(data.files.map((f) => [normalizePathKey(f?.path), f]));
        state.focusedItems = state.focusedItems
          .map((it) => {
            const fresh = byKey.get(normalizePathKey(it?.path));
            if (!fresh) return action === 'remove' ? null : it;
            return {
              ...fresh,
              title: it.title || fresh.title,
              role: it.role || fresh.role,
              group: it.group || fresh.group,
            };
          })
          .filter(Boolean);
      }
      renderFilesSurfaces();
      renderTabs();
    }

    if (data.requires_confirm) {
      openExecModal(item);
      return;
    }

    if (data.ok === false) {
      showToast(data.message || 'Действие отклонено', 'warning');
      return;
    }

    if (triggerBtn && iconName) {
      flashButtonCheck(triggerBtn, iconName, 1400);
    } else if (action === 'clear_unpinned' || action === 'remove' || action === 'run_script') {
      showToast(data.message || 'Готово', 'success', 2000);
    }
  } catch (err) {
    showToast(`Ошибка: ${err.message}`, 'danger');
  }
}

async function handleCopyPath(item, triggerBtn) {
  let ok = false;
  try {
    const { data } = await callServerTool('app_file_action', {
      action: 'copy_path',
      path: item.path,
      file_id: item.id,
    });
    ok = data.ok !== false;
  } catch {
    ok = false;
  }

  if (!ok) {
    ok = await copyTextFallback(item.path);
  }

  if (ok) {
    flashButtonCheck(triggerBtn, 'copy', 1400);
  } else {
    showToast('Выделите путь кликом и нажмите Ctrl+C', 'warning', 3200);
  }
}

async function handlePreviewFile(item, triggerBtn) {
  if (!item?.file_uri) {
    showToast('Отсутствует file:/// URI для предпросмотра', 'warning');
    return;
  }
  try {
    const result = await app.request(
      {
        method: 'com.google.antigravity/toggle-aux-pane',
        params: {
          tabType: 'fileView',
          uri: item.file_uri,
        },
      },
      ToggleAuxPaneResultSchema
    );
    if (result && result.isError) {
      showToast(
        'Превью в боковой панели недоступно здесь — используйте «Открыть» или «Проводник».',
        'warning',
        3400
      );
      return;
    }
    flashButtonCheck(triggerBtn, 'eye', 1200);
  } catch (err) {
    const isUnsupported = err?.code === -32601 || String(err?.message || '').includes('-32601');
    showToast(
      isUnsupported
        ? 'Хост не поддерживает встроенное превью fileView — используйте «Открыть».'
        : 'Не удалось открыть превью — откройте файл через «Открыть» или «Проводник».',
      'warning',
      3400
    );
  }
}

async function handleExportPreset() {
  dom.btnExportPreset.disabled = true;
  try {
    const { data } = await callServerTool('app_export_preset', {
      write_to_plugin_defaults: true,
    });
    if (data.ok === false) {
      showToast(data.message || 'Не удалось сохранить пресет', 'warning');
      return;
    }
    dom.btnExportPreset.classList.add('btn-done');
    setIconUse(dom.exportPresetIcon, 'check');
    dom.presetSubText.textContent = 'Сохранено в defaults/settings.preset.json';
    showToast(data.message || 'Пресет сохранён для переноса на другой ПК', 'success', 2600);
    window.setTimeout(() => {
      dom.btnExportPreset.classList.remove('btn-done');
      setIconUse(dom.exportPresetIcon, 'download');
    }, 1600);
  } catch (err) {
    showToast(`Ошибка экспорта пресета: ${err.message}`, 'danger');
  } finally {
    dom.btnExportPreset.disabled = false;
  }
}

function openExecModal(item) {
  if (!item) return;
  state.pendingExecItem = item;
  dom.execModalPath.textContent = item.path || item.name || '';
  dom.execModal.classList.add('open');
  // Safe default focus: open in editor, never accidental execute on Enter.
  dom.btnExecEdit.focus();
}

function closeExecModal() {
  state.pendingExecItem = null;
  dom.execModal.classList.remove('open');
}

function getFileIconName(item) {
  if (item?.is_executable) return 'terminal';
  const cat = String(item?.category || 'other').toLowerCase();
  switch (cat) {
    case 'code':
      return 'file-code';
    case 'document':
      return 'file-text';
    case 'script':
      return 'terminal';
    case 'image':
      return 'image';
    case 'media':
      return 'film';
    case 'archive':
      return 'archive';
    case 'folder':
      return 'folder';
    default:
      return 'file';
  }
}

function createActionButton({ icon, tip, cls = '', onClick }) {
  const btn = el(
    'button',
    {
      type: 'button',
      className: `icon-btn${cls ? ` ${cls}` : ''}`,
      'aria-label': tip,
      dataset: { tip },
      onClick: (ev) => onClick(ev, btn),
    },
    [createIcon(icon, 15)]
  );
  return btn;
}

function buildCompactFileRow(item, { surface = 'studio', isFirstRow = false } = {}) {
  const isExec = Boolean(item?.is_executable);
  const isFolder = String(item?.category || '').toLowerCase() === 'folder';
  const isPinned = Boolean(item?.pinned);
  const isFocused = state.focusedPaths.has(normalizePathKey(item?.path));
  const rawName = item?.name || '';
  const rawTitle = typeof item?.title === 'string' ? item.title.trim() : '';
  const rawRole = typeof item?.role === 'string' ? item.role.trim() : '';
  const hasDistinctTitle = Boolean(rawTitle) && rawTitle.toLowerCase() !== rawName.toLowerCase();

  const iconEl = el(
    'div',
    { className: `file-icon${isExec ? ' is-exec' : ''}`, 'aria-hidden': 'true' },
    [createIcon(getFileIconName(item), 15)]
  );

  // Line 1: title (+ subtle filename tag if distinct) or filename, plus compact script tag if executable
  const line1Children = [
    el('span', {
      className: 'file-title',
      text: hasDistinctTitle ? rawTitle : rawName || item?.path || '',
      title: hasDistinctTitle ? `${rawTitle} (${rawName})` : item?.path || rawName,
    }),
  ];
  if (hasDistinctTitle && rawName) {
    line1Children.push(el('span', { className: 'file-name-tag', text: rawName, title: rawName }));
  }
  if (isExec) {
    const extLabel = (item?.ext || '').replace(/^\./, '').toLowerCase() || 'script';
    line1Children.push(el('span', { className: 'exec-tag', text: extLabel }));
  }

  // Line 2: role + middle-truncated path (or truncated path alone)
  const compactMode = state.settings.compact_file_rows !== false;
  const pathPreview = truncateMiddlePath(item?.parent_dir && rawRole ? item.parent_dir : item?.path || '', 44);
  const line2Children = [];
  if (rawRole) {
    line2Children.push(el('span', { className: 'file-role', text: rawRole }));
    if (pathPreview) {
      line2Children.push(el('span', { className: 'file-path-sep', text: ' \u00B7 ' }));
      line2Children.push(el('span', { className: 'file-path-mono file-path-suffix', text: pathPreview }));
    }
  } else {
    line2Children.push(
      el('span', {
        className: 'file-path-mono',
        text: truncateMiddlePath(item?.path || '', 50),
      })
    );
  }

  const infoChildren = [
    el('div', { className: 'file-line1' }, line1Children),
    el(
      'div',
      {
        className: 'file-line2',
        title: rawRole ? `${rawRole} \u2014 ${item?.path || ''}` : item?.path || '',
      },
      line2Children
    ),
  ];

  if (!compactMode && item?.path) {
    infoChildren.push(el('div', { className: 'file-path-expanded', text: item.path }));
  }

  // Right-aligned 26x26 Lucide SVG action cluster
  const actions = [];
  if (isExec) {
    actions.push(
      createActionButton({
        icon: 'edit-3',
        tip: 'Открыть в редакторе',
        onClick: (_e, btn) => runFileAction(item, 'edit', {}, btn, 'edit-3'),
      }),
      createActionButton({
        icon: 'play',
        tip: 'Запустить с подтверждением',
        cls: 'is-warn',
        onClick: () => openExecModal(item),
      }),
      createActionButton({
        icon: 'folder-open',
        tip: 'Показать в Проводнике',
        onClick: (_e, btn) => runFileAction(item, 'reveal', {}, btn, 'folder-open'),
      }),
      createActionButton({
        icon: 'copy',
        tip: 'Копировать путь',
        onClick: (_e, btn) => handleCopyPath(item, btn),
      })
    );
  } else if (isFolder) {
    actions.push(
      createActionButton({
        icon: 'folder-open',
        tip: 'Открыть папку',
        onClick: (_e, btn) => runFileAction(item, 'open_folder', {}, btn, 'folder-open'),
      }),
      createActionButton({
        icon: 'copy',
        tip: 'Копировать путь',
        onClick: (_e, btn) => handleCopyPath(item, btn),
      })
    );
  } else {
    actions.push(
      createActionButton({
        icon: 'external-link',
        tip: 'Открыть в приложении',
        onClick: (_e, btn) => runFileAction(item, 'open_default', {}, btn, 'external-link'),
      }),
      createActionButton({
        icon: 'folder-open',
        tip: 'Показать в Проводнике',
        onClick: (_e, btn) => runFileAction(item, 'reveal', {}, btn, 'folder-open'),
      }),
      createActionButton({
        icon: 'copy',
        tip: 'Копировать путь',
        onClick: (_e, btn) => handleCopyPath(item, btn),
      })
    );
    if (item?.preview_supported) {
      actions.push(
        createActionButton({
          icon: 'eye',
          tip: 'Превью в Antigravity',
          cls: surface === 'studio' ? 'act-narrow-hide' : '',
          onClick: (_e, btn) => handlePreviewFile(item, btn),
        })
      );
    }
    if (surface === 'studio') {
      actions.push(
        createActionButton({
          icon: 'folder',
          tip: 'Открыть папку',
          cls: 'act-secondary act-narrow-hide',
          onClick: (_e, btn) => runFileAction(item, 'open_folder', {}, btn, 'folder'),
        })
      );
    }
  }

  if (surface === 'studio') {
    actions.push(
      createActionButton({
        icon: 'pin',
        tip: isPinned ? 'Открепить' : 'Закрепить',
        cls: isPinned ? 'is-pinned act-narrow-hide' : 'act-secondary act-narrow-hide',
        onClick: () => runFileAction(item, 'pin'),
      }),
      createActionButton({
        icon: 'trash-2',
        tip: 'Убрать из списка',
        cls: isExec ? 'is-danger act-narrow-hide' : 'is-danger',
        onClick: () => runFileAction(item, 'remove'),
      })
    );
  }

  // Prevent tooltip edge-clipping on first row (open downward) and rightmost button (right-aligned)
  if (isFirstRow) {
    actions.forEach((btn) => btn.classList.add('tip-below'));
  }
  if (actions.length > 0) {
    actions[actions.length - 1].classList.add('tip-end');
  }

  return el(
    'div',
    {
      className: `file-row${isFocused && surface === 'studio' ? ' focused' : ''}${isPinned ? ' pinned' : ''}`,
    },
    [
      iconEl,
      el('div', { className: 'file-main' }, infoChildren),
      el('div', { className: 'file-actions' }, actions),
    ]
  );
}

function renderGroupedFileList(container, items, { surface = 'studio', enableGroups = true } = {}) {
  container.replaceChildren();
  if (!items || items.length === 0) {
    const isFiltered = surface === 'studio' && state.files.length > 0;
    container.appendChild(
      el('div', { className: 'empty-state' }, [
        createIcon(isFiltered ? 'search' : 'folder', 18),
        el('div', {
          text: isFiltered ? 'По фильтру ничего не найдено' : 'Список файлов пуст',
        }),
        el('div', {
          className: 'empty-sub',
          text: isFiltered
            ? 'Измените поисковый запрос или выберите категорию «Все».'
            : 'Файлы появятся автоматически при работе агента или по кнопке «+» сверху.',
        }),
      ])
    );
    return;
  }

  // Render hairline group subheaders ONLY when >= 2 distinct non-empty groups exist
  const distinctGroups = new Set(
    items.map((it) => (typeof it?.group === 'string' ? it.group.trim() : '')).filter(Boolean)
  );
  const useGroups = enableGroups && distinctGroups.size >= 2;

  let rowIdx = 0;
  if (!useGroups) {
    for (const item of items) {
      container.appendChild(
        buildCompactFileRow(item, { surface, isFirstRow: rowIdx === 0 })
      );
      rowIdx += 1;
    }
    return;
  }

  const buckets = new Map();
  const ungrouped = [];
  for (const item of items) {
    const g = typeof item?.group === 'string' ? item.group.trim() : '';
    if (!g) {
      ungrouped.push(item);
    } else {
      if (!buckets.has(g)) buckets.set(g, []);
      buckets.get(g).push(item);
    }
  }
  if (ungrouped.length > 0) {
    buckets.set('Прочее', ungrouped);
  }

  for (const [groupName, groupItems] of buckets.entries()) {
    container.appendChild(el('div', { className: 'file-group-head', text: groupName }));
    for (const item of groupItems) {
      container.appendChild(
        buildCompactFileRow(item, { surface, isFirstRow: rowIdx === 0 })
      );
      rowIdx += 1;
    }
  }
}

// === RENDERERS ===
function renderSurfaceMode() {
  dom.appRoot.dataset.surface = state.surfaceMode === 'inline' ? 'inline' : 'studio';
}

function renderHeader() {
  const mode = state.settings.anti_sycophancy_mode || 'balanced';
  dom.modeBadge.dataset.tone = mode;
  dom.modeBadgeText.textContent = MODE_LABELS[mode] || mode;
}

function renderTabs() {
  for (const btn of dom.tabButtons) {
    const isActive = btn.dataset.tab === state.activeTab;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-selected', String(isActive));
  }
  for (const [tabId, panel] of Object.entries(dom.panels)) {
    panel.classList.toggle('active', tabId === state.activeTab);
  }
  dom.filesCountBadge.textContent = String(state.files.length);

  let healthLevel = 'ok';
  if (state.health) {
    const limit = Number(state.health.rules_budget_limit) || 20000;
    const est = Number(state.health.rules_estimated_tokens) || 0;
    const ratio = limit > 0 ? est / limit : 0;
    const hasHigh =
      Array.isArray(state.health.recommendations) &&
      state.health.recommendations.some((r) => r && r.priority === 'high');
    if (ratio >= 0.9 || hasHigh) healthLevel = 'danger';
    else if (ratio >= 0.7 || (state.health.recommendations?.length || 0) > 0) healthLevel = 'warn';
  }
  dom.healthTabDot.dataset.level = healthLevel;
}

function renderTogglesTab() {
  const mode = state.settings.anti_sycophancy_mode || 'balanced';
  const modeSaving = state.savingKeys.has('anti_sycophancy_mode');

  for (const btn of dom.segButtons) {
    const isActive = btn.dataset.mode === mode;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-pressed', String(isActive));
    btn.disabled = modeSaving;
  }

  dom.modeHint.textContent = MODE_HINTS[mode] || MODE_HINTS.balanced;
  dom.settingsUpdatedAt.textContent = state.settings.updated_at
    ? formatDateTime(state.settings.updated_at)
    : 'Автосохранение';

  // Grouped compact toggle rows
  dom.toggleList.replaceChildren();
  for (const group of TOGGLE_GROUPS) {
    dom.toggleList.appendChild(el('div', { className: 'group-subhead', text: group.title }));
    for (const def of group.items) {
      const checked = Boolean(state.settings[def.key]);
      const isSaving = state.savingKeys.has(def.key);
      const inputId = `toggle_${def.key}`;

      const checkbox = el('input', {
        type: 'checkbox',
        id: inputId,
        disabled: isSaving,
        onChange: (ev) => {
          updateSettingPatch({ [def.key]: Boolean(ev.target.checked) }, def.label);
        },
      });
      checkbox.checked = checked;

      dom.toggleList.appendChild(
        el('div', { className: 'toggle-row' }, [
          el('div', { className: 'toggle-meta' }, [
            el('label', { className: 'toggle-label', for: inputId, text: def.label }),
            el('span', { className: 'toggle-help', text: def.help }),
          ]),
          el('label', { className: 'switch', title: def.label }, [
            checkbox,
            el('span', { className: 'switch-track' }),
          ]),
        ])
      );
    }
  }

  // 4-pill telemetry strip
  dom.metricsGrid.replaceChildren();
  for (const pill of TELEMETRY_PILLS) {
    const val = Number(state.metrics[pill.key]) || 0;
    dom.metricsGrid.appendChild(
      el('div', { className: 'tele-cell' }, [
        el('div', {
          className: 'tele-val',
          dataset: { tone: val > 0 ? pill.tone : '' },
          text: formatNumber(val),
        }),
        el('div', { className: 'tele-label', text: pill.label }),
      ])
    );
  }

  const blocked = Number(state.metrics.unverified_edits_blocked) || 0;
  const footers = Number(state.metrics.file_footers_injected) || 0;
  dom.metricsExtra.textContent = `Правок остановлено: ${formatNumber(blocked)} \u00B7 Футеров: ${formatNumber(footers)}`;
  dom.metricsLastEvent.textContent = state.metrics.last_event_at
    ? `Событие: ${formatDateTime(state.metrics.last_event_at)}`
    : 'Событий пока не было';
}

function matchesCategory(item, filterCat) {
  if (filterCat === 'all') return true;
  const cat = String(item?.category || 'other').toLowerCase();
  if (filterCat === 'media') return cat === 'media' || cat === 'image';
  return cat === filterCat;
}

function getVisibleStudioFiles() {
  const q = state.searchQuery.trim().toLowerCase();
  return state.files.filter((item) => {
    if (!item || typeof item !== 'object') return false;
    if (state.showFocusedOnly && state.focusedPaths.size > 0) {
      if (!state.focusedPaths.has(normalizePathKey(item.path))) return false;
    }
    if (!matchesCategory(item, state.categoryFilter)) return false;
    if (q) {
      const hay = `${item.title || ''} ${item.role || ''} ${item.group || ''} ${item.name || ''} ${item.path || ''} ${item.ext || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderFilesSurfaces() {
  // 1. Inline surface (present_files)
  const inlineItems =
    state.focusedItems.length > 0 ? state.focusedItems : state.files.slice(0, 6);
  dom.inlineTitle.textContent = state.focusTitle || 'Файлы ответа';
  dom.inlineCountBadge.textContent = String(inlineItems.length);
  renderGroupedFileList(dom.inlineFileList, inlineItems, {
    surface: 'inline',
    enableGroups: true,
  });

  // 2. Studio Files tab
  const hasFocus = state.focusedPaths.size > 0;
  dom.focusBanner.classList.toggle('hidden', !hasFocus);
  if (hasFocus) {
    const titlePart = state.focusTitle ? `«${state.focusTitle}»` : 'текущего ответа';
    dom.focusBannerText.textContent = state.showFocusedOnly
      ? `Файлы из ${titlePart} (${state.focusedPaths.size})`
      : `Весь список (выделены файлы из ${titlePart})`;
    dom.btnToggleFocusOnly.textContent = state.showFocusedOnly
      ? 'Показать все'
      : 'Только из ответа';
  }

  for (const chip of dom.categoryChips) {
    chip.classList.toggle('active', chip.dataset.cat === state.categoryFilter);
  }

  dom.addFileForm.classList.toggle('hidden', !state.addDrawerOpen);
  dom.btnToggleAddDrawer.setAttribute('aria-expanded', String(state.addDrawerOpen));

  renderGroupedFileList(dom.fileList, getVisibleStudioFiles(), {
    surface: 'studio',
    enableGroups: false,
  });
}

function renderAuditTab() {
  const h = state.health;
  if (!h) {
    dom.budgetNumbers.textContent = '\u2014';
    dom.budgetStatusBadge.textContent = 'Нет данных';
    dom.budgetStatusBadge.className = 'badge';
    dom.budgetProgressFill.style.width = '0%';
    dom.rulesFilesList.replaceChildren(
      el('div', { className: 'empty-state', text: 'Нажмите «Обновить», чтобы просканировать плагины Antigravity.' })
    );
    dom.healthKpiRow.replaceChildren();
    dom.pluginsList.replaceChildren();
    dom.recsList.replaceChildren();
    return;
  }

  const limit = Math.max(1, Number(h.rules_budget_limit) || 20000);
  const est = Math.max(0, Number(h.rules_estimated_tokens) || 0);
  const ratio = est / limit;
  const pct = Math.min(100, Math.round(ratio * 100));
  const rawPct = (ratio * 100).toFixed(1);

  let level = 'ok';
  let statusText = `Оптимально (${rawPct}%)`;
  let badgeClass = 'badge badge-success';
  if (ratio >= 0.9) {
    level = 'danger';
    statusText = `Критический (${rawPct}%)`;
    badgeClass = 'badge badge-danger';
  } else if (ratio >= 0.7) {
    level = 'warn';
    statusText = `Повышенный (${rawPct}%)`;
    badgeClass = 'badge badge-warn';
  }

  dom.budgetNumbers.replaceChildren(
    document.createTextNode(`${formatNumber(est)} `),
    el('span', { text: `/ ${formatNumber(limit)} tok` })
  );
  dom.budgetStatusBadge.textContent = statusText;
  dom.budgetStatusBadge.className = badgeClass;
  dom.budgetProgressTrack.setAttribute('aria-valuenow', String(pct));
  dom.budgetProgressFill.style.width = `${pct}%`;
  dom.budgetProgressFill.dataset.level = level;

  // Rules files breakdown
  const rulesFiles = Array.isArray(h.rules_files)
    ? [...h.rules_files].sort((a, b) => (Number(b.est_tokens) || 0) - (Number(a.est_tokens) || 0))
    : [];
  dom.rulesFilesList.replaceChildren();
  if (rulesFiles.length === 0) {
    dom.rulesFilesList.appendChild(
      el('div', { className: 'audit-row' }, [
        el('span', { className: 'audit-mono', text: 'Файлы правил (AGENTS.md) не обнаружены.' }),
      ])
    );
  } else {
    for (const rf of rulesFiles) {
      dom.rulesFilesList.appendChild(
        el('div', { className: 'audit-row' }, [
          el('div', { className: 'audit-left' }, [
            el('span', { className: 'audit-primary', text: rf.plugin || 'global' }),
            el('span', {
              className: 'audit-mono',
              text: truncateMiddlePath(rf.path || '', 54),
              title: rf.path || '',
            }),
          ]),
          el('span', {
            className: 'audit-right',
            text: `~${formatNumber(rf.est_tokens)} tok (${formatBytes(rf.bytes)})`,
          }),
        ])
      );
    }
  }

  // Plugins / hooks / MCP KPI row
  const plugins = Array.isArray(h.plugins) ? h.plugins : [];
  dom.healthKpiRow.replaceChildren(
    el('div', { className: 'audit-kpi' }, [
      el('div', { className: 'tele-val', text: formatNumber(plugins.length) }),
      el('div', { className: 'tele-label', text: 'Плагины' }),
    ]),
    el('div', { className: 'audit-kpi' }, [
      el('div', { className: 'tele-val', text: formatNumber(h.hooks_count || 0) }),
      el('div', { className: 'tele-label', text: 'Хуки' }),
    ]),
    el('div', { className: 'audit-kpi' }, [
      el('div', { className: 'tele-val', text: formatNumber(h.mcp_servers_count || 0) }),
      el('div', { className: 'tele-label', text: 'MCP-серверы' }),
    ])
  );

  dom.pluginsList.replaceChildren();
  if (plugins.length === 0) {
    dom.pluginsList.appendChild(
      el('div', { className: 'audit-row' }, [
        el('span', { className: 'audit-mono', text: 'Пользовательские плагины не обнаружены.' }),
      ])
    );
  } else {
    for (const p of plugins) {
      const caps = [];
      if (p.hasRules) caps.push(el('span', { className: 'badge badge-info', text: 'Rules' }));
      if (p.hasHooks) caps.push(el('span', { className: 'badge badge-warn', text: 'Hooks' }));
      if (p.hasMcp) caps.push(el('span', { className: 'badge badge-success', text: 'MCP' }));
      if (caps.length === 0) caps.push(el('span', { className: 'badge', text: 'Skills' }));

      dom.pluginsList.appendChild(
        el('div', { className: 'audit-row' }, [
          el('div', { className: 'audit-left' }, [
            el('span', { className: 'audit-primary', text: p.displayName || p.name || p.dir }),
            el('span', { className: 'audit-mono', text: p.dir || p.name || '' }),
          ]),
          el('div', { className: 'caps-group' }, caps),
        ])
      );
    }
  }

  // Recommendations
  const recs = Array.isArray(h.recommendations) ? [...h.recommendations] : [];
  recs.sort((a, b) => {
    const oa = PRIORITY_META[a?.priority]?.order ?? 9;
    const ob = PRIORITY_META[b?.priority]?.order ?? 9;
    return oa - ob;
  });

  dom.recsList.replaceChildren();
  if (recs.length === 0) {
    dom.recsList.appendChild(
      el('div', { className: 'empty-state' }, [
        createIcon('shield-check', 18),
        el('div', { text: 'Критических замечаний по харнесу не найдено.' }),
      ])
    );
  } else {
    for (const r of recs) {
      const prio = PRIORITY_META[r.priority] || PRIORITY_META.low;
      dom.recsList.appendChild(
        el('div', { className: 'rec-row' }, [
          el('div', { className: 'rec-head' }, [
            el('div', { className: 'rec-title-wrap' }, [
              el('span', { className: 'prio-dot', dataset: { priority: r.priority || 'low' } }),
              el('span', { className: 'rec-title', text: r.title || 'Рекомендация' }),
            ]),
            el('span', { className: `badge ${prio.badgeClass}`, text: prio.label }),
          ]),
          el('p', { className: 'rec-detail', text: r.detail || '' }),
        ])
      );
    }
  }
}

function renderAll() {
  renderSurfaceMode();
  renderHeader();
  renderTabs();
  renderTogglesTab();
  renderFilesSurfaces();
  renderAuditTab();
}

// === EVENT LISTENERS ===
dom.btnExpandStudio.addEventListener('click', () => {
  state.surfaceMode = 'studio';
  state.activeTab = 'files';
  renderAll();
});

for (const btn of dom.tabButtons) {
  btn.addEventListener('click', () => switchTab(btn.dataset.tab));
}

dom.btnRefreshTop.addEventListener('click', () => {
  refreshState({ includeHealth: true, silent: false });
});

for (const btn of dom.segButtons) {
  btn.addEventListener('click', () => {
    const mode = btn.dataset.mode;
    if (!mode || mode === state.settings.anti_sycophancy_mode) return;
    updateSettingPatch(
      { anti_sycophancy_mode: mode },
      `Режим «${MODE_LABELS[mode] || mode}»`
    );
  });
}

dom.btnResetMetrics.addEventListener('click', async () => {
  dom.btnResetMetrics.disabled = true;
  try {
    const { data } = await callServerTool('app_reset_metrics', {});
    state.metrics =
      data.metrics && typeof data.metrics === 'object'
        ? { ...DEFAULT_METRICS, ...data.metrics }
        : { ...DEFAULT_METRICS };
    renderTogglesTab();
    showToast('Счётчики сброшены', 'success', 1800);
  } catch (err) {
    showToast(`Не удалось сбросить телеметрию: ${err.message}`, 'danger');
  } finally {
    dom.btnResetMetrics.disabled = false;
  }
});

dom.btnExportPreset.addEventListener('click', handleExportPreset);

dom.btnToggleFocusOnly.addEventListener('click', () => {
  state.showFocusedOnly = !state.showFocusedOnly;
  renderFilesSurfaces();
});

dom.btnToggleAddDrawer.addEventListener('click', () => {
  state.addDrawerOpen = !state.addDrawerOpen;
  renderFilesSurfaces();
  if (state.addDrawerOpen) {
    dom.addPathInput.focus();
  }
});

dom.btnClearUnpinned.addEventListener('click', async () => {
  dom.btnClearUnpinned.disabled = true;
  try {
    await runFileAction(null, 'clear_unpinned');
  } finally {
    dom.btnClearUnpinned.disabled = false;
  }
});

dom.addFileForm.addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const raw = dom.addPathInput.value.trim();
  if (!raw) {
    showToast('Введите путь Windows или file:/// URI', 'warning');
    dom.addPathInput.focus();
    return;
  }
  dom.btnAddPath.disabled = true;
  try {
    const { data } = await callServerTool('app_add_file', { path: raw });
    if (Array.isArray(data.files)) {
      state.files = data.files;
    }
    if (data.ok === false) {
      showToast(data.message || 'Не удалось добавить путь', 'warning');
    } else {
      dom.addPathInput.value = '';
      state.showFocusedOnly = false;
      state.addDrawerOpen = false;
      renderFilesSurfaces();
      renderTabs();
      showToast(data.message || 'Файл добавлен в File Deck', 'success', 2000);
    }
  } catch (err) {
    showToast(`Ошибка добавления: ${err.message}`, 'danger');
  } finally {
    dom.btnAddPath.disabled = false;
  }
});

dom.fileSearchInput.addEventListener('input', (ev) => {
  state.searchQuery = ev.target.value || '';
  renderFilesSurfaces();
});

for (const chip of dom.categoryChips) {
  chip.addEventListener('click', () => {
    state.categoryFilter = chip.dataset.cat || 'all';
    renderFilesSurfaces();
  });
}

dom.btnRefreshHealth.addEventListener('click', () => {
  refreshState({ includeHealth: true, silent: false });
});

// Modal listeners
dom.btnExecClose.addEventListener('click', closeExecModal);
dom.btnExecCancel.addEventListener('click', closeExecModal);
dom.execModal.addEventListener('click', (ev) => {
  if (ev.target === dom.execModal) closeExecModal();
});
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape' && dom.execModal.classList.contains('open')) {
    closeExecModal();
  }
});
dom.btnExecEdit.addEventListener('click', async () => {
  const item = state.pendingExecItem;
  closeExecModal();
  if (item) {
    await runFileAction(item, 'edit');
  }
});
dom.btnExecConfirm.addEventListener('click', async () => {
  const item = state.pendingExecItem;
  closeExecModal();
  if (item) {
    await runFileAction(item, 'run_script', { confirm_execute: true });
  }
});

// === SEP-1865 LIFECYCLE HANDLERS (REGISTERED BEFORE app.connect()) ===
app.ontoolinput = ({ arguments: args } = {}) => {
  if (args && typeof args === 'object') {
    if (typeof args.tab === 'string' && ['toggles', 'files', 'audit'].includes(args.tab)) {
      state.surfaceMode = 'studio';
      state.activeTab = args.tab;
      renderAll();
    } else if (
      (Array.isArray(args.items) && args.items.length > 0) ||
      (Array.isArray(args.paths) && args.paths.length > 0)
    ) {
      state.surfaceMode = args.layout === 'deck' ? 'studio' : 'inline';
      state.activeTab = 'files';
      renderAll();
    }
  }
  setLoading(true, 'Загрузка...');
};

app.ontoolresult = (result) => {
  setLoading(false);
  const payload = extractPayload(result);
  if (payload) {
    applyStatePayload(payload, { fromToolResult: true });
  }
};

app.ontoolcancelled = () => {
  setLoading(false);
};

app.onhostcontextchanged = (ctx) => {
  applyHostTheme(ctx);
};

// Initial synchronous render with clean defaults before handshake finishes.
renderAll();

async function bootstrap() {
  try {
    await app.connect();
    state.connected = true;
    const ctx = typeof app.getHostContext === 'function' ? app.getHostContext() : null;
    applyHostTheme(ctx);

    window.setTimeout(() => {
      if (!state.hydrated && state.connected) {
        refreshState({ includeHealth: true, silent: true });
      }
    }, 450);
  } catch (err) {
    setLoading(false);
    showToast(`Не удалось подключиться к хосту MCP App: ${err.message}`, 'danger', 4500);
  }
}

bootstrap();
