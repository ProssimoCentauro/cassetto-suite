// A conversation as a screenplay, and back: the same data as the graph, not a second copy. Writing in it changes the
// conversation; whatever the text can't say (a node's notes, where its card sits) stays as it was, by node id.
//
//   [n1] ELDA: Late for a stroll, isn't it?        a line: [id] SPEAKER: text   (": text" for no one; ids upper case)
//     | and a second line of the same text
//     [if has(key)]                                 its condition
//     <<give(coin); trust += 1>>                    its effects
//     -> n3                                         what comes next (left out: the node below; "-> ." nothing)
//   [n2] CHOICE                                     a choice, its options under it:
//     * What's down in the cellar? -> n3
//       [if not seen(elda.n3)]
//     * Goodnight. -> n9
//   [n6] BRANCH                                     a branch: the first way whose condition holds, else the -> below
//     ? trust > 2 -> n7
//     ? has(key) -> n8
//     -> n9                                         (a way with no condition, ? -> n4, is always taken)
//   [n4] HUB                                        a hub (no words, lines lead back to it)
//   [n5] JUMP -> other_talk.n2                      a jump: to a node here, or another conversation (or one of its nodes)
//   [n9] END
//   # a comment
//
// A node written without [id] is a new one. toScript(conv, cast) -> text; fromScript(text, conv, cast) ->
// {ok: true, nodes, start} or {ok: false, line, msg}. `cast`: the ids a speaker can be ("player" too), or null.

const KW = { CHOICE: 'choice', BRANCH: 'branch', HUB: 'hub', END: 'end', JUMP: 'jump' };
const FLOWS = new Set(['line', 'hub', 'branch']);     // the kinds with a next of their own

export function toScript(c) {
  const out = [];
  const nodes = c.nodes || [];
  const order = flowOrder(c);
  for (let i = 0; i < order.length; i++) {
    const n = order[i], after = order[i + 1];
    const head = `[${n.id}] `;
    if (n.kind === 'line') {
      const lines = String(n.text || '').split('\n');
      out.push(`${head}${n.who ? n.who.toUpperCase() : ''}: ${lines[0]}`);
      for (const l of lines.slice(1)) out.push(`  | ${l}`);
    } else if (n.kind === 'jump') out.push(`${head}JUMP -> ${n.to || n.next || '.'}`);
    else out.push(`${head}${n.kind.toUpperCase()}`);
    if (n.if) out.push(`  [if ${n.if}]`);
    if (n.do) out.push(`  <<${n.do}>>`);
    if (n.kind === 'branch') for (const o of n.options || []) out.push(`  ?${o.if ? ` ${o.if}` : ''}${o.next ? ` -> ${o.next}` : ''}`);
    if (n.kind === 'choice') {
      for (const o of n.options || []) {
        out.push(`  * ${o.text || ''}${o.next ? ` -> ${o.next}` : ''}`);
        if (o.if) out.push(`    [if ${o.if}]`);
        if (o.do) out.push(`    <<${o.do}>>`);
      }
    }
    if (FLOWS.has(n.kind)) {
      if (n.next && !(after && after.id === n.next)) out.push(`  -> ${n.next}`);
      else if (!n.next && after) out.push('  -> .');
    }
  }
  if (nodes.length) out.push('');
  return out.join('\n');
}

/** The nodes in the order a reader follows them: the start, then depth first along next and the options, then the rest. */
function flowOrder(c) {
  const by = new Map((c.nodes || []).map((n) => [n.id, n]));
  const out = [], seen = new Set();
  const visit = (id) => {
    const stack = [id];
    while (stack.length) {
      const n = by.get(stack.pop());
      if (!n || seen.has(n.id)) continue;
      seen.add(n.id); out.push(n);
      const nx = [];
      if (n.next) nx.push(n.next);
      for (const o of n.options || []) if (o.next) nx.push(o.next);
      for (let k = nx.length - 1; k >= 0; k--) stack.push(nx[k]);
    }
  };
  if (c.start) visit(c.start);
  for (const n of c.nodes || []) visit(n.id);
  return out;
}

