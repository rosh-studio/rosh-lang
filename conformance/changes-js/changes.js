/* Reading several changes to one thing: "make the dragon big and red" ->
 * {thing: "dragon", changes: ["big", "red"], left_out: []}.
 * Port of rosh_lang/core/changes.py over the same changes.json, checked by
 * changes.cases.json. Pass the spec and the colour test in.
 * Browser: window.RoshChanges. Node: require(this file).
 * Canonical copy: rosh-lang/conformance/changes-js/changes.js; the portal's
 * static/js/rosh-changes.js must stay byte-identical.
 */
(function (root, make) {
  if (typeof module === 'object' && module.exports) module.exports = make();
  else root.RoshChanges = make();
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const MOST_WORDS = 24;   // longer isn't a list of changes, and this bounds the search
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

  function change(spec, ws, isColour) {
    const last = ws[ws.length - 1], lead = ws.slice(0, -1).join(' ');
    if (spec.sizes.includes(last)) {
      if (!lead) return last;
      if (spec.very.includes(lead) && has(spec.intensified, last)) return spec.intensified[last];
      return spec.intensifiers.includes(lead) ? ws.join(' ') : null;
    }
    if (isColour(last) && (!lead || spec.shades.includes(lead))) return ws.join(' ');
    return null;
  }

  function itemsOf(spec, ws) {
    const items = [[]];
    ws.forEach((w) => { if (spec.joiners.includes(w)) items.push([]); else items[items.length - 1].push(w); });
    return items.filter((i) => i.length);
  }

  function read(spec, text, isColour) {
    let t = String(text || '').toLowerCase().trim();
    if (t.length > 300) return null;
    while (t && spec.end_marks.includes(t[t.length - 1])) t = t.slice(0, -1);
    const ws = t.replace(/,/g, ' , ').split(/\s+/).filter(Boolean);
    if (ws.length > MOST_WORDS || ws.length < 4 || !spec.verbs.includes(ws[0])) return null;
    let rest = ws.slice(1);
    if (spec.articles.includes(rest[0])) rest = rest.slice(1);
    const never = (words) => words.some((w) => spec.never_in_an_item.includes(w));
    for (let end = 1; end < rest.length; end++) {
      const thing = rest.slice(0, end), items = itemsOf(spec, rest.slice(end));
      const alone = thing.length === 1 && spec.things_alone.includes(thing[0]);
      if ((!alone && (never(thing) || thing.some((w) => spec.joiners.includes(w))))
          || items.length < 2 || change(spec, items[0], isColour) === null) continue;
      if (spec.not_things.includes(thing.join(' '))) return null;
      const changes = [], left_out = [];
      for (const item of items) {
        const read1 = change(spec, item, isColour);
        if (read1 !== null) changes.push(read1);
        else if (item.length <= spec.left_out_words && !never(item)) left_out.push(item.join(' '));
        else return null;
      }
      return { thing: thing.join(' '), changes, left_out };
    }
    return null;
  }

  return { read };
}));
