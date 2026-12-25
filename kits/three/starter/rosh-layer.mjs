// The Rosh layer for one three.js game. It lives in the page's rosh/ folder.
// This file is yours: `rosh kit update` never touches it. Edit the block below.
//
// Play build (default): reads amended.rosh.json beside the page, if there is one, and applies it
// to the adopted things, all or nothing. No console, no English, no server.
// Make mode (?make): a one-line console; plain English changes the adopted things live and each
// change is kept as a Rosh save.
// Check (?check): rosh-check level 1, printed on the page.
//
//   import { roshify } from "./rosh/rosh-layer.mjs";
//   await roshify({ floor, boxes });   // before the game builds anything from them

// ---- edit for this game --------------------------------------------------------------------
const GAME = "CHANGE-ME";                 // unique to this game
const VERSION = 1;                        // raise when the game changes
const THINGS = { /* floor: ["color"] */ }; // name: [x y z turn size color visible]
// --------------------------------------------------------------------------------------------

const here = new URL(".", import.meta.url);
const json = async (p) => (await fetch(new URL(p, here))).json();
// The save shipped beside the page, or null. A dev server such as Vite answers a missing file with
// its index page and status 200, so an HTML answer means there is no save.
async function shippedSave() {
  const r = await fetch("amended.rosh.json");
  return r.ok && !(r.headers.get("content-type") || "").includes("text/html") ? r.text() : null;
}
const script = (p) => new Promise((ok, no) => {
  const s = document.createElement("script");
  s.src = new URL(p, here); s.onload = ok; s.onerror = no; document.head.appendChild(s);
});

export const ADOPTED = { format: "rosh.adopted/1", game: GAME, version: VERSION, things: THINGS };
const SAVE_KEY = `rosh-save:${GAME}`;

export async function roshify(objects) {
  await Promise.all([script("save.js"), script("play-three.js"), script("rosh-colors.js")]);
  const spec = await json("save.json");
  const params = new URLSearchParams(location.search);
  const caption = params.has("caption") ? captionBox() : null;

  // ?check: rosh-check level 1 on the game as shipped (leaves it as shipped), before any save.
  if (params.has("check")) {
    await script("check-three.js");
    const r = RoshCheckThree.check(RoshSave, RoshPlayThree, spec, ADOPTED, objects, RoshColors);
    const pre = document.createElement("pre");
    pre.id = "rosh-check";
    pre.style.cssText = "position:absolute;top:60px;left:12px;background:rgba(0,0,0,.8);color:#cfe;padding:8px;font-size:12px;z-index:10";
    pre.textContent = r.lines.join("\n");
    document.body.appendChild(pre);
    console.log(r.lines.join("\n"));
  }

  // Play: the shipped save, or (for a demo) the one made in this browser.
  let saveText = params.get("save") === "local" ? localStorage.getItem(SAVE_KEY) : null;
  if (saveText === null) saveText = await shippedSave();
  if (saveText !== null) {
    const problems = RoshPlayThree.play(RoshSave, spec, ADOPTED, saveText, objects, RoshColors);
    if (caption) caption.textContent = problems.length
      ? `Play build: save REFUSED (${problems.join(", ")}). Game as shipped.`
      : `Play build: Rosh save applied (${describe(JSON.parse(saveText))}). No console.`;
  } else if (caption) caption.textContent = "Play build: no save. Game as shipped.";

  if (params.has("make")) {
    if (caption) caption.textContent = "Make mode: type plain English. Each change is kept as a Rosh save.";
    await makeMode(spec, objects);
  }
}

function describe(save) {
  return Object.entries(save.things).map(([t, v]) => Object.entries(v).map(([p, x]) => `${t} ${p} ${x}`).join(", ")).join("; ");
}

function captionBox() {
  const d = document.createElement("div");
  d.style.cssText = "position:absolute;bottom:12px;left:12px;padding:8px 12px;background:rgba(0,0,0,.7);color:#fff;font:16px system-ui;border-radius:6px;z-index:10";
  document.body.appendChild(d);
  return d;
}

