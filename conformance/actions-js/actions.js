// rosh.actions/1 in JavaScript (P-066). Written on 5 Dec 2026 by a fresh agent from the three
// JSON files alone (actions.json, actions.schema.json, actions.cases.json), as a test of whether
// the spec is enough: 254/271 on its first run, 271/271 after the cases. Not yet used by the page.
// Checked by rosh-lang/tests/test_actions.py against the cases and against Python, at random.
const err = (code, msg) => { const e = new Error(msg || code); e.code = code; return e; };
const isObj = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);
const FALSE_TEXT = new Set(['', 'false', 'no', 'off', 'none', '0']);

function truthy(v) {
  if (v === undefined || v === null || v === false) return false;
  if (typeof v === 'string') return !FALSE_TEXT.has(v.trim().toLowerCase());
  if (typeof v === 'number') return v !== 0;
  if (Array.isArray(v)) return v.length > 0;
  return true;
}

function normLabel(spec, s) {
  const re = new RegExp(spec.whitespace, 'gu');
  const t = s.replace(re, ' ');
  return Array.from(t).slice(0, spec.label_max).join('').trim();
}

export function layerFromFacts(spec, facts) {
  const out = { actions: {}, custom: {} };
  if (!isObj(facts)) return out;
  const stdPlay = (n) => spec.actions[n] && (spec.actions[n].group || 'play') === 'play';
  const cre = new RegExp(spec.custom_name_pattern);
  const pa = spec.layer_facts.actions.replace('{action}', '');
  const pc = spec.layer_facts.custom.replace('{action}', '');
  for (const [k, v] of Object.entries(facts)) {
    if (typeof v !== 'string') continue;
    let target, name;
    if (k.startsWith(pa) && (name = k.slice(pa.length)) && stdPlay(name)) target = 'actions';
    else if (k.startsWith(pc) && (name = k.slice(pc.length)) && cre.test(name) &&
             !spec.reserved.includes(name) && !spec.actions[name]) target = 'custom';
    else continue;
    const label = normLabel(spec, v);
    out[target][name] = label === '' ? null : { label };
  }
  return out;
}

function validateLayers(spec, layers) {
  if (layers === undefined) return [];
  if (!Array.isArray(layers)) throw err('bad_layer');
  const cre = new RegExp(spec.custom_name_pattern);
  const res = [];
  for (const L of layers) {
    if (!isObj(L)) throw err('bad_layer');
    for (const k of Object.keys(L)) if (!['name', 'actions', 'custom'].includes(k)) throw err('bad_layer');
    if ('name' in L && typeof L.name !== 'string') throw err('bad_layer');
    const out = { actions: {}, custom: {} };
    for (const part of ['actions', 'custom']) {
      if (!(part in L)) continue;
      if (!isObj(L[part])) throw err('bad_layer');
      for (const [n, v] of Object.entries(L[part])) {
        if (part === 'actions') {
          const a = spec.actions[n];
          if (!a || (a.group || 'play') !== 'play') throw err('bad_layer');
        } else if (!(cre.test(n) && !spec.reserved.includes(n) && !spec.actions[n])) throw err('bad_layer');
        if (v === null) { out[part][n] = null; continue; }
        if (!isObj(v) || Object.keys(v).some((k) => k !== 'label') || typeof v.label !== 'string') throw err('bad_layer');
        const label = normLabel(spec, v.label);
        if (label === '') throw err('bad_layer');
        out[part][n] = { label };
      }
    }
    res.push(out);
  }
  return res;
}

