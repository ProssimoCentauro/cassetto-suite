/* The agent panel: an AI agent working with the project, beside the work in every module.
 *
 * Any agent that speaks the Agent Client Protocol (Claude Code, Codex, Gemini CLI, goose, OpenCode…). Cassetto
 * starts it and gives it Cassetto's MCP server (the project's tools) and the MCP servers chosen in the panel's
 * settings (a game engine's, Blender's…). The conversation is the server's (/api/agent/…), so every module's panel shows the
 * same one; what the panel keeps between modules (folded or open, its size, the message being written) is the
 * shell's (cassetto.agentUi).
 *
 * Where it goes: the shell's dock, a column on the right of the window, the same in every module (the shell's
 * top bar shows and hides it, as it does the project tree on the left). It follows the module on screen: what
 * goes with a message and the examples it offers. Only inside Cassetto: the module pages never load it.
 */
(function () {
  'use strict';
  const C = window.cassetto;
  if (!C || !C.embedded || !C.agentUi || window.CassettoAgent) return;

  /* ------------------------------------------------------------------ helpers */
  function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function svg(d, cls) {
    const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('aria-hidden', 'true'); if (cls) s.setAttribute('class', cls);
    s.innerHTML = `<path d="${d}" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>`;
    return s;
  }
  function button(label, cls, onClick, title) {
    const b = el('button', cls || 'ag-btn'); b.type = 'button';
    if (label instanceof Node) b.append(label); else if (label != null) b.textContent = label;
    if (onClick) b.addEventListener('click', onClick); if (title) { b.title = title; b.setAttribute('aria-label', title); }
    return b;
  }
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const I = {
    spark: 'M8 1.8v3M8 11.2v3M1.8 8h3M11.2 8h3M3.6 3.6l2 2M10.4 10.4l2 2M12.4 3.6l-2 2M5.6 10.4l-2 2',
    send: 'M8 13V3.5M3.8 7.5 8 3.3l4.2 4.2',
    stop: 'M4.5 4.5h7v7h-7z',
    plus: 'M8 3v10M3 8h10',
    more: 'M3.5 8h.01M8 8h.01M12.5 8h.01',
    down: 'M4 6l4 4 4-4',
    up: 'M4 10l4-4 4 4',
    gear: 'M2.5 4.5h6M11.5 4.5h2M2.5 11.5h2M7.5 11.5h6M10 3v3M6 10v3',
    clip: 'M13 7.4 8.1 12.3a3.2 3.2 0 0 1-4.5-4.5l5-5a2.1 2.1 0 0 1 3 3l-5 5a1 1 0 0 1-1.5-1.5L9.7 4.7',
    image: 'M2.5 3h11v10h-11z M2.5 10.5l3.2-3.2 3 3 1.8-1.8 3 3 M10.5 6.2h.01',
    video: 'M2 4h8.5v8H2z M10.5 7l3.5-2v6l-3.5-2',
    audio: 'M6 11.5V3.5l7-1.5v8 M6 11.5a1.8 1.8 0 1 1-3.6 0 1.8 1.8 0 0 1 3.6 0z M13 10a1.8 1.8 0 1 1-3.6 0 1.8 1.8 0 0 1 3.6 0z',
    file: 'M4 1.8h5l3 3v9.4H4z M9 1.8v3h3',
    read: 'M2 3.5h4.5a1.5 1.5 0 0 1 1.5 1.5v8a1.2 1.2 0 0 0-1.2-1.2H2z M14 3.5H9.5A1.5 1.5 0 0 0 8 5v8a1.2 1.2 0 0 1 1.2-1.2H14z',
    edit: 'M10.5 2.5l3 3L6 13H3v-3z',
    del: 'M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 9h5.8l.6-9',
    move: 'M2.5 8h11M10.5 5l3 3-3 3',
    search: 'M7 11.5a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9zM10.3 10.3l3.2 3.2',
    exec: 'M2.5 3.5h11v9h-11z M5 7l2 1.5L5 10M8.5 10.5h2.5',
    think: 'M8 2.5a4 4 0 0 0-2.4 7.2V12h4.8V9.7A4 4 0 0 0 8 2.5zM6.2 14h3.6',
    fetch: 'M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM2 8h12M8 2c1.6 1.7 2.4 3.7 2.4 6S9.6 12.3 8 14M8 2C6.4 3.7 5.6 5.7 5.6 8s.8 4.3 2.4 6',
    other: 'M5.5 2.5 3 5l2.5 2.5M10.5 8.5 13 11l-2.5 2.5M9.5 3 6.5 13',
    ok: 'M3.5 8.5l3 3 6-7',
    bad: 'M4.5 4.5l7 7M11.5 4.5l-7 7',
    dot: 'M8 8h.01',
    eye: 'M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8z M8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
    noeye: 'M2 2l12 12M6.6 6.6a2 2 0 0 0 2.8 2.8M4.2 4.4C2.5 5.6 1.5 8 1.5 8s2.5 4.5 6.5 4.5c1.3 0 2.4-.4 3.4-1M7 3.6c.3 0 .7-.1 1-.1 4 0 6.5 4.5 6.5 4.5s-.5 1-1.6 2.2',
    log: 'M3 3.5h10M3 6.5h10M3 9.5h6M3 12.5h8',
    big: 'M9.5 2.5h4v4M13.5 2.5 9 7M6.5 13.5h-4v-4M2.5 13.5 7 9',
    small: 'M13.5 6.5h-4v-4M9.5 6.5l4.5-4.5M2.5 9.5h4v4M6.5 9.5 2 14',
    hide: 'M2.5 3.5h11v9h-11z M10 3.5v9 M5.2 6.3 6.9 8l-1.7 1.7',
    goto: 'M6 3.5H3.5v9h9V10M9 2.5h4.5V7M13.5 2.5 7.5 8.5',
  };
  const KIND_ICON = { read: I.read, edit: I.edit, delete: I.del, move: I.move, search: I.search, execute: I.exec, think: I.think, fetch: I.fetch, switch_mode: I.move, other: I.other };
  const mod = () => C.module || '';
  const ui = () => C.agentUi.get();
  const setUi = (p) => C.agentUi.set(p);

  /* ------------------------------------------------------------------ markdown, a little */
  function inline(text, into) {
    // `code`, **bold**, *italic*, [text](https://…), bare links; everything else as text
    // _italic_ only as a word of its own: the underscores inside ids and paths (cinema_street) stay as written
    const re = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\s][^*\n]*\*|(?<![\w/\\.-])_[^_\s][^_\n]*_(?![\w]))|(\[[^\]\n]+\]\((https?:\/\/[^)\s]+)\))|(https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])/g;
    let last = 0, m;
    while ((m = re.exec(text))) {
      if (m.index > last) into.append(document.createTextNode(text.slice(last, m.index)));
      if (m[1]) into.append(el('code', '', m[1].slice(1, -1)));
      else if (m[2]) into.append(el('strong', '', m[2].slice(2, -2)));
      else if (m[3]) into.append(el('em', '', m[3].slice(1, -1)));
      else {
        const href = m[5] || m[6], label = m[4] ? m[4].slice(1, m[4].indexOf('](')) : href;
        const a = el('a', '', label); a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer'; into.append(a);
      }
      last = re.lastIndex;
    }
    if (last < text.length) into.append(document.createTextNode(text.slice(last)));
  }
  function markdown(src) {
    const out = el('div', 'ag-md');
    const lines = String(src || '').replace(/\r/g, '').split('\n');
    let i = 0, list = null, para = null;
    const endPara = () => { para = null; };
    const endList = () => { list = null; };
    while (i < lines.length) {
      const line = lines[i];
      const fence = line.match(/^\s*```(\S*)/);
      if (fence) {
        endPara(); endList();
        const body = [];
        i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) body.push(lines[i++]);
        i++;
        const pre = el('pre'); const code = el('code', '', body.join('\n')); if (fence[1]) code.dataset.lang = fence[1];
        pre.append(code); out.append(pre); continue;
      }
      if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        endPara(); endList();
        const cells = (l) => l.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
        const wrap = el('div', 'ag-table'); const t = el('table'); const head = el('tr');
        for (const c of cells(line)) { const th = el('th'); inline(c, th); head.append(th); }
        t.append(head); i += 2;
        while (i < lines.length && /^\s*\|/.test(lines[i])) {
          const tr = el('tr'); for (const c of cells(lines[i])) { const td = el('td'); inline(c, td); tr.append(td); }
          t.append(tr); i++;
        }
        wrap.append(t); out.append(wrap); continue;
      }
      const h = line.match(/^(#{1,4})\s+(.*)/);
      const li = line.match(/^\s*([-*•]|\d+[.)])\s+(.*)/);
      if (!line.trim()) { endPara(); endList(); i++; continue; }
      if (h) { endPara(); endList(); const e = el('p', 'ag-h'); inline(h[2], e); out.append(e); i++; continue; }
      if (li) {
        endPara();
        const ordered = /\d/.test(li[1]);
        if (!list || list.tagName !== (ordered ? 'OL' : 'UL')) { list = el(ordered ? 'ol' : 'ul'); out.append(list); }
        const e = el('li'); inline(li[2], e); list.append(e); i++; continue;
      }
      if (/^\s*>\s?/.test(line)) { endPara(); endList(); const q = el('blockquote'); inline(line.replace(/^\s*>\s?/, ''), q); out.append(q); i++; continue; }
      endList();
      if (!para) { para = el('p'); out.append(para); } else para.append(el('br'));
      inline(line, para); i++;
    }
    return out;
  }

  /* ------------------------------------------------------------------ state */
  const A = {
    root: null, list: null, input: null, sendBtn: null, head: null, ctxChip: null,
    seq: 0, epoch: '', meta: null, items: new Map(), nodes: new Map(), open: new Set(),
    polling: false, settings: null, stick: true, gen: 0, abort: null, autoTried: false, busySince: 0,
    files: [],      // attached to the next message: {path, name, size, kind, thumb?}
  };

  /* ------------------------------------------------------------------ where the panel goes: the shell's dock */
  function mount() {
    const dock = document.querySelector('#agent-dock'); if (!dock) return;
    const panel = el('section', 'ag-panel'); panel.setAttribute('aria-label', 'Agent');
    A.root = panel;
    const edge = el('div', 'ag-edge'); edge.setAttribute('role', 'separator'); edge.setAttribute('aria-orientation', 'vertical');
    edge.setAttribute('aria-label', 'Drag to make the agent wider or narrower'); edge.tabIndex = 0;
    dock.append(edge, panel);
    dragWidth(dock, edge);
    build();
    applyUi();
    C.on('agent.ui', () => { applyUi(); requestAnimationFrame(grow); autoConnect(); });
    C.on('agent.focus', () => { if (ui().open !== true) setOpen(true); focusInput(); });
    // another module on screen: what goes with a message, and what to try, follow it
    C.on('module', () => { renderContext(); if (A.list) { const c = A.list.querySelector('.ag-status'); if (c) c._key = ''; renderStatusCard(); } });
    C.on('screen', () => renderContext());
    for (const t of ['act', 'state', 'world.changed', 'characters.changed', 'puzzles.changed']) C.on(t, () => setTimeout(renderContext, 400));
    document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); else { A.gen++; if (A.abort) A.abort.abort(); } });
    poll();
  }

  function applyUi() {
    const u = ui();
    const open = u.open === true;
    A.root.classList.toggle('folded', !open);
    document.documentElement.classList.toggle('ag-folded', !open);
    const big = !!u.big && open;
    A.root.classList.toggle('big', big);
    const dock = A.root.parentNode;
    if (dock) dock.style.setProperty('--ag-w', `${big ? Math.min(760, Math.round(innerWidth * 0.5)) : Math.min(620, Math.max(300, Number(u.width) || 380))}px`);
    const b = A.head && A.head.querySelector('.ag-big');
    if (b) { b.replaceChildren(svg(big ? I.small : I.big)); b.title = big ? 'Make the agent narrower' : 'Give the agent more room'; b.setAttribute('aria-label', b.title); }
    if (A.input && document.activeElement !== A.input && typeof u.draft === 'string' && u.draft !== A.input.value) { A.input.value = u.draft; grow(); }
  }
  function setOpen(open) { setUi({ open }); applyUi(); if (open) { requestAnimationFrame(grow); scrollDown(true); autoConnect(); } }
  // the agent picked before gets ready as the panel shows (once)
  function autoConnect() {
    if (A.autoTried || !A.meta || A.meta.status !== 'off' || !A.meta.agent || ui().open !== true) return;
    A.autoTried = true;
    C.api('POST', '/api/agent/connect', { auto: true }).catch(() => {});
  }
  function toggleBig() { setUi({ big: !ui().big, open: true }); applyUi(); scrollDown(true); }

  function dragWidth(col, edge) {
    let start = null;
    const width = () => Math.min(620, Math.max(300, Number(ui().width) || 380));
    edge.addEventListener('pointerdown', (e) => {
      if (ui().open !== true) return;
      if (ui().big) setUi({ big: false });
      start = { x: e.clientX, w: width() }; edge.setPointerCapture(e.pointerId); edge.classList.add('on'); e.preventDefault();
    });
    edge.addEventListener('pointermove', (e) => {
      if (!start) return;
      col.style.setProperty('--ag-w', `${Math.min(620, Math.max(300, start.w - (e.clientX - start.x)))}px`);
    });
    const end = (e) => {
      if (!start) return;
      const w = parseInt(getComputedStyle(col).getPropertyValue('--ag-w'), 10) || 380;
      start = null; edge.classList.remove('on'); setUi({ width: w });
      try { edge.releasePointerCapture(e.pointerId); } catch (x) { /* gone */ }
    };
    edge.addEventListener('pointerup', end); edge.addEventListener('pointercancel', end);
    edge.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault(); setUi({ width: width() + (e.key === 'ArrowLeft' ? 20 : -20) }); applyUi();
    });
  }

  /* ------------------------------------------------------------------ the panel */
  function build() {
    const head = el('header', 'ag-head'); A.head = head;
    A.cbar = el('div', 'ag-cbar'); A.cbar.hidden = true;     // a contribution to Cassetto is on (/contribute)
    A.root.append(head, A.cbar);
    A.list = el('div', 'ag-list'); A.list.setAttribute('role', 'log'); A.list.setAttribute('aria-live', 'polite');
    A.list.addEventListener('scroll', () => { A.stick = A.list.scrollHeight - A.list.scrollTop - A.list.clientHeight < 40; });
    A.root.append(A.list);

    const foot = el('footer', 'ag-foot');
    const box = el('div', 'ag-box');
    A.input = el('textarea', 'ag-input'); A.input.rows = 2; A.input.placeholder = 'Ask, or tell it what to change…';
    A.input.setAttribute('aria-label', 'Message to the agent');
    A.input.value = ui().draft || '';
    A.input.addEventListener('input', () => { grow(); setUi({ draft: A.input.value }); renderSlash(); });
    A.input.addEventListener('keydown', onKey);
    A.slash = el('div', 'ag-slash'); A.slash.hidden = true; A.slash.setAttribute('role', 'listbox');
    const top = el('div', 'ag-row top');
    A.ctxChip = button('', 'ag-ctx', () => toggleContext()); A.ctxChip.setAttribute('aria-pressed', 'true');
    top.append(A.ctxChip);
    A.atts = el('div', 'ag-atts'); A.atts.hidden = true; A.atts.setAttribute('aria-label', 'Files attached to the message');
    const row = el('div', 'ag-row');
    A.pills = el('div', 'ag-pills');
    A.attachBtn = button(svg(I.clip), 'ag-icon ag-attach', pickFiles, 'Attach photos, videos or files');
    A.picker = el('input'); A.picker.type = 'file'; A.picker.multiple = true; A.picker.hidden = true;
    A.picker.addEventListener('change', () => { const fl = [...A.picker.files]; A.picker.value = ''; uploadFiles(fl); });
    A.sendBtn = button(svg(I.send), 'ag-send', () => (busy() ? stop() : send()), 'Send (Enter)');
    row.append(A.attachBtn, A.pills, el('span', 'ag-grow'), A.sendBtn);
    box.append(A.slash, top, A.atts, A.input, row, A.picker);
    A.input.addEventListener('paste', (e) => {
      const fl = [...((e.clipboardData && e.clipboardData.files) || [])];
      if (fl.length) { e.preventDefault(); uploadFiles(fl); }
    });
    // files dragged from the desktop or a file manager onto the message box
    let depth = 0;
    const hasFiles = (e) => [...((e.dataTransfer && e.dataTransfer.types) || [])].includes('Files');
    box.addEventListener('dragenter', (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth++; box.classList.add('drop'); });
    box.addEventListener('dragover', (e) => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
    box.addEventListener('dragleave', () => { if (depth && --depth === 0) box.classList.remove('drop'); });
    box.addEventListener('drop', (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault(); depth = 0; box.classList.remove('drop');
      uploadFiles([...e.dataTransfer.files]);
    });
    foot.append(box);
    A.root.append(foot);
    A.root.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return;
      if (busy()) { e.stopPropagation(); stop(); }
    });
    renderHead(); renderContext(); grow();
  }
  const busy = () => A.meta && A.meta.status === 'busy';
  // the box fits what is written (up to 170 px); while the panel is hidden there is nothing to measure, so it waits
  function grow() {
    if (!A.input || !A.input.offsetParent) return;
    A.input.style.height = 'auto'; A.input.style.height = `${Math.min(170, Math.max(A.input.scrollHeight, 38))}px`;
  }
  function focusInput() { if (A.input) setTimeout(() => A.input.focus(), 30); }

  function onKey(e) {
    // the whole command written already (/contribute): Enter sends it, it doesn't pick it again
    const typed = A.input.value.trim().toLowerCase();
    if (e.key === 'Enter' && !A.slash.hidden && [...A.slash.querySelectorAll('[role="option"] b')].some((b) => b.textContent.toLowerCase() === typed)) A.slash.hidden = true;
    if (!A.slash.hidden &&(e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Tab' || (e.key === 'Enter' && A.slash.querySelector('[aria-selected="true"]')))) {
      const opts = [...A.slash.querySelectorAll('[role="option"]')];
      let i = opts.findIndex((o) => o.getAttribute('aria-selected') === 'true');
      if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); if (opts[Math.max(0, i)]) opts[Math.max(0, i)].click(); return; }
      e.preventDefault(); i = (i + (e.key === 'ArrowDown' ? 1 : -1) + opts.length) % opts.length;
      opts.forEach((o, k) => o.setAttribute('aria-selected', String(k === i))); return;
    }
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!busy() || A.input.value.trim()) send(); }
    else if (e.key === 'Escape') { if (!A.slash.hidden) { A.slash.hidden = true; e.preventDefault(); e.stopPropagation(); } }
  }
  function renderSlash() {
    // Cassetto's own commands (/contribute) first, then the agent's
    const own = (A.meta && A.meta.own_commands) || [];
    const cmds = [...own, ...((A.meta && A.meta.commands) || []).filter((c) => !own.some((o) => o.name === c.name))];
    const m = A.input.value.match(/^\/(\S*)$/);
    if (!m || !cmds.length) { A.slash.hidden = true; return; }
    const hits = cmds.filter((c) => c.name.toLowerCase().startsWith(m[1].toLowerCase())).slice(0, 8);
    A.slash.replaceChildren(...hits.map((c, k) => {
      const o = button('', 'ag-opt', () => { A.input.value = `/${c.name} `; A.slash.hidden = true; grow(); setUi({ draft: A.input.value }); A.input.focus(); });
      o.setAttribute('role', 'option'); o.setAttribute('aria-selected', String(k === 0));
      o.append(el('b', '', `/${c.name}`), el('span', '', c.description || '')); return o;
    }));
    A.slash.hidden = !hits.length;
  }

  function contextOn() { return ui().context !== false; }
  function toggleContext() { setUi({ context: !contextOn() }); renderContext(); }
  // The eye: on, each message says where you are in Cassetto, and the agent may take a picture of Cassetto's window
  // (cassetto_screenshot) when it needs to see it; the server is told, since the tool asks it.
  function share(on) {
    if (A.shared === on) return;
    A.shared = on;
    C.api('POST', '/api/agent/share', { on }).catch(() => { A.shared = null; });
  }
  async function renderContext() {
    if (!A.ctxChip) return;
    const on = contextOn();
    share(on);
    A.ctxChip.setAttribute('aria-pressed', String(on));
    A.ctxChip.replaceChildren(svg(on ? I.eye : I.noeye), el('span', '', on ? screenLabel() : 'The agent can’t see your screen'));
    A.ctxChip.title = on ? `The agent sees your screen: your message says where you are (${screenLabel()}), and it can take a picture of Cassetto’s window when it needs to (you see the picture here). Click to stop.`
      : 'Click to let the agent see your screen: where you are in Cassetto, and a picture of its window when it needs one';
  }
  function screenLabel() {
    const said = C.screenLabel && C.screenLabel();      // what the server sends with a message, in the panel's words
    if (said) return said;
    const names = { plastico: 'Plastico', puzzles: 'Puzzle Charts', characters: 'Characters', assets: 'Assets', production: 'Board', story: 'Story' };
    const bits = [names[mod()] || mod() || 'Cassetto'];
    const act = C.act && C.act();
    if (act && act !== 'all') bits.push(`Act ${act}`);
    return bits.join(' · ');
  }

  /* ------------------------------------------------------------------ the header */
  function agentName(m) { return (m && m.agent && m.agent.name) || 'Agent'; }
  function modelName(m) {
    const o = ((m && m.config) || []).find((x) => x && (x.category === 'model' || x.id === 'model'));
    if (!o) return '';
    const v = (o.options || []).flatMap((x) => (Array.isArray(x.options) ? x.options : [x])).find((x) => x.value === o.currentValue);
    if (!v) return '';
    return v.value === 'default' && v.description ? v.description : (v.name || v.value);
  }
  function renderHead() {
    const m = A.meta || { status: 'off' };
    const h = A.head; h.replaceChildren();
    const who = el('div', 'ag-who');
    const mark = el('span', `ag-mark ${m.status}`); mark.append(svg(I.spark));
    const txt = el('div', 'ag-who-txt');
    const line = el('div', 'ag-who-line');
    line.append(el('span', 'ag-name', agentName(m)));
    const model = modelName(m);
    if (model) line.append(el('span', 'ag-model', model));
    const said = {
      off: m.agent ? 'Starts when you write' : 'No agent chosen',
      starting: 'Starting…', ready: m.title || 'Ready', busy: 'Working…', auth: 'Needs a sign-in', error: 'Stopped',
    }[m.status] || '';
    const sub = el('div', `ag-state ${m.status}`, said); sub.title = said;
    if (C.agentState) C.agentState(m.status, said);          // the shell's status bar, while the panel is folded too
    txt.append(line, sub);
    who.append(mark, txt);
    h.append(who);
    const tools = el('div', 'ag-tools');
    tools.append(button(svg(I.plus), 'ag-icon', newConversation, 'New conversation'));
    tools.append(button(svg(I.gear), 'ag-icon', openSettings, 'Agent and MCP servers…'));
    tools.append(button(svg(ui().big ? I.small : I.big), 'ag-icon ag-big', toggleBig, ui().big ? 'Make the agent narrower' : 'Give the agent more room'));
    tools.append(button(svg(I.hide), 'ag-icon ag-fold', () => setOpen(false), 'Hide the agent'));
    h.append(tools);
    A.sendBtn.replaceChildren(svg(busy() ? I.stop : I.send));
    A.sendBtn.title = busy() ? 'Stop (Esc)' : 'Send (Enter)'; A.sendBtn.setAttribute('aria-label', A.sendBtn.title);
    A.sendBtn.classList.toggle('stop', busy());
    renderPills(m);
    renderContribBar(m);
  }
  // the strip under the header while a contribution to Cassetto is on
  function renderContribBar(m) {
    const c = m && m.contrib;
    const key = JSON.stringify(c);
    if (A.cbar._key === key) return;
    A.cbar._key = key;
    A.cbar.hidden = !c;
    A.root.classList.toggle('contributing', !!c);
    A.ctxChip.hidden = !!c;                        // what is on screen doesn't go with a contribution's messages
    A.input.placeholder = c ? 'Say what to change, or ask about the code…' : 'Ask, or tell it what to change…';
    A.cbar.replaceChildren();
    if (!c) return;
    const t = el('div', 'ag-cbar-txt');
    t.append(el('b', '', 'Contributing to Cassetto'));
    const sub = el('span', 'ag-sub', c.branch.startsWith('contrib/wip/') ? 'Scope not agreed yet' : c.branch); sub.title = c.scope || '';
    t.append(sub);
    if (c.pr) { const a = el('a', 'ag-cbar-pr', 'Pull request'); a.href = c.pr; a.target = '_blank'; a.rel = 'noopener noreferrer'; t.append(a); }
    A.cbar.append(t,
      button('New', 'ag-btn small ghost', () => call('contrib/new', {}), 'Start another contribution (this one stays, with its branch)'),
      button('Leave', 'ag-btn small', () => call('contrib/leave', {}), 'Back to the project’s conversation: /contribute picks this up again'));
  }
  // the agent's own choices (its modes, its model, how hard it thinks), as small menus under the text
  function renderPills(m) {
    const key = JSON.stringify([m.modes, m.config]);
    if (A.pills._key === key) return;
    A.pills._key = key;
    A.pills.replaceChildren();
    const pill = (label, title, options, value, onChange) => {
      const wrap = el('label', 'ag-pill'); wrap.title = title;
      const sel = el('select'); sel.setAttribute('aria-label', label);
      for (const o of options) { const op = el('option', '', o.name); op.value = o.value; if (o.description) op.title = o.description; sel.append(op); }
      sel.value = value;
      const shown = el('span', '', (options.find((o) => o.value === value) || options[0] || {}).name || '');
      sel.addEventListener('change', () => { shown.textContent = (options.find((o) => o.value === sel.value) || {}).name || ''; onChange(sel.value); });
      wrap.append(shown, svg(I.down, 'chev'), sel);
      A.pills.append(wrap);
    };
    if (m.modes && (m.modes.availableModes || []).length > 1) {
      pill('Mode', 'How much the agent may do without asking you',
        m.modes.availableModes.map((x) => ({ value: x.id, name: x.name || x.id, description: x.description })),
        m.modes.currentModeId, (v) => call('mode', { mode: v }));
    }
    for (const opt of (m.config || []).filter((o) => o && o.type === 'select' && Array.isArray(o.options) && o.options.length > 1).slice(0, 2)) {
      const flat = opt.options.flatMap((x) => (Array.isArray(x.options) ? x.options : [x]))
        .map((v) => ({ value: v.value, name: v.value === 'default' && v.description ? `${v.description} (default)` : (v.name || v.value), description: v.description }));
      pill(opt.name || opt.id, opt.description || opt.name || opt.id, flat, opt.currentValue, (v) => call('config', { id: opt.id, value: v }));
    }
  }

  /* ------------------------------------------------------------------ the conversation */
  function renderStatusCard() {
    let card = A.list.querySelector('.ag-status');
    const m = A.meta || { status: 'off' };
    const empty = !A.items.size;
    const need = m.status === 'error' || m.status === 'auth' || m.status === 'starting' || empty;
    if (!need) { if (card) card.remove(); return; }
    if (!card) card = el('div', 'ag-status');
    const key = `${m.status}|${m.error}|${(m.agent || {}).id}|${(m.auth || []).length}|${mod()}`;
    if (card._key === key && card.parentNode === A.list) { if (card !== A.list.lastElementChild) A.list.append(card); return; }
    card._key = key;
    card.className = 'ag-status';
    card.replaceChildren();
    if (m.status === 'starting') {
      card.append(el('span', 'ag-spin'), el('p', '', `Starting ${m.agent ? m.agent.name : 'the agent'}…`));
      if (m.agent && /npx|uvx/.test(m.agent.how || '')) card.append(el('p', 'ag-sub', 'The first time, it is downloaded: this can take a minute.'));
    } else if (m.status === 'auth') {
      card.append(el('p', 'ag-strong', `Sign in to ${m.agent ? m.agent.name : 'the agent'}`));
      if (m.error) card.append(el('p', 'ag-sub', m.error));
      const row = el('div', 'ag-btns');
      for (const am of m.auth || []) {
        const b = button(am.name || am.id, 'ag-btn primary', () => call('auth', { method: am.id }));
        if (am.description) b.title = am.description; row.append(b);
      }
      card.append(row, el('p', 'ag-sub', 'Or sign in with the agent’s own program in a terminal, then press Connect.'),
        button('Connect', 'ag-btn', () => call('connect', {})));
    } else if (m.status === 'error') {
      card.classList.add('bad');
      card.append(el('p', 'ag-strong', m.agent ? `${m.agent.name} isn’t working` : 'The agent isn’t working'), el('pre', 'ag-err', m.error || ''));
      const row = el('div', 'ag-btns');
      row.append(button('Try again', 'ag-btn primary', () => call('connect', {})), button('Change agent…', 'ag-btn', openSettings));
      if (m.agent) row.append(button(svg(I.log), 'ag-btn icon', showLog, 'Show the agent’s log'));
      card.append(row);
    } else if (m.status === 'ready' || m.status === 'busy') {
      card.classList.add('quiet');
      card.append(el('p', 'ag-sub', `${m.agent ? m.agent.name : 'The agent'} sees the project through Cassetto${(m.mcp || []).length > 1 ? ` and ${m.mcp.filter((x) => x !== 'cassetto').join(', ')}` : ''}. Try:`));
      const ex = { plastico: ['Which scenes can’t the player reach yet?', 'Add a back room to the pub, with a locked way in', 'Build the planned scenes into the game'],
        puzzles: ['Check this act’s puzzle charts for dead ends', 'Add a step where the player needs the key first', 'Which steps have no scene yet?'],
        characters: ['Who has no relations yet?', 'Write a voice and two sample lines for this character', 'Where is everyone in act 1?'],
        assets: ['Which scenes have no picture yet?', 'List the files with no licence', 'Which assets does no scene use?'],
        production: ['What is still to do?', 'Add a card for each scene of act 1', 'Archive the finished cards'] }[mod()] || [];
      const row = el('div', 'ag-examples');
      for (const t of ex) row.append(button(t, 'ag-ex', () => { A.input.value = t; grow(); setUi({ draft: t }); A.input.focus(); }));
      card.append(row);
    } else {
      intro(card);
    }
    if (card.parentNode !== A.list) A.list.append(card);
    else if (card !== A.list.lastElementChild) A.list.append(card);
  }

  async function intro(card) {
    card.append(el('p', 'ag-strong', 'Work on the project with an AI agent'));
    card.append(el('p', 'ag-sub', 'It reads and changes the world, the puzzle charts and the characters through Cassetto, and your game through the MCP servers you give it (Godot, Blender…). You see every change here as it happens.'));
    const gen = card._gen = (card._gen || 0) + 1;
    let st = null;
    try { st = await C.api('GET', '/api/agent/settings'); } catch (e) { /* server busy */ }
    if (!st || gen !== card._gen) return;
    const pick = el('div', 'ag-picks');
    const choice = st.settings.agent || (st.agents.find((a) => a.ready) || {}).id || '';
    const ready = st.agents.filter((a) => a.ready).slice(0, 6);
    for (const a of ready) {
      const b = button('', 'ag-pick', () => connect(a.id));
      b.append(el('b', '', a.name), el('span', '', a.installed ? 'Installed' : 'Through npx'));
      if (a.id === choice) b.classList.add('chosen');
      b.title = [a.note, a.how].filter(Boolean).join('\n');
      pick.append(b);
    }
    if (!ready.length) card.append(el('p', 'ag-sub', 'No agent can start on this computer yet: install Node.js (for npx), or an agent such as Claude Code, Codex, Gemini CLI, goose or OpenCode.'));
    card.append(pick);
    const row = el('div', 'ag-btns');
    row.append(button('More agents and MCP servers…', 'ag-btn', openSettings));
    card.append(row);
  }
  async function connect(id) { await call('connect', { agent: id }); focusInput(); }

  function render(changed) {
    const keep = A.stick;
    for (const it of changed) {
      const old = A.nodes.get(it.id);
      const node = draw(it);
      if (old) old.replaceWith(node); else {
        const card = A.list.querySelector('.ag-status');
        A.list.insertBefore(node, card || null);
      }
      A.nodes.set(it.id, node);
    }
    renderStatusCard();
    renderNext();
    renderWorking();
    if (keep) scrollDown();
  }
  // in a contribution, under the agent's latest answer: go on changing, or open the pull request
  function renderNext() {
    let n = A.list.querySelector('.ag-next');
    const m = A.meta || {};
    const items = [...A.items.values()].filter((x) => !(x.type === 'tool' && x.hidden));
    const last = items[items.length - 1];
    const pending = items.some((x) => (x.type === 'publish' && (x.state === 'pending' || x.state === 'publishing'))
      || (x.type === 'try' && (x.state === 'offer' || x.state === 'preparing' || x.state === 'restarting')));
    const show = !!m.contrib && m.status === 'ready' && !m.queued && last && last.type === 'agent' && !pending;
    if (!show) { if (n) n.remove(); return; }
    const anchor = A.nodes.get(last.id);
    if (!n) {
      n = el('div', 'ag-next');
      n.append(
        button('Keep changing', 'ag-btn', () => { A.input.focus(); }, 'Write what else to change'),
        button('', 'ag-btn primary ag-next-pr', () => { n.remove(); call('contrib/pr', {}).then(() => poll()); }));
    }
    n.querySelector('.ag-next-pr').textContent = m.contrib.pr ? 'Update the pull request' : 'Open the pull request';
    if (anchor && anchor.nextSibling !== n) anchor.after(n);
  }
  function renderWorking() {
    let w = A.list.querySelector('.ag-working');
    if (!busy() && !(A.meta && A.meta.queued)) { if (w) w.remove(); clearInterval(A.tick); A.tick = 0; A.busySince = 0; return; }
    if (!A.busySince) A.busySince = Date.now();
    if (!w) { w = el('div', 'ag-working'); const d = el('span', 'ag-dots'); d.append(el('i'), el('i'), el('i')); w.append(d, el('span', 'ag-w-text'), el('span', 'ag-w-time')); }
    if (w !== A.list.lastElementChild) A.list.append(w);
    const items = [...A.items.values()];
    const last = items[items.length - 1];
    const what = !busy() ? 'Waiting for the agent'
      : last && last.type === 'thought' ? 'Thinking'
      : last && last.type === 'tool' && (last.status === 'pending' || last.status === 'in_progress') && !last.hidden
        ? ({ read: 'Reading', edit: 'Changing', delete: 'Deleting', move: 'Moving', search: 'Searching', execute: 'Running a command', fetch: 'Fetching', think: 'Thinking' }[last.kind] || 'Using a tool')
      : last && last.type === 'agent' ? 'Writing' : 'Working';
    w.querySelector('.ag-w-text').textContent = what + '…';
    const tickNow = () => { const s = Math.round((Date.now() - A.busySince) / 1000); const t = w.querySelector('.ag-w-time'); if (t) t.textContent = s >= 3 ? `${s}s` : ''; };
    tickNow();
    if (!A.tick) A.tick = setInterval(tickNow, 1000);
  }
  function scrollDown(force) { if (force || A.stick) requestAnimationFrame(() => { A.list.scrollTop = A.list.scrollHeight; }); }

  // the first thing the agent shows after a message of yours carries its name
  function startsTurn(it) {
    let prev = null;
    for (const x of A.items.values()) {
      if (x === it || x.id === it.id) break;
      if (x.type === 'tool' && x.hidden) continue;
      prev = x;
    }
    return !!prev && prev.type === 'user';
  }
  function draw(it) {
    const n = drawItem(it.type === 'tool' && it.hidden ? { ...it, type: 'hidden' } : it);
    if (it.type === 'user' || (it.type === 'tool' && it.hidden) || !startsTurn(it)) return n;
    const turn = el('div', 'ag-turn');      // a reply starts with the agent's name
    const from = el('div', 'ag-from'); const mk = el('span', 'ag-mark small'); mk.append(svg(I.spark));
    from.append(mk, el('span', '', agentName(A.meta)));
    turn.append(from, n);
    return turn;
  }
  function drawItem(it) {
    switch (it.type) {
      case 'user': {
        const n = el('div', 'ag-item ag-user');
        if (it.text) n.append(el('div', 'ag-bubble', it.text));
        if ((it.files || []).length) { const fs = el('div', 'ag-user-files'); for (const f of it.files) fs.append(fileChip(f)); n.append(fs); }
        if (it.context || it.label) {
          const said = it.label || it.context.replace(/^\[Cassetto: |\]$/g, '').replace(/^project "[^"]*"(; )?/, '').replace(/^looking at /, '').split('; ').filter(Boolean).join(' · ');
          if (said) { const c = el('div', 'ag-ctxline'); c.append(svg(I.eye), el('span', '', said)); c.title = 'Sent with the message: ' + it.context; n.append(c); }
        }
        return n;
      }
      case 'agent': { const n = el('div', 'ag-item ag-reply'); n.append(markdown(it.text)); return n; }
      case 'hidden': return el('div', 'ag-item ag-none');
      case 'thought': {
        const n = el('details', 'ag-item ag-thought'); if (A.open.has(it.id)) n.open = true;
        n.addEventListener('toggle', () => { if (n.open) A.open.add(it.id); else A.open.delete(it.id); });
        const s = el('summary'); s.append(svg(I.think), el('span', '', 'Thinking'));
        n.append(s, el('div', 'ag-thought-text', it.text)); return n;
      }
      case 'tool': return drawTool(it);
      case 'plan': {
        const n = el('div', 'ag-item ag-plan');
        n.append(el('div', 'ag-label', 'Plan'));
        const ul = el('ul');
        for (const e of it.entries || []) {
          const li = el('li', e.status);
          li.append(svg(e.status === 'completed' ? I.ok : e.status === 'in_progress' ? I.move : I.dot), el('span', '', e.content));
          ul.append(li);
        }
        n.append(ul); return n;
      }
      case 'permission': return drawPermission(it);
      case 'hold': return drawHold(it);
      case 'contrib': return drawContrib(it);
      case 'publish': return drawPublish(it);
      case 'try': return drawTry(it);
      case 'notice': return el('div', `ag-item ag-notice ${it.level || ''}`, it.text);
      case 'screen': {         // a picture of Cassetto's window the agent took (cassetto_screenshot): what it saw
        const n = el('figure', 'ag-item ag-shot');
        const cap = el('figcaption'); cap.append(svg(I.eye), el('span', '', `The agent looked at your screen${it.label ? `: ${it.label}` : ''}`));
        const im = el('img'); im.src = thumbUrl(it.path); im.alt = 'What the agent saw'; im.loading = 'lazy';
        im.title = 'Click to see it bigger'; im.addEventListener('click', () => n.classList.toggle('big'));
        n.append(cap, im); return n;
      }
      default: return el('div', 'ag-item');
    }
  }

  function drawTool(it) {
    const n = el('details', `ag-item ag-tool ${it.status} ${it.effect || ''}`); if (A.open.has(it.id)) n.open = true;
    n.addEventListener('toggle', () => { if (n.open) A.open.add(it.id); else A.open.delete(it.id); });
    const s = el('summary');
    s.append(svg(KIND_ICON[it.kind] || I.other, 'k'));
    const t = el('span', 'ag-tool-title');
    t.append(el('span', '', toolTitle(it)));
    if (it.target) t.append(el('b', 'ag-target', it.target));
    if (it.server && it.server !== 'cassetto') t.append(el('span', 'ag-server', it.server));
    s.append(t);
    if (it.show && it.status === 'completed' && it.effect !== 'read') {
      const go = button(svg(I.goto), 'ag-go', (e) => { e.preventDefault(); e.stopPropagation(); C.navigate(it.show.module, it.show.target); }, 'Show it');
      s.append(go);
    }
    const st = el('span', 'ag-tool-st');
    if (it.status === 'pending' || it.status === 'in_progress') st.append(el('span', 'ag-spin small'));
    else if (it.status === 'failed') st.append(svg(I.bad));
    s.append(st); n.append(s);
    const body = el('div', 'ag-tool-body');
    if ((it.locations || []).length) body.append(el('div', 'ag-loc', it.locations.map((l) => short(l.path) + (l.line ? `:${l.line}` : '')).join('  ')));
    const diffs = (it.content || []).filter((c) => c.type === 'diff');
    for (const c of diffs) body.append(drawContent(c));
    const input = it.input && !/^\s*(\{\s*\}|null)?\s*$/.test(it.input) ? it.input : '';
    if (input && !diffs.length) { body.append(el('div', 'ag-label', 'Asked with')); body.append(el('pre', 'ag-pre', input)); }
    const result = it.result || (it.content || []).filter((c) => c.type !== 'diff').map((c) => c.text || '').join('\n') || it.output || '';
    if (result && !diffs.length) { body.append(el('div', 'ag-label', it.status === 'failed' ? 'What went wrong' : 'Result')); body.append(el('pre', 'ag-pre', result)); }
    for (const c of (it.content || []).filter((c) => c.type === 'terminal')) body.append(drawContent(c));
    if (body.childNodes.length) n.append(body); else n.classList.add('bare');
    return n;
  }
  function toolTitle(it) {
    if (it.label) return it.label;
    const t = it.title || 'A tool';
    const m = t.match(/^mcp__(.+?)__(.+)$/);
    return m ? m[2].replace(/_/g, ' ') : t.replace(/\/(?:home|Users)\/[^/\s'"]+/g, '~');
  }
  const short = (p) => String(p || '').replace(/^\/home\/[^/]+/, '~').replace(/^\/Users\/[^/]+/, '~');
  function drawContent(c) {
    if (c.type === 'diff') {
      const d = el('div', 'ag-diff');
      d.append(el('div', 'ag-loc', short(c.path) + (c.old == null ? ' (new)' : '')));
      const pre = el('pre');
      const a = (c.old || '').split('\n'), b = (c.new || '').split('\n');
      for (const line of diffLines(a, b)) pre.append(el('span', line[0], (line[0] === 'add' ? '+ ' : line[0] === 'del' ? '- ' : '  ') + line[1] + '\n'));
      d.append(pre); return d;
    }
    if (c.type === 'terminal') return el('div', 'ag-sub', 'A terminal ran (its output is in the agent).');
    return el('pre', 'ag-pre', c.text || '');
  }
  // the lines that changed, with a few around them (a plain LCS, only for the short texts tools show)
  function diffLines(a, b) {
    if (a.length * b.length > 250000) return [...a.map((x) => ['del', x]), ...b.map((x) => ['add', x])];
    const n = a.length, m = b.length, L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    const out = []; let i = 0, j = 0;
    while (i < n || j < m) {
      if (i < n && j < m && a[i] === b[j]) { out.push(['same', a[i]]); i++; j++; }
      else if (j < m && (i >= n || L[i][j + 1] >= L[i + 1][j])) out.push(['add', b[j++]]);
      else out.push(['del', a[i++]]);
    }
    const near = out.map((x, k) => x[0] !== 'same' || out.slice(Math.max(0, k - 2), k + 3).some((y) => y[0] !== 'same'));
    const shown = []; let gap = false;
    out.forEach((x, k) => { if (near[k]) { shown.push(x); gap = false; } else if (!gap) { shown.push(['gap', '…']); gap = true; } });
    return shown;
  }

  // The game's editor has the game open and the agent tried to change it: Cassetto said no (or stopped it) and asks
  // the person to close the editor; "It's closed" checks it is, then the agent goes on.
  function drawHold(it) {
    const n = el('div', `ag-item ag-perm ag-hold ${it.state === 'pending' ? 'pending' : 'done'}`);
    const head = el('div', 'ag-perm-head');
    head.append(svg(I.bad), el('span', '', `${it.why}. Close it to let the agent change the game.`));
    n.append(head, el('div', 'ag-sub', it.how === 'stopped'
      ? `Cassetto stopped the agent: it started changing ${it.what} without asking (its mode doesn’t ask), which the open editor may write over; check that file once it’s closed. Save your work there and close it, then go on.`
      : `Cassetto said no to the agent: it was going to change ${it.what}, which the open editor would write over. Save your work there and close it, then go on.`));
    if (it.state === 'pending') {
      const row = el('div', 'ag-btns');
      row.append(button('It’s closed: go on', 'ag-btn primary', async () => { await call('hold/resume', { item: it.id }); poll(); }));
      n.append(row);
    } else n.append(el('div', 'ag-sub', 'Closed: the agent went on.'));
    return n;
  }
  function drawPermission(it) {
    const n = el('div', `ag-item ag-perm ${it.state}`);
    const head = el('div', 'ag-perm-head');
    head.append(svg(KIND_ICON[it.kind] || I.other), el('span', '', it.title));
    n.append(head);
    if ((it.content || []).length || it.input) {
      const d = el('details', 'ag-perm-more'); const s = el('summary', '', 'What it would do'); d.append(s);
      for (const c of it.content || []) d.append(drawContent(c));
      if (it.input) d.append(el('pre', 'ag-pre', it.input));
      n.append(d);
    }
    if (it.state === 'pending') {
      const row = el('div', 'ag-btns');
      const order = { allow_once: 0, allow_always: 1, reject_once: 2, reject_always: 3 };
      for (const o of [...it.options].sort((x, y) => (order[x.kind] ?? 9) - (order[y.kind] ?? 9))) {
        const allow = o.kind.startsWith('allow');
        row.append(button(o.name, `ag-btn ${o.kind === 'allow_once' ? 'primary' : ''} ${allow ? '' : 'ghost'}`, () => call('permission', { item: it.id, option: o.optionId })));
      }
      n.append(row);
    } else {
      const o = (it.options || []).find((x) => x.optionId === it.chosen);
      n.append(el('div', 'ag-sub', it.state === 'cancelled' ? 'Not answered' : `You chose: ${o ? o.name : it.chosen}`));
    }
    return n;
  }

  /* ------------------------------------------------------------------ contributing to Cassetto (/contribute) */
  function drawContrib(it) {
    const n = el('div', `ag-item ag-contrib ${it.stage}`);
    if (it.stage === 'ready' || it.stage === 'gone') { n.append(el('p', 'ag-sub', it.text)); return n; }
    const head = el('div', 'ag-contrib-head');
    if (it.stage === 'checking' || it.stage === 'preparing') head.append(el('span', 'ag-spin small'));
    head.append(el('span', '', it.text));
    n.append(head);
    const row = el('div', 'ag-btns');
    if (it.stage === 'missing') {
      const ul = el('ul', 'ag-contrib-list');
      for (const p of it.problems || []) { const li = el('li'); inline(p.fix, li); ul.append(li); }
      n.append(ul);
      row.append(button('Try again', 'ag-btn primary', () => call('contrib/retry', {})));
    } else if (it.stage === 'login') {
      if (it.code) {
        const code = el('div', 'ag-code');
        code.append(el('b', '', it.code), button('Copy', 'ag-btn small', () => navigator.clipboard && navigator.clipboard.writeText(it.code)));
        const a = el('a', '', it.url || 'https://github.com/login/device'); a.href = it.url || 'https://github.com/login/device'; a.target = '_blank'; a.rel = 'noopener noreferrer';
        n.append(code, a, el('p', 'ag-sub', 'Waiting for GitHub… This panel goes on by itself once you are signed in.'));
      } else {
        row.append(button('Sign in to GitHub', 'ag-btn primary', (e) => { e.target.disabled = true; call('contrib/login', {}); }));
      }
      n.append(el('p', 'ag-sub', 'Cassetto uses the GitHub CLI’s sign-in: it never asks you for a token or a password.'));
    } else if (it.stage === 'error') {
      n.classList.add('bad');
      row.append(button('Try again', 'ag-btn primary', () => call('contrib/retry', {})));
    }
    if (row.childNodes.length) n.append(row);
    return n;
  }

  function drawPublish(it) {
    const n = el('div', `ag-item ag-publish ${it.state}`);
    const head = el('div', 'ag-perm-head');
    head.append(svg(I.goto), el('span', '', it.update ? `New commits for the pull request to ${it.repo}` : `A pull request to ${it.repo}`));
    n.append(head);
    n.append(el('div', 'ag-pub-title', it.title));
    n.append(el('div', 'ag-sub', `${it.fork}:${it.branch} → ${it.base}`));
    const facts = el('ul', 'ag-contrib-list');
    facts.append(el('li', '', `${(it.commits || []).length} commit${(it.commits || []).length === 1 ? '' : 's'}, ${(it.files || []).length} file${(it.files || []).length === 1 ? '' : 's'} changed`));
    const ck = it.checks || [];
    facts.append(el('li', ck.every((c) => c.ok) ? 'ok' : 'bad', `Checks: ${ck.map((c) => `${c.name} ${c.ok ? 'passed' : 'failed'}`).join(', ') || 'none'}`));
    if (it.behind) facts.append(el('li', 'warn', `The official ${it.base} has ${it.behind} newer commit${it.behind === 1 ? '' : 's'}: a reviewer may ask to bring the branch up to date.`));
    for (const p of it.protected || []) facts.append(el('li', 'warn', `${p.path}: ${p.why}. This needs a maintainer’s OK.`));
    n.append(facts);
    const ch = el('details', 'ag-perm-more'); ch.append(el('summary', '', 'The changes'));
    ch.append(el('pre', 'ag-pre', [...(it.commits || []), '', it.stat || ''].join('\n')));
    const desc = el('details', 'ag-perm-more'); desc.append(el('summary', '', 'The description'));
    desc.append(markdown(it.body));
    n.append(ch, desc);
    if (it.state === 'pending') {
      const draft = el('label', 'ag-check small'); const cb = el('input'); cb.type = 'checkbox';
      draft.append(cb, el('span', '', 'Open it as a draft (not ready for review yet)'));
      if (!it.update) n.append(draft);
      const row = el('div', 'ag-btns');
      row.append(
        button(it.update ? 'Push the new commits' : 'Push and open the pull request', 'ag-btn primary', (e) => {
          e.target.disabled = true; call('contrib/publish', { item: it.id, draft: cb.checked });
        }, 'Pushes the branch to your fork and opens the pull request on GitHub, with your account'),
        button('Not yet', 'ag-btn ghost', () => { call('contrib/decline', { item: it.id }); focusInput(); }));
      n.append(row);
    } else if (it.state === 'publishing') {
      const w = el('div', 'ag-contrib-head'); w.append(el('span', 'ag-spin small'), el('span', '', 'Pushing to your fork and opening the pull request…')); n.append(w);
    } else if (it.state === 'done') {
      const p = el('p', 'ag-strong ok'); p.append(document.createTextNode(it.opened ? (it.draft ? 'Opened as a draft: ' : 'Opened: ') : 'Updated: '));
      const a = el('a', '', it.url); a.href = it.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; p.append(a); n.append(p);
      n.append(el('p', 'ag-sub', 'A maintainer will review it. If they ask for changes, tell the agent here, then press the button again.'));
    } else if (it.state === 'failed') {
      n.append(el('pre', 'ag-err', it.error || ''), el('p', 'ag-sub', 'Nothing else was changed. Ask the agent about it, or press Open the pull request again.'));
    } else {
      n.append(el('div', 'ag-sub', it.state === 'declined' ? 'Not yet: nothing was pushed.' : 'Not confirmed: a newer one replaces it.'));
    }
    return n;
  }

  // the agent's contrib_try: restart Cassetto on the contribution's code (only the person's click does it)
  function drawTry(it) {
    const n = el('div', `ag-item ag-publish ag-try ${it.state === 'offer' ? 'pending' : it.state}`);
    const head = el('div', 'ag-perm-head');
    head.append(svg(I.goto), el('span', '', it.trying ? 'Try the newer changes in Cassetto' : 'Try this version in Cassetto'));
    n.append(head);
    if (it.state === 'offer') {
      n.append(el('p', 'ag-sub', `Cassetto closes and starts again on the code of ${it.branch}, with this conversation. `
        + 'A strip at the top takes you back to the normal version. If it doesn’t start, the normal version comes back by itself.'));
      const facts = el('ul', 'ag-contrib-list');
      if (it.dirty) facts.append(el('li', 'warn', 'Some changes aren’t committed yet: you try them as they are now.'));
      for (const f of it.formats || []) facts.append(el('li', 'warn', `It changes ${f}, how projects are saved: both versions open the same project, so try it on a copy.`));
      if (facts.childNodes.length) n.append(facts);
      const row = el('div', 'ag-btns');
      row.append(
        button('Restart on this version', 'ag-btn primary', (e) => { e.target.disabled = true; call('contrib/try', { item: it.id }); },
          'Closes Cassetto and starts it again on the contribution’s code'),
        button('Not now', 'ag-btn ghost', () => { call('contrib/try-decline', { item: it.id }); focusInput(); }));
      n.append(row);
    } else if (it.state === 'preparing' || it.state === 'restarting') {
      const w = el('div', 'ag-contrib-head'); w.append(el('span', 'ag-spin small'), el('span', '', it.text)); n.append(w);
    } else if (it.state === 'error') {
      n.append(el('pre', 'ag-err', it.text || ''), el('p', 'ag-sub', 'Cassetto didn’t restart. Ask the agent about it.'));
    } else {
      n.append(el('div', 'ag-sub', it.state === 'done' ? 'Restarted on this version.' : it.state === 'declined' ? 'Not now.' : 'A newer offer replaces this one.'));
    }
    return n;
  }

  /* ------------------------------------------------------------------ following the server */
  async function poll() {
    if (A.polling) { A.again = true; return; }
    A.again = false;
    A.polling = true;
    const gen = ++A.gen;
    try {
      let quick = true;
      while (!document.hidden && gen === A.gen) {
        const ctl = new AbortController(); A.abort = ctl;
        let r;
        try {
          const res = await fetch(`/api/agent/events?after=${A.seq}&epoch=${encodeURIComponent(A.epoch)}&wait=${quick ? 0 : 20}`, { signal: ctl.signal, headers: { 'X-Cassetto': '1' } });
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          r = await res.json();
        } catch (e) { if (ctl.signal.aborted) break; await sleep(2500); continue; }
        quick = false;
        if (gen === A.gen) take(r);
      }
    } finally { A.polling = false; A.abort = null; if (A.again) { A.again = false; poll(); } }
  }
  function take(r) {
    if (r.reset) {
      A.items.clear(); A.nodes.clear(); A.list.replaceChildren(); A.stick = true;
      A.shared = null; renderContext();          // a server started again doesn't know the eye's state: say it again
    }
    const statusBefore = A.meta && A.meta.status;
    A.seq = r.seq; A.epoch = r.epoch; A.meta = r.meta;
    for (const it of r.items) A.items.set(it.id, it);
    render(r.items);
    renderHead();
    if (statusBefore !== A.meta.status) { renderStatusCard(); renderWorking(); }
    autoConnect();
    const pending = r.items.find((i) => (i.type === 'permission' || i.type === 'publish') && i.state === 'pending');
    if (pending && ui().open !== true) setOpen(true);
    renderSlash();
  }

  async function call(what, body) {
    try { const r = await C.api('POST', `/api/agent/${what}`, body || {}); if (r && r.meta) { A.meta = r.meta; renderHead(); renderStatusCard(); } return r; }
    catch (e) { C.error(e.message); return null; }
  }
  async function send() {
    const text = A.input.value.trim();
    if (A.uploading) { C.error('Wait a moment: a file is still being attached.'); return; }
    const files = A.files;
    if (!text && !files.length) return;
    A.input.value = ''; grow(); setUi({ draft: '' }); A.slash.hidden = true; A.stick = true;
    A.files = []; renderFiles();
    const r = await call('prompt', { text, context: contextOn(), files: files.map((f) => f.path) });
    if (!r) { A.input.value = text; grow(); setUi({ draft: text }); A.files = files; renderFiles(); }
    else for (const f of files) if (f.blob) URL.revokeObjectURL(f.blob);
    poll();
  }

  /* ------------------------------------------------------------------ attached files */
  const KIND_FILE_ICON = { image: I.image, video: I.video, audio: I.audio, file: I.file };
  function size(n) {
    if (n == null) return '';
    return n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(n < 10485760 ? 1 : 0)} MB`;
  }
  const thumbUrl = (path) => `/api/agent/attachment?path=${encodeURIComponent(path)}`;
  function addFiles(list) {
    const have = new Set(A.files.map((f) => f.path));
    let skipped = 0;
    for (const f of list) {
      if (have.has(f.path)) continue;
      if (A.files.length >= 12) { skipped++; continue; }
      A.files.push(f); have.add(f.path);
    }
    if (skipped) C.error(`Up to 12 files go with one message: ${skipped} left out.`);
    renderFiles(); focusInput();
  }
  async function pickFiles() {
    if (C.hasFilePicker && C.hasFilePicker()) {      // the app window: the system's dialog, the files linked where they are
      let paths = null;
      try { paths = await C.pickFiles(); } catch (e) { C.error(`Couldn’t open the file picker: ${e.message || e}`); return; }
      if (!paths || !paths.length) return;
      const r = await call('files', { paths });
      if (r && r.files) addFiles(r.files);
      return;
    }
    A.picker.click();                                 // a plain browser: the file's bytes go to Cassetto
  }
  async function uploadFiles(list) {
    if (!list.length) return;
    A.uploading = (A.uploading || 0) + 1; A.atts.classList.add('busy'); renderFiles();
    const done = [];
    try {
      for (const file of list.slice(0, 12)) {
        try {
          const res = await fetch(`/api/agent/upload?name=${encodeURIComponent(file.name || 'pasted')}`, {
            method: 'POST', body: file, headers: { 'X-Cassetto': '1', 'Content-Type': 'application/octet-stream' } });
          const r = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(r.error || `HTTP ${res.status}`);
          const f = r.file;
          if (f.kind === 'image' && /^image\//.test(file.type || '')) f.blob = URL.createObjectURL(file);
          done.push(f);
        } catch (e) { C.error(`Couldn’t attach ${file.name || 'the file'}: ${e.message}`); }
      }
    } finally {
      A.uploading--; if (!A.uploading) A.atts.classList.remove('busy');
      addFiles(done);
    }
  }
  function fileChip(f, onRemove) {
    const chip = el('div', `ag-file ${f.kind}`); chip.title = f.path + (f.size != null ? ` (${size(f.size)})` : '');
    if (f.kind === 'image') {
      const im = el('img', 'ag-file-thumb'); im.alt = ''; im.loading = 'lazy';
      im.src = f.blob || thumbUrl(f.path);
      im.addEventListener('error', () => im.replaceWith(svg(I.image, 'ag-file-ic')), { once: true });
      chip.append(im);
    } else chip.append(svg(KIND_FILE_ICON[f.kind] || I.file, 'ag-file-ic'));
    const t = el('span', 'ag-file-txt'); t.append(el('span', 'ag-file-name', f.name));
    if (f.size != null) t.append(el('span', 'ag-file-size', size(f.size)));
    chip.append(t);
    if (onRemove) chip.append(button(svg(I.bad), 'ag-file-x', onRemove, `Remove ${f.name}`));
    return chip;
  }
  function renderFiles() {
    if (!A.atts) return;
    A.atts.replaceChildren(...A.files.map((f) => fileChip(f, () => {
      A.files = A.files.filter((x) => x !== f); if (f.blob) URL.revokeObjectURL(f.blob); renderFiles(); focusInput();
    })));
    if (A.uploading) { const w = el('div', 'ag-file wait'); w.append(el('span', 'ag-spin small'), el('span', 'ag-file-txt', 'Attaching…')); A.atts.append(w); }
    A.atts.hidden = !A.atts.childNodes.length;
    A.attachBtn.classList.toggle('on', A.files.length > 0);
  }
  function stop() { call('cancel', {}); }
  async function newConversation() {
    if (busy()) await call('cancel', {});
    await call('new', {});
    focusInput();
  }
  async function showLog() {
    let r = null; try { r = await C.api('GET', '/api/agent/log'); } catch (e) { C.error(e.message); return; }
    modal('The agent’s log', (box) => {
      box.append(el('p', 'ag-sub', 'What the agent wrote while it ran (its errors and messages), the last 400 lines.'));
      box.append(el('pre', 'ag-pre tall', (r.log || []).join('\n') || '(nothing)'));
    });
  }

  /* ------------------------------------------------------------------ settings: the agent and the MCP servers */
  function modal(title, fill) {
    const wrap = el('div', 'ag-modal'); const box = el('div', 'ag-modal-box'); box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true');
    const head = el('div', 'ag-modal-head'); const h = el('h2', '', title); h.id = 'ag-modal-title'; box.setAttribute('aria-labelledby', h.id);
    const close = () => { wrap.remove(); document.removeEventListener('keydown', esc, true); };
    const esc = (e) => { if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); close(); } };
    head.append(h, button(svg(I.bad), 'ag-icon', close, 'Close'));
    const body = el('div', 'ag-modal-body');
    box.append(head, body); wrap.append(box);
    wrap.addEventListener('mousedown', (e) => { if (e.target === wrap) close(); });
    document.addEventListener('keydown', esc, true);
    document.body.append(wrap);
    fill(body, close);
    const f = box.querySelector('button, input, select'); if (f) f.focus();
    return close;
  }

  async function openSettings() {
    let st;
    try { st = await C.api('GET', '/api/agent/settings'); } catch (e) { C.error(e.message); return; }
    modal('Agent and MCP servers', (body, close) => {
      const S = { ...st.settings, custom: [...st.settings.custom], mcp: [...st.settings.mcp] };
      const save = async (andConnect) => {
        try { st = await C.api('PUT', '/api/agent/settings', S); } catch (e) { C.error(e.message); return false; }
        if (andConnect) { close(); await connect(S.agent); }
        return true;
      };

      // the agent
      const sa = el('section', 'ag-sec'); sa.append(el('h3', '', 'Agent'));
      sa.append(el('p', 'ag-sub', 'Any agent that speaks the Agent Client Protocol. It runs on this computer with your own account, in your game’s folder (or the project’s).'));
      const list = el('div', 'ag-agents');
      const drawAgents = () => {
        list.replaceChildren();
        for (const a of st.agents) {
          const row = el('label', `ag-agent ${a.ready ? '' : 'off'}`);
          const r = el('input'); r.type = 'radio'; r.name = 'ag-agent'; r.value = a.id; r.checked = S.agent === a.id;
          r.addEventListener('change', () => { S.agent = a.id; });
          const txt = el('span', 'ag-agent-txt');
          const top = el('span', 'ag-agent-name'); top.append(el('b', '', a.name)); if (a.by) top.append(el('span', '', a.by));
          txt.append(top, el('span', 'ag-sub', a.ready ? a.how : a.how));
          if (a.note) txt.append(el('span', 'ag-sub', a.note));
          row.append(r, txt);
          if (a.custom) row.append(button(svg(I.del), 'ag-icon', (e) => { e.preventDefault(); S.custom = S.custom.filter((c) => c.id !== a.id); st.agents = st.agents.filter((x) => x.id !== a.id); if (S.agent === a.id) S.agent = ''; drawAgents(); }, `Remove ${a.name}`));
          list.append(row);
        }
      };
      drawAgents();
      sa.append(list);
      const more = el('div', 'ag-btns');
      more.append(button('Load every agent from the ACP registry', 'ag-btn', async (e) => {
        e.target.disabled = true;
        try { const r = await C.api('POST', '/api/agent/registry', {}); st.agents = r.list; drawAgents(); } catch (x) { C.error(`Couldn’t load the registry: ${x.message}`); }
        e.target.disabled = false;
      }, 'agentclientprotocol.com: the list of agents, nothing about you is sent'));
      sa.append(more);
      const add = el('details', 'ag-add'); add.append(el('summary', '', 'Add an agent by hand'));
      const f = form([['name', 'Name', 'My agent'], ['command', 'Command', 'my-agent'], ['args', 'Arguments', '--acp']]);
      add.append(f.box, button('Add', 'ag-btn', () => {
        const v = f.values(); if (!v.command) return;
        const id = `custom-${(v.name || v.command).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')}`.slice(0, 60);
        S.custom = S.custom.filter((c) => c.id !== id).concat([{ id, name: v.name || v.command, command: v.command, args: splitArgs(v.args) }]);
        S.agent = id;
        save(false).then((ok) => { if (ok) { drawAgents(); f.clear(); add.open = false; } });
      }));
      sa.append(add);
      body.append(sa);

      // MCP servers
      const sm = el('section', 'ag-sec'); sm.append(el('h3', '', 'MCP servers'));
      sm.append(el('p', 'ag-sub', 'The tools the agent gets besides its own. Cassetto’s is always on: the project’s world, charts and characters. Changes here reach the agent in its next conversation.'));
      const ml = el('div', 'ag-mcps');
      const drawMcp = () => {
        ml.replaceChildren();
        const me = el('div', 'ag-mcp on'); const t = el('span', 'ag-agent-txt'); t.append(el('b', '', 'cassetto'), el('span', 'ag-sub', 'This project: always on'));
        const copy = button('Use elsewhere', 'ag-btn small', async () => {
          const cfg = { mcpServers: { cassetto: { command: st.cassetto_mcp.command, args: st.cassetto_mcp.args, ...(st.cassetto_mcp.env.length ? { env: Object.fromEntries(st.cassetto_mcp.env.map((e) => [e.name, e.value])) } : {}) } } };
          try { await navigator.clipboard.writeText(JSON.stringify(cfg, null, 2)); C.error('Copied: add it to another app’s MCP settings (Claude Code’s .mcp.json, VS Code…), with Cassetto running.'); }
          catch (e) { modal('Cassetto as an MCP server', (b) => b.append(el('pre', 'ag-pre', JSON.stringify(cfg, null, 2)))); }
        }, 'The setting another app (Claude Code, VS Code, Claude Desktop) needs to use this Cassetto');
        me.append(t, copy); ml.append(me);
        for (const m of S.mcp) {
          const row = el('label', `ag-mcp ${m.on ? 'on' : ''}`);
          const c = el('input'); c.type = 'checkbox'; c.checked = m.on; c.addEventListener('change', () => { m.on = c.checked; row.classList.toggle('on', c.checked); });
          const tx = el('span', 'ag-agent-txt'); tx.append(el('b', '', m.name), el('span', 'ag-sub', [m.command, ...m.args].join(' ')));
          row.append(c, tx, button(svg(I.del), 'ag-icon', (e) => { e.preventDefault(); S.mcp = S.mcp.filter((x) => x !== m); drawMcp(); drawFound(); }, `Remove ${m.name}`));
          ml.append(row);
        }
      };
      const found = el('div', 'ag-found');
      const drawFound = () => {
        found.replaceChildren();
        const have = new Set(S.mcp.map((m) => m.name));
        const offer = [...st.found_mcp, ...st.suggested_mcp].filter((m, i, all) => !have.has(m.name) && all.findIndex((x) => x.name === m.name) === i);
        if (!offer.length) return;
        found.append(el('div', 'ag-label', 'Add'));
        for (const m of offer) {
          const row = el('div', 'ag-mcp');
          const tx = el('span', 'ag-agent-txt'); tx.append(el('b', '', m.name), el('span', 'ag-sub', m.from === 'suggested' ? (m.note || 'Suggested') : `Set up in ${m.from}`));
          if (!m.found) tx.append(el('span', 'ag-sub bad', `${m.command} isn’t installed`));
          row.append(tx, button('Add', 'ag-btn small', () => { S.mcp.push({ name: m.name, command: m.command, args: m.args, env: m.env || {}, on: true }); drawMcp(); drawFound(); }));
          found.append(row);
        }
      };
      drawMcp(); drawFound();
      sm.append(ml, found);
      const addm = el('details', 'ag-add'); addm.append(el('summary', '', 'Add an MCP server by hand'));
      const fm = form([['name', 'Name', 'my-tool'], ['command', 'Command', 'npx'], ['args', 'Arguments', '-y my-mcp-server'], ['env', 'Environment', 'KEY=value, OTHER=value']]);
      addm.append(fm.box, button('Add', 'ag-btn', () => {
        const v = fm.values(); if (!v.name || !v.command) return;
        const env = Object.fromEntries(v.env.split(',').map((x) => x.trim()).filter((x) => x.includes('=')).map((x) => [x.slice(0, x.indexOf('=')).trim(), x.slice(x.indexOf('=') + 1).trim()]));
        S.mcp = S.mcp.filter((m) => m.name !== v.name).concat([{ name: v.name, command: v.command, args: splitArgs(v.args), env, on: true }]);
        drawMcp(); drawFound(); fm.clear(); addm.open = false;
      }));
      sm.append(addm);
      body.append(sm);

      // the rest
      const so = el('section', 'ag-sec');
      const ctx = el('label', 'ag-check'); const cb = el('input'); cb.type = 'checkbox'; cb.checked = S.context !== false;
      cb.addEventListener('change', () => { S.context = cb.checked; setUi({ context: cb.checked }); renderContext(); });
      ctx.append(cb, el('span', '', 'Let the agent see your screen: each message says where you are (the module, the act, what is picked), and the agent can take a picture of Cassetto’s window when it needs one (only Cassetto, never the rest of your desktop)'));
      so.append(ctx, el('p', 'ag-sub', `Kept in ${short(st.file)}.`));
      body.append(so);

      const foot = el('div', 'ag-modal-foot');
      foot.append(button('Cancel', 'ag-btn ghost', close), button('Save', 'ag-btn', async () => { if (await save(false)) close(); }),
        button('Save and connect', 'ag-btn primary', async () => {
          if (!S.agent) { C.error('Pick an agent first.'); return; }
          await save(true);
        }, 'Starts the agent picked (in a new conversation if it is another one)'));
      body.append(foot);
    });
  }
  function form(fields) {
    const box = el('div', 'ag-form'); const inputs = {};
    for (const [k, label, ph] of fields) {
      const l = el('label'); l.append(el('span', '', label)); const i = el('input'); i.placeholder = ph; i.spellcheck = false; inputs[k] = i; l.append(i); box.append(l);
    }
    return { box, values: () => Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value.trim()])), clear: () => Object.values(inputs).forEach((i) => { i.value = ''; }) };
  }
  function splitArgs(s) { return (String(s || '').match(/"[^"]*"|'[^']*'|\S+/g) || []).map((a) => a.replace(/^["']|["']$/g, '')); }

  window.CassettoAgent = { focus: focusInput, open: () => setOpen(true) };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount); else mount();
})();
