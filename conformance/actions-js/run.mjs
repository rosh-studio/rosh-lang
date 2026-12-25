// P-066: the JavaScript actions_for against the shared cases. node conformance/actions-js/run.mjs
import { readFileSync } from 'node:fs';
import { actionsFor, layerFromFacts } from './actions.js';
import { isDeepStrictEqual } from 'node:util';
const L = (f) => JSON.parse(readFileSync(new URL('../../src/rosh_lang/core/' + f, import.meta.url)));
const spec = L('./actions.json'), cases = L('./actions.cases.json');
let pass = 0, total = 0; const fails = [];
const ok = (n, f) => { total++; try { f() ? pass++ : fails.push(n); } catch (e) { fails.push(n + ' [threw ' + e.message + ']'); } };
for (const c of cases.cases) ok(c.name, () => {
  let got;
  try { got = actionsFor(spec, c.snapshot); } catch (e) { return c.expect_error && e.code === c.expect_error; }
  if (c.expect_error) return false;
  if (!isDeepStrictEqual(got, c.expect)) { if (process.env.V) console.log(c.name, JSON.stringify(got), JSON.stringify(c.expect)); return false; }
  return true;
});
for (const c of cases.layer_cases) ok('layer: ' + c.name, () => isDeepStrictEqual(layerFromFacts(spec, c.facts), c.expect));
console.log(`pass ${pass}/${total}`); fails.forEach((f) => console.log('FAIL', f));
process.exitCode = fails.length ? 1 : 0;
