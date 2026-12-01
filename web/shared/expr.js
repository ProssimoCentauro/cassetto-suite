// Cassetto's small language for conditions and effects, for the pages: the same grammar, checks and words as
// src/cassetto/core/expr.py (read its docstring for the language). tests/expr_parity.mjs keeps the two the same:
// change both together.
//
//   analyze(src, mode, ctx) -> {ok, errors: [{at, end, msg}], reads, writes, ast}     mode: "if" | "do"
//   evaluate(ast, state)    -> a condition's value (throws ExprError)
//   apply(ast, state)       -> [{id, before, after}]: runs effects on state.vals
//
// Positions are code points (as Python counts them), not UTF-16 units.

const KEYWORDS = new Set(['and', 'or', 'not', 'true', 'false']);
const COND_FNS = { has: ['item'], count: ['item'], visits: ['scene'], seen: ['talk'], act: [], state: ['group'] };
const EFFECT_FNS = { set: ['flag'], unset: ['flag'], give: ['item', 'int?'], take: ['item', 'int?'] };
const FN_TYPES = { has: 'bool', count: 'int', visits: 'int', seen: 'bool', act: 'string', state: 'string' };
export const MAX_LEN = 2000;
const KIND_SAY = { flag: 'a flag', item: 'an item', var: 'a variable' };
const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

export class ExprError extends Error {
  constructor(msg, at = 0, end = null) { super(msg); this.msg = msg; this.at = at; this.end = end == null ? at + 1 : end; }
  info() { return { at: this.at, end: this.end, msg: this.msg }; }
}

const ID_START = /[\p{L}_]/u, ID_PART = /[\p{L}\p{M}\p{Nd}_.]/u;
const idStart = (c) => ID_START.test(c), idPart = (c) => ID_PART.test(c);
const digit = (c) => c >= '0' && c <= '9';
const space = (c) => /[ \t\r\f\v\p{Zs}]/u.test(c);
const OPS = ['==', '!=', '<=', '>=', '+=', '-=', '&&', '||', '<', '>', '+', '-', '*', '/', '=', '!', '(', ')', ','];

export function tokenize(src) {
  const s = [...src], out = [], n = s.length;
  let i = 0;
  while (i < n) {
    const ch = s[i];
    if (ch === '\n' || ch === ';') { out.push(['sep', ch, i, i + 1, ch]); i += 1; }
    else if (space(ch)) i += 1;
    else if (digit(ch)) {
      let j = i;
      while (j < n && digit(s[j])) j += 1;
      if (j + 1 < n && s[j] === '.' && digit(s[j + 1])) {
        j += 1;
        while (j < n && digit(s[j])) j += 1;
        out.push(['num', { v: Number(s.slice(i, j).join('')), float: true }, i, j, s.slice(i, j).join('')]);
      } else out.push(['num', { v: Number(s.slice(i, j).join('')), float: false }, i, j, s.slice(i, j).join('')]);
      if (j < n && idStart(s[j])) throw new ExprError('A number can\'t run into a name: put a space or an operator between them.', i, j + 1);
      i = j;
    } else if (ch === '"' || ch === "'") {
      let j = i + 1; const buf = [];
      while (j < n && s[j] !== ch) {
        if (s[j] === '\\' && j + 1 < n) { j += 1; buf.push({ n: '\n', t: '\t' }[s[j]] || s[j]); }
        else if (s[j] === '\n') break;
        else buf.push(s[j]);
        j += 1;
      }
      if (j >= n || s[j] !== ch) throw new ExprError(`This text has no closing ${ch}.`, i, j);
      out.push(['str', buf.join(''), i, j + 1, s.slice(i, j + 1).join('')]);
      i = j + 1;
    } else if (ch === '`') {
      let j = i + 1;
      while (j < n && s[j] !== '`' && s[j] !== '\n') j += 1;
      if (j >= n || s[j] !== '`') throw new ExprError('This id has no closing `.', i, j);
      const name = s.slice(i + 1, j).join('');
      if (!name.trim()) throw new ExprError('An id between backticks can\'t be empty.', i, j + 1);
      out.push(['id', name, i, j + 1, s.slice(i, j + 1).join('')]);
      i = j + 1;
    } else if (idStart(ch)) {
      let j = i + 1;
      while (j < n && idPart(s[j])) j += 1;
      const word = s.slice(i, j).join('');
      if (word.endsWith('.')) throw new ExprError(`An id can't end with a dot: ${word}`, i, j);
      out.push([KEYWORDS.has(word) ? 'kw' : 'id', word, i, j, word]);
      i = j;
    } else {
      const two = s.slice(i, i + 2).join('');
      const op = OPS.includes(two) ? two : OPS.includes(ch) ? ch : null;
      if (op === null) throw new ExprError(`${ch} means nothing here.`, i, i + 1);
      out.push(['op', op, i, i + op.length, op]);
      i += op.length;
    }
  }
  out.push(['end', '', n, n, '']);
  return out;
}