export function actionsFor(spec, snapshot) {
  if (!isObj(snapshot) || !isObj(snapshot.thing)) throw err('bad_snapshot');
  const thing = snapshot.thing;
  if ('answer' in thing) throw err('answer_in_snapshot');
  if (typeof thing.name !== 'string' || thing.name === '') throw err('bad_snapshot');
  const player = isObj(snapshot.player) ? snapshot.player : {};
  const room = isObj(snapshot.room) ? snapshot.room : {};
  const layers = validateLayers(spec, snapshot.layers);

  const nameRe = new RegExp(spec.name_pattern);
  if (!nameRe.test(thing.name)) return [];

  const may = Array.isArray(player.may) ? player.may : [];
  const carrying = Array.isArray(player.carrying) ? player.carrying : [];
  const carriedNames = carrying.filter(isObj).map((c) => c.name).filter((n) => typeof n === 'string');
  const carried = carriedNames.includes(thing.name);
  const hidden = 'visible' in thing && !truthy(thing.visible);

  const lc = (x) => String(x).toLowerCase();
  const asList = (a) => (Array.isArray(a) ? a : typeof a === 'string' ? a.split(',').map((x) => x.trim()).filter(Boolean) : []);
  const accepts = (item) => {
    const acc = asList(thing.accepts).map(lc);
    const c = carrying.find((x) => isObj(x) && x.name === item) || {};
    return [item, ...asList(c.fits)].some((n) => acc.includes(lc(n)));
  };

  function cond(c, item) {
    if (c.startsWith('not:')) return !cond(c.slice(4), item);
    if (c === 'hidden') return hidden;
    if (c === 'carried') return carried;
    if (c.startsWith('has:')) return truthy(thing[c.slice(4)]);
    if (c.startsWith('may:')) return may.includes(c.slice(4));
    if (c.startsWith('room:')) {
      const s = c.slice(5);
      return truthy(s in room ? room[s] : spec.room_defaults[s]);
    }
    if (c === 'accepts:{item}') return item !== undefined && accepts(item);
    throw err('bad_spec', c);
  }
  const all = (cs, item) => cs.every((c) => cond(c, item));

  if (!all(spec.menu_when)) return [];

  // merged layers
  const merged = { actions: {}, custom: {} };
  for (const L of layers) for (const p of ['actions', 'custom']) Object.assign(merged[p], L[p]);

  const cands = [];
  const lang = spec.labels.en;
  const add = (name, def, group, custom, item) => {
    if (!all(spec.groups[group].when)) return;
    if (!all(def.when, item)) return;
    const o = merged[custom ? 'custom' : 'actions'][name];
    if (o === null) return;
    let label;
    if (o) label = o.label;
    else label = lang[name];
    if (!custom && item !== undefined) {
      const c = carrying.find((x) => x.name === item);
      const il = normLabel(spec, typeof c.label === 'string' && c.label.trim() !== '' ? c.label : item);
      label = label.split('{item}').join(il);
    }
    label = normLabel(spec, label);
    let sends = def.sends.replace('{thing}', thing.name).replace('{action}', name);
    if (item !== undefined) sends = sends.replace('{item}', item);
    const e = { action: name, label, group, sends };
    if (def.input) e.input = def.input;
    if (item !== undefined) e.item = item;
    if (custom) { e.custom = true; e.event = spec.custom.event.replace('{action}', name); }
    cands.push({ e, order: def.order, name, item: item || '', def });
  };

  for (const [name, def] of Object.entries(spec.actions)) {
    const group = def.group || 'play';
    if (def.for_each === 'carried') {
      const seen = new Set();
      for (const item of carriedNames) {
        if (item === thing.name || !nameRe.test(item)) continue;
        if (seen.has(item)) continue;
        seen.add(item);
        add(name, def, group, false, item);
      }
    } else add(name, def, group, false);
  }
  for (const name of Object.keys(merged.custom)) {
    if (merged.custom[name] === null) continue;
    add(name, spec.custom, 'play', true);
  }

  const present = new Set(cands.map((c) => c.name));
  const kept = cands.filter((c) => !(c.def.unless || []).some((u) => present.has(u)));
  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  kept.sort((a, b) => a.order - b.order || cmp(a.name, b.name) || cmp(a.item, b.item));
  return kept.map((c) => c.e);
}
