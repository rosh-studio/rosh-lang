// Rosh Isle's demo in plain English, entirely in JavaScript with no server: the English rules
// (../english/engine.mjs) read each line, a room kept here (local.mjs) runs it. What a three.js
// page does offline.   node offline_demo.mjs
import { readFileSync } from "node:fs";
import { Rules } from "../english/engine.mjs";
import { RoshLocal } from "./local.mjs";

const here = new URL(".", import.meta.url).pathname;
const read = (p) => JSON.parse(readFileSync(here + p, "utf8"));
const language = read("../english/rules.json");
const rules = new Rules(language, read("../../rosh-godot/game/rules.json").rules);
const room = RoshLocal.withRules(language);
room.run("create object hut\nset hut.x to -5\nset hut.z to -4\ncreate object beacon\nset beacon.x to 20.5\nset beacon.lit to no");

const demo = ["make the hut red", "make 3 trees", "make a brown box called bridge", "make the bridge 6 long",
  "make the bridge 0.3 tall", "move the bridge to 13 0", "light the beacon", "make a campfire",
  "move the campfire to 18 2", "make a tree called oak", "make the oak dark green", "flurb the wibble"];
for (const line of demo) {
  const answer = rules.translate(line, room.objects);
  if (answer.refuse) { console.log(`${line.padEnd(32)} refused: ${answer.refuse}`); continue; }
  const r = room.runLive(answer.rosh.join("\n"));
  console.log(`${line.padEnd(32)} ${r.ok ? answer.rosh.join(" / ") : "REFUSED " + r.error}`);
}
const o = room.objects;
const problems = [];
if (o.hut.color !== "red") problems.push("hut not red");
if (!["tree", "tree-1", "tree-2"].every((n) => n in o)) problems.push("no three trees");
if (!(o.bridge?.x === 13 && o.bridge?.width === 6 && o.bridge?.height === 0.3)) problems.push("bridge wrong");
if (o.beacon.lit !== "yes") problems.push("beacon not lit");
if (!(o.campfire?.x === 18 && o.campfire?.z === 2)) problems.push("campfire not on the islet");
if (!(o.oak?.kind === "tree" && o.oak?.color === "darkgreen")) problems.push("oak wrong");
console.log(problems.length ? "OFFLINE DEMO FAIL: " + problems.join("; ") : "OFFLINE DEMO PASS: every goal, in JavaScript, no server");
process.exit(problems.length ? 1 : 0);