const BINARY = { or: 1, '||': 1, and: 2, '&&': 2, '==': 3, '!=': 3, '<': 4, '<=': 4, '>': 4, '>=': 4, '+': 5, '-': 5, '*': 6, '/': 6 };
const CANON = { '||': 'or', '&&': 'and', '!': 'not' };
const canon = (op) => CANON[op] || op;

class Parser {
  constructor(toks) { this.t = toks; this.i = 0; }
  peek() { return this.t[this.i]; }
  take() { return this.t[this.i++]; }
  expect(value, what) {
    const tok = this.peek();
    if (tok[0] === 'op' && tok[1] === value) return this.take();
    throw new ExprError(`Expected ${what} here.`, tok[2], Math.max(tok[3], tok[2] + 1));
  }
  expr(prec = 0) {
    let left = this.unary();
    for (;;) {
      const tok = this.peek();
      const op = tok[0] === 'op' || tok[0] === 'kw' ? tok[1] : null;
      if (op === null || !has(BINARY, op) || BINARY[op] <= prec) return left;
      this.take();
      const right = this.expr(BINARY[op]);
      left = { t: 'bin', op: canon(op), a: left, b: right, at: left.at, end: right.end };
    }
  }
  unary() {
    const tok = this.peek();
    if ((tok[0] === 'kw' && tok[1] === 'not') || (tok[0] === 'op' && (tok[1] === '!' || tok[1] === '-'))) {
      this.take();
      // not takes a whole comparison (not a == b is not (a == b)); minus only the value after it
      const x = this.expr(tok[1] === '-' ? 6 : BINARY.and);
      return { t: 'un', op: canon(tok[1]), x, at: tok[2], end: x.end };
    }
    return this.primary();
  }
  primary() {
    const [kind, v, at, end] = this.take();
    if (kind === 'num') return { t: 'num', v: v.v, float: v.float, at, end };
    if (kind === 'str') return { t: 'str', v, at, end };
    if (kind === 'kw' && (v === 'true' || v === 'false')) return { t: 'bool', v: v === 'true', at, end };
    if (kind === 'op' && v === '(') {
      const x = this.expr();
      const close = this.expect(')', 'a closing )');
      return { ...x, at, end: close[3] };
    }
    if (kind === 'id') {
      const nxt = this.peek();
      if (nxt[0] === 'op' && nxt[1] === '(') {
        this.take();
        const args = [];
        if (!(this.peek()[0] === 'op' && this.peek()[1] === ')')) {
          args.push(this.expr());
          while (this.peek()[0] === 'op' && this.peek()[1] === ',') { this.take(); args.push(this.expr()); }
        }
        const close = this.expect(')', 'a closing ) or a , between the arguments');
        return { t: 'call', fn: v, args, at, end: close[3] };
      }
      return { t: 'id', name: v, at, end };
    }
    if (kind === 'end') throw new ExprError('Something is missing at the end.', at, at + 1);
    if (kind === 'sep') throw new ExprError('Something is missing before this.', at, end);
    throw new ExprError(`${v} can't start a value here.`, at, end);
  }
  statement() {
    const tok = this.peek(), nxt = this.t[this.i + 1];
    if (tok[0] === 'id' && nxt[0] === 'op' && ['=', '+=', '-='].includes(nxt[1])) {
      this.take(); this.take();
      const x = this.expr();
      return { t: 'assign', op: nxt[1], name: tok[1], x, at: tok[2], end: x.end, name_end: tok[3] };
    }
    return this.expr();
  }
}

