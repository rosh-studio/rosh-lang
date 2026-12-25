// P-066 differential run: menus for the snapshots in a JSON file (argv[2]), one result per
// snapshot ({menu} or {error: code}), printed as JSON for the Python test to compare.
import { readFileSync } from 'node:fs';
import { actionsFor } from './actions.js';
const spec = JSON.parse(readFileSync(new URL('../../src/rosh_lang/core/actions.json', import.meta.url)));
const snapshots = JSON.parse(readFileSync(process.argv[2]));
console.log(JSON.stringify(snapshots.map((s) => {
  try { return { menu: actionsFor(spec, s) }; } catch (e) { return { error: e.code || String(e) }; }
})));
