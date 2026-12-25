// A Rosh room kept in the page itself: no server. The JavaScript engine (browser, three.js,
// Node), the same as rosh-godot/addons/rosh/rosh_local.gd line for line; run_cases.py checks
// both against the core cases for these statements and the cases beside this file.
//
// The object statements: create object m, destroy m, set m.x to <value>, set n to <value>,
// say …, print "n is {n}", look, look m, get m, forget m.x, action knock on m as "Knock",
// block action knock on m, carry key. Blocks (if, repeat, when, define), lists and events are
// not here yet (P-061 step 2). The room's own facts (`room.custom_knock`) are kept in `room`.
//
//   import { RoshLocal } from "./local.mjs";
//   const room = RoshLocal.withRules(rulesJson);   // the colour words, from english/rules.json
//   room.runLive("create object hut\nset hut.color to red")
//   -> { ok: true, created: { hut: {...} }, updated: {}, deleted: [], said: [], ... }

import { fmt } from "../english/engine.mjs";

const SHAPES = ["cube", "sphere", "cylinder", "cone", "torus", "plane"];
const MAX_TEXT = 100000;
const MAX_VALUES = 64; // in one expression (THE-LANGUAGE.md)
const DEFAULTS = ["x", "z", "size"]; // what `create object` gives a thing
// A name: a letter or _, then letters, digits, _ or -, 64 at most (THE-LANGUAGE.md, Decided 5).
const NAME_RX = /^[A-Za-z_][A-Za-z0-9_-]{0,63}$/;
const NAME_RULE = "a letter or _, then letters, digits, _ or -, 64 at most";
const SET_RX = /^set\s+([A-Za-z_][A-Za-z0-9_-]*)(?:\.([A-Za-z_][A-Za-z0-9_-]*))?\s+to(?:\s+(.*))?$/i;
const TOK_RX = /\s*(?:("(?:[^"\\]|\\.)*")|((?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)|([A-Za-z_][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*(?:\.[A-Za-z_][A-Za-z0-9_-]*)?)|([-+*/]))/y;
const INTERP_RX = /\{([A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)?)\}/g;
const FLOAT_RX = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/;
const HEX_RX = /^#(?:[0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$/i;
const VERB = { "+": "adding", "-": "taking away", "*": "multiplying", "/": "dividing" };
// From rosh_lang/core/actions.json: each action's group, the reserved words, the custom name
// rule. run_cases.py checks this line matches it, and rosh_local.gd's copy.
const ACTIONS = {"actions":{"look":"play","take":"play","open":"play","answer":"play","use":"play","go":"play","hint":"play","move":"build","colour":"build","remove":"build"},"reserved":["action","add","after","animate","answer","background","block","carry","click","clear","connect","create","define","delete","destroy","do","drop","else","end","event","export","for","forget","get","give","go","help","hide","hint","if","inventory","lock","look","make","move","on","open","play","print","remove","repeat","reset","say","send","set","show","sound","sprite","take","undo","unlock","use","when"],"custom_name_pattern":"^[a-z][a-z_]{0,23}$"};
const ACTION_LINE_RX = /^(\S+)(?:\s+on\s+(.+?))?(?:\s+as\s+(.*))?$/is;
const FORGET_RX = /^(.*\S)\.([A-Za-z_][\w-]*)$/;
const CARRY_RX = /^[A-Za-z_][A-Za-z0-9_]*$/;
const NOBODY_TO_CARRY = "There is no one to carry for outside a shared room.";

const isNum = (v) => typeof v === "number";
const isErr = (v) => v !== null && typeof v === "object" && "error" in v;
const isRef = (v) => v !== null && typeof v === "object" && "ref" in v;
const err = (why) => ({ error: why });
const plain = (v) => (isNum(v) ? fmt(v) : String(v));
const kind = (v, ref) => (ref ? "a reference" : isNum(v) ? "a number" : "text");
const clone = (v) => JSON.parse(JSON.stringify(v));
// Equal contents, whatever order the keys were made in.
const canon = (v) => (v && typeof v === "object" && !Array.isArray(v)
  ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, canon(v[k])])) : v);
