"""rosh-check level 2, the data half (P-067 "level 2", design 13-14 Dec): make mode
and play mode must agree for every adopted property, generated from the spec and the
adopted list, not written per game.

For each thing.property the adopted list allows:
  * an in-bounds change: make() puts exactly that difference in the save, nothing is
    left out, and load() accepts the save and sets exactly that value (make equals play);
  * an out-of-bounds or wrong-type change: make() leaves it out (named, never dropped),
    the save stays empty, and load() of a hand-written save with that value refuses it
    whole;
  * changing it back to the shipped value gives an empty save again (back as shipped);
  * the same input twice gives the same save (deterministic).

Engine-free: this is the reference reader. The engines' own make mode is the other half
(each engine's demo check). Nothing here needs a game, a server or a network.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from rosh_lang.core import save as S

CASES = json.loads((Path(S.__file__).parent / "save.cases.json").read_text(encoding="utf-8"))
SHIPPED_BY_TYPE = {"number": 1, "yesno": "no", "text": "plain"}


def _rules(adopted):
    return {**S.SPEC["core"], **adopted.get("properties", {})}


def _good_values(rule):
    if rule["type"] == "number":
        return [rule["min"], rule["max"], (rule["min"] + rule["max"]) / 2]
    if rule["type"] == "yesno":
        return ["yes", "no"]
    values = ["red", "#00ff7f"] if rule.get("pattern") else ["x" * rule["max_length"], "a b"]
    return [v for v in values if S._check(rule, v) is None]


def _bad_values(rule):
    if rule["type"] == "number":
        return [rule["min"] - 1, rule["max"] + 1, "big", None, True, float("inf")]
    if rule["type"] == "yesno":
        return ["maybe", 1, True, "YES"]
    bad = [5, None, "y" * (rule["max_length"] + 1)]
    if rule.get("pattern"):
        bad += ["Red!", "#GGGGGG", "x" * 5 + "1"]
    return bad


def _props():
    for name, adopted in CASES["adopted"].items():
        if "bad" in name or name in ("redefines", "undefined"):
            continue
        if S.load(S.SPEC, adopted, {"format": S.SPEC["format"], "game": adopted["game"],
                                    "game_version": adopted["version"], "things": {}}).get("refused"):
            continue
        rules = _rules(adopted)
        for thing, props in adopted["things"].items():
            for prop in props:
                yield pytest.param(adopted, thing, prop, rules[prop], id=f"{name}:{thing}.{prop}")


def _shipped(adopted, thing, prop, rule):
    start = {"number": rule.get("min", 0) if rule.get("min", 0) > 0 else 0, "yesno": "no"}.get(rule["type"], "plain")
    if rule["type"] == "number":
        start = (rule["min"] + rule["max"]) / 4
    if rule["type"] == "text" and rule.get("pattern"):
        start = "blue"
    return {thing: {prop: start}}


@pytest.mark.parametrize("adopted,thing,prop,rule", list(_props()))
def test_make_equals_play_for_in_bounds_changes(adopted, thing, prop, rule):
    shipped = _shipped(adopted, thing, prop, rule)
    for value in _good_values(rule):
        if S._same(shipped[thing][prop], value):
            continue
        current = {thing: {prop: value}}
        made = S.make(S.SPEC, adopted, shipped, current)
        assert made["left_out"] == [], (value, made)
        assert made["save"]["things"] == {thing: {prop: value}}
        assert S.make(S.SPEC, adopted, shipped, copy.deepcopy(current)) == made    # deterministic
        played = S.load(S.SPEC, adopted, made["save"])
        assert played == {"set": [[thing, prop, value]]}, (value, played)           # make equals play
        back = S.make(S.SPEC, adopted, shipped, shipped)
        assert back["save"]["things"] == {} and back["left_out"] == []              # back as shipped


@pytest.mark.parametrize("adopted,thing,prop,rule", list(_props()))
def test_a_bad_change_is_left_out_by_make_and_refused_by_load(adopted, thing, prop, rule):
    shipped = _shipped(adopted, thing, prop, rule)
    for value in _bad_values(rule):
        made = S.make(S.SPEC, adopted, shipped, {thing: {prop: value}})
        assert made["save"]["things"] == {}, (value, made)
        assert made["left_out"], (value, "a refused change must be named, not dropped")
        written = {"format": S.SPEC["format"], "game": adopted["game"], "game_version": adopted["version"],
                   "things": {thing: {prop: value}}}
        refused = S.load(S.SPEC, adopted, written)
        assert refused.get("refused"), (value, refused)
        assert "set" not in refused                                               # all or nothing


@pytest.mark.parametrize("adopted,thing,prop,rule", list(_props()))
def test_a_property_the_thing_does_not_adopt_is_never_saved(adopted, thing, prop, rule):
    others = [p for p in S.SPEC["core"] if p not in adopted["things"][thing]]
    for other in others:
        made = S.make(S.SPEC, adopted, {thing: {}}, {thing: {other: 1}})
        assert made["save"]["things"] == {}
        assert any(item.startswith("not_allowed") for item in made["left_out"]), made
