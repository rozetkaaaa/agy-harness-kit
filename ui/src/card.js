import { McpCardClient, applyDocumentTheme, applyHostStyleVariables } from './mcp_card_client.js';

const D = document, W = window, NS = 'http://www.w3.org/2000/svg';
const E = 'embed', I = 'inline', K = 'deck', P = 'pending', WT = 'warning', RA = 'run_script', AL = 'aria-label';
const LAY_RE = /^(embed|inline|compact|deck)$/, BIN_RE = /\.(exe|msi|com|scr|lnk)$/, SCR_RE = /\.(bat|cmd|ps1|vbs|js|jse|wsf|reg|hta)$/;
const PREV_RE = /\.(md|txt|jsonc?|ya?ml|toml|py|tsx?|jsx?|html?|css|xml|csv|sql|sh|log|svg|png|jpe?g|webp|gif)$/;
const CAT_RE = [
  ['script', /\.(bat|cmd|ps1|vbs|jse|wsf|sh|hta|reg)$/],
  ['document', /\.(pdf|docx?|xlsx?|pptx?|md|txt|csv|log)$/],
  ['code', /\.(py|tsx?|jsx?|html?|s?css|jsonc?|ya?ml|toml|xml|sql|[ch]|cpp|cs|go|rs|java|rb|php|vue|ini|cfg)$/],
  ['image', /\.(png|jpe?g|gif|webp|svg|bmp|ico)$/],
  ['media', /\.(mp4|mkv|mov|webm|mp3|wav|ogg)$/],
  ['archive', /\.(zip|7z|rar|tar|t?gz|xz)$/],
];
const DONE = { [RA]: 'Запущено', open_default: 'Открыто', open_folder: 'Открыта', edit: 'В редакторе' };
const META = { code: ['file-code', 'is-code'], document: ['file-text', 'is-doc'], script: ['terminal', ''], executable: ['app-window', ''], image: ['image', 'is-media'], media: ['film', 'is-media'], archive: ['archive', 'is-archive'], folder: ['folder-open', 'is-folder'] };
const S_REV = 'Показать в Проводнике', S_CONF = 'Запустить с подтверждением', S_RUN = 'Запустить', S_OPEN = 'Открыть', S_ED = 'Редактор', S_FREV = 'folder-reveal', S_NO_PREV = 'Превью недоступно.';

const [root, embS, embSlot, inlS, inlT, inlB, inlL, btnExp, dekS, dekT, dekB, dekQ, dekL, btnCol, btnClr] =
  'cardRoot embedSurface embedFileSlot inlineSurface inlineTitle inlineCountBadge inlineFileList btnExpandDeck deckSurface deckTitle deckCountBadge deckSearchInput deckFileList btnCollapseDeck btnDeckClearUnpinned'
    .split(' ').map((i) => D.getElementById(i));
const chips = [...D.querySelectorAll('#deckCategoryChips .chip-btn[data-cat]')];

let conn = 0, closed = 0, surf = P, lay = E, prevSurf = '', safeCfg = true, compact = true;
let fTitle = 'Файлы ответа', focused = [], files = [], deckBusy = 0, query = '', catF = 'all';
let confKey = '', confTrig = null, pendSize = 0, lastW = 0, lastH = 0, raf = null, ro = null, barEl = null, barTmr = null;
const tmrs = new Set(), preQ = [], locks = new Set(), mMap = new WeakMap();
const client = new McpCardClient({ name: 'Antigravity Harness Card', version: '2.2.0' });

