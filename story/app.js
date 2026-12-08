/* Story: the game's conversations and its state, tied into the world, the puzzle charts and the cast.
 *
 *   Conversations  one conversation as a graph of cards (lines, choices, branches, hubs, jumps, ends) beside an inspector:
 *                  who speaks (the cast), what each line needs and does (Cassetto's condition language, checked
 *                  as you type), the puzzle steps that are this line
 *   Screenplay     the same conversation written as a script, editable both ways
 *   Game state     every flag, item and variable, with what sets and reads it (lines, locks, steps, the game)
 *   Play           the whole game played through: walk the world, talk, choose, do steps, watch the state change;
 *                  a run can be kept as a journey, replayed after every edit
 *
 * The conversations a linked game already has (its dialogue files, read by its connector) come in with "From the
 * game…" (POST /api/story/import); an imported one says which file it is, and can be read again from it.
 * The way to a conversation is this page's picker (and the project tree). Saving: a conversation saves itself a
 * moment after each change (PUT /api/story/conversations/<id>), the game state likewise (PUT /api/story/state).
 */
import { analyze } from '/shared/expr.js';
import { createGraph } from '/shared/graph.js';
import { toScript, fromScript } from './script.js';

const CS = window.cassetto;
const K = window.CassettoKeys;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function btn(label, cls, onClick, title) { const b = el('button', cls || 'btn', label); b.type = 'button'; if (onClick) b.addEventListener('click', onClick); if (title) b.title = title; return b; }
const NS = 'http://www.w3.org/2000/svg';
function icon(d, w = 1.4) { const s = document.createElementNS(NS, 'svg'); s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('aria-hidden', 'true'); s.innerHTML = `<path d="${d}" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`; return s; }
const IC = {
  step: 'M2.5 3h4v3h-4z M9.5 3h4v3h-4z M6 11h4v3H6z M4.5 6v2.5h7V6 M8 8.5V11',
  plus: 'M8 3.5v9M3.5 8h9', x: 'M4 4l8 8M12 4l-8 8', fit: 'M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10',
  arrange: 'M3 3h4v3H3zM9 10h4v3H9zM5 6v2.5h6V10', scene: 'M2 5.5 8 2.5l6 3v5l-6 3-6-3z M2 5.5l6 3 6-3M8 8.5v5',
  back: 'M6.5 4 3 7.5 6.5 11M3.5 7.5h7a3 3 0 0 1 0 6H9', restart: 'M3 8a5 5 0 1 0 1.5-3.5M3 2.5v3h3',
};
const plural = (n, w, ws) => `${n} ${n === 1 ? w : (ws || w + 's')}`;
const lsGet = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } };
const api = (m, p, b) => CS.api(m, p, b);
const clone = (x) => JSON.parse(JSON.stringify(x));
const KINDS = [['line', 'Line'], ['choice', 'Choice'], ['branch', 'Branch'], ['hub', 'Hub'], ['jump', 'Jump'], ['end', 'End']];
const FLOWS = new Set(['line', 'hub', 'branch', 'jump']);     // the cards with a next of their own (a dot under them)
const WAY = () => ({ text: '', if: '', do: '', next: '' });
const KIND_NAME = Object.fromEntries(KINDS);
const COLORS = ['a0', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7'];
const STATUSES = [['idea', 'Idea'], ['written', 'Written'], ['built', 'In game']];
const ID_BARE = /^[\p{L}_][\p{L}\p{M}\p{Nd}_.]*$/u;
const KEYWORDS = new Set(['and', 'or', 'not', 'true', 'false']);
const asId = (id) => (ID_BARE.test(id) && !id.endsWith('.') && !KEYWORDS.has(id) ? id : `\`${id}\``);

/* ------------------------------------------------------------------ state */
const pid = () => { const p = CS.project && CS.project(); return p ? p.id : 'solo'; };
const S = {
  D: null, view: lsGet('story:view') || 'talk', conv: lsGet(`story:conv:${pid()}`) || '', sel: null,
  dirty: new Map(), timers: new Map(), inflight: new Set(), loading: null, reloadTimer: 0,
  reg: null, regTimer: 0, regDirty: false, stateFilter: { q: '', kind: '' }, focusVar: '',
  g: null, talkBuilt: false, fitNext: true, scriptConv: '', scriptTimer: 0,
  play: null, journeys: null, armed: '',
  hist: [], fwd: [],     // undo and redo: [{conv, before, after, label, key, t}], the conversations as they were and became
};
const convs = () => (S.D ? S.D.conversations : []);
const convById = (id) => convs().find((c) => c.id === id) || null;
const cur = () => convById(S.conv);
const nodeOf = (c, id) => (c ? c.nodes.find((n) => n.id === id) : null) || null;
const castOf = () => (S.D ? S.D.cast : []);
const castName = (id) => { if (!id) return 'No one'; const c = castOf().find((x) => x.id === id); return c ? firstName(c.name) : id; };
const firstName = (n) => String(n || '').split(',')[0].trim();
const colorOf = (id) => { const c = castOf().find((x) => x.id === id); const k = c && c.color; if (COLORS.includes(k)) return `var(--${k})`; let h = 0; for (const ch of String(id)) h = (h * 31 + ch.codePointAt(0)) >>> 0; return `var(--${COLORS[h % 7]})`; };
const W = () => (S.D && S.D.world) || null;
const sceneName = (id) => { const s = W() && W().scenes.find((x) => x[0] === id); return s ? s[1] : id; };
const actName = (a) => { const x = W() && W().acts.find((q) => q[0] === String(a)); return x ? `Act ${x[0]}${x[1] ? ' · ' + x[1] : ''}` : `Act ${a}`; };
const statesOf = (a) => (W() ? (a ? W().states[String(a)] || [] : W().groups.flatMap((g) => g.states)) : []);
const stateName = (st) => { for (const g of (W() || {}).groups || []) for (const s of g.states) if (s[0] === st) return s[1]; return st; };
function ctx() {
  const vars = {}; for (const v of (S.reg || (S.D ? S.D.registry.vars : []))) vars[v.id] = v;
  const conversations = {}; for (const c of convs()) conversations[c.id] = c.nodes.map((n) => n.id);
  return { ...(S.D ? S.D.ctx : {}), vars, conversations };
}
function hereThen(c) {
  if (!W() || !c.scene) return null;
  const per = (W().people_at || {})[c.scene] || {};
  const keys = c.when ? [c.when, 'any'] : Object.keys(per);
  return new Set(keys.flatMap((k) => per[k] || []));
}

/* ------------------------------------------------------------------ messages */
let toastTimer = 0;
function toast(msg, kind, action) {
  const t = $('#toast'); t.textContent = ''; t.className = `toast ${kind || ''}`;
  t.append(el('span', '', msg));
  if (action) t.append(btn(action.label, '', () => { t.hidden = true; action.run(); }));
  t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, kind === 'bad' ? 9000 : 4500);
}
function status(state, text) { if (CS.status) CS.status(state, text); }
/** A small dialog: fields [{id, label, value, type, options, hint}], resolves with the values or null. */
function ask(title, text, fields, okLabel, check) {
  return new Promise((resolve) => {
    const m = $('#modal'), box = $('#modal-box'); box.textContent = '';
    box.append(el('h2', '', title)); if (text) box.append(el('p', '', text));
    const ins = {};
    for (const f of fields) {
      const l = el('label', 'f'); l.append(el('span', '', f.label));
      let i;
      if (f.options) { i = el('select', 'txt'); for (const [v, t] of f.options) { const o = el('option', '', t); o.value = v; i.append(o); } i.value = f.value || ''; }
      else { i = el('input', 'txt'); i.value = f.value || ''; if (f.placeholder) i.placeholder = f.placeholder; }
      if (f.mono) i.classList.add('expr');
      if (f.onChange) i.addEventListener('change', () => f.onChange(i, ins));
      ins[f.id] = i; l.append(i); if (f.hint) l.append(el('small', '', f.hint)); box.append(l);
    }
    const err = el('div', 'modal-err'); err.hidden = true; box.append(err);
    const done = (v) => { m.hidden = true; resolve(v); };
    const ok = btn(okLabel || 'OK', 'btn primary', () => {
      const v = Object.fromEntries(Object.entries(ins).map(([k, i]) => [k, i.value]));
      const bad = check ? check(v) : '';
      if (bad) { err.textContent = bad; err.hidden = false; return; }
      done(v);
    });
    const foot = el('div', 'modal-foot'); foot.append(btn('Cancel', 'btn', () => done(null)), ok); box.append(foot);
    box.onkeydown = (e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); ok.click(); } if (e.key === 'Escape') done(null); };
    m.hidden = false;
    const first = box.querySelector('input, select'); if (first) first.focus();
  });
}

/* ------------------------------------------------------------------ loading and saving */
async function load() {
  if (S.loading) return S.loading;
  S.loading = (async () => {
    try {
      const D = await api('GET', '/api/story/data');
      D.conversations = D.conversations.map((c) => (S.dirty.has(c.id) ? S.dirty.get(c.id) : c));     // what isn't saved yet wins
      S.D = D;
      if (!S.regDirty) S.reg = clone(D.registry.vars);
      for (const p of D.problems || []) if (!S.told) { S.told = true; if (CS.error) CS.error(p); }
      if (!convById(S.conv)) { S.conv = convs().length ? pickDefault() : ''; S.sel = null; S.fitNext = true; }
      render();
    } catch (e) {
      if (e.code === 'no_project') { S.D = null; render(); return; }
      toast(`Couldn’t read the story: ${e.message}`, 'bad');
    } finally { S.loading = null; }
  })();
  return S.loading;
}
function pickDefault() {
  const a = CS.act ? CS.act() : 'all';
  const inAct = convs().filter((c) => a === 'all' || c.act === a || !c.act);
  return (inAct[0] || convs()[0]).id;
}
function reloadSoon(ms = 300) { clearTimeout(S.reloadTimer); S.reloadTimer = setTimeout(load, ms); }
/** Change the conversation on screen: `fn` gets a copy to change; it saves a moment later. */
function edit(fn, opt = {}) {
  const c0 = cur(); if (!c0) return null;
  const c = clone(c0); fn(c);
  const i = S.D.conversations.findIndex((x) => x.id === c.id); S.D.conversations[i] = c;
  remember(c0, c, opt.label, opt.follow);
  changed(c, opt.now);
  if (opt.graph !== false && S.view === 'talk') drawGraph();
  if (opt.insp) renderInspector();
  if (opt.head) renderHead();
  return c;
}
function changed(c, now) {
  S.dirty.set(c.id, c);
  status('dirty', 'Not saved yet');
  clearTimeout(S.timers.get(c.id));
  S.timers.set(c.id, setTimeout(() => save(c.id), now ? 0 : 650));
}

/* --- undo and redo: every edit() is a step, as the conversation was and became. What is typed in one field, one
   keystroke after another, is one step; so is a card dragged. An undone step can be redone until the next edit. */
const HIST_MAX = 200;
// `follow`: a change that only follows another (the cards laid out again after it): it joins that step, and when
// there is none just before it (after an undo, say) it is no step at all, so what can be redone stays.
function remember(before, after, label, follow) {
  const ev = window.event, key = ev && ev.type === 'input' && ev.target ? ev.target : null;
  const last = S.hist[S.hist.length - 1], now = Date.now();
  if (follow) {
    if (last && last.conv === after.id && !S.fwd.length && now - last.t < 3000) { last.after = clone(after); last.t = now; }
    return;
  }
  if (key && last && last.key === key && last.conv === after.id && now - last.t < 2000) { last.after = clone(after); last.t = now; }
  else { S.hist.push({ conv: after.id, before, after: clone(after), label: label || '', key, t: now }); if (S.hist.length > HIST_MAX) S.hist.shift(); }
  S.fwd = [];
  histButtons();
}
function histButtons() {
  const u = document.getElementById('btn-undo'), r = document.getElementById('btn-redo');
  if (u) u.disabled = !S.hist.length; if (r) r.disabled = !S.fwd.length;
}
// what a step changed, in a few words: the node added or taken out, the name, the text of a node, the cards' places
function describe(h) {
  if (h.label) return h.label;
  const a = new Map(h.before.nodes.map((n) => [n.id, n])), b = new Map(h.after.nodes.map((n) => [n.id, n]));
  const kind = (n) => (KIND_NAME[n.kind] || 'Node').toLowerCase();
  const added = [...b.values()].filter((n) => !a.has(n.id)), gone = [...a.values()].filter((n) => !b.has(n.id));
  if (added.length === 1 && !gone.length) return `${kind(added[0])} ${added[0].id} added`;
  if (gone.length === 1 && !added.length) return `${kind(gone[0])} ${gone[0].id} deleted`;
  if (added.length || gone.length) return `${added.length + gone.length} nodes added or deleted`;
  if (h.before.name !== h.after.name) return 'the conversation’s name';
  const strip = ({ x, y, ...rest }) => JSON.stringify(rest);
  const edited = [...b.values()].filter((n) => strip(n) !== strip(a.get(n.id)));
  if (edited.length === 1) return `${kind(edited[0])} ${edited[0].id} changed`;
  if (edited.length) return `${edited.length} nodes changed`;
  const moved = [...b.values()].filter((n) => n.x !== a.get(n.id).x || n.y !== a.get(n.id).y);
  if (moved.length) return moved.length === 1 ? `card ${moved[0].id} moved` : `${moved.length} cards moved`;
  return 'a change to the conversation';
}
function travel(back) {
  const from = back ? S.hist : S.fwd, to = back ? S.fwd : S.hist;
  const h = from.pop();
  if (!h) { toast(back ? 'Nothing to undo.' : 'Nothing to redo.'); return; }
  const i = S.D.conversations.findIndex((x) => x.id === h.conv);
  if (i < 0) { toast('That conversation isn’t there any more: nothing undone.', 'bad'); S.hist = []; S.fwd = []; histButtons(); return; }
  const c = clone(back ? h.before : h.after);
  S.D.conversations[i] = c; to.push(h);
  changed(c);
  if (S.conv !== h.conv) openConv(h.conv);
  else { if (S.sel && !nodeOf(c, S.sel)) S.sel = null; if (S.view === 'talk') drawGraph(); renderInspector(); renderHead(); }
  histButtons();
  toast(`${back ? 'Undone' : 'Redone'}: ${describe(h)}.`);
}
document.getElementById('btn-undo').addEventListener('click', () => travel(true));
document.getElementById('btn-redo').addEventListener('click', () => travel(false));

