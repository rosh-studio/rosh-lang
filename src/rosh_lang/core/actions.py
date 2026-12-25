"""What you can do with a thing, as data (P-066, rosh.actions/1).

`actions.json` beside this file says what the standard actions are and when
each applies; `actions_for(spec, snapshot)` reads it for one thing and gives
its menu. Every language implements that one function (and
`layer_from_facts`), and `actions.cases.json` checks they agree.

A menu is the spec plus any number of layers on top (an implementation, the
room, the thing; more later, with no new format), and the nearer layer wins.
A layer relabels or blocks the spec's play actions, and adds or blocks the
room's own custom actions, which have a namespace of their own.

The spec's conditions read facts only, never rule bodies. The two facts that a
rule implies, `takes` and `accepts`, are written by `apply_derived_facts` when
a room's code is run (on save and on load), and only in the plain cases: an
author who wants more says so with `set torch.takes to true`.

Pure: no I/O beyond reading `actions.json` once, no framework types.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from .model import CarryStatement, IfStatement

__all__ = ["SPEC", "ActionsError", "check_spec", "actions_for", "layer_from_facts", "derived_facts",
           "apply_derived_facts"]


class ActionsError(ValueError):
    """A snapshot, layer or spec that can't be read. `code` is the same in every language."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


_SPEC_FIELDS = {"format", "about", "name_pattern", "label_max", "input_max", "whitespace", "layer_facts",
                "custom_name_pattern", "custom", "reserved", "room_defaults", "menu_when", "groups", "actions",
                "labels", "conditions"}
_ACTION_FIELDS = {"order", "group", "when", "unless", "for_each", "input", "sends"}
_CONDITION_RE = re.compile(r"(not:)*(has:[A-Za-z_][A-Za-z0-9_]*|hidden|carried|accepts:\{item\}|may:[a-z_]+|room:[a-z_]+)")
_FALSE_WORDS = {"", "false", "no", "off", "none", "0"}
_LAYER_FACTS = {"actions": "action_{action}", "custom": "custom_{action}"}
_CUSTOM = {"sends": "{action} {thing}", "event": "action_{action}"}


def _bad(message: str) -> ActionsError:
    return ActionsError("bad_spec", message)


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _conditions(value: Any, where: str, spec: Mapping[str, Any], *, item: bool = False) -> None:
    if not isinstance(value, list):
        raise _bad(f"{where} must be a list of conditions")
    for condition in value:
        if not isinstance(condition, str) or not _CONDITION_RE.fullmatch(condition):
            raise _bad(f"{where}: unknown condition {condition!r}")
        bare = re.sub(r"^(?:not:)+", "", condition)
        if bare == "accepts:{item}" and not item:
            raise _bad(f"{where}: accepts:{{item}} needs for_each")
        if bare.startswith("room:") and bare[5:] not in spec["room_defaults"]:
            raise _bad(f"{where}: no room setting {bare[5:]!r} in room_defaults")


