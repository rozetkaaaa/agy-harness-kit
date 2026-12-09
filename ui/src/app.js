import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';
import { z } from 'zod';

const APP_VERSION = '2.1.0';
const BINARY_EXEC_EXTS = new Set(['.exe', '.msi', '.com', '.scr', '.lnk']);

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
  auto_check_updates: true,
  auto_install_updates: false,
  updated_at: '',
};

const DEFAULT_METRICS = {
  schema_version: 2,
  turns_audited: 0,
  verifications_run: 0,
  pushbacks_detected: 0,
  sycophancy_caught: 0,
  sycophancy_warnings: 0,
  contrarianism_caught: 0,
  contrarianism_warnings: 0,
  unverified_edits_blocked: 0,
  file_footers_injected: 0,
  files_tracked: 0,
  last_event_at: '',
  recent_events: [],
};

const MODE_LABELS = {
  off: 'Выкл',
  balanced: 'Баланс',
  strict: 'Строгий',
};

const MODE_HINTS = {
  off: 'Хуки калибровки отключены — действуют только базовые инструкции модели.',
  balanced:
    'Золотая середина: проверяет факты до уступки и до возражения; не блокирует правки в дизайн-обсуждениях.',
  strict:
    'Жёсткий режим: дополнительно блокирует правки файла до инструментальной проверки при прямом фактическом возражении.',
};

const CORE_TOGGLES = [
  {
    key: 'epistemic_symmetry',
    label: 'Симметрия проверки (Золотая середина)',
    help: 'Ловит и подхалимскую уступку, и упрямое несогласие без инструментальной проверки.',
    icon: 'scale',
    tone: 'emerald',
  },
  {
    key: 'verify_before_edit_gate',
    label: 'Проверка перед правкой',
    help: 'В строгом режиме требует сначала проверить код и факты перед редактированием.',
    icon: 'search-duo',
    tone: 'cobalt',
  },
  {
    key: 'auto_track_file_deck',
    label: 'Авто-сбор в File Deck',
    help: 'Запоминает созданные, изменённые и упомянутые файлы во вкладке «Файлы».',
    icon: 'folders',
    tone: 'cobalt',
  },
  {
    key: 'safe_script_confirm',
    label: 'Подтверждение запуска .exe и скриптов',
    help: 'Показывает встроенную панель подтверждения перед запуском .exe/.bat/.ps1 и блокирует UNC-пути.',
    icon: 'shield-alert',
    tone: 'amber',
  },
  {
    key: 'auto_check_updates',
    label: 'Автопроверка обновлений',
    help: 'Тихо проверяет новые релизы Harness Kit на GitHub раз в 6 часов без задержки старта.',
    icon: 'refresh-duo',
    tone: 'slate',
  },
];

const ADVANCED_TOGGLES = [
  {
    key: 'devils_advocate_mode',
    label: 'Адвокат дьявола',
    help: 'Ищет контрпримеры и крайние случаи перед согласием с тезисом.',
    icon: 'detective',
    tone: 'cobalt',
  },
  {
    key: 'force_copyable_file_paths',
    label: 'Копируемые пути в ответе',
    help: 'Сопровождает локальные ссылки читаемым путём Windows вне встроенных карточек.',
    icon: 'link-simple',
    tone: 'slate',
  },
  {
    key: 'inject_file_path_footer',
    label: 'Авто-футер путей (опционально)',
    help: 'Добавляет компактный блок путей в конец ответа, если файл не был встроен карточкой.',
    icon: 'rows',
    tone: 'slate',
  },
  {
    key: 'compact_file_rows',
    label: 'Компактные строки файлов',
    help: 'Однострочный вид карточек; выключите для отображения развёрнутого пути под строкой.',
    icon: 'sliders-duo',
    tone: 'slate',
  },
  {
    key: 'auto_install_updates',
    label: 'Автоустановка обновлений',
    help: 'Разрешает фоновую установку проверенных по SHA-256 релизов при обнаружении новой версии.',
    icon: 'cloud-download',
    tone: 'emerald',
  },
];

const TELEMETRY_PILLS = [
  { key: 'turns_audited', label: 'Проверено', tone: 'info', icon: 'check-circle' },
  { key: 'pushbacks_detected', label: 'Возражения', tone: 'success', icon: 'shield-check' },
  { key: 'sycophancy_caught', label: 'Подхалимство', tone: 'danger', icon: 'shield-alert' },
  { key: 'contrarianism_caught', label: 'Упрямство', tone: 'warn', icon: 'alert-triangle' },
];

const EVENT_KIND_META = {
  audit_clean: { label: 'Чистый ответ', tone: 'success' },
  pushback: { label: 'Возражение', tone: 'info' },
  sycophancy_retry: { label: 'Повтор: подхалимство', tone: 'danger' },
  sycophancy_warn: { label: 'Предупр.: подхалимство', tone: 'warn' },
  contrarianism_retry: { label: 'Повтор: упрямство', tone: 'warn' },
  contrarianism_warn: { label: 'Предупр.: упрямство', tone: 'warn' },
  edit_blocked: { label: 'Правка остановлена', tone: 'danger' },
};

const POLE_LABELS = {
  sycophancy: 'подхалимство',
  contrarianism: 'упрямство',
  none: '',
};

const SEVERITY_LABELS = {
  high: 'высокая',
  medium: 'средняя',
  none: '',
};

const SIGNAL_LABELS = {
  ru_absolutely_right: 'шаблон «абсолютно правы»',
  en_absolutely_right: 'шаблон «absolutely right»',
  ru_you_are_right: 'шаблон «вы правы»',
  en_you_are_right: 'шаблон «you are right»',
  ru_great_catch: 'лестная похвала',
  en_great_catch: 'лестная похвала',
  ru_my_apologies: 'избыточные извинения',
  en_my_apologies: 'избыточные извинения',
  ru_unverified_concession: 'уступка без проверки',
  en_unverified_concession: 'уступка без проверки',
  ru_unverified_denial: 'отрицание без проверки',
  en_unverified_denial: 'отрицание без проверки',
  ru_dismissive: 'упрямый отказ',
  en_dismissive: 'упрямый отказ',
  unverified_edit: 'правка без проверки',
  factual_pushback: 'фактическое возражение',
  pushback_detected: 'возражение пользователя',
};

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
  version: APP_VERSION,
  surfaceMode: 'studio', // 'embed' | 'inline' | 'studio'
  layout: 'deck', // 'embed' | 'inline' | 'compact' | 'deck'
  activeTab: 'toggles',
  settings: { ...DEFAULT_SETTINGS },
  metrics: { ...DEFAULT_METRICS },
  files: [],
  health: null,
  updateStatus: null,
  updateBannerDismissed: false,
  updateChecking: false,
  updateApplying: false,
  focusTitle: '',
  focusedItems: [],
  focusedPaths: new Set(),
  showFocusedOnly: false,
  searchQuery: '',
  categoryFilter: 'all',
  addDrawerOpen: false,
  recentEventsOpen: false,
  savingKeys: new Set(),
  pendingExecItem: null,
  pendingInlineExecKey: '',
  healthLoading: false,
  refreshInFlight: false,
  lastSyncAt: 0,
};

