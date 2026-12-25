/*
 * rosh-check for three.js: does a roshified three.js game meet level 1 of the standard
 * (P-067)? The same checks as rosh-godot/addons/rosh/rosh_check.gd, on the game's own objects.
 * Runs in the game's page (call it where the game calls roshify) or in Node with real
 * three.js objects. Draft (P-067, 13 Dec 2026).
 *
 *   const r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, adopted, objects, RoshColors)
 *   // r.pass: true/false; r.lines: "ok   ..." / "FAIL ... [why]"; the game is left as shipped.
 *
 * Level 1: the adopted list is accepted; every adopted thing is there and every adopted
 * property is one this adapter sets; bad saves are refused and change nothing; a good save
 * changes the objects as it says; a save with no changes gives the game back as shipped.
 */
(function (root) {
  'use strict';
  // What play-three.js sets. A game's own properties need a game-specific adapter.
  const SETS = ['x', 'y', 'z', 'turn', 'size', 'color', 'visible'];
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

  // Everything play-three.js can change on an object, as plain data.
  function looks(obj) {
    const out = { p: obj.position.toArray(), s: obj.scale.toArray(), t: obj.rotation.y, v: obj.visible, c: [] };
    obj.traverse((m) => {
      if (!m.isMesh) return;
      for (const mat of Array.isArray(m.material) ? m.material : [m.material]) out.c.push(mat && mat.color ? mat.color.getHex() : null);
    });
    return out;
  }
  // What play-three.js never sets: a change here is the adapter overreaching.
  const rotationXZ = (o) => `${o.rotation.x},${o.rotation.z}`;
  function snapshot(adopted, objects) {
    const out = {};
    for (const t of Object.keys(adopted.things)) if (has(objects, t)) out[t] = looks(objects[t]);
    return JSON.stringify(out);
  }

  function check(RoshSave, RoshPlayThree, spec, adopted, objects, colours) {
    const lines = [];
    let fails = 0;
    const ok = (good, what, why) => {
      lines.push((good ? 'ok   ' : 'FAIL ') + what + (good ? '' : `  [${why}]`));
      if (!good) fails++;
    };
    const save = (things, extra) => JSON.stringify(Object.assign(
      { format: 'rosh.save/1', game: adopted.game, game_version: adopted.version, things }, extra || {}));
    const play = (text) => RoshPlayThree.play(RoshSave, spec, adopted, text, objects, colours);
    const done = () => {
      lines.push(`ROSH CHECK LEVEL 1 ${fails ? 'FAIL' : 'PASS'} (${fails} failed)`);
      return { pass: fails === 0, lines };
    };

    // 1. The adopted list.
    const empty = RoshSave.load(spec, adopted, JSON.parse(save({})));
    ok(!empty.refused, 'adopted list accepted', JSON.stringify(empty.refused));
    if (empty.refused) return done();

    // 2. Every adopted thing is in the game; every adopted property is one this adapter sets.
    ok(Object.keys(adopted.things).some((t) => adopted.things[t].length), 'something is adopted', 'no thing has any property');
    for (const t of Object.keys(adopted.things)) {
      const found = has(objects, t) && objects[t] && objects[t].isObject3D;
      ok(found, `found ${t}`, 'not in the objects given to roshify');
      for (const p of adopted.things[t]) {
        ok(SETS.includes(p), `${t}.${p} is set by the three.js adapter`, 'a save would accept it and nothing would change');
        // 3. Colour needs something to paint.
        if (p === 'color' && found) ok(looks(objects[t]).c.some((c) => c !== null), `${t} has a mesh colour to paint`, 'no mesh with a coloured material under it');
      }
    }
    if (fails) return done();

    // 3. Bad saves: refused, nothing changed. Each carries one good change that must not get through.
    const shipped = snapshot(adopted, objects);
    const shippedXZ = {};
    for (const t of Object.keys(adopted.things)) if (has(objects, t)) shippedXZ[t] = rotationXZ(objects[t]);
    const good = goodChange(adopted, objects, colours);
    const [gt, gp, gv] = good;
    const withBad = (prop, value) => {
      const things = { [gt]: { [gp]: gv } };
      const other = Object.keys(adopted.things).find((t) => t !== gt && adopted.things[t].includes(prop)) || gt;
      things[other] = Object.assign({}, things[other], { [prop]: value });
      return save(things);
    };
    const rules = Object.assign({}, spec.core, adopted.properties || {});
    const bad = [
      ["another game's save", save({ [gt]: { [gp]: gv } }, { game: adopted.game + '-other' })],
      ['a save from a newer version', save({ [gt]: { [gp]: gv } }, { game_version: adopted.version + 1 })],
      ["a thing that isn't adopted", save({ [gt]: { [gp]: gv }, not_adopted_thing: { x: 1 } })],
      ["a property that isn't adopted", save({ [gt]: { [gp]: gv, not_an_adopted_property: 1 } })],
      ['not a save at all', '{"format": "something else"}'],
      ['not JSON at all', 'make the balls orange'],
    ];
    for (const t of Object.keys(adopted.things)) {
      for (const p of adopted.things[t]) {
        const r = rules[p];
        if (bad.some(([w]) => w.endsWith(`(${p})`))) continue;
        if (r.type === 'number') {
          bad.push([`a value over the maximum (${p})`, withBad(p, r.max + 1)]);
          bad.push([`a value under the minimum (${p})`, withBad(p, r.min - 1)]);
          bad.push([`text where a number goes (${p})`, withBad(p, 'ten')]);
        } else if (r.type === 'text') {
          bad.push([`text that is too long (${p})`, withBad(p, 'a'.repeat(r.max_length + 1))]);
          if (p === 'color') bad.push([`a colour that isn't one (${p})`, withBad(p, '#zzzzzz')]);
        } else if (r.type === 'yesno') {
          bad.push([`neither yes nor no (${p})`, withBad(p, 'maybe')]);
        }
      }
    }
    for (const [what, text] of bad) {
      const problems = play(text);
      const same = snapshot(adopted, objects) === shipped;
      ok(problems.length > 0 && same, `refused: ${what}`, `problems ${JSON.stringify(problems)}, unchanged ${same}`);
    }

    // 4. A good save changes what it says, and only that.
    const problems = play(save({ [gt]: { [gp]: gv } }));
    ok(problems.length === 0, `save applied (${gt}.${gp} = ${gv})`, JSON.stringify(problems));
    if (problems.length === 0) {
      const now = JSON.parse(snapshot(adopted, objects));
      const before = JSON.parse(shipped);
      const read = readBack(now[gt], before[gt], gp, gv, colours);
      ok(read === '', `${gt}.${gp} reads back ${gv}`, read);
      const field = { x: 'p', y: 'p', z: 'p', size: 's', turn: 't', visible: 'v', color: 'c' }[gp];
      const expected = Object.assign({}, before, { [gt]: Object.assign({}, before[gt], { [field]: now[gt][field] }) });
      const others = Object.keys(now).filter((t) => JSON.stringify(now[t]) !== JSON.stringify(expected[t]));
      const extra = Object.keys(adopted.things).filter((t) => has(objects, t) && rotationXZ(objects[t]) !== shippedXZ[t]);
      ok(others.length === 0 && extra.length === 0, 'nothing else changed', 'changed: ' + others.concat(extra).join(', '));
    }

    // 5. A save with no changes gives the game back as shipped.
    ok(play(save({})).length === 0 && snapshot(adopted, objects) === shipped, 'an empty save gives the game back as shipped', 'it did not');
    return done();
  }

  // One change to make: the first adopted property, to a value it doesn't have now.
  function goodChange(adopted, objects, colours) {
    const t = Object.keys(adopted.things).find((n) => adopted.things[n].length);
    const p = adopted.things[t][0];
    const o = objects[t];
    if (p === 'color') {
      const now = looks(o).c[0];
      return [t, p, now === colours.parse('red') ? 'blue' : 'red'];
    }
    if (p === 'visible') return [t, p, o.visible ? 'no' : 'yes'];
    if (p === 'size') return [t, p, 1.5];
    if (p === 'turn') {
      const deg = Math.round(o.rotation.y * 180 / Math.PI);
      return [t, p, deg + 90 <= 36000 ? deg + 90 : deg - 90];
    }
    const at = Math.round(o.position[p]);
    return [t, p, at + 1 <= 100000 ? at + 1 : at - 1];
  }

  function readBack(now, before, p, v, colours) {
    if (p === 'color') return now.c.every((c) => c === colours.parse(v)) ? '' : `colours ${now.c.map((c) => c === null ? 'none' : c.toString(16))}`;
    if (p === 'visible') return now.v === (v === 'yes') ? '' : `visible ${now.v}`;
    if (p === 'size') return now.s.every((s, i) => Math.abs(s - before.s[i] * v) < 1e-9) ? '' : `scale ${now.s}`;
    if (p === 'turn') return Math.abs(now.t - v * Math.PI / 180) < 1e-9 ? '' : `turn ${now.t}`;
    const i = 'xyz'.indexOf(p);
    return Math.abs(now.p[i] - v) < 1e-9 ? '' : `${p} ${now.p[i]}`;
  }

  const api = { check, SETS };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.RoshCheckThree = api;
})(typeof window !== 'undefined' ? window : this);