const isA = Array.isArray, isS = (v) => typeof v === 'string', tr = (v) => isS(v) ? v.trim() : '', lc = (v) => String(v || '').toLowerCase();
const qs = (p, s) => p?.querySelector(s), on = (n, e, f) => n?.addEventListener(e, f), sa = (n, k, v) => n.setAttribute(k, v);
const cls = (n, c, v) => n?.classList.toggle(c, Boolean(v)), hasC = (n, c) => n.classList.contains(c);
const later = (fn, ms) => { const id = setTimeout(() => { tmrs.delete(id); if (!closed) fn(); }, ms); tmrs.add(id); return id; };
const dropT = (id) => { if (id != null) { clearTimeout(id); tmrs.delete(id); } };
const setTxt = (n, t) => { if (n && n.textContent !== t) n.textContent = t; };
const setIc = (svg, name, sz) => {
  if (sz) { sa(svg, 'class', sz === 15 ? 'ic' : `ic ic-${sz}`); sa(svg, 'width', sz); sa(svg, 'height', sz); }
  const u = qs(svg, 'use'), r = `#i-${name}`;
  if (u && u.getAttribute('href') !== r) sa(u, 'href', r);
};
const mkIc = (name, sz = 15) => {
  const s = D.createElementNS(NS, 'svg');
  sa(s, 'aria-hidden', 'true');
  s.appendChild(D.createElementNS(NS, 'use'));
  setIc(s, name, sz);
  return s;
};
const el = (tag, c, at, kids) => {
  const n = D.createElement(tag);
  if (c) n.className = c;
  if (at) for (const [k, v] of Object.entries(at)) {
    if (v == null || v === false) continue;
    k === 't' ? (n.textContent = String(v)) : k === 'on' ? on(n, 'click', v) : k[0] === '_' ? (n.dataset[k.slice(1)] = String(v)) : sa(n, k, v === true ? '' : String(v));
  }
  if (kids) for (const x of kids) if (x) n.appendChild(isS(x) ? D.createTextNode(x) : x);
  return n;
};
const div = (c, a, k) => el('div', c, a, k), sp = (c, t, a) => el('span', c, t !== undefined ? { t, ...a } : a), mkBtn = (c, a, k) => el('button', c, { type: 'button', ...a }, k);
const setCls = (n, base) => { n.className = base + (hasC(n, 'is-busy') ? ' is-busy' : '') + (hasC(n, 'is-done') ? ' is-done' : ''); };
const applyTheme = (c) => { applyDocumentTheme(c?.theme); applyHostStyleVariables(c?.styles?.variables); };
const applyCfg = (s) => { if (typeof s?.safe_script_confirm === 'boolean') safeCfg = s.safe_script_confirm; if (typeof s?.compact_file_rows === 'boolean') compact = s.compact_file_rows; };

