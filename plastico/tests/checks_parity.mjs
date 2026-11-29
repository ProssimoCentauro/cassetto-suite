// Reads worlds as JSON on stdin ([{world, game, charts}]) and prints the page's checks for each, for test_checks.py.
import { derive, checks } from '../web/js/model.js';
let raw = '';
process.stdin.on('data', (d) => { raw += d; });
process.stdin.on('end', () => {
  const out = JSON.parse(raw).map((c) => checks(derive(c.world, c.game, c.charts)).map((i) => ({ level: i.level, head: i.head, text: i.text, scenes: i.scenes, links: i.links })));
  process.stdout.write(JSON.stringify(out));
});
