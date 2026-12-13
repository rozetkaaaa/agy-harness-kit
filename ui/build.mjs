import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import * as esbuild from 'esbuild';
import {
  buildPhosphorSprite,
  PHOSPHOR_ICON_COUNT,
  buildCardPhosphorSprite,
  CARD_PHOSPHOR_ICON_COUNT,
} from './src/icons.mjs';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const SRC_DIR = path.join(__dirname, 'src');
const DIST_DIR = path.join(__dirname, 'dist');
const TOKENS_FILE = path.join(SRC_DIR, 'tokens.css');
const ICONS_FILE = path.join(SRC_DIR, 'icons.mjs');
const ZOD_LOCALES_SHIM_FILE = path.join(SRC_DIR, 'zod_locales_shim.js');

const TOKENS_PLACEHOLDER = '<!-- INLINE_TOKENS_CSS -->';
const STYLES_PLACEHOLDER = '<!-- INLINE_STYLES_CSS -->';
const SPRITE_PLACEHOLDER = '<!-- INLINE_SVG_SPRITE -->';
const SCRIPT_PLACEHOLDER = '<!-- INLINE_APP_SCRIPT -->';

const APP_HARD_LIMIT_BYTES = 1024 * 1024; // 1 MiB hard budget for Studio
const APP_TARGET_BYTES = 480 * 1024; // 480 KiB target for Studio
const CARD_HARD_LIMIT_BYTES = 55 * 1024; // 55 KiB hard budget for Card
const CARD_WARN_BYTES = 50 * 1024; // 50 KiB target warning threshold for Card

// Strict zero-emoji policy across UI sources and final single-file bundles.
const EMOJI_RE = /[\p{Extended_Pictographic}\u25B6\u25C0\u2600-\u27BF]/gu;