const clean = (v, m = 140) => { const s = tr(v).replace(/\s+/g, ' '); return s.length > m ? `${s.slice(0, m - 1).trimEnd()}\u2026` : s; };
const dec = (s) => { try { return decodeURIComponent(s); } catch { return s; } };
const isUnc = (r) => { const t = tr(r); return Boolean(t) && !/^\\\\\?\\[A-Za-z]:/.test(t) && (t.startsWith('\\\\') || t.startsWith('//') || /^file:\/\/([^/]|\/\/)/i.test(t)); };
const nKey = (p) => lc(tr(p).replace(/\//g, '\\').replace(/\\+$/, ''));
const iKey = (it) => nKey(it?.path) || lc(it?.id || it?.name);
const extOf = (it) => lc(it?.ext ? (it.ext[0] === '.' ? it.ext : '.' + it.ext) : (String(it?.name || it?.path || '').match(/\.[a-z0-9]{1,10}$/i)?.[0] || ''));
const catOf = (it) => lc(it?.category || 'other');
const isDir = (it) => catOf(it) === 'folder';
const isBin = (it) => !isDir(it) && Boolean(it?.is_binary_executable || BIN_RE.test(extOf(it)));
const isEx = (it) => !isDir(it) && Boolean(it?.is_executable || isBin(it) || catOf(it) === 'executable' || SCR_RE.test(extOf(it)));

const fileUri = (raw) => {
  let t = tr(raw);
  if (!t || isUnc(t)) return '';
  const isU = /^file:\/\/\//i.test(t);
  t = isU ? t.slice(8) : t.replace(/^\\\\\?\\(?=[A-Za-z]:)/, '').replace(/\\/g, '/');
  const enc = (p) => p.split('/').map((s) => (s ? encodeURIComponent(isU ? dec(s) : s) : '')).join('/');
  const m = t.match(/^([A-Za-z]:)(\/.*)?$/);
  return m ? `file:///${m[1]}${enc(m[2] || '/')}` : t[0] === '/' && t[1] !== '/' ? `file://${enc(t)}` : '';
};

const optItem = (raw, m = {}) => {
  let t = tr(raw);
  if (!t) return null;
  const dir = (/[\\/]$/.test(t) && !/^[A-Za-z]:[\\/]$/.test(t)) || /^[A-Za-z]:[\\/]?$/.test(t);
  if (/^file:\/\/\//i.test(t)) t = t.slice(8).split('/').map(dec).join('\\');
  t = t.replace(/^\\\\\?\\(?=[A-Za-z]:)/, '');
  if (!isUnc(t)) { t = t.replace(/\//g, '\\'); if (t.length > 3) t = t.replace(/\\+$/, ''); }
  const ps = t.split('\\').filter(Boolean), name = ps[ps.length - 1] || t;
  const ext = dir ? '' : lc(name.match(/\.[a-z0-9]{1,10}$/i)?.[0]);
  const bin = !dir && BIN_RE.test(ext), ttl = clean(m.title, 72);
  return {
    path: t, parent_dir: ps.slice(0, -1).join('\\'), file_uri: fileUri(t), name, ext,
    category: dir ? 'folder' : bin ? 'executable' : (CAT_RE.find(([, r]) => r.test(ext))?.[0] || 'other'),
    is_executable: !dir && (bin || SCR_RE.test(ext)), is_binary_executable: bin,
    preview_supported: !dir && !bin && PREV_RE.test(ext),
    title: lc(ttl) !== lc(name) ? ttl : '', role: clean(m.role, 140), group: clean(m.group, 40),
  };
};

const parseInput = (a) => {
  const out = [], seen = new Map();
  const add = (rp, m) => {
    const it = optItem(rp, m), k = it && nKey(it.path);
    if (!k) return;
    const p = seen.get(k);
    p ? (p.title ||= it.title, p.role ||= it.role, p.group ||= it.group) : (seen.set(k, it), out.push(it));
  };
  const multi = a.items?.length || (isS(a.paths) ? tr(a.paths) : a.paths?.length);
  for (const x of isA(a.items) ? a.items : []) isS(x) ? add(x) : x && add(x.path, x);
  if (a.path) add(a.path, multi ? { role: a.role, group: a.group } : a);
  for (const p of isA(a.paths) ? a.paths : a.paths ? [a.paths] : []) add(p);
  return out;
};

const trunc = (raw, m = 46) => {
  const t = tr(raw);
  if (t.length <= m) return t;
  const s = t.includes('\\') ? '\\' : '/', p = t.split(/[\\/]+/).filter(Boolean), n = p.length, e = '\u2026';
  if (n >= 3) for (const x of [[p[0], p[1], e, p[n - 2], p[n - 1]], [p[0], e, p[n - 2], p[n - 1]], [p[0], e, p[n - 1]]]) { const r = x.join(s); if (r.length <= m) return r; }
  const hd = Math.min(14, (m * 0.34) | 0);
  return `${t.slice(0, hd)}${e}${t.slice(t.length - Math.max(8, m - hd - 1))}`;
};

const syncSize = () => {
  if (closed || surf === P) return;
  if (!conn) return void (pendSize = 1);
  if (raf !== null) return;
  raf = requestAnimationFrame(() => {
    raf = null;
    if (closed || surf === P || !conn || !root) return;
    const h = Math.ceil(root.getBoundingClientRect().height), w = Math.ceil(innerWidth);
    if (h > 0 && (Math.abs(h - lastH) >= 1 || w !== lastW)) { lastH = h; lastW = w; client.sendSizeChanged({ width: w, height: h }); }
  });
};

const settle = () => {
  render();
  if (!ro && !closed && root && typeof ResizeObserver === 'function') { ro = new ResizeObserver(syncSize); ro.observe(root); }
  syncSize();
};

const setBusy = (b, v) => { if (!b) return; cls(b, 'is-busy', v); for (const a of ['aria-busy', 'aria-disabled']) v ? sa(b, a, 'true') : b.removeAttribute(a); };

const withLock = (lk, b, fn) => {
  if (closed) return Promise.resolve({ ok: false });
  const run = async () => {
    if (locks.has(lk)) return { ok: false, skipped: true };
    locks.add(lk); setBusy(b, 1);
    try { return await fn(); } finally { locks.delete(lk); setBusy(b, 0); }
  };
  if (!conn) { if (!preQ.some((q) => q.k === lk)) { setBusy(b, 1); preQ.push({ k: lk, b, run }); } return Promise.resolve({ queued: true }); }
  return run();
};

const morphBtn = (b, act, origIc) => {
  if (!b) return;
  const prim = hasC(b, 'btn-row-primary'), svg = qs(b, 'svg'), lbl = prim ? qs(b, 'span') : null;
  let m = mMap.get(b);
  if (m) dropT(m.t);
  else {
    const w = prim ? Math.ceil(b.getBoundingClientRect().width) : 0;
    m = { ic: origIc || qs(svg, 'use')?.getAttribute('href')?.slice(3) || '', lbl: lbl?.textContent || '', mw: b.style.minWidth || '', t: null };
    mMap.set(b, m);
    if (w > 0) b.style.minWidth = `${w}px`;
  }
  cls(b, 'is-done', 1);
  if (svg) setIc(svg, 'check');
  if (lbl) lbl.textContent = DONE[act] || 'Готово';
  m.t = later(() => {
    cls(b, 'is-done', 0);
    if (svg && m.ic) setIc(svg, m.ic);
    if (lbl) lbl.textContent = m.lbl;
    if (prim) b.style.minWidth = m.mw;
    mMap.delete(b);
  }, prim ? 1800 : 1500);
};

const flashCopied = (n) => { if (!n) return; dropT(mMap.get(n)); cls(n, 'is-copied', 1); mMap.set(n, later(() => { cls(n, 'is-copied', 0); mMap.delete(n); }, 1500)); };

const showBar = (tone, text, actLbl, onAct) => {
  dropT(barTmr); barTmr = null;
  if (barEl) { cls(barEl.parentNode, 'has-status-bar', 0); barEl.remove(); barEl = null; if (!text) return syncSize(); }
  const host = surf === E ? embS : surf === I ? inlS : surf === K ? dekS : null;
  if (!text || closed || !host) return;
  const al = tone === WT || tone === 'danger';
  const ic = { success: 'check', [WT]: 'alert-triangle', danger: 'shield-alert' }[tone] || 'shield-check';
  barEl = div('card-status-bar', { _tone: tone, role: al ? 'alert' : 'status', 'aria-live': tone === 'danger' ? 'assertive' : 'polite' }, [
    div('card-status-left', 0, [mkIc(ic, 14), sp('card-status-text', text)]),
    div('card-status-actions', 0, [
      actLbl && onAct && mkBtn('btn btn-xs card-status-action', { t: actLbl, on: () => { showBar(); onAct(); } }),
      mkBtn('icon-btn card-status-close', { title: 'Скрыть', [AL]: 'Скрыть', on: () => showBar() }, [mkIc('x', 12)]),
    ]),
  ]);
  cls(host, 'has-status-bar', 1); host.appendChild(barEl); syncSize();
  barTmr = later(showBar, al ? 5000 : 2600);
};

const payloadOf = (r) => {
  if (!r || typeof r !== 'object') return null;
  if (r.structuredContent) return r.structuredContent;
  for (const b of r.content || []) { const s = b?.type === 'text' ? tr(b.text) : ''; if (s[0] === '{' && s.at(-1) === '}') try { return JSON.parse(s); } catch {} }
  return null;
};

const callTool = async (name, args) => {
  const raw = await client.callServerTool({ name, arguments: args });
  if (raw?.isError) throw new Error(tr(payloadOf(raw)?.message || raw.content?.find((b) => b?.type === 'text' && b.text)?.text) || 'Сбой');
  return payloadOf(raw) || {};
};

const rowBtn = (k, act) => {
  const r = [...((surf === E ? embSlot : surf === I ? inlL : dekL)?.children || [])].find((c) => c.dataset?.key === k);
  return r && qs(r, `[data-act="${act === RA && qs(r, '[data-act="exec"]') ? 'exec' : 'primary'}"]`);
};

const runAct = (it, act, extra, b, ic) => {
  const k = iKey(it) || 'g';
  return withLock(`f:${k}:${act}`, b, async () => {
    try {
      const d = await callTool('app_file_action', { action: act, path: it?.path, file_id: it?.id || undefined, ...extra });
      if (isA(d.files)) {
        files = d.files;
        if (focused.length) {
          const m = new Map(files.map((f) => [nKey(f?.path), f]));
          focused = focused.map((x) => { const f = m.get(nKey(x?.path)); return f ? { ...f, title: x.title || f.title, role: x.role || f.role, group: x.group || f.group } : act === 'remove' ? null : x; }).filter(Boolean);
        }
        render();
      }
      if (d.requires_confirm) { confKey = iKey(it); confTrig = b; render(); syncSize(); return d; }
      if (d.ok === false) { showBar(WT, d.message || 'Отклонено'); return d; }
      morphBtn(act === RA && (!b?.isConnected || !hasC(b, 'btn-row-primary')) ? (rowBtn(k, act) || b) : b, act, ic);
      if (act === RA) showBar('success', d.message || `Запущено: ${it?.name || trunc(it?.path, 36) || 'файл'}`);
      else if (act === 'clear_unpinned' || act === 'remove') showBar('success', d.message || 'Обновлено');
      return d;
    } catch (e) { showBar('danger', `Ошибка: ${e.message || 'сбой'}`); return { ok: false }; }
  });
};

const reqExec = (it, b) => {
  if (!it) return;
  if (isUnc(it.path)) return showBar(WT, 'UNC-путь заблокирован.');
  if (!safeCfg) { confKey = ''; return runAct(it, RA, { confirm_execute: true }, b, 'play'); }
  const k = iKey(it); confKey = confKey === k ? '' : k; confTrig = b; render(); syncSize();
};

const copyPath = (it, b, pNode) => {
  const txt = it?.path;
  if (!txt) return;
  withLock(`f:${iKey(it)}:copy`, b, async () => {
    let ok = false;
    if (conn) try { ok = (await callTool('app_file_action', { action: 'copy_path', path: txt, file_id: it?.id || undefined })).ok !== false; } catch {}
    if (!ok) {
      try { await navigator.clipboard.writeText(txt); ok = true; } catch {}
      if (!ok) try { const ta = el('textarea', 0, { readonly: true }); ta.value = txt; ta.style.cssText = 'position:absolute;left:-9999px'; D.body.appendChild(ta); ta.select(); ok = D.execCommand('copy'); ta.remove(); } catch {}
    }
    ok ? (morphBtn(b, '', 'copy'), flashCopied(pNode)) : showBar(WT, 'Нажмите Ctrl+C.');
  });
};

const prevFile = (it, b) => {
  if (!it) return;
  const uri = fileUri(it.file_uri || it.path), fb = () => runAct(it, 'open_default');
  if (!uri.startsWith('file:///')) return showBar(WT, 'Нет file:/// URI.', S_OPEN, fb);
  withLock(`f:${iKey(it)}:prev`, b, async () => {
    try {
      const r = await client.request({ method: 'com.google.antigravity/toggle-aux-pane', params: { tabType: 'fileView', uri } });
      r?.isError ? showBar(WT, S_NO_PREV, S_OPEN, fb) : morphBtn(b, '', 'eye');
    } catch (e) {
      showBar(WT, e?.code === -32601 || String(e?.message).includes('-32601') ? 'Превью не поддерживается.' : S_NO_PREV, S_OPEN, fb);
    }
  });
};

const syncOrder = (p, list) => {
  const keep = new Set(list);
  for (const c of [...p.children]) if (!keep.has(c)) c.remove();
  list.forEach((n, i) => { if (p.children[i] !== n) p.insertBefore(n, p.children[i] || null); });
};

const bindCopy = (n, w) => {
  const cp = (ev) => { ev.stopPropagation(); copyPath(w[0], qs(w[9], '[data-act="copy"]'), ev.currentTarget); };
  on(n, 'click', cp);
  on(n, 'keydown', (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); cp(ev); } });
};

const mkConfirm = (wrap, w) => {
  const bin = isBin(w[0]), name = w[0]?.name || trunc(w[0]?.path, 32) || 'файл';
  const close = () => { confKey = ''; render(); syncSize(); };
  const bRun = mkBtn('btn btn-xs btn-danger-solid', { on: async () => { const it = w[0]; close(); await runAct(it, RA, { confirm_execute: true }, rowBtn(iKey(it), RA), 'play'); } }, [mkIc('play', 14), sp(0, S_RUN)]);
  const bEd = bin ? null : mkBtn('btn btn-xs', { on: () => { const it = w[0]; close(); runAct(it, 'edit', 0, qs(wrap, '[data-act="primary"]'), 'edit-3'); } }, [mkIc('edit-3', 14), sp(0, S_ED)]);
  const bCan = mkBtn('btn btn-xs btn-ghost', { t: 'Отмена', on: () => { close(); confTrig?.focus(); } });
  return [
    div('inline-confirm-bar', { role: 'alertdialog', [AL]: `${S_RUN} ${name}` }, [
      div('inline-confirm-msg', 0, [mkIc('alert-triangle', 14), sp(0, S_RUN), sp('inline-confirm-name', name, { title: w[0]?.path || name })]),
      div('inline-confirm-actions', 0, [bRun, bEd, bCan]),
    ]),
    bin ? bCan : bEd,
  ];
};

const actFn = (a, ic) => (x, b) => runAct(x, a, 0, b, ic);
const REV_FN = actFn('reveal', S_FREV);

const patchActions = (w, it, sf, first, cOpen) => {
  const box = w[9], bin = isBin(it), ex = isEx(it), dir = isDir(it), nat = sf === E, icons = [];
  const I_ = (a, ic, ti, cl, fn, nt = nat) => icons.push([a, ic, ti, cl, fn, 0, 0, nt]);
  const prim = bin ? ['primary', 'play', safeCfg ? S_CONF : S_RUN, `btn-exec-primary is-exec${cOpen ? ' is-active' : ''}`, reqExec, S_RUN, 'bin', 1]
    : ex ? ['primary', 'edit-3', S_ED, '', actFn('edit', 'edit-3'), S_ED, 'scr', 1]
      : dir ? ['primary', S_FREV, 'Открыть папку', '', actFn('open_folder', S_FREV), 'Открыть папку', 'dir', 1]
        : ['primary', 'external-link', S_OPEN, '', actFn('open_default', 'external-link'), S_OPEN, 'file', 1];
  if (ex && !bin) I_('exec', 'play', safeCfg ? S_CONF : S_RUN, `is-warn${cOpen ? ' is-active' : ''}`, reqExec);
  if (!dir) I_('reveal', S_FREV, S_REV, '', REV_FN);
  I_('copy', 'copy', 'Копировать путь', '', (x, b) => copyPath(x, b, w[8]));
  if (!dir && !bin && it?.preview_supported) I_('preview', 'eye', 'Превью в Antigravity', '', prevFile);
  if (sf === K) {
    I_('pin', 'pin', it?.pinned ? 'Открепить' : 'Закрепить', it?.pinned ? 'is-pinned' : 'act-secondary', actFn('pin', 'pin'), 0);
    I_('remove', 'trash-2', 'Убрать', 'is-danger', actFn('remove', 'trash-2'), 0);
  }
  if (!nat && icons.length) {
    if (first) for (const x of icons) x[3] = `${x[3]} tip-below`.trim();
    icons[icons.length - 1][3] = `${icons[icons.length - 1][3]} tip-end`.trim();
  }
  const cur = new Map([...box.children].map((c) => [c.dataset?.act, c]));
  const syncB = ([a, ic, ti, cl, fn, lb, v, nt]) => {
    const base = `${lb ? 'btn-row-primary' : 'icon-btn'}${cl ? ` ${cl}` : ''}`;
    let n = cur.get(a);
    if (!n || (v && n.dataset.variant !== v)) {
      n = mkBtn(base, { [AL]: ti, _act: a, ...(v ? { _variant: v } : 0), ...(nt ? { title: ti } : { _tip: ti }), on: () => fn(w[0], n) }, lb ? [mkIc(ic, 14), sp(0, lb)] : [mkIc(ic, 15)]);
    } else {
      setCls(n, base); sa(n, AL, ti);
      nt ? (n.title = ti, delete n.dataset.tip) : (n.removeAttribute('title'), n.dataset.tip = ti);
    }
    return n;
  };
  const want = [syncB(prim), ...icons.map(syncB)];
  if (sf === E) want.push(cur.get('sep') || sp('action-sep', undefined, { _act: 'sep', 'aria-hidden': 'true' }), syncB(['expand', 'panel-right', 'Все файлы File Deck', 'act-studio', expandDeck, 0, 0, 1]));
  syncOrder(box, want);
};

const mkWrap = (key) => {
  const svg = mkIc('file', 16), ic = div('file-icon', { 'aria-hidden': 'true' }, [svg]);
  const tEl = sp('file-title'), l1 = div('file-line1', 0, [tEl]), rEl = sp('file-role'), sep = sp('file-path-sep', ' \u00B7 ');
  const pEl = sp('file-path-mono', undefined, { role: 'button', tabindex: '0' }), l2 = div('file-line2');
  const main = div('file-main', 0, [l1, l2]), acts = div('file-actions'), row = div('file-row', 0, [ic, main, acts]);
  const wrap = div('file-item-wrap', { _key: key, _nk: `i:${key}` }, [row]);
  wrap._ = [null, row, ic, svg, main, l1, tEl, l2, pEl, acts, rEl, sep];
  bindCopy(pEl, wrap._);
  return wrap;
};

const patchWrap = (wrap, it, sf, first) => {
  const w = wrap._;
  w[0] = it;
  const bin = isBin(it), ex = isEx(it), miss = it?.exists === false, k = iKey(it), cOpen = Boolean(k) && confKey === k;
  const rn = it?.name || '', rt = tr(it?.title), rr = tr(it?.role), dist = Boolean(rt) && lc(rt) !== lc(rn);
  const [mIc, mTn] = META[catOf(it)] || ['file', ''];

  cls(w[1], 'is-embed', sf === E); cls(w[1], 'pinned', it?.pinned); cls(w[1], 'is-missing', miss);
  w[2].className = `file-icon${ex ? ' is-exec' : mTn ? ` ${mTn}` : ''}${miss ? ' is-missing' : ''}`;
  setIc(w[3], bin ? 'app-window' : ex ? 'terminal' : mIc, sf === E ? 18 : 16);

  setTxt(w[6], dist ? rt : rn || it?.path || ''); w[6].title = dist ? `${rt} (${rn})` : it?.path || rn;
  const tag = (i, show, c, txt, ti) => {
    if (show) { const n = w[i] || (w[i] = sp(c)); setTxt(n, txt); if (ti) n.title = ti; if (n.parentNode !== w[5]) w[5].appendChild(n); }
    else w[i]?.remove();
  };
  tag(12, dist && rn, 'file-name-tag', rn, rn);
  tag(13, ex, 'exec-tag', extOf(it).slice(1) || (bin ? 'exe' : 'script'));
  tag(14, miss, 'missing-tag', 'Не найден');

  const pt = it?.path || '', pv = trunc(rr ? it?.parent_dir || pt : pt, sf === E ? (rr ? 54 : 58) : (rr ? 44 : 48));
  w[7].title = rr ? `${rr} \u2014 ${pt}` : pt; setTxt(w[8], pv); cls(w[8], 'file-path-suffix', rr); w[8].title = pt ? `Копировать: ${pt}` : '';
  if (rr) { setTxt(w[10], rr); syncOrder(w[7], pv ? [w[10], w[11], w[8]] : [w[10]]); } else syncOrder(w[7], [w[8]]);

  if (!compact && pt) {
    if (!w[15]) { w[15] = div('file-path-expanded', { role: 'button', tabindex: '0' }); bindCopy(w[15], w); }
    setTxt(w[15], pt); w[15].title = `Копировать: ${pt}`;
    if (w[15].parentNode !== w[4]) w[4].appendChild(w[15]);
  } else w[15]?.remove();

  patchActions(w, it, sf, first, cOpen);
  cls(wrap, 'has-confirm', cOpen);
  if (cOpen && !w[16]) { const [bar, fe] = mkConfirm(wrap, w); w[16] = bar; wrap.appendChild(bar); fe?.focus(); syncSize(); }
  else if (!cOpen && w[16]) { w[16].remove(); w[16] = null; syncSize(); }
};

const patchList = (box, items, sf, grouped) => {
  if (!box) return;
  const ex = new Map([...box.children].map((c) => [c.dataset?.nk, c])), want = [];
  if (!items?.length) {
    const fl = sf === K && files.length > 0, msg = sf === E ? 'Нет файла' : fl ? 'Не найдено' : 'Пусто';
    const n = ex.get('empty') || div('empty-state', { _nk: 'empty' }, [mkIc(fl ? 'search' : 'folder', 18), div('empty-title', { t: msg })]);
    setTxt(qs(n, '.empty-title'), msg); want.push(n);
  } else {
    let i = 0;
    const push = (it) => { const k = iKey(it) || `r${i}`, w = ex.get(`i:${k}`) || mkWrap(k); patchWrap(w, it, sf, i++ === 0); want.push(w); };
    const gs = new Set(items.map((x) => tr(x?.group)).filter(Boolean));
    if (!grouped || gs.size < 2) for (const it of items) push(it);
    else {
      const bk = new Map(), rest = [];
      for (const it of items) { const g = tr(it?.group); g ? (bk.get(g) || bk.set(g, []).get(g)).push(it) : rest.push(it); }
      if (rest.length) bk.set('Прочее', rest);
      for (const [gn, ls] of bk) { want.push(ex.get(`g:${gn}`) || div('file-group-head', { t: gn, _nk: `g:${gn}` })); for (const it of ls) push(it); }
    }
  }
  syncOrder(box, want);
};

function render() {
  if (root) { root.dataset.surface = surf; root.dataset.layout = lay; }
  if (surf === E) patchList(embSlot, focused[0] || files[0] ? [focused[0] || files[0]] : [], E, 0);
  else if (surf === I) {
    const ls = focused.length ? focused : files.slice(0, 6);
    setTxt(inlT, fTitle || 'Файлы ответа'); setTxt(inlB, String(ls.length));
    patchList(inlL, ls, I, 1);
  } else if (surf === K) {
    const q = lc(tr(query));
    const vis = files.filter((it) => {
      if (!it || typeof it !== 'object') return false;
      const c = catOf(it);
      if (catF !== 'all' && (catF === 'media' ? c !== 'media' && c !== 'image' : catF === 'script' ? c !== 'script' && c !== 'executable' && !isEx(it) : c !== catF)) return false;
      return !q || lc([it.title, it.role, it.group, it.name, it.path, it.ext].join(' ')).includes(q);
    });
    setTxt(dekT, fTitle && !prevSurf ? fTitle : 'File Deck'); setTxt(dekB, String(vis.length));
    cls(btnCol, 'hidden', !prevSurf);
    for (const c of chips) cls(c, 'active', c.dataset.cat === catF);
    patchList(dekL, vis, K, 0);
  }
}

const switchSurf = (next, prev) => { prevSurf = prev; surf = next; confKey = ''; showBar(); render(); syncSize(); };

function expandDeck() {
  if (surf === K) return;
  if (!files.length && focused.length) files = [...focused];
  switchSurf(K, surf);
  if (deckBusy) return;
  withLock('deck:load', btnExp, async () => {
    deckBusy = 1;
    try { const d = await callTool('app_get_state', { include_health: false }); applyCfg(d.settings); if (isA(d.files)) files = d.files; render(); syncSize(); }
    catch (e) { showBar('danger', `Ошибка: ${e.message || 'сбой'}`); }
    finally { deckBusy = 0; }
  });
}

const applyView = (rl, n, sm) => {
  lay = LAY_RE.test(rl) ? rl : n === 1 ? E : n <= 4 ? I : 'compact';
  surf = lay === K || sm === 'studio' ? K : (sm === E || lay === E) ? E : (sm === I || lay === I || lay === 'compact') ? I : n > 1 ? I : E;
  prevSurf = ''; settle();
};
const onKey = (ev) => { if (ev.key === 'Escape') { if (confKey) { confKey = ''; render(); syncSize(); confTrig?.focus(); } else if (barEl) showBar(); } };
const cleanup = (cl) => {
  if (closed) return;
  closed = 1; ro?.disconnect(); ro = null;
  if (raf !== null) { cancelAnimationFrame(raf); raf = null; }
  for (const id of tmrs) clearTimeout(id);
  tmrs.clear(); barTmr = null; preQ.length = 0; locks.clear();
  D.removeEventListener('keydown', onKey); W.removeEventListener('pagehide', onHide);
  if (cl) client.close();
};
const onHide = () => cleanup(1);

on(btnExp, 'click', expandDeck);
on(btnCol, 'click', () => prevSurf && prevSurf !== K && switchSurf(prevSurf, ''));
on(btnClr, 'click', () => runAct(null, 'clear_unpinned', 0, btnClr, 'trash-2'));
on(dekQ, 'input', (e) => { query = e.target.value || ''; render(); syncSize(); });
for (const c of chips) on(c, 'click', () => { catF = c.dataset.cat || 'all'; render(); syncSize(); });
on(D, 'keydown', onKey); on(W, 'pagehide', onHide);

client.ontoolinput = (p) => {
  const a = p?.arguments && typeof p.arguments === 'object' ? p.arguments : p;
  if (!a || typeof a !== 'object') return;
  const items = parseInput(a), rl = lc(tr(a.layout));
  if (!items.length && !LAY_RE.test(rl)) return;
  focused = items; if (tr(a.title)) fTitle = clean(a.title, 72);
  applyView(rl, items.length, '');
};
client.ontoolresult = (r) => {
  const pl = payloadOf(r);
  if (!pl || typeof pl !== 'object') return;
  applyCfg(pl.settings);
  if (isA(pl.files)) files = pl.files;
  if (isA(pl.focusedItems)) focused = pl.focusedItems;
  else if (pl.focusedPaths?.length) { const m = new Map(files.map((f) => [nKey(f?.path), f])); focused = pl.focusedPaths.map((p) => m.get(nKey(p)) || optItem(p)).filter(Boolean); }
  if (tr(pl.title)) fTitle = tr(pl.title);
  applyView(lc(tr(pl.layout)), focused.length, pl.surfaceMode || '');
};
client.ontoolcancelled = () => { if (surf === P) { surf = E; settle(); showBar(WT, 'Загрузка отменена.'); } };
client.onhostcontextchanged = applyTheme;
client.onteardown = () => cleanup(0);

const drainQ = (run) => { for (const q of preQ.splice(0, preQ.length)) { setBusy(q.b, 0); if (run) Promise.resolve().then(q.run).catch(() => {}); } };
(async () => {
  try {
    await client.connect();
    if (closed) return;
    conn = 1; applyTheme(client.getHostContext());
    if (pendSize && surf !== P) { pendSize = 0; syncSize(); }
    drainQ(1);
  } catch (e) {
    drainQ(0);
    if (!closed && surf !== P) showBar('danger', `Нет связи: ${e.message || 'сбой'}`);
  }
})();