const same = (a, b) => JSON.stringify(canon(a)) === JSON.stringify(canon(b));

// A value as Rosh that reads back exactly: numbers at full precision.
function written(v) {
  if (isNum(v)) return String(v); // JS writes the shortest form that reads back exactly
  if (isRef(v)) return "object " + v.ref;
  return '"' + String(v).replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"';
}

export class RoshLocal {
  constructor({ colours = [], shades = [] } = {}) {
    this.colours = new Set(colours);
    this.shades = shades;
    this.objects = {}; // name -> record
    this.vars = {}; // name -> value
    this.refs = {}; // "holder.prop" -> the object it points at
    this.room = {}; // the room's own facts: room.custom_knock, room.action_take
  }

  static withRules(rules) {
    return new RoshLocal({ colours: rules.words.colour, shades: rules.words.shade });
  }

  // Run Rosh: { ok, error, said, notes }. A line that can't be read stops it all before anything
  // runs; a line refused while running stops there, and earlier lines stay (as a room's code does).
  run(code) {
    const result = { ok: true, error: "", said: [], notes: [] };
    const statements = [];
    const lines = code.split("\n");
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i].replace(/\t/g, " ").trim();
      if (line === "" || line.startsWith("#")) continue;
      const s = this.#parse(line);
      if (s.error !== undefined) return fail(result, `line ${i + 1}: ${s.error}`);
      s.line = i + 1;
      statements.push(s);
    }
    for (const s of statements) {
      const problem = this.#exec(s, result);
      if (problem !== "") return fail(result, `line ${s.line}: ${problem}`);
    }
    return result;
  }

  // As a live room runs a command: all of it, or (refused) none of it (THE-LANGUAGE.md, Decided 4).
  runLive(command) {
    const before = clone(this.objects);
    const kept = [clone(this.vars), clone(this.refs), clone(this.room)];
    const result = this.run(command);
    Object.assign(result, { created: {}, updated: {}, deleted: [] });
    if (!result.ok) {
      this.objects = before;
      [this.vars, this.refs, this.room] = kept;
      result.said = [];
      result.notes = [];
      return result;
    }
    for (const n of Object.keys(this.objects)) {
      if (!(n in before)) result.created[n] = { ...this.objects[n] };
      else if (!same(before[n], this.objects[n])) result.updated[n] = { ...this.objects[n] };
    }
    for (const n of Object.keys(before)) if (!(n in this.objects)) result.deleted.push(n);
    return result;
  }

  // A saved room, line by line: a refused line is reported and the rest still loads.
  startSaved(code) {
    const problems = [];
    code.split("\n").forEach((raw, i) => {
      const r = this.run(raw);
      if (!r.ok) problems.push(`line ${i + 1}: ${r.error.replace(/^line 1: /, "")}`);
    });
    return problems;
  }

  // The room as Rosh: what makes it again, on a server or on the next run.
  roomCode() {
    const lines = [];
    for (const n of Object.keys(this.objects)) lines.push("create object " + n);
    for (const [n, record] of Object.entries(this.objects)) {
      for (const key of DEFAULTS) if (!isNum(record[key])) lines.push(`set ${n}.${key} to nothing`);
      for (const [key, v] of Object.entries(record)) {
        if (`${n}.${key}` in this.refs) lines.push(`set ${n}.${key} to object ${v}`);
        else lines.push(`set ${n}.${key} to ${written(v)}`);
      }
    }
    for (const [key, v] of Object.entries(this.room)) {
      lines.push(`room.${key}` in this.refs ? `set room.${key} to object ${v}` : `set room.${key} to ${written(v)}`);
    }
    for (const [v, value] of Object.entries(this.vars)) lines.push(`set ${v} to ${written(value)}`);
    return lines.join("\n");
  }

  // ---- reading a line ----

  #parse(line) {
    const first = line.split(" ")[0];
    const parts = line.split(" ").filter(Boolean);
    switch (first.toLowerCase()) {
      case "create":
        if (parts.length !== 3 || parts[1].toLowerCase() !== "object") return { error: "write it as: create object <name>" };
        if (!NAME_RX.test(parts[2])) return { error: `'${parts[2]}' isn't a name: ${NAME_RULE}` };
        return { op: "create", name: parts[2] };
      case "destroy":
        if (parts.length !== 2) return { error: "write it as: destroy <name>" };
        return { op: "destroy", name: parts[1] };
      case "set": {
        const m = line.match(SET_RX);
        if (!m) return { error: "write it as: set <thing>.<property> to <value>" };
        if ((m[3] ?? "").trim() === "") return { error: "nothing follows 'to'" };
        for (const part of [m[1], m[2] ?? ""]) {
          if (part !== "" && !NAME_RX.test(part)) return { error: `'${part}' isn't a name: ${NAME_RULE}` };
        }
        const expr = this.#tokens(m[3].trim());
        if (expr.error !== undefined) return expr;
        return { op: "set", name: m[1], prop: m[2] ?? "", expr: expr.tokens };
      }
      case "say": {
        let words = line.slice(3).trim();
        if (words.startsWith('"') && words.endsWith('"') && words.length >= 2) words = words.slice(1, -1);
        if (words === "") return { error: "say what?" };
        return { op: "say", words };
      }
      case "print": {
        const expr = this.#tokens(line.slice(5).trim());
        if (expr.error !== undefined) return expr;
        if (!expr.tokens.length) return { error: "print what?" };
        return { op: "print", expr: expr.tokens };
      }
      case "look":
      case "get":
        return { op: "look", name: parts.length > 1 ? parts[parts.length - 1] : "" };
      case "forget": {
        const m = line.slice(6).trim().match(FORGET_RX);
        if (!m) return { error: "forget needs a thing and one property, like: forget torc.color" };
        return { op: "forget", name: m[1].split(/\s+/).join("_"), prop: m[2] };
      }
      case "carry":
        if (!CARRY_RX.test(line.slice(5).trim())) return { error: "carry requires one thing's name" };
        return { op: "carry" };
      case "action":
        return this.#parseAction(line.slice(6).trim());
      case "block":
        return this.#parseBlock(line.slice(5).trim());
    }
    return { error: `Unknown keyword: '${first}'` };
  }

  // action knock on cabinet as "Knock": set cabinet.custom_knock to "Knock" (rosh_lang parser.py).
  #parseAction(rest) {
    const parts = rest ? rest.match(ACTION_LINE_RX) : null;
    if (!parts) return { error: 'action what? Write: action knock on cabinet as "Knock"' };
    const verb = parts[1].toLowerCase();
    const where = parts[2] !== undefined ? ` on ${parts[2]}` : "";
    const fact = actionFact(verb, "action");
    if (fact.error !== undefined) return fact;
    if (parts[3] === undefined) {
      return { error: `action ${verb}${where} as what? Give its button's label: action ${verb}${where} as "${verb[0].toUpperCase() + verb.slice(1)}"` };
    }
    let label = parts[3].trim();
    let text = label;
    if (label.length >= 2 && label[0] === label[label.length - 1] && `"'`.includes(label[0])) text = label.slice(1, -1);
    else label = `"${label}"`;
    if (text.trim() === "") return { error: `An empty label turns the action off. Write that as: block action ${verb}${where}` };
    if (label[0] === '"' && label.slice(1, -1).includes('"')) return { error: "A label can't hold a double quote; use single quotes around it" };
    return actionSet(parts[2], fact.fact, text);
  }

  #parseBlock(rest) {
    const words = rest.split(/\s+/).filter(Boolean);
    if (!words.length || words[0].toLowerCase() !== "action" || words.length < 2) {
      return { error: "block what? Write: block action knock on wall, or block action take" };
    }
    const parts = rest.replace(/^\S+\s+/, "").trim().match(ACTION_LINE_RX);
    if (!parts) return { error: "block action what? Write: block action knock on wall" };
    const verb = parts[1].toLowerCase();
    if (parts[3] !== undefined) return { error: `block action ${verb} takes no label: it turns the action off` };
    const fact = actionFact(verb, "block action");
    if (fact.error !== undefined) return fact;
    return actionSet(parts[2], fact.fact, "");
  }

  #tokens(text) {
    const out = [];
    let at = 0;
    while (at < text.length) {
      TOK_RX.lastIndex = at;
      const m = TOK_RX.exec(text);
      if (!m) return { error: `can't read '${text.slice(at).trim()}'` };
      if (m[1] !== undefined) {
        const words = m[1].slice(1, -1).replace(/\\"/g, '"').replace(/\\\\/g, "\\");
        if (words.length > MAX_TEXT) return { error: "that text is too long" };
        out.push({ text: words });
      } else if (m[2] !== undefined) {
        const n = parseFloat(m[2]);
        if (!Number.isFinite(n)) return { error: "that number is too big" };
        out.push({ num: n });
      } else if (m[3] !== undefined) out.push({ word: m[3] });
      else out.push({ op: m[4] });
      at = TOK_RX.lastIndex;
      while (at < text.length && text[at] === " ") at++;
    }
    if (out.filter((t) => t.op === undefined).length > MAX_VALUES) return { error: `more than ${MAX_VALUES} values in one line` };
    return { tokens: out };
  }

  // ---- running a line ----

  #exec(s, result) {
    switch (s.op) {
      case "create": {
        if (s.name in this.objects) return `'${s.name}' already exists, so creating it again would wipe it. To change it, use set.`;
        if (s.name in this.vars) return `'${s.name}' is already a value's name`;
        const [x, z] = this.#freeSpot();
        this.objects[s.name] = { x, z, size: 1 };
        break;
      }
      case "destroy": {
        if (!(s.name in this.objects)) return `'${s.name}' isn't here`;
        const holder = this.#pointedAtBy(s.name);
        if (holder !== "") return `${holder} points at ${s.name}: change that first`;
        this.#forget(s.name);
        break;
      }
      case "say":
        result.said.push(s.words);
        break;
      case "print": {
        const expr = [];
        for (const tok of s.expr) {
          if (tok.text !== undefined) {
            const filled = this.#interpolate(tok.text);
            if (isErr(filled)) return filled.error;
            expr.push({ text: filled });
          } else expr.push(tok);
        }
        const value = this.#eval(expr);
        if (isErr(value)) return value.error;
        result.said.push(plain(value));
        break;
      }
      case "look":
        if (s.name === "") {
          const names = Object.keys(this.objects);
          result.notes.push("Here: " + (names.length ? names.join(", ") : "nothing yet"));
        } else if (s.name in this.objects) {
          const r = this.objects[s.name];
          result.notes.push(String(r.label ?? s.name) + ("description" in r ? ": " + String(r.description) : ""));
        } else return `'${s.name}' isn't here`;
        break;
      case "set": {
        const value = s.value !== undefined ? s.value : this.#eval(s.expr);
        if (isErr(value)) return value.error;
        return this.#assign(s.name, s.prop, value);
      }
      case "forget": {
        const record = this.#holder(s.name);
        if (record === null) return `forget ${s.name}.${s.prop}: there's no object '${s.name}'.`;
        delete record[s.prop];
        delete this.refs[`${s.name}.${s.prop}`];
        break;
      }
      case "carry":
        result.said.push(NOBODY_TO_CARRY); // as rosh-lang does with no shared room
        break;
    }
    return "";
  }

  #assign(target, prop, value) {
    const ref = isRef(value);
    if (prop !== "") {
      if (target in this.vars) return `${target} is a value, not a thing, so it has no ${prop}`;
      const record = this.#holder(target);
      if (record === null) return `'${target}' isn't here`;
      const key = `${target}.${prop}`;
      if (value === null) {
        delete record[prop];
        delete this.refs[key];
        return "";
      }
      const was = record[prop];
      if (was !== undefined && kind(was, key in this.refs) !== kind(value, ref)) {
        return `${key} is ${kind(was, key in this.refs)}, so it can't become ${kind(value, ref)}`;
      }
      if (ref) {
        record[prop] = value.ref;
        this.refs[key] = value.ref;
        return "";
      }
      const problem = this.#checkDrawable(target, prop, value);
      if (problem !== "") return problem;
      record[prop] = value;
      return "";
    }
    // A variable, or an object set to nothing (forgotten).
    if (target in this.objects) {
      if (value !== null) return `'${target}' is a thing: set one of its properties`;
      const holder = this.#pointedAtBy(target);
      if (holder !== "") return `${holder} points at ${target}: change that first`;
      this.#forget(target);
      return "";
    }
    if (value === null) {
      delete this.vars[target];
      return "";
    }
    const old = this.vars[target];
    if (old !== undefined && kind(old, isRef(old)) !== kind(value, ref)) {
      return `${target} is ${kind(old, isRef(old))}, so it can't become ${kind(value, ref)}`;
    }
    this.vars[target] = value;
    return "";
  }

  #checkDrawable(target, prop, value) {
    if (prop === "shape" && !SHAPES.includes(String(value).toLowerCase())) {
      return `${target}.shape '${plain(value)}' isn't a shape Rosh can draw, so nothing changed. Try cube, sphere, cylinder, cone, torus or plane.`;
    }
    if (prop === "color" && typeof value === "string") {
      const w = value.toLowerCase().replace(/ /g, "");
      let known = this.colours.has(w) || (w.startsWith("#") && HEX_RX.test(w));
      for (const shade of this.shades) if (w.startsWith(shade) && this.colours.has(w.slice(shade.length))) known = true;
      if (!known) return `${target}.color '${value}' isn't a colour Rosh can draw, so nothing changed.`;
    }
    return "";
  }

  // ---- values: an error travels as {error}, a reference as {ref} ----

  #eval(tokens) {
    const pos = [0];
    const v = this.#sum(tokens, pos);
    if (isErr(v)) return v;
    if (pos[0] !== tokens.length) return err('put text with spaces in quotes: "like this"');
    return v;
  }

  #sum(t, pos) {
    let left = this.#term(t, pos);
    while (!isErr(left) && pos[0] < t.length && ["+", "-"].includes(t[pos[0]].op ?? "")) {
      const op = t[pos[0]++].op;
      const right = this.#term(t, pos);
      if (isErr(right)) return right;
      left = this.#apply(op, left, right);
    }
    return left;
  }

  #term(t, pos) {
    let left = this.#unary(t, pos);
    while (!isErr(left) && pos[0] < t.length && ["*", "/"].includes(t[pos[0]].op ?? "")) {
      const op = t[pos[0]++].op;
      const right = this.#unary(t, pos);
      if (isErr(right)) return right;
      left = this.#apply(op, left, right);
    }
    return left;
  }

  #unary(t, pos) {
    if (pos[0] < t.length && ["+", "-"].includes(t[pos[0]].op ?? "")) {
      const negative = t[pos[0]++].op === "-";
      const v = this.#unary(t, pos);
      if (isErr(v)) return v;
      if (!isNum(v)) return err("a sign goes before a number");
      return negative ? -v : v;
    }
    return this.#atom(t, pos);
  }

  #atom(t, pos) {
    if (pos[0] >= t.length) return err("something is missing at the end");
    const tok = t[pos[0]++];
    if (tok.num !== undefined) return tok.num;
    if (tok.text !== undefined) return tok.text;
    if (tok.op !== undefined) return err(`'${tok.op}' needs a value before it`);
    const w = tok.word;
    if (w === "nothing") return null;
    if (w === "object") {
      if (pos[0] >= t.length || t[pos[0]].word === undefined) return err("object needs a name");
      const target = t[pos[0]++].word;
      if (!(target in this.objects)) return err(`there's no object called ${target}`);
      return { ref: target };
    }
    if (w.includes(".")) {
      const [thing, prop] = w.split(".");
      const record = this.#holder(thing);
      if (record === null) return err(`'${thing}' isn't here`);
      if (!(prop in record)) return err(`${thing} has no ${prop} yet`);
      return record[prop];
    }
    if (w in this.vars) return this.vars[w];
    if (w.includes("-") && !(w.split(".")[0] in this.objects)) {
      for (const part of w.split(".")[0].split("-")) {
        if (part in this.vars || part in this.objects || FLOAT_RX.test(part)) {
          return err(`'${w}': write a minus with spaces round it (${w.split("-").join(" - ")})`);
        }
      }
    }
    return w; // a bare word is text, as the server keeps it
  }

  // "n is {n}": each {name} or {thing.prop} replaced by its value; a name that isn't there is refused.
  #interpolate(text) {
    let out = "";
    let at = 0;
    for (const m of text.matchAll(INTERP_RX)) {
      out += text.slice(at, m.index);
      const word = m[1];
      if (!(word.includes(".") || word in this.vars || word in this.objects)) return err(`{${word}}: there's no ${word} here`);
      const v = this.#atom([{ word }], [0]);
      if (isErr(v)) return v;
      out += plain(v);
      at = m.index + m[0].length;
    }
    return out + text.slice(at);
  }

  #apply(op, a, b) {
    const aNum = isNum(a);
    const bNum = isNum(b);
    const aText = typeof a === "string";
    const bText = typeof b === "string";
    if (op === "+" && (aText || bText) && (aNum || aText) && (bNum || bText)) {
      const joined = plain(a) + plain(b);
      if (joined.length > MAX_TEXT) return err("that text is too long");
      return joined;
    }
    if (!(aNum && bNum)) return err(`${VERB[op]} works on numbers`);
    let v;
    if (op === "+") v = a + b;
    else if (op === "-") v = a - b;
    else if (op === "*") v = a * b;
    else {
      if (b === 0) return err("dividing by 0 has no answer");
      v = a / b;
    }
    if (!Number.isFinite(v)) return err("that number is too big");
    return v;
  }

  // The record a dotted name reads and writes: a thing's, or the room's own (`room.custom_knock`)
  // when no thing is called room. null if neither.
  #holder(name) {
    if (name in this.objects) return this.objects[name];
    return name === "room" && !(name in this.vars) ? this.room : null;
  }

  #pointedAtBy(target) {
    for (const [key, to] of Object.entries(this.refs)) if (to === target) return key;
    for (const [v, value] of Object.entries(this.vars)) if (isRef(value) && value.ref === target) return v;
    return "";
  }

  #forget(n) {
    delete this.objects[n];
    for (const key of Object.keys(this.refs)) if (key.startsWith(n + ".")) delete this.refs[key];
  }

  // Round the middle, a step apart, first free place: where a new thing stands.
  #freeSpot() {
    for (let r = 0; r < 12; r++) {
      for (let dz = -r; dz <= r; dz++) {
        for (let dx = -r; dx <= r; dx++) {
          if (Math.max(Math.abs(dx), Math.abs(dz)) !== r) continue;
          const taken = Object.values(this.objects).some(
            (o) => Math.abs(Number(o.x ?? 0) - dx) < 0.5 && Math.abs(Number(o.z ?? 0) - dz) < 0.5,
          );
          if (!taken) return [dx, dz];
        }
      }
    }
    return [Math.floor(Math.random() * 25) - 12, Math.floor(Math.random() * 25) - 12];
  }
}