async function save(id) {
  const c = S.dirty.get(id); if (!c) return;
  S.inflight.add(id); status('busy', 'Saving');
  try {
    await api('PUT', `/api/story/conversations/${encodeURIComponent(id)}`, c);
    if (S.dirty.get(id) === c) S.dirty.delete(id);
    if (!S.dirty.size) status('saved', 'Saved');
    reloadSoon(500);        // the registry and the checks follow what was said
  } catch (e) { status('err', `Not saved: ${e.message}`); toast(`Couldn’t save ${c.name}: ${e.message}`, 'bad'); }
  finally { S.inflight.delete(id); }
}
async function flush() {
  for (const id of [...S.dirty.keys()]) { clearTimeout(S.timers.get(id)); await save(id); }
  if (S.regDirty) { clearTimeout(S.regTimer); await saveReg(); }
  for (let i = 0; i < 50 && S.inflight.size; i++) await new Promise((r) => setTimeout(r, 60));
}

/* ------------------------------------------------------------------ the frame */
function render() {
  for (const b of $$('#views-seg button')) b.setAttribute('aria-pressed', String(b.dataset.view === S.view));
  for (const v of ['talk', 'script', 'state', 'play']) $(`#v-${v}`).hidden = v !== S.view;
  renderHead();
  if (S.view === 'talk') renderTalk();
  else if (S.view === 'script') renderScript();
  else if (S.view === 'state') keepFocus(renderState);
  else renderPlay();
}
function setView(v) {
  if (v === S.view) return;
  const was = S.view;
  S.view = v; lsSet('story:view', v);
  if (v === 'talk') S.fitNext = true;
  // the other modules show where Play has the player while Play is on screen here (or Story is left on it)
  if (was === 'play' && CS.signal) CS.signal('sim', null);
  if (v === 'play' && S.play) signal();
  render();
}
function renderHead() {
  const p = $('#conv-pick'); p.textContent = '';
  $('#btn-new').hidden = !S.D;
  $('#btn-import').hidden = !(S.D && S.D.game_linked);
  const note = $('#view-note'); note.textContent = '';
  if (!S.D) return;
  if (S.view === 'talk' || S.view === 'script') {
    if (!convs().length) return;
    const s = el('select', 'txt'); s.setAttribute('aria-label', 'Conversation');
    const byAct = new Map();
    for (const c of convs()) { const k = c.act || ''; if (!byAct.has(k)) byAct.set(k, []); byAct.get(k).push(c); }
    const acts = [...byAct.keys()].sort((a, b) => (a === '' ? 1 : b === '' ? -1 : a.localeCompare(b, undefined, { numeric: true })));
    for (const a of acts) {
      const g = el('optgroup'); g.label = a ? actName(a) : 'Any act';
      for (const c of byAct.get(a).sort((x, y) => x.name.localeCompare(y.name))) {
        const o = el('option', '', `${c.name}${c.scene ? ` · ${sceneName(c.scene)}` : ''}`); o.value = c.id; g.append(o);
      }
      s.append(g);
    }
    s.value = S.conv;
    s.addEventListener('change', () => openConv(s.value));
    p.append(s);
    const c = cur();
    if (c) {
      const errs = S.D.checks.filter((i) => i.conv === c.id && i.level !== 'info');
      const lines = c.nodes.filter((n) => n.kind === 'line');
      note.textContent = `${plural(lines.length, 'line')}${errs.length ? ` · ${plural(errs.length, 'problem')}` : ''}`;
    }
  } else if (S.view === 'state') {
    const r = S.reg || [];
    note.textContent = `${plural(r.length, 'id')} in the game state`;
  }
}
function openConv(id, node) {
  if (!convById(id)) return;
  S.conv = id; S.sel = node || null; S.fitNext = !node; lsSet(`story:conv:${pid()}`, id);
  if (CS.selected) CS.selected({ conversation: id });
  render();
  if (node && S.g) { S.g.select(node); S.g.center(node); }
}
async function openNew(preset = {}) {
  if (!S.D) return;
  const actNow = CS.act ? CS.act() : 'all';
  const acts = W() ? W().acts : [];
  const act0 = preset.act || (actNow !== 'all' ? actNow : (acts[0] || [''])[0] || '');
  const sceneOpts = (a) => [['', 'Anywhere'], ...((W() ? W().scenes : []).filter((s) => !a || s[2] === a).map((s) => [s[0], s[1]]))];
  const whenOpts = (a) => [['', 'Any time'], ...statesOf(a).map((s) => [s[0], s[1]])];
  const fields = [{ id: 'name', label: 'Name', value: preset.name || '', placeholder: 'Elda at night' }];
  if (W()) {
    fields.push({ id: 'act', label: 'Act', value: act0, options: [['', 'Any act'], ...acts.map((a) => [a[0], actName(a[0])])],
      onChange: (i, all) => { for (const [k, fn] of [['scene', sceneOpts], ['when', whenOpts]]) { const s = all[k]; s.textContent = ''; for (const [v, t] of fn(i.value)) { const o = el('option', '', t); o.value = v; s.append(o); } } } });
    fields.push({ id: 'scene', label: 'Where', value: preset.scene || '', options: sceneOpts(act0), hint: 'The people the world has there then can speak in it.' });
    fields.push({ id: 'when', label: 'When', value: preset.when || '', options: whenOpts(act0) });
  }
  const v = await ask('New conversation', '', fields, 'Make it', (x) => (x.name.trim() ? '' : 'Give it a name.'));
  if (!v) return;
  try {
    const here = v.scene ? hereThen({ scene: v.scene, when: v.when }) : null;
    const who = preset.who || (here ? [...here].filter((p) => p !== 'player').slice(0, 1) : []);
    const r = await api('POST', '/api/story/new', { name: v.name, act: v.act || '', scene: v.scene || '', when: v.when || '', who, nodes: preset.nodes });
    await load();
    setView('talk'); openConv(r.id, preset.nodes ? null : 'n1');
    focusText();
  } catch (e) { toast(`Couldn’t make it: ${e.message}`, 'bad'); }
}

