/* Assets: every file the game is made of (the linked game's folder, read through its connector) and the project's
 * own library, beside what the rest of the project says about them.
 *
 *   Browse      the files by folder, as a grid of pictures or a list; filters by kind, place, status and tag; one
 *               file or many picked are shown and edited in the inspector on the right
 *   Production  how far along the assets are (overall and act by act), the planned ones, what is still missing
 *   Checks      files named but not there, unused, too big, duplicates, someone else's with no licence
 *
 * What is written about a file (status, tags, links, credits, notes) saves at once (PUT /api/assets/meta). Changing the
 * files (add, replace, move, delete) goes through the server: in the game only through its connector, never while the
 * game's editor has it open, and every change can be undone.
 */
(function () {
  'use strict';
  const CS = window.cassetto;
  const EMB = !!(CS && CS.embedded);
  const K = window.CassettoKeys;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function btn(label, cls, onClick, title) { const b = el('button', cls || 'btn', label); b.type = 'button'; if (onClick) b.addEventListener('click', onClick); if (title) b.title = title; return b; }
  function icon(d, w = 1.4) { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('aria-hidden', 'true'); s.innerHTML = `<path d="${d}" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`; return s; }
  const plural = (n, w, ws) => `${n} ${n === 1 ? w : (ws || w + 's')}`;
  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } };
  const api = (m, p, b) => CS.api(m, p, b);
  const IC = {
    image: 'M2.5 3h11v10h-11z M2.5 10.5l3-3 3 3 2-2 3 3 M10.5 6h.01',
    model: 'M8 1.8 13.5 5v6L8 14.2 2.5 11V5z M2.5 5 8 8.2 13.5 5 M8 8.2v6',
    audio: 'M6 11.5V3.5l7-1.5v8 M6 11.5a2 2 0 1 1-4 0 2 2 0 0 1 4 0z M13 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0z',
    video: 'M2 4h9v8H2z M11 7l3-2v6l-3-2',
    font: 'M3 13 7 3h2l4 10 M4.6 9.5h6.8',
    scene: 'M2 5.5 8 2.5l6 3v5l-6 3-6-3z M2 5.5l6 3 6-3M8 8.5v5',
    script: 'M5.5 4 2 8l3.5 4 M10.5 4 14 8l-3.5 4 M9 3 7 13',
    shader: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2z M8 2v12 M8 2a6 6 0 0 1 0 12',
    resource: 'M3 2.5h7l3 3v8H3z M10 2.5v3h3 M5.5 9h5 M5.5 11.5h3',
    data: 'M3 2.5h7l3 3v8H3z M10 2.5v3h3 M5.5 8h5 M5.5 10h5 M5.5 12h3',
    other: 'M4 1.5h5l3 3v10H4z M9 1.5v3h3',
    chev: 'M4 6l4 4 4-4',
    x: 'M4 4l8 8M12 4l-8 8',
    open: 'M9 2.5h4.5V7 M13.5 2.5 7 9 M11.5 9.5v4h-9v-9h4',
    folder: 'M1.5 4.5a1 1 0 0 1 1-1h3.2l1.5 1.5h6.3a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z',
    play: 'M5 3.5v9l7-4.5z', pause: 'M5 3.5v9 M11 3.5v9',
    plus: 'M8 3.5v9M3.5 8h9',
    check: 'M3 8.5 6.5 12 13 4.5',
    person: 'M8 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 14c.5-3 2.5-4.5 5-4.5s4.5 1.5 5 4.5',
    item: 'M3 5.5h10v8H3z M6 5.5V4a2 2 0 0 1 4 0v1.5',
  };
  const KIND_COLOR = (k) => `var(--kd-${k || 'other'})`;
  const STATUS = [['', 'Not set', 'Nobody said yet'], ['placeholder', 'Placeholder', 'Stands in until the real one is made'], ['draft', 'Draft', 'The real one, not finished'], ['final', 'Final', 'Done']];
  const STATUS_LABEL = { '': 'Not set', todo: 'To do', placeholder: 'Placeholder', draft: 'Draft', final: 'Final' };
  const STATUS_COLOR = (s) => (s ? `var(--st-${s})` : 'transparent');
  const ORIGINS = [['', 'Not said'], ['own', 'Own work'], ['third', 'Someone else'], ['generated', 'Made with a tool']];
  const MEDIA = new Set(['image', 'model', 'audio', 'video', 'font']);
  const THUMBABLE = new Set(['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tga', '.psd', '.tif', '.tiff', '.dds', '.ico', '.svg']);
  const MODEL3D = new Set(['.glb', '.gltf', '.obj']);
  const PLAYABLE = new Set(['.ogg', '.opus', '.wav', '.mp3', '.flac', '.m4a']);
  const VIDEO = new Set(['.webm', '.mp4', '.ogv', '.m4v', '.mov']);
  const FONTS = new Set(['.ttf', '.otf', '.woff', '.woff2']);
  const TEXTY = new Set(['script', 'shader', 'data', 'resource', 'scene']);
  const fileUrl = (key, w) => `/api/assets/file?key=${encodeURIComponent(key)}${w ? `&w=${w}` : ''}`;
  const human = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(2)} GB`);
  const dirOf = (p) => (p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '');
  const extOf = (p) => { const n = p.slice(p.lastIndexOf('/') + 1); const i = n.lastIndexOf('.'); return i > 0 ? n.slice(i).toLowerCase() : ''; };
  const srcName = (s) => (s === 'library' ? 'the project’s library' : 'the game');

  /* ------------------------------------------------------------------ state */
  const pid = () => { const p = CS.project && CS.project(); return p ? p.id : 'solo'; };
  const S = {
    D: null, view: 'browse', sel: new Set(), anchor: null, q: '',
    kind: lsGet('assets:kind') || '', src: lsGet('assets:src') || '', status: '*', tag: '',   // status '*': any; '': not set
    ref: null,                    // {ref, label} the assets of a scene, character, item…
    layout: lsGet('assets:layout') || 'grid', tile: +(lsGet('assets:tile') || 132), sort: ['path', 1],
    shut: new Set(JSON.parse(lsGet(`assets:shut:${pid()}`) || '[]')), shown: new Map(),
    loading: null, reloadTimer: 0, quietUntil: 0, dispose: null, refKeys: null,
  };
  const all = () => (S.D ? S.D.assets : []);
  const byKey = () => { if (!S._by || S._byD !== S.D) { S._by = new Map(all().map((a) => [a.key, a])); S._byD = S.D; } return S._by; };
  const get = (k) => byKey().get(k) || null;
  const kindLabel = (k) => ((S.D.kinds || []).find((x) => x[0] === k) || [k, k])[1];
  const nameOf = (kind, id) => {
    const D = S.D, L = { scene: D.scenes, character: D.cast, item: D.items, chart: D.charts }[kind];
    if (kind === 'act') { const a = (D.acts || []).find((x) => x[0] === id); return a ? `Act ${a[0]}${a[1] ? ' · ' + a[1] : ''}` : `Act ${id}`; }
    const x = (L || []).find((q) => q[0] === id); return x ? String(x[1]).split(',')[0] : id;
  };
  const refLabel = (r) => { const [k, ...rest] = r.split(':'); return nameOf(k, rest.join(':')); };
  const REF_ICON = { scene: IC.scene, character: IC.person, item: IC.item, act: 'M2.5 2.5h11v11h-11z M2.5 6h11', chart: 'M2.5 3h4v3h-4z M9.5 3h4v3h-4z M6 11h4v3H6z M4.5 6v2.5h7V6 M8 8.5V11' };

  /* ------------------------------------------------------------------ talking to the person */
  let toastTimer = 0;
  function toast(msg, kind, action) {
    const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (kind === 'bad' ? ' bad' : '');
    if (action) t.append(btn(action.label, '', () => { t.hidden = true; action.run(); }));
    t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, kind === 'bad' ? 9000 : 4500);
  }
  function modal(build, wide) {
    const m = $('#modal'), box = $('#modal-box');
    box.textContent = ''; box.className = 'modal-box' + (wide ? ' wide' : '');
    const close = () => { m.hidden = true; box.textContent = ''; };
    build(box, close);
    m.hidden = false;
    const f = box.querySelector('input:not([type=radio]):not([type=checkbox]), textarea, select, button.primary'); if (f) f.focus();
    m.onclick = (e) => { if (e.target === m) close(); };
    box.onkeydown = (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
    return close;
  }
  function head(box, title, text) { box.append(el('h2', '', title)); if (text) box.append(el('p', '', text)); }
  function lightbox(url) {
    const lb = el('div', 'lightbox'); const i = el('img'); i.src = url; i.alt = ''; lb.append(i);
    Object.assign(lb.style, { position: 'fixed', inset: '0', zIndex: 60, background: 'rgba(8,12,16,.88)', display: 'grid', placeItems: 'center', padding: '30px', cursor: 'zoom-out' });
    Object.assign(i.style, { maxWidth: '100%', maxHeight: '100%', objectFit: 'contain', imageRendering: 'auto' });
    lb.onclick = () => lb.remove();
    document.addEventListener('keydown', function k(e) { if (e.key === 'Escape') { lb.remove(); document.removeEventListener('keydown', k); } });
    document.body.append(lb);
  }
  const status = (state, text) => { if (CS.status) CS.status(state, text); };

  /* ------------------------------------------------------------------ loading */
  async function load() {
    if (S.loading) return S.loading;
    S.loading = (async () => {
      try {
        S.D = await api('GET', '/api/assets/index');
        for (const k of [...S.sel]) if (!get(k)) S.sel.delete(k);
        for (const p of S.D.problems || []) if (!S.told) { S.told = true; toast(p, 'bad'); }
        if (S.ref) S.refKeys = null;
        render();
      } catch (e) {
        if (e.code === 'no_project') return;
        toast(`Couldn’t read the assets: ${e.message}`, 'bad');
      } finally { S.loading = null; }
    })();
    return S.loading;
  }
  function reloadSoon(ms = 300) { clearTimeout(S.reloadTimer); S.reloadTimer = setTimeout(load, ms); }
  async function refKeys() {
    if (!S.ref) return null;
    if (S.refKeys) return S.refKeys;
    try {
      const r = await api('POST', '/api/core/call/assets.for_refs', { args: [[S.ref.ref]], caller: 'assets' });
      S.refKeys = new Map((r.result[S.ref.ref] || []).map((x) => [x.key, x.by]));
    } catch (e) { S.refKeys = new Map(); }
    return S.refKeys;
  }

  /* ------------------------------------------------------------------ what is shown */
  function filtered() {
    const q = S.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const rk = S.ref ? S.refKeys : null;
    return all().filter((a) => {
      if (S.kind && a.kind !== S.kind) return false;
      if (S.src && a.src !== S.src) return false;
      if (S.status !== '*' && a.status !== S.status) return false;
      if (S.tag && !a.tags.includes(S.tag)) return false;
      if (rk && !rk.has(a.key)) return false;
      if (q.length) { const hay = `${a.path} ${a.tags.join(' ')} ${a.notes} ${a.author}`.toLowerCase(); if (!q.every((w) => hay.includes(w))) return false; }
      return true;
    });
  }
  function render() {
    if (!S.D) return;
    $$('#views-seg button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.view === S.view)));
    for (const v of ['browse', 'production', 'checks']) $(`#v-${v}`).hidden = S.view !== v;
    const warn = (S.D.checks || []).filter((c) => c.level === 'warn').length;
    const cc = $('#checks-count'); cc.hidden = !warn; cc.textContent = String(warn);
    const ub = $('#btn-undo'); ub.hidden = !S.D.last;
    if (S.D.last) ub.title = `Undo: ${S.D.last.text}`;
    const n = all().length, c = S.D.connector;
    $('#view-note').textContent = !S.D.linked ? `${plural(n, 'file')} · no game linked: the project’s library`
      : !c ? `${plural(n, 'file')} · the linked game can’t be read`
        : `${plural(n, 'file')} · read by ${c.name}${S.D.stopped ? ' · stopped at 60,000 files' : ''}`;
    $('#view-note').title = S.D.left_out ? `Left out: ${S.D.left_out}` : '';
    if (S.view === 'browse') renderBrowse();
    if (S.view === 'production') renderProduction();
    if (S.view === 'checks') renderChecks();
    renderInspector();
    fillLists();
  }
  function setView(v) { S.view = v; render(); }

  function fillLists() {
    const tags = new Set(); for (const a of all()) for (const t of a.tags) tags.add(t);
    const dl = $('#dl-tags'); dl.textContent = ''; for (const t of [...tags].sort()) { const o = el('option'); o.value = t; dl.append(o); }
  }
  function foldersOf(src) { const s = new Set(); for (const a of all()) if (a.src === src) { let d = dirOf(a.path); while (d) { s.add(d); d = dirOf(d); } } return [...s].sort(); }
  function folderList(src) { const dl = $('#dl-folders'); dl.textContent = ''; for (const d of foldersOf(src)) { const o = el('option'); o.value = d; dl.append(o); } }

  /* ------------------------------------------------------------------ browse */
  async function renderBrowse() {
    const box = $('#v-browse');
    const keep = box.scrollTop;
    if (S.ref && !S.refKeys) await refKeys();
    box.textContent = '';
    box.style.setProperty('--tile', `${S.tile}px`);
    if (!all().length) { box.append(blankState()); return; }
    // the filters
    const f = el('div', 'filters');
    const chips = el('div', 'kchips');
    const chip = (k, label, n) => {
      const b = el('button', 'kchip'); b.type = 'button'; b.setAttribute('aria-pressed', String(S.kind === k));
      if (k) { const m = el('span', 'm'); b.style.setProperty('--kc', KIND_COLOR(k)); b.append(m); }
      b.append(document.createTextNode(label), el('em', '', String(n))); b.disabled = !n && S.kind !== k;
      b.addEventListener('click', () => { S.kind = S.kind === k ? '' : k; lsSet('assets:kind', S.kind); renderBrowse(); });
      return b;
    };
    chips.append(chip('', 'All', all().length));
    for (const [k, label, n] of S.D.kinds) if (n) chips.append(chip(k, label, n));
    f.append(chips, el('span', 'sep'));
    const sel = (opts, value, on, label) => { const s = el('select', 'txt'); s.setAttribute('aria-label', label); for (const [v, t] of opts) { const o = el('option', '', t); o.value = v; s.append(o); } s.value = value; s.addEventListener('change', () => on(s.value)); return s; };
    const nLib = all().filter((a) => a.src === 'library').length;
    f.append(sel([['', 'Everywhere'], ['game', 'In the game'], ['library', `In the library (${nLib})`]], S.src, (v) => { S.src = v; lsSet('assets:src', v); renderBrowse(); }, 'Where'));
    f.append(sel([['*', 'Any status'], ...STATUS.map(([v, t]) => [v, t])], S.status, (v) => { S.status = v; renderBrowse(); }, 'Status'));
    const tags = [...new Set(all().flatMap((a) => a.tags))].sort();
    if (tags.length) f.append(sel([['', 'Any tag'], ...tags.map((t) => [t, `#${t}`])], S.tag, (v) => { S.tag = v; renderBrowse(); }, 'Tag'));
    f.append(el('span', 'grow')); f.lastChild.style.flex = '1';
    const lay = el('div', 'seg small');
    for (const [v, t] of [['grid', 'Grid'], ['list', 'List']]) { const b = btn(t, '', () => { S.layout = v; lsSet('assets:layout', v); renderBrowse(); }, `${t} (${K ? K.label('assets.layout') : 'V'})`); b.setAttribute('aria-pressed', String(S.layout === v)); lay.append(b); }
    if (S.layout === 'grid') {
      const sz = el('label', 'size'); const r = el('input'); r.type = 'range'; r.min = '72'; r.max = '280'; r.step = '4'; r.value = String(S.tile); r.setAttribute('aria-label', 'Thumbnail size');
      r.addEventListener('input', () => { S.tile = +r.value; lsSet('assets:tile', r.value); box.style.setProperty('--tile', `${S.tile}px`); });
      r.addEventListener('change', () => renderBrowse());
      sz.append(icon(IC.image), r); f.append(sz);
    }
    f.append(lay);
    box.append(f);
    if (S.ref) {
      const rb = el('div', 'refbar'); const [rk, ...rid] = S.ref.ref.split(':');
      rb.append(icon(REF_ICON[rk] || IC.other), document.createTextNode('The assets of '), el('b', '', S.ref.label || refLabel(S.ref.ref)),
        document.createTextNode(` · ${plural((S.refKeys || new Map()).size, 'file')}${rk === 'scene' ? ': its file in the game, what that uses, and what is linked to it' : ': linked to them, and what the game keeps for them'}`));
      rb.append(el('span', 'grow')); rb.lastChild.style.flex = '1';
      if (EMB && rk === 'scene') rb.append(btn('Show in Plastico', 'btn small', () => CS.navigate('plastico', { scene: rid.join(':') })));
      if (EMB && rk === 'character') rb.append(btn('Their sheet', 'btn small', () => CS.navigate('characters', { character: rid.join(':') })));
      rb.append(btn('Plan an asset for it…', 'btn small', () => openPlan({ links: [S.ref.ref], name: '' })));
      const x = btn('', 'btn small icon ghost', () => { S.ref = null; S.refKeys = null; renderBrowse(); }, 'Show every asset again'); x.append(icon(IC.x)); x.setAttribute('aria-label', 'Show every asset again');
      rb.append(x); box.append(rb);
    }
    const xs = filtered();
    if (!xs.length) { const b = el('div', 'blank'); const w = el('div'); w.append(el('h2', '', 'Nothing here'), el('p', '', 'No file matches what is picked above.')); b.append(w); box.append(b); return; }
    if (S.layout === 'list') { box.append(listView(xs)); box.scrollTop = keep; return; }
    // by folder, the game's first, then the library's
    const groups = new Map();
    for (const a of xs) { const g = `${a.src}|${dirOf(a.path)}`; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(a); }
    const order = [...groups.keys()].sort((a, b) => (a.startsWith('library') - b.startsWith('library')) || a.localeCompare(b));
    for (const g of order) {
      const [src, dir] = g.split('|'); const list = groups.get(g).sort((a, b) => a.name.localeCompare(b.name));
      const sec = el('section', 'folder' + (S.shut.has(g) ? ' shut' : ''));
      const h = el('h3'); h.append(icon(IC.chev, 1.6)); if (src === 'library') h.append(el('span', 'src', 'Library'));
      h.append(document.createTextNode(dir || (src === 'library' ? '(the library’s top)' : '(the game’s top folder)')), el('em', '', String(list.length)));
      h.addEventListener('click', () => { if (S.shut.has(g)) S.shut.delete(g); else S.shut.add(g); lsSet(`assets:shut:${pid()}`, JSON.stringify([...S.shut])); sec.classList.toggle('shut'); });
      sec.append(h);
      const grid = el('div', 'grid');
      const limit = S.shown.get(g) || 120;
      for (const a of list.slice(0, limit)) grid.append(tile(a, xs));
      sec.append(grid);
      if (list.length > limit) sec.append(btn(`Show all ${list.length}`, 'btn small more', () => { S.shown.set(g, list.length); renderBrowse(); }));
      box.append(sec);
    }
    box.scrollTop = keep;
  }
  function blankState() {
    const b = el('div', 'blank'); const w = el('div');
    w.append(el('h2', '', S.D.linked ? 'No files found' : 'No files yet'));
    w.append(el('p', '', S.D.linked ? 'The linked game’s folder has no files Assets shows (it leaves out the engine’s own folders).'
      : 'Link a game in Plastico’s World settings to see every file it is made of, or add your own files (concept art, references, sounds to try) to the project’s library.'));
    w.append(btn('Add files…', 'btn primary', () => pickFiles()));
    if (EMB && !S.D.linked) { w.append(document.createTextNode(' ')); w.append(btn('Link a game…', 'btn', () => CS.navigate('plastico', { settings: true }))); }
    b.append(w); return b;
  }
  function thumbOf(a, size) {
    const t = el('div', 'thumb'); t.style.setProperty('--kc', KIND_COLOR(a.kind));
    if (a.kind === 'image' && THUMBABLE.has(a.ext)) {
      if (a.alpha) t.classList.add('chk');
      if (a.w && a.w <= 256 && a.h <= 256) t.classList.add('px');
      const i = el('img'); i.alt = ''; i.loading = 'lazy'; i.decoding = 'async'; i.src = fileUrl(a.key, Math.min(512, Math.max(96, Math.round(size * 2))));
      i.onerror = () => { i.remove(); t.append(glyph(a)); }; t.append(i);
    } else if (a.kind === 'font' && FONTS.has(a.ext)) {
      const fam = fontFamily(a); const s = el('div', 'font', 'Aa'); s.style.fontFamily = `"${fam}", var(--f-ui)`; t.append(s);
    } else t.append(glyph(a));
    t.append(el('span', 'kmark'));
    return t;
  }
  function glyph(a) { const g = el('div', 'glyph'); g.append(icon(IC[a.kind] || IC.other, 1.3), el('span', '', a.ext.replace('.', '') || '?')); return g; }
  const fontsLoaded = new Map();
  function fontFamily(a) {
    if (!fontsLoaded.has(a.key)) {
      const fam = `asset-${fontsLoaded.size}`; fontsLoaded.set(a.key, fam);
      try { const ff = new FontFace(fam, `url(${fileUrl(a.key)})`); ff.load().then((x) => document.fonts.add(x)).catch(() => {}); } catch (e) { /* not a font the browser reads */ }
    }
    return fontsLoaded.get(a.key);
  }
  function tile(a, xs) {
    const b = el('button', 'tile'); b.type = 'button'; b.dataset.key = a.key; b.setAttribute('aria-selected', String(S.sel.has(a.key)));
    b.title = `${a.path}${a.w ? ` · ${a.w}×${a.h}` : ''} · ${human(a.size)}${a.used_by.length ? ` · used by ${plural(a.used_by.length, 'file')}` : ''}${a.status ? ` · ${STATUS_LABEL[a.status]}` : ''}`;
    b.append(thumbOf(a, S.tile));
    const nm = el('div', 'nm', a.name); const mt = el('div', 'mt');
    const st = el('span', 'st' + (a.status ? '' : ' none')); st.style.setProperty('--sc', STATUS_COLOR(a.status)); st.title = STATUS_LABEL[a.status];
    mt.append(st, document.createTextNode(a.w ? `${a.w}×${a.h}` : human(a.size)));
    b.append(nm, mt);
    const bd = el('div', 'badges');
    if (a.src === 'library') bd.append(el('span', 'lib', 'LIB'));
    if (a.scene) bd.append(el('span', '', 'SCENE'));
    if (bd.childNodes.length) b.append(bd);
    b.addEventListener('click', (e) => pick(a.key, e, xs));
    b.addEventListener('dblclick', () => openFile(a.key));
    b.draggable = false;
    return b;
  }
  function listView(xs) {
    const t = el('table', 'list'); const thead = el('thead'); const hr = el('tr');
    const cols = [['', ''], ['path', 'Name'], ['kind', 'Kind'], ['dir', 'Folder'], ['size', 'Size'], ['wh', 'Size in px'], ['used', 'Used by'], ['scenes', 'Scenes'], ['status', 'Status'], ['tags', 'Tags']];
    const val = (a, c) => (c === 'size' ? a.size : c === 'wh' ? (a.w || 0) * (a.h || 0) : c === 'used' ? a.used_by.length : c === 'scenes' ? a.scenes.length : c === 'dir' ? dirOf(a.path) : c === 'tags' ? a.tags.join(' ') : c === 'path' ? a.name.toLowerCase() : a[c] || '');
    for (const [c, label] of cols) {
      const th = el('th', S.sort[0] === c ? 'on' : '', label + (S.sort[0] === c ? (S.sort[1] > 0 ? ' ↑' : ' ↓') : ''));
      if (c) th.addEventListener('click', () => { S.sort = [c, S.sort[0] === c ? -S.sort[1] : 1]; renderBrowse(); });
      hr.append(th);
    }
    thead.append(hr); t.append(thead);
    const [sc, dir] = S.sort;
    const rows = xs.slice().sort((a, b) => { const x = val(a, sc), y = val(b, sc); return (x < y ? -1 : x > y ? 1 : a.path.localeCompare(b.path)) * dir; });
    const body = el('tbody'); const lim = S.shown.get('list') || 400;
    for (const a of rows.slice(0, lim)) {
      const tr = el('tr'); tr.dataset.key = a.key; tr.setAttribute('aria-selected', String(S.sel.has(a.key)));
      const td0 = el('td');
      if (a.kind === 'image' && THUMBABLE.has(a.ext)) { const i = el('img', 'mini'); i.loading = 'lazy'; i.alt = ''; i.src = fileUrl(a.key, 64); td0.append(i); }
      const kd = el('span', 'kd'); const ki = el('i'); kd.style.setProperty('--kc', KIND_COLOR(a.kind)); kd.append(ki, document.createTextNode(kindLabel(a.kind)));
      const stc = el('td'); const st = el('span', 'st' + (a.status ? '' : ' none')); st.style.setProperty('--sc', STATUS_COLOR(a.status)); st.style.display = 'inline-block'; stc.append(st, document.createTextNode(' ' + STATUS_LABEL[a.status]));
      const cells = [td0, el('td', '', a.name), (() => { const td = el('td'); td.append(kd); return td; })(), el('td', 'mono', (a.src === 'library' ? 'library: ' : '') + (dirOf(a.path) || '·')),
        el('td', 'n', human(a.size)), el('td', 'n', a.w ? `${a.w}×${a.h}` : ''), el('td', 'n', a.used_by.length ? String(a.used_by.length) : ''),
        el('td', '', a.scenes.map((s) => nameOf('scene', s)).join(', ')), stc, el('td', '', a.tags.map((x) => '#' + x).join(' '))];
      tr.append(...cells);
      tr.addEventListener('click', (e) => pick(a.key, e, rows));
      tr.addEventListener('dblclick', () => openFile(a.key));
      body.append(tr);
    }
    t.append(body);
    const wrap = el('div'); wrap.style.padding = '0 16px 30px'; wrap.append(t);
    if (rows.length > lim) wrap.append(btn(`Show all ${rows.length}`, 'btn small more', () => { S.shown.set('list', rows.length); renderBrowse(); }));
    return wrap;
  }
  function pick(key, e, order) {
    if (e && (e.ctrlKey || e.metaKey)) { if (S.sel.has(key)) S.sel.delete(key); else S.sel.add(key); S.anchor = key; }
    else if (e && e.shiftKey && S.anchor) {
      const keys = order.map((a) => a.key); const i = keys.indexOf(S.anchor), j = keys.indexOf(key);
      if (i >= 0 && j >= 0) { S.sel = new Set(keys.slice(Math.min(i, j), Math.max(i, j) + 1)); }
    } else { S.sel = new Set([key]); S.anchor = key; }
    markSel(); renderInspector();
    if (CS.selected) CS.selected(S.sel.size === 1 ? { asset: key } : null);
  }
  function markSel() {
    $$('[data-key]', $('#v-browse')).forEach((n) => n.setAttribute('aria-selected', String(S.sel.has(n.dataset.key))));
    if (CS && CS.selection) { const one = S.sel.size === 1 ? get([...S.sel][0]) : null; CS.selection(one ? one.name : S.sel.size ? `${S.sel.size} files` : ''); }
  }
  function selectKeys(keys, view = 'browse') {
    S.sel = new Set(keys.filter((k) => get(k))); S.anchor = keys[0] || null;
    if (keys.length && !keys.every((k) => filtered().some((a) => a.key === k))) { S.kind = ''; S.src = ''; S.status = '*'; S.tag = ''; S.q = ''; $('#q').value = ''; S.ref = null; S.refKeys = null; }
    for (const k of keys) { const a = get(k); if (a) S.shut.delete(`${a.src}|${dirOf(a.path)}`); }
    S.view = view; render();
    setTimeout(() => { const n = $(`#v-browse [data-key="${CSS.escape(keys[0] || '')}"]`); if (n) n.scrollIntoView({ block: 'center' }); }, 30);
  }

  /* ------------------------------------------------------------------ the inspector */
  function renderInspector() {
    const box = $('#insp');
    if (S.dispose) { try { S.dispose(); } catch (e) { /* gone */ } S.dispose = null; }
    box.textContent = '';
    const keys = [...S.sel].filter(get);
    box.hidden = !keys.length || S.view !== 'browse';
    if (box.hidden) return;
    if (keys.length > 1) return multiInspector(box, keys.map(get));
    const a = get(keys[0]);
    const h = el('div', 'insp-head'); const t = el('h2', '', a.name);
    t.append(el('span', 'sub', `${a.src === 'library' ? 'Library · ' : ''}${a.path}`));
    const x = btn('', 'btn icon small ghost', () => { S.sel.clear(); markSel(); renderInspector(); }, 'Close (Esc)'); x.append(icon(IC.x)); x.setAttribute('aria-label', 'Close');
    h.append(t, x); box.append(h);
    box.append(preview(a));
    // what can be done with the file
    const acts = el('div', 'acts-row');
    const ob = btn('Open', 'btn small', () => openFile(a.key), 'Open it in the program this computer opens it with (O)'); ob.prepend(icon(IC.open)); acts.append(ob);
    acts.append(btn('Show folder', 'btn small', () => api('POST', '/api/assets/open', { key: a.key, folder: true }).catch((e) => toast(e.message, 'bad')), 'Show its folder in the file manager'));
    const w = writable(a.src);
    const ren = btn('Rename or move…', 'btn small', () => openMove([a]), w.on ? 'F2' : w.why); ren.disabled = !w.on || !!a.scene; if (a.scene) ren.title = 'A scene of the world: its connector names the scene from its file, so it isn’t moved here.'; acts.append(ren);
    const rep = btn('Replace…', 'btn small', () => replaceFile(a), w.on ? 'A new version of the file: same name, same place (drop a file on the picture too)' : w.why); rep.disabled = !w.on; acts.append(rep);
    if (a.src === 'library') { const cp = btn('Put in the game…', 'btn small', () => openCopy(a), S.D.write.game.on ? 'Copy it into the game’s folder' : S.D.write.game.why); cp.disabled = !S.D.write.game.on; acts.append(cp); }
    box.append(acts);
    // the facts
    const dl = el('dl', 'facts');
    const fact = (k, v) => { if (v === '' || v == null) return; dl.append(el('dt', '', k), el('dd', '', String(v))); };
    fact('Kind', `${kindLabel(a.kind)} (${a.ext || 'no extension'})`);
    fact('Size', human(a.size));
    if (a.w) fact('Picture', `${a.w} × ${a.h} px${a.alpha ? ', see-through parts' : ''}${a.frames ? `, ${a.frames} frames` : ''}`);
    fact('Changed', new Date(a.mtime).toLocaleString());
    fact('Where', a.src === 'library' ? 'The project’s library (not in the game)' : 'The game');
    if (a.scene) fact('Scene', `It is the scene ${nameOf('scene', a.scene)}`);
    box.append(dl);
    box.append(statusSec([a]));
    box.append(linksSec(a));
    box.append(tagsSec([a]));
    box.append(worldSec(a));
    box.append(usesSec(a));
    box.append(creditsSec(a));
    box.append(workSec(a));
    const plans = (S.D.planned || []).filter((p) => p.file === a.key);
    if (plans.length) {
      const s = el('section', 'sec'); s.append(el('h3', '', 'Planned as'));
      for (const p of plans) s.append(el('p', '', `${p.name} · ${STATUS_LABEL[p.status]}`));
      box.append(s);
    }
    const dz = el('div', 'danger-zone');
    const del = btn('Delete…', 'btn small danger', () => openDelete([a]), w.on ? 'Delete (kept in the project’s backups: Undo brings it back)' : w.why); del.disabled = !w.on || !!a.scene;
    if (a.scene) del.title = 'A scene of the world: delete it in Plastico (mark it to delete, then build).';
    dz.append(del); box.append(dz);
  }
  function writable(src) { return (S.D.write || {})[src] || { on: false, why: '' }; }

  function preview(a) {
    const p = el('div', 'preview');
    const dropReplace = (e) => { e.preventDefault(); e.stopPropagation(); p.classList.remove('over'); hideCover(); const f = e.dataTransfer.files[0]; if (f) replaceWith(a, f); };
    if (writable(a.src).on) {
      p.addEventListener('dragover', (e) => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); e.stopPropagation(); p.classList.add('over'); } });
      p.addEventListener('dragleave', () => p.classList.remove('over'));
      p.addEventListener('drop', dropReplace);
      p.title = 'Drop a file here to replace this one with it (a new version)';
    }
    if (a.kind === 'image' && THUMBABLE.has(a.ext)) {
      if (a.alpha) p.classList.add('chk');
      if (a.w && a.w <= 256 && a.h <= 256) p.classList.add('px');
      const i = el('img'); i.alt = a.name; i.src = fileUrl(a.key, 720); i.onerror = () => { p.textContent = ''; p.append(el('div', 'why', 'Cassetto can’t draw this picture: open it in its program.')); };
      i.addEventListener('click', () => lightbox(a.ext === '.svg' ? fileUrl(a.key) : fileUrl(a.key, 2400)));
      if (a.w && a.w <= 256 && a.h <= 256) i.style.width = `${Math.min(320, a.w * Math.max(1, Math.floor(320 / Math.max(a.w, a.h))))}px`;
      p.append(i);
    } else if (a.kind === 'audio' && PLAYABLE.has(a.ext)) p.append(audioPlayer(a));
    else if (a.kind === 'video' && VIDEO.has(a.ext)) { const v = el('video'); v.controls = true; v.preload = 'metadata'; v.src = fileUrl(a.key); p.append(v); }
    else if (a.kind === 'font' && FONTS.has(a.ext)) {
      const fam = fontFamily(a); const s = el('div', 'fontsample'); s.style.fontFamily = `"${fam}", var(--f-ui)`;
      for (const [sz, txt] of [[34, 'Aa Bb Cc'], [20, 'The quick brown fox jumps over the lazy dog'], [16, 'àéîõü ß ñ ç · Привет · Γειά · 日本語 · 0123456789']]) { const d = el('div', '', txt); d.style.fontSize = sz + 'px'; s.append(d); }
      p.append(s);
    } else if (a.kind === 'model' && MODEL3D.has(a.ext)) {
      import('./preview3d.js').then((m) => {
        if (!p.isConnected) return;
        S.dispose = m.mount(p, a.key, a.ext, (info) => {
          if (info.error) { p.textContent = ''; p.append(el('div', 'why', `Couldn’t show the model: ${info.error}`)); return; }
          const d = $('#insp .facts'); if (d) { d.append(el('dt', '', 'Model'), el('dd', '', `${plural(info.meshes, 'mesh', 'meshes')}, ${info.triangles.toLocaleString()} triangles, ${info.size.join(' × ')} units`)); }
        });
      }).catch((e) => { p.append(el('div', 'why', `Couldn’t start the 3D view: ${e.message}`)); });
    } else if (TEXTY.has(a.kind) && a.size < 4 * 1048576) {
      const pre = el('pre', '', 'Reading…'); p.append(pre);
      api('GET', `/api/assets/text?key=${encodeURIComponent(a.key)}`).then((r) => { pre.textContent = r.text + (r.more ? '\n…' : ''); }).catch((e) => { pre.textContent = e.message; });
    } else {
      p.append(el('div', 'why', a.kind === 'model' ? `Cassetto shows glTF, GLB and OBJ models. Open this ${a.ext} in its program.` : `No preview for ${a.ext || 'this kind of file'}: open it in its program.`));
    }
    return p;
  }
  function audioPlayer(a) {
    const box = el('div', 'audio'); const cv = el('canvas'); const row = el('div', 'row');
    const au = new Audio(fileUrl(a.key)); au.preload = 'metadata';
    const play = btn('', 'btn small icon', () => { if (au.paused) au.play(); else au.pause(); }, 'Play or pause'); play.append(icon(IC.play)); play.setAttribute('aria-label', 'Play');
    const time = el('span', '', '0:00'); const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
    au.addEventListener('play', () => { play.textContent = ''; play.append(icon(IC.pause)); });
    au.addEventListener('pause', () => { play.textContent = ''; play.append(icon(IC.play)); });
    let peaks = null;
    const draw = () => {
      const w = cv.clientWidth || 300, h = cv.clientHeight || 64, r = window.devicePixelRatio || 1;
      cv.width = w * r; cv.height = h * r; const g = cv.getContext('2d'); g.scale(r, r); g.clearRect(0, 0, w, h);
      const css = getComputedStyle(document.documentElement); const ink = css.getPropertyValue('--ink-2'), lit = css.getPropertyValue('--a3');
      const at = au.duration ? au.currentTime / au.duration : 0;
      if (!peaks) { g.fillStyle = css.getPropertyValue('--line'); g.fillRect(0, h / 2 - 1, w, 2); }
      else for (let x = 0; x < w; x++) { const v = peaks[Math.floor(x / w * peaks.length)] || 0; const bh = Math.max(1, v * h * 0.92); g.fillStyle = x / w < at ? lit : ink; g.fillRect(x, (h - bh) / 2, 1, bh); }
      time.textContent = `${fmt(au.currentTime)} / ${au.duration ? fmt(au.duration) : '…'}`;
    };
    au.addEventListener('timeupdate', draw); au.addEventListener('loadedmetadata', draw);
    cv.addEventListener('click', (e) => { if (au.duration) { au.currentTime = (e.offsetX / cv.clientWidth) * au.duration; draw(); } });
    if (a.size < 40 * 1048576) {
      fetch(fileUrl(a.key)).then((r) => r.arrayBuffer()).then((buf) => new (window.AudioContext || window.webkitAudioContext)().decodeAudioData(buf)).then((ab) => {
        const ch = ab.getChannelData(0), n = 600, step = Math.max(1, Math.floor(ch.length / n)); peaks = new Float32Array(n);
        let mx = 0; for (let i = 0; i < n; i++) { let m = 0; for (let j = i * step; j < Math.min(ch.length, (i + 1) * step); j += 4) m = Math.max(m, Math.abs(ch[j])); peaks[i] = m; mx = Math.max(mx, m); }
        if (mx) for (let i = 0; i < n; i++) peaks[i] /= mx;
        const d = $('#insp .facts'); if (d && d.isConnected) d.append(el('dt', '', 'Sound'), el('dd', '', `${fmt(ab.duration)} long, ${ab.numberOfChannels === 1 ? 'mono' : ab.numberOfChannels === 2 ? 'stereo' : ab.numberOfChannels + ' channels'}, ${ab.sampleRate.toLocaleString()} Hz`));
        draw();
      }).catch(() => {});
    }
    row.append(play, time); box.append(cv, row);
    requestAnimationFrame(draw);
    const stop = () => { au.pause(); au.src = ''; };
    S.dispose = stop;
    return box;
  }

  async function saveMeta(keys, fields, extra) {
    try {
      S.quietUntil = Date.now() + 1500;
      await api('PUT', '/api/assets/meta', { keys, fields, ...(extra || {}) });
      for (const k of keys) {
        const a = get(k); if (!a) continue;
        Object.assign(a, fields);
        if (extra && extra.add_tags) a.tags = [...new Set([...a.tags, ...extra.add_tags])];
        if (extra && extra.remove_tags) a.tags = a.tags.filter((t) => !extra.remove_tags.includes(t));
      }
      status('saved', 'Saved');
      return true;
    } catch (e) { toast(`Not saved: ${e.message}`, 'bad'); return false; }
  }
  function sec(title, count) { const s = el('section', 'sec'); const h = el('h3'); h.append(document.createTextNode(title)); if (count != null) h.append(el('em', '', String(count))); s.append(h); return s; }
  function statusSec(as) {
    const s = sec('Status');
    const seg = el('div', 'seg small');
    const cur = as.every((a) => a.status === as[0].status) ? as[0].status : null;
    for (const [v, label, title] of STATUS) {
      const b = btn('', '', async () => { if (await saveMeta(as.map((a) => a.key), { status: v })) { renderInspector(); refreshTiles(as); } }, title);
      const d = el('span', 'st' + (v ? '' : ' none')); d.style.setProperty('--sc', STATUS_COLOR(v)); b.append(d, document.createTextNode(label));
      b.setAttribute('aria-pressed', String(cur === v)); seg.append(b);
    }
    s.append(seg); return s;
  }
  function refreshTiles(as) {
    if (S.view !== 'browse') return;
    for (const a of as) { const n = $(`#v-browse [data-key="${CSS.escape(a.key)}"]`); if (n && n.classList.contains('tile')) n.replaceWith(tile(get(a.key), filtered())); }
    markSel();
  }
  function tagsSec(as) {
    const s = sec('Tags');
    const box = el('div', 'tags');
    const common = as[0].tags.filter((t) => as.every((a) => a.tags.includes(t)));
    for (const t of common) {
      const c = el('span', 'tag'); c.append(el('span', '', '#' + t));
      const x = btn('×', '', async () => { if (await saveMeta(as.map((a) => a.key), {}, { remove_tags: [t] })) { renderInspector(); fillLists(); } }, `Take #${t} off`); x.setAttribute('aria-label', `Remove the tag ${t}`);
      c.append(x); box.append(c);
    }
    const inp = el('input', 'tag-in'); inp.placeholder = '+ tag'; inp.setAttribute('list', 'dl-tags'); inp.maxLength = 60; inp.setAttribute('aria-label', 'Add a tag');
    inp.addEventListener('keydown', async (e) => {
      if (e.key !== 'Enter') return; e.preventDefault();
      const v = inp.value.trim().replace(/^#/, ''); if (!v) return;
      if (await saveMeta(as.map((a) => a.key), {}, { add_tags: [v] })) { renderInspector(); fillLists(); const n = $('#insp .tag-in'); if (n) n.focus(); }
    });
    box.append(inp); s.append(box);
    return s;
  }
  function refOptions(sel, skip) {
    const D = S.D; const add = (label, kind, rows) => {
      const rs = rows.filter((r) => !skip.has(`${kind}:${r[0]}`)); if (!rs.length) return;
      const g = el('optgroup'); g.label = label;
      for (const r of rs) { const o = el('option', '', kind === 'act' ? `Act ${r[0]}${r[1] ? ' · ' + r[1] : ''}` : String(r[1]).split(',')[0] + (kind === 'item' && r[1] !== r[0] ? ` (${r[0]})` : '')); o.value = `${kind}:${r[0]}`; g.append(o); }
      sel.append(g);
    };
    add('Scenes', 'scene', D.scenes || []); add('Characters', 'character', D.cast || []); add('Items', 'item', D.items || []); add('Acts', 'act', D.acts || []); add('Puzzle charts', 'chart', D.charts || []);
  }
  function refChip(r, onRemove) {
    const [k, ...rest] = r.split(':'); const id = rest.join(':');
    const c = el('span', 'tag link');
    const go = btn(refLabel(r), 'go', () => goRef(k, id), { scene: 'Show it in Plastico', character: 'Open their sheet', item: 'The assets linked to this item', act: 'Show the act in Plastico', chart: 'Open it in Puzzle Charts' }[k]);
    go.prepend(icon(REF_ICON[k] || IC.other)); go.querySelector('svg').style.cssText = 'width:12px;height:12px;margin-right:4px;vertical-align:-2px';
    c.append(go);
    if (onRemove) { const x = btn('×', '', onRemove, 'Take the link off'); x.setAttribute('aria-label', `Unlink ${refLabel(r)}`); c.append(x); }
    return c;
  }
  function goRef(kind, id) {
    if (!EMB) { showRef(`${kind}:${id}`); return; }
    if (kind === 'scene') CS.navigate('plastico', { scene: id });
    else if (kind === 'character') CS.navigate('characters', { character: id });
    else if (kind === 'act') CS.navigate('plastico', { act: id });
    else if (kind === 'chart') CS.navigate('puzzles', { chart: id });
    else showRef(`${kind}:${id}`);
  }
  function linksSec(a) {
    const s = sec('Linked to', a.links.length || null);
    s.append(el('p', '', 'What it is for in the project: its scenes, characters, items, acts or charts. The other modules show it there.'));
    const box = el('div', 'tags');
    for (const r of a.links) box.append(refChip(r, async () => { if (await saveMeta([a.key], { links: a.links.filter((x) => x !== r) })) renderInspector(); }));
    const add = el('select', 'txt'); add.setAttribute('aria-label', 'Link it to'); add.style.width = 'auto'; add.style.height = '26px'; add.style.fontSize = '12px';
    { const o = el('option', '', 'Link to…'); o.value = ''; add.append(o); }
    refOptions(add, new Set(a.links));
    add.addEventListener('change', async () => { if (!add.value) return; if (await saveMeta([a.key], { links: [...a.links, add.value] })) renderInspector(); });
    box.append(add); s.append(box);
    return s;
  }
  function worldSec(a) {
    const s = sec('In the world', a.scenes.length || null);
    if (!a.scenes.length) { s.append(el('p', '', a.src === 'library' ? 'The library’s files aren’t in the game, so no scene uses them.' : 'No scene of the world uses it, through its file in the game.')); return s; }
    const ul = el('ul', 'flist');
    for (const sid of a.scenes.slice(0, 40)) {
      const li = el('li'); const b = btn('', '', () => (EMB ? CS.navigate('plastico', { scene: sid }) : showRef(`scene:${sid}`)), EMB ? 'Show the scene in Plastico' : '');
      b.append(icon(IC.scene), el('span', '', nameOf('scene', sid)));
      const more = btn('Its assets', 'btn small ghost', () => showRef(`scene:${sid}`), 'Every asset of this scene');
      li.append(b, more); ul.append(li);
    }
    s.append(ul); return s;
  }
  function fileList(keys, limit = 30) {
    const ul = el('ul', 'flist');
    for (const k of keys.slice(0, limit)) {
      const x = get(k); const li = el('li'); const b = btn('', '', () => selectKeys([k]), x ? x.path : k);
      const i = el('i'); i.style.setProperty('--kc', KIND_COLOR(x ? x.kind : 'other')); b.append(i, el('span', '', x ? x.path : k));
      li.append(b); ul.append(li);
    }
    if (keys.length > limit) ul.append(el('li', 'muted', `and ${keys.length - limit} more`));
    return ul;
  }
  function usesSec(a) {
    const s = sec('Used by', a.used_by.length);
    if (a.used_by.length) s.append(fileList(a.used_by));
    else s.append(el('p', '', a.src === 'game' && !S.D.connector ? 'The game can’t be read, so what uses what isn’t known.' : 'No file names it.'));
    if (a.uses.length) { const h = el('h3'); h.append(document.createTextNode('Uses'), el('em', '', String(a.uses.length))); h.style.marginTop = '6px'; s.append(h, fileList(a.uses)); }
    return s;
  }
  function textField(label, a, key, opts = {}) {
    const f = el('label', 'f'); f.append(el('span', '', label));
    const i = el(opts.area ? 'textarea' : 'input', 'txt'); i.value = a[key] || ''; if (opts.list) i.setAttribute('list', opts.list); if (opts.ph) i.placeholder = opts.ph; i.maxLength = opts.max || 500;
    if (opts.area) i.rows = 3;
    i.addEventListener('change', () => { if (i.value !== (a[key] || '')) saveMeta([a.key], { [key]: i.value }); });
    f.append(i); return f;
  }
  function creditsSec(a) {
    const s = sec('Where it came from');
    const seg = el('div', 'seg small');
    for (const [v, label] of ORIGINS) { const b = btn(label, '', async () => { if (await saveMeta([a.key], { origin: v })) renderInspector(); }); b.setAttribute('aria-pressed', String(a.origin === v)); seg.append(b); }
    s.append(seg);
    const r = el('div', 'row2'); r.append(textField('Author', a, 'author', { ph: 'Who made it', max: 200 }), textField('Licence', a, 'licence', { list: 'dl-licences', ph: 'CC0, CC-BY 4.0…', max: 120 }));
    s.append(r, textField('From', a, 'url', { ph: 'Where it was found (a link)', max: 500 }));
    if (a.origin === 'third' && !a.licence) s.append(el('p', 'help', 'Someone else made it and no licence is written: check you may use it, and how they want to be credited.'));
    return s;
  }
  function workSec(a) {
    const s = sec('Work');
    s.append(textField('Who works on it', a, 'owner', { ph: 'A name', max: 120 }), textField('Notes', a, 'notes', { area: true, ph: 'What to change, what it is for, a reference…', max: 4000 }));
    return s;
  }
  function multiInspector(box, as) {
    const h = el('div', 'insp-head'); const t = el('h2', '', `${as.length} files`);
    const kinds = [...new Set(as.map((a) => kindLabel(a.kind)))];
    t.append(el('span', 'sub', `${kinds.join(', ')} · ${human(as.reduce((n, a) => n + a.size, 0))}`));
    const x = btn('', 'btn icon small ghost', () => { S.sel.clear(); markSel(); renderInspector(); }, 'Let go (Esc)'); x.append(icon(IC.x)); x.setAttribute('aria-label', 'Let go');
    h.append(t, x); box.append(h);
    const th = el('div', 'multi'); const g = el('div', 'thumbs'); for (const a of as.slice(0, 15)) g.append(thumbOf(a, 60)); th.append(g); box.append(th);
    box.append(statusSec(as), tagsSec(as));
    const s = sec('Link them all to');
    const add = el('select', 'txt'); { const o = el('option', '', 'Link to…'); o.value = ''; add.append(o); }
    refOptions(add, new Set());
    add.addEventListener('change', async () => {
      if (!add.value) return; const r = add.value;
      let ok = true; for (const a of as) if (!a.links.includes(r)) ok = (await saveMeta([a.key], { links: [...a.links, r] })) && ok;
      if (ok) toast(`Linked ${plural(as.length, 'file')} to ${refLabel(r)}.`); renderInspector();
    });
    s.append(add); box.append(s);
    const srcs = [...new Set(as.map((a) => a.src))];
    const w = srcs.length === 1 ? writable(srcs[0]) : { on: false, why: 'The files picked are in the game and in the library: pick them in one place.' };
    const acts = el('div', 'danger-zone');
    const mv = btn('Move to a folder…', 'btn small', () => openMove(as), w.on ? '' : w.why); mv.disabled = !w.on || as.some((a) => a.scene); acts.append(mv);
    const del = btn(`Delete ${as.length}…`, 'btn small danger', () => openDelete(as), w.on ? '' : w.why); del.disabled = !w.on || as.some((a) => a.scene); acts.append(del);
    box.append(acts);
  }

  /* ------------------------------------------------------------------ changing the files */
  async function openFile(key) { try { await api('POST', '/api/assets/open', { key }); } catch (e) { toast(e.message, 'bad'); } }
  async function afterChange(msg, undoable = true) {
    S.quietUntil = Date.now() + 1500;
    await load();
    toast(msg, '', undoable && S.D.last ? { label: 'Undo', run: undo } : null);
  }
  async function undo() {
    if (!S.D || !S.D.last) { toast('There is no change to the files to undo.'); return; }
    try { const r = await api('POST', '/api/assets/undo', {}); await load(); toast(`Undone: ${r.undone || 'the last change'}.`); }
    catch (e) { toast(`Couldn’t undo: ${e.message}`, 'bad'); }
  }
  async function putFile(src, path, file, replace) {
    const r = await fetch(`/api/assets/put?src=${encodeURIComponent(src)}&path=${encodeURIComponent(path)}${replace ? '&replace=1' : ''}`, {
      method: 'POST', headers: { 'X-Cassetto': '1', 'Content-Type': 'application/octet-stream' }, body: file,
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  function pickFiles(files) {
    if (files && files.length) return openAdd([...files]);
    const inp = $('#file-in'); inp.value = ''; inp.onchange = () => { if (inp.files.length) openAdd([...inp.files]); }; inp.click();
  }
  function openAdd(files) {
    const sel = S.sel.size === 1 ? get([...S.sel][0]) : null;
    let src = S.D.write.game.on && (sel ? sel.src === 'game' : S.src !== 'library') ? 'game' : 'library';
    modal((box, close) => {
      head(box, `Add ${plural(files.length, 'file')}`, 'Into the game’s folder (it is part of the game), or into the project’s library (concept art, references, things to try; not in the game).');
      const row = el('div', 'choice-row');
      const radio = (v, title, sub, on) => {
        const l = el('label'); const r = el('input'); r.type = 'radio'; r.name = 'src'; r.value = v; r.checked = src === v; r.disabled = !on;
        r.addEventListener('change', () => { src = v; folder.value = defFolder(); folderList(src); draw(); });
        const t = el('span'); t.append(document.createTextNode(title), el('small', '', sub)); l.append(r, t); return l;
      };
      row.append(radio('game', 'The game', S.D.write.game.on ? `In ${S.D.root}` : S.D.write.game.why, S.D.write.game.on));
      row.append(radio('library', 'The project’s library', 'Kept with the project, not in the game', true));
      box.append(row);
      const defFolder = () => (sel && sel.src === src ? dirOf(sel.path) : '');
      const fl = el('label', 'f'); fl.style.marginTop = '12px'; fl.append(el('span', '', 'Folder'));
      const folder = el('input', 'txt mono'); folder.value = defFolder(); folder.setAttribute('list', 'dl-folders'); folder.placeholder = 'art/kitchen (empty: the top folder)';
      folderList(src); fl.append(folder); box.append(fl);
      const rep = el('label'); rep.style.cssText = 'display:flex;gap:8px;align-items:center;margin-top:10px;font-size:13px';
      const repIn = el('input'); repIn.type = 'checkbox'; rep.append(repIn, document.createTextNode('Replace the files that are there already (a new version of each)'));
      box.append(rep);
      const list = el('ul', 'flist files'); box.append(list);
      const err = el('div', 'modal-err'); box.append(err);
      const target = (f) => (folder.value.trim().replace(/^\/+|\/+$/g, '') ? folder.value.trim().replace(/^\/+|\/+$/g, '') + '/' : '') + f.name;
      const draw = () => {
        list.textContent = '';
        for (const f of files) {
          const t = target(f); const there = !!get(`${src}/${t}`);
          const li = el('li'); li.append(el('span', '', t), el('small', '', there ? (repIn.checked ? 'replaces the one there' : 'there already') : human(f.size))); list.append(li);
        }
      };
      folder.addEventListener('input', draw); repIn.addEventListener('change', draw); draw();
      const foot = el('div', 'modal-foot');
      const go = btn('Add', 'btn primary', async () => {
        go.disabled = true; err.textContent = '';
        let done = 0; const bad = [];
        for (const f of files) {
          const t = target(f); const there = !!get(`${src}/${t}`);
          if (there && !repIn.checked) { bad.push(`${t}: there already`); continue; }
          try { await putFile(src, t, f, there); done++; } catch (e) { bad.push(`${t}: ${e.message}`); }
        }
        if (bad.length) { err.textContent = bad.join(' · '); go.disabled = false; await load(); if (!done) return; }
        else close();
        await afterChange(`Added ${plural(done, 'file')} to ${srcName(src)}.`);
      });
      foot.append(btn('Cancel', 'btn', close), go); box.append(foot);
    });
  }
  function replaceFile(a) { const inp = $('#file-one'); inp.value = ''; inp.accept = a.ext; inp.onchange = () => { if (inp.files[0]) replaceWith(a, inp.files[0]); }; inp.click(); }
  async function replaceWith(a, f) {
    if (extOf(f.name) !== a.ext) { toast(`${f.name} isn’t a ${a.ext} file: a new version keeps the kind of file (add it as a new file instead).`, 'bad'); return; }
    if (!writable(a.src).on) { toast(writable(a.src).why, 'bad'); return; }
    try { await putFile(a.src, a.path, f, true); await afterChange(`Replaced ${a.name} with ${f.name}.`); }
    catch (e) { toast(`Not replaced: ${e.message}`, 'bad'); }
  }
  function openMove(as) {
    const one = as.length === 1 ? as[0] : null; const src = as[0].src;
    modal((box, close) => {
      head(box, one ? `Rename or move ${one.name}` : `Move ${plural(as.length, 'file')}`,
        src === 'game' ? 'Every file of the game that names it is changed to name its new place, and the change can be undone.' : 'In the project’s library.');
      folderList(src);
      const f = el('label', 'f'); f.append(el('span', '', one ? 'New path' : 'Into the folder'));
      const inp = el('input', 'txt mono'); inp.value = one ? one.path : dirOf(as[0].path); inp.setAttribute('list', 'dl-folders'); inp.spellcheck = false;
      f.append(inp); box.append(f);
      if (one && one.used_by.length) box.append(el('p', '', `${plural(one.used_by.length, 'file names', 'files name')} it, and will name the new place.`));
      const err = el('div', 'modal-err'); box.append(err);
      const foot = el('div', 'modal-foot');
      const go = btn(one ? 'Rename' : 'Move', 'btn primary', async () => {
        const v = inp.value.trim().replace(/^\/+|\/+$/g, '');
        const moves = one ? [[one.path, v]] : as.map((a) => [a.path, (v ? v + '/' : '') + a.name]);
        if (one && extOf(v) !== one.ext) { err.textContent = `Keep the extension ${one.ext}: it says what kind of file it is.`; return; }
        go.disabled = true;
        try {
          const r = await api('POST', '/api/assets/move', { src, moves: moves.filter(([a, b]) => a !== b) });
          close(); S.sel = new Set(r.moved.map((m) => `${src}/${m.to}`));
          await afterChange(`Moved ${plural(r.moved.length, 'file')}${r.references_changed.length ? `; ${plural(r.references_changed.length, 'file')} that named ${r.moved.length > 1 ? 'them' : 'it'} changed with ${r.moved.length > 1 ? 'them' : 'it'}` : ''}.`);
        } catch (e) { err.textContent = e.message; go.disabled = false; }
      });
      inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
      foot.append(btn('Cancel', 'btn', close), go); box.append(foot);
      if (one) { const i = one.path.lastIndexOf('/') + 1, j = one.path.lastIndexOf('.'); setTimeout(() => inp.setSelectionRange(i, j > i ? j : one.path.length), 0); }
    });
  }
  function openCopy(a) {
    modal((box, close) => {
      head(box, `Put ${a.name} in the game`, 'A copy goes into the game’s folder; the library keeps its own.');
      folderList('game');
      const f = el('label', 'f'); f.append(el('span', '', 'Path in the game'));
      const inp = el('input', 'txt mono'); inp.value = a.path; inp.setAttribute('list', 'dl-folders'); f.append(inp); box.append(f);
      const err = el('div', 'modal-err'); box.append(err);
      const foot = el('div', 'modal-foot');
      const go = btn('Put it in the game', 'btn primary', async () => {
        go.disabled = true;
        try { const r = await api('POST', '/api/assets/copy', { key: a.key, src: 'game', path: inp.value.trim() }); close(); S.sel = new Set([r.key]); await afterChange(`Copied ${a.name} into the game.`); }
        catch (e) { err.textContent = e.message; go.disabled = false; }
      });
      foot.append(btn('Cancel', 'btn', close), go); box.append(foot);
    });
  }
  function openDelete(as) {
    const src = as[0].src; const keys = new Set(as.map((a) => a.key));
    const used = as.filter((a) => a.used_by.some((u) => !keys.has(u)));
    modal((box, close) => {
      head(box, as.length === 1 ? `Delete ${as[0].name}?` : `Delete ${plural(as.length, 'file')}?`,
        `From ${srcName(src)}. A copy is kept in the project’s backups: Undo brings ${as.length === 1 ? 'it' : 'them'} back while nobody has changed ${as.length === 1 ? 'it' : 'them'} since.`);
      if (used.length) {
        const w = el('p'); w.style.color = 'var(--warn)';
        w.textContent = `${used.length === 1 ? `${used[0].name} is` : `${plural(used.length, 'of them is', 'of them are')}`} used by other files, which would point at nothing:`;
        box.append(w, fileList([...new Set(used.flatMap((a) => a.used_by.filter((u) => !keys.has(u))))], 12));
      }
      const err = el('div', 'modal-err'); box.append(err);
      const foot = el('div', 'modal-foot');
      const go = btn(used.length ? 'Delete anyway' : 'Delete', 'btn primary', async () => {
        go.disabled = true;
        try { const r = await api('POST', '/api/assets/delete', { src, paths: as.map((a) => a.path), force: used.length > 0 }); close(); S.sel.clear(); await afterChange(`Deleted ${plural(r.deleted.length, 'file')}.`); }
        catch (e) { err.textContent = e.message; go.disabled = false; }
      });
      go.style.background = 'var(--danger)'; go.style.borderColor = 'var(--danger)';
      foot.append(btn('Cancel', 'btn', close), go); box.append(foot);
    });
  }

  /* ------------------------------------------------------------------ production */
  function counts(list) { const c = { '': 0, todo: 0, placeholder: 0, draft: 0, final: 0 }; for (const s of list) c[s] = (c[s] || 0) + 1; return c; }
  function bar(c) {
    const b = el('div', 'bar'); const total = Object.values(c).reduce((x, y) => x + y, 0) || 1;
    for (const k of ['final', 'draft', 'placeholder', 'todo', '']) if (c[k]) { const s = el('span'); s.style.width = `${(c[k] / total) * 100}%`; s.style.setProperty('--sc', k ? STATUS_COLOR(k) : 'var(--line)'); s.title = `${STATUS_LABEL[k]}: ${c[k]}`; b.append(s); }
    return b;
  }
  function legend(c) {
    const l = el('div', 'legend');
    for (const k of ['final', 'draft', 'placeholder', 'todo', '']) {
      const s = el('span'); const d = el('span', 'st' + (k ? '' : ' none')); d.style.setProperty('--sc', STATUS_COLOR(k));
      s.append(d, el('b', '', String(c[k] || 0)), document.createTextNode(' ' + STATUS_LABEL[k].toLowerCase())); l.append(s);
    }
    return l;
  }
  function renderProduction() {
    const box = $('#v-production'); const keep = box.scrollTop; box.textContent = '';
    const page = el('div', 'page');
    const media = all().filter((a) => MEDIA.has(a.kind) && a.src === 'game');
    const planned = (S.D.planned || []).filter((p) => !p.file);
    const c = counts([...media.map((a) => a.status), ...planned.map((p) => p.status)]);
    const k1 = el('section', 'card'); const h1 = el('header'); h1.append(el('h2', '', 'How far along'), el('p', '', `The game’s pictures, models, sounds, videos and fonts (${media.length}), and the planned assets not made yet (${planned.length}).`));
    k1.append(h1, bar(c), legend(c));
    if (!media.length && !planned.length) k1.append(el('p', 'muted', 'Nothing to count yet: link a game, or plan the assets the game will need.'));
    page.append(k1);
    // act by act: the assets of each act's scenes, and what is linked or planned for the act or its scenes
    const acts = S.D.acts || [];
    if (acts.length) {
      const k2 = el('section', 'card'); const h2 = el('header'); h2.append(el('h2', '', 'Act by act'), el('p', '', 'The assets of each act’s scenes (what their files use, and what is linked to them) and what is planned for them.'));
      k2.append(h2);
      const actOf = new Map((S.D.scenes || []).map((s) => [s[0], String(s[2])]));
      const tbl = el('table', 'acts-table');
      for (const [aid, an] of acts) {
        const inAct = (refs) => refs.some((r) => r === `act:${aid}` || (r.startsWith('scene:') && actOf.get(r.slice(6)) === String(aid)));
        const as = all().filter((a) => MEDIA.has(a.kind) && (a.scenes.some((s) => actOf.get(s) === String(aid)) || inAct(a.links)));
        const ps = planned.filter((p) => inAct(p.links));
        const cc = counts([...as.map((a) => a.status), ...ps.map((p) => p.status)]);
        const tr = el('tr'); const t1 = el('td', '', `Act ${aid}${an ? ' · ' + an : ''}`); const t2 = el('td'); t2.append(bar(cc)); const t3 = el('td', 'n', `${as.length + ps.length}`);
        t3.title = `${cc.final} final of ${as.length + ps.length}`; tr.append(t1, t2, t3); tbl.append(tr);
      }
      k2.append(tbl); page.append(k2);
    }
    // planned assets
    const k3 = el('section', 'card'); const h3 = el('header'); h3.append(el('h2', '', 'Planned'), el('p', '', 'Assets not made yet, or made and not in the game yet: what they are for, who makes them, how far along.'));
    h3.append(btn('Plan an asset…', 'btn small primary', () => openPlan({})));
    k3.append(h3);
    const rows = el('div', 'rows');
    for (const p of S.D.planned || []) rows.append(planRow(p));
    if (!(S.D.planned || []).length) rows.append(el('p', 'muted', 'Nothing planned. Plan the assets the game still needs (a backdrop, a theme, a portrait), or take them from “Still missing” below.'));
    k3.append(rows); page.append(k3);
    // still missing
    const sg = S.D.suggestions || [];
    const k4 = el('section', 'card'); const h4 = el('header'); h4.append(el('h2', '', 'Still missing'), el('p', '', 'Scenes, characters and items no picture or model is linked to yet (and, for scenes, none their file uses).'));
    k4.append(h4);
    const sr = el('div', 'rows'); const lim = S.shown.get('sugg') || 30;
    for (const x of sg.slice(0, lim)) {
      const r = el('div', 'sugg'); const ic = el('span', 'ic'); ic.append(icon(REF_ICON[x.ref.split(':')[0]] || IC.other));
      const t = el('div', 't'); t.append(el('b', '', x.name), el('small', '', x.why));
      r.append(ic, t);
      if (x.maybe) r.append(btn(`Link ${x.maybe.split('/').pop()}`, 'btn small', async () => { const a = get(x.maybe); if (a && await saveMeta([a.key], { links: [...a.links, x.ref] })) { toast(`Linked ${a.name} to ${x.name}.`); load(); } }));
      r.append(btn('Its assets', 'btn small ghost', () => showRef(x.ref)));
      r.append(btn('Plan it', 'btn small', () => planIt(x)));
      sr.append(r);
    }
    if (sg.length > lim) sr.append(btn(`Show all ${sg.length}`, 'btn small more', () => { S.shown.set('sugg', sg.length); renderProduction(); }));
    if (!sg.length) { const ok = el('div', 'ok-all'); ok.append(icon(IC.check, 1.8), document.createTextNode('Every scene, character and item has a picture or a model.')); sr.append(ok); }
    k4.append(sr); page.append(k4);
    // credits
    const k5 = el('section', 'card'); const h5 = el('header'); h5.append(el('h2', '', 'Credits'), el('p', '', 'Who made the assets that aren’t your own work, by licence: for the game’s credits screen or a CREDITS file.'));
    h5.append(btn('Credits…', 'btn small', openCredits)); k5.append(h5);
    const third = all().filter((a) => a.origin === 'third' || a.origin === 'generated' || a.author || a.licence);
    k5.append(el('p', 'muted', third.length ? `${plural(third.length, 'asset says', 'assets say')} who made ${third.length === 1 ? 'it' : 'them'}${third.filter((a) => a.origin === 'third' && !a.licence).length ? `; ${third.filter((a) => a.origin === 'third' && !a.licence).length} from someone else with no licence written` : ''}.` : 'No asset says who made it yet: pick one and fill in “Where it came from”.'));
    page.append(k5);
    box.append(page); box.scrollTop = keep;
  }
  async function planIt(x) {
    const kind = x.ref.split(':')[0];
    const name = kind === 'scene' ? `${x.name}: art` : kind === 'character' ? `${x.name}: portrait` : `${x.name}: picture`;
    try { S.quietUntil = Date.now() + 1500; await api('POST', '/api/assets/planned', { fields: { name, kind: 'image', links: [x.ref] } }); await load(); toast(`Planned “${name}”.`); }
    catch (e) { toast(e.message, 'bad'); }
  }
  async function savePlan(id, fields) {
    try { S.quietUntil = Date.now() + 1500; await api('POST', '/api/assets/planned', { id, fields }); const p = (S.D.planned || []).find((q) => q.id === id); if (p) Object.assign(p, fields); return true; }
    catch (e) { toast(`Not saved: ${e.message}`, 'bad'); return false; }
  }
  function planRow(p) {
    const r = el('div', 'prow');
    const nm = el('div', 'nm'); const d = el('span', 'st'); d.style.setProperty('--sc', STATUS_COLOR(p.status)); const inp = el('input'); inp.value = p.name; inp.setAttribute('aria-label', 'Name'); inp.maxLength = 200;
    inp.addEventListener('change', () => { if (inp.value.trim()) savePlan(p.id, { name: inp.value }); else inp.value = p.name; });
    nm.append(d, inp); r.append(nm);
    const fr = el('div', 'for');
    for (const ref of p.links) fr.append(refChip(ref, async () => { if (await savePlan(p.id, { links: p.links.filter((x) => x !== ref) })) renderProduction(); }));
    const add = el('select', 'txt'); add.style.width = '90px'; { const o = el('option', '', '+ for…'); o.value = ''; add.append(o); } refOptions(add, new Set(p.links));
    add.addEventListener('change', async () => { if (add.value && await savePlan(p.id, { links: [...p.links, add.value] })) renderProduction(); });
    fr.append(add); r.append(fr);
    const st = el('select', 'txt'); for (const s of ['todo', 'placeholder', 'draft', 'final']) { const o = el('option', '', STATUS_LABEL[s]); o.value = s; st.append(o); } st.value = p.status; st.setAttribute('aria-label', 'Status');
    st.addEventListener('change', async () => { if (await savePlan(p.id, { status: st.value })) renderProduction(); });
    r.append(st);
    const ow = el('input', 'txt'); ow.value = p.owner; ow.placeholder = 'Who'; ow.style.height = '26px'; ow.setAttribute('aria-label', 'Who makes it');
    ow.addEventListener('change', () => savePlan(p.id, { owner: ow.value }));
    r.append(ow);
    const tools = el('div', 'tools');
    if (p.file && get(p.file)) tools.append(btn('Its file', 'btn small', () => selectKeys([p.file]), get(p.file).path));
    else tools.append(btn('It’s made…', 'btn small', () => attachFile(p), 'Say which file it is: added now, or one there already'));
    const x = btn('', 'btn small icon ghost', async () => {
      try { await api('POST', '/api/assets/planned', { id: p.id, remove: true }); await load(); toast(`“${p.name}” is no longer planned.`); } catch (e) { toast(e.message, 'bad'); }
    }, 'Not planned any more'); x.append(icon(IC.x)); x.setAttribute('aria-label', `Remove ${p.name} from the plan`);
    tools.append(x); r.append(tools);
    return r;
  }
  function openPlan(init) {
    modal((box, close) => {
      head(box, 'Plan an asset', 'Something the game will need: a picture, a model, a sound… Link it to what it is for.');
      const f1 = el('label', 'f'); f1.append(el('span', '', 'Name')); const nm = el('input', 'txt'); nm.value = init.name || ''; nm.placeholder = 'Kitchen backdrop at night'; nm.maxLength = 200; f1.append(nm); box.append(f1);
      const r = el('div', 'row2'); r.style.marginTop = '10px';
      const f2 = el('label', 'f'); f2.append(el('span', '', 'Kind')); const kd = el('select', 'txt'); for (const [k, label] of S.D.kinds) { const o = el('option', '', label); o.value = k; kd.append(o); } kd.value = 'image'; f2.append(kd);
      const f3 = el('label', 'f'); f3.append(el('span', '', 'For')); const fr = el('select', 'txt'); { const o = el('option', '', 'Nothing yet'); o.value = ''; fr.append(o); } refOptions(fr, new Set()); fr.value = (init.links || [])[0] || ''; f3.append(fr);
      r.append(f2, f3); box.append(r);
      const err = el('div', 'modal-err'); box.append(err);
      const foot = el('div', 'modal-foot');
      const go = btn('Plan it', 'btn primary', async () => {
        try { S.quietUntil = Date.now() + 1500; await api('POST', '/api/assets/planned', { fields: { name: nm.value, kind: kd.value, links: fr.value ? [fr.value] : [] } }); close(); S.view = 'production'; await load(); toast(`Planned “${nm.value.trim()}”.`); }
        catch (e) { err.textContent = e.message; }
      });
      nm.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
      foot.append(btn('Cancel', 'btn', close), go); box.append(foot);
    });
  }
  function attachFile(p) {
    modal((box, close) => {
      head(box, `${p.name} is made`, 'Which file is it? One the game or the library has, by its path. (To add a new file, add it first, then pick it here.)');
      const dl = el('datalist'); dl.id = 'dl-keys'; for (const a of all()) if (p.kind === 'other' || a.kind === p.kind) { const o = el('option'); o.value = a.key; dl.append(o); }
      const inp = el('input', 'txt mono'); inp.setAttribute('list', 'dl-keys'); inp.placeholder = 'game/art/kitchen_night.png';
      box.append(dl, inp);
      const err = el('div', 'modal-err'); box.append(err);
      const foot = el('div', 'modal-foot');
      const go = btn('That’s it', 'btn primary', async () => {
        const k = inp.value.trim();
        if (!get(k)) { err.textContent = `No asset ${k}: pick one from the list.`; return; }
        if (await savePlan(p.id, { file: k })) {
          const a = get(k); const links = [...new Set([...a.links, ...p.links])];
          if (links.length !== a.links.length) await saveMeta([k], { links });
          close(); await load(); toast(`${p.name} is ${a.name}; it has its links now.`);
        }
      });
      foot.append(btn('Cancel', 'btn', close), go); box.append(foot);
    });
  }
  async function openCredits() {
    let md = '';
    try { const r = await fetch('/api/assets/credits'); md = await r.text(); } catch (e) { toast(e.message, 'bad'); return; }
    modal((box, close) => {
      head(box, 'Credits', 'From what each asset says about where it came from. Copy it, or save it as a file.');
      box.append(el('pre', 'credits', md));
      const foot = el('div', 'modal-foot');
      foot.append(btn('Copy', 'btn', () => { navigator.clipboard.writeText(md).then(() => toast('Copied.'), () => toast('Couldn’t copy: select the text instead.', 'bad')); }));
      foot.append(btn('Save as CREDITS.md', 'btn', () => { const a = el('a'); a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown' })); a.download = 'CREDITS.md'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }));
      foot.append(btn('Close', 'btn primary', close)); box.append(foot);
    }, true);
  }

  /* ------------------------------------------------------------------ checks */
  function renderChecks() {
    const box = $('#v-checks'); box.textContent = '';
    const page = el('div', 'page');
    for (const p of S.D.problems || []) { const c = el('section', 'card check warn'); c.append(el('h3', '', 'Damaged file'), el('p', '', p)); page.append(c); }
    const cs = S.D.checks || [];
    if (!cs.length) { const c = el('section', 'card'); const ok = el('div', 'ok-all'); ok.append(icon(IC.check, 1.8), document.createTextNode(all().length ? 'Nothing to look at: no file is missing, too big or there twice, and every one from someone else has a licence.' : 'No files yet.')); c.append(ok); page.append(c); }
    for (const c of cs) {
      const k = el('section', `card check ${c.level}`);
      const hh = el('header'); hh.append(el('h2', '', c.head));
      if (c.keys && c.keys.length > 1) hh.append(btn('Pick them all', 'btn small', () => selectKeys(c.keys)));
      k.append(hh, el('p', '', c.text));
      if (c.id === 'missing') {
        const ul = el('ul', 'flist');
        for (const d of (c.detail || []).slice(0, 60)) {
          const li = el('li'); const b = btn('', '', () => selectKeys([d.from]), `Named in ${d.from.split('/').slice(1).join('/')}`);
          b.append(el('span', 'mono', d.name)); li.append(b, el('small', '', `in ${d.from.split('/').slice(1).join('/')}`)); ul.append(li);
        }
        k.append(ul);
      } else if (c.id === 'duplicates') {
        for (const g of (c.groups || []).slice(0, 30)) { const w = el('div'); w.style.marginBottom = '8px'; w.append(fileList(g, 8)); k.append(w); }
      } else if (c.id === 'planned-file') {
        k.append(btn('Show the plan', 'btn small', () => setView('production')));
      } else k.append(fileList(c.keys || [], 60));
      page.append(k);
    }
    box.append(page);
  }

  /* ------------------------------------------------------------------ links from the other modules */
  function showRef(ref, label) {
    S.ref = { ref, label: label || '' }; S.refKeys = null; S.kind = ''; S.status = '*'; S.tag = ''; S.src = ''; S.q = ''; $('#q').value = '';
    S.view = 'browse'; render();
  }
  if (CS.register) CS.register({
    navigate(t) {
      if (!t) return;
      const go = async () => {
        if (!S.D) await load();
        if (t.view) S.view = t.view;
        if (t.asset) { selectKeys([t.asset]); return; }
        if (t.kind) { S.kind = t.kind; S.ref = null; S.view = 'browse'; render(); return; }
        if (t.scene) return showRef(`scene:${t.scene}`, t.name);
        if (t.character) return showRef(`character:${t.character}`, t.name);
        if (t.item) return showRef(`item:${t.item}`, t.name);
        if (t.ref) return showRef(t.ref, t.name);
        if (t.plan) { S.view = 'production'; render(); openPlan({ links: t.plan.links || [], name: t.plan.name || '' }); return; }
        if (t.add) { pickFiles(); return; }
        render();
      };
      go();
    },
  });

  // The status bar (inside Cassetto): what the mouse and the keys do on what is under the pointer
  function statusHints(root, kindOf, HINTS) {
    if (!root || !CS || !CS.hint) return;
    let last = '';
    root.addEventListener('pointerover', (e) => {
      const k = kindOf(e.target) || '';
      if (k === last) return;
      last = k; CS.hint(k ? HINTS[k].filter((h) => !h.menu || window.CassettoMenu) : null);
    });
    root.addEventListener('pointerleave', () => { last = ''; CS.hint(null); });
  }
  statusHints($('#v-browse'), (t) => (t.closest('[data-key]') ? 'file' : 'space'), {
    file: [{ mouse: 'left', text: 'Pick · double-click: open' }, { keys: 'Ctrl', text: '+ click: one more' }, { keys: 'Shift', text: '+ click: all between' },
      { mouse: 'right', text: 'Menu', menu: true }, { action: 'assets.rename', text: 'Rename or move' }, { action: 'assets.delete', text: 'Delete them' }],
    space: [{ mouse: 'right', text: 'Menu', menu: true }, { action: 'assets.add', text: 'Add files' }, { action: 'assets.all', text: 'Pick all' }, { action: 'assets.find', text: 'Search' }],
  });
  /* ------------------------------------------------------------------ wiring */
  $$('#views-seg button').forEach((b) => b.addEventListener('click', () => setView(b.dataset.view)));
  $('#btn-add').addEventListener('click', () => pickFiles());
  $('#btn-undo').addEventListener('click', undo);
  let qTimer = 0;
  $('#q').addEventListener('input', () => { clearTimeout(qTimer); qTimer = setTimeout(() => { S.q = $('#q').value; if (S.view !== 'browse') S.view = 'browse'; render(); }, 160); });
  $('#q').addEventListener('keydown', (e) => { if (e.key === 'Escape') { $('#q').value = ''; S.q = ''; render(); $('#q').blur(); } });
  // dropping files anywhere adds them; on the picture of the file picked, replaces it
  let dragN = 0;
  const hideCover = () => { dragN = 0; $('#dropcover').hidden = true; };
  window.addEventListener('dragenter', (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { dragN++; $('#dropcover').hidden = false; } });
  window.addEventListener('dragleave', () => { dragN = Math.max(0, dragN - 1); if (!dragN) $('#dropcover').hidden = true; });
  window.addEventListener('dragover', (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
  window.addEventListener('drop', (e) => { e.preventDefault(); hideCover(); if (e.dataTransfer.files.length) pickFiles(e.dataTransfer.files); });
  const typing = (t) => !!(t && t.closest && t.closest('input, textarea, select, [contenteditable]'));
  const picked = () => ({ one: S.sel.size === 1 ? get([...S.sel][0]) : null, many: [...S.sel].map(get).filter(Boolean) });
  const canDelete = (many) => many.length && many.every((a) => writable(a.src).on && !a.scene && a.src === many[0].src);
  const ACTIONS = {
    'assets.add': () => pickFiles(),
    'assets.rename': () => { const { one, many } = picked(); if (one && writable(one.src).on && !one.scene) openMove([one]); else if (many.length > 1) openMove(many); },
    'assets.delete': () => { const { many } = picked(); if (canDelete(many)) openDelete(many); },
    'assets.open': () => { const { one } = picked(); if (one) openFile(one.key); },
    'assets.undo': () => undo(),
    'assets.all': () => { if (S.view === 'browse') { S.sel = new Set(filtered().map((a) => a.key)); markSel(); renderInspector(); } },
    'assets.find': () => { $('#q').focus(); $('#q').select(); },
    'assets.browse': () => setView('browse'), 'assets.production': () => setView('production'), 'assets.checks': () => setView('checks'),
    'assets.layout': () => { S.layout = S.layout === 'grid' ? 'list' : 'grid'; lsSet('assets:layout', S.layout); renderBrowse(); },
    'assets.bigger': () => { S.tile = Math.min(280, S.tile + 24); lsSet('assets:tile', S.tile); renderBrowse(); },
    'assets.smaller': () => { S.tile = Math.max(72, S.tile - 24); lsSet('assets:tile', S.tile); renderBrowse(); },
  };
  document.addEventListener('keydown', (e) => {
    if (!$('#modal').hidden) return;
    const id = K ? K.find(e, 'assets') : null;
    if (e.key === 'Escape' && !typing(e.target)) { if (S.sel.size) { S.sel.clear(); markSel(); renderInspector(); if (CS.selected) CS.selected(null); } return; }
    if (!id || (typing(e.target) && !K.hasMod(K.chord(e)))) return;
    const run = ACTIONS[id];
    if (run) { e.preventDefault(); run(); }
  });
  // The right-click menu (and Shift+F10 or the Menu key): a file is picked first unless it is among the files
  // picked already, as in a file manager, then what can be done with them; on the space around the files, adding
  // more. Inside Cassetto only (CassettoMenu, /shared/menu.js).
  if (window.CassettoMenu) {
    window.CassettoMenu.bind($('#v-browse'), {
      item: '[data-key]',
      select: (n) => { if (!S.sel.has(n.dataset.key)) pick(n.dataset.key); },
      items: () => {
        const { one, many } = picked();
        const canMove = (one && writable(one.src).on && !one.scene) || many.length > 1;
        return [
          one && { label: 'Open in its program', action: 'assets.open', run: ACTIONS['assets.open'] },
          '-',
          { label: many.length > 1 ? `Rename or move ${many.length} files…` : 'Rename or move…', action: 'assets.rename', disabled: !canMove, run: ACTIONS['assets.rename'] },
          { label: many.length > 1 ? `Delete ${many.length} files…` : 'Delete…', action: 'assets.delete', danger: true, disabled: !canDelete(many), run: ACTIONS['assets.delete'] },
        ];
      },
      empty: () => [
        { label: 'Add files…', action: 'assets.add', run: ACTIONS['assets.add'] },
        { label: 'Pick every file shown', action: 'assets.all', run: ACTIONS['assets.all'] },
        '-',
        { label: S.layout === 'grid' ? 'Show as a list' : 'Show as a grid', action: 'assets.layout', run: ACTIONS['assets.layout'] },
        { label: 'Undo the last change to the files', action: 'assets.undo', run: ACTIONS['assets.undo'] },
      ],
    });
  }
  if (K && K.onChange) K.onChange(() => $$('[data-keys]').forEach((b) => { const k = K.label(b.dataset.keys); if (k && !/\(/.test(b.title)) b.title += ` (${k})`; }));
  if (CS.on) {
    const outside = (ev) => { if (ev && ev.source === 'assets' && Date.now() < S.quietUntil) return; reloadSoon(); };
    CS.on('assets.changed', outside);
    for (const t of ['world.changed', 'puzzles.changed', 'characters.changed']) CS.on(t, () => reloadSoon(600));
    CS.on('activate', () => reloadSoon(50));
    CS.on('project.opened', () => { S.sel.clear(); S.ref = null; reloadSoon(50); });
  }
  load();
})();
