// Reads a JSON list of operations from the file named in argv[2], runs each through save.js
// and prints the results as JSON. The Python test (tests/test_save_js_agrees.py) builds the
// operations and compares. {"$num": "..."} stands for a number JSON cannot hold.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
const require = createRequire(import.meta.url);
const R = require('./save.js');
const core = new URL('../../src/rosh_lang/core/', import.meta.url);
const spec = JSON.parse(readFileSync(new URL('save.json', core), 'utf8'));
const revive = (_k, v) => (v && typeof v === 'object' && '$num' in v ? Number(v.$num) : v);
const ops = JSON.parse(readFileSync(process.argv[2], 'utf8'), revive);
const out = ops.map((op) => {
  try {
    if (op.kind === 'make') return R.make(spec, op.adopted, op.shipped, op.current, op.record);
    return R.load(spec, op.adopted, op.save);
  } catch (e) {
    return { crashed: String(e && e.message || e) };
  }
});
console.log(JSON.stringify(out));