/* ------------------------------------------------------------------ Conversations: the graph */
function renderTalk() {
  const v = $('#v-talk');
  if (!S.D) { S.talkBuilt = false; v.textContent = ''; v.append(blank('No project open', 'Open or make a project in Cassetto to write its conversations.')); return; }
  if (!convs().length) {
    S.talkBuilt = false; v.textContent = '';
    const b = blank('No conversations yet', 'A conversation is a graph of lines and choices, set in a scene of the world and spoken by its characters. Its conditions and effects change the game state, and a puzzle step can be one of its lines.');
    const row = el('div', 'row'); row.append(btn('New conversation', 'btn primary', () => openNew()));
    if (S.D.game_linked) row.append(btn('Import from the game…', 'btn', () => openImport(), 'The conversations the linked game already has, from its dialogue files'));
    b.firstChild.append(row);
    v.append(b); return;
  }
  if (!S.talkBuilt) {
    v.textContent = '';
    const wrap = el('div', 'talk'), stage = el('div', 'stage'), host = el('div'), insp = el('aside', 'insp'); insp.id = 'insp';
    const tools = el('div', 'stage-tools');
    for (const [k, l] of KINDS) { const b = btn('', `btn k-${k}`, () => addNode(k), `Add a ${l.toLowerCase()} after the node picked`); b.append(el('i'), document.createTextNode(l)); b.dataset.keys = `story.${k === 'line' ? 'line' : k}`; tools.append(b); }
    tools.append(el('span', 'sep'));
    const ar = btn('', 'btn', () => toggleAuto(), 'Auto-arrange: lay the conversation out as it is read, from its start, after every change'); ar.id = 'btn-auto'; ar.setAttribute('aria-pressed', 'false'); ar.dataset.keys = 'story.arrange'; ar.append(icon(IC.arrange), document.createTextNode('Auto-arrange')); tools.append(ar);
    const ft = btn('', 'btn icon', () => S.g.fit(), 'Fit to the screen'); ft.append(icon(IC.fit)); ft.dataset.keys = 'story.fit'; tools.append(ft);
    stage.append(host, tools, el('div', 'stage-hint', 'Drag from a dot to join two cards, or onto the empty canvas for a new line. Enter adds the next line.'));
    wrap.append(stage, insp); v.append(wrap);
    S.g = createGraph(host, {
      render: renderCard, edges: graphEdges, flow: 'right',
      onStub: (to) => { S.sel = to; S.g.select(to); S.g.center(to); renderInspector(); },
      onSelect: (id) => { S.sel = id; renderInspector(); },
      onMove: (id, x, y) => {
        const was = cur() && cur().auto;
        edit((c) => { const n = nodeOf(c, id); if (n) { n.x = x; n.y = y; } if (was) c.auto = false; }, { graph: false, layout: true });
        if (was) {          // placing a card by hand: auto-arrange would undo it, so it stops for this conversation
          autoButton(); drawGraph();
          toast('Auto-arrange is off: you placed a card by hand.', '', { label: 'Turn it back on', run: () => { if (cur() && !cur().auto) toggleAuto(); } });
        }
      },
      onConnect: (from, port, to) => edit((c) => link(c, from, port, to)),
      onConnectEmpty: (from, port, x, y) => { const id = addNode('line', { from, port, x, y: y - 17 }); if (id) focusText(); },
      onOpen: () => focusText(),
    });
    host.tabIndex = 0; host.setAttribute('aria-label', 'Conversation graph');
    S.talkBuilt = true;
    if (K && K.decorate) K.decorate(v);
  }
  drawGraph();
  renderInspector();
}
function blank(h, p) { const b = el('div', 'blank'), i = el('div'); i.append(el('h2', '', h), el('p', '', p)); b.append(i); return b; }
function drawGraph() {
  const c = cur(); if (!c || !S.g) return;
  S.g.set(c.nodes);
  S.g.select(S.sel && nodeOf(c, S.sel) ? S.sel : null);
  const fit = S.fitNext; S.fitNext = false;
  autoButton();
  // auto-arrange on (the routes live only on this page), or imported and never laid out here (the importer only
  // guessed the places): lay it out once it is drawn, with the cards' real sizes; quietly
  if ((c.auto || (c.source && c.source.laid === false)) && S.laidOut !== c.id) {
    S.laidOut = c.id; S.laidShape = '';
    requestAnimationFrame(() => requestLayout({ now: true, fit }));
  } else {
    if (fit) requestAnimationFrame(() => S.g.fit());
    // on: whatever changed what the cards say or where they lead (here, or by the agent) lays it out again
    if (c.auto && S.laidShape && shapeOf(c) !== S.laidShape) { S.laidShape = ''; requestLayout(); }
  }
}
/** What the layout depends on: the cards, what they say (their size) and where they lead. */
function shapeOf(c) {
  return JSON.stringify([c.start, c.nodes.map((n) => [n.id, n.kind, n.who, n.text, n.if, n.do, n.to, n.next, (n.options || []).map((o) => [o.text, o.if, o.next])])]);
}
function graphEdges() {
  const c = cur(); if (!c) return [];
  const back = c.auto ? readingOf(c).back : null;
  const out = [];
  for (const n of c.nodes) {
    for (const [port, to] of outs(n)) {
      const e = { from: n.id, port, to };
      if (back && back.has(`${n.id}|${port}|${to}`)) e.stub = stubName(c, to);   // a loop back: a tag, not a line
      out.push(e);
    }
  }
  return out;
}
function stubName(c, id) {
  const n = nodeOf(c, id); if (!n) return id;
  if (id === c.start) return 'the start';
  const t = (n.text || '').trim();
  return n.kind === 'line' && t && /^n\d+$/.test(id) ? (t.length > 22 ? `${t.slice(0, 21)}…` : t) : id;
}
function nodeChecks(c, id) { return S.D.checks.filter((i) => i.conv === c.id && i.node === id); }
function exprErr(src, mode) { if (!src || !src.trim()) return null; const r = analyze(src, mode, ctx()); return r.ok ? null : r.errors[0]; }
function stepsOf(c, nid) {
  const out = [];
  for (const ch of S.D.charts) for (const s of ch.steps) if (s.talk === `${c.id}.${nid}` || (s.talk === c.id && nid === c.start)) out.push({ ...s, chart: ch.id, chart_name: ch.name });
  return out;
}
function renderCard(n) {
  const c = cur();
  const d = el('div', `nd k-${n.kind}`);
  const h = el('div', 'nd-h'); h.append(el('span', '', KIND_NAME[n.kind]));
  if (n.kind === 'line') { const w = el('span', 'who'); const i = el('i'); i.style.setProperty('--c', colorOf(n.who)); w.append(i, document.createTextNode(n.who ? castName(n.who) : 'No one')); if (n.who) h.append(w); else { w.firstChild.remove(); w.classList.add('muted'); h.append(w); } }
  if (c.start === n.id) h.append(el('span', 'start', 'Start'));
  h.append(el('span', 'id', n.id));
  d.append(h);
  if (n.kind === 'line') d.append(el('div', `nd-t${n.text.trim() ? '' : ' empty'}`, n.text.trim() || 'No words yet'));
  if (n.kind === 'jump') d.append(el('div', 'nd-to', n.to ? `→ ${jumpLabel(n.to)}` : n.next ? `→ ${n.next}` : '→ nowhere yet'));
  const x = el('div', 'nd-x');
  for (const [f, mode, lab] of [['if', 'if', 'if'], ['do', 'do', 'do']]) {
    if (!n[f]) continue;
    const e = exprErr(n[f], mode); const code = el('code', e ? 'bad' : ''); code.append(el('b', '', lab), document.createTextNode(n[f])); if (e) code.title = e.msg; x.append(code);
  }
  if (x.childNodes.length) d.append(x);
  if (n.kind === 'branch') {
    const os = el('div', 'nd-opts');
    (n.options || []).forEach((o, i) => {
      const r = el('div', `nd-opt way${o.if.trim() ? '' : ' empty'}`);
      const e = o.if ? exprErr(o.if, 'if') : null;
      const cd = el('code', e ? 'bad' : '', o.if.trim() || 'always'); if (e) cd.title = e.msg; r.append(cd);
      const p = el('button', `port${o.next ? ' linked' : ''}`); p.type = 'button'; p.dataset.port = `o${i}`; p.dataset.side = 'right'; p.title = 'Drag onto the card this way goes to';
      r.append(p); os.append(r);
    });
    const els = el('div', 'nd-opt else', 'otherwise');
    const p = el('button', `port next${n.next ? ' linked' : ''}`); p.type = 'button'; p.dataset.port = 'next'; p.dataset.side = 'right'; p.title = 'Drag onto the card it goes to when no way holds';
    els.append(p); os.append(els);
    d.append(os);
  }
  if (n.kind === 'choice') {
    const os = el('div', 'nd-opts');
    (n.options || []).forEach((o, i) => {
      const r = el('div', `nd-opt${o.text.trim() ? '' : ' empty'}`);
      r.append(el('span', '', o.text.trim() || 'No words yet'));
      if (o.if) r.append(el('span', 'lock', 'if'));
      const p = el('button', `port${o.next ? ' linked' : ''}`); p.type = 'button'; p.dataset.port = `o${i}`; p.dataset.side = 'right'; p.title = 'Drag onto the card that comes after this option';
      r.append(p); os.append(r);
    });
    if (!(n.options || []).length) os.append(el('div', 'nd-opt empty', 'No options yet'));
    d.append(os);
  }
  const st = stepsOf(c, n.id);
  if (st.length) { const s = el('div', 'nd-step'); s.append(icon(IC.step), document.createTextNode(st.length === 1 ? `Step: ${st[0].title}` : `${st.length} puzzle steps`)); d.append(s); }
  if (FLOWS.has(n.kind) && n.kind !== 'branch') {
    const p = el('button', `port next${n.next ? ' linked' : ''}`); p.type = 'button'; p.dataset.port = 'next'; p.dataset.side = 'right'; p.title = 'Drag onto the card that comes next'; d.append(p);
  }
  const bad = nodeChecks(c, n.id).filter((i) => i.level === 'error');
  if (bad.length) d.title = bad.map((i) => i.text).join('\n');
  return d;
}
function jumpLabel(to) { const [cid, nid] = to.split('.'); const t = convById(cid); return `${t ? t.name : cid}${nid ? ` · ${nid}` : ''}`; }
function link(c, from, port, to) {
  const n = nodeOf(c, from); if (!n || from === to) return;
  if (port === 'next') { n.next = to; if (n.kind === 'jump') n.to = ''; }
  else if (/^o\d+$/.test(port)) { const o = n.options[Number(port.slice(1))]; if (o) o.next = to; }
}
function newNodeId(c) { let k = c.nodes.length + 1; const have = new Set(c.nodes.map((n) => n.id)); while (have.has(`n${k}`)) k += 1; return `n${k}`; }
/** A new node of `kind`, after the one picked (or `at.from` through `at.port`), joined to it. Returns its id. */
function addNode(kind, at = {}) {
  const c0 = cur(); if (!c0) return null;
  let made = null;
  edit((c) => {
    const id = newNodeId(c); made = id;
    const fromId = at.from || S.sel, from = nodeOf(c, fromId);
    const n = { id, kind, who: '', text: '', if: '', do: '', next: '', to: '', notes: '', options: [], x: 0, y: 0 };
    if (kind === 'choice') n.options = [WAY(), WAY()];
    if (kind === 'branch') n.options = [WAY()];
    if (kind === 'line') n.who = pickSpeaker(c, from);
    if (at.x != null) { n.x = at.x; n.y = at.y; }
    else if (from) {
      const kids = c.nodes.filter((m) => m.x > from.x && Math.abs(m.x - from.x - 306) < 80 && m.y >= from.y - 20 && m.y - from.y < 600).length;
      n.x = from.x + 306; n.y = from.y + kids * 130;
    } else { n.x = 0; n.y = Math.max(-150, ...c.nodes.map((m) => m.y)) + 150; }
    c.nodes.push(n);
    if (!c.start) c.start = id;
    if (from) {
      const port = at.port || (from.kind === 'choice' ? '' : 'next');
      if (from.kind === 'choice' && !at.port) {
        const free = from.options.find((o) => !o.next);
        if (free) free.next = id; else from.options.push({ text: '', if: '', do: '', next: id });
      } else if (port === 'next' && (from.kind === 'line' || from.kind === 'hub' || from.kind === 'jump') && !from.next) from.next = id;
      else if (port === 'next' && (from.kind === 'line' || from.kind === 'hub')) { n.next = from.next; from.next = id; }    // in between
      else if (port) link(c, from.id, port, id);
    }
  });
  S.sel = made; S.g.select(made); S.g.center(made); renderInspector();
  return made;
}
function pickSpeaker(c, from) {
  // the next line is spoken by the other one: after Elda, the player; after the player, the last one who spoke to them
  if (from && from.kind === 'line' && from.who && from.who !== 'player') return 'player';
  const before = [...c.nodes].reverse().find((m) => m.kind === 'line' && m.who && m.who !== 'player');
  return before ? before.who : (c.who.find((w) => w !== 'player') || '');
}
function removeNode(id) {
  const c0 = cur(); const n0 = nodeOf(c0, id); if (!n0) return;
  const before = clone(c0);
  edit((c) => {
    c.nodes = c.nodes.filter((n) => n.id !== id);
    for (const n of c.nodes) { if (n.next === id) n.next = n0.next && n0.next !== n.id ? n0.next : ''; for (const o of n.options || []) if (o.next === id) o.next = ''; }
    if (c.start === id) c.start = c.nodes[0] ? c.nodes[0].id : '';
  });
  S.sel = null; renderInspector();
  toast(`Deleted ${KIND_NAME[n0.kind].toLowerCase()} ${id}.`, '', { label: 'Undo', run: () => { edit((c) => { c.nodes = before.nodes; c.start = before.start; }); S.sel = id; S.g.select(id); renderInspector(); } });
}
/* Auto-arrange: a conversation laid out as it is read, left to right from its start (ELK, as Puzzle Charts uses;
 * dagre if ELK can't; columns from the start if neither loads). The story decides the shape, not only the crossings:
 *  - the start is the first column; each card comes after the card that first leads to it, in reading order
 *    (a depth-first walk: a choice's options in their order, a branch's ways, then what comes next);
 *  - a choice's options leave from their own dots, so the cards they lead to stand in the option's order;
 *  - a link back to a card read before it (a return to a menu or a hub, a jump back) is a loop of the story, not
 *    a step forward: with auto-arrange on it is a tag at its dot ("↩ menu") instead of a line across the graph;
 *  - the links are routed around the cards (ELK's routes), drawn until a card moves.
 * On, it lays the conversation out again after each change, keeping the card picked where it is on screen; moving a
 * card by hand turns it off for that conversation. ELK and dagre are Puzzle Charts' vendored copies (/m/puzzles/vendor). */
const ELK_OPTS = {
  'elk.algorithm': 'layered', 'elk.direction': 'RIGHT', 'elk.edgeRouting': 'ORTHOGONAL',
  'elk.spacing.nodeNode': '26', 'elk.layered.spacing.nodeNodeBetweenLayers': '76', 'elk.spacing.edgeNode': '14',
  'elk.spacing.edgeEdge': '9', 'elk.layered.spacing.edgeNodeBetweenLayers': '16', 'elk.layered.spacing.edgeEdgeBetweenLayers': '9',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES', 'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
  'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF', 'elk.layered.nodePlacement.bk.fixedAlignment': 'BALANCED',
  'elk.layered.cycleBreaking.strategy': 'MODEL_ORDER', 'elk.layered.thoroughness': '40',
  'elk.separateConnectedComponents': 'true', 'elk.spacing.componentComponent': '70',
};
const SIDE = { right: 'EAST', left: 'WEST', bottom: 'SOUTH', top: 'NORTH' };
const scripts = new Map();
function loadScript(src) {
  if (!scripts.has(src)) scripts.set(src, new Promise((ok) => { const t = document.createElement('script'); t.src = src; t.onload = () => ok(true); t.onerror = () => ok(false); document.head.append(t); }));
  return scripts.get(src);
}
/** Where a node's arrows go, in reading order: [[port, target]] (the options or ways in order, then next). */
function outs(n) { return [...(n.options || []).map((o, i) => [`o${i}`, o.next]), ['next', n.next]].filter(([, t]) => t); }
/** The conversation as it is read: {order: nodes in reading order, back: Set of "from|port|to" links to a card read
 *  before (on the way to it: a loop)}. From the start, then from whatever nothing leads to. */