async function makeMode(spec, objects) {
  const [{ Rules }, { RoshLocal }, language] = await Promise.all([
    import("./engine.mjs"), import("./local.mjs"), json("rules.json")]);
  const rules = new Rules(language);
  const room = RoshLocal.withRules(language);
  room.run(Object.keys(ADOPTED.things).map((t) => `create object ${t}`).join("\n"));
  // Start from where the game put them, so "move the crate left" is left of where it stands.
  const tidy = (n) => Math.round(n * 1000) / 1000;
  for (const [t, props] of Object.entries(ADOPTED.things)) {
    const o = objects[t], base = o && (o.userData.roshBase || { position: o.position, turn: o.rotation.y });
    if (!base) continue;
    for (const a of ["x", "y", "z"]) if (props.includes(a)) room.objects[t][a] = tidy(base.position[a]);
    if (props.includes("turn")) room.objects[t].turn = tidy(base.turn * 180 / Math.PI);
  }
  const shipped = JSON.parse(JSON.stringify(room.objects));   // what the room starts with
  let record = [];

  const box = document.createElement("div");
  box.style.cssText = "position:absolute;top:12px;right:12px;width:380px;background:rgba(10,20,30,.85);color:#e8f0f8;font:15px ui-monospace,monospace;padding:10px;border-radius:8px;z-index:10";
  box.innerHTML = '<div style="margin-bottom:6px">Rosh (make mode)</div>'
    + '<input style="width:100%;font:inherit;padding:6px;box-sizing:border-box" placeholder="">'
    + '<div class="log" style="margin-top:8px;white-space:pre-wrap"></div><pre class="save" style="font-size:12px;max-height:200px;overflow:auto"></pre>'
    + '<button class="keep" style="font:inherit" hidden>Download amended.rosh.json</button>';
  document.body.appendChild(box);
  const input = box.querySelector("input"), log = box.querySelector(".log"), out = box.querySelector(".save"), keep = box.querySelector(".keep");
  const names = Object.keys(ADOPTED.things).join(", ");
  input.placeholder = `make the ${Object.keys(ADOPTED.things)[0] || "floor"} orange`;
  const show = (text) => { out.textContent = text; keep.hidden = false; };
  keep.addEventListener("click", () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([out.textContent], { type: "application/json" }));
    a.download = "amended.rosh.json";
    a.click();
    URL.revokeObjectURL(a.href);
  });
  for (const ev of ["keydown", "keyup", "mousedown"]) input.addEventListener(ev, (e) => e.stopPropagation());

  // Carry on from the last session: the save kept in this browser, else the shipped one.
  let old = localStorage.getItem(SAVE_KEY);
  if (old === null) old = await shippedSave();
  if (old !== null) {
    let save = null;
    try { save = JSON.parse(old); } catch { /* refused below */ }
    const loaded = RoshSave.load(spec, ADOPTED, save);
    if (loaded.refused) {
      // Never write over a save that was refused.
      log.textContent = `The existing save was refused (${loaded.refused.join(", ")}). It is left as it is.`;
      out.textContent = old;
      input.disabled = true;
      return;
    }
    for (const [t, p, v] of loaded.set) room.objects[t][p] = v;
    record = save.record || [];
    RoshPlayThree.play(RoshSave, spec, ADOPTED, old, objects, RoshColors);
    show(old);
  }

  input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || !input.value.trim()) return;
    const said = input.value.trim();
    input.value = "";
    const answer = rules.translate(said, room.objects);
    if (answer.refuse) { log.textContent = `${said}\n  not understood: ${answer.refuse}\n  This page has: ${names}. Try "make the ${Object.keys(ADOPTED.things)[0]} blue".`; return; }
    const before = JSON.parse(JSON.stringify(room.objects));
    const ran = room.runLive(answer.rosh.join("\n"));
    if (!ran.ok) { log.textContent = `${said}\n  refused: ${ran.error}`; return; }
    // Everything the room holds: make() keeps what changed and is adopted, and says what it left out.
    const current = {};
    for (const t of Object.keys(ADOPTED.things)) current[t] = { ...room.objects[t] };
    const next = [...record, { by: "maker", said, did: answer.rosh.join("; ") }];
    const made = RoshSave.make(spec, ADOPTED, shipped, current, next);
    // make() omits a refused property altogether, so never write a save with anything left out.
    if (made.left_out.length) {
      room.objects = before;
      log.textContent = `${said}\n  not saved (this game doesn't allow it): ${made.left_out.join(", ")}`;
      return;
    }
    const text = JSON.stringify(made.save, null, 1);
    const problems = RoshPlayThree.play(RoshSave, spec, ADOPTED, text, objects, RoshColors);
    log.textContent = `${said}\n  ${answer.rosh.join("; ")}${problems.length ? "\n  not applied: " + problems.join(", ") : ""}`;
    if (problems.length) { room.objects = before; return; }
    record = next;
    localStorage.setItem(SAVE_KEY, text);
    show(text);
  });
  input.focus();
}
