// The Godot play test (rosh-godot/tests/save_play.gd), in three.js under Node: real
// three.js objects, no renderer. Prints SAVE PLAY THREE PASS or what failed; exit 1 on fail.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import * as THREE from '../../../rosh-portal/static/vendor/three-0.165.0/three.module.js';
const require = createRequire(import.meta.url);
const RoshSave = require('./save.js');
const RoshPlayThree = require('./play-three.js');
const RoshColors = require('../../../rosh-portal/static/js/rosh-colors.js');
const spec = JSON.parse(readFileSync(new URL('../../src/rosh_lang/core/save.json', import.meta.url), 'utf8'));

const ADOPTED = {
  format: 'rosh.adopted/1', game: 'rosh-isle', version: 3,
  things: { hut: ['size', 'color', 'visible', 'x'], beacon: ['size', 'lit'], crate: ['visible'] },
  properties: { lit: { type: 'yesno' } },
};
const box = (x, y, z, sx, sy, sz) => {
  const m = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ color: 0x888888 }));
  m.position.set(x, y, z); m.scale.set(sx, sy, sz); return m;
};
const hut = box(2, 0, 3, 1, 2, 1), beacon = box(-4, 0, 1, 1, 1, 1), crate = box(0, 0, -5, 1, 1, 1);
const objects = { hut, beacon, crate };
const fails = [];
const expect = (ok, what) => { if (!ok) fails.push(what); };
const near = (v, x, y, z) => Math.abs(v.x - x) + Math.abs(v.y - y) + Math.abs(v.z - z) < 1e-6;

const tampered = JSON.stringify({ format: 'rosh.save/1', game: 'rosh-isle', game_version: 3,
  things: { hut: { size: 2 }, player: { size: 50 }, beacon: { size: 5000 } } });
let problems = RoshPlayThree.play(RoshSave, spec, ADOPTED, tampered, objects, RoshColors);
expect(JSON.stringify(problems) === JSON.stringify(['not_adopted player', 'out_of_bounds beacon.size']), 'tampered save refused with both problems: ' + JSON.stringify(problems));
expect(near(hut.scale, 1, 2, 1), 'tampered save left the hut alone');
expect(!hut.userData.roshBase, 'tampered save touched no object');

const good = JSON.stringify({ format: 'rosh.save/1', game: 'rosh-isle', game_version: 3,
  things: { hut: { size: 2, color: 'red' }, crate: { visible: 'no' }, beacon: { lit: 'yes' } },
  record: [{ by: 'roger', said: 'make the hut twice as big', did: 'set hut.size to 2' }] });
problems = RoshPlayThree.play(RoshSave, spec, ADOPTED, good, objects, RoshColors);
expect(problems.length === 0, 'good save applied: ' + JSON.stringify(problems));
expect(near(hut.scale, 2, 4, 2), 'hut is twice its own size, shape kept');
expect(near(hut.position, 2, 0, 3), 'hut stayed where the game put it');
expect(hut.material.color.getHex() === 0xff0000, 'hut is painted red: ' + hut.material.color.getHexString());
expect(crate.visible === false, 'crate is hidden');
expect(beacon.visible && near(beacon.scale, 1, 1, 1), 'beacon untouched in size');
expect(beacon.userData.rosh.lit === 'yes', "beacon's record says lit yes");

// Loading the same save again gives the same world (no compounding).
RoshPlayThree.play(RoshSave, spec, ADOPTED, good, objects, RoshColors);
expect(near(hut.scale, 2, 4, 2), 'a second load does not double again');

// Codex 12 Dec, 7: a thing the game hid stays hidden when no save says otherwise.
const shy = box(9, 0, 9, 1, 1, 1); shy.visible = false;
const A2 = { format: 'rosh.adopted/1', game: 'g', version: 1, things: { shy: ['size'] } };
RoshPlayThree.play(RoshSave, spec, A2, JSON.stringify({ format: 'rosh.save/1', game: 'g', game_version: 1, things: {} }), { shy }, RoshColors);
expect(shy.visible === false, 'a hidden thing the save says nothing about stays hidden');

// Codex 12 Dec, 8: a mesh with a material array is painted, and the game's own materials are untouched.
const multi = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), [new THREE.MeshStandardMaterial({ color: 0x00ff00 }), new THREE.MeshStandardMaterial({ color: 0x0000ff })]);
const ownMats = multi.material;
const A3 = { format: 'rosh.adopted/1', game: 'g', version: 1, things: { multi: ['x', 'color'] } };
problems = RoshPlayThree.play(RoshSave, spec, A3, JSON.stringify({ format: 'rosh.save/1', game: 'g', game_version: 1, things: { multi: { x: 5, color: 'red' } } }), { multi }, RoshColors);
expect(problems.length === 0 && multi.position.x === 5, 'material array: applied: ' + JSON.stringify(problems));
expect(Array.isArray(multi.material) && multi.material.every((m) => m.color.getHex() === 0xff0000), 'material array: every face red');
expect(ownMats[0].color.getHex() === 0x00ff00, "the game's own material is not changed");

// A save that can't be applied changes nothing: a material that can't be copied.
const brittle = box(0, 0, 0, 1, 1, 1);
brittle.material.clone = () => { throw new Error('no copy'); };
const A4 = { format: 'rosh.adopted/1', game: 'g', version: 1, things: { brittle: ['x', 'color'] } };
problems = RoshPlayThree.play(RoshSave, spec, A4, JSON.stringify({ format: 'rosh.save/1', game: 'g', game_version: 1, things: { brittle: { x: 5, color: 'red' } } }), { brittle }, RoshColors);
expect(problems.length === 1 && brittle.position.x === 0, 'cannot apply: refused before moving anything: ' + JSON.stringify(problems));

// Codex 12 Dec, 2: an adopted name like __proto__ is applied like any other.
const odd = box(0, 0, 0, 1, 1, 1);
const oddObjects = {}; Object.defineProperty(oddObjects, '__proto__', { value: odd, enumerable: true });
const A5 = JSON.parse('{"format":"rosh.adopted/1","game":"g","version":1,"things":{"__proto__":["x"]}}');
problems = RoshPlayThree.play(RoshSave, spec, A5, '{"format":"rosh.save/1","game":"g","game_version":1,"things":{"__proto__":{"x":5}}}', oddObjects, RoshColors);
expect(problems.length === 0 && odd.position.x === 5 && ({}).x === undefined, '__proto__ thing moved, nothing polluted: ' + JSON.stringify(problems) + ' ' + odd.position.x);

console.log(fails.length ? 'SAVE PLAY THREE FAIL\n  ' + fails.join('\n  ') : 'SAVE PLAY THREE PASS');
process.exit(fails.length ? 1 : 0);