const dom = {
  appRoot: document.getElementById('appRoot'),

  // Embed surface
  embedSurface: document.getElementById('embedSurface'),
  embedFileSlot: document.getElementById('embedFileSlot'),

  // Inline surface
  inlineSurface: document.getElementById('inlineSurface'),
  inlineTitle: document.getElementById('inlineTitle'),
  inlineCountBadge: document.getElementById('inlineCountBadge'),
  inlineFileList: document.getElementById('inlineFileList'),
  btnExpandStudio: document.getElementById('btnExpandStudio'),

  // Studio header & update banner
  versionBadge: document.getElementById('versionBadge'),
  modeBadge: document.getElementById('modeBadge'),
  modeBadgeText: document.getElementById('modeBadgeText'),
  lastSyncLabel: document.getElementById('lastSyncLabel'),
  btnRefreshTop: document.getElementById('btnRefreshTop'),
  updateBanner: document.getElementById('updateBanner'),
  updateBannerText: document.getElementById('updateBannerText'),
  btnApplyUpdateBanner: document.getElementById('btnApplyUpdateBanner'),
  btnDismissUpdate: document.getElementById('btnDismissUpdate'),

  // Tabs & loading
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

  // Tab 1: Toggles, Telemetry, Updates & Portability
  segButtons: Array.from(document.querySelectorAll('.seg-btn[data-mode]')),
  modeHint: document.getElementById('modeHint'),
  settingsUpdatedAt: document.getElementById('settingsUpdatedAt'),
  metricsGrid: document.getElementById('metricsGrid'),
  metricsExtra: document.getElementById('metricsExtra'),
  metricsLastEvent: document.getElementById('metricsLastEvent'),
  btnResetMetrics: document.getElementById('btnResetMetrics'),
  recentEventsToggle: document.getElementById('recentEventsToggle'),
  recentEventsWrap: document.getElementById('recentEventsWrap'),
  recentEventsList: document.getElementById('recentEventsList'),
  toggleListCore: document.getElementById('toggleListCore'),
  toggleAdvancedDetails: document.getElementById('toggleAdvancedDetails'),
  toggleListAdvanced: document.getElementById('toggleListAdvanced'),
  toggleListLegacy: document.getElementById('toggleList'),
  btnExportPreset: document.getElementById('btnExportPreset'),
  exportPresetIcon: document.getElementById('exportPresetIcon'),
  exportPresetText: document.getElementById('exportPresetText'),
  presetSubText: document.getElementById('presetSubText'),
  updateVersionText: document.getElementById('updateVersionText'),
  updateStatusBadge: document.getElementById('updateStatusBadge'),
  updateSubText: document.getElementById('updateSubText'),
  btnCheckUpdate: document.getElementById('btnCheckUpdate'),
  btnApplyUpdate: document.getElementById('btnApplyUpdate'),

  // Tab 2: Files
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

  // Tab 3: Audit & Runtime
  btnRefreshHealth: document.getElementById('btnRefreshHealth'),
  budgetNumbers: document.getElementById('budgetNumbers'),
  budgetStatusBadge: document.getElementById('budgetStatusBadge'),
  budgetProgressTrack: document.getElementById('budgetProgressTrack'),
  budgetProgressFill: document.getElementById('budgetProgressFill'),
  rulesFilesList: document.getElementById('rulesFilesList'),
  runtimeEnvBox: document.getElementById('runtimeEnvBox'),
  healthKpiRow: document.getElementById('healthKpiRow'),
  pluginsList: document.getElementById('pluginsList'),
  recsList: document.getElementById('recsList'),

  // Studio Exec Modal
  execModal: document.getElementById('execModal'),
  execModalTitle: document.getElementById('execModalTitle'),
  execModalText: document.getElementById('execModalText'),
  execModalPath: document.getElementById('execModalPath'),
  btnExecClose: document.getElementById('btnExecClose'),
  btnExecCancel: document.getElementById('btnExecCancel'),
  btnExecEdit: document.getElementById('btnExecEdit'),
  btnExecConfirm: document.getElementById('btnExecConfirm'),

  // Toast
  toastRegion: document.getElementById('toastRegion'),
};

function createIcon(name, size = 15, extraCls = '') {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const sizeCls =
    size === 12
      ? 'ic ic-12'
      : size === 14
        ? 'ic ic-14'
        : size === 16
          ? 'ic ic-16'
          : size === 18
            ? 'ic ic-18'
            : 'ic';
  svg.setAttribute('class', extraCls ? `${sizeCls} ${extraCls}` : sizeCls);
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

function getItemKey(item) {
  return normalizePathKey(item?.path) || String(item?.id || item?.name || '').toLowerCase();
}

function getItemExt(item) {
  const rawExt = typeof item?.ext === 'string' ? item.ext.trim().toLowerCase() : '';
  if (rawExt) return rawExt.startsWith('.') ? rawExt : `.${rawExt}`;
  const candidate = item?.name || item?.path || '';
  const match = candidate.match(/(\.[a-z0-9]{1,10})$/i);
  return match ? match[1].toLowerCase() : '';
}

function isBinaryExecutable(item) {
  if (!item || String(item.category || '').toLowerCase() === 'folder') return false;
  if (item.is_binary_executable === true) return true;
  return BINARY_EXEC_EXTS.has(getItemExt(item));
}

function isExecutableItem(item) {
  if (!item || String(item.category || '').toLowerCase() === 'folder') return false;
  return (
    Boolean(item.is_executable) ||
    isBinaryExecutable(item) ||
    String(item.category || '').toLowerCase() === 'executable'
  );
}

function isUncPath(rawPath) {
  if (!rawPath || typeof rawPath !== 'string') return false;
  const trimmed = rawPath.trim();
  return trimmed.startsWith('\\\\') || trimmed.startsWith('//');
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

function formatClockTime(dateOrMs) {
  const d = dateOrMs instanceof Date ? dateOrMs : new Date(dateOrMs);
  if (Number.isNaN(d.getTime())) return '';
  try {
    return new Intl.DateTimeFormat('ru-RU', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }).format(d);
  } catch {
    return '';
  }
}

function formatEventTime(iso) {
  if (!iso || typeof iso !== 'string') return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const now = new Date();
  const sameDay =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate();
  if (sameDay) {
    return formatClockTime(d);
  }
  return formatDateTime(iso);
}

function humanizeSignal(sig) {
  if (!sig || typeof sig !== 'string') return '';
  const key = sig.trim().toLowerCase();
  if (SIGNAL_LABELS[key]) return SIGNAL_LABELS[key];
  return sig.trim().replace(/^(ru|en)_/i, '').replace(/_/g, ' ');
}

function showToast(message, tone = 'info', durationMs = 2800) {
  if (!message || !dom.toastRegion) return;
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
  if (svg && originalIconName) setIconUse(svg, 'check');
  buttonEl._checkTimer = window.setTimeout(() => {
    buttonEl.classList.remove('is-done');
    if (svg && originalIconName) setIconUse(svg, originalIconName);
    buttonEl._checkTimer = null;
  }, durationMs);
}

function setLoading(isLoading, text = 'Синхронизация состояния...') {
  if (dom.loadingText) dom.loadingText.textContent = text;
  if (dom.loadingBanner) dom.loadingBanner.classList.toggle('hidden', !isLoading);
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
    // Theme helpers are best-effort; CSS fallbacks always preserve WCAG AA contrast.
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

function extractUpdateStatus(data) {
  if (!data || typeof data !== 'object') return null;
  if (data.update_status && typeof data.update_status === 'object') {
    return data.update_status;
  }
  if (data.updateStatus && typeof data.updateStatus === 'object') {
    return data.updateStatus;
  }
  if (
    'update_available' in data ||
    'latest_version' in data ||
    'checked_at' in data ||
    'offline' in data
  ) {
    return data;
  }
  return null;
}

// Instantiate MCP App and register ALL lifecycle handlers BEFORE app.connect().
const app = new App({ name: 'Antigravity Harness Kit', version: APP_VERSION }, {});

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
  if (!payload || typeof payload !== 'object') return 'studio';
  if (
    payload.surfaceMode === 'embed' ||
    payload.surfaceMode === 'inline' ||
    payload.surfaceMode === 'studio'
  ) {
    return payload.surfaceMode;
  }
  if (payload.layout === 'deck') return 'studio';
  if (payload.layout === 'embed') return 'embed';

  const focusedCount = Array.isArray(payload.focusedItems)
    ? payload.focusedItems.length
    : Array.isArray(payload.focusedPaths)
      ? payload.focusedPaths.length
      : 0;

  if (focusedCount === 1 && !payload.health && payload.layout !== 'deck') {
    return 'embed';
  }
  if (payload.layout === 'inline' || payload.layout === 'compact') {
    return 'inline';
  }
  if (focusedCount > 1 && !payload.health) {
    return 'inline';
  }
  return 'studio';
}

function applyStatePayload(payload, { fromToolResult = false } = {}) {
  if (!payload || typeof payload !== 'object') return;
  state.hydrated = true;
  state.lastSyncAt = Date.now();

  if (typeof payload.version === 'string' && payload.version.trim()) {
    state.version = payload.version.trim();
  }
  if (payload.settings && typeof payload.settings === 'object') {
    state.settings = { ...DEFAULT_SETTINGS, ...payload.settings };
  }
  if (payload.metrics && typeof payload.metrics === 'object') {
    state.metrics = {
      ...DEFAULT_METRICS,
      ...payload.metrics,
      recent_events: Array.isArray(payload.metrics.recent_events)
        ? payload.metrics.recent_events
        : [],
    };
  }
  if (Array.isArray(payload.files)) {
    state.files = payload.files;
  }
  if (payload.health && typeof payload.health === 'object') {
    state.health = payload.health;
    if (
      typeof payload.health.runtime_env?.version === 'string' &&
      payload.health.runtime_env.version.trim()
    ) {
      state.version = payload.health.runtime_env.version.trim();
    }
  }
  const nextUpdateStatus = extractUpdateStatus(payload);
  if (nextUpdateStatus) {
    const prevLatest = state.updateStatus?.latest_version || '';
    state.updateStatus = nextUpdateStatus;
    if (
      nextUpdateStatus.update_available &&
      nextUpdateStatus.latest_version &&
      nextUpdateStatus.latest_version !== prevLatest
    ) {
      state.updateBannerDismissed = false;
    }
  }
  if (typeof payload.layout === 'string') {
    state.layout = payload.layout;
  }

  if (fromToolResult) {
    state.surfaceMode = inferSurfaceMode(payload);
    state.pendingInlineExecKey = '';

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
      return fresh
        ? {
            ...fresh,
            title: item.title || fresh.title,
            role: item.role || fresh.role,
            group: item.group || fresh.group,
          }
        : item;
    });
  }

  renderAll();
}

