"""P-066: python3 rosh-lang/tools/make_actions_cases.py rosh-lang/src/rosh_lang/core/actions.cases.json
(then copy it to rosh-portal/rosh_lang/core/). Writes actions.cases.json. Expectations are written by hand below (EXPECT and
the adversarial list); this script only expands them into full cases."""
import json, sys

LABEL = {"look": "Look", "take": "Take", "open": "Open", "answer": "Enter code", "use": "Use {item}",
         "go": "Go through", "hint": "Hint", "move": "Move", "colour": "Colour", "remove": "Remove"}
SENDS = {"look": "look at {thing}", "take": "take {thing}", "open": "open {thing}",
         "answer": "answer {input} on {thing}", "use": "use {item} on {thing}", "go": "go {thing}",
         "hint": "hint {thing}", "move": "move {thing}", "colour": "set {thing}.color to {input}",
         "remove": "remove {thing}"}
INPUT = {"answer": "text", "colour": "colour"}
BUILD = {"move", "colour", "remove"}


def act(name, thing, item=None, item_label=None, label=None):
    out = {"action": name, "label": label or LABEL[name].replace("{item}", item_label or item or ""),
           "group": "build" if name in BUILD else "play",
           "sends": SENDS[name].replace("{thing}", thing).replace("{item}", item or "")}
    if name in INPUT:
        out["input"] = INPUT[name]
    if item:
        out["item"] = item
    return out


# ---- The escape room (rosh-portal/rooms/escape-room.rosh), public facts only ----
BASE = {
    "back_wall": {"scenery": True, "fixed": True},
    "left_wall": {"scenery": True, "fixed": True},
    "right_wall": {"scenery": True, "fixed": True},
    "still": {"label": "Copper still"},
    "plaque": {"label": "Brass plaque"},
    "cabinet": {"label": "Locked cabinet", "has_answer": True, "hint": "The plaque on the still tells you the year.", "fires_click": True},
    "torch": {"label": "Torch", "visible": False, "hint": "Click the torch in the cabinet to take it.", "fires_click": True, "takes": True},
    "hatch": {"label": "Hatch in the floor", "has_answer": True, "hint": "The casks' letters, oldest year first, make a word.", "fires_click": True},
    "key": {"label": "Brass key", "visible": False, "hint": "Click the key in the hatch to take it.", "fires_click": True, "takes": True},
    "cask_1": {"label": "Cask"}, "cask_2": {"label": "Cask"}, "cask_3": {"label": "Cask"},
    "desk": {"label": "Desk and ledger"},
    "door": {"label": "Locked door", "hint": "Carry the brass key to the door and click the door.", "fires_click": True, "accepts": "key"},
}
# Each state is the one before plus these changes, and what the player carries.
STATES = [
    ("start", {}, []),
    ("cabinet_open", {"cabinet": {"solved": "yes", "label": "Open cabinet"}, "torch": {"visible": True}}, []),
    ("torch_carried", {"cask_1": {"label": "Cask: O, 1871"}, "cask_2": {"label": "Cask: A, 1890"},
                       "cask_3": {"label": "Cask: K, 1903"}}, ["torch"]),
    ("hatch_open", {"hatch": {"solved": "yes", "label": "Open hatch"}, "key": {"visible": True}}, ["torch"]),
    ("key_carried", {}, ["torch", "key"]),
    ("escaped", {"door": {"solved": "yes", "label": "Open door: you escaped"}}, ["torch", "key"]),
]
S = [s[0] for s in STATES]
LOOK = ["look"]
# EXPECT[thing][state] = the menu, by action name ("use:key" = Use, with the key).
EXPECT = {
    "back_wall": {s: [] for s in S}, "left_wall": {s: [] for s in S}, "right_wall": {s: [] for s in S},
    "still": {s: LOOK for s in S}, "plaque": {s: LOOK for s in S},
    "cask_1": {s: LOOK for s in S}, "cask_2": {s: LOOK for s in S}, "cask_3": {s: LOOK for s in S},
    "desk": {s: LOOK for s in S},
    "cabinet": {"start": ["look", "answer", "hint"], **{s: ["look", "open"] for s in S[1:]}},
    "torch": {"start": [], "cabinet_open": ["look", "take", "hint"], **{s: LOOK for s in S[2:]}},
    "hatch": {**{s: ["look", "answer", "hint"] for s in S[:3]}, **{s: ["look", "open"] for s in S[3:]}},
    "key": {**{s: [] for s in S[:3]}, "hatch_open": ["look", "take", "hint"], "key_carried": LOOK, "escaped": LOOK},
    "door": {**{s: ["look", "open", "hint"] for s in S[:4]}, "key_carried": ["look", "use:key", "hint"],
             "escaped": ["look", "open"]},
}
GUEST = {"level": 3, "may": ["build", "edit_record", "change_room_things"]}
OWNER = {"level": 9, "may": ["build", "create_visible", "create_raw", "edit_record", "change_others",
                             "change_room_things", "remove_room_things", "remove_locked", "lock", "appears_as",
                             "room_words", "reset_room", "save_code", "read_code"]}