// The fact a verb names, action_<standard play action> or custom_<own>, or why it can't be one.
function actionFact(verb, keyword) {
  const group = ACTIONS.actions[verb];
  if (group !== undefined) {
    if (group === "build") {
      return { error: `'${verb}' is a build action, which a room can't turn on or off one at a time. To turn all of them off: set room.build_actions to false` };
    }
    return { fact: "action_" + verb };
  }
  const near = Object.keys(ACTIONS.actions).filter((name) => name.length >= 4 && oneSlip(verb, name));
  if (near.length) return { error: `'${verb}' isn't an action. Did you mean '${near[0]}'?` };
  if (ACTIONS.reserved.includes(verb)) {
    return { error: `'${verb}' is a Rosh word, so it can't name an action: '${verb} cabinet' would run as Rosh. Choose another word` };
  }
  if (!new RegExp(ACTIONS.custom_name_pattern).test(verb)) {
    return { error: `'${verb}' can't name an action: use one lowercase word, letters and _ only, up to 24 (like: ${keyword} knock)` };
  }
  return { fact: "custom_" + verb };
}

// One letter added, dropped, changed, or two side by side swapped.
function oneSlip(a, b) {
  if (a === b || Math.abs(a.length - b.length) > 1) return false;
  if (a.length === b.length) {
    const diff = [...a].map((_, i) => i).filter((i) => a[i] !== b[i]);
    return diff.length === 1 || (diff.length === 2 && diff[1] === diff[0] + 1 && a[diff[0]] === b[diff[1]] && a[diff[1]] === b[diff[0]]);
  }
  const [short, long] = a.length < b.length ? [a, b] : [b, a];
  for (let i = 0; i < long.length; i++) if (long.slice(0, i) + long.slice(i + 1) === short) return true;
  return false;
}

