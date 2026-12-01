// A node graph for the module pages: cards on a canvas that pans and zooms, joined by arrows from their ports.
// Story's conversations use it first; other graphs (systems, one day Puzzle Charts) can use the same.
//
//   const g = createGraph(host, {
//     render(node) -> HTMLElement       the card's inside; elements with data-port="<id>" are where arrows start
//     edges() -> [{from, port, to}]     the arrows (to: a node id)
//     onSelect(id | null)               a card was picked, or the empty canvas
//     onMove(id, x, y)                  a card was dragged there (canvas units)
//     onConnect(from, port, to)         an arrow was dragged from a port onto a card
//     onConnectEmpty(from, port, x, y)  ... onto the empty canvas
//     onOpen(id)                        a card was double-clicked
//   })
//   g.set(nodes)          nodes: [{id, x, y}] in the order to draw them (render() is called for each)
//   g.select(id)  g.fit()  g.center(id)  g.marks({id: "class"})  g.zoom(f)  g.toCanvas(clientX, clientY)
//   g.size(id) -> {w, h}  a card's size as drawn (canvas units), for a layout; null when it isn't drawn
//   g.ports(id) -> [{port, x, y, side}]  its dots (and 'in'), inside the card     g.routes({"from|port|to": [{x, y}…]})
//   opts.flow 'down' (default: arrows come in at the top) or 'right' (at the left side, read left to right)
//   edges() may give {stub: "words"}: a tag at the dot instead of a line (a link back to an earlier card); onStub(to, from)
//
// Everything is plain DOM: the cards are HTML (so they take the page's styles and fonts), the arrows an SVG under
// them in the same moving layer.

const NS = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); return e; };