PLAY_ROOM = {"build_actions": False}


def expand(names, thing, things):
    out = []
    for n in names:
        if n.startswith("use:"):
            item = n[4:]
            out.append(act("use", thing, item, things[item].get("label")))
        else:
            out.append(act(n, thing))
    return out


cases = []
facts = json.loads(json.dumps(BASE))
for state, changes, carried in STATES:
    for name, ch in changes.items():
        facts[name].update(ch)
    for who, player in (("guest", GUEST), ("owner", OWNER)):
        for name in BASE:
            pocket = [{"name": c, "label": facts[c]["label"]} for c in carried]
            cases.append({
                "name": f"escape room, {state}, {who}: {name}",
                "snapshot": {"thing": {"name": name, **facts[name]},
                             "player": {**player, "carrying": pocket}, "room": PLAY_ROOM},
                "expect": expand(EXPECT[name][state], name, facts)})

# The escape room as it is today, before `place.build_actions` exists: build actions show
# by level, so a guest could move the puzzle props (Fable's concern).
start = json.loads(json.dumps(BASE))
for who, player, extra in (("guest", GUEST, ["move", "colour"]), ("owner", OWNER, ["move", "colour", "remove"])):
    for name, play in (("cabinet", ["look", "answer", "hint"]), ("back_wall", []), ("torch", [])):
        # A fixed thing is recoloured or removed, never moved.
        exp = [] if name == "torch" else play + [a for a in extra if not (a == "move" and start[name].get("fixed"))]
        cases.append({"name": f"escape room with build actions on, start, {who}: {name}",
                      "snapshot": {"thing": {"name": name, **start[name]}, "player": {**player, "carrying": []},
                                   "room": {"build_actions": True}},
                      "expect": expand(exp, name, start)})

V = {"level": 3, "may": [], "carrying": []}
def snap(thing, player=None, room=None):
    return {"thing": thing, "player": player or V, "room": room or {}}

