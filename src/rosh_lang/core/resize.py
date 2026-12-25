"""Reading a resize sentence: "make the cat bigger" -> {"thing": "cat", "factor": 1.5}.

`resize.json` beside this file holds every word and number, and its `about`
says how to read a sentence over them; `resize.cases.json` checks that each
implementation (this one, rosh-portal/static/js/rosh-resize.js, any later one)
agrees. Only words: which thing in a room "cat" means, and what to say when
there is none, is the caller's.

Pure: no I/O beyond reading `resize.json` once, no framework types.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

SPEC: dict = json.loads(Path(__file__).with_name("resize.json").read_text(encoding="utf-8"))

_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")


def _words(spec: dict, text: str) -> list[str]:
    return (text or "").lower().strip().rstrip(spec["end_marks"]).split()


def _amount(spec: dict, words: list[str]) -> Optional[float]:
    said = " ".join(words)
    if len(words) == 1 and _NUMBER.match(said):
        value = float(said)
        return value if value > 0 else None
    return spec["number_words"].get(said)


def _tail(spec: dict, amount: float, tail: list[str], alone: bool) -> Optional[float]:
    if not tail:
        return amount if alone else None
    if tail == spec["the_size"]:
        return amount
    if len(tail) == 2 and tail[0] == spec["as"]:
        return amount
    if len(tail) == 1 and tail[0] in spec["grow"]:
        return amount
    if len(tail) == 1 and tail[0] in spec["shrink"]:
        return 1 / amount
    return None


def phrase_factor(spec: dict, words: list[str]) -> Optional[float]:
    """The factor a size phrase asks for ("much bigger": 2.5), or None."""
    if not words:
        return None
    last = words[-1]
    direction = "grow" if last in spec["grow"] else "shrink" if last in spec["shrink"] else None
    if direction and len(words) == 1:
        return spec["factor"][direction]
    if direction and " ".join(words[:-1]) in spec["degrees"]:
        return spec["degrees"][" ".join(words[:-1])][direction]
    for i, word in enumerate(words):
        if word in spec["times"] and i > 0:
            amount = _amount(spec, words[:i])
            if amount is None and i == 1 and words[0] in spec["multipliers"]:
                amount = spec["multipliers"][words[0]]["value"]
            return _tail(spec, amount, words[i + 1:], False) if amount else None
    multiplier = spec["multipliers"].get(words[0])
    if multiplier:
        return _tail(spec, multiplier["value"], words[1:], multiplier["alone"])
    return None


def factor(spec: dict, text: str) -> Optional[float]:
    """The factor a size phrase given as text asks for, or None."""
    return phrase_factor(spec, _words(spec, text))


def _thing(spec: dict, words: list[str]) -> Optional[str]:
    if words and words[0] in spec["articles"]:
        words = words[1:]
    return " ".join(words) or None


def read(spec: dict, text: str) -> Optional[dict]:
    """{"thing": words, "factor": number} for a resize sentence, else None."""
    words = _words(spec, text)
    if len(words) < 2:
        return None
    head, rest = words[0], words[1:]
    act = spec["acts"].get(head)
    if act:
        for end in range(1, len(rest)):
            degree, thing = " ".join(rest[end:]), _thing(spec, rest[:end])
            if thing and degree in spec["degrees"]:
                return {"thing": thing, "factor": spec["degrees"][degree][act["direction"]]}
        thing = _thing(spec, rest)
        return {"thing": thing, "factor": act["factor"]} if thing else None
    if head not in spec["verbs"]:
        return None
    for start in range(1, len(rest)):
        found = phrase_factor(spec, rest[start:])
        if found is not None:
            thing = _thing(spec, rest[:start])
            if thing:
                return {"thing": thing, "factor": found}
    return None
