/* Reading a resize sentence: "make the cat bigger" -> {thing: "cat", factor: 1.5}.
 * Port of rosh_lang/core/resize.py over the same resize.json, checked by
 * resize.cases.json. Pass the spec in: the words live in the JSON, not here.
 * Browser: window.RoshResize. Node: require(this file).
 * Canonical copy: rosh-lang/conformance/resize-js/resize.js; the portal's
 * static/js/rosh-resize.js must stay byte-identical.
 */
(function (root, make) {
  if (typeof module === 'object' && module.exports) module.exports = make();
  else root.RoshResize = make();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const NUMBER = /^\d+(?:\.\d+)?$/;
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const same = (a, b) => a.length === b.length && a.every((w, i) => w === b[i]);

  function words(spec, text) {
    let t = String(text || '').toLowerCase().trim();
    while (t && spec.end_marks.includes(t[t.length - 1])) t = t.slice(0, -1);
    return t.split(/\s+/).filter(Boolean);
  }

  function amountOf(spec, ws) {
    const said = ws.join(' ');
    if (ws.length === 1 && NUMBER.test(said)) {
      const value = parseFloat(said);
      return value > 0 ? value : null;
    }
    return has(spec.number_words, said) ? spec.number_words[said] : null;
  }

  function tail(spec, amount, rest, alone) {
    if (!rest.length) return alone ? amount : null;
    if (same(rest, spec.the_size)) return amount;
    if (rest.length === 2 && rest[0] === spec.as) return amount;
    if (rest.length === 1 && spec.grow.includes(rest[0])) return amount;
    if (rest.length === 1 && spec.shrink.includes(rest[0])) return 1 / amount;
    return null;
  }

  function phraseFactor(spec, ws) {
    if (!ws.length) return null;
    const last = ws[ws.length - 1];
    const direction = spec.grow.includes(last) ? 'grow' : (spec.shrink.includes(last) ? 'shrink' : null);
    if (direction && ws.length === 1) return spec.factor[direction];
    const lead = ws.slice(0, -1).join(' ');
    if (direction && has(spec.degrees, lead)) return spec.degrees[lead][direction];
    for (let i = 0; i < ws.length; i++) {
      if (spec.times.includes(ws[i]) && i > 0) {
        let amount = amountOf(spec, ws.slice(0, i));
        if (amount === null && i === 1 && has(spec.multipliers, ws[0])) amount = spec.multipliers[ws[0]].value;
        return amount ? tail(spec, amount, ws.slice(i + 1), false) : null;
      }
    }
    if (has(spec.multipliers, ws[0])) {
      const m = spec.multipliers[ws[0]];
      return tail(spec, m.value, ws.slice(1), m.alone);
    }
    return null;
  }

  function factor(spec, text) { return phraseFactor(spec, words(spec, text)); }

  function thingOf(spec, ws) {
    if (ws.length && spec.articles.includes(ws[0])) ws = ws.slice(1);
    return ws.join(' ') || null;
  }

  function read(spec, text) {
    const ws = words(spec, text);
    if (ws.length < 2) return null;
    const head = ws[0], rest = ws.slice(1);
    if (has(spec.acts, head)) {
      const act = spec.acts[head];
      for (let end = 1; end < rest.length; end++) {
        const degree = rest.slice(end).join(' '), thing = thingOf(spec, rest.slice(0, end));
        if (thing && has(spec.degrees, degree)) return { thing, factor: spec.degrees[degree][act.direction] };
      }
      const thing = thingOf(spec, rest);
      return thing ? { thing, factor: act.factor } : null;
    }
    if (!spec.verbs.includes(head)) return null;
    for (let start = 1; start < rest.length; start++) {
      const found = phraseFactor(spec, rest.slice(start));
      if (found !== null) {
        const thing = thingOf(spec, rest.slice(0, start));
        if (thing) return { thing, factor: found };
      }
    }
    return null;
  }

  return { read, factor, phraseFactor, words };
}));
