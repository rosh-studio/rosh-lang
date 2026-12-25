// rosh-check for three.js, checked: a well roshified game passes; one that adopts a property
// the adapter can't set fails; a broken adapter (changes things, then refuses) fails.
// Real three.js objects in Node, no renderer. Prints CHECK THREE PASS or what failed.
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import * as THREE from '../../../rosh-portal/static/vendor/three-0.165.0/three.module.js';
const require = createRequire(import.meta.url);
const RoshSave = require('./save.js');
const RoshPlayThree = require('./play-three.js');
const RoshCheckThree = require('./check-three.js');
const RoshColors = require('../../../rosh-portal/static/js/rosh-colors.js');
const spec = JSON.parse(readFileSync(new URL('../../src/rosh_lang/core/save.json', import.meta.url), 'utf8'));

// Shaped like the roshified three.js FPS example: a level, and 100 balls sharing one material.
function fpsGame() {
  const level = new THREE.Group();
  level.add(new THREE.Mesh(new THREE.BoxGeometry(10, 1, 10), new THREE.MeshStandardMaterial({ color: 0x336699 })));
  const balls = new THREE.Group();
  const mat = new THREE.MeshLambertMaterial({ color: 0xdede8d });
  for (let i = 0; i < 100; i++) balls.add(new THREE.Mesh(new THREE.IcosahedronGeometry(0.2, 1), mat));
  return { level, balls };
}
const FPS = { format: 'rosh.adopted/1', game: 'three-fps-example', version: 1, things: { level: ['color'], balls: ['color'] } };

const fails = [];
const expect = (ok, what, r) => { if (!ok) fails.push(what + (r ? '\n    ' + r.lines.join('\n    ') : '')); };

let objects = fpsGame();
let r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, FPS, objects, RoshColors);
expect(r.pass, 'the FPS-shaped game passes', r);
expect(r.lines.filter((l) => l.startsWith('ok   refused')).length >= 8, 'at least 8 bad saves tried', r);
expect(objects.balls.children[0].material.color.getHex() === 0xdede8d, 'the game is left as shipped');

// A wider adopted list: every property play-three sets, on more than one thing.
const WIDE = { format: 'rosh.adopted/1', game: 'g', version: 2,
  things: { hut: ['size', 'x', 'turn', 'visible', 'color'], crate: ['z', 'size', 'y'] } };
const box = () => new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ color: 0x888888 }));
r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, WIDE, { hut: box(), crate: box() }, RoshColors);
expect(r.pass, 'every property play-three sets passes', r);

// Adopting a game property the three.js adapter doesn't set: the save would accept it and do nothing.
const LIT = { format: 'rosh.adopted/1', game: 'g', version: 1, things: { beacon: ['size', 'lit'] },
  properties: { lit: { type: 'yesno' } } };
r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, LIT, { beacon: box() }, RoshColors);
expect(!r.pass && r.lines.some((l) => l.startsWith('FAIL beacon.lit')), 'an unset property fails', r);

// A thing adopted but not handed to roshify.
r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, FPS, { level: fpsGame().level }, RoshColors);
expect(!r.pass && r.lines.some((l) => l.startsWith('FAIL found balls')), 'a missing thing fails', r);

// A broken adapter: hides the first thing, then decides. Bad saves must catch it.
const leaky = { play: (S, sp, ad, text, objs, col) => {
  objs[Object.keys(ad.things)[0]].visible = false;
  return RoshPlayThree.play(S, sp, ad, text, objs, col);
} };
r = RoshCheckThree.check(RoshSave, leaky, spec, FPS, fpsGame(), RoshColors);
expect(!r.pass && r.lines.some((l) => l.startsWith('FAIL refused')), 'an adapter that changes things before refusing fails', r);

// A broken adapter that ignores colour: the good save must catch it.
const deaf = { play: (S, sp, ad, text, objs, col) => {
  const s = JSON.parse(text.startsWith('{') ? text : '{}');
  if (s.things) for (const t of Object.keys(s.things)) delete s.things[t].color;
  return RoshPlayThree.play(S, sp, ad, text.startsWith('{') ? JSON.stringify(s) : text, objs, col);
} };
r = RoshCheckThree.check(RoshSave, deaf, spec, FPS, fpsGame(), RoshColors);
expect(!r.pass && r.lines.some((l) => l.startsWith('FAIL level.color reads back')), 'an adapter that drops colour fails', r);

// From the 13 Dec review: each of these gave a false PASS or a crash.
const TURN = { format: 'rosh.adopted/1', game: 'g', version: 1, things: { hut: ['turn'] } };
const turned = () => { const b = box(); b.rotation.y = Math.PI / 2; return b; };
const ignoresTurn = { play: (S, sp, ad, text, objs, col) => {
  const before = objs.hut.rotation.y;
  const problems = RoshPlayThree.play(S, sp, ad, text, objs, col);
  objs.hut.rotation.y = before;
  return problems;
} };
r = RoshCheckThree.check(RoshSave, ignoresTurn, spec, TURN, { hut: turned() }, RoshColors);
expect(!r.pass, 'an adapter that ignores turn fails, even on a thing shipped at 90 degrees', r);
r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, TURN, { hut: turned() }, RoshColors);
expect(r.pass, 'turn on a thing shipped at 90 degrees passes', r);

for (const things of [{}, { a: [] }]) {
  let crashed = '';
  try { r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, { format: 'rosh.adopted/1', game: 'g', version: 1, things }, { a: box() }, RoshColors); }
  catch (e) { crashed = e.message; }
  expect(!crashed && !r.pass, `nothing adopted (${JSON.stringify(things)}) fails without crashing: ${crashed}`, crashed ? null : r);
}

r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, FPS, { level: fpsGame().level, balls: new THREE.Group() }, RoshColors);
expect(!r.pass && r.lines.some((l) => l.startsWith('FAIL balls has a mesh colour')), 'colour on a group with nothing to paint fails', r);

const tilts = { play: (S, sp, ad, text, objs, col) => {
  const problems = RoshPlayThree.play(S, sp, ad, text, objs, col);
  if (!problems.length && text.includes('"color"')) objs.level.rotation.x = 0.3;
  return problems;
} };
r = RoshCheckThree.check(RoshSave, tilts, spec, FPS, fpsGame(), RoshColors);
expect(!r.pass && r.lines.some((l) => l.startsWith('FAIL nothing else changed')), 'an adapter that also tilts the thing fails', r);

const hidesToo = { play: (S, sp, ad, text, objs, col) => {
  const problems = RoshPlayThree.play(S, sp, ad, text, objs, col);
  if (!problems.length && text.includes('"color"')) objs.level.visible = false;
  return problems;
} };
r = RoshCheckThree.check(RoshSave, hidesToo, spec, FPS, fpsGame(), RoshColors);
expect(!r.pass && r.lines.some((l) => l.startsWith('FAIL nothing else changed')), "an adapter that changes the same thing's other property fails", r);

console.log(fails.length ? 'CHECK THREE FAIL\n  ' + fails.join('\n  ') : 'CHECK THREE PASS');
process.exit(fails.length ? 1 : 0);
