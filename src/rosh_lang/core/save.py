"""Loading a Rosh save: a game amended through Rosh, played back with no console.

`save.json` beside this file holds the format, the core properties and their
bounds, and its `about` says how a save is loaded; `save.cases.json` checks that
each implementation (this one, rosh-lang/conformance/save-js/save.js,
rosh-godot/addons/rosh/rosh_save.gd, any later one) agrees.

    load(SPEC, adopted, save) -> {"set": [[thing, property, value], ...]}
                               or {"refused": ["code target", ...]}

All or nothing: any problem refuses the whole save. Pure: no I/O beyond
reading `save.json` once. Draft (P-067, 12 Dec 2026).
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

SPEC: dict = json.loads(Path(__file__).with_name("save.json").read_text(encoding="utf-8"))


def _as_double(v: Any) -> float | None:
    """The value as a finite double, as JSON readers in JS and Godot see it, else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        f = float(v)
    except OverflowError:  # a whole number too big for a double
        return None
    return f if math.isfinite(f) else None


def _is_number(v: Any) -> bool:
    return _as_double(v) is not None


def _is_version(spec: dict, v: Any) -> bool:
    f = _as_double(v)
    return f is not None and f == int(f) and 0 <= f <= spec["version_max"]


_RULE_KEYS = {"number": {"type", "min", "max"}, "text": {"type", "max_length"}, "yesno": {"type"}}


def _rule_ok(rule: Any) -> bool:
    if not isinstance(rule, dict) or rule.get("type") not in _RULE_KEYS:
        return False
    if set(rule) != _RULE_KEYS[rule["type"]]:
        return False
    if rule["type"] == "number":
        return _is_number(rule["min"]) and _is_number(rule["max"]) and rule["min"] <= rule["max"]
    if rule["type"] == "text":
        n = _as_double(rule["max_length"])
        return n is not None and n == int(n) and 0 <= n <= 10000
    return True


def _adopted_ok(spec: dict, adopted: Any) -> bool:
    if not isinstance(adopted, dict) or adopted.get("format") != spec["adopted_format"]:
        return False
    if not isinstance(adopted.get("game"), str) or not _is_version(spec, adopted.get("version")):
        return False
    things, own = adopted.get("things"), adopted.get("properties", {})
    if not isinstance(things, dict) or not isinstance(own, dict):
        return False
    for name, rule in own.items():
        if name in spec["core"] or not _rule_ok(rule):
            return False
    for props in things.values():
        if not isinstance(props, list):
            return False
        for p in props:
            if not isinstance(p, str) or (p not in spec["core"] and p not in own):
                return False
    return True


def _check(rule: dict, value: Any) -> str | None:
    """None if the value is allowed, else 'wrong_type' or 'out_of_bounds'."""
    kind = rule["type"]
    if kind == "number":
        f = _as_double(value)
        if f is None:
            return "wrong_type"
        return None if rule["min"] <= f <= rule["max"] else "out_of_bounds"
    if kind == "yesno":
        return None if value in ("yes", "no") and isinstance(value, str) else "wrong_type"
    if not isinstance(value, str):
        return "wrong_type"
    if len(value) > rule["max_length"]:
        return "out_of_bounds"
    patterns = rule.get("pattern")
    if patterns and not any(re.fullmatch(p, value) for p in patterns):
        return "out_of_bounds"
    return None


def load(spec: dict, adopted: Any, save: Any) -> dict:
    if not _adopted_ok(spec, adopted):
        return {"refused": ["bad_adopted"]}
    if (not isinstance(save, dict) or save.get("format") != spec["format"]
            or not isinstance(save.get("game"), str) or not _is_version(spec, save.get("game_version"))
            or not isinstance(save.get("things"), dict)
            or ("record" in save and not isinstance(save["record"], list))):
        return {"refused": ["not_a_save"]}
    if save["game"] != adopted["game"]:
        return {"refused": ["wrong_game"]}
    if save["game_version"] > adopted["version"]:
        return {"refused": ["newer_game"]}
    rules = {**spec["core"], **adopted.get("properties", {})}
    problems: set[str] = set()
    sets: list[list] = []
    for thing, values in save["things"].items():
        if thing not in adopted["things"]:
            problems.add(f"not_adopted {thing}")
            continue
        if not isinstance(values, dict):
            problems.add(f"not_a_save {thing}")
            continue
        for prop, value in values.items():
            if prop not in adopted["things"][thing]:
                problems.add(f"not_allowed {thing}.{prop}")
                continue
            wrong = _check(rules[prop], value)
            if wrong:
                problems.add(f"{wrong} {thing}.{prop}")
            else:
                sets.append([thing, prop, value])
    if problems:
        return {"refused": sorted(problems)}
    return {"set": sorted(sets, key=lambda s: (s[0], s[1]))}


def _same(a: Any, b: Any) -> bool:
    if _is_number(a) and _is_number(b):
        return float(a) == float(b)
    return type(a) is type(b) and a == b


def make(spec: dict, adopted: dict, shipped: dict, current: dict, record: Any = None) -> dict:
    """A save from a room: {"save": {...}, "left_out": [...]}.

    `shipped` is each adopted thing's record as the game placed it; `current` is the
    room now. Only declared properties that differ and that `load` would accept go
    in; everything else that changed is named in `left_out`, never dropped silently.
    """
    rules = {**spec["core"], **adopted.get("properties", {})}
    left: set[str] = set()
    things: dict[str, dict] = {}
    for thing, now in current.items():
        if thing not in adopted["things"]:
            left.add(f"not_adopted {thing}")
            continue
        before = shipped.get(thing, {})
        for prop, value in now.items():
            if prop in before and _same(before[prop], value):
                continue
            if prop not in adopted["things"][thing]:
                left.add(f"not_allowed {thing}.{prop}")
                continue
            wrong = _check(rules[prop], value)
            if wrong:
                left.add(f"{wrong} {thing}.{prop}")
                continue
            things.setdefault(thing, {})[prop] = value
        for prop in before:
            if prop not in now:
                left.add(f"removed {thing}.{prop}")
    for thing in shipped:
        if thing not in current:
            left.add(f"removed {thing}")
    save = {"format": spec["format"], "game": adopted["game"], "game_version": adopted["version"],
            "things": things}
    if isinstance(record, list):
        save["record"] = record
    elif record is not None:
        left.add("not_a_save record")
    return {"save": save, "left_out": sorted(left)}
