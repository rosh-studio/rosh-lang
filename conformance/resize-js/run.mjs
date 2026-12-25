// Every case in resize.cases.json, through resize.js. Exit 1 on any miss.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
const require = createRequire(import.meta.url);
const R = require('./resize.js');
const core = new URL('../../src/rosh_lang/core/', import.meta.url);
const spec = JSON.parse(readFileSync(new URL('resize.json', core), 'utf8'));
const cases = JSON.parse(readFileSync(new URL('resize.cases.json', core), 'utf8'));
let bad = 0;
for (const c of cases.reads) {
  const got = R.read(spec, c.said);
  if (JSON.stringify(got) !== JSON.stringify(c.expect)) { bad++; console.log('read', JSON.stringify(c.said), JSON.stringify(got), 'want', JSON.stringify(c.expect)); }
}
for (const c of cases.factors) {
  const got = R.factor(spec, c.phrase);
  if (got !== c.expect) { bad++; console.log('factor', JSON.stringify(c.phrase), got, 'want', c.expect); }
}
console.log(`${cases.reads.length + cases.factors.length - bad} of ${cases.reads.length + cases.factors.length} cases`);
process.exit(bad ? 1 : 0);
