import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import * as esbuild from 'esbuild';
import { buildPhosphorSprite, PHOSPHOR_ICON_COUNT } from './src/icons.mjs';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const SRC_DIR = path.join(__dirname, 'src');
const DIST_DIR = path.join(__dirname, 'dist');
const ENTRY_FILE = path.join(SRC_DIR, 'app.js');
const TEMPLATE_FILE = path.join(SRC_DIR, 'template.html');
const TOKENS_FILE = path.join(SRC_DIR, 'tokens.css');
const STYLES_FILE = path.join(SRC_DIR, 'styles.css');
const ICONS_FILE = path.join(SRC_DIR, 'icons.mjs');
const OUT_FILE = path.join(DIST_DIR, 'harness_app.html');

const TOKENS_PLACEHOLDER = '<!-- INLINE_TOKENS_CSS -->';
const STYLES_PLACEHOLDER = '<!-- INLINE_STYLES_CSS -->';
const SPRITE_PLACEHOLDER = '<!-- INLINE_SVG_SPRITE -->';
const SCRIPT_PLACEHOLDER = '<!-- INLINE_APP_SCRIPT -->';

const MAX_RECOMMENDED_BYTES = 1024 * 1024; // 1 MiB
const MAX_AGY_LIMIT_BYTES = 10 * 1024 * 1024; // 10 MiB

// Strict zero-emoji policy across UI sources and final single-file bundle.
const EMOJI_RE = /[\p{Extended_Pictographic}\u25B6\u25C0\u2600-\u27BF]/gu;

function assertZeroEmojis(label, text) {
  const matches = text.match(EMOJI_RE);
  if (matches && matches.length > 0) {
    const uniq = Array.from(new Set(matches))
      .slice(0, 10)
      .map((ch) => `U+${ch.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')}`)
      .join(', ');
    throw new Error(`Zero-emoji policy violation in ${label}: found [${uniq}]`);
  }
}

function replaceRequiredPlaceholder(html, placeholder, replacement) {
  if (!html.includes(placeholder)) {
    throw new Error(`Template missing placeholder: ${placeholder}`);
  }
  // Use function replacer so `$` patterns in minified JS/CSS/SVG are never interpreted.
  return html.replace(placeholder, () => replacement);
}

