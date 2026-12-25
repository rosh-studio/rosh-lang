"""P-066 step 1: the standard actions on a thing, from one spec (rosh.actions/1).

The cases file is the contract every language must pass; this file runs it for
Python, checks the spec refuses what it should, and checks that rosh-lang
writes `takes` and `accepts` from a room's plain rules.
"""

from __future__ import annotations

import copy
import json
import random
import re
from pathlib import Path

import pytest

from rosh_lang.core import actions
from rosh_lang.core.actions import (SPEC, ActionsError, actions_for, apply_derived_facts, check_spec, derived_facts,
                                    layer_from_facts)
from rosh_lang.core.parser import parse_string
from rosh_lang.core.runtime import Runtime

CORE = Path(actions.__file__).parent
CASES = json.loads((CORE / "actions.cases.json").read_text(encoding="utf-8"))
SCHEMA = json.loads((CORE / "actions.schema.json").read_text(encoding="utf-8"))
_PORTAL_ROOM = Path(__file__).resolve().parents[2] / "rosh-portal" / "rooms" / "escape-room.rosh"


@pytest.mark.parametrize("case", CASES["cases"], ids=[c["name"] for c in CASES["cases"]])
def test_case(case):
    if "expect_error" in case:
        with pytest.raises(ActionsError) as refused:
            actions_for(SPEC, case["snapshot"])
        assert refused.value.code == case["expect_error"]
    else:
        assert actions_for(SPEC, case["snapshot"]) == case["expect"]


@pytest.mark.parametrize("case", CASES["layer_cases"], ids=[c["name"] for c in CASES["layer_cases"]])
def test_layer_case(case):
    assert layer_from_facts(SPEC, case["facts"]) == case["expect"]


def test_a_things_facts_as_its_layer_give_its_menu():
    room = {"custom_knock": "Knock", "action_take": ""}
    thing = {"name": "cabinet", "fires_click": True, "action_open": "Try the handle", "custom_knock": "Rap"}
    menu = actions_for(SPEC, {"thing": thing, "layers": [layer_from_facts(SPEC, room), layer_from_facts(SPEC, thing)]})
    assert [(m["action"], m["label"], m["sends"], m.get("event")) for m in menu] == [
        ("look", "Look", "look at cabinet", None), ("open", "Try the handle", "open cabinet", None),
        ("knock", "Rap", "knock cabinet", "action_knock")]


def test_reserved_names_hold_every_rosh_statement_and_command():
    """A custom action reads as `<name> <thing>`; named like a statement (`destroy
    cabinet`) it would be a real line (Fable, 5 Dec). So every keyword the parser
    knows, and every standard action, is out of bounds."""
    import inspect
    from rosh_lang.core import parser
    keywords = set(re.findall(r'^\s+"([a-z]+)": _parse_', inspect.getsource(parser), re.M))
    assert {"set", "destroy", "send", "add", "remove", "forget"} <= keywords
    assert keywords <= set(SPEC["reserved"]), sorted(keywords - set(SPEC["reserved"]))
    for name in list(keywords) + list(SPEC["actions"]):
        assert not actions._custom_name_ok(SPEC, name)


def test_cases_name_the_spec_and_cover_the_escape_room():
    assert CASES["format"] == "rosh.actions.cases/1" and CASES["spec"] == SPEC["format"]
    names = [c["name"] for c in CASES["cases"]]
    assert len(names) == len(set(names))
    for state in ("start", "cabinet_open", "torch_carried", "hatch_open", "key_carried", "escaped"):
        for who in ("guest", "owner"):
            assert sum(n.startswith(f"escape room, {state}, {who}: ") for n in names) == 14


def test_schema_and_checker_agree_on_the_fields():
    assert SCHEMA["properties"]["format"]["const"] == SPEC["format"]
    assert set(SCHEMA["properties"]) == actions._SPEC_FIELDS
    assert set(SCHEMA["required"]) == actions._SPEC_FIELDS - {"about"}
    assert set(SCHEMA["$defs"]["action"]["properties"]) == actions._ACTION_FIELDS
    assert SCHEMA["$defs"]["condition"]["pattern"].strip("^$") == actions._CONDITION_RE.pattern


