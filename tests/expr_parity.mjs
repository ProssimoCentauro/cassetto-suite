// Reads cases as JSON on stdin ([{src, mode, ctx, state}]) and prints what web/shared/expr.js makes of each, for
// test_expr.py: the same errors, reads and writes, and the same value or effects when it runs.
import { analyze, evaluate, apply, ExprError } from '../web/shared/expr.js';

function run(c) {
  const r = analyze(c.src, c.mode, c.ctx);
  const out = { ok: r.ok, errors: r.errors, reads: r.reads, writes: r.writes };
  if (r.ok && c.state) {
    try {
      if (c.mode === 'if') out.value = evaluate(r.ast, c.state);
      else { const st = structuredClone(c.state); out.changes = apply(r.ast, st); out.vals = st.vals; }
    } catch (e) {
      if (!(e instanceof ExprError)) throw e;
      out.runtime = e.info();
    }
  }
  return out;
}

let raw = '';
process.stdin.on('data', (d) => { raw += d; });
process.stdin.on('end', () => { process.stdout.write(JSON.stringify(JSON.parse(raw).map(run))); });