async function build() {
  const requiredFiles = [
    ['entry script', ENTRY_FILE],
    ['HTML template', TEMPLATE_FILE],
    ['tokens stylesheet', TOKENS_FILE],
    ['styles stylesheet', STYLES_FILE],
    ['icons sprite module', ICONS_FILE],
  ];
  for (const [label, filePath] of requiredFiles) {
    if (!fs.existsSync(filePath)) {
      throw new Error(`Missing ${label}: ${filePath}`);
    }
  }

  const templateHtml = fs.readFileSync(TEMPLATE_FILE, 'utf8');
  const tokensCss = fs.readFileSync(TOKENS_FILE, 'utf8').trim();
  const stylesCss = fs.readFileSync(STYLES_FILE, 'utf8').trim();
  const appSrc = fs.readFileSync(ENTRY_FILE, 'utf8');
  const iconsSrc = fs.readFileSync(ICONS_FILE, 'utf8');

  assertZeroEmojis('src/template.html', templateHtml);
  assertZeroEmojis('src/tokens.css', tokensCss);
  assertZeroEmojis('src/styles.css', stylesCss);
  assertZeroEmojis('src/app.js', appSrc);
  assertZeroEmojis('src/icons.mjs', iconsSrc);

  const svgSprite = buildPhosphorSprite(__dirname);
  const symbolMatches = svgSprite.match(/<symbol\s+id="i-[^"]+"/g) || [];
  if (symbolMatches.length !== PHOSPHOR_ICON_COUNT) {
    throw new Error(
      `Phosphor sprite symbol count mismatch: expected ${PHOSPHOR_ICON_COUNT}, got ${symbolMatches.length}`
    );
  }
  assertZeroEmojis('compiled Phosphor SVG sprite', svgSprite);

  const result = await esbuild.build({
    entryPoints: [ENTRY_FILE],
    bundle: true,
    write: false,
    format: 'iife',
    platform: 'browser',
    target: ['es2020', 'chrome108'],
    minify: true,
    sourcemap: false,
    legalComments: 'none',
    define: {
      'process.env.NODE_ENV': '"production"',
    },
  });

  if (!result.outputFiles || result.outputFiles.length === 0) {
    throw new Error('esbuild produced no output');
  }

  // Keep Zod's internal U+2716 glyph as valid JS \u2716 escape so the HTML bundle has 0 literal pictographs.
  const rawJs = result.outputFiles[0].text.replace(/\u2716/g, '\\u2716');

  // Validate syntax of bundled JS via Node vm.Script (compilation check only).
  try {
    new vm.Script(rawJs, { filename: 'harness_app.bundle.js' });
  } catch (err) {
    throw new Error(`Bundled JS syntax check failed: ${err.message}`);
  }

  // Safely escape any closing script/style tag sequences inside inlined payloads.
  const safeTokensCss = tokensCss.replace(/<\/style/gi, '<\\/style');
  const safeStylesCss = stylesCss.replace(/<\/style/gi, '<\\/style');
  const safeJs = rawJs.replace(/<\/script/gi, '<\\/script');

  let finalHtml = templateHtml;
  finalHtml = replaceRequiredPlaceholder(
    finalHtml,
    TOKENS_PLACEHOLDER,
    `<style>\n${safeTokensCss}\n</style>`
  );
  finalHtml = replaceRequiredPlaceholder(
    finalHtml,
    STYLES_PLACEHOLDER,
    `<style>\n${safeStylesCss}\n</style>`
  );
  finalHtml = replaceRequiredPlaceholder(finalHtml, SPRITE_PLACEHOLDER, svgSprite);
  finalHtml = replaceRequiredPlaceholder(
    finalHtml,
    SCRIPT_PLACEHOLDER,
    `<script>\n${safeJs}\n</script>`
  );

  // Strict CSP check: zero external CSS url() assets in HTML/CSS/SVG sources,
  // and zero external script/link/import URLs anywhere in the final HTML bundle.
  const cssExternalUrlRe = /url\(\s*["']?\s*https?:/i;
  for (const [label, src] of [
    ['src/template.html', templateHtml],
    ['src/tokens.css', tokensCss],
    ['src/styles.css', stylesCss],
    ['compiled Phosphor SVG sprite', svgSprite],
  ]) {
    if (cssExternalUrlRe.test(src)) {
      throw new Error(`CSP violation detected in ${label}: external asset matches ${cssExternalUrlRe}`);
    }
  }
  const forbiddenPatterns = [
    /<script[^>]+src\s*=\s*["']?\s*https?:/i,
    /<link[^>]+href\s*=\s*["']?\s*https?:/i,
    /@import\s+(?:url\()?["']?\s*https?:/i,
  ];
  for (const rx of forbiddenPatterns) {
    if (rx.test(finalHtml)) {
      throw new Error(`CSP violation detected: external asset matches ${rx}`);
    }
  }

  assertZeroEmojis('dist/harness_app.html', finalHtml);

  const byteSize = Buffer.byteLength(finalHtml, 'utf8');
  if (byteSize >= MAX_AGY_LIMIT_BYTES) {
    throw new Error(`Output exceeds Antigravity 10 MiB limit: ${byteSize} bytes`);
  }

  fs.mkdirSync(DIST_DIR, { recursive: true });
  fs.writeFileSync(OUT_FILE, finalHtml, 'utf8');

  const kb = (byteSize / 1024).toFixed(2);
  const under1MiB = byteSize < MAX_RECOMMENDED_BYTES;
  console.log(
    JSON.stringify(
      {
        ok: true,
        output: path.relative(__dirname, OUT_FILE),
        bytes: byteSize,
        kb: Number(kb),
        under_1_mib: under1MiB,
        icons_count: symbolMatches.length,
        external_urls_checked: 'PASS',
        zero_emojis_checked: 'PASS',
        js_syntax_checked: 'PASS',
      },
      null,
      2
    )
  );

  if (!under1MiB) {
    console.warn(`Warning: bundle is ${kb} KiB (> 1 MiB target).`);
  }
}

build().catch((err) => {
  console.error('[build.mjs] Build failed:', err);
  process.exit(1);
});
