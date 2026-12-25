# Rosh for Godot: say what you want, in any game

Three scripts, no dependencies, Godot 4.7. Copy `addons/rosh/` into a game and
its players can change its world by typing plain words. The world lives in a
Rosh room, so a browser, a terminal or another engine looking at the same room
sees the same changes.

| Script | What it does |
|---|---|
| `rosh_client.gd` (`RoshClient`) | The room's websocket: sends Rosh, reports changes, replies and refusals. Knows nothing about drawing. |
| `rosh_world.gd` (`RoshWorld`) | Draws the room's things, and lets the game's own nodes stand in for them. Everything it draws is solid. |
| `rosh_console.gd` (`RoshConsole`) | The line to type into: Enter or / opens it, Esc closes it, Up/Down recall lines. |
| `rosh_rules.gd` (`RoshRules`) | Plain English to Rosh, read from `english.rules.json` (plus a game's own rules): no server needed. |
| `rosh_local.gd` (`RoshLocal`) | A room kept in the game: runs the object statements itself and speaks the same signals as `RoshClient`, so a game plays offline and saves its world as plain Rosh (`room_code()`). |
| `rosh_colors.gd` (`RoshColors`) | The browser's colour table (generated; `tools/colors.py --check` says if it drifts). |

## Adding it to a game (about 20 lines)

```gdscript
var client := RoshClient.new()
var world := RoshWorld.new()
var console := RoshConsole.new()

func _ready():
    add_child(client); add_child(world); add_child(console)
    world.bind(client); console.bind(client)

    # 1. The game's own things answer to words: "make the hut red", "set beacon.lit to yes".
    world.adopt($Hut)
    $Beacon.set_meta("rosh", {"lit": "no"})      # starting properties
    world.adopt($Beacon)                          # its script gets _rosh_changed(record)

    # 2. The game's own art for words people will say: "make a tree" draws this tree.
    world.kinds["tree"] = preload("res://art/tree.tscn")

    # 3. A room: join one, or make a try room seeded with world.seed_code()
    #    (POST {"code": ...} to <server>/world/try; see game/main.gd).
    client.join("ws://127.0.0.1:5001/ws/world/space-try-<code>")
    #    ...or no server at all: the same signals, the room kept here.
    #    var local := RoshLocal.new(); add_child(local); world.bind(local); console.bind(local)
    #    local.start(world.seed_code())

    # 4. Plain English, read here:
    var rules := RoshRules.load_files("res://addons/rosh/english.rules.json", ["res://game/rules.json"])
    console.translate = func(text): return rules.translate(text, world.objects)
```

How a thing is drawn, first match wins: an adopted node with that name; a kind the
game knows, by shape or by name (`tree`, `tree-2`, `trees`, `old_oak_tree`); a plain
shape (cube, sphere, cylinder, cone, plane, torus) sized by `width`, `height`,
`depth` and `size`.

What Rosh does to an adopted node: `x`/`y`/`z` place it, `turn` turns it,
`size` scales it, `color` paints it (no colour gives its own look back; mark a
mesh `rosh_keep_look` to keep it, like a flame), `visible no` hides it and makes
it not solid, `label` puts words above it. Every property, the game's own
included (`lit`, `open`, `mood`), reaches the node's `_rosh_changed(record)`.

## Play builds: amend, save, others play it (draft, P-067)

`rosh_save.gd` (`RoshSave`) lets a game ship what was changed through Rosh with no console, no
server and no English. The save holds statements' results, not words, so loading it is the same
small step in every engine (`rosh-lang/src/rosh_lang/core/save.json`, shared cases in
`save.cases.json`; Python, JS and this file all pass them).

```gdscript
const ADOPTED := {"format": "rosh.adopted/1", "game": "my-game", "version": 1,
    "things": {"hut": ["size", "color", "visible"], "beacon": ["lit"]},
    "properties": {"lit": {"type": "yesno"}}}

# Make mode: after people have typed, keep what changed (and a record of who said what).
var made := RoshSave.make(RoshSave.spec(), ADOPTED, shipped_records, local.objects, record)
# made.left_out names anything that changed but can't be saved (a new thing, an undeclared property).

# Play build: no console. All or nothing: [] means applied; otherwise nothing changed, and why.
var problems := RoshSave.play(world, ADOPTED, FileAccess.get_file_as_string("res://amended.json"))
```

Only adopted things and the properties listed for them can be set, within the bounds in
`save.json`; nothing in a save runs. Checks: `tests/save_play.gd`, `tests/make_then_play.gd`
(English typed in make mode, saved, then a fresh play build looks the same). The three.js
equivalent is `rosh-lang/conformance/save-js/play-three.js`.

## What the game doesn't have to do

Understand Rosh. The server parses, checks permissions and limits, keeps the
history and tells every view. The game sends what the player typed and draws
what comes back.
