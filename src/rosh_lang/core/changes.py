"""Reading several changes to one thing: "make the dragon big and red" ->
{"thing": "dragon", "changes": ["big", "red"], "left_out": []}.

`changes.json` beside this file holds every word, and its `about` says how to
read a sentence over them; `changes.cases.json` checks that each
implementation (this one, rosh-portal/static/js/rosh-changes.js, any later one)
agrees. Only words: which thing in a room "dragon" means, which words are
colours, and what each change then does, are the caller's.

Pure: no I/O beyond reading `changes.json` once, no framework types.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

SPEC: dict = json.loads(Path(__file__).with_name("changes.json").read_text(encoding="utf-8"))

# Longer sentences aren't a list of changes; this also bounds the search.
_MOST_WORDS = 24


def _change(spec: dict, words: list[str], is_colour: Callable[[str], bool]) -> Optional[str]:
    last, lead = words[-1], " ".join(words[:-1])
    if last in spec["sizes"]:
        if not lead:
            return last
        if lead in spec["very"] and last in spec["intensified"]:
            return spec["intensified"][last]
        return " ".join(words) if lead in spec["intensifiers"] else None
    if is_colour(last) and (not lead or lead in spec["shades"]):
        return " ".join(words)
    return None


def _items(spec: dict, words: list[str]) -> list[list[str]]:
    items: list[list[str]] = [[]]
    for word in words:
        if word in spec["joiners"]:
            items.append([])
        else:
            items[-1].append(word)
    return [item for item in items if item]


def read(spec: dict, text: str, is_colour: Callable[[str], bool]) -> Optional[dict]:
    """{"thing", "changes", "left_out"} for a sentence with several changes, else None."""
    words = (text or "").lower().strip().rstrip(spec["end_marks"]).replace(",", " , ").split()
    if len(words) > _MOST_WORDS or len(words) < 4 or words[0] not in spec["verbs"]:
        return None
    rest = words[1:]
    if rest[0] in spec["articles"]:
        rest = rest[1:]
    barred = set(spec["never_in_an_item"]) | set(spec["joiners"])
    for end in range(1, len(rest)):
        thing, items = rest[:end], _items(spec, rest[end:])
        alone = len(thing) == 1 and thing[0] in spec["things_alone"]
        if (barred.intersection(thing) and not alone) or len(items) < 2 or _change(spec, items[0], is_colour) is None:
            continue
        if " ".join(thing) in spec["not_things"]:
            return None
        changes, left_out = [], []
        for item in items:
            change = _change(spec, item, is_colour)
            if change is not None:
                changes.append(change)
            elif len(item) <= spec["left_out_words"] and not set(spec["never_in_an_item"]).intersection(item):
                left_out.append(" ".join(item))
            else:
                return None
        return {"thing": " ".join(thing), "changes": changes, "left_out": left_out}
    return None
