export const PROTOCOL_VERSION = '2026-01-26';
const P = 'ui/notifications/', W = window, R = document.documentElement;
const isO = (v) => Boolean(v) && typeof v === 'object';
const mkE = (c, m, d) => Object.assign(new Error(m || 'RPC'), typeof c === 'number' ? { code: c } : 0, d !== undefined ? { data: d } : 0);

export const applyDocumentTheme = (t) => { if (t === 'dark' || t === 'light') { R.setAttribute('data-theme', t); R.style.colorScheme = t; } };
export const applyHostStyleVariables = (v, r = R) => { if (isO(v) && r?.style) for (const [k, x] of Object.entries(v)) if (k.startsWith('--') && x != null) r.style.setProperty(k, String(x)); };

export function McpCardClient(info, appCaps = {}, opts = {}) {
  const tm = opts.timeoutMs || 3e4, tgt = opts.targetWindow || W.parent, src = opts.sourceWindow ?? W.parent;
  let ctx = null, caps = null, conn = 0, lis = 0, closed = 0, seq = 1;
  const pend = new Map(), self = this;
  const post = (o) => tgt.postMessage({ jsonrpc: '2.0', ...o }, '*');
  const apply = (c) => { if (isO(c)) { applyDocumentTheme(c.theme); applyHostStyleVariables(c.styles?.variables); } };
  const bind = (on) => { const f = on ? 'addEventListener' : 'removeEventListener'; W[f]('message', onMsg); W[f]('pagehide', close); };
  const close = () => {
    if (closed) return;
    closed = 1; conn = 0;
    if (lis) { lis = 0; bind(0); }
    for (const p of pend.values()) { clearTimeout(p.t); p.rej(mkE(-32e3, 'Closed')); }
    pend.clear();
  };
  const onMsg = (ev) => {
    const m = ev.data;
    if (closed || (src && ev.source && ev.source !== src) || !isO(m) || m.jsonrpc !== '2.0') return;
    const id = m.id, mt = typeof m.method === 'string' ? m.method : '';
    if (id != null && !mt) {
      const p = pend.get(id);
      if (p) { pend.delete(id); clearTimeout(p.t); m.error != null ? p.rej(mkE(m.error.code, m.error.message, m.error.data)) : p.res(m.result); }
      return;
    }
    if (!mt) return;
    if (id != null) {
      if (mt === 'ping') return post({ id, result: {} });
      if (mt === 'ui/resource-teardown') return void Promise.resolve().then(() => self.onteardown?.(m.params || {})).catch((e) => self.onerror?.(e)).finally(() => { try { post({ id, result: {} }); } catch {} close(); });
      return post({ id, error: { code: -32601, message: mt } });
    }
    if (!mt.startsWith(P)) return;
    const evn = mt.slice(17), p = isO(m.params) ? m.params : {};
    if (!/^(tool-(input(-partial)?|result|cancelled)|host-context-changed)$/.test(evn)) return;
    try {
      if (evn[0] === 'h') {
        const prev = ctx || {};
        ctx = { ...prev, ...p, ...(prev.styles && p.styles ? { styles: { ...prev.styles, ...p.styles, variables: { ...prev.styles.variables, ...p.styles.variables } } } : 0) };
        apply(p);
      }
      self['on' + evn.replace(/-/g, '')]?.(p);
    } catch (e) { self.onerror?.(e); }
  };
  const request = ({ method, params } = {}, o) => {
    if (closed || !method) return Promise.reject(mkE(closed ? -32e3 : -32602, method || 'Closed'));
    const id = seq++;
    return new Promise((res, rej) => {
      const t = setTimeout(() => { if (pend.delete(id)) rej(mkE(-32001, method)); }, o?.timeoutMs || o?.timeout || tm);
      pend.set(id, { res, rej, t });
      try { post({ id, method, params: params ?? {} }); } catch (e) { pend.delete(id); clearTimeout(t); rej(e); }
    });
  };
  Object.assign(self, {
    getHostContext: () => ctx,
    getHostCapabilities: () => caps,
    request,
    close,
    connect: async (o) => {
      if (conn) return ctx;
      if (!lis) { closed = 0; lis = 1; bind(1); }
      try {
        const r = await request({ method: 'ui/initialize', params: { appInfo: info, appCapabilities: appCaps, protocolVersion: PROTOCOL_VERSION } }, o);
        caps = r.hostCapabilities || null; ctx = r.hostContext || null; apply(ctx);
        post({ method: P + 'initialized', params: {} }); conn = 1; return r;
      } catch (e) { close(); throw e; }
    },
    callServerTool: ({ name, arguments: a } = {}, o) => request({ method: 'tools/call', params: { name, arguments: isO(a) ? a : {} } }, o),
    sendSizeChanged: ({ width: w, height: h } = {}) => {
      if (closed) return;
      const p = {};
      if (w > 0 && isFinite(w)) p.width = Math.ceil(w);
      if (h > 0 && isFinite(h)) p.height = Math.ceil(h);
      if (p.width || p.height) post({ method: P + 'size-changed', params: p });
    },
    openLink: ({ url } = {}, o) => request({ method: 'ui/open-link', params: { url } }, o),
  });
}