export function parse(src, mode = 'if') {
  if (typeof src !== 'string') throw new ExprError('A condition or an effect is text.', 0, 0);
  const len = [...src].length;
  if (len > MAX_LEN) throw new ExprError(`This is longer than ${MAX_LEN} characters.`, MAX_LEN, len);
  let toks = tokenize(src);
  if (mode === 'if') {
    toks = toks.filter((t) => !(t[0] === 'sep' && t[1] === '\n'));
    const p = new Parser(toks);
    if (p.peek()[0] === 'end') return { t: 'empty', at: 0, end: 0 };
    const x = p.expr();
    const tok = p.peek();
    if (tok[0] === 'op' && ['=', '+=', '-='].includes(tok[1])) {
      throw new ExprError('A condition compares, it doesn\'t change anything: use == to compare (effects go in Do).', tok[2], tok[3]);
    }
    if (tok[0] === 'sep') throw new ExprError('A condition is one expression: join the parts with and / or.', tok[2], tok[3]);
    if (tok[0] !== 'end') throw new ExprError(`Expected and, or or the end, not ${tok[4]}.`, tok[2], Math.max(tok[3], tok[2] + 1));
    return x;
  }
  const p = new Parser(toks), body = [];
  for (;;) {
    while (p.peek()[0] === 'sep') p.take();
    if (p.peek()[0] === 'end') break;
    body.push(p.statement());
    const tok = p.peek();
    if (tok[0] !== 'sep' && tok[0] !== 'end') {
      throw new ExprError(`Put a ; or a new line between two effects (found ${tok[4]}).`, tok[2], Math.max(tok[3], tok[2] + 1));
    }
  }
  return { t: 'do', body, at: 0, end: len };
}

const isNum = (t) => t === 'int' || t === 'float';
const SAY = { bool: 'true or false', int: 'a whole number', float: 'a number', string: 'text' };
const say = (t) => SAY[t] || t;
const said = (t) => (isNum(t) ? 'a number' : say(t));

