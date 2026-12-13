import fs from 'node:fs';
import path from 'node:path';

/**
 * Locked Phosphor Icons sprite map (@phosphor-icons/core, MIT license).
 * 30 Duotone focal icons + 21 Regular dense action/toolbar icons = 51 symbols.
 */
export const PHOSPHOR_ICONS = Object.freeze([
  // Duotone weight (30): focal anchors, mode cards, toggle squircles, KPIs, file types, banners, runtime
  Object.freeze({ id: 'i-shield-check', weight: 'duotone', file: 'shield-check-duotone.svg' }),
  Object.freeze({ id: 'i-shield-alert', weight: 'duotone', file: 'shield-warning-duotone.svg' }),
  Object.freeze({ id: 'i-scale', weight: 'duotone', file: 'scales-duotone.svg' }),
  Object.freeze({ id: 'i-prohibit', weight: 'duotone', file: 'prohibit-duotone.svg' }),
  Object.freeze({ id: 'i-activity', weight: 'duotone', file: 'pulse-duotone.svg' }),
  Object.freeze({ id: 'i-search-duo', weight: 'duotone', file: 'magnifying-glass-duotone.svg' }),
  Object.freeze({ id: 'i-folders', weight: 'duotone', file: 'folders-duotone.svg' }),
  Object.freeze({ id: 'i-refresh-duo', weight: 'duotone', file: 'arrows-clockwise-duotone.svg' }),
  Object.freeze({ id: 'i-detective', weight: 'duotone', file: 'detective-duotone.svg' }),
  Object.freeze({ id: 'i-link-simple', weight: 'duotone', file: 'link-simple-duotone.svg' }),
  Object.freeze({ id: 'i-rows', weight: 'duotone', file: 'rows-duotone.svg' }),
  Object.freeze({ id: 'i-sliders-duo', weight: 'duotone', file: 'sliders-horizontal-duotone.svg' }),
  Object.freeze({ id: 'i-cloud-download', weight: 'duotone', file: 'cloud-arrow-down-duotone.svg' }),
  Object.freeze({ id: 'i-arrow-up-circle', weight: 'duotone', file: 'arrow-circle-up-duotone.svg' }),
  Object.freeze({ id: 'i-export-duo', weight: 'duotone', file: 'export-duotone.svg' }),
  Object.freeze({ id: 'i-cpu', weight: 'duotone', file: 'cpu-duotone.svg' }),
  Object.freeze({ id: 'i-clock', weight: 'duotone', file: 'clock-counter-clockwise-duotone.svg' }),
  Object.freeze({ id: 'i-check-circle', weight: 'duotone', file: 'check-circle-duotone.svg' }),
  Object.freeze({ id: 'i-alert-triangle', weight: 'duotone', file: 'warning-duotone.svg' }),
  Object.freeze({ id: 'i-sparkles', weight: 'duotone', file: 'sparkle-duotone.svg' }),
  Object.freeze({ id: 'i-folder', weight: 'duotone', file: 'folder-open-duotone.svg' }),
  Object.freeze({ id: 'i-folder-open', weight: 'duotone', file: 'folder-open-duotone.svg' }),
  Object.freeze({ id: 'i-file-text', weight: 'duotone', file: 'file-text-duotone.svg' }),
  Object.freeze({ id: 'i-file-code', weight: 'duotone', file: 'file-code-duotone.svg' }),
  Object.freeze({ id: 'i-file', weight: 'duotone', file: 'file-duotone.svg' }),
  Object.freeze({ id: 'i-terminal', weight: 'duotone', file: 'terminal-window-duotone.svg' }),
  Object.freeze({ id: 'i-app-window', weight: 'duotone', file: 'app-window-duotone.svg' }),
  Object.freeze({ id: 'i-image', weight: 'duotone', file: 'image-duotone.svg' }),
  Object.freeze({ id: 'i-film', weight: 'duotone', file: 'film-strip-duotone.svg' }),
  Object.freeze({ id: 'i-archive', weight: 'duotone', file: 'file-archive-duotone.svg' }),

  // Regular weight (21): dense row actions, tabs, toolbar & compact buttons
  Object.freeze({ id: 'i-sliders', weight: 'regular', file: 'sliders-horizontal.svg' }),
  Object.freeze({ id: 'i-tab-files', weight: 'regular', file: 'files.svg' }),
  Object.freeze({ id: 'i-tab-health', weight: 'regular', file: 'pulse.svg' }),
  Object.freeze({ id: 'i-external-link', weight: 'regular', file: 'arrow-square-out.svg' }),
  Object.freeze({ id: 'i-folder-reveal', weight: 'regular', file: 'folder-open.svg' }),
  Object.freeze({ id: 'i-copy', weight: 'regular', file: 'copy.svg' }),
  Object.freeze({ id: 'i-check', weight: 'regular', file: 'check.svg' }),
  Object.freeze({ id: 'i-eye', weight: 'regular', file: 'eye.svg' }),
  Object.freeze({ id: 'i-pin', weight: 'regular', file: 'push-pin.svg' }),
  Object.freeze({ id: 'i-trash-2', weight: 'regular', file: 'trash.svg' }),
  Object.freeze({ id: 'i-edit-3', weight: 'regular', file: 'pencil-simple.svg' }),
  Object.freeze({ id: 'i-play', weight: 'regular', file: 'play.svg' }),
  Object.freeze({ id: 'i-plus', weight: 'regular', file: 'plus.svg' }),
  Object.freeze({ id: 'i-x', weight: 'regular', file: 'x.svg' }),
  Object.freeze({ id: 'i-chevron-down', weight: 'regular', file: 'caret-down.svg' }),
  Object.freeze({ id: 'i-chevron-right', weight: 'regular', file: 'caret-right.svg' }),
  Object.freeze({ id: 'i-panel-right', weight: 'regular', file: 'sidebar-simple.svg' }),
  Object.freeze({ id: 'i-search', weight: 'regular', file: 'magnifying-glass.svg' }),
  Object.freeze({ id: 'i-refresh-cw', weight: 'regular', file: 'arrows-clockwise.svg' }),
  Object.freeze({ id: 'i-rotate-ccw', weight: 'regular', file: 'arrow-counter-clockwise.svg' }),
  Object.freeze({ id: 'i-download', weight: 'regular', file: 'download-simple.svg' }),
]);