function readingOf(c) {
  const by = new Map(c.nodes.map((n) => [n.id, n])), order = [], back = new Set(), seen = new Set(), onPath = new Set();
  const walk = (root) => {
    const stack = [[root, 0]]; seen.add(root); onPath.add(root); order.push(by.get(root));
    while (stack.length) {
      const top = stack[stack.length - 1], n = by.get(top[0]), out = outs(n);
      if (top[1] >= out.length) { onPath.delete(top[0]); stack.pop(); continue; }
      const [port, t] = out[top[1]++];
      if (!by.has(t)) continue;
      if (onPath.has(t)) { back.add(`${n.id}|${port}|${t}`); continue; }
      if (seen.has(t)) continue;
      seen.add(t); onPath.add(t); order.push(by.get(t)); stack.push([t, 0]);
    }
  };
  if (c.start && by.has(c.start)) walk(c.start);
  const into = new Set(c.nodes.flatMap((n) => outs(n).map(([, t]) => t)));
  for (const n of c.nodes) if (!seen.has(n.id) && !into.has(n.id)) walk(n.id);
  for (const n of c.nodes) if (!seen.has(n.id)) walk(n.id);
  return { order, back };
}
/** {pos: {id: {x, y}}, routes: {"from|port|to": [{x, y}…]}} for the conversation, or null. */
async function computeLayout(c) {
  const R = readingOf(c);
  const size = (n) => (S.g && S.g.size(n.id)) || { w: 230, h: n.kind === 'line' ? 110 : 60 };
  const edges = [];
  for (const n of R.order) for (const [port, t] of outs(n)) if (t !== n.id && R.order.some((m) => m.id === t) && !R.back.has(`${n.id}|${port}|${t}`)) edges.push({ from: n.id, port, to: t });
  if (await loadScript('/m/puzzles/vendor/elk.bundled.js') && window.ELK) {
    try {
      const res = await new window.ELK().layout({ id: 'root', layoutOptions: ELK_OPTS,
        children: R.order.map((n) => {
          const z = size(n);
          const ports = (S.g ? S.g.ports(n.id) : []).map((p) => ({ id: `${n.id}|${p.port}`, x: p.x, y: p.y, width: 0, height: 0, layoutOptions: { 'elk.port.side': SIDE[p.side] || 'EAST' } }));
          if (!ports.some((p) => p.id === `${n.id}|in`)) ports.push({ id: `${n.id}|in`, x: 0, y: 17, width: 0, height: 0, layoutOptions: { 'elk.port.side': 'WEST' } });
          for (const [port] of outs(n)) if (!ports.some((p) => p.id === `${n.id}|${port}`)) ports.push({ id: `${n.id}|${port}`, x: z.w, y: z.h / 2, width: 0, height: 0, layoutOptions: { 'elk.port.side': 'EAST' } });
          return { id: n.id, width: z.w, height: z.h, ports,
            layoutOptions: { 'elk.portConstraints': 'FIXED_POS', ...(n.id === c.start ? { 'elk.layered.layering.layerConstraint': 'FIRST' } : {}) } };
        }),
        edges: edges.map((e, i) => ({ id: `e${i}`, sources: [`${e.from}|${e.port}`], targets: [`${e.to}|in`] })) });
      const pos = {}, routes = {};
      for (const ch of res.children || []) pos[ch.id] = { x: Math.round(ch.x), y: Math.round(ch.y) };
      for (const ed of res.edges || []) {
        const e = edges[Number(ed.id.slice(1))], sec = ed.sections && ed.sections[0];
        if (e && sec) routes[`${e.from}|${e.port}|${e.to}`] = [sec.startPoint, ...(sec.bendPoints || []), sec.endPoint].map((q) => ({ x: q.x, y: q.y }));
      }
      if (Object.keys(pos).length === R.order.length) return { pos, routes };
    } catch (e) { /* dagre next */ }
  }
  if (await loadScript('/m/puzzles/vendor/dagre.min.js') && window.dagre && window.dagre.graphlib) {
    try {
      const g = new window.dagre.graphlib.Graph({ multigraph: true }); g.setGraph({ rankdir: 'LR', nodesep: 26, ranksep: 76 }); g.setDefaultEdgeLabel(() => ({}));
      for (const n of R.order) { const z = size(n); g.setNode(n.id, { width: z.w, height: z.h }); }
      edges.forEach((e, i) => g.setEdge(e.from, e.to, {}, `e${i}`));
      window.dagre.layout(g);
      const pos = {}; for (const n of R.order) { const q = g.node(n.id), z = size(n); pos[n.id] = { x: Math.round(q.x - z.w / 2), y: Math.round(q.y - z.h / 2) }; }
      return { pos, routes: {} };
    } catch (e) { /* columns */ }
  }
  return null;
}
/** The last resort, when neither layout loads: columns by depth from the start, read left to right. */
function columnsLayout(c) {
  const by = new Map(c.nodes.map((n) => [n.id, n])), R = readingOf(c), depth = new Map();
  for (const n of R.order) {
    if (!depth.has(n.id)) depth.set(n.id, 0);
    for (const [port, t] of outs(n)) if (by.has(t) && !R.back.has(`${n.id}|${port}|${t}`) && !depth.has(t)) depth.set(t, depth.get(n.id) + 1);
  }
  const y = new Map(), pos = {};
  for (const n of R.order) {
    const d = depth.get(n.id) || 0, h = (S.g && S.g.size(n.id) || { h: 110 }).h;
    pos[n.id] = { x: d * 306, y: y.get(d) || 0 }; y.set(d, (y.get(d) || 0) + h + 26);
  }
  return { pos, routes: {} };
}
function requestLayout(opt = {}) {
  S.layOpt = { ...(S.layOpt || {}), ...opt };
  clearTimeout(S.layTimer); S.layTimer = setTimeout(runLayout, opt.now ? 0 : 220);
}
async function runLayout() {
  const opt = S.layOpt || {}; S.layOpt = null;
  const c0 = cur(); if (!c0 || !S.g || S.view !== 'talk') return;
  const seq = S.laySeq = (S.laySeq || 0) + 1;
  const res = (await computeLayout(c0)) || columnsLayout(c0);
  const c = cur();
  if (seq !== S.laySeq || !c || c.id !== c0.id) return;
  // the card picked (or the start) stays where it is on screen, so the conversation grows round what you work on
  const keep = !opt.fit && [S.sel, c.start].find((id) => id && res.pos[id] && nodeOf(c, id));
  const k = keep ? nodeOf(c, keep) : null, dx = k ? k.x - res.pos[keep].x : 0, dy = k ? k.y - res.pos[keep].y : 0;
  for (const p of Object.values(res.pos)) { p.x += dx; p.y += dy; }
  for (const r of Object.values(res.routes)) for (const p of r) { p.x += dx; p.y += dy; }
  const moved = c.nodes.some((n) => res.pos[n.id] && (Math.abs(res.pos[n.id].x - n.x) > 0.5 || Math.abs(res.pos[n.id].y - n.y) > 0.5));
  const before = opt.undo ? new Map(c.nodes.map((n) => [n.id, [n.x, n.y]])) : null;
  if (moved || (c.source && c.source.laid === false)) {
    edit((cc) => {
      for (const n of cc.nodes) if (res.pos[n.id]) { n.x = res.pos[n.id].x; n.y = res.pos[n.id].y; }
      if (cc.source && cc.source.laid === false) cc.source.laid = true;
    }, { layout: true, graph: false, follow: true });
  }
  if (opt.fit) S.fitNext = true;
  S.laidShape = shapeOf(cur());
  drawGraph();
  S.g.routes(res.routes);
  if (before && moved) toast('Arranged.', '', { label: 'Undo', run: () => {
    if (cur()?.id !== c.id) return;
    edit((cc) => { cc.auto = false; for (const n of cc.nodes) if (before.has(n.id)) [n.x, n.y] = before.get(n.id); }, { layout: true });
    drawGraph(); renderHead(); toast('Put back where they were; auto-arrange is off.');
  } });
}
function toggleAuto() {
  const c = cur(); if (!c) return;
  const on = !c.auto;
  edit((cc) => { cc.auto = on; }, { layout: true, graph: false });
  autoButton();
  if (on) requestLayout({ now: true, fit: true, undo: true });
  else toast('Auto-arrange is off: place the cards where you like.');
}
function autoButton() { const b = $('#btn-auto'), c = cur(); if (b) b.setAttribute('aria-pressed', String(!!(c && c.auto))); }

/* ------------------------------------------------------------------ Conversations: the inspector */
function focusText() { setTimeout(() => { const t = $('#insp textarea[data-f="text"]') || $('#insp input[data-f="otext0"]'); if (t) { t.focus(); t.select && t.value === '' && t.select(); } }, 30); }
function field(label, input, hint) {
  // a label only round one control: round a group of buttons, a click on the caption would press the first
  const l = el(/^(INPUT|SELECT|TEXTAREA)$/.test(input.tagName) ? 'label' : 'div', 'f'); l.append(el('span', '', label), input); if (hint) l.append(el('small', '', hint)); return l; }