class Checker {
  constructor(ctx, mode) {
    ctx = ctx || {};
    this.vars = ctx.vars == null ? null : ctx.vars;
    this.scenes = ctx.scenes == null ? null : new Set(ctx.scenes);
    this.convs = ctx.conversations == null ? null : ctx.conversations;
    this.groups = ctx.groups == null ? null : ctx.groups;
    this.mode = mode;
    this.errors = []; this.reads = []; this.writes = [];
  }
  err(msg, node) { this.errors.push({ at: node.at, end: node.end, msg }); }
  vget(name) { return this.vars && has(this.vars, name) ? this.vars[name] : null; }
  var(name, node, want = null) {
    if (this.vars === null) return { kind: want || 'var', type: 'any' };
    const v = this.vget(name);
    if (v == null) {
      const what = { flag: 'flag', item: 'item' }[want || ''] || 'flag, item or variable';
      this.err(`No ${what} called ${name} (add it to the game state first).`, node);
      return null;
    }
    if (want && v.kind !== want) {
      this.err(`${name} is ${KIND_SAY[v.kind] || v.kind}, not ${KIND_SAY[want]}.`, node);
      return null;
    }
    return v;
  }
  typeOf(v) {
    if (v.kind === 'flag') return 'bool';
    if (v.kind === 'item') return 'int';
    const t = v.type || 'any';
    return t === 'enum' ? 'string' : t;
  }
  argId(a) { return a.t === 'id' ? a.name : a.t === 'str' ? a.v : null; }
  check(n) {
    const t = n.t;
    if (t === 'num') return n.float ? 'float' : 'int';
    if (t === 'str') return 'string';
    if (t === 'bool' || t === 'empty') return 'bool';
    if (t === 'id') {
      const v = this.var(n.name, n);
      if (v == null) return 'any';
      this.reads.push(n.name);
      return this.typeOf(v);
    }
    if (t === 'un') {
      const x = this.check(n.x);
      if (n.op === 'not' && x !== 'bool' && x !== 'any') this.err('not goes before something true or false.', n.x);
      if (n.op === '-' && !(isNum(x) || x === 'any')) this.err('Only a number can be made negative.', n.x);
      return n.op === 'not' ? 'bool' : x;
    }
    if (t === 'bin') {
      const a = this.check(n.a), b = this.check(n.b), op = n.op;
      if (op === 'and' || op === 'or') {
        for (const [side, ty] of [[n.a, a], [n.b, b]]) if (ty !== 'bool' && ty !== 'any') this.err(`${op} joins things that are true or false.`, side);
        return 'bool';
      }
      if (op === '==' || op === '!=') {
        if (a !== 'any' && b !== 'any' && a !== b && !(isNum(a) && isNum(b))) this.err(`These can't be compared: ${said(a)} and ${said(b)}.`, n);
        this.enumLiteral(n);
        return 'bool';
      }
      if (['<', '<=', '>', '>='].includes(op)) {
        for (const [side, ty] of [[n.a, a], [n.b, b]]) if (!(isNum(ty) || ty === 'any')) this.err(`${op} compares numbers.`, side);
        return 'bool';
      }
      for (const [side, ty] of [[n.a, a], [n.b, b]]) if (!(isNum(ty) || ty === 'any')) this.err(`${op} works on numbers.`, side);
      if (a === 'any' || b === 'any') return 'any';
      return op === '/' || a === 'float' || b === 'float' ? 'float' : 'int';
    }
    if (t === 'call') return this.call(n);
    if (t === 'assign') { this.err('A change goes in the effects (Do), not in a condition.', n); return 'any'; }
    return 'any';
  }
  enumLiteral(n) {
    for (const [x, y] of [[n.a, n.b], [n.b, n.a]]) {
      if (x.t === 'id' && y.t === 'str' && this.vars && Object.keys(this.vars).length) {
        const v = this.vget(x.name) || {};
        if (v.type === 'enum' && v.values && v.values.length && !v.values.includes(y.v)) this.err(`${x.name} is one of ${v.values.join(', ')}, never "${y.v}".`, y);
      }
      if (x.t === 'call' && x.fn === 'state' && y.t === 'str' && this.groups && Object.keys(this.groups).length && x.args.length) {
        const g = this.argId(x.args[0]);
        if (g != null && has(this.groups, g) && !this.groups[g].includes(y.v)) this.err(`${g} has no state ${y.v} (its states: ${this.groups[g].join(', ') || 'none'}).`, y);
      }
    }
  }
  call(n) {
    const { fn, args } = n;
    if (has(EFFECT_FNS, fn)) {
      if (this.mode === 'if') { this.err(`${fn}() changes the game: it goes in the effects (Do), not in a condition.`, n); return 'any'; }
      return this.effect(n);
    }
    if (!has(COND_FNS, fn)) {
      const known = [...Object.keys(COND_FNS), ...(this.mode === 'do' ? Object.keys(EFFECT_FNS) : [])].map((f) => `${f}()`).join(', ');
      this.err(`There is no ${fn}() (there are ${known}).`, n);
      return 'any';
    }
    const want = COND_FNS[fn];
    if (args.length !== want.length) {
      this.err(`${fn}() takes ${want.length || 'no'} argument${want.length !== 1 ? 's' : ''}${want.length ? ': ' + want.map((w) => (w === 'item' ? 'an ' : 'a ') + w).join(', ') : ''}.`, n);
      return FN_TYPES[fn];
    }
    if (want.length) {
      const a = args[0], name = this.argId(a);
      if (name == null) this.err(`${fn}() takes the id of a${want[0] === 'item' ? 'n' : ''} ${want[0].replace('talk', 'conversation')}.`, a);
      else if (want[0] === 'item') { if (this.var(name, a, 'item') != null) this.reads.push(name); }
      else if (want[0] === 'scene') { if (this.scenes !== null && !this.scenes.has(name)) this.err(`No scene ${name} in the world.`, a); }
      else if (want[0] === 'talk') {
        if (this.convs !== null) {
          const k = name.indexOf('.'), conv = k < 0 ? name : name.slice(0, k), node = k < 0 ? '' : name.slice(k + 1);
          if (!has(this.convs, conv)) this.err(`No conversation ${conv}.`, a);
          else if (node && !this.convs[conv].includes(node)) this.err(`The conversation ${conv} has no node ${node}.`, a);
        }
      } else if (want[0] === 'group') {
        if (this.groups !== null && !has(this.groups, name)) this.err(`No group of states called ${name} (the world's: ${Object.keys(this.groups).join(', ') || 'none'}).`, a);
      }
    }
    return FN_TYPES[fn];
  }
  effect(n) {
    const { fn, args } = n, want = EFFECT_FNS[fn];
    const need = want.filter((w) => !w.endsWith('?')).length;
    if (!(need <= args.length && args.length <= want.length)) {
      this.err(`${fn}() takes ${want[0] === 'flag' ? 'a flag' : 'an item, and how many (1 if left out)'}.`, n);
      return 'effect';
    }
    const a = args[0], name = this.argId(a);
    if (name == null) this.err(`${fn}() takes the id of a${want[0] === 'item' ? 'n' : ''} ${want[0]}.`, a);
    else if (this.var(name, a, want[0]) != null) this.writes.push(name);
    if (args.length > 1) {
      const ty = this.check(args[1]);
      if (ty !== 'int' && ty !== 'any') this.err(`How many to ${fn} is a whole number.`, args[1]);
    }
    return 'effect';
  }
  statement(n) {
    if (n.t === 'assign') {
      const node = { at: n.at, end: n.name_end };
      const v = this.var(n.name, node);
      const ty = this.check(n.x);
      if (v == null) return;
      if (v.kind === 'item') { this.err(`${n.name} is an item: give() and take() change how many the player has.`, node); return; }
      const vt = this.typeOf(v);
      this.writes.push(n.name);
      if (n.op !== '=') {
        this.reads.push(n.name);
        if (!(isNum(vt) || vt === 'any')) this.err(`${n.op} adds to or takes from a number; ${n.name} is ${say(vt)}.`, node);
        else if (!(isNum(ty) || ty === 'any')) this.err(`${n.op} takes a number.`, n.x);
        else if (vt === 'int' && ty === 'float') this.err(`${n.name} is a whole number.`, n.x);
        return;
      }
      if (vt === 'any' || ty === 'any') return;
      if (vt === 'int' && ty === 'float') this.err(`${n.name} is a whole number.`, n.x);
      else if (vt !== ty && !(vt === 'float' && ty === 'int')) this.err(`${n.name} is ${say(vt)}, this is ${say(ty)}.`, n.x);
      else if (v.type === 'enum' && n.x.t === 'str' && v.values && v.values.length && !v.values.includes(n.x.v)) this.err(`${n.name} is one of ${v.values.join(', ')}, never "${n.x.v}".`, n.x);
      return;
    }
    if (n.t === 'call' && has(EFFECT_FNS, n.fn)) { this.effect(n); return; }
    this.check(n);
    this.err('An effect changes something: set(x), unset(x), give(x), take(x) or x = …', n);
  }
}