export const PHOSPHOR_ICON_COUNT = PHOSPHOR_ICONS.length;

/**
 * Minimal locked subset of 25 Phosphor icon symbol IDs needed by the lightweight
 * chat card UI (`ui/dist/harness_card.html`). Every ID MUST exist in PHOSPHOR_ICONS.
 */
export const CARD_PHOSPHOR_ICON_IDS = Object.freeze([
  'i-app-window',
  'i-terminal',
  'i-file-code',
  'i-file-text',
  'i-image',
  'i-film',
  'i-archive',
  'i-folder-open',
  'i-folder',
  'i-file',
  'i-play',
  'i-edit-3',
  'i-external-link',
  'i-folder-reveal',
  'i-copy',
  'i-check',
  'i-eye',
  'i-panel-right',
  'i-alert-triangle',
  'i-shield-alert',
  'i-shield-check',
  'i-x',
  'i-search',
  'i-pin',
  'i-trash-2',
]);

export const CARD_PHOSPHOR_ICON_COUNT = CARD_PHOSPHOR_ICON_IDS.length;

const PHOSPHOR_BY_ID = new Map(PHOSPHOR_ICONS.map((entry) => [entry.id, entry]));

const CARD_PHOSPHOR_ICONS = Object.freeze(
  CARD_PHOSPHOR_ICON_IDS.map((id) => {
    const entry = PHOSPHOR_BY_ID.get(id);
    if (!entry) {
      throw new Error(`Unknown card Phosphor icon id: ${id}`);
    }
    return entry;
  })
);

const SVG_WRAPPER_RE = /^<svg\b[^>]*>([\s\S]*?)<\/svg>$/i;
const SVG_GEOMETRY_RE = /<(?:path|rect|circle|ellipse|line|polyline|polygon|g)\b/i;

function extractSvgInner(svgSource, label) {
  const cleaned = svgSource
    .replace(/^\uFEFF/, '')
    .replace(/<\?xml[\s\S]*?\?>/gi, '')
    .replace(/<!--[\s\S]*?-->/g, '')
    .trim();

  const match = cleaned.match(SVG_WRAPPER_RE);
  if (!match) {
    throw new Error(`Invalid Phosphor SVG wrapper in ${label}`);
  }

  const inner = match[1].replace(/>\s+</g, '><').trim();
  if (!inner || !SVG_GEOMETRY_RE.test(inner)) {
    throw new Error(`Empty or non-geometric Phosphor SVG inner content in ${label}`);
  }
  if (/<script\b|https?:\/\//i.test(inner)) {
    throw new Error(`Unexpected script or external URL inside Phosphor SVG: ${label}`);
  }
  return inner;
}

function compilePhosphorSprite(uiDir, entries, fnName) {
  if (!uiDir || typeof uiDir !== 'string') {
    throw new Error(`${fnName} requires a valid ui directory path`);
  }

  const assetsRoot = path.join(uiDir, 'node_modules', '@phosphor-icons', 'core', 'assets');
  if (!fs.existsSync(assetsRoot)) {
    throw new Error(
      `Missing @phosphor-icons/core assets directory: ${assetsRoot}. Run npm install in ui/.`
    );
  }

  const seenIds = new Set();
  const symbols = [];

  for (const entry of entries) {
    if (seenIds.has(entry.id)) {
      throw new Error(`Duplicate Phosphor symbol id: ${entry.id}`);
    }
    seenIds.add(entry.id);

    const relLabel = `${entry.weight}/${entry.file}`;
    const svgPath = path.join(assetsRoot, entry.weight, entry.file);
    if (!fs.existsSync(svgPath)) {
      throw new Error(`Missing Phosphor SVG asset for #${entry.id}: ${svgPath}`);
    }

    const rawSvg = fs.readFileSync(svgPath, 'utf8');
    const inner = extractSvgInner(rawSvg, `${entry.id} (${relLabel})`);
    symbols.push(`<symbol id="${entry.id}" viewBox="0 0 256 256" fill="currentColor">${inner}</symbol>`);
  }

  return `<svg class="svg-sprite" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><defs>${symbols.join('')}</defs></svg>`;
}

/**
 * Compile all 51 locked Phosphor SVG symbols (30 Duotone + 21 Regular)
 * from `<uiDir>/node_modules/@phosphor-icons/core/assets/` into an inline SVG sprite.
 */
export function buildPhosphorSprite(uiDir) {
  return compilePhosphorSprite(uiDir, PHOSPHOR_ICONS, 'buildPhosphorSprite(uiDir)');
}

/**
 * Compile the minimal 25-symbol card Phosphor SVG sprite
 * from `<uiDir>/node_modules/@phosphor-icons/core/assets/` for `harness_card.html`.
 */
export function buildCardPhosphorSprite(uiDir) {
  return compilePhosphorSprite(uiDir, CARD_PHOSPHOR_ICONS, 'buildCardPhosphorSprite(uiDir)');
}