function select(options, value, onChange, label) {
  const s = el('select', 'txt'); if (label) s.setAttribute('aria-label', label);
  for (const o of options) {
    if (o.group) { const g = el('optgroup'); g.label = o.group; for (const [v, t] of o.items) { const x = el('option', '', t); x.value = v; g.append(x); } s.append(g); continue; }
    const x = el('option', '', o[1]); x.value = o[0]; s.append(x);
  }
  s.value = value; s.addEventListener('change', () => onChange(s.value)); return s;
}
/** A condition or effects field, checked as it is typed, with a list of what can go in it. */
function exprField(label, value, mode, onChange, hint) {
  const box = el('div', 'f'); box.append(el('span', '', label));
  const i = el('input', 'txt expr'); i.value = value || ''; i.spellcheck = false;
  i.placeholder = mode === 'if' ? 'has(key) and visits(pub) > 1' : 'set(gate_open); give(coin, 2)';
  const msg = el('div'); msg.setAttribute('aria-live', 'polite');
  const show = () => {
    msg.textContent = ''; msg.className = '';
    const v = i.value; i.classList.remove('bad');
    if (!v.trim()) return;
    const r = analyze(v, mode, ctx());
    if (r.ok) { msg.className = 'expr-ok'; msg.textContent = mode === 'if' ? `Reads ${r.reads.join(', ') || 'nothing from the game state'}` : `Changes ${r.writes.join(', ')}`; return; }
    const e = r.errors[0]; i.classList.add('bad'); msg.className = 'expr-msg';
    const part = [...v].slice(e.at, e.end).join('');
    if (part.trim()) msg.append(el('code', '', part));
    msg.append(el('span', '', e.msg + (r.errors.length > 1 ? ` (and ${plural(r.errors.length - 1, 'more')})` : '')));
  };
  i.addEventListener('input', () => { show(); onChange(i.value); });
  const ins = el('select', 'txt insert'); ins.setAttribute('aria-label', 'Insert');
  const add = (v, t, g) => { const o = el('option', '', t); o.value = v; g.append(o); };
  add('', 'Insert…', ins);
  const fns = el('optgroup'); fns.label = 'What it can say';
  for (const [v, t] of (mode === 'if' ? [['has()', 'has(item): the player has it'], ['count()', 'count(item): how many'], ['visits()', 'visits(scene): times there'], ['seen()', 'seen(conversation.node): heard it'], ['state()', 'state(group): the state now'], ['act()', 'act(): the act now'], [' and ', 'and'], [' or ', 'or'], ['not ', 'not']]
    : [['set()', 'set(flag)'], ['unset()', 'unset(flag)'], ['give()', 'give(item) or give(item, n)'], ['take()', 'take(item)'], ['; ', '; then another']])) add(v, t, fns);
  ins.append(fns);
  const reg = S.reg || [];
  for (const [kind, lab] of [['flag', 'Flags'], ['item', 'Items'], ['var', 'Variables']]) {
    const ids = reg.filter((v) => v.kind === kind); if (!ids.length) continue;
    const g = el('optgroup'); g.label = lab; for (const v of ids) add(asId(v.id), v.id + (v.name ? ` · ${v.name}` : ''), g); ins.append(g);
  }
  if (S.D.ctx.scenes && mode === 'if') { const g = el('optgroup'); g.label = 'Scenes'; for (const s of S.D.ctx.scenes) add(s, `${s} · ${sceneName(s)}`, g); ins.append(g); }
  ins.addEventListener('change', () => {
    let t = ins.value; ins.value = ''; if (!t) return;
    const a = i.selectionStart ?? i.value.length, b = i.selectionEnd ?? a;
    if (t.endsWith('()')) { i.setRangeText(t, a, b, 'end'); i.setSelectionRange(a + t.length - 1, a + t.length - 1); }
    else i.setRangeText(t, a, b, 'end');
    i.focus(); show(); onChange(i.value);
  });
  const row = el('div', 'row'); row.append(i, ins); box.append(row, msg);
  if (hint) box.append(el('small', '', hint));
  show();
  return box;
}
function renderInspector() {
  const p = $('#insp'); if (!p) return;
  const c = cur(); p.textContent = '';
  if (CS && CS.selection) CS.selection('');
  if (!c) return;
  const n = S.sel ? nodeOf(c, S.sel) : null;
  if (CS && CS.selection) CS.selection(n ? `${KIND_NAME[n.kind]} ${n.id}${n.text ? `: ${n.text.slice(0, 40)}${n.text.length > 40 ? '…' : ''}` : ''}` : `Conversation: ${c.name}`);
  if (!n) { convInspector(p, c); return; }
  const set = (fn, o = {}) => edit((cc) => { const m = nodeOf(cc, n.id); if (m) fn(m, cc); }, o);
  const t = el('div'); t.append(el('h2', '', `${KIND_NAME[n.kind]} ${n.id}`));
  p.append(t);
  // kind
  const seg = el('div', 'seg small'); seg.setAttribute('role', 'group'); seg.setAttribute('aria-label', 'Kind');
  for (const [k, l] of KINDS) {
    const b = btn(l, '', () => set((m) => {
      const was = m.kind; m.kind = k;
      if (k === 'choice' && was !== 'branch' && !m.options.length) m.options = [{ ...WAY(), next: m.next || '' }, WAY()];
      if (k === 'branch' && !m.options.length) m.options = [WAY()];
      if (k === 'branch') for (const o of m.options) o.do = '';
      if (k !== 'choice' && k !== 'branch') m.options = [];
      if (k === 'choice' || k === 'end') m.next = '';
      if (k !== 'jump') m.to = '';
    }, { insp: true }));
    b.setAttribute('aria-pressed', String(n.kind === k)); seg.append(b);
  }
  p.append(seg);
  if (n.kind === 'line') {
    const here = hereThen(c);
    const opts = [['', 'No one (a narrator, a sign…)'], ['player', 'The player']];
    for (const x of castOf()) if (x.id !== 'player') opts.push([x.id, `${firstName(x.name)}${here && !here.has(x.id) ? ' (not there then)' : ''}`]);
    if (n.who && !opts.some((o) => o[0] === n.who)) opts.push([n.who, `${n.who} (not in the cast)`]);
    const who = castOf().find((x) => x.id === n.who);
    p.append(field('Who says it', select(opts, n.who, (v) => set((m) => { m.who = v; }, { insp: true }), 'Speaker'),
      who && who.tone ? `Their voice: ${who.tone}` : null));
    const ta = el('textarea', 'txt'); ta.rows = 4; ta.value = n.text; ta.dataset.f = 'text'; ta.placeholder = 'What they say';
    ta.addEventListener('input', () => set((m) => { m.text = ta.value; }));
    ta.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); addNode('line'); focusText(); } });
    p.append(field('Words', ta, 'Ctrl+Enter: the next line'));
  }
  if (n.kind === 'choice') {
    const box = el('div', 'f'); box.append(el('span', '', 'Options the player picks from'));
    n.options.forEach((o, i) => {
      const ed = el('div', 'opt-ed'), top = el('div', 'top');
      top.append(el('b', '', String(i + 1)));
      const ti = el('input', 'txt'); ti.value = o.text; ti.placeholder = 'What the player says'; ti.dataset.f = `otext${i}`;
      ti.addEventListener('input', () => set((m) => { m.options[i].text = ti.value; }));
      const rm = btn('', 'btn small icon ghost', () => set((m) => { m.options.splice(i, 1); }, { insp: true }), 'Remove this option'); rm.append(icon(IC.x));
      top.append(ti, rm); ed.append(top);
      ed.append(field('Then', select([['', 'Nothing (the conversation stops)'], ...nodeOptions(c, n.id)], o.next, (v) => set((m) => { m.options[i].next = v; }), 'Then')));
      ed.append(exprField('Only if', o.if, 'if', (v) => set((m) => { m.options[i].if = v; }), 'Hidden while it isn’t true.'));
      ed.append(exprField('Does', o.do, 'do', (v) => set((m) => { m.options[i].do = v; })));
      box.append(ed);
    });
    const add = btn('Add an option', 'btn small', () => { set((m) => { m.options.push({ text: '', if: '', do: '', next: '' }); }, { insp: true }); setTimeout(() => { const x = $(`#insp input[data-f="otext${n.options.length}"]`); if (x) x.focus(); }, 30); });
    add.prepend(icon(IC.plus)); add.dataset.keys = 'story.option'; box.append(add);
    p.append(box);
  }
  if (n.kind === 'branch') {
    const box = el('div', 'f'); box.append(el('span', '', 'Ways, tried in order: the first that holds is taken'));
    n.options.forEach((o, i) => {
      const ed = el('div', 'opt-ed'), top = el('div', 'top');
      top.append(el('b', '', String(i + 1)), el('span', 'grow'));
      if (i > 0) { const up = btn('↑', 'btn small icon ghost', () => set((m) => { const [w] = m.options.splice(i, 1); m.options.splice(i - 1, 0, w); }, { insp: true }), 'Try this way before the one above'); top.append(up); }
      const rm = btn('', 'btn small icon ghost', () => set((m) => { m.options.splice(i, 1); }, { insp: true }), 'Remove this way'); rm.append(icon(IC.x));
      top.append(rm); ed.append(top);
      ed.append(exprField('When', o.if, 'if', (v) => set((m) => { m.options[i].if = v; }), o.if.trim() ? null : 'Left empty it is always taken, and the ways after it never are.'));
      ed.append(field('Goes to', select([['', 'Nothing (the conversation stops)'], ...nodeOptions(c, n.id)], o.next, (v) => set((m) => { m.options[i].next = v; }), 'Goes to')));
      box.append(ed);
    });
    const add = btn('Add a way', 'btn small', () => set((m) => { m.options.push(WAY()); }, { insp: true }));
    add.prepend(icon(IC.plus)); box.append(add);
    p.append(box);
  }
  if (n.kind === 'jump') {
    const opts = [['', 'Nowhere yet'], { group: 'A node here', items: nodeOptions(c, n.id).map(([v, l]) => [`here:${v}`, l]) }];
    for (const o of convs()) if (o.id !== c.id) opts.push({ group: o.name, items: [[o.id, `${o.name}: its start`], ...o.nodes.map((m) => [`${o.id}.${m.id}`, `${o.name} · ${m.id}${m.text ? ': ' + m.text.slice(0, 40) : ''}`])] });
    const val = n.to || (n.next ? `here:${n.next}` : '');
    p.append(field('Jumps to', select(opts, val, (v) => set((m) => { if (v.startsWith('here:')) { m.next = v.slice(5); m.to = ''; } else { m.to = v; m.next = ''; } }), 'Jumps to')));
  }
  if (n.kind === 'line' || n.kind === 'hub' || n.kind === 'branch') {
    p.append(field(n.kind === 'branch' ? 'Otherwise' : 'Then', select([['', 'Nothing (the conversation stops)'], ...nodeOptions(c, n.id)], n.next, (v) => set((m) => { m.next = v; })),
      'Or drag from the dot under the card.'));
  }
  if (n.kind !== 'end') {
    p.append(exprField(n.kind === 'choice' ? 'Only if (the choice)' : n.kind === 'branch' ? 'Only if (the branch)' : 'Only if', n.if, 'if', (v) => set((m) => { m.if = v; }),
      n.kind === 'line' ? 'Skipped while it isn’t true: the conversation goes on to what comes next.' : null));
    p.append(exprField('Does', n.do, 'do', (v) => set((m) => { m.do = v; }), 'When it is said: set(flag), give(item), x += 1…'));
  }
  const notes = el('textarea', 'txt'); notes.rows = 2; notes.value = n.notes; notes.placeholder = 'Direction, delivery, what to decide';
  notes.addEventListener('input', () => set((m) => { m.notes = notes.value; }, { graph: false }));
  p.append(field('Notes', notes));
  // the puzzle steps that are this line
  const st = stepsOf(c, n.id);
  const sb = el('div', 'f'); sb.append(el('span', '', 'Puzzle steps that are this line'));
  const l = el('div', 'list');
  for (const s of st) {
    const it = el('div', 'item'); const tx = el('div'); tx.append(el('b', '', s.title || s.id), el('small', '', s.chart_name));
    it.append(tx);
    const go = btn('Open', 'btn small', () => { flush(); CS.navigate('puzzles', { chart: s.chart, step: s.id }); }, 'In Puzzle Charts');
    const un = btn('Unlink', 'btn small ghost', () => linkStep(s.chart, s.id, ''), 'The step stays; it is no longer this line');
    it.append(go, un); l.append(it);
  }
  if (!st.length) l.append(el('div', 'hintline', 'None: a step like “Ask Elda about the cellar” can be this line, and Play does it when the line is said.'));
  sb.append(l);
  const free = S.D.charts.flatMap((ch) => ch.steps.filter((s) => s.kind !== 'goal' && s.talk !== `${c.id}.${n.id}`).map((s) => [`${ch.id}|${s.id}`, `${ch.name} · ${s.title || s.id}${s.talk ? ' (another line now)' : ''}`]));
  if (free.length) sb.append(select([['', 'Link a step to this line…'], ...free], '', (v) => { if (v) { const [ch, sid] = v.split('|'); linkStep(ch, sid, `${c.id}.${n.id}`); } }, 'Link a step'));
  p.append(sb);
  // its checks
  const ck = nodeChecks(c, n.id);
  if (ck.length) p.append(checksList(ck));
  const foot = el('div', 'foot');
  if (c.start !== n.id) foot.append(btn('Start here', 'btn small', () => edit((cc) => { cc.start = n.id; }, { insp: true }), 'The conversation starts at this node'));
  const del = btn('Delete', 'btn small danger', () => removeNode(n.id)); del.dataset.keys = 'story.delete';
  foot.append(del);
  p.append(foot);
  if (K && K.decorate) K.decorate(p);
}
function nodeOptions(c, self) {
  return c.nodes.filter((m) => m.id !== self).map((m) => [m.id, `${m.id} · ${m.kind === 'line' ? `${m.who ? castName(m.who) + ': ' : ''}${m.text.slice(0, 40) || '…'}` : KIND_NAME[m.kind]}`]);
}
async function linkStep(chart, step, talk) {
  try {
    await flush();
    await api('POST', '/api/story/link-step', { chart, step, talk });
    await load();
    toast(talk ? 'The step is this line now: Play does it when the line is said.' : 'Unlinked.');
  } catch (e) { toast(`Couldn’t link it: ${e.message}`, 'bad'); }
}
function checksList(items) {
  const l = el('div', 'list');
  for (const i of items) {
    const it = btn('', 'item', () => goCheck(i)); it.append(el('span', `lv ${i.level}`));
    const t = el('div'); t.append(el('b', '', i.head), el('small', '', i.text)); it.append(t);
    l.append(it);
  }
  return l;
}
function goCheck(i) {
  if (i.fix && i.fix.action === 'place' && CS.navigate) { CS.navigate('plastico', { scene: i.fix.scene }); return; }
  if (i.conv) { setView('talk'); openConv(i.conv, i.node || null); return; }
  if (i.chart && CS.navigate) { CS.navigate('puzzles', { chart: i.chart, step: i.step }); return; }
  if (i.var) { S.focusVar = i.var; setView('state'); }
  if (i.journey) setView('play');
}
function convInspector(p, c) {
  const set = (fn, o = {}) => edit((cc) => fn(cc), { head: true, ...o });
  const name = el('input', 'txt'); name.value = c.name; name.style.font = '700 17px/1.25 var(--f-display)';
  name.addEventListener('input', () => set((cc) => { cc.name = name.value; }, { head: false }));
  name.addEventListener('change', () => renderHead());
  p.append(field('Conversation', name));
  const sseg = el('div', 'seg small');
  for (const [k, l] of STATUSES) { const b = btn(l, '', () => set((cc) => { cc.status = k; }, { insp: true })); b.setAttribute('aria-pressed', String(c.status === k)); sseg.append(b); }
  p.append(field('How far along', sseg));
  if (W()) {
    const two = el('div', 'f2');
    two.append(field('Act', select([['', 'Any act'], ...W().acts.map((a) => [a[0], actName(a[0])])], c.act, (v) => set((cc) => { cc.act = v; if (v && cc.scene && !W().scenes.some((s) => s[0] === cc.scene && s[2] === v)) cc.scene = ''; if (cc.when && !statesOf(v).some((s) => s[0] === cc.when)) cc.when = ''; }, { insp: true }), 'Act')));
    two.append(field('When', select([['', 'Any time'], ...statesOf(c.act).map((s) => [s[0], s[1]])], c.when, (v) => set((cc) => { cc.when = v; }, { insp: true }), 'When')));
    p.append(two);
    p.append(field('Where', select([['', 'Anywhere'], ...W().scenes.filter((s) => !c.act || s[2] === c.act).map((s) => [s[0], s[1]])], c.scene, (v) => set((cc) => { cc.scene = v; }, { insp: true }), 'Where')));
  }
  // who is in it
  const here = hereThen(c);
  const chips = el('div', 'chips');
  for (const x of castOf()) {
    if (x.id === 'player') continue;
    const on = c.who.includes(x.id);
    const b = btn('', `chip${here && !here.has(x.id) ? ' away' : ''}`, () => set((cc) => { cc.who = on ? cc.who.filter((w) => w !== x.id) : [...cc.who, x.id]; }, { insp: true }),
      here && !here.has(x.id) ? `${firstName(x.name)} isn’t in ${sceneName(c.scene)} then` : firstName(x.name));
    const i = el('i'); i.style.setProperty('--c', colorOf(x.id)); b.append(i, document.createTextNode(firstName(x.name)));
    b.setAttribute('aria-pressed', String(on)); chips.append(b);
  }
  p.append(field('Who is in it', chips, here ? 'Dashed: the world doesn’t have them there then.' : null));
  p.append(exprField('Only when', c.if, 'if', (v) => set((cc) => { cc.if = v; }, { head: false }), 'When the player can start it (left empty: always).'));
  const notes = el('textarea', 'txt'); notes.rows = 3; notes.value = c.notes; notes.placeholder = 'What it is for, what the player learns';
  notes.addEventListener('input', () => set((cc) => { cc.notes = notes.value; }, { graph: false, head: false }));
  p.append(field('Notes', notes));
  // the game's file it came from
  if (c.source) {
    const g = el('div', 'f'); g.append(el('span', '', 'From the game'));
    const it = el('div', 'item src'); const tx = el('div');
    tx.append(el('b', '', c.source.file), el('small', '', `${c.source.format}${c.source.at ? ` · read ${new Date(c.source.at).toLocaleString()}` : ''}`));
    it.append(tx); g.append(it);
    const armedR = S.armed === `reread:${c.id}`;
    g.append(btn(armedR ? 'Read it again: its nodes become the file’s. Sure?' : 'Read it again from the game', `btn small${armedR ? ' armed' : ''}`, () => {
      if (!armedR) { S.armed = `reread:${c.id}`; renderInspector(); setTimeout(() => { if (S.armed === `reread:${c.id}`) { S.armed = ''; renderInspector(); } }, 4000); return; }
      S.armed = ''; runImport([c.source.file], true);
    }, 'Its lines and choices are read again from the game’s file; its name, scene and where its cards sit stay. The one before goes to the trash.'));
    p.append(g);
  }
  const ck = S.D.checks.filter((i) => i.conv === c.id);
  const t = el('div', 'section-t'); t.append(document.createTextNode('Checks'), el('em', '', String(ck.length)));
  p.append(t, ck.length ? checksList(ck) : el('div', 'hintline', 'Nothing to say: every line can be reached, every condition reads.'));
  const foot = el('div', 'foot');
  if (c.scene && CS.navigate) foot.append(btn(`Show ${sceneName(c.scene)} in Plastico`, 'btn small', () => { flush(); CS.navigate('plastico', { scene: c.scene }); }));
  const armed = S.armed === `conv:${c.id}`;
  foot.append(btn(armed ? 'Delete it: sure?' : 'Delete conversation', `btn small ${armed ? 'armed' : 'danger'}`, async () => {
    if (!armed) { S.armed = `conv:${c.id}`; renderInspector(); setTimeout(() => { if (S.armed === `conv:${c.id}`) { S.armed = ''; renderInspector(); } }, 3500); return; }
    S.armed = '';
    try {
      clearTimeout(S.timers.get(c.id)); S.dirty.delete(c.id);
      await api('DELETE', `/api/story/conversations/${encodeURIComponent(c.id)}`);
      S.conv = ''; await load();
      toast(`${c.name} is in the trash.`, '', { label: 'Undo', run: async () => { await api('POST', '/api/story/restore', { id: c.id }); await load(); openConv(c.id); } });
    } catch (e) { toast(`Couldn’t delete it: ${e.message}`, 'bad'); }
  }));
  p.append(foot);
}
/* ------------------------------------------------------------------ the game's own conversations */
const STATUS_SAY = { new: 'New', imported: 'Imported', changed: 'Changed in the game' };
/** The linked game's dialogue files, to pick which come in as conversations. */
async function openImport() {
  const m = $('#modal'), box = $('#modal-box'); box.textContent = ''; box.classList.add('wide');
  const done = () => { m.hidden = true; box.classList.remove('wide'); };
  box.append(el('h2', '', 'Conversations from the game'), el('p', '', 'Reading the game’s dialogue files…'));
  box.onkeydown = (e) => { if (e.key === 'Escape') done(); };
  m.hidden = false;
  let r;
  try { r = await api('GET', '/api/story/game-dialogues'); } catch (e) { box.lastChild.textContent = `Couldn’t read them: ${e.message}`; box.append(foot([btn('Close', 'btn', done)])); return; }
  box.lastChild.remove();
  box.append(el('p', '', r.error ? r.error : r.files.length
    ? `${plural(r.files.length, 'dialogue file')} in the game${r.connector ? ` (read by ${r.connector})` : ''}. Each comes in as a conversation: its speakers become your characters, the flags, items and variables it uses join the game state. Nothing is written into the game.`
    : 'The game has no dialogue file Cassetto can read.'));
  const picks = new Map();
  if (r.files.length) {
    const head = el('label', 'imp-all'); const all = el('input'); all.type = 'checkbox';
    head.append(all, document.createTextNode('All the new ones'));
    const list = el('div', 'imp-list');
    for (const f of r.files) {
      const row = el('label', `imp-row st-${f.status}`); const cb = el('input'); cb.type = 'checkbox';
      cb.checked = f.status === 'new'; picks.set(f.file, cb);
      const tx = el('div');
      const t1 = el('div', 'imp-t'); t1.append(el('b', '', f.file), el('span', `imp-st ${f.status}`, STATUS_SAY[f.status] || f.status));
      const bits = [f.format, plural(f.lines, 'line')];
      if (f.speakers.length) bits.push(f.speakers.slice(0, 5).join(', ') + (f.speakers.length > 5 ? '…' : ''));
      if (f.scenes.length) bits.push(`in ${f.scenes.map(sceneName).join(', ')}`);
      if (f.conversation) bits.push(`as ${f.conversation_name}`);
      tx.append(t1, el('small', '', bits.join(' · ')));
      if (f.problems) {
        const pr = el('details', 'imp-pr'); pr.append(el('summary', '', `${plural(f.problems, 'thing')} Cassetto can’t say: kept in the notes`));
        for (const x of f.problem) pr.append(el('div', '', x));
        if (f.problems > f.problem.length) pr.append(el('div', '', `… and ${f.problems - f.problem.length} more.`));
        tx.append(pr);
      }
      row.append(cb, tx); list.append(row);
    }
    const sync = () => { const n = r.files.filter((f) => f.status === 'new'); all.checked = n.length > 0 && n.every((f) => picks.get(f.file).checked); };
    all.addEventListener('change', () => { for (const f of r.files) if (f.status === 'new') picks.get(f.file).checked = all.checked; });
    list.addEventListener('change', sync); sync();
    box.append(head, list);
  }
  if (r.unread.length || r.more) {
    const u = el('details', 'imp-unread'); u.append(el('summary', '', `${plural(r.unread.length, 'file')} that can’t be read`));
    for (const x of r.unread) u.append(el('div', '', `${x.file}: ${x.error}`));
    if (r.more) u.append(el('div', '', 'There are more dialogue files than Cassetto reads at once.'));
    box.append(u);
  }
  box.append(el('div', 'hintline imp-formats', 'Reads Dialogue Manager (.dialogue), Dialogic (.dtl), Yarn Spinner (.yarn), Ink (.ink), dialogue graphs in JSON, and the formats of the frameworks Cassetto has a connector for. Files under addons/ and hidden folders are left out.'));
  const go = btn('Import', 'btn primary', async () => {
    const chosen = r.files.filter((f) => picks.get(f.file).checked);
    if (!chosen.length) { done(); return; }
    done(); await runImport(chosen.map((f) => f.file), chosen.some((f) => f.status !== 'new'));
  });
  if (!r.files.length) go.disabled = true;
  box.append(foot([btn(r.files.length ? 'Cancel' : 'Close', 'btn', done), ...(r.files.length ? [go] : [])]));
  const first = box.querySelector('input'); if (first) first.focus();
}
function foot(btns) { const f = el('div', 'modal-foot'); f.append(...btns); return f; }
async function runImport(files, update) {
  try {
    await flush();
    status('busy', 'Importing…');
    const r = await api('POST', '/api/story/import', { files, update });
    status('saved', '');
    await load();
    const made = [...r.imported, ...r.updated];
    const say = [];
    if (r.imported.length) say.push(`${plural(r.imported.length, 'conversation')} imported`);
    if (r.updated.length) say.push(`${plural(r.updated.length, 'conversation')} read again`);
    if (r.defined.length) say.push(`${plural(r.defined.length, 'id')} added to the game state`);
    if (r.problems) say.push(`${plural(r.problems, 'thing')} kept in notes`);
    const who = Object.keys(r.speakers_not_in_cast || {});
    if (who.length) say.push(`not in the cast: ${who.slice(0, 4).join(', ')}${who.length > 4 ? '…' : ''}`);
    const bad = r.skipped.filter((x) => x.why.startsWith('can’t') || x.why.startsWith("can't"));
    if (bad.length) say.push(`${plural(bad.length, 'file')} couldn’t: ${bad[0].file}: ${bad[0].why}`);
    toast(say.join(' · ') || 'Nothing new to import.', bad.length ? 'bad' : '');
    if (made.length) { setView('talk'); openConv(made[0].id); }
  } catch (e) { status('err', ''); toast(`Couldn’t import: ${e.message}`, 'bad'); }
}