def check_spec(spec: Any) -> dict:
    """The spec, if it is rosh.actions/1 exactly; ActionsError("bad_spec") if not.
    Mirrors actions.schema.json, plus the checks a schema can't say."""
    if not isinstance(spec, dict) or spec.get("format") != "rosh.actions/1":
        raise _bad("not rosh.actions/1")
    if set(spec) - _SPEC_FIELDS or _SPEC_FIELDS - {"about"} - set(spec):
        raise _bad(f"fields must be {sorted(_SPEC_FIELDS)}")
    if spec["layer_facts"] != _LAYER_FACTS:
        raise _bad(f"layer_facts must be {_LAYER_FACTS}")
    for key in ("label_max", "input_max"):
        if not _whole(spec[key]) or spec[key] < 1:
            raise _bad(f"{key} must be a whole number above 0")
    for key in ("name_pattern", "custom_name_pattern", "whitespace"):
        if not isinstance(spec[key], str):
            raise _bad(f"{key} must be a regular expression")
        re.compile(spec[key])
    if not isinstance(spec["room_defaults"], dict) or not all(isinstance(v, bool) for v in spec["room_defaults"].values()):
        raise _bad("room_defaults must give true or false")
    reserved = spec["reserved"]
    if not isinstance(reserved, list) or not all(isinstance(r, str) and re.fullmatch(r"[a-z]+", r) for r in reserved) \
            or len(set(reserved)) != len(reserved):
        raise _bad("reserved must be a list of different lowercase words")
    custom = spec["custom"]
    if not isinstance(custom, dict) or set(custom) != {"order", "when", *_CUSTOM} or not _whole(custom["order"]) \
            or any(custom[k] != v for k, v in _CUSTOM.items()):
        raise _bad(f"custom holds order, when, and {_CUSTOM}")
    _conditions(custom["when"], "custom", spec)
    _conditions(spec["menu_when"], "menu_when", spec)
    if not isinstance(spec["groups"], dict) or set(spec["groups"]) != {"play", "build"}:
        raise _bad("groups must be play and build")
    for name, group in spec["groups"].items():
        if not isinstance(group, dict) or set(group) != {"when"}:
            raise _bad(f"group {name} holds when only")
        _conditions(group["when"], f"group {name}", spec)
    actions = spec["actions"]
    if not isinstance(actions, dict) or not actions:
        raise _bad("actions must name at least one action")
    for name, action in actions.items():
        if not re.fullmatch(r"[a-z][a-z_]*", name) or not isinstance(action, dict):
            raise _bad(f"bad action {name!r}")
        if set(action) - _ACTION_FIELDS or not {"order", "when", "sends"} <= set(action):
            raise _bad(f"action {name}: fields must be among {sorted(_ACTION_FIELDS)}")
        if not _whole(action["order"]):
            raise _bad(f"action {name}: order must be a whole number")
        if action.get("group", "play") not in ("play", "build"):
            raise _bad(f"action {name}: group must be play or build")
        if action.get("for_each", "carried") != "carried":
            raise _bad(f"action {name}: for_each can only be carried")
        if action.get("input", "text") not in ("text", "colour"):
            raise _bad(f"action {name}: input must be text or colour")
        _conditions(action["when"], f"action {name}", spec, item="for_each" in action)
        sends = action["sends"]
        if not isinstance(sends, str) or not sends:
            raise _bad(f"action {name}: sends must be text")
        holes = set(re.findall(r"\{([^}]*)\}", sends))
        allowed = {"thing"} | ({"item"} if "for_each" in action else set()) | ({"input"} if "input" in action else set())
        if holes - allowed:
            raise _bad(f"action {name}: sends can't use {sorted(holes - allowed)}")
        unless = action.get("unless", [])
        if not isinstance(unless, list):
            raise _bad(f"action {name}: unless must be a list")
        for other in unless:
            if other not in actions or other == name or "unless" in actions[other]:
                raise _bad(f"action {name}: unless {other!r} must be another action with no unless")
    labels = spec["labels"]
    if not isinstance(labels, dict) or not isinstance(labels.get("en"), dict) or set(labels["en"]) != set(actions):
        raise _bad("labels.en must label every action, and nothing else")
    for table in labels.values():
        if not isinstance(table, dict) or set(table) - set(actions) \
                or not all(isinstance(v, str) and v for v in table.values()):
            raise _bad("each label table labels actions with text")
    return spec


SPEC: dict = check_spec(json.loads(Path(__file__).with_name("actions.json").read_text(encoding="utf-8")))


