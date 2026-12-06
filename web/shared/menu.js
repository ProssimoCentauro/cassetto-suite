/* The suite's context menu: what a right-click (or Shift+F10, or the Menu key) on something offers, as editors do.
 *
 * The shell links this file and Cassetto serves every module page with it in its <head> (core/modules.py,
 * with_suite_look), so it is there before a page's own scripts. A page on its own (Plastico, Puzzle Charts) may not
 * have it: pages check for window.CassettoMenu.
 *
 *   CassettoMenu.bind(root, {item, items, empty, select})
 *       item     a selector: the things in `root` that have a menu (a tree row, a card, a file)
 *       items    (el, ev) => the menu for one of them
 *       empty    (ev) => the menu for the space around them (optional)
 *       select   (el, ev) => picks the thing first, as an editor does before it shows its menu (optional)
 *       capture  listen before the things inside `root` do (a 3D view whose controls take the right button)
 *     Returns an unbind function.
 *   CassettoMenu.open(items, at, opts)   at: {x, y} (the window's coordinates) or an element to open under;
 *                                         opts.back: the element the focus goes back to
 *   CassettoMenu.close()
 *   CassettoMenu.isOpen()
 *
 * An item is {label, run, action, keys, danger, disabled, hint} or '-' for a line between groups:
 *   action  an action id of web/shared/keys.js ("plastico.delete"): the menu shows its keys as they are now
 *   keys    keys to show when there is no action id ("Enter")
 *   hint    a tooltip (why an item is disabled, say)
 * Empty groups and lines at the ends are dropped, so a menu can be built from parts that may be empty.
 *
 * In the menu: Up and Down (Home, End) move, Enter or Space runs, Escape or Tab closes, a letter goes to the next
 * item starting with it. A click outside, the window losing the focus, a scroll or a resize close it.
 *
 * The browser's own menu (Back, Reload, Inspect…) never shows, except in a text field, where its Cut, Copy and
 * Paste are what a person expects. A right-button drag (Plastico pans the view with it) opens no menu: only a
 * press and release in about the same place does, wherever the platform fires the event (on the press or the
 * release).
 */
