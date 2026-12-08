/* Characters: the cast of the game, one sheet each, and what the rest of the project says about them.
 *
 * The way to a character is Cassetto's project tree (its Characters branch, grouped and searched there). The
 * page shows:
 *   Sheet      one character: who they are (written here) beside where the world puts them, the puzzle steps
 *              they are in and what the game has for them (read from the other modules and the game's connector)
 *   Relations  who is what to whom, from the sheets' relations
 *
 * Names and ids are the world's (Plastico): changing them here goes through Cassetto to every module.
 * A sheet saves itself a moment after each change (PUT /api/characters/sheets/<id>).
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
  const NS = 'http://www.w3.org/2000/svg';
  function svgEl(tag, attrs) { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); return e; }
  function icon(d, w = 1.4) { const s = svgEl('svg', { viewBox: '0 0 16 16', 'aria-hidden': 'true' }); s.innerHTML = `<path d="${d}" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`; return s; }
  const IC = {
    talk: 'M2.5 3.5h7v4.5h-4l-3 2.5zM8.5 10h2.5l2.5 2V6.5h-1.5',
    scene: 'M2 5.5 8 2.5l6 3v5l-6 3-6-3z M2 5.5l6 3 6-3M8 8.5v5',
    chart: 'M2.5 3h4v3h-4z M9.5 3h4v3h-4z M6 11h4v3H6z M4.5 6v2.5h7V6 M8 8.5V11',
    game: 'M2.5 5.5h11v6h-11z M5 8.5h2 M6 7.5v2 M10.5 8h.01 M11.8 9.2h.01',
    check: 'M3 8.5 6.5 12 13 4.5',
    warn: 'M8 2.5 14 13H2z M8 6.5v3 M8 11.2h.01',
    x: 'M4 4l8 8M12 4l-8 8',
    star: 'M8 2.5l1.7 3.6 3.8.4-2.9 2.6.8 3.8L8 11l-3.4 1.9.8-3.8-2.9-2.6 3.8-.4z',
    plus: 'M8 3.5v9M3.5 8h9',
    person: 'M8 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 14c.5-3 2.5-4.5 5-4.5s4.5 1.5 5 4.5',
    up: 'M8 13V3M4 7l4-4 4 4',
  };
  const plural = (n, w, ws) => `${n} ${n === 1 ? w : (ws || w + 's')}`;
  const andList = (xs) => (xs.length < 2 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`);
  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } };
  const api = (m, p, b) => CS.api(m, p, b);

  /* ------------------------------------------------------------------ the words the sheets use */
  const ROLES = ['Protagonist', 'Ally', 'Mentor', 'Antagonist', 'Rival', 'Love interest', 'Comic relief', 'Gatekeeper', 'Informant', 'Neutral', 'Background'];
  const IMPORTANCE = [['main', 'Main'], ['supporting', 'Supporting'], ['minor', 'Minor'], ['background', 'Background']];
  const STATUSES = [['idea', 'Idea'], ['written', 'Written'], ['built', 'In game']];
  const FUNCTIONS = [['item', 'Gives an item'], ['info', 'Gives information'], ['hint', 'Gives hints'], ['blocks', 'Stands in the way'],
    ['needs', 'Needs help'], ['trade', 'Trades'], ['goal', 'Sets a goal'], ['companion', 'Comes along'], ['witness', 'Saw something'],
    ['herring', 'Red herring'], ['comic', 'Comic relief'], ['mood', 'Sets the mood']];
  const FN_LABEL = Object.fromEntries(FUNCTIONS);
  const IMP_LABEL = Object.fromEntries(IMPORTANCE);
  const STATUS_LABEL = Object.fromEntries(STATUSES);
  const COLORS = ['a0', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7'];
  // relations: [kind, tone, what the other one is to them]
  const REL = [
    ['parent of', 'family', 'child of'], ['child of', 'family', 'parent of'], ['sibling of', 'family', 'sibling of'],
    ['partner of', 'family', 'partner of'], ['relative of', 'family', 'relative of'], ['owner of', 'family', 'pet of'], ['pet of', 'family', 'owner of'],
    ['friend of', 'warm', 'friend of'], ['ally of', 'warm', 'ally of'], ['loves', 'warm', ''], ['admires', 'warm', ''], ['protects', 'warm', 'protected by'],
    ['rival of', 'hostile', 'rival of'], ['enemy of', 'hostile', 'enemy of'], ['fears', 'hostile', ''], ['distrusts', 'hostile', ''], ['owes', 'hostile', 'is owed by'], ['hunts', 'hostile', 'hunted by'],
    ['works for', 'work', 'employs'], ['employs', 'work', 'works for'], ['colleague of', 'work', 'colleague of'], ['customer of', 'work', 'serves'],
    ['knows', 'other', 'knows'],
  ];
  const REL_BY = new Map(REL.map((r) => [r[0], r]));
  const TONES = [['family', 'Family'], ['warm', 'Friendly'], ['hostile', 'Hostile'], ['work', 'Work'], ['other', 'Other']];
  // how a kind reads in a sentence: “is friend of”, but “loves”, “works for”
  const isW = (k) => { const n = String(k || '').trim().toLowerCase(); return !n || /^is\s/.test(n) ? (n ? '' : 'is ') : /\b(of|by|to|with)$/.test(n) ? 'is ' : ''; };
  const toneOf = (kind) => (REL_BY.get(String(kind || '').trim().toLowerCase()) || [])[1] || 'other';
  const SECTIONS = [['summary', 'Summary'], ['drive', 'Drive'], ['voice', 'Voice'], ['look', 'Look'], ['function', 'Function'], ['arc', 'Arc'],
    ['relations', 'Relations'], ['talk', 'Talk'], ['notes', 'Notes']];

  /* ------------------------------------------------------------------ state */
  const pid = () => { const p = CS.project && CS.project(); return p ? p.id : 'solo'; };
  const S = {
    D: null, sel: lsGet(`characters:sel:${pid()}`) || null, view: 'sheet',
    act: CS.act ? CS.act() : 'all',          // the act on screen in the suite: the sheet's arc and places start there
    dirty: new Map(), timers: new Map(), inflight: new Set(), loading: null, reloadTimer: 0,
    hist: [], fwd: [],     // undo and redo: [{id, before, after, key, t}], a sheet as it was and became
  };
  const chars = () => (S.D ? S.D.characters : []);
  const byId = (id) => chars().find((c) => c.id === id) || null;
  const cur = () => byId(S.sel);
  const blank = (c) => ({ name: c.name, role: '', importance: '', status: 'idea', color: '', logline: '', description: '', wants: '', needs: '', fears: '',
    secret: '', flaw: '', tone: '', tics: '', sample: '', appearance: '', look_notes: '', function_notes: '', arc_line: '', notes: '', portrait: '',
    tags: [], functions: [], palette: [], arc: {}, pictures: [], relations: [], topics: [] });
  const sheetOf = (c) => ({ ...blank(c), ...(c.sheet || {}) });
  const firstName = (n) => String(n || '').split(',')[0].trim();
  const restName = (n) => { const i = String(n || '').indexOf(','); return i < 0 ? '' : n.slice(i + 1).trim(); };
  const nameOf = (id) => { const c = byId(id); return c ? firstName(c.name) : id; };
  const actName = (a) => { const x = (S.D.acts || []).find((q) => q[0] === String(a)); return x ? `Act ${x[0]}${x[1] ? ' · ' + x[1] : ''}` : `Act ${a}`; };
  const sceneName = (id) => { const x = (S.D.scenes || []).find((q) => q[0] === id); return x ? x[1] : id; };
  const sceneAct = (id) => { const x = (S.D.scenes || []).find((q) => q[0] === id); return x ? x[2] : ''; };
  const chartName = (id) => { const x = (S.D.charts || []).find((q) => q.id === id); return x ? x.name : id; };
  const statesOf = (a) => ((S.D.states || {})[String(a)] || []);
  const stateName = (a, st) => { const x = statesOf(a).find((q) => q[0] === st); return x ? x[1] : st; };
  const groupOfState = (st) => { for (const g of S.D.groups || []) if (g.states.some((s) => s[0] === st)) return g; return null; };
  /** The state on screen of each group of the act (the one picked in any module, else the group's first). */
  function statesNow(a) {
    const out = [];
    for (const g of S.D.groups || []) {
      if (!g.acts.includes(String(a)) || !g.states.length) continue;
      const on = CS.state ? CS.state(g.id) : '';
      out.push(g.states.some((s) => s[0] === on) ? on : g.states[0][0]);
    }
    return out;
  }


  /* ------------------------------------------------------------------ pictures */
  const gameUrl = (id, f, w) => `/api/characters/game/${encodeURIComponent(id)}/${encodeURIComponent(f)}${w ? `?w=${w}` : ''}`;
  const fileUrl = (f, w) => `/api/characters/files/${encodeURIComponent(f)}${w ? `?w=${w}` : ''}`;
  /** The picture that stands for a character: the one picked on their sheet, else the game's figure, else their first picture. */
  function portraitOf(c, w) {
    const sh = c.sheet || {}, p = sh.portrait || '', pics = sh.pictures || [];
    if (p === 'none') return null;
    if (p.startsWith('game:') && (c.portraits || []).includes(p.slice(5))) return gameUrl(c.id, p.slice(5), w);
    if (p && pics.some((x) => x.file === p)) return fileUrl(p, w);
    if ((c.portraits || []).length) return gameUrl(c.id, c.portraits[0], w);
    return pics.length ? fileUrl(pics[0].file, w) : null;
  }
  const colorOf = (c) => { const k = (c.sheet || {}).color; return COLORS.includes(k) ? `var(--${k})` : 'var(--a7)'; };
  const initials = (n) => { const w = firstName(n).replace(/^(the|a|an)\s+/i, '').split(/\s+/).filter(Boolean); return ((w[0] || '?')[0] + (w[1] ? w[1][0] : '')).toUpperCase(); };
  function avatar(c, size = 32, cls = '') {
    const a = el('span', 'av ' + cls + (c.player ? ' player' : '')); a.style.setProperty('--c', colorOf(c));
    if (size !== 32) { a.style.width = a.style.height = size + 'px'; a.style.fontSize = Math.round(size * 0.38) + 'px'; }
    const url = portraitOf(c, Math.max(64, size * 2));
    if (url) { const i = el('img'); i.alt = ''; i.loading = 'lazy'; i.src = url; i.onerror = () => { i.remove(); a.textContent = initials(c.name); }; a.append(i); }
    else a.textContent = c.player ? 'You' : initials(c.name);
    if (c.player && !url) a.style.fontSize = Math.round(size * 0.3) + 'px';
    return a;
  }

  /* ------------------------------------------------------------------ loading and saving */
  function status(state, text) { if (CS.status) CS.status(state, text); }
  async function load() {
    if (S.loading) return S.loading;
    S.loading = (async () => {
      try {
        const D = await api('GET', '/api/characters/cast');
        for (const c of D.characters) if (S.dirty.has(c.id)) c.sheet = S.dirty.get(c.id);   // what isn't saved yet wins
        S.D = D;
        for (const p of D.problems || []) if (!S.told) { S.told = true; if (CS.error) CS.error(p); }
        if (S.sel && !byId(S.sel)) S.sel = null;
        if (!S.sel && chars().length && S.view === 'sheet') S.sel = (chars().find((c) => !c.player) || chars()[0]).id;
        render();
      } catch (e) {
        if (e.code === 'no_project') { S.D = null; render(); return; }
        toast(`Couldn’t read the cast: ${e.message}`, 'bad');
      } finally { S.loading = null; }
    })();
    return S.loading;
  }
  function reloadSoon(ms = 250) { clearTimeout(S.reloadTimer); S.reloadTimer = setTimeout(load, ms); }
  /** Change a character's sheet: `fn` gets a copy to change. It saves a moment later. */
  function edit(c, fn, now) {
    const before = JSON.parse(JSON.stringify(sheetOf(c)));
    const s = JSON.parse(JSON.stringify(before));
    fn(s);
    remember(c.id, before, s);
    changed(c, s, now);
  }
  function changed(c, s, now) {
    c.sheet = s; S.dirty.set(c.id, s);
    status('dirty', 'Not saved yet');
    clearTimeout(S.timers.get(c.id));
    S.timers.set(c.id, setTimeout(() => save(c.id), now ? 0 : 700));
  }
  /* --- undo and redo of the sheets: every edit() is a step, as the sheet was and became. What is typed in one field,
     one keystroke after another, is one step. An undone step can be redone until the next edit. Taking someone out
     of the cast or giving them a new id isn't a step here: those change the world and the charts too. */
  function remember(id, before, after) {
    const ev = window.event, key = ev && ev.type === 'input' && ev.target ? ev.target : null;
    const last = S.hist[S.hist.length - 1], now = Date.now();
    if (key && last && last.key === key && last.id === id && now - last.t < 2000) { last.after = JSON.parse(JSON.stringify(after)); last.t = now; }
    else { S.hist.push({ id, before, after: JSON.parse(JSON.stringify(after)), key, t: now }); if (S.hist.length > 200) S.hist.shift(); }
    S.fwd = [];
    histButtons();
  }
  function histButtons() { $('#btn-undo').disabled = !S.hist.length; $('#btn-redo').disabled = !S.fwd.length; }
  function describe(h) {
    if (h.kind === 'name') return `the name ${firstName(h.before)} → ${firstName(h.after)}`;
    const who = firstName(nameOf(h.id));
    const keys = [...new Set([...Object.keys(h.before), ...Object.keys(h.after)])].filter((k) => JSON.stringify(h.before[k]) !== JSON.stringify(h.after[k]));
    if (keys.length === 1) return `${who}’s ${keys[0].replace(/^_+/, '').replace(/_/g, ' ')}`;
    return keys.length ? `${keys.length} changes to ${who}’s sheet` : `a change to ${who}’s sheet`;
  }
  function travel(back) {
    const from = back ? S.hist : S.fwd, to = back ? S.fwd : S.hist;
    const h = from.pop();
    if (!h) { toast(back ? 'Nothing to undo.' : 'Nothing to redo.'); return; }
    const c = byId(h.id);
    if (!c) { toast('That character isn’t in the cast any more: nothing undone.', 'bad'); S.hist = S.hist.filter((x) => x.id !== h.id); S.fwd = S.fwd.filter((x) => x.id !== h.id); histButtons(); return; }
    to.push(h);
    histButtons();
    if (h.kind === 'name') { setName(c, back ? h.before : h.after, true); toast(`${back ? 'Undone' : 'Redone'}: ${describe(h)}.`); return; }
    const s = JSON.parse(JSON.stringify(back ? h.before : h.after));
    if ('name' in s) s.name = c.name;          // the name has steps of its own (it goes through the world)
    changed(c, s);
    if (S.sel !== h.id) select(h.id, S.view === 'relations' ? null : 'sheet'); else render();
    toast(`${back ? 'Undone' : 'Redone'}: ${describe(h)}.`);
  }
  async function save(id) {
    const s = S.dirty.get(id); if (!s) return;
    S.inflight.add(id); status('busy', 'Saving');
    try {
      const r = await api('PUT', `/api/characters/sheets/${encodeURIComponent(id)}`, s);
      if (S.dirty.get(id) === s) { S.dirty.delete(id); const c = byId(id); if (c) c.sheet = r.sheet; }
      if (!S.dirty.size) status('saved', 'Saved');
    } catch (e) { status('err', `Not saved: ${e.message}`); toast(`Couldn’t save ${nameOf(id)}’s sheet: ${e.message}`, 'bad'); }
    finally { S.inflight.delete(id); }
  }
  async function flush() {
    for (const id of [...S.dirty.keys()]) { clearTimeout(S.timers.get(id)); await save(id); }
    for (let i = 0; i < 50 && S.inflight.size; i++) await new Promise((r) => setTimeout(r, 60));
  }

  /* ------------------------------------------------------------------ toasts and dialogs */
  let toastTimer = 0;
  function toast(msg, kind, action) {
    const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (kind === 'bad' ? ' bad' : '');
    if (action) t.append(btn(action.label, '', () => { t.hidden = true; action.run(); }));
    t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, kind === 'bad' ? 8000 : 4200);
  }
  function modal(build, wide) {
    const m = $('#modal'), box = $('#modal-box');
    box.textContent = ''; box.className = 'modal-box' + (wide ? ' wide' : '');
    const close = () => { m.hidden = true; box.textContent = ''; };
    build(box, close);
    m.hidden = false;
    const f = box.querySelector('input, textarea, select, button.primary'); if (f) f.focus();
    m.onclick = (e) => { if (e.target === m) close(); };
    return close;
  }
  function modalHead(box, title, sub) { box.append(el('h2', '', title)); if (sub) box.append(el('p', '', sub)); }
  function lightbox(url) {
    const lb = el('div', 'lightbox'); const i = el('img'); i.src = url; i.alt = ''; lb.append(i);
    lb.onclick = () => lb.remove(); document.addEventListener('keydown', function k(e) { if (e.key === 'Escape') { lb.remove(); document.removeEventListener('keydown', k); } });
    document.body.append(lb);
  }

  /* ------------------------------------------------------------------ the order of the cast */
  // the player first, then by importance, then by name (the relations' circle and Next / Previous follow it)
  const impRank = (c) => { const i = IMPORTANCE.findIndex((x) => x[0] === (c.sheet || {}).importance); return i < 0 ? 9 : i; };
  const castOrder = (a, b) => (b.player - a.player) || impRank(a) - impRank(b) || firstName(a.name).localeCompare(firstName(b.name));
  const ordered = () => chars().slice().sort(castOrder);

  function select(id, view) {
    S.sel = id; if (id) lsSet(`characters:sel:${pid()}`, id);
    if (CS && CS.selection) CS.selection(id ? `Character: ${nameOf(id)}` : '');
    if (view) S.view = view;
    if (S.view === 'relations' && id) S.rel.sel = { type: 'char', id };
    if (CS.selected) CS.selected(id ? { character: id } : null);
    render();
    if (view === 'sheet') { const v = $('#v-sheet'); v.scrollTop = 0; }
  }
  function step(dir) {
    const list = ordered();
    if (!list.length) return;
    const i = list.findIndex((c) => c.id === S.sel);
    select(list[(i + dir + list.length) % list.length].id, S.view === 'sheet' ? 'sheet' : null);
  }

  /* ------------------------------------------------------------------ rendering */
  function render() {
    if (S.D) fillLists();
    for (const b of $$('#views-seg button')) b.setAttribute('aria-pressed', String(b.dataset.view === S.view));
    for (const v of ['sheet', 'relations']) $(`#v-${v}`).hidden = S.view !== v;
    $('#btn-new').disabled = !S.D;
    const note = $('#view-note');
    if (!S.D) { $('#v-sheet').textContent = ''; $('#v-sheet').append(blankState()); note.textContent = ''; return; }
    note.textContent = S.view === 'relations' ? 'Each relation is written on one character’s sheet' : '';
    keepFocus(() => { if (S.view === 'sheet') renderSheet(); else renderRelations(); });
  }
  /** Redraws without losing the field being typed in (its place is kept by its data-f key). */
  function keepFocus(fn) {
    const a = document.activeElement, key = a && a.dataset ? a.dataset.f : null;
    const pos = key && 'selectionStart' in a ? [a.selectionStart, a.selectionEnd] : null;
    const scroll = $(`#v-${S.view}`).scrollTop;
    fn();
    $(`#v-${S.view}`).scrollTop = scroll;
    if (key) { const b = document.querySelector(`[data-f="${CSS.escape(key)}"]`); if (b) { b.focus({ preventScroll: true }); if (pos) { try { b.setSelectionRange(pos[0], pos[1]); } catch (e) { /* not text */ } } } }
  }
  function blankState() {
    const d = el('div', 'blank'); const box = el('div');
    box.append(el('h2', '', 'No project open'), el('p', '', 'Open a project in Cassetto to see its characters.'));
    d.append(box); return d;
  }

  /* ------------------------------------------------------------------ fields */
  // A text field bound to a sheet field: it changes the sheet as you type, and saves a moment later.
  function textField(c, key, label, opts = {}) {
    const f = el('label', 'f' + (opts.cls ? ' ' + opts.cls : ''));
    if (label) f.append(el('span', '', label));
    const multi = opts.rows != null;
    const x = el(multi ? 'textarea' : 'input', 'txt');
    if (multi) x.rows = opts.rows; else x.type = 'text';
    x.value = sheetOf(c)[key] || ''; x.placeholder = opts.ph || '';
    x.dataset.f = `${c.id}:${key}`;
    if (opts.list) x.setAttribute('list', opts.list);
    x.addEventListener('input', () => edit(c, (s) => { s[key] = x.value; }));
    if (opts.after) x.addEventListener('change', opts.after);
    f.append(x);
    if (opts.help) f.append(el('small', '', opts.help));
    return f;
  }
  function seg(options, value, onPick, small) {
    const s = el('div', 'seg' + (small ? ' small' : ''));
    for (const [v, label, title] of options) {
      const b = btn(label, '', () => onPick(v === value ? '' : v), title); b.setAttribute('aria-pressed', String(v === value)); s.append(b);
    }
    return s;
  }
  function section(id, title, sub) {
    const s = el('section', 'sec'); s.id = `s-${id}`;
    const h = el('header'); h.append(el('h2', '', title)); if (sub) h.append(el('p', '', sub));
    s.append(h); return s;
  }

  /* ------------------------------------------------------------------ the sheet */
  function renderSheet() {
    const box = $('#v-sheet'); box.textContent = '';
    const c = cur();
    if (!c) {
      const d = el('div', 'blank'), b = el('div');
      b.append(el('h2', '', chars().length > 1 ? 'Pick a character' : 'Nobody in the cast yet'),
        el('p', '', chars().length > 1 ? 'Every character of the game is under Characters in the project tree: pick one there to open their sheet.'
          : 'Every character of the game, with who they are, where the world puts them, the puzzles they are in and what the game has for them.'));
      b.append(btn('New character', 'btn primary', openNew));
      d.append(b); box.append(d); return;
    }
    const sh = sheetOf(c);
    const wrap = el('div', 'sheet');
    wrap.append(hero(c, sh));
    // the table of contents, sticky as the sheet scrolls
    const toc = el('nav', 'toc'); toc.setAttribute('aria-label', 'Sections');
    for (const [id, nm] of SECTIONS) { const a = el('a', '', nm); a.href = `#s-${id}`; a.dataset.sec = id; a.addEventListener('click', (e) => { e.preventDefault(); const t = $(`#s-${id}`); if (t) t.scrollIntoView({ behavior: 'smooth', block: 'start' }); }); toc.append(a); }
    wrap.append(toc);
    const cols = el('div', 'cols');
    const main = el('div', 'main-col'); const rail = el('aside', 'rail'); rail.setAttribute('aria-label', 'Across the project');
    main.append(secSummary(c), secDrive(c), secVoice(c), secLook(c, sh), secFunction(c, sh), secArc(c, sh), secRelations(c, sh), secTalk(c, sh), secNotes(c));
    if (!c.player) {
      const dz = el('div', 'danger-zone');
      dz.append(el('span', '', c.in_world ? 'Taking them out of the cast takes them out of the world and every scene. Their sheet goes to the project’s trash.' : 'Their sheet goes to the project’s trash.'));
      dz.append(btn('Remove from the cast…', 'btn small danger', () => openRemove(c)));
      main.append(dz);
    }
    rail.append(cardWhere(c), cardSteps(c), cardGame(c));
    if (EMB) rail.append(cardAssets(c), cardStory(c));
    rail.append(cardChecks(c));
    cols.append(main, rail); wrap.append(cols); box.append(wrap);
    watchToc(box);
  }
  function watchToc(box) {
    const links = $$('.toc a', box);
    const onScroll = () => {
      let on = SECTIONS[0][0];
      for (const [id] of SECTIONS) { const s = $(`#s-${id}`, box); if (s && s.getBoundingClientRect().top - box.getBoundingClientRect().top < 120) on = id; }
      for (const a of links) a.classList.toggle('on', a.dataset.sec === on);
    };
    box.onscroll = onScroll; onScroll();
  }
  function hero(c, sh) {
    const h = el('div', 'hero');
    // the portrait: click to pick another, or a picture of their own
    const p = el('button', 'portrait'); p.type = 'button'; p.title = 'Choose the picture that stands for them';
    const url = portraitOf(c, 320);
    if (url) { const i = el('img'); i.alt = `${c.name}`; i.src = url; p.append(i); } else { const a = avatar(c, 150, 'big'); p.append(a); }
    p.append(el('span', 'pick', 'Change picture'));
    p.addEventListener('click', () => openPortrait(c));
    h.append(p);
    const m = el('div', 'hero-main');
    const nr = el('div', 'name-row');
    const n = el('input', 'name-in'); n.value = c.name; n.dataset.f = `${c.id}:__name`; n.setAttribute('aria-label', 'Name');
    n.title = 'Their name, and after a comma what they are (“Elda, the edicola’s vendor”): the other modules show the part before the comma.';
    n.addEventListener('keydown', (e) => { if (e.key === 'Enter') n.blur(); if (e.key === 'Escape') { n.value = c.name; n.blur(); } });
    n.addEventListener('change', () => setName(c, n.value));
    nr.append(n);
    const go = el('div', 'facts');
    m.append(nr);
    // id, where they come from
    const idl = el('div', 'idline');
    if (!c.player) {
      const ic = el('span', 'idchip'); ic.append(document.createTextNode(c.id));
      ic.title = 'Their id: what puzzle steps, scenes and the game’s characters/<id>/ folder use';
      if (c.in_world || !S.D.world) ic.append(btn('Change', '', () => openChangeId(c), 'Give them another id everywhere'));
      idl.append(ic);
    } else idl.append(el('span', 'badge', 'The player: in every scene you take them to'));
    if (!c.player && S.D.world && !c.in_world) { const b = el('span', 'badge warn', 'Not in the world yet'); idl.append(b, btn('Add to the world', 'btn small', () => adopt(c.id, c.name), 'Adds them to Plastico’s world, so they can be placed in scenes')); }
    if (c.in_game && !c.player) { const b = el('span', 'badge ok'); b.append(icon(IC.check, 1.8), document.createTextNode('In the game')); b.title = `The game has a characters/${c.id}/ folder`; idl.append(b); }
    m.append(idl);
    // role, importance, status, colour
    const props = el('div', 'props');
    const role = el('label', 'prop'); role.append(el('span', '', 'Role'));
    const ri = el('input', 'txt'); ri.value = sh.role; ri.placeholder = c.player ? 'Protagonist' : 'Ally, antagonist…'; ri.setAttribute('list', 'dl-roles'); ri.dataset.f = `${c.id}:role`;
    ri.addEventListener('input', () => edit(c, (s) => { s.role = ri.value; }));
    role.append(ri); props.append(role);
    const imp = el('div', 'prop'); imp.append(el('span', '', 'Importance'), seg(IMPORTANCE.map(([v, l]) => [v, l]), sh.importance, (v) => { edit(c, (s) => { s.importance = v; }); render(); }, true));
    props.append(imp);
    const st = el('div', 'prop'); st.append(el('span', '', 'Sheet'), seg(STATUSES.map(([v, l]) => [v, l, v === 'idea' ? 'Still an idea' : v === 'written' ? 'Written: ready to draw, write and build' : 'Built into the game']), sh.status || 'idea', (v) => { edit(c, (s) => { s.status = v || 'idea'; }); render(); }, true));
    props.append(st);
    const col = el('div', 'prop'); col.append(el('span', '', 'Colour'));
    const sws = el('div', 'swatches');
    const none = btn('', 'sw none', () => { edit(c, (s) => { s.color = ''; }); render(); }, 'No colour of their own'); none.setAttribute('aria-pressed', String(!sh.color)); sws.append(none);
    for (const k of COLORS) { const b = btn('', 'sw', () => { edit(c, (s) => { s.color = k; }); render(); }, 'Their colour on the relations'); b.style.setProperty('--c', `var(--${k})`); b.setAttribute('aria-pressed', String(sh.color === k)); sws.append(b); }
    col.append(sws); props.append(col);
    m.append(props);
    // tags
    m.append(tagEditor(c, sh));
    // what the project says, in numbers, each one a way to it
    const scenesN = c.scenes.length, lines = c.dialogues.reduce((n, d) => n + (d.lines || 0), 0);
    if (c.acts.length) go.append(fact(c.acts.length === 1 ? 'act' : 'acts', c.acts.join(', ')));
    if (!c.player) go.append(fact(scenesN === 1 ? 'scene' : 'scenes', String(scenesN), scenesN ? () => { const s = firstScene(c); if (s) showScene(s.scene, s.act, s.state); } : null, 'Show them in Plastico'));
    go.append(fact(c.steps.length === 1 ? 'puzzle step' : 'puzzle steps', String(c.steps.length), c.steps.length ? () => openSteps(c) : null, 'Their steps, highlighted in Puzzle Charts'));
    if (c.gives.length) go.append(fact(c.gives.length === 1 ? 'item given' : 'items given', String(c.gives.length)));
    if (c.in_game && !c.player) go.append(fact(lines === 1 ? 'line in the game' : 'lines in the game', String(lines)));
    if ((sh.relations || []).length) go.append(fact((sh.relations || []).length === 1 ? 'relation' : 'relations', String(sh.relations.length), () => { S.view = 'relations'; S.rel.sel = { type: 'char', id: c.id }; render(); }, 'Show their relations'));
    m.append(go);
    h.append(m);
    return h;
  }
  function fact(label, value, run, title) {
    const f = el(run ? 'button' : 'span', 'fact'); if (run) { f.type = 'button'; f.addEventListener('click', run); f.title = title || ''; }
    f.append(el('b', '', value), document.createTextNode(label)); return f;
  }
  function tagEditor(c, sh) {
    const t = el('div', 'tags');
    for (const tag of sh.tags || []) {
      const x = el('span', 'tag', tag);
      x.append(btn('×', '', () => { edit(c, (s) => { s.tags = s.tags.filter((q) => q !== tag); }); render(); }, `Take off “${tag}”`));
      t.append(x);
    }
    const i = el('input', 'tag-in'); i.placeholder = '+ tag'; i.setAttribute('list', 'dl-tags'); i.dataset.f = `${c.id}:__tag`; i.setAttribute('aria-label', 'Add a tag');
    i.title = 'Tags group the cast as you like: a family, a place, a faction (Enter adds one)';
    const add = () => { const v = i.value.trim(); if (!v) return; i.value = ''; edit(c, (s) => { if (!s.tags.includes(v)) s.tags.push(v); }); render(); };
    i.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(); } });
    i.addEventListener('change', add);
    t.append(i);
    return t;
  }

  function secSummary(c) {
    const s = section('summary', 'Summary', 'Who they are, for anyone who opens the project.');
    const g = el('div', 'stack');
    g.append(textField(c, 'logline', 'In one line', { ph: c.player ? 'A stranger in town, looking for the man who…' : 'An old homeless man who only talks to his cat', help: 'Shown when you point at them in the project tree.' }));
    g.append(textField(c, 'description', 'Description', { rows: 4, ph: 'Their story so far, what they do all day, what the player should feel meeting them.' }));
    s.append(g); return s;
  }
  function secDrive(c) {
    const s = section('drive', 'Drive', 'What moves them: it makes their lines and their puzzles make sense.');
    const g = el('div', 'grid2');
    g.append(textField(c, 'wants', 'Wants', { rows: 2, ph: 'What they are after' }), textField(c, 'needs', 'Needs', { rows: 2, ph: 'What would really help them' }),
      textField(c, 'fears', 'Fears', { rows: 2, ph: 'What they avoid' }), textField(c, 'flaw', 'Flaw', { rows: 2, ph: 'What gets in their way' }),
      textField(c, 'secret', 'Secret', { rows: 2, ph: 'What they hide, and from whom', cls: 'wide' }));
    s.append(g); return s;
  }
  function secVoice(c) {
    const s = section('voice', 'Voice', 'How they talk, so every line sounds like them.');
    const g = el('div', 'grid2');
    g.append(textField(c, 'tone', 'Tone', { ph: 'Warm, hurried, sly…' }), textField(c, 'tics', 'Words and habits', { ph: 'Calls everyone “captain”' }));
    s.append(g);
    const q = el('div', 'quote'); q.style.marginTop = '12px'; q.append(textField(c, 'sample', 'A line of theirs', { rows: 2, ph: '“She says you smell of trains and bad news.”' }));
    s.append(q);
    const sample = c.dialogues.flatMap((d) => d.sample || []).slice(0, 3);
    if (sample.length) {
      const fg = el('div', 'from-game'); fg.append(el('b', '', 'What they say in the game'));
      for (const t of sample) fg.append(el('q', '', t));
      s.append(fg);
    }
    return s;
  }
  function secLook(c, sh) {
    const s = section('look', 'Look', 'How they look: the description, the designs and pictures, their colours.');
    s.append(textField(c, 'appearance', 'Appearance', { rows: 3, ph: 'Shape, clothes, what you notice first' }));
    const pf = el('div', 'f'); pf.style.marginTop = '14px'; pf.append(el('span', '', 'Designs and pictures'));
    const pics = el('div', 'pics');
    for (const f of c.portraits || []) {
      const p = el('div', 'pic');
      const im = el('button', 'img'); im.type = 'button'; const i = el('img'); i.alt = ''; i.loading = 'lazy'; i.src = gameUrl(c.id, f, 300); im.append(i);
      im.addEventListener('click', () => lightbox(gameUrl(c.id, f)));
      if (sh.portrait === `game:${f}` || (!sh.portrait && f === c.portraits[0])) p.append(el('span', 'star', 'PORTRAIT'));
      p.append(im, el('span', 'src', `From the game: ${f}`)); pics.append(p);
    }
    for (const pic of sh.pictures || []) {
      const p = el('div', 'pic');
      const im = el('button', 'img'); im.type = 'button'; const i = el('img'); i.alt = pic.caption || ''; i.loading = 'lazy'; i.src = fileUrl(pic.file, 300); im.append(i);
      im.addEventListener('click', () => lightbox(fileUrl(pic.file)));
      const acts = el('div', 'acts');
      const star = btn('', '', () => { edit(c, (x) => { x.portrait = pic.file; }); render(); }, 'Use as their portrait'); star.append(icon(IC.star));
      const rm = btn('', '', () => { edit(c, (x) => { x.pictures = x.pictures.filter((q) => q.file !== pic.file); if (x.portrait === pic.file) x.portrait = ''; }); render(); }, 'Take this picture off the sheet'); rm.append(icon(IC.x));
      acts.append(star, rm); p.append(im, acts);
      if (sh.portrait === pic.file || (!sh.portrait && !c.portraits.length && pic === sh.pictures[0])) p.append(el('span', 'star', 'PORTRAIT'));
      const cap = el('input', 'txt'); cap.value = pic.caption || ''; cap.placeholder = 'Caption'; cap.dataset.f = `${c.id}:cap:${pic.file}`;
      cap.addEventListener('input', () => edit(c, (x) => { const q = x.pictures.find((y) => y.file === pic.file); if (q) q.caption = cap.value; }));
      p.append(cap); pics.append(p);
    }
    const drop = el('button', 'drop'); drop.type = 'button'; drop.textContent = 'Add pictures: click, or drop them here';
    drop.addEventListener('click', () => pickFiles(c));
    for (const ev of ['dragenter', 'dragover']) drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('over'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('over'));
    drop.addEventListener('drop', (e) => { e.preventDefault(); drop.classList.remove('over'); upload(c, [...e.dataTransfer.files]); });
    pics.append(drop);
    pf.append(pics);
    s.append(pf);
    // palette
    const pal = el('div', 'f'); pal.style.marginTop = '14px'; pal.append(el('span', '', 'Palette'));
    const row = el('div', 'palette');
    (sh.palette || []).forEach((col, i) => {
      const ch = el('span', 'chipc'); ch.style.background = col; ch.title = col;
      const inp = el('input'); inp.type = 'color'; inp.value = /^#[0-9a-f]{6}$/i.test(col) ? col : '#888888'; inp.setAttribute('aria-label', `Colour ${i + 1}`);
      inp.addEventListener('change', () => { edit(c, (x) => { x.palette[i] = inp.value; }); render(); });
      const x = btn('×', 'x', () => { edit(c, (q) => { q.palette.splice(i, 1); }); render(); }, 'Take this colour off');
      ch.append(inp, x); row.append(ch);
    });
    if ((sh.palette || []).length < 10) {
      const add = el('label', 'chipc'); add.style.display = 'grid'; add.style.placeItems = 'center'; add.title = 'Add a colour'; add.append(icon(IC.plus));
      const inp = el('input'); inp.type = 'color'; inp.value = '#7c8b96'; inp.setAttribute('aria-label', 'Add a colour');
      inp.addEventListener('change', () => { edit(c, (x) => { x.palette.push(inp.value); }); render(); });
      add.append(inp); row.append(add);
    }
    pal.append(row); s.append(pal);
    const ln = textField(c, 'look_notes', 'For the artists', { rows: 2, ph: 'Silhouette, poses, what never changes, what changes act by act' }); ln.style.marginTop = '14px';
    s.append(ln);
    return s;
  }
  function secFunction(c, sh) {
    const s = section('function', 'Function', 'What they are for in the game: what the player gets from them, or has to get past.');
    const ch = el('div', 'choices');
    for (const [k, label] of FUNCTIONS) {
      const b = btn(label, 'choice', () => { edit(c, (x) => { x.functions = x.functions.includes(k) ? x.functions.filter((q) => q !== k) : [...x.functions, k]; }); render(); });
      b.setAttribute('aria-pressed', String((sh.functions || []).includes(k))); ch.append(b);
    }
    s.append(ch);
    const fn = textField(c, 'function_notes', '', { rows: 2, ph: 'How they do it: what they give, ask, hide or block, and when' }); fn.style.marginTop = '12px';
    s.append(fn);
    // what the puzzle charts already say they do
    const leads = [...new Set(c.steps.flatMap((x) => x.leads_to || []))];
    const d = el('div', 'derived');
    if (c.gives.length) { const p = el('div'); p.append(el('b', '', 'Gives '), document.createTextNode(andList(c.gives.map((g) => `“${g}”`)))); d.append(p); }
    if (leads.length) { const p = el('div'); p.append(el('b', '', 'Their steps lead to '), document.createTextNode(andList(leads.map((g) => `“${g}”`)))); d.append(p); }
    const setsF = [...new Set(c.dialogues.flatMap((x) => x.sets || []))], needsF = [...new Set(c.dialogues.flatMap((x) => x.needs || []))];
    const givesI = [...new Set(c.dialogues.flatMap((x) => x.gives || []))];
    if (givesI.length) { const p = el('div'); p.append(el('b', '', 'In the game they give '), document.createTextNode(givesI.join(', '))); d.append(p); }
    if (setsF.length || needsF.length) { const p = el('div'); p.append(el('b', '', 'Their talk '), document.createTextNode([setsF.length ? `sets ${setsF.join(', ')}` : '', needsF.length ? `waits for ${needsF.join(', ')}` : ''].filter(Boolean).join('; '))); d.append(p); }
    if (!d.children.length) d.append(el('div', 'muted', c.steps.length ? 'Their puzzle steps don’t give an item or lead to a sub goal yet.' : 'No puzzle step has them yet: give a step’s Who their name in Puzzle Charts.'));
    s.append(d);
    return s;
  }
  function secArc(c, sh) {
    const s = section('arc', 'Arc', 'How they change over the game, act by act.');
    s.append(textField(c, 'arc_line', 'From… to…', { ph: 'From hiding in the bins to standing up for the town' }));
    const box = el('div', 'arc');
    const acts = S.D.acts.length ? S.D.acts : [['1', '']];
    for (const [aid, an] of acts) {
      const inIt = c.player || c.acts.includes(aid);
      const r = el('div', 'arc-act' + (S.act === aid ? ' cur' : '') + (inIt ? '' : ' out'));
      const lab = el('div', 'lab'); lab.append(el('b', '', `Act ${aid}`)); if (an) lab.append(el('span', '', an));
      const n = c.steps.filter((x) => x.act === aid).length, sc = Object.values((c.where || {})[aid] || {}).flat();
      lab.append(el('span', 'badge', inIt ? [n ? plural(n, 'step') : '', sc.length ? plural(new Set(sc).size, 'scene') : ''].filter(Boolean).join(' · ') || 'In it' : 'Not in this act'));
      const t = el('textarea', 'txt'); t.rows = 2; t.value = (sh.arc || {})[aid] || ''; t.placeholder = inIt ? 'Where they stand, what they want now, what changes for them' : 'Not in this act: say why, or what happens to them meanwhile';
      t.dataset.f = `${c.id}:arc:${aid}`; t.setAttribute('aria-label', `Act ${aid}`);
      t.addEventListener('input', () => edit(c, (x) => { x.arc = x.arc || {}; if (t.value.trim()) x.arc[aid] = t.value; else delete x.arc[aid]; }));
      r.append(lab, t); box.append(r);
    }
    s.append(box); return s;
  }
  function secRelations(c, sh) {
    const s = section('relations', 'Relations', 'Who they are to the others. Each reads “they are … the other”.');
    const rows = el('div', 'rows');
    const others = chars().filter((x) => x.id !== c.id).sort((a, b) => firstName(a.name).localeCompare(firstName(b.name)));
    (sh.relations || []).forEach((r, i) => {
      const row = el('div', 'rrow');
      const who = el('select', 'txt'); who.setAttribute('aria-label', 'Who');
      for (const o of others) { const op = el('option', '', firstName(o.name)); op.value = o.id; who.append(op); }
      if (!others.some((o) => o.id === r.to)) { const op = el('option', '', `${r.to} (not in the cast)`); op.value = r.to; who.append(op); }
      who.value = r.to;
      who.addEventListener('change', () => { edit(c, (x) => { x.relations[i].to = who.value; }); render(); });
      const kind = el('input', 'txt'); kind.value = r.kind; kind.placeholder = 'friend of'; kind.setAttribute('list', 'dl-kinds'); kind.dataset.f = `${c.id}:rk:${i}`; kind.setAttribute('aria-label', 'What they are to them');
      const kw = el('span', 'kind'), dot = el('span', 'tone'); kw.append(dot, kind);
      const tone = () => { const t = toneOf(kind.value); dot.style.background = `var(--t-${t})`; dot.title = (TONES.find((x) => x[0] === t) || [, ''])[1]; };
      tone();
      kind.addEventListener('input', () => { edit(c, (x) => { x.relations[i].kind = kind.value; }); tone(); });
      const note = el('input', 'txt'); note.value = r.note; note.placeholder = 'How it shows, what it means for the puzzles'; note.dataset.f = `${c.id}:rn:${i}`; note.setAttribute('aria-label', 'Note');
      note.addEventListener('input', () => edit(c, (x) => { x.relations[i].note = note.value; }));
      const x = btn('', 'btn small icon ghost', () => { edit(c, (q) => { q.relations.splice(i, 1); }); render(); }, 'Remove this relation'); x.append(icon(IC.x));
      row.append(who, kw, note, x); rows.append(row);
    });
    s.append(rows);
    if (others.length) {
      const add = btn('Add a relation', 'btn small add-row', () => {
        const taken = new Set((sh.relations || []).map((r) => r.to));
        const o = others.find((q) => !taken.has(q.id) && !q.player) || others[0];
        edit(c, (x) => { x.relations.push({ to: o.id, kind: '', note: '' }); }); render();
        const k = document.querySelector(`[data-f="${CSS.escape(`${c.id}:rk:${(sheetOf(c).relations || []).length - 1}`)}"]`); if (k) k.focus();
      });
      add.prepend(icon(IC.plus));
      const see = btn('See them on the relations', 'btn small ghost add-row', () => { S.view = 'relations'; S.rel.sel = { type: 'char', id: c.id }; render(); }, 'The relations view, with this character picked');
      const r2 = el('div', 'row-btns'); r2.append(add, see); s.append(r2);
    }
    // what the others' sheets say about them
    const inv = [];
    for (const o of chars()) for (const r of (o.sheet || {}).relations || []) if (o.id !== c.id && r.to === c.id) inv.push([o, r]);
    if (inv.length) {
      const d = el('div', 'inverse'); d.append(el('b', '', 'What the others say'));
      for (const [o, r] of inv) {
        const b = el('button'); b.type = 'button';
        const back = (REL_BY.get(String(r.kind).trim().toLowerCase()) || [])[2];
        if (back) b.append(document.createTextNode(`${firstName(c.name)} ${isW(back)}${back} `), el('u', '', firstName(o.name)));
        else b.append(el('u', '', firstName(o.name)), document.createTextNode(` ${r.kind || 'is linked to'} ${firstName(c.name)}`));
        if (r.note) b.append(document.createTextNode(` · ${r.note}`));
        b.title = `From ${firstName(o.name)}’s sheet: open it`;
        b.addEventListener('click', () => select(o.id, 'sheet'));
        d.append(b);
      }
      s.append(d);
    }
    return s;
  }
  function secTalk(c, sh) {
    const s = section('talk', 'Talk', 'What the player can talk to them about. The game’s own conversation is in the column on the right.');
    const rows = el('div', 'rows');
    (sh.topics || []).forEach((t, i) => {
      const row = el('div', 'trow');
      const a = el('input', 'txt'); a.value = t.text; a.placeholder = 'Topic: “Anybody new in town?”'; a.dataset.f = `${c.id}:tt:${i}`; a.setAttribute('aria-label', 'Topic');
      a.addEventListener('input', () => edit(c, (x) => { x.topics[i].text = a.value; }));
      const b = el('input', 'txt'); b.value = t.notes; b.placeholder = 'When it opens, what it gives, what it sets'; b.dataset.f = `${c.id}:tn:${i}`; b.setAttribute('aria-label', 'Notes');
      b.addEventListener('input', () => edit(c, (x) => { x.topics[i].notes = b.value; }));
      const x = btn('', 'btn small icon ghost', () => { edit(c, (q) => { q.topics.splice(i, 1); }); render(); }, 'Remove this topic'); x.append(icon(IC.x));
      row.append(a, b, x); rows.append(row);
    });
    s.append(rows);
    const add = btn('Add a topic', 'btn small add-row', () => {
      edit(c, (x) => { x.topics.push({ text: '', notes: '' }); }); render();
      const k = document.querySelector(`[data-f="${CSS.escape(`${c.id}:tt:${(sheetOf(c).topics || []).length - 1}`)}"]`); if (k) k.focus();
    });
    add.prepend(icon(IC.plus)); s.append(add);
    const game = c.dialogues.flatMap((d) => d.topics || []);
    if (game.length && !(sh.topics || []).length) {
      const imp = btn(`Copy the game’s ${plural(game.length, 'topic')} here`, 'btn small ghost add-row', () => {
        edit(c, (x) => { for (const t of game) x.topics.push({ text: t.text, notes: t.if.length ? `Only when ${t.if.join(' and ')}` : '' }); }); render();
      }, 'Start from what the game’s conversation already offers');
      s.append(imp);
    }
    // with Story: the topics as the options of a conversation, to write what is said for each
    if (EMB && (sh.topics || []).some((t) => t.text.trim())) {
      const mk = btn('Make a conversation from these topics', 'btn small ghost add-row', () => {
        const ts = sh.topics.filter((t) => t.text.trim());
        CS.navigate('story', { new: { name: `${firstName(c.name) || c.id}: topics`, who: [c.id], nodes: [
          { id: 'n1', kind: 'line', who: c.id, text: '', next: 'n2' },
          { id: 'n2', kind: 'choice', options: [...ts.map((t) => ({ text: t.text, next: '' })), { text: 'Goodbye.', next: 'n3' }], notes: ts.filter((t) => t.notes.trim()).map((t) => `${t.text}: ${t.notes}`).join('\n') },
          { id: 'n3', kind: 'end' }] } });
      }, 'In Story: a greeting, then a choice with a topic in each option');
      mk.prepend(icon(IC.plus)); s.append(mk);
    }
    return s;
  }
  function secNotes(c) {
    const s = section('notes', 'Notes', 'Anything else: ideas, references, what is still undecided.');
    s.append(textField(c, 'notes', '', { rows: 5, ph: 'Inspired by…, to decide: …' }));
    return s;
  }

  /* ------------------------------------------------------------------ the rail: what the other modules say */
  function card(title, ic, count) {
    const c = el('section', 'card'); const h = el('header'); const t = el('h3');
    t.append(icon(ic), document.createTextNode(title)); if (count != null) t.append(el('em', '', String(count)));
    h.append(t); c.append(h); return c;
  }
  function cardWhere(c) {
    const k = card('Where they are · Plastico', IC.scene);
    if (c.player) { k.append(el('p', '', 'The player is wherever you take them. Their steps say where they have to go.')); return k; }
    if (!S.D.world) { k.append(el('p', '', 'This project has no world.')); return k; }
    const box = el('div', 'where');
    const acts = S.D.acts.map((a) => a[0]).filter((a) => (c.where || {})[a] || c.acts.includes(a));
    for (const a of acts) {
      const wa = el('div', 'where-act'); wa.append(el('b', '', actName(a)));
      const per = (c.where || {})[a] || {};
      const t = el('table'); const now = new Set(S.act === a ? statesNow(a) : []);
      const keys = statesOf(a).length ? statesOf(a).map((x) => x[0]) : ['any'];
      for (const st of keys) {
        const tr = el('tr', now.has(st) ? 'now' : '');
        tr.append(el('td', '', st === 'any' ? 'Always' : stateName(a, st)));
        const td = el('td'); const sc = per[st] || [];
        if (!sc.length) td.append(el('span', 'muted', 'nowhere'));
        sc.forEach((sid, i) => { if (i) td.append(document.createTextNode(', ')); td.append(btn(sceneName(sid), 'lnk', () => showScene(sid, a, st), `Show ${sceneName(sid)} in Plastico${st !== 'any' ? `, in ${stateName(a, st)}` : ''}`)); });
        tr.append(td); t.append(tr);
      }
      wa.append(t); box.append(wa);
    }
    if (!acts.length) box.append(el('p', '', c.in_world ? 'In no scene yet.' : 'Not in the world yet, so in no scene.'));
    k.append(box);
    if (c.in_world && S.D.scenes.length) k.append(placeControl(c));
    k.append(el('p', 'help', 'Who is where is the world’s: Plastico’s Characters here, on each scene.'));
    return k;
  }
  function placeControl(c) {
    const p = el('div', 'place');
    const sc = el('select', 'txt'); sc.setAttribute('aria-label', 'Scene');
    const o0 = el('option', '', 'Put them in a scene…'); o0.value = ''; sc.append(o0);
    const acts = S.act && S.act !== 'all' ? [S.act] : S.D.acts.map((a) => a[0]);
    for (const a of acts) {
      const og = el('optgroup'); og.label = actName(a);
      for (const [sid, nm, sa] of S.D.scenes) if (sa === a) { const o = el('option', '', nm); o.value = sid; og.append(o); }
      if (og.children.length) sc.append(og);
    }
    const when = el('select', 'txt'); when.setAttribute('aria-label', 'When'); when.style.maxWidth = '110px';
    const fillWhen = () => {
      when.textContent = ''; const a = sceneAct(sc.value);
      const o = el('option', '', 'Always'); o.value = ''; when.append(o);
      for (const [st, nm] of statesOf(a)) { const q = el('option', '', nm); q.value = st; when.append(q); }
      when.disabled = !sc.value || !statesOf(a).length;
    };
    sc.addEventListener('change', fillWhen); fillWhen();
    const go = btn('Put', 'btn small', async () => {
      if (!sc.value) { sc.focus(); return; }
      go.disabled = true;
      try {
        const added = await CS.call('world.place_person', c.id, sc.value, when.value ? [when.value] : null);
        toast(added.length ? `${firstName(c.name)} is in ${sceneName(sc.value)} ${when.value ? `in ${stateName(sceneAct(sc.value), when.value)}` : 'always'} now.` : `${firstName(c.name)} was there already.`);
        reloadSoon(50);
      } catch (e) { toast(`Couldn’t put them there: ${e.message}`, 'bad'); go.disabled = false; }
    }, 'Adds them to Characters here on that scene, in Plastico');
    p.append(sc, when, go);
    return p;
  }
  const KIND_VAR = { action: 'var(--k-action)', item: 'var(--k-item)', combo: 'var(--k-combo)', setup: 'var(--k-setup)', subgoal: 'var(--k-subgoal)', goal: 'var(--k-goal)', phase: 'var(--k-phase)' };
  function stepRow(x, c, mention) {
    const b = el('button', 'step'); b.type = 'button';
    const g = el('span', 'g ' + x.kind); g.style.setProperty('--k', KIND_VAR[x.kind] || 'var(--k-action)');
    const t = el('span'); t.append(document.createTextNode(x.title));
    const meta = el('span', 'meta');
    const bits = [x.scene ? sceneName(x.scene) : '', x.when ? stateName(x.act, x.when) : '', mention ? `with ${nameOf(mention)}` : ''].filter(Boolean);
    meta.textContent = bits.join(' · ');
    if (x.not_there) { const w = el('span', 'w', `${bits.length ? ' · ' : ''}not there then`); w.title = `The world doesn’t put ${firstName(c.name)} in ${sceneName(x.scene)}${x.when ? ` in ${stateName(x.act, x.when)}` : ''}`; meta.append(w); }
    if (meta.textContent) t.append(meta);
    if ((x.leads_to || []).length) t.append(el('span', 'to', `→ ${x.leads_to.join(', ')}`));
    b.append(g, t);
    b.title = 'Open this step in Puzzle Charts';
    b.addEventListener('click', () => { if (EMB) CS.navigate('puzzles', { chart: x.chart, step: x.step }); });
    return b;
  }
  function cardSteps(c) {
    const k = card('In the puzzles · Puzzle Charts', IC.chart, c.steps.length);
    if (!c.steps.length) k.append(el('p', '', 'In no puzzle step yet. A step’s Who in Puzzle Charts puts them in it.'));
    const by = new Map();
    for (const x of c.steps) { if (!by.has(x.chart)) by.set(x.chart, []); by.get(x.chart).push(x); }
    const box = el('div', 'steps');
    for (const [cid, xs] of by) {
      const h = el('div', 'chart-h'); h.append(el('span', '', xs[0].chart_name), el('small', '', `act ${xs[0].act}`));
      if (EMB) h.append(btn('Highlight', 'btn small ghost', () => CS.navigate('puzzles', { chart: cid, who: c.id }), `Open ${xs[0].chart_name} with ${firstName(c.name)}’s steps highlighted`));
      box.append(h);
      for (const x of xs) box.append(stepRow(x, c));
    }
    k.append(box);
    if (c.mentions.length) {
      const h = el('div', 'chart-h'); h.style.marginTop = '12px'; h.append(el('span', '', `Mentioned in ${plural(c.mentions.length, 'other step')}`)); k.append(h);
      const m = el('div', 'steps');
      for (const x of c.mentions.slice(0, 12)) m.append(stepRow(x, c));
      k.append(m);
    }
    return k;
  }
  /** Their assets, from Cassetto's Assets module: the files linked to them and what the game keeps for them (figures). */
  function cardAssets(c) {
    const k = card('Assets', IC.game); k.hidden = true;
    const ref = `character:${c.id}`;
    CS.call('assets.for_refs', [ref]).then((r) => {
      const xs = (r || {})[ref] || [];
      k.hidden = false;
      k.querySelector('h3').append(el('em', '', String(xs.length)));
      const pics = xs.filter((x) => x.kind === 'image');
      if (pics.length) {
        const f = el('div', 'figs assets');
        for (const x of pics.slice(0, 8)) {
          const i = el('img'); i.alt = x.path; i.title = `${x.path}${x.by === 'linked' ? ' (linked here)' : ' (in the game)'}: open it in Assets`; i.loading = 'lazy';
          i.src = `/api/assets/file?key=${encodeURIComponent(x.key)}&w=120`; i.style.cursor = 'pointer';
          i.addEventListener('click', () => CS.navigate('assets', { asset: x.key })); f.append(i);
        }
        k.append(f);
      }
      const other = xs.length - pics.length;
      k.append(el('p', '', xs.length ? `${plural(pics.length, 'picture')}${other ? ` and ${plural(other, 'other file')}` : ''}, in the game or linked to ${firstName(c.name) || 'them'}.`
        : `No file is linked to ${firstName(c.name) || 'them'} yet. Link one in Assets, or plan the ones they need.`));
      const row = el('div', 'row-btns'); row.style.marginTop = '8px';
      row.append(btn('Their assets', 'btn small', () => CS.navigate('assets', { character: c.id, name: firstName(c.name) })));
      row.append(btn('Plan one…', 'btn small ghost', () => CS.navigate('assets', { plan: { links: [ref], name: `${firstName(c.name)}: ` } })));
      k.append(row);
    }).catch(() => k.remove());
    return k;
  }
  /** What they say in Story's conversations: how much, where, a line or two; and a new conversation with them. */
  function cardStory(c) {
    const k = card('Conversations · Story', IC.talk); k.hidden = true;
    CS.call('dialogue.lines', c.id).then((r) => {
      k.hidden = false;
      const cs = (r && r.conversations) || [];
      k.querySelector('h3').append(el('em', '', String(cs.length)));
      k.append(el('p', '', cs.length ? `${plural(r.lines, 'line')}, ${plural(r.words, 'word')}, in ${plural(cs.length, 'conversation')}.`
        : `${firstName(c.name) || 'They'} say nothing in Story yet.`));
      if (cs.length) {
        const ul = el('div', 'rows'); ul.style.marginTop = '8px';
        for (const x of cs.slice(0, 8)) { const b = btn(x.name, 'btn small ghost', () => CS.navigate('story', { conversation: x.id }), 'Open it in Story'); b.style.justifyContent = 'flex-start'; ul.append(b); }
        k.append(ul);
      }
      for (const s of (r && r.sample) || []) { const q = el('p', 'help', `“${s.text}”`); q.style.fontStyle = 'italic'; k.append(q); }
      const row = el('div', 'row-btns'); row.style.marginTop = '8px';
      row.append(btn('New conversation…', 'btn small', () => CS.navigate('story', { new: { name: `${firstName(c.name) || c.id}`, who: [c.id] } }), `A conversation with ${firstName(c.name) || 'them'}, in Story`));
      k.append(row);
    }).catch(() => k.remove());
    return k;
  }
  function cardGame(c) {
    const k = card('In the game', IC.game);
    if (!S.D.godot) { k.append(el('p', '', 'No game is linked (Plastico › World settings).')); return k; }
    if (!c.in_game) { k.append(el('p', '', `The game’s connector finds nothing for ${c.name || c.id} in the game yet: no figure and no conversation.`)); return k; }
    if ((c.portraits || []).length) {
      const f = el('div', 'figs');
      for (const p of c.portraits.slice(0, 4)) { const i = el('img'); i.alt = p; i.title = p; i.loading = 'lazy'; i.src = gameUrl(c.id, p, 120); i.style.cursor = 'zoom-in'; i.addEventListener('click', () => lightbox(gameUrl(c.id, p))); f.append(i); }
      k.append(f);
    }
    const d = el('div', 'dlg');
    if (!c.dialogues.length) d.append(el('p', '', 'No conversation file in their folder.'));
    for (const x of c.dialogues) {
      const f = el('div', 'file'); f.append(document.createTextNode(`characters/${c.id}/${x.file}`)); d.append(f);
      if (x.error) { d.append(el('p', '', `It ${x.error}.`)); continue; }
      d.append(el('div', '', `${plural(x.lines, 'line')} of theirs in ${plural(x.nodes, 'node')}${x.speakers.length ? `, with ${andList(x.speakers.map(nameOf))}` : ''}.`));
      if (x.topics.length) {
        const ul = el('ul');
        for (const t of x.topics) { const li = el('li', '', `“${t.text}”`); for (const cond of t.if) { li.append(document.createTextNode(' ')); li.append(el('span', 'flag cond', cond)); } ul.append(li); }
        d.append(ul);
      }
      const kv = (label, items, cls) => { if (!items.length) return; const r = el('div', 'kv'); r.append(el('span', '', label)); for (const i of items) r.append(el('span', 'flag ' + (cls || ''), i)); d.append(r); };
      kv('Sets', x.sets); kv('Needs', x.needs, 'cond'); kv('Gives', x.gives, 'item'); kv('Takes', x.takes, 'item'); kv('Events', x.events);
    }
    k.append(d);
    return k;
  }
  /** What is worth a look about a character, from every module. */
  function checksOf(c) {
    const out = [];
    const nm = firstName(c.name);
    if (!c.player && S.D.world && !c.in_world) out.push({ level: 'warn', text: `${nm} isn’t in the world: Plastico can’t put them in a scene, and their puzzle steps count as broken links.`, fix: [['Add to the world', () => adopt(c.id, c.name)]] });
    const off = c.steps.filter((x) => x.not_there);
    if (off.length) out.push({ level: 'warn', text: `${plural(off.length, 'step has', 'steps have')} ${nm} where the world doesn’t put them then: ${andList(off.slice(0, 3).map((x) => `“${x.title}”`))}${off.length > 3 ? '…' : ''}.`, fix: [['Open the step', () => CS.navigate('puzzles', { chart: off[0].chart, step: off[0].step })]] });
    if (!c.player && c.in_world) {
      for (const a of [...new Set(c.steps.map((x) => x.act))]) {
        if (a && !(c.where || {})[a] && S.D.acts.some((q) => q[0] === a)) out.push({ level: 'warn', text: `In act ${a}’s puzzles, but in none of its scenes.` });
      }
      if (!c.steps.length && !Object.keys(c.where || {}).length) out.push({ level: 'info', text: 'In no scene and in no puzzle step yet.' });
      else if (!c.steps.length) out.push({ level: 'info', text: 'In the world, but in no puzzle step: someone to meet, or still waiting for a purpose.' });
    }
    for (const r of (c.sheet || {}).relations || []) if (!byId(r.to)) out.push({ level: 'warn', text: `A relation names “${r.to}”, who isn’t in the cast.` });
    if (!c.written) out.push({ level: 'info', text: 'Nothing written about them yet.' });
    if (S.D.godot && c.in_game && !c.player && !c.dialogues.length) out.push({ level: 'info', text: 'In the game, but with no conversation file.' });
    if (S.D.godot && !c.in_game && !c.player && (c.sheet || {}).status === 'built') out.push({ level: 'warn', text: `The sheet says “In game”, but the linked game has no character ${c.id} that Cassetto can find.` });
    return out;
  }
  function cardChecks(c) {
    const xs = checksOf(c);
    const k = card('Checks', IC.warn, xs.filter((x) => x.level !== 'info').length || null);
    if (!xs.length) { const ok = el('div', 'ok-line'); ok.append(icon(IC.check, 1.8), document.createTextNode('Nothing to look at.')); k.append(ok); return k; }
    const box = el('div', 'checks');
    for (const x of xs) {
      const r = el('div', 'check ' + x.level); r.append(el('span', 'dot'));
      const t = el('div', '', x.text);
      if (x.fix) { const f = el('div', 'fix'); for (const [label, run] of x.fix) f.append(btn(label, 'btn small', run)); t.append(f); }
      r.append(t); box.append(r);
    }
    k.append(box); return k;
  }

  /* ------------------------------------------------------------------ to the other modules */
  function showScene(sid, act, st) {
    if (!EMB) { toast('Plastico is in Cassetto: open the project there.'); return; }
    if (act && CS.setAct) CS.setAct(act);
    if (st && st !== 'any') { const g = groupOfState(st); if (g && CS.setState) CS.setState(g.id, st); }
    CS.navigate('plastico', { scene: sid });
  }
  function firstScene(c) {
    const acts = S.act && S.act !== 'all' ? [S.act, ...Object.keys(c.where || {})] : Object.keys(c.where || {});
    for (const a of acts) {
      const per = (c.where || {})[a] || {};
      const now = statesOf(a).length ? statesNow(a) : ['any'];
      for (const st of [...now, ...Object.keys(per)]) if ((per[st] || []).length) return { scene: per[st][0], act: a, state: st };
    }
    return null;
  }
  function openSteps(c) {
    if (!EMB || !c.steps.length) return;
    const inAct = c.steps.find((x) => x.act === S.act) || c.steps[0];
    CS.navigate('puzzles', { chart: inAct.chart, who: c.id });
  }

  /* ------------------------------------------------------------------ changes that go through the world */
  async function setName(c, v, undoing) {
    v = v.split(/\s+/).join(' ').trim();
    if (!v || v === c.name) { renderSheet(); return; }
    try {
      await flush();
      const was = c.name;
      const r = await api('POST', '/api/characters/name', { id: c.id, name: v });
      c.name = r.name; if (c.sheet) c.sheet.name = r.name;
      if (!undoing) { S.hist.push({ id: c.id, kind: 'name', before: was, after: r.name, t: Date.now() }); S.fwd = []; histButtons(); }   // a step of its own
      status('saved', 'Saved'); render(); reloadSoon(100);
    } catch (e) { toast(`Couldn’t rename them: ${e.message}`, 'bad'); render(); }
  }
  async function adopt(id, name) {
    try {
      await flush();
      const r = await api('POST', '/api/characters/adopt', { id, name });
      toast(`${firstName(r.name)} is in the world now: put them in a scene from their sheet, or in Plastico.`);
      await load(); select(r.id, 'sheet');
    } catch (e) { toast(`Couldn’t add them: ${e.message}`, 'bad'); }
  }
  function openNew() {
    modal((box, close) => {
      modalHead(box, 'New character', 'They join the world’s cast, so Plastico can put them in scenes and Puzzle Charts can give them steps.');
      const f = el('label', 'f'); f.append(el('span', '', 'Name'));
      const i = el('input', 'txt'); i.placeholder = 'Elda, the edicola’s vendor'; f.append(i);
      f.append(el('small', '', 'After a comma, what they are: the other modules show the part before it.'));
      box.append(f);
      const err = el('div', 'modal-err'); err.hidden = true; box.append(err);
      const ok = btn('Add to the cast', 'btn primary', async () => {
        const v = i.value.trim(); if (!v) { i.focus(); return; }
        ok.disabled = true;
        try {
          const r = await api('POST', '/api/characters/new', { name: v });
          close(); S.view = 'sheet'; await load(); select(r.id, 'sheet');
          const n = $('.name-in'); if (n) n.blur();
        } catch (e) { ok.disabled = false; err.hidden = false; err.textContent = e.message; }
      });
      i.addEventListener('keydown', (e) => { if (e.key === 'Enter') ok.click(); if (e.key === 'Escape') close(); });
      const foot = el('div', 'modal-foot'); foot.append(btn('Cancel', 'btn', close), ok); box.append(foot);
    });
  }
  function openChangeId(c) {
    modal((box, close) => {
      modalHead(box, `A new id for ${firstName(c.name)}`, 'The id is what puzzle steps, scenes and the linked game use. Everything in this project follows: the world and who is where, the puzzle steps, the sheets.');
      const f = el('label', 'f'); f.append(el('span', '', 'Id'));
      const i = el('input', 'txt mono'); i.value = c.id; f.append(i);
      f.append(el('small', '', c.in_game ? `The linked game keeps calling them ${c.id}: change it in the game too, or the game and the plan stop matching.` : 'Small letters (a-z), digits and _.'));
      box.append(f);
      const err = el('div', 'modal-err'); err.hidden = true; box.append(err);
      const ok = btn('Change it everywhere', 'btn primary', async () => {
        const v = i.value.trim(); if (!v || v === c.id) { close(); return; }
        ok.disabled = true;
        try {
          await flush();
          const r = await api('POST', '/api/characters/rename', { old: c.id, new: v });
          close(); toast(`${firstName(c.name)} is ${r.id} now${r.steps ? `: ${plural(r.steps, 'puzzle step')} followed` : ''}.`); await load(); select(r.id);
        } catch (e) { ok.disabled = false; err.hidden = false; err.textContent = e.message; }
      });
      i.addEventListener('keydown', (e) => { if (e.key === 'Enter') ok.click(); if (e.key === 'Escape') close(); });
      const foot = el('div', 'modal-foot'); foot.append(btn('Cancel', 'btn', close), ok); box.append(foot);
    });
  }
  function openRemove(c) {
    const scenes = c.scenes.length, steps = c.steps.length;
    modal((box, close) => {
      modalHead(box, `Remove ${firstName(c.name)} from the cast?`, '');
      const ul = el('ul'); ul.style.cssText = 'margin:0 0 6px;padding-left:18px;font-size:13px;color:var(--ink-2)';
      if (c.in_world) ul.append(el('li', '', `They leave the world${scenes ? ` and ${plural(scenes, 'scene')}` : ''} (Plastico can undo it).`));
      ul.append(el('li', '', 'Their sheet and pictures go to the project’s trash (characters/.trash).'));
      if (steps) ul.append(el('li', '', `${plural(steps, 'puzzle step')} still ${steps === 1 ? 'names' : 'name'} them, and will show as broken links until changed.`));
      if (c.in_game) ul.append(el('li', '', `The game’s characters/${c.id}/ folder isn’t touched.`));
      box.append(ul);
      const ok = btn('Remove', 'btn primary', async () => {
        ok.disabled = true;
        try { await flush(); S.dirty.delete(c.id); await api('POST', '/api/characters/remove', { id: c.id }); close(); S.sel = null; toast(`${firstName(c.name)} is out of the cast.`); await load(); if (S.sel) select(S.sel); }
        catch (e) { ok.disabled = false; toast(`Couldn’t remove them: ${e.message}`, 'bad'); }
      });
      ok.style.background = 'var(--danger)'; ok.style.borderColor = 'var(--danger)';
      const foot = el('div', 'modal-foot'); foot.append(btn('Keep them', 'btn', close), ok); box.append(foot);
    });
  }
  function openPortrait(c) {
    const sh = sheetOf(c);
    modal((box, close) => {
      modalHead(box, `${firstName(c.name)}’s portrait`, 'The picture that stands for them on their sheet and on the relations.');
      const g = el('div', 'pick-grid');
      const opt = (key, label, url) => {
        const cur = sh.portrait || (c.portraits.length ? `game:${c.portraits[0]}` : (sh.pictures[0] || {}).file || 'none');
        const b = el('button'); b.type = 'button'; b.setAttribute('aria-pressed', String(cur === key));
        if (url) { const i = el('img'); i.alt = ''; i.src = url; b.append(i); } else { const n = el('span', 'none', initials(c.name)); n.style.color = colorOf(c); b.append(n); }
        b.append(document.createTextNode(label));
        b.addEventListener('click', () => { edit(c, (x) => { x.portrait = key; }, true); close(); render(); });
        g.append(b);
      };
      for (const f of c.portraits || []) opt(`game:${f}`, f.replace(/^portrait_|\.png$/g, ''), gameUrl(c.id, f, 200));
      for (const p of sh.pictures || []) opt(p.file, p.caption || 'Picture', fileUrl(p.file, 200));
      opt('none', 'Initials', null);
      box.append(g);
      const foot = el('div', 'modal-foot'); foot.append(btn('Upload a picture…', 'btn', () => { close(); pickFiles(c, true); }), btn('Done', 'btn primary', close)); box.append(foot);
    }, true);
  }
  let filesFor = null;
  function pickFiles(c, asPortrait) { filesFor = { id: c.id, portrait: !!asPortrait }; const f = $('#file-in'); f.value = ''; f.click(); }
  $('#file-in').addEventListener('change', (e) => { const c = (filesFor && byId(filesFor.id)) || cur(); if (c) upload(c, [...e.target.files], !!(filesFor && filesFor.portrait)); filesFor = null; });
  async function upload(c, files, asPortrait) {
    files = files.filter((f) => /^image\//.test(f.type));
    if (!files.length) return;
    status('busy', 'Adding pictures');
    const added = [];
    for (const f of files) {
      try {
        const r = await fetch(`/api/characters/pictures/${encodeURIComponent(c.id)}`, { method: 'PUT', headers: { 'X-Cassetto': '1', 'Content-Type': f.type }, body: f });
        const d = await r.json(); if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
        added.push({ file: d.file, caption: f.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').slice(0, 120) });
      } catch (e) { toast(`Couldn’t add ${f.name}: ${e.message}`, 'bad'); }
    }
    if (added.length) { edit(c, (x) => { x.pictures.push(...added); if (asPortrait) x.portrait = added[0].file; }, true); render(); }
    else status('saved', 'Saved');
  }

  /* ------------------------------------------------------------------ relations */
  // Who is what to whom. A relation is written on one character's sheet ("Amy is owner of the fat cat") and may
  // hold only in some acts. The view shows the cast as a map (drag from a character's + onto another to add a
  // relation) or as a grid (rows: whose sheet says it; columns: who it is about), beside a panel that reads and
  // edits what is picked: the whole cast, one character, or one relation.
  S.rel = { mode: lsGet('characters:relmode') === 'grid' ? 'grid' : 'map', hide: new Set(), all: false, sel: null, draft: null, pos: new Map() };
  const norm = (k) => String(k || '').trim().toLowerCase();
  const inverseOf = (kind) => (REL_BY.get(norm(kind)) || [])[2] || '';
  const toneName = (t) => (TONES.find((x) => x[0] === t) || [, 'Other'])[1];
  const actIds = () => new Set((S.D.acts || []).map((a) => a[0]));
  const relAct = () => (S.act && S.act !== 'all' && actIds().has(S.act) ? S.act : 'all');
  const knownActs = (r) => (r.acts || []).filter((a) => actIds().has(String(a))).map(String);
  /** Holds in that act: a relation with no act of the world's named holds through the whole story. */
  const holdsIn = (r, a) => { if (a === 'all') return true; const k = knownActs(r); return !k.length || k.includes(a); };
  const actsText = (r) => { const k = knownActs(r); return k.length ? `${k.length === 1 ? 'act' : 'acts'} ${andList(k)}` : ''; };
  function relList() {
    const out = [];
    for (const c of chars()) ((c.sheet || {}).relations || []).forEach((r, i) => {
      if (!r.to || r.to === c.id || !byId(r.to)) return;
      out.push({ from: c.id, to: r.to, i, kind: String(r.kind || '').trim(), note: r.note || '', acts: r.acts || [], tone: toneOf(r.kind) });
    });
    return out;
  }
  const relShown = () => { const a = relAct(); return relList().filter((r) => holdsIn(r, a) && !S.rel.hide.has(r.tone)); };
  const relOf = (sel) => (sel && sel.type === 'rel' ? relList().find((r) => r.from === sel.from && r.i === sel.i) || null : null);
  const sentence = (r) => `${nameOf(r.from)} ${isW(r.kind || 'linked to')}${r.kind || 'linked to'} ${nameOf(r.to)}`;
  /** The other side of a relation, when the other's sheet has it. */
  const otherSide = (r, list = relList()) => { const back = inverseOf(r.kind); return list.find((q) => q.from === r.to && q.to === r.from && (back ? norm(q.kind) === back : true)) || null; };
  /** Relations whose other side is known (parent of: child of) but the other's sheet doesn't say it. */
  const oneSided = (list) => list.filter((r) => inverseOf(r.kind) && !list.some((q) => q.from === r.to && q.to === r.from && norm(q.kind) === inverseOf(r.kind)));
  function relSelect(sel) { S.rel.sel = sel; S.rel.draft = sel && sel.type === 'new' ? S.rel.draft : null; if (sel && sel.type === 'char' && CS.selected) { S.sel = sel.id; lsSet(`characters:sel:${pid()}`, sel.id); CS.selected({ character: sel.id }); } render(); }
  function startDraft(from, to) {
    S.rel.draft = { from, to: to || '', kind: '', note: '', acts: [], both: true };
    S.rel.sel = { type: 'new' }; render();
    const f = document.querySelector(to ? '#rp-kind' : '#rp-to'); if (f) f.focus();
  }

  function renderRelations() {
    const v = $('#v-relations'); v.textContent = '';
    if (S.rel.sel && S.rel.sel.type === 'rel' && !relOf(S.rel.sel)) S.rel.sel = null;
    if (S.rel.sel && S.rel.sel.type === 'char' && !byId(S.rel.sel.id)) S.rel.sel = null;
    if (S.rel.sel && S.rel.sel.type === 'new' && !S.rel.draft) S.rel.sel = null;
    const all = relList(), shown = relShown();
    const wrap = el('div', 'rel');
    wrap.append(relBar(all));
    const body = el('div', 'rel-body'), stage = el('div', 'rel-stage'), panel = el('aside', 'rel-panel');
    panel.setAttribute('aria-label', 'Details'); panel.id = 'rel-panel';
    body.append(stage, panel); wrap.append(body); v.append(wrap);
    const linked = new Set(shown.flatMap((r) => [r.from, r.to]));
    const sel = S.rel.sel, d = S.rel.draft;
    const keep = new Set(sel ? (sel.type === 'char' ? [sel.id] : sel.type === 'rel' ? [sel.from, (relOf(sel) || {}).to] : [d.from, d.to]) : []);
    const people = ordered().filter((c) => S.rel.all || linked.has(c.id) || keep.has(c.id));
    if (!people.length) stage.append(relEmpty(all));
    else if (S.rel.mode === 'grid') relGrid(stage, people, shown);
    else relMap(stage, people, shown);
    relPanel(panel, all);
  }

  function relBar(all) {
    const bar = el('div', 'rel-bar');
    bar.append(seg([['map', 'Map', 'The characters and the lines between them'], ['grid', 'Grid', 'Every pair: each row says what that character is to each column']], S.rel.mode,
      (m) => { if (!m) return; S.rel.mode = m; lsSet('characters:relmode', m); render(); }, true));
    const ap = el('label', 'act-pick'); ap.append(document.createTextNode('In'));
    const as = el('select', 'txt'); as.setAttribute('aria-label', 'The act whose relations to show');
    const o0 = el('option', '', 'Every act'); o0.value = 'all'; as.append(o0);
    for (const [aid, an] of S.D.acts || []) { const o = el('option', '', `Act ${aid}${an ? ' · ' + an : ''}`); o.value = aid; as.append(o); }
    as.value = relAct();
    as.title = 'The act on screen in every module: a relation that holds only in some acts shows in those';
    as.addEventListener('change', () => { S.act = as.value; if (CS.setAct) CS.setAct(as.value); render(); });
    ap.append(as); bar.append(ap);
    const tones = el('div', 'tones'); tones.setAttribute('role', 'group'); tones.setAttribute('aria-label', 'Kinds of relation');
    const a = relAct();
    for (const [k, l] of TONES) {
      const n = all.filter((r) => r.tone === k && holdsIn(r, a)).length;
      const on = !S.rel.hide.has(k);
      const b = btn('', 'tone-chip', () => { if (on) S.rel.hide.add(k); else S.rel.hide.delete(k); render(); }, `${on ? 'Hide' : 'Show'} the ${l.toLowerCase()} relations`);
      b.style.setProperty('--c', `var(--t-${k})`); b.setAttribute('aria-pressed', String(on));
      b.append(el('i'), document.createTextNode(l), el('em', '', String(n))); tones.append(b);
    }
    bar.append(tones, el('span', 'grow'));
    const everyone = btn('Whole cast', 'btn small', () => { S.rel.all = !S.rel.all; render(); }, S.rel.all ? 'Show only the characters with a relation' : 'Show the characters without a relation too, to link them');
    everyone.setAttribute('aria-pressed', String(S.rel.all)); bar.append(everyone);
    if (S.rel.mode === 'map') bar.append(btn('Arrange again', 'btn small ghost', () => { lsSet(`characters:rel:${pid()}`, '{}'); S.rel.pos.clear(); render(); }, 'Lay the map out again, keeping related characters close'));
    return bar;
  }

  function relEmpty(all) {
    const d = el('div', 'blank'), b = el('div');
    if (all.length) b.append(el('h2', '', 'No relation on screen'), el('p', '', 'The act or the kinds of relation picked above leave none to show.'));
    else b.append(el('h2', '', 'No relations yet'), el('p', '', 'Who is family, friend, rival or boss of whom. Show the whole cast, then drag from one character’s + onto another, or pick a square of the grid.'));
    if (!S.rel.all) b.append(btn('Show the whole cast', 'btn primary', () => { S.rel.all = true; render(); }));
    d.append(b); return d;
  }

  /* --- the map: a force layout, kept where you move things (per project, in this browser) */
  function relPos() { try { return JSON.parse(lsGet(`characters:rel:${pid()}`) || '{}'); } catch (e) { return {}; } }
  function relLayout(people, rels, W, H) {
    const saved = relPos(), P = new Map(), fixed = new Set();
    const n = people.length;
    people.forEach((c, i) => {
      // where you put them stays; where the layout put them stays too, unless the stage changed size
      const mem = S.rel.pos.get(c.id), s = saved[c.id] || mem;
      if (s) { P.set(c.id, { x: s[0] * W, y: s[1] * H }); if (saved[c.id] || S.rel.size === `${W}x${H}`) fixed.add(c.id); return; }
      const a = (i / n) * Math.PI * 2 - Math.PI / 2, r = 0.32 + (i % 3) * 0.03;
      P.set(c.id, { x: W / 2 + Math.cos(a) * W * r, y: H / 2 + Math.sin(a) * H * r });
    });
    if (fixed.size < n) {
      const ids = people.map((c) => c.id), k = Math.sqrt((W * H) / Math.max(n, 1)) * 0.62;
      const links = rels.filter((r) => P.has(r.from) && P.has(r.to));
      let t = Math.min(W, H) / (S.rel.size ? 14 : 6);     // gentler when it only has to make room
      for (let it = 0; it < 320; it++) {
        const D = new Map(ids.map((id) => [id, { x: 0, y: 0 }]));
        for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
          const a = P.get(ids[i]), b = P.get(ids[j]);
          let dx = a.x - b.x, dy = a.y - b.y; let d = Math.hypot(dx, dy); if (d < 0.01) { dx = 0.01 * (i - j); dy = 0.01; d = 0.02; }
          const f = (k * k) / d; D.get(ids[i]).x += (dx / d) * f; D.get(ids[i]).y += (dy / d) * f; D.get(ids[j]).x -= (dx / d) * f; D.get(ids[j]).y -= (dy / d) * f;
        }
        for (const r of links) {
          // a spring with room for the label between the two
          const a = P.get(r.from), b = P.get(r.to), dx = a.x - b.x, dy = a.y - b.y, d = Math.hypot(dx, dy) || 0.01, f = (d - Math.max(k, 170)) * 0.9;
          D.get(r.from).x -= (dx / d) * f; D.get(r.from).y -= (dy / d) * f; D.get(r.to).x += (dx / d) * f; D.get(r.to).y += (dy / d) * f;
        }
        for (const id of ids) {
          if (fixed.has(id)) continue;
          const p = P.get(id), dd = D.get(id);
          dd.x += (W / 2 - p.x) * 0.06 * k / 40; dd.y += (H / 2 - p.y) * 0.06 * k / 40;      // a pull to the middle
          const m = Math.hypot(dd.x, dd.y) || 1;
          p.x = Math.max(70, Math.min(W - 70, p.x + (dd.x / m) * Math.min(m, t)));
          p.y = Math.max(56, Math.min(H - 76, p.y + (dd.y / m) * Math.min(m, t)));
        }
        t *= 0.985;
      }
    }
    // then no two may sit on each other: a portrait with its name under it takes about 92 × 80
    const free = people.map((c) => c.id).filter((id) => !fixed.has(id)), every = people.map((c) => c.id);
    for (let it = 0; it < 80 && free.length; it++) {
      let moved = false;
      for (const id of free) for (const o of every) {
        if (o === id) continue;
        const p = P.get(id), q = P.get(o), dx = p.x - q.x, dy = p.y - q.y, ox = 92 - Math.abs(dx), oy = 80 - Math.abs(dy);
        if (ox <= 0 || oy <= 0) continue;
        const share = fixed.has(o) ? 1 : 0.5; moved = true;
        if (ox / 92 < oy / 80) p.x += (dx >= 0 ? 1 : -1) * ox * share; else p.y += (dy >= 0 ? 1 : -1) * oy * share;
        p.x = Math.max(50, Math.min(W - 50, p.x)); p.y = Math.max(40, Math.min(H - 60, p.y));
      }
      if (!moved) break;
    }
    for (const [id, p] of P) S.rel.pos.set(id, [p.x / W, p.y / H]);
    S.rel.size = `${W}x${H}`;
    return P;
  }
  /** The lines: one per pair when both sheets agree (parent of / child of, or friends both ways), else one per relation. */
  function relEdges(rels, P) {
    const pairs = new Map();
    for (const r of rels) { if (!P.has(r.from) || !P.has(r.to)) continue; const key = [r.from, r.to].sort().join('|'); if (!pairs.has(key)) pairs.set(key, []); pairs.get(key).push(r); }
    const edges = [];
    for (const rs of pairs.values()) {
      const left = [...rs], list = [];
      while (left.length) {
        const r = left.shift(), back = inverseOf(r.kind);
        const j = back ? left.findIndex((q) => q.from === r.to && norm(q.kind) === back) : -1;
        if (j >= 0) { const q = left.splice(j, 1)[0]; list.push({ a: r.from, b: r.to, rels: [r, q], sym: norm(q.kind) === norm(r.kind) }); }
        else list.push({ a: r.from, b: r.to, rels: [r], sym: false });
      }
      list.forEach((e, n) => { e.bend = list.length === 1 ? 0 : (n - (list.length - 1) / 2) * 46; edges.push(e); });
    }
    return edges;
  }
  function relMap(stage, people, shown) {
    const svg = svgEl('svg', { class: 'rel-map', 'aria-label': 'The relations between the characters' });
    stage.append(svg);
    const W = Math.max(480, stage.clientWidth || 800), H = Math.max(360, stage.clientHeight || 560);
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    const P = relLayout(people, shown, W, H);
    const edges = relEdges(shown, P);
    const sel = S.rel.sel, selRel = relOf(sel), d = S.rel.draft;
    // who is in focus: a character and the ones they are linked to, or the two of a relation
    let focus = null;
    if (sel && sel.type === 'char') { focus = new Set([sel.id]); for (const r of shown) if (r.from === sel.id || r.to === sel.id) { focus.add(r.from); focus.add(r.to); } }
    else if (selRel) focus = new Set([selRel.from, selRel.to]);
    else if (sel && sel.type === 'new') focus = new Set([d.from, d.to].filter(Boolean));
    const defs = svgEl('defs');
    for (const [k] of TONES) { const m = svgEl('marker', { id: `ar-${k}`, viewBox: '0 0 10 10', refX: '8.5', refY: '5', markerWidth: '7', markerHeight: '7', orient: 'auto' }); const p = svgEl('path', { d: 'M0 1.2 9 5 0 8.8z' }); p.style.fill = `var(--t-${k})`; m.append(p); defs.append(m); }
    people.forEach((c) => { const cp = svgEl('clipPath', { id: `cp-${c.id}` }); cp.append(svgEl('circle', { cx: 0, cy: 0, r: 24 })); defs.append(cp); });
    svg.append(defs);
    const gE = svgEl('g'), gL = svgEl('g'), gN = svgEl('g'), gT = svgEl('g');
    svg.append(gE, gL, gN, gT);
    const R = 30;
    const geom = (e) => {
      const a = P.get(e.a), b = P.get(e.b);
      const [lo, hi] = e.a < e.b ? [a, b] : [b, a];     // the bend is on the same side for every line of a pair
      const dx = hi.x - lo.x, dy = hi.y - lo.y, len = Math.hypot(dx, dy) || 1;
      const mx = (a.x + b.x) / 2 - (dy / len) * e.bend, my = (a.y + b.y) / 2 + (dx / len) * e.bend;
      const cut = (p, q, r) => { const ux = q.x - p.x, uy = q.y - p.y, l = Math.hypot(ux, uy) || 1; return { x: p.x + (ux / l) * r, y: p.y + (uy / l) * r }; };
      const s = cut(a, { x: mx, y: my }, R), t = cut(b, { x: mx, y: my }, R + (e.sym ? 0 : 3));
      // the label sits in the middle of the line, or slides along it off any portrait or name
      const at = (u) => ({ x: (1 - u) * (1 - u) * s.x + 2 * (1 - u) * u * mx + u * u * t.x, y: (1 - u) * (1 - u) * s.y + 2 * (1 - u) * u * my + u * u * t.y });
      const clear = (q) => ![...P.values()].some((n) => Math.abs(n.x - q.x) < 52 && q.y - n.y > -38 && q.y - n.y < 66);
      const l = [0.5, 0.4, 0.6, 0.32, 0.68, 0.25, 0.75].map(at).find(clear) || at(0.5);
      return { s, t, mx, my, lx: l.x, ly: l.y };
    };
    const drawEdges = () => {
      gE.textContent = ''; gL.textContent = '';
      for (const e of edges) {
        const r = e.rels[0], g = geom(e), tone = r.tone;
        const on = selRel && e.rels.some((q) => q.from === selRel.from && q.i === selRel.i);
        const dim = focus && !(focus.has(e.a) && focus.has(e.b)) && !on;
        const path = `M${g.s.x} ${g.s.y} Q${g.mx} ${g.my} ${g.t.x} ${g.t.y}`;
        const line = svgEl('path', { d: path, class: 'e' + (on ? ' on' : '') + (dim ? ' dim' : '') });
        line.style.stroke = `var(--t-${tone})`;
        if (!e.sym) line.setAttribute('marker-end', `url(#ar-${tone})`);
        const hit = svgEl('path', { d: path, class: 'e-hit' });
        hit.addEventListener('click', (ev) => { ev.stopPropagation(); relSelect({ type: 'rel', from: r.from, i: r.i }); });
        const tt = svgEl('title'); tt.textContent = e.rels.map(sentence).join('\n'); hit.append(tt);
        gE.append(line, hit);
        // the label: what the first says, and the other side when the two sheets agree
        const text = e.rels.length === 2 && !e.sym ? `${r.kind} · ${e.rels[1].kind}` : (r.kind || 'linked to');
        const lab = svgEl('g', { class: 'lab' + (on ? ' on' : '') + (dim ? ' dim' : ''), transform: `translate(${g.lx} ${g.ly})`, tabindex: '0', role: 'button' });
        lab.style.setProperty('--c', `var(--t-${tone})`);
        lab.setAttribute('aria-label', e.rels.map(sentence).join('; '));
        const rect = svgEl('rect', { rx: 9, ry: 9, height: 18, y: -9 }); const tx = svgEl('text', { 'text-anchor': 'middle', y: 3.8 }); tx.textContent = text;
        lab.append(rect, tx); gL.append(lab);
        const w = Math.min(220, tx.getComputedTextLength() + 16); rect.setAttribute('width', w); rect.setAttribute('x', -w / 2);
        const pick = (ev) => { ev.stopPropagation(); relSelect({ type: 'rel', from: r.from, i: r.i }); };
        lab.addEventListener('click', pick);
        lab.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); pick(ev); } });
        const t2 = svgEl('title'); t2.textContent = e.rels.map(sentence).join('\n') + (e.rels[0].note ? `\n${e.rels[0].note}` : ''); lab.append(t2);
      }
    };
    const toSvg = (ev) => { const pt = svg.createSVGPoint(); pt.x = ev.clientX; pt.y = ev.clientY; return pt.matrixTransform(svg.getScreenCTM().inverse()); };
    const nodeAt = (x, y, not) => { for (const [id, p] of P) if (id !== not && Math.hypot(p.x - x, p.y - y) < R + 6) return id; return null; };
    for (const c of people) {
      const p = P.get(c.id), sh = c.sheet || {};
      const isSel = sel && sel.type === 'char' && sel.id === c.id;
      const g = svgEl('g', { class: 'n' + (isSel ? ' sel' : '') + (focus && !focus.has(c.id) ? ' dim' : ''), transform: `translate(${p.x} ${p.y})`, tabindex: '0', role: 'button', 'data-id': c.id });
      g.setAttribute('aria-label', `${c.name}: show their relations`);
      const ring = svgEl('circle', { r: 26, class: 'ring' }); ring.style.stroke = colorOf(c); g.append(ring);
      const url = portraitOf(c, 96);
      if (url) g.append(svgEl('image', { href: url, x: -24, y: -24, width: 48, height: 72, preserveAspectRatio: 'xMidYMin slice', 'clip-path': `url(#cp-${c.id})` }));
      else { const t = svgEl('text', { 'text-anchor': 'middle', y: 4.5, class: 'ini' }); t.textContent = c.player ? 'You' : initials(c.name); t.style.fill = colorOf(c); g.append(t); }
      const nm = svgEl('text', { 'text-anchor': 'middle', y: 44, class: 'nm' }); nm.textContent = firstName(c.name); g.append(nm);
      if (sh.role) { const s2 = svgEl('text', { 'text-anchor': 'middle', y: 58, class: 'sub' }); s2.textContent = sh.role; g.append(s2); }
      // the + to drag onto someone else: a new relation between the two
      const hd = svgEl('g', { class: 'hd', transform: 'translate(21 -21)' });
      hd.append(svgEl('circle', { r: 9 }), svgEl('path', { d: 'M-4 0h8M0 -4v8' }));
      const ht = svgEl('title'); ht.textContent = `Drag onto someone: what ${firstName(c.name)} is to them`; hd.append(ht);
      g.append(hd);
      let start = null, moved = false;
      g.addEventListener('pointerdown', (ev) => {
        if (ev.button !== 0) return;
        ev.stopPropagation();
        if (ev.target.closest('.hd')) {           // linking
          hd.setPointerCapture(ev.pointerId);
          const tmp = svgEl('path', { class: 'linking' }); gT.append(tmp);
          let over = null;
          const mv = (e2) => {
            const q = toSvg(e2); over = nodeAt(q.x, q.y, c.id);
            gN.querySelectorAll('.n.target').forEach((x) => x.classList.remove('target'));
            if (over) gN.querySelector(`.n[data-id="${CSS.escape(over)}"]`).classList.add('target');
            const to = over ? P.get(over) : q; tmp.setAttribute('d', `M${p.x} ${p.y} L${to.x} ${to.y}`);
          };
          const up = () => { hd.removeEventListener('pointermove', mv); hd.removeEventListener('pointerup', up); tmp.remove(); gN.querySelectorAll('.n.target').forEach((x) => x.classList.remove('target')); startDraft(c.id, over); };
          hd.addEventListener('pointermove', mv); hd.addEventListener('pointerup', up);
          return;
        }
        start = [ev.clientX, ev.clientY, p.x, p.y]; moved = false; g.setPointerCapture(ev.pointerId);
      });
      g.addEventListener('pointermove', (ev) => {
        if (!start) return;
        const k = W / svg.getBoundingClientRect().width;
        if (Math.abs(ev.clientX - start[0]) + Math.abs(ev.clientY - start[1]) > 3) moved = true;
        if (!moved) return;
        p.x = Math.max(34, Math.min(W - 34, start[2] + (ev.clientX - start[0]) * k)); p.y = Math.max(34, Math.min(H - 64, start[3] + (ev.clientY - start[1]) * k));
        g.setAttribute('transform', `translate(${p.x} ${p.y})`); drawEdges();
      });
      g.addEventListener('pointerup', () => {
        if (!start) return; start = null;
        if (moved) { const s = relPos(); s[c.id] = [p.x / W, p.y / H]; S.rel.pos.set(c.id, s[c.id]); lsSet(`characters:rel:${pid()}`, JSON.stringify(s)); }
        else relSelect({ type: 'char', id: c.id });
      });
      g.addEventListener('dblclick', () => select(c.id, 'sheet'));
      g.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); relSelect({ type: 'char', id: c.id }); } });
      const tt = svgEl('title'); tt.textContent = `${c.name}${sh.role ? ` · ${sh.role}` : ''}\nClick: their relations · double-click: their sheet · drag the +: a new relation`; g.append(tt);
      gN.append(g);
    }
    drawEdges();
    svg.addEventListener('pointerdown', (ev) => { if (ev.target === svg && S.rel.sel) relSelect(null); });
  }

  /* --- the grid: every pair, rows saying what they are to the columns */
  function relGrid(stage, people, shown) {
    const box = el('div', 'rel-grid');
    const t = el('table');
    const sel = S.rel.sel, selRel = relOf(sel), d = S.rel.draft;
    const hlId = sel && sel.type === 'char' ? sel.id : null;
    const head = el('tr');
    const corner = el('th', 'corner'); corner.append(el('span', '', 'Each row is'), el('b', '', '… to each column')); head.append(corner);
    for (const c of people) {
      const th = el('th', 'col' + (hlId === c.id ? ' hl' : '')); const b = el('button'); b.type = 'button';
      b.append(avatar(c, 24), el('span', 'vn', firstName(c.name))); b.title = `${c.name}: show their relations`;
      b.addEventListener('click', () => relSelect({ type: 'char', id: c.id }));
      th.append(b); head.append(th);
    }
    const thead = el('thead'); thead.append(head); t.append(thead);
    const tb = el('tbody');
    for (const row of people) {
      const tr = el('tr');
      const th = el('th', 'row' + (hlId === row.id ? ' hl' : '')); const b = el('button'); b.type = 'button';
      b.append(avatar(row, 24), el('span', '', firstName(row.name))); b.title = `${row.name}: show their relations`;
      b.addEventListener('click', () => relSelect({ type: 'char', id: row.id })); th.append(b); tr.append(th);
      for (const col of people) {
        const td = el('td', (hlId && (hlId === row.id || hlId === col.id) ? 'hl' : ''));
        if (row.id === col.id) { td.className += ' self'; td.setAttribute('aria-hidden', 'true'); tr.append(td); continue; }
        const rs = shown.filter((r) => r.from === row.id && r.to === col.id);
        const cell = el('button', 'cell'); cell.type = 'button';
        if (rs.length) {
          const r = rs[0];
          cell.classList.add('has'); cell.style.setProperty('--c', `var(--t-${r.tone})`);
          cell.append(el('span', 'k', r.kind || 'linked to'));
          if (rs.length > 1) cell.append(el('span', 'more', `+${rs.length - 1}`));
          if (selRel && rs.some((q) => q.i === selRel.i && q.from === selRel.from)) cell.classList.add('on');
          cell.title = rs.map(sentence).join('\n') + (r.note ? `\n${r.note}` : '');
          cell.addEventListener('click', () => relSelect({ type: 'rel', from: r.from, i: r.i }));
        } else {
          cell.classList.add('empty'); cell.append(icon(IC.plus));
          if (sel && sel.type === 'new' && d.from === row.id && d.to === col.id) cell.classList.add('on');
          cell.title = `Say what ${firstName(row.name)} is to ${firstName(col.name)}`; cell.setAttribute('aria-label', cell.title);
          cell.addEventListener('click', () => startDraft(row.id, col.id));
        }
        td.append(cell); tr.append(td);
      }
      tb.append(tr);
    }
    t.append(tb); box.append(t); stage.append(box);
  }

  /* --- the panel */
  function relPanel(p, all) {
    const sel = S.rel.sel;
    if (sel && sel.type === 'char') return panelCharacter(p, byId(sel.id), all);
    if (sel && (sel.type === 'rel' || sel.type === 'new')) return panelRelation(p, sel, all);
    return panelCast(p, all);
  }
  function rpSec(p, title, count) { const s = el('section', 'rp-sec'); const h = el('h3'); h.append(el('span', '', title)); if (count != null) h.append(el('em', '', String(count))); s.append(h); p.append(s); return s; }
  function relRow(r, text, sub, off) {
    const b = el('button', 'rp-row' + (off ? ' off' : '')); b.type = 'button'; b.style.setProperty('--c', `var(--t-${r.tone})`);
    const t = el('span'); t.append(...text);
    if (sub) t.append(el('small', '', sub));
    b.append(el('i'), t);
    b.title = sentence(r) + (off ? ` (not in act ${relAct()})` : '');
    b.addEventListener('click', () => relSelect({ type: 'rel', from: r.from, i: r.i }));
    return b;
  }
  function panelCast(p, all) {
    const a = relAct(), here = all.filter((r) => holdsIn(r, a));
    const who = new Set(here.flatMap((r) => [r.from, r.to]));
    const h = el('div', 'rp-title'); h.append(el('h2', '', 'Relations'), el('p', '', here.length ? `${plural(here.length, 'relation')} between ${plural(who.size, 'character')}${a !== 'all' ? ` in act ${a}` : ''}.` : `None yet${a !== 'all' ? ` in act ${a}` : ''}.`));
    p.append(h);
    // the tones, as a bar: how the cast leans
    if (here.length) {
      const bar = el('div', 'tone-bar'); bar.setAttribute('role', 'img');
      bar.setAttribute('aria-label', TONES.map(([k, l]) => [l, here.filter((r) => r.tone === k).length]).filter((x) => x[1]).map(([l, n]) => `${n} ${l.toLowerCase()}`).join(', '));
      for (const [k, l] of TONES) { const n = here.filter((r) => r.tone === k).length; if (!n) continue; const s = el('span'); s.style.flex = String(n); s.style.background = `var(--t-${k})`; s.title = `${l}: ${n}`; bar.append(s); }
      p.append(bar);
    }
    const lone = oneSided(all);
    if (lone.length) {
      const s = rpSec(p, 'One side only', lone.length);
      s.append(el('p', 'rp-note', 'One sheet says it, the other doesn’t say the other side yet.'));
      for (const r of lone.slice(0, 12)) {
        const back = inverseOf(r.kind);
        const row = el('div', 'fix');
        const txt = el('button', 'link'); txt.type = 'button'; txt.append(el('b', '', nameOf(r.from)), ` ${isW(r.kind)}${r.kind} `, el('b', '', nameOf(r.to)));
        txt.addEventListener('click', () => relSelect({ type: 'rel', from: r.from, i: r.i }));
        row.append(txt, btn(`Add “${back}”`, 'btn small', () => addOtherSide(r), `Write on ${nameOf(r.to)}’s sheet that ${nameOf(r.to)} ${isW(back)}${back} ${nameOf(r.from)}`));
        s.append(row);
      }
    }
    const none = ordered().filter((c) => !all.some((r) => r.from === c.id || r.to === c.id));
    if (none.length) {
      const s = rpSec(p, 'Without relations', none.length);
      const box = el('div', 'av-list');
      for (const c of none) { const b = el('button'); b.type = 'button'; b.append(avatar(c, 26), el('span', '', firstName(c.name))); b.title = `${c.name}: add a relation`; b.addEventListener('click', () => { S.rel.all = true; relSelect({ type: 'char', id: c.id }); }); box.append(b); }
      s.append(box);
    }
    p.append(el('p', 'rp-note rp-how', S.rel.mode === 'map' ? 'Click a character to see their relations, a label to edit one. Drag from a character’s + onto another to add one.' : 'Click a name to see their relations, a square to edit or add one: the row is what that character is to the column.'));
  }
  function panelCharacter(p, c, all) {
    if (!c) return panelCast(p, all);
    const a = relAct();
    const head = el('div', 'rp-who'); head.append(avatar(c, 46));
    const t = el('div'); t.append(el('h2', '', firstName(c.name))); const sub = restName(c.name) || (c.sheet || {}).role || ''; if (sub) t.append(el('small', '', sub));
    head.append(t, btn('', 'btn small icon ghost close', () => relSelect(null), 'Back to the whole cast')); head.lastChild.append(icon(IC.x));
    p.append(head);
    const acts = el('div', 'rp-actions');
    const add = btn('Add a relation', 'btn small primary', () => startDraft(c.id, '')); add.prepend(icon(IC.plus));
    acts.append(add, btn('Open their sheet', 'btn small', () => select(c.id, 'sheet')));
    p.append(acts);
    const out = all.filter((r) => r.from === c.id), inn = all.filter((r) => r.to === c.id);
    const s1 = rpSec(p, `What ${firstName(c.name)} is to the others`, out.length);
    if (!out.length) s1.append(el('p', 'rp-note', 'Nothing on their sheet yet.'));
    for (const r of out) s1.append(relRow(r, [el('b', '', r.kind || 'linked to'), ` ${nameOf(r.to)}`], [r.note, actsText(r)].filter(Boolean).join(' · '), !holdsIn(r, a)));
    const s2 = rpSec(p, `What the others are to ${firstName(c.name)}`, inn.length);
    if (!inn.length) s2.append(el('p', 'rp-note', 'No other sheet names them.'));
    for (const r of inn) s2.append(relRow(r, [`${nameOf(r.from)} ${isW(r.kind || 'linked to')}`, el('b', '', r.kind || 'linked to')], [r.note, actsText(r)].filter(Boolean).join(' · '), !holdsIn(r, a)));
  }
  function panelRelation(p, sel, all) {
    const isNew = sel.type === 'new';
    const r = isNew ? S.rel.draft : relOf(sel);
    if (!r) return panelCast(p, all);
    const A = byId(r.from);
    const set = (fn, redraw) => {
      if (isNew) { fn(S.rel.draft); } else edit(A, (x) => { fn(x.relations[r.i]); });
      if (redraw) render(); else drawSentence();
    };
    const cur = () => (isNew ? S.rel.draft : (sheetOf(A).relations || [])[r.i] || {});
    // the sentence it makes, as it is typed
    const top = el('div', 'rp-sentence');
    const drawSentence = () => {
      const q = cur(), B = byId(q.to), tone = toneOf(q.kind);
      top.textContent = ''; top.style.setProperty('--c', `var(--t-${tone})`);
      const line = el('p'); line.append(el('b', '', nameOf(q.from || r.from)), ` ${isW(q.kind)}`, el('span', 'k', q.kind || '…'), ' ', B ? el('b', '', firstName(B.name)) : el('span', 'muted', 'someone'));
      top.append(avatar(A, 34), line, B ? avatar(B, 34) : el('span'));
    };
    const head = el('div', 'rp-relhead'); head.append(el('h2', '', isNew ? 'New relation' : 'Relation'), btn('', 'btn small icon ghost close', () => relSelect(isNew ? (S.rel.draft.from ? { type: 'char', id: S.rel.draft.from } : null) : { type: 'char', id: r.from }), isNew ? 'Cancel' : `Back to ${nameOf(r.from)}`));
    head.lastChild.append(icon(IC.x));
    p.append(head, top); drawSentence();
    const form = el('div', 'rp-form');
    // who
    const who = el('div', 'grid2');
    const pick = (label, value, onPick, not, disabled) => {
      const f = el('label', 'f'); f.append(el('span', '', label));
      const s = el('select', 'txt'); s.disabled = !!disabled;
      if (!value) { const o = el('option', '', 'Pick someone…'); o.value = ''; s.append(o); }
      for (const c of ordered()) { if (c.id === not) continue; const o = el('option', '', firstName(c.name)); o.value = c.id; s.append(o); }
      s.value = value || ''; s.addEventListener('change', () => onPick(s.value));
      f.append(s); return [f, s];
    };
    const [fa] = pick('Whose sheet', r.from, (v) => { S.rel.draft.from = v; render(); }, r.to, !isNew);
    const [fb, sb] = pick('About', r.to, (v) => set((x) => { x.to = v; }, true), r.from);
    sb.id = 'rp-to';
    who.append(fa, fb); form.append(who);
    // what
    const fk = el('label', 'f'); fk.append(el('span', '', `What ${nameOf(r.from)} is to them`));
    const kind = el('input', 'txt'); kind.id = 'rp-kind'; kind.value = cur().kind || ''; kind.placeholder = 'friend of, works for, owes…'; kind.setAttribute('list', 'dl-kinds'); kind.dataset.f = `rel:${isNew ? 'new' : `${r.from}:${r.i}`}:kind`;
    kind.addEventListener('input', () => { set((x) => { x.kind = kind.value; }); markKinds(); });
    kind.addEventListener('change', () => { if (!isNew) render(); });
    fk.append(kind); form.append(fk);
    const kinds = el('div', 'kinds');
    const kd = el('details', 'kinds-d'); kd.open = isNew; kd.append(el('summary', '', 'The usual kinds'), kinds);
    const markKinds = () => { for (const b of kinds.querySelectorAll('button')) b.setAttribute('aria-pressed', String(norm(b.dataset.k) === norm(kind.value))); };
    for (const [k, l] of TONES) {
      const row = el('div', 'kr'); row.style.setProperty('--c', `var(--t-${k})`); row.append(el('span', 'kl', l));
      for (const [kk, tone] of REL) if (tone === k) { const b = btn(kk, '', () => { kind.value = kk; set((x) => { x.kind = kk; }, !isNew); if (isNew) { markKinds(); drawBoth(); } }); b.dataset.k = kk; row.append(b); }
      kinds.append(row);
    }
    markKinds(); form.append(kd);
    // when
    const fw = el('div', 'f'); fw.append(el('span', '', 'Holds in'));
    const wl = el('div', 'acts-pick');
    const known = knownActs(cur());
    const every = btn('Every act', '', () => set((x) => { x.acts = []; }, true), 'Through the whole story'); every.setAttribute('aria-pressed', String(!known.length)); wl.append(every);
    for (const [aid] of S.D.acts || []) {
      const on = known.includes(aid);
      const b = btn(`Act ${aid}`, '', () => set((x) => { const k = knownActs(x).filter((q) => q !== aid); if (!on) k.push(aid); x.acts = k.sort((m, n) => m.localeCompare(n, undefined, { numeric: true })); }, true), actName(aid));
      b.setAttribute('aria-pressed', String(on)); wl.append(b);
    }
    fw.append(wl);
    fw.append(el('small', '', 'A rival in act 1 can be an ally by act 3: two relations, each in its acts.'));
    form.append(fw);
    // note
    const fn = el('label', 'f'); fn.append(el('span', '', 'Note'));
    const note = el('textarea', 'txt'); note.rows = 3; note.value = cur().note || ''; note.placeholder = 'How it shows, and what it means for the puzzles'; note.dataset.f = `rel:${isNew ? 'new' : `${r.from}:${r.i}`}:note`;
    note.addEventListener('input', () => set((x) => { x.note = note.value; }));
    fn.append(note); form.append(fn);
    p.append(form);
    // the other side
    const both = el('div', 'rp-other');
    const drawBoth = () => {
      both.textContent = '';
      const q = cur(), B = byId(q.to), back = inverseOf(q.kind);
      if (!B) return;
      if (isNew) {
        const has = all.some((x) => x.from === q.to && x.to === q.from && norm(x.kind) === back);
        if (!back || has) return;
        const l = el('label', 'check'); const cb = el('input'); cb.type = 'checkbox'; cb.checked = S.rel.draft.both;
        cb.addEventListener('change', () => { S.rel.draft.both = cb.checked; });
        l.append(cb, document.createTextNode(` Also on ${firstName(B.name)}’s sheet: ${firstName(B.name)} ${isW(back)}${back} ${nameOf(q.from)}`)); both.append(l);
        return;
      }
      const o = otherSide({ ...r, kind: q.kind, to: q.to });
      both.append(el('h3', '', 'The other side'));
      if (o) both.append(relRow(o, [`${nameOf(o.from)} ${isW(o.kind || 'linked to')}`, el('b', '', o.kind || 'linked to'), ` ${nameOf(o.to)}`], o.note));
      else if (back) { const row = el('div', 'fix'); row.append(el('span', '', `${firstName(B.name)}’s sheet doesn’t say it.`), btn(`Add “${back}”`, 'btn small', () => addOtherSide({ ...r, ...q, from: r.from, i: r.i }))); both.append(row); }
      else both.append(el('p', 'rp-note', `${firstName(B.name)}’s sheet says nothing about ${nameOf(r.from)}.`));
    };
    drawBoth(); kind.addEventListener('input', drawBoth);
    p.append(both);
    // the end
    const foot = el('div', 'rp-foot');
    if (isNew) {
      const ok = btn('Add the relation', 'btn primary', () => {
        const q = S.rel.draft, B = byId(q.to), F = byId(q.from);
        if (!F || !B) { sb.focus(); return; }
        if (!q.kind.trim()) { kind.focus(); return; }
        const i = (sheetOf(F).relations || []).length;
        edit(F, (x) => { x.relations.push({ to: q.to, kind: q.kind.trim(), note: q.note, acts: q.acts }); });
        const back = inverseOf(q.kind);
        if (q.both && back && !relList().some((x) => x.from === q.to && x.to === q.from && norm(x.kind) === back)) edit(B, (x) => { x.relations.push({ to: q.from, kind: back, note: '', acts: q.acts }); });
        S.rel.draft = null; S.rel.sel = { type: 'rel', from: q.from, i }; render();
      });
      foot.append(btn('Cancel', 'btn', () => relSelect(S.rel.draft.from ? { type: 'char', id: S.rel.draft.from } : null)), ok);
    } else {
      const rm = btn('Remove', 'btn small danger', () => removeRelation(r), `Take it off ${nameOf(r.from)}’s sheet`);
      foot.append(rm, btn(`Open ${nameOf(r.from)}’s sheet`, 'btn small', () => { select(r.from, 'sheet'); const s = $('#s-relations'); if (s) s.scrollIntoView({ block: 'start' }); }));
    }
    p.append(foot);
  }
  function addOtherSide(r) {
    const B = byId(r.to), back = inverseOf(r.kind); if (!B || !back) return;
    edit(B, (x) => { x.relations.push({ to: r.from, kind: back, note: '', acts: knownActs(r) }); });
    toast(`${nameOf(r.to)} ${isW(back)}${back} ${nameOf(r.from)} now, on ${nameOf(r.to)}’s sheet.`);
    render();
  }
  function removeRelation(r) {
    const A = byId(r.from); if (!A) return;
    const gone = JSON.parse(JSON.stringify((sheetOf(A).relations || [])[r.i]));
    edit(A, (x) => { x.relations.splice(r.i, 1); });
    S.rel.sel = { type: 'char', id: r.from }; render();
    toast(`Removed: ${sentence(r)}.`, '', { label: 'Undo', run: () => { edit(A, (x) => { x.relations.splice(r.i, 0, gone); }); S.rel.sel = { type: 'rel', from: r.from, i: r.i }; render(); } });
  }

  /* ------------------------------------------------------------------ suggestions */
  function fillLists() {
    const roles = new Set([...ROLES, ...chars().map((c) => (c.sheet || {}).role).filter(Boolean)]);
    const dl = $('#dl-roles'); dl.textContent = ''; for (const r of roles) { const o = el('option'); o.value = r; dl.append(o); }
    const dk = $('#dl-kinds'); dk.textContent = ''; for (const [k] of REL) { const o = el('option'); o.value = k; dk.append(o); }
    const dt = $('#dl-tags'); dt.textContent = ''; for (const t of new Set(chars().flatMap((c) => (c.sheet || {}).tags || []))) { const o = el('option'); o.value = t; dt.append(o); }
  }

  /* ------------------------------------------------------------------ wiring */
  $('#btn-new').addEventListener('click', openNew);
  $('#btn-undo').addEventListener('click', () => travel(true));
  $('#btn-redo').addEventListener('click', () => travel(false));
  for (const b of $$('#views-seg button')) b.addEventListener('click', () => { S.view = b.dataset.view; render(); });
  if (K && K.decorate) { K.decorate(document); if (K.onChange) K.onChange(() => K.decorate(document)); }
  const typing = (t) => !!(t && t.closest && t.closest('input, textarea, select, [contenteditable="true"]'));
  const KEYS = {
    'characters.new': () => openNew(),
    'characters.sheet': () => { S.view = 'sheet'; render(); },
    'characters.relations': () => { S.view = 'relations'; render(); },
    'characters.next': () => step(1),
    'characters.prev': () => step(-1),
    'characters.undo': () => travel(true),
    'characters.redo': () => travel(false),
  };
  document.addEventListener('keydown', (e) => {
    if (!$('#modal').hidden) { if (e.key === 'Escape') { $('#modal').hidden = true; } return; }
    if (S.view === 'relations' && S.D && !typing(e.target)) {
      if (e.key === 'Escape' && S.rel.sel) { e.preventDefault(); relSelect(null); return; }
      if ((e.key === 'Delete' || e.key === 'Backspace') && S.rel.sel && S.rel.sel.type === 'rel') { const r = relOf(S.rel.sel); if (r) { e.preventDefault(); removeRelation(r); return; } }
    }
    if (!K || !K.find) return;
    const id = K.find(e, 'characters'); if (!id || !KEYS[id]) return;
    // in a text field, Ctrl+Z is the field's own; other keys with Ctrl run anyway
    if (typing(e.target) && (/\.(undo|redo)$/.test(id) || !(K.hasMod && K.hasMod(K.chord(e))))) return;
    e.preventDefault(); KEYS[id]();
  });
  window.addEventListener('resize', () => { if (S.view === 'relations') { clearTimeout(S.rz); S.rz = setTimeout(render, 120); } });

  // the project and the other modules
  if (CS.on) {
    CS.on('world.changed', () => reloadSoon());
    CS.on('puzzles.changed', () => reloadSoon());
    CS.on('characters.changed', (ev) => { if (ev && (ev.source !== 'characters' || (ev.data && ev.data.reason))) reloadSoon(); });
    CS.on('project.opened', () => { S.sel = lsGet(`characters:sel:${pid()}`) || null; S.dirty.clear(); S.hist = []; S.fwd = []; histButtons(); reloadSoon(0); });
    CS.on('project.closed', () => { S.D = null; S.sel = null; render(); });
    CS.on('act', (ev) => { S.act = ev && ev.act ? String(ev.act) : 'all'; render(); });
    CS.on('state', () => render());
    CS.on('activate', () => { if (S.sel && CS.selected) CS.selected({ character: S.sel }); reloadSoon(0); });
  }
  if (CS.register) {
    CS.register({
      flush,
      navigate: async (t) => {
        if (!S.D) await load();
        if (!t) return;
        if (t.character) {
          if (!byId(t.character)) await load();
          if (!byId(t.character)) { toast(`Nobody called ${t.character} in the cast.`); return; }
          select(t.character, t.view || (S.view === 'relations' ? null : 'sheet'));   // on the relations, they are picked there
          if (t.section) { const s = $(`#s-${t.section}`); if (s) s.scrollIntoView({ block: 'start' }); }
        } else if (t.new) { openNew(); }
        else if (t.view) { S.view = t.view === 'relations' ? 'relations' : 'sheet'; render(); }
      },
    });
  }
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
  statusHints($('#v-relations'), (t) => (t.closest('.hd') ? 'handle' : t.closest('.n[data-id]') ? 'person' : t.closest('.e-hit') ? 'relation' : 'space'), {
    person: [{ mouse: 'left', text: 'Pick · drag: move them · double-click: their sheet' }, { mouse: 'right', text: 'Menu', menu: true }, { action: 'characters.sheet', text: 'Sheet' }],
    handle: [{ mouse: 'left', text: 'Drag onto someone: what they are to them' }],
    relation: [{ mouse: 'left', text: 'Pick the relation' }, { keys: 'Delete', text: 'Take it out' }],
    space: [{ action: 'characters.new', text: 'New character' }, { action: 'characters.sheet', text: 'Sheet' }],
  });
  statusHints($('#v-sheet'), () => 'sheet', {
    sheet: [{ action: 'characters.next', text: 'Next character' }, { action: 'characters.prev', text: 'Previous' }, { action: 'characters.new', text: 'New character' }, { action: 'characters.relations', text: 'Relations' }],
  });
  window.addEventListener('pagehide', () => { flush(); });
  render();
  load();
})();