export function fromScript(text, c, cast) {
  const old = new Map((c.nodes || []).map((n) => [n.id, n]));
  const nodes = [];
  let cur = null, opt = null, k = 0;
  const ids = new Set();
  const newId = () => { do { k += 1; } while (old.has(`n${k}`) || ids.has(`n${k}`)); return `n${k}`; };
  const fail = (i, msg) => ({ ok: false, line: i + 1, msg });
  const nextOf = [];      // [node, explicit next or undefined]
  const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n');
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const t = raw.trim();
    if (!t || t.startsWith('#')) continue;
    const indented = /^\s/.test(raw);
    if (!indented) {
      let m = /^\[([a-z0-9_]{1,32})\]\s*(.*)$/.exec(t);
      let id, rest;
      if (m) { id = m[1]; rest = m[2]; } else if (/^\[/.test(t)) return fail(i, 'A node’s id is small letters, digits and _, between [ ]: [n1].');
      else { id = null; rest = t; }
      if (id && ids.has(id)) return fail(i, `There are two nodes [${id}].`);
      id = id || newId(); ids.add(id);
      const base = old.get(id) || {};
      let n;
      const kw = /^(CHOICE|BRANCH|HUB|END)$/.exec(rest);
      const jm = /^JUMP\s*->\s*(\S+)$/.exec(rest);
      if (kw) n = { kind: KW[kw[1]] };
      else if (jm) n = { kind: 'jump', target: jm[1] === '.' ? '' : jm[1] };
      else if (/^JUMP\b/.test(rest)) return fail(i, 'A jump says where to: JUMP -> n4, or JUMP -> another_talk.n2');
      else {
        m = /^([A-Z0-9_]*)\s*:\s?(.*)$/.exec(rest);
        if (!m) return fail(i, 'A line is SPEAKER: text (the speaker’s id in capitals, or nothing before the : for no one).');
        const who = m[1].toLowerCase();
        if (who && cast && !cast.includes(who)) return fail(i, `No character ${m[1]} (the cast: ${cast.map((x) => x.toUpperCase()).join(', ')}).`);
        n = { kind: 'line', who, text: m[2] };
      }
      cur = { id, kind: n.kind, who: n.who || '', text: n.text || '', if: '', do: '', next: '', to: '', notes: base.notes || '', options: [],
        x: base.x || 0, y: base.y || 0, _target: n.target, _new: !old.has(id) };
      opt = null; nodes.push(cur); nextOf.push([cur, undefined]);
      continue;
    }
    if (!cur) return fail(i, 'This belongs under a node: start with [id] SPEAKER: text, CHOICE, BRANCH, HUB, JUMP -> … or END.');
    let m;
    if ((m = /^\|\s?(.*)$/.exec(t))) {
      if (cur.kind !== 'line') return fail(i, 'Only a line has more text ( | … ).');
      cur.text += `\n${m[1]}`; continue;
    }
    if ((m = /^\[if\s+(.*)\]$/.exec(t))) { (opt || cur).if = m[1]; continue; }
    if ((m = /^<<(.*)>>$/.exec(t))) { (opt || cur).do = m[1].trim(); continue; }
    if ((m = /^\*\s?(.*?)(?:\s*->\s*([a-z0-9_]{1,32}|\.))?$/.exec(t))) {
      if (cur.kind !== 'choice') return fail(i, 'Options ( * … ) go under a CHOICE.');
      opt = { text: m[1], if: '', do: '', next: m[2] && m[2] !== '.' ? m[2] : '' };
      cur.options.push(opt); continue;
    }
    if ((m = /^\?\s*(.*?)(?:\s*->\s*([a-z0-9_]{1,32}|\.))?$/.exec(t))) {
      if (cur.kind !== 'branch') return fail(i, 'Ways ( ? condition -> node ) go under a BRANCH.');
      opt = { text: '', if: m[1].trim(), do: '', next: m[2] && m[2] !== '.' ? m[2] : '' };
      cur.options.push(opt); continue;
    }
    if ((m = /^->\s*(\S+)$/.exec(t))) {
      if (!FLOWS.has(cur.kind)) return fail(i, `A ${cur.kind} has no “->” of its own${cur.kind === 'choice' ? ': its options go on' : ''}.`);
      nextOf[nextOf.length - 1][1] = m[1] === '.' ? '' : m[1];
      continue;
    }
    return fail(i, 'Under a node: | more text, [if …], <<effects>>, -> next, * an option of a choice, or ? a way of a branch.');
  }
  // what comes next: written, or the node below
  for (let j = 0; j < nextOf.length; j++) {
    const [n, nx] = nextOf[j];
    if (FLOWS.has(n.kind)) n.next = nx !== undefined ? nx : (nextOf[j + 1] ? nextOf[j + 1][0].id : '');
  }
  const here = new Set(nodes.map((n) => n.id));
  for (const n of nodes) {
    if (n.kind === 'jump') {
      const t = n._target || '';
      if (here.has(t)) n.next = t; else n.to = t;
    }
    delete n._target;
    for (const t of [n.next, ...n.options.map((o) => o.next)]) {
      if (t && !here.has(t)) return { ok: false, line: lineOf(lines, n.id), msg: `[${n.id}] goes on to ${t}, which isn’t a node here.` };
    }
  }
  // new nodes go under the one before them, so the graph stays readable
  let prev = null;
  for (const n of nodes) {
    if (n._new && prev) { n.x = prev.x; n.y = prev.y + 130; }
    delete n._new; prev = n;
  }
  const start = here.has(c.start) ? c.start : (nodes[0] ? nodes[0].id : '');
  return { ok: true, nodes, start };
}

function lineOf(lines, id) { const i = lines.findIndex((l) => l.trim().startsWith(`[${id}]`)); return i < 0 ? 1 : i + 1; }