ADV = [
    ("a fixed thing stays where it is: no move, the rest stands",
     snap({"name": "wall", "fixed": True}, {"level": 9, "may": ["change_room_things", "remove_room_things"]}),
     [act("look", "wall"), act("colour", "wall"), act("remove", "wall")]),
    ("fixed \"no\" as text is not fixed", snap({"name": "vase", "fixed": "no"}, {"level": 3, "may": ["change_room_things"]}),
     [act("look", "vase"), act("move", "vase"), act("colour", "vase")]),
    ("missing facts: a name alone is lookable", snap({"name": "rock"}), [act("look", "rock")]),
    ("no player and no room given", {"thing": {"name": "rock"}}, [act("look", "rock")]),
    ("a door to another room", snap({"name": "arch", "door_to": "rosh/hall"}), [act("look", "arch"), act("go", "arch")]),
    ("a museum visitor sees move and colour, never remove",
     snap({"name": "vase"}, {"level": 3, "may": ["build", "change_room_things"], "carrying": []}, {"build_actions": True}),
     [act("look", "vase"), act("move", "vase"), act("colour", "vase")]),
    ("build_actions missing means on", snap({"name": "vase"}, {"level": 9, "may": ["change_room_things", "remove_room_things"]}),
     [act("look", "vase"), act("move", "vase"), act("colour", "vase"), act("remove", "vase")]),
    ("visible \"false\" as text hides it", snap({"name": "key", "visible": "false", "takes": True}), []),
    ("visible \"no\" hides it", snap({"name": "key", "visible": "no", "takes": True}), []),
    ("visible \"true\" as text shows it", snap({"name": "key", "visible": "true", "takes": True}),
     [act("look", "key"), act("take", "key")]),
    ("solved \"YES\" counts as solved", snap({"name": "box", "has_answer": True, "solved": "YES", "hint": "h", "fires_click": True}),
     [act("look", "box"), act("open", "box")]),
    ("solved \"no\" is not solved", snap({"name": "box", "has_answer": True, "solved": "no", "hint": "h"}),
     [act("look", "box"), act("answer", "box"), act("hint", "box")]),
    ("has_answer false: no code box", snap({"name": "box", "has_answer": False}), [act("look", "box")]),
    ("an empty hint is no hint", snap({"name": "box", "hint": "  "}), [act("look", "box")]),
    ("a hidden lock shows nothing, not even its code box",
     snap({"name": "safe", "visible": False, "has_answer": True, "hint": "h"}), []),
    ("an answer in the snapshot is refused, never echoed",
     snap({"name": "cabinet", "has_answer": True, "answer": "1887"}), "answer_in_snapshot"),
    ("an empty answer in the snapshot is still refused", snap({"name": "cabinet", "answer": ""}), "answer_in_snapshot"),
    ("a thing with no name is a bad snapshot", snap({"label": "Nameless"}), "bad_snapshot"),
    ("a snapshot that isn't an object", {"thing": "cabinet"}, "bad_snapshot"),
    ("a name with a newline gets no menu", snap({"name": "cab\ninet", "fires_click": True}), []),
    ("a name with a quote gets no menu", snap({"name": "cab\"inet"}), []),
    ("a name with a space gets no menu", snap({"name": "old door"}), []),
    ("a non-ASCII name gets no menu", snap({"name": "café"}), []),
    ("a carried item with a newline in its name is left out",
     snap({"name": "door", "accepts": "key", "fires_click": True},
          {"level": 3, "may": [], "carrying": [{"name": "ke\ny", "label": "Key"}, {"name": "key", "label": "Brass key"}]}),
     [act("look", "door"), act("use", "door", "key", "Brass key")]),
    ("an item's label is text: markup is kept as written, for the page to escape",
     snap({"name": "door", "accepts": "key"},
          {"level": 3, "may": [], "carrying": [{"name": "key", "label": "<img src=x onerror=alert(1)>"}]}),
     [act("look", "door"), act("use", "door", "key", "<img src=x onerror=alert(1)>")]),
    ("newlines in an item's label become spaces",
     snap({"name": "door", "accepts": "key"}, {"level": 3, "may": [], "carrying": [{"name": "key", "label": "Brass\n\nkey"}]}),
     [act("look", "door"), act("use", "door", "key", "Brass key")]),
    ("an item with no label uses its name",
     snap({"name": "door", "accepts": "key"}, {"level": 3, "may": [], "carrying": [{"name": "key"}]}),
     [act("look", "door"), act("use", "door", "key", "key")]),
    ("accepts names two items; both carried, Use for each, by name",
     snap({"name": "crate", "accepts": "key, crowbar"},
          {"level": 3, "may": [], "carrying": [{"name": "key", "label": "Key"}, {"name": "crowbar", "label": "Crowbar"}]}),
     [act("look", "crate"), act("use", "crate", "crowbar", "Crowbar"), act("use", "crate", "key", "Key")]),
    ("accepts as a list", snap({"name": "crate", "accepts": ["crowbar"]},
                              {"level": 3, "may": [], "carrying": [{"name": "crowbar", "label": "Crowbar"}]}),
     [act("look", "crate"), act("use", "crate", "crowbar", "Crowbar")]),
    ("an item that fits what the thing accepts",
     snap({"name": "door", "accepts": "key"}, {"level": 3, "may": [], "carrying": [{"name": "old_key", "label": "Old key", "fits": "key"}]}),
     [act("look", "door"), act("use", "door", "old_key", "Old key")]),
    ("accepts compares without case", snap({"name": "door", "accepts": "Key"}, {"level": 3, "may": [], "carrying": [{"name": "key"}]}),
     [act("look", "door"), act("use", "door", "key", "key")]),
    ("the same item carried twice gives one Use",
     snap({"name": "door", "accepts": "key"}, {"level": 3, "may": [], "carrying": [{"name": "key"}, {"name": "key"}]}),
     [act("look", "door"), act("use", "door", "key", "key")]),
    ("carrying something the thing doesn't accept: no Use, Open stays",
     snap({"name": "door", "accepts": "key", "fires_click": True}, {"level": 3, "may": [], "carrying": [{"name": "torch"}]}),
     [act("look", "door"), act("open", "door")]),
    ("a solved lock offers no Use even with its item",
     snap({"name": "door", "accepts": "key", "solved": "yes"}, {"level": 3, "may": [], "carrying": [{"name": "key"}]}),
     [act("look", "door")]),
    ("scenery gets no play actions", snap({"name": "wall", "scenery": "yes", "fires_click": True, "hint": "h"}), []),
    ("a carried thing offers Look only",
     snap({"name": "key", "takes": True, "fires_click": True, "hint": "h"},
          {"level": 9, "may": ["change_room_things", "remove_room_things"], "carrying": [{"name": "key"}]},
          {"build_actions": True}),
     [act("look", "key")]),
    ("a thing never offers itself to Use on itself",
     snap({"name": "key", "accepts": "key"}, {"level": 3, "may": [], "carrying": [{"name": "key"}]}), [act("look", "key")]),
]
# ---- Layers (Roger, 5 Dec night: the whole interface stack is extendable) ----
# A menu is the spec plus any number of layers, farthest first, each the same shape:
#   {"name": ..., "actions": {<standard play action>: {"label": ...} | null},
#                 "custom":  {<custom action>: {"label": ...} | null}}
# The nearer layer wins; null blocks. `actions` only relabels or blocks the spec's play
# actions (never build ones, never their conditions); `custom` adds or blocks the room's
# own, in their own namespace, so a future standard action can't swallow one (Fable, 5 Dec).
def custom(name, thing, label):
    return {"action": name, "label": label, "group": "play", "sends": f"{name} {thing}",
            "custom": True, "event": f"action_{name}"}