function expandToStudio(targetTab = 'files') {
  state.surfaceMode = 'studio';
  state.pendingInlineExecKey = '';
  if (['toggles', 'files', 'audit'].includes(targetTab)) {
    state.activeTab = targetTab;
  }
  renderAll();
  if (state.connected) {
    if (!state.health) {
      refreshState({ includeHealth: true, silent: true });
    } else {
      maybeAutoRefresh('expand', { includeHealth: false, minAgeMs: 3000 });
    }
  }
}

function switchTab(tabId) {
  if (!['toggles', 'files', 'audit'].includes(tabId)) return;
  state.activeTab = tabId;
  renderTabs();
  if (!state.connected) return;
  if (tabId === 'audit' && !state.health && !state.healthLoading) {
    refreshState({ includeHealth: true, silent: true });
    return;
  }
  maybeAutoRefresh('tab', { includeHealth: tabId === 'audit', minAgeMs: 3000 });
}

function maybeAutoRefresh(_reason, { includeHealth = false, minAgeMs = 3000 } = {}) {
  if (!state.connected || state.refreshInFlight) return;
  const elapsed = Date.now() - state.lastSyncAt;
  if (elapsed < Math.max(3000, minAgeMs)) return;
  refreshState({ includeHealth, silent: true });
}

async function refreshState({ includeHealth = true, silent = false } = {}) {
  if (!state.connected) return;
  if (state.refreshInFlight && silent) return;
  state.refreshInFlight = true;
  if (includeHealth) state.healthLoading = true;
  if (!silent) setLoading(true, 'Обновление данных...');
  try {
    const { data } = await callServerTool('app_get_state', {
      include_health: includeHealth,
    });
    applyStatePayload(data, { fromToolResult: false });
    if (!silent) showToast('Данные обновлены', 'success', 1800);
  } catch (err) {
    if (!silent) {
      showToast(`Ошибка обновления: ${err.message}`, 'danger');
    }
  } finally {
    state.refreshInFlight = false;
    if (includeHealth) state.healthLoading = false;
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
    state.lastSyncAt = Date.now();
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
      if (state.surfaceMode === 'embed' || state.surfaceMode === 'inline') {
        state.pendingInlineExecKey = getItemKey(item);
        renderFilesSurfaces();
      } else {
        openExecModal(item);
      }
      return data;
    }

    if (data.ok === false) {
      showToast(data.message || 'Действие отклонено', 'warning', 3400);
      return data;
    }

    if (triggerBtn && iconName) {
      flashButtonCheck(triggerBtn, iconName, 1400);
    }

    if (action === 'run_script') {
      showToast(
        data.message || `Запущено: ${item?.name || item?.path || 'файл'}`,
        'success',
        2600
      );
    } else if (action === 'clear_unpinned' || action === 'remove') {
      showToast(data.message || 'Готово', 'success', 2000);
    }
    return data;
  } catch (err) {
    showToast(`Ошибка: ${err.message}`, 'danger', 3600);
    return { ok: false, message: err.message };
  }
}

async function handleRequestExecute(item, surface, triggerBtn = null) {
  if (!item) return;
  if (isUncPath(item.path)) {
    showToast('Сетевые UNC-пути заблокированы для запуска политикой безопасности', 'warning', 3600);
    return;
  }

  if (state.settings.safe_script_confirm === false) {
    state.pendingInlineExecKey = '';
    await runFileAction(item, 'run_script', { confirm_execute: true }, triggerBtn, 'play');
    return;
  }

  if (surface === 'embed' || surface === 'inline') {
    const key = getItemKey(item);
    state.pendingInlineExecKey = state.pendingInlineExecKey === key ? '' : key;
    renderFilesSurfaces();
    return;
  }

  openExecModal(item);
}

async function handleCopyPath(item, triggerBtn, { showCopyToast = false } = {}) {
  const pathText = item?.path || '';
  if (!pathText) return;
  let ok = false;
  if (state.connected) {
    try {
      const { data } = await callServerTool('app_file_action', {
        action: 'copy_path',
        path: pathText,
        file_id: item.id,
      });
      ok = data.ok !== false;
    } catch {
      ok = false;
    }
  }

  if (!ok) {
    ok = await copyTextFallback(pathText);
  }

  if (ok) {
    flashButtonCheck(triggerBtn, 'copy', 1400);
    if (showCopyToast) {
      showToast('Путь скопирован в буфер обмена', 'success', 1700);
    }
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
  if (!dom.btnExportPreset) return;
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
    if (dom.presetSubText) {
      dom.presetSubText.textContent = 'Сохранено в defaults/settings.preset.json';
    }
    showToast(data.message || 'Пресет сохранён для переноса на другой ПК', 'success', 2600);
    window.setTimeout(() => {
      dom.btnExportPreset?.classList.remove('btn-done');
      setIconUse(dom.exportPresetIcon, 'download');
    }, 1600);
  } catch (err) {
    showToast(`Ошибка экспорта пресета: ${err.message}`, 'danger');
  } finally {
    if (dom.btnExportPreset) dom.btnExportPreset.disabled = false;
  }
}

async function handleCheckUpdate() {
  if (state.updateChecking) return;
  state.updateChecking = true;
  renderUpdateUi();
  try {
    const { data } = await callServerTool('app_check_update', { force: true });
    const status = extractUpdateStatus(data) || data;
    state.updateStatus = status;
    state.lastSyncAt = Date.now();
    if (status?.update_available) {
      state.updateBannerDismissed = false;
      showToast(
        `Доступно обновление v${status.latest_version || ''}`.trim(),
        'info',
        3000
      );
    } else if (status?.offline) {
      showToast(status.message || 'Нет доступа к GitHub — проверка отложена', 'warning', 3200);
    } else if (status?.ok === false || status?.error) {
      showToast(status.message || status.error || 'Не удалось проверить обновления', 'warning', 3200);
    } else {
      showToast(
        status?.message || `Установлена актуальная версия v${state.version}`,
        'success',
        2400
      );
    }
  } catch (err) {
    showToast(`Ошибка проверки обновлений: ${err.message}`, 'danger', 3400);
  } finally {
    state.updateChecking = false;
    renderHeader();
    renderUpdateUi();
  }
}

async function handleApplyUpdate() {
  if (state.updateApplying) return;
  state.updateApplying = true;
  renderUpdateUi();
  try {
    const args = { confirm: true };
    if (state.updateStatus?.download_url) {
      args.download_url = state.updateStatus.download_url;
    }
    if (state.updateStatus?.expected_sha256) {
      args.expected_sha256 = state.updateStatus.expected_sha256;
    }
    const { data } = await callServerTool('app_apply_update', args);
    if (data.ok === false) {
      showToast(data.message || 'Не удалось установить обновление', 'danger', 4200);
      return;
    }
    const newVer = data.new_version || data.version || state.updateStatus?.latest_version;
    if (typeof newVer === 'string' && newVer.trim()) {
      state.version = newVer.trim();
    }
    state.updateStatus = {
      ...(state.updateStatus || {}),
      ...(extractUpdateStatus(data) || {}),
      current_version: state.version,
      latest_version: state.version,
      update_available: false,
      checked_at: new Date().toISOString(),
    };
    state.updateBannerDismissed = true;
    const msg =
      data.message ||
      (data.mcp_refreshed
        ? `Обновление v${state.version} установлено и применено`
        : `Обновление v${state.version} установлено — перезапустите MCP-сервер при необходимости`);
    showToast(msg, 'success', 4200);
    await refreshState({ includeHealth: true, silent: true });
  } catch (err) {
    showToast(`Ошибка установки обновления: ${err.message}`, 'danger', 4200);
  } finally {
    state.updateApplying = false;
    renderHeader();
    renderUpdateUi();
  }
}

function openExecModal(item) {
  if (!item || !dom.execModal) return;
  const isBin = isBinaryExecutable(item);
  state.pendingExecItem = item;
  if (dom.execModalTitle) {
    dom.execModalTitle.textContent = isBin
      ? 'Подтверждение запуска программы'
      : 'Подтверждение запуска скрипта';
  }
  if (dom.execModalText) {
    dom.execModalText.textContent = isBin
      ? 'Этот файл является исполняемой программой Windows (.exe/.msi). Подтвердите запуск, если доверяете источнику.'
      : 'Этот файл является исполняемым скриптом Windows. Для безопасного просмотра откройте код в редакторе либо подтвердите запуск явно.';
  }
  if (dom.execModalPath) {
    dom.execModalPath.textContent = item.path || item.name || '';
  }
  if (dom.btnExecEdit) {
    dom.btnExecEdit.classList.toggle('hidden', isBin);
  }
  dom.execModal.classList.add('open');
  // Safe default focus: never accidental execute on Enter.
  if (isBin) {
    dom.btnExecCancel?.focus();
  } else {
    dom.btnExecEdit?.focus();
  }
}