(function () {
  'use strict';
  if (window.CassettoMenu) return;

  const CSS = `
.cs-menu{position:fixed;z-index:10000;min-width:190px;max-width:340px;max-height:calc(100vh - 16px);overflow:auto;padding:4px;
  background:var(--surface,#FAFBFC);color:var(--ink,#14202A);border:1px solid var(--line,#C6D0D7);border-radius:6px;
  box-shadow:var(--shadow,0 8px 24px rgba(0,0,0,.25));font:400 12px/1.2 var(--f-ui,system-ui,sans-serif);user-select:none}
.cs-menu:focus{outline:none}
.cs-menu .cs-mi{display:flex;align-items:center;gap:18px;width:100%;height:var(--h-ctl,24px);padding:0 8px;border:0;border-radius:3px;
  background:none;color:inherit;font:inherit;text-align:left;cursor:default;white-space:nowrap}
.cs-menu .cs-mi .cs-l{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis}
.cs-menu .cs-mi .cs-k{flex:none;font:400 11px/1 var(--f-mono,ui-monospace,monospace);color:var(--muted,#5D6D79)}
.cs-menu .cs-mi.danger{color:var(--danger,#B42318)}
.cs-menu .cs-mi:disabled{opacity:.45}
.cs-menu .cs-mi:not(:disabled):is(:hover,:focus){outline:none;background:var(--sel,#D6E4F2);color:var(--sel-ink,inherit)}
.cs-menu .cs-mi:not(:disabled):is(:hover,:focus) .cs-k{color:inherit;opacity:.8}
.cs-menu .cs-sep{height:1px;margin:4px 2px;background:var(--line-2,var(--line,#D9E1E6))}
`;
  let style = null;
  const addStyle = () => {
    if (style || !document.head) return;
    style = document.createElement('style'); style.id = 'cs-menu-style'; style.textContent = CSS;
    document.head.prepend(style);          // before the page's own styles: a page or a theme may restyle it
  };

  const EDITABLE = 'input:not([type=checkbox],[type=radio],[type=range],[type=color],[type=button],[type=submit],[type=reset],[type=file]),textarea,[contenteditable=""],[contenteditable="true"]';
  const editable = (t) => !!(t && t.closest && t.closest(EDITABLE));

  let box = null, back = null, closing = null;

  function clean(items) {
    const out = [];
    for (const it of items || []) {
      if (!it) continue;
      if (it === '-') { if (out.length && out[out.length - 1] !== '-') out.push('-'); continue; }
      out.push(it);
    }
    while (out.length && out[out.length - 1] === '-') out.pop();
    return out;
  }

  function keysOf(it) {
    if (it.action && window.CassettoKeys) { try { return window.CassettoKeys.label(it.action) || ''; } catch (e) { return ''; } }
    return it.keys || '';
  }

  function close(opts) {
    if (!box) return;
    const b = box; box = null;
    if (closing) { closing(); closing = null; }
    b.remove();
    const to = back; back = null;
    if (!(opts && opts.keepFocus) && to && to.isConnected && typeof to.focus === 'function') { try { to.focus({ preventScroll: true }); } catch (e) { /* gone */ } }
  }

  function open(items, at, opts) {
    close({ keepFocus: true });
    const list = clean(items);
    if (!list.length) return null;
    addStyle();
    opts = opts || {};
    back = opts.back || document.activeElement;
    const m = document.createElement('div');
    m.className = 'cs-menu'; m.setAttribute('role', 'menu'); m.tabIndex = -1;
    if (opts.label) m.setAttribute('aria-label', opts.label);
    for (const it of list) {
      if (it === '-') { const s = document.createElement('div'); s.className = 'cs-sep'; s.setAttribute('role', 'separator'); m.append(s); continue; }
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'cs-mi' + (it.danger ? ' danger' : ''); b.setAttribute('role', 'menuitem'); b.tabIndex = -1;
      if (it.disabled) { b.disabled = true; b.setAttribute('aria-disabled', 'true'); }
      if (it.hint) b.title = it.hint;
      if (it.action) b.dataset.action = it.action;
      const l = document.createElement('span'); l.className = 'cs-l'; l.textContent = it.label;
      b.append(l);
      const k = keysOf(it);
      if (k) { const s = document.createElement('span'); s.className = 'cs-k'; s.textContent = k; b.append(s); b.setAttribute('aria-keyshortcuts', k); }
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        if (it.disabled) return;
        close();                                    // the focus goes back first: what runs may move it on
        try { it.run && it.run(); } catch (err) { console.error(err); }
      });
      b.addEventListener('pointermove', () => { if (document.activeElement !== b && !b.disabled) b.focus({ preventScroll: true }); });
      m.append(b);
    }
    m.addEventListener('keydown', onKey);
    m.addEventListener('contextmenu', (e) => e.preventDefault());
    document.body.append(m);
    box = m;
    // where: at the pointer, or under an element; kept inside the window
    let x = 0, y = 0;
    if (at && typeof at.getBoundingClientRect === 'function') { const r = at.getBoundingClientRect(); x = r.left + Math.min(16, r.width / 2); y = r.bottom - 2; }
    else if (at) { x = at.x; y = at.y; }
    const w = m.offsetWidth, h = m.offsetHeight, W = window.innerWidth, H = window.innerHeight;
    if (x + w > W - 4) x = Math.max(4, x - w);
    if (y + h > H - 4) y = Math.max(4, H - h - 4);
    m.style.left = `${Math.round(x)}px`; m.style.top = `${Math.round(y)}px`;
    const first = enabled()[0];
    (first || m).focus({ preventScroll: true });
    // what closes it
    const outside = (e) => { if (box && !box.contains(e.target)) close({ keepFocus: e.type === 'pointerdown' }); };
    const away = () => close({ keepFocus: true });
    const scroll = (e) => { if (box && !box.contains(e.target)) close({ keepFocus: true }); };
    document.addEventListener('pointerdown', outside, true);
    window.addEventListener('blur', away);
    window.addEventListener('resize', away);
    document.addEventListener('scroll', scroll, true);
    closing = () => {
      document.removeEventListener('pointerdown', outside, true);
      window.removeEventListener('blur', away);
      window.removeEventListener('resize', away);
      document.removeEventListener('scroll', scroll, true);
    };
    return m;
  }

  const enabled = () => (box ? [...box.querySelectorAll('.cs-mi:not(:disabled)')] : []);

  function onKey(e) {
    const all = enabled(); if (!all.length) { if (e.key === 'Escape') close(); return; }
    const i = all.indexOf(document.activeElement);
    const go = (j) => { e.preventDefault(); all[(j + all.length) % all.length].focus({ preventScroll: true }); };
    if (e.key === 'ArrowDown') go(i + 1);
    else if (e.key === 'ArrowUp') go(i < 0 ? all.length - 1 : i - 1);
    else if (e.key === 'Home') go(0);
    else if (e.key === 'End') go(all.length - 1);
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === 'Tab') { e.preventDefault(); close(); }
    else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (i >= 0) all[i].click(); }
    else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const c = e.key.toLowerCase();
      const order = all.slice(i + 1).concat(all.slice(0, i + 1));
      const hit = order.find((b) => (b.querySelector('.cs-l').textContent || '').trim().toLowerCase().startsWith(c));
      if (hit) { e.preventDefault(); hit.focus({ preventScroll: true }); }
    }
    e.stopPropagation();                            // the page's own keys don't run while the menu is open
  }

  /* ------------------------------------------------------------------ right-button presses and drags */
  let down = null;                                  // {x, y, t}: where the right button went down
  const SLOP = 5;
  document.addEventListener('pointerdown', (e) => { if (e.button === 2) down = { x: e.clientX, y: e.clientY, t: Date.now() }; }, true);
  const moved = (x, y) => !!down && Math.hypot(x - down.x, y - down.y) > SLOP;

  // runs show() for a mouse's contextmenu event only if the press was a click, not a drag
  function afterClick(e, show) {
    if (e.buttons & 2) {                            // fired on the press (Linux, macOS): wait for the release
      const at = { x: e.clientX, y: e.clientY };
      const up = (u) => {
        if (u.button !== 2) return;
        window.removeEventListener('pointerup', up, true);
        if (Math.hypot(u.clientX - at.x, u.clientY - at.y) <= SLOP) show(at);
      };
      window.addEventListener('pointerup', up, true);
      return;
    }
    if (moved(e.clientX, e.clientY)) return;        // fired on the release (Windows) after a drag
    show({ x: e.clientX, y: e.clientY });
  }

  /* ------------------------------------------------------------------ binding a menu to a part of the page */
  let lastKeyOpen = 0;
  function bind(root, cfg) {
    if (!root) return () => {};
    const find = (t) => (cfg.item && t && t.closest ? t.closest(cfg.item) : null);
    const inside = (el) => el && root.contains(el);
    const menuFor = (el, ev) => {
      if (el && inside(el)) { if (cfg.select) cfg.select(el, ev); return { items: cfg.items(el, ev), back: el }; }
      return cfg.empty ? { items: cfg.empty(ev), back: null } : null;
    };
    const onContext = (e) => {
      if (editable(e.target) || (e.defaultPrevented && !cfg.capture)) return;
      e.preventDefault();
      if (e.button !== 2) {                         // from the keyboard (the Menu key, Shift+F10): at the focused thing
        if (Date.now() - lastKeyOpen < 400) return;
        fromKeys(e);
        return;
      }
      const el = find(e.target);
      afterClick(e, (at) => {
        const m = menuFor(el, e);
        if (m) open(m.items, at, { back: m.back || document.activeElement });
      });
    };
    const fromKeys = (e) => {
      const f = document.activeElement;
      const el = inside(f) ? find(f) : null;
      if (!el && !(inside(f) || f === root)) return false;
      const m = menuFor(el, e);
      if (!m) return false;
      const r = (el || root).getBoundingClientRect();
      open(m.items, el ? el : { x: r.left + r.width / 2, y: r.top + r.height / 2 }, { back: el || f });
      return true;
    };
    const onKeys = (e) => {
      if (!(e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey))) return;
      if (editable(e.target)) return;
      if (fromKeys(e)) { e.preventDefault(); e.stopPropagation(); lastKeyOpen = Date.now(); }
    };
    const cap = !!cfg.capture;
    root.addEventListener('contextmenu', onContext, cap);
    root.addEventListener('keydown', onKeys, cap);
    return () => { root.removeEventListener('contextmenu', onContext, cap); root.removeEventListener('keydown', onKeys, cap); };
  }

  // the browser's own menu: only in text fields
  document.addEventListener('contextmenu', (e) => { if (!e.defaultPrevented && !editable(e.target)) e.preventDefault(); });

  window.CassettoMenu = { bind, open, close, isOpen: () => !!box, editable };
})();
