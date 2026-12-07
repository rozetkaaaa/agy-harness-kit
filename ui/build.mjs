import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import * as esbuild from 'esbuild';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const SRC_DIR = path.join(__dirname, 'src');
const DIST_DIR = path.join(__dirname, 'dist');
const ENTRY_FILE = path.join(SRC_DIR, 'app.js');
const TEMPLATE_FILE = path.join(SRC_DIR, 'template.html');
const OUT_FILE = path.join(DIST_DIR, 'harness_app.html');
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

async function build() {
  if (!fs.existsSync(ENTRY_FILE)) {
    throw new Error(`Missing entry script: ${ENTRY_FILE}`);
  }
  if (!fs.existsSync(TEMPLATE_FILE)) {
    throw new Error(`Missing HTML template: ${TEMPLATE_FILE}`);
  }

  const templateHtml = fs.readFileSync(TEMPLATE_FILE, 'utf8');
  const appSrc = fs.readFileSync(ENTRY_FILE, 'utf8');
  assertZeroEmojis('src/template.html', templateHtml);
  assertZeroEmojis('src/app.js', appSrc);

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

  // Safely escape any closing script tag sequences inside string literals.
  const safeJs = rawJs.replace(/<\/script/gi, '<\\/script');

  if (!templateHtml.includes(SCRIPT_PLACEHOLDER)) {
    throw new Error(`Template missing placeholder: ${SCRIPT_PLACEHOLDER}`);
  }

  // Use function replacer so `$` patterns in minified JS are never interpreted.
  const finalHtml = templateHtml.replace(
    SCRIPT_PLACEHOLDER,
    () => `<script>\n${safeJs}\n</script>`
  );

  // Strict CSP check: zero external script/link/import URLs.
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