def lay(name=None, actions=None, custom=None):
    out = {} if name is None else {"name": name}
    if actions is not None:
        out["actions"] = actions
    if custom is not None:
        out["custom"] = custom
    return out

CAB = {"name": "cabinet", "label": "Locked cabinet", "has_answer": True, "hint": "h", "fires_click": True}
TORCH = {"name": "torch", "takes": True, "fires_click": True}
KNOCK = {"knock": {"label": "Knock"}}
OWNER9 = {"level": 9, "may": ["change_room_things", "remove_room_things"], "carrying": []}
def lsnap(thing, layers, player=None, room=None):
    s = snap(thing, player, room)
    s["layers"] = layers
    return s

ADV += [
    ("layers: the room adds Knock, and every thing gets it, after the lock's own actions",
     lsnap(CAB, [lay("room", custom=KNOCK)]),
     [act("look", "cabinet"), act("answer", "cabinet"), custom("knock", "cabinet", "Knock"), act("hint", "cabinet")]),
    ("layers: a custom action comes after Go and before Hint",
     lsnap({"name": "arch", "door_to": "a/b", "hint": "h"}, [lay("room", custom=KNOCK)]),
     [act("look", "arch"), act("go", "arch"), custom("knock", "arch", "Knock"), act("hint", "arch")]),
    ("layers: a custom action comes before the build actions",
     lsnap({"name": "box"}, [lay("room", custom=KNOCK)], OWNER9, {"build_actions": True}),
     [act("look", "box"), custom("knock", "box", "Knock"), act("move", "box"), act("colour", "box"), act("remove", "box")]),
    ("layers: the room adds Knock, the thing blocks it",
     lsnap({"name": "cask_1"}, [lay("room", custom=KNOCK), lay("thing", custom={"knock": None})]), [act("look", "cask_1")]),
    ("layers: the thing adds its own action", lsnap({"name": "cabinet"}, [lay("thing", custom={"knock": {"label": "Rap on it"}})]),
     [act("look", "cabinet"), custom("knock", "cabinet", "Rap on it")]),
    ("layers: the room blocks Take everywhere", lsnap(TORCH, [lay("room", actions={"take": None})]), [act("look", "torch")]),
    ("layers: the room blocks Take, the thing brings it back with its own label",
     lsnap(TORCH, [lay("room", actions={"take": None}), lay("thing", actions={"take": {"label": "Lift"}})]),
     [act("look", "torch"), act("take", "torch", label="Lift")]),
    ("layers: the thing blocks Take, the room can't force it back (nearer wins)",
     lsnap(TORCH, [lay("room", actions={"take": {"label": "Grab"}}), lay("thing", actions={"take": None})]), [act("look", "torch")]),
    ("layers: a label can't bring a standard action past its conditions",
     lsnap({"name": "rock"}, [lay("thing", actions={"take": {"label": "Take"}, "answer": {"label": "Code"}})]), [act("look", "rock")]),
    ("layers: Look can be relabelled, nearer wins",
     lsnap({"name": "box"}, [lay("room", actions={"look": {"label": "Examine"}}), lay("thing", actions={"look": {"label": "Peer at"}})]),
     [act("look", "box", label="Peer at")]),
    ("layers: Look can be blocked", lsnap({"name": "box"}, [lay("thing", actions={"look": None})]), []),
    ("layers: an empty implementation layer changes nothing",
     lsnap(CAB, [lay("implementation"), lay("room", actions={}, custom={}), lay("thing")]),
     [act("look", "cabinet"), act("answer", "cabinet"), act("hint", "cabinet")]),
    ("layers: a fourth layer needs no new format (implementation adds, room blocks, category brings back)",
     lsnap({"name": "vase"}, [lay("implementation", custom={"share": {"label": "Share"}}), lay("room", custom={"share": None}),
                              lay("category", custom={"share": {"label": "Show a friend"}}), lay("thing")]),
     [act("look", "vase"), custom("share", "vase", "Show a friend")]),
    ("layers: blocking Enter code brings Open back", lsnap(CAB, [lay("thing", actions={"answer": None})]),
     [act("look", "cabinet"), act("open", "cabinet"), act("hint", "cabinet")]),
    ("layers: a relabel of Use keeps the item",
     lsnap({"name": "door", "accepts": "key"}, [lay("thing", actions={"use": {"label": "Turn {item} in the lock"}})],
           {"level": 3, "may": [], "carrying": [{"name": "key", "label": "Brass key"}]}),
     [act("look", "door"), act("use", "door", "key", label="Turn Brass key in the lock")]),
    ("layers: {item} in any other label is plain text",
     lsnap({"name": "box"}, [lay("thing", actions={"look": {"label": "See {item}"}}, custom={"knock": {"label": "Knock {item}"}})],
           {"level": 3, "may": [], "carrying": [{"name": "key"}]}),
     [act("look", "box", label="See {item}"), custom("knock", "box", "Knock {item}")]),
    ("layers: a label's newlines and tabs become one space",
     lsnap({"name": "box"}, [lay("thing", custom={"knock": {"label": "Knock\n\n \ttwice"}})]),
     [act("look", "box"), custom("knock", "box", "Knock twice")]),
    ("layers: Unicode spaces and line separators count as spaces",
     lsnap({"name": "box"}, [lay("thing", custom={"knock": {"label": "　Knock  twice "}})]),
     [act("look", "box"), custom("knock", "box", "Knock twice")]),
    ("layers: a zero-width no-break space is not a space, and stays",
     lsnap({"name": "box"}, [lay("thing", custom={"knock": {"label": "Kn﻿ock"}})]),
     [act("look", "box"), custom("knock", "box", "Kn﻿ock")]),
    ("layers: a long label is cut to 48 characters",
     lsnap({"name": "box"}, [lay("thing", actions={"look": {"label": "Examine " + "very " * 20 + "closely"}})]),
     [act("look", "box", label=("Examine " + "very " * 20)[:48].rstrip())]),
    ("layers: the cut counts characters (code points), not bytes or UTF-16 units",
     lsnap({"name": "box"}, [lay("thing", custom={"wave": {"label": "\U0001F44B" * 50}, "sip": {"label": "é" * 50}})]),
     [act("look", "box"), custom("sip", "box", "é" * 48), custom("wave", "box", "\U0001F44B" * 48)]),
    ("layers: a custom action shows nothing on a hidden thing",
     lsnap({"name": "key", "visible": False}, [lay("room", custom=KNOCK)]), []),
    ("layers: a custom action is a play action, so scenery has none",
     lsnap({"name": "wall", "scenery": True}, [lay("room", custom=KNOCK)]), []),
    ("layers: a custom action isn't offered on a thing you carry",
     lsnap({"name": "key", "takes": True}, [lay("room", custom=KNOCK)], {"level": 3, "may": [], "carrying": [{"name": "key"}]}),
     [act("look", "key")]),
    ("layers: two custom actions sort by name",
     lsnap({"name": "box"}, [lay("room", custom={"shake": {"label": "Shake"}, "knock": {"label": "Knock"}})]),
     [act("look", "box"), custom("knock", "box", "Knock"), custom("shake", "box", "Shake")]),
    ("layers: blocking a custom action nobody added changes nothing", lsnap({"name": "box"}, [lay("thing", custom={"dance": None})]),
     [act("look", "box")]),
    ("layers: a layer with no name is fine", lsnap({"name": "box"}, [lay(custom=KNOCK)]),
     [act("look", "box"), custom("knock", "box", "Knock")]),
    ("layers: missing layers and an empty list are the same", lsnap({"name": "box"}, []), [act("look", "box")]),
    ("layers: action_ facts on the thing itself are not read (only layers are)",
     snap({"name": "torch", "takes": True, "action_take": "", "custom_knock": "Knock"}), [act("look", "torch"), act("take", "torch")]),
    # Refusals: a layer is refused whole, so it can never half-apply.
    ("layers: a custom action with no label is refused", lsnap({"name": "box"}, [lay("thing", custom={"knock": {}})]), "bad_layer"),
    ("layers: un-blocking needs a label, {} is refused", lsnap(TORCH, [lay("thing", actions={"take": {}})]), "bad_layer"),
    ("layers: an empty label is refused (block with null)",
     lsnap({"name": "box"}, [lay("thing", actions={"look": {"label": " "}})]), "bad_layer"),
    ("layers: a layer can't change conditions",
     lsnap({"name": "box"}, [lay("thing", actions={"look": {"label": "L", "when": ["carried"]}})]), "bad_layer"),
    ("layers: a label that isn't text is refused", lsnap({"name": "box"}, [lay("thing", actions={"look": {"label": 5}})]), "bad_layer"),
    ("layers: a typo in a standard name is refused, not read as a new action",
     lsnap(TORCH, [lay("thing", actions={"tak": None})]), "bad_layer"),
    ("layers: build actions can't be blocked or relabelled (they follow the rules table)",
     lsnap({"name": "box"}, [lay("thing", actions={"remove": None})], OWNER9, {"build_actions": True}), "bad_layer"),
    ("layers: build actions can't be relabelled either",
     lsnap({"name": "box"}, [lay("room", actions={"move": {"label": "Shove"}})]), "bad_layer"),
    ("layers: a custom action can't take a standard action's name",
     lsnap({"name": "box"}, [lay("thing", custom={"look": {"label": "Look"}})]), "bad_layer"),
    ("layers: a custom action can't be named like a Rosh command (destroy)",
     lsnap({"name": "box"}, [lay("thing", custom={"destroy": {"label": "Smash"}})]), "bad_layer"),
    ("layers: ... nor set", lsnap({"name": "box"}, [lay("thing", custom={"set": {"label": "Set"}})]), "bad_layer"),
    ("layers: ... nor send", lsnap({"name": "box"}, [lay("thing", custom={"send": {"label": "Send"}})]), "bad_layer"),
    ("layers: ... nor forget", lsnap({"name": "box"}, [lay("thing", custom={"forget": {"label": "Forget"}})]), "bad_layer"),
    ("layers: ... nor a word players type (drop)", lsnap({"name": "box"}, [lay("thing", custom={"drop": {"label": "Drop"}})]), "bad_layer"),
    ("layers: a custom name with capitals or punctuation is refused",
     lsnap({"name": "box"}, [lay("thing", custom={"Knock!": {"label": "K"}})]), "bad_layer"),
    ("layers: a custom name with digits is refused", lsnap({"name": "box"}, [lay("thing", custom={"knock2": {"label": "K"}})]), "bad_layer"),
    ("layers: a custom name with a newline is refused",
     lsnap({"name": "box"}, [lay("thing", custom={"kno\nck": {"label": "K"}})]), "bad_layer"),
    ("layers: layers must be a list", lsnap({"name": "box"}, {"room": KNOCK}), "bad_layer"),
    ("layers: a layer must be an object", lsnap({"name": "box"}, ["knock"]), "bad_layer"),
    ("layers: a layer's actions must be an object", lsnap({"name": "box"}, [{"actions": ["knock"]}]), "bad_layer"),
    ("layers: a layer with an unknown field is refused", lsnap({"name": "box"}, [{"actions": {}, "colour": "red"}]), "bad_layer"),
    ("layers: a layer's name must be text", lsnap({"name": "box"}, [{"name": 7}]), "bad_layer"),
    # Which refusal comes first, so every language gives the same one.
    ("precedence: a bad layer is refused even on a hidden thing",
     lsnap({"name": "key", "visible": False}, [lay("thing", custom={"Bad": {"label": "x"}})]), "bad_layer"),
    ("precedence: a bad layer is refused even on a thing with an unaddressable name",
     lsnap({"name": "old door"}, [lay("thing", custom={"Bad": {"label": "x"}})]), "bad_layer"),
    ("precedence: an answer is refused before a bad layer",
     lsnap({"name": "cabinet", "answer": "1887"}, ["bad"]), "answer_in_snapshot"),
    ("precedence: a missing thing is refused before anything else", {"layers": ["bad"]}, "bad_snapshot"),
]

