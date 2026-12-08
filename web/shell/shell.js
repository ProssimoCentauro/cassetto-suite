/* The Cassetto shell: the open project, the module tabs, the save status, and the link every module
 * page gets (window.Cassetto.connect, used by /shared/cassetto-bridge.js). */
(function () {
  'use strict';

  /* ---------------------------------------------------------------- helpers */
  const $ = (s) => document.querySelector(s);
  function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function btn(label, cls, onClick, title) { const b = el('button', cls || 'btn', label); b.type = 'button'; if (onClick) b.addEventListener('click', onClick); if (title) b.title = title; return b; }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const home = (p) => (p || '').replace(/^\/home\/[^/]+/, '~').replace(/^\/Users\/[^/]+/, '~');
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } }

  async function api(method, path, body) {
    const opt = { method, headers: { 'X-Cassetto': '1' } };
    if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers['Content-Type'] = 'application/json'; }
    const r = await fetch(path, opt);
    let data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok) { const e = new Error((data && data.error) || `HTTP ${r.status}`); e.status = r.status; e.code = data && data.code; throw e; }
    return data;
  }

  const ICONS = {
    plastico: 'M2 5.5 8 2.5l6 3v5l-6 3-6-3z M2 5.5l6 3 6-3M8 8.5v5',
    puzzles: 'M2.5 3h4v3h-4z M9.5 3h4v3h-4z M6 11h4v3H6z M4.5 6v2.5h7V6 M8 8.5V11',
    characters: 'M6 7a2.3 2.3 0 1 0 0-4.6A2.3 2.3 0 0 0 6 7zM1.8 13.5c.4-2.7 2-4.1 4.2-4.1s3.8 1.4 4.2 4.1 M10.6 6.8a2 2 0 1 0-.4-3.9 M11.6 9.6c1.4.4 2.3 1.6 2.6 3.6',
    assets: 'M2 3.5h5v5H2z M9 3.5h5v5H9z M2 10.5h5v2.5H2z M9 10.5h5v2.5H9z M3.5 7l1.5-1.5L6 6.5',
    production: 'M2 2.5h3.2v11H2z M6.4 2.5h3.2v7H6.4z M10.8 2.5H14v9h-3.2z',
    story: 'M2.5 3.5h7v4.5h-4l-3 2.5zM8.5 10h2.5l2.5 2V6.5h-1.5',
  };
  function icon(d) { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 16 16'); s.innerHTML = `<path d="${d}" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round"/>`; return s; }
  const K = window.CassettoKeys;
  const FOLDER = 'M1.5 4.5a1 1 0 0 1 1-1h3.2l1.5 1.5h6.3a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z';
  const FILE = 'M4 1.5h5l3 3v10H4z M9 1.5v3h3';

  /* ---------------------------------------------------------------- state */
  const S = {
    state: null, active: null, seq: 0,
    frames: new Map(),        // module id -> iframe
    hints: new Map(),         // module id -> what the mouse and the keys do on what is under its pointer (the status bar)
    sels: new Map(),          // module id -> what is picked there, in words (the status bar)
    treeHint: null,           // the same, while the pointer is on the project tree
    links: new Map(),         // module id -> {subs, hooks}
    signals: new Map(),       // "<module>.<type>" -> the last {source, data} a page signalled (cassetto.signal)
    statuses: new Map(),      // module id -> {state, text}
    pendingNav: new Map(),    // module id -> target waiting for the page to register
    down: false, godot: null, refsTimer: 0,
    tree: null, treeSel: null, treeTimer: 0, collapsed: new Set(), treeOn: lsGet('cassetto:tree') !== 'off',
    q: '',                    // what the tree's Find field holds: only the rows matching it (and the way down to them) show
    area: '',                 // the area picked out in Plastico from the tree ('' none)
    castBy: lsGet('cassetto:castby') || 'none',   // how the tree groups the characters
    act: 'all',               // the act on screen in every module (see setAct)
    agentUi: (() => { try { return JSON.parse(lsGet('cassetto:agent-ui') || '{}') || {}; } catch (e) { return {}; } })(),
                              // the agent panel's look, shared by every module's panel: {open, split, width, draft}
    states: {},               // the state on screen of each group of states, {group id: state id}, in every module (see setState)
  };
  const modules = () => (S.state ? S.state.modules : []);
  const project = () => (S.state ? S.state.project : null);
  const titleOf = (id) => (modules().find((m) => m.id === id) || {}).title || id;

  let toastTimer = 0;
  function toast(msg, kind, action) {
    const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (kind === 'bad' ? ' bad' : '');
    if (action) t.append(btn(action.label, '', () => { t.hidden = true; action.run(); }));
    t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, kind === 'bad' ? 9000 : 4200);
  }

  /* ---------------------------------------------------------------- the link each module page gets */
  function emitTo(id, type, ev) {
    const l = S.links.get(id); if (!l) return;
    for (const key of [type, '*']) for (const fn of l.subs.get(key) || []) { try { fn(ev); } catch (e) { console.error(e); } }
  }
  function deliverNav(id) {
    const l = S.links.get(id), t = S.pendingNav.get(id);
    if (!l || !t || !l.hooks.navigate) return;
    S.pendingNav.delete(id);
    try { l.hooks.navigate(t); } catch (e) { console.error(e); }
  }
  window.Cassetto = {
    isShell: true,
    connect(id, win) {
      const link = { subs: new Map(), hooks: {} };
      S.links.set(id, link);
      win.addEventListener('keydown', (e) => { if (shortcut(e)) { e.preventDefault(); e.stopPropagation(); } }, true);
      return {
        embedded: true, module: id,
        project, api,
        call: (name, ...args) => api('POST', `/api/core/call/${name}`, { args, caller: id }).then((r) => r.result),
        on(type, fn) {
          if (!link.subs.has(type)) link.subs.set(type, new Set()); link.subs.get(type).add(fn);
          // a page that opens after another page's signal still hears the last one (the pages load when first shown)
          const last = S.signals.get(type); if (last && last.source !== id) setTimeout(() => { try { fn(last); } catch (e) { console.error(e); } }, 0);
          return () => link.subs.get(type).delete(fn);
        },
        register(h) { link.hooks = h || {}; deliverNav(id); },
        navigate: (mod, target) => show(mod, target),
        status(state, text) { S.statuses.set(id, { state, text: text || '' }); renderStatus(); },
        selected(t) { if (id === S.active || !t) treeSelect(t, true); },
        // the status bar: [{mouse: 'left'|'right'|'middle'|'wheel', action: a keys.js id, keys: 'Shift', text}] or null,
        // and what is picked, in a few words ("Harbour", "3 files")
        hint(items) { S.hints.set(id, Array.isArray(items) && items.length ? items : null); if (id === S.active) renderHints(); },
        selection(text) { S.sels.set(id, String(text || '')); if (id === S.active) renderSel(); },
        act: () => S.act,
        setAct: (a, follow) => setAct(a, id, follow),
        state: (g) => S.states[g] || '',
        setState: (g, st) => setState(g, st, id),
        error: (msg) => toast(msg, 'bad'),
        settings: (pane) => openSettings(pane || 'keys'),
        // something that isn't a saved change, for the other pages: "<module>.<type>" ({source, data})
        signal: (type, data) => {
          const ev = { source: id, data: data ?? null };
          if (data == null) S.signals.delete(`${id}.${type}`); else S.signals.set(`${id}.${type}`, ev);
          for (const other of S.links.keys()) if (other !== id) emitTo(other, `${id}.${type}`, ev);
        },
      };
    },
    flushAll,
  };
  // The agent panel (/shared/agent-panel.js) lives in the shell's dock, beside every module: its link is this one.
  // It follows the module on screen ("module" event), the act, the states and the project's events.
  const shellSubs = new Map();
  function emitShell(type, ev) { for (const key of [type, '*']) for (const fn of shellSubs.get(key) || []) { try { fn(ev); } catch (e) { console.error(e); } } }
  window.cassetto = {
    embedded: true,
    get module() { return S.active || ''; },
    project, api,
    on(type, fn) { if (!shellSubs.has(type)) shellSubs.set(type, new Set()); shellSubs.get(type).add(fn); return () => shellSubs.get(type).delete(fn); },
    navigate: (mod, target) => show(mod, target),
    act: () => S.act,
    // what goes with a message to the agent, in the words its panel shows (the server's: "Plastico · Act 1 · Sunset")
    screenLabel: () => S.screenLabel || '',
    // the system's own Open dialog for files to attach (in the app window; none in a plain browser)
    hasFilePicker: () => !!(window.pywebview && window.pywebview.api && window.pywebview.api.pick_files),
    pickFiles: async () => { const p = window.pywebview && window.pywebview.api; return p && p.pick_files ? p.pick_files('') : null; },
    error: (msg) => toast(msg, 'bad'),
    // what the panel keeps (open or hidden, its width, what is being written)
    // the agent panel says what its agent is doing; the status bar shows it while it is worth knowing
    agentState(state, text) {
      const a = $('#sb-agent'); if (!a) return;
      const show = ['busy', 'starting', 'auth', 'error'].includes(state);
      a.hidden = !show; a.dataset.s = state || '';
      a.textContent = show ? `Agent: ${text || state}` : '';
    },
    agentUi: {
      get: () => ({ ...S.agentUi }),
      set(patch) {
        Object.assign(S.agentUi, patch || {});
        const { draft, ...keep } = S.agentUi; lsSet('cassetto:agent-ui', JSON.stringify(keep));
        renderAgent();
      },
    },
  };
  const agentOpen = () => S.agentUi.open === true;      // hidden until asked for: the work gets the room
  function renderAgent() {
    const on = !!project();
    $('#btn-agent').hidden = !on;
    $('#btn-agent').setAttribute('aria-pressed', String(on && agentOpen()));
    $('#agent-dock').hidden = !on || !agentOpen();
  }
  function toggleAgent(open) {
    if (!project()) return false;
    window.cassetto.agentUi.set({ open: open == null ? !agentOpen() : open });
    emitShell('agent.ui', { ...S.agentUi });
    return true;
  }
  $('#btn-agent').addEventListener('click', () => toggleAgent());
  // The act on screen, one for the whole suite: Plastico's act and the act of the chart open in Puzzle
  // Charts ("all": every act). A module that changes it tells the others ("act" event). `follow` is for a
  // chart being opened: it moves the act along, but doesn't narrow "every act" down to one.
  function setAct(a, from, follow) {
    a = a == null || a === '' || a === 'all' ? 'all' : String(a);
    if (a === S.act || (follow && S.act === 'all')) return;
    S.act = a;
    if (project()) lsSet(`cassetto:act:${project().id}`, a);
    for (const id of S.links.keys()) if (id !== from) emitTo(id, 'act', { act: a });
    emitShell('act', { act: a });
    renderTree(); reportScreen();
  }
  // The state on screen of a group of states (Weather: rain; Story: after the fallout), one for the whole suite
  // like the act, and the same in every act the group holds for: Plastico shows its people, ways and charts
  // then, the tree follows.
  function setState(group, st, from) {
    group = String(group || ''); st = String(st || '');
    if (!group || S.states[group] === st) return;
    if (st) S.states[group] = st; else delete S.states[group];
    if (project()) lsSet(`cassetto:states:${project().id}`, JSON.stringify(S.states));
    for (const id of S.links.keys()) if (id !== from) emitTo(id, 'state', { group, state: st });
    emitShell('state', { group, state: st });
    renderTree(); reportScreen();
  }
  const treeGroups = () => (S.tree && S.tree.cat && S.tree.cat.groups) || [];
  /** The state of a group on screen: the one picked, else the group's first. */
  function stateOn(group) {
    const g = treeGroups().find((x) => x.id === group); if (!g || !g.states.length) return '';
    return g.states.some((s) => s[0] === S.states[group]) ? S.states[group] : g.states[0][0];
  }
  async function flushAll() {
    const jobs = [];
    for (const [, l] of S.links) if (l.hooks.flush) { try { jobs.push(Promise.resolve(l.hooks.flush())); } catch (e) { /* page gone */ } }
    jobs.push(K.flush());
    await Promise.race([Promise.allSettled(jobs), sleep(4000)]);
    return true;
  }

  /* ---------------------------------------------------------------- modules on screen */
  function frameFor(id) {
    let f = S.frames.get(id);
    if (!f) {
      f = el('iframe'); f.title = titleOf(id); f.src = `/m/${id}/`; f.hidden = true;
      f.addEventListener('load', () => setTimeout(() => deliverNav(id), 0));
      $('#frames').append(f); S.frames.set(id, f);
    }
    return f;
  }
  function show(id, target) {
    if (!project() || !modules().some((m) => m.id === id)) return;
    const prev = S.active;
    S.active = id; lsSet('cassetto:module', id);
    const f = frameFor(id);
    for (const [mid, fr] of S.frames) fr.hidden = mid !== id;
    renderTabs();
    if (prev && prev !== id) emitTo(prev, 'deactivate', {});
    emitTo(id, 'activate', {});
    if (prev !== id) emitShell('module', { module: id });
    renderHints(); renderSel();
    if (target) { S.pendingNav.set(id, target); deliverNav(id); }
    try { f.contentWindow && f.contentWindow.focus(); } catch (e) { /* not ready */ }
    reportScreen();
  }
  // What is on screen (the module, the act, the states, what is picked), for the agent: it goes with each message
  // and the agent's cassetto_on_screen tool reads it.
  let screenTimer = 0;
  function reportScreen() {
    clearTimeout(screenTimer);
    screenTimer = setTimeout(() => {
      if (!project()) return;
      const sel = {}, t = S.treeSel || {}, cat = (S.tree && S.tree.cat) || {};
      if (t.scene) { sel.scene = t.scene; const sc = (cat.hierarchy || []).find((x) => x.id === t.scene); if (sc) sel.scene_name = sc.name; }
      if (t.chart) { sel.chart = t.chart; const c = S.tree && S.tree.charts && S.tree.charts.get(t.chart); if (c) sel.chart_name = c.name; }
      if (t.conversation) { sel.conversation = t.conversation; const c = ((S.tree && S.tree.convs) || []).find((x) => x.id === t.conversation); if (c) sel.conversation_name = c.name; }
      if (t.character) { sel.character = t.character; const p = ((S.tree && S.tree.cast) || []).find((x) => x.id === t.character); if (p) sel.character_name = p.name; }
      api('POST', '/api/core/screen', { module: S.active || '', act: S.act, states: S.states, selected: sel })
        .then((r) => { if (r && typeof r.label === 'string' && r.label !== S.screenLabel) { S.screenLabel = r.label; emitShell('screen', { label: r.label }); } })
        .catch(() => {});
    }, 300);
  }
  function resetFrames() {
    for (const f of S.frames.values()) f.remove();
    S.frames.clear(); S.links.clear(); S.statuses.clear(); S.active = null;
  }
  // The keys that work everywhere (scope "suite"), read before the module page under them gets the key.
  const typingIn = (t) => !!(t && t.closest && t.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"]'));
  const modalOpen = () => !$('#modal').hidden;
  function cycleModule(step) {
    const ms = modules(); if (!project() || !ms.length) return false;
    const i = ms.findIndex((m) => m.id === S.active);
    show(ms[(i + step + ms.length) % ms.length].id); return true;
  }
  const SUITE = {
    'suite.settings': () => { if (S.settings) closeModal(); else openSettings(); },
    'suite.agent': () => { if (!project()) return false; emitShell('agent.focus', {}); return true; },
    'suite.agentPanel': () => toggleAgent(),
    'suite.shortcuts': () => openSettings('keys'),
    'suite.tree': () => toggleTree(),
    'suite.find': () => (project() ? focusFind() : false),
    // the next of the four usual themes (a retro theme goes on to System; Settings › Retro themes picks those)
    'suite.theme': () => { const t = window.CassettoTheme.base; setTheme(t[(t.indexOf(window.CassettoTheme.get()) + 1) % t.length]); toast(`Theme: ${THEMES[window.CassettoTheme.get()][0]}.`); },
    'suite.next': () => cycleModule(1),
    'suite.prev': () => cycleModule(-1),
    'suite.new': () => openNew(),
    'suite.open': () => openPicker(),
    'suite.rename': () => (project() ? openRename() : false),
    'suite.export': () => (project() ? openExport() : false),
    'suite.info': () => (project() ? openInfo() : false),
  };
  // these open a dialog of their own: not over another one, which would lose what was typed there
  const DIALOGS = new Set(['suite.new', 'suite.open', 'suite.rename', 'suite.export', 'suite.info']);
  function shortcut(e) {
    if (S.recording || e.defaultPrevented) return false;
    const id = K.find(e, 'suite'); if (!id) return false;
    if (!K.hasMod(K.chord(e)) && typingIn(e.target)) return false;
    if (id.startsWith('suite.go.')) {
      const mid = id.slice(9);
      if (!project() || !modules().some((m) => m.id === mid)) return false;
      if (S.settings) closeModal();
      show(mid); return true;
    }
    const run = SUITE[id]; if (!run) return false;
    if (DIALOGS.has(id) && modalOpen()) return true;
    closeMenus();
    return run() !== false;
  }
  document.addEventListener('keydown', (e) => { if (shortcut(e)) e.preventDefault(); if (e.key === 'Escape') { closeMenus(); } });
  K.onChange(() => { renderTabs(); if (S.settings) S.settings.render(); });
  K.onSaveError((e) => toast(e.message, 'bad'));

  /* ---------------------------------------------------------------- rendering */
  function renderTabs() {
    const t = $('#tabs'); t.textContent = '';
    modules().forEach((m, i) => {
      const b = el('button', 'tab'); b.type = 'button'; b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', String(S.active === m.id)); b.disabled = !project();
      b.append(icon(ICONS[m.id] || ICONS.plastico), document.createTextNode(m.title));
      if ((S.statuses.get(m.id) || {}).state === 'err') b.append(el('span', 'bad'));
      const k = K.label(`suite.go.${m.id}`);
      if (k && lsGet('cassetto:tabkeys') === 'on') b.append(el('kbd', '', k));
      b.title = k ? `${m.title} (${k})` : m.title;
      b.addEventListener('click', () => show(m.id));
      t.append(b);
    });
  }
  function renderStatus() {
    const st = $('#status'), tx = $('#status-text');
    st.hidden = !project() && !S.down;
    if (S.down) { st.dataset.s = 'err'; tx.textContent = 'Not connected'; st.title = 'Cassetto’s server isn’t answering. It will keep trying.'; renderTabs(); return; }
    const all = [...S.statuses.entries()];
    const bad = all.filter(([, s]) => s.state === 'err'), busy = all.filter(([, s]) => s.state === 'busy' || s.state === 'dirty');
    if (bad.length) { st.dataset.s = 'err'; tx.textContent = `Not saved: ${bad.map(([id]) => titleOf(id)).join(', ')}`; }
    else if (busy.length) { st.dataset.s = 'busy'; tx.textContent = 'Saving'; }
    else { st.dataset.s = 'ok'; tx.textContent = project() ? 'Saved' : 'Ready'; }
    st.title = all.length ? all.map(([id, s]) => `${titleOf(id)}: ${s.text || s.state}`).join('\n') : 'Every change is saved as you make it';
    renderTabs();
  }
  // The status bar's hints: the mouse's buttons drawn as in Blender's, an action's keys as they are now (keys.js);
  // an action without keys says nothing. The project tree's own while the pointer is on it.
  const MOUSE_BODY = '<rect x="1" y="1" width="9" height="12" rx="4.5" fill="none" stroke="currentColor" stroke-width="1.1"/><path d="M5.5 1v5M1.2 6h8.6" fill="none" stroke="currentColor" stroke-width="1.1"/>';
  const MOUSE_PART = { left: '<path d="M5.5 1.4A4.1 4.1 0 0 0 1.4 5.5V6h4.1z" fill="currentColor"/>', right: '<path d="M5.5 1.4A4.1 4.1 0 0 1 9.6 5.5V6H5.5z" fill="currentColor"/>',
    middle: '<rect x="4.5" y="2.4" width="2" height="3" rx="1" fill="currentColor"/>', wheel: '<rect x="4.5" y="2.4" width="2" height="3" rx="1" fill="currentColor"/><path d="M5.5 7.5v3" stroke="currentColor" stroke-width="1.1" stroke-dasharray="1 1"/>' };
  const MOUSE_NAME = { left: 'Left button', right: 'Right button', middle: 'Middle button', wheel: 'Wheel' };
  function hintEl(h) {
    const keys = h.action ? K.label(h.action) : h.keys || '';
    if (h.action && !keys) return null;
    const s = el('span', 'sb-h');
    if (h.mouse && MOUSE_PART[h.mouse]) {
      const i = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); i.setAttribute('viewBox', '0 0 11 14');
      i.setAttribute('role', 'img'); i.setAttribute('aria-label', MOUSE_NAME[h.mouse]); i.innerHTML = MOUSE_BODY + MOUSE_PART[h.mouse]; s.append(i);
    }
    if (keys) s.append(el('kbd', '', keys));
    s.append(document.createTextNode(h.text || ''));
    return s;
  }
  function renderHints() {
    const box = $('#sb-hints'); if (!box) return;
    const items = S.treeHint || (project() && S.hints.get(S.active)) || [];
    const key = JSON.stringify(items) + K.label('suite.find');
    if (box._key === key) return;
    box._key = key; box.textContent = '';
    for (const h of items) { const e = hintEl(h); if (e) box.append(e); }
  }
  function renderSel() { const s = $('#sb-sel'); if (s) s.textContent = project() ? S.sels.get(S.active) || '' : ''; }
  function treeHints(row) {
    const items = [], kids = row.hasAttribute('aria-expanded');
    if (row.closest('#files-body')) items.push({ mouse: 'left', text: kids ? 'Fold, unfold' : 'Pick · double-click: open' });
    else if (row._pick) items.push({ mouse: 'left', text: 'Open' });
    if (row.draggable) items.push({ mouse: 'left', text: 'Drag: move it' });
    if (window.CassettoMenu) items.push({ mouse: 'right', text: 'Menu' });
    items.push({ keys: '↑ ↓', text: 'Up and down the tree' });
    if (kids) items.push({ keys: '← →', text: 'Fold, unfold' });
    items.push({ action: 'suite.find', text: 'Find' });
    return items;
  }
  K.onChange(() => { const b = $('#sb-hints'); if (b) b._key = ''; renderHints(); });
  $('#tree').addEventListener('pointerover', (e) => {
    const row = e.target.closest && e.target.closest('.tn');
    S.treeHint = row ? treeHints(row) : null; renderHints();
  });
  $('#tree').addEventListener('pointerleave', () => { S.treeHint = null; renderHints(); });
  // a development build (0.2.0.dev1) is a test version: it says so in the bar, the title and Settings
  function appVersion() { return (S.state && S.state.app && S.state.app.version) || ''; }
  function isTest() { return /\.dev\d*$/.test(appVersion()); }
  function versionLabel() { const v = appVersion(); const m = /^(\d+\.\d+)(?:\.\d+)?\.dev\d*$/.exec(v); return m ? `${m[1]} test` : v; }
  // the contribution's version being tried (cassetto.contrib.relaunch): what it is, and the way back
  function renderTryBar() {
    const t = S.state && S.state.app && S.state.app.trying, bar = $('#trybar');
    const key = JSON.stringify(t || null);
    if (bar._key === key) return;
    bar._key = key; bar.hidden = !t; bar.replaceChildren();
    if (!t) return;
    const txt = el('span', 'trybar-txt');
    txt.append(document.createTextNode('You’re trying the contribution on '), el('code', '', t.branch || ''),
      document.createTextNode(t.dirty ? ', with changes not committed yet' : ''));
    const back = el('button', '', 'Back to the normal version'); back.type = 'button';
    back.title = 'Closes this version and starts Cassetto’s normal version again, on this project';
    back.addEventListener('click', async () => {
      back.disabled = true;
      try { await api('POST', '/api/agent/contrib/back', {}); back.textContent = 'Going back…'; }
      catch (e) { back.disabled = false; toast(e.message); }
    });
    bar.append(txt, back);
  }
  function renderHead() {
    const p = project();
    $('#proj-name').textContent = p ? p.name : 'No project';
    const test = isTest();
    $('#brand-test').hidden = !test;
    renderTryBar();
    document.title = (p ? `${p.name} · Cassetto` : 'Cassetto') + (test ? ' (test)' : '');
    const puz = modules().find((m) => m.id === 'puzzles');
    const missing = p && puz && puz.summary ? puz.summary.missing || 0 : 0;
    const lb = $('#btn-links'); lb.hidden = !missing; lb.className = 'chip warn';
    lb.textContent = ''; lb.append(el('span', 'd'), el('span', 'chip-t', `${missing} broken link${missing === 1 ? '' : 's'}`));
    lb.title = 'Puzzle steps placed in scenes or with characters the world doesn’t have';
    const g = $('#btn-godot'), gs = S.godot;
    g.hidden = !p || !gs || !gs.linked;
    if (gs && gs.linked) {
      g.className = 'chip' + (gs.found ? '' : ' bad'); g.textContent = '';
      g.append(el('span', 'd'), el('span', 'chip-t', gs.found ? `Game: ${gs.name}` : 'Linked game missing'));
      g.setAttribute('aria-label', gs.found ? `Game: ${gs.name}` : 'Linked game missing');
      g.title = gs.found ? `Linked to ${home(gs.path)}, read by ${(gs.connector || {}).name || 'its connector'}${gs.editor_open ? ' (open in its editor now)' : ''}` : gs.problem || '';
    }
    renderTabs(); renderStatus(); renderAgent();
  }
  async function renderWelcome() {
    const w = $('#welcome'); w.hidden = !!project(); $('#frames').hidden = !project();
    if (project()) return;
    const err = $('#welcome-error'); err.hidden = !(S.state && S.state.error); err.textContent = (S.state && S.state.error) || '';
    const ul = $('#recent'); ul.textContent = '';
    let rec = [];
    try { rec = (await api('GET', '/api/core/recent')).recent; } catch (e) { /* offline */ }
    if (!rec.length) ul.append(el('li', 'none', 'Nothing yet. Make a project, or open one you already have.'));
    for (const r of rec) {
      const li = el('li', r.exists ? '' : 'gone');
      const b = btn('', 'open', () => r.exists ? openProject(r.path) : toast(`${home(r.path)} isn’t there any more.`, 'bad'));
      b.append(el('b', '', r.name), el('small', '', home(r.path)));
      const x = btn('×', 'x', async () => { await api('DELETE', '/api/core/recent', { path: r.path }); renderWelcome(); }, 'Take it off the list (the project stays where it is)');
      li.append(b, x); ul.append(li);
    }
  }

  /* ---------------------------------------------------------------- the project */
  // one at a time: the project can change from this page and from the core's events at once
  let loading = Promise.resolve();
  function loadState() { loading = loading.then(readState, readState); return loading; }
  async function readState() {
    const before = project() && project().path;
    S.state = await api('GET', '/api/core/state');
    S.seq = Math.max(S.seq, S.state.seq);
    K.define(modules().map((m) => ({ id: `suite.go.${m.id}`, scope: 'suite', group: 'Modules', label: `Go to ${m.title}`, defaults: [] })));
    const now = project() && project().path;
    if (before !== now) {
      resetFrames();
      S.godot = null;
      S.act = (now && lsGet(`cassetto:act:${project().id}`)) || 'all';   // before the pages load: they read it
      try { S.states = (now && JSON.parse(lsGet(`cassetto:states:${project().id}`) || '{}')) || {}; } catch (e) { S.states = {}; }
      if (now) {
        const want = new URLSearchParams(location.hash.slice(1));
        const first = want.get('module') || lsGet('cassetto:module');
        let target = null; try { target = want.get('target') ? JSON.parse(want.get('target')) : null; } catch (e) { target = null; }
        if (location.hash) history.replaceState(null, '', location.pathname);
        show(modules().some((m) => m.id === first) ? first : modules()[0].id, target);
        loadGodot();
        try { S.collapsed = new Set(JSON.parse(lsGet(`cassetto:tree:${project().id}`) || '[]')); } catch (e) { S.collapsed = new Set(); }
        S.treeSel = null; S.area = ''; loadTree(true);
        resetFiles();
      } else { S.tree = null; renderTree(); }
    }
    renderHead(); renderWelcome();
  }
  async function loadGodot() { try { S.godot = await api('GET', '/api/core/game'); } catch (e) { S.godot = null; } renderHead(); if (project()) filesFollowGame(); }
  function refreshSoon() {
    clearTimeout(S.refsTimer);
    S.refsTimer = setTimeout(async () => { try { const st = await api('GET', '/api/core/state'); if (S.state && st.project && project() && st.project.path === project().path) { S.state = st; renderHead(); } } catch (e) { /* offline */ } }, 400);
  }
  async function withLoading(fn) {
    $('#loading').hidden = false;
    try { return await fn(); } finally { $('#loading').hidden = true; }
  }
  // Runs fn while the project changes under this page; no tree load starts until the new state is read.
  async function switching(fn) {
    S.switching = (S.switching || 0) + 1; clearTimeout(S.treeTimer);
    try { return await fn(); } finally { S.switching -= 1; }
  }
  async function openProject(path) {
    closeMenus();
    if (project() && project().path === path) return;
    await flushAll();
    await switching(async () => {
      try { await withLoading(() => api('POST', '/api/core/project/open', { path })); await loadState(); toast(`Opened ${project().name}.`); }
      catch (e) { toast(e.message, 'bad'); await loadState(); }
    });
  }
  async function closeProject() {
    closeMenus(); await flushAll();
    await switching(async () => {
      try { await api('POST', '/api/core/project/close'); } catch (e) { toast(e.message, 'bad'); }
      await loadState();
    });
  }

  /* ---------------------------------------------------------------- events from the core */
  async function poll() {
    for (;;) {
      try {
        const r = await api('GET', `/api/core/events?after=${S.seq}&wait=20`);
        if (S.down) { S.down = false; renderStatus(); await loadState(); }
        if (r.reset) await loadState();
        S.seq = r.seq;
        for (const ev of r.events) handle(ev);
      } catch (e) {
        if (!S.down) { S.down = true; renderStatus(); }
        await sleep(2500);
      }
    }
  }
  // The agent asked to see Cassetto (cassetto_screenshot, allowed by the eye button above the agent panel) and the
  // window can't take its own picture (a browser, or a webview without Qt): the shell draws itself, then each module
  // page on screen over its frame (vendored modern-screenshot: the pages as SVG, a WebGL canvas from its pixels).
  async function captureWindow(id) {
    const say = (body) => api('POST', '/api/core/capture', { id, ...body }).catch(() => {});
    try {
      const { domToCanvas } = await import('/shared/vendor/modern-screenshot/modern-screenshot.mjs');
      const W = innerWidth, H = innerHeight, k = Math.min(1, 1600 / W);
      const out = document.createElement('canvas'); out.width = Math.round(W * k); out.height = Math.round(H * k);
      const g = out.getContext('2d'); g.scale(k, k);
      const bg = (d) => getComputedStyle(d.body).backgroundColor;
      g.drawImage(await domToCanvas(document.documentElement, { width: W, height: H, scale: 1, backgroundColor: bg(document),
        filter: (n) => n.tagName !== 'IFRAME' }), 0, 0, W, H);
      for (const f of document.querySelectorAll('iframe')) {
        const r = f.getBoundingClientRect(), d = f.contentDocument;
        if (f.hidden || !d || !d.body || r.width < 2 || r.height < 2) continue;
        try {
          g.drawImage(await domToCanvas(d.documentElement, { width: f.clientWidth, height: f.clientHeight, scale: 1, backgroundColor: bg(d) }),
            r.left + f.clientLeft, r.top + f.clientTop, f.clientWidth, f.clientHeight);
        } catch (e) { g.fillStyle = '#888'; g.fillText(`(this page couldn't be drawn: ${e.message})`, r.left + 16, r.top + 24); }
      }
      await say({ data: out.toDataURL('image/png') });
    } catch (e) { await say({ error: e.message || String(e) }); }
  }
  function handle(ev) {
    if (ev.type === 'project.opened' || ev.type === 'project.closed') { S.signals.clear(); loadState(); }
    else if (ev.type === 'project.renamed') { if (S.state && S.state.project) S.state.project.name = ev.data.name; renderHead(); loadTreeSoon(); }
    else if (ev.type === 'world.changed') { refreshSoon(); loadGodot(); loadTreeSoon(); }
    else if (ev.type.endsWith('.changed')) { refreshSoon(); loadTreeSoon(); }
    else if (ev.type === 'core.capture' && ev.data && ev.data.id) { if (!document.hidden) captureWindow(ev.data.id); }
    else if (ev.type === 'agent.show' && ev.data && ev.data.module) {
      if (ev.data.act) setAct(ev.data.act, 'shell');
      for (const [g, st] of Object.entries(ev.data.states || {})) setState(g, st, 'shell');
      show(ev.data.module, ev.data.target && Object.keys(ev.data.target).length ? ev.data.target : null);
    }
    for (const id of S.links.keys()) emitTo(id, ev.type, ev);
    emitShell(ev.type, ev);
  }
  setInterval(() => { api('POST', '/api/core/heartbeat').catch(() => {}); }, 10000);
  api('POST', '/api/core/heartbeat').catch(() => {});
  window.addEventListener('pagehide', () => { flushAll(); });

  /* ---------------------------------------------------------------- the project tree */
  // Acts › scenes › scenes inside them › the charts put with each scene. It shows what the modules hold:
  // the world's structure from Plastico (world.catalog) and the chart names from Puzzle Charts
  // (puzzles.charts). A chart put with several scenes appears under each, every entry pointing at the one chart.
  const TW = '<svg viewBox="0 0 10 10"><path d="M2 3.5 5 6.5 8 3.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const IC = {
    act: 'M2.5 2.5h11v11h-11z M2.5 6h11',
    scene: 'M2 5.5 8 2.5l6 3v5l-6 3-6-3z M2 5.5l6 3 6-3M8 8.5v5',
    sceneIn: 'M3 4h10v8H3z M6 7h4v3H6z',
    chart: ICONS.puzzles,
    charts: FOLDER,
    states: 'M8 2v2M8 12v2M2 8h2M12 8h2M3.8 3.8l1.4 1.4M10.8 10.8l1.4 1.4M3.8 12.2l1.4-1.4M10.8 5.2l1.4-1.4 M8 5.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z',
    state: 'M8 3.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9z',
    group: 'M2 4.5h12M2 8h12M2 11.5h8',
    cast: ICONS.characters,
    story: ICONS.story,
    conv: 'M3 3.5h10v7H7.5L4.5 13v-2.5H3z',
    person: 'M8 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 14c.5-3 2.5-4.5 5-4.5s4.5 1.5 5 4.5',
    world: 'M8 1.8a6.2 6.2 0 1 0 0 12.4A6.2 6.2 0 0 0 8 1.8z M1.8 8h12.4 M8 1.8c1.7 1.8 2.5 3.8 2.5 6.2S9.7 12.4 8 14.2C6.3 12.4 5.5 10.4 5.5 8S6.3 3.6 8 1.8z',
    areas: 'M2 3.5h5v4H2z M9 3.5h5v4H9z M2 9.5h5v3H2z M9 9.5h5v3H9z',
    area: 'M3 3h10v10H3z',
    plus: 'M8 3.5v9M3.5 8h9',
    sort: 'M3 4.5h10M3 8h7M3 11.5h4',
    assets: ICONS.assets,
    plan: 'M3 2.5h10v11H3z M5.5 6h5 M5.5 8.5h5 M5.5 11h3',
    // the kinds of asset, as the Assets page draws them
    k_image: 'M2.5 3h11v10h-11z M2.5 10.5l3-3 3 3 2-2 3 3 M10.5 6h.01', k_model: 'M8 1.8 13.5 5v6L8 14.2 2.5 11V5z M2.5 5 8 8.2 13.5 5 M8 8.2v6',
    k_audio: 'M6 11.5V3.5l7-1.5v8 M6 11.5a2 2 0 1 1-4 0 2 2 0 0 1 4 0z M13 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0z', k_video: 'M2 4h9v8H2z M11 7l3-2v6l-3-2',
    k_font: 'M3 13 7 3h2l4 10 M4.6 9.5h6.8', k_scene: 'M2 5.5 8 2.5l6 3v5l-6 3-6-3z M2 5.5l6 3 6-3M8 8.5v5', k_script: 'M5.5 4 2 8l3.5 4 M10.5 4 14 8l-3.5 4 M9 3 7 13',
    k_shader: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2z M8 2v12', k_resource: 'M3 2.5h7l3 3v8H3z M10 2.5v3h3 M5.5 9h5', k_data: 'M3 2.5h7l3 3v8H3z M10 2.5v3h3 M5.5 8h5 M5.5 10h5',
    k_other: FILE,
  };
  // the words Characters' sheets use, to group the cast by them
  const IMPORTANCE = [['main', 'Main'], ['supporting', 'Supporting'], ['minor', 'Minor'], ['background', 'Background']];
  const STATUSES = [['idea', 'Idea'], ['written', 'Written'], ['built', 'In game']];
  const ROLES = ['Protagonist', 'Ally', 'Mentor', 'Antagonist', 'Rival', 'Love interest', 'Comic relief', 'Gatekeeper', 'Informant', 'Neutral', 'Background'];
  const CAST_BY = [['none', 'Nothing', 'One list, the player first'], ['role', 'Role', ''], ['importance', 'Importance', ''], ['act', 'Act', 'Where the world or a puzzle step puts them'],
    ['chart', 'Puzzle chart', 'The charts with a step of theirs'], ['tag', 'Tag', ''], ['status', 'Sheet status', 'Idea, written, in the game']];
  // While the project is being closed, opened or replaced, the server may already have no project while
  // this page still shows the old one: a tree load then would only get 409s. readState loads it after.
  async function loadTree(force = false) {
    if (S.switching && !force) return;
    if (!project()) { S.tree = null; renderTree(); return; }
    try {
      const [cat, ch, cast, assets, convs] = await Promise.all([
        api('POST', '/api/core/call/world.catalog', { args: [], caller: 'shell' }).then((r) => r.result),
        api('POST', '/api/core/call/puzzles.charts', { args: [], caller: 'shell' }).then((r) => r.result).catch(() => ({ charts: [] })),
        api('POST', '/api/core/call/characters.cast', { args: [], caller: 'shell' }).then((r) => r.result).catch(() => ({ characters: [] })),
        api('POST', '/api/core/call/assets.summary', { args: [], caller: 'shell' }).then((r) => r.result).catch(() => null),
        api('POST', '/api/core/call/dialogue.conversations', { args: [], caller: 'shell' }).then((r) => r.result).catch(() => []),
      ]);
      S.tree = { cat, charts: new Map((ch.charts || []).map((c) => [c.id, c])), cast: (cast.characters || []), assets: assets, convs: convs || [] };
    } catch (e) { S.tree = { error: e.message }; }
    renderTree();
  }
  function loadTreeSoon() { clearTimeout(S.treeTimer); S.treeTimer = setTimeout(loadTree, 250); }
  function saveCollapsed() { if (project()) lsSet(`cassetto:tree:${project().id}`, JSON.stringify([...S.collapsed])); }
  function toggleTree() { S.treeOn = !S.treeOn; lsSet('cassetto:tree', S.treeOn ? 'on' : 'off'); renderTree(); if (S.treeOn) loadFiles(); }
  $('#btn-tree').addEventListener('click', toggleTree);
  $('#tree-collapse').addEventListener('click', () => {
    if (!S.tree || !S.tree.cat) return;
    for (const a of S.tree.cat.acts) {
      S.collapsed.add(`act:${a[0]}`); S.collapsed.add(`actcharts:${a[0]}`);
      for (const g of S.tree.cat.groups || []) S.collapsed.add(`stategroup:${a[0]}:${g.id}`);
    }
    for (const sc of S.tree.cat.hierarchy || []) S.collapsed.add(`scene:${sc.id}`);
    S.collapsed.add('group:loose'); S.collapsed.add('group:cast'); S.collapsed.add('group:areas'); S.collapsed.add('group:story');
    for (const k of document.querySelectorAll('#tree-body .tn[data-key^="castgroup:"]')) S.collapsed.add(k.dataset.key);
    saveCollapsed(); renderTree();
  });
  function treeSelect(t, fromModule) {
    S.treeSel = t && (t.scene || t.chart || t.character || t.conversation) ? { scene: t.scene || null, chart: t.chart || null, character: t.character || null, conversation: t.conversation || null } : null;
    if (fromModule && S.treeSel && S.treeSel.scene && S.tree && S.tree.cat) {   // open the way down to it
      const all = new Map((S.tree.cat.hierarchy || []).map((q) => [q.id, q]));
      let cur = all.get(S.treeSel.scene), guard = 0, opened = false;
      if (cur && S.collapsed.delete(`act:${cur.act}`)) opened = true;
      while (cur && cur.parent && all.has(cur.parent) && guard++ < 100) { cur = all.get(cur.parent); if (S.collapsed.delete(`scene:${cur.id}`)) opened = true; if (S.collapsed.delete(`act:${cur.act}`)) opened = true; }
      if (opened) saveCollapsed();
    }
    renderTree(); reportScreen();
    const on = document.querySelector('#tree-body .tn.sel'); if (on && fromModule) on.scrollIntoView({ block: 'nearest' });
  }
  // A row of the tree. Its children are always built, and hidden while it is collapsed, so a branch can
  // open under a drag without the tree being drawn again (which would end the drag).
  //   drag: what the row is when it is dragged ({kind: 'scene', id, parent, act} or {kind: 'chart', id, act, from, pinned})
  //   drop: what it takes when something is dropped on it ({type: 'act'|'actcharts', act} or {type: 'scene', scene})
  //   more: {add: [[label, sub, run]...], addTitle, mark: {cls, title}, tools: [button...], find: the words Find matches,
  //          menu: [item...] more items for the row's right-click menu (CassettoMenu items: Rename, Delete…)}
  function treeNode(key, cls, icon, name, count, depth, kids, open, onPick, title, drag, drop, more) {
    const li = el('li'); li.setAttribute('role', 'none');
    const row = el('div', 'tn ' + cls); row.setAttribute('role', 'treeitem'); row.tabIndex = 0; row.dataset.key = key;
    row.style.paddingLeft = `${4 + depth * 14}px`;
    const tw = el('span', 'tw'); if (kids) { tw.innerHTML = TW; row.setAttribute('aria-expanded', String(open)); }
    let ul = null;
    const setOpen = (on) => {
      if (!kids || on === !ul.hidden) return;
      if (on) S.collapsed.delete(key); else S.collapsed.add(key);
      saveCollapsed(); ul.hidden = !on; row.setAttribute('aria-expanded', String(on));
    };
    const toggle = (e) => { e.stopPropagation(); setOpen(ul.hidden); };
    if (kids) tw.addEventListener('click', toggle);
    row.append(tw, icon ? iconEl(icon) : el('span', 'ic'), el('span', 'nm', name));
    more = more || {};
    if (more.mark) { const m = el('span', 'mk ' + (more.mark.cls || '')); m.title = more.mark.title || ''; row.append(m); }
    if (count != null) row.append(el('span', 'ct', String(count)));
    const tools = [...(more.tools || [])];
    if (more.add && more.add.length) {
      const b = el('button', 'tn-tool'); b.type = 'button'; b.append(iconEl(IC.plus));
      b.title = more.addTitle || (more.add.length === 1 ? more.add[0][0] : 'Add…'); b.setAttribute('aria-label', b.title);
      b.addEventListener('click', (e) => { e.stopPropagation(); if (more.add.length === 1) { closeMenus(); more.add[0][2](); } else treePop(b, more.add); });
      tools.push(b);
    }
    if (tools.length) {
      const t = el('span', 'tn-tools'); for (const b of tools) { b.tabIndex = -1; b.addEventListener('keydown', (e) => e.stopPropagation()); t.append(b); }
      row.append(t);
    }
    row.dataset.find = (more.find || name || '').toLowerCase();
    if (title) row.title = title;
    row.addEventListener('click', () => onPick && onPick());
    row.addEventListener('dblclick', (e) => { if (kids) toggle(e); });
    row.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (onPick) onPick(); }
      else if (e.key === '+' && more.add && more.add.length) { e.preventDefault(); const b = row.querySelector('.tn-tool:last-child'); if (b) b.click(); }
      else if (e.key === 'ArrowRight' && kids && ul.hidden) toggle(e);
      else if (e.key === 'ArrowLeft' && kids && !ul.hidden) toggle(e);
      else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const rows = [...document.querySelectorAll('#tree-body .tn')].filter((r) => r.offsetParent !== null); const i = rows.indexOf(row);
        const next = rows[i + (e.key === 'ArrowDown' ? 1 : -1)]; if (next) next.focus();
      }
    });
    li.append(row);
    row._drag = drag || null; row._drop = drop || null; row._open = setOpen; row._pick = onPick || null;
    row._menu = { open: onPick || null, add: more.add || [], extra: more.menu || [], kids: !!kids, isOpen: () => !!ul && !ul.hidden, setOpen };
    if (drag) { row.draggable = true; row.classList.add('can-drag'); }
    if (kids) {
      ul = el('ul'); ul.setAttribute('role', 'group'); ul.hidden = !open;
      ul.style.setProperty('--gx', `${12 + depth * 14}px`);      // where this branch's guide line runs: under the arrow
      kids.forEach((k, i) => { k.firstChild._up = row; if (!k.querySelector(':scope > ul')) k.classList.add('leaf'); if (i === kids.length - 1) k.classList.add('last'); ul.append(k); });
      li.append(ul);
    }
    return li;
  }

  /* -------- moving things in the tree by dragging them (as in Godot's scene tree) */
  // A scene goes inside another scene (dropped on it) or straight into an act (dropped on the act). A chart
  // goes to another act (dropped on the act or its "Act charts"), or is pinned to a scene (dropped on it).
  // A row that can't take what is dragged hands it to the nearest row above it that can.
  function dropTarget(row) {
    const D = S.drag; if (!D) return null;
    const parentOf = new Map(((S.tree && S.tree.cat && S.tree.cat.hierarchy) || []).map((q) => [q.id, q.parent || '']));
    const inside = (id, anc) => { for (let p = parentOf.get(id), g = 0; p && g < 200; p = parentOf.get(p), g++) if (p === anc) return true; return false; };
    for (let r = row; r; r = r._up) {
      const T = r._drop; if (!T) continue;
      if (D.kind === 'scene') {
        if (T.type === 'actcharts') continue;
        if (T.type === 'scene') {
          if (T.scene === D.id || inside(T.scene, D.id) || T.scene === D.parent) return null;
          return { row: r, T };
        }
        return !D.parent && D.act === T.act ? null : { row: r, T };
      }
      if (T.type === 'scene') return T.scene === D.from || (T.charts || []).includes(D.id) ? null : { row: r, T };
      return String(D.act) === T.act && !(D.from && D.pinned) ? null : { row: r, T };
    }
    return null;
  }
  function clearDrop() { document.querySelectorAll('#tree-body .drop-in').forEach((r) => r.classList.remove('drop-in')); }
  async function plasticoHooks() {
    if (!modules().some((m) => m.id === 'plastico')) throw new Error('This project has no Plastico.');
    frameFor('plastico');     // loaded (hidden) if it isn't yet: the move goes through its page, with its undo
    for (let i = 0; i < 150; i++) { const l = S.links.get('plastico'); if (l && l.hooks.move) return l.hooks; await sleep(100); }
    throw new Error('Plastico didn’t answer. Try again in a moment.');
  }
  // one move at a time, in the order they were dropped
  let moves = Promise.resolve();
  function treeDrop(D, T) { moves = moves.then(() => moveNow(D, T)); return moves; }
  async function moveNow(D, T) {
    try {
      const said = [];
      if (D.kind === 'scene') {
        const P = await plasticoHooks();
        said.push(await P.move(T.type === 'scene' ? { kind: 'scene', id: D.id, parent: T.scene } : { kind: 'scene', id: D.id, act: T.act }));
      } else if (T.type === 'scene') {
        const P = await plasticoHooks();
        said.push(await P.move({ kind: 'pin', chart: D.id, scene: T.scene, from: D.pinned ? D.from : '' }));
      } else {
        if (String(D.act) !== T.act) {
          if (!/^\d+$/.test(T.act) || +T.act < 1 || +T.act > 99) throw new Error(`A chart can only go to an act numbered 1 to 99, not “${T.act}”.`);
          const pz = S.links.get('puzzles'); if (pz && pz.hooks.flush) await pz.hooks.flush();   // its own unsaved changes first
          await api('POST', '/api/core/call/puzzles.set_act', { args: [D.id, Number(T.act)], caller: 'shell' });
          said.push(`${D.name} is in act ${T.act} now.`);
        }
        if (D.from && D.pinned) { const P = await plasticoHooks(); said.push(await P.move({ kind: 'unpin', chart: D.id, from: D.from })); }
        else if (D.from) said.push(`It stays under ${D.fromName} while it has steps placed there.`);
      }
      const msg = said.filter(Boolean).join(' ');
      if (msg) toast(msg);
      loadTreeSoon();
    } catch (e) { toast(`Couldn’t move it: ${e.message}`, 'bad'); }
  }
  {
    const body = $('#tree-body');
    let hoverRow = null, hoverTimer = 0;
    body.addEventListener('dragstart', (e) => {
      const row = e.target.closest && e.target.closest('.tn');
      if (!row || !row._drag) { e.preventDefault(); return; }
      S.drag = row._drag;
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', row.textContent);
      requestAnimationFrame(() => row.classList.add('dragging'));
    });
    body.addEventListener('dragover', (e) => {
      if (!S.drag) return;
      const row = e.target.closest && e.target.closest('.tn');
      const t = row ? dropTarget(row) : null;
      clearDrop();
      if (row !== hoverRow) {      // resting on a closed branch opens it, as in Godot
        hoverRow = row; clearTimeout(hoverTimer);
        if (row && row.getAttribute('aria-expanded') === 'false') hoverTimer = setTimeout(() => { if (hoverRow === row && S.drag) row._open(true); }, 650);
      }
      if (!t) { e.dataTransfer.dropEffect = 'none'; return; }
      e.preventDefault(); e.dataTransfer.dropEffect = 'move';
      t.row.classList.add('drop-in');
    });
    body.addEventListener('dragleave', (e) => { if (!body.contains(e.relatedTarget)) { clearDrop(); hoverRow = null; clearTimeout(hoverTimer); } });
    body.addEventListener('drop', (e) => {
      const D = S.drag; const row = e.target.closest && e.target.closest('.tn');
      const t = D && row ? dropTarget(row) : null;
      clearDrop();
      if (!t) return;
      e.preventDefault();
      treeDrop(D, t.T);
    });
    body.addEventListener('dragend', () => {
      S.drag = null; hoverRow = null; clearTimeout(hoverTimer); clearDrop();
      body.querySelectorAll('.dragging').forEach((r) => r.classList.remove('dragging'));
      if (S.treeLater) { S.treeLater = false; renderTree(); }
    });
  }
  function iconEl(d) { const s = icon(d); s.setAttribute('class', 'ic'); return s; }
  // the little menu of a row's "+" (or its grouping button), under the button
  function treePop(anchor, items) {
    const was = !$('#tree-pop').hidden && S.popFor === anchor;
    closeMenus(); if (was) return;
    const box = $('#tree-pop'); box.textContent = ''; S.popFor = anchor;
    box.classList.toggle('checks', items.some((x) => x.length > 3));
    for (const [label, sub, run, on] of items) { const b = mi(label, sub, run); if (on) b.classList.add('on'); box.append(b); }
    box.hidden = false;
    const r = anchor.getBoundingClientRect();
    box.style.left = `${Math.max(6, Math.min(r.left, innerWidth - box.offsetWidth - 6))}px`;
    box.style.top = `${r.bottom + box.offsetHeight + 8 > innerHeight ? Math.max(6, r.top - box.offsetHeight - 4) : r.bottom + 4}px`;
    anchor.setAttribute('aria-expanded', 'true');
    const f = box.querySelector('.mi'); if (f) f.focus();
  }
  $('#tree-pop').addEventListener('click', (e) => e.stopPropagation());
  $('#tree-pop').addEventListener('keydown', (e) => {
    const items = [...$('#tree-pop').querySelectorAll('.mi')]; const i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const n = items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]; if (n) n.focus(); }
    else if (e.key === 'Escape') { e.preventDefault(); closeMenus(); if (S.popFor) S.popFor.closest('.tn').focus(); }
  });
  // The right-click menu of the project tree and of the game's files (also Shift+F10 and the Menu key on a row):
  // a row's own actions (Open, Rename, Delete…), what its "+" adds, Expand or Collapse; on the space around the
  // rows, what can be made. CassettoMenu (/shared/menu.js) draws it and shows each action's keys as they are now.
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); toast(`Copied: ${text}`); }
    catch (e) { toast('The clipboard isn’t reachable here.', 'bad'); }
  }
  function rowMenu(row) {
    if (row._items) return row._items();
    const m = row._menu; if (!m) return [];
    const items = [];
    if (m.open) items.push({ label: 'Open', keys: 'Enter', run: m.open });
    items.push('-', ...m.extra, '-');
    for (const [label, sub, run] of m.add) items.push({ label, hint: sub, run: () => { closeMenus(); run(); } });
    if (m.kids) items.push('-', m.isOpen() ? { label: 'Collapse', keys: '←', run: () => m.setOpen(false) } : { label: 'Expand', keys: '→', run: () => m.setOpen(true) });
    return items;
  }
  function treeMenu() {
    if (!project()) return [];
    const has = (id) => modules().some((m) => m.id === id);
    const act = /^\d+$/.test(String(S.act)) ? Number(S.act) : '';
    return [
      has('plastico') && { label: 'New scene…', action: 'plastico.add', run: () => { treeSelect(null); show('plastico', { add: { act: act === '' ? '' : String(act) } }); } },
      has('puzzles') && { label: 'New puzzle chart', action: 'puzzles.new', run: () => { treeSelect(null); show('puzzles', { newChart: act }); } },
      has('characters') && { label: 'New character…', action: 'characters.new', run: () => { treeSelect(null); show('characters', { new: true }); } },
      has('story') && { label: 'New conversation…', action: 'story.new', run: () => { treeSelect(null); show('story', { new: true }); } },
      has('assets') && { label: 'Add files…', action: 'assets.add', run: () => { treeSelect(null); show('assets', { add: true }); } },
      '-',
      { label: 'Find in the project', action: 'suite.find', run: () => focusFind() },
      { label: 'Collapse all', run: () => $('#tree-collapse').click() },
    ];
  }
  if (window.CassettoMenu) {
    const focusRow = (r) => r.focus({ preventScroll: true });
    window.CassettoMenu.bind($('#tree-body'), { item: '.tn', items: rowMenu, select: focusRow, empty: treeMenu });
    window.CassettoMenu.bind($('#files-body'), { item: '.tn', items: rowMenu, select: focusRow });
  }
  // Find: only the rows whose name matches, with the rows above them, every branch on the way open
  function focusFind() {
    if (!S.treeOn) toggleTree();
    const q = $('#tree-q'); q.focus(); q.select(); return true;
  }
  function applyFind() {
    const body = $('#tree-body'); const q = S.q.trim().toLowerCase();
    body.classList.toggle('finding', !!q);
    const none = body.querySelector('.tree-none'); if (none) none.remove();
    if (!q) return;
    let hits = 0;
    const walk = (li) => {
      const row = li.firstChild; const own = row.dataset.find.includes(q);
      let kid = false; const ul = li.querySelector(':scope > ul');
      if (ul) { for (const k of ul.children) if (walk(k)) kid = true; if (kid) { ul.hidden = false; row.setAttribute('aria-expanded', 'true'); } }
      li.hidden = !(own || kid); row.classList.toggle('hit', own); if (own) hits++;
      return own || kid;
    };
    for (const ul of body.querySelectorAll(':scope > ul')) for (const li of ul.children) walk(li);
    if (!hits) body.append(el('div', 'tree-empty tree-none', `Nothing called “${S.q.trim()}” in this project.`));
  }
  {
    const q = $('#tree-q');
    q.addEventListener('input', () => { const was = !!S.q.trim(); S.q = q.value; if (was && !S.q.trim()) renderTree(); else applyFind(); });
    q.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (q.value) { q.value = ''; S.q = ''; renderTree(); } else q.blur(); }
      else if (e.key === 'ArrowDown' || e.key === 'Enter') {
        const first = document.querySelector('#tree-body .tn.hit') || [...document.querySelectorAll('#tree-body .tn')].find((r) => r.offsetParent !== null);
        if (!first) return;
        e.preventDefault(); if (e.key === 'Enter' && S.q.trim()) first.click(); else first.focus();
      }
    });
  }
  // how the tree groups the characters, as the Characters page's list used to
  function castGroups(p, charts, acts) {
    switch (S.castBy) {
      case 'role': return [p.role || (p.id === 'player' ? 'Protagonist' : 'No role yet')];
      case 'importance': return [(IMPORTANCE.find((x) => x[0] === p.importance) || [, 'Importance not set'])[1]];
      case 'act': return (p.acts || []).length ? p.acts.map((a) => { const x = acts.find((q) => q[0] === String(a)); return `Act ${a}${x && x[1] ? ' · ' + x[1] : ''}`; }) : ['In no act yet'];
      case 'chart': return (p.charts || []).length ? p.charts.map((c) => (charts.get(c) || { name: 'Missing chart' }).name) : ['In no puzzle chart'];
      case 'tag': return (p.tags || []).length ? p.tags : ['No tag'];
      case 'status': return [(STATUSES.find((x) => x[0] === p.status) || STATUSES[0])[1]];
      default: return [''];
    }
  }
  function castOrderOf(names, acts) {
    const fixed = S.castBy === 'role' ? ROLES : S.castBy === 'importance' ? IMPORTANCE.map((x) => x[1]) : S.castBy === 'status' ? STATUSES.map((x) => x[1]) : [];
    const empty = (g) => /^(No |In no |Importance not set)/.test(g);
    const actN = (g) => { const m = /^Act (\S+)/.exec(g); const i = m ? acts.findIndex((a) => a[0] === m[1]) : -1; return i < 0 ? 999 : i; };
    return names.sort((a, b) => (empty(a) - empty(b)) || (S.castBy === 'act' ? actN(a) - actN(b) : 0)
      || ((fixed.indexOf(a) + 1 || 99) - (fixed.indexOf(b) + 1 || 99)) || a.localeCompare(b));
  }
  function renderTree() {
    const box = $('#tree'), body = $('#tree-body');
    $('#btn-tree').setAttribute('aria-pressed', String(S.treeOn));
    $('#btn-tree').hidden = !project();
    box.hidden = !project() || !S.treeOn;
    if (box.hidden) return;
    if (S.drag) { S.treeLater = true; return; }     // drawn again when the drag ends: redrawing now would end it
    const keep = document.activeElement && body.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    body.textContent = '';
    if (!S.tree) { body.append(el('div', 'tree-empty', 'Loading…')); return; }
    if (S.tree.error) { body.append(el('div', 'tree-empty', `Couldn’t read the project: ${S.tree.error}`)); return; }
    const { cat, charts } = S.tree;
    const scenes = cat.hierarchy || [];
    const byParent = new Map();
    const ids = new Set(scenes.map((q) => q.id));
    for (const q of scenes) { const p = q.parent && ids.has(q.parent) ? q.parent : ''; if (!byParent.has(p)) byParent.set(p, []); byParent.get(p).push(q); }
    for (const l of byParent.values()) l.sort((a, b) => a.name.localeCompare(b.name));
    const sel = S.treeSel || {};
    // the steps of a chart, counted as everywhere else (not the end goals, not the scene setups)
    const stepsOf = (c) => (typeof c.steps === 'number' ? c.steps : c.nodes.filter((n) => n.kind !== 'goal' && n.kind !== 'setup').length);
    const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
    // a chart under a scene: it has steps placed there (the number shown), or it is pinned there in Plastico
    // a chart not active with the states on screen is struck through: in each group it names, the state on
    // must be one of them (its states: none = every state)
    const groups = cat.groups || [];
    const groupOf = new Map(groups.flatMap((g) => g.states.map((s) => [s[0], g.id])));
    const stName = new Map(groups.flatMap((g) => g.states.map((s) => [s[0], s[1]])));
    const offNow = (c) => {
      const known = (c.states || []).filter((s) => groupOf.has(s));
      return [...new Set(known.map((s) => groupOf.get(s)))].some((g) => !known.includes(stateOn(g)));
    };
    const onNames = (act) => groups.filter((g) => g.acts.includes(act) && g.states.length).map((g) => stName.get(stateOn(g.id))).join(' + ');
    const offNote = (c) => (offNow(c) ? ` · not active in ${onNames(String(c.act))}` : '');
    const stuck = (c) => (c && c.deadlocks ? { cls: 'bad', title: `${plural(c.deadlocks, 'deadlock')}: steps that need each other, so none of them can be done first` } : null);
    const stuckNote = (c) => (c && c.deadlocks ? ` · ${plural(c.deadlocks, 'deadlock')}` : '');
    const chartMenu = (cid) => [{ label: 'Rename…', action: 'puzzles.rename', run: () => { treeSelect({ chart: cid }); show('puzzles', { chart: cid, then: 'rename' }); } }];
    const chartLeaf = (q, cid, depth) => {
      const c = charts.get(cid);
      const here = (q.charts_from_steps || {})[cid] || 0;
      // the chart picked shows as picked under its act; here, under each scene it has steps in, it is only marked
      const n = treeNode(`chart:${q.id}:${cid}`, 'chart' + (c ? '' : ' missing') + (c && offNow(c) ? ' off' : '') + (sel.chart === cid ? ' echo' : ''), IC.chart,
        c ? c.name : 'Missing chart', c ? (here || null) : null, depth, null, false,
        () => { if (!c) { toast('That chart isn’t in the project any more: take it off the scene in Plastico.', 'bad'); return; } treeSelect({ chart: cid }); show('puzzles', { chart: cid }); },
        c ? `${c.name} · act ${c.act} · ${here ? `${plural(here, 'step')} in ${q.name}, of ${stepsOf(c)}` : `pinned to ${q.name}, no steps there yet`}${stuckNote(c)}${offNote(c)}` : `Chart ${cid} was deleted`,
        c ? { kind: 'chart', id: cid, name: c.name, act: c.act, from: q.id, fromName: q.name || q.id, pinned: (q.charts_pinned || []).includes(cid) } : null, null, { mark: stuck(c), menu: c ? chartMenu(cid) : [] });
      return n;
    };
    const sceneNode = (q, depth) => {
      const key = `scene:${q.id}`;
      const kidsScenes = byParent.get(q.id) || [];
      const kids = [...kidsScenes.map((k) => sceneNode(k, depth + 1)), ...q.charts.map((cid) => chartLeaf(q, cid, depth + 1))];
      return treeNode(key, 'scene' + (q.delete ? ' gone' : '') + (sel.scene === q.id && !sel.chart ? ' sel' : ''), q.parent ? IC.sceneIn : IC.scene, q.name || q.id,
        null, depth, kids.length ? kids : null, !S.collapsed.has(key),
        () => { treeSelect({ scene: q.id }); show('plastico', { scene: q.id }); },
        `${q.name} (${q.id})${q.delete ? ' · marked to delete' : ''}`,
        { kind: 'scene', id: q.id, parent: ids.has(q.parent) ? q.parent : '', act: q.act }, { type: 'scene', scene: q.id, charts: q.charts }, { find: `${q.name} ${q.id}`,
          menu: q.delete ? [] : [
            { label: 'Rename…', action: 'plastico.rename', run: () => { treeSelect({ scene: q.id }); show('plastico', { scene: q.id, then: 'rename' }); } },
            { label: 'Delete scene', action: 'plastico.delete', danger: true, run: () => show('plastico', { scene: q.id, then: 'delete' }) },
          ] });
    };
    // a chart under its act: every chart once, in the act it is for, with all its steps
    const inScenes = new Map();
    for (const q of scenes) for (const cid of Object.keys(q.charts_from_steps || {})) inScenes.set(cid, (inScenes.get(cid) || 0) + 1);
    const actChart = (c, depth, keyAt) => treeNode(`chart:${keyAt}:${c.id}`, 'chart' + (offNow(c) ? ' off' : '') + (sel.chart === c.id ? ' sel' : ''), IC.chart, c.name, stepsOf(c), depth, null, false,
      () => { treeSelect({ chart: c.id }); show('puzzles', { chart: c.id }); },
      `${c.name} · act ${c.act} · ${plural(stepsOf(c), 'step')}${inScenes.get(c.id) ? `, in ${plural(inScenes.get(c.id), 'scene')}` : ', none placed in a scene yet'}${stuckNote(c)}${offNote(c)}`,
      { kind: 'chart', id: c.id, name: c.name, act: c.act, from: '' }, null, { mark: stuck(c), menu: chartMenu(c.id) });
    const byName = (a, b) => a.name.localeCompare(b.name);
    const root = el('ul'); root.setAttribute('role', 'group');
    const hasPz = modules().some((m) => m.id === 'puzzles');
    const settings = ['Edit the acts and their states…', 'Plastico’s World settings', () => show('plastico', { settings: true })];
    if (cat.acts.length > 1) {
      const live = scenes.filter((q) => !q.delete).length;
      root.append(treeNode('all', 'act every' + (S.act === 'all' ? ' cur' : ''), IC.world, 'Every act', live, 0, null, false,
        () => { treeSelect(null); show('plastico', { act: 'all' }); },
        `The whole world at once in Plastico: ${plural(live, 'scene')} in ${plural(cat.acts.length, 'act')}${S.act === 'all' ? ' (on screen now)' : ''}`,
        null, null, { add: [settings], addTitle: 'Edit the acts' }));
    }
    for (const [aid, aname] of cat.acts) {
      const key = `act:${aid}`;
      const top = (byParent.get('') || []).filter((q) => q.act === aid);
      const count = scenes.filter((q) => q.act === aid).length;
      const own = [...charts.values()].filter((c) => String(c.act) === aid).sort(byName);
      // the act's charts in a group of their own ("Act charts"), then its scenes
      const ck = `actcharts:${aid}`;
      const group = own.length ? [treeNode(ck, 'group charts', IC.charts, 'Act charts', own.length, 1, own.map((c) => actChart(c, 2, `act${aid}`)),
        !S.collapsed.has(ck), null, `The puzzle charts of act ${aid}. Drag a chart here to move it to this act.`, null, { type: 'actcharts', act: aid })] : [];
      // its groups of states, each with its states, the one on screen marked; picking one puts the group in it
      // in every module and every act the group holds for (rain on both acts)
      const statesGroups = groups.filter((g) => g.acts.includes(aid) && g.states.length).map((g) => {
        const gk = `stategroup:${aid}:${g.id}`, others = g.acts.filter((a) => a !== aid);
        const rows = g.states.map(([sid, snm]) => treeNode(`state:${aid}:${sid}`, 'state' + (stateOn(g.id) === sid ? ' cur' : ''), IC.state, snm, null, 2, null, false,
          () => { setAct(aid, 'shell'); setState(g.id, sid, 'shell'); },
          `${g.name}: ${snm}${others.length ? ` · in acts ${g.acts.join(', ')} at once` : ''}${stateOn(g.id) === sid ? ' (on screen now)' : ''}`));
        return treeNode(gk, 'group states' + (others.length ? ' shared' : ''), IC.states, g.name, others.length ? `also ${others.length > 1 ? 'acts' : 'act'} ${others.join(', ')}` : null, 1, rows, !S.collapsed.has(gk), null,
          `${g.name}: one of its states is on at a time${others.length ? `, the same in acts ${g.acts.join(', ')}` : ''}. Characters, ways and puzzle charts can differ from one to the next. Edit the groups in Plastico’s World settings.`);
      });
      const kids = [...statesGroups, ...group, ...top.map((q) => sceneNode(q, 1))];
      root.append(treeNode(key, 'act' + (S.act === aid ? ' cur' : ''), IC.act, `Act ${aid}${aname ? ' · ' + aname : ''}`, count, 0, kids.length ? kids : null,
        !S.collapsed.has(key), () => { treeSelect(null); show('plastico', { act: aid }); },
        `${plural(count, 'scene')} and ${plural(own.length, 'puzzle chart')} · show this act in Plastico${S.act === aid ? ' (it is on screen now)' : ''}`,
        null, { type: 'act', act: aid }, {
          addTitle: `Add to act ${aid}`,
          add: [[`New scene in act ${aid}`, 'In Plastico: straight in the act, or inside one of its scenes', () => { treeSelect(null); show('plastico', { add: { act: aid } }); }],
            ...(hasPz ? [[`New puzzle chart for act ${aid}`, 'In Puzzle Charts, with its end goal', () => { treeSelect(null); show('puzzles', { newChart: aid }); }]] : []),
            settings],
        }));
    }
    // charts for an act the world doesn't have (deleted, or never made in Plastico)
    const actIds = new Set(cat.acts.map((a) => a[0]));
    const loose = [...charts.values()].filter((c) => !actIds.has(String(c.act))).sort(byName);
    if (loose.length) {
      root.append(treeNode('group:loose', 'group', IC.group, 'Charts in an act the world doesn’t have', loose.length, 0,
        loose.map((c) => actChart(c, 1, '')), !S.collapsed.has('group:loose'), null));
    }
    // the areas (a district, a building): picking one picks out its scenes in Plastico, picking it again lets go
    const areas = cat.areas || [];
    if (cat.acts.length && modules().some((m) => m.id === 'plastico')) {
      if (S.area && !areas.some((a) => a.id === S.area)) S.area = '';
      const editAreas = ['Edit the areas…', 'Plastico’s World settings: names and colours', () => show('plastico', { settings: true })];
      const rows = areas.map((a) => {
        const n = treeNode(`area:${a.id}`, 'area' + (S.area === a.id ? ' cur' : ''), IC.area, a.name || 'Unnamed area', a.scenes, 1, null, false,
          () => { S.area = S.area === a.id ? '' : a.id; treeSelect(null); show('plastico', { area: S.area }); renderTree(); },
          `${a.name || 'Unnamed area'} · ${plural(a.scenes, 'scene')} · ${S.area === a.id ? 'picked out in Plastico: pick it again to let go' : 'pick out its scenes in Plastico'}`);
        n.firstChild.querySelector('.ic').style.color = `var(--a${(a.color ?? 0) % 8})`;
        return n;
      });
      root.append(treeNode('group:areas', 'group areas', IC.areas, 'Areas', areas.length || null, 0, rows.length ? rows : null, !S.collapsed.has('group:areas'), null,
        areas.length ? 'The areas that colour the scenes. Pick one to pick out its scenes in Plastico.' : 'No areas yet: group scenes into areas (a district, a building) to colour them, in Plastico’s World settings.',
        null, null, { add: [editAreas], addTitle: 'Edit the areas' }));
    }
    // the cast: every character (the player first), each opening their sheet in Characters, grouped as asked
    const cast = S.tree.cast || [];
    if (modules().some((m) => m.id === 'characters')) {
      const first = (n) => String(n || '').split(',')[0].trim();
      const person = (p, depth, gk) => treeNode(`person:${gk}${p.id}`, 'person' + (p.in_world ? '' : ' outside') + (sel.character === p.id ? ' sel' : ''), IC.person, first(p.name),
        p.steps || null, depth, null, false, () => { treeSelect({ character: p.id }); show('characters', { character: p.id }); },
        `${p.name}${p.role ? ` · ${p.role}` : ''}${p.logline ? `\n${p.logline}` : ''}\n${p.steps ? `${plural(p.steps, 'puzzle step')} · ` : ''}${p.in_world ? '' : 'not in the world yet · '}open their sheet in Characters`,
        null, null, { find: [p.name, p.id, p.role, ...(p.tags || [])].join(' '), menu: [
          { label: 'Rename…', action: 'characters.rename', run: () => { treeSelect({ character: p.id }); show('characters', { character: p.id, then: 'rename' }); } },
          { label: 'Remove from the cast…', action: 'characters.remove', danger: true, run: () => { treeSelect({ character: p.id }); show('characters', { character: p.id, then: 'remove' }); } },
        ] });
      let rows;
      if (S.castBy === 'none') rows = cast.map((p) => person(p, 1, ''));
      else {
        const by = new Map();
        for (const p of cast) for (const g of castGroups(p, charts, cat.acts)) { if (!by.has(g)) by.set(g, []); by.get(g).push(p); }
        rows = castOrderOf([...by.keys()], cat.acts).map((g) => {
          const gk = `castgroup:${S.castBy}:${g}`;
          return treeNode(gk, 'group castgroup', null, g, by.get(g).length, 1, by.get(g).map((p) => person(p, 2, `${g}:`)), !S.collapsed.has(gk), null);
        });
      }
      const sortBtn = el('button', 'tn-tool' + (S.castBy !== 'none' ? ' on' : '')); sortBtn.type = 'button'; sortBtn.append(iconEl(IC.sort));
      const byName = (CAST_BY.find((x) => x[0] === S.castBy) || CAST_BY[0])[1];
      sortBtn.title = S.castBy === 'none' ? 'Group the characters…' : `Grouped by ${byName.toLowerCase()}: group them another way…`; sortBtn.setAttribute('aria-label', sortBtn.title);
      sortBtn.setAttribute('aria-haspopup', 'true');
      sortBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        treePop(sortBtn, CAST_BY.map(([id, label, sub]) => [id === 'none' ? 'Don’t group them' : `By ${label.toLowerCase()}`, sub, () => {
          S.castBy = id; lsSet('cassetto:castby', id); S.collapsed.delete('group:cast'); saveCollapsed(); renderTree();
        }, id === S.castBy]));
      });
      root.append(treeNode('group:cast', 'group cast', IC.cast, 'Characters', cast.length, 0, rows.length ? rows : null, !S.collapsed.has('group:cast'),
        () => { treeSelect(null); show('characters'); }, `The cast${S.castBy !== 'none' ? `, by ${byName.toLowerCase()}` : ''}: open it in Characters`,
        null, null, { tools: [sortBtn], add: [['New character…', 'In Characters, with a sheet of their own', () => { treeSelect(null); show('characters', { new: true }); }]], addTitle: 'New character' }));
    }
    // the conversations (Story), by act: each opens in Story; a mark when one has problems is Story's to show
    if (modules().some((m) => m.id === 'story')) {
      const convs = S.tree.convs || [];
      const actName = (a) => { const x = (cat.acts || []).find((q) => q[0] === a); return x ? `Act ${x[0]}${x[1] ? ` · ${x[1]}` : ''}` : 'Any act'; };
      const sceneName = (id) => { const s = (cat.hierarchy || []).find((q) => q.id === id); return s ? s.name : id; };
      const conv = (c, depth) => treeNode(`conv:${c.id}`, 'conv' + (sel.conversation === c.id ? ' sel' : ''), IC.conv, c.name, c.lines || null, depth, null, false,
        () => { treeSelect({ conversation: c.id }); show('story', { conversation: c.id }); },
        `${c.name}${c.scene ? ` · ${sceneName(c.scene)}` : ''}\n${plural(c.lines, 'line')}, ${plural(c.words, 'word')}: open it in Story`, null, null, { find: `${c.name} ${c.id} ${c.scene || ''}`,
          menu: [{ label: 'Rename…', action: 'story.rename', run: () => { treeSelect({ conversation: c.id }); show('story', { conversation: c.id, then: 'rename' }); } }] });
      const acts = [...new Set(convs.map((c) => c.act || ''))].sort((a, b) => (a === '' ? 1 : b === '' ? -1 : a.localeCompare(b, undefined, { numeric: true })));
      const rows = acts.length > 1
        ? acts.map((a) => { const gk = `convact:${a}`; const in_ = convs.filter((c) => (c.act || '') === a); return treeNode(gk, 'group castgroup', null, actName(a), in_.length, 1, in_.map((c) => conv(c, 2)), !S.collapsed.has(gk), null); })
        : convs.map((c) => conv(c, 1));
      root.append(treeNode('group:story', 'group story', IC.story, 'Conversations', convs.length || null, 0, rows.length ? rows : null, !S.collapsed.has('group:story'),
        () => { treeSelect(null); show('story'); }, convs.length ? 'The conversations: open them in Story' : 'No conversations yet: write one in Story',
        null, null, { add: [['New conversation…', 'In Story, set in a scene with its people', () => { treeSelect(null); show('story', { new: true }); }]], addTitle: 'New conversation' }));
    }
    // the assets: how many of each kind (each opens Assets on them), the planned ones, and a mark for files named but not there
    const asum = S.tree.assets;
    if (asum && modules().some((m) => m.id === 'assets')) {
      const rows = (asum.kinds || []).map(([k, label, n]) => treeNode(`assetkind:${k}`, 'assetkind', IC[`k_${k}`] || IC.k_other, label, n, 1, null, false,
        () => { treeSelect(null); show('assets', { kind: k, view: 'browse' }); }, `${plural(n, 'file')}: show them in Assets`, null, null, { find: `${label} assets` }));
      if (asum.planned) rows.push(treeNode('assets:planned', 'assetplan', IC.plan, 'Planned', asum.todo || null, 1, null, false,
        () => { treeSelect(null); show('assets', { view: 'production' }); }, `${plural(asum.planned, 'planned asset')}, ${asum.todo} not final yet: Assets › Production`));
      const what = `${plural(asum.game, 'file')} in the game${asum.library ? `, ${asum.library} in the project’s library` : ''}`;
      root.append(treeNode('group:assets', 'group assets', IC.assets, 'Assets', asum.assets || null, 0, rows.length ? rows : null, !S.collapsed.has('group:assets'),
        () => { treeSelect(null); show('assets', { view: 'browse' }); }, `${what}: open them in Assets`, null, null, {
          mark: asum.missing ? { cls: 'bad', title: `${plural(asum.missing, 'file')} named in the game but not there (Assets › Checks)` } : null,
          addTitle: 'Add assets',
          add: [['Add files…', 'Into the game or the project’s library', () => { treeSelect(null); show('assets', { add: true }); }],
            ['Plan an asset…', 'One the game will need, not made yet', () => { treeSelect(null); show('assets', { plan: {} }); }]],
        }));
    }
    if (!scenes.length && !charts.size) body.append(el('div', 'tree-empty', 'Nothing here yet: add a scene in Plastico, or a chart in Puzzle Charts.'));
    body.append(root);
    applyFind();
    if (keep) { const f = body.querySelector(`.tn[data-key="${CSS.escape(keep)}"]`); if (f) f.focus(); }
  }

  /* ---------------------------------------------------------------- the game's files */
  // Under the project tree: the linked game's folder, whatever its engine, read only. Folders are read when they
  // open (a big game stays quick); a file opens with the computer's own program, or shows in the file manager.
  // Cassetto never renames, moves or deletes a file of the game here: that breaks what refers to it.
  const FK = {
    folder: FOLDER, file: FILE,
    image: 'M2.5 3h11v10h-11z M2.5 11l3.5-3.5 2.5 2.5 2-2 3 3 M10.4 5.4h.2',
    audio: 'M6 11.5V3.5l7-1.5v8 M6 11.5a1.8 1.8 0 1 1-3.6 0 1.8 1.8 0 0 1 3.6 0z M13 10a1.8 1.8 0 1 1-3.6 0 1.8 1.8 0 0 1 3.6 0z',
    video: 'M2 4h9v8H2z M11 7l3-2v6l-3-2',
    model: 'M8 1.8 13.5 5v6L8 14.2 2.5 11V5z M2.5 5 8 8.2 13.5 5 M8 8.2v6',
    font: 'M3 13 7 3h2l4 10 M4.6 9.5h6.8',
    scene: 'M2 5.5 8 2.5l6 3v5l-6 3-6-3z M2 5.5l6 3 6-3M8 8.5v5',
    script: 'M5.5 4.5 2 8l3.5 3.5 M10.5 4.5 14 8l-3.5 3.5 M9 3 7 13',
    data: 'M6 2.5c-1.5 0-2 .7-2 2V6c0 1-.6 2-1.5 2 .9 0 1.5 1 1.5 2v1.5c0 1.3.5 2 2 2 M10 2.5c1.5 0 2 .7 2 2V6c0 1 .6 2 1.5 2-.9 0-1.5 1-1.5 2v1.5c0 1.3-.5 2-2 2',
    text: 'M4 1.5h5l3 3v10H4z M9 1.5v3h3 M6 8h4M6 10.5h4',
    archive: 'M2.5 3h11v3h-11z M3.5 6v7.5h9V6 M6.5 8.5h3',
    open: 'M9 2.5h4.5V7 M13.5 2.5 7.5 8.5 M11.5 9.5v4h-9v-9h4',
    show: FOLDER + ' M8 7.5v4M6 9.5l2 2 2-2',
  };
  const F = {
    root: null,               // the game's folder as the server last said: {linked, found, name, why, root}
    dirs: new Map(),          // folder path ('' the game's own) -> its listing, or {error}
    open: new Set(),          // the folders open, kept per project
    sel: '',                  // the file or folder picked
    q: '', hits: null, findTimer: 0, asked: 0,
  };
  const sideFold = (() => { try { return JSON.parse(lsGet('cassetto:side-fold') || '{}') || {}; } catch (e) { return {}; } })();
  let sideTop = Math.min(0.85, Math.max(0.15, Number(lsGet('cassetto:side-split')) || 0.6));
  function sizeOf(n) {
    if (n < 1024) return `${n} B`;
    const u = ['KB', 'MB', 'GB', 'TB']; let i = -1;
    do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
    return `${n < 10 ? n.toFixed(1) : Math.round(n)} ${u[i]}`;
  }
  function layoutSide() {
    const parts = { tree: $('#tree-part'), files: $('#files-part') };
    for (const [k, part] of Object.entries(parts)) {
      const folded = sideFold[k] === true;
      part.classList.toggle('folded', folded);
      $(`#fold-${k}`).setAttribute('aria-expanded', String(!folded));
    }
    const both = !sideFold.tree && !sideFold.files;
    $('#side-split').hidden = !both;
    parts.tree.style.flexGrow = both ? String(sideTop) : '';
    parts.files.style.flexGrow = both ? String(1 - sideTop) : '';
    $('#side-split').setAttribute('aria-valuenow', String(Math.round(sideTop * 100)));
  }
  function foldSide(k) {
    sideFold[k] = !sideFold[k]; lsSet('cassetto:side-fold', JSON.stringify(sideFold)); layoutSide();
    if (k === 'files' && !sideFold.files) loadFiles();
  }
  $('#fold-tree').addEventListener('click', () => foldSide('tree'));
  $('#fold-files').addEventListener('click', () => foldSide('files'));
  {
    const bar = $('#side-split');
    const setTop = (f) => { sideTop = Math.min(0.85, Math.max(0.15, f)); layoutSide(); };
    bar.addEventListener('pointerdown', (e) => {
      e.preventDefault(); bar.setPointerCapture(e.pointerId); bar.classList.add('on');
      const box = $('#tree').getBoundingClientRect();
      const move = (ev) => setTop((ev.clientY - box.top) / Math.max(1, box.height));
      const up = () => { bar.classList.remove('on'); bar.removeEventListener('pointermove', move); lsSet('cassetto:side-split', String(sideTop)); };
      bar.addEventListener('pointermove', move);
      bar.addEventListener('pointerup', up, { once: true });
      bar.addEventListener('pointercancel', up, { once: true });
    });
    bar.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
      e.preventDefault(); setTop(sideTop + (e.key === 'ArrowUp' ? -0.05 : 0.05)); lsSet('cassetto:side-split', String(sideTop));
    });
  }
  layoutSide();
  const filesKey = () => (project() ? `cassetto:files:${project().id}` : '');
  function saveFilesOpen() { if (filesKey()) lsSet(filesKey(), JSON.stringify([...F.open])); }
  // A new project, or the game linked again: start over from the game's own folder.
  function resetFiles() {
    F.asked++; F.root = null; F.dirs.clear(); F.sel = ''; F.hits = null;
    try { F.open = new Set(JSON.parse((filesKey() && lsGet(filesKey())) || '[]')); } catch (e) { F.open = new Set(); }
  }
  async function readFolder(path) {
    try {
      const r = await api('GET', `/api/core/game-files?path=${encodeURIComponent(path)}`);
      F.root = { linked: r.linked, found: r.found, name: r.name, why: r.why, root: r.root };
      if (r.found) F.dirs.set(path, r);
    } catch (e) {
      F.dirs.set(path, { error: e.message });
      if (path && F.open.delete(path)) saveFilesOpen();     // a folder that went away doesn't stay open
    }
  }
  // Reads the game's folder and every folder open in it (again, with `fresh`), then draws them.
  async function loadFiles(fresh = false) {
    if (!project() || sideFold.files || !S.treeOn) return;
    const mine = ++F.asked;
    if (fresh) F.dirs.clear();
    if (!F.dirs.has('')) await readFolder('');
    if (mine !== F.asked) return;
    if (F.root && F.root.found) await Promise.all([...F.open].filter((p) => !F.dirs.has(p)).map(readFolder));
    if (mine !== F.asked) return;
    if (F.q.trim()) await findFiles(); else renderFiles();
  }
  // The game Plastico links to may have changed (the world changed): start over only if it did.
  function filesFollowGame() {
    const now = (S.godot && S.godot.linked && S.godot.path) || '';
    if (F.root && now === (F.root.linked ? F.root.root : '')) return;
    if (F.root) resetFiles();
    loadFiles();
  }
  async function openFile(path, how) {
    try { const r = await api('POST', '/api/core/game-files/open', { path, how }); toast(r.text); }
    catch (e) { toast(e.message, 'bad'); }
  }
  function fileRow(x, depth, inFind) {
    const li = el('li'); li.setAttribute('role', 'none');
    const row = el('div', `tn gf gf-${x.kind}${F.sel === x.path ? ' sel' : ''}`); row.setAttribute('role', 'treeitem'); row.tabIndex = -1;
    row.dataset.path = x.path; row.style.paddingLeft = `${4 + depth * 14}px`;
    const open = x.dir && !inFind && F.open.has(x.path);
    const tw = el('span', 'tw'); if (x.dir && !inFind) { tw.innerHTML = TW; row.setAttribute('aria-expanded', String(open)); }
    row.append(tw, iconEl(FK[x.kind] || FILE), el('span', 'nm', x.name));
    if (inFind) { const up = x.path.includes('/') ? x.path.slice(0, x.path.lastIndexOf('/')) : ''; if (up) row.append(el('span', 'in', up)); }
    if (!x.dir) row.append(el('span', 'ct', sizeOf(x.size)));
    const when = x.modified ? new Date(x.modified * 1000).toLocaleString() : '';
    row.title = `${x.path}${x.dir ? '' : ` · ${sizeOf(x.size)}`}${when ? ` · changed ${when}` : ''}`;
    const tools = el('span', 'tn-tools');
    const tool = (ic, title, how) => {
      const b = el('button', 'tn-tool'); b.type = 'button'; b.tabIndex = -1; b.title = title; b.setAttribute('aria-label', title); b.dataset.how = how;
      b.append(iconEl(ic)); b.addEventListener('click', (e) => { e.stopPropagation(); openFile(x.path, how); });
      b.addEventListener('dblclick', (e) => e.stopPropagation());
      tools.append(b);
    };
    if (!x.dir) tool(FK.open, 'Open with the computer’s program', 'open');
    tool(FK.show, 'Show in the file manager', 'show');
    row.append(tools);
    const pick = () => { F.sel = x.path; document.querySelectorAll('#files-body .tn.sel').forEach((r) => r.classList.remove('sel')); row.classList.add('sel'); };
    const toggle = async () => {
      if (F.open.has(x.path)) F.open.delete(x.path);
      else { F.open.add(x.path); if (!F.dirs.has(x.path)) { renderFiles(); await readFolder(x.path); } }
      saveFilesOpen(); renderFiles();
    };
    const run = () => { if (!x.dir) openFile(x.path, 'open'); else if (inFind) openFile(x.path, 'show'); else toggle(); };
    row._items = () => [
      !x.dir && { label: 'Open with the computer’s program', keys: 'Enter', run: () => { pick(); openFile(x.path, 'open'); } },
      { label: 'Show in the file manager', run: () => { pick(); openFile(x.path, 'show'); } },
      x.dir && !inFind && (open ? { label: 'Collapse', keys: '←', run: toggle } : { label: 'Expand', keys: '→', run: toggle }),
      '-',
      { label: 'Copy the path', hint: 'Its path inside the game’s folder', run: () => { pick(); copyText(x.path); } },
    ];
    row.addEventListener('click', () => { pick(); if (x.dir && !inFind) toggle(); });
    row.addEventListener('dblclick', () => { if (!x.dir || inFind) run(); });
    row.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); pick(); run(); }
      else if (e.key === ' ') { e.preventDefault(); pick(); }
      else if (e.key === 'ArrowRight' && x.dir && !inFind && !open) { e.preventDefault(); toggle(); }
      else if (e.key === 'ArrowLeft' && x.dir && !inFind && open) { e.preventDefault(); toggle(); }
      else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const rows = [...document.querySelectorAll('#files-body .tn')];
        const next = rows[rows.indexOf(row) + (e.key === 'ArrowDown' ? 1 : -1)]; if (next) next.focus();
      }
    });
    li.append(row);
    if (open) {
      const ul = el('ul'); ul.setAttribute('role', 'group'); ul.style.setProperty('--gx', `${12 + depth * 14}px`);
      const d = F.dirs.get(x.path);
      if (!d) ul.append(el('li', 'files-note', 'Reading…'));
      else if (d.error) ul.append(el('li', 'files-note', d.error));
      else folderRows(d, depth + 1).forEach((k) => ul.append(k));
      [...ul.children].forEach((k, i, all) => { if (!k.querySelector(':scope > ul')) k.classList.add('leaf'); if (i === all.length - 1) k.classList.add('last'); });
      li.append(ul);
    }
    return li;
  }
  function folderRows(d, depth) {
    const rows = d.entries.map((x) => fileRow(x, depth, false));
    const note = (text) => { const n = el('li', 'files-note', text); n.style.paddingLeft = `${16 + depth * 14}px`; rows.push(n); };
    if (!rows.length) note('Empty folder');
    if (d.more) note(`… and ${d.more} more: find them by name above.`);
    return rows;
  }
  function filesMessage() {
    const r = F.root;
    if (!r) return 'Reading the game’s folder…';
    if (!r.linked) return 'This project isn’t linked to a game. Link one in Plastico’s World settings to see its files here.';
    if (!r.found) return r.why || 'The linked game’s folder can’t be read.';
    return '';
  }
  function renderFiles() {
    const body = $('#files-body'); if ($('#tree').hidden) return;
    const keep = document.activeElement && body.contains(document.activeElement) ? document.activeElement.dataset.path : null;
    const scroll = body.scrollTop;
    body.textContent = '';
    $('#files-q').disabled = !(F.root && F.root.found);
    const msg = filesMessage(); const top = F.dirs.get('');
    if (msg || !top) { body.append(el('div', 'tree-empty', msg || 'Reading the game’s folder…')); return; }
    if (top.error) { body.append(el('div', 'tree-empty', top.error)); return; }
    const ul = el('ul'); ul.setAttribute('role', 'none');
    if (F.q.trim()) {
      if (!F.hits) body.append(el('div', 'tree-empty', 'Finding…'));
      else {
        for (const x of F.hits.hits) ul.append(fileRow(x, 0, true));
        if (!F.hits.hits.length) body.append(el('div', 'tree-empty', F.hits.error || `Nothing called “${F.q.trim()}” in the game.`));
        if (F.hits.more) body.append(el('div', 'files-note', `Only the first ${F.hits.hits.length} are shown: type more of the name.`));
        if (F.hits.stopped) body.append(el('div', 'files-note', 'The game has too many files to look through them all: type more of the name, or open its folders.'));
      }
    } else folderRows(top, 0).forEach((k) => ul.append(k));
    body.prepend(ul);
    const rows = body.querySelectorAll('.tn'); if (rows.length) (body.querySelector('.tn.sel') || rows[0]).tabIndex = 0;
    body.scrollTop = scroll;
    if (keep != null) { const f = body.querySelector(`.tn[data-path="${CSS.escape(keep)}"]`); if (f) f.focus(); }
  }
  async function findFiles() {
    const q = F.q.trim(); const mine = ++F.asked;
    F.hits = null; renderFiles();
    if (!q) return;
    try { const r = await api('GET', `/api/core/game-files/find?q=${encodeURIComponent(q)}`); if (mine === F.asked) F.hits = r; }
    catch (e) { if (mine === F.asked) F.hits = { hits: [], error: e.message }; }
    if (mine === F.asked) renderFiles();
  }
  {
    const q = $('#files-q');
    const clear = () => { q.value = ''; F.q = ''; F.hits = null; clearTimeout(F.findTimer); loadFiles(); };
    q.addEventListener('input', () => {
      F.q = q.value; clearTimeout(F.findTimer);
      F.findTimer = setTimeout(() => { if (F.q.trim()) findFiles(); else clear(); }, 250);
    });
    q.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (q.value) clear(); else q.blur(); }
      else if (e.key === 'ArrowDown' || e.key === 'Enter') { const first = document.querySelector('#files-body .tn'); if (first) { e.preventDefault(); first.focus(); } }
    });
  }
  $('#files-refresh').addEventListener('click', () => { F.root = null; loadFiles(true); });
  // back in Cassetto after adding files to the game elsewhere: read the open folders again
  window.addEventListener('focus', () => { if (F.root && F.root.found && !F.q.trim()) loadFiles(true); });

  /* ---------------------------------------------------------------- menus */
  function closeMenus() { document.querySelectorAll('.menu').forEach((m) => { m.hidden = true; }); document.querySelectorAll('[aria-haspopup], .tn-tool').forEach((b) => b.setAttribute('aria-expanded', 'false')); S.popFor = null; }
  function menu(button, box, fill) {
    button.addEventListener('click', async (e) => {
      e.stopPropagation();
      const open = box.hidden; closeMenus();
      if (!open) return;
      box.textContent = ''; await fill(box); box.hidden = false; button.setAttribute('aria-expanded', 'true');
    });
    box.addEventListener('click', (e) => e.stopPropagation());
  }
  document.addEventListener('click', closeMenus);
  const mi = (label, sub, run) => { const b = el('button', 'mi'); b.type = 'button'; b.append(document.createTextNode(label)); if (sub) b.append(el('small', '', sub)); b.addEventListener('click', () => { closeMenus(); run(); }); return b; };
  menu($('#btn-project'), $('#menu-project'), async (box) => {
    box.append(mi('New project…', 'A world, its puzzles and its characters, in a folder of their own', openNew));
    box.append(mi('Open a project…', 'A folder with a cassetto.json in it', openPicker));
    box.append(mi('Import a project…', 'From a .cassetto file exported by Cassetto', openImportProject));
    let rec = [];
    try { rec = (await api('GET', '/api/core/recent')).recent.filter((r) => r.exists && (!project() || r.path !== project().path)).slice(0, 5); } catch (e) { /* offline */ }
    if (rec.length) { box.append(el('div', 'mi-head', 'Recent')); for (const r of rec) box.append(mi(r.name, home(r.path), () => openProject(r.path))); }
    if (project()) {
      box.append(el('div', 'mi-sep'));
      box.append(mi('Rename…', project().name, openRename));
      box.append(mi('Export the project…', 'The whole project in one .cassetto file, to keep or send', openExport));
      box.append(mi('Import puzzle charts…', 'From the Puzzle Charts page’s “Copy as JSON”, or a file', openImport));
      box.append(mi('About this project', 'Its folder, format, modules and the linked game', openInfo));
      box.append(el('div', 'mi-sep'));
      box.append(mi('Close the project', '', closeProject));
    }
  });
  menu($('#btn-links'), $('#menu-links'), async (box) => {
    box.append(el('div', 'mi-head', 'Puzzle steps that name what the world doesn’t have'));
    let r = null;
    try { r = await api('GET', '/api/puzzles/references'); } catch (e) { box.append(el('div', 'mi-note', e.message)); return; }
    // one group per missing name: add it to the world in one click (every step naming it follows), or open a step
    const groups = new Map();
    for (const m of r.missing_scenes) { const k = `scene|${m.scene}`; if (!groups.has(k)) groups.set(k, { kind: 'scene', value: m.scene, steps: [] }); groups.get(k).steps.push(m); }
    for (const m of r.missing_people) { const k = `person|${m.who}`; if (!groups.has(k)) groups.set(k, { kind: 'person', value: m.who, steps: [] }); groups.get(k).steps.push(m); }
    for (const g of groups.values()) {
      const row = el('div', 'link-fix');
      const head = el('div', 'link-fix-head');
      head.append(el('b', '', g.kind === 'person' ? `No character “${g.value}”` : `No scene “${g.value}”`),
        el('small', '', `${g.steps.length} step${g.steps.length === 1 ? '' : 's'} ${g.kind === 'person' ? 'with them' : 'there'}`));
      const add = el('button', 'btn small primary', g.kind === 'person' ? 'Add to the characters' : 'Add the scene to the world');
      add.type = 'button';
      add.title = g.kind === 'person' ? 'Adds this character to the cast (and the world) and points these steps at them' : 'Adds this scene (an idea) in Plastico and points these steps at it';
      add.addEventListener('click', async () => {
        add.disabled = true;
        try {
          const res = await api('POST', '/api/core/call/puzzles.add_to_world', { args: [g.kind, g.value], caller: 'shell' }).then((x) => x.result);
          const at = (res.placed || []).map((p) => p.scene);
          toast(`${res.name} is in the world now${at.length ? `, in ${at.join(', ')} as the steps say` : ''}: ${res.steps} step${res.steps === 1 ? '' : 's'} point${res.steps === 1 ? 's' : ''} at ${g.kind === 'person' ? 'them' : 'it'}.`);
          closeMenus(); refreshSoon(); loadTreeSoon();
        } catch (e) { add.disabled = false; toast(`Couldn’t add it: ${e.message}`, 'bad'); }
      });
      head.append(add);
      row.append(head);
      for (const m of g.steps) row.append(mi(`“${m.title}”`, m.chart_name, () => show('puzzles', { chart: m.chart, step: m.step })));
      box.append(row);
    }
    box.append(el('div', 'mi-note', 'Add what is missing to the world, or open a step to change it in Puzzle Charts.'));
  });
  const BASE_THEMES = { editor: ['Editor', 'Neutral greys, as game engines and 3D tools'], system: ['System', 'Light or dark, as the system is'], light: ['Light', ''], dark: ['Dark', ''], oled: ['Black', 'Dark on true black, for OLED screens'] };
  // the retro themes (/shared/retro.css), in Settings › Retro themes
  const RETRO_THEMES = {
    cartridge: ['Cartridge', 'An 8-bit console: pixel outlines, sixteen colours'],
    pocket: ['Pocket LCD', 'Four greens on a handheld’s screen'],
    quest: ['Quest menu', 'A 16-bit RPG: blue windows, white borders'],
    arcade: ['Neon arcade', 'A cabinet’s glow: pink and cyan on black'],
    tape: ['Tape deck', '70s and 80s hi-fi: aluminium keys, a paper card'],
    beige: ['Beige desktop', 'A 90s computer: grey bevelled windows'],
    onebit: ['One-bit', 'Black and white, the first desktops'],
    homepage: ['Homepage ’98', 'The early web: stars, links, Times and Comic'],
    phosphor: ['Phosphor', 'A text terminal: amber, green or white'],
  };
  const THEMES = { ...BASE_THEMES, ...RETRO_THEMES };
  // every page of the suite follows the shell's choice at once (the storage event would bring it a moment later)
  function themeFrames() {
    for (const f of S.frames.values()) { try { f.contentWindow.CassettoTheme.apply(window.CassettoTheme.get()); } catch (e) { /* not loaded yet */ } }
  }
  function setTheme(t) {
    window.CassettoTheme.set(t);
    themeFrames();
    renderTheme();
  }
  function setThemeOpt(name, v) {
    window.CassettoTheme.setOpt(name, v);
    themeFrames();
  }
  function renderTheme() { const t = `Theme: ${THEMES[window.CassettoTheme.get()][0]}`; $('#btn-theme').title = t; $('#btn-theme').setAttribute('aria-label', t); }
  window.addEventListener('storage', (e) => { if (e.key === 'cassetto:theme') renderTheme(); });
  menu($('#btn-theme'), $('#menu-theme'), (box) => {
    box.append(el('div', 'mi-head', 'Theme'));
    const cur = window.CassettoTheme.get();
    for (const [t, [label, sub]] of Object.entries(BASE_THEMES)) {
      const b = mi(label, sub, () => setTheme(t));
      if (t === cur) { b.classList.add('on'); b.setAttribute('aria-current', 'true'); }
      box.append(b);
    }
    box.append(el('div', 'mi-sep'));
    if (RETRO_THEMES[cur]) {
      const b = mi(RETRO_THEMES[cur][0], 'Retro', () => {});
      b.classList.add('on'); b.setAttribute('aria-current', 'true'); box.append(b);
    }
    box.append(mi('Retro themes…', 'Nine looks from old games, computers and the early web', () => openSettings('retro')));
  });
  renderTheme();
  $('#btn-godot').addEventListener('click', () => openInfo());
  $('#btn-settings').addEventListener('click', (e) => { e.stopPropagation(); closeMenus(); openSettings(); });
  document.querySelectorAll('[data-act]').forEach((b) => b.addEventListener('click', () => ({ new: openNew, open: openPicker, import: openImportProject })[b.dataset.act]()));

  /* ---------------------------------------------------------------- dialogs */
  function openModal(build, cls) {
    if (S.settings) S.settings.close();
    const box = $('#modal-box'); box.textContent = ''; box.className = 'modal-box' + (cls ? ` ${cls}` : '');
    build(box);
    $('#modal').hidden = false;
    const f = box.querySelector('input:not([type=radio]),textarea,select'); if (f) setTimeout(() => f.focus(), 0);
  }
  function closeModal() { if (S.settings) S.settings.close(); $('#modal').hidden = true; }
  $('#modal').addEventListener('mousedown', (e) => { if (e.target === $('#modal')) closeModal(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#modal').hidden) { if (S.settings && S.settings.escape()) return; closeModal(); } });
  function head(box, title, sub) { const h = el('div', 'modal-head'); h.append(el('h2', '', title)); if (sub) h.append(el('p', '', sub)); box.append(h); }
  function field(label, control, help) { const f = el('label', 'f'); f.append(el('span', '', label), control); if (help) f.append(el('span', 'help', help)); return f; }
  function foot(box, left, right) { const f = el('div', 'modal-foot'); const l = el('div', 'l'), r = el('div', 'r'); (left || []).forEach((x) => l.append(x)); (right || []).forEach((x) => r.append(x)); f.append(l, r); box.append(f); }

  // a folder (or JSON file) picker: the system's own in the desktop window, else one drawn here
  const native = () => window.pywebview && window.pywebview.api && window.pywebview.api.pick_folder;
  function pathInput(value, kind, onPick) {
    const wrap = el('div');
    const row = el('div', 'row'); const inp = el('input', 'mono'); inp.value = value || ''; inp.spellcheck = false;
    const holder = el('div');
    const choose = btn('Choose…', 'btn', async () => {
      if (kind === 'save') {     // a file to write: the folder is chosen, the name stays
        const v = inp.value.trim(), cut = v.lastIndexOf('/');
        const dir = cut > 0 ? v.slice(0, cut) : '', fname = cut >= 0 ? v.slice(cut + 1) : v;
        const set = (path) => { inp.value = path; if (onPick) onPick(path); inp.dispatchEvent(new Event('input')); };
        if (native() && window.pywebview.api.pick_save) {
          try { const p = await window.pywebview.api.pick_save(dir, fname); if (p) set(p); return; } catch (e) { /* fall back to ours */ }
        }
        if (holder.firstChild) { holder.textContent = ''; return; }
        holder.append(picker(dir || '~', 'folder', (d) => { holder.textContent = ''; set(`${d.replace(/\/$/, '')}/${fname}`); }));
        return;
      }
      if (native()) {
        try { const p = await (kind === 'file' || kind === 'cassetto' ? window.pywebview.api.pick_file(inp.value, kind === 'cassetto' ? 'cassetto' : 'json') : window.pywebview.api.pick_folder(inp.value)); if (p) { inp.value = p; if (onPick) onPick(p); inp.dispatchEvent(new Event('input')); } return; }
        catch (e) { /* fall back to ours */ }
      }
      if (holder.firstChild) { holder.textContent = ''; return; }
      holder.append(picker(inp.value || (S.state && S.state.app.projects_dir) || '', kind, (p) => { inp.value = p; holder.textContent = ''; if (onPick) onPick(p); inp.dispatchEvent(new Event('input')); }));
    });
    row.append(inp, choose); wrap.append(row, holder);
    wrap.input = inp;
    return wrap;
  }
  function picker(start, kind, onPick) {
    const box = el('div', 'picker');
    const top = el('div', 'picker-path'); const where = el('input'); where.spellcheck = false;
    const up = btn('Up', 'btn small'); const files = kind === 'file' || kind === 'cassetto';
    const pickHere = btn(files ? 'Open' : 'Use this folder', 'btn small primary');
    top.append(up, where, pickHere);
    const list = el('div', 'picker-list');
    box.append(top, list);
    let cur = null, asked = 0, typed = 0;
    where.addEventListener('input', () => { typed += 1; });
    // Only the folder asked for last is shown. A folder that isn't there falls back to its parent as the
    // same request, so the fallback neither outruns a newer one nor overwrites a path typed meanwhile.
    async function go(path, mine = ++asked, typedBefore = typed) {
      let d;
      try { d = await api('GET', `/api/core/fs?path=${encodeURIComponent(path)}`); if (mine !== asked) return; }
      catch (e) {
        if (mine !== asked) return;
        const parent = path.replace(/\/[^/]*\/?$/, '') || '/';
        if (parent !== path) return go(parent, mine, typedBefore);
        list.textContent = ''; list.append(el('div', 'empty', e.message)); return;
      }
      cur = d;
      if (typed === typedBefore) where.value = d.path;     // a path typed meanwhile stays, for Enter to go to
      up.disabled = !d.parent; pickHere.hidden = files;
      list.textContent = '';
      for (const x of d.dirs) {
        const b = el('button'); b.type = 'button'; b.append(icon(FOLDER), document.createTextNode(x.name));
        if (x.project) b.append(el('span', 'tag p', 'Cassetto project')); else if (x.godot) b.append(el('span', 'tag', 'Godot game'));
        b.addEventListener('click', () => go(x.path));
        b.addEventListener('dblclick', () => { if (kind === 'project' && x.project) onPick(x.path); });
        list.append(b);
      }
      if (files) for (const x of (kind === 'cassetto' ? d.cassetto || [] : d.json)) { const b = el('button'); b.type = 'button'; b.append(icon(FILE), document.createTextNode(x.name)); b.addEventListener('click', () => onPick(x.path)); list.append(b); }
      if (!list.firstChild) list.append(el('div', 'empty', kind === 'file' ? 'No folders or JSON files here.' : kind === 'cassetto' ? 'No folders or .cassetto files here.' : 'No folders here.'));
      if (kind === 'project' && d.project) { pickHere.textContent = 'Open this project'; pickHere.hidden = false; }
      else if (kind === 'project') pickHere.hidden = true;
    }
    up.addEventListener('click', () => cur && cur.parent && go(cur.parent));
    where.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); go(where.value); } });
    pickHere.addEventListener('click', () => cur && onPick(cur.path));
    go(start || '~');
    return box;
  }

  async function openNew() {
    let worlds = [], games = [], found = { searched: [], stopped: '' };
    try { worlds = (await api('GET', '/api/core/plastico-worlds')).worlds; } catch (e) { /* none */ }
    try { found = await api('GET', '/api/core/games'); games = found.games; } catch (e) { /* none */ }
    const base = (S.state && S.state.app.projects_dir) || '~/Cassetto';
    openModal((box) => {
      head(box, 'New project', 'A folder for one game: its world (Plastico), its puzzles (Puzzle Charts) and its characters.');
      const body = el('div', 'modal-body'); box.append(body);
      const name = el('input'); name.placeholder = 'My game';
      body.append(field('Name', name));
      let edited = false;
      const where = pathInput(`${base}/`, 'folder');
      where.input.addEventListener('input', () => { edited = true; });
      name.addEventListener('input', () => { if (!edited) where.input.value = `${base}/${name.value.trim().replace(/[^\w .-]+/g, '-')}`; });
      body.append(field('Folder', where, 'A new, empty folder. It is made if it isn’t there.'));
      const choices = el('div', 'choices');
      const radio = (value, title, sub, more) => {
        const l = el('label', 'choice'); const r = el('input'); r.type = 'radio'; r.name = 'start'; r.value = value; if (value === 'empty') r.checked = true;
        const d = el('div'); d.append(el('b', '', title), el('small', '', sub)); if (more) { more.classList.add('more'); d.append(more); }
        l.append(r, d); choices.append(l); return r;
      };
      radio('empty', 'An empty plan', 'Sketch the world and its puzzles first. You can link a game later.');
      // the games found in the folders set in Settings › Games, to pick from; "Another folder…" for one elsewhere
      const gs = el('select');
      for (const g of games) { const o = el('option', '', `${g.name} · ${home(g.path)}`); o.value = g.path; gs.append(o); }
      const otherGame = el('option', '', 'Another folder…'); otherGame.value = ''; gs.append(otherGame);
      gs.hidden = !games.length;
      const godot = pathInput('', 'folder'); godot.hidden = !!games.length;
      const gbox = el('div'); gbox.append(gs, godot);
      const lookedIn = (found.searched || []).map(home).join(', ');
      const godotRadio = radio('godot', 'A game', `Read its scenes, exits and characters (it isn’t changed until you build). ${games.length
        ? `These are the games found in ${lookedIn}` : `No games found in ${lookedIn || 'your folders'}`}${found.stopped ? ` (${found.stopped})` : ''}: Settings › Games says where to look.`, gbox);
      const gameName = () => { const g = games.find((x) => x.path === gs.value); return g ? g.name : ''; };
      const nameFromGame = () => {   // a project named after the game, unless a name was typed
        if (name.value.trim() && !name.dataset.fromGame) return;
        const n = gameName(); if (!n) return;
        name.value = n; name.dataset.fromGame = '1';
        if (!edited) where.input.value = `${base}/${n.replace(/[^\w .-]+/g, ' ').replace(/\s+/g, ' ').trim()}`;
      };
      name.addEventListener('input', () => { delete name.dataset.fromGame; });
      gs.addEventListener('change', () => { godot.hidden = !!gs.value; godotRadio.checked = true; nameFromGame(); });
      gs.addEventListener('focus', () => { godotRadio.checked = true; });
      godotRadio.addEventListener('change', nameFromGame);
      const ws = el('select');
      for (const w of worlds) { const o = el('option', '', `${w.name} · ${w.scenes} scenes${w.charts ? ' · with puzzle charts' : ''}`); o.value = w.file; ws.append(o); }
      const other = el('option', '', 'Another world file…'); other.value = ''; ws.append(other);
      const wfile = pathInput('', 'file'); wfile.hidden = !!worlds.length;
      ws.addEventListener('change', () => { wfile.hidden = !!ws.value; });
      const wbox = el('div'); wbox.append(ws, wfile);
      radio('world', 'A Plastico world', 'Bring in a world made with Plastico on its own, with its synced puzzle charts.', wbox);
      body.append(field('Start from', choices));
      const err = el('div', 'alert bad'); err.hidden = true; body.append(err);
      const go = btn('Create', 'btn primary', async () => {
        const how = (box.querySelector('input[name=start]:checked') || {}).value;
        const start = {};
        if (how === 'godot') { const gpath = gs.value || godot.input.value.trim(); if (!gpath) { err.hidden = false; err.textContent = 'Choose the game’s folder.'; return; } start.plastico = { godot: gpath }; }
        if (how === 'world') {
          const file = ws.value || wfile.input.value.trim();
          if (!file) { err.hidden = false; err.textContent = 'Choose the world file.'; return; }
          start.plastico = { world_file: file };
          const w = worlds.find((x) => x.file === file);
          if (w && w.charts) start.puzzles = { charts_file: w.charts };   // the server looks for one next to any other file
        }
        go.disabled = true; err.hidden = true;
        await flushAll();
        try {
          await switching(async () => {
            await withLoading(() => api('POST', '/api/core/project/new', { name: name.value.trim(), path: where.input.value.trim(), start }));
            closeModal(); await loadState();
          });
          toast(`Made ${project().name}.`);
        } catch (e) { go.disabled = false; err.hidden = false; err.textContent = e.message; }
      });
      name.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
      foot(box, [], [btn('Cancel', 'btn', closeModal), go]);
    });
  }

  function openPicker() {
    openModal((box) => {
      head(box, 'Open a project', 'Find the project’s folder (it holds a cassetto.json).');
      const body = el('div', 'modal-body'); box.append(body);
      const go = (p) => { closeModal(); openProject(p); };
      if (native()) {
        body.append(el('p', '', 'Pick the folder in the window that opens.'));
        window.pywebview.api.pick_folder((S.state && S.state.app.projects_dir) || '').then((p) => { if (p) go(p); else closeModal(); }, () => {
          body.textContent = ''; body.append(picker((S.state && S.state.app.projects_dir) || '~', 'project', go));
        });
      } else body.append(picker((S.state && S.state.app.projects_dir) || '~', 'project', go));
      foot(box, [], [btn('Cancel', 'btn', closeModal)]);
    });
  }

  function openRename() {
    openModal((box) => {
      head(box, 'Rename the project', 'The folder keeps its name; the world in Plastico takes the new one.');
      const body = el('div', 'modal-body'); box.append(body);
      const name = el('input'); name.value = project().name; body.append(field('Name', name));
      const save = btn('Rename', 'btn primary', async () => {
        try { await api('POST', '/api/core/project/rename', { name: name.value }); closeModal(); await loadState(); }
        catch (e) { toast(e.message, 'bad'); }
      });
      name.addEventListener('keydown', (e) => { if (e.key === 'Enter') save.click(); });
      foot(box, [], [btn('Cancel', 'btn', closeModal), save]);
    });
  }

  function openImport() {
    openModal((box) => {
      head(box, 'Import puzzle charts', 'Paste what the Puzzle Charts page copies (⋯ → Copy as JSON), or choose a JSON file. The charts are added; nothing is replaced.');
      const body = el('div', 'modal-body'); box.append(body);
      const text = el('textarea'); text.placeholder = '{ "chart": "…", "steps": [ … ] }'; text.spellcheck = false;
      body.append(field('JSON', text));
      const file = pathInput('', 'file');
      body.append(field('Or a file', file, 'One chart, a list of charts, or a Plastico .charts.json.'));
      const go = btn('Import', 'btn primary', async () => {
        const b = text.value.trim() ? { text: text.value } : file.input.value.trim() ? { path: file.input.value.trim() } : null;
        if (!b) { toast('Paste the JSON or choose a file first.', 'bad'); return; }
        try {
          const r = await api('POST', '/api/puzzles/import', b);
          closeModal(); toast(`Imported ${r.imported.length} chart${r.imported.length === 1 ? '' : 's'}.`);
          show('puzzles', { chart: r.imported[0] });
        } catch (e) { toast(e.message, 'bad'); }
      });
      foot(box, [], [btn('Cancel', 'btn', closeModal), go]);
    });
  }

  // --- a project as one file: export the open one, import one into a new folder
  function openExport() {
    const p = project(); if (!p) return;
    const fname = `${p.name.replace(/[^\p{L}\p{N} _.-]/gu, '-').trim() || 'Project'}.cassetto`;
    const startDir = (S.state && S.state.app.downloads_dir) || '~';
    openModal((box) => {
      head(box, 'Export the project', 'The whole project (world, puzzle charts, sketches, history) in one .cassetto file. Import it on another computer, or keep it as a backup.');
      const body = el('div', 'modal-body'); box.append(body);
      const where = pathInput(`${startDir}/${fname}`, 'save');
      where.input.id = 'f-export-path';
      body.append(field('Save as', where, 'Choose… picks a folder; the file name stays as written.'));
      const go = btn('Export', 'btn primary', async () => {
        let dest = where.input.value.trim();
        if (!dest) { toast('Choose where to save it first.', 'bad'); return; }
        go.disabled = true;
        try {
          await flushAll();
          const r = await api('POST', '/api/core/project/export', { path: dest });
          closeModal(); toast(`Exported to ${home(r.file)}.`);
        } catch (e) { toast(e.message, 'bad'); go.disabled = false; }
      }); go.id = 'f-export-go';
      where.input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go.click(); });
      foot(box, [], [btn('Cancel', 'btn', closeModal), go]);
    });
  }
  function openImportProject() {
    openModal((box) => {
      head(box, 'Import a project', 'Choose a .cassetto file exported by Cassetto. It becomes a new project in a folder of its own; nothing already here is replaced.');
      const body = el('div', 'modal-body'); box.append(body);
      const file = pathInput('', 'cassetto');
      file.input.id = 'f-import-path'; file.input.placeholder = '…/My game.cassetto';
      body.append(field('File', file));
      const into = pathInput((S.state && S.state.app.projects_dir) || '', 'folder');
      into.input.id = 'f-import-into';
      body.append(field('Put it in', into, 'A new folder named after the project goes in here.'));
      const go = btn('Import', 'btn primary', async () => {
        const src = file.input.value.trim();
        if (!src) { toast('Choose the .cassetto file first.', 'bad'); return; }
        go.disabled = true;
        try {
          await flushAll();
          await switching(async () => {
            await withLoading(() => api('POST', '/api/core/project/import', { path: src, into: into.input.value.trim() }));
            closeModal(); await loadState();
          });
          toast(`Imported ${project().name}.`);
        } catch (e) { toast(e.message, 'bad'); go.disabled = false; }
      }); go.id = 'f-import-go';
      foot(box, [], [btn('Cancel', 'btn', closeModal), go]);
    });
  }

  async function openInfo() {
    const p = project(); if (!p) return;
    await loadGodot();
    openModal((box) => {
      head(box, p.name, home(p.path));
      const body = el('div', 'modal-body'); box.append(body);
      const dl = el('dl', 'info');
      const row = (k, v) => { dl.append(el('dt', '', k), el('dd', '', v)); };
      row('Folder', p.path);
      row('Project format', `cassetto.project, version ${p.version}`);
      for (const m of modules()) row(m.title, `data version ${(p.modules[m.id] || {}).version || '–'} · ${Object.entries(m.summary || {}).filter(([k, v]) => typeof v !== 'object' && k !== 'godot').map(([k, v]) => `${v} ${k}`).join(', ')}`);
      row('Cassetto', isTest() ? `${versionLabel()} (${appVersion()})` : appVersion());
      body.append(dl);
      body.append(el('h3', 'sec-h', 'How the modules share'));
      const ul = el('ul', 'caps');
      for (const i of S.state.interfaces) { const li = el('li'); li.append(el('span', 'st works', titleOf(i.owner))); const t = el('span'); t.append(el('b', '', i.name + ' '), document.createTextNode(i.doc)); li.append(t); ul.append(li); }
      body.append(ul);
      body.append(el('h3', 'sec-h', 'The game'));
      const g = S.godot || {};
      body.append(el('p', '', !g.linked ? 'Not linked. Cassetto works without a game; link one in Plastico (⋯ → World settings → Game).'
        : g.found ? `Linked to ${g.name} in ${home(g.path)}, read by ${(g.connector || {}).name || 'its connector'}${g.chosen_by === 'set' ? ' (chosen by hand)' : ''}.${g.editor_open ? ' Its editor has it open now: builds wait until it’s closed.' : ''}`
          : (g.problem || 'The linked folder is missing.')));
      const caps = el('ul', 'caps');
      const cap = (ok, text) => { const li = el('li'); li.append(el('span', `st ${ok ? 'works' : 'planned'}`, ok ? 'Works' : 'Not here'), el('span', '', text)); caps.append(li); };
      if (g.linked && g.found) {
        const rd = g.read || {};
        cap(rd.level !== 'none', `Reading: ${rd.level === 'full' ? 'all of it' : rd.level === 'partial' ? `most of it (${rd.unread_count} thing${rd.unread_count === 1 ? '' : 's'} it couldn’t read)` : 'nothing'}: ${rd.scenes || 0} scenes, ${rd.exits || 0} exits, ${rd.characters || 0} characters, ${rd.states || 0} states.`);
        cap(g.build && g.build.on, g.build && g.build.on ? `Building: ${(g.build.ops || []).join(', ').replace(/_/g, ' ')}.` : `Building: ${(g.build || {}).reason || 'no'}`);
        cap(g.smoke && g.smoke.on, g.smoke && g.smoke.on ? `The game’s test: ${g.smoke.scene}.` : `The game’s test: ${(g.smoke || {}).reason || 'none'}`);
        cap(g.puzzle_ids && g.puzzle_ids.on, g.puzzle_ids && g.puzzle_ids.on ? `Items and flags: ${g.puzzle_ids.items} items, ${g.puzzle_ids.flags} flags.` : `Items and flags: ${(g.puzzle_ids || {}).reason || 'none found'}`);
      }
      for (const c of g.planned || []) cap(false, `Planned: ${c.text}`);
      body.append(caps);
      foot(box, [], [btn('Done', 'btn primary', closeModal)]);
    });
  }

  /* ---------------------------------------------------------------- settings */
  // The suite's settings, for the person rather than the project: how it looks and which keys do what.
  // Shortcuts change at once and are kept by CassettoKeys (~/.config/cassetto/keybindings.json).
  const SVG = (d, w = 1.4) => `<svg viewBox="0 0 16 16" aria-hidden="true"><path d="${d}" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  const SI = {
    look: 'M8 2.2a5.8 5.8 0 1 0 0 11.6 5.8 5.8 0 0 0 0-11.6Z M8 2.2v11.6 M8 5h5 M8 8h5.8 M8 11h5',
    keys: 'M1.8 4.5h12.4v7H1.8z M4 6.8h.01 M6.5 6.8h.01 M9 6.8h.01 M11.5 6.8h.01 M5 9.3h6',
    search: 'M7 2.8a4.2 4.2 0 1 0 0 8.4 4.2 4.2 0 0 0 0-8.4Z M10.2 10.2l3.3 3.3',
    retro: 'M1.8 3.8h12.4v8.4H1.8z M4.6 8a1.2 1.2 0 1 0 0 .01 M11.4 8a1.2 1.2 0 1 0 0 .01 M5.8 8h4.4 M4.2 12.2l1-2h5.6l1 2',
    reset: 'M3 8a5 5 0 1 0 1.5-3.6 M3 2.8v2.4h2.4',
    plus: 'M8 3.5v9M3.5 8h9',
    lock: 'M4.5 7.2h7v6h-7z M6 7.2V5.4a2 2 0 0 1 4 0v1.8',
    close: 'M4 4l8 8M12 4l-8 8',
  };
  const THEME_LOOK = {
    editor: { p: '#1E1E1E', s: '#282828', i: '#E6E6E6', l: '#404040', a: '#4C93E6' },
    light: { p: '#E8EDF0', s: '#FAFBFC', i: '#14202A', l: '#C6D0D7', a: '#C2410C' },
    dark: { p: '#0D141A', s: '#151E26', i: '#E2E9EE', l: '#2D3B46', a: '#F08A4B' },
    oled: { p: '#000000', s: '#0A0A0A', i: '#E6E6E6', l: '#262626', a: '#F08A4B' },
    // the retro themes, as retro.css has them; f: the font their card's sample is written in
    cartridge: { p: '#1A1C2C', s: '#333C57', i: '#F4F4F4', l: '#0D0E1A', a: '#FFCD75', f: '"Press Start 2P"' },
    pocket: { p: '#8BAC0F', s: '#9BBC0F', i: '#0F380F', l: '#0F380F', a: '#306230', f: '"Silkscreen"' },
    quest: { p: '#120F1F', s: '#1C2C88', i: '#FFFFFF', l: '#E8ECF8', a: '#FFE08A', f: '"Pixelify Sans"' },
    arcade: { p: '#0A0612', s: '#140B24', i: '#ECE6FF', l: '#2DE2E6', a: '#FF3EA5', f: '"Orbitron"' },
    tape: { p: '#23201D', s: '#D4D0C8', i: '#2A2622', l: '#57504A', a: '#E8833A', f: '"Audiowide"' },
    beige: { p: '#FFFFFF', s: '#C0C0C0', i: '#000000', l: '#808080', a: '#000080', f: 'Tahoma, Verdana, sans-serif' },
    onebit: { p: '#FFFFFF', s: '#FFFFFF', i: '#000000', l: '#000000', a: '#000000', f: '"Pixelify Sans"' },
    homepage: { p: '#E6F0FF', s: '#000033', i: '#FFFF00', l: '#C0C0C0', a: '#0000EE', f: '"Comic Neue"' },
    phosphor: { p: '#0B0A07', s: '#0F0D08', i: '#FFB000', l: '#8A6A1C', a: '#FFB000', f: '"VT323"' },
  };
  const DENSITY = { compact: 'Compact, as in an editor', comfortable: 'Comfortable' };
  const PHOSPHOR = { amber: ['Amber', '#FFB000'], green: ['Green', '#33FF66'], white: ['White', '#E8EEF2'] };
  const kbdOf = (c, cls) => { const s = el('span', cls || 'keycap'); for (const p of K.parts(c)) s.append(el('kbd', '', K.show(p))); return s; };

  function openSettings(pane) {
    if (S.settings) { S.settings.go(pane || S.settings.pane); return; }
    closeMenus();
    const ST = {
      pane: pane || lsGet('cassetto:settings-pane') || 'keys',
      q: '', find: null, scope: 'all',
      rec: null,        // {id, i}: the key being recorded; i = -1 adds one
      held: [],
      pending: null,    // {id, i, chord, others}: keys another action has, waiting for an answer
      note: null,       // {id, kind, text}
      flash: null, arm: false, armTimer: 0, file: '',
    };
    let paneBox = null, navBtns = {};
    openModal((box) => {
      const wrap = el('div', 'set'); box.append(wrap);
      const nav = el('nav', 'set-nav'); nav.setAttribute('aria-label', 'Settings');
      nav.append(el('h2', 'set-title', 'Settings'));
      const tab = (id, label, ic) => {
        const b = btn('', 'set-tab', () => go(id)); b.dataset.pane = id; b.innerHTML = SVG(ic); b.append(el('span', '', label));
        b.append(el('span', 'set-badge')); navBtns[id] = b; nav.append(b);
      };
      tab('look', 'Appearance', SI.look);
      tab('retro', 'Retro themes', SI.retro);
      tab('keys', 'Keyboard shortcuts', SI.keys);
      tab('games', 'Games', SI.search);
      const nf = el('div', 'set-nav-foot', `Cassetto ${versionLabel()}`); nf.title = appVersion(); nav.append(nf);
      paneBox = el('section', 'set-pane'); wrap.append(nav, paneBox);
      const x = btn('', 'set-close', closeModal, 'Close (Esc)'); x.innerHTML = SVG(SI.close, 1.6); x.setAttribute('aria-label', 'Close'); wrap.append(x);
    }, 'settings');
    box().setAttribute('aria-label', 'Settings');
    api('GET', '/api/core/settings/keys').then((d) => { ST.file = d.file || ''; const f = $('#kb-file'); if (f) f.textContent = home(ST.file); }).catch(() => {});

    function box() { return $('#modal-box'); }
    function go(id) {
      stopRec(); ST.pending = null; ST.note = null;
      ST.pane = ['look', 'retro', 'games'].includes(id) ? id : 'keys'; lsSet('cassetto:settings-pane', ST.pane);
      buildPane();
    }
    function navState() {
      for (const [id, b] of Object.entries(navBtns)) b.setAttribute('aria-current', String(ST.pane === id));
      const n = K.changes(), bd = navBtns.keys.querySelector('.set-badge');
      bd.textContent = n ? String(n) : ''; bd.hidden = !n; bd.title = n ? `${n} changed from the defaults` : '';
      navBtns.look.querySelector('.set-badge').hidden = true;
      navBtns.retro.querySelector('.set-badge').hidden = true;
      navBtns.games.querySelector('.set-badge').hidden = true;
    }
    function paneHead(title, sub) { const h = el('header', 'set-head'); h.append(el('h3', '', title), el('p', '', sub)); return h; }

    /* --- appearance */
    function buildLook() {
      paneBox.append(paneHead('Appearance', 'How Cassetto looks, in every module. It changes at once.'));
      const body = el('div', 'set-body');
      body.append(el('h4', 'set-sec', 'Theme'));
      const grid = el('div', 'theme-grid'); grid.setAttribute('role', 'radiogroup'); grid.setAttribute('aria-label', 'Theme');
      const cur = window.CassettoTheme.get();
      for (const [t, [label, sub]] of Object.entries(BASE_THEMES)) {
        grid.append(themeCard(t, label, sub || (t === 'light' ? 'Ink on paper' : 'Easy on the eyes at night'), cur));
      }
      body.append(grid);
      const more = el('div', 'set-retro-link');
      const now = RETRO_THEMES[cur] ? `Now: ${RETRO_THEMES[cur][0]}, a retro theme. ` : '';
      more.append(el('span', '', `${now}Nine more looks, from old games, computers and the early web.`), btn('Retro themes…', 'btn small', () => go('retro')));
      body.append(more);
      // the density: how big the controls, rows and bands are, in every theme (tokens.css)
      body.append(el('h4', 'set-sec', 'Density'));
      const dseg = el('div', 'set-seg'); dseg.setAttribute('role', 'radiogroup'); dseg.setAttribute('aria-label', 'Density');
      const dn = window.CassettoTheme.opt('density');
      for (const [v, label] of Object.entries(DENSITY)) {
        const b = btn('', 'set-seg-btn', () => { setThemeOpt('density', v); buildPane(); });
        b.dataset.density = v;
        b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(v === dn));
        b.append(el('span', '', label));
        dseg.append(b);
      }
      body.append(dseg);
      body.append(el('h4', 'set-sec', 'Hints'));
      const lab = el('label', 'set-switch');
      const cb = el('input'); cb.type = 'checkbox'; cb.checked = lsGet('cassetto:tabkeys') === 'on';
      cb.addEventListener('change', () => { lsSet('cassetto:tabkeys', cb.checked ? 'on' : 'off'); renderTabs(); });
      const t = el('span'); t.append(el('b', '', 'Show the keys on the module tabs'), el('small', '', 'The shortcut that opens each module, next to its name at the top.'));
      lab.append(cb, el('span', 'sw'), t);
      body.append(lab);
      paneBox.append(body);
      setTimeout(() => { const on = grid.querySelector('[aria-checked="true"]'); if (on) on.focus({ preventScroll: true }); }, 0);
    }
    // a theme as a card: a small picture of the suite in its colours (and, for a retro theme, its font)
    function themeCard(t, label, sub, cur) {
      const b = btn('', 'theme-card', () => { setTheme(t); buildPane(); });
      b.dataset.theme = t;
      b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(t === cur));
      const pv = el('span', 'theme-pv' + (t === 'system' ? ' split' : ''));
      for (const look of t === 'system' ? [THEME_LOOK.light, THEME_LOOK.dark] : [THEME_LOOK[t]]) {
        const w = el('span', 'pv');
        w.style.cssText = `--p:${look.p};--s:${look.s};--i:${look.i};--l:${look.l};--a:${look.a}`;
        w.innerHTML = '<span class="pv-bar"><i></i><i></i><i></i></span><span class="pv-side"></span><span class="pv-card"><b></b><i></i><i></i></span>';
        if (look.f) { const s = el('span', 'pv-font', 'Aa'); s.style.fontFamily = look.f; w.append(s); }
        pv.append(w);
      }
      const txt = el('span', 'theme-txt'); txt.append(el('b', '', label)); txt.append(el('small', '', sub));
      b.append(pv, txt);
      return b;
    }

    /* --- the retro themes and their options */
    function buildRetro() {
      paneBox.append(paneHead('Retro themes', 'Nine looks from old games, computers and the early web, for the whole suite. A theme in Appearance takes you back.'));
      const body = el('div', 'set-body');
      body.append(el('h4', 'set-sec', 'Theme'));
      const grid = el('div', 'theme-grid'); grid.setAttribute('role', 'radiogroup'); grid.setAttribute('aria-label', 'Retro theme');
      const cur = window.CassettoTheme.get();
      for (const [t, [label, sub]] of Object.entries(RETRO_THEMES)) grid.append(themeCard(t, label, sub, cur));
      body.append(grid);

      body.append(el('h4', 'set-sec', 'Options'));
      const sw = (name, title, sub) => {
        const lab = el('label', 'set-switch');
        const cb = el('input'); cb.type = 'checkbox'; cb.checked = window.CassettoTheme.opt(name) === 'on'; cb.dataset.opt = name;
        cb.addEventListener('change', () => setThemeOpt(name, cb.checked ? 'on' : 'off'));
        const t = el('span'); t.append(el('b', '', title), el('small', '', sub));
        lab.append(cb, el('span', 'sw'), t);
        return lab;
      };
      const opts = el('div', 'set-opts');
      opts.append(sw('fonts', 'Retro fonts', 'Pixel, typewriter and terminal fonts. Off keeps each theme’s colours and shapes with Cassetto’s usual fonts, easier to read for long.'));
      opts.append(sw('effects', 'Screen effects', 'Scanlines, glow, the LCD’s dots and dither, in the themes that have them.'));
      body.append(opts);

      body.append(el('h4', 'set-sec', 'Phosphor’s colour'));
      const seg = el('div', 'set-seg'); seg.setAttribute('role', 'radiogroup'); seg.setAttribute('aria-label', 'Phosphor’s colour');
      const ph = window.CassettoTheme.opt('phosphor');
      for (const [v, [label, c]] of Object.entries(PHOSPHOR)) {
        const b = btn('', 'set-seg-btn', () => { setThemeOpt('phosphor', v); buildPane(); });
        b.dataset.phosphor = v;
        b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(v === ph));
        const dot = el('span', 'set-seg-dot'); dot.style.background = c;
        b.append(dot, el('span', '', label));
        seg.append(b);
      }
      body.append(seg);
      paneBox.append(body);
      setTimeout(() => { const on = grid.querySelector('[aria-checked="true"]'); if (on) on.focus({ preventScroll: true }); }, 0);
    }

    /* --- keyboard shortcuts */
    let listBox = null, search = null, findBtn = null, segBox = null, resetAllBtn = null;
    function buildKeys() {
      paneBox.append(paneHead('Keyboard shortcuts', 'Click a shortcut to give it new keys. An action can have more than one, or none. Changes work at once, in every module.'));
      const tools = el('div', 'kb-tools');
      const sw = el('div', 'kb-search');
      const si = el('span', 'kb-search-ic'); si.innerHTML = SVG(SI.search, 1.5);
      search = el('input'); search.type = 'search'; search.placeholder = 'Search actions or keys'; search.value = ST.find ? K.text(ST.find) : ST.q; search.spellcheck = false;
      search.setAttribute('aria-label', 'Search the shortcuts');
      search.addEventListener('input', () => { ST.q = search.value; ST.find = null; findBtn.setAttribute('aria-pressed', 'false'); renderList(); });
      search.addEventListener('keydown', (e) => {
        if (findBtn.getAttribute('aria-pressed') === 'true') {
          if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); setFind(false); return; }
          const c = K.chord(e); if (!c) return;
          e.preventDefault(); e.stopPropagation();
          ST.find = c; ST.q = ''; search.value = K.text(c); findBtn.setAttribute('aria-pressed', 'false'); search.classList.remove('listening');
          search.placeholder = 'Search actions or keys'; renderList();
        } else if (e.key === 'Escape' && search.value) { e.preventDefault(); e.stopPropagation(); search.value = ''; ST.q = ''; ST.find = null; renderList(); }
      }, true);
      findBtn = btn('', 'kb-find', () => setFind(findBtn.getAttribute('aria-pressed') !== 'true'), 'Find by pressing the keys');
      findBtn.innerHTML = SVG(SI.keys, 1.3); findBtn.append(el('span', '', 'Press keys')); findBtn.setAttribute('aria-pressed', 'false');
      sw.append(si, search, findBtn);
      segBox = el('div', 'kb-seg'); segBox.setAttribute('role', 'tablist'); segBox.setAttribute('aria-label', 'Where the keys work');
      tools.append(sw, segBox);
      listBox = el('div', 'set-body kb-list');
      const foot = el('footer', 'set-foot');
      const where = el('div', 'kb-where'); where.append(document.createTextNode('Kept in '), Object.assign(el('code', '', home(ST.file) || '~/.config/cassetto/keybindings.json'), { id: 'kb-file' }));
      resetAllBtn = btn('Reset all', 'btn small', resetAll);
      const r = el('div', 'r'); r.append(resetAllBtn, btn('Done', 'btn small primary', closeModal));
      foot.append(where, r);
      paneBox.append(tools, listBox, foot);
      renderList();
      setTimeout(() => { if (search && document.activeElement === document.body) search.focus(); }, 0);
    }
    function setFind(on) {
      findBtn.setAttribute('aria-pressed', String(on));
      search.classList.toggle('listening', on);
      search.placeholder = on ? 'Press the keys to look for…' : 'Search actions or keys';
      if (on) { search.value = ''; ST.q = ''; ST.find = null; renderList(); }
      search.focus();
    }
    function resetAll() {
      const n = K.changes(); if (!n) return;
      if (!ST.arm) {
        ST.arm = true; resetAllBtn.textContent = `Reset ${n} change${n === 1 ? '' : 's'}?`; resetAllBtn.classList.add('danger', 'armed');
        clearTimeout(ST.armTimer); ST.armTimer = setTimeout(() => { ST.arm = false; renderFoot(); }, 3500);
        return;
      }
      ST.arm = false; clearTimeout(ST.armTimer); stopRec(); ST.pending = null; ST.note = null;
      K.resetAll(); toast('Every shortcut is back to its default.');
    }
    function renderFoot() {
      if (!resetAllBtn) return;
      const n = K.changes();
      resetAllBtn.disabled = !n;
      if (!ST.arm) { resetAllBtn.textContent = 'Reset all'; resetAllBtn.classList.remove('danger', 'armed'); }
      resetAllBtn.title = n ? 'Put every shortcut back to its default' : 'Every shortcut has its default keys';
    }
    function matches(a) {
      if (ST.scope === 'changed' && !a.changed) return false;
      if (ST.scope !== 'all' && ST.scope !== 'changed' && a.scope !== ST.scope) return false;
      if (ST.find) return a.keys.includes(ST.find);
      const q = ST.q.trim().toLowerCase(); if (!q) return true;
      const sc = K.scopes.find((s) => s.id === a.scope);
      const hay = [a.label, a.sub, a.group, sc && sc.title, ...a.keys.map((c) => K.text(c)), ...a.keys].join(' ').toLowerCase();
      return q.split(/\s+/).every((w) => hay.includes(w));
    }
    function renderSeg() {
      segBox.textContent = '';
      const n = K.changes();
      if (ST.scope === 'changed' && !n) ST.scope = 'all';
      const opts = [['all', 'All'], ...K.scopes.map((s) => [s.id, s.title]), ...(n ? [['changed', `Changed · ${n}`]] : [])];
      for (const [id, label] of opts) {
        const b = btn(label, 'kb-seg-b', () => { ST.scope = id; renderList(); });
        b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', String(ST.scope === id));
        if (id === 'changed') b.classList.add('chg');
        segBox.append(b);
      }
    }
    function renderList() {
      if (!listBox) return;
      navState(); renderSeg(); renderFoot();
      const keepScroll = listBox.scrollTop;
      const focusKey = document.activeElement && listBox.contains(document.activeElement) ? document.activeElement.dataset.f : null;
      listBox.textContent = '';
      const all = K.actions();
      let shown = 0;
      for (const sc of K.scopes) {
        const acts = all.filter((a) => a.scope === sc.id && matches(a));
        const fixed = ST.find || ST.scope === 'changed' || (ST.scope !== 'all' && ST.scope !== sc.id) ? [] : K.fixed.filter((f) => f.scope === sc.id && (!ST.q.trim() || `${f.label} ${f.keys.join(' ')}`.toLowerCase().includes(ST.q.trim().toLowerCase())));
        if (!acts.length && !fixed.length) continue;
        shown += acts.length;
        const sec = el('section', 'kb-sec');
        const h = el('header', 'kb-sec-h'); h.append(el('h4', '', sc.title), el('span', '', sc.sub)); sec.append(h);
        let group = null;
        for (const a of acts) {
          if (a.group !== group) { group = a.group; if (group) sec.append(el('div', 'kb-group', group)); }
          sec.append(row(a));
        }
        if (fixed.length) {
          sec.append(el('div', 'kb-group', 'Fixed'));
          for (const f of fixed) {
            const r = el('div', 'kb-row fixed');
            const nm = el('div', 'kb-name'); const lk = el('span', 'kb-lock'); lk.innerHTML = SVG(SI.lock, 1.3); lk.title = 'This one can’t be changed';
            nm.append(el('span', 'kb-label', f.label), lk);
            const ks = el('div', 'kb-keys'); for (const c of f.keys) ks.append(kbdOf(c, 'keycap static'));
            r.append(nm, ks); sec.append(r);
          }
        }
        listBox.append(sec);
      }
      if (!listBox.firstChild) {
        const e = el('div', 'kb-empty');
        e.append(el('b', '', ST.find ? `Nothing uses ${K.text(ST.find)}` : ST.scope === 'changed' ? 'Nothing is changed' : `No shortcut matches “${ST.q.trim()}”`));
        e.append(el('span', '', ST.find ? 'That key is free: click a shortcut to give it to an action.' : 'Try other words, or look in All.'));
        e.append(btn('Clear the search', 'btn small', () => { ST.q = ''; ST.find = null; ST.scope = 'all'; search.value = ''; renderList(); search.focus(); }));
        listBox.append(e);
      }
      listBox.scrollTop = keepScroll;
      if (focusKey) { const f = listBox.querySelector(`[data-f="${CSS.escape(focusKey)}"]`); if (f) f.focus({ preventScroll: true }); }
      if (ST.flash) { const fl = ST.flash; setTimeout(() => { if (ST.flash === fl) ST.flash = null; }, 900); }
    }
    function row(a) {
      const r = el('div', 'kb-row' + (a.changed ? ' changed' : '') + (ST.flash === a.id ? ' flash' : '') + (ST.rec && ST.rec.id === a.id ? ' recording' : ''));
      r.dataset.id = a.id;
      const nm = el('div', 'kb-name');
      nm.append(el('span', 'kb-label', a.label));
      if (a.sub) nm.append(el('span', 'kb-sub', a.sub));
      const ks = el('div', 'kb-keys');
      const P = ST.pending && ST.pending.id === a.id ? ST.pending : null;
      a.keys.forEach((c, i) => {
        if (ST.rec && ST.rec.id === a.id && ST.rec.i === i) ks.append(recChip());
        else if (P && P.i === i) ks.append(kbdOf(P.chord, 'keycap pending'));
        else ks.append(chip(a, c, i));
      });
      if (ST.rec && ST.rec.id === a.id && ST.rec.i === -1) ks.append(recChip());
      else if (P && P.i === -1) ks.append(kbdOf(P.chord, 'keycap pending'));
      else if (!a.keys.length) {
        const b = btn('', 'kc-empty', () => startRec(a.id, -1), 'Give this action keys'); b.dataset.f = `${a.id}|add`;
        b.textContent = 'Not set'; ks.append(b);
      } else if (a.keys.length < 4) {
        const b = btn('', 'kc-add', () => startRec(a.id, -1), 'Add another key for this'); b.dataset.f = `${a.id}|add`;
        b.innerHTML = SVG(SI.plus, 1.6); b.setAttribute('aria-label', `Add another key for ${a.label}`); ks.append(b);
      }
      const rs = btn('', 'kc-reset', () => { stopRec(); ST.pending = null; ST.note = null; ST.flash = a.id; K.reset(a.id); }, `Back to the default: ${K.action(a.id).defaults.map(K.text).join(', ') || 'no keys'}`);
      rs.innerHTML = SVG(SI.reset, 1.5); rs.setAttribute('aria-label', `Reset ${a.label}`); rs.dataset.f = `${a.id}|reset`;
      if (!a.changed) { rs.classList.add('off'); rs.tabIndex = -1; rs.setAttribute('aria-hidden', 'true'); }
      ks.append(rs);
      r.append(nm, ks);
      if (P) r.append(conflictNote(a, P));
      else if (ST.rec && ST.rec.id === a.id) r.append(note(ST.note && ST.note.id === a.id ? ST.note : { kind: 'info', text: ST.rec.i === -1 ? 'Press the keys to add. Esc cancels.' : 'Press the new keys. Esc cancels.' }));
      else if (ST.note && ST.note.id === a.id) r.append(note(ST.note));
      return r;
    }
    function chip(a, c, i) {
      const w = el('span', 'kc' + (K.browserKeeps(c) && !native() ? ' warn' : ''));
      const main = btn('', 'kc-main', () => startRec(a.id, i), `Change ${K.text(c)}`);
      main.append(kbdOf(c)); main.dataset.f = `${a.id}|${i}`;
      const x = btn('', 'kc-x', () => { stopRec(); ST.pending = null; ST.note = null; ST.flash = a.id; K.set(a.id, a.keys.filter((k) => k !== c)); }, `Remove ${K.text(c)}`);
      x.innerHTML = SVG(SI.close, 1.7); x.setAttribute('aria-label', `Remove ${K.text(c)} from ${a.label}`); x.dataset.f = `${a.id}|x${i}`;
      w.append(main, x); return w;
    }
    function recChip() {
      const s = el('span', 'keycap rec'); s.setAttribute('aria-live', 'polite');
      for (const p of ST.held) s.append(el('kbd', '', K.show(p)));
      s.append(el('kbd', 'wait', ST.held.length ? '…' : 'Press keys'));
      return s;
    }
    function note(n) { const d = el('div', `kb-note ${n.kind || 'info'}`); d.append(el('span', '', n.text)); return d; }
    function conflictNote(a, P) {
      const d = el('div', 'kb-note warn');
      const names = P.others.map((id) => { const o = K.action(id); const sc = K.scopes.find((s) => s.id === o.scope); return `“${o.label}”${o.scope !== a.scope ? ` (${sc ? sc.title : o.scope})` : ''}`; });
      const t = el('span'); t.append(kbdOf(P.chord, 'keycap inline'), document.createTextNode(` already does ${names.join(' and ')}.`));
      const yes = btn('Use it here', 'btn small primary', () => {
        for (const id of P.others) K.set(id, K.keys(id).filter((k) => k !== P.chord));
        const moved = names.join(' and ');
        ST.pending = null; apply(a.id, P.i, P.chord, `Moved from ${moved}${P.others.every((id) => !K.keys(id).length) ? ', which has no keys now' : ''}.`);
      });
      yes.dataset.f = `${a.id}|yes`;
      const no = btn('Keep it there', 'btn small', () => { ST.pending = null; ST.note = null; renderList(); focusRow(a.id); });
      const b = el('span', 'kb-note-b'); b.append(no, yes);
      d.append(t, b);
      setTimeout(() => yes.focus({ preventScroll: true }), 0);
      return d;
    }
    function focusRow(id) { const f = listBox && listBox.querySelector(`.kb-row[data-id="${CSS.escape(id)}"] .kc-main, .kb-row[data-id="${CSS.escape(id)}"] .kc-empty`); if (f) f.focus({ preventScroll: true }); }

    // recording: every key goes to the recorder until a whole chord is pressed, or Esc
    function startRec(id, i) {
      stopRec(true);
      ST.pending = null; ST.note = null; ST.rec = { id, i }; ST.held = []; S.recording = true;
      window.addEventListener('keydown', onRecKey, true);
      window.addEventListener('keyup', onRecUp, true);
      box().addEventListener('pointerdown', onRecOutside, true);
      renderList();
      const r = listBox.querySelector(`.kb-row[data-id="${CSS.escape(id)}"]`); if (r) r.scrollIntoView({ block: 'nearest' });
      const rc = listBox.querySelector('.keycap.rec'); if (rc) { rc.tabIndex = -1; rc.focus({ preventScroll: true }); }
    }
    function stopRec(quiet) {
      if (!ST.rec) return;
      const id = ST.rec.id;
      ST.rec = null; ST.held = []; S.recording = false;
      window.removeEventListener('keydown', onRecKey, true);
      window.removeEventListener('keyup', onRecUp, true);
      const b = box(); if (b) b.removeEventListener('pointerdown', onRecOutside, true);
      if (!quiet) { renderList(); focusRow(id); }
    }
    function onRecOutside(e) { if (!e.target.closest('.keycap.rec')) { ST.note = null; stopRec(); } }
    function onRecUp(e) {
      if (!ST.rec) return;
      e.preventDefault(); e.stopImmediatePropagation();
      const h = []; if (e.ctrlKey || e.metaKey) h.push('Ctrl'); if (e.altKey) h.push('Alt'); if (e.shiftKey) h.push('Shift');
      if (h.join() !== ST.held.join()) { ST.held = h; paintRec(); }
    }
    function onRecKey(e) {
      if (!ST.rec) return;
      e.preventDefault(); e.stopImmediatePropagation();
      if (e.key === 'Escape' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey) { ST.note = null; stopRec(); return; }
      const c = K.chord(e);
      if (!c) { ST.held = K.held(e); paintRec(); return; }
      const { id, i } = ST.rec;
      const why = K.problem(c, id);
      if (why) { ST.note = { id, kind: 'bad', text: why }; ST.held = []; renderList(); const rc = listBox.querySelector('.keycap.rec'); if (rc) { rc.tabIndex = -1; rc.focus({ preventScroll: true }); } return; }
      stopRec(true);
      const now = K.keys(id);
      if (now.includes(c)) { ST.note = { id, kind: 'info', text: `${K.text(c)} already does this.` }; renderList(); focusRow(id); return; }
      const others = K.conflicts(c, id);
      if (others.length) { ST.pending = { id, i, chord: c, others }; ST.note = null; renderList(); return; }
      apply(id, i, c);
    }
    function paintRec() {
      const old = listBox && listBox.querySelector('.keycap.rec'); if (!old) return;
      const n = recChip(); n.tabIndex = -1; old.replaceWith(n); n.focus({ preventScroll: true });
    }
    function apply(id, i, c, msg) {
      let list = K.keys(id);
      if (i >= 0 && i < list.length) list[i] = c; else list.push(c);
      list = [...new Set(list)];
      ST.flash = id;
      const browser = K.browserKeeps(c) && !native();
      ST.note = msg ? { id, kind: 'info', text: msg }
        : browser ? { id, kind: 'warn', text: `A browser window may keep ${K.text(c)} for itself. It works in Cassetto’s own window.` } : null;
      K.set(id, list);      // renders again through onChange
      focusRow(id);
      if (ST.note) { const n = ST.note; setTimeout(() => { if (ST.note === n) { ST.note = null; renderList(); } }, 6000); }
    }

    function buildPane() {
      paneBox.textContent = ''; listBox = null; search = null; resetAllBtn = null;
      navState();
      if (ST.pane === 'look') buildLook(); else if (ST.pane === 'retro') buildRetro(); else if (ST.pane === 'games') buildGames(); else buildKeys();
    }
    /* --- where "start from a game" looks */
    async function buildGames() {
      paneBox.append(paneHead('Games', 'Where New project › A game looks for games on this computer: these folders and a few levels down (hidden folders and very big ones are skipped).'));
      const body = el('div', 'set-body'); paneBox.append(body);
      let cur = { folders: ['~'], depth: 3 };
      try { cur = await api('GET', '/api/core/game-search'); } catch (e) { /* defaults */ }
      const ta = el('textarea', 'mono'); ta.rows = 5; ta.value = cur.folders.join('\n'); ta.setAttribute('aria-label', 'Folders, one a line');
      const dep = el('input'); dep.type = 'number'; dep.min = '1'; dep.max = '6'; dep.value = String(cur.depth);
      const msg = el('p', 'set-note');
      const save = btn('Save', 'btn primary', async () => {
        try {
          const r = await api('PUT', '/api/core/game-search', { folders: ta.value.split('\n').map((x) => x.trim()).filter(Boolean), depth: parseInt(dep.value, 10) || 0 });
          ta.value = r.folders.join('\n'); dep.value = String(r.depth); msg.textContent = 'Saved.';
          const f = await api('GET', '/api/core/games'); msg.textContent = `Saved. ${f.games.length} game${f.games.length === 1 ? '' : 's'} found${f.stopped ? ` (${f.stopped})` : ''}.`;
        } catch (e) { msg.textContent = e.message; }
      });
      body.append(el('h4', 'set-sec', 'Folders, one a line'), ta, el('h4', 'set-sec', 'Levels down'), dep, save, msg);
    }
    S.settings = {
      get pane() { return ST.pane; },
      go,
      render: () => { if (ST.pane === 'keys') renderList(); else navState(); },
      escape: () => {       // Esc says "keep it there" to an open question before it closes the dialog
        if (!ST.pending) return false;
        const id = ST.pending.id; ST.pending = null; ST.note = null; renderList(); focusRow(id); return true;
      },
      close: () => { stopRec(true); clearTimeout(ST.armTimer); S.settings = null; },
    };
    buildPane();
  }
  $('#modal').addEventListener('keydown', (e) => {      // keep Tab inside the settings dialog
    if (!S.settings || e.key !== 'Tab') return;
    const f = [...$('#modal-box').querySelectorAll('button:not([disabled]):not([tabindex="-1"]),input,select,textarea,[tabindex="0"]')].filter((x) => x.offsetParent !== null);
    if (!f.length) return;
    const i = f.indexOf(document.activeElement);
    if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); }
  });

  /* ---------------------------------------------------------------- start */
  (async function boot() {
    for (let i = 0; ; i++) {
      try { await loadState(); break; }
      catch (e) { S.down = true; renderStatus(); $('#welcome').hidden = false; await sleep(Math.min(5000, 500 + i * 500)); }
    }
    S.down = false; renderStatus();
    poll();
  })();
})();