/* ------------------------------------------------------------------ Screenplay */
function renderScript() {
  const v = $('#v-script');
  const c = cur();
  if (!S.D || !c) { v.textContent = ''; v.append(blank(S.D ? 'No conversations yet' : 'No project open', S.D ? 'Make one, then write it here as a script.' : 'Open or make a project in Cassetto.')); S.scriptConv = ''; return; }
  let ta = $('#script-ta');
  if (!ta) {
    v.textContent = '';
    const wrap = el('div', 'script'); ta = el('textarea'); ta.id = 'script-ta'; ta.spellcheck = true; ta.setAttribute('aria-label', 'Screenplay');
    const side = el('aside', 'side'); side.id = 'script-side';
    wrap.append(ta, side); v.append(wrap);
    ta.addEventListener('input', () => { clearTimeout(S.scriptTimer); status('dirty', 'Not applied yet'); S.scriptTimer = setTimeout(applyScript, 500); });
    ta.addEventListener('keydown', (e) => { if (e.key === 'Tab' && !e.shiftKey && !e.ctrlKey) { e.preventDefault(); ta.setRangeText('  ', ta.selectionStart, ta.selectionEnd, 'end'); } });
  }
  if (S.scriptConv !== c.id || document.activeElement !== ta) { ta.value = toScript(c); S.scriptConv = c.id; }
  scriptSide(null);
}
function scriptSide(err) {
  const s = $('#script-side'); if (!s) return; s.textContent = '';
  if (err) { const e = el('div', 'err'); e.append(el('b', '', `Line ${err.line}: `), document.createTextNode(err.msg), el('br'), el('small', '', 'Not applied: the conversation stays as it was until this reads.')); s.append(e); }
  else s.append(el('div', 'ok', 'The script is the conversation: what you write here is what the graph shows.'));
  s.append(el('pre', '', '[n1] ELDA: Late for a stroll?\n  [if not seen(elda)]\n  <<set(met_elda)>>\n[n2] CHOICE\n  * Who are you? -> n3\n  * Goodnight. -> n9\n    [if has(lamp)]\n[n3] PLAYER: …\n  | a second line\n  -> n2\n[n4] JUMP -> other_talk.n2\n[n5] BRANCH\n  ? trust > 2 -> n3\n  -> n9\n[n9] END'));
  s.append(el('small', 'muted', 'A line without [id] is a new node. The speaker is a character’s id in capitals (: alone for no one). Lines go on to the node below unless “-> id” (“-> .”: nothing) says otherwise.'));
  const ids = castOf().map((x) => x.id.toUpperCase()).join(', ');
  if (ids) s.append(el('small', 'muted', `The cast: ${ids}`));
}
function applyScript() {
  const c = cur(), ta = $('#script-ta'); if (!c || !ta) return;
  const r = fromScript(ta.value, c, castOf().map((x) => x.id));
  if (!r.ok) { scriptSide(r); status('err', `Screenplay line ${r.line}: not applied`); return; }
  edit((cc) => { cc.nodes = r.nodes; cc.start = r.start; }, { graph: false });
  scriptSide(null);
}

/* ------------------------------------------------------------------ Game state */
/** Draw again without losing what the person is typing in: the field with the focus (by its row and its data-f) gets
 *  the focus and the caret back. A save reloads the data and draws the view again while they type. */