// The set an action line means: on a thing (its words joined by _), or the room's own.
function actionSet(thing, fact, text) {
  const owner = thing !== undefined ? thing.trim().split(/\s+/).join("_") : "room";
  if (!NAME_RX.test(owner)) return { error: `'${owner}' isn't a name: ${NAME_RULE}` };
  return { op: "set", name: owner, prop: fact, value: text };
}

function fail(result, why) {
  result.ok = false;
  result.error = why;
  return result;
}

// Run cases and say what happened in each, for run_cases.py:  node local.mjs --dump cases.json rules.json
export function dumpCase(c, rules) {
  const room = RoshLocal.withRules(rules);
  let result;
  let problems = null;
  let roundtrip = null;
  if (c.saved) problems = room.startSaved(c.code);
  else {
    result = room.run(c.code);
    if (c.live !== undefined && result.ok) result = room.runLive(c.live);
    if (c.roundtrip && result.ok) {
      const again = RoshLocal.withRules(rules);
      const r2 = again.run(room.roomCode());
      roundtrip = r2.ok && same(again.objects, room.objects) && same(again.vars, room.vars) && same(again.refs, room.refs)
        && same(again.room, room.room);
    }
  }
  return {
    ok: result ? result.ok : true, error: result ? result.error : "", said: result ? result.said : [],
    created: result?.created ? Object.keys(result.created) : null, objects: room.objects, vars: room.vars,
    refs: room.refs, room: room.room, problems, roundtrip,
  };
}

if (typeof process !== "undefined" && process.argv[2] === "--dump") {
  const { readFileSync } = await import("node:fs");
  const cases = JSON.parse(readFileSync(process.argv[3], "utf8"));
  const rules = JSON.parse(readFileSync(process.argv[4], "utf8"));
  const out = {};
  for (const c of cases) out[c.id] = dumpCase(c, rules);
  console.log(JSON.stringify(out));
}