@pytest.mark.parametrize("change, why", [
    (lambda s: s.update(format="rosh.actions/2"), "another version"),
    (lambda s: s.update(colour_scheme="dark"), "an unknown field"),
    (lambda s: s["actions"]["take"]["when"].append("has_rule:click"), "an unknown condition"),
    (lambda s: s["actions"]["take"]["when"].append("accepts:{item}"), "accepts outside for_each"),
    (lambda s: s["actions"]["move"]["when"].append("room:physics"), "a room setting with no default"),
    (lambda s: s["actions"]["look"].update(shortcut="l"), "an unknown action field"),
    (lambda s: s["actions"]["look"].update(sends="look at {item}"), "a hole the action can't fill"),
    (lambda s: s["actions"]["answer"].update(unless=["open"]), "an unless chain"),
    (lambda s: s["actions"]["open"].update(unless=["dance"]), "unless names no action"),
    (lambda s: s["actions"]["look"].update(group="admin"), "an unknown group"),
    (lambda s: s["actions"]["use"].update(for_each="everyone"), "an unknown for_each"),
    (lambda s: s["labels"]["en"].pop("look"), "an unlabelled action"),
    (lambda s: s["actions"]["look"].update(order=True), "order that isn't a number"),
    (lambda s: s["custom"].update(sends="{thing}"), "custom sends that isn't {action} {thing}"),
    (lambda s: s["custom"].update(event="{action}_{thing}"), "custom event that isn't action_{action}"),
    (lambda s: s["reserved"].append("Set"), "a reserved word with capitals"),
    (lambda s: s["reserved"].append("set"), "a reserved word twice"),
    (lambda s: s.update(layer_facts={"actions": "do_{action}", "custom": "custom_{action}"}), "other layer facts"),
    (lambda s: s["custom"]["when"].append("accepts:{item}"), "custom with an item condition"),
    (lambda s: s.pop("custom"), "no custom"),
])
def test_spec_refuses(change, why):
    spec = copy.deepcopy(SPEC)
    change(spec)
    with pytest.raises(ActionsError) as refused:
        check_spec(spec)
    assert refused.value.code == "bad_spec", why


# ---- Properties, over random snapshots ----

_FACTS = {"visible": [True, False, "false", "yes", None], "has_answer": [True, False], "solved": ["yes", "no", None],
          "hint": ["h", ""], "fires_click": [True], "takes": [True, "no"], "accepts": ["key", "key, rope", ""],
          "door_to": ["a/b", ""], "scenery": [True, False], "label": ["X", "<b>x</b>"]}
_LAYER = [{}, {"custom": {"knock": {"label": "Knock"}}}, {"actions": {"take": None}}, {"actions": {"take": {"label": "Lift"}}},
          {"custom": {"knock": None}}, {"actions": {"open": {"label": "Pull"}}}, {"actions": {"answer": None}}]
_MAY = ["change_room_things", "remove_room_things", "build"]


def _random_snapshot(rng):
    thing = {"name": rng.choice(["box", "key", "rope", "door"])}
    for fact, values in _FACTS.items():
        if rng.random() < 0.5:
            thing[fact] = rng.choice(values)
    carrying = [{"name": n, "label": n.title()} for n in rng.sample(["key", "rope", "lamp"], rng.randint(0, 3))]
    return {"thing": thing, "player": {"level": rng.choice([0, 3, 9]), "may": rng.sample(_MAY, rng.randint(0, 3)),
                                       "carrying": carrying},
            "room": {"build_actions": rng.choice([True, False])},
            "layers": [rng.choice(_LAYER) for _ in range(rng.randint(0, 3))]}


def test_properties_hold_for_random_snapshots():
    rng = random.Random(66)
    for _ in range(3000):
        snap = _random_snapshot(rng)
        thing, may = snap["thing"], set(snap["player"]["may"])
        menu = actions_for(SPEC, snap)
        names = [m["action"] for m in menu]
        hidden = "visible" in thing and not actions._true(thing["visible"])
        if hidden:
            assert menu == []
        said, own = {}, {}
        for layer in snap["layers"]:
            said.update(layer.get("actions", {}))
            own.update(layer.get("custom", {}))
        assert not any((own if m.get("custom") else said).get(m["action"], 1) is None for m in menu)   # nearer block wins
        if "take" in names:
            assert actions._true(thing.get("takes"))      # a layer never forces a standard action
        if "answer" in names:
            assert actions._true(thing.get("has_answer"))
        for m in menu:
            assert "\n" not in m["label"] and "\n" not in m["sends"] and len(m["label"]) <= SPEC["label_max"]
            if m["group"] == "build":
                assert snap["room"]["build_actions"]
                assert SPEC["actions"][m["action"]]["when"][0].removeprefix("may:") in may
        assert not ("open" in names and ({"answer", "use"} & set(names)))
        order_of = lambda a: SPEC["actions"][a]["order"] if a in SPEC["actions"] else SPEC["custom"]["order"]
        orders = [(order_of(m["action"]), m["action"], m.get("item", "")) for m in menu]
        assert orders == sorted(orders)
        assert actions_for(SPEC, copy.deepcopy(snap)) == menu    # pure: same in, same out


def test_the_snapshot_is_not_changed():
    snap = CASES["cases"][0]["snapshot"]
    before = json.dumps(snap, sort_keys=True)
    actions_for(SPEC, snap)
    assert json.dumps(snap, sort_keys=True) == before