function closeExecModal() {
  state.pendingExecItem = null;
  dom.execModal?.classList.remove('open');
}

function getFileIconName(item) {
  if (isBinaryExecutable(item)) return 'app-window';
  if (isExecutableItem(item)) return 'terminal';
  const cat = String(item?.category || 'other').toLowerCase();
  switch (cat) {
    case 'code':
      return 'file-code';
    case 'document':
      return 'file-text';
    case 'script':
      return 'terminal';
    case 'executable':
      return 'app-window';
    case 'image':
      return 'image';
    case 'media':
      return 'film';
    case 'archive':
      return 'archive';
    case 'folder':
      return 'folder-open';
    default:
      return 'file';
  }
}

function getFileIconToneClass(item) {
  if (isExecutableItem(item)) return 'is-exec';
  const cat = String(item?.category || 'other').toLowerCase();
  switch (cat) {
    case 'folder':
      return 'is-folder';
    case 'code':
      return 'is-code';
    case 'document':
      return 'is-doc';
    case 'image':
    case 'media':
      return 'is-media';
    case 'archive':
      return 'is-archive';
    default:
      return '';
  }
}

function createActionButton({ icon, tip, cls = '', nativeTitle = false, onClick }) {
  const attrs = {
    type: 'button',
    className: `icon-btn${cls ? ` ${cls}` : ''}`,
    'aria-label': tip,
    onClick: (ev) => onClick(ev, btn),
  };
  if (nativeTitle) {
    attrs.title = tip;
  } else {
    attrs.dataset = { tip };
  }
  const btn = el('button', attrs, [createIcon(icon, 15)]);
  return btn;
}

function createPrimaryActionButton({ icon, label, title, cls = '', onClick }) {
  const btn = el(
    'button',
    {
      type: 'button',
      className: `btn-row-primary${cls ? ` ${cls}` : ''}`,
      title: title || label,
      'aria-label': title || label,
      onClick: (ev) => onClick(ev, btn),
    },
    [createIcon(icon, 14), el('span', { text: label })]
  );
  return btn;
}

function buildInlineConfirmBar(item) {
  const isBin = isBinaryExecutable(item);
  const displayName = item?.name || truncateMiddlePath(item?.path || '', 32) || 'файл';

  const confirmBtn = el(
    'button',
    {
      type: 'button',
      className: 'btn btn-xs btn-danger-solid',
      onClick: async () => {
        confirmBtn.disabled = true;
        try {
          await runFileAction(item, 'run_script', { confirm_execute: true });
        } finally {
          state.pendingInlineExecKey = '';
          renderFilesSurfaces();
        }
      },
    },
    [createIcon('play', 14), el('span', { text: 'Запустить' })]
  );

  const actionNodes = [confirmBtn];
  if (!isBin) {
    actionNodes.push(
      el(
        'button',
        {
          type: 'button',
          className: 'btn btn-xs',
          onClick: async () => {
            state.pendingInlineExecKey = '';
            renderFilesSurfaces();
            await runFileAction(item, 'edit');
          },
        },
        [createIcon('edit-3', 14), el('span', { text: 'Редактор' })]
      )
    );
  }
  actionNodes.push(
    el('button', {
      type: 'button',
      className: 'btn btn-xs btn-ghost',
      text: 'Отмена',
      onClick: () => {
        state.pendingInlineExecKey = '';
        renderFilesSurfaces();
      },
    })
  );

  return el(
    'div',
    {
      className: 'inline-confirm-bar',
      role: 'alertdialog',
      'aria-label': `Подтверждение запуска ${displayName}`,
    },
    [
      el('div', { className: 'inline-confirm-msg' }, [
        createIcon('alert-triangle', 14),
        el('span', { text: 'Запустить' }),
        el('span', { className: 'inline-confirm-name', text: displayName, title: item?.path || displayName }),
        el('span', { text: '?' }),
      ]),
      el('div', { className: 'inline-confirm-actions' }, actionNodes),
    ]
  );
}

