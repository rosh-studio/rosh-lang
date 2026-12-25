// Plain English to Rosh, read from rules.json: the JavaScript engine (browser, three.js, Node).
// The same as engine.py, line for line; cases.json checks both (run_cases.py).
//
//   import { Rules } from "./engine.mjs";
//   new Rules(rulesJson).translate("make the hut red", { hut: { x: 0 } })
//   -> { rosh: ["set hut.color to red"], rule: "make-thing-colour" }

const MAX_TAKE = { thing: 3, colour: 2, count: 2 };

export function fmt(v) {
  if (typeof v !== "number") return String(v);
  let s = (Math.floor(v * 100 + 0.5) / 100).toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
  return s === "-0" || s === "" ? "0" : s;
}

export function singular(word) {
  for (const end of ["ches", "shes", "sses", "xes"]) if (word.endsWith(end)) return word.slice(0, -2);
  if (word.endsWith("s") && !word.endsWith("ss") && word.length > 2) return word.slice(0, -1);
  return word;
}

export class Rules {
  constructor(data, extra = []) {
    this.words = data.words;
    this.skip = new Set(data.skip);
    this.roshFirst = new Set(data.rosh_first);
    // A game's own rules come first: `light the {thing}` in a game with lamps.
    this.rules = [...extra, ...data.rules].map((r) => this.#compile(r));
  }

  #compile(rule) {
    const parts = this.#tokens(rule.say, true).map((tok) => {
      const m = tok.match(/^\{(?:(\w+):)?(\w+)\}$/);
      return m ? ["slot", m[1] || m[2], m[2]] : ["word", tok];
    });
    return { ...rule, parts };
  }

  #tokens(text, keepBraces = false) {
    text = text.toLowerCase().trim().replace(/[.!?]+$/, "");
    const pattern = keepBraces ? /\{[\w:]+\}|[^\s,]+/g : /[^\s,]+/g;
    return (text.match(pattern) || []).filter((t) => !this.skip.has(t));
  }

  translate(text, objects) {
    const words = text.trim().split(/\s+/).filter(Boolean);
    if (!words.length) return { refuse: "Nothing to do." };
    if (this.roshFirst.has(words[0].toLowerCase())) return { rosh: [text.trim()], rule: "rosh" };
    const tokens = this.#tokens(text);
    for (const rule of this.rules) {
      const slots = this.#match(rule.parts, tokens, 0, {}, objects);
      if (slots) return { rosh: this.#fill(rule, slots, objects), rule: rule.id };
    }
    return { refuse: `No rule for "${text.trim()}".` };
  }

  #match(parts, tokens, i, slots, objects) {
    if (!parts.length) return i === tokens.length ? slots : null;
    const [part, ...rest] = parts;
    if (part[0] === "word") {
      return i < tokens.length && tokens[i] === part[1] ? this.#match(rest, tokens, i + 1, slots, objects) : null;
    }
    const [, name, kind] = part;
    for (let take = 1; take <= (MAX_TAKE[kind] || 1); take++) {
      if (i + take > tokens.length) break;
      const said = tokens.slice(i, i + take);
      const value = this.#read(kind, said, objects);
      if (value !== null && value !== undefined) {
        const found = this.#match(rest, tokens, i + take, { ...slots, [name]: [value, said.join(" ")] }, objects);
        if (found) return found;
      }
    }
    return null;
  }

  #read(kind, said, objects) {
    const joined = said.join(" ");
    const w = this.words;
    if (kind === "thing") {
      for (const name of [said.join("_"), said.join("-"), said.join("")]) if (name in objects) return name;
      for (const [name, record] of Object.entries(objects)) {
        if (String((record || {}).label ?? "").replace(/^"|"$/g, "").toLowerCase() === joined) return name;
      }
      return null;
    }
    if (kind === "new" || kind === "word") return said.length === 1 && /^[a-z][a-z0-9_-]*$/.test(said[0]) ? said[0] : null;
    if (kind === "number") return said.length === 1 && /^-?\d+(\.\d+)?$/.test(joined) ? parseFloat(joined) : null;
    if (kind === "count") {
      if (/^\d+$/.test(joined) && +joined >= 1 && +joined <= 50) return +joined;
      return w.count[joined] ?? null;
    }
    if (kind === "colour") {
      if (said.length === 1 && w.colour.includes(said[0])) return said[0];
      if (said.length === 2 && w.shade.includes(said[0]) && w.colour.includes(said[1])) return said[0] + said[1];
      return null;
    }
    if (w[kind] && !Array.isArray(w[kind])) return w[kind][joined] ?? null;
    return null;
  }

  #fill(rule, slots, objects) {
    const taken = new Set(Object.keys(objects));
    const lines = [];
    const times = rule.each ? Math.trunc(slots[rule.each][0]) : 1;
    for (let n = 0; n < times; n++) {
      const values = Object.fromEntries(Object.entries(slots).map(([k, v]) => [k, v[0]]));
      for (const [key, expr] of Object.entries(rule.let || {})) values[key] = this.#eval(expr, slots, objects, taken);
      for (const template of rule.means) {
        lines.push(template.replace(/\{(\w+)(?:\.(\d))?\}/g, (_, k, i) => fmt(i === undefined ? values[k] : values[k][+i])));
      }
    }
    return lines;
  }

  #eval(expr, slots, objects, taken) {
    if (!Array.isArray(expr)) return expr;
    const [op, ...args] = expr;
    if (op === "slot") { const v = slots[args[0]][0]; return args.length > 1 ? v[args[1]] : v; }
    if (op === "said") return slots[args[0]][1].replace(/ /g, "_");
    const ev = args.map((a) => this.#eval(a, slots, objects, taken));
    if (op === "prop") {
      const record = objects[slots[args[0]][0]] || {};
      const v = record[ev[1]];
      if (typeof v === "number") return v;
      const text = String(v ?? "").trim().replace(/^"|"$/g, "");
      return /^-?\d+(\.\d+)?$/.test(text) ? parseFloat(text) : ev[2];
    }
    if (op === "add") return ev[0] + ev[1];
    if (op === "mul") return ev[0] * ev[1];
    if (op === "singular") return singular(ev[0]);
    if (op === "fresh") {
      let n = 0;
      while (taken.has(n === 0 ? ev[0] : `${ev[0]}-${n}`)) n++;
      const name = n === 0 ? ev[0] : `${ev[0]}-${n}`;
      taken.add(name);
      return name;
    }
    throw new Error(`unknown op ${op}`);
  }
}

// node engine.mjs --cases cases.json  ->  {case id: answer}, for run_cases.py
if (typeof process !== "undefined" && process.argv?.[2] === "--cases") {  // Node only: a page never gets here
  const { readFileSync } = await import("node:fs");
  const { dirname, resolve } = await import("node:path");
  const casesPath = resolve(process.argv[3]);
  const here = dirname(new URL(import.meta.url).pathname);
  const cases = JSON.parse(readFileSync(casesPath, "utf8"));
  const base = JSON.parse(readFileSync(resolve(here, "rules.json"), "utf8"));
  const out = {};
  for (const c of cases.cases) {
    const extra = c.game ? JSON.parse(readFileSync(resolve(dirname(casesPath), cases.games[c.game]), "utf8")).rules : [];
    out[c.id] = new Rules(base, extra).translate(c.say, c.room ?? cases.room);
  }
  console.log(JSON.stringify(out));
}
