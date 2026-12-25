// Every case in save.cases.json, through save.js. Prints {id: result} as JSON with --json,
// else a count; exit 1 on any miss.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { isDeepStrictEqual } from 'node:util';
const require = createRequire(import.meta.url);
const R = require('./save.js');
const core = new URL('../../src/rosh_lang/core/', import.meta.url);
const spec = JSON.parse(readFileSync(new URL('save.json', core), 'utf8'));
const cases = JSON.parse(readFileSync(new URL('save.cases.json', core), 'utf8'));
const out = {};
let bad = 0;
for (const c of cases.cases) {
  const got = R.load(spec, cases.adopted[c.adopted], c.save);
  out[c.id] = got;
  // Numbers compare as JSON numbers: -0 and 0 are the same.
  if (!isDeepStrictEqual(JSON.parse(JSON.stringify(got)), c.expect)) { bad++; if (!process.argv.includes('--json')) console.log(c.id, JSON.stringify(got), 'want', JSON.stringify(c.expect)); }
}
for (const m of cases.makes || []) {
  const made = R.make(spec, cases.adopted[m.adopted], m.shipped, m.current, m.record);
  const got = { things: made.save.things, left_out: made.left_out };
  out['make:' + m.id] = got;
  const loads = R.load(spec, cases.adopted[m.adopted], made.save);
  if (!isDeepStrictEqual(JSON.parse(JSON.stringify(got)), m.expect) || loads.refused) { bad++; if (!process.argv.includes('--json')) console.log('make', m.id, JSON.stringify(got), 'want', JSON.stringify(m.expect)); }
}
if (process.argv.includes('--json')) console.log(JSON.stringify(out));
else console.log(`${cases.cases.length + (cases.makes || []).length - bad} of ${cases.cases.length + (cases.makes || []).length} cases`);
process.exit(bad ? 1 : 0);