def _true(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return bool(value)
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() not in _FALSE_WORDS
    return bool(value)


def _names(value: Any) -> set[str]:
    """`accepts` as written by hand ("key, crowbar") or as a list."""
    parts = value if isinstance(value, list) else str(value or "").split(",")
    return {str(p).strip().lower() for p in parts if str(p).strip()}


def _label(spec: Mapping[str, Any], text: str) -> str:
    """Runs of the spec's whitespace become one space, then the cut, by characters."""
    return re.sub(spec["whitespace"], " ", text).strip(" ")[:spec["label_max"]].rstrip(" ")


def _play_actions(spec: Mapping[str, Any]) -> set[str]:
    return {n for n, a in spec["actions"].items() if a.get("group", "play") == "play"}


def _custom_name_ok(spec: Mapping[str, Any], name: Any) -> bool:
    return isinstance(name, str) and bool(re.fullmatch(spec["custom_name_pattern"], name)) \
        and name not in spec["actions"] and name not in spec["reserved"]


def _read_layers(spec: Mapping[str, Any], layers: Any) -> list[dict[str, dict[str, Optional[str]]]]:
    """Each layer as {"actions": {name: label or None}, "custom": {...}}, refused whole
    (ActionsError("bad_layer")) if anything in it can't be read: a layer that
    half-applied would be a third reading of it."""
    if layers is None:
        return []
    if not isinstance(layers, list):
        raise ActionsError("bad_layer", "layers must be a list")
    play = _play_actions(spec)
    out = []
    for layer in layers:
        if not isinstance(layer, Mapping) or set(layer) - {"name", "actions", "custom"} \
                or not isinstance(layer.get("name", ""), str):
            raise ActionsError("bad_layer", "a layer is {name, actions, custom}")
        read: dict[str, dict[str, Optional[str]]] = {}
        for part, name_ok in (("actions", lambda n: n in play), ("custom", lambda n: _custom_name_ok(spec, n))):
            entries = layer.get(part, {})
            if not isinstance(entries, Mapping):
                raise ActionsError("bad_layer", f"a layer's {part} must be an object")
            read[part] = {}
            for name, entry in entries.items():
                if not name_ok(name):
                    raise ActionsError("bad_layer", f"a layer's {part} can't name {name!r}")
                if entry is None:
                    read[part][name] = None
                elif isinstance(entry, Mapping) and set(entry) == {"label"} and isinstance(entry["label"], str) \
                        and _label(spec, entry["label"]):
                    read[part][name] = entry["label"]
                else:
                    raise ActionsError("bad_layer", f"{name}: give a label, or null to block it")
        out.append(read)
    return out


def actions_for(spec: Mapping[str, Any], snapshot: Mapping[str, Any], language: str = "en") -> list[dict]:
    """The menu for one thing, from `snapshot`:

        {"thing":  {"name": ..., <its public facts>},
         "player": {"level": 3, "may": [<rule actions it passes for this thing>],
                    "carrying": [{"name": ..., "label": ..., "fits": ...}]},
         "room":   {"build_actions": false},
         "layers": [{"name": "room", "actions": {"take": null}, "custom": {"knock": {"label": "Knock"}}}, ...]}

    The server works out `may` (the rules table and who made the thing) and
    takes every answer out first: a snapshot with one is refused. Refusals, in
    this order: bad_snapshot (no thing), answer_in_snapshot, bad_snapshot,
    bad_layer. Then a thing whose name can't be written, or that is hidden,
    gets an empty menu.
    """
    if not isinstance(snapshot, Mapping) or not isinstance(snapshot.get("thing"), Mapping):
        raise ActionsError("bad_snapshot", "a snapshot needs a thing")
    thing = snapshot["thing"]
    if "answer" in thing:
        raise ActionsError("answer_in_snapshot", "a snapshot must never carry an answer")
    name = thing.get("name")
    player = snapshot.get("player") or {}
    room = snapshot.get("room") or {}
    if not isinstance(name, str) or not isinstance(player, Mapping) or not isinstance(room, Mapping):
        raise ActionsError("bad_snapshot", "the thing needs a name; player and room must be objects")
    layers = _read_layers(spec, snapshot.get("layers"))
    pattern = re.compile(spec["name_pattern"])
    if not pattern.fullmatch(name):
        return []
    may = {str(m) for m in player.get("may") or []}
    items: dict[str, dict] = {}
    for item in player.get("carrying") or []:
        if isinstance(item, Mapping) and isinstance(item.get("name"), str) and pattern.fullmatch(item["name"]):
            items.setdefault(item["name"], dict(item))
    accepts = _names(thing.get("accepts"))

    def holds(condition: str, item: Optional[dict] = None) -> bool:
        if condition.startswith("not:"):
            return not holds(condition[4:], item)
        kind, _, arg = condition.partition(":")
        if kind == "has":
            return _true(thing.get(arg))
        if condition == "hidden":
            return "visible" in thing and not _true(thing["visible"])
        if condition == "carried":
            return name in items
        if condition == "accepts:{item}":
            fits = str(item.get("fits") or "").strip().lower()
            return item["name"].lower() in accepts or bool(fits and fits in accepts)
        if kind == "may":
            return arg in may
        if kind == "room":
            return _true(room.get(arg, spec["room_defaults"][arg]))
        raise ActionsError("bad_spec", f"unknown condition {condition!r}")

    def all_hold(conditions: Iterable[str], item: Optional[dict] = None) -> bool:
        return all(holds(c, item) for c in conditions)

    if not all_hold(spec["menu_when"]):
        return []
    said: dict[str, Optional[str]] = {}      # standard play actions: a label, or None (blocked)
    own: dict[str, Optional[str]] = {}       # custom actions, the same
    for layer in layers:
        said.update(layer["actions"])
        own.update(layer["custom"])
    labels = {**spec["labels"]["en"], **(spec["labels"].get(language) or {})}
    every = [(a["order"], n, a, False) for n, a in spec["actions"].items()]
    every += [(spec["custom"]["order"], n, spec["custom"], True) for n, label in own.items() if label is not None]
    chosen: list[tuple[str, dict, bool, Optional[dict]]] = []
    for _order, action_name, action, is_custom in sorted(every, key=lambda row: (row[0], row[1])):
        if not all_hold(spec["groups"][action.get("group", "play")]["when"]):
            continue
        if not is_custom and action_name in said and said[action_name] is None:
            continue    # a layer blocked it
        if "for_each" in action:
            for item_name in sorted(items):
                if item_name != name and all_hold(action["when"], items[item_name]):
                    chosen.append((action_name, action, is_custom, items[item_name]))
        elif all_hold(action["when"]):
            chosen.append((action_name, action, is_custom, None))
    present = {a for a, _, custom, _ in chosen if not custom}
    menu = []
    for action_name, action, is_custom, item in chosen:
        if present & set(action.get("unless", [])):
            continue
        label = (own if is_custom else said).get(action_name) or labels.get(action_name, action_name)
        sends = action["sends"].replace("{action}", action_name).replace("{thing}", name)
        if item is not None:
            label = label.replace("{item}", str(item.get("label") or item["name"]))
            sends = sends.replace("{item}", item["name"])
        entry = {"action": action_name, "label": _label(spec, label), "group": action.get("group", "play"),
                 "sends": sends}
        if "input" in action:
            entry["input"] = action["input"]
        if item is not None:
            entry["item"] = item["name"]
        if is_custom:
            entry["custom"] = True
            entry["event"] = action["event"].replace("{action}", action_name)
        menu.append(entry)
    return menu


def layer_from_facts(spec: Mapping[str, Any], facts: Any) -> dict:
    """A thing's or a room's layer from its facts: `action_<play action>` relabels
    or blocks a standard one, `custom_<name>` adds or blocks its own; text labels
    it, empty text blocks it. Anything a layer couldn't hold is left out, so a
    fact nobody checked can't break the menu."""
    play = _play_actions(spec)
    layer: dict[str, dict[str, Optional[dict]]] = {"actions": {}, "custom": {}}
    for key, value in (facts.items() if isinstance(facts, Mapping) else ()):
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        for part, ok in (("actions", lambda n: n in play), ("custom", lambda n: _custom_name_ok(spec, n))):
            prefix = spec["layer_facts"][part].replace("{action}", "")
            if key.startswith(prefix) and ok(key[len(prefix):]):
                layer[part][key[len(prefix):]] = {"label": value} if _label(spec, value) else None
    return layer


# ---- Facts a room's plain rules imply, written when its code is run ----

_CARRYING_RE = re.compile(r"""carrying (["']?)([A-Za-z0-9_][A-Za-z0-9_-]*)\1""", re.I)


def _carrying_tests(body: Iterable[Any]) -> list[str]:
    found = []
    for stmt in body:
        if isinstance(stmt, IfStatement):
            test = _CARRYING_RE.fullmatch(stmt.condition.strip())
            if test:
                found.append(test.group(2))
            found += _carrying_tests(stmt.then_body) + _carrying_tests(stmt.else_body)
    return found


def derived_facts(handlers: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """`takes` and `accepts` for the things in `state`, from their click rules
    (`handlers`: event -> list of bodies, as a runtime keeps them).

    Only the plain cases, so a button never promises what a rule may not do:
      * takes: the thing's one click rule starts with `carry <the thing>`;
      * accepts <item>: its click rule tests `if carrying <item>` (not
        `if not carrying`), at any depth; and a door's `needs` is accepted too.
    """
    facts: dict[str, dict[str, Any]] = {}
    for name, record in state.items():
        if not isinstance(record, dict) or name.startswith("_"):
            continue
        bodies = list(handlers.get(f"click_{name}") or [])
        found: dict[str, Any] = {}
        if len(bodies) == 1 and bodies[0] and isinstance(bodies[0][0], CarryStatement) \
                and bodies[0][0].name == name:
            found["takes"] = True
        accepts = [a for body in bodies for a in _carrying_tests(body)]
        if str(record.get("needs") or "").strip():
            accepts.append(str(record["needs"]).strip())
        if accepts:
            found["accepts"] = ", ".join(dict.fromkeys(accepts))
        if found:
            facts[name] = found
    return facts


def apply_derived_facts(handlers: Mapping[str, Any], state: dict) -> dict[str, dict[str, Any]]:
    """Write `derived_facts` onto the things in `state`, except where the room's
    author already set that fact: theirs wins, even `false`. Returns what was written."""
    written: dict[str, dict[str, Any]] = {}
    for name, found in derived_facts(handlers, state).items():
        for key, value in found.items():
            if key not in state[name]:
                state[name][key] = value
                written.setdefault(name, {})[key] = value
    return written