for name, s, exp in ADV:
    case = {"name": name, "snapshot": s}
    if isinstance(exp, str):
        case["expect_error"] = exp
    else:
        case["expect"] = exp
    cases.append(case)

# ---- A layer from facts: `set cabinet.action_open to "Try the handle"`, a room's
# `action_*` facts, or what `add action` / `block action` write (empty text = blocked).
LAYER_CASES = [
    ("a relabel", {"label": "Locked cabinet", "action_open": "Try the handle"},
     {"actions": {"open": {"label": "Try the handle"}}, "custom": {}}),
    ("empty text blocks", {"action_take": "", "action_hint": "  ", "custom_knock": ""},
     {"actions": {"take": None, "hint": None}, "custom": {"knock": None}}),
    ("a custom action", {"custom_knock": "Knock"}, {"actions": {}, "custom": {"knock": {"label": "Knock"}}}),
    ("facts that aren't text are left out", {"action_look": 5, "action_take": True, "action_open": None, "custom_knock": 1},
     {"actions": {}, "custom": {}}),
    ("names no layer can hold are left out (typos, build actions, Rosh commands, bad names)",
     {"action_tak": "T", "action_remove": "", "action_move": "Shove", "custom_look": "L", "custom_destroy": "D",
      "custom_Knock": "K", "custom_": "x", "custom_kno-ck": "K", "custom_a\nb": "K", "action_": "x"},
     {"actions": {}, "custom": {}}),
    ("no action facts", {"label": "Box", "solved": "yes"}, {"actions": {}, "custom": {}}),
    ("not an object", "cabinet", {"actions": {}, "custom": {}}),
]

doc = {"format": "rosh.actions.cases/1", "spec": "rosh.actions/1",
       "about": "Shared cases for actions_for(spec, snapshot): every implementation must give exactly "
                "`expect` (or refuse with `expect_error`) for each snapshot. The first cases are the escape "
                "room (rosh-portal/rooms/escape-room.rosh), every thing in each state, for a guest and the "
                "owner, as a play room (build actions off). P-066, written before the code (5 Dec 2026). "
                "layer_cases check layer_from_facts(spec, facts) the same way.",
       "cases": cases}
lines = ['{', f'  "format": {json.dumps(doc["format"])},', f'  "spec": {json.dumps(doc["spec"])},',
         f'  "about": {json.dumps(doc["about"])},', '  "cases": [']
lines.append(",\n".join("    " + json.dumps(c, ensure_ascii=False) for c in cases))
lines += ['  ],', '  "layer_cases": [']
lines.append(",\n".join("    " + json.dumps({"name": n, "facts": f, "expect": e}, ensure_ascii=False)
                         for n, f, e in LAYER_CASES))
lines += ['  ]', '}']
open(sys.argv[1], "w").write("\n".join(lines) + "\n")
print(len(cases), "cases")
