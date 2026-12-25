# Plain English for Rosh, as data (draft, 4 Dec 2026)

Roger (4 Dec): the language's rules live in JSON, so every platform understands
people the same way, offline too, and all a game has to do is import them.

| File | What it is |
|---|---|
| `rules.json` | **The rules.** Words (colours, shapes, directions, counts, changes) and patterns: how people put something, and the Rosh it means. Tried in order; the first that fits wins. |
| `cases.json` | **The check.** 42 sentences, each in a room, with the Rosh they must give or a refusal. |
| `engine.py`, `engine.mjs` | The engine in Python and JavaScript. `rosh-godot/addons/rosh/rosh_rules.gd` is the GDScript one. Each about 200 lines; each only matches slots and fills templates. Nothing a sentence means is in an engine. |
| `run_cases.py` | Runs every engine it can find against the cases, says where they differ, and with `--server URL` checks the server accepts every answer. |

A rule:

```json
{"id": "move-steps", "say": "move {thing} {number} {direction}",
 "let": {"axis": ["slot", "direction", 0],
         "value": ["add", ["prop", "thing", ["slot", "direction", 0], 0],
                          ["mul", ["slot", "number"], ["slot", "direction", 1]]]},
 "means": ["set {thing}.{axis} to {value}"]}
```

A game adds its own verbs the same way, in its own file, tried first:
`rosh-godot/game/rules.json` teaches `light the beacon` in three lines.

## Rules everything follows

- Valid Rosh is never read as English: a line starting with a Rosh keyword passes untouched
  (THE-LANGUAGE.md, case `list-add-each`).
- No rule fits: refuse and say so. A client that's online may then send the words to the server as typed.
- The same sentence gives the same Rosh in every engine (`run_cases.py` fails otherwise). Numbers are
  rounded the same way everywhere: `floor(v*100 + 0.5)/100`, two places at most.

## Checked (4 Dec)

Python 42/42, JavaScript 42/42, identical answers. Every answer accepted by a local server. Rosh
Isle's whole demo, in plain English, run against a live room: every goal met. GDScript 42/42 in
Godot 4.7.2, the same answers; Rosh Isle's `--selftest` passes in Godot with every goal said in English.

## For the maintainer to decide

- Accept these as the definition of Plain English (then they sit beside `conformance/cases.json`).
- `kind` as a property (`make a tree called oak` → `set oak.kind to tree`): `shape` only takes the
  six plain shapes. Views draw by `kind` first.
- `longer` means `width`, `wider` means `depth` (`rules.json` says so; easy to change).
- A second `make a tree` makes `tree-1` (the socket did nothing and said nothing).
- Writing rules in Rosh itself, e.g. `rule "light {thing}" means "set {thing}.lit to yes"`, compiled to
  this JSON: proposed, not built.
