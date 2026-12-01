// The screenplay is the conversation written out: writing it and reading it back gives the same conversation.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { toScript, fromScript } from '../script.js';

const conv = {
  id: 'elda', start: 'n1', nodes: [
    { id: 'n1', kind: 'line', who: 'elda', text: 'Late for a stroll?\nIt is, isn’t it.', if: 'not seen(elda)', do: 'set(met)', next: 'n2', to: '', notes: 'warm', options: [], x: 10, y: 20 },
    { id: 'n2', kind: 'choice', who: '', text: '', if: '', do: '', next: '', to: '', notes: '', x: 10, y: 150, options: [
      { text: 'What’s down there? -> really', if: 'has(lamp)', do: 'trust += 1', next: 'n3' },
      { text: 'Goodnight.', if: '', do: '', next: 'n9' },
      { text: '', if: '', do: '', next: '' }] },
    { id: 'n3', kind: 'line', who: '', text: 'The wind.', if: '', do: '', next: 'n2', to: '', notes: '', options: [], x: 0, y: 300 },
    { id: 'n4', kind: 'hub', who: '', text: '', if: '', do: '', next: '', to: '', notes: '', options: [], x: 0, y: 0 },
    { id: 'n5', kind: 'jump', who: '', text: '', if: '', do: '', next: '', to: 'grondo.n7', notes: '', options: [], x: 0, y: 0 },
    { id: 'n6', kind: 'jump', who: '', text: '', if: '', do: '', next: 'n2', to: '', notes: '', options: [], x: 0, y: 0 },
    { id: 'n9', kind: 'end', who: '', text: '', if: '', do: '', next: '', to: '', notes: '', options: [], x: 0, y: 0 },
  ],
};
const norm = (ns) => [...ns].sort((a, b) => a.id.localeCompare(b.id));

test('a conversation comes back from its screenplay as it was', () => {
  const s = toScript(conv);
  const r = fromScript(s, conv, ['elda', 'player']);
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.deepEqual(norm(r.nodes), norm(conv.nodes));
  assert.equal(r.start, 'n1');
  assert.match(s, /^\[n1\] ELDA: Late for a stroll\?\n {2}\| It is, isn’t it\./);
  assert.match(s, /\[n5\] JUMP -> grondo\.n7/);
});

test('lines written without ids are new nodes, joined in order', () => {
  const r = fromScript('ELDA: Hello.\nPLAYER: Hi!\nEND\n', { nodes: [] }, ['elda', 'player']);
  assert.equal(r.ok, true);
  assert.deepEqual(r.nodes.map((n) => [n.id, n.kind, n.who, n.next]), [['n1', 'line', 'elda', 'n2'], ['n2', 'line', 'player', 'n3'], ['n3', 'end', '', '']]);
  assert.equal(r.nodes[1].y, r.nodes[0].y + 130);
});

test('mistakes are refused with their line, nothing is guessed', () => {
  assert.deepEqual(fromScript('BOB: hi', { nodes: [] }, ['elda']), { ok: false, line: 1, msg: 'No character BOB (the cast: ELDA).' });
  assert.equal(fromScript('ELDA: hi\n  * an option', { nodes: [] }, ['elda']).msg, 'Options ( * … ) go under a CHOICE.');
  assert.equal(fromScript('ELDA: hi\n  -> n7', { nodes: [] }, ['elda']).msg, '[n1] goes on to n7, which isn’t a node here.');
  assert.equal(fromScript('[n1] ELDA: a\n[n1] ELDA: b', { nodes: [] }, ['elda']).msg, 'There are two nodes [n1].');
  assert.equal(fromScript('  | floating', { nodes: [] }, null).line, 1);
});

test('a branch is written with its ways and comes back the same', () => {
  const N = (o) => ({ who: '', text: '', if: '', do: '', next: '', to: '', notes: '', options: [], x: 0, y: 0, ...o });
  const c = { start: 'b', nodes: [
    N({ id: 'b', kind: 'branch', next: 'poor', options: [{ text: '', if: 'gold > 9', do: '', next: 'rich' }, { text: '', if: 'has(`old key`)', do: '', next: 'ok' }] }),
    N({ id: 'rich', kind: 'line', who: 'elda', text: 'Rich.', next: 'e' }), N({ id: 'ok', kind: 'line', who: 'elda', text: 'Fine.', next: 'e' }),
    N({ id: 'poor', kind: 'line', who: 'elda', text: 'Poor.', next: 'e' }), N({ id: 'e', kind: 'end' })] };
  const s = toScript(c);
  assert.match(s, /^\[b\] BRANCH\n {2}\? gold > 9 -> rich\n {2}\? has\(`old key`\) -> ok\n/);
  const r = fromScript(s, c, ['elda']);
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.deepEqual(norm(r.nodes), norm(c.nodes));
  assert.equal(fromScript('ELDA: hi\n  ? x -> n1', { nodes: [] }, ['elda']).msg, 'Ways ( ? condition -> node ) go under a BRANCH.');
  // a way whose condition is empty (always taken) is written and read back as it is
  const c2 = { start: 'b', nodes: [N({ id: 'b', kind: 'branch', next: 'e', options: [{ text: '', if: '', do: '', next: 'e' }] }), N({ id: 'e', kind: 'end' })] };
  assert.match(toScript(c2), /^\[b\] BRANCH\n {2}\? -> e\n/);
  assert.deepEqual(norm(fromScript(toScript(c2), c2, []).nodes), norm(c2.nodes));
});