function keepFocus(draw) {
  const a = document.activeElement, root = $('#v-state');
  const was = a && root && root.contains(a) && a.dataset.f
    ? { row: a.closest('tr')?.dataset.id || '', f: a.dataset.f, v: a.tagName === 'SELECT' ? null : a.value, s: a.selectionStart, e: a.selectionEnd }
    : null;
  draw();
  if (!was) return;
  const sel = `${was.row ? `tr[data-id="${CSS.escape(was.row)}"] ` : ''}[data-f="${was.f}"]`;
  const n = root.querySelector(sel); if (!n) return;
  if (was.v != null && n.value !== was.v) n.value = was.v;      // typed but not committed yet (a value commits on change)
  n.focus({ preventScroll: true });
  try { if (was.s != null) n.setSelectionRange(was.s, was.e); } catch (e) { /* not a text field */ }
}
function renderState() {
  const v = $('#v-state'); v.textContent = '';
  if (!S.D) { v.append(blank('No project open', 'Open or make a project in Cassetto.')); return; }
  const box = el('div', 'state'); v.append(box);
  const bar = el('div', 'state-bar');
  const q = el('input', 'txt'); q.placeholder = 'Find an id or a name'; q.value = S.stateFilter.q; q.setAttribute('aria-label', 'Find'); q.dataset.f = 'find';
  q.addEventListener('input', () => { S.stateFilter.q = q.value; keepFocus(drawTable); });
  const seg = el('div', 'seg small');
  for (const [k, l] of [['', 'All'], ['flag', 'Flags'], ['item', 'Items'], ['var', 'Variables']]) {
    const b = btn(l, '', () => { S.stateFilter.kind = k; for (const x of seg.children) x.setAttribute('aria-pressed', String(x === b)); drawTable(); }); b.setAttribute('aria-pressed', String(S.stateFilter.kind === k)); seg.append(b);
  }
  const add = btn('Add', 'btn small primary', addVar); add.prepend(icon(IC.plus));
  bar.append(q, seg, el('span', 'grow'), add); box.append(bar);
  box.append(el('div', 'hintline state-help', 'Every flag, item and variable the game keeps. The id (in the fixed-width type) is what lines, locks, '
    + 'steps and the game write; the field under it is an optional name for people, shown in pickers. “At the start” is its value '
    + 'when a new game begins; “Set by” and “Read by” are found in the project, and the checks say what is missing.'));
  box.style.setProperty('--x', '0');
  const und = S.D.registry.undefined.filter((u) => !(S.reg || []).some((v) => v.id === u.id));
  if (und.length) {
    const u = el('div', 'undef');
    u.append(el('h3', '', `${plural(und.length, 'id')} used but not in the game state`),
      el('div', 'hintline', 'Locks, puzzle steps or the game name them. Add them to check who sets and reads them.'));
    const rows = el('div', 'rows');
    for (const x of und.slice(0, 60)) {
      const b = btn(`${x.id} · ${x.kind}`, 'btn small', () => adopt([x.id]), `Add ${x.id} as a${x.kind === 'item' ? 'n' : ''} ${x.kind} (${(x.read_by[0] || x.set_by[0] || {}).label || ''})`);
      b.prepend(icon(IC.plus)); rows.append(b);
    }
    u.append(rows, btn(`Add all ${und.length}`, 'btn small', () => adopt(null)));
    box.append(u);
  }
  const tw = el('div'); tw.id = 'reg-table'; box.append(tw);
  drawTable();
}
function drawTable() {
  const tw = $('#reg-table'); if (!tw) return; tw.textContent = '';
  const reg = S.reg || [];
  const info = new Map(S.D.registry.vars.map((v) => [v.id, v]));
  const f = S.stateFilter, q = f.q.trim().toLowerCase();
  const rows = reg.filter((v) => (!f.kind || v.kind === f.kind) && (!q || v.id.toLowerCase().includes(q) || (v.name || '').toLowerCase().includes(q)));
  if (!reg.length) { tw.append(blank('The game state is empty', 'Flags (true or false), items (how many the player has) and variables (numbers, text, one of a list) that locks, lines and steps read and change.')); return; }
  const t = el('table', 'reg'); const hd = el('tr');
  for (const h of ['Id', 'Kind', 'Type', 'At the start', 'Set by', 'Read by', 'Checks', '']) hd.append(el('th', '', h));
  const thead = el('thead'); thead.append(hd); t.append(thead);
  const tb = el('tbody');
  for (const v of rows) {
    const tr = el('tr', v.id === S.focusVar ? 'sel' : ''); tr.dataset.id = v.id;
    const idc = el('td'); idc.append(el('div', 'id', v.id));
    const nm = el('input', 'txt'); nm.value = v.name || ''; nm.placeholder = 'A name for people (optional)'; nm.dataset.f = 'name';
    nm.title = `What ${v.id} means, in words: the pickers show it beside the id`; nm.setAttribute('aria-label', `Name of ${v.id}`);
    nm.addEventListener('input', () => setVar(v.id, { name: nm.value }));
    idc.append(nm); tr.append(idc);
    tr.append(td(select([['flag', 'Flag'], ['item', 'Item'], ['var', 'Variable']], v.kind, (k) => setVar(v.id, { kind: k, type: k === 'flag' ? 'bool' : k === 'item' ? 'int' : 'int', values: [], default: k === 'flag' ? false : 0 }, true), 'Kind')));
    const ty = el('td');
    if (v.kind === 'var') {
      ty.append(select([['bool', 'True or false'], ['int', 'Whole number'], ['float', 'Number'], ['string', 'Text'], ['enum', 'One of a list']], v.type, (k) => setVar(v.id, { type: k, values: k === 'enum' ? (v.values.length ? v.values : ['a', 'b']) : [], default: { bool: false, int: 0, float: 0, string: '', enum: (v.values[0] || 'a') }[k] }, true), 'Type'));
      if (v.type === 'enum') { const vi = el('input', 'txt'); vi.value = v.values.join(', '); vi.dataset.f = 'values'; vi.title = 'Its values, with commas'; vi.addEventListener('change', () => { const vals = vi.value.split(',').map((x) => x.trim()).filter(Boolean); setVar(v.id, { values: vals, default: vals.includes(v.default) ? v.default : vals[0] || '' }, true); }); ty.append(vi); }
    } else ty.append(el('span', 'muted', v.kind === 'flag' ? 'true or false' : 'how many'));
    tr.append(ty);
    tr.append(td(valueInput(v, v.default, (x) => setVar(v.id, { default: x }))));
    const I = info.get(v.id) || { set_by: [], read_by: [] };
    tr.append(td(uses(I.set_by)), td(uses(I.read_by)));
    const pr = el('div', 'probs');
    for (const c of S.D.checks.filter((i) => i.var === v.id || (i.vars || []).includes(v.id))) { const x = el('div', 'prob'); x.append(el('span', `lv ${c.level}`), el('span', '', c.head)); x.title = c.text; pr.append(x); }
    if (I.in_game === true) { const x = el('div', 'prob'); x.append(el('span', 'lv'), el('span', 'muted', 'In the game')); pr.append(x); }
    tr.append(td(pr));
    const act = el('td'); act.style.whiteSpace = 'nowrap';
    act.append(btn('Rename', 'btn small ghost', () => renameVar(v.id), 'A new id; lines, locks and steps follow'));
    const armed = S.armed === `var:${v.id}`;
    act.append(btn(armed ? 'Sure?' : 'Remove', `btn small ${armed ? 'armed' : 'ghost danger'}`, () => {
      if (!armed) { S.armed = `var:${v.id}`; drawTable(); setTimeout(() => { if (S.armed === `var:${v.id}`) { S.armed = ''; drawTable(); } }, 3500); return; }
      S.armed = ''; S.reg = S.reg.filter((x) => x.id !== v.id); regChanged(true);
    }));
    tr.append(act); tb.append(tr);
  }
  t.append(tb); tw.append(t);
  if (S.focusVar) { const r = tw.querySelector(`tr[data-id="${CSS.escape(S.focusVar)}"]`); if (r) r.scrollIntoView({ block: 'center' }); S.focusVar = ''; }
}
function td(x) { const c = el('td'); c.append(x); return c; }
function valueInput(v, value, onChange) {
  if (v.kind === 'flag' || v.type === 'bool') return select([['false', 'false'], ['true', 'true']], String(!!value), (x) => onChange(x === 'true'), 'Value');
  if (v.type === 'enum') return select(v.values.map((x) => [x, x]), value, onChange, 'Value');
  const i = el('input', 'txt'); i.value = value == null ? '' : String(value); i.dataset.f = 'start';
  if (v.kind === 'item' || v.type === 'int' || v.type === 'float') { i.type = 'number'; i.step = v.type === 'float' ? 'any' : '1'; if (v.kind === 'item') i.min = '0'; }
  i.addEventListener('change', () => {
    if (i.type !== 'number') { onChange(i.value); return; }
    const n = Number(i.value);
    if (i.value === '' || Number.isNaN(n) || (v.type !== 'float' && !Number.isInteger(n))) { i.value = String(value); toast(`${v.id} is ${v.type === 'float' ? 'a number' : 'a whole number'}.`, 'bad'); return; }
    onChange(n);
  });
  return i;
}
function uses(list) {
  const d = el('div', 'uses');
  if (!list.length) { d.append(el('span', 'none', '—')); return d; }
  for (const r of list.slice(0, 4)) {
    const b = btn(r.label, '', () => goRef(r), r.label);
    d.append(b);
  }
  if (list.length > 4) d.append(el('span', 'none', `and ${list.length - 4} more`));
  return d;
}
function goRef(r) {
  if (r.where === 'line' || r.where === 'option' || r.where === 'conversation') { setView('talk'); openConv(r.conv, r.node || null); }
  else if (r.where === 'lock' && CS.navigate) { flush(); CS.navigate('plastico', { scene: r.from }); }
  else if (r.where === 'step' && CS.navigate) { flush(); CS.navigate('puzzles', { chart: r.chart, step: r.step }); }
}
function setVar(id, patch, redraw) {
  const v = (S.reg || []).find((x) => x.id === id); if (!v) return;
  Object.assign(v, patch); regChanged(redraw);
}
function regChanged(redraw) {
  S.regDirty = true; status('dirty', 'Not saved yet');
  clearTimeout(S.regTimer); S.regTimer = setTimeout(saveReg, 600);
  if (redraw) keepFocus(drawTable);
  renderHead();
}
async function saveReg() {
  const sending = clone(S.reg || []);
  status('busy', 'Saving');
  try {
    await api('PUT', '/api/story/state', { vars: sending.map(({ id, kind, type, values, default: d, name, act, notes }) => ({ id, kind, type: kind === 'var' ? type : undefined, values, default: d, name, act, notes })) });
    S.regDirty = false; status('saved', 'Saved'); reloadSoon(200);
  } catch (e) { status('err', `Not saved: ${e.message}`); toast(`The game state wasn’t saved: ${e.message}`, 'bad'); S.regDirty = false; reloadSoon(0); }
}
async function addVar() {
  const v = await ask('Add to the game state', 'A flag is true or false, an item is how many the player has, a variable is a number, text or one of a list.', [
    { id: 'id', label: 'Id', placeholder: 'gate_open', mono: true, hint: 'As the game calls it, if it has it already: any letters, no backticks.' },
    { id: 'kind', label: 'Kind', value: 'flag', options: [['flag', 'Flag'], ['item', 'Item'], ['var', 'Variable']] },
    { id: 'name', label: 'Name (for people)', placeholder: 'The gate is open' },
  ], 'Add', (x) => (!x.id.trim() || x.id !== x.id.trim() || x.id.includes('`') ? 'An id: no backticks, no spaces at either end.' : (S.reg || []).some((r) => r.id === x.id) ? `There is a ${x.id} already.` : ''));
  if (!v) return;
  S.reg = [...(S.reg || []), { id: v.id, kind: v.kind, type: v.kind === 'flag' ? 'bool' : 'int', values: [], default: v.kind === 'flag' ? false : 0, name: v.name, act: '', notes: '' }];
  S.focusVar = v.id; regChanged(true);
}
async function adopt(ids) {
  try { await flush(); const r = await api('POST', '/api/story/state/adopt', { ids }); S.regDirty = false; await load(); toast(`Added ${r.made.map((m) => `${m.id} (${m.kind})`).join(', ') || 'nothing'}.`); } catch (e) { toast(`Couldn’t add them: ${e.message}`, 'bad'); }
}
async function renameVar(id) {
  const v = await ask(`Rename ${id}`, 'Every line, choice, lock and puzzle step that names it follows.', [{ id: 'new', label: 'New id', value: id, mono: true }], 'Rename',
    (x) => (x.new === id ? 'That is its id now.' : ''));
  if (!v) return;
  try { await flush(); const r = await api('POST', '/api/story/state/rename', { id, new: v.new }); S.regDirty = false; await load(); toast(`${id} is ${r.id} now: ${plural(r.conversations, 'conversation')}, ${plural(r.locks || 0, 'lock')}, ${plural(r.steps, 'step')} followed.`); }
  catch (e) { toast(`Couldn’t rename it: ${e.message}`, 'bad'); }
}

