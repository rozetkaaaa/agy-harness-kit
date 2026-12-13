/**
 * Minimal Zod v4 locale shim for single-file browser MCP App bundles.
 * Re-exports only the English (`en`) locale from `zod/v4/locales/en.js` so
 * esbuild does not pull 60+ unused international locale tables (~260 KiB) into
 * `ui/dist/harness_app.html` while keeping `z.locales.en()` and full Zod v4
 * runtime validation intact.
 */
import en from 'zod/v4/locales/en.js';

export { en, en as default };

export const locales = new Proxy(
  { en },
  {
    get(target, prop) {
      if (prop in target) {
        return target[prop];
      }
      if (typeof prop === 'string') {
        return en;
      }
      return undefined;
    },
  }
);