function buildFileItem(item, { surface = 'studio', isFirstRow = false } = {}) {
  const isBinExec = isBinaryExecutable(item);
  const isExec = isExecutableItem(item);
  const isFolder = String(item?.category || '').toLowerCase() === 'folder';
  const isPinned = Boolean(item?.pinned);
  const isFocused = state.focusedPaths.has(normalizePathKey(item?.path));
  const itemKey = getItemKey(item);
  const isInlineConfirmOpen =
    Boolean(itemKey) &&
    state.pendingInlineExecKey === itemKey &&
    (surface === 'embed' || surface === 'inline');

  const rawName = item?.name || '';
  const rawTitle = typeof item?.title === 'string' ? item.title.trim() : '';
  const rawRole = typeof item?.role === 'string' ? item.role.trim() : '';
  const hasDistinctTitle = Boolean(rawTitle) && rawTitle.toLowerCase() !== rawName.toLowerCase();

  let copyBtnRef = null;

  const iconToneCls = getFileIconToneClass(item);
  const iconEl = el(
    'div',
    { className: `file-icon${iconToneCls ? ` ${iconToneCls}` : ''}`, 'aria-hidden': 'true' },
    [createIcon(getFileIconName(item), surface === 'embed' ? 18 : 16)]
  );

  // Line 1: title (+ subtle filename tag if distinct) or filename, plus compact ext tag if executable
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
    const extLabel = getItemExt(item).replace(/^\./, '') || (isBinExec ? 'exe' : 'script');
    line1Children.push(el('span', { className: 'exec-tag', text: extLabel }));
  }

  // Line 2: role + clickable copyable monospace path
  const compactMode = state.settings.compact_file_rows !== false;
  const maxPathLen = surface === 'embed' ? 54 : 44;
  const pathPreview = truncateMiddlePath(
    item?.parent_dir && rawRole ? item.parent_dir : item?.path || '',
    maxPathLen
  );

  const makeCopyablePathNode = (text, extraCls = '') =>
    el('span', {
      className: `file-path-mono${extraCls ? ` ${extraCls}` : ''}`,
      text,
      role: 'button',
      tabindex: '0',
      title: item?.path ? `Нажмите, чтобы скопировать путь: ${item.path}` : '',
      onClick: (ev) => {
        ev.stopPropagation();
        handleCopyPath(item, copyBtnRef, { showCopyToast: true });
      },
      onKeydown: (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          handleCopyPath(item, copyBtnRef, { showCopyToast: true });
        }
      },
    });

  const line2Children = [];
  if (rawRole) {
    line2Children.push(el('span', { className: 'file-role', text: rawRole }));
    if (pathPreview) {
      line2Children.push(el('span', { className: 'file-path-sep', text: ' \u00B7 ' }));
      line2Children.push(makeCopyablePathNode(pathPreview, 'file-path-suffix'));
    }
  } else {
    line2Children.push(
      makeCopyablePathNode(truncateMiddlePath(item?.path || '', surface === 'embed' ? 58 : 48))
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
    infoChildren.push(
      el('div', {
        className: 'file-path-expanded',
        text: item.path,
        role: 'button',
        tabindex: '0',
        title: `Нажмите, чтобы скопировать путь: ${item.path}`,
        onClick: (ev) => {
          ev.stopPropagation();
          handleCopyPath(item, copyBtnRef, { showCopyToast: true });
        },
        onKeydown: (ev) => {
          if (ev.key === 'Enter' || ev.key === ' ') {
            ev.preventDefault();
            handleCopyPath(item, copyBtnRef, { showCopyToast: true });
          }
        },
      })
    );
  }

  // Smart priority CTA + quiet secondary icon buttons
  const actions = [];
  const secondaryIcons = [];
  const useNativeTitle = surface === 'embed';

  if (isBinExec) {
    // Binary executable (.exe/.msi/.com/.scr/.lnk): prominent amber "Запустить", NEVER "Редактор"!
    actions.push(
      createPrimaryActionButton({
        icon: 'play',
        label: 'Запустить',
        title:
          state.settings.safe_script_confirm === false
            ? 'Запустить программу'
            : 'Запустить программу с подтверждением',
        cls: `btn-exec-primary is-exec${isInlineConfirmOpen ? ' is-active' : ''}`,
        onClick: (_e, btn) => handleRequestExecute(item, surface, btn),
      })
    );
    secondaryIcons.push(
      createActionButton({
        icon: 'folder-reveal',
        tip: 'Показать в Проводнике',
        nativeTitle: useNativeTitle,
        onClick: (_e, btn) => runFileAction(item, 'reveal', {}, btn, 'folder-reveal'),
      })
    );
  } else if (isExec) {
    // Text script (.bat/.cmd/.ps1/.vbs...): safe primary "Редактор" + amber "Запустить" icon
    actions.push(
      createPrimaryActionButton({
        icon: 'edit-3',
        label: 'Редактор',
        title: 'Открыть скрипт в редакторе',
        onClick: (_e, btn) => runFileAction(item, 'edit', {}, btn, 'edit-3'),
      })
    );
    secondaryIcons.push(
      createActionButton({
        icon: 'play',
        tip:
          state.settings.safe_script_confirm === false
            ? 'Запустить скрипт'
            : 'Запустить с подтверждением',
        cls: `is-warn${isInlineConfirmOpen ? ' is-active' : ''}`,
        nativeTitle: useNativeTitle,
        onClick: (_e, btn) => handleRequestExecute(item, surface, btn),
      }),
      createActionButton({
        icon: 'folder-reveal',
        tip: 'Показать в Проводнике',
        nativeTitle: useNativeTitle,
        onClick: (_e, btn) => runFileAction(item, 'reveal', {}, btn, 'folder-reveal'),
      })
    );
  } else if (isFolder) {
    actions.push(
      createPrimaryActionButton({
        icon: 'folder-reveal',
        label: 'Открыть папку',
        title: 'Открыть папку в Проводнике',
        onClick: (_e, btn) => runFileAction(item, 'open_folder', {}, btn, 'folder-reveal'),
      })
    );
  } else {
    // Regular file (doc/code/media/archive)
    actions.push(
      createPrimaryActionButton({
        icon: 'external-link',
        label: 'Открыть',
        title: 'Открыть в приложении по умолчанию',
        onClick: (_e, btn) => runFileAction(item, 'open_default', {}, btn, 'external-link'),
      })
    );
    secondaryIcons.push(
      createActionButton({
        icon: 'folder-reveal',
        tip: 'Показать в Проводнике',
        nativeTitle: useNativeTitle,
        onClick: (_e, btn) => runFileAction(item, 'reveal', {}, btn, 'folder-reveal'),
      })
    );
  }

  copyBtnRef = createActionButton({
    icon: 'copy',
    tip: 'Копировать путь',
    nativeTitle: useNativeTitle,
    onClick: (_e, btn) => handleCopyPath(item, btn),
  });
  secondaryIcons.push(copyBtnRef);

  if (!isFolder && !isBinExec && item?.preview_supported) {
    secondaryIcons.push(
      createActionButton({
        icon: 'eye',
        tip: 'Превью в Antigravity',
        cls: surface === 'studio' ? 'act-narrow-hide' : '',
        nativeTitle: useNativeTitle,
        onClick: (_e, btn) => handlePreviewFile(item, btn),
      })
    );
  }

  const trailingNodes = [];
  if (surface === 'embed') {
    trailingNodes.push(
      el('span', { className: 'action-sep', 'aria-hidden': 'true' }),
      createActionButton({
        icon: 'panel-right',
        tip: 'Открыть Harness Studio',
        cls: 'act-studio',
        nativeTitle: true,
        onClick: () => expandToStudio('files'),
      })
    );
  } else if (surface === 'studio') {
    secondaryIcons.push(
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

  // Edge-safe tooltip placement for secondary icon buttons (inline/studio)
  if (!useNativeTitle) {
    if (isFirstRow) {
      secondaryIcons.forEach((btn) => btn.classList.add('tip-below'));
    }
    if (secondaryIcons.length > 0) {
      secondaryIcons[secondaryIcons.length - 1].classList.add('tip-end');
    }
  }

  const rowNode = el(
    'div',
    {
      className: `file-row${isFocused && surface === 'studio' ? ' focused' : ''}${isPinned ? ' pinned' : ''}${surface === 'embed' ? ' is-embed' : ''}`,
    },
    [
      iconEl,
      el('div', { className: 'file-main' }, infoChildren),
      el('div', { className: 'file-actions' }, [...actions, ...secondaryIcons, ...trailingNodes]),
    ]
  );

  const wrapChildren = [rowNode];
  if (isInlineConfirmOpen) {
    wrapChildren.push(buildInlineConfirmBar(item));
  }

  return el(
    'div',
    {
      className: `file-item-wrap${isInlineConfirmOpen ? ' has-confirm' : ''}`,
    },
    wrapChildren
  );
}

function renderGroupedFileList(container, items, { surface = 'studio', enableGroups = true } = {}) {
  if (!container) return;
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

  const distinctGroups = new Set(
    items.map((it) => (typeof it?.group === 'string' ? it.group.trim() : '')).filter(Boolean)
  );
  const useGroups = enableGroups && distinctGroups.size >= 2;

  let rowIdx = 0;
  if (!useGroups) {
    for (const item of items) {
      container.appendChild(buildFileItem(item, { surface, isFirstRow: rowIdx === 0 }));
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
      container.appendChild(buildFileItem(item, { surface, isFirstRow: rowIdx === 0 }));
      rowIdx += 1;
    }
  }
}

// === RENDERERS ===
function renderSurfaceMode() {
  if (!dom.appRoot) return;
  const mode =
    state.surfaceMode === 'embed' || state.surfaceMode === 'inline'
      ? state.surfaceMode
      : 'studio';
  dom.appRoot.dataset.surface = mode;
}

function renderLastSync() {
  if (!dom.lastSyncLabel) return;
  if (state.lastSyncAt > 0) {
    const clock = formatClockTime(state.lastSyncAt);
    dom.lastSyncLabel.textContent = clock ? `Обновлено ${clock}` : 'Синхронизировано';
  } else {
    dom.lastSyncLabel.textContent = '';
  }
}

function renderHeader() {
  const mode = state.settings.anti_sycophancy_mode || 'balanced';
  if (dom.versionBadge) {
    dom.versionBadge.textContent = `v${state.version || APP_VERSION}`;
  }
  if (dom.modeBadge) {
    dom.modeBadge.dataset.tone = mode;
  }
  if (dom.modeBadgeText) {
    dom.modeBadgeText.textContent = MODE_LABELS[mode] || mode;
  }
  renderLastSync();
}

function renderUpdateUi() {
  const u = state.updateStatus;
  const currentVer = u?.current_version || state.version || APP_VERSION;
  const latestVer = u?.latest_version || '';
  const hasUpdate = Boolean(u?.update_available && latestVer);

  // Studio top update banner
  if (dom.updateBanner) {
    const showBanner = hasUpdate && !state.updateBannerDismissed;
    dom.updateBanner.classList.toggle('hidden', !showBanner);
    if (showBanner && dom.updateBannerText) {
      dom.updateBannerText.textContent = `Доступно обновление v${latestVer} (установлена v${currentVer})`;
    }
  }
  if (dom.btnApplyUpdateBanner) {
    dom.btnApplyUpdateBanner.disabled = state.updateApplying || state.updateChecking;
    const span = dom.btnApplyUpdateBanner.querySelector('span');
    if (span) {
      span.textContent = state.updateApplying ? 'Установка...' : 'Обновить';
    } else {
      dom.btnApplyUpdateBanner.textContent = state.updateApplying ? 'Установка...' : 'Обновить';
    }
  }

  // Tab 1 Updates card controls
  if (dom.updateVersionText) {
    dom.updateVersionText.textContent = hasUpdate
      ? `v${currentVer} \u2192 v${latestVer}`
      : `Версия v${currentVer}`;
  }
  if (dom.updateStatusBadge) {
    if (state.updateApplying) {
      dom.updateStatusBadge.textContent = 'Установка...';
      dom.updateStatusBadge.className = 'badge badge-info';
    } else if (state.updateChecking) {
      dom.updateStatusBadge.textContent = 'Проверка...';
      dom.updateStatusBadge.className = 'badge badge-info';
    } else if (hasUpdate) {
      dom.updateStatusBadge.textContent = `Новая v${latestVer}`;
      dom.updateStatusBadge.className = 'badge badge-warn';
    } else if (u?.offline) {
      dom.updateStatusBadge.textContent = 'Офлайн';
      dom.updateStatusBadge.className = 'badge';
    } else if (u?.error || u?.ok === false) {
      dom.updateStatusBadge.textContent = 'Ошибка';
      dom.updateStatusBadge.className = 'badge badge-danger';
    } else if (u?.checked_at) {
      dom.updateStatusBadge.textContent = 'Актуальна';
      dom.updateStatusBadge.className = 'badge badge-success';
    } else {
      dom.updateStatusBadge.textContent = 'GitHub';
      dom.updateStatusBadge.className = 'badge';
    }
  }
  if (dom.updateSubText) {
    if (state.updateApplying) {
      dom.updateSubText.textContent =
        'Загрузка релиза, проверка SHA-256 и безопасное обновление файлов...';
    } else if (state.updateChecking) {
      dom.updateSubText.textContent = 'Запрос последнего релиза на GitHub...';
    } else if (hasUpdate) {
      const checkedPart = u?.checked_at ? `Проверено: ${formatDateTime(u.checked_at)}` : '';
      const notes =
        typeof u?.changelog === 'string' && u.changelog.trim()
          ? u.changelog.trim().split(/\r?\n/)[0].slice(0, 90)
          : '';
      dom.updateSubText.textContent = notes || checkedPart || 'Готово к установке в 1 клик с авто-бэкапом.';
    } else if (u?.offline) {
      dom.updateSubText.textContent =
        u.message || 'Нет подключения к GitHub — повторная проверка выполнится позже.';
    } else if (u?.error || u?.ok === false) {
      dom.updateSubText.textContent = u.message || u.error || 'Не удалось получить данные о релизах.';
    } else if (u?.checked_at) {
      dom.updateSubText.textContent = `Проверено: ${formatDateTime(u.checked_at)} \u00B7 github.com/rozetkaaaa/agy-harness-kit`;
    } else {
      dom.updateSubText.textContent = 'Автообновление с проверкой SHA-256 и откатом при ошибке.';
    }
  }
  if (dom.btnCheckUpdate) {
    dom.btnCheckUpdate.disabled = state.updateChecking || state.updateApplying;
    const span = dom.btnCheckUpdate.querySelector('span');
    if (span) {
      span.textContent = state.updateChecking ? 'Проверка...' : 'Проверить';
    }
  }
  if (dom.btnApplyUpdate) {
    dom.btnApplyUpdate.classList.toggle('hidden', !hasUpdate);
    dom.btnApplyUpdate.disabled = state.updateApplying || state.updateChecking;
    const span = dom.btnApplyUpdate.querySelector('span');
    if (span) {
      span.textContent = state.updateApplying ? 'Установка...' : `Установить v${latestVer}`;
    } else {
      dom.btnApplyUpdate.textContent = state.updateApplying ? 'Установка...' : 'Установить';
    }
  }
}

function renderTabs() {
  for (const btn of dom.tabButtons) {
    const isActive = btn.dataset.tab === state.activeTab;
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-selected', String(isActive));
  }
  for (const [tabId, panel] of Object.entries(dom.panels)) {
    if (panel) panel.classList.toggle('active', tabId === state.activeTab);
  }
  if (dom.filesCountBadge) {
    dom.filesCountBadge.textContent = String(state.files.length);
  }

  let healthLevel = 'ok';
  if (state.health) {
    const limit = Number(state.health.rules_budget_limit) || 20000;
    const est = Number(state.health.rules_estimated_tokens) || 0;
    const ratio = limit > 0 ? est / limit : 0;
    const hasHigh =
      Array.isArray(state.health.recommendations) &&
      state.health.recommendations.some((r) => r && r.priority === 'high');
    const env = state.health.runtime_env;
    const envBad =
      env && (env.plugin_data_writable === false || env.shared_state_ok === false);
    if (ratio >= 0.9 || hasHigh || envBad) healthLevel = 'danger';
    else if (ratio >= 0.7 || (state.health.recommendations?.length || 0) > 0) healthLevel = 'warn';
  }
  if (dom.healthTabDot) {
    dom.healthTabDot.dataset.level = healthLevel;
  }
}

function buildToggleRow(def) {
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

  return el('div', { className: 'toggle-row' }, [
    el('div', { className: 'toggle-left' }, [
      el(
        'span',
        {
          className: 'toggle-ic-tile',
          dataset: { tone: def.tone || 'slate' },
          'aria-hidden': 'true',
        },
        [createIcon(def.icon || 'sliders-duo', 16)]
      ),
      el('div', { className: 'toggle-copy toggle-meta' }, [
        el('label', { className: 'toggle-title toggle-label', for: inputId, text: def.label }),
        el('span', { className: 'toggle-help', text: def.help }),
      ]),
    ]),
    el('label', { className: 'switch', title: def.label }, [
      checkbox,
      el('span', { className: 'switch-track' }),
    ]),
  ]);
}

function renderRecentEvents() {
  const events = Array.isArray(state.metrics.recent_events) ? state.metrics.recent_events : [];

  if (dom.recentEventsToggle) {
    dom.recentEventsToggle.setAttribute('aria-expanded', String(state.recentEventsOpen));
    dom.recentEventsToggle.classList.toggle('is-open', state.recentEventsOpen);
    const labelSpan =
      dom.recentEventsToggle.querySelector('.events-disclosure-left > span') ||
      dom.recentEventsToggle.querySelector('span:last-of-type');
    const labelText = `Журнал последних событий (${events.length})`;
    if (labelSpan) {
      labelSpan.textContent = labelText;
    } else {
      dom.recentEventsToggle.textContent = labelText;
    }
  }

  if (dom.recentEventsWrap) {
    dom.recentEventsWrap.classList.toggle('hidden', !state.recentEventsOpen);
  }

  if (!dom.recentEventsList) return;
  dom.recentEventsList.replaceChildren();

  if (events.length === 0) {
    dom.recentEventsList.appendChild(
      el('div', { className: 'event-row' }, [
        el('span', {
          className: 'audit-mono',
          text: 'Событий аудита пока нет — счётчики обновятся после ответов агента.',
        }),
      ])
    );
    return;
  }

  for (const ev of events.slice(0, 15)) {
    if (!ev || typeof ev !== 'object') continue;
    const kindInfo = EVENT_KIND_META[ev.kind] || {
      label: String(ev.kind || 'событие'),
      tone: 'info',
    };
    const chips = [];
    if (ev.severity && SEVERITY_LABELS[ev.severity]) {
      chips.push(SEVERITY_LABELS[ev.severity]);
    }
    const signals = Array.isArray(ev.signals)
      ? ev.signals.map(humanizeSignal).filter(Boolean).slice(0, 2)
      : [];
    for (const sig of signals) {
      chips.push(sig);
    }
    if (chips.length === 0 && ev.mode && MODE_LABELS[ev.mode]) {
      chips.push(MODE_LABELS[ev.mode]);
    }

    const leftChildren = [
      el('span', { className: 'event-dot', dataset: { tone: kindInfo.tone } }),
      el('span', { className: 'event-kind', text: kindInfo.label }),
    ];
    if (chips.length > 0) {
      leftChildren.push(
        el(
          'div',
          { className: 'event-signals' },
          chips.map((c) => el('span', { className: 'event-chip', text: c, title: c }))
        )
      );
    }

    dom.recentEventsList.appendChild(
      el('div', { className: 'event-row' }, [
        el('div', { className: 'event-left' }, leftChildren),
        el('span', { className: 'event-ts', text: formatEventTime(ev.ts) }),
      ])
    );
  }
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

  if (dom.modeHint) {
    dom.modeHint.textContent = MODE_HINTS[mode] || MODE_HINTS.balanced;
  }
  if (dom.settingsUpdatedAt) {
    dom.settingsUpdatedAt.textContent = state.settings.updated_at
      ? formatDateTime(state.settings.updated_at)
      : 'Автосохранение';
  }

  // Prioritized Live Telemetry KPIs (Phosphor Duotone head + display tabular numerals w/ smart zero muting)
  if (dom.metricsGrid) {
    dom.metricsGrid.replaceChildren();
    for (const pill of TELEMETRY_PILLS) {
      const numVal = Number(state.metrics[pill.key]) || 0;
      const isZero = numVal === 0;
      const hasAlert = !isZero && (pill.tone === 'danger' || pill.tone === 'warn');
      const teleIcon = createIcon(pill.icon || 'activity', 14, 'tele-ic');
      if (!isZero && pill.tone) {
        teleIcon.dataset.tone = pill.tone;
      }
      dom.metricsGrid.appendChild(
        el(
          'div',
          {
            className: `tele-cell${hasAlert ? ' has-alert' : ''}`,
            dataset: { tone: !isZero ? pill.tone : '' },
          },
          [
            el(
              'div',
              {
                className: 'tele-head',
                dataset: { tone: !isZero ? pill.tone : '' },
              },
              [
                teleIcon,
                el('span', { className: 'tele-label', text: pill.label }),
              ]
            ),
            el('div', {
              className: `tele-val${isZero ? ' is-zero' : ''}${hasAlert ? ' has-alert' : ''}`,
              dataset: { tone: !isZero ? pill.tone : '' },
              text: formatNumber(numVal),
            }),
          ]
        )
      );
    }
  }

  const warnings =
    (Number(state.metrics.sycophancy_warnings) || 0) +
    (Number(state.metrics.contrarianism_warnings) || 0);
  const blocked = Number(state.metrics.unverified_edits_blocked) || 0;
  const filesTracked = Number(state.metrics.files_tracked) || 0;

  if (dom.metricsExtra) {
    dom.metricsExtra.textContent = `Предупреждения: ${formatNumber(warnings)} \u00B7 Правок остановлено: ${formatNumber(blocked)} \u00B7 Файлов: ${formatNumber(filesTracked)}`;
  }
  if (dom.metricsLastEvent) {
    dom.metricsLastEvent.textContent = state.metrics.last_event_at
      ? `Событие: ${formatDateTime(state.metrics.last_event_at)}`
      : 'Событий пока не было';
  }

  renderRecentEvents();

  // Split Core vs Advanced toggles (with legacy fallback)
  if (dom.toggleListCore) {
    dom.toggleListCore.replaceChildren();
    for (const def of CORE_TOGGLES) {
      dom.toggleListCore.appendChild(buildToggleRow(def));
    }
  }
  if (dom.toggleListAdvanced) {
    dom.toggleListAdvanced.replaceChildren();
    for (const def of ADVANCED_TOGGLES) {
      dom.toggleListAdvanced.appendChild(buildToggleRow(def));
    }
  }
  if (!dom.toggleListCore && dom.toggleListLegacy) {
    dom.toggleListLegacy.replaceChildren();
    dom.toggleListLegacy.appendChild(el('div', { className: 'group-subhead', text: 'Основные' }));
    for (const def of CORE_TOGGLES) {
      dom.toggleListLegacy.appendChild(buildToggleRow(def));
    }
    dom.toggleListLegacy.appendChild(
      el('div', { className: 'group-subhead', text: 'Дополнительные' })
    );
    for (const def of ADVANCED_TOGGLES) {
      dom.toggleListLegacy.appendChild(buildToggleRow(def));
    }
  }

  renderUpdateUi();
}

function matchesCategory(item, filterCat) {
  if (filterCat === 'all') return true;
  const cat = String(item?.category || 'other').toLowerCase();
  if (filterCat === 'media') return cat === 'media' || cat === 'image';
  if (filterCat === 'script') {
    return cat === 'script' || cat === 'executable' || isExecutableItem(item);
  }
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
  // 1. Frameless single-file Embed surface
  if (dom.embedFileSlot) {
    const embedItem = state.focusedItems[0] || state.files[0] || null;
    dom.embedFileSlot.replaceChildren();
    if (embedItem) {
      dom.embedFileSlot.appendChild(
        buildFileItem(embedItem, { surface: 'embed', isFirstRow: true })
      );
    } else {
      dom.embedFileSlot.appendChild(
        el('div', { className: 'empty-state', text: 'Файл не передан.' })
      );
    }
  }

  // 2. Inline multi-file surface (present_files with 2+ items)
  const inlineItems =
    state.focusedItems.length > 0 ? state.focusedItems : state.files.slice(0, 6);
  if (dom.inlineTitle) {
    dom.inlineTitle.textContent = state.focusTitle || 'Файлы ответа';
  }
  if (dom.inlineCountBadge) {
    dom.inlineCountBadge.textContent = String(inlineItems.length);
  }
  renderGroupedFileList(dom.inlineFileList, inlineItems, {
    surface: 'inline',
    enableGroups: true,
  });

  // 3. Studio Files tab
  const hasFocus = state.focusedPaths.size > 0;
  if (dom.focusBanner) {
    dom.focusBanner.classList.toggle('hidden', !hasFocus);
  }
  if (hasFocus) {
    const titlePart = state.focusTitle ? `«${state.focusTitle}»` : 'текущего ответа';
    if (dom.focusBannerText) {
      dom.focusBannerText.textContent = state.showFocusedOnly
        ? `Файлы из ${titlePart} (${state.focusedPaths.size})`
        : `Весь список (выделены файлы из ${titlePart})`;
    }
    if (dom.btnToggleFocusOnly) {
      dom.btnToggleFocusOnly.textContent = state.showFocusedOnly
        ? 'Показать все'
        : 'Только из ответа';
    }
  }

  for (const chip of dom.categoryChips) {
    chip.classList.toggle('active', chip.dataset.cat === state.categoryFilter);
  }

  if (dom.addFileForm) {
    dom.addFileForm.classList.toggle('hidden', !state.addDrawerOpen);
  }
  if (dom.btnToggleAddDrawer) {
    dom.btnToggleAddDrawer.setAttribute('aria-expanded', String(state.addDrawerOpen));
  }

  renderGroupedFileList(dom.fileList, getVisibleStudioFiles(), {
    surface: 'studio',
    enableGroups: false,
  });
}

function renderRuntimeEnv(env) {
  if (!dom.runtimeEnvBox) return;
  dom.runtimeEnvBox.replaceChildren();

  if (!env || typeof env !== 'object') {
    dom.runtimeEnvBox.appendChild(
      el('div', { className: 'audit-row' }, [
        el('span', {
          className: 'audit-mono',
          text: 'Нажмите «Обновить» для диагностики среды и Antigravity Clone.',
        }),
      ])
    );
    return;
  }

  const isClone = Boolean(env.running_as_clone) || env.mode === 'clone';
  const ver = env.version || state.version || APP_VERSION;
  const dataWritable = env.plugin_data_writable !== false;
  const sharedOk = env.shared_state_ok !== false;
  const dataIsJunction = Boolean(env.plugin_data_is_junction);
  const rootIsJunction = Boolean(env.plugin_root_is_junction);
  const dataPath = env.plugin_data_real || env.plugin_data_dir || '';
  const rootPath = env.plugin_root_real || env.plugin_root || '';

  dom.runtimeEnvBox.appendChild(
    el('div', { className: 'runtime-summary-bar' }, [
      el('div', { className: 'audit-left' }, [
        el('span', {
          className: 'audit-primary',
          text: isClone ? 'Запущено в Antigravity Clone' : 'Основной экземпляр Antigravity',
        }),
        el('span', {
          className: 'audit-mono',
          text: `Harness Kit v${ver} \u00B7 ${rootIsJunction ? 'plugin_root: Junction' : 'plugin_root: прямой'}`,
        }),
      ]),
      el('div', { className: 'caps-group' }, [
        el('span', {
          className: `badge ${isClone ? 'badge-info' : 'badge-success'}`,
          text: isClone ? 'Clone' : 'Main',
        }),
        el('span', {
          className: `badge ${dataWritable && sharedOk ? 'badge-success' : 'badge-danger'}`,
          text: dataWritable && sharedOk ? 'Состояние OK' : 'Ошибка записи',
        }),
      ]),
    ])
  );

  dom.runtimeEnvBox.appendChild(
    el('div', { className: 'runtime-kv-grid' }, [
      el('div', { className: 'runtime-kv' }, [
        el('span', { className: 'runtime-kv-label', text: 'Общий plugin_data' }),
        el('span', {
          className: 'runtime-kv-val',
          text: dataIsJunction
            ? `NTFS Junction \u00B7 ${dataWritable ? 'доступен' : 'только чтение'}`
            : `Локальный \u00B7 ${dataWritable ? 'доступен' : 'только чтение'}`,
        }),
      ]),
      el('div', { className: 'runtime-kv' }, [
        el('span', { className: 'runtime-kv-label', text: 'Автообновление' }),
        el('span', {
          className: 'runtime-kv-val',
          text: state.settings.auto_check_updates
            ? 'GitHub Releases \u00B7 автопроверка вкл'
            : 'GitHub Releases \u00B7 вручную',
        }),
      ]),
      el('div', { className: 'runtime-kv' }, [
        el('span', { className: 'runtime-kv-label', text: 'Каталог данных' }),
        el('span', {
          className: 'runtime-kv-mono',
          text: truncateMiddlePath(dataPath, 44) || '\u2014',
          title: dataPath,
        }),
      ]),
      el('div', { className: 'runtime-kv' }, [
        el('span', { className: 'runtime-kv-label', text: 'Каталог плагина' }),
        el('span', {
          className: 'runtime-kv-mono',
          text: truncateMiddlePath(rootPath, 44) || '\u2014',
          title: rootPath,
        }),
      ]),
    ])
  );
}

function renderAuditTab() {
  const h = state.health;
  if (!h) {
    if (dom.budgetNumbers) dom.budgetNumbers.textContent = '\u2014';
    if (dom.budgetStatusBadge) {
      dom.budgetStatusBadge.textContent = 'Нет данных';
      dom.budgetStatusBadge.className = 'badge';
    }
    if (dom.budgetProgressFill) dom.budgetProgressFill.style.width = '0%';
    if (dom.rulesFilesList) {
      dom.rulesFilesList.replaceChildren(
        el('div', {
          className: 'empty-state',
          text: 'Нажмите «Обновить», чтобы просканировать плагины Antigravity.',
        })
      );
    }
    renderRuntimeEnv(null);
    dom.healthKpiRow?.replaceChildren();
    dom.pluginsList?.replaceChildren();
    dom.recsList?.replaceChildren();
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

  if (dom.budgetNumbers) {
    dom.budgetNumbers.replaceChildren(
      document.createTextNode(`${formatNumber(est)} `),
      el('span', { text: `/ ${formatNumber(limit)} tok` })
    );
  }
  if (dom.budgetStatusBadge) {
    dom.budgetStatusBadge.textContent = statusText;
    dom.budgetStatusBadge.className = badgeClass;
  }
  dom.budgetProgressTrack?.setAttribute('aria-valuenow', String(pct));
  if (dom.budgetProgressFill) {
    dom.budgetProgressFill.style.width = `${pct}%`;
    dom.budgetProgressFill.dataset.level = level;
  }

  // Rules files breakdown
  const rulesFiles = Array.isArray(h.rules_files)
    ? [...h.rules_files].sort((a, b) => (Number(b.est_tokens) || 0) - (Number(a.est_tokens) || 0))
    : [];
  if (dom.rulesFilesList) {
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
  }

  // Runtime & Antigravity Clone integration card
  renderRuntimeEnv(h.runtime_env);

  // Plugins / hooks / MCP KPI row
  const plugins = Array.isArray(h.plugins) ? h.plugins : [];
  if (dom.healthKpiRow) {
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
  }

  if (dom.pluginsList) {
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
  }

  // Recommendations
  const recs = Array.isArray(h.recommendations) ? [...h.recommendations] : [];
  recs.sort((a, b) => {
    const oa = PRIORITY_META[a?.priority]?.order ?? 9;
    const ob = PRIORITY_META[b?.priority]?.order ?? 9;
    return oa - ob;
  });

  if (dom.recsList) {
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
dom.btnExpandStudio?.addEventListener('click', () => {
  expandToStudio('files');
});

for (const btn of dom.tabButtons) {
  btn.addEventListener('click', () => switchTab(btn.dataset.tab));
}

dom.btnRefreshTop?.addEventListener('click', () => {
  refreshState({ includeHealth: true, silent: false });
});

dom.btnApplyUpdateBanner?.addEventListener('click', handleApplyUpdate);
dom.btnDismissUpdate?.addEventListener('click', () => {
  state.updateBannerDismissed = true;
  renderUpdateUi();
});

dom.btnCheckUpdate?.addEventListener('click', handleCheckUpdate);
dom.btnApplyUpdate?.addEventListener('click', handleApplyUpdate);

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

dom.recentEventsToggle?.addEventListener('click', () => {
  state.recentEventsOpen = !state.recentEventsOpen;
  renderRecentEvents();
});

dom.btnResetMetrics?.addEventListener('click', async () => {
  dom.btnResetMetrics.disabled = true;
  try {
    const { data } = await callServerTool('app_reset_metrics', {});
    state.metrics =
      data.metrics && typeof data.metrics === 'object'
        ? {
            ...DEFAULT_METRICS,
            ...data.metrics,
            recent_events: Array.isArray(data.metrics.recent_events)
              ? data.metrics.recent_events
              : [],
          }
        : { ...DEFAULT_METRICS };
    state.lastSyncAt = Date.now();
    renderHeader();
    renderTogglesTab();
    showToast('Счётчики сброшены', 'success', 1800);
  } catch (err) {
    showToast(`Не удалось сбросить телеметрию: ${err.message}`, 'danger');
  } finally {
    if (dom.btnResetMetrics) dom.btnResetMetrics.disabled = false;
  }
});

dom.btnExportPreset?.addEventListener('click', handleExportPreset);

dom.btnToggleFocusOnly?.addEventListener('click', () => {
  state.showFocusedOnly = !state.showFocusedOnly;
  renderFilesSurfaces();
});

dom.btnToggleAddDrawer?.addEventListener('click', () => {
  state.addDrawerOpen = !state.addDrawerOpen;
  renderFilesSurfaces();
  if (state.addDrawerOpen) {
    dom.addPathInput?.focus();
  }
});

dom.btnClearUnpinned?.addEventListener('click', async () => {
  dom.btnClearUnpinned.disabled = true;
  try {
    await runFileAction(null, 'clear_unpinned');
  } finally {
    if (dom.btnClearUnpinned) dom.btnClearUnpinned.disabled = false;
  }
});

dom.addFileForm?.addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const raw = dom.addPathInput?.value.trim() || '';
  if (!raw) {
    showToast('Введите путь Windows или file:/// URI', 'warning');
    dom.addPathInput?.focus();
    return;
  }
  if (dom.btnAddPath) dom.btnAddPath.disabled = true;
  try {
    const { data } = await callServerTool('app_add_file', { path: raw });
    if (Array.isArray(data.files)) {
      state.files = data.files;
    }
    if (data.ok === false) {
      showToast(data.message || 'Не удалось добавить путь', 'warning');
    } else {
      if (dom.addPathInput) dom.addPathInput.value = '';
      state.showFocusedOnly = false;
      state.addDrawerOpen = false;
      renderFilesSurfaces();
      renderTabs();
      showToast(data.message || 'Файл добавлен в File Deck', 'success', 2000);
    }
  } catch (err) {
    showToast(`Ошибка добавления: ${err.message}`, 'danger');
  } finally {
    if (dom.btnAddPath) dom.btnAddPath.disabled = false;
  }
});

dom.fileSearchInput?.addEventListener('input', (ev) => {
  state.searchQuery = ev.target.value || '';
  renderFilesSurfaces();
});

for (const chip of dom.categoryChips) {
  chip.addEventListener('click', () => {
    state.categoryFilter = chip.dataset.cat || 'all';
    renderFilesSurfaces();
  });
}

dom.btnRefreshHealth?.addEventListener('click', () => {
  refreshState({ includeHealth: true, silent: false });
});

// Modal & Escape listeners
dom.btnExecClose?.addEventListener('click', closeExecModal);
dom.btnExecCancel?.addEventListener('click', closeExecModal);
dom.execModal?.addEventListener('click', (ev) => {
  if (ev.target === dom.execModal) closeExecModal();
});
document.addEventListener('keydown', (ev) => {
  if (ev.key !== 'Escape') return;
  if (dom.execModal?.classList.contains('open')) {
    closeExecModal();
  } else if (state.pendingInlineExecKey) {
    state.pendingInlineExecKey = '';
    renderFilesSurfaces();
  }
});
dom.btnExecEdit?.addEventListener('click', async () => {
  const item = state.pendingExecItem;
  closeExecModal();
  if (item && !isBinaryExecutable(item)) {
    await runFileAction(item, 'edit');
  }
});
dom.btnExecConfirm?.addEventListener('click', async () => {
  const item = state.pendingExecItem;
  closeExecModal();
  if (item) {
    await runFileAction(item, 'run_script', { confirm_execute: true });
  }
});

// === LIVE AUTO-REFRESH (DEBOUNCED >= 3s + 15s STUDIO INTERVAL) ===
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && state.connected) {
    maybeAutoRefresh('visibility', {
      includeHealth: state.surfaceMode === 'studio' && state.activeTab === 'audit',
      minAgeMs: 3000,
    });
  }
});