export function createGraph(host, opts) {
  host.classList.add('g-host');
  const layer = document.createElement('div'); layer.className = 'g-layer';
  const lines = svg('svg', { class: 'g-lines', width: '1', height: '1', 'aria-hidden': 'true' });
  const defs = svg('defs');
  const mk = svg('marker', { id: `g-arrow-${Math.random().toString(36).slice(2, 8)}`, viewBox: '0 0 10 10', refX: '9', refY: '5', markerWidth: '7', markerHeight: '7', orient: 'auto-start-reverse' });
  mk.append(svg('path', { d: 'M0 1 10 5 0 9z', fill: 'currentColor' }));
  defs.append(mk); lines.append(defs);
  const wires = svg('g'); lines.append(wires);
  const temp = svg('path', { class: 'g-temp', 'marker-end': `url(#${mk.id})` }); temp.style.display = 'none'; lines.append(temp);
  layer.append(lines);
  host.append(layer);

  const V = { tx: 40, ty: 40, k: 1 };
  const cards = new Map();       // id -> {el, node}
  let selected = null, marked = {};

  const apply = () => { layer.style.transform = `translate(${V.tx}px,${V.ty}px) scale(${V.k})`; host.style.setProperty('--g-k', V.k); };
  apply();
  const toCanvas = (cx, cy) => { const r = host.getBoundingClientRect(); return { x: (cx - r.left - V.tx) / V.k, y: (cy - r.top - V.ty) / V.k }; };

  function portPoint(id, port) {
    const c = cards.get(id); if (!c) return null;
    const p = port ? c.el.querySelector(`[data-port="${CSS.escape(port)}"]`) : null;
    const x0 = c.node.x, y0 = c.node.y;
    if (!p) return { x: x0 + c.el.offsetWidth / 2, y: y0 + c.el.offsetHeight, side: 'bottom' };
    // the port's place inside the card, from offsets (they don't change with the zoom)
    let ox = 0, oy = 0, e = p;
    while (e && e !== c.el) { ox += e.offsetLeft; oy += e.offsetTop; e = e.offsetParent; }
    const right = p.dataset.side === 'right';
    return right ? { x: x0 + c.el.offsetWidth, y: y0 + oy + p.offsetHeight / 2, side: 'right' }
      : { x: x0 + ox + p.offsetWidth / 2, y: y0 + oy + p.offsetHeight / 2, side: 'bottom' };
  }
  // Where arrows come into a card: its top (flow 'down'), or its left side at the header (flow 'right': a
  // conversation read left to right, each option's dot on the right of its row, its card in the next column).
  const flow = opts.flow === 'right' ? 'right' : 'down';
  const IN_Y = 17;
  function inPoint(id) {
    const c = cards.get(id); if (!c) return null;
    return flow === 'right' ? { x: c.node.x, y: c.node.y + Math.min(IN_Y, c.el.offsetHeight / 2), side: 'left' }
      : { x: c.node.x + c.el.offsetWidth / 2, y: c.node.y, side: 'top' };
  }
  function curve(a, b) {
    if (b.side === 'left') {
      const d = Math.max(40, Math.abs(b.x - a.x) / 2, b.x < a.x ? 90 : 0);
      const c1 = a.side === 'right' ? { x: a.x + d, y: a.y } : { x: a.x, y: a.y + d };
      return `M${a.x} ${a.y} C${c1.x} ${c1.y} ${b.x - d} ${b.y} ${b.x} ${b.y}`;
    }
    const d = Math.max(36, Math.abs(b.y - a.y) / 2);
    const c1 = a.side === 'right' ? { x: a.x + d, y: a.y } : { x: a.x, y: a.y + d };
    return `M${a.x} ${a.y} C${c1.x} ${c1.y} ${b.x} ${b.y - d} ${b.x} ${b.y}`;
  }
  function rounded(pts) {             // straight runs, rounded corners
    let d = `M${pts[0].x} ${pts[0].y}`;
    for (let i = 1; i < pts.length - 1; i++) {
      const p = pts[i], q = pts[i - 1], n = pts[i + 1];
      const r = Math.min(10, Math.hypot(p.x - q.x, p.y - q.y) / 2, Math.hypot(n.x - p.x, n.y - p.y) / 2);
      if (r < 0.5) { d += ` L${p.x} ${p.y}`; continue; }
      const u = (s, t) => { const l = Math.hypot(t.x - s.x, t.y - s.y) || 1; return { x: (t.x - s.x) / l, y: (t.y - s.y) / l }; };
      const i1 = u(p, q), o1 = u(p, n);
      d += ` L${p.x + i1.x * r} ${p.y + i1.y * r} Q${p.x} ${p.y} ${p.x + o1.x * r} ${p.y + o1.y * r}`;
    }
    const z = pts[pts.length - 1];
    return `${d} L${z.x} ${z.y}`;
  }
  // An arrow back up (flow 'down': a loop to an earlier card) goes around the right of every card between its ends.
  function around(a, b, from, to) {
    const top = b.y - 22, low = a.side === 'right' ? a.y : a.y + 18;
    const x0 = Math.min(from.node.x, to.node.x);
    let sx = Math.max(from.node.x + from.el.offsetWidth, to.node.x + to.el.offsetWidth, a.x);
    for (const c of cards.values()) {                  // the cards the side run would cross (right of the arrow's left end)
      const y0 = c.node.y, y1 = y0 + c.el.offsetHeight, cr = c.node.x + c.el.offsetWidth;
      if (y1 > top && y0 < low && cr > x0 && cr + 28 > sx) sx = cr;
    }
    sx += 28;
    return rounded(a.side === 'right' ? [a, { x: sx, y: a.y }, { x: sx, y: top }, { x: b.x, y: top }, b]
      : [a, { x: a.x, y: low }, { x: sx, y: low }, { x: sx, y: top }, { x: b.x, y: top }, b]);
  }
  // Routes a layout gave the arrows ({key: [points]}, key "from|port|to"): drawn while both cards are where and as big
  // as they were then; a card moved or grown, its arrows are curves again until the next layout.
  let routeMap = new Map();
  const box = (id) => { const c = cards.get(id); return c ? [c.node.x, c.node.y, c.el.offsetWidth, c.el.offsetHeight].join(',') : ''; };
  function setRoutes(m) {
    routeMap = new Map();
    for (const [k, pts] of Object.entries(m || {})) {
      const [from, , to] = k.split('|');
      if (pts && pts.length > 1) routeMap.set(k, { pts, from: box(from), to: box(to) });
    }
    drawEdges();
  }
  function route(e) {
    const r = routeMap.get(`${e.from}|${e.port}|${e.to}`);
    return r && r.from === box(e.from) && r.to === box(e.to) ? r.pts : null;
  }
  // A link back to an earlier card (a return to a hub or a menu) can be a tag at its dot instead of a line across the
  // graph: edges with `stub` (the words on the tag); clicking it goes to the card (onStub).
  const stubs = document.createElement('div'); stubs.className = 'g-stubs'; layer.append(stubs);
  function drawEdges() {
    wires.textContent = ''; stubs.textContent = '';
    for (const e of opts.edges()) {
      const a = portPoint(e.from, e.port), b = inPoint(e.to);
      if (!a || !b) continue;
      const cls = ['g-wire'];
      if (selected && (e.from === selected || e.to === selected)) cls.push('on');
      if (marked[e.from] && marked[e.to]) cls.push(`m-${marked[e.to]}`);
      if (e.stub) {
        const end = a.side === 'right' ? { x: a.x + 20, y: a.y } : { x: a.x, y: a.y + 20 };
        wires.append(svg('path', { d: `M${a.x} ${a.y} L${end.x} ${end.y}`, class: `${cls.join(' ')} stub` }));
        const t = document.createElement('button'); t.type = 'button'; t.className = `g-stub${cls.includes('on') ? ' on' : ''}`;
        t.textContent = `↩ ${e.stub}`; t.title = `Goes back to ${e.stub}: click to go there`;
        t.style.left = `${end.x + 1}px`; t.style.top = `${end.y}px`;
        t.addEventListener('pointerdown', (ev) => ev.stopPropagation());
        t.addEventListener('click', (ev) => { ev.stopPropagation(); if (opts.onStub) opts.onStub(e.to, e.from); });
        stubs.append(t);
        continue;
      }
      const r = route(e);
      const back = !r && b.side === 'top' && b.y < a.y - 8 && e.from !== e.to;
      const d = r ? rounded([a, ...r.slice(1, -1), b]) : back ? around(a, b, cards.get(e.from), cards.get(e.to)) : curve(a, b);
      wires.append(svg('path', { d, class: cls.join(' '), 'marker-end': `url(#${mk.id})` }));
    }
  }
  function place(c) { c.el.style.left = `${c.node.x}px`; c.el.style.top = `${c.node.y}px`; }
  function set(nodes) {
    const keep = new Set(nodes.map((n) => n.id));
    for (const [id, c] of cards) if (!keep.has(id)) { c.el.remove(); cards.delete(id); }
    for (const n of nodes) {
      let c = cards.get(n.id);
      if (!c) {
        const el = document.createElement('div'); el.className = 'g-card'; el.dataset.id = n.id; el.tabIndex = -1;
        layer.append(el); c = { el, node: n }; cards.set(n.id, c);
      }
      c.node = n;
      c.el.replaceChildren(opts.render(n));
      c.el.classList.toggle('sel', n.id === selected);
      c.el.className = c.el.className.replace(/\bm-\S+/g, '').trim();
      if (marked[n.id]) c.el.classList.add(`m-${marked[n.id]}`);
      place(c);
    }
    drawEdges();
  }
  function select(id) {
    selected = id && cards.has(id) ? id : null;
    for (const [cid, c] of cards) c.el.classList.toggle('sel', cid === selected);
    drawEdges();
  }
  function fit(pad = 40) {
    if (!cards.size) { V.tx = 40; V.ty = 40; V.k = 1; apply(); return; }
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const c of cards.values()) { x0 = Math.min(x0, c.node.x); y0 = Math.min(y0, c.node.y); x1 = Math.max(x1, c.node.x + c.el.offsetWidth); y1 = Math.max(y1, c.node.y + c.el.offsetHeight); }
    for (const t of stubs.children) x1 = Math.max(x1, t.offsetLeft + t.offsetWidth);       // the tags past a card's edge
    const w = host.clientWidth || 800, h = host.clientHeight || 600;
    V.k = Math.max(0.25, Math.min(1.15, (w - pad * 2) / Math.max(1, x1 - x0), (h - pad * 2) / Math.max(1, y1 - y0)));
    V.tx = (w - (x1 - x0) * V.k) / 2 - x0 * V.k; V.ty = Math.max(pad, (h - (y1 - y0) * V.k) / 2) - y0 * V.k;
    apply();
  }
  function center(id) {
    const c = cards.get(id); if (!c) return;
    const w = host.clientWidth, h = host.clientHeight;
    const cx = (c.node.x + c.el.offsetWidth / 2) * V.k + V.tx, cy = (c.node.y + c.el.offsetHeight / 2) * V.k + V.ty;
    if (cx > 60 && cx < w - 60 && cy > 60 && cy < h - 60) return;     // already in sight
    V.tx = w / 2 - (c.node.x + c.el.offsetWidth / 2) * V.k; V.ty = h / 2 - (c.node.y + c.el.offsetHeight / 2) * V.k; apply();
  }
  function zoom(f, cx, cy) {
    const r = host.getBoundingClientRect();
    const px = cx == null ? r.width / 2 : cx - r.left, py = cy == null ? r.height / 2 : cy - r.top;
    const k = Math.max(0.2, Math.min(2.5, V.k * f));
    V.tx = px - ((px - V.tx) / V.k) * k; V.ty = py - ((py - V.ty) / V.k) * k; V.k = k; apply();
  }

  // --- pointer: pan the canvas, drag a card, drag an arrow from a port ---
  let drag = null;
  host.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    const port = e.target.closest('[data-port]'), card = e.target.closest('.g-card');
    if (e.target.closest('input, textarea, select, button:not([data-port]), a')) return;
    if (port && card) {
      drag = { mode: 'wire', from: card.dataset.id, port: port.dataset.port };
      e.preventDefault();
    } else if (card) {
      const c = cards.get(card.dataset.id); if (!c) return;
      const p = toCanvas(e.clientX, e.clientY);
      drag = { mode: 'card', id: c.node.id, dx: p.x - c.node.x, dy: p.y - c.node.y, moved: false, sx: e.clientX, sy: e.clientY };
      if (selected !== c.node.id) { select(c.node.id); opts.onSelect && opts.onSelect(c.node.id); }
    } else {
      drag = { mode: 'pan', sx: e.clientX, sy: e.clientY, tx: V.tx, ty: V.ty, moved: false };
    }
    host.setPointerCapture(e.pointerId);
  });
  host.addEventListener('pointermove', (e) => {
    if (!drag) return;
    if (drag.mode === 'pan') {
      if (Math.abs(e.clientX - drag.sx) + Math.abs(e.clientY - drag.sy) > 3) drag.moved = true;
      V.tx = drag.tx + e.clientX - drag.sx; V.ty = drag.ty + e.clientY - drag.sy; apply();
    } else if (drag.mode === 'card') {
      if (!drag.moved && Math.abs(e.clientX - drag.sx) + Math.abs(e.clientY - drag.sy) < 4) return;
      drag.moved = true;
      const c = cards.get(drag.id), p = toCanvas(e.clientX, e.clientY);
      c.node.x = Math.round(p.x - drag.dx); c.node.y = Math.round(p.y - drag.dy); place(c); drawEdges();
    } else if (drag.mode === 'wire') {
      const a = portPoint(drag.from, drag.port), b = toCanvas(e.clientX, e.clientY);
      temp.setAttribute('d', curve(a, { x: b.x, y: b.y })); temp.style.display = '';
      const over = document.elementFromPoint(e.clientX, e.clientY);
      for (const c of cards.values()) c.el.classList.toggle('drop', !!over && c.el.contains(over) && c.node.id !== drag.from);
    }
  });
  const end = (e) => {
    if (!drag) return;
    const d = drag; drag = null;
    if (d.mode === 'pan' && !d.moved) { select(null); opts.onSelect && opts.onSelect(null); }
    if (d.mode === 'card' && d.moved) { const c = cards.get(d.id); opts.onMove && opts.onMove(d.id, c.node.x, c.node.y); }
    if (d.mode === 'wire') {
      temp.style.display = 'none';
      for (const c of cards.values()) c.el.classList.remove('drop');
      if (e.type !== 'pointercancel') {
        const over = document.elementFromPoint(e.clientX, e.clientY), card = over && over.closest && over.closest('.g-card');
        if (card && host.contains(card) && card.dataset.id !== d.from) opts.onConnect && opts.onConnect(d.from, d.port, card.dataset.id);
        else if (!card) { const p = toCanvas(e.clientX, e.clientY); opts.onConnectEmpty && opts.onConnectEmpty(d.from, d.port, Math.round(p.x), Math.round(p.y)); }
      }
    }
  };
  host.addEventListener('pointerup', end);
  host.addEventListener('pointercancel', end);
  host.addEventListener('dblclick', (e) => { const card = e.target.closest('.g-card'); if (card && opts.onOpen) opts.onOpen(card.dataset.id); });
  host.addEventListener('wheel', (e) => {
    e.preventDefault();
    const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY, dx = e.deltaMode === 1 ? e.deltaX * 16 : e.deltaX;
    if (e.shiftKey) { V.tx -= dy || dx; apply(); return; }         // Shift + wheel: across
    zoom(Math.exp(-dy * 0.0015), e.clientX, e.clientY);            // the wheel zooms around the pointer
  }, { passive: false });

  return {
    set, select, fit, center, zoom: (f) => zoom(f), toCanvas, redraw: drawEdges,
    marks(m) { marked = m || {}; for (const [id, c] of cards) { c.el.className = c.el.className.replace(/\bm-\S+/g, '').trim(); if (marked[id]) c.el.classList.add(`m-${marked[id]}`); } drawEdges(); },
    size(id) { const c = cards.get(id); return c ? { w: c.el.offsetWidth, h: c.el.offsetHeight } : null; },
    /** A card's dots, inside it: [{port, x, y, side}] and where arrows come in ({port: 'in'}), for a layout. */
    ports(id) {
      const c = cards.get(id); if (!c) return [];
      const out = [...c.el.querySelectorAll('[data-port]')].map((p) => { const q = portPoint(id, p.dataset.port); return { port: p.dataset.port, x: q.x - c.node.x, y: q.y - c.node.y, side: q.side }; });
      const i = inPoint(id); out.push({ port: 'in', x: i.x - c.node.x, y: i.y - c.node.y, side: i.side });
      return out;
    },
    routes: setRoutes,
    get selected() { return selected; },
    view: () => ({ ...V }),
  };
}