/* ------------------------------------------------------------------ Play */
async function playStart(start = {}) {
  try {
    await flush();
    const r = await api('POST', '/api/story/sim/start', start);
    S.play = { cur: r, log: [{ t: 'walk', to: r.scene.id, name: r.scene.name, start: true }, ...r.events], actions: [], hist: [], start };
    signal(); renderPlay();
  } catch (e) { toast(`Couldn’t start: ${e.message}`, 'bad'); }
}
async function act(action, quiet) {
  const P = S.play; if (!P) return false;
  const r = await api('POST', '/api/story/sim/step', { state: P.cur.state, action });
  if (r.refused) { if (!quiet) { P.log.push({ t: 'refused', msg: r.refused }); renderPlay(); } return false; }
  P.hist.push({ cur: P.cur, log: P.log.length, actions: P.actions.length });
  P.cur = r; P.log.push(...r.events); P.actions.push(action);
  if (!quiet) { signal(); renderPlay(); }
  return true;
}
function back() {
  const P = S.play; if (!P || !P.hist.length) return;
  const h = P.hist.pop(); P.cur = h.cur; P.log.length = h.log; P.actions.length = h.actions; signal(); renderPlay();
}
function signal() {
  const P = S.play; if (!CS.signal) return;
  CS.signal('sim', P ? { at: P.cur.state.at, done: P.cur.state.done, possible: P.cur.steps.map((s) => `${s.chart}:${s.step}`), talk: P.cur.state.talk } : null);
}
async function loadJourneys() { try { S.journeys = (await api('GET', '/api/story/journeys')).journeys; } catch (e) { S.journeys = []; } renderPlay(); }
function renderPlay() {
  if (S.view !== 'play') return;
  const v = $('#v-play'); v.textContent = '';
  if (!S.D) { v.append(blank('No project open', 'Open or make a project in Cassetto.')); return; }
  if (!W()) { v.append(blank('No world to play in', 'Play walks the world Plastico holds: this project has none.')); return; }
  if (!S.play) { v.append(blank('Starting…', '')); playStart(); return; }
  if (S.journeys == null) { S.journeys = []; loadJourneys(); }
  const P = S.play, C = P.cur, st = C.state;
  const wrap = el('div', 'play'); v.append(wrap);
  // left: where, who, what can be done
  const L = el('aside');
  const wh = el('div', 'where'); wh.append(el('h2', '', C.scene.name || 'Nowhere'), el('div', 'sub', `${st.act ? actName(st.act) : ''} · ${plural(st.turn, 'action')} so far`));
  L.append(wh);
  for (const g of W().groups.filter((x) => x.acts.includes(st.act))) {
    L.append(field(g.name, select(g.states.map((s) => [s[0], s[1]]), st.states[g.id] || '', (x) => act({ do: 'set_state', group: g.id, state: x }), g.name)));
  }
  if (C.here.length) { const ch = el('div', 'chips'); for (const p of C.here) { const b = el('span', 'chip'); const i = el('i'); i.style.setProperty('--c', colorOf(p)); b.append(i, document.createTextNode(castName(p))); ch.append(b); } L.append(field('Here now', ch)); }
  const busy = !!st.talk;
  const walk = el('div', 'btns');
  for (const s of C.reach.filter((x) => x !== st.at)) { const b = btn(sceneName(s), 'btn small', () => act({ do: 'walk', scene: s })); b.disabled = busy; walk.append(b); }
  if (!walk.childNodes.length) walk.append(el('div', 'why', 'Nowhere else to go from here now.'));
  L.append(field('Walk to', walk));
  const talks = el('div', 'btns');
  for (const t of C.talks) {
    const b = btn('', 'btn small', () => act({ do: 'talk', conv: t.conv })); b.append(document.createTextNode(t.name)); b.disabled = busy || !t.ok;
    if (!t.ok) b.append(el('small', '', t.why)); talks.append(b);
  }
  if (!C.talks.length) talks.append(el('div', 'why', 'No conversation is set here.'));
  L.append(field('Talk', talks));
  const steps = el('div', 'btns');
  for (const s of C.steps.slice(0, 40)) {
    const b = btn('', 'btn small', () => (s.talk ? toast(`Done by talking: ${s.talk}.`) : act({ do: 'step', chart: s.chart, step: s.step })));
    b.append(document.createTextNode(s.title || s.step), el('small', '', s.talk ? 'by talking' : s.scene && s.scene !== st.at ? `in ${sceneName(s.scene)}` : s.chart_name));
    b.disabled = busy || (!!s.scene && s.scene !== st.at && !s.talk); steps.append(b);
  }
  if (!C.steps.length) steps.append(el('div', 'why', C.goals.length ? 'Every goal reached.' : 'No puzzle step can be done now.'));
  L.append(field('Steps that can be done now', steps));
  const ctl = el('div', 'foot');
  const bk = btn('', 'btn small', back, 'Undo the last action'); bk.append(icon(IC.back), document.createTextNode('Back')); bk.disabled = !P.hist.length;
  const rs = btn('', 'btn small', () => playStart(P.start), 'From the start again'); rs.append(icon(IC.restart), document.createTextNode('Restart'));
  ctl.append(bk, rs);
  if (CS.navigate) ctl.append(btn('Show in Plastico', 'btn small', () => CS.navigate('plastico', { scene: st.at })));
  L.append(ctl);
  wrap.append(L);
  // middle: what happened
  const log = el('div', 'log');
  for (const e of P.log) log.append(evEl(e));
  if (st.talk) {
    const c = convById(st.talk.conv), n = c && nodeOf(c, st.talk.node);
    const ch = el('div', 'choices');
    for (const i of st.talk.options) { const o = n && n.options[i]; ch.append(btn(o ? o.text || `Option ${i + 1}` : `Option ${i + 1}`, 'btn', () => act({ do: 'choose', option: i }))); }
    ch.append(btn('Leave the conversation', 'btn small ghost', () => act({ do: 'leave' })));
    log.append(ch);
  }
  wrap.append(log);
  requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; });
  // right: the game state, the journeys
  const R = el('aside');
  const vals = el('div', 'vals');
  const changed = new Set(); const last = P.hist.length ? P.hist[P.hist.length - 1].cur.state.vals : null;
  if (last) for (const [k, x] of Object.entries(st.vals)) if (JSON.stringify(last[k]) !== JSON.stringify(x)) changed.add(k);
  for (const reg of S.reg || []) {
    const row = el('div', `val${changed.has(reg.id) ? ' changed' : ''}`); row.append(el('span', 'id', reg.id));
    const inp = valueInput(reg, st.vals[reg.id], (x) => act({ do: 'set', id: reg.id, value: x }));
    row.title = reg.name || reg.id; row.append(inp); vals.append(row);
  }
  if (!(S.reg || []).length) vals.append(el('div', 'why', 'The game state is empty: lines can’t change anything yet.'));
  R.append(field('The game state now', vals, 'Change a value to try what follows.'));
  const kindOf = new Map(S.D.charts.flatMap((ch) => ch.steps.map((x) => [`${ch.id}:${x.id}`, x.kind])));
  const done = st.done.filter((k) => kindOf.get(k) !== 'setup');     // a setup step is done from the start
  const dl = el('div', 'why', done.length ? `${plural(done.length, 'step')} done${C.goals.length ? `, ${plural(C.goals.length, 'goal')} reached` : ''}.` : 'No step done yet.');
  R.append(dl);
  const js = el('div', 'list');
  for (const j of S.journeys || []) {
    const r = el('div', 'jr'); r.append(el('span', `lv${j.check.ok ? '' : ' bad'}`), el('span', '', j.name));
    r.title = j.check.ok ? `${plural(j.actions.length, 'action')}: still plays through.` : j.check.broken;
    r.append(btn('Replay', 'btn small ghost', () => replay(j)));
    const armed = S.armed === `j:${j.id}`;
    r.append(btn(armed ? 'Sure?' : '×', `btn small ${armed ? 'armed' : 'ghost'}`, async () => {
      if (!armed) { S.armed = `j:${j.id}`; renderPlay(); return; }
      S.armed = ''; await api('DELETE', `/api/story/journeys/${encodeURIComponent(j.id)}`); loadJourneys();
    }, 'Delete this journey'));
    js.append(r);
    if (!j.check.ok) js.append(el('div', 'why', j.check.broken));
  }
  const save = btn('Keep this run as a journey', 'btn small', async () => {
    if (!P.actions.length) { toast('Do something first: a journey is the actions of a run.'); return; }
    const x = await ask('Keep this run', 'It is replayed after every change: the checks say when an edit breaks it.', [{ id: 'name', label: 'Name', placeholder: 'The key route' }], 'Keep it', (y) => (y.name.trim() ? '' : 'Give it a name.'));
    if (!x) return;
    try { await api('POST', '/api/story/journeys', { name: x.name, start: P.start, actions: P.actions }); toast(`Kept: ${x.name}.`); loadJourneys(); } catch (e) { toast(`Couldn’t keep it: ${e.message}`, 'bad'); }
  });
  R.append(field('Journeys', js), save);
  wrap.append(R);
}
async function replay(j) {
  await playStart(j.start || {});
  for (let i = 0; i < j.actions.length; i++) {
    const ok = await act(j.actions[i], true);
    if (!ok) { S.play.log.push({ t: 'refused', msg: `${j.name} breaks here, at action ${i + 1}.` }); break; }
  }
  signal(); renderPlay();
}
function evEl(e) {
  if (e.t === 'line') { const d = el('div', `ev line${e.who === 'player' ? ' player' : ''}`); d.style.setProperty('--c', colorOf(e.who)); d.append(el('b', '', e.who ? castName(e.who) : 'No one'), document.createTextNode(e.text || '…')); return d; }
  if (e.t === 'walk') { const d = el('div', 'ev walk'); d.append(document.createTextNode(e.start ? 'Starts in ' : 'Walks to '), el('b', '', e.name || e.to)); return d; }
  if (e.t === 'change') { const d = el('div', 'ev change', `${e.id}: ${JSON.stringify(e.before)} → ${JSON.stringify(e.after)}`); if (e.by_hand) d.append(el('span', 'by', '  by hand')); return d; }
  if (e.t === 'step') return el('div', `ev step${e.goal ? ' goal' : ''}`, `${e.goal ? 'Goal reached' : 'Done'}: ${e.title}`);
  if (e.t === 'chose') { const d = el('div', 'ev line player'); d.append(el('b', '', 'The player picks'), document.createTextNode(e.text || `Option ${e.option + 1}`)); return d; }
  if (e.t === 'end') return el('div', 'ev end', e.left ? 'Left the conversation' : 'End of the conversation');
  if (e.t === 'state') return el('div', 'ev note', `Now: ${stateName(e.state)}`);
  if (e.t === 'choice') return el('span');
  return el('div', `ev ${e.t}`, e.msg || '');
}

/* ------------------------------------------------------------------ keys and wiring */
$('#btn-new').addEventListener('click', () => openNew());
$('#btn-import').addEventListener('click', () => openImport());
for (const b of $$('#views-seg button')) b.addEventListener('click', () => setView(b.dataset.view));
if (K && K.decorate) { K.decorate(document); if (K.onChange) K.onChange(() => K.decorate(document)); }
const typing = (t) => !!(t && t.closest && t.closest('input, textarea, select, [contenteditable="true"]'));
const talkOnly = (fn) => () => { if (S.view === 'talk' && cur()) fn(); };
const KEYS = {
  'story.new': () => openNew(),
  'story.line': talkOnly(() => { addNode('line'); focusText(); }),
  'story.choice': talkOnly(() => { addNode('choice'); focusText(); }),
  'story.hub': talkOnly(() => addNode('hub')),
  'story.branch': talkOnly(() => addNode('branch')),
  'story.jump': talkOnly(() => addNode('jump')),
  'story.end': talkOnly(() => addNode('end')),
  'story.option': talkOnly(() => { const n = nodeOf(cur(), S.sel); if (n && n.kind === 'choice') { edit((c) => nodeOf(c, n.id).options.push({ text: '', if: '', do: '', next: '' }), { insp: true }); } }),
  'story.delete': talkOnly(() => { if (S.sel) removeNode(S.sel); }),
  'story.undo': () => travel(true),
  'story.redo': () => travel(false),
  'story.next': talkOnly(() => { const n = nodeOf(cur(), S.sel); const t = n ? (n.next || ((n.options || []).find((o) => o.next) || {}).next) : cur().start; if (t) { S.sel = t; S.g.select(t); S.g.center(t); renderInspector(); } }),
  'story.prev': talkOnly(() => { const c = cur(); const p = c.nodes.find((m) => m.next === S.sel || (m.options || []).some((o) => o.next === S.sel)); if (p) { S.sel = p.id; S.g.select(p.id); S.g.center(p.id); renderInspector(); } }),
  'story.talk': () => setView('talk'), 'story.script': () => setView('script'), 'story.state': () => setView('state'), 'story.play': () => setView('play'),
  'story.fit': talkOnly(() => S.g.fit()),
  'story.arrange': talkOnly(() => toggleAuto()),
};
document.addEventListener('keydown', (e) => {
  if (!$('#modal').hidden) return;
  if (S.view === 'talk' && !typing(e.target) && cur()) {
    if (e.key === 'Enter' && !e.ctrlKey && !e.altKey && !e.metaKey && S.sel) { e.preventDefault(); addNode('line'); focusText(); return; }
    if (e.key === 'Escape' && S.sel) { e.preventDefault(); S.sel = null; S.g.select(null); renderInspector(); return; }
  }
  if (!K || !K.find) return;
  const id = K.find(e, 'story'); if (!id || !KEYS[id]) return;
  // in a text field, Ctrl+Z is the field's own; other keys with Ctrl run anyway
  if (typing(e.target) && (/\.(undo|redo)$/.test(id) || !(K.hasMod && K.hasMod(K.chord(e))))) return;
  e.preventDefault(); KEYS[id]();
});
window.addEventListener('resize', () => { if (S.g && S.view === 'talk') S.g.redraw(); });
// The status bar (inside Cassetto): what the mouse and the keys do on what is under the pointer, on the graph
const HINTS = {
  card: [{ mouse: 'left', text: 'Pick · drag: move it' }, { mouse: 'left', text: 'double-click: write it' }, { mouse: 'right', text: 'Menu', menu: true },
    { action: 'story.line', text: 'Next line' }, { action: 'story.delete', text: 'Remove' }],
  port: [{ mouse: 'left', text: 'Drag onto a card: join them · onto the canvas: a new line' }],
  empty: [{ mouse: 'left', text: 'Drag: pan' }, { mouse: 'wheel', text: 'Zoom' }, { keys: 'Shift', text: '+ wheel: across' }, { mouse: 'right', text: 'Menu', menu: true },
    { action: 'story.line', text: 'Add a line' }, { action: 'story.fit', text: 'Fit' }, { action: 'story.undo', text: 'Undo' }],
};
let hintKey = '';
if (CS && CS.hint) {
  const talk = document.querySelector('#v-talk');
  talk.addEventListener('pointerover', (e) => {
    const t = e.target;
    const k = !t.closest('.g-host') ? '' : t.closest('[data-port]') ? 'port' : t.closest('.g-card') ? 'card' : 'empty';
    if (k === hintKey) return;
    hintKey = k; CS.hint(k ? HINTS[k].filter((h) => !h.menu || window.CassettoMenu) : null);
  });
  talk.addEventListener('pointerleave', () => { hintKey = ''; CS.hint(null); });
}

if (CS.on) {
  CS.on('story.changed', (ev) => { if (ev && (ev.source !== 'story' || (ev.data && ev.data.reason))) { reloadSoon(); S.journeys = null; } });
  for (const t of ['world.changed', 'puzzles.changed', 'characters.changed']) CS.on(t, () => reloadSoon());
  CS.on('project.opened', () => { S.conv = lsGet(`story:conv:${pid()}`) || ''; S.dirty.clear(); S.hist = []; S.fwd = []; histButtons(); S.play = null; S.journeys = null; S.regDirty = false; S.talkBuilt = false; reloadSoon(0); });
  CS.on('project.closed', () => { S.D = null; S.play = null; S.talkBuilt = false; render(); });
  CS.on('activate', () => { if (S.conv && CS.selected) CS.selected({ conversation: S.conv }); reloadSoon(0); });
}
if (CS.register) {
  CS.register({
    flush,
    navigate: async (t) => {
      if (!S.D) await load();
      if (!t) return;
      if (t.conversation || t.conv) {
        const id = t.conversation || t.conv;
        if (!convById(id)) await load();
        if (!convById(id)) { toast(`No conversation ${id}.`); return; }
        if (S.view !== 'script') setView('talk');
        openConv(id, t.node || null);
      } else if (t.new) openNew(typeof t.new === 'object' ? t.new : {});
      else if (t.var) { S.focusVar = t.var; setView('state'); }
      else if (t.view) setView(t.view);
    },
  });
}
window.addEventListener('pagehide', () => { flush(); });
render();
load();
