// read() for each sentence in a JSON file, printed as JSON: for the Python-agrees test.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
const require = createRequire(import.meta.url);
const R = require('./resize.js');
const spec = JSON.parse(readFileSync(new URL('../../src/rosh_lang/core/resize.json', import.meta.url), 'utf8'));
const said = JSON.parse(readFileSync(process.argv[2], 'utf8'));
process.stdout.write(JSON.stringify(said.map((s) => R.read(spec, s))));