# ---- takes and accepts, from a room's plain rules ----

def _runtime(code: str) -> Runtime:
    runtime = Runtime()
    runtime.run(parse_string(code))
    return runtime


@pytest.mark.skipif(not _PORTAL_ROOM.exists(), reason="the escape room lives with rosh.cloud, not in this repo")
def test_the_escape_room_rules_give_its_facts():
    runtime = _runtime(_PORTAL_ROOM.read_text(encoding="utf-8"))
    assert derived_facts(runtime.handlers, runtime.state) == {
        "torch": {"takes": True}, "key": {"takes": True}, "door": {"accepts": "key"}}


@pytest.mark.parametrize("code, expected", [
    ("create object lamp\nwhen click_lamp\n  carry lamp\nend", {"lamp": {"takes": True}}),
    # Not the plain case: no guessed Take.
    ("create object lamp\nwhen click_lamp\n  say \"hot\"\n  carry lamp\nend", {}),
    ("create object lamp\ncreate object oil\nwhen click_lamp\n  carry oil\nend", {}),
    ("create object lamp\nwhen click_lamp\n  if lamp.lit == \"yes\"\n    carry lamp\n  end\nend", {}),
    ("create object gate\nwhen click_gate\n  if not carrying key\n    say \"no\"\n  end\nend", {}),
    ("create object gate\nwhen click_gate\n  if carrying \"rope\"\n    say \"yes\"\n  end\nend", {"gate": {"accepts": "rope"}}),
    ("create object gate\nset gate.door_to to \"a/b\"\nset gate.needs to \"key\"", {"gate": {"accepts": "key"}}),
    ("create object gate\nwhen click_other\n  carry gate\nend", {}),
])
def test_derived_facts_only_in_the_plain_case(code, expected):
    runtime = _runtime(code)
    assert derived_facts(runtime.handlers, runtime.state) == expected


def test_an_authors_own_fact_wins():
    runtime = _runtime("create object lamp\nset lamp.takes to false\nwhen click_lamp\n  carry lamp\nend\n"
                       "create object gate\nwhen click_gate\n  if carrying key\n    say \"ok\"\n  end\nend")
    written = apply_derived_facts(runtime.handlers, runtime.state)
    assert written == {"gate": {"accepts": "key"}}
    assert runtime.state["lamp"]["takes"] is False and runtime.state["gate"]["accepts"] == "key"


@pytest.mark.skipif(not _PORTAL_ROOM.exists(), reason="the escape room lives with rosh.cloud, not in this repo")
def test_the_escape_room_menus_follow_from_its_own_code():
    """The cases' facts aren't made up: the room's code, run, gives the same menu."""
    runtime = _runtime(_PORTAL_ROOM.read_text(encoding="utf-8"))
    apply_derived_facts(runtime.handlers, runtime.state)
    for name, handlers in (("door", "click_door"), ("torch", "click_torch")):
        assert handlers in runtime.handlers
    door = {"name": "door", "fires_click": True, **{k: v for k, v in runtime.state["door"].items()
                                                    if k in ("hint", "accepts", "label")}}
    menu = actions_for(SPEC, {"thing": door, "player": {"carrying": [{"name": "key", "label": "Brass key"}]}})
    assert [m["label"] for m in menu] == ["Look", "Use Brass key", "Hint"]


# ---- The JavaScript copy: the same cases, and the same menus as Python at random ----

_NODE = __import__("shutil").which("node")
_JS = Path(__file__).resolve().parents[1] / "conformance" / "actions-js"


@pytest.mark.skipif(not _NODE, reason="node isn't installed")
def test_javascript_passes_every_case():
    import subprocess
    done = subprocess.run([_NODE, str(_JS / "run.mjs")], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]


@pytest.mark.skipif(not _NODE, reason="node isn't installed")
def test_javascript_and_python_agree_at_random(tmp_path):
    import subprocess
    rng = random.Random(1066)
    snaps = [_random_snapshot(rng) for _ in range(2000)]
    # And some broken ones, so the refusals agree too.
    snaps += [{"thing": {"name": "x", "answer": ""}}, {"thing": "x"}, {"thing": {"name": "x"}, "layers": [{"custom": {"Set": None}}]},
              {"thing": {"name": "x"}, "layers": [{"actions": {"move": None}}]}, {"thing": {"name": 3}}]
    path = tmp_path / "snaps.json"
    path.write_text(json.dumps(snaps), encoding="utf-8")
    done = subprocess.run([_NODE, str(_JS / "diff.mjs"), str(path)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    for snap, js in zip(snaps, json.loads(done.stdout), strict=True):
        try:
            py = {"menu": actions_for(SPEC, snap)}
        except ActionsError as refused:
            py = {"error": refused.code}
        assert py == js, json.dumps(snap)
