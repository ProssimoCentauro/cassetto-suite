/* Board: the work to do on the game, as cards in columns.
 *
 *   Board     the columns; cards are dragged between them (or moved with the keys, or from the inspector)
 *   Archive   the archived cards, each put back with a click
 *
 * Every change goes to the server at once (POST /api/production/<op>), which checks it, keeps it and answers with the
 * board as it is now; changes go one after the other. What the cards are linked to is named by the other modules
 * (GET /api/production/refs), never copied here.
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
  function iconBtn(d, label, cls, onClick) { const b = btn('', `btn icon small ghost${cls ? ' ' + cls : ''}`, onClick, label); b.setAttribute('aria-label', label); b.append(icon(d)); return b; }
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
  const api = (m, p, b) => CS.api(m, p, b);
  const IC = {
    x: 'M4 4l8 8M12 4l-8 8', plus: 'M8 3.5v9M3.5 8h9', check: 'M3 8.5 6.5 12 13 4.5', more: 'M3.5 8h.01M8 8h.01M12.5 8h.01',
    text: 'M3 4h10M3 8h10M3 12h6', list: 'M2.5 4.5l1.5 1.5 2-3M8.5 4.5h5M2.5 10.5l1.5 1.5 2-3M8.5 11h5',
    clock: 'M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM8 4.8V8l2.2 1.6',
    scene: 'M2 5.5 8 2.5l6 3v5l-6 3-6-3z M2 5.5l6 3 6-3M8 8.5v5',
    character: 'M8 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM3 14c.5-3 2.5-4.5 5-4.5s4.5 1.5 5 4.5',
    chart: 'M2.5 3h4v3h-4z M9.5 3h4v3h-4z M6 11h4v3H6z M4.5 6v2.5h7V6 M8 8.5V11',
    asset: 'M4 1.5h5l3 3v10H4z M9 1.5v3h3',
  };
  const KIND = { scene: ['Scene', 'plastico'], character: ['Character', 'characters'], chart: ['Puzzle chart', 'puzzles'], asset: ['Asset', 'assets'] };
  const kindOf = (ref) => ref.slice(0, ref.indexOf(':'));
  const idOf = (ref) => ref.slice(ref.indexOf(':') + 1);

  /* ------------------------------------------------------------------ state */
  const S = {
    B: null, refs: {}, view: 'board', sel: '', q: '', label: '', person: '', act: '', ref: '',
    adding: null,            // the column a card is being written in, {col, text}
    drag: '', down: false, later: false, json: '', refsJson: '', acts: [], changes: 0,
  };
  const cards = () => (S.B && S.B.cards) || {};
  const card = (id) => cards()[id] || null;
  const col = (id) => S.B.columns.find((c) => c.id === id) || null;
  const colOf = (cid) => S.B.columns.find((c) => c.cards.includes(cid)) || null;
  const labelOf = (id) => S.B.labels.find((l) => l.id === id) || null;
  const refOf = (r) => S.refs[r] || { name: idOf(r).split('/').pop(), act: '', there: true };
  const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  const day = (iso) => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: 'numeric', month: 'short', ...(y === new Date().getFullYear() ? {} : { year: 'numeric' }) }); };
  const people = () => [...new Set([...Object.values(cards()), ...Object.values((S.B && S.B.archived) || {})].map((c) => c.person).filter(Boolean))].sort((a, b) => a.localeCompare(b));

  /* ------------------------------------------------------------------ talking to the person */
  let toastTimer = 0;
  function toast(msg, kind, action) {
    const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (kind === 'bad' ? ' bad' : '');
    if (action) t.append(btn(action.label, '', () => { t.hidden = true; action.run(); }));
    t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, kind === 'bad' ? 9000 : 4500);
  }
  function modal(build) {
    const m = $('#modal'), box = $('#modal-box'), from = document.activeElement;
    box.textContent = '';
    const close = () => { m.hidden = true; box.textContent = ''; if (from && from.isConnected) from.focus(); };
    build(box, close);
    m.hidden = false;
    const f = box.querySelector('input, select, button.primary'); if (f) f.focus();
    m.onclick = (e) => { if (e.target === m) close(); };
    box.onkeydown = (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
  }
  const status = (state, text) => { if (CS.status) CS.status(state, text); };

  /* ------------------------------------------------------------------ loading and changing */
  function adopt(board, force) {
    const json = JSON.stringify(board);
    if (json === S.json && !force) return;
    S.json = json; S.B = board;
    if (!board.damaged) {
      if (S.sel && !card(S.sel)) S.sel = '';
      if (S.label && !labelOf(S.label)) S.label = '';
      if (S.adding && !col(S.adding.col)) S.adding = null;
      // a filter on someone or something no card names any more would hide every card, with no way to see why
      if (S.person && !people().includes(S.person)) S.person = '';
    }
    render();
  }
  async function loadRefs() {
    try {
      const [r, cat] = await Promise.all([api('GET', '/api/production/refs'), CS.call('world.catalog').catch(() => null)]);
      if (r.damaged) { adopt(r); return; }    // the file broke since the board was read
      const json = JSON.stringify([r.refs, (cat && cat.acts) || []]);
      if (json === S.refsJson) return;       // nothing to draw again
      S.refsJson = json; S.refs = r.refs; S.acts = (cat && cat.acts) || [];
      render();
    } catch (e) { /* the links show their ids until the next time */ }
  }
  async function load() {
    try {
      await queue;
      const n = S.changes, board = await api('GET', '/api/production/board');
      // read before a change made meanwhile: it would put the board back (the change's own event reads it again)
      if (n !== S.changes) { reloadSoon(); return; }
      adopt(board);
      if (!S.B.damaged) await loadRefs();
    } catch (e) {
      if (e.code !== 'no_project') toast(`Couldn’t read the board: ${e.message}`, 'bad');
    }
  }
  let reloadTimer = 0;
  const reloadSoon = (ms = 250) => { clearTimeout(reloadTimer); reloadTimer = setTimeout(load, ms); };
  let queue = Promise.resolve();
  /** One change: what the server answers, or null when it refused (said to the person). A `body` made from the board is
   *  a function, so it starts from what the changes before it left. */
  function change(op, body) {
    S.changes++;
    const run = async () => {
      status('busy');
      try {
        const r = await api('POST', `/api/production/${op}`, (typeof body === 'function' ? body() : body) || {});
        adopt(r.board);
        status('saved');
        if (Object.values(r.board.cards).some((c) => (c.links || []).some((x) => !S.refs[x]))) loadRefs();
        return r;
      } catch (e) {
        status('err', e.message);
        toast(e.message, 'bad');
        try { adopt(await api('GET', '/api/production/board'), true); } catch (e2) { /* the next load says it */ }
        return null;
      }
    };
    const p = queue.then(run);
    queue = p.catch(() => {});
    return p;
  }
  const save = (id, fields) => change('update', typeof fields === 'function' ? () => ({ id, fields: fields(card(id) || {}) }) : { id, fields });
  async function undo(op) {
    const r = await change(op);
    if (r) toast(`${op === 'undo' ? 'Undone' : 'Redone'}: ${r.result.undone || r.result.redone}`);
  }
  async function archive(id) {
    const c = card(id); if (!c) return;
    const r = await change('archive', { cards: [id] });
    if (r) toast(`“${c.title}” is in the archive.`, '', { label: 'Put it back', run: () => change('restore', { cards: [id] }) });
  }

  /* ------------------------------------------------------------------ what is shown */
  const filtering = () => !!(S.q.trim() || S.label || S.person || S.act || S.ref);
  function matcher() {
    const words = S.q.toLowerCase().split(/\s+/).filter(Boolean);
    return (c) => {
      if (S.label && !(c.labels || []).includes(S.label)) return false;
      if (S.person && c.person !== S.person) return false;
      if (S.ref && !(c.links || []).includes(S.ref)) return false;
      if (S.act && !(c.links || []).some((r) => refOf(r).act === S.act)) return false;
      if (!words.length) return true;
      const hay = [c.title, c.description, c.person, ...(c.checklist || []).map((x) => x.text), ...(c.labels || []).map((l) => (labelOf(l) || {}).name),
        ...(c.links || []).map((r) => refOf(r).name)].filter(Boolean).join(' ').toLowerCase();
      return words.every((w) => hay.includes(w));
    };
  }
  // Drawing again takes away what is under the mouse: a click begun before it would be lost, and a drag would end. So it
  // waits for the button to be let go (a list that opens, as a select's, never says that it was).
  function render() {
    if (!S.B) return;
    if (S.down || S.drag) { S.later = true; return; }
    S.later = false;
    const bad = S.B.damaged;
    $('#app').classList.toggle('damaged', !!bad);
    $$('#views-seg button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.view === S.view)));
    $('#v-board').hidden = S.view !== 'board'; $('#v-archive').hidden = S.view !== 'archive';
    for (const id of ['#btn-add', '#btn-labels', '#q']) $(id).disabled = !!bad;
    const p = $('#problems'); const notes = bad ? [] : S.B.problems || [];
    p.hidden = !notes.length; p.textContent = notes.slice(0, 5).join(' ') + (notes.length > 5 ? ` And ${notes.length - 5} more.` : '');
    $('#filters').hidden = !!bad;
    if (bad) {
      $('#insp').hidden = true; $('#archive-count').hidden = true; $('#view-note').textContent = '';
      $('#btn-undo').disabled = $('#btn-redo').disabled = true;
      const b = el('div', 'blank'), w = el('div'); w.append(el('h2', '', 'The board can’t be read'), el('p', '', bad), btn('Try again', 'btn', load)); b.append(w);
      $('#v-board').replaceChildren(b); $('#v-archive').replaceChildren(b.cloneNode(true));
      return;
    }
    for (const [id, text] of [['#btn-undo', S.B.undo], ['#btn-redo', S.B.redo]]) {
      const b = $(id), what = id === '#btn-undo' ? 'Undo' : 'Redo';
      b.disabled = !text; b.dataset.keysBase = text ? `${what}: ${text}` : what; b.title = b.dataset.keysBase;
    }
    if (K) K.decorate($('.viewbar'));
    const na = Object.keys(S.B.archived).length;
    $('#archive-count').hidden = !na; $('#archive-count').textContent = String(na);
    const dl = $('#dl-people'); dl.replaceChildren(...people().map((n) => { const o = el('option'); o.value = n; return o; }));
    renderFilters();
    if (S.view === 'board') renderBoard(); else renderArchive();
    renderInspector();
  }
  function setView(v) { S.view = v; render(); }

  function renderFilters() {
    const f = $('#filters');
    const focus = f.contains(document.activeElement) ? document.activeElement.getAttribute('aria-label') : '';
    const pick = (label, any, opts, key) => {
      const s = el('select', 'txt'); s.setAttribute('aria-label', label);
      for (const [v, t] of [['', any], ...opts]) { const o = el('option', '', t); o.value = v; s.append(o); }
      s.value = S[key]; s.classList.toggle('on', !!S[key]);
      s.addEventListener('change', () => { S[key] = s.value; render(); });
      return s;
    };
    const used = new Set(Object.values(cards()).flatMap((c) => c.links || []));
    if (S.ref) used.add(S.ref);
    const refs = [...used].map((r) => [r, `${KIND[kindOf(r)] ? KIND[kindOf(r)][0] : kindOf(r)}: ${refOf(r).name}`]).sort((a, b) => a[1].localeCompare(b[1]));
    const acts = S.acts.map(([id, name]) => [String(id), `Act ${id}${name ? ' · ' + name : ''}`]);
    if (S.act && !acts.some((a) => a[0] === S.act)) S.act = '';
    f.replaceChildren(pick('Label', 'Any label', S.B.labels.map((l) => [l.id, l.name]), 'label'), pick('Person', 'Anyone', people().map((n) => [n, n]), 'person'));
    if (acts.length) f.append(pick('Act', 'Any act', acts, 'act'));
    f.append(pick('Linked to', 'Linked to anything', refs, 'ref'));
    if (filtering()) f.append(btn('Show every card', 'btn small ghost', clearFilters));
    if (focus) { const n = $(`[aria-label="${focus}"]`, f); if (n) n.focus(); }
    const n = Object.keys(cards()).length;
    $('#view-note').textContent = filtering() ? `${Object.values(cards()).filter(matcher()).length} of ${plural(n, 'card')}` : plural(n, 'card');
  }
  function clearFilters() { S.q = S.label = S.person = S.act = S.ref = ''; $('#q').value = ''; render(); }

  /* ------------------------------------------------------------------ the board */
  function renderBoard() {
    const box = $('#v-board');
    // drawing again keeps where each column is scrolled, what has the focus, and the card being written
    const keep = new Map($$('.col-cards', box).map((n) => [n.dataset.col, n.scrollTop])); const left = box.scrollLeft;
    const act = document.activeElement, inBox = box.contains(act);
    const focusCard = inBox && act.dataset.card, caret = inBox && act.id === 'new-card' ? act.selectionStart : null;
    const ok = matcher(), row = el('div', 'cols');
    S.B.columns.forEach((c, i) => row.append(column(c, i, ok)));
    const add = btn('', 'col-add', () => askName('Add a column', 'Its name', '', 'Add', (n) => change('column-add', { name: n })), 'Add a column'); add.append(icon(IC.plus), document.createTextNode('Add a column'));
    row.append(add);
    box.replaceChildren(row);
    for (const n of $$('.col-cards', box)) n.scrollTop = keep.get(n.dataset.col) || 0;
    box.scrollLeft = left;
    if (caret != null && $('#new-card')) { $('#new-card').focus(); $('#new-card').setSelectionRange(caret, caret); }
    else if (focusCard) { const n = cardNode(focusCard); if (n) n.focus({ preventScroll: true }); }
  }
  const cardNode = (id) => $(`.bcard[data-card="${CSS.escape(id)}"]`);
  function column(c, i, ok) {
    const sec = el('section', 'col'); sec.dataset.col = c.id; sec.setAttribute('aria-label', c.name);
    const h = el('header'); const t = el('h3', '', c.name); t.title = 'Double-click to rename';
    t.addEventListener('dblclick', () => renameColumn(c));
    const shown = c.cards.filter((id) => ok(card(id)));
    h.append(t);
    if (c.done) { const d = icon(IC.check, 1.8); d.classList.add('col-done'); const w = el('span', 'col-done-w'); w.title = 'The cards here are finished'; w.append(d); h.append(w); }
    h.append(el('em', '', filtering() ? `${shown.length}/${c.cards.length}` : String(c.cards.length)), iconBtn(IC.more, `${c.name}: more`, '', (e) => columnMenu(c, i, e.currentTarget)));
    const list = el('div', 'col-cards'); list.dataset.col = c.id;
    for (const id of shown) list.append(cardEl(id, c));
    if (!shown.length && !(S.adding && S.adding.col === c.id)) list.append(el('p', 'none', filtering() && c.cards.length ? 'No card matches.' : 'No cards.'));
    const foot = el('div', 'col-foot');
    if (S.adding && S.adding.col === c.id) foot.append(composer(c));
    else { const b = btn('', 'btn small ghost add', () => startAdding(c.id)); b.append(icon(IC.plus), document.createTextNode('Add a card')); foot.append(b); }
    sec.append(h, list, foot);
    // the whole column takes a dragged card, so an empty one is easy to hit
    sec.addEventListener('dragover', (e) => { if (!S.drag) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; showDrop(list, dropBefore(list, e.clientY)); });
    sec.addEventListener('dragleave', (e) => { if (!sec.contains(e.relatedTarget)) hideDrop(); });
    sec.addEventListener('drop', (e) => { if (!S.drag) return; e.preventDefault(); const id = S.drag, before = dropBefore(list, e.clientY); endDrag(); moveTo(id, c.id, before); });
    return sec;
  }
  function cardEl(id, c) {
    const d = card(id), n = el('article', 'bcard'); n.dataset.card = id; n.tabIndex = 0; n.draggable = true; n.setAttribute('role', 'button');
    n.setAttribute('aria-pressed', String(S.sel === id));
    if ((d.labels || []).length) {
      const ls = el('div', 'labels');
      for (const l of d.labels) { const x = labelOf(l); if (x) ls.append(labelChip(x)); }
      n.append(ls);
    }
    n.append(el('div', 'ti', d.title));
    const m = el('div', 'meta');
    const bit = (ic, text, cls, title) => { const s = el('span', cls || ''); s.append(icon(ic)); if (text) s.append(document.createTextNode(text)); if (title) s.title = title; m.append(s); };
    if (d.due) { const late = !c.done && d.due < today(); bit(IC.clock, day(d.due), late ? 'late' : '', late ? 'This day is past' : 'Due'); }
    if (d.description) bit(IC.text, '', '', 'Has a description');
    const ck = d.checklist || []; if (ck.length) { const k = ck.filter((x) => x.done).length; bit(IC.list, `${k}/${ck.length}`, k === ck.length ? 'all' : '', 'Checklist'); }
    for (const r of (d.links || []).slice(0, 3)) { const x = refOf(r); bit(IC[kindOf(r)] || IC.asset, x.name, 'lk' + (x.there ? '' : ' gone'), x.there ? (KIND[kindOf(r)] || [''])[0] : 'Not in the project any more'); }
    if ((d.links || []).length > 3) m.append(el('span', '', `+${d.links.length - 3}`));
    if (d.person) m.append(el('span', 'who', d.person));
    if (m.childNodes.length) n.append(m);
    n.addEventListener('click', () => pick(id));
    n.addEventListener('keydown', (e) => { if (e.target === n && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); pick(id, true); } });
    n.addEventListener('dragstart', (e) => { S.drag = id; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', d.title); setTimeout(() => n.classList.add('dragging'), 0); });
    n.addEventListener('dragend', endDrag);
    return n;
  }
  function labelChip(x) { const s = el('span', 'label', x.name); s.style.setProperty('--lc', `var(--a${x.color})`); return s; }
  /** The card a dragged one would go before, by where the mouse is ('' for the end). */
  function dropBefore(list, y) {
    for (const n of $$('.bcard', list)) { if (n.dataset.card === S.drag) continue; const r = n.getBoundingClientRect(); if (y < r.top + r.height / 2) return n.dataset.card; }
    return '';
  }
  function showDrop(list, before) {
    hideDrop();
    const line = el('div', 'drop'); const at = before ? cardNode(before) : null;
    if (at) at.before(line); else list.append(line);
  }
  function hideDrop() { $$('.drop').forEach((n) => n.remove()); }
  function endDrag() { S.drag = ''; hideDrop(); $$('.bcard.dragging').forEach((n) => n.classList.remove('dragging')); if (S.later) render(); }
  function moveTo(id, colId, before) {
    const from = colOf(id); if (!from) return null;
    const i = from.cards.indexOf(id);
    if (from.id === colId && (before === (from.cards[i + 1] || '') || before === id)) return null;      // where it is already
    return change('move', { cards: [id], column: colId, before });
  }
  async function nudge(dx, dy) {
    const id = S.sel || (document.activeElement && document.activeElement.dataset.card); const c = id && colOf(id);
    if (!c || S.view !== 'board') return;
    let r = null;
    if (dx) { const to = S.B.columns[S.B.columns.indexOf(c) + dx]; if (to) r = moveTo(id, to.id, ''); }
    else {
      // past the next card shown: with a filter on, the hidden ones between don't count as steps
      const ok = matcher(), seen = c.cards.filter((x) => x === id || ok(card(x))), i = seen.indexOf(id);
      if (dy < 0 && i > 0) r = moveTo(id, c.id, seen[i - 1]);
      if (dy > 0 && i < seen.length - 1) r = moveTo(id, c.id, c.cards[c.cards.indexOf(seen[i + 1]) + 1] || '');
    }
    if (r && await r) { const n = cardNode(id); if (n) { n.scrollIntoView({ block: 'nearest', inline: 'nearest' }); if (!$('#insp').contains(document.activeElement)) n.focus({ preventScroll: true }); } }
  }
  function pick(id, focus) {
    const a = document.activeElement; if (a && $('#insp').contains(a)) a.blur();      // what was being written is saved first
    S.sel = id;
    if (CS && CS.selection) { const d = id && card(id); CS.selection(d ? `Card: ${d.title}` : ''); }
    $$('.bcard').forEach((n) => n.setAttribute('aria-pressed', String(n.dataset.card === id)));
    renderInspector(true);
    if (focus) { const t = $('#insp textarea'); if (t) t.focus(); }
  }
  function unpick() { const id = S.sel; pick(''); const n = id && cardNode(id); if (n) n.focus({ preventScroll: true }); }

  /* --- writing a new card --- */
  function startAdding(colId) {
    if (!S.B || S.B.damaged) return;
    S.view = 'board';
    S.adding = { col: colId || (S.sel && colOf(S.sel) ? colOf(S.sel).id : S.B.columns[0].id), text: '' };
    render();
    const t = $('#new-card'); if (t) { t.focus(); t.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }
  }
  function composer(c) {
    const w = el('div', 'composer'), t = el('textarea', 'txt'); t.id = 'new-card'; t.rows = 2; t.maxLength = 200; t.placeholder = 'What is there to do?'; t.setAttribute('aria-label', `A new card in ${c.name}`);
    t.value = S.adding.text;
    t.addEventListener('input', () => { S.adding.text = t.value; });
    const go = async () => {
      const title = t.value.trim(); if (!title) { t.focus(); return; }
      S.adding.text = ''; t.value = '';
      const r = await change('add', { cards: [{ title }], column: c.id });
      if (!r) { if (S.adding && !S.adding.text) { S.adding.text = title; render(); } return; }
      const hidden = !matcher()(card(r.result[0]) || { title: '' });
      if (hidden) toast(`Added “${title}”: the filters hide it.`, '', { label: 'Show every card', run: clearFilters });
      const list = $(`.col-cards[data-col="${CSS.escape(c.id)}"]`); if (list) list.scrollTop = list.scrollHeight;
    };
    t.addEventListener('keydown', (e) => {
      if (e.isComposing) return;       // Enter picks a word while writing in some scripts
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); go(); }
      if (e.key === 'Escape') { e.stopPropagation(); S.adding = null; render(); }
    });
    const f = el('div', 'row'); f.append(btn('Add', 'btn small primary', go), btn('Close', 'btn small ghost', () => { S.adding = null; render(); }));
    w.append(t, f); return w;
  }

  /* --- columns --- */
  function askName(title, label, value, go, run) {
    modal((box, close) => {
      box.append(el('h2', '', title));
      const f = el('label', 'f'); f.append(el('span', '', label)); const i = el('input', 'txt'); i.maxLength = 60; i.value = value; f.append(i);
      const ok = async () => { if (!i.value.trim()) { i.focus(); return; } if (await run(i.value.trim())) close(); };
      i.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) ok(); });
      const foot = el('div', 'modal-foot'); foot.append(btn('Cancel', 'btn', close), btn(go, 'btn primary', ok));
      box.append(f, foot);
      setTimeout(() => i.select(), 0);
    });
  }
  const renameColumn = (c) => askName('Rename the column', 'Its name', c.name, 'Rename', (n) => change('column-set', { id: c.id, fields: { name: n } }));
  function columnMenu(c, i, at) {
    closeMenu();
    const m = el('div', 'menu'); m.id = 'col-menu'; m.setAttribute('role', 'menu');
    const item = (label, run, off) => { const b = btn(label, '', () => { closeMenu(); run(); }); b.setAttribute('role', 'menuitem'); b.disabled = !!off; m.append(b); };
    const cs = S.B.columns;
    item('Rename…', () => renameColumn(c));
    item(c.done ? 'The cards here aren’t finished' : 'The cards here are finished', () => change('column-set', { id: c.id, fields: { done: !c.done } }));
    item('Move left', () => change('column-move', { id: c.id, before: cs[i - 1].id }), i === 0);
    item('Move right', () => change('column-move', { id: c.id, before: cs[i + 2] ? cs[i + 2].id : '' }), i === cs.length - 1);
    item('Archive its cards', () => change('archive', { cards: c.cards.slice() }), !c.cards.length);
    item('Take out the column…', () => removeColumn(c), cs.length === 1);
    document.body.append(m);
    const r = at.getBoundingClientRect();
    m.style.top = `${Math.min(r.bottom + 4, innerHeight - m.offsetHeight - 8)}px`; m.style.left = `${Math.max(8, Math.min(r.right - m.offsetWidth, innerWidth - m.offsetWidth - 8))}px`;
    m.querySelector('button').focus();
    m.addEventListener('keydown', (e) => {
      const bs = $$('button:not(:disabled)', m), k = bs.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.stopPropagation(); closeMenu(); if (at.isConnected) at.focus(); }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); bs[(k + (e.key === 'ArrowDown' ? 1 : -1) + bs.length) % bs.length].focus(); }
    });
    setTimeout(() => document.addEventListener('pointerdown', outside, true), 0);
  }
  function outside(e) { const m = $('#col-menu'); if (!m || !m.contains(e.target)) closeMenu(); }
  function closeMenu() { const m = $('#col-menu'); if (m) m.remove(); document.removeEventListener('pointerdown', outside, true); }
  function removeColumn(c) {
    if (!c.cards.length) { change('column-remove', { id: c.id }); return; }
    modal((box, close) => {
      box.append(el('h2', '', `Take out ${c.name}`), el('p', '', `It has ${plural(c.cards.length, 'card')}. Undo brings the column back.`));
      const f = el('label', 'f'); f.append(el('span', '', 'Move its cards to')); const s = el('select', 'txt');
      for (const x of S.B.columns) if (x.id !== c.id) { const o = el('option', '', x.name); o.value = x.id; s.append(o); }
      f.append(s);
      const foot = el('div', 'modal-foot');
      foot.append(btn('Cancel', 'btn', close), btn('Take out', 'btn primary', async () => { if (await change('column-remove', { id: c.id, move_to: s.value })) close(); }));
      box.append(f, foot);
    });
  }

  /* --- labels --- */
  function colorPicker(value, on) {
    const w = el('div', 'colors'); w.setAttribute('role', 'group'); w.setAttribute('aria-label', 'Colour');
    for (let i = 0; i < 8; i++) {
      const b = btn('', 'color', () => { $$('button', w).forEach((x, k) => x.setAttribute('aria-pressed', String(k === i))); on(i); });
      b.style.setProperty('--lc', `var(--a${i})`); b.setAttribute('aria-label', `Colour ${i + 1}`); b.setAttribute('aria-pressed', String(i === value)); w.append(b);
    }
    return w;
  }
  function openLabels() {
    modal((box, close) => {
      const draw = () => {
        box.replaceChildren(el('h2', '', 'Labels'), el('p', '', 'Sort the cards your way. Taking out a label takes it off its cards (Undo brings it back).'));
        for (const l of S.B.labels) {
          const row = el('div', 'lrow'); const i = el('input', 'txt'); i.value = l.name; i.maxLength = 60; i.setAttribute('aria-label', `Name of ${l.name}`);
          i.addEventListener('change', async () => { if (!i.value.trim() || i.value.trim() === l.name) { i.value = l.name; return; } if (!await change('label-set', { id: l.id, fields: { name: i.value } })) i.value = l.name; });
          row.append(i, colorPicker(l.color, (c) => change('label-set', { id: l.id, fields: { color: c } })),
            iconBtn(IC.x, `Take out ${l.name}`, '', async () => { if (await change('label-remove', { id: l.id })) draw(); }));
          box.append(row);
        }
        const row = el('div', 'lrow new'); const i = el('input', 'txt'); i.placeholder = 'A new label'; i.maxLength = 60; i.setAttribute('aria-label', 'A new label');
        let color = S.B.labels.length % 8;
        const add = async () => { if (!i.value.trim()) { i.focus(); return; } if (await change('label-add', { name: i.value, color })) { draw(); $('.lrow.new input', box).focus(); } };
        i.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) add(); });
        row.append(i, colorPicker(color, (c) => { color = c; }), btn('Add', 'btn small', add));
        const foot = el('div', 'modal-foot'); foot.append(btn('Done', 'btn primary', close));
        box.append(row, foot);
      };
      draw();
    });
  }

  /* ------------------------------------------------------------------ the archive */
  function renderArchive() {
    const box = $('#v-archive'), ok = matcher();
    const xs = Object.entries(S.B.archived).filter(([, c]) => ok(c)).sort((a, b) => b[1].archived - a[1].archived);
    if (!xs.length) {
      const b = el('div', 'blank'), w = el('div');
      w.append(el('h2', '', filtering() && Object.keys(S.B.archived).length ? 'No archived card matches' : 'Nothing archived'), el('p', '', 'Archived cards are kept here, and go back on the board with a click.'));
      b.append(w); box.replaceChildren(b); return;
    }
    const page = el('div', 'arch');
    for (const [id, c] of xs) {
      const row = el('div', 'arow'); row.dataset.card = id;
      const t = el('div', 't'); t.append(el('b', '', c.title), el('span', '', `Archived ${new Date(c.archived).toLocaleDateString()}${col(c.from) ? ` from ${col(c.from).name}` : ''}`));
      row.append(t);
      for (const l of c.labels || []) { const x = labelOf(l); if (x) row.append(labelChip(x)); }
      row.append(btn('Put it back', 'btn small', async () => {
        const r = await change('restore', { cards: [id] });
        if (r) toast(`“${c.title}” is back in ${(col(r.result.restored[id]) || { name: 'the board' }).name}.`);
      }));
      page.append(row);
    }
    box.replaceChildren(page);
  }

  /* ------------------------------------------------------------------ the inspector */
  function renderInspector(force) {
    const box = $('#insp'), c = card(S.sel);
    box.hidden = !c || S.view !== 'board';
    if (box.hidden) { box.textContent = ''; box.dataset.card = ''; box.dataset.was = ''; return; }
    const was = JSON.stringify([c, (colOf(S.sel) || {}).id, S.B.labels, S.B.columns.map((x) => [x.id, x.name]), (c.links || []).map(refOf)]);
    if (!force && box.dataset.card === S.sel && box.dataset.was === was) return;
    // someone is writing here: what they write isn't taken away; the rest shows when they leave the field
    const a = document.activeElement;
    if (!force && box.dataset.card === S.sel && box.contains(a) && a.matches('textarea, input:not([type=checkbox])') && a.dataset.was !== undefined && a.value !== a.dataset.was) return;
    const focus = box.dataset.card === S.sel && box.contains(a) ? a.dataset.f : '', top = box.scrollTop;
    const same = box.dataset.card === S.sel;
    box.dataset.card = S.sel; box.dataset.was = was;
    drawInspector(box, S.sel, c);
    if (same) box.scrollTop = top; else box.scrollTop = 0;
    if (focus) { const n = box.querySelector(`[data-f="${CSS.escape(focus)}"]`); if (n) n.focus({ preventScroll: true }); }
  }
  function drawInspector(box, id, c) {
    box.textContent = '';
    const field = (n, f, value) => { n.dataset.f = f; n.value = value; n.dataset.was = value; return n; };
    const saves = (n, key, get = () => n.value) => n.addEventListener('change', async () => {
      const v = get();
      n.dataset.was = n.value;
      if (!await save(id, { [key]: v })) renderInspector(true);
    });
    const head = el('div', 'insp-head');
    const t = field(el('textarea', 'txt title'), 'title', c.title); t.rows = 1; t.maxLength = 200; t.setAttribute('aria-label', 'Title');
    t.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); t.blur(); } });
    t.addEventListener('input', () => grow(t)); saves(t, 'title');
    head.append(t, iconBtn(IC.x, 'Close (Esc)', '', unpick)); box.append(head);
    const two = el('div', 'two');
    const lab = (text, n) => { const f = el('label', 'f'); f.append(el('span', '', text), n); return f; };
    const sc = el('select', 'txt'); sc.dataset.f = 'column';
    for (const x of S.B.columns) { const o = el('option', '', x.name); o.value = x.id; sc.append(o); }
    sc.value = (colOf(id) || {}).id; sc.addEventListener('change', () => change('move', { cards: [id], column: sc.value }));
    const due = el('input', 'txt'); due.type = 'date'; field(due, 'due', c.due || '');
    due.addEventListener('change', () => { if (due.value && due.value < '1000') return; due.dataset.was = due.value; save(id, { due: due.value }); });      // a year half typed is 0002
    two.append(lab('Column', sc), lab('Due', due)); box.append(two);
    const who = field(el('input', 'txt'), 'person', c.person || ''); who.maxLength = 80; who.setAttribute('list', 'dl-people'); who.placeholder = 'Who works on it'; saves(who, 'person');
    box.append(lab('Person', who));

    const ls = el('section', 'sec'); ls.append(el('h3', '', 'Labels'));
    const chips = el('div', 'labels pick');
    for (const l of S.B.labels) {
      const on = (c.labels || []).includes(l.id); const b = btn(l.name, 'label', () => save(id, (now) => ({ labels: on ? (now.labels || []).filter((x) => x !== l.id) : [...new Set([...(now.labels || []), l.id])] })));
      b.style.setProperty('--lc', `var(--a${l.color})`); b.setAttribute('aria-pressed', String(on)); b.dataset.f = `label:${l.id}`; chips.append(b);
    }
    if (!S.B.labels.length) chips.append(el('span', 'help', 'No labels yet: add some with Labels, above.'));
    ls.append(chips); box.append(ls);

    const ds = el('section', 'sec'); ds.append(el('h3', '', 'Description'));
    const d = field(el('textarea', 'txt'), 'description', c.description || ''); d.rows = 4; d.maxLength = 20000; d.setAttribute('aria-label', 'Description'); d.addEventListener('input', () => grow(d)); saves(d, 'description');
    ds.append(d); box.append(ds);

    box.append(checklistSec(id, c, field), linksSec(id, c));
    const foot = el('div', 'insp-foot');
    foot.append(el('span', 'help', `Made ${new Date(c.created).toLocaleDateString()}`), btn('Archive', 'btn small', () => archive(id), 'Off the board, kept in the archive'));
    box.append(foot);
    grow(t); grow(d);
  }
  function grow(t) { t.style.height = 'auto'; t.style.height = `${Math.min(420, t.scrollHeight + 2)}px`; }
  function checklistSec(id, c, field) {
    const ck = c.checklist || [], s = el('section', 'sec'), h = el('h3', '', 'Checklist'); if (ck.length) h.append(el('em', '', `${ck.filter((x) => x.done).length}/${ck.length}`));
    s.append(h);
    const put = (next) => save(id, (now) => ({ checklist: next(now.checklist || []) }));
    const ul = el('ul', 'check');
    ck.forEach((x, i) => {
      const li = el('li', x.done ? 'done' : ''); const b = el('input'); b.type = 'checkbox'; b.checked = !!x.done; b.dataset.f = `ck:${i}`; b.setAttribute('aria-label', x.text);
      b.addEventListener('change', () => put((l) => l.map((y, k) => (k === i ? { ...y, done: b.checked } : y))));
      const t = field(el('input', 'txt'), `ct:${i}`, x.text); t.maxLength = 300; t.setAttribute('aria-label', `Line ${i + 1}`);
      t.addEventListener('change', async () => { t.dataset.was = t.value; const v = t.value.trim(); if (!await put((l) => (v ? l.map((y, k) => (k === i ? { ...y, text: v } : y)) : l.filter((y, k) => k !== i)))) renderInspector(true); });
      t.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) t.blur(); });
      li.append(b, t, iconBtn(IC.x, `Take out “${x.text}”`, '', () => put((l) => l.filter((y, k) => k !== i)))); ul.append(li);
    });
    s.append(ul);
    const n = field(el('input', 'txt'), 'ck:new', ''); n.placeholder = 'Add a line'; n.maxLength = 300; n.setAttribute('aria-label', 'Add a line to the checklist');
    const add = async () => { const v = n.value.trim(); if (!v) return; n.value = ''; if (!await put((l) => [...l, { text: v, done: false }])) { const again = $('[data-f="ck:new"]'); if (again) again.value = v; } };
    n.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) add(); });
    n.addEventListener('change', add);
    s.append(n); return s;
  }
  function linksSec(id, c) {
    const s = el('section', 'sec'), links = c.links || []; s.append(el('h3', '', 'About'));
    const ul = el('ul', 'links');
    for (const r of links) {
      const x = refOf(r), k = kindOf(r), li = el('li', x.there ? '' : 'gone'); li.dataset.ref = r;
      const b = btn('', 'link', () => openRef(r), x.there ? `${(KIND[k] || [k])[0]}: show it` : 'Not in the project any more'); b.append(icon(IC[k] || IC.asset), el('span', '', x.name), el('small', '', (KIND[k] || [k])[0])); b.disabled = !x.there || !EMB;
      li.append(b, iconBtn(IC.x, `Take out the link to ${x.name}`, '', () => save(id, (now) => ({ links: (now.links || []).filter((y) => y !== r) })))); ul.append(li);
    }
    s.append(ul);
    const q = el('input', 'txt'); q.placeholder = 'Link a scene, character, chart or asset'; q.setAttribute('aria-label', 'Find something to link'); q.dataset.f = 'link:new'; q.dataset.was = ''; q.autocomplete = 'off';
    const out = el('ul', 'found'); out.hidden = true; let timer = 0, turn = 0;
    const find = async () => {
      const me = ++turn;
      try {
        const r = await api('GET', `/api/production/targets?q=${encodeURIComponent(q.value.trim())}`);
        if (me !== turn || !q.isConnected) return;
        const xs = r.targets.filter((x) => !links.includes(x.ref));
        out.replaceChildren(...xs.map((x) => {
          const li = el('li'), k = kindOf(x.ref), b = btn('', 'link', () => { q.value = ''; save(id, (now) => ({ links: [...new Set([...(now.links || []), x.ref])] })); }); b.append(icon(IC[k]), el('span', '', x.name), el('small', '', `${KIND[k][0]}${x.act ? ` · act ${x.act}` : ''}`)); li.append(b); return li;
        }));
        if (!xs.length) out.append(el('li', 'help', 'Nothing in the project has that name.'));
        out.hidden = false;
      } catch (e) { toast(e.message, 'bad'); }
    };
    q.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(find, 180); });
    q.addEventListener('focus', find);
    q.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.isComposing) { const b = $('button', out); if (b && !out.hidden && q.value.trim()) b.click(); }
      if (e.key === 'Escape' && !out.hidden) { e.stopPropagation(); turn++; out.hidden = true; }
    });
    s.append(q, out); return s;
  }
  function openRef(r) {
    const k = kindOf(r); if (!KIND[k] || !EMB) return;
    CS.navigate(KIND[k][1], { [k]: idOf(r) });
  }

  /* ------------------------------------------------------------------ links from elsewhere */
  function reveal(id) {
    if (S.B.archived[id]) { S.view = 'archive'; clearFilters(); const n = $(`.arow[data-card="${CSS.escape(id)}"]`); if (n) n.scrollIntoView({ block: 'center' }); return; }
    if (!card(id)) { toast('That card isn’t on the board any more.', 'bad'); return; }
    S.view = 'board';
    if (!matcher()(card(id))) clearFilters(); else render();
    pick(id);
    const n = cardNode(id); if (n) n.scrollIntoView({ block: 'center', inline: 'center' });
  }
  if (CS.register) CS.register({
    async flush() {        // what is being written is saved before the project closes
      const a = document.activeElement; if (a && a.matches && a.matches('input, textarea')) a.blur();
      await queue;
    },
    async navigate(t) {
      if (!t) return;
      if (!S.B || (t.card && !card(t.card))) await load();
      if (!S.B || S.B.damaged) return;
      if (t.card) reveal(t.card);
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
  statusHints($('#app'), (t) => (t.closest('.bcard') ? 'card' : t.closest('.col-cards, .col') ? 'column' : ''), {
    card: [{ mouse: 'left', text: 'Pick · drag: to another place' }, { mouse: 'right', text: 'Menu', menu: true },
      { action: 'production.left', text: 'Column before' }, { action: 'production.right', text: 'Next column' }, { action: 'production.archive', text: 'Archive' }],
    column: [{ mouse: 'right', text: 'Menu', menu: true }, { action: 'production.add', text: 'Add a card' }, { action: 'production.find', text: 'Search' }, { action: 'production.undo', text: 'Undo' }],
  });
  /* ------------------------------------------------------------------ wiring */
  $$('#views-seg button').forEach((b) => b.addEventListener('click', () => setView(b.dataset.view)));
  $('#btn-add').addEventListener('click', () => startAdding());
  $('#btn-labels').addEventListener('click', openLabels);
  $('#btn-undo').addEventListener('click', () => undo('undo'));
  $('#btn-redo').addEventListener('click', () => undo('redo'));
  let qTimer = 0;
  $('#q').addEventListener('input', () => { clearTimeout(qTimer); qTimer = setTimeout(() => { S.q = $('#q').value; render(); }, 140); });
  $('#q').addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); $('#q').value = ''; S.q = ''; render(); $('#q').blur(); } });
  document.addEventListener('pointerdown', (e) => { S.down = !e.target.closest('select, option, input[type=date]'); }, true);
  const up = () => { S.down = false; setTimeout(() => { if (S.later) render(); }, 0); };
  for (const t of ['pointerup', 'pointercancel']) document.addEventListener(t, up, true);
  window.addEventListener('blur', up);
  const typing = (t) => !!(t && t.closest && t.closest('input:not([type=checkbox]), textarea, select'));
  const ACTIONS = {
    'production.add': () => startAdding(),
    'production.undo': () => { if (S.B && !S.B.damaged && S.B.undo) undo('undo'); },
    'production.redo': () => { if (S.B && !S.B.damaged && S.B.redo) undo('redo'); },
    'production.archive': () => { const f = document.activeElement && document.activeElement.dataset.card; if (S.B && !S.B.damaged && S.view === 'board') archive(S.sel || f); },
    'production.rename': () => {
      const f = document.activeElement && document.activeElement.dataset.card;
      if (!S.B || S.B.damaged || !(S.sel || f)) return;
      if (!S.sel) pick(f);
      const t = $('#insp textarea.title'); if (t) { t.focus(); t.select(); }
    },
    'production.left': () => nudge(-1, 0), 'production.right': () => nudge(1, 0), 'production.up': () => nudge(0, -1), 'production.down': () => nudge(0, 1),
    'production.find': () => { $('#q').focus(); $('#q').select(); },
    'production.board': () => setView('board'), 'production.archived': () => setView('archive'),
  };
  document.addEventListener('keydown', (e) => {
    if (!$('#modal').hidden || $('#col-menu')) return;
    if (e.key === 'Escape') { if (S.sel) unpick(); return; }
    const id = K ? K.find(e, 'production') : null;
    if (!id || typing(e.target)) return;      // in a field Ctrl+Z is the field's own, and Alt+Left moves in the text
    const run = ACTIONS[id];
    if (run) { e.preventDefault(); run(); }
  });
  // The right-click menu (and Shift+F10 or the Menu key): a card is picked first, as in an editor, then its actions;
  // on a column's empty space, a new card there. Inside Cassetto only (CassettoMenu, /shared/menu.js).
  if (window.CassettoMenu) {
    const onBoard = () => S.B && !S.B.damaged && S.view === 'board';
    window.CassettoMenu.bind($('#app'), {
      item: '.bcard[data-card]',
      select: (n) => { if (S.sel !== n.dataset.card) pick(n.dataset.card); },
      items: () => !onBoard() ? [] : [
        { label: 'Rename…', action: 'production.rename', run: ACTIONS['production.rename'] },
        '-',
        { label: 'Move to the column before', action: 'production.left', run: ACTIONS['production.left'] },
        { label: 'Move to the next column', action: 'production.right', run: ACTIONS['production.right'] },
        { label: 'Move up', action: 'production.up', run: ACTIONS['production.up'] },
        { label: 'Move down', action: 'production.down', run: ACTIONS['production.down'] },
        '-',
        { label: 'Archive', action: 'production.archive', danger: true, run: ACTIONS['production.archive'] },
      ],
      empty: (ev) => {
        if (!onBoard()) return [];
        const c = ev && ev.target && ev.target.closest ? ev.target.closest('[data-col]') : null;
        if (ev && ev.type === 'contextmenu' && !c) return [];          // the inspector, the bar: no menu of the board's
        return [
          { label: c ? 'Add a card here' : 'Add a card', action: 'production.add', run: () => startAdding(c ? c.dataset.col : undefined) },
          '-',
          { label: 'Undo', action: 'production.undo', disabled: !S.B.undo, run: ACTIONS['production.undo'] },
          { label: 'Redo', action: 'production.redo', disabled: !S.B.redo, run: ACTIONS['production.redo'] },
        ];
      },
    });
  }
  if (CS.on) {
    CS.on('production.changed', () => reloadSoon());
    // a scene, a character, a chart or a file got another name, or is gone
    for (const t of ['world.changed', 'puzzles.changed', 'characters.changed', 'assets.changed']) CS.on(t, () => reloadSoon(600));
    CS.on('activate', () => reloadSoon(50));
    CS.on('project.opened', () => { S.sel = ''; S.adding = null; S.json = ''; reloadSoon(50); });
  }
  load();
})();