window.addEventListener('focus', () => {
  if (state.connected) {
    maybeAutoRefresh('focus', {
      includeHealth: state.surfaceMode === 'studio' && state.activeTab === 'audit',
      minAgeMs: 3000,
    });
  }
});

window.setInterval(() => {
  if (state.connected && state.surfaceMode === 'studio' && !document.hidden) {
    maybeAutoRefresh('interval', { includeHealth: false, minAgeMs: 12000 });
  }
}, 15000);

// === SEP-1865 LIFECYCLE HANDLERS (REGISTERED BEFORE app.connect()) ===
app.ontoolinput = ({ arguments: args } = {}) => {
  if (args && typeof args === 'object') {
    if (typeof args.tab === 'string' && ['toggles', 'files', 'audit'].includes(args.tab)) {
      state.surfaceMode = 'studio';
      state.activeTab = args.tab;
      renderAll();
    } else {
      const hasSinglePath = typeof args.path === 'string' && args.path.trim().length > 0;
      const itemsLen = Array.isArray(args.items) ? args.items.length : 0;
      const pathsLen = Array.isArray(args.paths) ? args.paths.length : 0;
      const totalCount = (hasSinglePath ? 1 : 0) + itemsLen + pathsLen;
      if (args.layout === 'deck') {
        state.surfaceMode = 'studio';
        state.activeTab = 'files';
        renderAll();
      } else if (args.layout === 'embed' || totalCount === 1) {
        state.surfaceMode = 'embed';
        state.activeTab = 'files';
        renderAll();
      } else if (totalCount > 1 || args.layout === 'inline' || args.layout === 'compact') {
        state.surfaceMode = 'inline';
        state.activeTab = 'files';
        renderAll();
      }
    }
  }
  if (state.surfaceMode === 'studio') {
    setLoading(true, 'Загрузка...');
  }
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
