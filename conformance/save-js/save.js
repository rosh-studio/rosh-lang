/*
 * Port of rosh_lang/core/save.py over the same save.json, checked by
 * save.cases.json (run.mjs). Loads a Rosh save for a play build: no console,
 * no server, no English. All or nothing. Draft (P-067, 12 Dec 2026).
 *
 *   RoshSave.load(spec, adopted, save) -> {set: [[thing, prop, value]...]} | {refused: [...]}
 */
(function (root) {
  'use strict';
  const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
  const isNumber = (v) => typeof v === 'number' && Number.isFinite(v);
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const isVersion = (spec, v) => isNumber(v) && Number.isInteger(v) && v >= 0 && v <= spec.version_max;
  const RULE_KEYS = { number: ['max', 'min', 'type'], text: ['max_length', 'type'], yesno: ['type'] };

  function ruleOk(rule) {
    if (!isObj(rule) || typeof rule.type !== 'string' || !has(RULE_KEYS, rule.type)) return false;
    if (Object.keys(rule).sort().join() !== RULE_KEYS[rule.type].join()) return false;
    if (rule.type === 'number') return isNumber(rule.min) && isNumber(rule.max) && rule.min <= rule.max;
    if (rule.type === 'text') return isNumber(rule.max_length) && Number.isInteger(rule.max_length)
      && rule.max_length >= 0 && rule.max_length <= 10000;
    return true;
  }

  function adoptedOk(spec, a) {
    if (!isObj(a) || a.format !== spec.adopted_format) return false;
    if (typeof a.game !== 'string' || !isVersion(spec, a.version)) return false;
    const own = has(a, 'properties') ? a.properties : {};
    if (!isObj(a.things) || !isObj(own)) return false;
    for (const name of Object.keys(own)) {
      if (has(spec.core, name) || !ruleOk(own[name])) return false;
    }
    for (const props of Object.values(a.things)) {
      if (!Array.isArray(props)) return false;
      for (const p of props) {
        if (typeof p !== 'string' || (!has(spec.core, p) && !has(own, p))) return false;
      }
    }
    return true;
  }

  function check(rule, value) {
    if (rule.type === 'number') {
      if (!isNumber(value)) return 'wrong_type';
      return value >= rule.min && value <= rule.max ? null : 'out_of_bounds';
    }
    if (rule.type === 'yesno') return value === 'yes' || value === 'no' ? null : 'wrong_type';
    if (typeof value !== 'string') return 'wrong_type';
    // Length in code points, as Python's len().
    if ([...value].length > rule.max_length) return 'out_of_bounds';
    if (rule.pattern && !rule.pattern.some((p) => new RegExp('^(?:' + p + ')$').test(value))) return 'out_of_bounds';
    return null;
  }

  const byCode = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

  function load(spec, adopted, save) {
    if (!adoptedOk(spec, adopted)) return { refused: ['bad_adopted'] };
    if (!isObj(save) || save.format !== spec.format || typeof save.game !== 'string'
        || !isVersion(spec, save.game_version) || !isObj(save.things)
        || (has(save, 'record') && !Array.isArray(save.record))) return { refused: ['not_a_save'] };
    if (save.game !== adopted.game) return { refused: ['wrong_game'] };
    if (save.game_version > adopted.version) return { refused: ['newer_game'] };
    const rules = new Map(Object.entries(spec.core).concat(Object.entries(adopted.properties || {})));
    const problems = new Set();
    const sets = [];
    for (const thing of Object.keys(save.things)) {
      const values = save.things[thing];
      if (!has(adopted.things, thing)) { problems.add('not_adopted ' + thing); continue; }
      if (!isObj(values)) { problems.add('not_a_save ' + thing); continue; }
      for (const prop of Object.keys(values)) {
        if (!adopted.things[thing].includes(prop)) { problems.add(`not_allowed ${thing}.${prop}`); continue; }
        const wrong = check(rules.get(prop), values[prop]);
        if (wrong) problems.add(`${wrong} ${thing}.${prop}`);
        else sets.push([thing, prop, values[prop]]);
      }
    }
    if (problems.size) return { refused: [...problems].sort(byCode) };
    return { set: sets.sort((a, b) => byCode(a[0], b[0]) || byCode(a[1], b[1])) };
  }

  const isNum = (v) => isNumber(v);
  const same = (a, b) => (isNum(a) && isNum(b) ? a === b : typeof a === typeof b && a === b);

  // A save from a room: {save, left_out}. See save.py make().
  function make(spec, adopted, shipped, current, record) {
    const rules = new Map(Object.entries(spec.core).concat(Object.entries(adopted.properties || {})));
    const left = new Set();
    const things = new Map();   // a Map: no thing's name can reach Object.prototype
    for (const thing of Object.keys(current)) {
      if (!has(adopted.things, thing)) { left.add('not_adopted ' + thing); continue; }
      const before = has(shipped, thing) ? shipped[thing] : {};
      const now = current[thing];
      for (const prop of Object.keys(now)) {
        const value = now[prop];
        if (has(before, prop) && same(before[prop], value)) continue;
        if (!adopted.things[thing].includes(prop)) { left.add(`not_allowed ${thing}.${prop}`); continue; }
        const wrong = check(rules.get(prop), value);
        if (wrong) { left.add(`${wrong} ${thing}.${prop}`); continue; }
        if (!things.has(thing)) things.set(thing, new Map());
        things.get(thing).set(prop, value);
      }
      for (const prop of Object.keys(before)) if (!has(now, prop)) left.add(`removed ${thing}.${prop}`);
    }
    for (const thing of Object.keys(shipped)) if (!has(current, thing)) left.add('removed ' + thing);
    const out = Object.fromEntries([...things].map(([t, m]) => [t, Object.fromEntries(m)]));
    const save = { format: spec.format, game: adopted.game, game_version: adopted.version, things: out };
    if (Array.isArray(record)) save.record = record;
    else if (record !== undefined && record !== null) left.add('not_a_save record');
    return { save, left_out: [...left].sort(byCode) };
  }

  const api = { load, make };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.RoshSave = api;
})(typeof window !== 'undefined' ? window : this);
