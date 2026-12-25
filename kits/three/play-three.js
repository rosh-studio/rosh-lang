/*
 * A play build in three.js: apply a Rosh save to a scene's own objects, with no
 * console, no server and no English. The engine half of save.js (which decides
 * what may be set); this only finds each adopted object and sets it, as
 * rosh-godot/addons/rosh/rosh_save.gd play() does in Godot. Draft (P-067, 12 Dec 2026).
 *
 *   const problems = RoshPlayThree.play(RoshSave, spec, adopted, saveText, objects, RoshColors)
 *   // objects: {name: THREE.Object3D}. [] when applied; else nothing changed, and why.
 *
 * Rosh to three.js: x y z as they are (three.js is Rosh's reference frame), turn in degrees
 * about y, size times the object's own scale as the game shipped it, colour painted on every
 * mesh (no colour gives its own looks back), visible "no" hides it.
 */
(function (root) {
  'use strict';

  function remember(obj) {
    if (!obj.userData.roshBase) {
      const looks = [];
      obj.traverse((m) => { if (m.isMesh) looks.push([m, m.material]); });
      obj.userData.roshBase = {
        scale: obj.scale.clone(), position: obj.position.clone(), turn: obj.rotation.y,
        visible: obj.visible, looks,
      };
    }
    return obj.userData.roshBase;
  }

  // A material, or an array of them, repainted; the game's own is never changed.
  function painted(own, hex) {
    if (Array.isArray(own)) return own.map((m) => painted(m, hex));
    const mat = own.clone();
    if (mat.color) mat.color.setHex(hex);
    return mat;
  }

  // Everything an object becomes, worked out before anything is touched.
  function plan(obj, record, colours) {
    const base = obj.userData.roshBase || {
      scale: obj.scale.clone(), position: obj.position.clone(), turn: obj.rotation.y, visible: obj.visible,
    };
    const position = base.position.clone();
    for (const axis of ['x', 'y', 'z']) if (has(record, axis)) position[axis] = record[axis];
    let hex = null;
    if (has(record, 'color')) {
      hex = colours.parse(record.color);
      if (typeof hex !== 'number' || !Number.isFinite(hex)) hex = null;   // a name this page doesn't know: own look
    }
    return {
      position,
      turn: has(record, 'turn') ? record.turn * Math.PI / 180 : base.turn,
      scale: base.scale.clone().multiplyScalar(has(record, 'size') ? record.size : 1),
      visible: has(record, 'visible') ? record.visible === 'yes' : base.visible,
      hex,
    };
  }

  function apply(obj, record, p) {
    const base = remember(obj);
    obj.position.copy(p.position);
    obj.rotation.y = p.turn;
    obj.scale.copy(p.scale);
    obj.visible = p.visible;
    for (const [mesh, own] of base.looks) {
      if (mesh.userData.roshKeepLook) continue;
      mesh.material = p.hex === null ? own : painted(own, p.hex);
    }
    obj.userData.rosh = Object.assign({}, record);
  }

  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

  function play(RoshSave, spec, adopted, saveText, objects, colours) {
    let save;
    try { save = JSON.parse(saveText); } catch (e) { return ['not_a_save']; }
    const result = RoshSave.load(spec, adopted, save);
    if (result.refused) return result.refused;
    const records = new Map();   // a Map: no thing's name can reach Object.prototype
    for (const name of Object.keys(adopted.things)) if (has(objects, name)) records.set(name, {});
    for (const [thing, prop, value] of result.set) {
      if (records.has(thing)) Object.defineProperty(records.get(thing), prop, { value, enumerable: true, writable: true });
    }
    let plans;
    try {
      plans = [...records].map(([name, record]) => [objects[name], record, plan(objects[name], record, colours)]);
      for (const [obj, , p] of plans) {
        if (p.hex === null) continue;
        const looks = obj.userData.roshBase ? obj.userData.roshBase.looks.map(([, own]) => own) : [];
        if (!obj.userData.roshBase) obj.traverse((m) => { if (m.isMesh) looks.push(m.material); });
        for (const own of looks) painted(own, p.hex);   // a material that can't be copied fails here
      }
    } catch (e) {
      return ['cannot_apply ' + (e && e.message ? e.message : 'error')];
    }
    for (const [obj, record, p] of plans) apply(obj, record, p);
    return [];
  }

  const api = { play };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.RoshPlayThree = api;
})(typeof window !== 'undefined' ? window : this);