const CSS_EXTERNAL_URL_RE = /url\(\s*["']?\s*(?:https?:)?\/\//i;
const FORBIDDEN_HTML_URL_PATTERNS = [
  /<script\b[^>]*\bsrc\s*=\s*["']?\s*(?:https?:)?\/\//i,
  /<link\b[^>]*\bhref\s*=\s*["']?\s*(?:https?:)?\/\//i,
  /@import\s+(?:url\(\s*)?["']?\s*(?:https?:)?\/\//i,
];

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

function parseCliArgs(argv) {
  let only = null;
  let analyze = false;

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--analyze') {
      analyze = true;
    } else if (arg.startsWith('--only=')) {
      only = arg.slice('--only='.length).trim();
    } else if (arg === '--only') {
      if (i + 1 >= argv.length) {
        throw new Error('Missing value for --only (expected "app" or "card")');
      }
      i += 1;
      only = argv[i].trim();
    } else if (arg === '--help' || arg === '-h') {
      console.log('Usage: node build.mjs [--only=app|--only=card] [--analyze]');
      process.exit(0);
    } else {
      throw new Error(`Unknown CLI argument: ${arg}`);
    }
  }

  if (only !== null && only !== 'app' && only !== 'card') {
    throw new Error(`Invalid --only target "${only}" (expected "app" or "card")`);
  }

  return {
    targets: only ? [only] : ['app', 'card'],
    analyze,
  };
}

/**
 * esbuild plugin for Studio (`harness_app.html`):
 * 1. Redirects `zod/v4/locales` and internal `../locales/index.js` imports to
 *    `src/zod_locales_shim.js` (English only), eliminating ~260 KiB of unused locales.
 * 2. Replaces `zod/v4/core/compile.js` (AOT `new Function` JIT compiler, unused under
 *    CSP `jitless: true` set by `@modelcontextprotocol/ext-apps`) with a tiny runtime
 *    fallback shim (~28 KiB saved) while keeping 100% real Zod v4 runtime validation.
 */
function createStudioTreeShakePlugin() {
  const ZOD_COMPILE_SHIM_NS = 'zod-compile-jitless-shim';
  const ZOD_COMPILE_SHIM_SOURCE = `
export const INVALID = Symbol.for("zod.compile.invalid");
export class ZodCompileAsyncError extends Error {
  constructor(message = "z.compile does not support async refinements, transforms, or checks") {
    super(message);
    this.name = "ZodCompileAsyncError";
  }
}
export class ZodCompileUnsupportedError extends Error {
  constructor(feature, islandable = true) {
    super("z.compile does not support " + feature + "; this schema must use the runtime parser");
    this.name = "ZodCompileUnsupportedError";
    this.feature = feature;
    this.islandable = islandable;
  }
}
export function compile(schema) {
  return schema;
}
export function withParser(schema) {
  return schema;
}
export function compileFn() {
  throw new ZodCompileUnsupportedError("CSP jitless environment");
}
`;

  return {
    name: 'studio-zod-optimizer',
    setup(build) {
      // Bare specifier imports of Zod locale index
      build.onResolve({ filter: /^zod(?:\/v4)?\/locales(?:\/index\.js)?$/ }, () => ({
        path: ZOD_LOCALES_SHIM_FILE,
      }));

      // Relative imports inside node_modules/zod referencing locales/index.js
      build.onResolve({ filter: /(?:^|\/)locales\/index\.js$/ }, (args) => {
        if (args.importer && /[\\/]zod[\\/]/.test(args.importer)) {
          return { path: ZOD_LOCALES_SHIM_FILE };
        }
        return null;
      });

      // Internal Zod JIT compiler (never executed under MCP App CSP jitless mode)
      build.onResolve({ filter: /(?:^|\/)compile\.js$/ }, (args) => {
        if (args.importer && /[\\/]zod[\\/]v4[\\/]/.test(args.importer)) {
          return { path: 'zod/v4/core/compile.js', namespace: ZOD_COMPILE_SHIM_NS };
        }
        return null;
      });

      build.onLoad({ filter: /.*/, namespace: ZOD_COMPILE_SHIM_NS }, () => ({
        contents: ZOD_COMPILE_SHIM_SOURCE,
        loader: 'js',
      }));
    },
  };
}

async function minifyCss(label, cssSource) {
  const transformed = await esbuild.transform(cssSource, {
    loader: 'css',
    minify: true,
    charset: 'utf8',
    legalComments: 'none',
  });
  if (transformed.warnings && transformed.warnings.length > 0) {
    for (const w of transformed.warnings) {
      console.warn(`[build.mjs] CSS warning in ${label}: ${w.text}`);
    }
  }
  return transformed.code.trim();
}

/**
 * Safe CSS custom-property tree-shaker for `harness_card.html`:
 * Collects all `var(--...)` references used in `consumerCss` (`card.css`), expands them
 * transitively through declarations in `tokensCss`, preserves all non-custom-property
 * declarations (e.g. `color-scheme`) and every reachable `--*` token across all theme
 * & media blocks, and drops unreferenced Studio-only custom properties.
 */
function pruneUnusedCssTokens(tokensCss, consumerCss) {
  const varUseRe = /var\(\s*(--[a-zA-Z0-9_-]+)/g;
  const needed = new Set();
  for (const m of consumerCss.matchAll(varUseRe)) {
    needed.add(m[1]);
  }
  if (needed.size === 0) {
    return tokensCss;
  }

  // Strip comments first so comment text never confuses declaration parsing.
  const noComments = tokensCss.replace(/\/\*[\s\S]*?\*\//g, '');

  // Build transitive dependency graph for custom properties inside tokens.css.
  const declDeps = new Map();
  const declRe = /(--[a-zA-Z0-9_-]+)\s*:\s*([^;{}]+)(?:;|(?=\}))/g;
  for (const m of noComments.matchAll(declRe)) {
    const prop = m[1];
    const val = m[2];
    let deps = declDeps.get(prop);
    if (!deps) {
      deps = new Set();
      declDeps.set(prop, deps);
    }
    for (const vm of val.matchAll(varUseRe)) {
      deps.add(vm[1]);
    }
  }

  // Transitive closure (BFS) from consumer-referenced variables.
  const queue = Array.from(needed);
  for (let i = 0; i < queue.length; i += 1) {
    const deps = declDeps.get(queue[i]);
    if (!deps) continue;
    for (const dep of deps) {
      if (!needed.has(dep)) {
        needed.add(dep);
        queue.push(dep);
      }
    }
  }

  // Recursively prune CSS rule blocks while preserving nested @media blocks and non-custom properties.
  function pruneBlockList(cssChunk) {
    let out = '';
    let i = 0;
    const len = cssChunk.length;

    while (i < len) {
      while (i < len && /\s/.test(cssChunk[i])) i += 1;
      if (i >= len) break;

      const braceOpen = cssChunk.indexOf('{', i);
      if (braceOpen === -1) {
        out += cssChunk.slice(i);
        break;
      }

      const prelude = cssChunk.slice(i, braceOpen).trim();
      let depth = 1;
      let j = braceOpen + 1;
      while (j < len && depth > 0) {
        const ch = cssChunk[j];
        if (ch === '{') depth += 1;
        else if (ch === '}') depth -= 1;
        j += 1;
      }
      if (depth !== 0) {
        // Malformed braces: abort pruning and return original unmodified CSS.
        return null;
      }

      const body = cssChunk.slice(braceOpen + 1, j - 1);
      if (prelude.startsWith('@')) {
        const prunedInner = pruneBlockList(body);
        if (prunedInner === null) return null;
        if (prunedInner.trim()) {
          out += `${prelude}{${prunedInner}}`;
        }
      } else {
        const keptDecls = [];
        for (const rawDecl of body.split(';')) {
          const decl = rawDecl.trim();
          if (!decl) continue;
          const colonIdx = decl.indexOf(':');
          if (colonIdx === -1) continue;
          const prop = decl.slice(0, colonIdx).trim();
          if (!prop.startsWith('--') || needed.has(prop)) {
            keptDecls.push(decl);
          }
        }
        if (keptDecls.length > 0) {
          out += `${prelude}{${keptDecls.join(';')}}`;
        }
      }
      i = j;
    }
    return out;
  }

  const pruned = pruneBlockList(noComments);
  return pruned && pruned.trim() ? pruned : tokensCss;
}

function compactCardHtml(html) {
  return html
    .replace(/<!--(?!\s*INLINE_[A-Z_]+\s*-->)[\s\S]*?-->/g, '')
    .replace(/>\s+</g, '><')
    .replace(/\r?\n\s*/g, '')
    .trim();
}

function normalizeMetafilePath(rawPath) {
  const posix = rawPath.replace(/\\/g, '/');
  const nmIdx = posix.lastIndexOf('node_modules/');
  if (nmIdx !== -1) {
    return posix.slice(nmIdx);
  }
  const srcIdx = posix.lastIndexOf('src/');
  if (srcIdx !== -1) {
    return posix.slice(srcIdx);
  }
  return posix;
}

function extractTopInputs(metafile, limit = 8) {
  const outputs = Object.values(metafile?.outputs || {});
  if (outputs.length === 0) {
    return [];
  }
  const inputsMap = outputs[0].inputs || {};
  return Object.entries(inputsMap)
    .map(([file, info]) => ({
      file: normalizeMetafilePath(file),
      bytes: info.bytesInOutput || 0,
      kb: Number(((info.bytesInOutput || 0) / 1024).toFixed(2)),
    }))
    .sort((a, b) => b.bytes - a.bytes)
    .slice(0, limit);
}

function assertCspClean(sources, finalHtml, bundleLabel) {
  for (const [label, src] of sources) {
    if (CSS_EXTERNAL_URL_RE.test(src)) {
      throw new Error(
        `CSP violation detected in ${label}: external asset matches ${CSS_EXTERNAL_URL_RE}`
      );
    }
  }
  for (const rx of FORBIDDEN_HTML_URL_PATTERNS) {
    if (rx.test(finalHtml)) {
      throw new Error(`CSP violation detected in ${bundleLabel}: external asset matches ${rx}`);
    }
  }
}

function buildTargetSpec(targetName) {
  if (targetName === 'app') {
    return {
      name: 'app',
      entryFile: path.join(SRC_DIR, 'app.js'),
      templateFile: path.join(SRC_DIR, 'template.html'),
      stylesFile: path.join(SRC_DIR, 'styles.css'),
      outFile: path.join(DIST_DIR, 'harness_app.html'),
      vmFilename: 'harness_app.bundle.js',
      buildSprite: () => buildPhosphorSprite(__dirname),
      expectedIconCount: PHOSPHOR_ICON_COUNT,
      plugins: [createStudioTreeShakePlugin()],
      extraRequiredFiles: [['zod locales shim', ZOD_LOCALES_SHIM_FILE]],
      escapeZodCrossGlyph: true,
      pruneCardTokens: false,
      compactHtml: false,
      forbidPatternsInMetafile: [],
      hardLimitBytes: APP_HARD_LIMIT_BYTES,
      warnLimitBytes: APP_TARGET_BYTES,
      hardLimitLabel: '1 MiB',
      warnLimitLabel: '480 KiB',
    };
  }

  return {
    name: 'card',
    entryFile: path.join(SRC_DIR, 'card.js'),
    templateFile: path.join(SRC_DIR, 'card.html'),
    stylesFile: path.join(SRC_DIR, 'card.css'),
    outFile: path.join(DIST_DIR, 'harness_card.html'),
    vmFilename: 'harness_card.bundle.js',
    buildSprite: () => buildCardPhosphorSprite(__dirname),
    expectedIconCount: CARD_PHOSPHOR_ICON_COUNT,
    plugins: [],
    extraRequiredFiles: [],
    escapeZodCrossGlyph: false,
    pruneCardTokens: true,
    compactHtml: true,
    forbidPatternsInMetafile: [
      { re: /(?:^|\/)node_modules\/zod\//i, label: 'zod' },
      { re: /(?:^|\/)node_modules\/@modelcontextprotocol\//i, label: '@modelcontextprotocol/*' },
      { re: /(?:^|\/)src\/app\.js$/i, label: 'Studio src/app.js' },
    ],
    hardLimitBytes: CARD_HARD_LIMIT_BYTES,
    warnLimitBytes: CARD_WARN_BYTES,
    hardLimitLabel: '55 KiB',
    warnLimitLabel: '50 KiB',
  };
}

async function buildSingleTarget(spec, sharedTokens, analyze) {
  const requiredFiles = [
    ['entry script', spec.entryFile],
    ['HTML template', spec.templateFile],
    ['tokens stylesheet', TOKENS_FILE],
    ['styles stylesheet', spec.stylesFile],
    ['icons sprite module', ICONS_FILE],
    ...spec.extraRequiredFiles,
  ];
  for (const [label, filePath] of requiredFiles) {
    if (!fs.existsSync(filePath)) {
      throw new Error(`[${spec.name}] Missing ${label}: ${filePath}`);
    }
  }

  const templateHtml = fs.readFileSync(spec.templateFile, 'utf8');
  const rawStylesCss = fs.readFileSync(spec.stylesFile, 'utf8');
  const entrySrc = fs.readFileSync(spec.entryFile, 'utf8');

  assertZeroEmojis(`src/${path.basename(spec.templateFile)}`, templateHtml);
  assertZeroEmojis(`src/${path.basename(spec.stylesFile)}`, rawStylesCss);
  assertZeroEmojis(`src/${path.basename(spec.entryFile)}`, entrySrc);
  for (const [, extraPath] of spec.extraRequiredFiles) {
    assertZeroEmojis(`src/${path.basename(extraPath)}`, fs.readFileSync(extraPath, 'utf8'));
  }

  const svgSprite = spec.buildSprite();
  const symbolMatches = svgSprite.match(/<symbol\s+id="i-[^"]+"/g) || [];
  if (symbolMatches.length !== spec.expectedIconCount) {
    throw new Error(
      `[${spec.name}] Phosphor sprite symbol count mismatch: expected ${spec.expectedIconCount}, got ${symbolMatches.length}`
    );
  }
  assertZeroEmojis(`${spec.name} compiled Phosphor SVG sprite`, svgSprite);

  const minifiedStylesCss = await minifyCss(
    `src/${path.basename(spec.stylesFile)}`,
    rawStylesCss
  );

  const targetTokensCss = spec.pruneCardTokens
    ? await minifyCss(
        'src/tokens.css (card pruned)',
        pruneUnusedCssTokens(sharedTokens.raw, rawStylesCss)
      )
    : sharedTokens.minified;

  const result = await esbuild.build({
    absWorkingDir: __dirname,
    entryPoints: [spec.entryFile],
    bundle: true,
    write: false,
    metafile: true,
    format: 'iife',
    platform: 'browser',
    target: ['es2020', 'chrome108'],
    minify: true,
    charset: 'utf8',
    treeShaking: true,
    sourcemap: false,
    legalComments: 'none',
    plugins: spec.plugins,
    define: {
      'process.env.NODE_ENV': '"production"',
    },
  });

  if (!result.outputFiles || result.outputFiles.length === 0) {
    throw new Error(`[${spec.name}] esbuild produced no output`);
  }

  // Enforce zero-emoji across every local ui/src/* module pulled into the bundle,
  // and enforce target-specific isolation rules (e.g., card must never bundle zod or Studio).
  const metaInputs = Object.keys(result.metafile?.inputs || {});
  for (const rawInputPath of metaInputs) {
    const normalized = normalizeMetafilePath(rawInputPath);
    for (const rule of spec.forbidPatternsInMetafile) {
      if (rule.re.test(normalized)) {
        throw new Error(
          `[${spec.name}] Forbidden dependency "${rule.label}" bundled via ${normalized}`
        );
      }
    }
    const resolved = path.isAbsolute(rawInputPath)
      ? rawInputPath
      : path.resolve(__dirname, rawInputPath);
    if (
      resolved.startsWith(SRC_DIR + path.sep) &&
      fs.existsSync(resolved) &&
      resolved !== spec.entryFile
    ) {
      assertZeroEmojis(
        `src/${path.relative(SRC_DIR, resolved).replace(/\\/g, '/')}`,
        fs.readFileSync(resolved, 'utf8')
      );
    }
  }

  // For Studio: keep Zod's internal U+2716 glyph as valid JS \u2716 escape so the HTML bundle has 0 literal pictographs.
  const rawJs = spec.escapeZodCrossGlyph
    ? result.outputFiles[0].text.replace(/\u2716/g, '\\u2716')
    : result.outputFiles[0].text;

  // Validate syntax of bundled JS via Node vm.Script (compilation check only).
  try {
    new vm.Script(rawJs, { filename: spec.vmFilename });
  } catch (err) {
    throw new Error(`[${spec.name}] Bundled JS syntax check failed: ${err.message}`);
  }

  // Safely escape any closing script/style tag sequences inside inlined payloads.
  const safeTokensCss = targetTokensCss.replace(/<\/style/gi, '<\\/style');
  const safeStylesCss = minifiedStylesCss.replace(/<\/style/gi, '<\\/style');
  const safeJs = rawJs.replace(/<\/script/gi, '<\\/script');

  let finalHtml = spec.compactHtml ? compactCardHtml(templateHtml) : templateHtml;
  const nl = spec.compactHtml ? '' : '\n';
  finalHtml = replaceRequiredPlaceholder(
    finalHtml,
    TOKENS_PLACEHOLDER,
    `<style>${nl}${safeTokensCss}${nl}</style>`
  );
  finalHtml = replaceRequiredPlaceholder(
    finalHtml,
    STYLES_PLACEHOLDER,
    `<style>${nl}${safeStylesCss}${nl}</style>`
  );
  finalHtml = replaceRequiredPlaceholder(finalHtml, SPRITE_PLACEHOLDER, svgSprite);
  finalHtml = replaceRequiredPlaceholder(
    finalHtml,
    SCRIPT_PLACEHOLDER,
    `<script>${nl}${safeJs}${nl}</script>`
  );

  const relOut = path.relative(__dirname, spec.outFile).replace(/\\/g, '/');

  assertCspClean(
    [
      [`src/${path.basename(spec.templateFile)}`, templateHtml],
      ['src/tokens.css', sharedTokens.raw],
      ['src/tokens.css (minified)', targetTokensCss],
      [`src/${path.basename(spec.stylesFile)}`, rawStylesCss],
      [`src/${path.basename(spec.stylesFile)} (minified)`, minifiedStylesCss],
      [`${spec.name} compiled Phosphor SVG sprite`, svgSprite],
    ],
    finalHtml,
    relOut
  );

  assertZeroEmojis(relOut, finalHtml);

  const byteSize = Buffer.byteLength(finalHtml, 'utf8');
  const jsBytes = Buffer.byteLength(rawJs, 'utf8');
  const cssBytes =
    Buffer.byteLength(targetTokensCss, 'utf8') + Buffer.byteLength(minifiedStylesCss, 'utf8');
  const spriteBytes = Buffer.byteLength(svgSprite, 'utf8');
  const templateBytes = Buffer.byteLength(spec.compactHtml ? compactCardHtml(templateHtml) : templateHtml, 'utf8');
  const kb = Number((byteSize / 1024).toFixed(2));

  if (byteSize >= spec.hardLimitBytes) {
    throw new Error(
      `[${spec.name}] Output ${relOut} exceeds hard size budget (${spec.hardLimitLabel}): ${byteSize} bytes (${kb} KiB)`
    );
  }

  fs.mkdirSync(DIST_DIR, { recursive: true });
  fs.writeFileSync(spec.outFile, finalHtml, 'utf8');

  const warnings = [];
  if (byteSize >= spec.warnLimitBytes) {
    warnings.push(
      `[${spec.name}] Warning: ${relOut} is ${kb} KiB (>= ${spec.warnLimitLabel} target).`
    );
  }

  const analysisText = analyze
    ? await esbuild.analyzeMetafile(result.metafile, { verbose: false })
    : null;

  return {
    report: {
      output: relOut,
      bytes: byteSize,
      kb,
      js_bytes: jsBytes,
      css_bytes: cssBytes,
      sprite_bytes: spriteBytes,
      html_template_bytes: templateBytes,
      budget_bytes: spec.hardLimitBytes,
      under_budget: byteSize < spec.hardLimitBytes,
      under_target: byteSize < spec.warnLimitBytes,
      icons_count: symbolMatches.length,
      external_urls_checked: 'PASS',
      zero_emojis_checked: 'PASS',
      js_syntax_checked: 'PASS',
      top_inputs: extractTopInputs(result.metafile, 8),
    },
    warnings,
    analysisText,
  };
}

async function build() {
  const { targets, analyze } = parseCliArgs(process.argv.slice(2));

  if (!fs.existsSync(TOKENS_FILE)) {
    throw new Error(`Missing tokens stylesheet: ${TOKENS_FILE}`);
  }
  if (!fs.existsSync(ICONS_FILE)) {
    throw new Error(`Missing icons sprite module: ${ICONS_FILE}`);
  }

  const rawTokensCss = fs.readFileSync(TOKENS_FILE, 'utf8');
  const iconsSrc = fs.readFileSync(ICONS_FILE, 'utf8');
  assertZeroEmojis('src/tokens.css', rawTokensCss);
  assertZeroEmojis('src/icons.mjs', iconsSrc);

  const minifiedTokensCss = await minifyCss('src/tokens.css', rawTokensCss);
  const sharedTokens = { raw: rawTokensCss, minified: minifiedTokensCss };

  const bundles = {};
  const allWarnings = [];
  const analyses = [];

  for (const targetName of targets) {
    const spec = buildTargetSpec(targetName);
    const { report, warnings, analysisText } = await buildSingleTarget(
      spec,
      sharedTokens,
      analyze
    );
    bundles[targetName] = report;
    allWarnings.push(...warnings);
    if (analysisText) {
      analyses.push({ output: report.output, text: analysisText });
    }
  }

  const summary = {
    ok: true,
    targets,
    bundles,
  };
  console.log(JSON.stringify(summary, null, 2));

  for (const warning of allWarnings) {
    console.warn(warning);
  }

  if (analyze && analyses.length > 0) {
    for (const item of analyses) {
      console.log(`\n=== esbuild metafile: ${item.output} ===`);
      console.log(item.text);
    }
  }
}

build().catch((err) => {
  console.error('[build.mjs] Build failed:', err);
  process.exit(1);
});
