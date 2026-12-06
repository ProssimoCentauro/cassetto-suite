/* The suite's theme, the same in the shell and in every module page.
 *
 *   editor  the default: neutral greys and a blue selection, as game engines and 3D tools have them
 *   system  follow the system's light or dark (no data-theme)
 *   light, dark, oled   data-theme on <html>; oled is dark on true black
 *   their tokens are /shared/tokens.css
 *   the retro themes (retro.css): cartridge, pocket, quest, arcade, tape, beige, onebit, homepage, phosphor
 *
 * The retro themes have three options, each on <html> too: data-retro-fonts (on, off: Cassetto's usual fonts),
 * data-retro-fx (on, off: no scanlines, glow or dither) and data-phosphor (amber, green, white).
 *
 * data-density (compact, comfortable) sizes the controls, rows and bands of every theme (tokens.css).
 *
 * The choices are kept in localStorage (one origin for the shell and its pages), and a change made in
 * one page reaches the others through the storage event.
 */
(function () {
  'use strict';
  const KEY = 'cassetto:theme';
  const BASE = ['editor', 'system', 'light', 'dark', 'oled'];
  const DEFAULT = 'editor';    // nothing chosen yet, or a choice this version doesn't know
  const RETRO = ['cartridge', 'pocket', 'quest', 'arcade', 'tape', 'beige', 'onebit', 'homepage', 'phosphor'];
  const THEMES = BASE.concat(RETRO);
  // name: [storage key, data attribute on <html> (camelCase for dataset), the values, the default]
  const OPTS = {
    fonts: ['cassetto:retro-fonts', 'retroFonts', ['on', 'off'], 'on'],
    effects: ['cassetto:retro-fx', 'retroFx', ['on', 'off'], 'on'],
    phosphor: ['cassetto:phosphor', 'phosphor', ['amber', 'green', 'white'], 'amber'],
    density: ['cassetto:density', 'density', ['compact', 'comfortable'], 'compact'],
  };
  const KEYS = [KEY].concat(Object.values(OPTS).map((o) => o[0]));
  const get = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const put = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off: this page only */ } };
  const read = () => { const t = get(KEY); return THEMES.includes(t) ? t : DEFAULT; };
  function opt(name) {
    const o = OPTS[name]; if (!o) return null;
    const v = get(o[0]); return o[2].includes(v) ? v : o[3];
  }
  function apply(t) {
    const root = document.documentElement;
    if (!THEMES.includes(t)) t = read();
    for (const [name, o] of Object.entries(OPTS)) root.dataset[o[1]] = opt(name);
    if (t === 'system') delete root.dataset.theme; else root.dataset.theme = t;
  }
  function set(t) {
    if (!THEMES.includes(t)) return false;
    put(KEY, t);
    apply(t);
    return true;
  }
  function setOpt(name, v) {
    const o = OPTS[name];
    if (!o || !o[2].includes(v)) return false;
    put(o[0], v);
    apply(read());
    return true;
  }
  window.addEventListener('storage', (e) => { if (KEYS.includes(e.key)) apply(read()); });
  apply(read());
  window.CassettoTheme = {
    themes: THEMES, base: BASE, retro: RETRO, default: DEFAULT, get: read, set, apply,
    options: Object.fromEntries(Object.entries(OPTS).map(([n, o]) => [n, o[2].slice()])), opt, setOpt,
  };
})();