const uniq = (a) => [...new Set(a)];

export function analyze(src, mode = 'if', ctx = null) {
  if (mode !== 'if' && mode !== 'do') throw new Error("mode is 'if' or 'do'");
  let ast;
  try { ast = parse(src, mode); } catch (e) {
    if (e instanceof ExprError) return { ok: false, errors: [e.info()], reads: [], writes: [], ast: null };
    throw e;
  }
  const c = new Checker(ctx, mode);
  if (mode === 'if') {
    const ty = c.check(ast);
    if (ty !== 'bool' && ty !== 'any' && !c.errors.length) c.err(`A condition is true or false; this is ${say(ty)} (compare it: … > 0, … == "x").`, ast);
  } else for (const st of ast.body) c.statement(st);
  return { ok: !c.errors.length, errors: c.errors, reads: uniq(c.reads), writes: uniq(c.writes), ast };
}

function val(state, name, node) {
  const vals = state.vals || {};
  if (!has(vals, name)) throw new ExprError(`${name} has no value.`, node.at, node.end);
  return vals[name];
}
const argOf = (a) => (a.t === 'id' ? a.name : String(a.v == null ? '' : a.v));
const int = (x) => Math.trunc(Number(x || 0));

export function evaluate(n, state) {
  const t = n.t;
  if (t === 'num' || t === 'str' || t === 'bool') return n.v;
  if (t === 'empty') return true;
  if (t === 'id') return val(state, n.name, n);
  if (t === 'un') { const x = evaluate(n.x, state); return n.op === 'not' ? !x : -x; }
  if (t === 'bin') {
    const op = n.op;
    if (op === 'and') return Boolean(evaluate(n.a, state)) && Boolean(evaluate(n.b, state));
    if (op === 'or') return Boolean(evaluate(n.a, state)) || Boolean(evaluate(n.b, state));
    const a = evaluate(n.a, state), b = evaluate(n.b, state);
    switch (op) {
      case '==': return a === b;
      case '!=': return a !== b;
      case '<': return a < b;
      case '<=': return a <= b;
      case '>': return a > b;
      case '>=': return a >= b;
      case '+': return a + b;
      case '-': return a - b;
      case '*': return a * b;
      case '/': if (b === 0) throw new ExprError('Division by zero.', n.at, n.end); return a / b;
      default: break;
    }
  }
  if (t === 'call') {
    const { fn, args } = n, vals = state.vals || {};
    if (fn === 'has') return int(vals[argOf(args[0])]) > 0;
    if (fn === 'count') return int(vals[argOf(args[0])]);
    if (fn === 'visits') return int((state.visits || {})[argOf(args[0])]);
    if (fn === 'seen') return (state.seen || []).includes(argOf(args[0]));
    if (fn === 'act') return String(state.act == null ? '' : state.act);
    if (fn === 'state') { const v = (state.states || {})[argOf(args[0])]; return String(v == null ? '' : v); }
  }
  throw new ExprError('This can\'t be worked out.', n.at, n.end);
}

export function apply(ast, state) {
  const vals = state.vals || (state.vals = {});
  const out = [];
  for (const st of ast.body || []) {
    let id, before;
    if (st.t === 'assign') {
      id = st.name; before = has(vals, id) ? vals[id] : null;
      let x = evaluate(st.x, state);
      if (st.op === '+=') x = val(state, id, st) + x;
      else if (st.op === '-=') x = val(state, id, st) - x;
      vals[id] = x;
    } else {
      id = argOf(st.args[0]); before = has(vals, id) ? vals[id] : null;
      if (st.fn === 'set' || st.fn === 'unset') vals[id] = st.fn === 'set';
      else {
        const k = st.args.length > 1 ? int(evaluate(st.args[1], state)) : 1, have = int(before);
        if (st.fn === 'take' && have < k) throw new ExprError(`take(${id}): the player has ${have}, not ${k}.`, st.at, st.end);
        vals[id] = st.fn === 'give' ? have + k : have - k;
      }
    }
    out.push({ id, before, after: vals[id] });
  }
  return out;
}
